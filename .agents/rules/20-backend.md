---
trigger: glob
description: Backend conventions for NihonJung — FastAPI + LangGraph backend, React/Vite PWA.
globs: backend/**/*.py
---
<!-- anycrew:generated from anycrew/rules — edit the source and run `anycrew sync` -->

# Backend conventions

- Python 3.12, `uv` only (`uv sync`, `uv run`); commit `uv.lock`.
- Lint with ruff (line length 100); mypy on `app/` (strict on `services/` and `repositories/`).
- Layers: `routers -> services -> repositories / providers`; external SDKs only through `app/providers/`. Routers are thin: validate, one service call, map the result. Never add flat modules in `app/` root.
- Pydantic v2 models at every boundary (API, LLM output, persistence). Wire JSON is `snake_case`; IDs are UUIDv7.
- All LLM calls go through `app/providers/llm.py` (`LLMProvider.structured(Schema)`); prompts live in `app/prompts/*.md`, never in code (ADR-015).
- Quota is checked before every metered call and recorded after it (`QuotaService`).
- Every vector search or shared-content read carries the visibility/owner filter (ADR-009).
- One table per Alembic migration, `op.*` builders only, timestamp-named.
- Tests in `backend/tests/<domain>/`; test names cite the AC (`test_ac001_3_…`). The gated suite never calls a real external service.
- Evals live in `backend/evals/`, run on demand with a real model, and never gate merges (docs/15).
