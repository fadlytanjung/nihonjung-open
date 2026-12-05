# backend/30 — Testing

> The backend test strategy: a pyramid of fast unit tests, integration tests against **real
> Postgres + pgvector** (testcontainers / `TEST_DATABASE_URL`), **contract** tests that pin the API to
> [`10-api-contract.md`](10-api-contract.md), and a **RAG/translation eval** set for quality.
> Every acceptance criterion (`F1`…`F15`) maps to a named test. CI gate in
> [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md).

---

## 1. Pyramid

```mermaid
flowchart TB
    e[eval: RAG + translation quality - nightly] --> c[contract: schema vs api-contract]
    c --> i[integration: PG with pgvector + fake providers - testcontainers]
    i --> u[unit: services, repos, fsrs, pricing, chunking - mocked I/O]
    u:::big
    classDef big fill:#dff
```

| Level | Speed | What | Providers |
|-------|-------|------|-----------|
| **unit** | ms | services, repos logic, FSRS, chunking, pricing, case/auth helpers | fakes |
| **integration** | s | handlers end-to-end through real DB (incl. pgvector) | fake LLM/voice; real PG |
| **contract** | s | request/response shapes match the contract | — |
| **eval** | min | RAG grounding + translation fidelity on a labeled set | real Gemini (nightly) |

---

## 2. Setup & fixtures

```python
# tests/conftest.py
import pytest, pytest_asyncio
from httpx import AsyncClient, ASGITransport
from testcontainers.postgres import PostgresContainer
from testcontainers.core.container import DockerContainer
from app.main import create_app
from app.core.deps import get_providers, get_session

@pytest.fixture(scope="session")
def pg():
    with PostgresContainer("pgvector/pgvector:pg16") as c: yield c   # vector extension built in

@pytest_asyncio.fixture
async def app(pg, monkeypatch):
    # point settings at the container; run alembic upgrade head (creates `vector` + `chunks`)
    app = create_app()
    app.dependency_overrides[get_providers] = lambda: FakeProviders()   # fake Gemini/voice/parser
    yield app

@pytest_asyncio.fixture
async def client(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c

@pytest.fixture
def as_user(client):
    # mint a test access token (admin/learner) and set the Authorization header
    def _login(role="learner"): client.headers["Authorization"] = f"Bearer {mint_test_jwt(role)}"; return client
    return _login
```

- **Real PG + pgvector** catch SQL/index/payload bugs that mocks hide; migrations run once per
  session. Built today: `tests/services/test_vector_repo_pg.py` (opt-in, `TEST_DATABASE_URL`;
  throwaway schema) covers the tenant filter, search/scroll filters, upsert/patch/delete + FK cascade.
- **`FakeProviders`** implement the provider Protocols ([`25-providers-and-integrations.md`](25-providers-and-integrations.md))
  with deterministic responses (and `respx`-recorded ones for contract realism) — no network,
  no spend in CI.

---

## 3. Representative tests (trace to AC)

```python
# tests/test_quota.py
async def test_quota_blocks_over_limit(as_user, seed_quota):
    c = as_user("learner"); seed_quota(tokens=0)
    r = await c.post("/api/v1/tutor/ask", json={"question": "?"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"  # F10 / 0-2

# tests/test_visibility.py
async def test_visibility_filter_enforced(as_user, seed_sources):
    # a learner must never retrieve another user's private chunk
    ...  # asserts every vector search/scroll includes the shared/owner filter (ADR-009)

# tests/test_srs_sync.py
async def test_sync_idempotent(as_user):
    body = {"reviews": [review(client_id="x")]}
    a = await as_user().post("/api/v1/srs/sync", json=body)
    b = await as_user().post("/api/v1/srs/sync", json=body)     # replay
    assert a.json()["applied"] == b.json()["applied"]           # F3 / 2-4 (ADR-005)
```

WebSocket tests (speaking/translator) drive the handler with a fake Live provider and assert
the frame protocol + metering + graceful stop ([`48`](48-realtime-tutor-websocket.md),
[`17`](17-translator-websocket.md)).

---

## 4. Contract tests

Generate the OpenAPI from the app and assert it matches the agreed contract (field names,
required, enums) so FE/BE never drift:

```python
# tests/test_contract.py
def test_openapi_matches_contract(app):
    spec = app.openapi()
    assert spec["paths"]["/api/v1/tutor/ask"]["post"]  # exists
    # snapshot key response schemas (Me, TutorAnswer, ReviewOut, AdminUsageOut, WS frames)
    assert_schema(spec, "TutorAnswer", required={"answer","citations","examples","grounded"})
```

The frontend consumes the same OpenAPI to generate types
([`frontend/docs/05-api-client-and-types.md`](../../frontend/docs/05-api-client-and-types.md));
a drift fails this test **and** the FE typegen check.

---

## 5. RAG / translation eval (quality gate)

```python
# tests/eval/test_rag_eval.py  (marker: eval — runs nightly, not on every push)
EVAL = load_jsonl("tests/eval/n_set.jsonl")   # {question, must_cite_source, expect_grounded}
@pytest.mark.eval
async def test_rag_grounding(real_providers):
    hits = 0
    for ex in EVAL:
        a = await rag.ask(question=ex.question, owner_id=OWNER, ui_lang="en")
        if ex.expect_grounded: hits += a.grounded and cites(a, ex.must_cite_source)
        else: hits += not a.grounded                # out-of-corpus must fall back
    assert hits / len(EVAL) >= 0.9                  # grounding accuracy threshold
```

- A small **labeled set** of in-corpus + out-of-corpus questions guards grounding/fallback
  (F7) and translation fidelity (F14, numbers/prices preserved). Runs nightly against real
  Gemini; failures alert but don't block normal deploys.

---

## 6. Tooling & gates

```toml
# pyproject.toml (pytest markers from doc 01)
[tool.pytest.ini_options]
asyncio_mode = "auto"
markers = ["integration: needs a real Postgres (pgvector)", "eval: quality eval (nightly)"]
```

- **CI (every push):** `ruff` + `mypy` + `pytest -m "not eval"` (unit + integration + contract)
  must pass before build/deploy ([`28`](28-deployment-cloudbuild-cloudrun.md) §8).
- **Coverage:** target ≥ 85% on `services/` + `repositories/` (the logic layers); handlers are
  covered by integration tests.
- **Nightly:** `pytest -m eval` against real providers.

## 7. AC coverage matrix (sample)
| Feature | AC | Test |
|---------|----|------|
| F9 auth | non-allowlisted denied | `test_auth_not_allowlisted` |
| F10 quota | blocked over limit | `test_quota_blocks_over_limit` |
| F1 voice | graceful stop at cap | `test_voice_meter_graceful_stop` |
| F3 srs | sync idempotent | `test_sync_idempotent` |
| F7 tutor | grounded/fallback | `test_rag_grounding` (eval) |
| F14 translator | direction swap + quota | `test_translator_swap`, `test_translator_quota_stop` |
| F11 ingest | idempotent re-ingest | `test_ingest_idempotent` |
| F15 generation | grounded + idempotent topup | `tests/content/test_generation_service.py`, `tests/e2e/test_generation_e2e.py` |
| F15 merge-back | chapter markdown stitch | `tests/content/test_merge_back.py` |
| F15 evidence | resolve + backfill | `tests/content/test_evidence_resolve.py`, `test_evidence_backfill.py` |
| F15 review | improve approve/reject | `tests/content/test_improvement_service.py`, `test_feedback_admin.py` |
| F15 lessons | path/session/grading | `tests/lessons/test_lesson_service.py`, `test_lesson_grading.py` |
| F15 lessons | path + DB grading | `tests/lessons/test_lesson_service.py`, `test_lesson_grading.py` |
| F15 content | generate + improve + feedback | `tests/content/*` (13 modules), `tests/e2e/test_generation_e2e.py` |
| F9 prefs | preferences + admin breakdown | `tests/auth/test_auth_service.py` |

## 8. Open questions / to verify
- testcontainers performance in Cloud Build (image pulls) vs a managed test Postgres.
- Eval set size + thresholds (start ~30 questions; grow).
- Snapshot strategy for the OpenAPI contract (committed golden file vs assertions).

> Frontend testing mirror: [`frontend/docs/23-testing.md`](../../frontend/docs/23-testing.md).
> Cross-cutting strategy lived here + the FE doc (no separate `docs/` testing file — kept close
> to each pillar's code).
