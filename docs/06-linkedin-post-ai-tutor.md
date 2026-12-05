# 06 — LinkedIn post (AI Tutor follow-up)

> Follow-up to `05-linkedin-post.md`. Focus: what the AI Tutor does, the real engineering
> challenges, and an honest invite to try it with low expectations set (2-day build, free-tier infra).
> Tone: builder sharing a real project — not a launch announcement.
> **Rule:** only claim what's shipped; no JLPT levels; no unbuilt features (RAG tutor, furigana reader).
> Keep body under 3,000 characters (LinkedIn limit).

---

## Post (copy below)

🤖 **I shipped the AI Tutor for NihonJung in ~48 hours. Here's what actually happened.**

*(Previously: exercise engine, lesson player, kanji drills, live interpreter. This is the piece I originally filed under "🔮 Coming soon.")*

🎙️ **What it does**

3-minute live voice sessions. You tap to speak Japanese, the tutor listens via streaming STT, an agent decides how to respond, synthesizes speech clause-by-clause, and sends it back — all over a single WebSocket.

Three modes the agent navigates:
• You answered in Japanese → gentle correction in your language + "try saying it again" (not a correction AND a new question — that confused everyone)
• You asked "how do I say X" in English/Indonesian → it teaches the phrase, in your language, not Japanese
• Garbled / mis-heard → clarify, don't overwrite what it already knows about you

Stack: ElevenLabs `scribe_v2_realtime` STT (auto-detects EN/ID code-switching) → **LangGraph** agent → **Gemini Flash-lite** → ElevenLabs TTS → back to you.

🔧 **The real engineering (the bugs were more interesting than the features)**

**"Stuck thinking"** — the tutor would just freeze mid-session and never respond. Turned out to be five completely separate bugs compounding each other. The fun part: each one only appeared after fixing the previous. Voice AI on mobile is unforgiving — the mic, the browser audio engine, the WebSocket, and the server all have to cooperate perfectly, and they don't, by default.

**Audio sounded like clips from different anime scenes** — synthesizing sub-clauses independently gave each its own emotional "take." Fixed: flush on sentence enders only, pass `previous_text` for prosody continuity, stability → 0.6.

**Countdown fired mid-reply → UI froze** — the service cancelled the turn and immediately sent the recap, two writers racing one WebSocket. Fixed: await the reply to finish before teardown.

⚠️ **Honest caveat before you try it**

This is 48h of real-device testing, not a polished product. Infrastructure is free-tier: GCP Cloud Run (expect 10–15s cold starts), shared Qdrant, hobby Postgres. Voice latency is real — it's STT → LLM → TTS in a chain. You will probably hit rough edges.

But the conversation loop actually works. I've been doing 3-min sessions in English and Indonesian and genuinely picking things up.

🌐 https://nihonjung.web.app → AI Tutor tab (Google sign-in required)

If something breaks or feels off, tell me — that's more useful than a thumbs up.

#BuildInPublic #AI #Japanese #LangGraph #ElevenLabs #AgenticAI #PWA #IndieHackers

---

## Character count

Run before posting:

```bash
python3 - <<'PY'
text = open("docs/06-linkedin-post-ai-tutor.md").read().split("## Post (copy below)")[1].split("---")[0].strip()
print(len(text), "chars", "(limit 3000)")
PY
```
