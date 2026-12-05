"""Exam sessions (spec 005): start, answer, close sections, submit, history, prediction, review,
choukai audio. Orchestration only — layout, timing, grading and prediction are pure modules.

Ports are injected so tests run without a database or network: `store` (ExamSessionRepo),
`bank` (an async loader), `now` (the clock), `tts` and `meter` (audio quota).
"""
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any, Protocol

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.base import uuid7
from app.models import ExamAnswer, ExamSession
from app.schemas.exam import (
    AnswerOut,
    ExamItem,
    ExamResult,
    ExamSessionOut,
    Grade,
    HistoryItem,
    HistoryOut,
    ItemOut,
    ItemResult,
    Prediction,
    ReviewItem,
    ReviewOut,
    SectionOut,
    ShortfallOut,
)
from app.services import exam_session_rules as rules
from app.services.exam_audio import ExamAudio, ExamVoices, Tts
from app.services.exam_bank import Bank, audio_lines, complete_from_bank, draw, feedback_for, to_item_out
from app.services.exam_layout import MONDAI, MONDAI_BY_ID, SECTION_BY_ID
from app.services.exam_prediction import MAX_ANSWERS, AnswerRecord, predict
from app.services.exam_scoring import score

REVIEW_LIST_LIMIT = 50
REVIEW_PRACTICE_SIZE = 20
_MONDAI_ORDER = [m.id for m in MONDAI]


class ExamStore(Protocol):
    async def add_session(self, rec: ExamSession) -> None: ...
    async def save_session(self, rec: ExamSession) -> None: ...
    async def get_session(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ExamSession | None: ...
    async def list_sessions(self, user_id: uuid.UUID, limit: int) -> list[ExamSession]: ...
    async def sessions_by_ids(self, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[ExamSession]: ...
    async def session_answers(self, session_id: uuid.UUID) -> list[ExamAnswer]: ...
    async def put_answer(self, a: ExamAnswer) -> None: ...
    async def delete_answer(self, session_id: uuid.UUID, item_index: int) -> None: ...
    async def graded_answers(self, user_id: uuid.UUID, limit: int) -> list[ExamAnswer]: ...
    async def latest_per_item(self, user_id: uuid.UUID) -> list[ExamAnswer]: ...


class AudioMeter(Protocol):
    async def pre_check(self, user_id: uuid.UUID) -> None: ...
    async def record(self, user_id: uuid.UUID, chars: int, *, cache_hit: bool, meta: dict[str, Any]) -> None: ...


class ExamService:
    def __init__(
        self,
        store: ExamStore,
        *,
        bank: Callable[[], Awaitable[Bank]],
        now: Callable[[], datetime],
        tts: Tts | None = None,
        meter: AudioMeter | None = None,
        voices: ExamVoices | None = None,
    ):
        self.store = store
        self.bank = bank
        self.now = now
        self.tts = tts
        self.meter = meter
        if voices is None:
            st = get_settings()
            voices = ExamVoices(st.exam_voice_narrator, st.exam_voice_female, st.exam_voice_male)
        self.voices = voices

    # ── start ────────────────────────────────────────────────────────────────────────────────
    async def start(self, user_id: uuid.UUID, mode: str, scope: str | None) -> ExamSessionOut:
        now = self.now()
        sid = uuid7()
        bank = await self.bank()
        shortfall: list[dict[str, Any]] = []
        if mode == "simulation":
            scope = None
            items, shortfall = draw(bank, scope="simulation", seed=str(sid))
        elif scope == rules.REVIEW_SCOPE:
            items = await self._review_items(user_id, REVIEW_PRACTICE_SIZE)
            if not items:
                raise AppError("conflict", 409, "Nothing to review yet")
        elif scope in SECTION_BY_ID or scope in MONDAI_BY_ID:
            items, shortfall = draw(bank, scope=scope, seed=str(sid))
        else:
            raise AppError("validation_error", 400, "scope must be a section, a mondai or 'review'")
        if not items:
            raise AppError("conflict", 409, "No items available for this scope")
        rec = ExamSession(
            id=sid, user_id=user_id, mode=mode, scope=scope, set_version=bank.set_version,
            items=[i.model_dump(mode="json") for i in items],
            sections=rules.new_sections(mode, scope, now), shortfall=shortfall,
            status="open", scores=None, created_at=now, submitted_at=None,
        )
        await self.store.add_session(rec)
        return await self._out(rec, [])

    # ── read ─────────────────────────────────────────────────────────────────────────────────
    async def get(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ExamSessionOut:
        rec = await self._load(user_id, session_id)
        answers = await self._refresh(rec)
        return await self._out(rec, answers)

    async def history(self, user_id: uuid.UUID, limit: int) -> HistoryOut:
        out = []
        for rec in await self.store.list_sessions(user_id, limit):
            answers = await self.store.session_answers(rec.id)
            grade = Grade.model_validate(rec.scores) if rec.scores else None
            out.append(HistoryItem(
                id=rec.id, mode=rec.mode, scope=rec.scope, status=rec.status, created_at=rec.created_at,
                submitted_at=rec.submitted_at, scores=grade.scores if grade else None,
                answered=sum(a.choice is not None for a in answers), total=len(rec.items),
            ))
        return HistoryOut(items=out)

    # ── answer ───────────────────────────────────────────────────────────────────────────────
    async def answer(self, user_id: uuid.UUID, session_id: uuid.UUID, index: int, choice: int | None) -> AnswerOut:
        rec = await self._load(user_id, session_id)
        answers = await self._refresh(rec)
        if rec.status == "submitted":
            raise AppError("session_submitted", 409, "This session has been submitted")
        if not 0 <= index < len(rec.items):
            raise AppError("validation_error", 400, "index out of range")
        (item,) = await self._complete([ExamItem.model_validate(rec.items[index])])
        if choice is not None and not 0 <= choice < len(item.options):
            raise AppError("validation_error", 400, "choice out of range")
        section_n = SECTION_BY_ID[MONDAI_BY_ID[item.mondai].section].n
        if not rules.accepts(rec.sections, section_n, self.now(), mode=rec.mode):
            raise AppError("section_closed", 409, "This section is closed")
        if rec.mode == "practice":
            done = next((a for a in answers if a.item_index == index), None)
            if done is not None:  # the first answer stands
                return AnswerOut(saved=True, feedback=feedback_for(item, done.choice))
            if choice is None:
                raise AppError("validation_error", 400, "choice is required in practice")
        if choice is None:
            await self.store.delete_answer(rec.id, index)
            return AnswerOut(saved=True, feedback=None)
        await self.store.put_answer(self._answer_row(rec, index, item, choice))
        return AnswerOut(saved=True, feedback=feedback_for(item, choice) if rec.mode == "practice" else None)

    # ── sections and submit ──────────────────────────────────────────────────────────────────
    async def close_section(self, user_id: uuid.UUID, session_id: uuid.UUID, n: int) -> ExamSessionOut:
        rec = await self._load(user_id, session_id)
        answers = await self._refresh(rec)
        if rec.status == "open":
            if rec.mode == "practice":
                raise AppError("conflict", 409, "Practice has no timed sections")
            closed = rules.close(rec.sections, n, self.now())
            if closed is None:
                raise AppError("conflict", 409, "That section is not open")
            rec.sections = closed
            if rules.all_closed(closed):
                answers = await self._submit(rec, answers)
            await self.store.save_session(rec)
        return await self._out(rec, answers)

    async def open_section(self, user_id: uuid.UUID, session_id: uuid.UUID, n: int) -> ExamSessionOut:
        rec = await self._load(user_id, session_id)
        answers = await self._refresh(rec)
        if rec.status == "open":
            opened = rules.open_section(rec.sections, n, self.now())
            if opened is None:
                raise AppError("conflict", 409, "That section cannot be started now")
            rec.sections = opened
            await self.store.save_session(rec)
        return await self._out(rec, answers)

    async def submit(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ExamSessionOut:
        rec = await self._load(user_id, session_id)
        answers = await self._refresh(rec)
        if rec.status == "open":
            answers = await self._submit(rec, answers)
            await self.store.save_session(rec)
        return await self._out(rec, answers)

    # ── prediction and review ────────────────────────────────────────────────────────────────
    async def prediction(self, user_id: uuid.UUID) -> Prediction:
        rows = await self.store.graded_answers(user_id, MAX_ANSWERS)
        records = [AnswerRecord(mondai=a.mondai, correct=a.correct, mode=a.mode, answered_at=a.answered_at)
                   for a in rows]
        return predict(records, now=self.now())

    async def review(self, user_id: uuid.UUID) -> ReviewOut:
        misses = await self._misses(user_id, REVIEW_LIST_LIMIT)
        out = []
        for a, item in misses:
            lines = audio_lines(item)
            view = to_item_out(item, index=0, choice=None, feedback=None)
            out.append(ReviewItem(
                item_id=item.id, mondai=item.mondai, kind=MONDAI_BY_ID[item.mondai].kind, prompt=item.prompt,
                build=item.build, passage=item.passage, table=item.table, audio=view.audio if lines else None,
                options=list(item.options), answer=item.answer, explanation=item.explanation,
                explanation_en=item.explanation_en, reading=item.reading,
                last_choice=a.choice, missed_at=a.answered_at,
            ))
        return ReviewOut(items=out)

    # ── audio ────────────────────────────────────────────────────────────────────────────────
    async def audio(self, user_id: uuid.UUID, session_id: uuid.UUID, index: int, line: int) -> bytes:
        rec = await self._load(user_id, session_id)
        if not 0 <= index < len(rec.items):
            raise AppError("not_found", 404, "No such item")
        item = ExamItem.model_validate(rec.items[index])
        lines = audio_lines(item)
        if not 0 <= line < len(lines):
            raise AppError("not_found", 404, "No such audio line")
        if self.tts is None:
            raise AppError("service_unavailable", 503, "TTS not configured")
        if self.meter is not None:
            await self.meter.pre_check(user_id)
        data, hit = await ExamAudio(self.tts, self.voices, set_version=rec.set_version).clip(item, line)
        if self.meter is not None:
            await self.meter.record(user_id, len(lines[line].text), cache_hit=hit,
                                    meta={"exam_item": item.id, "line": line, "source": "exam"})
        return data

    # ── internals ────────────────────────────────────────────────────────────────────────────
    async def _load(self, user_id: uuid.UUID, session_id: uuid.UUID) -> ExamSession:
        rec = await self.store.get_session(user_id, session_id)
        if rec is None:
            raise AppError("not_found", 404, "Exam session not found")
        return rec

    async def _refresh(self, rec: ExamSession) -> list[ExamAnswer]:
        """Apply deadlines; a simulation whose sections have all closed is submitted."""
        answers = await self.store.session_answers(rec.id)
        if rec.status == "open" and rec.mode == "simulation":
            sections = rules.advance(rec.sections, self.now())
            changed = sections != rec.sections
            if changed:
                rec.sections = sections
            if rules.all_closed(sections):
                answers = await self._submit(rec, answers)
                changed = True
            if changed:
                await self.store.save_session(rec)
        return answers

    def _answer_row(self, rec: ExamSession, index: int, item: ExamItem, choice: int | None) -> ExamAnswer:
        return ExamAnswer(
            id=uuid7(), session_id=rec.id, user_id=rec.user_id, item_index=index, item_id=item.id,
            mondai=item.mondai, mode=rec.mode, choice=choice, correct=choice == item.answer,
            answered_at=self.now(),
        )

    async def _submit(self, rec: ExamSession, answers: list[ExamAnswer]) -> list[ExamAnswer]:
        """Grade and close. In a simulation every unanswered item is written as a blank (wrong);
        practice grades only what was answered."""
        now = self.now()
        by_index = {a.item_index: a for a in answers}
        items = [ExamItem.model_validate(d) for d in rec.items]
        if rec.mode == "simulation":
            for n, item in enumerate(items):
                if n not in by_index:
                    blank = self._answer_row(rec, n, item, None)
                    await self.store.put_answer(blank)
                    by_index[n] = blank
        graded = [(items[n].mondai, a.correct) for n, a in sorted(by_index.items())]
        rec.scores = score(graded).model_dump(mode="json")
        rec.sections = rules.close_all(rec.sections, now)
        rec.status = "submitted"
        rec.submitted_at = now
        return list(by_index.values())

    async def _misses(self, user_id: uuid.UUID, limit: int) -> list[tuple[ExamAnswer, ExamItem]]:
        latest = [a for a in await self.store.latest_per_item(user_id) if not a.correct]
        latest.sort(key=lambda a: a.answered_at, reverse=True)
        latest = latest[:limit]
        sessions = {s.id: s for s in await self.store.sessions_by_ids(user_id, list({a.session_id for a in latest}))}
        found = []
        for a in latest:
            s = sessions.get(a.session_id)
            if s is not None and 0 <= a.item_index < len(s.items):
                found.append((a, ExamItem.model_validate(s.items[a.item_index])))
        items = await self._complete([item for _, item in found])
        return [(a, item) for (a, _), item in zip(found, items, strict=True)]

    async def _complete(self, items: list[ExamItem]) -> list[ExamItem]:
        """Stored copies show the bank's current readings and explanations (AC-005-16, 18)."""
        bank = await self.bank()
        return [complete_from_bank(i, bank.by_id.get(i.id)) for i in items]

    async def _review_items(self, user_id: uuid.UUID, size: int) -> list[ExamItem]:
        items = [item for _, item in await self._misses(user_id, size)]
        return sorted(items, key=lambda i: _MONDAI_ORDER.index(i.mondai))

    async def _out(self, rec: ExamSession, answers: list[ExamAnswer]) -> ExamSessionOut:
        by_index = {a.item_index: a for a in answers}
        items = await self._complete([ExamItem.model_validate(d) for d in rec.items])
        submitted = rec.status == "submitted"
        views: list[ItemOut] = []
        for n, item in enumerate(items):
            a = by_index.get(n)
            choice = a.choice if a else None
            show = submitted or (rec.mode == "practice" and a is not None)
            views.append(to_item_out(item, index=n, choice=choice, feedback=feedback_for(item, choice) if show else None))
        result = None
        if submitted and rec.scores:
            grade = Grade.model_validate(rec.scores)
            result = ExamResult(
                **grade.model_dump(),
                items=[
                    ItemResult(index=n, choice=by_index[n].choice if n in by_index else None, answer=item.answer,
                               correct=bool(by_index[n].correct) if n in by_index else False,
                               explanation=item.explanation, explanation_en=item.explanation_en,
                               options=list(item.options))
                    for n, item in enumerate(items)
                ],
            )
        return ExamSessionOut(
            id=rec.id, mode=rec.mode, scope=rec.scope, status=rec.status, set_version=rec.set_version,
            created_at=rec.created_at, submitted_at=rec.submitted_at, server_now=self.now(),
            sections=[SectionOut.model_validate(s) for s in rec.sections],
            shortfall=[ShortfallOut.model_validate(s) for s in rec.shortfall or []],
            items=views, result=result,
        )

