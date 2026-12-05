# backend/01 — Project Structure

> Folder layout, app wiring, and the dependency rules from [`00-overview.md`](00-overview.md)
> §3 made concrete. Implements ADR-003 (one image, two entrypoints).

---

## 1. Directory tree

```
backend/
├── pyproject.toml              # deps, ruff, mypy, pytest config
├── uv.lock / poetry.lock
├── Dockerfile                  # one image; CMD = api, job overrides entrypoint
├── alembic.ini
├── .env.example                # committed template (see /06)
├── migrations/                 # alembic versions
│   ├── env.py
│   └── versions/
└── app/
    ├── main.py                 # FastAPI app factory + lifespan + middleware wiring
    ├── core/
    │   ├── config.py           # Settings (pydantic-settings) — see /06
    │   ├── logging.py          # structured JSON logging setup
    │   ├── security.py         # JWT encode/verify, password-less, OAuth helpers
    │   ├── errors.py           # AppError + exception handlers + error catalog
    │   ├── middleware.py       # request-id, auth, quota, usage-writer
    │   └── deps.py             # FastAPI dependencies (db, current_user, settings)
    ├── db/
    │   ├── session.py          # async engine + sessionmaker + get_session()
    │   └── base.py             # DeclarativeBase + naming convention
    ├── models/                 # SQLAlchemy ORM (see /03)
    │   ├── user.py  quota.py  usage.py
    │   ├── source.py  content.py        # kanji, vocab, grammar_points, examples, exercises
    │   ├── srs.py                        # decks, cards, review_logs
    │   └── session_.py                   # sessions, messages, feedback
    ├── schemas/                # Pydantic DTOs mirroring /04 api-contract
    │   ├── auth.py  user.py  tutor.py  grammar.py
    │   ├── srs.py  kanji.py  admin.py
    ├── repositories/           # data access (Postgres, incl. pgvector chunks)
    │   ├── user_repo.py  quota_repo.py  usage_repo.py
    │   ├── source_repo.py  content_repo.py
    │   ├── srs_repo.py  session_repo.py
    │   └── vector_repo.py       # pgvector search/scroll/upsert (see 09)
    ├── providers/              # external adapters (interface + impl)
    │   ├── llm.py               # LLMProvider + GeminiLLM (model router, see /08)
    │   ├── embeddings.py        # EmbeddingProvider + GeminiEmbedding
    │   ├── voice.py             # VoiceProvider + GeminiLiveVoice (see /06)
    │   ├── parser.py            # ParserProvider + GeminiParser + LlamaParse fallback
    │   └── storage.py           # GCS adapter
    ├── services/              # business logic / orchestration
    │   ├── auth_service.py  quota_service.py
    │   ├── tutor_service.py  grammar_service.py
    │   ├── voice_service.py  srs_service.py
    │   ├── reader_service.py  dashboard_service.py
    │   └── enrichment_service.py
    ├── routers/              # HTTP + WS handlers (thin)
    │   ├── auth.py  me.py  tutor.py  grammar.py
    │   ├── speaking.py          # includes WS /speaking/session
    │   ├── srs.py  kanji.py  library.py  admin.py  dashboard.py
    │   └── health.py
    ├── prompts/              # versioned prompt templates (see /08)
    │   ├── tutor_grounded.md  feedback.md  mnemonic.md  drill_grade.md
    └── jobs/
        ├── ingest.py           # `python -m app.jobs.ingest` entrypoint (see /07)
        ├── refdata.py          # load KANJIDIC2/JMdict/kanjium (see /07 §refdata)
        └── pipeline/           # parse, normalize, furigana, chunk, embed stages
```

---

## 2. App factory & middleware wiring (`app/main.py`)

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.errors import install_exception_handlers
from app.core.middleware import RequestIdMiddleware, AuthMiddleware, QuotaMiddleware
from app.db.session import init_engine, dispose_engine
from app.providers import build_providers
from app.routers import auth, me, tutor, grammar, speaking, srs, reader, library, admin, dashboard, health


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings)
    app.state.engine = await init_engine(settings)
    app.state.providers = build_providers(settings)   # llm, embeddings, voice, parser, storage
    yield
    await dispose_engine(app.state.engine)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="NihonJung API", version="1.0.0", lifespan=lifespan,
                  docs_url="/docs" if not settings.is_prod else None)

    # middleware order is normative: request-id → CORS → auth → quota (see /01-architecture §4)
    app.add_middleware(QuotaMiddleware)      # added last = runs after auth, around handler
    app.add_middleware(AuthMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    app.add_middleware(RequestIdMiddleware)

    install_exception_handlers(app)

    for r in (health, auth, me, tutor, grammar, speaking, srs, reader, library, admin, dashboard):
        app.include_router(r.router, prefix="/api/v1")
    return app


app = create_app()
```

> Note: Starlette runs middleware in reverse add-order, so add request-id first to run it
> outermost. The comments above reflect *execution* order; keep them in sync if reordered.

---

## 3. Dockerfile (one image, two entrypoints)

```dockerfile
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# system deps for fugashi/mecab (morphology in ingest)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential mecab libmecab-dev mecab-ipadic-utf8 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --frozen --no-dev

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

# default = api service; the Job overrides this with `python -m app.jobs.ingest ...`
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
```

Cloud Run **service** uses the default `CMD`; the Cloud Run **Job** sets
`command/args = ["python","-m","app.jobs.ingest","--source-id","<uuid>"]`. Same image, no
drift.

---

## 4. Dependency-injection seams (`core/deps.py`)

```python
from typing import Annotated
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.auth import CurrentUser

SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]

async def current_user(request: Request) -> CurrentUser:
    # AuthMiddleware populated request.state.user; 401 otherwise
    return request.state.user

CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]

def require_role(*roles: str):
    async def _guard(user: CurrentUserDep) -> CurrentUser:
        if user.role not in roles:
            from app.core.errors import AppError
            raise AppError("forbidden_role", 403, "Insufficient role")
        return user
    return _guard

def get_providers(request: Request):
    return request.app.state.providers
```

Routers depend on these annotated types; tests override them with fakes (see [`10`](30-testing.md)).

---

## 5. Tooling config (`pyproject.toml` excerpt)

```toml
[tool.ruff]
line-length = 100
target-version = "py312"
[tool.ruff.lint]
select = ["E","F","I","UP","B","ASYNC","S","RUF"]

[tool.mypy]
python_version = "3.12"
strict = true
plugins = ["pydantic.mypy"]
# strictest on the layers that carry logic
[[tool.mypy.overrides]]
module = ["app.services.*","app.repositories.*"]
disallow_untyped_defs = true

[tool.pytest.ini_options]
asyncio_mode = "auto"
addopts = "-q --strict-markers"
markers = ["integration: needs a real Postgres (pgvector)", "eval: RAG quality eval"]
```

> Next: [`02-database-schema.md`](05-database-schema.md).
