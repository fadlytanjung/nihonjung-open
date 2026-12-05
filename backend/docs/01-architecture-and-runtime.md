# 01 — System Architecture (build tier)

> Refines the vision-tier [`/01-architecture.md`](../../docs/01-architecture.md) into a
> buildable runtime spec: process boundaries, request lifecycles, failure modes,
> and the contracts each component must honour.

---

## 1. Architecture at a glance

```mermaid
flowchart TB
    subgraph client[Client - browser/PWA]
        pwa["React + Vite PWA<br/>i18n ID/EN · IndexedDB · MediaRecorder · Service Worker"]
    end

    subgraph edge[Static edge]
        cdn["Firebase Hosting / Cloudflare Pages<br/>global CDN, immutable assets"]
    end

    subgraph runtime[Cloud Run - asia-southeast1 Singapore]
        api["api service (FastAPI, ASGI)<br/>REST + WebSocket · auth + quota middleware · scales 0..N"]
        job["ingest job (Cloud Run Job)<br/>batch, manual/triggered, no request path"]
    end

    subgraph data[Managed data plane]
        pg[("Postgres + PgBouncer + pgvector<br/>system of record + vectors")]
        gcs[("Cloud Storage<br/>raw files + assets")]
        sm[["Secret Manager"]]
    end

    subgraph ext[External services]
        oauth["Google OAuth"]
        gem["Gemini 3.x<br/>Flash · Pro · Flash-Lite · embedding"]
        live["Gemini Live native audio"]
        llama["LlamaParse fallback"]
        gspeech["Google Cloud Speech<br/>STT v2 chirp_2 · TTS Chirp 3 HD"]
    end

    pwa --> cdn
    pwa -->|login| oauth
    pwa -->|REST/HTTPS| api
    pwa <-->|WebSocket audio| api
    api --> pg
    api --> sm
    api --> gem
    api <-->|proxy stream| live
    api <-->|STT stream, TTS| gspeech
    job --> gcs
    job --> pg
    job --> gem
    job -. fallback .-> llama
```

**Decision delta (vs vision §3):** region pinned to **`asia-southeast1` (Singapore)** for
all GCP runtime (Cloud Run service + job). The owner will be physically in Tokyo from
September, but the deployment region stays Singapore — it's a stable, central, low-latency
GCP region for SEA/JP traffic with full Cloud Run + Gemini availability, and keeps the data
plane close to SEA testers. (Vectors now live in Postgres, ADR-018.)
Static assets stay on a global CDN, so client load time is region-independent. See ADR-012
in [`02-tech-stack-and-decisions.md`](02-tech-stack-and-decisions.md).

---

## 2. Components & responsibilities

| Component | Tech | Owns | Must NOT |
|-----------|------|------|----------|
| **PWA** | React 19 + Vite + TS | UI, offline cache, mic capture, optimistic SRS | Hold any provider API key; call Gemini directly |
| **api service** | FastAPI (Python 3.12) on Cloud Run | Auth, quota enforcement, RAG, voice proxy, SRS, CRUD | Run long ingestion in the request path |
| **ingest job** | Python (same image, different entrypoint) | Parse/enrich/chunk/embed/upsert | Serve HTTP traffic |
| **Postgres** | Managed (Supabase Pro / Neon) | Users, quotas, usage, decks, cards, sessions, source registry, content rows | Store vectors |
| **GCS** | Cloud Storage | Raw uploads, extracted assets, backups | — |
| **Secret Manager** | GCP | All provider keys + DB URL + OAuth secret | — |

The **api** and **ingest** ship as **one container image** with two entrypoints
(`uvicorn app.main:app` vs `python -m app.jobs.ingest`). One build, two run targets.

---

## 3. Runtime topology & scaling

```mermaid
flowchart LR
    A["Cloud Run: api<br/>min=0 (dev) / min=1 (prod)<br/>max=10 · concurrency=20"] --> P[("Postgres pooler + pgvector<br/>transaction mode")]
    B["Cloud Run Job: ingest<br/>min=0, ad-hoc, timeout=3600s"] --> P
```

- **Stateless api.** No in-memory session state; all state in Postgres (vectors included), so
  autoscaling 0→N needs no affinity. WebSocket sessions are sticky to one instance for
  their lifetime (Cloud Run keeps a connection on its instance) but carry no cross-request
  state beyond the open socket; metering is flushed to Postgres continuously.
- **Concurrency=20** per instance balances WS long-lived connections against CPU. Voice
  sessions are I/O-bound (proxying audio), so a modest instance handles several.
- **min-instances=1 in prod** to avoid cold-start latency on the first voice/RAG call;
  `min=0` in dev to stay free.
- **Pooler is mandatory.** Serverless opens many short-lived connections; PgBouncer in
  transaction mode multiplexes them. App uses `asyncpg` with a small per-instance pool.

See [`07-deployment-and-cicd.md`](28-deployment-cloudbuild-cloudrun.md) for the exact Cloud Run config.

---

## 4. Request lifecycle (every authenticated REST call)

```mermaid
sequenceDiagram
    participant PWA
    participant MW as ASGI middleware chain
    participant H as Route handler
    participant DB as Postgres
    PWA->>MW: HTTPS request + Bearer JWT
    MW->>MW: 1. CORS + request-id
    MW->>MW: 2. Auth verify JWT → user_id, role
    MW->>MW: 3. Allowlist/role check
    MW->>DB: 4. Quota guard read QUOTAS + today's USAGE_DAILY
    alt over limit (for metered routes)
        MW-->>PWA: 429 quota_exceeded + remaining=0
    else ok
        MW->>H: dispatch
        H->>DB: business logic
        H-->>MW: response
        MW->>DB: 5. write usage (tokens, est_cost) if metered
        MW-->>PWA: response + X-RateLimit-* headers
    end
```

Middleware order is normative: **request-id → CORS → auth → role → quota → handler →
usage-writer**. Non-metered routes (e.g. `GET /me`) skip the quota read. Full rules in
[`05-security-auth-quota.md`](12-security-and-quota.md).

---

## 5. End-to-end flows (the five that matter)

### 5.1 RAG tutor Q&A (F7)
```mermaid
sequenceDiagram
    participant U as PWA
    participant A as api
    participant E as Gemini Embedding
    participant Q as Postgres pgvector
    participant G as Gemini Flash
    U->>A: POST /tutor/ask q, ui_lang, lesson?
    A->>A: quota check (tokens)
    A->>E: embed(q) // multilingual, cross-lingual
    E-->>A: vector[1536]
    A->>Q: search(filter visibility, owner_id, lesson?) topK=8
    Q-->>A: chunks + payload (file, page, lesson)
    A->>G: grounded generate (system cite-or-refuse)
    G-->>A: answer + citations
    A->>A: record token usage + est_cost
    A-->>U: answer, citations[], furigana
```

### 5.2 Voice conversation (F1/F2)
Real-time proxy with mid-stream metering; see [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).
The api **never** exposes the Gemini Live socket to the browser — it terminates the
client WS, opens its own upstream WS, and bridges audio frames while counting seconds.

### 5.3 Ingestion (F11)
Batch job, idempotent by `file_hash`; see [`backend/07-ingestion-pipeline.md`](18-ingestion-overview-and-job.md).

### 5.4 SRS review + offline sync (F3/F5/X-2)
Optimistic client review → IndexedDB queue → batched `POST /srs/sync`; server is
authoritative on FSRS state. See [`backend/09-srs-fsrs.md`](24-srs-fsrs-service.md) and
[`frontend/04-pwa-offline-and-i18n.md`](../../frontend/docs/10-offline-sync-indexeddb.md).

### 5.5 Live Speech Translator / interpreter mode (F14 — new)
Real-time **two-way interpreter** for talking to staff / 日本人: the user speaks in
ID/EN and sees/hears Japanese; the other person speaks Japanese and the user sees ID/EN —
all streamed, low-latency, via AI speech understanding. This is a **utility/communication**
feature, distinct from the grounded *tutor* (F1): it is **not** RAG-grounded (no corpus
filter) — it is faithful interpretation, not teaching.

```mermaid
sequenceDiagram
    participant U as PWA - mic
    participant A as api - quota guard
    participant DB as Postgres
    participant L as Gemini Live - speech understanding + translation
    U->>A: open WS, set direction (id_en→ja / ja→id_en) + ui_lang
    A->>DB: pre-check audio quota
    alt over limit
        A-->>U: refuse (quota_exceeded)
    else within limit
        loop interpreter turns (server meters seconds)
            U-->>A: mic audio (source lang)
            A-->>L: stream for transcription + translation
            L-->>A: source_text, translated_text, (optional spoken target audio)
            A-->>U: live captions source + translation, optional TTS playback
            A->>DB: increment audio_seconds_used, graceful stop at cap
        end
        U->>A: swap direction / end
    end
```

- **Bidirectional, swappable direction** mid-session; default auto from `ui_lang`.
- **Transcript optional:** interpreter sessions can be ephemeral (privacy) or saved like
  speaking sessions (`session_mode = 'translator'`).
- **Same proxy + quota machinery as voice** (ADR-004): keys never in the browser; audio
  metered server-side. Reuses the voice WebSocket infrastructure with a translation
  system-prompt/config instead of a tutor persona.
- Backend: [`backend/13-translator-websocket.md`](17-translator-websocket.md);
  frontend: [`frontend/11-feature-translator.md`](../../frontend/docs/13-feature-translator.md).

---

## 6. Cross-cutting concerns matrix

| Concern | Where enforced | Doc |
|---------|----------------|-----|
| AuthN (Google OAuth → JWT) | api middleware | [`05`](12-security-and-quota.md) |
| AuthZ (role + allowlist + ownership) | api middleware + `chunks` visibility/owner filter | [`05`](12-security-and-quota.md), [`backend/04`](09-vector-store-pgvector.md) |
| Quota / cost control | api middleware (pre) + usage-writer (post) | [`05`](12-security-and-quota.md) |
| Multilingual (ID/EN) | one embedding space + i18next + cached glosses | [`03`](04-data-architecture.md), [`frontend/04`](../../frontend/docs/10-offline-sync-indexeddb.md) |
| Offline tolerance | Service worker + IndexedDB + sync API | [`frontend/04`](../../frontend/docs/10-offline-sync-indexeddb.md) |
| Observability / cost panel | structured logs + `usage_daily` | [`08`](29-observability-and-cost.md) |
| Secrets | Secret Manager → env at boot | [`06`](26-environment-and-config.md) |

---

## 7. Failure modes & degradation

| Failure | Detection | Behaviour |
|---------|-----------|-----------|
| Gemini text timeout/5xx | per-call timeout + retry (2×, jittered) | fall back Flash→Pro once; else `503 upstream_unavailable` with safe message |
| Gemini Live drop | WS upstream close | notify client, persist partial transcript, allow resume within session window |
| Vector search fails | DB exception | RAG callers degrade (tutor/translator hints are best-effort); vectors share Postgres, so a full outage is a DB outage |
| Postgres pool exhausted | acquire timeout | shed load: `503`; pooler caps connections; alert |
| Quota exceeded mid-voice | server meter | graceful stop frame + summary; never hard-cut without feedback |
| Embedding failure during ingest | job exception | job retries chunk; partial sources marked `status=failed`, re-runnable |
| Offline (client) | `navigator.onLine` + fetch error | SRS/reading from IndexedDB; queue writes; banner |

**Provider abstraction.** All Gemini/voice/parse calls go through thin provider
interfaces (`LLMProvider`, `VoiceProvider`, `ParserProvider`) so a preview model can be
swapped without touching handlers — see [`backend/08-rag-and-gemini.md`](23-gemini-model-router-and-prompts.md).

---

## 8. Open questions / to verify (deep-research backlog)

- Confirm Gemini 3.x model IDs + Live audio model name + pricing at build time (vision
  docs assume May 2026 values).
- Cloud Run WebSocket max duration & idle timeout vs. expected voice session length.
- ~~Qdrant free-tier ceiling~~ — resolved by ADR-018 (pgvector). Revisit HNSW once `chunks`
  passes ~50k rows ([`09`](09-vector-store-pgvector.md) §7).
- Whether Supabase Auth (Google provider) or Auth.js better fits the chosen DB — affects
  [`05`](12-security-and-quota.md). Default assumption: **Supabase Auth**.

> Next: [`02-tech-stack-and-decisions.md`](02-tech-stack-and-decisions.md).
