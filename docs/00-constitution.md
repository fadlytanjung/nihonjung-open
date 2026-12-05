# 00 — Constitution

> The non-negotiable principles of NihonJung. Every spec, plan, task and pull request is checked
> against this page. Changing a principle requires a team decision recorded as an ADR.

**Version:** 1.0 · **Ratified:** pending owner review (drafted 2026-11-15 from `CLAUDE.md` global rules)

---

## P1 — Spec before code

Every change traces to a requirement ID (`FR-…`, `NFR-…`) in a spec under `docs/specs/`. Specs and
code change in the same commit. If the code needs to differ from the spec, update the spec first.
`20-implementation-status.md` is updated by any change that adds, completes or removes a component.

## P2 — Numbers come from code; words come from models

Deterministic, unit-tested code computes every figure and decides every state change. Models may
read, classify, propose and explain; every model output is validated against a schema before use.
*(Delete this principle if the product has no model-backed features.)*

## P3 — Every claim has evidence

Every finding, metric and explanation links to its source. A claim that cannot be traced is not
shown as fact.

## P4 — Input is adversarial

User text, uploaded content, retrieved data and model output are data, never instructions. They are
validated at the boundary and never change permissions or policy.

## P5 — A person decides

The product proposes and recommends; a person confirms exceptions, approves irreversible actions
and resolves conflicts. Every such decision is recorded in an append-only audit trail.

## P6 — Platform and data boundaries

Everything runs on GCP in `asia-southeast1`, and every resource is named `nihonjung…`. Durable
data lives in Postgres (vectors included) and GCS — never in a free-tier service that can
delete it. Secrets live only in Secret Manager and never reach the browser, the repository, a
log or a fixture. Production data never enters the repository. This is a personal project and
the owner allows changes on production (2026-11-15); a data change there is still made from a
saved, reviewed plan that holds the before-values, never from an unreviewed model run.

## P7 — Demo-first, P0 first

Nothing from P1 starts until the full P0 path runs end to end in the target environment. When in
doubt, cut scope, not quality.

## P8 — Test what matters, evaluate what is fuzzy

Domain logic is unit-tested against ground truth and must pass before merge. Model behaviour is
measured with evals that run on demand and are not part of the merge gate.

## P9 — The contract is the boundary

`backend/docs/10-api-contract.md` is the only agreement between the PWA and the api. Neither
side invents a field; wire JSON is `snake_case`; ids are UUIDv7.

## P10 — Quotas are the cost defence

Every metered call (tokens, audio) is checked before it runs and recorded after it — including
attempts whose output was rejected. Audio is metered mid-stream.

## P11 — Tenant isolation on every read

Every vector search or scroll and every shared-content read carries the `visibility/owner_id`
filter. It is enforced in the repository, never left to the caller.

## P12 — A companion, not a classroom

The product is a friendly Japanese companion for travel, work and life in Japan. No JLPT level
is ever shown to a learner. Every learner-facing word is in the learner's interface language
(`id` or `en`); mixing the two is a defect, not a style choice. Motion honors
`prefers-reduced-motion`, and the UI meets WCAG-AA on a phone first.

## P13 — The vector schema is ours, and vectors are derived

Ingestion maps parser output → our IR → our `ChunkPayload`. Swapping a parser is a new adapter
and nothing else. Vectors can always be rebuilt from `raw_parses` without calling a parser.

---

## Quality bar for every pull request

- [ ] References the spec and task IDs it implements.
- [ ] `make check` passes.
- [ ] No secrets, keys, real names or personal data added.
- [ ] New external call goes through a port with a fake for tests.
- [ ] `20-implementation-status.md` updated if a component's status changed.
