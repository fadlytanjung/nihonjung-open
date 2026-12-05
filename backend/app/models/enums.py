"""Domain enums.

These are Python `StrEnum`s used for type-safety in code. The current DB schema stores them as
plain `text`/`String` columns (no Postgres `CREATE TYPE` enums exist yet), so models bind them to
`String` columns — a `StrEnum` value serializes as its string, so storage is identical.
"""
from enum import StrEnum


class UserRole(StrEnum):
    admin = "admin"
    learner = "learner"   # renamed from 'tester' (doc 12 §4b.4)


class UiLang(StrEnum):
    id = "id"
    en = "en"


class CardType(StrEnum):
    kanji = "kanji"
    vocab = "vocab"
    grammar = "grammar"
    production = "production"


class ReviewMode(StrEnum):
    recognition = "recognition"
    production = "production"
    spoken = "spoken"


class ExerciseType(StrEnum):
    """Exercise-bank item types (doc 38 §3). Stored as plain text on `exercises.type`."""

    mcq = "mcq"
    match_pairs = "match_pairs"
    build_sentence = "build_sentence"
    translate_word = "translate_word"
    listen_choose = "listen_choose"
    speak_repeat = "speak_repeat"
    fill_blank = "fill_blank"
    transform = "transform"


class ExerciseSkill(StrEnum):
    vocab = "vocab"
    grammar = "grammar"
    kanji = "kanji"
    listening = "listening"
    speaking = "speaking"
    reading = "reading"


class ExerciseStatus(StrEnum):
    active = "active"
    flagged = "flagged"
    archived = "archived"
