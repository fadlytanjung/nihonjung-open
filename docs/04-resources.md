# 04 — Resources: Timeline, Cost & Risks

**Window:** late May → early September 2026 (~14 weeks).
> **Update 2026-10 (ADR-018):** the vector store moved from Qdrant Cloud into Postgres
> (pgvector table `chunks`) after the Qdrant free cluster was deleted for inactivity. Qdrant
> mentions below are the original vision; the normative design is
> [`backend/docs/09-vector-store-pgvector.md`](../backend/docs/09-vector-store-pgvector.md).

**Constraint:** ≤ **$200/mo** all-in. **Realistic recurring ≈ $90–120/mo** with you + ~8 testers, controlled by per-user quotas.
**Delivery:** one MVP on a Google-login + quota backbone. **Lessons (F15) + Kanji** shipped first;
**AI Tutor (F1)** is the remaining learner feature. RAG tutor / reader / speaking→SRS cards cut
(see [`02-features.md`](02-features.md) §Product scope decisions).

---

## 1. Timeline (single MVP, dependency-ordered)

```mermaid
gantt
    title NihonJung — one MVP before September
    dateFormat YYYY-MM-DD
    axisFormat %b %d

    section Phase 0 · Foundations
    GCP, Cloud Run, Secret Manager, CI         :f0, 2026-06-02, 6d
    Google OAuth + allowlist + roles           :f1, after f0, 5d
    Postgres schema + pooler + quota middleware :f2, after f1, 5d
    Qdrant Cloud cluster + collection design    :f3, after f1, 4d
    PWA shell + i18n (ID/EN)                    :f4, after f0, 6d

    section Phase 1 · Ingestion
    Parse (Gemini 3 Flash + LlamaParse)         :i1, after f2, 6d
    Furigana + structured extract + EN gloss    :i2, after i1, 6d
    Embed → Qdrant + Postgres + ref data load   :i3, after i2, 5d

    section Phase 2 · AI Tutor (remaining)
    AI Tutor WS + quota metering                  :s1, after l2, 7d
    Scenarios + grounding + transcript            :s2, after s1, 5d

    section Phase 3 · Kanji
    Kanji SRS + FSRS + sync                     :k1, after i3, 7d
    Mnemonic generation                         :k2, after k1, 3d
    Spoken-reading drill (reuse voice)          :k3, after k2, 4d

    section Phase 4 · Lessons
    Learning content model + generation         :l1, after i3, 10d
    Lessons path + player (F15)                   :l2, after l1, 8d

    section Phase 5 · Wrap
    Dashboard + admin console                   :d1, after k3, 5d
    Offline/sync + PWA install + hardening      :d2, after d1, 5d
    Tester round + buffer                       :d3, after d2, 10d
```

### Milestones
| Milestone | ~Date | Done when |
|-----------|-------|-----------|
| **M0 Backbone** | mid-Jun | Google login + quotas + empty PWA + Qdrant/Postgres wired; one Gemini call end-to-end. |
| **M1 Corpus** | late-Jun | Bab 46–47 ingested into Qdrant+Postgres with correct furigana + metadata. |
| **M2 Lessons (F15)** | mid-Jul | Chapter bank generated; learner path + player live. |
| **M3 Kanji** | late-Jul | SRS + mnemonics + spoken-reading drill. |
| **M4 AI Tutor (F1)** | mid-Aug | Grounded voice conversation, quota-enforced. |
| **M5 Ship** | early-Sep | Dashboard, admin console, translator, offline, installed; learners onboarded. |

> ~2 weeks buffer before September. **Cut and won't revisit:** RAG tutor (F7), furigana reader
> (F8), speaking feedback→SRS cards (F2) — F15 covers grammar/reading.

---

## 2. Effort estimate

| Phase | Scope | Est. (solo, part-time) |
|-------|-------|------------------------|
| 0 Foundations | auth, quotas, schema, i18n, infra | ~3 weeks |
| 1 Ingestion | parse/enrich/embed → Qdrant+PG | ~2.5 weeks |
| 2 Lessons (F15) | bank + path + player + admin studio | ~3 weeks |
| 3 Kanji | SRS + mnemonics + spoken drill | ~2 weeks |
| 4 AI Tutor (F1) | grounded voice conversation | ~1.5 weeks |
| 5 Wrap | dashboard, translator, offline, hardening | ~2 weeks |
| **Total** | | **~12 weeks + 2 buffer** |

Your prior prototyping (RAG, voice, Qdrant, LangGraph) plus this spec removes the "what to build" stall point.

---

## 3. Monthly cost model

Prices are **May 2026** (see Sources). Scenario: **you (admin) + ~8 testers**, voice bounded by quotas.

### 3a. Per-unit prices
| Item | Price |
|------|-------|
| Gemini 3 Flash | $0.50 /1M in · $3.00 /1M out (audio in $1.00) |
| Gemini 3 Pro | $2.00 /1M in · $12.00 /1M out (≤200k ctx) |
| Gemini 3.1 Flash-Lite | low-cost structured tasks |
| `gemini-embedding-001` | $0.15 /1M (multilingual) |
| Gemini Live native audio | $3.00 /1M audio-in · $12.00 /1M audio-out |
| Qdrant Cloud | **Free** 1GB (~250k vec @768d); paid ~$0.078/GB-hr (~$57/mo per GB RAM) |
| Postgres (Supabase Pro) | $25/mo (Auth + Storage + pooler); Neon alt ~$5–19 |
| Cloud Run | 2M req + 180k vCPU-s + 360k GiB-s free/mo |

### 3b. Voice cost & the quota lever
Live audio ≈ **32 tok/s in, 25 tok/s out** → a turn-taking minute ≈ **~$0.012–0.015/min**.

**Worst-case monthly voice cost is bounded by your quotas:**
```
monthly_voice_$  ≈  Σ(daily_audio_limit_seconds / 60) × 30 days × $0.015/min
```
Example: you 30 min/day + 8 testers × 10 min/day cap
= (30 + 80) min/day × 30 × $0.015 ≈ **$49.5/mo worst case** (less in practice).
Lower tester caps → lower ceiling. This is the main cost control.

### 3c. Recommended monthly bill (free Qdrant tier, Gemini 3 Flash workhorse)
| Line item | Estimate |
|-----------|---------:|
| Postgres — Supabase Pro | $25.00 |
| Gemini Live voice (you + 8 testers, capped) | ~$40.00 |
| Gemini 3 Flash — RAG/drills/feedback/mnemonics (multi-user) | ~$18.00 |
| Gemini embeddings (corpus + EN glosses + ongoing) | ~$2.00 |
| Qdrant Cloud (free 1GB tier) | $0.00 |
| Cloud Run (light traffic) | ~$2.00 |
| Static hosting | $0.00 |
| **Recurring total** | **≈ $87/mo** |

**Headroom vs $200: ~$113/mo.**

### 3d. "Reliability-max" variant ≈ **$130–150/mo**
Use **Gemini 3 Pro** on hard grammar/feedback paths (+~$15–25), a **paid Qdrant cluster** (2GB, no pausing, snapshots, ~$30), and higher tester caps. Still comfortably under $200.

### 3e. Lean variant ≈ **$55–65/mo**
Neon (scale-to-zero) instead of Supabase Pro, tighter tester caps (5 min/day), Gemini 3 Flash only. Trade-off: build your own auth glue, cold starts.

```mermaid
pie title Recommended monthly spend (~$87)
    "Gemini Live voice" : 40
    "Supabase Pro" : 25
    "Gemini 3 Flash text" : 18
    "Cloud Run" : 2
    "Embeddings" : 2
```

> **Qdrant note:** the free 1GB tier covers the MVP corpus (one learner's materials ≈ tens of thousands of chunks). With int8 quantization you fit even more. Move to a small **paid** cluster when you want no idle-pausing, snapshots, or HA for testers — a config change, not a re-architecture.

---

## 4. Build vs. buy

| Concern | Buy / reuse | Note |
|---------|-------------|------|
| Vector DB + metadata | **Qdrant Cloud** | Managed; payload = document tracking; quantization for scale |
| Relational + auth | Supabase (Postgres + Google OAuth provider) or Neon + Auth.js | Pooler is mandatory for serverless |
| PDF parsing | Gemini 3 Flash multimodal + LlamaParse fallback | Handles JP/ID + furigana |
| STT+TTS | Google Cloud Speech-to-Text v2 (`chirp_2`) + Text-to-Speech Chirp 3 HD | Pay-per-use on the existing GCP billing; no subscription (ADR-019) |
| SRS | FSRS (`py-fsrs`/`ts-fsrs`) | Beats SM-2 |
| Dictionaries | KANJIDIC2, JMdict, JmdictFurigana, kanjium | Authoritative open data |
| Furigana | kuroshiro + fugashi/SudachiPy | Correct readings |
| i18n | `i18next` | ID/EN locale bundles |
| Orchestration | direct Gemini calls; add LangGraph only if voice+RAG+tools get branchy | Avoid premature framework weight |

---

## 5. Tech BOM

| Category | Component | Plan/tier |
|----------|-----------|-----------|
| Frontend | React + Vite + TS, Tailwind, vite-plugin-pwa, i18next, idb | OSS |
| Auth | Google OAuth (Supabase Auth / Auth.js) | included/OSS |
| SRS | ts-fsrs (client) + py-fsrs (server) | OSS |
| Backend | FastAPI + fugashi/SudachiPy + kuroshiro | OSS |
| Compute | Cloud Run service + Job | pay-per-use (~free) |
| Vectors | **Qdrant Cloud** (collection `nihonjung_materials`) | free → paid |
| Relational | Supabase Pro (or Neon) + pooler | $25 (or $5–19) |
| Storage | GCS + Supabase Storage | pennies |
| Secrets | Secret Manager | pennies |
| LLM | Gemini 3 Flash / 3 Pro / 3.1 Flash-Lite | usage |
| Embeddings | gemini-embedding-001 (1536d) | usage |
| Voice | Gemini Live native audio | usage (quota-bounded) |
| Parsing | Gemini 3 Flash multimodal + LlamaParse | usage/free |
| Reference data | KANJIDIC2, JMdict, JmdictFurigana, kanjium | OSS data |
| Hosting | Firebase Hosting / Cloudflare Pages | free |

---

## 6. Risks & mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|-----------|
| Testers burn token/voice budget | Med | High | Per-user DB quotas enforced server-side + metered audio + budget alerts; worst-case bounded by §3b formula |
| Qdrant free tier pauses / limited | Med | Med | Fine for dev/MVP; move to small paid cluster for tester reliability + snapshots |
| Furigana/parse errors (bilingual PDFs) | Med | High | Regenerate readings deterministically; review step; LlamaParse fallback |
| Voice latency | Med | Med | Gemini Live single-stream; region near users; stream partials |
| Scope creep → miss September | Med | High | One MVP, impact-ordered; cut Reading/Grammar-drills last |
| A Chirp model is pulled from the region (as `chirp_3` was for `asia-southeast1`) | Med | Med | Provider abstraction; `GOOGLE_STT_MODEL` / `GOOGLE_STT_LOCATION` are config |
| Serverless DB connection exhaustion | Med | Med | Mandatory transaction-mode pooler (Supabase/Neon) |
| OAuth misconfig / unwanted signups | Low | Med | Email allowlist + role default `learner` + denied state |
| Cross-lingual retrieval misses | Low | Med | Multilingual embeddings + payload filters; evaluate recall on a small QA set |

---

## 7. Definition of "ready for testers + Japan"

From a phone, offline-tolerant, signed in with Google:
1. Run a grounded spoken conversation (self-intro + daily scenarios), quota-safe, with corrections that become SRS cards.
2. Review due Kanji with **mnemonics** and clear cards by **speaking the reading**.
3. Drill grammar in your exam style and ask your textbook questions (grounded, cited, in ID/EN).
4. Read lesson passages with smart furigana + tap-to-define.
5. As admin, see each tester's usage/spend and adjust quotas.

---

## Sources (May 2026)

- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Gemini 3 Flash announcement](https://blog.google/products/gemini/gemini-3-flash/)
- [Qdrant Cloud pricing](https://qdrant.tech/pricing/) · [Qdrant Cloud](https://qdrant.tech/cloud/)
- [Cloud Run pricing](https://cloud.google.com/run/pricing) · [Supabase pricing](https://supabase.com/pricing) · [Neon pricing](https://neon.com/pricing)
- [Cloud Text-to-Speech pricing](https://cloud.google.com/text-to-speech/pricing) · [Cloud Speech-to-Text pricing](https://cloud.google.com/speech-to-text/pricing)
- [FSRS — Open Spaced Repetition](https://github.com/open-spaced-repetition) · [fugashi](https://github.com/polm/fugashi) · [kuroshiro](https://github.com/hexenq/kuroshiro)
- [JmdictFurigana](https://github.com/Doublevil/JmdictFurigana) · [jmdict/KANJIDIC for Yomitan](https://github.com/yomidevs/jmdict-yomitan) · [kanjium pitch accent](https://github.com/mifunetoshiro/kanjium)
- [LlamaParse](https://www.llamaindex.ai/)
