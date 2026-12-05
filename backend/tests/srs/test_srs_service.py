"""Unit tests for FSRS apply + spoken reading check."""
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Kanji
from app.services.srs_service import SrsService


class FakeSrsRepo:
    def __init__(self):
        self.cards = {}
        self.recalls: list = []

    async def get_card(self, uid, card_id):
        card = self.cards.get(card_id)
        return card if card and card.user_id == uid else None

    async def write_review(self, card, **kwargs):
        return None

    async def add_recall_event(self, event):
        self.recalls.append(event)
        return event


class FakeContentRepo:
    def __init__(self, kanji: Kanji | None = None):
        self.kanji = kanji

    async def get_kanji(self, char: str):
        return self.kanji if self.kanji and self.kanji.char == char else None


def test_fsrs_apply_ratings():
    svc = SrsService(FakeSrsRepo(), FakeContentRepo())
    when = datetime.now(UTC)
    state, due = svc._apply({}, when, 3, when)
    assert state["stability"] > 0
    assert due > when


def test_spoken_reading_check():
    kanji = Kanji(char="論", on_yomi=["ロン"], kun_yomi=[])
    svc = SrsService(FakeSrsRepo(), FakeContentRepo(kanji))
    assert svc._check_reading(kanji, "ろん") is True
    assert svc._check_reading(kanji, "リン") is False


@pytest.mark.asyncio
async def test_check_production_records_recall():
    import uuid

    from app.models import Card
    from app.models.enums import CardType

    uid = uuid.uuid4()
    card_id = uuid.uuid4()
    kanji = Kanji(char="水", on_yomi=[], kun_yomi=["みず"])
    repo = FakeSrsRepo()
    repo.cards[card_id] = Card(
        id=card_id,
        user_id=uid,
        card_type=CardType.kanji,
        ref_kanji="水",
        fsrs_state={},
        due=datetime.now(UTC),
        suspended=False,
    )
    svc = SrsService(repo, FakeContentRepo(kanji))
    out = await svc.check_production(uid, card_id=card_id, answer="みず")
    assert out.correct is True
    assert len(repo.recalls) == 1
    assert repo.recalls[0].outcome == "correct"


def test_mastery_stability_grows_with_good_reviews():
    svc = SrsService(FakeSrsRepo(), FakeContentRepo())
    when = datetime.now(UTC)
    state: dict = {}
    due = when
    for _ in range(3):
        state, due = svc._apply(state, due, 3, when + timedelta(days=1))
    assert state["stability"] > 2


def test_recall_weighted_order():
    """AC-KANJI-DUE-4: recent wrong/skipped outranks an all-correct, well-learned kanji."""
    from app.services.srs_service import recall_weighted_score

    weak = recall_weighted_score(
        stats={"wrong": 2, "skipped": 1}, vocab_count=0, stability=0.0, overdue_days=0.0
    )
    strong = recall_weighted_score(
        stats={"correct": 3}, vocab_count=0, stability=20.0, overdue_days=0.0
    )
    assert weak > strong


class FakeDueRepo:
    """Repo fake covering the personalized due + frozen-session path."""

    def __init__(self, cards):
        self._cards = cards
        self.recall_stats: dict = {}
        self.vocab: dict = {}
        self._active = None  # no in-progress session → mint path

    async def due_cards(self, uid, *, limit=50, deck_id=None):
        return self._cards[:limit]

    # Coverage-first split (doc 36): unseen (no last_reviewed_at) vs seen/review cards.
    async def kanji_without_cards(self, uid, *, limit=None):
        return []

    async def mint_kanji_cards(self, uid, chars, *, due):
        return 0

    async def new_due_cards(self, uid, *, limit):
        new = [c for c in self._cards if getattr(c, "last_reviewed_at", None) is None]
        return new[:limit]

    async def review_due_cards(self, uid, *, limit):
        rev = [c for c in self._cards if getattr(c, "last_reviewed_at", None) is not None]
        rev.sort(key=lambda c: c.last_reviewed_at)
        return rev[:limit]

    async def count_due(self, uid):
        return len(self._cards)

    async def deck_size(self, uid, *, card_type=None):
        return len(self._cards)

    async def recall_counts_since(self, uid, *, days=14):
        return self.recall_stats

    async def vocab_surface_counts(self, chars):
        return {c: self.vocab.get(c, 0) for c in chars}

    # ── session plumbing ─────────────────────────────────────────────
    async def user_timezone(self, uid):
        return None

    async def active_session(self, uid, kind="kanji"):
        return self._active

    async def count_session_reviews(self, uid, card_ids, since):
        return 0

    async def complete_session(self, sess):
        self._active = None

    async def create_session(self, uid, *, kind, card_ids, local_day):
        import uuid as _uuid
        from types import SimpleNamespace

        self._active = SimpleNamespace(
            id=_uuid.uuid4(),
            card_ids=[str(c) for c in card_ids],
            local_day=local_day,
            created_at=datetime.now(UTC),
        )
        return self._active


class FakeMultiContentRepo:
    def __init__(self, chars):
        self._kanji = {c: Kanji(char=c, on_yomi=[], kun_yomi=["か"]) for c in chars}

    async def get_kanji(self, char):
        return self._kanji.get(char)

    async def examples_for_kanji(self, char, limit=3):
        return []


@pytest.mark.asyncio
async def test_due_personalized_v1_orders_by_recall_no_llm():
    """AC-KANJI-DUE-4/5: v1 floats up the weak kanji and never calls an LLM ranker."""
    import uuid

    from app.models import Card
    from app.models.enums import CardType

    uid = uuid.uuid4()
    now = datetime.now(UTC)
    strong_id, weak_id = uuid.uuid4(), uuid.uuid4()
    # Seen (review) cards → exercise the recall/LLM ranking path (new cards are coverage-ordered).
    cards = [
        Card(id=strong_id, user_id=uid, card_type=CardType.kanji, ref_kanji="安",
             fsrs_state={"stability": 30.0}, due=now, last_reviewed_at=now, suspended=False),
        Card(id=weak_id, user_id=uid, card_type=CardType.kanji, ref_kanji="難",
             fsrs_state={"stability": 1.0}, due=now, last_reviewed_at=now, suspended=False),
    ]
    repo = FakeDueRepo(cards)
    repo.recall_stats = {"安": {"correct": 3}, "難": {"wrong": 2, "skipped": 1}}

    called = False

    async def ranker(persona, candidates):  # must not run for smart='v1'
        nonlocal called
        called = True
        return []

    svc = SrsService(repo, FakeMultiContentRepo(["安", "難"]), due_ranker=ranker)
    out, strategy = await svc.due_personalized(uid, limit=50, smart="v1")

    assert strategy == "personalized_v1"
    assert called is False
    ids = [i.id for i in out.items]
    assert set(ids) == {weak_id, strong_id}  # weak kanji is kept (not dropped)
    # Composition opens with the comfortable card for momentum and interleaves the hard one,
    # rather than front-loading the weak kanji (doc 32 — fun, not a wall of hard kanji).
    assert ids[0] == strong_id
    assert out.session is not None and out.session.total == 2


@pytest.mark.asyncio
async def test_due_personalized_v2_caches_llm_order():
    """Personalize calls the LLM once, then serves the cached order (no re-LLM per review)."""
    import uuid

    from app.models import Card
    from app.models.enums import CardType
    from app.services.srs_service import invalidate_due_rank

    uid = uuid.uuid4()
    invalidate_due_rank(uid)
    now = datetime.now(UTC)
    a_id, b_id = uuid.uuid4(), uuid.uuid4()
    # Seen (review) cards → the LLM ranking path applies (new cards stay coverage-ordered).
    cards = [
        Card(id=a_id, user_id=uid, card_type=CardType.kanji, ref_kanji="安",
             fsrs_state={}, due=now, last_reviewed_at=now, suspended=False),
        Card(id=b_id, user_id=uid, card_type=CardType.kanji, ref_kanji="難",
             fsrs_state={}, due=now, last_reviewed_at=now, suspended=False),
    ]
    repo = FakeDueRepo(cards)

    calls = {"n": 0}

    async def ranker(persona, candidates):
        calls["n"] += 1
        return [b_id, a_id]  # force B before A

    svc = SrsService(repo, FakeMultiContentRepo(["安", "難"]), due_ranker=ranker)
    out1, s1 = await svc.due_personalized(uid, limit=50, smart="llm")
    # renew forces a fresh mint (e.g. next session) — it must reuse the cached LLM order, not re-run.
    out2, s2 = await svc.due_personalized(uid, limit=50, smart="llm", renew=True)

    assert s1 == "personalized_v2" and s2 == "personalized_v2"
    assert calls["n"] == 1  # second mint served from cache, no second LLM run
    assert [i.id for i in out1.items][0] == b_id
    assert [i.id for i in out2.items][0] == b_id  # cached order preserved
    invalidate_due_rank(uid)


class FakeMintRepo(FakeDueRepo):
    """FakeDueRepo that actually mints new cards from a virtual catalog, so the coverage-first
    backfill (doc 36 §3.4) can be exercised end-to-end."""

    def __init__(self, cards, catalog):
        super().__init__(cards)
        self._catalog = list(catalog)  # unseen kanji glyphs available to mint

    async def kanji_without_cards(self, uid, *, limit=None):
        return self._catalog[: limit if limit is not None else len(self._catalog)]

    async def mint_kanji_cards(self, uid, chars, *, due):
        import uuid as _uuid

        from app.models import Card
        from app.models.enums import CardType

        n = 0
        for ch in chars:
            self._cards.append(
                Card(
                    id=_uuid.uuid4(),
                    user_id=uid,
                    card_type=CardType.kanji,
                    ref_kanji=ch,
                    fsrs_state={},
                    due=due,
                    last_reviewed_at=None,
                    suspended=False,
                )
            )
            self._catalog.remove(ch)
            n += 1
        return n


@pytest.mark.asyncio
async def test_due_personalized_backfills_to_session_size_without_reviews():
    """Regression (doc 36 §3.4): with NO due reviews — the steady state under days-only
    scheduling the day after a session — a fresh session still fills to `session_card_count`
    by minting more new cards, not just `session_new_kanji_max`. Reproduces the "15 then 10" bug.
    """
    import uuid

    from app.core.config import get_settings

    settings = get_settings()
    limit = settings.session_card_count
    uid = uuid.uuid4()
    catalog = [chr(0x4E00 + i) for i in range(limit + 20)]  # plenty of unseen kanji
    repo = FakeMintRepo(cards=[], catalog=catalog)  # fresh user: no cards, no due reviews

    svc = SrsService(repo, FakeMultiContentRepo(catalog))
    out, _ = await svc.due_personalized(uid, limit=limit, smart="v1")

    assert len(out.items) == limit  # full session, not capped at session_new_kanji_max
    assert out.session is not None and out.session.total == limit
    assert settings.session_new_kanji_max < limit  # guard: the bug only bites when budget < size


def _mk_card(char, state):
    import uuid

    from app.models import Card
    from app.models.enums import CardType

    return (
        Card(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            card_type=CardType.kanji,
            ref_kanji=char,
            fsrs_state=state,
            due=datetime.now(UTC),
            suspended=False,
        ),
        char,  # stand-in for the DueItem (compose only touches pair[0])
    )


def test_compose_session_caps_hard_and_interleaves():
    """A session is at most ~half hard, opens comfortable, and never stacks two hard cards."""
    from app.services.srs_service import classify_card, compose_session

    hard = [_mk_card(f"H{i}", {"stability": 1.0, "difficulty": 9.0}) for i in range(10)]
    easy = [_mk_card(f"E{i}", {"stability": 30.0}) for i in range(10)]
    stats = {f"H{i}": {"wrong": 1} for i in range(10)}
    # Worst case for the cap/interleave: feed all hard first.
    composed = compose_session(hard + easy, stats, limit=8)

    flags = [classify_card(p[0], stats) == "hard" for p in composed]
    assert len(composed) == 8
    assert sum(flags) <= 4  # at most floor(8 * 0.5)
    assert flags[0] is False  # comfortable opener
    assert not any(flags[i] and flags[i + 1] for i in range(len(flags) - 1))  # no two adjacent


def test_compose_session_new_cards_preserve_order():
    """Brand-new cards (no FSRS state) aren't 'hard', so priority order is kept."""
    from app.services.srs_service import compose_session

    cards = [_mk_card(f"N{i}", {}) for i in range(5)]
    composed = compose_session(cards, {}, limit=5)
    assert [p[1] for p in composed] == [f"N{i}" for i in range(5)]


@pytest.mark.asyncio
async def test_due_personalized_resumes_active_session():
    """An in-progress session is reused (same set, resume index), not re-minted, on reload."""
    import uuid
    from datetime import datetime, UTC
    from types import SimpleNamespace

    from app.models import Card
    from app.models.enums import CardType
    from app.utils.time import local_today, resolve_tz
    from app.core.config import get_settings

    uid = uuid.uuid4()
    now = datetime.now(UTC)
    ids = [uuid.uuid4() for _ in range(3)]
    cards = [
        Card(
            id=cid,
            user_id=uid,
            card_type=CardType.kanji,
            ref_kanji=ch,
            fsrs_state={},
            due=now,
            suspended=False,
        )
        for cid, ch in zip(ids, ["安", "難", "水"], strict=True)
    ]
    repo = FakeDueRepo(cards)
    repo._cards_by_id = {c.id: c for c in cards}

    async def _get_card(u, card_id):  # the resume path re-hydrates by id
        c = repo._cards_by_id.get(card_id)
        return c if c and c.user_id == u else None

    repo.get_card = _get_card  # type: ignore[assignment]

    # Use the same timezone-aware date calculation as the service
    tz = resolve_tz(None, get_settings().default_timezone)
    today = local_today(tz)

    # FIX: Ensure strategy matches (if your schema tracks it)
    # and local_day perfectly aligns with SrsService's evaluation.
    repo._active = SimpleNamespace(
        id=uuid.uuid4(),
        card_ids=[str(c) for c in ids],
        local_day=today,
        created_at=now,
        strategy="v1",  # Added to ensure the service matches the active strategy requested
    )

    async def reviewed_one(u, card_ids, since):  # learner finished card 1
        return 1

    repo.count_session_reviews = reviewed_one  # type: ignore[assignment]

    svc = SrsService(repo, FakeMultiContentRepo(["安", "難", "水"]))
    out, strategy = await svc.due_personalized(uid, limit=15, smart="v1")

    assert strategy == "session_resumed"
    assert [i.id for i in out.items] == ids  # same frozen set, frozen order
    assert out.session is not None
    assert out.session.completed == 1 and out.session.total == 3
