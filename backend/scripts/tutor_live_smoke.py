"""End-to-end smoke test of the live tutor engine against a running server (spec 004c).

Plays a learner with synthesised speech (Google TTS → PCM, the repo's usual trick) over the real
WebSocket protocol: greeting, one exchange, then talking over the tutor. Prints what happened and
exits non-zero if a step fails. Needs a server with TUTOR_LIVE_ENABLED=true and a user whose
`quotas.tutor_engine` is `live`.

    uv run python -m scripts.tutor_live_smoke --ws ws://localhost:8081/api/v1/tutor/session
"""
import argparse
import asyncio
import json
import sys
import time

import websockets

from app.core.config import get_settings
from app.providers.google_tts import synthesize_pcm16
from scripts.mint_dev_token import mint_dev_token

FRAME = 640 * 2  # 40 ms of 16 kHz PCM16
SILENCE = b"\x00" * FRAME


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.events: list[tuple[float, dict]] = []
        self.audio_bytes = 0
        self.t0 = time.monotonic()
        self.speaking = False

    def now(self) -> float:
        return time.monotonic() - self.t0

    async def reader(self):
        async for msg in self.ws:
            if isinstance(msg, bytes):
                self.audio_bytes += len(msg)
                self.events.append((self.now(), {"type": "audio", "n": len(msg)}))
            else:
                m = json.loads(msg)
                self.events.append((self.now(), m))
                if m["type"] == "audio_start":
                    self.speaking = True
                if m["type"] in ("audio_end", "interrupted"):
                    self.speaking = False

    def last(self, kind, since=0.0):
        return next(((t, m) for t, m in reversed(self.events) if m["type"] == kind and t >= since), None)

    async def wait(self, kind, since, timeout=20.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            hit = next(((t, m) for t, m in self.events if m["type"] == kind and t >= since), None)
            if hit:
                return hit
            await asyncio.sleep(0.02)
        raise TimeoutError(f"no `{kind}` within {timeout}s")

    async def say(self, pcm: bytes, tail_s: float = 0.0):
        for i in range(0, len(pcm), FRAME):
            await self.ws.send(pcm[i : i + FRAME])
            await asyncio.sleep(0.04)
        end = self.now()
        for _ in range(int(tail_s / 0.04)):  # an open mic keeps sending room silence
            await self.ws.send(SILENCE)
            await asyncio.sleep(0.04)
        return end

    async def played(self, turn_id, played_ms, ended):
        await self.ws.send(json.dumps({"type": "playback", "turn_id": turn_id, "played_ms": played_ms, "ended": ended}))


async def main(url: str) -> int:
    token = await mint_dev_token()
    voice = get_settings().google_tts_voice_ja
    hello = await synthesize_pcm16("こんにちは。わたしは ブディです。", voice, 16000)
    story = await synthesize_pcm16("にほんの たべものに ついて、ながく はなして ください。", voice, 16000)
    cut_in = await synthesize_pcm16("すみません、ちょっと まって ください。", voice, 16000)
    um = await synthesize_pcm16("はい、えーと", voice, 16000)
    rest = await synthesize_pcm16("わたしは エンジニアです。", voice, 16000)
    ok = True

    def check(label, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print(f"  {'PASS' if cond else 'FAIL'}  {label}{(' — ' + detail) if detail else ''}")

    async with websockets.connect(url, max_size=None) as ws:
        c = Client(ws)
        reader = asyncio.create_task(c.reader())
        await ws.send(json.dumps({"type": "start", "access_token": token, "ui_lang": "en", "scenario_id": None}))

        print("1. open + greeting")
        _, started = await c.wait("session_started", 0)
        check("engine is live", started.get("engine") == "live", f"engine={started.get('engine')} secs={started.get('session_secs')}")
        t, a = await c.wait("audio_start", 0)
        _, done = await c.wait("audio_end", t)
        cap = c.last("tutor_caption")[1]
        check("tutor greeted first, with audio", c.audio_bytes > 0, f"{cap.get('text')!r}, {c.audio_bytes / 2 / 24000:.1f}s audio, first audio at {t:.2f}s")
        await c.played(a["turn_id"], c.audio_bytes / 2 / 24, True)

        print("2. one exchange")
        mark = c.now()
        end = await c.say(hello, tail_s=3.0)
        _, lf = await c.wait("learner_final", mark)
        t2, a2 = await c.wait("audio_start", mark)
        await c.wait("audio_end", t2)
        cap = c.last("tutor_caption", t2)[1]
        check("learner was heard", "ブディ" in lf["text"] or "こんにちは" in lf["text"], repr(lf["text"]))
        check("tutor replied", bool(cap.get("text")), repr(cap.get("text")))
        check("reply within 3 s of speech end", t2 - end < 3.0, f"{t2 - end:.2f}s")
        try:
            _, meta = await c.wait("tutor_meta", t2, timeout=10)
            check("helpers arrived", bool(meta.get("reply_romaji") or meta.get("reply_en")), str(meta))
        except TimeoutError:
            check("helpers arrived", False, "no tutor_meta")
        await c.played(a2["turn_id"], 0, True)

        print("3. a thinking pause does not end the turn")
        mark = c.now()
        await c.say(um, tail_s=2.2)              # 「はい、えーと」 … 2.2 s of thinking …
        spoke_in_pause = c.last("audio_start", mark) is not None
        end = await c.say(rest, tail_s=3.5)      # 「わたしは エンジニアです。」
        check("tutor waited through the pause", not spoke_in_pause)
        try:
            t4, a4 = await c.wait("audio_start", mark, timeout=10)
            _, lf = await c.wait("learner_final", mark, timeout=10)
            check("both parts heard as one turn", "エンジニア" in lf["text"], repr(lf["text"]))
            check("reply after the turn ended", t4 > end, f"{t4 - end:.2f}s after the last word")
            await c.wait("audio_end", t4)
            await c.played(a4["turn_id"], 0, True)
        except TimeoutError as e:
            check("tutor replied after the pause", False, str(e))

        print("4. talk over the tutor")
        mark = c.now()
        await c.say(story, tail_s=0.0)
        send_silence = asyncio.create_task(c.say(b"", tail_s=6.0))
        t3, a3 = await c.wait("audio_start", mark)
        await asyncio.sleep(1.2)  # let the tutor speak a little
        send_silence.cancel()
        start = c.now()
        asyncio.create_task(c.say(cut_in, tail_s=3.0))
        try:
            ti, _ = await c.wait("interrupted", start, timeout=8)
            check("tutor stopped when spoken over", True, f"{ti - start:.2f}s after the learner started")
            await c.played(a3["turn_id"], (ti - t3) * 1000, False)
        except TimeoutError:
            check("tutor stopped when spoken over", False, "no `interrupted`")
        await asyncio.sleep(4)

        print("5. end")
        mark = c.now()
        await ws.send(json.dumps({"type": "end"}))
        try:
            await c.wait("recap", mark, timeout=20)
            _, se = await c.wait("session_end", mark, timeout=10)
            check("recap then session_end", se.get("reason") == "user", str(se))
        except TimeoutError as e:
            check("recap then session_end", False, str(e))
        reader.cancel()

    print("\nframes:", ", ".join(sorted({m["type"] for _, m in c.events})))
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--ws", default="ws://localhost:8081/api/v1/tutor/session")
    sys.exit(asyncio.run(main(ap.parse_args().ws)))
