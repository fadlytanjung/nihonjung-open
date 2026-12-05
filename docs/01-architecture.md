# 01 — System Architecture

**Project:** NihonJung — Japanese Tutor PWA (personal + internal testers)
**Cloud:** GCP (Cloud Run serverless) · Postgres (Supabase/Neon) · ~~Qdrant Cloud~~ **pgvector in Postgres** (vectors, ADR-018)
**Models:** Google Gemini **3.x** (accuracy-first), Gemini Live native audio (voice)
**Auth:** Google login (OAuth) · multi-user with per-user audio/token quotas
**Languages:** content in Japanese; UI + glosses in **Indonesian & English**
**Target:** one focused MVP covering speaking + Kanji + grammar/reading, before September 2026

> **Update 2026-10 (ADR-018):** the vector store moved from Qdrant Cloud into Postgres
> (pgvector table `chunks`) after the Qdrant free cluster was deleted for inactivity. Qdrant
> mentions below are the original vision; the normative design is
> [`backend/docs/09-vector-store-pgvector.md`](../backend/docs/09-vector-store-pgvector.md).

---

## 1. Architecture goals & constraints

| Goal | Decision |
|------|----------|
| Minimal ops | Serverless only — Cloud Run services + Cloud Run Jobs. No GKE/VM. |
| **Vector quality & metadata** | **Qdrant Cloud** for embeddings + rich payload (document tracking: file, page, lesson, owner, language). Better ANN performance + filtering than pgvector at scale. |
| **Multi-user (learners)** | **Google OAuth** sign-in, email allowlist, roles (`admin`/`learner`). |
| **Cost safety with many users** | **Per-user daily audio + token quotas** stored in DB, enforced server-side before each Live/LLM call. |
| **Multilingual** | Japanese target content; UI i18n (ID/EN); cross-lingual retrieval; cached ID/EN glosses. |
| **Accuracy over raw cost** | Gemini **3 Flash** as workhorse, **3 Pro** for hard reasoning, **3.1 Flash-Lite** for cheap structured tasks. Pay more where reliability matters. |
| Scalable | Stateless Cloud Run autoscale; pooled DB connections; Qdrant collection with payload indexes + quantization; clean Postgres/Qdrant separation. |
| Offline tolerance | PWA + IndexedDB for SRS + downloaded readings. |

### Explicit non-goals
- No GKE/Kubernetes, no self-hosted vector VM (use Qdrant **Cloud** managed).
- No custom STT/TTS training — Google Cloud Speech-to-Text v2 + Text-to-Speech Chirp 3 HD, stock voices (ADR-019).
- No public open signup — invite/allowlist only.

---

## 2. C4 Level 1 — System context

```mermaid
flowchart TB
    you([You — admin])
    testers([Internal testers])

    subgraph sys[NihonJung]
        pwa[PWA client]
        api[Backend API + quota guard]
        pg[(Postgres<br/>users, SRS, quotas, decks)]
        qd[(Qdrant Cloud<br/>vectors + doc metadata)]
        job[Ingestion Job]
    end

    google[Google OAuth]
    gemini[Gemini 3.x<br/>Flash/Pro · Embedding · Live audio]
    refdata[(Open data<br/>KANJIDIC2 · JMdict · JmdictFurigana · kanjium)]
    materials[(Your materials<br/>CETTA / Minna PDFs, slides, exams)]

    you --> pwa
    testers --> pwa
    pwa -->|Google login| google
    pwa <-->|REST + WebSocket| api
    api --> pg
    api --> qd
    api -->|prompt/embed/voice| gemini
    job --> qd
    job --> pg
    job -->|parse + enrich| gemini
    materials --> job
    refdata --> job
```

---

## 3. C4 Level 2 — Container / deployment view

```mermaid
flowchart TB
    subgraph client[Client device]
        pwa["PWA (React + Vite + TS)<br/>i18n ID/EN · IndexedDB · MediaRecorder"]
    end

    subgraph gcp[GCP project]
        host["Static hosting<br/>Firebase Hosting / Cloudflare Pages (free)"]
        run["Cloud Run: api (FastAPI)<br/>auth middleware + quota guard · scales 0..N"]
        runjob["Cloud Run Job: ingest<br/>batch, manual/triggered"]
        secret["Secret Manager<br/>Gemini key · Qdrant key · DB URL · OAuth secret"]
        gcs["Cloud Storage<br/>raw PDFs + extracted assets"]
    end

    subgraph data[Managed data]
        pgb["Postgres + connection pooler<br/>Supabase (Auth+Storage) or Neon"]
        qdc["Qdrant Cloud cluster<br/>collection: nihonjung_materials"]
    end

    subgraph ext[External APIs]
        g3f[Gemini 3 Flash]
        g3p[Gemini 3 Pro]
        gfl[Gemini 3.1 Flash-Lite]
        gemb[gemini-embedding-001 - multilingual]
        glive[Gemini Live native audio]
        oauth[Google OAuth]
        llama["LlamaParse (fallback parser)"]
        gspeech["Google Cloud Speech (STT v2 + TTS Chirp 3 HD)"]
    end

    pwa -->|HTTPS| host
    pwa -->|login| oauth
    pwa -->|REST| run
    pwa <-->|WebSocket audio| run
    run --> pgb
    run --> qdc
    run --> secret
    run --> g3f
    run --> g3p
    run --> gfl
    run --> gemb
    run <-->|proxy stream| glive
    run <-->|STT stream, TTS| gspeech
    runjob --> gcs
    runjob --> qdc
    runjob --> pgb
    runjob --> g3f
    runjob --> gemb
    runjob -. fallback .-> llama
```

---

## 4. Data storage strategy — what lives where

This is the core of "how we store the vector DB etc." We split by access pattern:

```mermaid
flowchart LR
    subgraph Q[Qdrant Cloud - similarity + filtered search]
        q1[chunk vector]
        q2["payload: source_id, file_name, page,<br/>lesson, grammar_points, lang,<br/>content_type, owner_id, visibility, jlpt"]
    end
    subgraph P[Postgres - relational, transactional, auth]
        p1[users + roles + quotas]
        p2[usage_daily counters]
        p3[decks / cards / FSRS state]
        p4[grammar_points / vocab / kanji]
        p5[sessions / messages / feedback]
        p6[source registry - canonical doc record]
    end
    p6 -. source_id link .- q2
    p4 -. card -> chunk evidence .- q1
```

**Rule of thumb:**
- **Qdrant** = anything you search *by meaning* (chunk text + embedding) plus the **payload metadata needed to filter and trace documents** (which file, page, lesson, language, owner, visibility). Qdrant payloads are first-class — you can store full file-tracking info and filter on it.
- **Postgres** = anything you query *by key/relation/transaction*: users, quotas, SRS scheduling state, decks, sessions, the canonical `source` registry. The `source_id` is the join key between the two stores.

> Why not keep vectors in Postgres (pgvector)? At multi-user scale with heavy metadata filtering, Qdrant's HNSW + payload indexes + quantization give better recall/latency and operational headroom, and Qdrant Cloud's free tier (~250k vectors @768d) already covers the MVP corpus. Postgres stays the system of record; Qdrant is the search engine.

---

## 5. Qdrant collection design & scalability

### Collection `nihonjung_materials`
- **Vectors:** `gemini-embedding-001`, Matryoshka (MRL) dimension **1536** (accuracy/cost balance; can go 3072 for max accuracy or 768 to save RAM). Cosine distance.
- **HNSW:** `m=16`, `ef_construct=128`; `ef` tuned at query time for recall.
- **Quantization:** scalar (int8) quantization with originals on disk → ~4× RAM reduction, keeps recall high. This is what makes a large multilingual corpus fit a small/free cluster.
- **Payload indexes** on `lesson`, `grammar_points` (keyword), `lang`, `content_type`, `owner_id`, `visibility` → fast pre-filtered ANN.

### Payload schema (document tracking)
```json
{
  "source_id": "uuid",
  "file_name": "Minna_Bab46.pdf",
  "file_hash": "sha256...",
  "page": 305,
  "lesson": 46,
  "grammar_points": ["そうです(伝聞)", "ようです"],
  "content_type": "explanation|example|exercise|dialogue",
  "lang": "ja",
  "gloss_lang": ["id", "en"],
  "jlpt": "N4",
  "owner_id": "uuid",
  "visibility": "shared|private",
  "ingested_at": "2026-06-..."
}
```

### Scaling path
```mermaid
flowchart LR
    A[MVP<br/>free 1GB cluster<br/>~250k vec @768d] --> B[Growth<br/>paid cluster 2-4GB RAM<br/>int8 quantization]
    B --> C[Heavy<br/>sharding + replication<br/>Qdrant Cloud HA]
    C --> D[Enterprise<br/>Hybrid Cloud on GCP]
```
- **Multi-tenant**: testers mostly share *your* corpus (`visibility=shared`); any private uploads filtered by `owner_id`. One collection + payload filter scales to many users without per-user collections.
- **Replication/sharding** are config flags on Qdrant Cloud paid tiers when you outgrow a single node — no re-architecture.

---

## 6. Multilingual design (ID / EN)

```mermaid
flowchart TD
    subgraph Ingest
        J[JP source text] --> E[Embed once - multilingual model]
        J --> GID[ID gloss from materials]
        J --> GEN[EN gloss - generated by Gemini, cached]
    end
    subgraph Query
        U[User asks in ID / EN / JP] --> QE[Embed query - same model]
        QE --> R[Cross-lingual retrieve JP chunks from Qdrant]
        R --> ANS[Answer in user's UI language]
    end
```

- **One embedding space.** `gemini-embedding-001` is multilingual, so a query in Indonesian or English retrieves the relevant **Japanese** chunk (cross-lingual retrieval) — no need to translate the corpus or duplicate vectors per language.
- **UI i18n.** React + `i18next` with `id` and `en` locale bundles; user picks language in settings (default from browser). Easy to add more locales later.
- **Glosses.** Indonesian glosses come straight from your bilingual materials; English glosses are generated once via Gemini and **cached in Postgres** (`vocab.gloss_en`, `grammar_points.explanation_en`) so they aren't re-generated per request.
- **Answer language.** The tutor answers in the user's chosen explanation language while keeping Japanese examples intact (furigana always available).

---

## 7. Ingestion & enrichment pipeline

Your PDFs are bilingual (JP+ID) with **furigana ruby**, tables, and exercise structures. Scraped ruby garbles (`変へん`), so we parse with a layout-aware model and **regenerate** readings deterministically.

```mermaid
flowchart TD
    A[Raw file in GCS] --> B{Layout complex?}
    B -->|standard| C1[Parse: Gemini 3 Flash multimodal → structured markdown]
    B -->|dense tables| C2[LlamaParse fallback]
    C1 --> D[Normalize text + strip broken ruby]
    C2 --> D
    D --> E[Morphology: fugashi/MeCab or SudachiPy]
    E --> F[Regenerate furigana: kuroshiro + JmdictFurigana]
    F --> G[Structured extract via Gemini 3 Flash<br/>→ vocab, kanji, grammar points, examples, exercises]
    G --> H[Enrich: KANJIDIC2 readings/strokes · JMdict senses · kanjium pitch · JLPT · EN gloss]
    H --> I[Chunk by lesson + grammar point ~300-600 tokens]
    I --> J[Embed: gemini-embedding-001 - 1536d]
    J --> K[Upsert vectors + payload → Qdrant]
    H --> L[Upsert rows → Postgres - sources, kanji, vocab, grammar, mnemonics]
```

- **Idempotent**: keyed by `file_hash` + chunk hash; re-ingesting won't duplicate in Qdrant or Postgres.
- **Two outputs per source**: searchable chunks (Qdrant) + structured rows (Postgres) feeding SRS, drills, mnemonics.
- Runs as a **Cloud Run Job** (batch), never in the request path.

---

## 8. RAG query flow (grammar/reading tutor)

```mermaid
sequenceDiagram
    participant U as PWA
    participant A as API - quota guard
    participant E as Gemini Embedding
    participant Q as Qdrant Cloud
    participant G as Gemini 3 Flash

    U->>A: question (ID/EN/JP) + optional lesson filter
    A->>A: check user token quota
    A->>E: embed query (multilingual)
    E-->>A: vector
    A->>Q: search with payload filter<br/>(lesson, grammar_point, visibility, owner)
    Q-->>A: top-k JP chunks + doc metadata
    A->>G: grounded generate (answer in UI language)
    G-->>A: answer + lesson/page citations
    A->>A: record token usage
    A-->>U: answer + furigana + source chips (file/page)
```

- **Filtered ANN** in Qdrant (pre-filter on payload) is far more precise for grammar queries than unfiltered vector search.
- **Grounding contract**: answer only from retrieved chunks; cite file + page + lesson; say "not in your materials" otherwise.
- **Model**: Gemini **3 Flash** for explanations; **3 Pro** when the user asks for deep contrastive grammar reasoning; **3.1 Flash-Lite** for classification/furigana checks.

---

## 9. Voice / speaking flow + quota enforcement (primary feature)

```mermaid
sequenceDiagram
    participant U as PWA - mic
    participant A as API - quota guard
    participant DB as Postgres
    participant L as Gemini Live native audio

    U->>A: open WS, choose scenario
    A->>DB: read user quota (daily_audio_limit_seconds, used today)
    alt over limit
        A-->>U: refuse + "daily speaking limit reached"
    else within limit
        A->>DB: load scenario vocab/grammar + weak points
        A->>L: open Live session (grounded tutor persona, ID/EN scaffolding allowed)
        loop conversation (server meters elapsed audio seconds)
            U-->>A: mic audio
            A-->>L: forward
            L-->>A: audio reply + transcript
            A-->>U: play + transcript (furigana)
            A->>DB: increment audio_seconds_used, if cap hit → graceful stop
        end
        U->>A: end
        A->>L: structured feedback (errors, better phrasings, words used)
        L-->>A: JSON
        A->>DB: save transcript + feedback + auto-create review cards
        A-->>U: summary + "add cards to SRS?"
    end
```

- **Quota guard is mandatory and server-side**: the API checks `daily_audio_limit_seconds` *before* opening the Live socket and **meters elapsed audio**, gracefully closing the session when the cap is hit. Limits are plain DB columns you can hard-code/edit per user (`admin` higher, `tester` lower).
- **Single model** does STT+reasoning+TTS (lowest latency/cost). Japanese supported; Live native audio model (upgrades to 3.x Live when GA).
- **Closed loop**: session errors → auto-minted SRS cards (speaking feeds Kanji/grammar retention).

---

## 10. Auth & multi-user

```mermaid
flowchart LR
    U[User] -->|Sign in with Google| OA[Google OAuth]
    OA --> CB[API /auth/callback]
    CB --> AL{email in allowlist?}
    AL -->|no| DENY[403 - request access]
    AL -->|yes| UP[upsert user + role + default quotas]
    UP --> JWT[issue session JWT]
    JWT --> APP[PWA authenticated]
```

- **Provider**: Google OAuth. If on Supabase, use Supabase Auth's Google provider (least code); on Neon, use Auth.js/Firebase Auth. JWT carries `user_id` + `role`.
- **Allowlist**: `allowed_emails` table (or domain) gates testers; new users land as `learner` with conservative default quotas.
- **Roles**: `admin` (you — high/no caps, ingestion access) vs `tester` (capped audio/tokens, read shared corpus).

---

## 11. Quota / rate-limit subsystem

```mermaid
erDiagram
    USERS ||--|| QUOTAS : has
    USERS ||--o{ USAGE_DAILY : accrues
    USERS {
        uuid id
        text email
        text role
        text ui_lang
        timestamptz created_at
    }
    QUOTAS {
        uuid user_id
        int daily_audio_limit_seconds
        int daily_token_limit
        int monthly_audio_limit_seconds
        bool enabled
    }
    USAGE_DAILY {
        uuid user_id
        date day
        int audio_seconds_used
        int input_tokens_used
        int output_tokens_used
        numeric est_cost_usd
    }
```

- **Defaults (hard-coded in DB, editable):** e.g. tester `daily_audio_limit_seconds = 600` (10 min), `daily_token_limit = 200000`; admin much higher or unlimited.
- **Enforcement**: middleware reads `QUOTAS` + today's `USAGE_DAILY`, rejects/streams-stops when exceeded, and writes back usage + estimated cost after every call.
- **Reset**: daily counters keyed by `day`; a monthly cap also supported.
- This is the main defense against testers burning your token budget.

---

## 12. Gemini 3.x model strategy (accuracy-first)

| Path | Model | Why |
|------|-------|-----|
| RAG answers, grammar explain, feedback synthesis | **Gemini 3 Flash** ($0.50/$3) | Strong reasoning, multilingual, token-efficient workhorse |
| Hard contrastive grammar / nuanced correction | **Gemini 3 Pro** ($2/$12) | Reserve for depth; higher reliability where it matters |
| Furigana validation, classification, tagging | **Gemini 3.1 Flash-Lite** (cheap) | High-volume cheap structured tasks |
| Embeddings | **gemini-embedding-001** ($0.15, multilingual) | Cross-lingual retrieval, MRL dims |
| Voice | **Gemini Live native audio** | Real-time STT+LLM+TTS in one stream |

> Token-efficiency note: 3.x models typically resolve a task in fewer tokens/retries than older tiers, so "more expensive per token" often nets out similar or cheaper per *successful* answer — and more reliable, which is your stated priority.

---

## 13. SRS + Kanji mnemonics

```mermaid
stateDiagram-v2
    [*] --> New
    New --> Learning
    Learning --> Review
    Review --> Review: rated
    Review --> Relearning: lapse
    Relearning --> Review
    Review --> [*]: known
```

- **FSRS** scheduling (`py-fsrs` server, `ts-fsrs` client) — beats SM-2, ~20–30% fewer reviews.
- **Kanji card** holds: glyph, on/kun, meaning (ID/EN), strokes, JLPT, pitch, **a generated mnemonic** (radical-based story via Gemini, stored on the card), and a **lesson example sentence**.
- **Speaking on Kanji cards (you asked for this):** an "say the reading aloud" mode — TTS prompts, you speak, lightweight STT checks the reading. Reuses the voice stack, ties Kanji recall to pronunciation.
- Card *content* from materials + open dictionaries; *scheduling state* in Postgres, mirrored to IndexedDB for offline review.

---

## 14. Data model (Postgres, ER)

> **Lessons bank (F15, 2026-06):** `chapters` → `exercises` (+ `generation_runs`, `exercise_attempts`,
> `exercise_feedback`, `lesson_progress`) in Postgres; chapter markdown reconstructed from Qdrant via
> merge-back ([`backend/docs/38`](../backend/docs/38-learning-content-model.md)–[`42`](../backend/docs/42-lessons-delivery-api.md)).
> Learner role is **`learner`** (renamed from `tester`).

```mermaid
erDiagram
    USERS ||--o{ SESSION : runs
    USERS ||--o{ CARD : owns
    SOURCE ||--o{ EXERCISE : has
    SOURCE {
        uuid id
        text file_name
        text file_hash
        int lesson
        text owner_id
        text visibility
        timestamptz ingested_at
    }
    GRAMMAR_POINT ||--o{ DRILL : generates
    GRAMMAR_POINT {
        uuid id
        text name
        int lesson
        text explanation_id
        text explanation_en
        text jlpt
    }
    KANJI ||--o{ CARD : seeds
    KANJI {
        text char PK
        array on_yomi
        array kun_yomi
        text meaning_id
        text meaning_en
        int strokes
        text jlpt
        text pitch
        text mnemonic
    }
    VOCAB ||--o{ CARD : seeds
    VOCAB {
        uuid id
        text surface
        text reading
        text gloss_id
        text gloss_en
        int lesson
    }
    CARD {
        uuid id
        uuid user_id
        text card_type
        uuid ref_id
        jsonb fsrs_state
        timestamptz due
        timestamptz updated_at
    }
    SESSION ||--o{ MESSAGE : contains
    SESSION ||--o{ FEEDBACK : produces
    SESSION {
        uuid id
        uuid user_id
        text mode
        int lesson
        int audio_seconds
        timestamptz started_at
    }
    FEEDBACK {
        uuid id
        uuid session_id
        jsonb errors
        jsonb suggestions
    }
    CARD ||--o{ REVIEW_LOG : logs
    REVIEW_LOG {
        uuid id
        uuid card_id
        int rating
        timestamptz reviewed_at
    }
```

(Plus `USERS`/`QUOTAS`/`USAGE_DAILY` from §11.) Vectors + doc-tracking payload live in **Qdrant** (§5), joined to Postgres via `source_id`.

---

## 15. Scalability summary

- **Stateless API** on Cloud Run → autoscales 0→N with concurrency; no session affinity needed (state in Postgres/Qdrant).
- **DB connections**: use the **Supabase/Neon pooler (PgBouncer, transaction mode)** — serverless functions open many short-lived connections, so pooling is essential to avoid exhausting Postgres.
- **Qdrant**: single collection + payload indexes + int8 quantization handles the corpus; scale via cluster RAM, then sharding/replication on paid tiers (config, not rewrite).
- **Quotas** keep per-user load (and cost) bounded regardless of tester count.
- **Caching**: cache embeddings of repeated queries and generated EN glosses; cache scenario system prompts.
- **Hosting/CDN**: static PWA on global CDN; API region close to users (e.g. `asia-northeast1` Tokyo after relocation).

---

## 16. Security & ops

- **Auth**: Google OAuth + email allowlist; JWT with role. No public signup.
- **Keys**: Gemini + Qdrant keys only in Cloud Run via Secret Manager; never in the browser (voice proxied).
- **Quotas + budget alerts**: per-user caps (§11) + GCP budget alerts ($100/$175); global soft daily token ceiling.
- **Isolation**: `owner_id`/`visibility` payload filters keep any private tester uploads separate; shared corpus read-only to testers.
- **Backups**: managed Postgres daily backups + periodic `pg_dump` to GCS; Qdrant Cloud snapshots.
- **Observability**: Cloud Run logs + `usage_daily` powering an admin cost/usage panel.

---

## 17. Tech stack summary

| Layer | Choice |
|-------|--------|
| Frontend | React + Vite + TS, Tailwind, `vite-plugin-pwa`, `i18next` (ID/EN), `idb` |
| Auth | Google OAuth (Supabase Auth provider or Auth.js/Firebase) |
| Backend | FastAPI on Cloud Run + Cloud Run Job; quota middleware |
| Vectors | **Qdrant Cloud** (collection `nihonjung_materials`, int8 quant, payload indexes) |
| Relational | Postgres (Supabase Pro or Neon) + pooler |
| Embeddings | `gemini-embedding-001` (multilingual, 1536d MRL) |
| Chat/RAG | Gemini **3 Flash** / **3 Pro** / **3.1 Flash-Lite** |
| Voice | Google Cloud STT v2 (`chirp_2`) + TTS Chirp 3 HD behind our proxy (ADR-019) |
| Parsing | Gemini 3 Flash multimodal + LlamaParse fallback |
| SRS | FSRS (`py-fsrs` + `ts-fsrs`) |
| NLP | fugashi/SudachiPy + kuroshiro + JmdictFurigana |
| Reference data | KANJIDIC2, JMdict, kanjium |
| Hosting | Firebase Hosting / Cloudflare Pages |
| Secrets/Monitoring | Secret Manager + Cloud Run logs + usage table |

> Features in [`02-features.md`](02-features.md), flows in [`03-story-plan.md`](03-story-plan.md), timeline + cost in [`04-resources.md`](04-resources.md).
