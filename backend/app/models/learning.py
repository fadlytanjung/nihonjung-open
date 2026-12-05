"""Learning-content ORM — the shared exercise bank (doc 38).

Chapter (path unit) → Exercise (typed, shared, bilingual). GenerationRun audits each
per-chapter "Generate". `type`/`skill`/`status` are plain text (app-validated via the StrEnums in
`enums.py`), matching the existing role/ui_lang pattern — no PG enum.
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PKMixin, TimestampMixin

UID = UUID(as_uuid=True)


class Chapter(Base, PKMixin, TimestampMixin):
    """A Bab on the learning path. `level` is internal grounding metadata (never shown in UI)."""

    __tablename__ = "chapters"

    level: Mapped[str] = mapped_column(Text, nullable=False, server_default="N5")
    chapter_no: Mapped[int] = mapped_column(Integer, nullable=False)
    title_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    title_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")


class GenerationRun(Base, PKMixin):
    """Audit + params + totals for one per-chapter generation (doc 39)."""

    __tablename__ = "generation_runs"

    chapter_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False
    )
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="running")
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    totals: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Exercise(Base, PKMixin, TimestampMixin):
    """A shared bank item. `content` is rendered (client never sees `grading`/evidence)."""

    __tablename__ = "exercises"

    chapter_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    skill: Mapped[str] = mapped_column(Text, nullable=False, server_default="vocab")
    difficulty: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="2")
    position: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    grading: Mapped[dict] = mapped_column(JSONB, nullable=False)
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    explanation_romaji: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UID, ForeignKey("sources.id", ondelete="SET NULL"), nullable=True
    )
    evidence_chunk_ids: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list
    )
    page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UID, ForeignKey("generation_runs.id", ondelete="SET NULL"), nullable=True
    )
    model: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class ExerciseRevision(Base, PKMixin):
    """A versioned change to an exercise: an LLM `ai_improve` proposal (approve/reject) or a
    history snapshot of a prior state (doc 41 §3/§4)."""

    __tablename__ = "exercise_revisions"

    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="proposed")
    change_kind: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    instruction: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_by: Mapped[uuid.UUID | None] = mapped_column(
        UID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AudioAsset(Base, PKMixin):
    """Shared TTS clip library (doc 38 §4.3), deduped by content hash. Synthesis is deferred (v1):
    rows are created when a clip is generated; the delivery layer streams them via `gcs_path`."""

    __tablename__ = "audio_assets"

    text: Mapped[str] = mapped_column(Text, nullable=False)               # exact spoken JA
    text_hash: Mapped[str] = mapped_column(Text, nullable=False)         # sha256(voice|model|speed|norm)
    lang: Mapped[str] = mapped_column(Text, nullable=False, server_default="ja")
    voice_id: Mapped[str] = mapped_column(Text, nullable=False)
    model_id: Mapped[str] = mapped_column(Text, nullable=False)
    speed: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False, server_default="1.0")
    gcs_path: Mapped[str] = mapped_column(Text, nullable=False)          # tts/{voice}/{hash}.mp3
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    words: Mapped[dict | None] = mapped_column(JSONB, nullable=True)     # optional word timings
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("text_hash", name="uq_audio_assets_text_hash"),)


class ExerciseAttempt(Base, PKMixin):
    """One row per answer (doc 38 §4.5) — the granular runtime feeding XP, progress and future
    personalization. Shared bank, per-user state."""

    __tablename__ = "exercise_attempts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    lang: Mapped[str] = mapped_column(Text, nullable=False, server_default="id")
    answer: Mapped[dict | None] = mapped_column(JSONB, nullable=True)    # what the learner submitted
    correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ExerciseFeedback(Base, PKMixin):
    """A 👍/👎 learner report (doc 38 §4.6). A 'down' is a SIGNAL, not an edit — it lands `pending`
    and is validated by an admin before it flags the item (doc 41). One row per (user, exercise)."""

    __tablename__ = "exercise_feedback"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    vote: Mapped[str | None] = mapped_column(Text, nullable=True)        # 'up' | 'down'
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)      # wrong_answer|bad_audio|...
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    lang: Mapped[str] = mapped_column(Text, nullable=False, server_default="id")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    validated_by: Mapped[uuid.UUID | None] = mapped_column(
        UID, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "exercise_id", name="uq_exercise_feedback_user_exercise"),
    )


class LessonProgress(Base, PKMixin, TimestampMixin):
    """Durable per-user progress for one lesson PART (doc 42). The authoritative unlock gate +
    achievement record: a chapter's active exercises are sliced into ordered parts; a part flips
    `done` when its frozen set is completed, which unlocks the next part / (when all parts done) the
    next chapter. Gating is part/chapter completion — never XP. One row per (user, chapter, part)."""

    __tablename__ = "lesson_progress"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        UID, ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False
    )
    part_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")  # active|done
    total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")     # ex in part
    best_accuracy: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)   # 0..100
    perfect: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    stars: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")  # 0..3
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "user_id", "chapter_id", "part_index", name="uq_lesson_progress_user_chapter_part"
        ),
    )
