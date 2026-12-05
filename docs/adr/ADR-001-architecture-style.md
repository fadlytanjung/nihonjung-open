# ADR-001 — Architecture style: Layered (n-tier)

**Status:** Proposed (chosen at `anycrew init`; confirm or change with `/crew-patterns`) · **Date:** 2026-11-15 · **Deciders:**

## Context
NihonJung: A private, RAG-grounded Japanese-learning PWA: a practical Japanese companion for travel, work and life in Japan.

This record describes the style the code already has, written down when anycrew was adopted
(2026-11-15), so that specs have a named shape to follow. The backend is layered —
`routers → services → repositories / providers` (`backend/CLAUDE.md`, `docs/13-conventions.md`
§2) — built by one person, on one Cloud Run image, with a handful of integrations each behind a
provider module. Nothing here is a new decision; the owner accepts or replaces it.

## Options considered
| Option | What it costs | What it gives |
|---|---|---|
| **Layered (n-tier)** (chosen) | Watch for: Anaemic domain; 'utils' layers; every change touching every layer. | A small team builds a CRUD-heavy product with few integrations. |
| Alternatives | see `skills/crew-patterns/references/architecture-styles.md` | compared by `/crew-patterns` against the forces |

## Decision
Presentation -> application -> domain -> data, each layer calling only the one below.

Avoid this style when: Business rules keep leaking into controllers or SQL; several entry points share use cases.

## Consequences
- Good: every spec's plan has a shape to follow; the layer rules in `docs/13-conventions.md` and
  `.agents/rules/10-architecture-boundaries.md` apply to it.
- Bad: chosen before the PRD; revisit when the forces are written down.

## How to revisit
Run `/crew-patterns` after `/crew-prd`. If the style changes, supersede this ADR with a new one.
