"""SRS data access — due queue, reviews, sync idempotency."""
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import uuid7
from app.models import Card, Kanji, KanjiRecallEvent, ReviewLog, StudySession, User, Vocab
from app.models.enums import CardType


class SrsRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def due_cards(self, uid: uuid.UUID, *, limit: int = 50) -> list[Card]:
        q = (
            select(Card)
            .where(
                Card.user_id == uid,
                ~Card.suspended,
                Card.due <= func.now(),
            )
            .order_by(Card.due)
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def count_due(self, uid: uuid.UUID) -> int:
        q = select(func.count()).select_from(Card).where(
            Card.user_id == uid, ~Card.suspended, Card.due <= func.now()
        )
        return int((await self.s.scalar(q)) or 0)

    async def deck_size(self, uid: uuid.UUID, *, card_type: str | None = None) -> int:
        q = select(func.count()).select_from(Card).where(Card.user_id == uid, ~Card.suspended)
        if card_type:
            q = q.where(Card.card_type == card_type)
        return int((await self.s.scalar(q)) or 0)

    async def get_card(self, uid: uuid.UUID, card_id: uuid.UUID) -> Card | None:
        card = await self.s.get(Card, card_id)
        return card if card and card.user_id == uid else None

    async def kanji_without_cards(self, uid: uuid.UUID, *, limit: int | None = None) -> list[str]:
        """Kanji glyphs not yet in the user's deck (prefer enriched rows). `limit=None` → all
        (full-library coverage minting, doc 36)."""
        owned = select(Card.ref_kanji).where(
            Card.user_id == uid, Card.ref_kanji.is_not(None)
        )
        q = (
            select(Kanji.char)
            .where(Kanji.char.not_in(owned))
            .order_by(
                (Kanji.meaning_en.is_not(None) | Kanji.meaning_id.is_not(None)).desc(),
                Kanji.char,
            )
        )
        if limit is not None:
            q = q.limit(limit)
        return list((await self.s.scalars(q)).all())

    async def add_card(self, card: Card) -> Card:
        if card.id is None:
            card.id = uuid7()
        self.s.add(card)
        await self.s.flush()
        return card

    async def mint_kanji_cards(self, uid: uuid.UUID, chars: list[str], *, due: datetime) -> int:
        """Insert kanji cards for `chars`, **conflict-safe**: `ON CONFLICT (user_id, ref_kanji)
        DO NOTHING` so two concurrent session builds (double-tap / two devices) can't double-mint
        the same glyph (doc 36). Returns the number of rows actually inserted."""
        if not chars:
            return 0
        rows = [
            {
                "id": uuid7(),
                "user_id": uid,
                "card_type": CardType.kanji,
                "ref_kanji": ch,
                "origin": "deal",
                "fsrs_state": {},
                "due": due,
                "suspended": False,
            }
            for ch in chars
        ]
        stmt = pg_insert(Card).values(rows).on_conflict_do_nothing(
            index_elements=["user_id", "ref_kanji"]
        )
        res = await self.s.execute(stmt)
        return int(getattr(res, "rowcount", 0) or 0)

    async def new_due_cards(self, uid: uuid.UUID, *, limit: int) -> list[Card]:
        """Unseen (never-reviewed) due cards — the coverage front of the deck. Common/enriched
        kanji first so introduction order is sensible (doc 36)."""
        q = (
            select(Card)
            .join(Kanji, Kanji.char == Card.ref_kanji)
            .where(
                Card.user_id == uid,
                ~Card.suspended,
                Card.due <= func.now(),
                Card.last_reviewed_at.is_(None),
            )
            .order_by(
                (Kanji.meaning_en.is_not(None) | Kanji.meaning_id.is_not(None)).desc(),
                Card.created_at,
                Card.id,  # unique tiebreak → stable order within a same-timestamp mint batch
            )
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def review_due_cards(self, uid: uuid.UUID, *, limit: int) -> list[Card]:
        """Seen, due cards ordered longest-unseen first (then FSRS urgency) — reviewed after the
        new-card coverage front (doc 36)."""
        q = (
            select(Card)
            .where(
                Card.user_id == uid,
                ~Card.suspended,
                Card.due <= func.now(),
                Card.last_reviewed_at.is_not(None),
            )
            .order_by(Card.last_reviewed_at, Card.due, Card.id)  # Card.id = deterministic tiebreak
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def card_exists_for_kanji(self, uid: uuid.UUID, char: str) -> bool:
        q = select(Card.id).where(Card.user_id == uid, Card.ref_kanji == char).limit(1)
        return (await self.s.scalar(q)) is not None

    async def write_review(
        self,
        card: Card,
        *,
        new_state: dict,
        next_due: datetime,
        rating: int,
        mode: str,
        reviewed_at: datetime,
        user_id: uuid.UUID,
        spoken_text: str | None = None,
        spoken_correct: bool | None = None,
        client_id: uuid.UUID | None = None,
    ) -> ReviewLog:
        state_before = dict(card.fsrs_state or {})
        card.fsrs_state = new_state
        card.due = next_due
        card.last_reviewed_at = reviewed_at  # card is now "seen" → drops to the back of coverage order
        log = ReviewLog(
            id=uuid7(),
            card_id=card.id,
            user_id=user_id,
            rating=rating,
            mode=mode,
            spoken_text=spoken_text,
            spoken_correct=spoken_correct,
            reviewed_at=reviewed_at,
            client_id=client_id,
            state_before=state_before,
            state_after=new_state,
        )
        self.s.add(log)
        await self.s.flush()
        return log

    async def review_by_client_id(self, client_id: uuid.UUID) -> ReviewLog | None:
        q = select(ReviewLog).where(ReviewLog.client_id == client_id)
        return await self.s.scalar(q)

    async def prior_sync_result(self, client_id: uuid.UUID) -> ReviewLog | None:
        return await self.review_by_client_id(client_id)

    async def add_recall_event(self, event: KanjiRecallEvent) -> KanjiRecallEvent:
        if event.id is None:
            event.id = uuid7()
        self.s.add(event)
        await self.s.flush()
        return event

    async def recall_counts_since(
        self, uid: uuid.UUID, *, days: int = 14
    ) -> dict[str, dict[str, int]]:
        """Per-kanji recall outcome counts over the recent window.

        Returns {char: {"correct": n, "wrong": n, "skipped": n}} — input to the
        recall-weighted personalized ordering (doc 32).
        """
        cutoff = datetime.now(tz=UTC) - timedelta(days=days)
        q = (
            select(
                KanjiRecallEvent.kanji_char,
                KanjiRecallEvent.outcome,
                func.count().label("n"),
            )
            .where(
                KanjiRecallEvent.user_id == uid,
                KanjiRecallEvent.reviewed_at >= cutoff,
            )
            .group_by(KanjiRecallEvent.kanji_char, KanjiRecallEvent.outcome)
        )
        stats: dict[str, dict[str, int]] = {}
        for char, outcome, n in (await self.s.execute(q)).all():
            stats.setdefault(char, {})[outcome] = int(n)
        return stats

    async def vocab_surface_counts(self, chars: list[str]) -> dict[str, int]:
        """How many library vocab surfaces contain each kanji (overlap proxy, doc 32)."""
        counts: dict[str, int] = {c: 0 for c in chars}
        for char in chars:
            q = (
                select(func.count())
                .select_from(Vocab)
                .where(Vocab.surface.contains(char))
            )
            counts[char] = int((await self.s.scalar(q)) or 0)
        return counts

    async def user_timezone(self, uid: uuid.UUID) -> str | None:
        """The learner's IANA timezone (for local-day boundaries), or None to use the default."""
        return await self.s.scalar(select(User.timezone).where(User.id == uid))

    # ── Study sessions (frozen daily set, doc 32) ──────────────────────────────────────────
    async def active_session(
        self, uid: uuid.UUID, kind: str = "kanji"
    ) -> StudySession | None:
        """Newest not-yet-completed session for the user (the one in progress, if any)."""
        q = (
            select(StudySession)
            .where(
                StudySession.user_id == uid,
                StudySession.kind == kind,
                StudySession.completed_at.is_(None),
            )
            .order_by(StudySession.created_at.desc())
            .limit(1)
        )
        return await self.s.scalar(q)

    async def create_session(
        self, uid: uuid.UUID, *, kind: str, card_ids: list[uuid.UUID], local_day: date
    ) -> StudySession:
        sess = StudySession(
            id=uuid7(),
            user_id=uid,
            kind=kind,
            card_ids=[str(cid) for cid in card_ids],
            local_day=local_day,
        )
        self.s.add(sess)
        await self.s.flush()
        return sess

    async def complete_session(self, sess: StudySession) -> None:
        sess.completed_at = datetime.now(tz=UTC)
        await self.s.flush()

    async def count_session_reviews(
        self, uid: uuid.UUID, card_ids: list[uuid.UUID], since: datetime
    ) -> int:
        """Distinct frozen cards reviewed since the session began — the resume cursor."""
        if not card_ids:
            return 0
        q = (
            select(func.count(func.distinct(ReviewLog.card_id)))
            .where(
                ReviewLog.user_id == uid,
                ReviewLog.card_id.in_(card_ids),
                ReviewLog.reviewed_at >= since,
            )
        )
        return int((await self.s.scalar(q)) or 0)

    async def recall_history(
        self, uid: uuid.UUID, *, char: str | None = None, limit: int = 50
    ) -> list[KanjiRecallEvent]:
        q = (
            select(KanjiRecallEvent)
            .where(KanjiRecallEvent.user_id == uid)
            .order_by(KanjiRecallEvent.reviewed_at.desc())
            .limit(limit)
        )
        if char:
            q = q.where(KanjiRecallEvent.kanji_char == char)
        return list((await self.s.scalars(q)).all())
