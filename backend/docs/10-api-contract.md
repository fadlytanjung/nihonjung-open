# 04 — API Contract (shared source of truth)

> The single contract both `backend/` and `frontend/` implement against. Neither side
> invents fields. JSON is **`snake_case`** (ADR-006). All times are RFC-3339 UTC. IDs are
> UUIDv7 strings. Base path: `/api/v1`. Auth: `Authorization: Bearer <access_jwt>` unless
> marked _public_.

---

## 1. Conventions

- **Versioning:** path-prefixed `/api/v1`. Breaking changes → `/v2`.
- **Content type:** `application/json; charset=utf-8`; uploads use `multipart/form-data`.
- **Pagination:** cursor-based — `?limit=&cursor=`; response `{ items, next_cursor }`.
- **Idempotency:** mutating POSTs accept `Idempotency-Key` header (used by offline sync).
- **Errors:** uniform envelope (see §3).
- **Rate/limit headers:** metered routes return `X-RateLimit-Remaining-Tokens` and, for
  voice, `X-RateLimit-Remaining-Audio-Seconds`.
- **Tracing:** every response echoes `X-Request-Id`.

---

## 2. Endpoint map

```mermaid
flowchart TB
    subgraph Auth
        a1[GET /auth/login]
        a2[GET /auth/callback]
        a3[POST /auth/refresh]
        a4[POST /auth/logout]
        a5[GET /me]
    end
    subgraph Tutor & Grammar
        t1[POST /tutor/ask]
        t2[GET /grammar/points]
        t3[POST /grammar/drills:generate]
        t4[POST /grammar/drills/:id/grade]
    end
    subgraph Speaking
        s1[GET /speaking/scenarios]
        s2[WS /speaking/session]
        s3[GET /speaking/sessions/:id]
        s4[POST /speaking/sessions/:id/cards]
    end
    subgraph AI Tutor realtime
        ai1[GET /tutor/scenarios]
        ai2[WS /tutor/session]
        ai3[GET /tutor/sessions/:id]
    end
    subgraph Translator
        x1[WS /translator/session]
        x2[GET /translator/sessions/:id]
    end
    subgraph Speech-to-Text
        st1[POST /stt/transcribe]
        st2[WS /stt/stream]
    end
    subgraph SRS & Reading
        r1[GET /srs/due]
        r2[POST /srs/review]
        r3[POST /srs/sync]
        r4[GET /kanji/:char]
        r5[GET /reader/passages/:id]
        r6[GET /reader/define]
    end
    subgraph Library & Admin
        l1[POST /library/uploads]
        l2[GET /library/sources]
        l3[GET /admin/usage]
        l4[PATCH /admin/users/:id/quota]
        l5[GET /dashboard]
    end
    subgraph Exam practice
        e1["POST /exam/sessions"]
        e2["PUT /exam/sessions/:id/answers"]
        e3["POST /exam/sessions/:id/submit"]
        e4["GET /exam/prediction"]
        e5["GET /exam/review"]
    end
```

---

## 3. Error envelope (uniform)

```jsonc
// HTTP 4xx/5xx
{
  "error": {
    "code": "quota_exceeded",          // stable machine string (see catalog)
    "message": "Daily speaking limit reached.",
    "details": { "remaining_audio_seconds": 0 }, // optional, code-specific
    "request_id": "req_01J..."
  }
}
```

**Error code catalog (stable strings):**

| HTTP | `code` | When |
|------|--------|------|
| 400 | `validation_error` | body/query failed schema; `details.fields[]` |
| 401 | `unauthenticated` | missing/expired/invalid JWT |
| 403 | `not_allowlisted` | email not on allowlist |
| 403 | `forbidden_role` | role lacks permission (e.g. learner hitting admin) |
| 403 | `exam_not_enabled` | learner without exam access calls `/exam/*` (spec 005) |
| 404 | `not_found` | resource/id absent or not visible to caller |
| 409 | `conflict` | idempotency/version conflict (sync) |
| 409 | `section_closed` / `session_submitted` | exam answer after its section closed, or on a submitted session (spec 005) |
| 422 | `unprocessable` | semantically invalid (e.g. ungradeable drill) |
| 429 | `quota_exceeded` | token/audio cap hit; `details.remaining_*` |
| 502 | `upstream_unavailable` | Gemini/LlamaParse failed after retries |
| 503 | `service_unavailable` | DB/pool down |

---

## 4. Auth endpoints

### `GET /auth/login` _(public)_
Redirects to Google OAuth consent. Query: `?redirect=<app_path>` (post-login target).

### `GET /auth/callback` _(public)_
OAuth redirect target. On success: upsert user (if allowlisted), issue tokens, redirect to
the PWA with a short-lived code or set cookies (see [`05`](12-security-and-quota.md) for the
exact token-delivery decision). Non-allowlisted → redirect to `/request-access`.

### `POST /auth/refresh`
```jsonc
// req
{ "refresh_token": "..." }
// 200
{ "access_token": "...", "expires_in": 3600 }
```

### `POST /auth/logout`
Revokes the refresh token. `204`.

### `GET /me`
```jsonc
// 200
{
  "id": "usr_01J...",
  "email": "you@example.com",
  "display_name": "You",
  "role": "admin",                 // "admin" | "learner"
  "ui_lang": "id",                 // "id" | "en"
  "timezone": "Asia/Singapore",    // IANA; browser posts via PATCH /me
  "photo_url": null,               // freshly GCS-signed each call (or null)
  "onboarding": { "profile": true }, // first-run UI state; truthy key = dismissed/done → hide it
  "preferences": { "kanji_smart_order": true }, // cross-device prefs (PATCH /me/preferences)
  "quota": {
    "enabled": true,               // false = admin bypass (limits not enforced)
    "daily_audio_limit_seconds": 1800,
    "daily_token_limit": 2000000,
    "audio_seconds_used_today": 320,
    "tokens_used_today": 41200,
    "monthly_audio_limit_seconds": 54000,
    "audio_seconds_used_month": 5400,
    "remaining_tokens": 1958800,
    "remaining_audio_seconds": 1480,
    "breakdown": []                // admin-only per-operation day totals — see below
  },
  "tutor_engine": "classic",       // spec 004c
  "tutor_session_secs": 180,
  "exam_access": false             // spec 005: admins always true; learners when an admin enabled it
}
```
When `role === "admin"`, `quota.breakdown` lists today's metered operations:
`[{ "operation": "content_generation", "tokens": 12000, "audio_seconds": 0 }, …]`.
Learners receive `breakdown: []` (aggregate meters only).

### `PATCH /me`
```jsonc
// req (any subset)
{ "display_name": "…", "ui_lang": "en", "timezone": "Asia/Jakarta" }
// 200 → MeResponse
```

### `PATCH /me/preferences`
Shallow-merges `prefs` into the user's `preferences` map (cross-device). Returns full `/me`.
```jsonc
// req — persist Kanji "Smart order" toggle
{ "prefs": { "kanji_smart_order": true } }
// 200 → MeResponse
```

### `PATCH /me/onboarding`
Marks first-run UI step(s) as seen/done so they never reappear on any device (replaces per-device
`localStorage`). Shallow-merges `steps` into the user's `onboarding` map; open-ended so the same
endpoint serves the intro banners today and a future step-based tour. Returns the full `/me`.
```jsonc
// req — dismiss the Kanji page intro banner
{ "steps": { "kanji": true } }
// 200 → MeResponse with the merged "onboarding" map
```

---

## 5. Tutor & Grammar

### `POST /tutor/ask` — F7, metered(tokens)
```jsonc
// req
{
  "question": "Beda ばかり / ところ / はず?",
  "ui_lang": "id",                 // answer language; defaults to user's
  "lesson": 46,                    // optional filter
  "grammar_point_id": null         // optional filter
}
// 200
{
  "answer": "…penjelasan dalam Bahasa Indonesia…",
  "citations": [
    { "source_id": "src_…", "file_name": "Minna_Bab46.pdf", "page": 305, "lesson": 46 }
  ],
  "examples": [
    { "ja": "彼は学生のはずだ。", "furigana": "かれ|は|がくせい|の|はず|だ", "gloss": "Dia pasti mahasiswa." }
  ],
  "grounded": true                 // false → returned the honest fallback
}
```
If out-of-corpus: `grounded=false`, `answer` is the "not in your materials" message,
`citations=[]`.

### `GET /grammar/points?lesson=&q=&limit=&cursor=`
```jsonc
{ "items": [ { "id": "gp_…", "name": "〜はず", "lesson": 46, "jlpt": "N4",
              "explanation_id": "…", "explanation_en": "…" } ], "next_cursor": null }
```

### `POST /grammar/drills:generate` — F6, metered(tokens)
```jsonc
// req
{ "grammar_point_id": "gp_…", "style": "ujian", "count": 8,
  "types": ["fill_particle","transform","mcq"] }
// 200
{ "drill_set_id": "ds_…",
  "items": [
    { "id":"di_…","type":"mcq","prompt":"怖いです→？","choices":["怖そう","怖よう"],"lesson":46 }
  ] }
```

### `POST /grammar/drills/:id/grade` — F6, metered(tokens)
```jsonc
// req  (di_… = drill item id)
{ "item_id":"di_…", "answer":"怖そう" }
// 200
{ "correct": true, "corrected_form": "怖そう",
  "explanation": "…why…", "can_mint_card": false }
```

---

## 6. Speaking (voice)

### `GET /speaking/scenarios`
```jsonc
{ "items": [ { "id":"jibun_shoukai","title_id":"Perkenalan diri","title_en":"Self-introduction",
              "lesson": null, "level":"N4" } ] }
```

### `WS /speaking/session` — F1/F2, metered(audio)
WebSocket. Full frame protocol in [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md).
Summary:
- **Open:** client sends `{ "type":"start", "scenario_id":"jibun_shoukai", "lesson":46 }`.
  Server pre-checks audio quota; on fail closes with `{ "type":"error","code":"quota_exceeded" }`.
- **Stream up:** binary PCM/Opus audio frames (client mic).
- **Stream down:** binary audio (tutor) + `{ "type":"transcript","role":"tutor|user","text","furigana" }`.
- **Meter:** server periodically emits `{ "type":"quota","remaining_audio_seconds":N }`; at 0
  sends `{ "type":"session_end","reason":"quota" }` then closes.
- **End:** client `{ "type":"end" }` → server returns `{ "type":"feedback", session_id, ... }`.

### `GET /speaking/sessions/:id`
```jsonc
{ "id":"ses_…","scenario_id":"jibun_shoukai","lesson":46,"audio_seconds":142,
  "started_at":"…","transcript":[ {"role":"user","text":"…","furigana":"…"} ],
  "feedback": { "errors":[…], "suggestions":[…], "underused_words":[…] } }
```

### `POST /speaking/sessions/:id/cards` — F2
Mint SRS cards from session errors.
```jsonc
// req
{ "error_ids": ["err_1","err_3"] }   // empty → mint all
// 200
{ "created_card_ids": ["crd_…","crd_…"], "due_now": 2 }
```

---

## 6.5 Translator (live interpreter) — F14

Two-way real-time interpreter for talking with staff / 日本人. **Ungrounded** (no corpus
filter — faithful interpretation, not teaching; ADR-011). Reuses the voice proxy + audio
quota. Full frame protocol in
[`backend/13-translator-websocket.md`](17-translator-websocket.md).

### `WS /translator/session` — F14, metered(audio)
WebSocket. Summary:
- **Open:** client sends
  `{ "type":"start", "direction":"id_en_to_ja"|"ja_to_id_en", "source_lang":"id"|"en"|"ja", "ui_lang":"id"|"en", "save_transcript":false, "speak_target":true }`.
  Server pre-checks audio quota; on fail closes with `{ "type":"error","code":"quota_exceeded" }`.
- **Stream up:** binary PCM/Opus audio frames (speaker's mic, in `source_lang`).
- **Stream down:** per utterance →
  `{ "type":"interpretation", "source_text":"…", "source_lang":"ja", "translated_text":"…", "target_lang":"id", "is_final":true }`,
  plus optional binary TTS audio of `translated_text` when `speak_target=true`.
- **Swap direction mid-session:** client `{ "type":"set_direction", "direction":"ja_to_id_en" }`.
- **Meter:** server periodically emits `{ "type":"quota","remaining_audio_seconds":N }`; at 0
  sends `{ "type":"session_end","reason":"quota" }` then closes.
- **End:** client `{ "type":"end" }`. If `save_transcript=true`, server persists a
  `session_mode='translator'` session and returns `{ "type":"session_saved","session_id":"ses_…" }`;
  otherwise the session is ephemeral (nothing stored).

### `GET /translator/sessions/:id` — only if saved
```jsonc
{ "id":"ses_…","mode":"translator","audio_seconds":210,"started_at":"…",
  "turns":[ { "source_lang":"ja","source_text":"いらっしゃいませ","target_lang":"id","translated_text":"Selamat datang" } ] }
```

---

## 6.6 Speech-to-Text (standalone) — metered(audio)

**Transcription only — feature-agnostic.** It turns audio into text and nothing else; the caller
decides what to do with the transcript (kanji recall POSTs it to `/srs/check`; the translator /
AI-speaking reuse the same stream). Keys never reach the browser (ADR-004): the client streams
PCM to us, we relay to Google Cloud Speech-to-Text v2 (`chirp_2`, `asia-southeast1`, ADR-019).
Chirp streaming emits no interim results, so `partial` is rare — treat `final` as the caption. Full provider notes in
[`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md) (sibling of the tutor WS).

### `POST /stt/transcribe` — one-shot
`multipart/form-data`: `audio` (clip, webm/mp4/wav) + optional `language` (`ja`|`en`|`id`, default `ja`).
```jsonc
// 200
{ "text":"くち", "language":"ja", "model":"chirp_2" }
```

### `WS /stt/stream` — realtime VAD
Browser ⇄ api WebSocket. Server-side VAD auto-commits a `final` when the speaker pauses, so the
mic "stops itself"; the client may also send `stop` to flush early. Hard-capped at
`stt_max_stream_secs` (30s). Auth rides in the `start` frame (not the URL), mirroring the
speaking WS.

```jsonc
// client → server
{ "type":"start", "access_token":"…", "language":"ja", "max_duration_secs":30 }
{ "type":"audio", "audio_base64":"<PCM16 mono 16kHz>", "duration_ms":256 }
{ "type":"stop" }                       // manual flush + commit

// server → client
{ "type":"ready" }
{ "type":"partial", "text":"く" }       // interim, may change
{ "type":"final",   "text":"くち" }     // committed segment (VAD or manual) — terminal
{ "type":"error",   "code":"quota_exceeded", "message":"…" }
```

> The kanji loop does **not** call STT and check in one request — STT returns the transcript,
> then the client POSTs it to [`/srs/check`](#post-srscheck--production-recall-no-fsrs-write)
> with `mode=spoken`. (There is no `/srs/transcribe`; transcription is not an SRS concern.)

---

## 6.7 AI Tutor (realtime conversation) — F1

The grounded, interruptible **AI Tutor**: continuous **Google STT → our LangGraph agent →
Google TTS (Chirp 3 HD)** (no Gemini Live, no hosted agent; ADR-019). **Supersedes** the `/speaking` Gemini-Live
engine (§6) as the F1 implementation. Full frame protocol + barge-in in
[`backend/48`](48-realtime-tutor-websocket.md); agent in [`backend/47`](47-realtime-tutor-agent.md).

### `GET /tutor/scenarios`
```jsonc
{ "items": [ { "id":"jibun_shoukai","title_id":"Perkenalan diri","title_en":"Self-introduction","lesson":null },
             { "id":"combini","title_id":"Di konbini","title_en":"At the convenience store","lesson":46 } ] }
```

### `WS /tutor/session` — F1, metered(audio + tokens)
WebSocket. Summary (frames in [`backend/48`](48-realtime-tutor-websocket.md) §9):
- **Open:** client sends
  `{ "type":"start", "scenario_id":"combini", "lesson":46, "ui_lang":"en", "mode":"open_mic", "self_report":null, "save_transcript":false, "session_id":null }`.
  **`scenario_id` is optional** — `null` or `"free_talk"` opens a free conversation (materials are
  not required; doc 47 §5.1); `lesson` may be `null`. `self_report` (`"beginner"|"developing"|"confident"`)
  is the optional onboarding placement (doc 47 §4.1). Server pre-checks audio **and** tokens; on
  fail closes with `{ "type":"error","code":"quota_exceeded" }`. On open the server sends
  `{ "type":"session_started", session_id, level, session_secs }` — `session_secs` is the **3-min
  countdown cap** (default 180; doc 48 §5.2) the FE counts down from. STT runs **language
  auto-detect** so an English code-switch transcribes cleanly (doc 48 §5.1).
- **Stream up (tap-to-talk):** base64 `{ "type":"audio","audio_base64","duration_ms" }` frames **only
  while the learner is recording**; `{ "type":"commit" }` (tap-again-to-stop), `{ "type":"hint" }`
  ("don't know what to say?"), optional `{ "type":"barge_in" }`, `pause`, `resume`, `end`. The mic is
  closed otherwise so the tutor never records its own voice (doc 48 §2/§5).
- **Stream down:** `{ "type":"stt_partial","text" }`, `{ "type":"learner_final","turn_id","text","furigana" }`,
  `{ "type":"learner_meta","turn_id","romaji","en" }` (server-authored romaji + English of the
  learner line — the "Did you mean" helper), streaming `{ "type":"tutor_caption","turn_id","delta","is_final" }`
  (the final carries `reply_romaji` + `reply_en`), binary MP3 TTS bracketed by
  `{ "type":"audio_start","turn_id" }`/`{ "type":"audio_end","turn_id" }`,
  `{ "type":"scaffold","want","say_ja","romaji" }`, `{ "type":"correction","original","fixed","note","tag" }`.
  The learner and tutor turns carry **distinct** `turn_id`s.
- **Interrupt (opt-in):** an explicit client `{ "type":"barge_in" }` cancels the in-flight turn;
  the server replies `{ "type":"barge_in","at":<ms> }` and the client flushes playback. Not
  auto-triggered (turn-taking, doc 48 §5).
- **Adapt:** on a committed pace change, `{ "type":"pace","direction":"slower"|"faster" }` — a felt
  cue only, **never** a level/band name (doc 47 §4; FE renders a toast).
- **Meter:** `{ "type":"quota","remaining_audio_seconds":N }` per turn. If a daily cap (audio **or**
  tokens) is hit MID-session → `{ "type":"quota_exceeded","kind":"audio"|"tokens" }`: the server stops
  accepting metered input and the FE shows a one-button **"End session"** modal (no auto-kill); the
  learner ends → recap + `session_end:"quota"` (doc 48 §7). The tutor **never auto-prompts** a quiet
  learner (reply-only, doc 47 §5); the 3-min countdown bounds an idle socket → `reason:"time"`.
- **End:** client `{ "type":"end" }` (or countdown/quota) → the recap **evaluation**
  `{ "type":"recap", session_id, wins, improve, tip, corrections, minutes, duration_secs, level_end }`
  then `{ "type":"session_end","reason":"user"|"time"|"quota" }`. Ephemeral unless `save_transcript=true`.

### `GET /tutor/sessions/:id` — saved conversation (≥30s sessions; `id` = the `session_id` the WS sent)
```jsonc
{ "session_id":"…", "scenario_id":"combini", "duration_secs":248, "started_at":"…",
  "turns":[ {"turn_id":"…","role":"learner","text":"…","ts":"…"}, {"turn_id":"…","role":"tutor","text":"…","ts":"…"} ] }
```

---

## 7. SRS & Reading

### `GET /srs/due?deck=&limit=` — F3
```jsonc
{ "items": [
  { "id":"crd_…","card_type":"kanji","ref_id":"教","due":"…",
    "front": {…}, "back": {…}, "fsrs_state": {"stability":4.2,"difficulty":5.1} }
] }
```

### `POST /srs/review` — F3/F5 (online single review)
```jsonc
// req
{ "card_id":"crd_…","rating":3,"reviewed_at":"…","mode":"recognition|spoken",
  "spoken_reading":"きょう" }   // mode=spoken only; server checks correctness
// 200
{ "card_id":"crd_…","next_due":"…","fsrs_state":{…},"spoken_correct":true }
```

### `POST /srs/sync` — X-2 offline reconcile
Batched, idempotent. See [`backend/09`](24-srs-fsrs-service.md) and [`frontend/04`](../../frontend/docs/10-offline-sync-indexeddb.md).
```jsonc
// req
{ "reviews": [
   { "client_id":"uuid","card_id":"crd_…","rating":2,"reviewed_at":"…","mode":"recognition" }
  ] }
// 200
{ "applied": [ { "client_id":"uuid","card_id":"crd_…","next_due":"…","fsrs_state":{…} } ],
  "conflicts": [] }
```

### `GET /kanji/:char` — F3/F4
```jsonc
{ "char":"論","on_yomi":["ロン"],"kun_yomi":[],"primary_reading":"ろん",
  "meaning_id":"teori","meaning_en":"theory",
  "strokes":15,"jlpt":"N4","pitch":"…","mnemonic":"…",
  "examples":[ {"ja":"論文","furigana":"ろんぶん","gloss_id":"…"} ] }
```

#### Kanji back payload (in `/srs/due` items)
```jsonc
"back": {
  "char":"論",
  "on_yomi":["ロン"],
  "kun_yomi":[],
  "primary_reading":"ろん",
  "meaning_id":"teori",
  "meaning_en":"theory",
  "mnemonic":"…",
  "strokes":15,
  "examples":[{"ja":"論文","furigana":"ろんぶん","gloss_id":"…"}]
}
```

### §7.1 Kanji rich review — F3/F4 (phase 2)

> Normative detail: [`31-kanji-rich-review.md`](31-kanji-rich-review.md) · FE
> [`../../frontend/docs/27-feature-kanji-rich-review.md`](../../frontend/docs/27-feature-kanji-rich-review.md).

### `POST /srs/bootstrap?limit=` — deck seed
Mint kanji cards from the shared library for the caller (idempotent per glyph).
```jsonc
// 200
{ "created": 50, "deck_size": 50 }
```

### `POST /srs/check` — production recall (no FSRS write)
Writes `kanji_recall_events` with `outcome` correct|wrong.
```jsonc
// req
{ "card_id":"crd_…","answer":"ろん","mode":"production|spoken" }
// 200
{ "correct":true,"normalized_answer":"ろん","expected":["ろん"],"primary_reading":"ろん" }
```

### `POST /srs/recall/skip` — could not guess (show answer)
Writes `kanji_recall_events` with `outcome` skipped.
```jsonc
// req
{ "card_id":"crd_…","reviewed_at":"…" }
// 204
```

### `GET /srs/due/personalized?limit=&session_goal=&smart=` — adaptive order
Same `DueResponse` as `/srs/due`, but ordered by the caller's recall history
(`kanji_recall_events`: recent wrong/skipped float up) + vocab overlap. `smart=llm` requests
LLM refinement (v2), else deterministic recall-weighted (v1). Header
`X-Due-Strategy: fsrs|personalized_v1|personalized_v2`. Falls back to FSRS order on any error
(still 200). Normative: [`32-kanji-due-personalization.md`](32-kanji-due-personalization.md).
```jsonc
// 200 — identical shape to /srs/due
{ "items":[ … ], "total_due":24, "deck_size":50 }
```

### `POST /srs/review` — extended fields
```jsonc
// req (additive)
{ "card_id":"crd_…","rating":3,"reviewed_at":"…","mode":"production",
  "production_answer":"ろん","production_correct":true,"elapsed_ms":4200 }
```

### `GET /kanji/suggest?q=&scope=deck|library&limit=` — reading autocomplete
```jsonc
{ "items":[ {"char":"本","reading":"ほん","match":"prefix","in_deck":true} ] }
```

### `GET /kanji/:char/strokes` — stroke-order data for the PWA writer
Served from our owned catalog (`kanji_strokes`), not the public CDN. On a miss the api fetches the
hanzi-writer CDN once, stores it (`source: "hanzi-writer"`), and serves it thereafter; glyphs the
CDN lacks (kokuji) are pre-seeded from KanjiVG (`source: "kanjivg"`). `404 not_found` when no
source has the glyph (client falls back to the static glyph). Shape is hanzi-writer's
(`strokes` = filled outline paths, `medians` = centerline points) in its ~1024 y-up box.
```jsonc
// 200 (illustrative values; real responses carry one SVG path and one median per stroke)
{ "char":"南","strokes":["M 100 100 …Z"],"medians":[[[100,100],[200,200]]],
  "rad_strokes":null,"source":"hanzi-writer" }
```
> Normative: [`45-kanji-stroke-catalog.md`](45-kanji-stroke-catalog.md).

### `GET /kanji/:char/speak?text=` — pronunciation (Google TTS Chirp 3 HD, `ja-JP-Chirp3-HD-Kore`)
Speaks **only** `text` (short kana, e.g. `ほん`) — not the full explain paragraph.
Returns `audio/mpeg`; header `X-Cache-Hit: 1|0`. Server GCS cache; the client keeps fetched
clips for the life of the study sheet.
The server strips dictionary notation before synthesis (`まる.い` → `まるい`, `ひと-` → `ひと`).
Text with nothing Japanese in it → `400 validation_error`, not synthesized, not metered
(spec 001, AC-001-14).

### Tutor engine and access (spec 004c)

`GET /me` gains two fields: `tutor_engine` (`"classic"` or `"live"` — the engine this user's next
tutor session runs on) and `tutor_session_secs` (their session length). The client uses them to
load the matching audio layer; the server decides again when the session opens.

```jsonc
// GET /admin/tutor-access?q=&limit=&offset=      (admin)
{ "live_enabled": true, "default_session_secs": 180,
  "items": [ { "user_id":"…", "email":"…", "display_name":"…",
               "tutor_engine":"classic", "tutor_session_secs": null } ] }
// PATCH /admin/users/:id/tutor-access            (admin) → the updated row
{ "tutor_engine":"live", "tutor_session_secs":300 }   // or { "clear_session_secs": true }
// 400 validation_error: engine not classic|live, or seconds outside 60–540 · 404: no quota row
```

`WS /tutor/session` speaks one of two frame sets. The server picks by engine and announces it in
`session_started.engine`; a `start` frame may carry `"engine":"classic"` to decline live, never
to obtain it. Classic frames: [`48`](48-realtime-tutor-websocket.md) §9. **Live frames:**

```jsonc
// client → server
{ "type":"start", "access_token":"…", "scenario_id":null, "lesson":null, "ui_lang":"en", "self_report":null }
<binary>                                          // mic: PCM16 mono 16 kHz, ~40 ms per frame, continuous
{ "type":"playback", "turn_id":"…", "played_ms":1840, "ended":false }  // after `interrupted`, and when a line finishes playing
{ "type":"mute", "on":true }   { "type":"hint" }   { "type":"end" }

// server → client
{ "type":"session_started", "session_id":"…", "engine":"live", "level":"beginner", "session_secs":180, "transcript":[] }
{ "type":"turn_state", "state":"listening" }      // listening | learner_speaking | pausing (learner stopped, tutor waiting) | thinking | speaking | check_in
{ "type":"stt_partial", "text":"こんにちは" }        // the learner's words — arrives once their turn closes
{ "type":"learner_final", "turn_id":"…", "text":"こんにちは", "furigana":"こんにちは" }
{ "type":"audio_start", "turn_id":"…" }
<binary>                                          // tutor: PCM16 mono 24 kHz of that line
{ "type":"tutor_caption", "turn_id":"…", "delta":"はい。", "is_final":false }
{ "type":"audio_end", "turn_id":"…" }
{ "type":"tutor_caption", "turn_id":"…", "delta":"", "text":"はい。げんきですか。", "is_final":true }
{ "type":"interrupted" }                          // the learner spoke over the tutor → clear playback, send `playback`
{ "type":"tutor_meta", "turn_id":"…", "reply_romaji":"hai. genki desu ka.", "reply_en":"Yes. How are you?" }
{ "type":"learner_meta", "turn_id":"…", "romaji":"konnichiwa", "en":"Hello" }
// correction, scaffold, quota, quota_exceeded, recap: as in doc 48 §9
{ "type":"session_end", "reason":"user" }         // user | time | idle | quota | error
{ "type":"error", "code":"live_unavailable" }     // the Live API could not be reached; retry with engine:"classic"
```

### `GET /ime/candidates?q=` — typing-bar candidates (spec 003)
Kanji/katakana words from the shared library (`vocab`, `kanji`) that the kana at the end of a
lesson answer field can stand for. DB-only: no model, not metered. `q` is 1–24 characters.
```jsonc
// 200 — longest match first, then completions of q; at most 8
{ "items": [ { "surface":"学生", "reading":"がくせい", "replace":4 } ] }
```
`replace` = how many trailing characters of `q` the surface replaces. The katakana spelling is
computed on the client and is not in this response.

### `POST /kanji/:char/explain` — grounded LLM explanation
```jsonc
// req — ui_lang is exactly "id" or "en"; anything else → 400 validation_error
{ "ui_lang":"id|en" }
// 200 — reading_hint, speak_text and strokes are built by the server from the kanji row,
//       never written by the model (spec 001). speak_text = the card's primary reading.
{ "char":"論","reading_hint":"音 ロン","speak_text":"ろん","speak_label":null,
  "headline":"📖 Theory","meaning_summary":"…","mnemonic":"…","reading_guide":"…",
  "sample_words":[ {"surface":"論文","reading":"ろんぶん","romaji":"ronbun","gloss":"thesis","icon":"📘"} ],
  "sample_sentences":[ {"ja":"体を大切にしてください","furigana":"からだをたいせつにしてください",
    "romaji":"Karada o taisetsu ni shite kudasai","gloss":"Please take care of your body","icon":"💬"} ],
  "explanation":"…","usage_notes":"…",
  "examples":[…],"grounded":true,"sources":[{"file_name":"…","lesson":47}],
  "prompt_version":"kanji_explain_v5","cached":false }
```
`503 service_unavailable` when the model is rate-limited **or** when the lesson failed the
server's checks twice (wrong or mixed language, missing sections, no usable examples). A failed
lesson is never cached; the client shows an error with Retry (spec 001, AC-001-1, AC-001-9).
Token-metered; cached by `(char, ui_lang)`. Use `speak_text` for `/speak`. `romaji` on each
sample is **server-authored, spaced word-by-word** (client renders verbatim,
[`31` §7.5](31-kanji-rich-review.md)).

### `GET /reader/passages/:id?furigana=smart` — F8
`furigana` ∈ `off|all|smart`. `smart` uses caller's retention to decide ruby.
```jsonc
{ "id":"psg_…","lesson":46,"title":"…",
  "tokens":[ {"surface":"論文","reading":"ろんぶん","show_ruby":true,"vocab_id":"voc_…"} ] }
```

### `GET /reader/define?surface=論文&lesson=46` — F8
```jsonc
{ "surface":"論文","reading":"ろんぶん","gloss_id":"…","gloss_en":"…","mnemonic":"…",
  "source":{ "file_name":"…","page":305,"lesson":46 },"addable":true }
```

---

## 8. Library & Admin

### `POST /library/uploads` — F11 (admin) multipart
Returns the registered source + kicks the ingest job.
```jsonc
// 202
{ "source_id":"src_…","file_name":"Minna_Bab46.pdf","status":"pending" }
```

### `GET /library/sources`
```jsonc
{ "items":[ {"id":"src_…","file_name":"…","lesson":46,"visibility":"shared",
            "status":"ready","pages":40,"ingested_at":"…"} ], "next_cursor":null }
```

### `GET /admin/usage?from=&to=` — F13 (admin)
```jsonc
{ "ceiling_usd": 200,
  "users":[ {"user_id":"usr_…","email":"…","audio_seconds":5400,
             "tokens_in":1.2e6,"tokens_out":3.4e5,"est_cost_usd":7.8} ],
  "totals":{ "est_cost_usd": 71.2 } }
```

### `PATCH /admin/users/:id/quota` — F13 (admin)
```jsonc
// req (any subset)
{ "daily_audio_limit_seconds":600,"daily_token_limit":200000,"enabled":true }
// 200 → updated quota object
```

### `GET /dashboard` — F13 (learner)
```jsonc
{ "due_today":24,"reviewed_today":40,"retention_pct":0.91,
  "kanji_known":182,"kanji_total":300,"grammar_mastered":18,
  "voice_minutes_week":36,"error_themes":[ {"theme":"て-form","count":7} ] }
```

---

## 8b. Lessons (exercise bank) — F15

> Full specs: model [`38`](38-learning-content-model.md) · generation [`39`](39-content-generation-pipeline.md)
> · merge-back [`40`](40-content-merge-back-and-chapter-read.md) · review [`41`](41-content-review-and-improvement.md)
> · delivery [`42`](42-lessons-delivery-api.md). The bank is **shared + pre-generated**; the learner
> path is **chapters only** (no level/JLPT field). `ExerciseOut` **never** includes `grading`,
> `evidence_chunk_ids`, or internal `source_id` provenance.

**Learner**
```jsonc
// GET /lessons/path?lang=id
{ "chapters": [ { "chapter_id":"uuid","chapter_no":2,"title_id":"Bab 2 — Ini apa?",
                  "title_en":"Lesson 2 — What is this?","order_index":2,"total":22,"completed":7,
                  "parts_total":3,"completed_parts":1,"state":"active","xp":40 } ] }

// GET /lessons/chapters/{chapter_id}?lang=id&part=0
//   part = 0-based part index within the chapter (not page size)
{ "session": { "id":"uuid","chapter_id":"uuid","part_index":0,"parts_total":3,"completed":0,"total":10 },
  "exercises": [ /* ExerciseOut: { id, type, skill, content (NO answers), audio_asset_ids } */ ] }

// POST /lessons/exercises/{id}/answer
// req  { "session_id":"uuid","answer":<type-specific>,"lang":"id","elapsed_ms":4200,"spoken_text":null }
// 200  { "correct":true,"expected":<revealed>,"explanation_id":"…","explanation_en":"…",
//        "explanation_romaji":"…","meaning_id":"…","meaning_en":"…","ja":"…","romaji":"…",
//        "source":{ "source_id":"uuid","file_name":"…","page":17 } }

// POST /lessons/exercises/{id}/explain  → { "body":"…","body_romaji":"…","cached":true }
//   LLM on cache miss only — **quota metering not wired yet** (doc 42)
// POST /lessons/exercises/{id}/feedback   { "vote":"down","reason":"wrong_answer","comment":"" }  → 202
//   ↑ a 'down' report is QUEUED status=pending; it does NOT change content until an admin validates it.
//     'up' is informational. Response: { "status":"pending" }.
// GET  /lessons/audio/{asset_id}          → audio/mpeg (or 302 signed GCS), X-Tts-Cache: hit|miss
// GET  /lessons/tts?text=…                 → audio/mpeg, on-demand Google TTS, `ja-JP-Chirp3-HD-Kore` (cached by hash), X-Cache-Hit

// GET /sources/{source_id}/markdown?lang=id&page_from=&page_to=   → reader/merge-back (doc 40)
// GET /chapters/{lesson}/markdown?lang=id                         → stitched chapter doc (Bab integer, not chapter UUID)
```

**Admin — content studio** (role=admin; generation/improve are token-metered)
```jsonc
// Chapters
// POST /admin/chapters                                  { level, chapter_no, title_id, source_id }
// GET  /admin/chapters                                  → list
// GET  /admin/chapters/{id}                             → detail
// POST /admin/chapters/{id}/autofill-title-en           → LLM title_en from title_id
// POST /admin/chapters/{id}/publish | /unpublish        → requires ≥1 active exercise
// POST /admin/chapters/{id}/generate
//   { counts_by_type:{mcq:8,match_pairs:4,...}, langs:["id"], audio:false, level:"N5", mode:"topup" }
//   → 200 GenerationRunOut (sync inline run today; not 202 poll-only)
// POST /admin/chapters/{id}/backfill-evidence           → { scanned, updated, skipped, failed }
// GET  /admin/chapters/{id}/exercises?status=&type=&limit=&offset=   → offset pagination + total
// GET  /admin/chapters/{id}/material                    → merged markdown preview
// GET  /admin/chapters/{id}/runs                        → generation run history
// GET  /admin/generation-runs/{run_id}                  → { status, totals:{created,skipped,...} }

// Feedback + improve (doc 41)
// GET  /admin/feedback?status=pending&chapter_id=&reason=   → learner-report validation queue
// POST /admin/feedback/{id}/validate   { valid:true|false, note }   → validated (flags item) | rejected
// POST /admin/feedback/{id}/resolve                          → close when fix already shipped
// POST /admin/exercises/{id}/improve    { instruction, regenerate:["content","grading","explanation"] }
//   → RevisionOut status=proposed (only when exercise.status=flagged)
// GET  /admin/exercises/{id}/revisions                     → list proposed/applied/rejected
// POST /admin/exercises/revisions/{id}/approve | /reject    → apply or discard proposal
// GET  /admin/exercises/{id}/evidence                      → evidence chunk snippets for review

// Sources + uploads
// POST /admin/uploads  (multipart)                         → staged original
// GET  /admin/uploads                                      → list staged
// POST /admin/uploads/{id}/process                         → slice → ingest
// GET  /admin/sources · GET /admin/sources/{id}
// POST /admin/sources/{id}/reingest · GET .../signed-url
// POST /admin/sources/{source_id}/payload                  → backfill lesson/jlpt on chunks + source row

// NOT IMPLEMENTED (deferred — do not call from FE):
// GET  /admin/exercises?status=flagged  (global list — use feedback queue or chapter exercises filter)
// PATCH /admin/exercises/{id}           (manual edit — use improve → approve)
// POST /admin/exercises/{id}/archive · POST .../revert · POST /admin/audio-assets/{id}/resynth
```

**Admin — uploads/slicing, users, allowlist** (role=admin; full list in [`15`](15-rest-library-admin-dashboard.md) §2b, [`18`](18-ingestion-overview-and-job.md) §7)
```jsonc
// POST /admin/uploads  (multipart, once)                → { upload_id, file_name, page_count }
// POST /admin/uploads/{id}/process
//   { slices:[ { page_from, page_to, chapter_no, title_id, level, lang, visibility } ] }  // → one source/chapter per slice
//   | { reference:true }                                                                   // → ingest whole file, no chapter, no generation
// GET  /admin/users  ·  PATCH /admin/users/{id}  (role: "admin"|"learner", display_name, ui_lang)
// POST /admin/users/{id}/deactivate | /reactivate   ·  DELETE /admin/users/{id}            // deactivate = is_active=false (preferred)
// GET/POST/DELETE /admin/allowlist                                                          // {email, role}
// GET /admin/sources · DELETE /admin/sources/{id} · POST /admin/sources/{id}/reingest
// (deferred) /admin/plans, /admin/users/{id}/subscription — subscription packaging, doc 44
```

| Route | Metered |
|-------|---------|
| `GET /lessons/*` (path, chapter), `*/answer`, `*/feedback`, `*/markdown` | no (DB/STT only) |
| `POST /lessons/exercises/:id/explain` | tokens **on cache miss only** (metering TBD) |
| `GET /lessons/tts` | audio (Google TTS Chirp 3 HD; cache hit → free) |
| `POST /admin/chapters/:id/generate` | tokens (`operation=content_generation`) |
| `POST /admin/exercises/:id/improve` | tokens (`operation=exercise_improve`) |
| Ingest job completion | tokens (`operation=material_ingest`) |

---

## 8c. Exam practice (spec 005)

Gated: every `/exam/*` route answers **403 `exam_not_enabled`** unless the caller is an admin or
has `quotas.exam_access`. This is the only area allowed to say "JLPT N5" (constitution P12
exception, [spec 005](../../docs/specs/005-exam-practice/spec.md)). Answer keys and explanations are
**never** in a payload before the item is answered (practice) or the session is submitted.

```jsonc
// GET /admin/exam-access?q=&limit=&offset=          (admin)
{ "migrated": true,
  "items": [ { "user_id":"…", "email":"…", "display_name":"…", "role":"learner", "exam_access": false } ] }
// PATCH /admin/users/:id/exam-access                 (admin) → the updated row
{ "exam_access": true }
// 404 not_found: no quota row · 409 conflict: migration 0062 not applied
```

**Sections and mondai.** Section 1 `moji` 言語知識（文字・語彙） 20 min · section 2 `bunpou`
言語知識（文法）・読解 40 min · section 3 `choukai` 聴解 30 min. Mondai ids: `moji_1`…`moji_4`,
`bunpou_1`…`bunpou_3`, `dokkai_4`…`dokkai_6` (in section 2), `choukai_1`…`choukai_4`.

```jsonc
// POST /exam/sessions → 201 ExamSession
{ "mode": "simulation" }                       // full exam, three timed sections in order
{ "mode": "practice", "scope": "moji" }        // scope: moji | bunpou | choukai | <mondai id> | review

// ExamSession (also GET /exam/sessions/:id, which first closes expired sections and, when every
// section is closed, submits)
{
  "id": "…", "mode": "simulation", "scope": null, "status": "open",   // open | submitted
  "set_version": "n5-a-1", "created_at": "…", "submitted_at": null, "server_now": "…",
  "sections": [
    { "n": 1, "id": "moji", "title": "言語知識（文字・語彙）", "minutes": 20,
      "state": "open", "deadline": "…", "closed_at": null }             // pending | open | closed
  ],                                            // practice: one section, minutes and deadline null
  "shortfall": [ { "mondai": "moji_3", "wanted": 6, "served": 4 } ],
  "items": [
    { "index": 0, "section": 1, "mondai": "moji_1", "mondai_title": "もんだい1", "kind": "漢字読み",
      "instruction": "＿＿＿の ことばは ひらがなで どう かきますか。",
      "prompt": "あしたは [[火曜日]]です。",        // [[…]] = underlined part; may be null
      "passage": null, "group": null,             // reading text; items with the same group share one passage
      "table": null,                              // 情報検索: { "headers": ["…"], "rows": [["…"]] } (plain text cells, never HTML)
      "build": null,                              // 文の組み立て: { "pre": "あの", "post": "人は…", "star": 2 } — 4 slots, ★ at `star`
      "options": ["かようび", "…"],                // null when the options are audio-only (choukai_3, choukai_4)
      "option_count": 4,
      "audio": null,                              // choukai: { "lines": 7, "transcript": [ { "speaker": "F", "text": "…" } ] }
      "choice": null,                             // the learner's saved choice, for resume
      "feedback": null }                          // practice, once answered: ItemFeedback
  ],
  "result": null                                  // ExamResult once submitted
}

// GET /exam/sessions?limit=10 → { "items": [ { "id", "mode", "scope", "status", "created_at",
//                                               "submitted_at", "scores": Scores | null } ] }

// PUT /exam/sessions/:id/answers
{ "index": 3, "choice": 1 }                       // choice null clears the answer
// → { "saved": true, "feedback": null }          // simulation
// → { "saved": true, "feedback": ItemFeedback }  // practice
// ItemFeedback = { "correct": false, "answer": 2, "options": ["…"],
//   "explanation": "…",                // Indonesian      } the client shows the one matching the
//   "explanation_en": "…",             // English         } app language (AC-005-14); null en only
//   "reading": ItemReading | null }    // for an old session copy the bank can no longer complete
// ItemReading (AC-005-15), never sent before the item is answered or the session submitted:
// { "prompt": JaText | null, "sentence": JaText | null,   // sentence = the complete correct sentence
//   "passage": JaText | null, "ask": JaText | null,        //   of an item with a blank or ★ pieces
//   "options": [JaText | null],                             // null only in old copies (see below)
//   "script": [JaText] | null }                             // one per transcript line
// JaText = { "ruby": "あしたは [[{火曜日|かようび}]]です。", "romaji": "ashita wa kayoubi desu.",
//            "meaning_id": "Besok hari Selasa." | null,      // AC-005-17: the translation, one line
//            "meaning_en": "Tomorrow is Tuesday." | null }   //   per line of ruby; null for fragments
// On a choice of 漢字読み, 表記, 文法 もんだい1 and 文章の文法 the meaning is a note (AC-005-19), and
// it may carry {kanji|kana} markup:
//   { "ruby": "ごぜん", "romaji": "gozen", "meaning_id": "Bacaan kata lain: {午前|ごぜん} = pagi", … }
//   { "ruby": "体み", "romaji": null,                    // a look-alike: no reading, it is not a word
//     "meaning_id": "Bukan kata: 体 (タイ・からだ) = tubuh, mirip 休.", … }
//   { "ruby": "に", "romaji": "ni", "meaning_id": "waktu tertentu, tujuan, tempat berada, penerima", … }
// A stored session copy shows the bank's current ItemReading and explanations whenever the bank's
// item with the same id shows the same text (AC-005-16, 18), or a curated item's earlier text
// before a correction; then the question line stays as it was shown (AC-005-20).
//   ruby: the shown text with {kanji|kana} readings over kanji runs ([[…]] kept); romaji may be null.
//   Explanations use the same {kanji|kana} markup.
// 409 section_closed: the item's section is closed or past its deadline + 30 s
// 409 session_submitted · 400 validation_error: index or choice out of range

// POST /exam/sessions/:id/sections/:n/close → ExamSession   (closing the last section submits)
// POST /exam/sessions/:id/sections/:n/open  → ExamSession   (starts section n, which must follow a
//                                                            closed one: its deadline = now + its minutes)
// A section closes by hand or when its deadline + 30 s passes; the next one stays "pending" until
// the learner opens it, so a break between sections does not use exam time.
// POST /exam/sessions/:id/submit            → ExamSession with "result"

// ExamResult
{ "scores": {
    "language":  { "score": 84,  "max": 120, "pass_mark": 38, "passed": true },  // null when not covered (practice)
    "listening": { "score": 40,  "max": 60,  "pass_mark": 19, "passed": true },
    "total":     { "score": 124, "max": 180, "pass_mark": 80, "passed": true } }, // null unless both are covered
  "passed": true,                                 // null unless total is covered
  "by_mondai": [ { "mondai": "moji_1", "title": "もんだい1 漢字読み", "correct": 5, "total": 7 } ],
  "weakest": [ "bunpou_2", "choukai_1", "moji_2" ],   // up to three, lowest accuracy first
  "items": [ { "index": 0, "choice": 1, "answer": 0, "correct": false, "explanation": "…",
               "explanation_en": "…", "options": ["…"] } ] }   // readings: items[].feedback.reading

// GET /exam/sessions/:id/items/:index/audio/:line → audio/mpeg   (choukai line; metered audio)
// 404 not_found: no such line · 503 service_unavailable: TTS off → the client shows the transcript

// GET /exam/prediction
{ "min_items": 15,
  "answered": { "language": 120, "listening": 48 },
  "language":  { "estimate": 82, "low": 74, "high": 90, "max": 120, "pass_mark": 38 },  // null = not enough data
  "listening": { "estimate": 41, "low": 35, "high": 47, "max": 60, "pass_mark": 19 },
  "total":     { "estimate": 123, "low": 112, "high": 134, "max": 180, "pass_mark": 80 },
  "pass_likelihood": 0.93 }                       // null unless both sections have enough data

// GET /exam/review → items whose latest graded answer is wrong or blank
{ "items": [ { "item_id": "…", "mondai": "bunpou_1", "kind": "文法形式", "prompt": "…", "build": null,
               "passage": null, "table": null, "audio": null,
               "options": ["…"], "answer": 0, "explanation": "…", "explanation_en": "…",
               "reading": ItemReading | null, "last_choice": 2, "missed_at": "…" } ] }
```

---

## 9. Shared type seeds (TypeScript)

> Canonical types live in `frontend/src/shared/api/types.ts`, generated/derived from this
> contract. Seeds (the client maps `snake_case`→`camelCase` at the edge, ADR-006):

```ts
export type Role = "admin" | "learner";   // 'learner' renamed from 'tester' (FE 34 §7, doc 12 §4b.4)
export type UiLang = "id" | "en";
export type CardType = "kanji" | "vocab" | "grammar" | "production";
export type FuriganaMode = "off" | "all" | "smart";
export type Rating = 1 | 2 | 3 | 4;            // FSRS: again|hard|good|easy

export interface Citation { source_id: string; file_name: string; page: number; lesson: number | null; }
export interface ApiError { error: { code: string; message: string; details?: unknown; request_id: string } }
```

---

## 10. Coverage matrix (endpoint → feature/story)

| Endpoint | Feature | Story |
|----------|---------|-------|
| `/auth/*`, `/me` | F9 | 0-1 |
| quota headers + 429 | F10 | 0-2 |
| `/library/*` | F11 | 0-3 |
| `WS /speaking/session` | F1, F5 | 1-1, 2-3 |
| `/speaking/sessions/:id/cards` | F2 | 1-3 |
| `WS /translator/session` | F14 | 6-1 |
| `/srs/*`, `/kanji/:char` | F3, F4, F5 | 2-1..2-4 |
| `/grammar/*` | F6 | 3-1, 3-2 |
| `/tutor/ask` | F7 | 3-3 |
| `/lessons/*`, `/admin/chapters/*`, `/admin/exercises/*` | F15 | — |
| `/reader/*` | F8 | 4-1, 4-2 |
| `/admin/*`, `/dashboard` | F13 | 5-1, 5-2 |

> Backend implements this in [`14`](14-rest-srs-reader.md)–[`15`](15-rest-library-admin-dashboard.md) +
> [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md); frontend consumes it in
> [`frontend/03-state-and-api-client.md`](../../frontend/docs/05-api-client-and-types.md).
> Next: [`05-security-auth-quota.md`](12-security-and-quota.md).
