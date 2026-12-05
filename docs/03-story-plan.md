# 03 — Story Plan & Feature Flows

**One MVP**, built feature-by-feature on a Google-login + quota backbone. **Lessons (F15) +
Kanji** are the core study loop; **AI Tutor (F1)** is the only major learner slice still open.
**RAG tutor, furigana reader, and speaking→SRS card minting are out of scope** — see
[`02-features.md`](02-features.md) §Product scope decisions.

Format: `As a user, I want … so that …` · **AC** = acceptance criteria.

---

## Epic 0 — Foundations (build first, enables everything)

```mermaid
flowchart LR
    A0[Google login + allowlist] --> A1[User + role + default quotas]
    A1 --> A2[Quota middleware]
    A3["Ingest materials → Postgres + pgvector"] --> A4[Searchable corpus + doc metadata]
    A2 & A4 --> READY((Backbone ready))
```

**0-1 Sign in with Google.** *so testers can access with no password.*
**AC:** allowlisted email → signs in, provisioned as `learner` with default quotas; non-allowlisted → denied with "request access".

**0-2 Quota guard.** *so a tester can't burn my token budget.*
**AC:** API rejects/stops Live + LLM calls past a user's daily audio/token limit; usage + est. cost recorded.

**0-3 Ingest my materials.** *so all content is grounded in my own lessons.*
**AC:** upload Bab 46–47 → parsed, furigana regenerated correctly, grammar points extracted; vectors+payload in `chunks` (pgvector), structured rows in Postgres; re-ingest idempotent (by file hash).

**0-4 Multilingual shell.** *so testers use ID or EN.*
**AC:** UI language toggle (ID/EN) switches interface + glosses; Japanese + furigana preserved.

---

## Epic 1 — AI Tutor (F1 — remaining learner feature)

```mermaid
sequenceDiagram
    actor U as User
    participant App
    participant API as API - quota guard
    participant DB as Postgres
    participant Live as Gemini Live
    U->>App: pick scenario (jibun-shoukai)
    App->>API: open WS
    API->>DB: check audio quota
    alt over limit
        API-->>U: daily speaking limit reached
    else ok
        API->>DB: load lesson vocab + weak points
        API->>Live: open grounded session
        loop talk (meter seconds)
            U-->>API: mic audio
            API-->>Live: forward
            Live-->>API: audio + transcript
            API-->>U: play + transcript (furigana)
            API->>DB: += audio_seconds (stop if cap)
        end
        U->>App: end
        API->>Live: summarize errors (JSON)
        Live-->>API: feedback
        API->>DB: save transcript + feedback
        API-->>U: summary
    end
```

**1-1 Hold a grounded conversation.** *so I practice speaking with my lesson's vocab.*
**AC:** finish a self-intro; AI Tutor replies naturally in Japanese using the selected lesson; latency feels conversational.

**1-2 Be corrected.** *so I fix mistakes, not just chat.*
**AC:** mid-session nudges + end feedback list concrete corrections and better phrasings.

**1-3 Respect my limit.** *so I (and testers) stay within budget.*
**AC:** session stops gracefully at the daily audio cap; remaining budget shown.

> **Retired (2026-06):** story 1-3 "Speaking feeds retention → auto SRS cards" (F2) — won't ship;
> use Kanji FSRS + lesson progress instead.

---

## Epic 2 — KANJI (mnemonics + spoken reading)

```mermaid
flowchart TD
    K1[Kanji from ingested lessons] --> K2[Enrich KANJIDIC2/JMdict + EN gloss]
    K2 --> K3[Generate mnemonic - Gemini]
    K3 --> K4[Card: glyph, readings, meaning, strokes, pitch, mnemonic, lesson example]
    K4 --> K5{Review mode}
    K5 -->|recognition| K6[Kanji→reading/meaning - FSRS]
    K5 -->|production| K7[meaning→Kanji]
    K5 -->|spoken| K8[say reading aloud → STT check]
    K6 & K7 & K8 --> K9[FSRS update + sync IndexedDB]
```

**2-1 Auto-build a Kanji deck from my lessons.** **AC:** Kanji in ingested lessons become cards with correct readings/strokes + a lesson example sentence.

**2-2 Mnemonics that stick.** **AC:** each card shows a radical-based mnemonic; I can edit/regenerate.

**2-3 Spoken reading drill.** *so Kanji recall and pronunciation improve together.* **AC:** I clear a card by speaking its reading correctly; misreadings flagged + rescheduled; counts against audio quota.

**2-4 Effective spacing + offline.** **AC:** FSRS intervals update per rating; offline reviews reconcile losslessly.

---

## Epic 3 — GRAMMAR → F15 Lessons (not a separate epic)

> **⚠ Won't ship (2026-06)** — Epic 3 (RAG tutor Q&A, F7) is **retired**. Grammar practice lives in
> **Epic 7 / F15** (pre-generated bank: `transform`, `fill_blank`, `mcq`, …). Do not build
> `/grammar` tutor UI or `POST /tutor/ask` for learners.

---

## Epic 4 — READING → F15 Lessons (not a separate epic)

> **⚠ Won't ship (2026-06)** — Epic 4 (furigana reader, F8) is **retired**. Reading-style practice
> is exercise types inside F15 + chapter merge-back for admins; no dedicated reader tab.

---

## Epic 5 — Dashboard & Admin Console

**5-1 Personal progress.** **AC:** due/reviewed, retention %, Kanji known/total, grammar mastered, voice minutes, recurring error themes.
**5-2 Admin console.** **AC:** upload chapter → ingest → generate exercises → validate reports → publish;
admin sees operation-level usage breakdown on learner dashboard (`GET /me` → `quota.breakdown`).
**Deferred:** Ringkasan cost gauge (`GET /admin/usage`), Pengguna allowlist UI.

> Specs: [`frontend/docs/34-admin-console.md`](../frontend/docs/34-admin-console.md),
> [`33-admin-content-studio.md`](../frontend/docs/33-admin-content-studio.md).

---

## Epic 7 — Lessons (F15)

**7-1 Walk the chapter path.** **AC:** learner sees Bab nodes (no JLPT label), starts a part.
**7-2 Complete exercises.** **AC:** all eight types grade via DB/STT; explanation from bank.
**7-3 Report a problem.** **AC:** 👎 queues `pending`; admin validates before flag/improve.
**7-4 Admin preview.** **AC:** exercise detail shows learner UI preview (`ExercisePreview`) before JSON.

> Specs: [`backend/docs/38`–`42`](../backend/docs/38-learning-content-model.md),
> [`frontend/docs/31`–`32`](../frontend/docs/31-feature-lessons-path.md).

---

## Epic 6 — Live Speech Translator (F14, reuses voice stack)

```mermaid
flowchart LR
    T1[Open interpreter, pick direction ID/EN ⇄ JA] --> T2[Speak in source language]
    T2 --> T3[AI transcribe + translate - streamed]
    T3 --> T4[Live captions: source + translation, optional TTS]
    T4 --> T5{Swap direction or end}
    T5 -->|swap| T2
    T5 -->|end| T6[Ephemeral by default; optional save]
```

**6-1 Interpret a real conversation.** *so I can talk to staff / 日本人 even beyond my N4 level.*
**AC:** speaking ID/EN shows a correct Japanese caption within a conversational delay;
Japanese in shows ID/EN out; direction swaps mid-session; counts against audio quota and
stops gracefully at the cap; nothing persists unless I choose to save.

---

## Cross-cutting stories
**X-1 Install as an app.** PWA installs; full-screen; mic permission prompts correctly.
**X-2 Offline-first reviews.** SRS works offline; clear offline indicator.
**X-3 Key safety.** No Gemini keys in browser; voice proxied through API.

---

## Build order (single MVP, dependency-ordered)

```mermaid
flowchart LR
    E0[Epic 0: login + quota + ingest + i18n] --> E7[Epic 7: Lessons F15]
    E0 --> E2[Epic 2: Kanji + mnemonics + spoken]
    E0 --> E6[Epic 6: Translator F14]
    E7 & E2 --> E5[Epic 5: Dashboard/Admin]
    E5 --> E1[Epic 1: AI Tutor F1]
    E1 --> MVP((MVP — ready for learners + Japan))
```

Foundations first, then **Lessons + Kanji + Translator** (the daily study loop), dashboard/admin,
then **AI Tutor** as the last major learner slice. Epics 3–4 (RAG tutor, reader) are **not** on
this path.

> Timeline + cost in [`04-resources.md`](04-resources.md).
