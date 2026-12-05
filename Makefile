# NihonJung — root gates (docs/15-testing.md). `make check` is what CI runs and what every task
# must leave green. It never calls a real external service; evals are separate and on demand.
.PHONY: help setup dev check lint test evals evals-facts

help:
	@echo "make setup        - install backend (uv) and frontend (pnpm) deps"
	@echo "make check        - all gates: lint, types, tests (backend + frontend)"
	@echo "make lint         - ruff + mypy + tsc"
	@echo "make test         - pytest + vitest"
	@echo "make evals-facts  - model evals, deterministic metrics only (real Gemini, no judge)"
	@echo "make evals        - model evals incl. the judged rubric (real Gemini; not a gate)"

setup:
	cd backend && uv sync --group evals
	cd frontend && pnpm install

dev:
	$(MAKE) -C backend dev

lint:
	cd backend && uv run ruff check . && uv run mypy app --no-error-summary
	cd frontend && pnpm run typecheck

test:
	cd backend && uv run pytest
	cd frontend && pnpm run test

check: lint test

evals-facts:
	cd backend && uv run --group evals pytest evals -m "eval and not judged" -p no:cacheprovider

evals:
	cd backend && uv run --group evals pytest evals -p no:cacheprovider
