"""Exercise-bank DTOs (doc 38). `content` (rendered) is kept separate from `grading` (private,
server-only) so a learner DTO can omit answers. For the generation slice we model the LLM's output
(`GeneratedExercise`) and an admin/review view (`ExerciseAdminOut`); the learner-facing `ExerciseOut`
arrives with the delivery slice (doc 42)."""
import uuid
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ExerciseSkill, ExerciseType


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
    """Rich explain payload stored in `content.explain_meta` (server-only until answer)."""

    focus_index: int | None = None
    token_notes: list[ExplainTokenNote] = Field(default_factory=list)
    related_vocab: list[ExplainVocabRef] = Field(default_factory=list)


class GeneratedExercise(BaseModel):
    """One item as authored by the generation LLM (doc 39 §4), before validation/persist.

    `content` is an intentionally flexible per-type dict (validated by `exercise_validate`). All
    learner-facing Japanese in it MUST be real chapter vocabulary — never grammar placeholders like
    "KB1"/"KB2"/"KK"/"KS" (enforced at the validation gate). Beyond the per-type keys (doc 38 §4.2)
    the following OPTIONAL learning-aid keys are recognized and may appear in `content`:

    - ``romaji`` (str): spaced Hepburn for a sentence/phrase (fill_blank/mcq/speak_repeat/transform).
    - ``token_romaji`` (list[str]): per-token Hepburn aligned 1:1 with ``tokens``
      (build_sentence / listen_choose) — Duolingo shows tiny romaji above each tile.
    - ``image_asset_id`` (str | None): nullable image reference for translate_word / listen_choose,
      so a picture can be attached later. Defaults to null; never required at generation time.
    """

    type: ExerciseType
    skill: ExerciseSkill = ExerciseSkill.vocab
    difficulty: int = Field(default=2, ge=1, le=5)
    content: dict[str, Any]                 # type-specific (validated by exercise_validate)
    grading: dict[str, Any]                 # private answer key (never shipped to learners)
    explanation_id: str | None = None       # ID gloss (mandatory lang)
    explanation_en: str | None = None       # EN mirror (optional)
    explanation_romaji: str | None = None   # regenerated server-side; required if JA in explanation
    evidence_chunk_ids: list[str] = Field(default_factory=list)


class GeneratedChapter(BaseModel):
    """Structured output of one generation call: the batch of items for a chapter."""

    exercises: list[GeneratedExercise] = Field(default_factory=list)


class GeneratedExerciseAuthor(BaseModel):
    """Question body only — explanations are added by the explain agent."""

    type: ExerciseType
    skill: ExerciseSkill = ExerciseSkill.vocab
    difficulty: int = Field(default=2, ge=1, le=5)
    content: dict[str, Any]
    grading: dict[str, Any]
    evidence_chunk_ids: list[str] = Field(default_factory=list)


class GeneratedChapterAuthor(BaseModel):
    exercises: list[GeneratedExerciseAuthor] = Field(default_factory=list)


class GeneratedExerciseExplain(BaseModel):
    """Explanation patch for one authored item (by batch index)."""

    index: int = Field(ge=0)
    explanation_id: str
    explanation_en: str | None = None
    explanation_romaji: str
    explain_meta: ExplainMeta | None = None


class GeneratedChapterExplain(BaseModel):
    exercises: list[GeneratedExerciseExplain] = Field(default_factory=list)


class GeneratedExerciseExplainEN(GeneratedExerciseExplain):
    """Bilingual variant: `explanation_en` is REQUIRED. With it optional, structured-output models
    silently omit it even when the prompt says it's mandatory — and the validator then drops every
    item ('missing explanation_en'), so a bilingual run produced zero exercises (doc 38 §5.1)."""

    explanation_en: str


class GeneratedChapterExplainEN(BaseModel):
    exercises: list[GeneratedExerciseExplainEN] = Field(default_factory=list)


def chapter_explain_schema(require_en: bool) -> type[BaseModel]:
    """Pick the explain-agent output schema: when EN is a served language, `explanation_en` is
    required so it can't be skipped; otherwise it stays optional (no wasted EN on id-only runs)."""
    return GeneratedChapterExplainEN if require_en else GeneratedChapterExplain


class ExerciseAdminOut(BaseModel):
    """Full item for the admin review/studio (includes grading + evidence — admin only)."""

    id: uuid.UUID
    chapter_id: uuid.UUID
    type: str
    skill: str
    difficulty: int
    position: int
    content: dict[str, Any]
    grading: dict[str, Any]
    explanation_id: str | None = None
    explanation_en: str | None = None
    explanation_romaji: str | None = None
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    source_id: uuid.UUID | None = None
    page: int | None = None
    status: str
    edited: bool
    version: int


class ExercisePage(BaseModel):
    items: list[ExerciseAdminOut]
    total: int
