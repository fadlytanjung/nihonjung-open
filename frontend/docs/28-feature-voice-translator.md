# frontend/28 — Feature: Voice Translator (F14) — **authoritative UX**

> The interpreter UI for real conversations in Japan (asking station staff, shops, restaurants).
> **Supersedes the UX of [`13-feature-translator.md`](13-feature-translator.md)** (which assumed
> a single direction-flip + Gemini Live). Engine:
> [`backend/34-voice-translator-pipeline.md`](../../backend/docs/34-voice-translator-pipeline.md)
> (Google STT v2 → LangGraph translate → Google TTS Chirp 3 HD, ADR-019). Note that STT sends no
> interim results, so the live `partial` caption is rare — the turn's `final` is the caption.
>
> **Chosen UX: tap-to-talk, two-sided + auto-speak.** Two big language buttons; each turn's
> language is explicit (best STT accuracy); finished turns become chat bubbles and the
> translation is **spoken aloud automatically** while the mic is gated.

> **Design intent:** a utility for talking to real people, often held across a counter — huge
> captions, two unmistakable talk buttons, works one-handed, hand-the-phone friendly,
> **ephemeral by default** (privacy).

---

## 1. Slice location

```
features/translator/
├── index.ts                       # exports TranslatorPage (route /translator, RequireAuth)
├── TranslatorPage.tsx             # full-screen interpreter
├── components/
│   ├── ChatTranscript.tsx         # scrolling bubble log, newest at bottom
│   ├── TurnBubble.tsx             # one turn: source (muted) + translation (large) + romaji + 🔊
│   ├── TalkButton.tsx             # one big tap-to-talk side button (You / 相手) — IS the animation surface
│   ├── TalkDock.tsx               # the two TalkButtons + a thin status line
│   └── ProcessingDots.tsx         # 2D-button-style "thinking" loader (NO sakura card)
├── hooks/
│   ├── useTranslatorSession.ts    # orchestrates the WS + turn state + bubble log
│   └── useTurnMic.ts              # PCM capture for the active turn (reuses shared/audio)
└── model/
    └── types.ts                   # TranslatorTurn, Side, TurnStatus
```

Reuses: `shared/audio/pcmStream` (mic→PCM, already powering kanji recall),
`shared/api/sttStream` patterns, the design-system **`Button3D`** (3D/2D press button) + tokens,
`motion/react`. **Does NOT use** the kanji `KanjiLoader` / sakura-petal card — the translator's
"thinking" state is a **button-style** animation, not the study loader.

---

## 2. Layout (mobile-first, hand-held) — wireframe

Mobile column `max-w-[480px]`. Newest bubble sits just above the talk dock (thumb zone).

```text
┌─────────────────────────────────────────┐
│  ⏱ 9:32 left      [ Save ◯ ]        ✕    │  ← top bar: remaining-audio chip · save · close
├─────────────────────────────────────────┤
│                                          │
│  ┌────────────────────────────┐          │  ← counterpart (JA) bubble, left-aligned
│  │ いらっしゃいませ            │ 🔊       │     source line (muted, small)
│  │ Selamat datang             │          │     translation (large) + romaji under
│  │ irasshaimase               │          │
│  └────────────────────────────┘          │
│                                          │
│          ┌────────────────────────────┐  │  ← you (ID/EN) bubble, right-aligned
│       🔊 │ Berapa harganya?           │  │
│          │ いくらですか？             │  │
│          │ ikura desu ka              │  │
│          └────────────────────────────┘  │
│                                          │
│            · · ·   (thinking)            │  ← ProcessingDots while translating (2D-button style)
│                                          │
├─────────────────────────────────────────┤
│  ┌───────────────┐   ┌───────────────┐   │  ← TalkDock (two big 2D buttons, thumb zone)
│  │   You         │   │   相手         │   │
│  │   ID / EN     │   │   日本語       │   │
│  │  ◉ tap to talk│   │  tap to talk  │   │     active side is raised + lit; other dims
│  └───────────────┘   └───────────────┘   │
│         tap a side · it auto-stops        │  ← status line
└─────────────────────────────────────────┘
```

Listening / speaking states reshape the **active button itself** (it is the animation surface),
so there is no separate floating orb:

```text
 LISTENING (active side)        SPEAKING (TTS playing)        BLOCKED (quota)
 ┌───────────────┐              ┌───────────────┐             ┌─────────────────────────┐
 │   相手 日本語  │             │   相手 日本語  │             │  Daily speaking limit   │
 │  ▁▃▅▇▅▃▁  ●●  │ ← live mic    │  ▮▮▯▮▯▮  🔊   │ ← equalizer  │  reached — back tomorrow│
 │  listening…   │   amplitude   │  speaking…    │   + mic     │  [ Dismiss ]            │
 └───────────────┘   on the      └───────────────┘   gated     └─────────────────────────┘
   (raised, lit)     button edge
```

- Japanese always renders with the design-system `.jp` type, **large**, `lang="ja"`; the
  user-language line is the prominent across-the-counter size.
- The two talk buttons live in the thumb zone. The **active** side is the only one enabled while a
  turn runs; the other dims.
- Hand-the-phone flow: to let staff reply, the user taps `相手 日本語` and offers the phone; staff
  speaks and it VAD-stops (or taps again).

---

## 3. Turn interaction (tap-to-talk)

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Listening: tap a side (You or 相手)
    Listening --> Thinking: VAD stop or tap-to-stop (STT final)
    Thinking --> Speaking: translation ready + TTS plays
    Speaking --> Idle: audio_end (mic ungated)
    Listening --> Idle: cancel / silence
    Idle --> Blocked: quota_exceeded
    Blocked --> Idle: dismiss
```

- **Tap a side** → send `turn_start {source_lang}` → mic opens for that language. The button
  shows a live waveform; partial source text streams in greyed.
- **VAD auto-stops** (or the user taps again) → `turn_stop` → status `Thinking`.
- **interpretation final** → append a `TurnBubble`; immediately enter `Speaking`: play the TTS
  stream. **Mic stays gated** between `audio_start` and `audio_end` (no self-transcription).
- Either side can go next — there is no global "direction"; each turn declares its own language.

---

## 4. Animation — **2D button feel, no sakura card**

The animation language is the design-system **3D/2D button** (raised face + colored edge that
presses down), *not* the kanji study loader. The **active TalkButton is the animated surface**;
the only standalone loader is `ProcessingDots` (button-style pills). All Motion is
transform/opacity (60fps) and honors `prefers-reduced-motion`.

| Element | Motion | Reduced-motion |
|---------|--------|----------------|
| **TalkButton — idle** | resting raised 2D button (edge shadow) | same (static) |
| **TalkButton — listening** | the button's **edge shadow + scale breathe with live mic RMS** (PCM amplitude → `translateY`/shadow depth); tiny `●●` recording dots | static "Listening…" label, no breathing |
| **TalkButton — thinking** | brief press-in hold; `ProcessingDots` shows under the dock | static "Translating…" |
| **TalkButton — speaking** | 4–5 **equalizer pills** bounce on the button face in `--voice` cyan while TTS plays | static 🔊 + "Speaking…" |
| **ProcessingDots** | 3 small 2D pills **press down in sequence** (button-cascade), looping — like keys being tapped | 3 static dots |
| **TurnBubble entrance** | slide-up + fade (`y: 8→0`, opacity), spring | instant appear |
| **partial source text** | fades in greyed; replaced by the final | shown plain |

```tsx
// ProcessingDots.tsx — button-cascade loader (replaces the sakura card for the translator)
import { motion } from "motion/react";
export function ProcessingDots() {
  return (
    <div role="status" aria-label="Translating" className="flex items-center justify-center gap-1.5 py-2">
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="size-2.5 rounded-full bg-voice shadow-[0_2px_0_rgb(var(--color-voice-2))]"
          animate={{ y: [0, 2, 0], boxShadow: ["0 2px 0", "0 0px 0", "0 2px 0"] }}
          transition={{ duration: 0.6, repeat: Infinity, delay: i * 0.12, ease: "easeInOut" }}
        />
      ))}
    </div>
  );
}
```

Each dot is a miniature 2D button (face + cyan edge) that "presses" in turn — the same tactile
language as `Button3D`, so the loader reads as part of the button family rather than a study
mascot. There is **no `ListeningOrb` and no sakura petals** in this feature.

---

## 5. Session hook (orchestration)

```ts
// features/translator/hooks/useTranslatorSession.ts
export function useTranslatorSession(uiLang: "id" | "en") {
  const [turns, setTurns] = useState<TranslatorTurn[]>([]);
  const [partial, setPartial] = useState<string>("");      // interim source text
  const [status, setStatus] = useState<"idle"|"listening"|"thinking"|"speaking"|"blocked">("idle");
  const [remaining, setRemaining] = useState<number | null>(null);
  const mic = useTurnMic();                                  // PCM frames → ws.sendBinary

  const ws = useTranslatorWs({
    onMessage: (m) => {
      switch (m.type) {
        case "ready":          mic.start(ws.sendBinary); setStatus("listening"); break;
        case "partial":        setPartial(m.source_text); break;
        case "interpretation": setTurns((t) => [...t, toTurn(m)]); setPartial(""); setStatus("thinking"); break;
        case "audio_start":    mic.gate(true);  setStatus("speaking"); break;   // gate mic during TTS
        case "audio_end":      mic.gate(false); setStatus("idle"); break;
        case "quota":          setRemaining(m.remaining_audio_seconds); break;
        case "error":          if (m.code === "quota_exceeded") setStatus("blocked"); break;
      }
    },
    onTargetAudio: (buf) => audioQueue.enqueue(buf),         // streamed MP3 → playback
  });

  const talk = (side: "user" | "counterpart") => {
    if (status !== "idle") return;
    const source_lang = side === "counterpart" ? "ja" : uiLang;
    ws.send({ type: "turn_start", source_lang });
  };
  const stop = () => { mic.stop(); ws.send({ type: "turn_stop" }); setStatus("thinking"); };

  return { turns, partial, status, remaining, talk, stop, end: () => ws.send({ type: "end" }) };
}
```

- **No keys, no direct provider calls** — only our WS (ADR-004); the access token is attached in
  the `start` frame ([`07-auth-and-session.md`](07-auth-and-session.md)).
- The WS client is the shared one ([`06-websocket-client.md`](06-websocket-client.md)); add a
  `useTranslatorWs` wrapper that also surfaces binary TTS frames via `onTargetAudio`.

---

## 6. Components (key ones)

```tsx
// TalkButton.tsx — one side; big, thumb-zone, shows the live state
export function TalkButton({ side, label, sublabel, active, disabled, onTalk, onStop }: TalkButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      disabled={disabled}
      onClick={active ? onStop : onTalk}
      className={cn(
        "flex flex-1 flex-col items-center gap-1 rounded-2xl px-4 py-5 font-display font-extrabold",
        "shadow-card transition-transform active:translate-y-0.5",
        active ? "bg-voice/15 text-voice ring-2 ring-voice" : "bg-surface-2 text-text",
        disabled && "opacity-40",
      )}
    >
      <span className="text-lg">{label}</span>          {/* "You" / "相手" */}
      <span className="text-xs font-bold text-text-muted">{sublabel}</span> {/* "ID/EN" / "日本語" */}
    </button>
  );
}
```

```tsx
// TurnBubble.tsx — source (muted) + translation (large) + optional romaji + speak-again
export function TurnBubble({ turn }: { turn: TranslatorTurn }) {
  const jpTarget = turn.targetLang === "ja";
  return (
    <div className={cn("max-w-[88%] rounded-2xl p-4 shadow-card",
      turn.side === "counterpart" ? "self-start bg-surface" : "self-end bg-primary/10")}>
      <p className="text-sm text-text-muted" lang={turn.sourceLang}>{turn.sourceText}</p>
      <p className={cn("mt-1 text-2xl font-bold", jpTarget && "jp")} lang={turn.targetLang}>
        {turn.translatedText}
      </p>
      {turn.romaji && <p className="mt-0.5 text-sm text-text-muted">{turn.romaji}</p>}
      <button onClick={() => replay(turn)} aria-label="Play again" className="mt-2 text-voice">🔊</button>
    </div>
  );
}
```

---

## 7. Privacy, quota, errors

- **Ephemeral by default** — save toggle OFF; copy: *"Off: nothing is saved."* Audio never
  uploaded for storage; TTS playback is our own synthesized output.
- **Remaining-audio chip** from `quota` frames → warning → error color near the cap; at cap →
  `Blocked` card (consistent with speaking).
- **First-use disclosure** that speech is processed by AI to translate.
- **Requires network**: offline shows an `EmptyState` ("Translator needs a connection"), distinct
  from offline-capable SRS/reader. `upstream_unavailable`/`stt_error` → toast + the current turn
  resets; prior bubbles stay on screen.

---

## 8. i18n & a11y

- All chrome via i18next ID/EN ([`11-i18n.md`](11-i18n.md)); Japanese captions always `lang="ja"`.
- The transcript is an `aria-live="polite"` region; new translations are announced.
- Talk buttons are large, labelled, keyboard-activatable; orb states have text labels (not
  color-only). Meets the design-system contrast + reduced-motion rules ([`24`](24-accessibility-and-performance.md)).

---

## 9. Acceptance criteria (trace F14 / story 6-1)

| AC | Test |
|----|------|
| Tap `相手` → JA turn → bubble (ID/EN + romaji) + auto-spoken | `TranslatorPage.test` (MSW WS) |
| Tap `You` → ID/EN turn → JA bubble + spoken polite JA | `useTranslatorSession.turn.test` |
| Mic gated during TTS (no self-transcription) | `translator.micGate.test` |
| Remaining-audio chip updates; Blocked at cap | `translator.quota.test` |
| Ephemeral default; save toggle persists text only | `SaveToggle.test` + e2e |
| No secret in bundle; token only in start frame | shared bundle test |

---

## 10. Open / to verify

- Tap-to-talk vs hold-to-talk *gesture* for stopping (VAD auto-stop is primary; tap-to-stop is
  the fallback) — validate which feels better across a noisy counter.
- Romaji source: server (`TranslationOut.romaji`) vs client kuroshiro — leaning server so
  history matches (see backend §9).
- A later **hands-free** mode (open-mic auto-detect) once detection is trustworthy — kept out of
  v1 deliberately (accuracy).

> Related: [`13-feature-translator.md`](13-feature-translator.md) (superseded UX),
> [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md), [`06-websocket-client.md`](06-websocket-client.md),
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md),
> [`backend/34-voice-translator-pipeline.md`](../../backend/docs/34-voice-translator-pipeline.md).
