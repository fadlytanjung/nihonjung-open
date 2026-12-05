"""Choukai audio — spec 005, AC-005-6. One clip per spoken line, the speaker's voice, a stable
storage key so each clip is synthesised once. TTS faked, no network."""
import json
from pathlib import Path

import pytest

import app
from app.core.errors import AppError
from app.schemas.exam import CuratedSet
from app.services.exam_audio import ExamAudio, ExamVoices, clip_key
from app.services.exam_bank import audio_lines, build_bank

SEED = Path(app.__file__).parent / "data" / "exam" / "n5_set_a.json"
VOICES = ExamVoices(narrator="ja-JP-Chirp3-HD-Aoede", female="ja-JP-Chirp3-HD-Kore", male="ja-JP-Chirp3-HD-Charon")


class FakeTts:
    def __init__(self):
        self.calls: list[dict] = []

    async def synthesize(self, text, *, language="ja", gcs_key=None, use_cache=True, voice=None):
        self.calls.append({"text": text, "voice": voice, "key": gcs_key})
        return b"MP3", len(self.calls) > 1, gcs_key


@pytest.fixture(scope="module")
def bank():
    return build_bank(CuratedSet.model_validate(json.loads(SEED.read_text(encoding="utf-8"))), [], [])


async def test_ac005_6_each_line_is_spoken_in_its_speakers_voice_under_a_stable_key(bank):
    item = bank.pools["choukai_1"][0]
    tts = FakeTts()
    audio = ExamAudio(tts, VOICES, set_version=bank.set_version)
    for n, line in enumerate(audio_lines(item)):
        data, _hit = await audio.clip(item, n)
        assert data == b"MP3"
        call = tts.calls[-1]
        assert call["text"] == line.text
        assert call["voice"] == {"N": VOICES.narrator, "F": VOICES.female, "M": VOICES.male}[line.speaker]
        assert call["key"] == clip_key(bank.set_version, item.id, n, call["voice"], line.text)
        assert call["key"].startswith(f"exam/{bank.set_version}/{item.id}/")


def test_ac005_6_the_key_changes_when_the_words_or_the_voice_change():
    a = clip_key("n5-a-1", "a-choukai_1-01", 0, VOICES.female, "はい。")
    assert a == clip_key("n5-a-1", "a-choukai_1-01", 0, VOICES.female, "はい。")
    assert a != clip_key("n5-a-1", "a-choukai_1-01", 0, VOICES.male, "はい。")
    assert a != clip_key("n5-a-1", "a-choukai_1-01", 0, VOICES.female, "いいえ。")


async def test_ac005_6_a_line_that_does_not_exist_is_404_and_reading_items_have_no_audio(bank):
    audio = ExamAudio(FakeTts(), VOICES, set_version=bank.set_version)
    item = bank.pools["choukai_4"][0]
    with pytest.raises(AppError) as e:
        await audio.clip(item, len(audio_lines(item)))
    assert e.value.status == 404
    with pytest.raises(AppError):
        await audio.clip(bank.pools["moji_1"][0], 0)
