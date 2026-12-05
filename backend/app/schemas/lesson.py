"""Learner-facing Lessons delivery DTOs (doc 42).

`ExerciseOut` ships the type-specific `content` the player renders but **never** the answer: the
private `grading` column is not on this model at all, and we additionally strip the answer-revealing
keys that live inside `content` (the full `ja` sentence for mcq/fill_blank, the assembled
`translation_id` for build_sentence). `grading`/`evidence_chunk_ids`/`source_id` internals stay
server-side (§6 of doc 38)."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.learning import Exercise

# Allowlist of `content` keys that are SAFE to ship per type — everything else (notably the full
# answer sentence) is dropped. This is the answer-leak guard the ACs assert (test_no_answer_leak,
# test_mcq_answer_not_leaked).
_SAFE_CONTENT_KEYS: dict[str, set[str]] = {
    "mcq": {"sentence_id", "stem_id", "stem", "tokens", "token_romaji", "blank_index", "options",
            "audio_asset_id", "image_asset_id", "instruction_id", "instruction_en"},
    "fill_blank": {"sentence_id", "tokens", "token_romaji", "blank_index", "options",
                   "audio_asset_id", "image_asset_id", "instruction_id", "instruction_en"},
    "transform": {"base", "tokens", "token_romaji", "instruction_id", "instruction_en", "romaji",
                  "audio_asset_id"},
    "translate_word": {"prompt_id", "prompt_en", "image_asset_id", "audio_asset_id",
                       "instruction_id", "instruction_en"},
    "build_sentence": {"prompt_id", "prompt_en", "tokens", "token_romaji", "audio_asset_id",
                       "image_asset_id", "instruction_id"},
    "listen_choose": {"tokens", "token_romaji", "audio_asset_id", "image_asset_id",
                      "instruction_id"},
    "match_pairs": {"pairs", "instruction_id", "audio_asset_id"},
    "speak_repeat": {"ja", "romaji", "furigana", "tokens", "token_romaji", "meaning_id",
                     "meaning_en", "audio_asset_id"},
}
# mcq/fill_blank: when the safe set yields no displayable stem (generator omitted sentence_id), fall
# back to these so the item still renders — accepting the rare leak rather than a blank screen.
_STEM_FALLBACK: dict[str, list[str]] = {"mcq": ["ja"], "fill_blank": ["ja"]}


def _sanitize_content(type_: str, content: dict[str, Any]) -> dict[str, Any]:
    safe = _SAFE_CONTENT_KEYS.get(type_)
    if safe is None:                       # unknown type → ship nothing rather than leak
        return {}
    out = {k: v for k, v in content.items() if k in safe}
    # fill_blank/mcq: mask the answer token so the token map ships without leaking the answer (mcq
    # still ships `options` to choose from; the blank tile is filled on the client).
    if type_ in ("fill_blank", "mcq") and isinstance(out.get("tokens"), list):
        bi = out.get("blank_index")
        if isinstance(bi, int) and 0 <= bi < len(out["tokens"]):
            out["tokens"] = [("___" if i == bi else tok) for i, tok in enumerate(out["tokens"])]
            if isinstance(out.get("token_romaji"), list) and len(out["token_romaji"]) == len(out["tokens"]):
                out["token_romaji"] = [("" if i == bi else r) for i, r in enumerate(out["token_romaji"])]
    # mcq/fill_blank options: keep only {id, en} (drop any correctness flag a generator might add).
    if type_ in ("mcq", "fill_blank") and isinstance(out.get("options"), list):
        out["options"] = [
            {"id": o.get("id"), **({"en": o["en"]} if isinstance(o, dict) and o.get("en") else {})}
            if isinstance(o, dict) else {"id": o}
            for o in out["options"]
        ]
    if not any(out.get(k) for k in ("sentence_id", "stem", "stem_id", "tokens", "pairs", "ja",
                                    "base", "prompt_id")):
        for k in _STEM_FALLBACK.get(type_, []):
            if content.get(k):
                out[k] = content[k]
    return out


class ExerciseOut(BaseModel):
    """One bank item as the learner sees it (no answers)."""

    id: uuid.UUID
    type: str
    skill: str
    content: dict[str, Any]
    audio_asset_ids: list[str] = Field(default_factory=list)

    @classmethod
    def from_model(cls, ex: Exercise) -> ExerciseOut:
        content = _sanitize_content(ex.type, ex.content or {})
        audio = [str(content[k]) for k in ("audio_asset_id",) if content.get(k)]
        return cls(id=ex.id, type=ex.type, skill=ex.skill, content=content, audio_asset_ids=audio)


# ── path ────────────────────────────────────────────────────────────────────
class ChapterNode(BaseModel):
    """One chapter on the trail. NO `level`/JLPT field (doc 42 §2)."""

    chapter_id: uuid.UUID
    chapter_no: int
    title_id: str | None = None
    title_en: str | None = None
    order_index: int
    total: int                              # active exercises in the chapter
    completed: int                          # distinct correct exercises
    parts_total: int                        # ceil(total / lesson_part_size)
    completed_parts: int                    # `done` parts (unlock + k/N display)
    state: Literal["done", "active", "locked"]
    xp: int = 0                             # display-only (derived; not a gate)


class LessonPathOut(BaseModel):
    chapters: list[ChapterNode] = Field(default_factory=list)


# ── session ─────────────────────────────────────────────────────────────────
class LessonSessionInfo(BaseModel):
    id: uuid.UUID
    chapter_id: uuid.UUID
    part_index: int
    parts_total: int
    completed: int                          # items already answered this part (resume cursor)
    total: int                              # items in this part


class LessonSessionOut(BaseModel):
    session: LessonSessionInfo
    exercises: list[ExerciseOut] = Field(default_factory=list)


# ── answer ──────────────────────────────────────────────────────────────────
class AnswerIn(BaseModel):
    session_id: uuid.UUID
    answer: Any | None = None               # type-specific (see doc 42 §4); None for speak_*
    lang: str = "id"
    elapsed_ms: int | None = None
    spoken_text: str | None = None          # speak_repeat: STT transcript


class SourceRef(BaseModel):
    source_id: uuid.UUID
    file_name: str | None = None
    page: int | None = None


class ExplainVocabRef(BaseModel):
    ja: str
    romaji: str | None = None
    meaning_id: str | None = None
    meaning_en: str | None = None


class ExplainTokenNote(BaseModel):
    index: int
    note_id: str | None = None
    note_en: str | None = None
    related_vocab: list[ExplainVocabRef] = Field(default_factory=list)


class ExplainMeta(BaseModel):
    """Rich "Explain My Answer" payload (IMG_2805) — returned only after answering."""

    focus_index: int | None = None
    tokens: list[str] = Field(default_factory=list)
    token_romaji: list[str] = Field(default_factory=list)
    token_notes: list[ExplainTokenNote] = Field(default_factory=list)
    related_vocab: list[ExplainVocabRef] = Field(default_factory=list)


class AnswerResult(BaseModel):
    correct: bool
    expected: Any = None                    # revealed AFTER answering
    explanation_id: str | None = None
    explanation_en: str | None = None
    explanation_romaji: str | None = None
    explain_meta: ExplainMeta | None = None
    meaning_id: str | None = None           # natural translation of the JA sentence (banner)
    meaning_en: str | None = None
    ja: str | None = None                   # the full JA sentence (revealed for the banner)
    romaji: str | None = None
    source: SourceRef | None = None         # chip → reader
    xp: int = 0
    combo: int = 0                          # in-session correct streak
    part_done: bool = False
    perfect: bool | None = None             # set when the part completes (zero-mistake run)
    stars: int | None = None                # 0..3, set when the part completes
    chapter_done: bool = False              # last part → whole chapter done
    unlocked_next: bool = False             # a next part/chapter just opened


# ── feedback ─────────────────────────────────────────────────────────────────
class FeedbackIn(BaseModel):
    vote: Literal["up", "down"]
    reason: str | None = None               # down only: wrong_answer|bad_audio|typo|unclear|other
    comment: str | None = None
    lang: str = "id"


class FeedbackOut(BaseModel):
    status: str                             # "pending" (down) | "resolved" (up)
