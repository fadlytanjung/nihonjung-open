# backend/14 — REST: SRS & Reader

> Handlers for `/srs/due`, `/srs/review`, `/srs/sync`, `/srs/check`, `/srs/bootstrap`,
> `/kanji/:char`, `/kanji/suggest`, `/kanji/:char/audio`, `/kanji/:char/explain`,
> `/reader/passages/:id`, `/reader/define` (contract [`10-api-contract.md`](10-api-contract.md) §7).
> Thin wrappers over the SRS service ([`24-srs-fsrs-service.md`](24-srs-fsrs-service.md)) and a
> `ReaderService`. Rich-review endpoints are specified in
> [`31-kanji-rich-review.md`](31-kanji-rich-review.md). SRS routes are **not token-metered**
> (no LLM); spoken review counts audio elsewhere; `/kanji/:char/explain` **is** token-metered.

---

## 1. SRS handlers

```python
# app/routers/srs.py
from fastapi import APIRouter, Depends
from app.core.deps import CurrentUserDep, SessionDep
from app.schemas.srs import ReviewIn, ReviewOut, SyncIn, SyncOut
from app.services.srs_service import SrsService

router = APIRouter(tags=["srs"])

@router.get("/srs/due")
async def due(user: CurrentUserDep, session: SessionDep, deck: str | None = None, limit: int = 50):
    return await SrsService(SrsRepo(session)).due(user.id, deck=deck, limit=limit)

@router.post("/srs/review", response_model=ReviewOut)
async def review(body: ReviewIn, user: CurrentUserDep, session: SessionDep):
    out = await SrsService(SrsRepo(session)).review(
        user.id, card_id=body.card_id, rating=body.rating, reviewed_at=body.reviewed_at,
        mode=body.mode, spoken_reading=body.spoken_reading)
    await session.commit()
    return out

@router.post("/srs/sync", response_model=SyncOut)
async def sync(body: SyncIn, user: CurrentUserDep, session: SessionDep):
    out = await SrsService(SrsRepo(session)).sync(user.id, body.reviews)   # idempotent (client_id)
    await session.commit()
    return out
```

- **`/srs/due`** is index-only (`ix_cards_user_due`); assembles front/back payloads from the
  referenced kanji/vocab/grammar + furigana.
- **`/srs/sync`** replays the offline queue in `reviewed_at` order, idempotent by `client_id`
  (ADR-005). The service owns the FSRS math; the handler just commits.
- **Ownership** is enforced in the repo (`get_card` checks `user_id`), never trusting the body.

---

## 2. Kanji & reader handlers

```python
# app/routers/kanji.py
from fastapi import APIRouter, Query
from app.core.deps import CurrentUserDep, SessionDep
from app.schemas.reader import KanjiOut, PassageOut, DefineOut
from app.services.reader_service import ReaderService

router = APIRouter(tags=["reader"])

@router.get("/kanji/{char}", response_model=KanjiOut)
async def kanji(char: str, user: CurrentUserDep, session: SessionDep):
    return await ReaderService(session).kanji(char)        # ref data + mnemonic + examples

@router.get("/reader/passages/{passage_id}", response_model=PassageOut)
async def passage(passage_id: str, user: CurrentUserDep, session: SessionDep,
                  furigana: str = Query("smart", pattern="^(off|all|smart)$")):
    # "smart" needs the caller's retention → service reads their SRS to decide show_ruby per token
    return await ReaderService(session).passage(user.id, passage_id, furigana_mode=furigana)

@router.get("/reader/define", response_model=DefineOut)
async def define(user: CurrentUserDep, session: SessionDep,
                 surface: str, lesson: int | None = None):
    return await ReaderService(session).define(user.id, surface=surface, lesson=lesson)
```

- **Smart furigana:** `ReaderService.passage` joins the passage's tokens against the user's
  `cards` retention; `show_ruby=true` only for kanji below threshold. Tokens carry
  `vocab_id` so tap-to-define is one more call (or inlined).
- **`/reader/define`** returns reading, ID/EN gloss, mnemonic, source chip, and `addable`
  (→ the client can mint a card via `/srs/review`-adjacent mint path).
- All content reads honor the visibility filter ([`08-repositories.md`](08-repositories.md) §5).

---

## 3. Card minting endpoints

Minting from reader/drills reuses the SRS service. The contract exposes minting via
`POST /speaking/sessions/:id/cards` (F2) and an add-to-deck on define/grade; both call
`SrsService.mint(... origin=...)` (idempotent per content, [`24`](24-srs-fsrs-service.md) §3).

## 4. Metering & errors
SRS/reader routes are DB-only (no token meter). Spoken review (`mode=spoken`) is part of a
short voice turn metered by the audio path. `404 not_found` for absent/owned-by-other cards
or passages.

## 5. Acceptance criteria (F3/F5/F8)
| AC | Test |
|----|------|
| Due queue returns ordered cards | `test_srs_due_order` |
| Review updates FSRS + logs | `test_srs_review` |
| Sync idempotent + ordered | `test_srs_sync` |
| Smart furigana keys off retention | `test_reader_smart_furigana` |
| Define returns gloss + source + addable | `test_reader_define` |

> Next: [`15-rest-library-admin-dashboard.md`](15-rest-library-admin-dashboard.md).
