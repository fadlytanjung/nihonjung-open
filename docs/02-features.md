# 02 — Feature Specification

**Delivery model:** **one focused MVP** (no Phase-1/Phase-2 split) — build the features that most boost skill, in priority order.
**Priority order (by impact):** **Lessons (F15) + Kanji → AI Tutor (F1) → Translator (F14)**, on a multi-user, Google-login, quota-guarded backbone.
**Languages:** Japanese content; UI + glosses in **Indonesian & English**.

---

## Product scope decisions (2026-06)

> **Lessons (F15) are the grammar + reading path.** With a pre-generated exercise bank
> (transform, fill-blank, MCQ, translate, listen, speak…) and per-item grounded explanations,
> we are **not building** separate learner surfaces for grammar Q&A or a dedicated reader.

| Feature | Decision | Reason |
|---------|----------|--------|
| **F15 Lessons** | ✅ **Ship** | Grammar practice, reading-style items, explanations, provenance — all in the bank + player |
| **F7** RAG tutor Q&A | ❌ **Won't ship** | Redundant with F15 explanations + lesson content; avoid a second LLM chat surface |
| **F8** Furigana reader | ❌ **Won't ship** | Passages live in ingested chapters; lesson player + merge-back cover review |
| **F2** Feedback → SRS cards | ❌ **Won't ship** | Retention loop is FSRS kanji + lesson progress, not auto-mint from speaking sessions |
| **F1** AI Tutor | 🔜 **Remaining** | Only major learner slice still open — grounded **spoken** practice (user-facing **AI Tutor**) |

RAG **infrastructure** (ingest → chunk → embed → merge-back → generation grounding) **stays** —
it powers F15 and F1, not a standalone `/grammar` tutor tab.

Historical specs removed from the repo: `16-feature-rag-tutor.md`, `17-feature-reader.md`.

---

## 0. Feature map (priority left→right)

```mermaid
mindmap
  root((NihonJung MVP))
    1 Lessons F15
      Exercise bank - 8 types
      Chapter path + player
      Admin generate review publish
    2 Kanji
      SRS - FSRS
      Mnemonics - generated
      Spoken reading drill
    3 AI Tutor F1
      Grounded voice conversation
      Live correction
      Scenarios - daily life
    4 Translator F14
      Two-way interpreter
    Backbone
      Google login - allowlist
      Per-user audio/token quota
      Ingestion + RAG infra
      i18n ID/EN
      Dashboard + admin
```

---

## P1 · AI TUTOR (remaining learner feature)

### F1 · AI Tutor — grounded voice conversation
Real-time spoken practice with a tutor that knows your lesson vocab. **User-facing label: AI Tutor**
(route `/speaking`).

- Tap-to-talk / open-mic over WebSocket; low-latency native-audio replies.
- **Scenarios**: self-introduction (jibun-shoukai), daily life in Japan (combini, station, restaurant, apartment), lesson-review chat using current Bab vocab.
- Tutor persona: speak Japanese, gently correct, push target grammar/vocab; can scaffold in ID/EN for beginners.
- Live transcript with furigana; transcript saved.
- **Quota-bound**: blocked/stopped when the user's daily audio limit is reached (see F10).

**AC**
- Complete a 2–3 min self-introduction; tutor replies naturally and nudges when you stall.
- Session uses your selected lesson's vocab, not random N4 content.
- When the daily audio cap is hit, the session stops gracefully with a clear message.

- **Realtime, interruptible** ("talk like with a friend / Jarvis"): our **own LangGraph agent** +
  **Google Cloud STT/TTS only** (Speech-to-Text v2 + Chirp 3 HD, ADR-019; no Gemini Live, no hosted agent). Streams clause-by-clause into TTS,
  supports **barge-in**, adapts beginner↔expert, and **encourages Japanese with EN/ID scaffolds**
  ("if you wanna say X → say おはよう"). FE is a movie-subtitle / typing transcript (minimal UI).

> Build spec (**adopted engine, 2026-06**): agent
> [`backend/docs/47-realtime-tutor-agent.md`](../backend/docs/47-realtime-tutor-agent.md) · WS + barge-in
> [`backend/docs/48-realtime-tutor-websocket.md`](../backend/docs/48-realtime-tutor-websocket.md) · FE
> [`frontend/docs/35-feature-ai-tutor-realtime.md`](../frontend/docs/35-feature-ai-tutor-realtime.md) ·
> contract [`backend/docs/10-api-contract.md`](../backend/docs/10-api-contract.md) §6.7.
> Superseded engine (history): `16-voice-websocket-speaking.md` / `12-feature-speaking.md` (removed).

### F2 · Live Correction & Post-Session Feedback → Auto-Cards

> **⚠ Won't ship (2026-06)** — cut with the Lessons pivot. Mid/end-session correction may still
> appear in **F1 AI Tutor** as transcript feedback, but **one-tap mint SRS cards from speaking
> errors is out of scope.** Retention = FSRS kanji + lesson progress.

**AC (retired)**

---

## P2 · KANJI (with mnemonics + spoken reading)

### F3 · Kanji SRS Deck (FSRS)
Spaced-repetition Kanji seeded from your materials, enriched with canonical data.

- Cards auto-built from Kanji in ingested lessons (教, 習, 味, 塩, 論文…).
- Each card: glyph, **on/kun**, meaning (ID+EN), **strokes/order**, JLPT, **pitch accent**, **lesson example sentence**.
- Three recall directions: Kanji→reading+meaning, reading→Kanji, meaning→Kanji.
- Offline reviews; sync on reconnect.

**AC**
- After ingesting Bab 46–47, a Kanji deck exists with correct KANJIDIC readings/strokes and a lesson example per card.
- FSRS intervals update per rating; offline reviews reconcile losslessly.

### F4 · Kanji Mnemonics (generated)
Make Kanji stick with memorable stories.

- For each Kanji, generate a **radical-based mnemonic** (via Gemini) linking components → meaning/reading; stored on the card; editable.
- Shown on the back of the card.

**AC**
- Each Kanji card shows a coherent mnemonic referencing its actual radicals; you can edit/regenerate it.

### F5 · Spoken Reading Drill (Kanji × speaking)
Tie Kanji recall to pronunciation — bridges your two goals.

- "Say the reading aloud" mode: card shows Kanji/word, you speak the reading, lightweight STT checks correctness (reuses voice stack), counts against audio quota.
- Wrong/again readings re-enter the FSRS queue.

**AC**
- You can clear a Kanji card by correctly speaking its reading; mispronunciations are flagged and rescheduled.

---

## P3 · GRAMMAR & READING → F15 Lessons (not separate features)

### F6 · Grammar Drills (your exam style)

> **⚠ Superseded (2026-06)** — folded into **F15 Lessons** (pre-generated exercise bank +
> lesson player). On-demand `POST /grammar/drills:generate` is not the product path. Historical
> spec: `15-feature-grammar-drills.md` (removed — superseded by F15 lessons).

**AC (retired)** — replaced by F15 ACs below.

### F7 · RAG Tutor Q&A (bilingual)

> **⚠ Won't ship (2026-06)** — **F15 Lessons** is the grammar/reading surface. Per-item
> explanations in the exercise bank + chapter material replace a standalone grounded Q&A chat.
> Do **not** build `/grammar` tutor UI or `POST /tutor/ask` for learners. Historical spec:
> `16-feature-rag-tutor.md` / `13-rest-tutor-grammar.md` (removed — tutor half).

**AC (retired)**

---

## P4 · READING → F15 Lessons (not a separate reader)

### F8 · Reader with Furigana Toggle + Tap-to-Define

> **⚠ Won't ship (2026-06)** — no dedicated furigana reader tab. Chapter markdown (merge-back)
> and lesson exercises cover reading practice; smart ruby + tap-to-define are cut. Historical
> spec: `17-feature-reader.md` (removed — won't ship).

**AC (retired)**

---

## BACKBONE (cross-cutting, required for MVP)

### F9 · Google Login (multi-user, allowlist)
- Sign in with Google; access gated by an email allowlist; roles `admin` (you) / **`learner`**.
- New allowed users provisioned with default quotas.

**AC**
- A non-allowlisted email is denied with a "request access" message; an allowlisted learner signs in and gets default quotas.

### F10 · Per-User Audio & Token Quotas
- DB-stored limits (`daily_audio_limit_seconds`, `daily_token_limit`, optional monthly) — hard-coded defaults, editable per user.
- Server enforces **before** Live/LLM calls and meters audio mid-session; writes usage + estimated cost.

**AC**
- A learner with a 10-min daily audio limit is stopped at 10 min; remaining audio/token budget is visible in the UI.

### F11 · Material Ingestion & Library
- Upload PDF/PPTX/image → GCS → ingestion job (parse → enrich → chunk → embed → Postgres incl. pgvector `chunks`).
- Auto-detect lesson + grammar points; correct metadata; re-ingest is idempotent.
- Library tracks document info (file, pages, lesson, language, owner) via the chunk payload + Postgres source registry.

**AC**
- Ingesting Bab 46–47 yields correct lesson tagging, clean furigana, extracted grammar points; re-ingest doesn't duplicate.

### F12 · Multilingual UI (ID/EN)
- UI language switch (ID/EN); glosses/explanations follow the choice; Japanese always shown with optional furigana.

**AC**
- Switching UI to EN renders interface + glosses in English while keeping Japanese examples; ID switch mirrors this.

### F13 · Dashboard + Admin Console
- **Learner view:** due/reviewed, retention %, Kanji known/total, grammar mastered, voice minutes,
  recurring error themes, streak/XP overview (`GET /dashboard`).
- **Admin usage on learner home:** when `role=admin`, TODAY'S USAGE shows per-operation breakdown
  rows under each quota meter (`GET /me` → `quota.breakdown`).
- **Admin Console (desktop):** uploads, materials, chapters/studio, reports — see
  [`frontend/docs/34-admin-console.md`](../frontend/docs/34-admin-console.md). **Deferred:** Ringkasan
  cost gauge (`GET /admin/usage`), Pengguna allowlist UI.

**AC**
- Admin sees operation-level token/audio breakdown on the learner dashboard; learner sees aggregate meters only.
- Admin opens `/admin/chapters/:id`, generates exercises, reviews flagged items, publishes a chapter.

---

## UTILITY (in-MVP, reuses the voice stack)

### F14 · Live Speech Translator (interpreter mode)
Real-time **two-way interpreter** for talking with staff / 日本人 in Japan — speak in
ID/EN and instantly see (and optionally hear) Japanese, and when they reply in Japanese,
see it back in ID/EN. Speech is understood and translated by AI and streamed as live
captions.

- Bidirectional, **direction swappable mid-conversation**; default direction from UI language.
- Live captions show **both** the recognized source utterance and its translation; optional
  spoken playback of the translation (TTS).
- **Not RAG-grounded** — faithful interpretation of real-world speech, distinct from the
  grounded **AI Tutor (F1)**. Reuses the voice WebSocket proxy + **audio quota** (no keys in the
  browser; metered server-side).
- Sessions are **ephemeral by default** (privacy when talking to real people); optionally
  saveable as a `translator` session.

**AC**
- With direction ID→JA, speaking an Indonesian sentence shows a correct Japanese
  translation caption within a conversational delay; swapping to JA→ID and speaking
  Japanese shows the Indonesian translation.
- The session counts against the daily audio quota and stops gracefully at the cap.
- Ephemeral sessions persist nothing after closing unless "save transcript" is enabled.

> Architecture flow: [`backend/docs/01-architecture-and-runtime.md`](../backend/docs/01-architecture-and-runtime.md) §5.5 ·
> contract: [`backend/docs/10-api-contract.md`](../backend/docs/10-api-contract.md) §6.5 ·
> specs: [`backend/docs/17-translator-websocket.md`](../backend/docs/17-translator-websocket.md),
> [`frontend/docs/13-feature-translator.md`](../frontend/docs/13-feature-translator.md).

---

## P5 · LESSONS (guided learning path — grammar + reading surface)

### F15 · Lessons from a pre-generated exercise bank
A **Duolingo-style guided path** through the ingested materials, chapter by chapter (Bab), built on
a **shared, pre-generated bank** of typed exercises rather than per-load LLM calls. The path shows
**chapters only** (never a JLPT level — internal grounding metadata only). Exercise types: MCQ,
match-pairs, build-sentence, translate, listening (audio), speaking (mic + STT), fill-blank,
transform — each with a stored **bilingual explanation (romaji always)** and pre-generated audio.

- **Cost-first:** LLM tokens are spent only when an admin **generates** or **improves** content
  (per chapter, with an explicit question budget + language, default ID else ID+EN), never on the
  learner's answer path. Grading is DB/STT; an optional "ask why" follow-up is **cached** per item.
- **Quality loop:** learner 👍/👎 + failure rates flag items; admins fix them **per item** (manual or
  AI), versioned, with edited-protection — content improves monotonically with use.
- **Grounded:** generation reads the chapter back from the vector store (merge-back) and every item
  carries provenance to the source page. **Supersedes** F6 on-demand drills, **F7** RAG tutor, and
  **F8** reader as the product's grammar/reading path.

**AC**
- A learner walks an ordered chapter path with progress and no level/JLPT shown.
- Answering any exercise type is graded with zero LLM calls; the explanation (with romaji) is shown
  instantly from the bank.
- An admin uploads a chapter, generates N items per type in ID (or ID+EN) with audio, reviews, and
  fixes a flagged item without re-generating the whole chapter.

> Specs: data model [`backend/docs/38`](../backend/docs/38-learning-content-model.md) · generation
> [`39`](../backend/docs/39-content-generation-pipeline.md) · merge-back
> [`40`](../backend/docs/40-content-merge-back-and-chapter-read.md) · review
> [`41`](../backend/docs/41-content-review-and-improvement.md) · delivery
> [`42`](../backend/docs/42-lessons-delivery-api.md) · contract
> [`10`](../backend/docs/10-api-contract.md) §8b · plans (deferred)
> [`44`](../backend/docs/44-plans-and-entitlements.md) · FE path
> [`31`](../frontend/docs/31-feature-lessons-path.md) · player
> [`32`](../frontend/docs/32-feature-lesson-player.md) · admin studio
> [`33`](../frontend/docs/33-admin-content-studio.md) · console
> [`34`](../frontend/docs/34-admin-console.md).

---

## SHOULD HAVE (fast-follow)
- **S1** Listening dictation (TTS → type what you hear).
- **S2** Custom scenario builder (define your own speaking scene + vocab).
- **S3** Pronunciation/pitch detail beyond conversational correction.
- **S4** Spaced reading recommendations ("these 8 Kanji are slipping").

## COULD HAVE (post-September)
- **C1** Handwriting Kanji input (guided stroke tracing).
- **C2** OCR brand-new material on the go (camera → ingest).
- **C3** Anki export (.apkg) as backup.
- **C4** A premium / custom voice persona (beyond the stock Chirp 3 HD voices).

## WON'T (now)
- Public open signup, social/leaderboards, native apps, full JLPT mock-exam engine.
- **F7** RAG tutor Q&A, **F8** furigana reader, **F2** speaking → auto SRS cards (see §Product scope decisions).

---

## Feature → goal traceability

| Feature | Speaking | Kanji | Grammar | Reading |
|---------|:--------:|:-----:|:-------:|:-------:|
| F1 AI Tutor | ● | ○ | ○ | |
| F15 Lessons bank | ○ | ● | ● | ● |
| F3 Kanji SRS | | ● | | ○ |
| F4 Mnemonics | | ● | | |
| F5 Spoken reading | ● | ● | | |
| F14 Translator | ● | | | |
| ~~F2 Feedback→cards~~ | ~~●~~ | | | |
| ~~F7 RAG tutor~~ | | | ~~●~~ | ~~●~~ |
| ~~F8 Reader~~ | | | | ~~●~~ |

● primary · ○ secondary · ~~struck~~ = won't ship

> End-to-end flows in [`03-story-plan.md`](03-story-plan.md); cost/timeline in [`04-resources.md`](04-resources.md).
