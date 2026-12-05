# backend/00 — Backend Overview & Index

> The **api service** + **ingestion job** for NihonJung: FastAPI on Python 3.12, one
> container image with two entrypoints (ADR-003), deployed to Cloud Run in
> **`asia-southeast1` (Singapore)** (ADR-012). This folder is the backend **build tier** —
> code-heavy, implementable specs. Vision lives in [`../../docs`](../../docs/00-overview.md).

---

## 1. Responsibilities

```mermaid
flowchart TB
    subgraph api[api service - Cloud Run]
        auth[Auth + session]
        quota[Quota guard + usage writer]
        lessons[Lessons F15 - path, player, generation]
        kanji[Kanji SRS / FSRS + rich review]
        trans[Translator WS - F14]
        stt[STT proxy - one-shot + realtime]
        notif[Notifications bus + WS]
        admin[Admin + dashboard]
        tutor[AI Tutor F1 - next, docs 47-48]
    end
    subgraph job[ingest job - Cloud Run Job]
        parse[parse → enrich → chunk → embed → upsert]
    end
    api --> PG[("Postgres + pgvector")]
    api --> GEM[Gemini / Live]
    job --> PG
    job --> GCS[(GCS)]
    job --> GEM
```

Boundaries: the api never runs ingestion in the request path; the job never serves HTTP;
the browser never holds a provider key (voice + translator are proxied, ADR-004).

---

## 2. Document index — `backend/docs/`

> **Doc** column = spec-writing status: ✅ written · 🟡 drafting · ⬜ planned.
> **Code** column = implementation status (added once we began building the ingestion+RAG
> slice): 🟢 implemented · 🟡 partial · 📝 spec-only (no code yet). Per-doc detail and the
> exact code paths are in [§2.1](#21-implementation-status--code-vs-spec). **Shared
> infra/contract docs live here** (backend owns them; frontend references them).

### Foundations & architecture
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 00 | [`00-overview.md`](00-overview.md) — this index | ✅ | — |
| 01 | [`01-architecture-and-runtime.md`](01-architecture-and-runtime.md) — C4, runtime, request lifecycle, flows (incl. F14) | ✅ | 🟡 |
| 02 | [`02-tech-stack-and-decisions.md`](02-tech-stack-and-decisions.md) — pinned versions + ADR-001…017 | ✅ | 🟢 |
| 03 | [`03-project-structure.md`](03-project-structure.md) — tree, app factory, DI, Dockerfile pointer | ✅ | 🟢 |
| 04 | [`04-data-architecture.md`](04-data-architecture.md) — entity catalog, lifecycle (vectors now in PG, ADR-018) | ✅ | 🟡 |

### Data & persistence
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 05 | [`05-database-schema.md`](05-database-schema.md) — full Postgres DDL + migrations | ✅ | 🟢 |
| 06 | [`06-orm-models.md`](06-orm-models.md) — SQLAlchemy 2.0 async models | ✅ | 🟡 |
| 07 | [`07-pydantic-schemas.md`](07-pydantic-schemas.md) — request/response DTOs | ✅ | 🟡 |
| 08 | [`08-repositories.md`](08-repositories.md) — Postgres data-access layer | ✅ | 🟡 |
| 09 | [`09-vector-store-pgvector.md`](09-vector-store-pgvector.md) — collection, payload, indexes, `vector_repo` | ✅ | 🟢 |

### API surface
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 10 | [`10-api-contract.md`](10-api-contract.md) — **shared** REST + WS contract (FE/BE source of truth) | ✅ | 🟡 |
| 11 | [`11-auth-service.md`](11-auth-service.md) — OAuth exchange, JWT, provisioning, refresh rotation | ✅ | 🟢 |
| 12 | [`12-security-and-quota.md`](12-security-and-quota.md) — threat model, authz, quota engine, metering | ✅ | 🟢 |
| 14 | [`14-rest-srs-reader.md`](14-rest-srs-reader.md) — `/srs/*` + `/kanji/*` handlers *(reader half retired — F8 won't ship)* | ✅ | 🟢 |
| 15 | [`15-rest-library-admin-dashboard.md`](15-rest-library-admin-dashboard.md) — `/library/*`, `/admin/*`, `/dashboard` | ✅ | 🟢 |

### Real-time (WebSocket)
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 17 | [`17-translator-websocket.md`](17-translator-websocket.md) — **F14** live interpreter WS *(internals superseded by 34; §5/§8 still normative)* | ✅ | 🟢 |
| 47 | [`47-realtime-tutor-agent.md`](47-realtime-tutor-agent.md) — **F1 AI Tutor** custom LangGraph agent (tools, RAG, director, level, streaming) | ✅ | 📝 |
| 48 | [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md) — **F1 AI Tutor** realtime duplex pipeline (Google STT/TTS, barge-in, metering) | ✅ | 📝 |

### Ingestion & knowledge
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 18 | [`18-ingestion-overview-and-job.md`](18-ingestion-overview-and-job.md) — parser-agnostic job, IR, orchestration, idempotency | ✅ | 🟡 |
| 19 | [`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md) — ParserProvider, LlamaParse→IR adapter, furigana | ✅ | 🟡 |
| 20 | [`20-ingestion-chunk-embed-upsert.md`](20-ingestion-chunk-embed-upsert.md) — mergeable chunking, embeddings, pgvector `chunks` upsert | ✅ | 🟢 |
| 21 | [`21-reference-data-loader.md`](21-reference-data-loader.md) — content-fill strategy; kana seed + kanji detection; KANJIDIC2/JMdict loaders | ✅ | 🟡 |
| 22 | [`22-rag-retrieval-service.md`](22-rag-retrieval-service.md) — filtered retrieval + merge-back, grounding contract | ✅ | 🟡 |
| 23 | [`23-gemini-model-router-and-prompts.md`](23-gemini-model-router-and-prompts.md) — model tiering, provider iface, versioned prompts | ✅ | 🟡 |
| 24 | [`24-srs-fsrs-service.md`](24-srs-fsrs-service.md) — FSRS scheduling, minting, sync/merge | ✅ | 🟢 |
| 25 | [`25-providers-and-integrations.md`](25-providers-and-integrations.md) — LLM/voice/parser/storage interfaces + impls | ✅ | 🟡 |

### Ops, infra & quality
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 26 | [`26-environment-and-config.md`](26-environment-and-config.md) — every env var, secrets, config loader | ✅ | 🟢 |
| 27 | [`27-containerization.md`](27-containerization.md) — Dockerfile (multi-stage), local docker-compose (PG + pgvector) | ✅ | 📝 |
| 28 | [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md) — **`cloudbuild.yaml`**, Cloud Run service+job, migrations, secrets, rollout | ✅ | 🟡 |
| 29 | [`29-observability-and-cost.md`](29-observability-and-cost.md) — structured logs, metrics, traces, cost panel feed | ✅ | 🟡 |
| 30 | [`30-testing.md`](30-testing.md) — unit/integration/contract/eval, pytest, testcontainers, CI gates | ✅ | 🟡 |
| 31 | [`31-kanji-rich-review.md`](31-kanji-rich-review.md) — production check, TTS, explain (LangGraph), suggest | ✅ | 🟢 |
| 32 | [`32-kanji-due-personalization.md`](32-kanji-due-personalization.md) — recall-weighted + LLM due ordering, cached | ✅ | 🟢 |
| 33 | [`33-streak-and-activity.md`](33-streak-and-activity.md) — streak definition, activity sources, computation | ✅ | 🟢 |
| 34 | [`34-voice-translator-pipeline.md`](34-voice-translator-pipeline.md) — **F14** STT→translate→TTS turn pipeline (authoritative internals) | ✅ | 🟢 |
| 35 | [`35-notification-system.md`](35-notification-system.md) — notification bus, WS stream, streak popup | ✅ | 🟢 |
| 36 | [`36-kanji-card-delivery-and-scheduling.md`](36-kanji-card-delivery-and-scheduling.md) — stable daily sessions, study-session rows | ✅ | 🟢 |
| 37 | [`37-kanji-data-enrichment.md`](37-kanji-data-enrichment.md) — LLM (+Tavily) gap-fill for kanji facts | ✅ | 🟢 |

### Learning content & lessons (F15)
| # | Document | Doc | Code |
|---|----------|:---:|:----:|
| 38 | [`38-learning-content-model.md`](38-learning-content-model.md) — exercise bank, chapters, revisions | ✅ | 🟢 |
| 39 | [`39-content-generation-pipeline.md`](39-content-generation-pipeline.md) — LangGraph per-chapter generate | ✅ | 🟢 |
| 40 | [`40-content-merge-back-and-chapter-read.md`](40-content-merge-back-and-chapter-read.md) — stitched markdown | ✅ | 🟢 |
| 41 | [`41-content-review-and-improvement.md`](41-content-review-and-improvement.md) — feedback, improve, approve | ✅ | 🟡 |
| 42 | [`42-lessons-delivery-api.md`](42-lessons-delivery-api.md) — path, session, answer, TTS | ✅ | 🟢 |
| 43 | [`43-source-promote-local-to-prod.md`](43-source-promote-local-to-prod.md) — copy ingest rows incl. `chunks` local→prod | ✅ | 🟢 |
| 44 | [`44-plans-and-entitlements.md`](44-plans-and-entitlements.md) — subscriptions (deferred) | ✅ | 📝 |
| 45 | [`45-kanji-stroke-catalog.md`](45-kanji-stroke-catalog.md) — owned stroke-order data (hanzi-writer cache + KanjiVG gap-fill) | ✅ | 🟢 |

---

## 2.1 Implementation status — code vs spec

> Snapshot of what is **built and validated** vs **still spec**. Legend: 🟢 implemented ·
> 🟡 partial · 📝 spec-only. The per-doc Code column above is authoritative; this is the
> narrative summary.

**🟢 Implemented (built + validated end-to-end)**

- **Auth & access** (11, 12): Google OAuth code exchange + One-Tap, JWT access/refresh
  rotation, allowlist seeding, RBAC (`require_role`), quota engine with atomic
  `usage_daily` upserts and per-call metering — `app/services/auth_service.py`,
  `app/services/quota_service.py`, `app/core/`.
- **Ingestion** (18–20, 43): upload → LlamaParse → IR → mergeable chunks → per-language
  translate → Gemini embeddings → pgvector `chunks` upsert, with dedupe, GCS artifact storage and
  local→prod promotion — `app/services/ingestion_service.py`, `app/jobs/pipeline/`,
  `scripts/copy_source_to_prod.py`. Image cards run the multimodal kanji-card pass
  (`app/jobs/pipeline/kanji_card.py`).
- **Content & lessons F15** (38–42): exercise bank, LangGraph generation, merge-back,
  review/improve, delivery API + TTS — `app/services/content_generation_service.py`,
  `app/services/lesson_service.py`, `app/routers/lessons.py`, `app/routers/admin_content.py`.
- **Kanji** (14, 21, 24, 31, 32, 36, 37, 45): FSRS scheduling, bootstrap minting, rich
  review (recall, production check, explain, TTS), personalized due ordering, stable daily
  sessions, stroke catalog, enrichment — `app/services/srs_service.py`,
  `app/services/kanji_*`, `app/routers/kanji.py`, `app/routers/srs.py`.
- **Translator F14** (17, 34): Google STT → LangGraph translate → Google TTS (Chirp 3 HD) over a
  turn-based WS, durable transcripts via the LangGraph checkpointer —
  `app/routers/translator.py`, `app/services/translator_service.py`, `app/db/checkpointer.py`.
- **STT proxy** (34): one-shot `POST /stt/transcribe` + realtime `WS /stt/stream` with VAD
  and mid-stream metering — `app/routers/stt.py`, `app/providers/google_stt.py` (ADR-019).
- **Notifications** (35): in-process/PubSub bus, `WS /notifications/stream`, streak popups —
  `app/realtime/bus.py`, `app/services/notification_service.py`.
- **Dashboard & admin** (15): learner dashboard, admin usage, uploads, sources, reports.
- **Storage & data**: all tables as one-table-per-file migrations; vectors in the pgvector
  `chunks` table with the mandatory visibility filter (`app/repositories/vector_repo.py`,
  ADR-018). Rebuildable from the parser cache: `make rebuild-vectors`.

**🟡 Partial (core path built; spec'd extensions pending)**

| Doc | Built | Not yet |
|-----|-------|---------|
| 10 api contract | everything the PWA + scripts consume | tutor WS (47/48) |
| 18 ingestion job | in-process `asyncio` task via API | dedicated Cloud Run **Job** entrypoint |
| 19 parse + furigana | LlamaParse → IR adapter | deterministic furigana regeneration |
| 21 reference data | kana seed, kanji detection, KANJIDIC2/KanjiVG loaders | JMdict vocab tokenization |
| 22 RAG | filtered retrieval + merge-back | grounded answer generation (lands with F1) |
| 23 model router | `LLMProvider` chat/structured + versioned prompts | multi-tier routing, fallback |
| 27/28 deploy | `cloudbuild.yaml`, deploy scripts | Dockerfile/compose per spec |
| 29 observability | LangSmith tracing | structured request logs, metrics, cost panel |
| 30 testing | pytest suites per domain, CI (ruff+mypy+pytest) | testcontainers, contract + eval suites |
| 41 review/improve | feedback validate/resolve, improve → approve/reject | cohort auto-flag, archive/revert |

**📝 Spec-only (next build / deferred)**

- **47 + 48 — F1 AI Tutor** (custom LangGraph agent + Google STT/TTS realtime duplex): the next
  feature to build.
- **44 plans/entitlements**: deferred.

> Prompts policy (ADR-015 / doc 23 §3): **no hardcoded prompts** — every LLM invoke loads its
> template from `app/prompts/*.md` via `app.prompts.render(name, **kw)`; `version(name)` gives a
> content hash for traceability.

---

## 3. Runtime & process model

- **ASGI app** `uvicorn app.main:app` (one worker/instance; async event loop for concurrency).
- **Ingest entrypoint** `python -m app.jobs.ingest --source-id <uuid>` as a Cloud Run Job.
- **Async-first:** all I/O awaited (`asyncpg`, `httpx`, Gemini SDK);
  CPU-bound morphology runs off the event loop.
- **Lifespan:** build shared clients + validate config on startup; drain on shutdown.

Details in [`03-project-structure.md`](03-project-structure.md) and
[`01-architecture-and-runtime.md`](01-architecture-and-runtime.md).

---

## 4. Layering & dependency rule

```mermaid
flowchart TD
    R[routers / ws handlers] --> S[services]
    S --> RP[repositories]
    S --> PR["providers - gemini/voice/parser/storage"]
    RP --> DB[(Postgres)]
    PR --> EXT[external APIs]
    R -.-> SC[schemas - pydantic]
    S -.-> M[models]
```

Dependencies point inward; external SDKs are reached only through `providers/`
([`25-providers-and-integrations.md`](25-providers-and-integrations.md)) so they're mockable/
swappable (ADR-002/004/008/011).

| Layer | Owns | May import |
|-------|------|-----------|
| `routers/` | HTTP/WS shape, status codes, DTOs | services, schemas |
| `services/` | business logic, orchestration, transactions | repositories, providers, models |
| `repositories/` | DB queries incl. pgvector `chunks` | models, db session |
| `providers/` | external API adapters | SDKs |
| `core/` | config, security, logging, middleware | — |
| `schemas/` | Pydantic DTOs | — |
| `models/` | SQLAlchemy ORM + domain types | — |

---

## 5. Conventions

- **Errors:** typed `AppError(code, http, message, details)` → one handler renders the
  envelope ([`10-api-contract.md`](10-api-contract.md) §3).
- **No business logic in routers.** Validate → one service call → map result.
- **Transactions:** a service method = one unit of work; external side effects (GCS, LLM
  calls) are sequenced + idempotent, not 2PC. Vectors share the database (ADR-018).
- **Time** UTC, RFC-3339. **IDs** UUIDv7. **Casing** `snake_case` on the wire (ADR-006).
- **Logging** structured JSON with `request_id`/`user_id`/`route`/`latency_ms`; never log
  secrets/tokens/audio/full prompts.
- **Typing** `mypy` strict on `services/` + `repositories/`; `ruff` lint/format.
- **Tests trace to AC** ([`30-testing.md`](30-testing.md)).

> Start implementing from [`01-architecture-and-runtime.md`](01-architecture-and-runtime.md) →
> [`05-database-schema.md`](05-database-schema.md) → the rest in order.
