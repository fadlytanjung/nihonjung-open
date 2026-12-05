# Plan 003 — Candidate bar

## Approach
The conversion logic is two pure functions on each side, so it is tested without a browser or a
database: the server decides *which readings to look up* and *how to rank rows*; the client
decides *which part of the field is being converted* and *how to splice a choice in*.

## Slice 1 — Server: candidates from the library (AC-003-2, 4, 7, 8)
| # | Change | File(s) |
|---|---|---|
| 1 | `lookup_keys(q)` (suffixes, longest first) and `rank(...)` — pure | `backend/app/services/ime_service.py` |
| 2 | `ContentRepo.ime_rows(keys, prefix)` — `vocab` by reading, `kanji` by on/kun | `backend/app/repositories/content_repo.py` |
| 3 | `GET /ime/candidates?q=` → `ImeCandidatesOut` | `backend/app/routers/ime.py`, `backend/app/schemas/ime.py`, `backend/app/main.py` |

## Slice 2 — Client: the bar (AC-003-1, 3, 5, 6, 9)
| # | Change | File(s) |
|---|---|---|
| 1 | `trailingKana`, `applyCandidate`, `localCandidates` — pure | `frontend/src/shared/lib/ime.ts` |
| 2 | API + query hook (150 ms debounce) | `frontend/src/entities/ime/{api,types}.ts`, `frontend/src/shared/hooks/useImeCandidates.ts` |
| 3 | `CandidateBar`; `KanaField` renders it above the input | `frontend/src/shared/ui/CandidateBar.tsx`, `features/lessons/player/KanaField.tsx` |

## Contract and data changes
`backend/docs/10`: new `GET /ime/candidates?q=<kana>` → `{ "items": [ { "surface": "学生",
"reading": "がくせい", "replace": 4 } ] }`. `replace` is how many trailing characters of `q` the
surface stands for. No schema change, no migration; `vocab` is ~2.9k rows, so `reading = ANY(…)`
and a `LIKE 'prefix%'` need no index yet.

## Constitution check
| Principle | ✔ |
|---|---|
| P2 facts from code | ✔ no model anywhere in this feature |
| P9 contract | ✔ endpoint and types added on both sides in the same change |
| P10 quotas | ✔ not metered: DB only |
| P11 tenant isolation | ✔ `vocab`/`kanji` are the shared content library, read the same way as `/kanji/{char}/study` |
| P12 companion voice | ✔ no JLPT, no copy beyond an aria-label in `id`/`en` |

## Risks
1. Noise: common readings match many words. Capped at 8, exact before prefix, longest first.
2. Four exercises accept only a kanji spelling (spec, Summary). The bar makes them answerable;
   the rows should still get a kana alternative.
3. New frontend dev dependencies: `jsdom`, `@testing-library/react`, `@testing-library/user-event`
   — the stack `frontend/docs/23` already planned.
