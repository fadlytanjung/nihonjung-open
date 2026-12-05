# backend/29 — Observability & Cost

> Structured logging, request tracing, metrics, and the **cost/usage pipeline** that powers
> the admin panel and keeps spend under the `$200/mo` ceiling. Built on Cloud Run's native
> logging + `usage_daily` ([`05-database-schema.md`](05-database-schema.md)) — no heavy APM for
> a small app, but enough to debug and to *prove* the quota defense works.

---

## 1. Structured logging

```python
# app/core/logging.py — JSON logs, one line per request, no secrets
import logging, json, sys, time, contextvars
request_id_var = contextvars.ContextVar("request_id", default="-")
user_id_var = contextvars.ContextVar("user_id", default="-")

class JsonFormatter(logging.Formatter):
    def format(self, r):
        base = {"ts": time.time(), "level": r.levelname, "msg": r.getMessage(),
                "request_id": request_id_var.get(), "user_id": user_id_var.get(),
                "logger": r.name}
        if r.exc_info: base["exc"] = self.formatException(r.exc_info)
        return json.dumps(base | getattr(r, "extra", {}), ensure_ascii=False)

def configure_logging(settings):
    h = logging.StreamHandler(sys.stdout); h.setFormatter(JsonFormatter())
    logging.basicConfig(level=settings.log_level, handlers=[h], force=True)
```

- **Cloud Run** ingests stdout JSON → Cloud Logging with no agent. `request_id`/`user_id` are
  set by middleware (contextvars) and appear on every line for correlation.
- **Redaction is mandatory:** never log tokens, audio bytes, full prompts, or raw emails.
  Emails are redacted to `u***@domain`; prompts logged only as hashes/lengths at DEBUG.
- **One access line per request:** `route`, `status`, `latency_ms`, `metered`, `tokens`,
  `est_cost_usd` (for metered routes) — the backbone of debugging + the cost view.

```python
# middleware tail (usage-writer also logs the access line)
log.info("request", extra={"extra": {"route": route, "status": status,
         "latency_ms": dt, "tokens": usage.total, "est_cost_usd": cost}})
```

---

## 2. Metrics & traces (lightweight)

```mermaid
flowchart LR
    app[api logs JSON] --> cl[Cloud Logging]
    cl --> lm[Log-based metrics: error_rate, p95 latency, quota_429s]
    lm --> alert[Alerting policies]
    app --> ud[(usage_daily)]
    ud --> panel["/admin/usage cost panel"]
    ud --> budget[GCP budget alerts]
```

- **Log-based metrics** (no extra deps): request count, error rate, p50/p95 latency by route,
  `429 quota_exceeded` count, `502 upstream_unavailable` count (provider health).
- **Tracing:** propagate the inbound `X-Cloud-Trace-Context`/`traceparent` so logs correlate
  to Cloud Trace; add OpenTelemetry spans around Gemini calls + vector search **only if** a latency
  problem needs it (deferred — avoid premature weight).
- **Health:** `GET /api/v1/health` returns `{status, env, vector_store}`; used by Cloud Run +
  compose health checks ([`27-containerization.md`](27-containerization.md)).

---

## 3. Cost pipeline (the budget defense, end to end)

```mermaid
flowchart LR
    call[metered LLM/voice call] --> meas[measure tokens / audio seconds]
    meas --> price[price table by model]
    price --> ud[(usage_daily += est_cost_usd)]
    ud --> me["/me quota view"]
    ud --> admin["/admin/usage panel"]
    ud --> ceil{global daily ceiling?}
    ceil -->|breached| degrade[Flash-only + alert]
```

- **Per-call:** the usage-writer records actual tokens (from `GenResult.usage`) and audio
  seconds, multiplies by a **price table** keyed by model, and increments `usage_daily`
  atomically ([`08-repositories.md`](08-repositories.md) §3).
- **Per-user:** surfaced in `/me` (remaining) and enforced by the quota guard
  ([`12-security-and-quota.md`](12-security-and-quota.md)).
- **Project-wide:** `/admin/usage` aggregates spend vs `$200`; **GCP budget alerts** at
  `$100/$175`; a **global soft daily token ceiling** degrades routing to Flash-only + alerts
  if breached (defense in depth, ADR-002).

### 3.1 Transactional ledger — `usage_events` (per call) → `usage_daily` (rollup)

`usage_daily` (one row/user/day) is the fast counter the quota guard reads; it is **derived**,
not the system of record. Every metered call also appends one **immutable** row to
`usage_events` so cost is auditable per request without LangSmith / the GCP billing console:

```sql
usage_events(
  id uuid pk, user_id uuid fk, provider text,        -- gemini | google (tts/stt, ADR-019)
  kind text,            -- llm | embedding | tts
  operation text,       -- kanji_explain | kanji_due_rank | tts_speak …
  model text, input_tokens int, output_tokens int, total_tokens int,
  audio_chars int, audio_seconds int,                 -- tts per char ($30/1M, Chirp 3 HD) · stt per second ($0.016/min)
  est_cost_usd numeric(12,6), cache_hit bool,
  request_id text, meta jsonb, created_at timestamptz)
-- ix_usage_events_user_time (user_id, created_at), ix_usage_events_user_provider_time
```

- **Real token counts**, not estimates: LLM calls use `LLMProvider.structured(…, include_raw=True)`
  and read `raw.usage_metadata` (`usage_from_raw`); a conservative fallback applies only when the
  provider omits metadata. `QuotaService.record_tokens(…, operation, model, meta)` writes the
  event **and** bumps `usage_daily` in one commit.
- **TTS**: `kanji_speak` pre-checks the audio quota, then `record_audio(seconds, chars, cache_hit, …)`
  logs an event. A **cache hit bills no Google TTS characters** → it logs an event at cost 0 and
  does **not** count against the daily rollup/quota.
- **`/me`** sums `usage_daily` for the learner-facing meters; **`/admin/usage`** can drill into
  `usage_events` for per-model / per-operation cost.
- **Reset / realign:** `scripts/reset_usage.py [--email …]` clears `usage_daily` + `usage_events`
  and re-applies the `settings.default_*` quota seeds to existing rows (config defaults only seed
  *new* users). Tester defaults: **50k tokens/day, 300s audio/day**.

```python
# app/core/pricing.py — single source for cost math (verify prices at build, vision §3)
PRICE = {  # USD per 1M tokens (in, out); audio per 1M
  "gemini-3-flash": (0.50, 3.00), "gemini-3-pro": (2.00, 12.00),
  "gemini-3.1-flash-lite": (0.10, 0.40), "gemini-embedding-001": (0.15, 0.15),
  "gemini-live": (3.00, 12.00),
}
def est_cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICE[model]; return (tin*pin + tout*pout) / 1_000_000
```

---

## 4. Alerting (minimal, actionable)

| Signal | Threshold | Action |
|--------|-----------|--------|
| Error rate (5xx) | > 2% over 5 min | notify owner |
| `502 upstream_unavailable` | spike | check Gemini/LlamaParse status |
| p95 latency (RAG) | > 6s | investigate retrieval/model |
| Budget | $100 / $175 | GCP budget email |
| Global token ceiling | breached | auto Flash-only + notify |
| Pool exhaustion | acquire-timeout logs | check pooler/limits |

Alerts go to the owner (email/Slack); no on-call rotation for a personal app.

---

## 5. What we deliberately don't do (yet)
Full APM, distributed tracing UI, log retention beyond Cloud default, SLOs. The app is small;
JSON logs + log-based metrics + `usage_daily` + budget alerts are enough to operate and to
prove the cost story. Revisit if tester count grows.

## 6. Open questions / to verify
- Confirm Gemini pricing in `PRICE` at build time (vision assumes May 2026).
- Whether to add OTel spans now or on first latency incident (default: later).
- Log retention/cost on Cloud Logging at expected volume.

> Cost model context: [`/docs/04-resources.md`](../../docs/04-resources.md) §3. Quota engine:
> [`12-security-and-quota.md`](12-security-and-quota.md). Next: [`30-testing.md`](30-testing.md).
