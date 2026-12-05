#!/usr/bin/env bash
#
# sync-prod-to-local.sh — copy CONTENT from PROD Postgres down into LOCAL Postgres.
#
# Why this exists (see backend/docs/43):
#   GCS is SHARED (one bucket for local + prod), but Postgres is NOT — and since ADR-018 the
#   vectors live in Postgres too (pgvector `chunks`), so each env owns its own. When material is
#   ingested/generated against prod, local ends up missing the rows (sources, chunks, exercises,
#   kanji, vocab, …). Re-running the LlamaParse / Landing-AI parser + embed locally just to
#   repopulate them burns paid credits. So instead of re-ingesting, we COPY the rows from prod
#   (or rebuild local vectors from the copied parser cache: `make rebuild-vectors`).
#   This is the reverse of scripts/dump-local-to-prod.sh.
#
# Two stores of truth, two strategies:
#   * SHARED CONTENT  (sources, raw_parses, chunks, kanji, kanji_strokes, kanji_sources, vocab,
#                      audio_assets) — keyed by stable/deterministic keys, so we fill additively
#                      with `INSERT … ON CONFLICT DO NOTHING`. Never destructive. Both modes.
#   * EXERCISE BANK   (chapters, generation_runs, exercises, exercise_revisions, examples) — these
#                      were generated INDEPENDENTLY in each env and carry DIFFERENT random UUIDs
#                      for the same logical chapter, so a naive PK insert would duplicate/orphan.
#                      Handled by --mode:
#                        fill   (default, non-destructive): add only prod chapters that local is
#                               missing (by level+chapter_no) and the exercises under them; keep
#                               local's existing chapters + attempts/progress untouched.
#                        mirror (destructive): make the local bank IDENTICAL to prod — clear the
#                               local bank (cascading local attempts/feedback/lesson_progress and
#                               chapter-linked study_sessions) and reload prod verbatim (prod UUIDs).
#
# Safety:
#   * DRY-RUN by default — stages everything in a transaction and ROLLS BACK, printing the exact
#     rows that WOULD change per table. Pass --apply to COMMIT.
#   * VERSION-SAFE — uses `psql \copy` (server-side COPY), not `pg_dump` (which refuses to dump
#     from a server newer than itself; here local pg16 vs prod pg17).
#   * FK-SAFE — the load runs with `session_replication_role = replica` so audit columns that
#     reference prod-only users (generation_runs.requested_by, exercise_revisions.proposed_by)
#     don't trip a foreign-key error. Requires the LOCAL role to be a superuser.
#   * Writes to LOCAL only. Prod is read-only.
#
# Usage (from anywhere):
#   scripts/sync-prod-to-local.sh                      # dry-run, fill mode
#   scripts/sync-prod-to-local.sh --apply              # fill: add missing chapters/content
#   scripts/sync-prod-to-local.sh --mode mirror        # dry-run of a full prod mirror
#   scripts/sync-prod-to-local.sh --mode mirror --apply# make local bank == prod (destructive)
#   PROD_DATABASE_URL=... LOCAL_DATABASE_URL=... scripts/sync-prod-to-local.sh --apply
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_LOCAL="$ROOT/backend/.env"
ENV_PROD="$ROOT/backend/.env.production"

# Order matters: parents before children (so fill-mode filters see freshly-inserted parents).
TABLES=(
  raw_parses sources chunks kanji kanji_strokes vocab kanji_sources
  chapters generation_runs exercises exercise_revisions examples
  audio_assets
)

# Bank tables get mode-specific handling; everything else is additive ON CONFLICT DO NOTHING.
BANK="chapters generation_runs exercises exercise_revisions examples"

APPLY=0
MODE="fill"

while [ $# -gt 0 ]; do
  case "$1" in
    --apply) APPLY=1 ;;
    --mode) MODE="${2:-}"; shift ;;
    -h|--help) grep -E '^#( |$)' "$0" | sed -E 's/^# ?//'; exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
  shift
done
case "$MODE" in fill|mirror) ;; *) echo "ERROR: --mode must be fill|mirror" >&2; exit 2 ;; esac

# --- resolve connection URLs (env override > .env files) ---------------------------------------
get_url() { grep -E '^DATABASE_URL=' "$1" 2>/dev/null | head -1 | cut -d= -f2- | tr -d '\r"'; }
LOCAL_URL="${LOCAL_DATABASE_URL:-$(get_url "$ENV_LOCAL")}"
PROD_URL="${PROD_DATABASE_URL:-$(get_url "$ENV_PROD")}"
[ -n "$LOCAL_URL" ] || { echo "ERROR: no local DATABASE_URL (LOCAL_DATABASE_URL or $ENV_LOCAL)" >&2; exit 1; }
[ -n "$PROD_URL" ]  || { echo "ERROR: no prod DATABASE_URL (PROD_DATABASE_URL or $ENV_PROD)"  >&2; exit 1; }
LOCAL_URL="${LOCAL_URL/+asyncpg/}"
PROD_URL="${PROD_URL/+asyncpg/}"
# Supabase: the app uses the TRANSACTION pooler (:6543, PgBouncer) which can't carry COPY/session
# state. Use the SESSION pooler (:5432) on the same host for a real session.
PROD_DUMP_URL="${PROD_URL/:6543/:5432}"
# Refuse to run when "local" and "prod" are the same database (e.g. backend/.env pointed at prod):
# mirror mode would wipe prod's exercise bank + user progress, which it never reloads.
db_identity() { printf '%s' "$1" | sed -E 's#^[a-z+]+://([^:@/]+)(:[^@]*)?@#\1@#; s#:(5432|6543)/#/#; s#\?.*$##'; }
if [ "$(db_identity "$LOCAL_URL")" = "$(db_identity "$PROD_URL")" ]; then
  echo "ERROR: LOCAL and PROD resolve to the same database ($(db_identity "$PROD_URL"))." >&2
  echo "       Point backend/.env (or LOCAL_DATABASE_URL) at your local Postgres first." >&2
  exit 1
fi
sanitize() { printf '%s' "$1" | sed -E 's#(//[^:/@]+):[^@]+@#\1:***@#'; }

echo "============================================================"
echo " sync-prod-to-local   mode=$MODE   $([ "$APPLY" -eq 1 ] && echo '*** APPLY (commit) ***' || echo '(dry-run, rollback)')"
echo " FROM (prod):  $(sanitize "$PROD_DUMP_URL")"
echo " INTO (local): $(sanitize "$LOCAL_URL")"
echo "============================================================"

# --- preflight: connectivity + local superuser (needed to disable FK triggers) -----------------
psql "$PROD_DUMP_URL" -tAc "select 1" >/dev/null 2>&1 || { echo "ERROR: cannot connect to prod" >&2; exit 1; }
SUPER=$(psql "$LOCAL_URL" -tAc "select rolsuper from pg_roles where rolname=current_user" 2>/dev/null || echo "")
[ "$SUPER" = "t" ] || { echo "ERROR: local role is not superuser; cannot SET session_replication_role." >&2; exit 1; }

# --- columns common to BOTH sides, in LOCAL ordinal order, double-quoted -------------------------
# GENERATED columns (e.g. chunks.lesson/owner_id, derived from payload) are excluded: they can't be
# inserted and local recomputes them.
common_cols() {
  local t="$1" lcols pcols
  lcols=$(psql "$LOCAL_URL" -tAc "select column_name from information_schema.columns where table_schema='public' and table_name='$t' and is_generated='NEVER' order by ordinal_position")
  pcols=$(psql "$PROD_DUMP_URL" -tAc "select column_name from information_schema.columns where table_schema='public' and table_name='$t'")
  awk 'NR==FNR{if(length($0))p[$0]=1; next} (length($0)&&($0 in p)){printf "%s\"%s\"",sep,$0; sep=","}' \
    <(printf '%s\n' "$pcols") <(printf '%s\n' "$lcols")
}

# --- per-table INSERT strategy (emits a `with ins as (... returning 1)` CTE) ----------------------
insert_cte() {
  local t="$1" cols="$2"
  if [ "$MODE" = mirror ]; then          # bank tables are pre-cleared -> straight reload
    echo "with ins as (insert into $t ($cols) select $cols from _stg_$t on conflict do nothing returning 1)"
    return
  fi
  case "$t" in                            # fill mode
    chapters)
      echo "with ins as (insert into chapters ($cols) select $cols from _stg_chapters on conflict (level, chapter_no) do nothing returning 1)" ;;
    exercises|generation_runs)
      echo "with ins as (insert into $t ($cols) select $cols from _stg_$t s where s.chapter_id in (select id from chapters) on conflict do nothing returning 1)" ;;
    exercise_revisions)
      echo "with ins as (insert into exercise_revisions ($cols) select $cols from _stg_exercise_revisions s where s.exercise_id in (select id from exercises) on conflict do nothing returning 1)" ;;
    examples)
      echo "with ins as (insert into examples ($cols) select $cols from _stg_examples s where not exists (select 1 from examples e where e.ja=s.ja and coalesce(e.kanji_char,'')=coalesce(s.kanji_char,'')) on conflict do nothing returning 1)" ;;
    *)
      echo "with ins as (insert into $t ($cols) select $cols from _stg_$t on conflict do nothing returning 1)" ;;
  esac
}

WORK="$(mktemp -d "${TMPDIR:-/tmp}/nihonjung_sync.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
SQL="$WORK/import.sql"

{
  echo "\\set ON_ERROR_STOP on"
  echo "begin;"
  echo "set session_replication_role = replica;"
  echo "create temp table _sync_report(tbl text, n bigint) on commit drop;"
} > "$SQL"

if [ "$MODE" = mirror ]; then
  echo "  ! mirror: clearing local exercise bank + dependent user-state (attempts/feedback/progress)"
  cat >> "$SQL" <<'EOSQL'
delete from exercise_attempts;
delete from exercise_feedback;
delete from exercise_revisions;
delete from lesson_progress;
delete from study_sessions where chapter_id is not null;
delete from exercises;
delete from generation_runs;
delete from examples;
delete from chapters;
EOSQL
fi

for t in "${TABLES[@]}"; do
  cols="$(common_cols "$t")"
  if [ -z "$cols" ]; then echo "  - $t: SKIP (missing / no shared columns)"; continue; fi
  csv="$WORK/$t.csv"
  echo "  - $t: export from prod ..."
  psql "$PROD_DUMP_URL" -v ON_ERROR_STOP=1 -q -c "\copy (select $cols from $t) to '$csv' with (format csv)"
  {
    echo "create temp table _stg_$t (like $t including defaults) on commit drop;"
    echo "\\copy _stg_$t ($cols) from '$csv' with (format csv)"
    insert_cte "$t" "$cols"
    echo "insert into _sync_report select '$t', count(*) from ins;"
  } >> "$SQL"
done

{
  echo "select tbl as table, n as rows from _sync_report order by tbl;"
  if [ "$APPLY" -eq 1 ]; then echo "set session_replication_role = default;"; echo "commit;"
  else echo "rollback;"; fi
} >> "$SQL"

echo "------------------------------------------------------------"
echo " $([ "$APPLY" -eq 1 ] && echo 'Rows inserted (committed):' || echo 'Rows that WOULD change (dry-run, rolled back):')"
psql "$LOCAL_URL" -v ON_ERROR_STOP=1 -f "$SQL"
echo "------------------------------------------------------------"
[ "$APPLY" -eq 1 ] && echo "Done — local synced from prod (mode=$MODE)." || echo "Dry-run only. Re-run with --apply to commit."
