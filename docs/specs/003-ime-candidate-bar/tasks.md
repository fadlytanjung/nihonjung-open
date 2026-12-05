# Tasks 003 — Candidate bar

## Slice 1 — Server
- [x] **T003-01** **TDD** `lookup_keys` and `rank`: `tests/lessons/test_ime_service.py`. (AC-003-2, 4, 8)
- [x] **T003-02** `ContentRepo.ime_rows`, schema, router `GET /ime/candidates`, registered in `main.py`. (AC-003-7)

## Slice 2 — Client
- [x] **T003-03** **TDD** `ime.ts` pure functions: `shared/lib/ime.test.ts`. (AC-003-1, 3, 5, 6)
- [x] **T003-04** API, hook, `CandidateBar`, `KanaField` integration; kanji recall untouched. (AC-003-1…6, 9)

## Close
- [x] **T003-05** `backend/docs/10`.
- [x] **T003-06** `frontend/docs/32` §3.7a; HTTP-level test `tests/lessons/test_ime_route.py`; rendered test `KanaField.test.tsx` (stands in for the manual check — no browser was available).
- [x] **T003-08** Bar on the kanji recall input: card kanji filtered, picks checked as readings; `KanaInput.test.tsx`; verified in a real Chrome against the dev app. (AC-003-9, AC-003-10)
- [x] **T003-07** Completions on the tail of a sentence (`わたしはがくせ` → 学生), found while writing the route test. (AC-003-4)
- [x] **T003-99** Update `docs/20-implementation-status.md`.
