# backend/24 — SRS / FSRS Service

> Spaced-repetition scheduling with **FSRS** (`py-fsrs`), server-authoritative (ADR-005):
> online review, card minting (from speaking feedback, drills, reader), the spoken-reading
> check (F5), and the **offline sync/merge** that reconciles the client's optimistic queue.
> Powers `/srs/*` ([`10-api-contract.md`](10-api-contract.md) §7).

---

## 1. Card state (`fsrs_state` JSONB)

```python
# app/services/srs_service.py
from fsrs import Scheduler, Card as FsrsCard, Rating, State

# fsrs_state shape stored on cards.fsrs_state (JSONB), opaque to the DB:
#   {stability, difficulty, state, step, reps, lapses, last_review}
RATING = {1: Rating.Again, 2: Rating.Hard, 3: Rating.Good, 4: Rating.Easy}

class SrsService:
    def __init__(self, repo, scheduler: Scheduler | None = None):
        self.repo = repo
        self.scheduler = scheduler or Scheduler()        # default FSRS params (tunable later)

    def _to_fsrs(self, state: dict, due) -> FsrsCard:
        return FsrsCard(**state, due=due) if state else FsrsCard()

    def _apply(self, state: dict, due, rating: int, when):
        card = self._to_fsrs(state, due)
        card, log = self.scheduler.review_card(card, RATING[rating], review_datetime=when)
        new_state = {k: getattr(card, k) for k in
                     ("stability","difficulty","state","step","reps","lapses","last_review")}
        return new_state, card.due
```

The **server owns the math**; the client mirrors it with `ts-fsrs` only for optimistic UI
([`frontend/docs/04-state-management.md`](../../frontend/docs/04-state-management.md) §5).

---

## 2. Online review

```python
    async def review(self, uid, *, card_id, rating, reviewed_at, mode, spoken_reading=None):
        card = await self.repo.get_card(uid, card_id)         # ownership-checked
        if card is None: raise AppError("not_found", 404, "Card not found")

        spoken_correct = None
        if mode == "spoken":                                  # F5 spoken-reading drill
            spoken_correct = self._check_reading(card, spoken_reading)
            if not spoken_correct: rating = 1                 # wrong reading → Again

        new_state, next_due = self._apply(card.fsrs_state, card.due, rating, reviewed_at)
        await self.repo.write_review(card, new_state, next_due, rating, mode,
                                     spoken_reading, spoken_correct, reviewed_at)
        return ReviewOut(card_id=str(card.id), next_due=next_due,
                         fsrs_state=new_state, spoken_correct=spoken_correct)
```

`write_review` updates `cards.fsrs_state`/`due` and inserts a `review_logs` row in one
transaction ([`08-repositories.md`](08-repositories.md), schema §6).

### Spoken-reading check (F5)
```python
    def _check_reading(self, card, spoken: str | None) -> bool:
        if not spoken: return False
        expected = self._expected_readings(card)              # kanji on/kun or vocab reading
        return _normalize_kana(spoken) in {_normalize_kana(r) for r in expected}
```
The spoken text comes from a short Live/STT turn (reuses the voice stack); the check is
kana-normalized (hiragana/katakana, long-vowel tolerant). Misreadings re-enter the queue.

### Production check (phase 2 — F3/F4)
Typed kana recall uses the same normalization via `POST /srs/check` **before** FSRS write.
The client always reveals the answer after check (correct or not); the learner then submits
`POST /srs/review` with their self-chosen FSRS rating plus `production_answer` /
`production_correct` metadata. See [`31-kanji-rich-review.md`](31-kanji-rich-review.md).

---

## 3. Card minting

Cards are created from multiple origins, deduped per content item
(`uq_cards_user_{kanji,vocab,grammar}`, schema §6):

```python
    async def mint(self, uid, *, items: list["MintSpec"], origin: str) -> list[str]:
        created = []
        for it in items:
            if await self.repo.card_exists(uid, it.ref):      # idempotent
                continue
            card = Card(user_id=uid, card_type=it.card_type, origin=origin,
                        fsrs_state={}, due=utcnow(), **it.ref_kwargs())   # new card due now
            created.append(await self.repo.add_card(card))
        return created
```

| Origin | Trigger | Doc |
|--------|---------|-----|
| `ingest` | kanji/vocab/grammar from a source | [`20`](20-ingestion-chunk-embed-upsert.md) |
| `speaking_feedback` | retired — F2 speaking→SRS won't ship | — |
| `drill` | retired — drills superseded by lessons (F15) | [`42`](42-lessons-delivery-api.md) |
| `reader` | tap-to-define add-to-deck (F8) | [`14`](14-rest-srs-reader.md) |

---

## 4. Offline sync / merge (ADR-005)

The client queues reviews offline ([`frontend/docs/10-offline-sync-indexeddb.md`](../../frontend/docs/10-offline-sync-indexeddb.md))
and flushes via `POST /srs/sync`. The server is authoritative and **idempotent**:

```mermaid
flowchart TD
    A[client offline reviews queued] --> B[POST /srs/sync - batch with client_id]
    B --> C{client_id already applied?}
    C -->|yes| D[skip - return prior result]
    C -->|no| E[order batch by reviewed_at]
    E --> F[replay FSRS per card in time order]
    F --> G[write cards + review_logs]
    G --> H[return applied + conflicts]
```

```python
    async def sync(self, uid, reviews: list["SyncReviewItem"]) -> "SyncOut":
        applied, conflicts = [], []
        for r in sorted(reviews, key=lambda x: x.reviewed_at):     # apply in real order
            if await self.repo.review_already_applied(r.client_id):  # idempotency (uq)
                applied.append(await self.repo.prior_result(r.client_id)); continue
            card = await self.repo.get_card(uid, r.card_id)
            if card is None: conflicts.append({"client_id": r.client_id, "reason": "missing_card"}); continue
            new_state, next_due = self._apply(card.fsrs_state, card.due, r.rating, r.reviewed_at)
            await self.repo.write_review(card, new_state, next_due, r.rating, r.mode,
                                         None, None, r.reviewed_at, client_id=r.client_id)
            applied.append(SyncApplied(client_id=r.client_id, card_id=str(card.id),
                                       next_due=next_due, fsrs_state=new_state))
        return SyncOut(applied=applied, conflicts=conflicts)
```

- **Deterministic merge:** reviews are replayed in `reviewed_at` order so the FSRS state
  matches what would have happened online; `client_id` makes replays safe (no double-apply).
- The client adopts the returned authoritative `fsrs_state`/`next_due`, discarding its
  optimistic estimate.

---

## 5. Due queue
`GET /srs/due` reads `ix_cards_user_due (user_id, due) WHERE NOT suspended`
([`08`](08-repositories.md) §4) — fast, index-only. Card front/back payloads are assembled from
the referenced content (kanji/vocab/grammar) + furigana.

## 6. Acceptance criteria (trace F3/F5, stories 2-1..2-4)
| AC | Test |
|----|------|
| Intervals update per rating | `test_fsrs_apply_ratings` |
| Offline reviews reconcile losslessly | `test_sync_replay_order`, `test_sync_idempotent` |
| Spoken reading clears/flags a card | `test_spoken_reading_check` |
| No duplicate cards per content | `test_mint_dedupe` |

## 7. Open questions / to verify
- FSRS parameter optimization from review history (later; default params for MVP).
- Conflict policy when a card was deleted server-side but reviewed offline (currently
  reported as a conflict, dropped).

> Next: [`25-providers-and-integrations.md`](25-providers-and-integrations.md).
