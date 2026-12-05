"""Lessons delivery (doc 42): serve the chapter path, run a frozen lesson PART, grade answers, and
record durable progress — all **DB reads + DB/STT grading, no LLM on the answer path** (the cost
guarantee). Explanations are pre-generated on the exercise row (`explanation_*`, `explain_meta`).

A chapter's active exercises are sliced deterministically into ordered parts of
`settings.lesson_part_size`; a learner clears them one at a time (1/3 → 2/3 → 3/3). Unlocking is
part/chapter completion recorded in `lesson_progress` — never XP. Personalization (adaptive
ordering) is the deferred seam; v1 delivery is coverage-first by `position`.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

from app.core.config import Settings
from app.core.errors import AppError
from app.models import ExerciseAttempt
from app.repositories.learning_repo import LearningRepo
from app.repositories.source_repo import SourceRepo
from app.repositories.user_repo import UserRepo
from app.schemas.lesson import (
    AnswerIn,
    AnswerResult,
    ExplainMeta,
    ExplainTokenNote,
    ExplainVocabRef,
    ChapterNode,
    ExerciseOut,
    FeedbackIn,
    FeedbackOut,
    LessonPathOut,
    LessonSessionInfo,
    LessonSessionOut,
    SourceRef,
)
from app.services.lesson_grading import grade
from app.utils.time import local_today, resolve_tz


def _correct_order(content: dict[str, Any], grading: dict[str, Any]) -> list[int] | None:
    """The permutation that rebuilds the sentence from the *scrambled* word bank.

    `build_sentence`/`listen_choose` store `tokens` shuffled (so the bank isn't pre-solved) and keep
    the answer key in `grading.order`: `tokens[order[k]]` is the k-th token of the real sentence
    (`scramble_word_bank`, doc 39). Returns that index list when it's a valid full permutation, else
    None (every other type renders tokens in reading order already)."""
    tokens = content.get("tokens")
    order = grading.get("order")
    if not isinstance(tokens, list) or not isinstance(order, list):
        return None
    if len(order) != len(tokens) or sorted(order) != list(range(len(tokens))):
        return None
    return [int(i) for i in order]


def canonical_sentence(content: dict[str, Any], grading: dict[str, Any]) -> str | None:
    """The correct JA sentence for an exercise, for audio playback (never join the shuffled bank).

    Tile types reorder by the answer key; sentence types carry the whole string in `ja`/`base`."""
    order = _correct_order(content, grading)
    tokens = content.get("tokens")
    if order is not None and isinstance(tokens, list):
        return "".join(str(tokens[i]) for i in order)
    for key in ("ja", "base"):
        val = content.get(key)
        if isinstance(val, str) and val.strip():
            return val
    if isinstance(tokens, list) and tokens:
        return "".join(str(t) for t in tokens)
    return None


def _note_keys(note: dict[str, Any]) -> list[str]:
    """Identity hints for the token a note is about, most-specific first (lowercased).

    `token_notes[].index` references the LLM's own tile order — unreliable — so we match the note to
    a token by *content* instead. The strong signals are `note_id` (usually the token's romaji, e.g.
    "kinou", "wa_particle") and the FIRST quoted token in `note_en` (「それ」 or 'Kinou'). These are
    matched against the token's romaji AND its surface, so a kana token (きのう) still pairs with a
    romaji note ('Kinou'). `related_vocab` is last-resort only — it frequently holds an unrelated
    sibling word (a note about 「それ」 may list 玩具/toy)."""
    keys: list[str] = []
    nid = note.get("note_id")
    if isinstance(nid, str) and nid.strip():
        keys.append(nid.strip().lower())
    txt = note.get("note_en")
    if isinstance(txt, str):
        m = re.search(r"「([^」]+)」|'([^']+)'|\"([^\"]+)\"", txt)
        if m:
            keys.append(next(g for g in m.groups() if g).strip().lower())
    rv = note.get("related_vocab")
    if isinstance(rv, list) and rv and isinstance(rv[0], dict):
        for field in ("romaji", "ja"):
            val = rv[0].get(field)
            if isinstance(val, str) and val.strip():
                keys.append(val.strip().lower())
    return keys


def _align_notes_to_tokens(
    notes: list[dict[str, Any]], tokens: list[str], romaji: list[str]
) -> tuple[list[dict[str, Any]], dict[int, int]]:
    """Re-key token notes onto `tokens` by content, returning (notes_with_fixed_index,
    old_index→new_index). Each note claims the token whose romaji/surface its keys identify — exact
    matches first, then containment (so 「か」 lands on 「ですか」, and "wa_particle" on the は tile)."""
    toks = [t.lower() for t in tokens]
    roms = [(romaji[j] if j < len(romaji) else "").lower() for j in range(len(tokens))]
    used: set[int] = set()
    assigned: dict[int, int] = {}  # position in `notes` -> token index

    def claim(ni: int, j: int) -> None:
        used.add(j)
        assigned[ni] = j

    for exact in (True, False):
        for ni, n in enumerate(notes):
            if ni in assigned:
                continue
            for key in _note_keys(n):
                hit = None
                for j in range(len(tokens)):
                    if j in used:
                        continue
                    if exact:
                        if key == roms[j] or key == toks[j]:
                            hit = j
                            break
                    else:
                        if (roms[j] and (roms[j] in key or key in roms[j])) or (
                            toks[j] and (toks[j] in key or key in toks[j])
                        ):
                            hit = j
                            break
                if hit is not None:
                    claim(ni, hit)
                    break

    out: list[dict[str, Any]] = []
    old_to_new: dict[int, int] = {}
    for ni, n in enumerate(notes):
        if ni not in assigned:
            continue
        new_index = assigned[ni]
        out.append({**n, "index": new_index})
        old = n.get("index")
        if isinstance(old, int):
            old_to_new[old] = new_index
    out.sort(key=lambda n: n["index"])
    return out, old_to_new


class LessonService:
    def __init__(self, session, settings: Settings):
        self.s = session
        self.settings = settings
        self.repo = LearningRepo(session)
        self.sources = SourceRepo(session)
        self.users = UserRepo(session)

    def _part_size(self) -> int:
        return max(1, int(self.settings.lesson_part_size))

    def _slice_parts(self, exercises: list) -> list[list]:
        size = self._part_size()
        return [exercises[i : i + size] for i in range(0, len(exercises), size)]

    def _session_is_stale(self, card_ids: list[str], by_id: dict[uuid.UUID, Any]) -> bool:
        """True when a frozen session still points at archived/missing exercises (post-regenerate)."""
        for cid in card_ids:
            ex = by_id.get(uuid.UUID(cid))
            if ex is None or ex.status != "active":
                return True
        return False

    async def _active_twin(self, ex) -> Any | None:
        """The current active bank item at the same slot, after a regenerate archived this row."""
        if not ex.chapter_id:
            return None
        active = await self.repo.active_exercises(ex.chapter_id)
        return next(
            (e for e in active if e.position == ex.position and e.type == ex.type),
            None,
        )

    async def _resolve_explanations(self, ex) -> tuple[str | None, str | None, str | None]:
        """Fill missing EN from the active twin only when content is identical (same fingerprint).

        After a full regenerate the twin at the same slot is a different item — do not merge."""
        expl_id, expl_en, expl_romaji = ex.explanation_id, ex.explanation_en, ex.explanation_romaji
        if expl_en:
            return expl_id, expl_en, expl_romaji
        twin = await self._active_twin(ex)
        if twin is None or twin.fingerprint != ex.fingerprint:
            return expl_id, expl_en, expl_romaji
        return (
            expl_id or twin.explanation_id,
            twin.explanation_en,
            expl_romaji or twin.explanation_romaji,
        )

    async def _user_tz_name(self, user_id: uuid.UUID) -> str | None:
        user = await self.users.get_by_id(user_id)
        return user.timezone if user else None

    # ── path + per-chapter state (shared by path() and start_lesson()) ─────
    async def _chapter_states(self, user_id: uuid.UUID) -> list[dict[str, Any]]:
        chapters = await self.repo.published_chapters()
        out: list[dict[str, Any]] = []
        prev_done = True  # the first real chapter is always reachable
        for ch in chapters:
            active = await self.repo.active_exercises(ch.id)
            size = self._part_size()
            parts_total = (len(active) + size - 1) // size
            progress = await self.repo.lesson_progress_for_chapter(user_id, ch.id)
            done_parts = {p.part_index for p in progress if p.status == "done" and p.part_index < parts_total}
            completed = await self.repo.distinct_correct_count(user_id, ch.id)
            if parts_total == 0:
                state = "locked"  # nothing to play yet; does not advance/block the frontier
            else:
                chapter_done = len(done_parts) >= parts_total
                state = "done" if chapter_done else ("active" if prev_done else "locked")
                prev_done = chapter_done
            out.append({
                "chapter": ch, "active": active, "parts_total": parts_total,
                "completed_parts": len(done_parts), "completed": completed,
                "state": state, "done_parts": done_parts,
            })
        return out

    async def path(self, user_id: uuid.UUID, lang: str = "id") -> LessonPathOut:
        states = await self._chapter_states(user_id)
        nodes = [
            ChapterNode(
                chapter_id=st["chapter"].id,
                chapter_no=st["chapter"].chapter_no,
                title_id=st["chapter"].title_id or f"Bab {st['chapter'].chapter_no}",
                title_en=st["chapter"].title_en,
                order_index=st["chapter"].order_index,
                total=len(st["active"]),
                completed=st["completed"],
                parts_total=st["parts_total"],
                completed_parts=st["completed_parts"],
                state=st["state"],
                xp=st["completed"] * 10,  # display-only (never a gate)
            )
            for st in states
        ]
        return LessonPathOut(chapters=nodes)

    # ── start / resume one part ────────────────────────────────────────────
    async def start_lesson(
        self, user_id: uuid.UUID, chapter_id: uuid.UUID, part: int | None = None
    ) -> LessonSessionOut:
        states = await self._chapter_states(user_id)
        st = next((s for s in states if s["chapter"].id == chapter_id), None)
        if st is None:
            raise AppError("not_found", 404, "Chapter not found or not published")
        if st["parts_total"] == 0:
            raise AppError("no_exercises", 404, "Chapter has no exercises yet")
        if st["state"] == "locked":
            raise AppError("chapter_locked", 403, "Finish the previous chapter first")

        parts = self._slice_parts(st["active"])
        parts_total = len(parts)
        done_parts: set[int] = st["done_parts"]
        if part is None:
            # current = first not-done part; if every part is already done (a replay), start over at 0.
            part = next((k for k in range(parts_total) if k not in done_parts), 0)
        else:
            if not (0 <= part < parts_total):
                raise AppError("not_found", 404, "Part out of range")
            if part > 0 and (part - 1) not in done_parts:
                raise AppError("part_locked", 403, "Finish the previous part first")

        part_ex = parts[part]
        sess = await self.repo.active_lesson_session(user_id, chapter_id, part)
        if sess is not None:
            by_id = await self.repo.exercises_by_ids([uuid.UUID(c) for c in sess.card_ids])
            if self._session_is_stale(sess.card_ids, by_id):
                await self.repo.complete_study_session(sess)
                sess = None
        if sess is None:
            tz = resolve_tz(await self._user_tz_name(user_id), self.settings.default_timezone)
            sess = await self.repo.create_lesson_session(
                user_id, chapter_id=chapter_id, part_index=part,
                exercise_ids=[e.id for e in part_ex], local_day=local_today(tz),
            )
            ordered, cursor = part_ex, 0
        else:
            by_id = await self.repo.exercises_by_ids([uuid.UUID(c) for c in sess.card_ids])
            ordered = [by_id[uuid.UUID(c)] for c in sess.card_ids if uuid.UUID(c) in by_id]
            cursor = await self.repo.count_session_answers(
                user_id, [e.id for e in ordered], sess.created_at
            )

        return LessonSessionOut(
            session=LessonSessionInfo(
                id=sess.id, chapter_id=chapter_id, part_index=part,
                parts_total=parts_total, completed=cursor, total=len(ordered),
            ),
            exercises=[ExerciseOut.from_model(e) for e in ordered],
        )

    # ── answer one item (DB/STT grade, write attempt, advance progress) ────
    async def answer(
        self, user_id: uuid.UUID, exercise_id: uuid.UUID, body: AnswerIn
    ) -> AnswerResult:
        ex = await self.repo.get_exercise(exercise_id)
        if ex is None:
            raise AppError("not_found", 404, "Exercise not found")
        sess = await self.repo.get_study_session(body.session_id)
        if sess is None or sess.user_id != user_id or sess.kind != "lesson":
            raise AppError("not_found", 404, "Lesson session not found")

        correct, expected = grade(ex, body.answer, body.spoken_text)

        if body.spoken_text is not None:
            answer_json: Any = {"spoken_text": body.spoken_text}
        elif isinstance(body.answer, (dict, list)):
            answer_json = body.answer
        elif body.answer is not None:
            answer_json = {"value": body.answer}
        else:
            answer_json = None
        await self.repo.add_attempt(ExerciseAttempt(
            user_id=user_id, exercise_id=exercise_id, lang=body.lang,
            answer=answer_json, correct=correct, elapsed_ms=body.elapsed_ms,
        ))

        card_ids = [uuid.UUID(c) for c in sess.card_ids]
        run = await self.repo.session_attempts(user_id, card_ids, sess.created_at)
        combo = 0
        for _eid, c in reversed(run):
            if c:
                combo += 1
            else:
                break
        xp = (10 + min(max(combo - 1, 0), 5) * 2) if correct else 0

        content = ex.content or {}
        expl_id, expl_en, expl_romaji = await self._resolve_explanations(ex)
        meta_raw = content.get("explain_meta")
        explain_meta = None
        if isinstance(meta_raw, dict):
            tokens_raw = content.get("tokens")
            tr_raw = content.get("token_romaji")
            tokens = [str(t) for t in tokens_raw] if isinstance(tokens_raw, list) else []
            tr = [str(r) for r in tr_raw] if isinstance(tr_raw, list) else []
            # `tokens` are stored shuffled for tile types — reorder the bank back to the real
            # sentence so the breakdown reads left-to-right (the learner has already answered, so
            # revealing order is fine), then re-key the notes onto it BY SURFACE (their authored
            # `index` references the LLM's own tile order, which is unreliable — see
            # `_align_notes_to_tokens`). This is what makes tapping a tile show ITS note.
            raw_notes = [n for n in (meta_raw.get("token_notes") or []) if isinstance(n, dict)]
            focus = meta_raw.get("focus_index")
            order = _correct_order(content, ex.grading or {})
            if order is not None:
                # Tile types (build_sentence / listen_choose) store a shuffled bank — reorder it to
                # the real sentence and re-key the notes onto it by surface.
                tokens = [tokens[i] for i in order]
                if len(tr) == len(order):
                    tr = [tr[i] for i in order]
                raw_notes, old_to_new = _align_notes_to_tokens(raw_notes, tokens, tr)
                if isinstance(focus, int):
                    focus = old_to_new.get(focus)
                if focus is None:
                    focus = raw_notes[0]["index"] if raw_notes else 0
            elif not tokens:
                # No token row (translate_word / match_pairs): the notes are a vocab cluster the LLM
                # tagged all at index 0 — index-keying collapses them to "the last note wins" and
                # masks the real explanation. Drop them; the panel shows the explanation body.
                raw_notes = []
                focus = None
            # else: a non-shuffled token type (fill_blank / mcq / speak_repeat / transform) already
            # has tokens + notes in reading order — pass them through untouched.
            explain_meta = ExplainMeta(
                focus_index=focus,
                tokens=tokens,
                token_romaji=tr,
                token_notes=[ExplainTokenNote(**n) for n in raw_notes],
                related_vocab=[
                    ExplainVocabRef(**v) for v in (meta_raw.get("related_vocab") or [])
                    if isinstance(v, dict)
                ],
            )
        result = AnswerResult(
            correct=correct, expected=expected,
            explanation_id=expl_id, explanation_en=expl_en,
            explanation_romaji=expl_romaji,
            explain_meta=explain_meta,
            meaning_id=content.get("meaning_id"), meaning_en=content.get("meaning_en"),
            ja=content.get("ja") or content.get("base"),  # transform has `base`, not `ja`
            romaji=content.get("romaji"),
            xp=xp, combo=combo,
        )
        if ex.source_id:
            src = await self.sources.get(ex.source_id)
            result.source = SourceRef(
                source_id=ex.source_id,
                file_name=getattr(src, "file_name", None) if src else None, page=ex.page,
            )

        answered = {eid for eid, _ in run}
        part_done = len(card_ids) > 0 and len(answered) >= len(card_ids)
        if part_done and sess.completed_at is None and sess.chapter_id and sess.part_index is not None:
            correct_ids = {eid for eid, c in run if c}
            wrong_any = any(not c for _e, c in run)
            total = len(card_ids)
            accuracy = round(len(correct_ids) / total * 100, 2) if total else 0.0
            perfect = len(correct_ids) == total and not wrong_any
            stars = 3 if perfect else (2 if accuracy >= 80 else 1)
            await self.repo.upsert_lesson_progress(
                user_id, sess.chapter_id, sess.part_index, status="done",
                total=total, accuracy=accuracy, perfect=perfect, stars=stars,
            )
            await self.repo.complete_study_session(sess)

            active = await self.repo.active_exercises(sess.chapter_id)
            size = self._part_size()
            parts_total = (len(active) + size - 1) // size
            progress = await self.repo.lesson_progress_for_chapter(user_id, sess.chapter_id)
            done_count = len({p.part_index for p in progress
                              if p.status == "done" and p.part_index < parts_total})
            result.part_done = True
            result.perfect = perfect
            result.stars = stars
            result.chapter_done = parts_total > 0 and done_count >= parts_total
            result.unlocked_next = True
        return result

    # ── audio (correct-order sentence; answer key stays server-side) ───────
    async def sentence_for_audio(self, exercise_id: uuid.UUID) -> str:
        """The JA sentence to speak for an exercise, rebuilt in *reading* order on the server.

        `listen_choose` plays the full sentence as its only prompt, but the client only holds the
        shuffled bank (the answer key never ships). Resolving it here keeps the order private while
        still voicing the real sentence — never the scrambled tiles (the FE used to join)."""
        ex = await self.repo.get_exercise(exercise_id)
        if ex is None:
            raise AppError("not_found", 404, "Exercise not found")
        text = canonical_sentence(ex.content or {}, ex.grading or {})
        if not text:
            raise AppError("not_found", 404, "No audio for this exercise")
        return text

    # ── feedback (queued pending; NEVER mutates content) ───────────────────
    async def feedback(
        self, user_id: uuid.UUID, exercise_id: uuid.UUID, body: FeedbackIn
    ) -> FeedbackOut:
        ex = await self.repo.get_exercise(exercise_id)
        if ex is None:
            raise AppError("not_found", 404, "Exercise not found")
        row = await self.repo.upsert_feedback(
            user_id, exercise_id, vote=body.vote, reason=body.reason,
            comment=body.comment, lang=body.lang,
        )
        return FeedbackOut(status=row.status)
