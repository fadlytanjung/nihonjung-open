# NihonJung — Japanese Tutor PWA (Spec Pack)

> A private, RAG-grounded Japanese learning PWA built on **your own Japanese materials**
> (internally **N4 + N5** source materials), shared with **internal testers** via Google login.
>
> **Product positioning (user-facing):** present NihonJung as a practical **"Japanese
> companion for travel, work & life in Japan"** — never surface a JLPT level (N4/N5) in the
> UI. JLPT is **internal-only** metadata (the `jlpt` field on sources/content) used for
> grounding/filtering, not a label shown to users. Taglines, mascot copy, the manifest, and
> rank names all use global, level-free language.
> Priority: **Lessons (F15)** + **Kanji**, then the remaining **AI Tutor (F1)** slice.
> **Grammar/reading** and **post-session card minting** are covered by the lesson bank — see
> [`02-features.md`](02-features.md) §Product scope decisions. One focused MVP before **September 2026**.

## Why this exists

You have the materials and the engineering skills; what's missing is a tool that consolidates *your* N4 content and drills the things that actually move the needle before you move to Japan. Generic apps reset your progress and aren't tunable. This is a small, accurate, personal app you also let a few testers validate.

## Documentation layout (two tiers)

This `docs/` folder is the **vision tier** — the five high-level documents below. The
**build tier** (detailed, code-heavy technical specs) lives next to the code it governs:

```
docs/              ← vision tier (this folder) — 00..05
  00-overview.md            this file: vision + the documentation map
  01-architecture.md        high-level architecture, stores, auth, scalability
  02-features.md            feature catalog (F1..F15) + acceptance criteria
  03-story-plan.md          epics, user stories, end-to-end flows
  04-resources.md           timeline, cost model, tech BOM, risks
  05-linkedin-post.md       build showcase copy (marketing; not SDD input)
backend/docs/      ← build tier — FastAPI service + ingestion + shared infra
  00..44  (index: backend/docs/00-overview.md) — incl. 38–42 learning content, 44 plans (deferred)
frontend/docs/     ← build tier — React PWA
  00..34  (index: frontend/docs/00-overview.md) — incl. 31–32 lessons, 33–34 admin
```

> **Why split this way:** keeping each pillar's detailed specs *inside* `backend/` and
> `frontend/` (not a third pile in `docs/`) keeps every technical doc next to the code it
> describes. `docs/` stays the small, stable "what & why"; the pillars hold the "exactly how".

### The five vision documents

| # | Document | What it answers |
|---|----------|-----------------|
| 01 | [`01-architecture.md`](01-architecture.md) | Architecture, Postgres + pgvector (Qdrant retired, ADR-018), multi-user auth, quotas, multilingual, scalability, diagrams |
| 02 | [`02-features.md`](02-features.md) | Feature catalog (speaking-first, + F14 translator), priorities, acceptance criteria |
| 03 | [`03-story-plan.md`](03-story-plan.md) | Epics, user stories, end-to-end flows |
| 04 | [`04-resources.md`](04-resources.md) | Timeline to September, cost model (<$200/mo), tech BOM, risks |

### Build-tier indexes (start here to implement)

| Pillar | Index | Covers |
|--------|-------|--------|
| **Backend** | [`backend/docs/00-overview.md`](../backend/docs/00-overview.md) | Architecture & runtime, data, schema, API contract, auth/quota, REST, voice + **translator** WS, ingestion, RAG, SRS, providers, env, **containerization**, **CI/CD (`cloudbuild.yaml`)**, observability, testing |
| **Frontend** | [`frontend/docs/00-overview.md`](../frontend/docs/00-overview.md) | App architecture, design system, state, API/WS clients, auth, PWA/offline, i18n, every feature UI, **build/containerization/CI**, testing, a11y/perf |

### SDD workflow (specs before code)

```mermaid
flowchart LR
    A[Vision docs - this folder] --> B[Build spec a slice<br/>schema + contract + AC]
    B --> C[Deep-research refine<br/>resolve to-verify items]
    C --> D[Write failing tests from AC]
    D --> E[Implement to green]
    E --> F[Verify vs AC + update doc status]
    F -->|next slice| B
```

The build-tier docs are the single source of truth. The API contract
([`backend/docs/10-api-contract.md`](../backend/docs/10-api-contract.md)) is the FE/BE boundary —
neither side invents fields. Every acceptance criterion (`F1`…`F14`, stories `0-1`…`6-1`)
maps to a named test. Each build doc carries an **"Open questions / to verify"** section for
the deep-research refinement pass. Implementation guardrails live in `CLAUDE.md` (root +
`backend/` + `frontend/`), authored last.

## Design principles

1. **Accuracy over cost.** Use **Gemini 3.x** (3 Flash workhorse, 3 Pro for hard reasoning) — pay more for reliable, token-efficient answers. Everything is grounded in your materials via RAG; the LLM explains, never invents curriculum.
2. **Right store for the job.** **Postgres** holds vectors too (pgvector `chunks`, ADR-018 — Qdrant Cloud's free cluster was deleted for inactivity in 2026-10; at personal scale one durable store beats two). **Postgres** is the system of record (users, quotas, SRS, sessions), joined by `source_id`.
3. **Safe to share.** **Google login** with an email allowlist + roles, and **per-user audio/token quotas** (DB-stored, server-enforced) so testers can't burn your budget.
4. **Lessons-first grammar & reading.** **F15** (pre-generated exercise bank + lesson player) is
   the grammar and reading surface — not a separate RAG Q&A tab or furigana reader. The only
   major learner slice still open is **AI Tutor (F1)** for spoken practice.
5. **Multilingual + scalable.** UI and glosses in **ID/EN**, cross-lingual retrieval, stateless Cloud Run autoscale, pooled DB connections, exact pgvector search (HNSW when the corpus grows).
6. **Offline-tolerant.** SRS reviews work offline (IndexedDB), syncing on reconnect.

## The stack at a glance

```mermaid
flowchart LR
    users([You + testers]) -->|Google login| PWA[PWA<br/>React + Vite · i18n ID/EN]
    PWA -->|REST / WS| API[Cloud Run API<br/>auth + quota guard]
    API --> PG[(Postgres<br/>users · quotas · SRS · sessions)]
    API --> QD[("pgvector chunks in Postgres<br/>vectors + doc metadata")]
    API --> Gemini[Gemini 3.x<br/>Flash · Pro · Embedding · Live]
    Ingest[Ingestion Job] --> QD
    Ingest --> PG
    Materials[(Your PDFs<br/>+ slides)] --> Ingest
    Ingest --> Gemini
```

## MVP scope (one build, impact-ordered)

**Shipped or in progress:** ingestion + **Lessons (F15)**, **Kanji** (SRS + spoken-reading drill),
**Translator (F14)**, backbone (auth, quotas, admin console, dashboard).

**Remaining learner feature:** **AI Tutor (F1)** — grounded voice conversation for spoken
practice (route `/speaking`; quota-bound). User-facing label **AI Tutor** — not a separate
"grammar tutor" or "reader" tab.

**Explicitly not building** (superseded by F15 or cut — do not implement in SDD):
- **F7** RAG grammar Q&A with citations
- **F8** furigana reader (smart ruby + tap-to-define)
- **F2** post-session speaking feedback → auto SRS cards

Handwriting input, on-the-go OCR, listening dictation, and Anki export are explicitly post-MVP.

## Cost posture

Recommended config ≈ **$87/mo** (you + ~8 testers, vectors in Postgres, Gemini 3 Flash). Reliability-max with Gemini 3 Pro ≈ **$130–150/mo**. Worst-case voice spend is *bounded by the per-user quotas you set* — see [`04-resources.md`](04-resources.md) §3.
