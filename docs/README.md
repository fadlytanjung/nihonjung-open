# NihonJung documentation

Specifications are the source of truth: code implements them, and both change together.

There are three tiers. The **method** tier (this folder, anycrew numbering) says how we work
and what is true today. The **vision** tier (this folder, the older `00–06` files) says what
the product is. The **design** tier (`backend/docs/`, `frontend/docs/`) is the normative design
of each pillar.

## Reading order

**New here:** [`00-overview`](00-overview.md) → [`00-constitution`](00-constitution.md) →
[`20`](20-implementation-status.md) → [`backend/docs/00`](../backend/docs/00-overview.md) /
[`frontend/docs/00`](../frontend/docs/00-overview.md).
**A coding agent starting a spec:** `AGENTS.md` → [`00-constitution`](00-constitution.md) → the
spec folder → the docs it links.

## Method tier (anycrew)

| # | Document | Answers |
|---|---|---|
| 00 | [Constitution](00-constitution.md) | The principles every change is checked against |
| 06 | [Model-backed features](06-agent-design.md) | Model/code boundary, every model call, guardrails |
| 13 | [Conventions](13-conventions.md) | Layout, layers, patterns, git |
| 15 | [Testing and evaluation](15-testing.md) | Test layers, the gate, evals and their results |
| 20 | [Implementation status](20-implementation-status.md) | What is actually built, and the gaps |
| — | [Specs](specs/README.md) | One folder per change: spec → plan → tasks |
| — | [ADRs](adr/README.md) | Index of decisions |
| — | [Glossary](glossary.md) | Terms |

## Where the other anycrew documents live in this repository

anycrew expects one numbered doc per topic. NihonJung already had them under other names; they
stay where they are, and this table is the map.

| anycrew doc | Here |
|---|---|
| 01 Brainstorm & decision, 03 PRD | [`00-overview.md`](00-overview.md), [`02-features.md`](02-features.md) (F1–F15), [`03-story-plan.md`](03-story-plan.md) |
| 02 Research | [`04-resources.md`](04-resources.md) |
| 04 Requirements traceability | AC ids in each spec; test names cite them. No central table yet |
| 05 Architecture | [`01-architecture.md`](01-architecture.md), [`backend/docs/01`](../backend/docs/01-architecture-and-runtime.md), [`frontend/docs/01`](../frontend/docs/01-architecture-and-decisions.md) |
| 09 Data model | [`backend/docs/05`](../backend/docs/05-database-schema.md) |
| 10 API contract | [`backend/docs/10`](../backend/docs/10-api-contract.md) (the FE/BE boundary) |
| 11 Frontend, 12 Design system | [`frontend/docs/26`](../frontend/docs/26-wireframes-and-ux-flows.md), [`frontend/docs/03`](../frontend/docs/03-design-system.md), [`frontend/docs/25`](../frontend/docs/25-motion-and-gamification.md) |
| 14 Security | [`backend/docs/12`](../backend/docs/12-security-and-quota.md) |
| 16 Infrastructure | [`backend/docs/26–28`](../backend/docs/28-deployment-cloudbuild-cloudrun.md), [`frontend/docs/20–22`](../frontend/docs/22-deployment-cloudbuild-ci.md) |
| 17 Observability | [`backend/docs/29`](../backend/docs/29-observability-and-cost.md) |

`05-linkedin-post.md` and `06-linkedin-post-ai-tutor.md` are marketing copy, not specs.
