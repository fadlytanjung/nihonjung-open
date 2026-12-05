# backend/36 — Kanji card delivery & scheduling (the "card game" rework)

> **Status: design (analysis + proposal), not yet implemented.** Root-causes "we keep seeing the
> same / similar kanji even after rating Hard," and proposes the **coverage-first card-game**
> delivery the owner wants. Builds on — and partially supersedes the *delivery* parts of —
> [`24-srs-fsrs-service.md`](24-srs-fsrs-service.md) and
> [`32-kanji-due-personalization.md`](32-kanji-due-personalization.md). FSRS itself stays; how we
> *grow the deck* and *fill a session* changes. Frontend companion:
> [`frontend/docs/30-kanji-card-delivery-and-skeleton.md`](../../frontend/docs/30-kanji-card-delivery-and-skeleton.md).

---

## 1. Symptom → root cause (measured on prod, 2026-06-03)

The owner reports: with 250+ kanji in the library, review keeps surfacing the **same/similar**
kanji, and rating a card **Hard** brings it back *sooner*, not later. Two independent bugs, both
confirmed against the prod DB:

| Finding (prod) | Value |
|----------------|-------|
| Kanji in the content library (`kanji`) | **262** |
| Account A kanji **cards** | **50** (49 due now) — `new=16, learning=31, review=3` |
| Account B kanji cards | **50** (all due) — `new=21, learning=29` |
| Account C kanji cards | **15** (all due, 14 new) |

### Root cause A — the deck never grows past the one-time bootstrap
Cards are minted **only** by `SrsService.bootstrap_kanji(limit=50)` (`/srs/bootstrap`, default
50, cap 200). Nothing else mints. The session path (`due_personalized`) only *ranks existing due
cards* — it never mints. So a user has **15–50 cards out of 262**; the other ~210 kanji have no
`cards` row and **can never appear**. The pool the learner cycles is tiny and frozen.

### Root cause B — intraday "learning-step" churn makes Hard reappear immediately
`SrsService` uses a default `Scheduler()`. py-fsrs v6 defaults to
`learning_steps=(1 min, 10 min)`, `relearning_steps=(10 min,)`. A card in `new`/`learning` state
(which is **47 of account A's 50**) reviewed:

- **Again/Hard** → repeats the 1-min step → `due ≈ now + 1 min` → **back this session**,
- **Good** → 10-min step → back in ~10 min,
- **Easy** → graduates to a multi-day interval (the only escape).

`due_cards` returns everything with `due <= now()` ordered by `due`. So freshly-rated cards (esp.
**Hard**, which gets the *shortest* step) are immediately due again and re-surface. This is
textbook FSRS-for-cramming behavior — but it's the **opposite** of what the owner wants, and with
a 50-card pool it feels like "the same few kanji forever."

> Net: tiny frozen deck (A) × intraday churn that favors Hard (B) = "same kanji, and the hard ones
> come back fastest."

---

## 2. The model we're adopting — a coverage-first card game

The owner's mental model (verbatim intent):

- We have 262 kanji; **per-user hardness is per-kanji** — don't globally label difficulty, let each
  user's history decide (FSRS already does this per user-card).
- "Mix all cards, the user picks one and says *hard* → it goes to a cooldown slot and **won't come
  back for a while**; *easy* → skips for longer. Keep dealing **cards not seen yet** until the
  whole deck has been seen, then reshuffle — and recently-hard cards stay out of the next mix for
  a bit."
- A session is **15 cards**; the user neither knows nor cares which — "deal any cards not seen
  yet."

Two firm rules fall out of this, and they're exactly the two fixes for §1:

1. **The whole library is the deck.** Every kanji a user is meant to learn has a card.
2. **No card repeats within a sitting/day.** Rating a card (any rating) puts it on a cooldown of
   **≥ 1 day**; Hard = short cooldown (back soon, but *not today*), Easy = long. Sessions are
   filled **coverage-first**: brand-new + longest-unseen cards first, so you traverse all 262
   before repeats.

We **keep FSRS** for the across-day intervals (it personalizes hardness per user-card, which is
precisely the owner's "hard-for-me-not-for-you" requirement). We only (a) grow the deck and
(b) remove the intraday churn so FSRS's day-level schedule is what the learner actually feels.

---

## 3. Design

### 3.1 Sparse per-user cards + a virtual catalog (scalable — do NOT pre-mint)
The deck is **conceptually** the whole `kanji` library, but we **never materialize a card per
kanji per user** — that's catalog × users rows (5k kanji × 1k users = 5M rows of mostly-untouched
cards). Instead:

- **Unseen kanji are virtual** — read straight from the `kanji` table (`kanji_without_cards`,
  ordered common/enriched-first). No row exists until the kanji is actually dealt.
- **`cards` rows are sparse — only kanji the learner has been *dealt* get one.** The session
  builder **lazily mints just enough** new cards to top up the per-session new budget
  (`_mint_new_cards`, ≤ `session_new_kanji_max`), reusing any already-minted-but-unreviewed new
  cards first. So a user who has studied 300 kanji has ~300 card rows (+ a ≤budget buffer), not
  5,000; a user who never studies kanji has **zero**. Storage scales with real engagement, not the
  catalog.
- New cards are minted `fsrs_state={}`, `due = now`, `origin="deal"`.
- **`bootstrap_kanji` is no longer a full pre-mint** — it just deals a starter batch via the same
  lazy path (optional; the session builder is self-sufficient).

> This directly answers the scale objection: *"why a deck if we can read from the `kanji` table?"*
> We do read unseen kanji from the table; the only per-user rows are the **sparse FSRS state for
> kanji actually studied**, which is the irreducible state a spacing scheduler needs (the
> alternative — replaying `review_logs` to recompute stability every request — is strictly more
> expensive).

### 3.2 Kill intraday churn — schedule in days, never minutes
Configure the scheduler with **no learning/relearning steps**:

```python
# app/services/srs_service.py
self.scheduler = scheduler or Scheduler(
    learning_steps=(),     # new card's first rating schedules by interval (≥ 1 day), no 1/10-min loops
    relearning_steps=(),   # a lapse also reschedules in days, not minutes
    # desired_retention / parameters unchanged
)
```

Effect (with a 1-day interval floor): the **first** rating of any card yields a day-level `due`,
so **nothing reappears the same session/day** regardless of Hard/Again. Across days FSRS still
does the right thing — Hard → sooner (≈1–2 d), Good → a few days, Easy → longer — which *is* the
owner's "Hard comes back in a couple days, Easy skips longer" table, now emergent instead of
fought.

> Trade-off: we lose true intraday "relearn a lapsed card in 10 min." For a travel/life companion
> (not exam cramming) that's the right call, and it's reversible per-user later. Same-day "I want
> to drill this again" is a separate *practice* affordance, not the streak/review loop.

### 3.3 Coverage-first session builder (the "deal 15" logic)
When `due_personalized` builds/freezes a session, select from the **eligible pool** in this order
(this is the only real new logic):

1. **New (unseen) front:** `new_due_cards` = the user's `cards` with `last_reviewed_at IS NULL`
   and `due <= now()` (these are the lazily-dealt-but-unreviewed cards), topped up from the `kanji`
   catalog via `_mint_new_cards` to the per-session budget (`session_new_kanji_max`). These keep
   their catalog order (common-first) — nothing to personalize on an unseen card.
2. **Review fill:** `review_due_cards` = `cards` with `last_reviewed_at IS NOT NULL` and
   `due <= now()`, **longest-unseen first** (`last_reviewed_at ASC`), then recall-weight /
   optional LLM ordering (doc 32) as the within-reviews refinement.
3. **Select:** `sel_new[:budget] + sel_review[: limit - len(sel_new)]` (early on, no reviews →
   backfill with more new up to `session_card_count`), interleave hard/comfortable for pacing
   (`_weave`/`compose_session`), freeze into the `study_sessions` row (stable across reloads,
   re-mints only on completion or local-day rollover, doc 32).

This makes a session "unseen kanji first, then the ones you haven't touched in the longest" —
you traverse the catalog before repeating, exactly the card-game feel, **without** a materialized
deck.

### 3.4 New-card introduction pace
A per-session cap, `session_new_kanji_max` (default **10**), bounds new cards so a session isn't a
wall of 15 brand-new kanji; the rest is filled from due reviews (longest-unseen). Early on (no
reviews yet) a session backfills to `session_card_count` with new cards. This same cap is what
keeps minting sparse (§3.1) — we only ever mint up to the budget per fresh session, reusing
unreviewed ones.

### 3.5 The "when does it appear again?" table (what the owner asked to see)
This is just FSRS's per-user-card schedule once §3.2 is in place — surfaceable per card for
transparency / the AI layer:

| Rating | New card → next due | A maturing card → next due |
|--------|---------------------|----------------------------|
| Again  | ~1 day              | short (lapse, ≥1 day)      |
| Hard   | ~1–2 days           | < its current interval, ≥1 day |
| Good   | ~3–4 days           | interval × stability       |
| Easy   | ~1 week+            | longest                    |

(Exact numbers come from FSRS stability/difficulty per user-card — *not* hardcoded — so "kasa is
easy for me, hard for you" is honored automatically.)

### 3.6 AI personalization layer (unchanged seam, better inputs)
`kanji_due_rank` (doc 32) already re-orders the due set with an LLM over recall history. It stays a
**thin ordering layer on top of the eligible pool** from §3.3 — now meaningfully useful because the
pool is the whole library, not 50 cards. No raw Gemini calls (ADR-015); cached + fallback to the
deterministic `recall_weighted_score` order. The manual coverage-first rule works **without** AI;
AI only refines ordering.

---

## 4. "Do we still need bootstrap / a deck?" — no full deck; sparse + lazy
The original bug was bootstrap being the *only* minting path **and** capped at 50. The fix is **not**
"mint everything" (that just trades a too-small deck for a too-huge one) — it's **lazy, sparse
minting**:

- The catalog (`kanji`) is the source of unseen cards; nothing is pre-materialized.
- The session builder mints **only the few new cards it's about to deal**, topped up to the
  per-session budget, reusing unreviewed ones — so rows ≈ kanji studied.
- `bootstrap_kanji` is demoted to an optional "deal a starter batch"; nothing depends on it.

So "bootstrap from 50" becomes "deal lazily from the catalog, keep per-user state sparse."

---

## 5. Changes (data model · API · migration)

- **`cards`** (migration `0034`): add `last_reviewed_at` (nullable timestamptz, backfilled from
  `review_logs`) + index `(user_id, last_reviewed_at, due)` for the coverage-first read. One table
  per migration (rule 11), `op.*` builders, timestamp-named.
- **Settings** (`app/core/config.py`): `session_new_kanji_max: int = 10`; keep
  `session_card_count = 15`. Scheduler step config in §3.2.
- **`SrsService`**: days-only scheduler (§3.2); `_mint_new_cards` (sparse lazy mint, §3.1);
  `bootstrap_kanji` demoted to a starter batch; coverage-first session builder (§3.3/§3.4).
- **`SrsRepo`**: `kanji_without_cards(limit)` (virtual catalog read), `new_due_cards` /
  `review_due_cards` (the coverage-first split), `add_cards` (bulk), `write_review` sets
  `last_reviewed_at`.
- **API**: contract unchanged — `/srs/due/personalized?limit=15` still returns `DueOut`; only the
  *selection* changes. `/srs/bootstrap` still works (optional starter batch).
- **No vector-store / content changes.**

## 6. Acceptance criteria
- **Storage is sparse:** a fresh user has **0** cards; after studying N kanji they have ≈ N rows
  (+ ≤`session_new_kanji_max` buffer) — never catalog × users. (Verified: fresh user mints 10, not
  262.)
- Within one day, **no card appears twice** regardless of rating. (Verified: Again/Hard→1d,
  Good→2d, Easy→7d for a new card.)
- Rating **Hard** schedules a card **≥ 1 day out** (never same-session); Easy > Good > Hard ≥ Again.
- Over consecutive sessions a user sees **new / longest-unseen** kanji before any repeat — i.e.
  works through the catalog.
- Streak/achievement rules (doc 33, 15/15 round) still hold.

## 7. Rollout & backfill
- **No backfill needed.** Existing users keep their 15–50 cards; the session builder lazily deals
  *more* new kanji from the catalog as they study (sparse growth). No mass mint.
- Their existing `new`/`learning` cards get day-level dues on next review (§3.2) and stop churning.
- Migration `0034` backfills `last_reviewed_at` from `review_logs` so existing decks order
  correctly from day one.
- Ship behind a quick check: verify a fresh user mints ≤budget (not the catalog) and "no same-day
  repeat" on a test account (both verified locally).

## 8. Research notes (why this is the standard shape)
- **FSRS** (py-fsrs v6) is a *spacing* model; its default `learning_steps` exist for Anki-style
  intraday relearning. Setting `learning_steps=()` is the documented way to get "schedule in days,
  no same-day reviews" — used by learners who dislike intraday repeats. We keep FSRS's
  per-user-card stability/difficulty (the personalization the owner wants).
- **Anki/Leitner** parallels: Anki caps **new cards/day** and **doesn't repeat a card the same day**
  unless it's in learning steps — §3.2 + §3.4 reproduce exactly that, which is the "card game"
  feel. We deliberately favor *coverage* (breadth) early, which matches a "companion" product over
  an exam crammer.

---

> See also: FSRS service [`24`](24-srs-fsrs-service.md) · due personalization
> [`32`](32-kanji-due-personalization.md) · kanji rich review [`31`](31-kanji-rich-review.md) ·
> streak [`33`](33-streak-and-activity.md) · frontend session + skeleton
> [`frontend/docs/30`](../../frontend/docs/30-kanji-card-delivery-and-skeleton.md).
