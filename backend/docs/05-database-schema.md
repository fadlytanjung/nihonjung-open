# backend/02 — Database Schema (Postgres)

> The complete, normative DDL for the system of record. Postgres holds everything, vectors
> included (pgvector `chunks`, ADR-018; it was Qdrant under ADR-001). Conventions: `snake_case`, UUIDv7 PKs (ADR-006), `timestamptz` UTC,
> FK-enforced integrity, soft-supersede over hard-delete for ingested content. Migrations
> via Alembic (§9).

> **Decision delta (vs vision §14):** the vision ER is the shape; this is the buildable
> schema with full columns, constraints, indexes, and the auth/quota/drill tables the ER
> omitted.

---

## 1. Schema overview

```mermaid
erDiagram
    USERS ||--|| QUOTAS : has
    USERS ||--o{ USAGE_DAILY : accrues
    USERS ||--o{ REFRESH_TOKENS : holds
    ALLOWED_EMAILS }o--|| USERS : "gates (by email)"
    USERS ||--o{ CARDS : owns
    USERS ||--o{ SESSIONS : runs
    SOURCES ||--o{ KANJI_SOURCES : tags
    SOURCES ||--o{ VOCAB : from
    SOURCES ||--o{ GRAMMAR_POINTS : from
    SOURCES ||--o{ EXAMPLES : from
    SOURCES ||--o{ EXERCISES : from
    GRAMMAR_POINTS ||--o{ DRILL_SETS : seeds
    DRILL_SETS ||--o{ DRILL_ITEMS : contains
    KANJI ||--o{ CARDS : seeds
    VOCAB ||--o{ CARDS : seeds
    GRAMMAR_POINTS ||--o{ CARDS : seeds
    CARDS ||--o{ REVIEW_LOGS : logs
    DECKS ||--o{ CARDS : groups
    SESSIONS ||--o{ MESSAGES : contains
    SESSIONS ||--o{ FEEDBACK : produces
```

---

## 2. Extensions, conventions & helpers

```sql
-- 0001_init: extensions + enums + helpers
CREATE EXTENSION IF NOT EXISTS pgcrypto;     -- gen_random_uuid fallback
CREATE EXTENSION IF NOT EXISTS vector;       -- pgvector: chunks.embedding (ADR-018, own migration 0059)
-- Prefer UUIDv7 generated in the app (uuid_utils). If generating in DB, install/define uuidv7().
-- For portability we default PKs to app-supplied values; gen_random_uuid() is the fallback.

CREATE TYPE user_role        AS ENUM ('admin', 'learner');  -- 'learner' renamed from 'tester' (doc 12 §4b.4). NOTE: the ORM stores `role` as plain text, so the rename is a data UPDATE, not ALTER TYPE.
CREATE TYPE ui_lang          AS ENUM ('id', 'en');
CREATE TYPE source_status    AS ENUM ('pending', 'parsing', 'ready', 'failed', 'superseded');
CREATE TYPE visibility       AS ENUM ('shared', 'private');
CREATE TYPE content_type     AS ENUM ('explanation', 'example', 'exercise', 'dialogue');
CREATE TYPE card_type        AS ENUM ('kanji', 'vocab', 'grammar', 'production');
CREATE TYPE review_mode      AS ENUM ('recognition', 'production', 'spoken');
CREATE TYPE session_mode     AS ENUM ('conversation', 'spoken_reading', 'translator');
CREATE TYPE drill_type       AS ENUM ('fill_particle', 'transform', 'mcq', 'free_text');

-- updated_at auto-touch trigger (attached per-table below)
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END; $$ LANGUAGE plpgsql;
```

> SQLAlchemy naming convention (in `db/base.py`) keeps constraint names deterministic so
> Alembic autogenerate is stable:
> ```python
> NAMING = {"ix":"ix_%(column_0_label)s","uq":"uq_%(table_name)s_%(column_0_name)s",
>           "fk":"fk_%(table_name)s_%(column_0_name)s","pk":"pk_%(table_name)s",
>           "ck":"ck_%(table_name)s_%(constraint_name)s"}
> ```

---

## 3. Identity, access & quota

```sql
-- users: provisioned on first allowlisted Google login
CREATE TABLE users (
    id            uuid PRIMARY KEY,
    email         citext NOT NULL UNIQUE,        -- requires `citext` ext; else text + lower() index
    display_name  text,
    role          user_role NOT NULL DEFAULT 'learner',
    ui_lang       ui_lang   NOT NULL DEFAULT 'id',
    google_sub    text UNIQUE,                   -- OAuth subject
    is_active     boolean   NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    last_login_at timestamptz
);
CREATE TRIGGER trg_users_updated BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- allowlist gate (canonical; ALLOWED_EMAILS env is only a seed)
CREATE TABLE allowed_emails (
    email        citext PRIMARY KEY,
    role         user_role NOT NULL DEFAULT 'learner',
    invited_by   uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- per-user quotas (1:1 with users; created at provisioning from env defaults)
CREATE TABLE quotas (
    user_id                       uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    daily_audio_limit_seconds     integer NOT NULL DEFAULT 600,
    daily_token_limit             bigint  NOT NULL DEFAULT 200000,
    monthly_audio_limit_seconds   integer NOT NULL DEFAULT 18000,
    enabled                       boolean NOT NULL DEFAULT true,   -- false = bypass (admin)
    exam_access                   boolean NOT NULL DEFAULT false,  -- exam practice switch (spec 005, 0062)
    updated_at                    timestamptz NOT NULL DEFAULT now(),
    CHECK (daily_audio_limit_seconds   >= 0),
    CHECK (daily_token_limit           >= 0),
    CHECK (monthly_audio_limit_seconds >= 0)
);
CREATE TRIGGER trg_quotas_updated BEFORE UPDATE ON quotas
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- daily usage counters (one row per user per day; a new day = a new row, no reset cron)
CREATE TABLE usage_daily (
    user_id            uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day                date NOT NULL,
    audio_seconds_used integer NOT NULL DEFAULT 0,
    input_tokens_used  bigint  NOT NULL DEFAULT 0,
    output_tokens_used bigint  NOT NULL DEFAULT 0,
    est_cost_usd       numeric(10,4) NOT NULL DEFAULT 0,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, day)
);
CREATE INDEX ix_usage_daily_day ON usage_daily (day);   -- admin cost panel range scans

-- rotating refresh tokens (opaque id stored; see /05 §3)
CREATE TABLE refresh_tokens (
    id          uuid PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id   uuid NOT NULL,                 -- rotation family; reuse ⇒ revoke family
    token_hash  text NOT NULL,                 -- store hash, never the raw token
    expires_at  timestamptz NOT NULL,
    revoked_at  timestamptz,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_refresh_tokens_user ON refresh_tokens (user_id);
CREATE INDEX ix_refresh_tokens_family ON refresh_tokens (family_id);
```

**Atomic metering** (used by the voice service, [`48`](48-realtime-tutor-websocket.md)) is a single
upsert that creates today's row on first use and increments safely under concurrency:
```sql
INSERT INTO usage_daily (user_id, day, audio_seconds_used)
VALUES (:uid, current_date, :delta)
ON CONFLICT (user_id, day)
DO UPDATE SET audio_seconds_used = usage_daily.audio_seconds_used + EXCLUDED.audio_seconds_used,
              updated_at = now()
RETURNING audio_seconds_used;
```

---

## 4. Source registry (ingest's canonical record)

```sql
CREATE TABLE sources (
    id              uuid PRIMARY KEY,
    kind            text NOT NULL DEFAULT 'material', -- 'material' (ingestible: upload/slice/reference) | 'original' (staged parent, GCS-only, re-sliced; doc 18 §7)
    parent_source_id uuid REFERENCES sources(id) ON DELETE SET NULL, -- a slice's once-uploaded original
    file_name       text NOT NULL,
    file_hash       text NOT NULL,              -- sha256 of bytes; idempotency key
    mime_type       text NOT NULL,
    gcs_path        text NOT NULL,              -- raw object location
    lesson          integer,                    -- detected Bab/lesson (nullable)
    title           text,
    owner_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    visibility      visibility NOT NULL DEFAULT 'shared',
    jlpt            text DEFAULT 'N4',
    pages           integer,
    status          source_status NOT NULL DEFAULT 'pending',
    error           text,                       -- failure detail when status=failed
    chunk_count     integer NOT NULL DEFAULT 0,
    superseded_by   uuid REFERENCES sources(id),-- set when a newer file_hash replaces this
    ingested_at     timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
-- one staged 'original' per (owner, bytes); 'material' idempotency is app-level (find_ready_duplicate)
-- since an original and its reference slice legitimately share a hash
CREATE UNIQUE INDEX uq_sources_owner_original ON sources (owner_id, file_hash) WHERE kind = 'original';
CREATE INDEX ix_sources_parent ON sources (parent_source_id);
CREATE INDEX ix_sources_lesson ON sources (lesson);
CREATE INDEX ix_sources_status ON sources (status);
CREATE TRIGGER trg_sources_updated BEFORE UPDATE ON sources
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```

### 4b. `chunks` — the vector store (ADR-018)

One row = one embedded chunk of a source in one language. `payload` is the full `ChunkPayload`
(ADR-013/014). The filter columns are **generated** from it, so `payload || patch` keeps them
in sync. No ANN index: exact KNN at this scale (doc 09 §1, §7).

```sql
CREATE TABLE chunks (
    id            uuid PRIMARY KEY,                 -- chunk_point_id: uuid5, content-stable (ADR-018)
    source_id     uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    embedding     vector(1536) NOT NULL,            -- gemini-embedding-001 @ VECTOR_DIM
    payload       jsonb NOT NULL,
    owner_id      text    GENERATED ALWAYS AS (payload->>'owner_id') STORED,
    visibility    text    GENERATED ALWAYS AS (payload->>'visibility') STORED,
    lang          text    GENERATED ALWAYS AS (payload->>'lang') STORED,
    content_type  text    GENERATED ALWAYS AS (payload->>'content_type') STORED,
    lesson        integer GENERATED ALWAYS AS ((payload->>'lesson')::integer) STORED,
    page          integer GENERATED ALWAYS AS ((payload->>'page')::integer) STORED,
    chunk_index   integer GENERATED ALWAYS AS ((payload->>'chunk_index')::integer) STORED,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_chunks_source_id ON chunks (source_id, lang, page, chunk_index);
CREATE INDEX ix_chunks_lesson    ON chunks (lesson, lang);
```

---

## 5. Content tables (structured rows feeding SRS, drills, reader)

```sql
-- Kana: the two syllabaries (hiragana + katakana) as finite master data. Canonical and
-- unchanging — seeded deterministically (scripts/seed_kana.py), never parsed/LLM-generated.
CREATE TABLE kana (
    char        text PRIMARY KEY,               -- あ / ア / きゃ
    kind        text NOT NULL,                   -- 'hiragana' | 'katakana'
    romaji      text NOT NULL,                   -- Hepburn: a, ka, shi, kya…
    "row"       text NOT NULL,                   -- gojūon row: a,k,s,t,n,h,m,y,r,w,g,z,d,b,p,n
    type        text NOT NULL,                   -- gojuon | dakuten | handakuten | yoon
    sort_order  integer NOT NULL
);
CREATE INDEX ix_kana_kind_sort_order ON kana (kind, sort_order);

-- Kanji: canonical glyph row (shared across users); enriched from KANJIDIC2/JMdict/kanjium.
CREATE TABLE kanji (
    char        text PRIMARY KEY,               -- the single character, e.g. '論'
    on_yomi     text[] NOT NULL DEFAULT '{}',
    kun_yomi    text[] NOT NULL DEFAULT '{}',
    meaning_id  text,                            -- Indonesian gloss
    meaning_en  text,                            -- English gloss (generated, cached)
    strokes     integer,
    jlpt        text,
    pitch       text,                            -- pitch-accent notation
    mnemonic    text,                            -- generated, editable (F4)
    mnemonic_edited boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER trg_kanji_updated BEFORE UPDATE ON kanji
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- which sources/lessons a kanji appears in (many-to-many)
CREATE TABLE kanji_sources (
    char       text NOT NULL REFERENCES kanji(char) ON DELETE CASCADE,
    source_id  uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    lesson     integer,
    PRIMARY KEY (char, source_id)
);

CREATE TABLE vocab (
    id                uuid PRIMARY KEY,
    surface           text NOT NULL,             -- 論文
    reading           text NOT NULL,             -- ろんぶん
    gloss_id          text,                       -- Indonesian
    gloss_en          text,                       -- English (cached)
    pos               text,                       -- part of speech
    lesson            integer,
    source_id         uuid REFERENCES sources(id) ON DELETE SET NULL,
    evidence_chunk_id uuid,                       -- chunks.id (trace to materials)
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_vocab_surface_reading_lesson ON vocab (surface, reading, COALESCE(lesson, -1));
CREATE INDEX ix_vocab_lesson ON vocab (lesson);
CREATE TRIGGER trg_vocab_updated BEFORE UPDATE ON vocab
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE grammar_points (
    id                uuid PRIMARY KEY,
    name              text NOT NULL,             -- 〜はず
    lesson            integer,
    jlpt              text DEFAULT 'N4',
    explanation_id    text,                       -- Indonesian
    explanation_en    text,                       -- English (cached)
    structure         text,                       -- formation notes
    source_id         uuid REFERENCES sources(id) ON DELETE SET NULL,
    evidence_chunk_id uuid,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_grammar_name_lesson ON grammar_points (name, COALESCE(lesson, -1));
CREATE INDEX ix_grammar_lesson ON grammar_points (lesson);
CREATE TRIGGER trg_grammar_updated BEFORE UPDATE ON grammar_points
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- example sentences attached to kanji/vocab/grammar (used on cards + reader)
CREATE TABLE examples (
    id                uuid PRIMARY KEY,
    ja                text NOT NULL,
    furigana          text,                       -- regenerated, ruby map
    gloss_id          text,
    gloss_en          text,
    lesson            integer,
    source_id         uuid REFERENCES sources(id) ON DELETE SET NULL,
    evidence_chunk_id uuid,
    grammar_point_id  uuid REFERENCES grammar_points(id) ON DELETE SET NULL,
    vocab_id          uuid REFERENCES vocab(id) ON DELETE SET NULL,
    kanji_char        text REFERENCES kanji(char) ON DELETE SET NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_examples_lesson ON examples (lesson);
CREATE INDEX ix_examples_grammar ON examples (grammar_point_id);

-- ⚠ SUPERSEDED (2026-06): `exercises` (below), `drill_sets`, `drill_items`, and the `drill_type`
-- enum are RETIRED in favor of the shared pre-generated exercise bank — see
-- [`38-learning-content-model.md`](38-learning-content-model.md) (tables `chapters`, `exercises`
-- [redefined], `audio_assets`, `exercise_attempts`, `exercise_feedback`, `generation_runs`,
-- `exercise_revisions`). A migration drops these legacy tables (doc 38 §7). Kept here for history.

-- exercises extracted from materials (exam-style seeds for drills)  [LEGACY — superseded by doc 38]
CREATE TABLE exercises (
    id               uuid PRIMARY KEY,
    source_id        uuid NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    grammar_point_id uuid REFERENCES grammar_points(id) ON DELETE SET NULL,
    lesson           integer,
    prompt           text NOT NULL,
    answer           text,
    style            text,                        -- 'ujian' etc.
    raw              jsonb,                        -- original structured extract
    created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_exercises_grammar ON exercises (grammar_point_id);
```

---

## 6. SRS (decks, cards, review logs)

```sql
CREATE TABLE decks (
    id          uuid PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        text NOT NULL,
    kind        card_type NOT NULL,              -- a deck groups one card_type
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, name)
);

CREATE TABLE cards (
    id          uuid PRIMARY KEY,
    user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    deck_id     uuid REFERENCES decks(id) ON DELETE SET NULL,
    card_type   card_type NOT NULL,
    -- polymorphic reference to the seeding content:
    ref_kanji   text  REFERENCES kanji(char)          ON DELETE CASCADE,
    ref_vocab   uuid  REFERENCES vocab(id)            ON DELETE CASCADE,
    ref_grammar uuid  REFERENCES grammar_points(id)   ON DELETE CASCADE,
    origin      text,                              -- 'ingest' | 'speaking_feedback' | 'drill' | 'reader'
    -- FSRS state (authoritative; mirrored to IndexedDB client-side):
    fsrs_state  jsonb NOT NULL,                    -- {stability, difficulty, state, reps, lapses, last_review}
    due         timestamptz NOT NULL DEFAULT now(),
    suspended   boolean NOT NULL DEFAULT false,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    -- exactly one ref column non-null, matching card_type:
    CONSTRAINT ck_cards_single_ref CHECK (
        (ref_kanji IS NOT NULL)::int + (ref_vocab IS NOT NULL)::int + (ref_grammar IS NOT NULL)::int <= 1
    )
);
CREATE INDEX ix_cards_user_due ON cards (user_id, due) WHERE NOT suspended;  -- the due-queue query
CREATE INDEX ix_cards_user_type ON cards (user_id, card_type);
-- prevent duplicate cards per user per content item:
CREATE UNIQUE INDEX uq_cards_user_kanji  ON cards (user_id, ref_kanji)  WHERE ref_kanji  IS NOT NULL;
CREATE UNIQUE INDEX uq_cards_user_vocab  ON cards (user_id, ref_vocab)  WHERE ref_vocab  IS NOT NULL;
CREATE UNIQUE INDEX uq_cards_user_grammar ON cards (user_id, ref_grammar) WHERE ref_grammar IS NOT NULL;
CREATE TRIGGER trg_cards_updated BEFORE UPDATE ON cards
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE review_logs (
    id            uuid PRIMARY KEY,
    card_id       uuid NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    user_id       uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating        smallint NOT NULL CHECK (rating BETWEEN 1 AND 4),  -- again|hard|good|easy
    mode          review_mode NOT NULL DEFAULT 'recognition',
    spoken_text   text,                            -- mode=spoken: what STT heard
    spoken_correct boolean,
    elapsed_ms    integer,
    reviewed_at   timestamptz NOT NULL,            -- client time (offline-safe); ordering key
    client_id     uuid,                            -- idempotency for offline sync
    state_before  jsonb,
    state_after   jsonb,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_review_logs_card ON review_logs (card_id, reviewed_at);
CREATE UNIQUE INDEX uq_review_logs_client ON review_logs (client_id) WHERE client_id IS NOT NULL;
```

---

## 7. Speaking sessions, drills

```sql
CREATE TABLE sessions (
    id            uuid PRIMARY KEY,
    user_id       uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode          session_mode NOT NULL DEFAULT 'conversation',
    scenario_id   text,
    lesson        integer,
    audio_seconds integer NOT NULL DEFAULT 0,
    ended_reason  text,                            -- 'user' | 'quota' | 'error'
    started_at    timestamptz NOT NULL DEFAULT now(),
    ended_at      timestamptz
);
CREATE INDEX ix_sessions_user ON sessions (user_id, started_at);

CREATE TABLE messages (
    id          uuid PRIMARY KEY,
    session_id  uuid NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        text NOT NULL,                     -- 'user' | 'tutor'
    text        text,
    furigana    text,
    seq         integer NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_messages_session ON messages (session_id, seq);

CREATE TABLE feedback (
    id          uuid PRIMARY KEY,
    session_id  uuid NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    errors      jsonb NOT NULL DEFAULT '[]',       -- [{id, span, wrong, correct, note}]
    suggestions jsonb NOT NULL DEFAULT '[]',
    underused_words jsonb NOT NULL DEFAULT '[]',
    minted_card_ids uuid[] NOT NULL DEFAULT '{}',
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE drill_sets (
    id               uuid PRIMARY KEY,
    user_id          uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    grammar_point_id uuid REFERENCES grammar_points(id) ON DELETE SET NULL,
    style            text NOT NULL DEFAULT 'ujian',
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE drill_items (
    id            uuid PRIMARY KEY,
    drill_set_id  uuid NOT NULL REFERENCES drill_sets(id) ON DELETE CASCADE,
    type          drill_type NOT NULL,
    prompt        text NOT NULL,
    choices       jsonb,                            -- mcq only
    answer        text,                             -- expected (nullable for free_text)
    lesson        integer,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_drill_items_set ON drill_items (drill_set_id);
```

---

## 7b. Exam practice (spec 005)

Per-user runtime for the gated N5 mock exam. Shared content (the bank) is not stored here: each
session keeps a copy of the items it served, **with keys**, so grading never changes when the
bank does. Keys never leave the server before an item is answered (practice) or submitted.

```sql
CREATE TABLE exam_sessions (                     -- 0063
    id            uuid PRIMARY KEY,
    user_id       uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode          text NOT NULL,                     -- 'simulation' | 'practice'
    scope         text,                              -- practice: section | mondai | 'review'
    set_version   text NOT NULL,                     -- curated set, e.g. 'n5-a-1'
    items         jsonb NOT NULL,                    -- [ExamItem] with keys (server-only)
    sections      jsonb NOT NULL,                    -- [{n,id,title,minutes,state,deadline,closed_at}]
    shortfall     jsonb NOT NULL DEFAULT '[]',       -- [{mondai,wanted,served}]
    status        text NOT NULL DEFAULT 'open',      -- 'open' | 'submitted'
    scores        jsonb,                             -- ExamResult summary once submitted
    created_at    timestamptz NOT NULL DEFAULT now(),
    submitted_at  timestamptz
);
CREATE INDEX ix_exam_sessions_user_time ON exam_sessions (user_id, created_at DESC);

CREATE TABLE exam_answers (                      -- 0064
    id           uuid PRIMARY KEY,
    session_id   uuid NOT NULL REFERENCES exam_sessions(id) ON DELETE CASCADE,
    user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_index   integer NOT NULL,
    item_id      text NOT NULL,                      -- bank id: 'a-moji_1-01' | 'v:<vocab>:yomi' | 'x:<exercise>'
    mondai       text NOT NULL,
    mode         text NOT NULL,                      -- copied from the session (prediction weight)
    choice       integer,                            -- NULL = left blank (written at submit)
    correct      boolean NOT NULL,
    answered_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (session_id, item_index)
);
CREATE INDEX ix_exam_answers_user_time ON exam_answers (user_id, answered_at DESC);
CREATE INDEX ix_exam_answers_user_item ON exam_answers (user_id, item_id);
```

---

## 8. Index summary (the hot queries)

| Query | Index |
|-------|-------|
| Due-card queue per user | `ix_cards_user_due (user_id, due) WHERE NOT suspended` |
| Quota check / metering | PK `usage_daily(user_id, day)` |
| Admin cost panel range | `ix_usage_daily_day (day)` |
| Grammar list by lesson | `ix_grammar_lesson` |
| Source dedupe / re-ingest | `uq_sources_owner_filehash` |
| Sync idempotency | `uq_review_logs_client` |
| Card dedupe per content | `uq_cards_user_{kanji,vocab,grammar}` |
| Session history | `ix_sessions_user (user_id, started_at)` |
| Merge-back / evidence scroll | `ix_chunks_source_id (source_id, lang, page, chunk_index)` |
| Chapter merge-back | `ix_chunks_lesson (lesson, lang)` |
| Exam history, prediction, review list | `ix_exam_sessions_user_time`, `ix_exam_answers_user_time`, `ix_exam_answers_user_item` |

---

## 9. Migration strategy (Alembic)

- **Tooling:** Alembic with async engine; `migrations/env.py` imports `Base.metadata` from
  `app/db/base.py` so `--autogenerate` sees all models.
- **Policy:** every schema change is a reviewed migration; **no** `create_all()` in prod.
  Enums and partial indexes are written by hand when autogenerate misses them.
- **Forward-only + safe:** additive first (add nullable col → backfill → set NOT NULL in a
  later migration). Avoid long locks; create indexes `CONCURRENTLY` outside a transaction
  for large tables.
- **Seed migration:** a data migration loads `allowed_emails`/`admin_emails` from env and
  inserts the owner's `users`+`quotas` row so the first deploy has an admin.
- **Naming:** `NNNN_short_description` (e.g. `0001_init`, `0002_drills`, `0003_refdata`).
- **Down migrations** provided for dev; in prod we roll forward.

```bash
alembic revision --autogenerate -m "init"
alembic upgrade head          # run on deploy (Cloud Run Job pre-step or release stage)
```

---

## 10. Data dictionary cross-refs

- ORM models + Pydantic DTOs: [`03-domain-models.md`](06-orm-models.md)
- Vector store (`chunks`, the `evidence_chunk_id` target): [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md)
- FSRS `fsrs_state` shape + sync: [`09-srs-fsrs.md`](24-srs-fsrs-service.md)
- Quota semantics: [`/05-security-auth-quota.md`](12-security-and-quota.md)

> Next: [`03-domain-models.md`](06-orm-models.md).
