# 05 — LinkedIn post (build showcase)

> Draft for sharing what NihonJung is and what I've built so far. Keep the body under 3,000
> characters (LinkedIn limit). Tone: builder sharing a real project — not a sales pitch.
> **Rule:** only claim what's shipped; bucket the rest under 🔮 Coming soon (**AI Tutor only**).
> Do **not** mention RAG tutor, furigana reader, or speaking→SRS cards — cut per
> [`02-features.md`](02-features.md) §Product scope decisions.

---

## Post (copy below)

🇯🇵 I've been building **NihonJung** — a personal Japanese learning companion I built to review my own learning modules.

📚 Let's be real, the world doesn't need another generic flashcard app. Instead of teaching random internet Japanese, this works differently: you upload your textbook chapters, it ingests them into a vector store, and the entire system adapts specifically to *your* study material.

✨ **What's live today:**

🎯 **One button → Full exercise bank**
Upload a chapter, hit Generate, and a **LangGraph** pipeline pulls from Qdrant to spin up MCQs, match-pairs, sentence-building, translation, listening 🎧, speaking 🎤, fill-in-the-blanks, and grammar-transform questions. It bundles bilingual explanations, answer keys, and direct source page provenance.
*The best part?* Users answer with **zero LLM calls** ⚡. Tokens are spent once during generation, not on every tap.

📖 **Guided lessons from that bank**
A Duolingo-style chapter path and lesson player where all eight exercise types render, grade instantly from the DB, and surface explanations. Includes an admin studio to generate, review flagged items, and publish.

🎙️ **Streaming speech → AI**
• **Live Interpreter:** ElevenLabs real-time STT → Gemini translation (via LangGraph) → TTS for seamless, two-way ID/EN ⇄ JP conversation.
• **Kanji Recall:** Say the reading aloud; streaming STT checks your pronunciation and automatically reschedules the ones you miss.

🛠️ **The Backbone:**
Material ingestion (PDF → **LlamaParse** → chunk → embed into Qdrant), Google Auth, per-user audio/token quotas, a bilingual UI 🇮🇩 🇬🇧, and a clean learner dashboard.

⚙️ **Tech Stack:** FastAPI + Postgres + Qdrant Cloud on GCP Cloud Run. Mobile-first React PWA — built specs-first from day one.

🔮 **Coming soon:** An **AI Tutor** for grounded voice conversations to practice spoken Japanese using *only* the vocabulary from your current lesson.

Right now, it's a practical way to review my modules chapter by chapter — built for myself and a small circle of testers.

🌐 **Try it:** https://nihonjung.web.app

If you give it a spin, I'd love to hear from you — **share your experience or send feedback** in the comments or DM. Every note helps me improve the learning flow.

If you're into **RAG**, real-time voice tech, or **Agentic AI** workflows, let's connect too! 🤝

#BuildInPublic #AI #Japanese #LangGraph #RAG #AgenticAI #PWA #IndieHackers

---

## Character count

Run before posting:

```bash
python3 - <<'PY'
text = open("docs/05-linkedin-post.md").read().split("## Post (copy below)")[1].split("---")[0].strip()
print(len(text), "chars", "(limit 3000)")
PY
```

---

## Optional shorter variant (~1,050 chars)

🇯🇵 Building **NihonJung** — a personal Japanese PWA to review my own learning modules, grounded in *my* textbook chapters.

🎯 **Shipped:** one click → full exercise bank (8 types, source provenance, zero LLM on the learner path) + Duolingo-style lesson player + admin studio

📄 Ingestion: PDF → **LlamaParse** → chunk → embed → Qdrant → LangGraph generate

🎙️ **Voice live:** ElevenLabs STT → LangGraph translate → TTS interpreter + kanji pronunciation drills 🔤

⚙️ FastAPI · Postgres · Qdrant · GCP Cloud Run · React PWA

🔮 **Next:** AI Tutor — grounded voice practice with your lesson vocab only

🌐 https://nihonjung.web.app — try it and **share your experience or feedback** 🤝

#BuildInPublic #AI #Japanese #LangGraph #AgenticAI

---

## LinkedIn Project (profile → Add project)

**Copy these fields into LinkedIn:**

| Field | Value |
|-------|--------|
| **Project name** | NihonJung |
| **Project URL** | https://nihonjung.web.app |
| **Skills** (pick what fits) | Python, FastAPI, React, LangGraph, RAG, PostgreSQL, Google Cloud Platform |

### One-liner (~120 chars)

Personal Japanese learning PWA — upload your textbook, generate exercises from your material, practice with lessons + voice AI.

### Short description (recommended — paste into Description)

NihonJung is a mobile-first Japanese learning PWA I built to review my own textbook modules — not generic flashcard content.

Upload chapters → LlamaParse ingests PDFs into Qdrant → one LangGraph run generates a full exercise bank (MCQ, match-pairs, listening, speaking, grammar transforms, and more) with source-page provenance. Learners grade answers from the DB with zero LLM calls on the hot path.

Also shipped: Duolingo-style lesson player, kanji recall with streaming STT, a live ID/EN ⇄ Japanese interpreter (ElevenLabs STT → Gemini via LangGraph → TTS), and an admin studio to generate, review, and publish content.

Stack: FastAPI, Postgres, Qdrant Cloud, GCP Cloud Run, React PWA. Specs-driven from day one. AI Tutor (grounded voice practice) coming next.

Try it: https://nihonjung.web.app — feedback welcome.

### Ultra-short (if space is tight)

Japanese learning PWA grounded in your own textbook chapters. Ingest with LlamaParse, generate a full exercise bank via LangGraph + Qdrant, learn through a guided lesson player, kanji drills, and a live speech interpreter. FastAPI · Postgres · GCP · React. https://nihonjung.web.app
