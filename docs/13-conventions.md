# 13 — Conventions

> How code is organised and written so that every feature looks like it was written by one person.
> Coding agents follow this page through `.agents/rules/`.

## 1. Repository layout
```
nihonjung/
├── AGENTS.md / CLAUDE.md      agent guide and root guardrails (read first)
├── Makefile                   make check · make evals
├── docs/                      method tier (constitution, specs, ADR index, status) + vision tier
├── backend/
│   ├── app/                   core · db · models · schemas · repositories · services ·
│   │                          providers · routers · jobs/pipeline · prompts · realtime · utils
│   ├── tests/<domain>/        gated tests (fakes, scripted model output)
│   ├── evals/                 model evals (real Gemini, on demand)
│   ├── migrations/            Alembic, one table per file
│   └── docs/                  backend design docs 00–48 (normative), incl. the API contract
├── frontend/
│   ├── src/                   app · features · entities · shared · store
│   └── docs/                  PWA design docs 00–35 (normative)
└── .anycrew/ .claude/ .agents/   crew config, agents, skills, rules (generated; `anycrew sync`)
```
## 2. Layers and allowed imports
| Layer | May import | Must not |
|---|---|---|
| `routers` | `services`, `schemas`, `core` | touch the ORM session beyond commit, call providers, hold logic |
| `services` | `repositories`, `providers`, `schemas`, `utils`, `prompts` | import `routers`; call an external SDK directly |
| `repositories` | `models`, `db` | call providers or the model |
| `providers` | external SDKs, `core` | import `services` or `repositories` |
| `utils`, `services/*_rules.py` | standard library, `schemas` | any I/O — these are the pure, unit-tested rules |
| FE `features` | `entities`, `shared`, `store` | import another feature's internals |
| FE `entities` | `shared` | import `features` |

Enforced by: review today. Not yet mechanised (import-linter / eslint boundaries) — a gap in
`20-implementation-status.md`.
## 3. Patterns we use, and where
| Pattern | Where | Why |
|---|---|---|
| Provider adapter | `app/providers/*` | external systems behind one module each; fakes in tests |
| Repository | `app/repositories/*` | all SQL and the tenant filter in one place |
| LangGraph graph per model feature | `services/*_graph.py`, `kanji_explain_service.py` | orchestration is code, not conversation |
| Draft schema vs wire DTO | `KanjiExplainDraft` → `KanjiExplainOut` | the model fills only what a model may decide |
| Pure rules module beside the service | `services/kanji_explain_rules.py` | the same rules gate at runtime, in tests and in evals |
| Generate → check → retry once → fail honestly | `KanjiExplainService` | a wrong lesson is worse than a retry message |
| Injected browser APIs | `features/kanji/lib/clipPlayer.ts` | ordering logic testable in Node |
| Policy as configuration | `core/config.py` | model ids, voices, limits are settings, never literals |
## 4. Language conventions
<!-- Filled from the preset; edit freely. -->
### Backend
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

### Frontend
- React + Vite + TypeScript strict; pnpm only.
- Feature-Sliced layout: `app -> features -> entities -> shared`; import only downward.
- Wire types are hand-maintained in `entities/*/types.ts` and mirror `backend/docs/10-api-contract.md`; neither side invents fields.
- Server state only through TanStack Query hooks.
- Mobile-first; on desktop the same UI is centered at `max-w-[480px]`.
- Design values come from tokens; motion honors `prefers-reduced-motion`; WCAG-AA.
- Never show a JLPT level (N4/N5) in the UI.
- User-visible strings go through `shared/i18n` (`id` and `en`); no literal copy in components.
- No secrets in the browser; voice and translator are proxied through the api.
- Tests: Vitest for hooks and pure logic; test names cite the AC.
## 5. Git conventions
- Branch per spec; commit `feat(NNN): …` with `Tasks:` and `AC:` trailers; one task per commit.
- Never commit to `main` directly; `make check` green before a merge; evals recorded when a prompt changed.
