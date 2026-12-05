# frontend/11 — Feature: Live Speech Translator (F14)

> **⚠️ UX superseded.** The interpreter UI now follows
> [`28-feature-voice-translator.md`](28-feature-voice-translator.md) — **tap-to-talk, two-sided**
> (two language buttons, per-turn language, auto-spoken translation + bubble chat), *not* the
> single direction-flip described below. Read doc 28 for what we build; this is kept for history.

> The interpreter UI for real conversations in Japan. Speak ID/EN and see/hear Japanese;
> tap to flip and let the other person speak Japanese to see ID/EN. Consumes
> `WS /translator/session` ([`/04-api-contract.md`](../../backend/docs/10-api-contract.md) §6.5) via the
> shared WS client ([`05-websocket-client.md`](06-websocket-client.md)). Backend:
> [`backend/13-translator-websocket.md`](../../backend/docs/17-translator-websocket.md).

> **Design intent:** this is a *utility for talking to real people*, often held out across a
> counter. So: huge captions, one obvious direction switch, big mic, minimal chrome,
> works one-handed, and **ephemeral by default** (privacy).

---

## 1. Slice location & surface

```
features/translator/
├── index.ts
├── TranslatorPage.tsx          # full-screen interpreter
├── components/
│   ├── DirectionSwitch.tsx     # 🇮🇩/🇬🇧 ⇄ 🇯🇵 toggle, large
│   ├── CaptionStream.tsx       # live source + translation captions
│   ├── CaptionBubble.tsx       # one utterance (source + translation + optional romaji)
│   ├── InterpreterMic.tsx      # big push-to-talk / open-mic control
│   └── SaveToggle.tsx          # ephemeral ↔ save transcript
├── hooks/
│   ├── useTranslatorSession.ts # orchestrates WS + mic + caption state
│   └── useInterpreterAudio.ts  # mic capture + target TTS playback
└── model/
    └── types.ts                # TranslatorVM, Turn, Direction
```

`index.ts` exports `TranslatorPage` for `pages/TranslatorPage.tsx` (route `/translator`,
behind `RequireAuth`).

---

## 2. UI states

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Connecting: tap mic / start
    Connecting --> Listening: ws open + quota ok
    Connecting --> Blocked: quota_exceeded
    Listening --> Interpreting: speech detected
    Interpreting --> Listening: utterance final
    Listening --> Listening: swap direction
    Listening --> Ended: tap end / quota cap
    Interpreting --> Ended: quota cap (finishes utterance)
    Ended --> Idle: reset
    Blocked --> Idle: dismiss
```

| State | UI |
|-------|----|
| Idle | direction switch + big mic + "Tap to interpret"; remaining-audio chip |
| Connecting | mic spinner; "Connecting…" |
| Listening | mic pulsing (reduced-motion aware); live partials appear greyed |
| Interpreting | current bubble grows; translation streams in |
| Blocked | full-card "Daily speaking limit reached" + remaining=0 |
| Ended | session summary; if saved → link; if ephemeral → "Nothing was saved" note |

---

## 3. Layout (mobile-first, hand-held)

```mermaid
flowchart TB
    A["Top bar: remaining audio chip · save toggle · close"] 
    B["Direction switch (large): ID/EN  ⇄  日本語"]
    C["Caption stream (fills screen, newest at bottom)\nsource line (muted) + translation line (large)"]
    D["Bottom: big Mic button (thumb zone) + 'speak now' hint"]
    A --> B --> C --> D
```

- Captions use the design-system JP type (`.jp`, large) for Japanese; translation in the
  user's language at `jp-lead`/`display`-ish size for across-the-counter readability.
- Optional **romaji** line under Japanese (client-side via `shared/lib/furigana.ts` kuroshiro)
  — toggle in settings; helps users who read kana slowly.

---

## 4. The session hook (orchestration)

```ts
// features/translator/hooks/useTranslatorSession.ts
import { useCallback, useRef, useState } from "react";
import { useTranslatorWs } from "@/shared/api/ws";       // see frontend/05
import { useInterpreterAudio } from "./useInterpreterAudio";
import type { Direction, Turn } from "../model/types";

export function useTranslatorSession(initial: { direction: Direction; uiLang: "id" | "en" }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [partial, setPartial] = useState<Turn | null>(null);
  const [remaining, setRemaining] = useState<number | null>(null);
  const [status, setStatus] = useState<"idle"|"connecting"|"listening"|"blocked"|"ended">("idle");
  const [direction, setDirection] = useState<Direction>(initial.direction);
  const saveRef = useRef(false);

  const { sendAudio, playTarget } = useInterpreterAudio();

  const ws = useTranslatorWs({
    onOpen: () => setStatus("listening"),
    onMessage: (m) => {
      switch (m.type) {
        case "interpretation":
          if (m.is_final) { setTurns((t) => [...t, toTurn(m)]); setPartial(null); }
          else setPartial(toTurn(m));
          break;
        case "quota": setRemaining(m.remaining_audio_seconds); break;
        case "session_end": setStatus("ended"); break;
        case "session_saved": /* surface link */ break;
        case "error": if (m.code === "quota_exceeded") setStatus("blocked"); break;
      }
    },
    onTargetAudio: playTarget,                 // binary TTS frames → speaker
  });

  const start = useCallback((opts: { speakTarget: boolean; save: boolean }) => {
    saveRef.current = opts.save;
    setStatus("connecting");
    ws.start({ direction: dirKey(direction), source_lang: srcLang(direction, initial.uiLang),
               ui_lang: initial.uiLang, speak_target: opts.speakTarget, save_transcript: opts.save });
    sendAudio(ws.sendBinary);                  // stream mic → ws
  }, [direction, initial.uiLang, ws, sendAudio]);

  const swap = useCallback(() => {
    const next = flip(direction);
    setDirection(next);
    ws.send({ type: "set_direction", direction: dirKey(next), source_lang: srcLang(next, initial.uiLang) });
  }, [direction, ws, initial.uiLang]);

  const end = useCallback(() => ws.send({ type: "end" }), [ws]);

  return { turns, partial, remaining, status, direction, start, swap, end };
}
```

- **Optimistic captions:** interim (`is_final=false`) frames render greyed; the final
  replaces them — feels instant.
- **No keys, no direct provider calls** — everything via our WS (ADR-004). The access token
  is attached by the WS client in the `start` frame ([`06-auth-and-session.md`](07-auth-and-session.md)).

---

## 5. Components (key ones)

```tsx
// features/translator/components/DirectionSwitch.tsx
export function DirectionSwitch({ direction, onSwap }: { direction: Direction; onSwap: () => void }) {
  const left = direction === "id_en_to_ja" ? "ID / EN" : "日本語";
  const right = direction === "id_en_to_ja" ? "日本語" : "ID / EN";
  return (
    <button onClick={onSwap} aria-label="Swap translation direction"
            className="flex items-center gap-3 rounded-full bg-surface-2 px-5 py-3 text-lg font-medium">
      <span>{left}</span>
      <span aria-hidden className="text-brand">⇄</span>
      <span>{right}</span>
    </button>
  );
}
```

```tsx
// features/translator/components/CaptionBubble.tsx
import { toRomaji } from "@/shared/lib/furigana";
export function CaptionBubble({ turn, showRomaji }: { turn: Turn; showRomaji: boolean }) {
  const jpIsTarget = turn.targetLang === "ja";
  return (
    <div className="rounded-lg bg-surface p-4 shadow-card">
      <p className="text-sm text-muted" lang={turn.sourceLang}>{turn.sourceText}</p>
      <p className={`mt-1 text-2xl ${jpIsTarget ? "jp" : ""}`} lang={turn.targetLang}>
        {turn.translatedText}
      </p>
      {showRomaji && jpIsTarget && (
        <p className="mt-1 text-sm text-muted">{toRomaji(turn.translatedText)}</p>
      )}
    </div>
  );
}
```

`InterpreterMic` reuses `shared/hooks/useMediaRecorder` and the design-system `MicButton`,
surfacing the four states (idle/listening/sending/error) with `aria-live` announcements.

---

## 6. Privacy & quota UX

- **Ephemeral by default.** `SaveToggle` defaults OFF; copy: *"Off: nothing is saved.
  On: save the text transcript to your history."* Audio is never uploaded for storage.
- **Remaining-audio chip** always visible (from `quota` frames); turns `warning` then
  `error` color near the cap (design tokens). At cap → `Blocked` card, consistent with voice.
- **Disclosure:** a one-time note that speech is processed by AI to translate — shown on
  first use.

---

## 7. Offline / errors

- **Requires network** (real-time AI). When offline, the route shows an `EmptyState`:
  "Translator needs a connection." (Distinct from SRS/reader which work offline.)
- `upstream_unavailable` → toast + offer "Reconnect"; ephemeral turns already shown stay on
  screen but the session must restart.

---

## 8. i18n & a11y

- All chrome via i18next ID/EN ([`09-i18n.md`](11-i18n.md)); Japanese captions always `lang="ja"`.
- Captions are an `aria-live="polite"` region so screen readers announce translations.
- Direction switch + mic are large, labeled, keyboard-activatable; meets the design-system
  contrast + reduced-motion rules.

---

## 9. Acceptance criteria (trace F14 / story 6-1)

| AC | Test |
|----|------|
| ID/EN→JA caption appears for spoken input | `TranslatorPage.test` (MSW WS mock) |
| Swap → JA→ID/EN works | `useTranslatorSession.swap.test` |
| Remaining-audio chip updates; Blocked at cap | `translator.quota.test` |
| Ephemeral default; save toggle persists | `SaveToggle.test` + e2e |
| No secret in bundle; token only in start frame | shared bundle test (`18-frontend-testing.md`) |

---

## 10. Open questions / to verify

- Romaji default on/off (likely a settings toggle; cheap, client-side).
- Whether to show **both** TTS playback and captions by default, or captions-only to avoid
  feedback loops when the phone is between two people (probably captions-only default,
  playback opt-in).
- Latency feel target across a counter — validate with the backend single-vs-two-step choice
  ([`backend/13`](../../backend/docs/17-translator-websocket.md) §5/§7).

> Related: [`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md) (shared mic/WS),
> [`05-websocket-client.md`](06-websocket-client.md), [`02-design-system.md`](03-design-system.md).
