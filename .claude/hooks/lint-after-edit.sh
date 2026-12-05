#!/usr/bin/env bash
# PostToolUse hook (Write|Edit): lint the file Claude just changed and feed problems back.
#   backend/**/*.py          → ruff check --fix on that file
#   frontend/src/**/*.ts(x)  → tsc --noEmit on the frontend project (~2s)
# Exit 2 + stderr is shown to Claude; exit 0 is silent.
# Deliberately skipped:
#   - ruff format: most of backend/ predates it, so it would rewrite whole files on first touch.
#   - unused-import/unused-local diagnostics (ruff F401, tsc TS6133/6192/6196/6198): an import
#     added one edit before its first use must not be stripped or flagged. `make lint` and
#     `pnpm typecheck` still catch them.
set -u

root="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
f="$(jq -r '.tool_response.filePath // .tool_input.file_path // empty')"
[ -n "$f" ] && [ -f "$f" ] || exit 0

case "$f" in
  "$root"/backend/*.py)
    ruff="$root/backend/.venv/bin/ruff"
    [ -x "$ruff" ] || exit 0
    if ! out="$("$ruff" check --fix --quiet --ignore F401 "$f" 2>&1)"; then
      printf 'ruff check %s:\n%s\n' "${f#"$root"/}" "$out" >&2
      exit 2
    fi
    ;;
  "$root"/frontend/src/*.ts | "$root"/frontend/src/*.tsx)
    tsc="$root/frontend/node_modules/.bin/tsc"
    [ -x "$tsc" ] || exit 0
    out="$(cd "$root/frontend" && "$tsc" --noEmit --pretty false 2>&1 | grep -Ev 'error TS6(133|192|196|198):')"
    if [ -n "$out" ]; then
      printf 'tsc --noEmit (frontend):\n%s\n' "$(printf '%s\n' "$out" | head -30)" >&2
      exit 2
    fi
    ;;
esac
exit 0
