"""LessonService delivery + stepwise unlock + perfect grading (doc 42), with an in-memory fake repo
(no DB/LLM — matches the project's service-test style). Covers: parts segmentation, the unlock gate
(403 on a locked part), perfect-lesson detection, chapter→next-chapter unlock, answer-leak guard,
and queued feedback."""
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.models import Exercise
from app.schemas.exercise import GeneratedExercise  # noqa: F401  (keeps schema import path warm)
from app.schemas.lesson import AnswerIn, ExerciseOut, FeedbackIn
from app.services.lesson_service import LessonService


def _chapter(no: int, order: int, status: str = "published"):
    return SimpleNamespace(
        id=uuid.uuid4(), chapter_no=no, title_id=f"Bab {no}", title_en=None,
        order_index=order, status=status, level="N5",
    )


def _ex(chapter_id, pos: int) -> Exercise:
    # fill_blank: one accepted answer; grading kept private (never shipped).
    return Exercise(
        id=uuid.uuid4(), chapter_id=chapter_id, type="fill_blank", skill="grammar",
        content={"sentence_id": f"____ ({pos})", "ja": "secret", "romaji": "secret"},
        grading={"answer_set": ["はい"]}, fingerprint=f"fp{pos}", status="active", position=pos,
    )


class FakeRepo:
    def __init__(self, chapters, ex_by_chapter):
        self.chapters = chapters
        self.ex = ex_by_chapter
        self.progress: dict = {}
        self.attempts: list = []
        self.sessions: dict = {}
        self.feedback: dict = {}

    async def published_chapters(self):
        return [c for c in self.chapters if c.status == "published"]

    async def active_exercises(self, cid):
        return [e for e in self.ex.get(cid, []) if e.status == "active"]

    async def lesson_progress_for_chapter(self, uid, cid):
        return [p for (u, c, _), p in self.progress.items() if u == uid and c == cid]

    async def distinct_correct_count(self, uid, cid):
        ids = {e.id for e in self.ex.get(cid, [])}
        return len({a.exercise_id for a in self.attempts
                    if a.user_id == uid and a.correct and a.exercise_id in ids})

    async def get_exercise(self, eid):
        for lst in self.ex.values():
            for e in lst:
                if e.id == eid:
                    return e
        return None

    async def exercises_by_ids(self, ids):
        want = set(ids)
        return {e.id: e for lst in self.ex.values() for e in lst if e.id in want}

    async def active_lesson_session(self, uid, cid, part):
        return next((s for s in self.sessions.values()
                     if s.user_id == uid and s.kind == "lesson" and s.chapter_id == cid
                     and s.part_index == part and s.completed_at is None), None)

    async def create_lesson_session(self, uid, *, chapter_id, part_index, exercise_ids, local_day):
        sid = uuid.uuid4()
        s = SimpleNamespace(
            id=sid, user_id=uid, kind="lesson", chapter_id=chapter_id, part_index=part_index,
            card_ids=[str(i) for i in exercise_ids], local_day=local_day,
            created_at=datetime.now(UTC), completed_at=None,
        )
        self.sessions[sid] = s
        return s

    async def get_study_session(self, sid):
        return self.sessions.get(sid)

    async def count_session_answers(self, uid, ids, since):
        s = set(ids)
        return len({a.exercise_id for a in self.attempts
                    if a.user_id == uid and a.exercise_id in s and a.created_at >= since})

    async def session_attempts(self, uid, ids, since):
        s = set(ids)
        return [(a.exercise_id, a.correct) for a in self.attempts
                if a.user_id == uid and a.exercise_id in s and a.created_at >= since]

    async def add_attempt(self, attempt):
        attempt.created_at = datetime.now(UTC)
        self.attempts.append(attempt)
        return attempt

    async def upsert_lesson_progress(self, uid, cid, part, *, status, total, accuracy, perfect, stars):
        key = (uid, cid, part)
        row = self.progress.get(key)
        if row is None:
            row = SimpleNamespace(
                user_id=uid, chapter_id=cid, part_index=part, status=status, total=total,
                best_accuracy=accuracy, perfect=perfect, stars=stars, attempts=1,
                completed_at=datetime.now(UTC) if status == "done" else None,
            )
            self.progress[key] = row
        else:
            if status == "done":
                row.status = "done"
            row.best_accuracy = max(float(row.best_accuracy or 0), accuracy)
            row.perfect = bool(row.perfect) or perfect
            row.stars = max(int(row.stars), stars)
            row.attempts += 1
        return row

    async def complete_study_session(self, sess):
        sess.completed_at = datetime.now(UTC)

    async def upsert_feedback(self, uid, eid, *, vote, reason, comment, lang):
        status = "pending" if vote == "down" else "resolved"
        row = SimpleNamespace(status=status, vote=vote)
        self.feedback[(uid, eid)] = row
        return row


class FakeUsers:
    async def get_by_id(self, uid):
        return None  # → default timezone


def _svc(repo) -> LessonService:
    settings = SimpleNamespace(lesson_part_size=3, default_timezone="Asia/Singapore")
    svc = LessonService(session=None, settings=settings)
    svc.repo = repo
    svc.users = FakeUsers()
    return svc


@pytest.fixture
def two_chapters():
    c1, c2 = _chapter(1, 1), _chapter(2, 2)
    ex = {c1.id: [_ex(c1.id, i) for i in range(7)],   # 7 exercises → 3 parts (3,3,1)
          c2.id: [_ex(c2.id, i) for i in range(2)]}
    return c1, c2, ex


@pytest.mark.asyncio
async def test_path_has_no_level_field(two_chapters):
    c1, c2, ex = two_chapters
    out = await _svc(FakeRepo([c1, c2], ex)).path(uuid.uuid4())
    assert [n.parts_total for n in out.chapters] == [3, 1]
    assert out.chapters[0].state == "active" and out.chapters[1].state == "locked"
    assert "level" not in out.chapters[0].model_dump()       # no JLPT leak (AC)


@pytest.mark.asyncio
async def test_chapter_splits_into_parts(two_chapters):
    c1, _c2, ex = two_chapters
    uid = uuid.uuid4()
    sess = await _svc(FakeRepo([c1], ex)).start_lesson(uid, c1.id)
    assert sess.session.part_index == 0 and sess.session.parts_total == 3
    assert len(sess.exercises) == 3                          # one PART, not all 7


@pytest.mark.asyncio
async def test_part_locked_until_prev_done(two_chapters):
    c1, _c2, ex = two_chapters
    with pytest.raises(AppError) as ei:
        await _svc(FakeRepo([c1], ex)).start_lesson(uuid.uuid4(), c1.id, part=1)
    assert ei.value.status == 403 and ei.value.code == "part_locked"


@pytest.mark.asyncio
async def test_locked_chapter_refused(two_chapters):
    c1, c2, ex = two_chapters
    with pytest.raises(AppError) as ei:
        await _svc(FakeRepo([c1, c2], ex)).start_lesson(uuid.uuid4(), c2.id)
    assert ei.value.status == 403 and ei.value.code == "chapter_locked"


@pytest.mark.asyncio
async def test_perfect_lesson_and_unlock_flow(two_chapters):
    c1, c2, ex = two_chapters
    uid = uuid.uuid4()
    repo = FakeRepo([c1, c2], ex)
    svc = _svc(repo)

    async def clear_part(chapter, part, *, miss_first=False):
        s = await svc.start_lesson(uid, chapter.id, part=part)
        last = None
        for i, e in enumerate(s.exercises):
            if miss_first and i == 0:
                await svc.answer(uid, e.id, AnswerIn(session_id=s.session.id, answer={"text": "no"}))
            last = await svc.answer(uid, e.id, AnswerIn(session_id=s.session.id, answer={"text": "はい"}))
        return last

    r0 = await clear_part(c1, 0)                              # all correct → perfect
    assert r0.part_done and r0.perfect is True and r0.stars == 3
    r1 = await clear_part(c1, 1, miss_first=True)             # one miss → not perfect
    assert r1.part_done and r1.perfect is False and r1.stars in (1, 2)
    r2 = await clear_part(c1, 2)
    assert r2.part_done and r2.chapter_done is True           # last part → chapter done

    # chapter 1 done → chapter 2 now unlocked on the path
    path = await svc.path(uid)
    assert path.chapters[0].state == "done"
    assert path.chapters[1].state == "active"


@pytest.mark.asyncio
async def test_exercise_out_hides_answer():
    cid = uuid.uuid4()
    mcq = Exercise(
        id=uuid.uuid4(), chapter_id=cid, type="mcq", skill="grammar",
        content={"sentence_id": "____ です。", "ja": "がくせい です。",
                 "options": [{"id": "がくせい", "correct": True}, {"id": "せんせい"}], "romaji": "x"},
        grading={"answer": 0}, fingerprint="fp", status="active", position=0,
    )
    out = ExerciseOut.from_model(mcq).model_dump()
    assert "ja" not in out["content"] and "romaji" not in out["content"]   # full answer not leaked
    assert all("correct" not in o for o in out["content"]["options"])      # no correctness flag


@pytest.mark.asyncio
async def test_feedback_is_queued_pending(two_chapters):
    c1, _c2, ex = two_chapters
    svc = _svc(FakeRepo([c1], ex))
    eid = ex[c1.id][0].id
    out = await svc.feedback(uuid.uuid4(), eid, FeedbackIn(vote="down", reason="wrong_answer"))
    assert out.status == "pending"                            # report, not an instant edit


@pytest.mark.asyncio
async def test_stale_session_refreshes_to_active_bank(two_chapters):
    """After regenerate archives the frozen ids, resume must mint a fresh session on active rows."""
    c1, _c2, ex = two_chapters
    uid = uuid.uuid4()
    archived = ex[c1.id][0]
    archived.status = "archived"
    replacement = _ex(c1.id, 0)
    replacement.explanation_en = "Particle explanation EN."
    ex[c1.id] = [replacement, *ex[c1.id][1:]]
    repo = FakeRepo([c1], ex)
    stale = await repo.create_lesson_session(
        uid, chapter_id=c1.id, part_index=0, exercise_ids=[archived.id], local_day=datetime.now(UTC).date(),
    )
    stale.card_ids = [str(archived.id), *[str(e.id) for e in ex[c1.id][1:3]]]
    repo.sessions[stale.id] = stale

    sess = await _svc(repo).start_lesson(uid, c1.id)
    returned_ids = {e.id for e in sess.exercises}
    assert archived.id not in returned_ids
    assert replacement.id in returned_ids
    assert len(sess.exercises) == 3


@pytest.mark.asyncio
async def test_answer_falls_back_explanation_from_active_twin(two_chapters):
    c1, _c2, ex = two_chapters
    uid = uuid.uuid4()
    archived = ex[c1.id][0]
    archived.status = "archived"
    archived.explanation_id = "Penjelasan ID."
    archived.explanation_en = None
    replacement = _ex(c1.id, 0)
    replacement.fingerprint = archived.fingerprint
    replacement.explanation_id = "Penjelasan ID baru."
    replacement.explanation_en = "English explanation."
    ex[c1.id][0] = replacement
    repo = FakeRepo([c1], ex)
    repo.ex[archived.chapter_id].append(archived)  # keep archived row addressable by id
    sess = await repo.create_lesson_session(
        uid, chapter_id=c1.id, part_index=0, exercise_ids=[archived.id], local_day=datetime.now(UTC).date(),
    )

    out = await _svc(repo).answer(
        uid, archived.id,
        AnswerIn(session_id=sess.id, answer={"text": "はい"}),
    )
    assert out.explanation_en == "English explanation."


# ── correct-order audio / explain reconstruction (the shuffled word bank, doc 39) ──────────────

def test_canonical_sentence_rebuilds_from_scrambled_bank():
    """scramble_word_bank shuffles tokens + keeps the key in grading.order; canonical_sentence must
    invert it back to the real sentence (never join the shuffled tiles — that was the audio bug)."""
    import random

    from app.services.exercise_validate import scramble_word_bank
    from app.services.lesson_service import canonical_sentence

    content = {"tokens": ["わたし", "は", "かいしゃいん", "です"],
               "token_romaji": ["watashi", "wa", "kaishain", "desu"]}
    grading = {"order": [0, 1, 2, 3]}
    random.seed(7)  # deterministic non-identity shuffle
    scrambled, sgrading = scramble_word_bank(content, grading)

    assert scrambled["tokens"] != content["tokens"]  # bank really is shuffled at rest
    assert canonical_sentence(scrambled, sgrading) == "わたしはかいしゃいんです"


def test_canonical_sentence_falls_back_to_ja_then_bank():
    from app.services.lesson_service import canonical_sentence

    # sentence types carry the whole string; no order key
    assert canonical_sentence({"base": "あめがふる"}, {}) == "あめがふる"
    assert canonical_sentence({"ja": "ねこ", "base": " x"}, {}) == "ねこ"
    # tokens but no/!valid order → join as-is (still better than nothing)
    assert canonical_sentence({"tokens": ["ね", "こ"]}, {"order": [0]}) == "ねこ"
    assert canonical_sentence({}, {}) is None


def test_align_notes_rekeys_by_content_not_authored_index():
    """token_notes[].index references the LLM's own (unreliable) tile order; we re-key by content so
    tapping a tile shows ITS note. Mirrors 「あなたは医者ですか」: notes authored 1/0/2 must land on the
    reading-order tiles 0/2/3 (か matches ですか by containment), keyed off related_vocab here."""
    from app.services.lesson_service import _align_notes_to_tokens

    tokens = ["あなた", "は", "医者", "ですか"]
    romaji = ["anata", "wa", "isha", "desu ka"]
    notes = [
        {"index": 1, "note_en": "you", "related_vocab": [{"ja": "あなた", "romaji": "anata"}]},
        {"index": 0, "note_en": "doctor", "related_vocab": [{"ja": "医者", "romaji": "isha"}]},
        {"index": 2, "note_en": "question particle", "related_vocab": [{"ja": "か", "romaji": "ka"}]},
    ]
    out, old_to_new = _align_notes_to_tokens(notes, tokens, romaji)
    landed = {n["index"]: n["related_vocab"][0]["ja"] for n in out}
    assert landed == {0: "あなた", 2: "医者", 3: "か"}
    assert tokens[3] == "ですか"  # the 「か」 note sits on the ですか tile
    assert old_to_new == {1: 0, 0: 2, 2: 3}  # focus_index remaps through this
    assert 1 not in landed


def test_align_notes_match_romaji_when_ja_is_kana_and_vocab_is_kanji():
    """The 「わたしはきのうはたらきました」 report: notes wrote romaji ('Kinou') not 「kana」, and their
    related_vocab was the KANJI form (昨日/働きます) — JA-surface matching dropped every note. note_id
    + the quoted romaji must match the kana tiles via `token_romaji`."""
    from app.services.lesson_service import _align_notes_to_tokens

    tokens = ["わたし", "は", "きのう", "はたらきました"]
    romaji = ["watashi", "wa", "kinou", "hatarakimashita"]
    notes = [
        {"index": 2, "note_id": "kinou", "note_en": "'Kinou' means 'yesterday'.",
         "related_vocab": [{"ja": "昨日", "romaji": "kinou"}]},
        {"index": 3, "note_id": "hatarakimashita", "note_en": "'Hatarakimashita' is past tense.",
         "related_vocab": [{"ja": "働きます", "romaji": "hatarakimasu"}]},
        {"index": 1, "note_id": "wa_particle", "note_en": "'Wa' marks the topic 'Watashi'.",
         "related_vocab": [{"ja": "昨日", "romaji": "kinou"}]},  # sibling junk
    ]
    out, _ = _align_notes_to_tokens(notes, tokens, romaji)
    landed = {n["index"]: n["note_id"] for n in out}
    # all three kept, and 'wa_particle' lands on は (1), NOT on わたし despite "Watashi" in the prose
    assert landed == {1: "wa_particle", 2: "kinou", 3: "hatarakimashita"}


def test_align_notes_prefers_quoted_token_over_sibling_vocab():
    """「それはインドのおもちゃです」: notes carried sibling related_vocab (玩具/食品/食べ物). The 「…」 token in
    note_en must win so それ/の/おもちゃ keep their notes instead of all being dropped."""
    from app.services.lesson_service import _align_notes_to_tokens

    tokens = ["それ", "は", "インド", "の", "おもちゃ", "です"]
    romaji = ["sore", "wa", "indo", "no", "omocha", "desu"]
    notes = [
        {"index": 0, "note_id": "sore", "note_en": "「それ」 means 'that'.", "related_vocab": [{"ja": "玩具"}]},
        {"index": 3, "note_id": "no", "note_en": "「の」 links two nouns.", "related_vocab": [{"ja": "食品"}]},
        {"index": 4, "note_id": "omocha", "note_en": "「おもちゃ」 means 'toy'.", "related_vocab": [{"ja": "食べ物"}]},
    ]
    out, _ = _align_notes_to_tokens(notes, tokens, romaji)
    assert {n["index"] for n in out} == {0, 3, 4}
