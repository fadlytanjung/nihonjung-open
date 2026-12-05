# frontend/35 — Feature: AI Tutor (realtime, subtitle UI) — F1

> The learner taps **start**, and talks to a Japanese tutor like talking to a friend — open-mic,
> low-latency, **interruptible**. There is almost no chrome: the screen is a **movie-subtitle /
> typing transcript** that types the tutor's words out in sync with its voice, shows the learner's
> own line, and surfaces *"if you want to say X → say Y"* hints as chips. Route `/tutor`; slice
> `features/tutor`. Backend: realtime agent + WS
> ([`backend/docs/47`](../../backend/docs/47-realtime-tutor-agent.md),
> [`48`](../../backend/docs/48-realtime-tutor-websocket.md)); contract
> [`10`](../../backend/docs/10-api-contract.md) §6.7.
>
> **Engine note:** this is the adopted **F1 AI Tutor** UI (our own agent + Google STT/TTS, ADR-019),
> **superseding** the Gemini-Live speaking screen (`12-feature-speaking.md`, removed).
> Online-only, like all voice features (ADR-F4). **Never shows a JLPT level** (root `CLAUDE.md`).

---

> **Two screens since spec 004c (2026-11-16).** `TutorPage` picks by `/me.tutor_engine`:
> `TutorClassicPage` (this document — tap-to-talk) for everyone, `TutorLivePage` for learners an
> admin has activated. The live page keeps the single-turn stage, the chips, the countdown and the
> recap, and replaces the mic dock with an open-mic dock: the learner's live caption, a state line
> ("Listening — just talk" / "I hear you…" / "Speaking — you can interrupt"), a mute button and the
> hint button. Audio: `shared/audio/duplex.ts` (one capture per session; PCM player through an
> `<audio>` element so the browser's echo canceller sees it). State: `features/tutor/model/liveState.ts`
> (a tested reducer); wiring: `hooks/useTutorLiveSession.ts`. Spec:
> [`004c`](../../docs/specs/004c-tutor-live-engine/spec.md).

## 1. Screen

> **Refactor (2026-06-17, after testing).** Earlier builds showed the whole conversation as a
> **scrollable chat**; in practice scrolling/selecting it to copy left long idle gaps (a factor in
> the "stuck" saga) and added clutter to a live voice turn. The screen is now **single-turn**
> (Duolingo "video-call" style): only the **latest tutor line** is on stage — big, with romaji +
> English — plus the current correction/scaffold. History isn't shown live; it's in the recap and
> the persisted transcript. Think of sitting across from one teacher, not scrolling a transcript.

Mobile-first, centered `max-w-[480px]` on desktop.

```
┌───────────────────────────────┐
│  ⏱ 2:08            End         │   compact header: 3-min countdown · end
├───────────────────────────────┤
│   (correction card, if any)     │   stays until the learner's next utterance
│                                 │
│           Tutor                 │   ← the STAGE: only the latest tutor line, centered
│       こんばんは！               │   big JA
│        konbanwa!                │   romaji (server-authored)
│       Good evening!             │   English (reply_en)
│   💡 want "good evening"? →      │   scaffold chip (if any)
│      こんばんは (konbanwa)        │
├───────────────────────────────┤
│   Answer in Japanese — if stuck,│   ← tap-to-talk dock
│   say it in English.            │
│            (  🎤  )             │   MicButton: tap to record, tap again to stop
│   💡 Don't know what to say? ▸  │   → requestHint (un-capped encouragement)
└───────────────────────────────┘
```

**Tap-to-talk (doc 48 §2):** the mic opens **only while the learner is recording** — tap the
MicButton to speak, tap again (or pause → VAD) to stop. **No always-on "listening" UI** — the live
STT partial shows only while recording (above the mic) — and rarely at all, since Google's Chirp
streaming sends no interim results (the `learner_final` is the caption; never rely on `stt_partial`) —
and the header shows a **3-min session
countdown** (mm:ss, from `session_started.session_secs`; amber in the last 30 s). The countdown
bounds the whole conversation — when it hits 0:00 the server ends the session (`session_end`
reason `"time"`) so an idle, metered socket never stays open; it is **separate** from progress/XP
(driven by real STT/TTS audio, doc 48 §5.2/§7). The mic is closed during the tutor's reply, so it never records its own voice; the button
is disabled unless it's the learner's turn. **romaji + English** helpers sit under every line —
**server-authored** for both tutor (`reply_romaji`/`reply_en`) AND learner (`learner_meta`, the
"Did you mean" line); the client never guesses romaji (wanakana can't read kanji). The tutor also
*speaks* its advice ("good evening は『こんばんは』ですよ"). At session end the conversation is **saved**
(`sessions.transcript`) and the recap shows how long it lasted.

### 1.1 Entry & onboarding — pick a way to talk (materials optional)

Tapping **AI Tutor** opens a light entry sheet, not a settings form. Materials are **optional**
(backend doc 47 §5.1) — the fastest path is just "Free talk".

```
┌───────────────────────────────┐
│      Talk with your             │
│     Japanese companion          │
│                                 │
│  ▸ 💬 Free talk                 │   no topic — just chat (default, 1 tap)
│  ▸ 🛒 Roleplay…                 │   combini · self-intro · restaurant · directions…
│  ▸ 📖 Practice a lesson…        │   shown only if the learner has chapters
│                                 │
│  How much Japanese do you know? │   ← optional, first run only
│   (  new  ·  some  ·  comfy  )  │   self-select → seeds level; skippable
│                                 │
│          ( Start ▶ )            │
└───────────────────────────────┘
```

- **One-tap default.** "Free talk" needs no scenario and no lesson (`scenario_id:null`,
  `lesson:null`). "Roleplay" reveals a scenario list; "Practice a lesson" reveals the learner's
  chapters (hidden entirely if they have none).
- **Capability self-select is optional + first-run-only.** *new / some / comfy* maps to
  `self_report: "beginner"|"developing"|"confident"` on the `start` frame; skipping it lets the
  backend cold-start from profile + the first turns (doc 47 §4.1). It is **never** phrased as a
  level or JLPT — only "how much Japanese do you know?".
- **Mic permission is requested on Start**, with a friendly pre-prompt (§8) — not before.

### 1.2 How the UI shows it's adapting (without ever naming a level)

The tutor quietly matches the learner; the UI reflects that **only** through felt cues, never a
band name (root + frontend `CLAUDE.md` no-JLPT rule):

- On a committed pace change the server sends a `pace` frame (`slower`/`faster`, **no level
  string** — doc 48 §9); the FE shows a soft, auto-dismissing toast: *"Slowing down a touch 🐢"* /
  *"Picking up the pace ⚡"*.
- Romaji ruby is on for `beginner` and **fades as the learner grows** — a wordless signal the
  tutor trusts them more.
- The header shows the scenario + a tiny "matching your pace" dot — **never** "N5 / beginner".

---

## 2. Slice

As built (post-refactor):

```
features/tutor/
├── TutorPage.tsx                 # route: TutorEntry → mic permission → session → countdown header + LatestTurn + mic dock
├── audio/
│   └── queuePlayer.ts            # gapless ordered MP3 player + flush() (the barge-in primitive)
├── components/
│   ├── TutorEntry.tsx            # §1.1 entry sheet: free talk / roleplay + capability self-select
│   ├── LatestTurn.tsx            # the stage: ONLY the latest tutor line (JA + romaji + English) + correction/scaffold (no scroll)
│   ├── MicButton.tsx             # tap-to-talk: tap to record, tap again to stop; disabled off-turn
│   ├── Chips.tsx                 # ScaffoldChip · CorrectionToast (gentle recast) · PaceToast (felt cue, no level name)
│   └── RecapSheet.tsx            # end-of-session evaluation: wins + improve + top corrections + one tip
├── hooks/
│   └── useTutorSession.ts        # WS + tap-to-talk mic (recording/toggleRecording) + queue player + pace; requestHint/reset/end
└── model/
    └── types.ts                  # camelCase view models (EntryChoice, Turn{+romaji,replyEn}, Scaffold, Correction, Pace, Recap)
```

Composes shared infra: `shared/api/tutorWs.ts` (typed WS client), `shared/audio/pcmStream.ts`
(16 kHz PCM worklet — opened only while recording), `shared/lib/romaji.ts` (wanakana fallback for
learner lines), `shared/ui/{Button3D,Sheet,Button}`, i18n (`tutor.*`).

> **Tap-to-talk (the fix):** the mic opens only on a tap and closes on `learner_final`/`commit`, so
> the always-on listener can't record the tutor's own reply. Romaji + English under each tutor line
> come from the server (`reply_romaji`/`reply_en`); learner-line romaji uses wanakana.
>
> **Not built (deferred):** `useBargeIn` local VAD; furigana ruby (JA + romaji only); the **mascot +
> scene illustration** for the single-turn stage (the Duolingo-style art — needs assets; the stage is
> functional but text-only for now); a `GenkiMeter`; "Practice a lesson" entry + `GET /tutor/scenarios`
> fetch (4 scenarios hardcoded); scaffold tap-to-replay.

---

## 3. Session hook

`useTutorSession` is the orchestrator — it owns the WS, mic, playback queue, and the barge-in
wiring. Captions stream in as deltas; the typing effect is just rendering the accumulating string.

```ts
// features/tutor/hooks/useTutorSession.ts
type Status = "idle"|"connecting"|"listening"|"thinking"|"speaking"|"blocked"|"recap";

type SelfReport = "beginner"|"developing"|"confident";

export function useTutorSession(opts: { scenarioId: string | null; lesson?: number; uiLang: "id"|"en"; selfReport?: SelfReport | null }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [live, setLive] = useState<{ turnId: string; text: string } | null>(null); // typing caption
  const [partial, setPartial] = useState("");                 // interim learner STT
  const [scaffold, setScaffold] = useState<Scaffold | null>(null);
  const [status, setStatus] = useState<Status>("idle");
  const [remaining, setRemaining] = useState<number | null>(null);
  const [recap, setRecap] = useState<Recap | null>(null);
  const [pace, setPace] = useState<Pace | null>(null);        // §1.2 felt cue → PaceToast (auto-dismiss)

  const play = useRef(createPlayer());                        // gapless TTS scheduler
  const stopMic = useRef<() => void>();
  const ws = useTutorWs({
    onAudio: (buf) => play.current.enqueue(buf),              // binary TTS clauses, in order
    onMessage: (m) => {
      switch (m.type) {
        case "session_started": setStatus("listening"); break;
        case "stt_partial":     setPartial(m.text); break;
        case "learner_final":   setTurns(t => [...t, learnerTurn(m)]); setPartial(""); setStatus("thinking"); break;
        case "tutor_caption":
          if (!m.is_final) { setStatus("speaking"); setLive(l => ({ turnId: m.turn_id, text: (l?.text ?? "") + m.delta })); }
          else { setTurns(t => [...t, tutorTurn(m)]); setLive(null); }
          break;
        case "scaffold":   setScaffold(toScaffold(m)); break;
        case "correction": pushCorrection(toCorrection(m)); break;   // → CorrectionToast
        case "barge_in":   play.current.flush(); setLive(null); setStatus("listening"); break; // STOP audio now
        case "audio_end":  setStatus("listening"); break;   // tap-to-record flushes residual audio first
        case "pace":       setPace(m.direction); break;       // §1.2 "slower"/"faster" — felt cue only, NO level name
        case "quota":      setRemaining(m.remaining_audio_seconds); break;
        case "recap":      setRecap(toRecap(m)); setStatus("recap"); break;
        case "session_end": stopMic.current?.(); break;
        case "error":      if (m.code === "quota_exceeded") setStatus("blocked"); break;
      }
    },
  });

  const start = useCallback(async () => {
    setStatus("connecting");
    ws.start({ scenarioId: opts.scenarioId, lesson: opts.lesson, uiLang: opts.uiLang,
               mode: "open_mic", selfReport: opts.selfReport ?? null });  // scenarioId null → free talk
    stopMic.current = await startMic(ws.sendBinary);          // continuous PCM → ws
  }, [opts, ws]);

  useBargeIn({                                                // local VAD: cut the tutor fast
    active: status === "speaking",
    onSpeech: () => { ws.send({ type: "barge_in" }); play.current.flush(); setLive(null); },
  });

  const end = useCallback(() => ws.send({ type: "end" }), [ws]);
  return { turns, live, partial, scaffold, status, remaining, recap, pace, start, end };
}
```

Key behaviors:

- **Typing caption = accumulating deltas.** `tutor_caption.delta` chunks append to `live.text`;
  the caret/typing feel is CSS, synced to audio because deltas arrive as clauses are spoken.
- **Barge-in is instant + double-sourced.** `useBargeIn` (local VAD) flushes playback *and* tells
  the server; the server's own `barge_in` frame also flushes. Whichever lands first stops the
  voice — the learner never has to wait for the tutor to finish.
- **No auto-reconnect** (ADR voice sessions short-lived); on `error`/drop the hook exposes a
  "reconnect" affordance. Resume passes the prior `session_id`.

---

## 4. Components that matter

**SubtitleStage** — the movie-subtitle centerpiece. Big tutor caption with a typing caret, the
interim learner `partial` greyed below, furigana ruby on Japanese.

```tsx
export function SubtitleStage({ live, partial, status }: SubtitleStageProps) {
  return (
    <section className="grid gap-3 place-items-center text-center" aria-live="polite">
      <p className="text-2xl leading-relaxed" lang="ja">
        <Furigana text={live?.text ?? ""} />
        {status === "speaking" && <Caret />}      {/* CSS blink; hidden for reduced-motion */}
      </p>
      {partial && <p className="text-base text-muted" lang="ja">{partial}…</p>}
      <p className="text-sm text-muted">{statusCaption(status)}</p>   {/* dock caption, not a separate orb */}
    </section>
  );
}
```

**ScaffoldChip** — the product's signature *"if you wanna say X → say Y"* moment. Rendered as a
distinct, tappable hint (tap = replay the Japanese audio); **never** spoken over the tutor.

```tsx
export function ScaffoldChip({ s, onReplay }: { s: Scaffold; onReplay: () => void }) {
  return (
    <button className="chip chip--hint" onClick={onReplay}
            aria-label={`Say "${s.want}" in Japanese: ${s.romaji}`}>
      💡 {t("tutor.want", { phrase: s.want })}
      <span lang="ja"> → <Furigana text={s.sayJa} /></span>
      <em className="text-muted">{s.romaji}</em>
    </button>
  );
}
```

**Status** is conveyed by the mic dock caption (`listening` → "your turn", `thinking`/`speaking` →
status line) + an `aria-live` announcement, not a separate orb. **CorrectionToast** shows a
gentle recast — no red, no "wrong", just `original → fixed` with a one-line note. It **stays up
until the learner's next utterance** (cleared on `learner_final`), so they can read it while
forming their reply — it does not vanish on a timer. (PaceToast still auto-dismisses.) **RecapSheet** is the end-of-session **evaluation**: `wins` (✅), `improve`
(🎯 what to work on, grounded in the recurring correction themes), top `corrections`, and one
`tip` to try next time — encouraging, never a grade.

---

## 5. Audio: continuous mic + gapless playback + barge-in

- **Mic:** `startMic` (shared) streams 16 kHz mono PCM16 from an AudioWorklet, continuously, for
  the whole session — not tap-to-talk. `echoCancellation` + `noiseSuppression` on so the tutor's
  own voice doesn't false-trigger barge-in.
- **Playback:** `createPlayer().enqueue(buf)` schedules each TTS clause **gaplessly** (cursor
  tracking) so the tutor sounds continuous even though audio arrives clause-by-clause.
  `flush()` instantly drops queued + playing audio — the barge-in primitive.
- **`useBargeIn`:** a lightweight local energy/VAD over the mic stream; while `status==="speaking"`
  a speech onset fires `onSpeech` → flush playback + send `barge_in`. This is what makes
  interrupting feel immediate (no server round-trip needed to stop the voice).
- **Cleanup:** on unmount/end, stop mic tracks + close AudioContexts (mic indicator off — privacy
  + a11y).

> Felt latency target (Singapore + streaming): end-of-speech → tutor voice **conversational**
> (< ~1s); barge-in → silence **< ~120 ms**. Budget owned by backend [`48`](../../backend/docs/48-realtime-tutor-websocket.md) §6.

### 5.1 Patience & rescue — reliability cues for a nervous beginner

Speaking is the highest-anxiety skill (backend doc 47 §10), so the FE's job is to make pausing,
mishearing, and getting stuck feel **safe**, never punished:

- **No per-utterance countdown.** While the learner pauses *mid-sentence* the dock stays calm with a
  gentle "take your time" caption — the backend's level-adaptive endpointing (doc 48 §5.1) does the
  waiting; the FE **never** shows a shrinking *per-turn* timer or cuts the mic, which would rush an
  already-nervous beginner. (The header's **session** countdown is a different thing — a 3-min cap on
  the whole conversation, doc 48 §5.2 — not a turn timer.)
- **Quiet is never punished.** The tutor only ever replies to something the learner said; it **never
  auto-prompts** a silent learner (doc 47 §5). Stuck? Tap **"Don't know what to say?"** for an
  encouragement + one easy phrase — help is pulled, never pushed.
- **Tapping to talk flushes any residual tutor audio first.** The server's `audio_end` flips us to
  `listening` while the client may still be playing the tutor's tail; if the mic opened over it, STT
  would hear the tutor's own voice → no silence → no commit → the recording **stuck with no reply**
  (confirmed in the DB: sessions that ran the full countdown `reason=time` with only ~3 exchanges).
  Fix: `toggleRecording` calls `player.flush()` *before* opening the mic, so the mic only ever
  records the learner — and it can never hang waiting on playback to drain (an earlier poll-until-idle
  attempt could stick if the audio context got suspended). Belt-and-braces: a recording watchdog
  (15 s) force-commits and a thinking watchdog (10 s) recovers to `listening`, so a lost turn
  self-heals fast.
- **Persistent mic AudioContext, FRESH worklet node per recording.** Two mic failure modes, both
  fixed: (1) a `new AudioContext()` per tap churns through Chrome's ~6-context cap → after a few
  turns the mic silently never opens; so the **context is reused** (kept running — suspend/resume
  needs a gesture the next tap can't reliably give after `await getUserMedia`). (2) **Reusing one
  worklet node** across recordings is unreliable — some browsers stop pulling after the input is
  disconnected/reconnected, so later turns capture nothing (the "tap and talk, not recognizing"
  bug); so each recording gets a **fresh node + source + muted sink**, all torn down on stop. Nodes
  are cheap, the context isn't. getUserMedia stays per-recording (mic indicator only while recording).
- **Dead-mic watchdog.** While recording, the worklet emits PCM ~every 128 ms; if nothing arrives
  for 3 s the mic graph is dead — the hook drops back to `listening` (a fresh tap rebuilds the node)
  instead of sitting stuck, and logs a console warning.
- **Debug tracing (`features/tutor/lib/tutorLog.ts`).** On in dev (or `localStorage.tutorDebug="1"`),
  prints concise `[tutor]` lines — every WS frame TYPE + a short summary (never the base64 audio),
  `→ commit (after N audio frames)`, `mic: start/stop`, binary-audio sizes. A stuck turn is then
  readable from the console: e.g. `→ commit (after 0 audio frames)` = the mic captured nothing;
  audio frames but no `← stt_partial / learner_final` = the STT side stopped transcribing.
- **The 🔥 streak celebration is held until the session ends.** `StreakCelebration` is a full-screen
  `aria-modal` (`fixed inset-0 z-50`, no auto-dismiss) rendered in `AppShell`. The streak is earned at
  ~30 s of audio — i.e. mid-conversation — so popping it live slammed a modal over the mic controls;
  taps hit the backdrop and the voice turn underneath was unreachable (this looked exactly like the
  "stuck after ~3 exchanges" bug, because the streak fires at ~3 turns *every* session). Fix:
  `TutorPage` calls `streakPopupStore.suppress()` while `status !== "idle"` and `release()` when it
  returns to idle (after the recap), so the streak is held in `pending` and celebrated *after* the
  call instead of hijacking it. (Cleanup also releases on navigate-away so the app isn't left
  permanently suppressed.)
- **Translate / replay a line you missed.** Tapping a tutor `TurnLine` reveals a `ui_lang`
  translation + a 🔊 replay (held = slower re-read) — the Duolingo "view translation" affordance.
  Comprehension rescue without flipping the whole conversation into English.
- **Scaffold on demand.** A persistent "how do I say…?" affordance lets the learner *ask* for a
  phrase; it sends a normal turn ("how do I say *I'm just looking*?") and the reply rides the
  `scaffold` chip — the product owner's signature moment, on tap.
- **Gentle corrections only.** `CorrectionToast` is a recast — never red, never "wrong" (§4) —
  protecting the affective filter so input keeps getting through.

This is the FE half of "reliable for a non-Japanese user": the backend waits patiently and adapts;
the UI keeps the learner unhurried, un-embarrassed, and always able to ask for help.

---

## 6. WS factory

```ts
// features/tutor/hooks/useTutorWs.ts
export function useTutorWs(h: WsHandlers & { onAudio: (b: ArrayBuffer) => void }) {
  const client = new WsClient("/tutor/session", h);
  return {
    start: (p: { scenarioId: string | null; lesson?: number; uiLang: "id"|"en"; mode: "open_mic"|"push_to_talk"; selfReport?: "beginner"|"developing"|"confident"|null; sessionId?: string }) =>
      client.connect({ type: "start", access_token: getAccessToken(),
        scenario_id: p.scenarioId ?? null, lesson: p.lesson ?? null, ui_lang: p.uiLang,
        mode: p.mode, self_report: p.selfReport ?? null, save_transcript: false,
        session_id: p.sessionId ?? null }),
    sendBinary: (b: ArrayBuffer) => client.sendAudio(b),
    send: (m: object) => client.send(m),
  };
}
```

Token rides in the `start` frame only (never the URL; ADR-004). Wire is `snake_case`; the hook
maps to camelCase view models at this edge (ADR-F8).

---

## 7. i18n, a11y, motion

- **Copy** in `features.tutor.*` (ID + EN); `ui_lang` selects the language the tutor scaffolds +
  explains in (drives the backend `ui_lang`). **CI `copy.no-jlpt`** must pass — no level strings.
- **a11y:** captions in an `aria-live="polite"` region; status orb announced via `aria-live`;
  Japanese tagged `lang="ja"`; scaffold/correction reachable + labeled; full keyboard path
  (start, interrupt, end, show transcript). Reduced-motion: no caret blink/pulse — static dot +
  text.
- **Motion:** orb pulse + chip pop via `motion/react` (`spring.pop`); RecapSheet slide-up;
  confetti only on a milestone (lazy, reduced-motion-gated). Animate transform/opacity only
  (60fps).
- **Gamification:** remaining audio renders as **元気 genki** (`GenkiMeter`, shared) draining with
  use; session completion grants XP (server-authoritative) per [`25-motion-and-gamification.md`](25-motion-and-gamification.md).

---

## 8. Empty / blocked / offline states

| State | UI |
|-------|----|
| First run / no mic permission | friendly mic-permission prompt; cannot start until granted |
| `blocked` (quota) | genki empty; "You've used today's talk time" + when it resets; start disabled |
| `error` / dropped | inline "connection lost — reconnect?" (resumes via `session_id`) |
| Offline | online-only empty state (ADR-F4) — clear "needs internet" card |

---

## 9. Acceptance criteria (trace F1 stories 1-1..1-4)

| AC | Test |
|----|------|
| Caption types out in sync with tutor audio (deltas accumulate) | `SubtitleStage.test.tsx` |
| Entry: "Free talk" starts a session with no scenario/lesson (1 tap) | `TutorEntry.test.tsx` |
| Capability self-select maps to `self_report` on start; skippable | `TutorEntry.test.tsx` |
| Speaking while tutor talks flushes playback + sends barge_in | `useBargeIn.test.ts` |
| No *per-turn* countdown while the learner pauses; header shows the 3-min session countdown | `SubtitleStage.test.tsx` |
| Tutor line tap reveals translation + replay | `TurnLine.test.tsx` |
| Scaffold chip renders + replays audio, is not auto-spoken | `ScaffoldChip.test.tsx` |
| Correction shown gently (recast, no "wrong"/red) | `CorrectionToast.test.tsx` |
| Pace cue shows slower/faster, never a level/band name | `PaceToast.test.tsx` |
| Quota block disables start + shows reset time | `useTutorSession.quota.test.ts` |
| Token only in start frame; never in URL | `useTutorWs.test.ts` |
| Reduced-motion: no caret/pulse, status still announced | `a11y.tutor.test.tsx` |
| No JLPT/level copy anywhere | `copy.no-jlpt` (CI) |

---

> Backend agent: [`backend/docs/47-realtime-tutor-agent.md`](../../backend/docs/47-realtime-tutor-agent.md) ·
> WS + barge-in: [`backend/docs/48-realtime-tutor-websocket.md`](../../backend/docs/48-realtime-tutor-websocket.md) ·
> contract [`10`](../../backend/docs/10-api-contract.md) §6.7 · WS client
> [`06-websocket-client.md`](06-websocket-client.md) · motion [`25`](25-motion-and-gamification.md) ·
> superseded screen (history): `12-feature-speaking.md` (removed).
