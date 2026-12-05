"""Choukai audio (spec 005, AC-005-6): one clip per spoken line, in the speaker's voice.

Clips are stored under a key built from the set, the item, the line, the voice and the words, so
each clip is synthesised and billed once and changes when its words or voice change.
`scripts/exam_synth_audio.py` warms every clip before practice days.
"""
import hashlib
from dataclasses import dataclass
from typing import Protocol

from app.core.errors import AppError
from app.schemas.exam import ExamItem
from app.services.exam_bank import audio_lines


class Tts(Protocol):
    async def synthesize(
        self, text: str, *, language: str = ..., gcs_key: str | None = ..., use_cache: bool = ...,
        voice: str | None = ...,
    ) -> tuple[bytes, bool, str | None]: ...


@dataclass(frozen=True)
class ExamVoices:
    narrator: str
    female: str
    male: str

    def for_speaker(self, speaker: str) -> str:
        return {"N": self.narrator, "F": self.female, "M": self.male}[speaker]


def clip_key(set_version: str, item_id: str, line_no: int, voice: str, text: str) -> str:
    digest = hashlib.sha256(f"{voice}|{text}".encode()).hexdigest()[:12]
    return f"exam/{set_version}/{item_id}/{line_no:02d}-{digest}.mp3"


class ExamAudio:
    def __init__(self, tts: Tts, voices: ExamVoices, *, set_version: str):
        self.tts = tts
        self.voices = voices
        self.set_version = set_version

    async def clip(self, item: ExamItem, line_no: int) -> tuple[bytes, bool]:
        """(mp3, cache_hit) for one spoken line; 404 when the item has no such line."""
        lines = audio_lines(item)
        if not 0 <= line_no < len(lines):
            raise AppError("not_found", 404, "No such audio line")
        line = lines[line_no]
        voice = self.voices.for_speaker(line.speaker)
        data, hit, _ = await self.tts.synthesize(
            line.text, voice=voice, gcs_key=clip_key(self.set_version, item.id, line_no, voice, line.text)
        )
        return data, hit

    def chars(self, item: ExamItem, line_no: int) -> int:
        lines = audio_lines(item)
        return len(lines[line_no].text) if 0 <= line_no < len(lines) else 0
