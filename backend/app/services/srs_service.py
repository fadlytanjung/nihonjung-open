"""FSRS scheduling, card minting, due queue assembly (doc 24)."""
from __future__ import annotations

import logging
import math
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from fsrs import Card as FsrsCard
from fsrs import Rating
from fsrs import Scheduler

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Card, Example, Kanji, KanjiRecallEvent, Vocab
from app.models.enums import CardType
from app.repositories.content_repo import ContentRepo
from app.repositories.srs_repo import SrsRepo
from app.schemas.kanji import KanjiOut
from app.schemas.srs import (
    BootstrapOut,
    CheckOut,
    DueItem,
    DueOut,
    KanjiBack,
    KanjiExampleOut,
    KanjiFront,
    RecallEventOut,
    RecallHistoryOut,
    ReviewOut,
    SessionMeta,
    SyncApplied,
    SyncConflict,
    SyncOut,
    SyncReviewItem,
)
from app.utils.time import local_today, resolve_tz

RATING = {1: Rating.Again, 2: Rating.Hard, 3: Rating.Good, 4: Rating.Easy}

log = logging.getLogger(__name__)

# Ranker hook for personalized_v2 (LLM): (persona, candidates) -> ordered card ids.
DueRanker = Callable[[dict, list[dict]], Awaitable[list[uuid.UUID]]]

# Per-user cache of the LLM (v2) ranked card-id order. The personalize call is slow
# (~5-8s, ~15k tokens) and re-running it after a single review is wasteful — it can even
# resurface an easy/correct card mid-session. So we compute it at most once per TTL window
# and reorder the live due set against the cached order on every other call (no LLM, no
# tokens). {user_id: (expires_at, ranked_card_ids)} — see doc 32.
_DUE_RANK_CACHE: dict[uuid.UUID, tuple[datetime, list[uuid.UUID]]] = {}
DUE_RANK_TTL = timedelta(hours=12)


def invalidate_due_rank(uid: uuid.UUID) -> None:
    """Drop a user's cached personalized order (e.g. after a deck rebuild)."""
    _DUE_RANK_CACHE.pop(uid, None)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def recall_weighted_score(
    *,
    stats: dict[str, int],
    vocab_count: int,
    stability: float,
    overdue_days: float,
) -> float:
    """Pure recall-weighted score for personalized_v1 (doc 32).

    Higher = surface sooner. Recent misses/skips dominate; well-learned, recently-correct
    kanji sink. Deterministic and unit-testable in isolation.
    """
    wrong = stats.get("wrong", 0)
    skipped = stats.get("skipped", 0)
    correct = stats.get("correct", 0)
    return (
        3.0 * wrong
        + 2.0 * skipped
        + 1.5 * min(vocab_count, 5)
        + 0.5 * overdue_days
        - 1.0 * correct
        - 0.05 * stability
    )


# ── Session composition (doc 32) — keep a session fun, not a wall of hard kanji ───────────────
# FSRS still resurfaces hard kanji day-to-day (correct); we only cap how many land in *one*
# session and interleave them with comfortable wins so the learner gets momentum. Tunable.
SESSION_HARD_RATIO = 0.5        # at most ~half a session is "hard"
HARD_DIFFICULTY = 7.0          # FSRS difficulty at/above this …
HARD_LOW_STABILITY = 2.0       # … combined with low stability counts as hard


def classify_card(card: Card, stats: dict[str, dict[str, int]]) -> str:
    """Bucket a due card as 'hard' | 'comfortable' | 'new' from recall + FSRS signals."""
    state = card.fsrs_state or {}
    if not state:
        return "new"
    s = stats.get(card.ref_kanji or "", {})
    if (s.get("wrong", 0) + s.get("skipped", 0)) >= 1:
        return "hard"
    difficulty = float(state.get("difficulty") or 0.0)
    stability = float(state.get("stability") or 0.0)
    if difficulty >= HARD_DIFFICULTY and stability < HARD_LOW_STABILITY:
        return "hard"
    return "comfortable"


def _weave(easy: list, hard: list) -> list:
    """Interleave so the session opens with a comfortable card and hard cards are spread out
    (no two adjacent while easy cards remain)."""
    if not hard:
        return list(easy)
    if not easy:
        return list(hard)
    chunk = max(1, math.ceil(len(easy) / len(hard)))
    out: list = []
    ei = hi = 0
    while ei < len(easy) or hi < len(hard):
        for _ in range(chunk):
            if ei < len(easy):
                out.append(easy[ei])
                ei += 1
        if hi < len(hard):
            out.append(hard[hi])
            hi += 1
    return out


def compose_session(
    ordered: list, stats: dict[str, dict[str, int]], *, limit: int
) -> list:
    """Pick + order the final session from priority-ranked `ordered` items (each a
    `(Card, …)` pair). Caps hard cards and interleaves them with comfortable/new ones.

    Preserves the incoming priority order *within* each bucket. Pure + unit-testable.
    """
    if limit <= 0 or not ordered:
        return list(ordered[:limit])
    hard = [p for p in ordered if classify_card(p[0], stats) == "hard"]
    easy = [p for p in ordered if classify_card(p[0], stats) != "hard"]
    max_hard = max(1, int(limit * SESSION_HARD_RATIO))  # floor → easy ≥ hard when enough exist
    sel_hard = hard[:max_hard]
    sel_easy = easy[: limit - len(sel_hard)]
    room = limit - len(sel_hard) - len(sel_easy)
    if room > 0:  # not enough comfortable/new cards → backfill with more hard ones
        sel_hard = sel_hard + hard[max_hard : max_hard + room]
    return _weave(sel_easy, sel_hard)[:limit]


class SrsService:
    def __init__(
        self,
        srs_repo: SrsRepo,
        content_repo: ContentRepo,
        scheduler: Scheduler | None = None,
        due_ranker: DueRanker | None = None,
    ):
        self.srs = srs_repo
        self.content = content_repo
        # Days-only scheduling (doc 36): no intraday learning/relearning steps, so a card's first
        # rating schedules it ≥1 day out — nothing reappears the same session/day, regardless of
        # Hard/Again. Across days FSRS still spaces (Hard sooner, Easy later) per user-card.
        self.scheduler = scheduler or Scheduler(learning_steps=(), relearning_steps=())
        # When set and smart='llm', refines v1 order into personalized_v2. None -> v1 only.
        self.due_ranker = due_ranker

    def _to_fsrs(self, state: dict, due: datetime) -> FsrsCard:
        if not state:
            return FsrsCard()
        card = FsrsCard.from_dict(state)  # type: ignore[arg-type]
        card.due = _aware(due)
        return card

    def _apply(self, state: dict, due: datetime, rating: int, when: datetime) -> tuple[dict, datetime]:
        card = self._to_fsrs(state, due)
        card, _log = self.scheduler.review_card(
            card, RATING[rating], review_datetime=_aware(when)
        )
        return card.to_dict(), _aware(card.due)  # type: ignore[return-value]

    def _expected_readings(self, kanji: Kanji) -> list[str]:
        readings: list[str] = []
        for r in list(kanji.on_yomi or []) + list(kanji.kun_yomi or []):
            r = (r or "").strip()
            if r:
                readings.append(r)
        return readings

    def _primary_reading(self, kanji: Kanji) -> str | None:
        for lst in (list(kanji.kun_yomi or []), list(kanji.on_yomi or [])):
            if lst and (r := (lst[0] or "").strip()):
                return r
        return None

    def _check_reading(self, kanji: Kanji, answer: str | None) -> bool:
        if not answer:
            return False
        from app.utils.japanese import normalize_reading

        heard = normalize_reading(answer)
        expected = {normalize_reading(r) for r in self._expected_readings(kanji)}
        return heard in expected

    async def _record_recall(
        self,
        uid: uuid.UUID,
        card: Card,
        *,
        outcome: str,
        answer_text: str | None,
        expected: list[str],
        mode: str,
        reviewed_at: datetime,
    ) -> KanjiRecallEvent:
        return await self.srs.add_recall_event(
            KanjiRecallEvent(
                user_id=uid,
                card_id=card.id,
                kanji_char=card.ref_kanji or "",
                outcome=outcome,
                answer_text=answer_text,
                expected_json=expected,
                mode=mode,
                reviewed_at=_aware(reviewed_at),
            )
        )

    def _examples_out(self, rows: list[Example | Vocab]) -> list[KanjiExampleOut]:
        out: list[KanjiExampleOut] = []
        for row in rows:
            if isinstance(row, Example):
                out.append(
                    KanjiExampleOut(
                        ja=row.ja,
                        furigana=row.furigana,
                        gloss_id=row.gloss_id,
                        gloss_en=row.gloss_en,
                    )
                )
            elif isinstance(row, Vocab):
                out.append(
                    KanjiExampleOut(
                        ja=row.surface,
                        furigana=row.reading or None,
                        gloss_id=row.gloss_id,
                        gloss_en=row.gloss_en,
                    )
                )
        return out

    async def _kanji_back(self, char: str) -> KanjiBack | None:
        kanji = await self.content.get_kanji(char)
        if kanji is None:
            return None
        examples = await self.content.examples_for_kanji(char, limit=3)
        return KanjiBack(
            char=kanji.char,
            on_yomi=list(kanji.on_yomi or []),
            kun_yomi=list(kanji.kun_yomi or []),
            primary_reading=self._primary_reading(kanji),
            meaning_id=kanji.meaning_id,
            meaning_en=kanji.meaning_en,
            mnemonic=kanji.mnemonic,
            strokes=kanji.strokes,
            examples=self._examples_out(examples),
        )

    async def _assemble_due_item(self, card: Card) -> DueItem | None:
        if card.card_type != CardType.kanji or not card.ref_kanji:
            return None
        back = await self._kanji_back(card.ref_kanji)
        if back is None:
            return None
        return DueItem(
            id=card.id,
            card_type=card.card_type,
            ref_id=card.ref_kanji,
            due=_aware(card.due),
            front=KanjiFront(char=card.ref_kanji),
            back=back,
            fsrs_state=dict(card.fsrs_state or {}),
        )

    async def due(self, uid: uuid.UUID, *, limit: int = 50) -> DueOut:
        cards = await self.srs.due_cards(uid, limit=limit)
        items: list[DueItem] = []
        for card in cards:
            item = await self._assemble_due_item(card)
            if item:
                items.append(item)
        total_due = await self.srs.count_due(uid)
        deck_size = await self.srs.deck_size(uid, card_type=CardType.kanji)
        return DueOut(items=items, total_due=total_due, deck_size=deck_size)

    async def _local_today(self, uid: uuid.UUID):
        """The learner's local calendar date — the key for day-rollover invalidation."""
        tz_name = await self.srs.user_timezone(uid)
        tz = resolve_tz(tz_name, get_settings().default_timezone)
        return local_today(tz)

    async def _assemble_session_items(self, uid: uuid.UUID, card_ids: list[str]) -> list[DueItem]:
        """Re-hydrate a frozen session's cards, in frozen order, skipping any that vanished."""
        items: list[DueItem] = []
        for cid in card_ids:
            try:
                card = await self.srs.get_card(uid, uuid.UUID(cid))
            except (ValueError, TypeError):
                continue
            if card is None or card.suspended:
                continue
            item = await self._assemble_due_item(card)
            if item:
                items.append(item)
        return items

    async def due_personalized(
        self,
        uid: uuid.UUID,
        *,
        limit: int = 50,
        session_goal: str | None = None,
        smart: str = "v1",
        renew: bool = False,
    ) -> tuple[DueOut, str]:
        """Stable, server-owned daily session over the recall-weighted/LLM-ranked due set (doc 32).

        Reuses today's frozen session (resumes the same set at the right card) until it is
        finished or the local day rolls over; otherwise mints a new one. Composition caps hard
        cards + interleaves them. Falls back v2 -> v1 -> FSRS; always returns a 200-able DueOut.
        """
        total_due = await self.srs.count_due(uid)
        deck_size = await self.srs.deck_size(uid, card_type=CardType.kanji)
        today = await self._local_today(uid)

        # 1. Reuse an in-progress session (the stable path across reloads/navigation).
        active = await self.srs.active_session(uid, "kanji")
        if active is not None and not renew:
            card_uuids = [uuid.UUID(c) for c in active.card_ids]
            completed = await self.srs.count_session_reviews(uid, card_uuids, active.created_at)
            finished = completed >= len(active.card_ids)
            if active.local_day == today and not finished:
                items = await self._assemble_session_items(uid, active.card_ids)
                meta = SessionMeta(
                    id=active.id, completed=min(completed, len(items)), total=len(items)
                )
                return (
                    DueOut(
                        items=items, total_due=total_due, deck_size=deck_size, session=meta
                    ),
                    "session_resumed",
                )

        # 2. Fresh session — COVERAGE-FIRST (doc 36), scalable: lead with unseen kanji (lazily
        #    minted from the `kanji` catalog), then fill with due reviews ordered longest-unseen +
        #    recall-weight / LLM. New cards are normally capped at `session_new_kanji_max`, but when
        #    there aren't enough due reviews to fill the session we backfill with new kanji up to
        #    `session_card_count` (doc 36 §3.4) — so a session is always full, not just the new
        #    budget. We therefore must size the mint by what the session actually needs (else the
        #    backfill has nothing to draw from once any pre-minted surplus is gone, and the session
        #    shrinks to the budget — the "15 then 10" bug). Still sparse: we only mint what gets dealt.
        new_budget = min(limit, get_settings().session_new_kanji_max)
        candidate_limit = min(max(limit * 4, limit), 200)
        review_cards = await self.srs.review_due_cards(uid, limit=candidate_limit)
        new_needed = max(new_budget, limit - len(review_cards))  # backfill toward session size
        existing_new = await self.srs.new_due_cards(uid, limit=new_needed)
        await self._mint_new_cards(uid, new_needed - len(existing_new))  # top up to what's needed
        new_cards = await self.srs.new_due_cards(uid, limit=limit)
        deck_size = await self.srs.deck_size(uid, card_type=CardType.kanji)

        async def _pairs(cards: list[Card]) -> list[tuple[Card, DueItem]]:
            out: list[tuple[Card, DueItem]] = []
            for card in cards:
                item = await self._assemble_due_item(card)
                if item:
                    out.append((card, item))
            return out

        new_pairs = await _pairs(new_cards)
        review_pairs = await _pairs(review_cards)

        if not new_pairs and not review_pairs:
            # Nothing due → don't mint an empty session; close any stale active one.
            if active is not None:
                await self.srs.complete_session(active)
            return DueOut(items=[], total_due=total_due, deck_size=deck_size), "fsrs"

        now = _utcnow()
        try:
            stats = await self.srs.recall_counts_since(uid, days=14)
            chars = sorted({c.ref_kanji for c, _ in review_pairs if c.ref_kanji})
            vocab_counts = await self.srs.vocab_surface_counts(chars)
        except Exception:  # pragma: no cover - defensive: any data error -> plain order
            log.warning("personalized due stats failed; falling back to coverage order", exc_info=True)
            stats, vocab_counts = {}, {}

        def score_for(card: Card) -> float:
            char = card.ref_kanji or ""
            overdue = max(0.0, (now - _aware(card.due)).total_seconds() / 86400.0)
            stability = float((card.fsrs_state or {}).get("stability") or 0.0)
            return recall_weighted_score(
                stats=stats.get(char, {}),
                vocab_count=vocab_counts.get(char, 0),
                stability=stability,
                overdue_days=overdue,
            )

        # New cards keep their coverage order (unseen — nothing to personalize yet). Only the
        # *review* set is recall-weighted / LLM-ranked.
        ordered_reviews = sorted(
            review_pairs, key=lambda ci: (-score_for(ci[0]), _aware(ci[0].due))
        )
        strategy = "coverage" if new_pairs else ("personalized_v1" if (stats or vocab_counts) else "fsrs")

        if smart == "llm" and ordered_reviews and (stats or vocab_counts):
            cached = _DUE_RANK_CACHE.get(uid)
            if cached and cached[0] > now:
                order_index = {cid: n for n, cid in enumerate(cached[1])}
                ordered_reviews = sorted(ordered_reviews, key=lambda ci: order_index.get(ci[0].id, 10_000))
                strategy = "personalized_v2"
            elif self.due_ranker is not None:
                try:
                    persona = {
                        "session_goal": session_goal,
                        "weak_kanji": [
                            c for c, s in stats.items()
                            if s.get("wrong", 0) + s.get("skipped", 0) >= 2
                        ],
                    }
                    candidates = [
                        {
                            "card_id": str(card.id),
                            "char": card.ref_kanji,
                            "recent": stats.get(card.ref_kanji or "", {}),
                            "vocab_count": vocab_counts.get(card.ref_kanji or "", 0),
                        }
                        for card, _ in ordered_reviews
                    ]
                    ranked = await self.due_ranker(persona, candidates)
                    allowed = {card.id for card, _ in ordered_reviews}
                    order_index = {cid: n for n, cid in enumerate(ranked) if cid in allowed}
                    ordered_reviews = sorted(
                        ordered_reviews, key=lambda ci: order_index.get(ci[0].id, 10_000)
                    )
                    _DUE_RANK_CACHE[uid] = (now + DUE_RANK_TTL, [card.id for card, _ in ordered_reviews])
                    strategy = "personalized_v2"
                except Exception:  # LLM/quota failure must never break study
                    log.warning("personalized_v2 ranking failed; using coverage order", exc_info=True)
                    strategy = "personalized_v1" if not new_pairs else "coverage"

        # Coverage-first selection: unseen cards lead (capped per session), due reviews fill the
        # rest; early on (no reviews) backfill with more new cards up to the session size.
        sel_new = new_pairs[:new_budget]
        sel_review = ordered_reviews[: max(0, limit - len(sel_new))]
        if len(sel_new) + len(sel_review) < limit:
            sel_new = new_pairs[: limit - len(sel_review)]
        chosen = sel_new + sel_review

        # Pace hard cards across the set (interleave), then freeze the chosen set into a session.
        composed = compose_session(chosen, stats, limit=limit)
        items = [item for _, item in composed]
        if active is not None:
            await self.srs.complete_session(active)
        sess = await self.srs.create_session(
            uid, kind="kanji", card_ids=[card.id for card, _ in composed], local_day=today
        )
        meta = SessionMeta(id=sess.id, completed=0, total=len(items))
        return (
            DueOut(items=items, total_due=total_due, deck_size=deck_size, session=meta),
            strategy,
        )

    async def _mint_new_cards(self, uid: uuid.UUID, count: int) -> int:
        """Lazily mint up to `count` cards for the most-common kanji the user hasn't been **dealt**
        yet (doc 36). Per-user `cards` stay **sparse** — only kanji actually dealt into a session
        get a row, so storage scales with a learner's real study, not catalog × users. The
        unseen-kanji catalog is read straight from the `kanji` table; we never pre-materialize it."""
        if count <= 0:
            return 0
        chars = await self.srs.kanji_without_cards(uid, limit=count)
        if not chars:
            return 0
        # ON CONFLICT DO NOTHING → safe under a concurrent double-build; returns rows truly inserted.
        created = await self.srs.mint_kanji_cards(uid, chars, due=_utcnow())
        if created:
            invalidate_due_rank(uid)
        return created

    async def bootstrap_kanji(self, uid: uuid.UUID, *, limit: int | None = None) -> BootstrapOut:
        """Deal a starter batch of new kanji (doc 36). No longer a full pre-mint — the session
        builder lazily deals as you study, so this is optional; it just seeds the first batch."""
        created = await self._mint_new_cards(uid, limit or get_settings().session_new_kanji_max)
        deck_size = await self.srs.deck_size(uid, card_type=CardType.kanji)
        return BootstrapOut(created=created, deck_size=deck_size)

    async def check_production(
        self,
        uid: uuid.UUID,
        *,
        card_id: uuid.UUID,
        answer: str,
        mode: str = "production",
    ) -> CheckOut:
        from app.utils.japanese import normalize_reading

        card = await self.srs.get_card(uid, card_id)
        if card is None:
            raise AppError("not_found", 404, "Card not found")
        kanji = await self.content.get_kanji(card.ref_kanji or "")
        if kanji is None:
            raise AppError("not_found", 404, "Kanji not found for card")
        expected = self._expected_readings(kanji)
        normalized = normalize_reading(answer)
        # Spoken mode: ja-JP STT converts speech to kanji form ("なに" → "何").
        # If the user said the right reading, accept the kanji echo as correct.
        if mode == "spoken" and answer.strip() == kanji.char:
            ok = True
        else:
            ok = self._check_reading(kanji, answer)
        now = _utcnow()
        await self._record_recall(
            uid,
            card,
            outcome="correct" if ok else "wrong",
            answer_text=answer,
            expected=expected,
            mode=mode,
            reviewed_at=now,
        )
        return CheckOut(
            correct=ok,
            normalized_answer=normalized,
            expected=expected,
            primary_reading=self._primary_reading(kanji),
        )

    async def recall_skip(
        self, uid: uuid.UUID, *, card_id: uuid.UUID, reviewed_at: datetime
    ) -> None:
        card = await self.srs.get_card(uid, card_id)
        if card is None:
            raise AppError("not_found", 404, "Card not found")
        kanji = await self.content.get_kanji(card.ref_kanji or "")
        expected = self._expected_readings(kanji) if kanji else []
        await self._record_recall(
            uid,
            card,
            outcome="skipped",
            answer_text=None,
            expected=expected,
            mode="production",
            reviewed_at=reviewed_at,
        )

    async def recall_history(
        self, uid: uuid.UUID, *, char: str | None = None, limit: int = 50
    ) -> RecallHistoryOut:
        rows = await self.srs.recall_history(uid, char=char, limit=limit)
        return RecallHistoryOut(
            items=[
                RecallEventOut(
                    id=r.id,
                    card_id=r.card_id,
                    kanji_char=r.kanji_char,
                    outcome=r.outcome,
                    answer_text=r.answer_text,
                    reviewed_at=_aware(r.reviewed_at),
                )
                for r in rows
            ]
        )

    async def review(
        self,
        uid: uuid.UUID,
        *,
        card_id: uuid.UUID,
        rating: int,
        reviewed_at: datetime,
        mode: str,
        spoken_reading: str | None = None,
        production_answer: str | None = None,
        production_correct: bool | None = None,
    ) -> ReviewOut:
        card = await self.srs.get_card(uid, card_id)
        if card is None:
            raise AppError("not_found", 404, "Card not found")

        spoken_correct: bool | None = None
        if mode == "spoken":
            kanji = await self.content.get_kanji(card.ref_kanji or "")
            if kanji is None:
                raise AppError("not_found", 404, "Kanji not found for card")
            spoken_correct = self._check_reading(kanji, spoken_reading)
            if not spoken_correct:
                rating = 1
        elif mode == "production" and production_correct is False:
            rating = min(rating, 2)

        new_state, next_due = self._apply(
            dict(card.fsrs_state or {}), card.due, rating, reviewed_at
        )
        await self.srs.write_review(
            card,
            new_state=new_state,
            next_due=next_due,
            rating=rating,
            mode=mode,
            reviewed_at=_aware(reviewed_at),
            user_id=uid,
            spoken_text=spoken_reading or production_answer,
            spoken_correct=spoken_correct if mode == "spoken" else production_correct,
        )
        return ReviewOut(
            card_id=card.id,
            next_due=next_due,
            fsrs_state=new_state,
            spoken_correct=spoken_correct,
        )

    async def sync(self, uid: uuid.UUID, reviews: list[SyncReviewItem]) -> SyncOut:
        applied: list[SyncApplied] = []
        conflicts: list[SyncConflict] = []
        for r in sorted(reviews, key=lambda x: x.reviewed_at):
            if await self.srs.review_by_client_id(r.client_id):
                prior = await self.srs.prior_sync_result(r.client_id)
                if prior and prior.state_after:
                    card = await self.srs.get_card(uid, r.card_id)
                    applied.append(
                        SyncApplied(
                            client_id=r.client_id,
                            card_id=r.card_id,
                            next_due=_aware(card.due) if card else _aware(r.reviewed_at),
                            fsrs_state=prior.state_after,
                        )
                    )
                continue
            card = await self.srs.get_card(uid, r.card_id)
            if card is None:
                conflicts.append(SyncConflict(client_id=r.client_id, reason="missing_card"))
                continue
            new_state, next_due = self._apply(
                dict(card.fsrs_state or {}), card.due, r.rating, r.reviewed_at
            )
            await self.srs.write_review(
                card,
                new_state=new_state,
                next_due=next_due,
                rating=r.rating,
                mode=r.mode,
                reviewed_at=_aware(r.reviewed_at),
                user_id=uid,
                client_id=r.client_id,
            )
            applied.append(
                SyncApplied(
                    client_id=r.client_id,
                    card_id=r.card_id,
                    next_due=next_due,
                    fsrs_state=new_state,
                )
            )
        return SyncOut(applied=applied, conflicts=conflicts)

    async def kanji_detail(self, char: str) -> KanjiOut:
        kanji = await self.content.get_kanji(char)
        if kanji is None:
            raise AppError("not_found", 404, "Kanji not found")
        examples = await self.content.examples_for_kanji(char, limit=5)
        return KanjiOut(
            char=kanji.char,
            on_yomi=list(kanji.on_yomi or []),
            kun_yomi=list(kanji.kun_yomi or []),
            meaning_id=kanji.meaning_id,
            meaning_en=kanji.meaning_en,
            strokes=kanji.strokes,
            mnemonic=kanji.mnemonic,
            examples=self._examples_out(examples),
        )
