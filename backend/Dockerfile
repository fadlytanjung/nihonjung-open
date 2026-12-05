# syntax=docker/dockerfile:1.7

# ── Stage 1: builder — resolve + install deps into a venv ────────────────────
FROM python:3.12-slim-bookworm AS builder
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
FROM python:3.12-slim-bookworm AS runtime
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
# Clean up venv cache to reduce image size (keep .dist-info for package metadata)
RUN find /opt/venv -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
RUN find /opt/venv -type f -name '*.pyc' -delete 2>/dev/null || true
COPY --from=builder /app/app ./app
COPY --from=builder /app/migrations ./migrations
COPY --from=builder /app/alembic.ini ./alembic.ini
# Create data directory and set permissions
RUN mkdir -p /app/data/raw /app/data/cache && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080
# Cloud Run injects $PORT; bind it. Default run target = api service.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
