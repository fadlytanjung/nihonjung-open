---
trigger: glob
description: Frontend conventions for NihonJung — FastAPI + LangGraph backend, React/Vite PWA.
globs: frontend/src/**
---
<!-- anycrew:generated from anycrew/rules — edit the source and run `anycrew sync` -->

# Frontend conventions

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
