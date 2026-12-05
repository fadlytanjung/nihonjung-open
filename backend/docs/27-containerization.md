# backend/27 — Containerization

> The container image for both run targets (api service + ingest job, ADR-003) and the
> **local dev stack** (Postgres + pgvector via docker-compose). Image is built once in CI
> ([`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md)) and run two
> ways on Cloud Run.

---

## 1. Goals

| Goal | How |
|------|-----|
| Small, reproducible image | multi-stage build, `uv` with a frozen lock, slim base, no build toolchain in final layer |
| One image, two entrypoints | default `CMD` = api; Cloud Run **Job** overrides `args` to run ingest |
| Fast cold start | thin runtime layer, precompiled deps, `PYTHONDONTWRITEBYTECODE` off so `.pyc` are baked |
| Parity dev↔prod | same image locally via compose; managed PG (pgvector) in prod, containerized locally |
| Native deps for NLP | MeCab/unidic for `fugashi` baked into a builder, copied minimally |

---

## 2. Multi-stage `Dockerfile`

`backend/Dockerfile`:

```dockerfile
# syntax=docker/dockerfile:1.7

# ── Stage 1: builder — resolve + install deps into a venv ────────────────────
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app

# build toolchain + MeCab headers needed to compile fugashi/mecab bindings
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential mecab libmecab-dev mecab-ipadic-utf8 \
 && rm -rf /var/lib/apt/lists/*

RUN pip install uv
# copy only lockfiles first → layer caches deps unless they change
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# now the app, then install the project itself
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
RUN uv sync --frozen --no-dev

# ── Stage 2: runtime — slim, only what we run ────────────────────────────────
FROM python:3.12-slim AS runtime
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080
WORKDIR /app

# runtime MeCab libs only (no -dev/build tools) + the dictionary
RUN apt-get update && apt-get install -y --no-install-recommends \
      mecab mecab-ipadic-utf8 libmecab2 \
 && rm -rf /var/lib/apt/lists/*

# non-root user
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin appuser
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /app/app ./app
COPY --from=builder /app/migrations ./migrations
COPY --from=builder /app/alembic.ini ./alembic.ini
USER appuser

EXPOSE 8080
# Cloud Run injects $PORT; bind it. Default run target = api service.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
```

- **Builder/runtime split** keeps `build-essential` + `libmecab-dev` out of the final image
  (~hundreds of MB saved).
- **Layer caching:** copying `pyproject.toml`/`uv.lock` before app code means dependency
  layers only rebuild when deps change.
- **Non-root** `appuser` — least privilege.
- The **ingest Job** runs the same image with overridden args (see §4).

---

## 3. `.dockerignore`

`backend/.dockerignore`:

```gitignore
.venv/
__pycache__/
*.pyc
.pytest_cache/
.mypy_cache/
.ruff_cache/
.env
.env.*
!.env.example
tests/
docs/
*.md
.git/
htmlcov/
.coverage
```

Keeps the build context tiny and prevents secrets (`.env`) ever entering an image layer.

---

## 4. Two run targets from one image

| Target | Command | Where |
|--------|---------|-------|
| **api service** | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` (default `CMD`) | Cloud Run service |
| **ingest job** | `python -m app.jobs.ingest --source-id <uuid>` | Cloud Run Job (`args` override) |
| **migrations** | `alembic upgrade head` | CI release step / one-off Job |

Locally:
```bash
# api
docker run --rm -p 8080:8080 --env-file .env nihonjung-api
# ingest one source
docker run --rm --env-file .env nihonjung-api python -m app.jobs.ingest --source-id <uuid>
# migrate
docker run --rm --env-file .env nihonjung-api alembic upgrade head
```

---

## 5. Local dev stack — `docker-compose.yml`

Runs the api against **containerized Postgres with pgvector** so dev mirrors prod topology
without touching managed services. (In prod, Postgres is managed; compose is dev-only.)

`backend/docker-compose.yml`:

```yaml
name: nihonjung-dev

services:
  postgres:
    image: pgvector/pgvector:pg16          # Postgres 16 + the vector extension (ADR-018)
    environment:
      POSTGRES_USER: nihonjung
      POSTGRES_PASSWORD: devpassword
      POSTGRES_DB: nihonjung
    ports: ["5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U nihonjung"]
      interval: 5s
      timeout: 3s
      retries: 10

  api:
    build: .
    env_file: [.env]
    environment:
      DATABASE_URL: postgresql+asyncpg://nihonjung:devpassword@postgres:5432/nihonjung
      ENV: development
    ports: ["8080:8080"]
    depends_on:
      postgres: { condition: service_healthy }
    # live reload for dev: mount source + run uvicorn --reload
    volumes: ["./app:/app/app"]
    command: ["sh","-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload"]

volumes:
  pgdata:
```

```bash
docker compose up --build         # api on :8080, PG (+pgvector) on :5432
docker compose run --rm api alembic upgrade head
docker compose run --rm api python -m app.jobs.ingest --source-id <uuid>
```

> **Decision delta (ADR-018):** there is no vector-DB container — `alembic upgrade head`
> creates the `vector` extension + `chunks` table in the same Postgres
> ([`09-vector-store-pgvector.md`](09-vector-store-pgvector.md)). Populate vectors with an
> ingest, or `make rebuild-vectors` after copying `raw_parses`.

---

## 6. `Makefile` (developer ergonomics)

`backend/Makefile`:

```makefile
.PHONY: up down logs sh test lint type fmt migrate revision ingest
up:        ; docker compose up --build -d
down:      ; docker compose down
logs:      ; docker compose logs -f api
sh:        ; docker compose run --rm api sh
migrate:   ; docker compose run --rm api alembic upgrade head
revision:  ; docker compose run --rm api alembic revision --autogenerate -m "$(m)"
ingest:    ; docker compose run --rm api python -m app.jobs.ingest --source-id $(id)
test:      ; uv run pytest
lint:      ; uv run ruff check . && uv run ruff format --check .
type:      ; uv run mypy app
fmt:       ; uv run ruff format . && uv run ruff check --fix .
```

---

## 7. Image hygiene & verification

- **Size target:** runtime image < ~400 MB (MeCab dict dominates); track in CI.
- **Vulnerability scan:** `gcloud artifacts docker images scan` (or Trivy) in CI gate
  ([`28`](28-deployment-cloudbuild-cloudrun.md) §CI).
- **Reproducibility:** `uv.lock` is committed and `--frozen` enforced; the build fails if the
  lock is stale.
- **Health:** `GET /api/v1/health` returns `200` with `{status, env, vector_store}` —
  Cloud Run + compose healthchecks hit it.
- **No secrets in image:** enforced by `.dockerignore` + secrets-from-Secret-Manager at
  runtime ([`26-environment-and-config.md`](26-environment-and-config.md) §4).

---

## 8. Open questions / to verify

- Whether `unidic-lite` (bundled, small) suffices vs full `unidic` for furigana accuracy —
  affects image size + `fugashi` config ([`19-ingestion-parse-furigana.md`](19-ingestion-parse-furigana.md)).
- Distroless runtime base as a later hardening step (needs MeCab libs copied explicitly).
- Pin an exact `pgvector/pgvector` image tag for dev reproducibility.

> Next: [`28-deployment-cloudbuild-cloudrun.md`](28-deployment-cloudbuild-cloudrun.md).
