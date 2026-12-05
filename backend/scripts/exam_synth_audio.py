"""Warm the choukai audio cache (spec 005): synthesise every line of every curated listening
item once, so learners never wait for a clip. Clips already in GCS are fetched, not re-billed.

    cd backend && uv run python -m scripts.exam_synth_audio            # all choukai lines
    cd backend && uv run python -m scripts.exam_synth_audio --dry-run  # count lines and characters

Uses the TTS and bucket from the environment. `backend/.env` is local. For production pass both
`ENV_FILE=.env.production` and `GCS_BUCKET=nihonjung-materials`: Cloud Run sets the bucket as an env
var, not in that file, and without a bucket every clip is billed but nothing is stored.
"""
import argparse
import asyncio

from app.core.config import get_settings
from app.providers.google_tts import get_google_tts
from app.services.exam_audio import ExamAudio, ExamVoices
from app.services.exam_bank import audio_lines, build_bank
from app.services.exam_bank_service import load_curated


async def main(dry_run: bool) -> None:
    bank = build_bank(load_curated(), [], [])
    items = [i for i in bank.by_id.values() if i.script]
    lines = sum(len(audio_lines(i)) for i in items)
    chars = sum(len(line.text) for i in items for line in audio_lines(i))
    print(f"{len(items)} listening items, {lines} lines, {chars} characters (set {bank.set_version})")
    if dry_run:
        return
    tts = get_google_tts()
    if tts is None:
        raise SystemExit("TTS is not configured (GOOGLE_SPEECH_ENABLED=false)")
    s = get_settings()
    audio = ExamAudio(tts, ExamVoices(s.exam_voice_narrator, s.exam_voice_female, s.exam_voice_male),
                      set_version=bank.set_version)
    hits = 0
    for item in items:
        for n in range(len(audio_lines(item))):
            _, hit = await audio.clip(item, n)
            hits += hit
    print(f"done: {lines - hits} synthesised, {hits} already cached")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
