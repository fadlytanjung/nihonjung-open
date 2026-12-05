# 32 — Personalized kanji due queue

**Status:** active. Plain FSRS `GET /srs/due` stays the default and canonical fallback;
`GET /srs/due/personalized` is the opt-in adaptive ordering powered by the learner's recall
history. Ships in two tiers: **`personalized_v1`** = deterministic recall-weighted ordering
(no LLM, always available); **`personalized_v2`** = LLM refinement on top of v1. v2 degrades to
v1, and v1 degrades to FSRS, on any error — the endpoint never 5xx's the study loop.

## Problem

`GET /srs/due` returns cards ordered by FSRS `due` time. That is correct for spacing, but
does not prioritize *which* due cards matter most for this learner today (weak readings,
recent skips, vocab overlap with their materials).

## Goal

Return up to **50 kanji cards** for a session where:

1. Every item is a real `cards` row (FSRS state is preserved).
2. Order is **LLM-suggested** within the due set (and optionally a small “rescue” slice of
   soon-due cards).
3. Grounding uses **our** data only: `kanji`, `vocab`, `kanji_recall_events`, `review_logs`,
   user persona fields (`ui_lang`, streak/level when available), and optional RAG snippets from
   `nihonjung_materials` (tenant-filtered).

## Non-goals (v1)

- Replacing FSRS scheduling math.
- Inventing kanji not in the user’s deck.
- JLPT labels in API or UI copy.

## API (proposed)

```
GET /srs/due/personalized?limit=50
```

Response: same `DueOut` shape; header `X-Due-Strategy: fsrs|personalized_v1|personalized_v2`.

Query params: `limit` (≤50), optional `session_goal` (`travel|work|review`), optional
`smart=llm` to request v2 (default v1 — deterministic, no token spend).

Fallback chain: v2 (LLM) → v1 (recall-weighted) → FSRS, each on error/timeout/quota, always 200.

## Recall-weighted score (`personalized_v1`, deterministic)

Pull a candidate set of due cards (limit×~1.6, capped) and score each from
`kanji_recall_events` in the last 14 days + FSRS state, then take the top `limit`:

```text
score = 3.0 * recent_wrong          # times wrong in 14d
      + 2.0 * recent_skipped        # times skipped in 14d
      + 1.5 * vocab_overlap         # kanji appears in the learner's vocab surfaces
      + 0.5 * overdue_days          # how late the FSRS due date is
      - 1.0 * recent_correct        # consecutive recent correct → push down
      - 0.05 * stability            # well-learned (high stability) → deprioritize
```

Ties break by FSRS `due` ascending (older first). This alone delivers the “miss it today →
it floats up tomorrow” loop without any LLM cost, and is the function the LLM (v2) reorders.
It is independently unit-testable (pure function over rows).

## Pipeline

```mermaid
sequenceDiagram
  participant API
  participant Srs as SrsService
  participant Persona as PersonaBuilder
  participant LLM as llm.py
  participant DB as Postgres

  API->>Srs: due_candidates uid limit 80
  Srs->>DB: due cards plus recall stats
  Srs->>Persona: build snapshot
  Persona->>DB: recall events vocab tags
  Srs->>LLM: rank due list structured output
  LLM-->>Srs: ordered card ids
  Srs-->>API: DueOut items max 50
```

### Persona snapshot (input to LLM)

| Field | Source |
|-------|--------|
| `ui_lang` | `users.ui_lang` |
| `weak_kanji` | chars with ≥2 `wrong`/`skipped` in last 14d |
| `strong_kanji` | last 3 `correct` production recalls |
| `due_card_summaries` | char, readings, meaning, stability, last outcome |
| `vocab_surfaces` | top N vocab from user materials (pgvector `chunks` + SQL) |
| `session_goal` | optional query param: `travel`, `work`, `review` |

### LLM contract

Use `app/providers/llm.py` with `with_structured_output`:

```python
class DueRankOut(BaseModel):
    card_ids: list[UUID]  # max 50, subset of candidates
    rationale: str  # logged, not shown in UI v1
```

Prompt file: `app/prompts/kanji_due_rank.md` (stub).

Hard rules in prompt:

- Only reorder IDs provided in the candidate list.
- Prefer kanji appearing in recent vocab surfaces.
- Deprioritize kanji with stability > 21 unless skipped recently.

## Quotas & caching

- Counts against **daily_token_limit** (estimate ~2k tokens per personalize call).
- The personalize call is slow (~5–8s) and costly, and re-ranking after a single review is
  pointless (it can resurface an easy/correct card mid-session). So the **v2 ranked card-id
  order is cached per user for `DUE_RANK_TTL` (12h ≈ once per day/session)**. Within the window
  every `/srs/due/personalized?smart=llm` call **reorders the live due set against the cached
  order** — no LLM, no tokens. Reviewed cards drop out; brand-new due cards fall to the end.
- Cache invalidates on deck rebuild (`/srs/bootstrap`). v1 (deterministic) is never cached —
  it's already cheap.
- **FE rule:** the review mutation must **not** invalidate the due query
  ([FE 27 §14b](../../frontend/docs/27-feature-kanji-rich-review.md)) — the session owns its
  in-memory queue, so invalidating mid-review would reshuffle the cards under the learner.
  But the query **must** use `staleTime: 0` + `refetchOnWindowFocus: false` so that **remounting
  the page (e.g. returning from another tab) refetches the LIVE due set** — reviewed cards drop
  out. Serving a stale snapshot here replays the original deck from the start and looks like the
  reviews were lost. The remount refetch is cheap: the server cache reorders the live due set
  without re-running the LLM.

## Observability

- LangSmith trace: `kanji_due_personalize`.
- Log `rationale` at info level for admin tuning.

## FE

- Opt-in toggle on Kanji home: “Smart order” → `useDueCards()` swaps to
  `/srs/due/personalized?limit=50` (v1 by default). See
  [FE 27 §14b](../../frontend/docs/27-feature-kanji-rich-review.md).
- Default remains `/srs/due` for predictability in tests; `X-Due-Strategy` surfaces a “Smart”
  badge when active.

## Acceptance

- AC-KANJI-DUE-1: Personalized endpoint returns ≤50 items, all were due.
- AC-KANJI-DUE-2: LLM timeout/quota → v1 (or FSRS) order, 200 response, header reflects strategy.
- AC-KANJI-DUE-3: No card_id outside candidate set in response.
- AC-KANJI-DUE-4: A kanji with recent `wrong`/`skipped` events ranks above a same-due kanji with
  only `correct` events (`test_recall_weighted_order`).
- AC-KANJI-DUE-5: `personalized_v1` makes **no** LLM/token call (`test_v1_no_token_spend`).

## Dependencies

- `kanji_recall_events` (doc 31) — shipped.
- User vocab / material embeddings — existing ingestion path.
