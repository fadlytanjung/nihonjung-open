# frontend/27 — Feature: Kanji Rich Review (active recall, audio, explain, strokes)

> Phase 2 of the kanji SRS slice (F3/F4/F5). Extends the MVP loop in
> [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md) with **type-or-voice recall before
> reveal**, **pronunciation playback**, **LLM explain**, and **stroke-order animation**.
> Backend contract: [`backend/docs/31-kanji-rich-review.md`](../../backend/docs/31-kanji-rich-review.md)
> + [`10-api-contract.md`](../../backend/docs/10-api-contract.md) §7.1. Wireframe:
> [`26-wireframes-and-ux-flows.md`](26-wireframes-and-ux-flows.md) §5b.

---

## 1. Design goals

1. **Active recall first** — the learner types or speaks the reading before seeing the answer.
2. **Japanese-native input** — romaji converts to hiragana live (`wanakana`); suggestions
   appear as kana prefix matches.
3. **Same reveal path for correct and incorrect** — check → flip → self-rate (FSRS).
4. **Study bottom sheet (not full screen)** — one `Sheet` modal (~85dvh max) with tabs:
   **Listen** (Google TTS Chirp 3 HD reads `speak_text` only), **Read** (LLM explain), **Write**
   (Hanzi Writer strokes). Opens after reveal (auto) or via “Listen · read · write”.
5. **Recall history** — every correct / wrong / skip logged locally (mock) → later
   `kanji_recall_events` on the server.
6. **Accessible** — no auto-play; second play shows “Cached” when audio hits idb/GCS cache.
7. **Smart order (synced)** — optional recall-weighted due ordering toggled in the review header;
   persisted cross-device via `PATCH /me/preferences` (`kanji_smart_order`). Hook:
   `entities/user/useKanjiSmartOrder.ts`.

---

## 2. Screen flow

```text
┌──────────────────────────────┐
│ ✕   ▓▓▓▓░░░  3/24      🔊   │  ← tap 🔊 plays primary reading (after reveal only on front: optional): see §4
├──────────────────────────────┤
│                              │
│           ┌────┐             │
│           │ 本 │             │  display glyph (font-jp, display scale)
│           └────┘             │
│        🌸🌸○○○ mastery       │
│                              │
│  ┌────────────────────────┐  │
│  │ ほん                   │  │  KanaInput — romaji→hiragana live
│  └────────────────────────┘  │
│  suggested: 本 ほん · 本当…  │  KanjiSuggest chips
│                              │
│  🎤 Speak    [ Check ]       │  mic OR submit typed answer
│  (skip → reveal)             │
└──────────────────────────────┘
        │ check correct/wrong
        ▼
┌──────────────────────────────┐
│  本                          │
│  音 ホン                     │  on_yomi — own line, katakana
│  訓 もと                     │  kun_yomi — own line, hiragana
│  meaning: book / buku        │
│  🧠 mnemonic…                │
│  例 日本(にほん)              │
│                              │
│  [ Listen · read · write ]    │  opens bottom Sheet (not full screen)
├──────────────────────────────┤
│ Again  Hard  Good  Easy        │  RatingBar (3D)
└──────────────────────────────┘

      ╔════ Study · 本 ═══════════════╗  ← bottom sheet (~85dvh)
      ║  音 ホン / 訓 もと            ║
      ║ [Listen][Read][Write]         ║
      ║  🔊 plays 「ほん」 only       ║  Google TTS ja-JP-Chirp3-HD-Kore
      ║  Read: LLM explanation…       ║
      ║  Write: Hanzi Writer          ║
      ╚══════════════════════════════╝
```

---

## 3. Slice layout (additive)

```
features/kanji/
├── components/
│   ├── KanaInput.tsx              # wanakana + IME-ish behaviour
│   ├── KanjiSuggest.tsx           # prefix chips from /kanji/suggest
│   ├── ReadingLines.tsx           # 音 / 訓 separate lines
│   ├── AudioButton.tsx            # fetch/cache /kanji/{char}/audio
│   ├── StudySheet.tsx             # bottom Sheet: Listen / Read / Write tabs
│   ├── RecallPanel.tsx / RevealPanel.tsx
│   ├── RecallPanel.tsx            # type + mic + check + skip
│   └── ... (existing KanjiCard, RatingBar, MasteryPetals)
├── hooks/
│   ├── useProductionCheck.ts      # POST /srs/check
│   ├── useKanjiAudio.ts           # play + idb cache
│   ├── useKanjiExplain.ts         # React Query mutation
│   ├── useKanjiSuggest.ts         # debounced suggest query
│   └── useStrokeWriter.ts         # lazy hanzi-writer loader
└── model/
    └── recallState.ts             # phase: recall | reveal | rating
```

---

## 4. Kana input (`KanaInput.tsx`)

Uses [`wanakana`](https://www.npmjs.com/package/wanakana) for live romaji→kana.

```tsx
// features/kanji/components/KanaInput.tsx
import wanakana from "wanakana";

export function KanaInput({ value, onChange, onSubmit, disabled }: Props) {
  const ref = useRef<HTMLInputElement>(null);

  const handleChange = (raw: string) => {
    // IME composition: don't transform while composing
    const el = ref.current;
    if (el?.isComposing) return onChange(raw);
    onChange(wanakana.toHiragana(raw, { IMEMode: true }));
  };

  return (
    <input
      ref={ref}
      lang="ja"
      inputMode="text"
      autoComplete="off"
      autoCorrect="off"
      spellCheck={false}
      className="jp w-full rounded-[var(--radius-xl)] border border-border bg-surface-2 px-4 py-3 text-center text-xl"
      placeholder="type reading… (e.g. hon → ほん)"
      value={value}
      onChange={(e) => handleChange(e.target.value)}
      onKeyDown={(e) => e.key === "Enter" && onSubmit()}
      onCompositionStart={() => {}}
      onCompositionEnd={(e) => onChange(wanakana.toHiragana(e.currentTarget.value))}
      disabled={disabled}
      aria-label="Type the reading in hiragana"
    />
  );
}
```

### Behaviour table

| User types | Display | Notes |
|------------|---------|-------|
| `h` | `h` | wait for next char |
| `ho` | `ほ` | |
| `hon` | `ほn` → `ほん` | wanakana handles `n`/`ん` edge cases |
| paste `ホン` | `ほん` | katakana normalized to hiragana on check |

**Suggestions (spec 003, replaces the unbuilt `/kanji/suggest` idea):** a candidate bar above the
field, the same component as the lesson fields (`shared/ui/CandidateBar`, data from
`GET /ime/candidates`, debounce 150 ms). Typing `nani` shows 何 · 何語 · ナニ. Recall stays
reading-first: a word containing the card's kanji is never offered (`withoutChar`), and Check
submits the reading of whatever was picked (`toReading`), so choosing 何 checks `なに`.

### 4a. Romaji rendering rule (word-by-word, spaced)

Romaji shown beside kana must read like natural Japanese, **segmented word-by-word with
spaces** — never one run-on string:

| Kana | ✅ Correct | ❌ Wrong |
|------|-----------|----------|
| `からだをたいせつにしてください` | `Karada o taisetsu ni shite kudasai` | `Karadaotaisetsunishitekudasai` |
| `ほん` (single word) | `hon` | — |

Wanakana’s `toRomaji` has **no word boundaries** (Japanese has no spaces), so client-side
transliteration of a full sentence run-on is unavoidable. Therefore:

1. **Multi-word strings (sample sentences):** the romaji is **authored by the LLM** and
   returned in the explain payload (`KanjiExplainOut.sample_sentences[].romaji` and
   `sample_words[].romaji`, see [`backend/docs/31`](../../backend/docs/31-kanji-rich-review.md) §7.2).
   It is already correctly spaced and sentence-cased. The client renders it verbatim.
2. **Single words / single readings** (kanji readings, suggest chips): client `toRomaji`
   is fine — one word, no spacing problem.
3. **Fallback** when the server omits `romaji`: `shared/lib/romaji.ts#spacedRomaji` splits the
   kana on any existing spaces/middle-dots and transliterates each segment, then sentence-cases.
   Better than a run-on; the server field is still preferred.

Romaji is a learner aid for those new to kana — render it in a **clearly legible** weight
(not `text-[0.6rem]`); see §7a readability.

---

## 5. Recall panel & check flow

```tsx
// features/kanji/hooks/useProductionCheck.ts
export function useProductionCheck(cardId: string) {
  return useMutation({
    mutationFn: (answer: string) =>
      apiFetch<CheckOut>("/srs/check", {
        method: "POST",
        body: JSON.stringify({ card_id: cardId, answer, mode: "production" }),
      }),
  });
}
```

```tsx
// features/kanji/components/RecallPanel.tsx — orchestration
const check = useProductionCheck(card.id);
const [phase, setPhase] = useState<"recall"|"reveal">("recall");

async function submitAnswer(answer: string) {
  const result = await check.mutateAsync(answer);
  setCheckResult(result);
  setPhase("reveal");                    // BOTH correct and incorrect → reveal
  setFeedback(result.correct ? "correct" : "wrong");
}

async function submitVoice(transcript: string) {
  // The mic hook fires this as soon as it has a final transcript — voice
  // recall is one tap: speak → auto-check → reveal. The user never presses Check.
  onAnswerChange(transcript);   // show what we heard in the input
  await submitAnswer(transcript);
}
```

### 5a. Speak-to-recall (one tap, auto-submit)

The mic is a **first-class recall path**, not just a way to fill the text box. Tapping 🎤:

1. Opens a **streaming** mic — `useSpeechRecall` → `startSttStream` (`shared/api/sttStream.ts`)
   over `WS /stt/stream` (server-proxied Google Speech-to-Text v2; no keys client-side, ADR-004). Audio
   is captured as PCM16 @ 16kHz by an AudioWorklet (`shared/audio/pcmStream.ts`) and relayed in
   ~256ms base64 frames. The **listening animation** (`VoiceMicIcon` wave bars) runs while
   recording; `prefers-reduced-motion` freezes the bars.
2. **VAD auto-stop:** the server detects the end-of-speech pause and commits a `final` transcript
   on its own — no second tap. `useSpeechRecall` calls `onResult(transcript)` which **auto-submits**
   into the same `check → reveal` path as typing (the transcript posts to `/srs/check mode=spoken`).
   Tapping the mic again flushes early; the stream is hard-capped at 30s. Interim `partial` text
   shows live in the status line.
3. If the stream errors, returns empty (`no-speech`), the mic is denied, or the daily voice quota
   is hit, the mic stops and the typed input stays editable (fallback to typing). Devices without
   `AudioWorklet`/`getUserMedia` hide the mic entirely.

```tsx
// features/kanji/hooks/useSpeechRecall.ts — onResult auto-submits (transcription only;
// checking is decoupled — submitVoice posts to /srs/check)
const speech = useSpeechRecall((transcript) => void submitVoice(transcript));
```

| State | Mic visual |
|-------|-----------|
| Idle | blue 3D mic button, arcs solid |
| Listening | mic body static, the two sound arcs pulse in sequence (`speaker-arc`), live region “Listening…” |
| Reduced motion | arcs solid, no pulse |

- **Skip link** (ghost): `setPhase("reveal")` without check; `production_correct=null` on review.
- **After reveal:** `RatingBar` enabled; `POST /srs/review` includes `production_answer`,
  `production_correct`, `mode:"production"`.

---

## 6. Reading lines (`ReadingLines.tsx`)

```tsx
export function ReadingLines({ onYomi, kunYomi }: { onYomi: string[]; kunYomi: string[] }) {
  return (
    <div className="space-y-1 text-center">
      {onYomi.length > 0 && (
        <p className="font-jp text-lg">
          <span className="text-text-muted text-sm font-sans">音 </span>
          {onYomi.join(" · ")}
        </p>
      )}
      {kunYomi.length > 0 && (
        <p className="font-jp text-lg">
          <span className="text-text-muted text-sm font-sans">訓 </span>
          {kunYomi.join(" · ")}
        </p>
      )}
    </div>
  );
}
```

On/kun labels use **訓音** convention; katakana preserved for 音, hiragana for 訓. Each reading
also shows **per-word romaji** in parens (`ジン (jin)`). The 音/訓 label is a **tappable info
chip** (colored dot + label) that toggles a one-line popover explaining what on-yomi / kun-yomi
mean, localized to `ui_lang` — so a beginner learns the concept, not just the sound. Only one
popover is open at a time; it’s keyboard-reachable (`aria-expanded`, `role="tooltip"`).

---

## 7. Study sheet (`StudySheet.tsx`) — bottom modal

Uses [`shared/ui/Sheet.tsx`](../src/shared/ui/Sheet.tsx) — slides up inside the phone column,
**not** full viewport. Three tabs:

| Tab | Content | Backend (later) |
|-----|---------|-----------------|
| **Listen** | Big 🔊 plays `explain.speak_text` only | `GET /kanji/{char}/speak?text=` Google TTS |
| **Read** | LLM explanation + examples | `POST /kanji/{char}/explain` |
| **Write** | Hanzi Writer placeholder | client-only KanjiVG |

**Google TTS:** voice `ja-JP-Chirp3-HD-Kore` (Chirp 3 HD, ADR-019). Never TTS the full `explanation`
paragraph — only the short `speak_text` (e.g. `ほん`). UI shows “Cached” on second play when
`X-Tts-Cache: hit` or idb has the clip.

**Mock phase:** `useMockKanjiAudio` + `mockExplainForCard` in `features/kanji/mocks/`.

### 7a. Readability (Explain tab)

The Explain tab is a **lesson**, not a tooltip — it must be comfortable to read:

- Body copy: `text-base` / `leading-relaxed` (≥16px); section headings `text-base font-extrabold`.
  Never drop explanation body below `text-sm`.
- Japanese sample lines use `.jp` (the larger CJK face); the **romaji** sits under/after the
  kana at `text-sm` (not `text-[0.6rem]`) so a kana-beginner can actually read it.
- Sample words/sentences: kana → romaji (spaced, §4a) → gloss, each on its own line with
  breathing room (`space-y-2`+), not crammed onto one line.
- Contrast holds WCAG-AA in light + dark; muted text only for secondary glosses, never the
  main explanation.
- **Prose is never a single wall of text.** The `reading_guide` / `usage_notes` paragraphs
  render through `RichJaText`: split into one bullet per sentence (on 。) with the inline
  `「reading (romaji)」` segments highlighted as colored chips, so the lesson is scannable.
- Each Explain section carries a **distinct accent** (mnemonic amber, readings sky, words
  green, sentences violet) via a colored left bar + icon chip — vibrant, not monotone green.
- All glosses come back in `ui_lang` (server prompt rule, [`backend/docs/31`](../../backend/docs/31-kanji-rich-review.md) §7.3).

### 7b. Pronunciation button — `SoundPlayButton` (in-icon wave, same icon)

One reusable speaker control is used **everywhere** a reading can be heard (Listen tab,
sample words, sample sentences, the back-face 🔊). It is a **custom inline speaker SVG** so the
speaker body stays still while only **the two sound arcs inside the icon** animate — playback
reads as sound coming out of the speaker, not a ring around the button:

| State | Visual |
|-------|--------|
| Idle | speaker + both arcs solid, surface bg |
| Playing | speaker static; inner arc then outer arc pulse opacity (`speaker-arc`, staggered), sky tint |
| Reduced motion | arcs solid (no pulse), sky tint |
| Cached (2nd play) | tiny “Cached” caption / `X-Tts-Cache: hit` |

Pure-CSS `speaker-arc` keyframe (opacity only, 60fps). The `<svg>` is `aria-hidden`; the
button keeps `aria-label` + `aria-pressed`.

**Playback rules (spec 001)** — implemented in `features/kanji/lib/clipPlayer.ts`, tested in
`clipPlayer.test.ts`; `useKanjiAudio` only wires it to `fetch` and `<audio>`:

| Rule | Behaviour |
|------|-----------|
| Last tap wins | every tap takes a new ticket; a fetch or clip from an older ticket is dropped, so at most one clip is audible |
| Double tap | joins the request in flight — one fetch, one clip |
| Replay | clips are kept per text for the life of the sheet; no second request |
| Failure | no substitute tone; the sheet shows `study.audioFailed` and the next tap retries |
| What the main button says | the card's primary reading, before and after explain loads — never `explain.speak_text` |
| No reading | button disabled, labelled `study.noReading` |
| Closing the sheet | stops playback |

**Explain tab states:** loading → spinner; request failed → `study.explainFailed` + Retry;
quota exhausted → `QuotaBlockedCard`; nothing to show → `study.explainEmpty`. The reveal card
shows the stored (Indonesian) mnemonic only when `ui_lang` is `id`.

---

## 8. Recall history (local mock → server)

```ts
// features/kanji/store/recallHistoryStore.ts — persisted in localStorage for dev
record({ card_id, kanji_char, outcome: "correct"|"wrong"|"skipped", answer_text });
```

Server target: `kanji_recall_events` on every `/srs/check` and `/srs/recall/skip`
([`backend/docs/31-kanji-rich-review.md`](../../backend/docs/31-kanji-rich-review.md) §1.1).

---

## 9. Stroke tab (`StudySheet` Write) — Hanzi Writer

Preferred over [dmak](https://github.com/mbilbille/dmak): maintained, MIT, React-friendly,
built-in quiz mode, uses KanjiVG data ([demo](https://hanziwriter.org/demo.html)).

```tsx
// features/kanji/hooks/useStrokeWriter.ts — lazy load
export async function mountStrokeWriter(el: HTMLElement, char: string) {
  const HanziWriter = (await import("hanzi-writer")).default;
  return HanziWriter.create(el, char, {
    width: 280,
    height: 280,
    padding: 12,
    strokeAnimationSpeed: 1.2,
    showOutline: true,
    radicalColor: "rgb(var(--color-sky))",
    strokeColor: "rgb(var(--color-eel))",
    outlineColor: "rgb(var(--color-swan))",
  });
}
```

```tsx
// features/kanji/components/StrokeSheet.tsx
export function StrokeSheet({ char, open, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const reduceMotion = useReducedMotion();

  useEffect(() => {
    if (!open || !ref.current) return;
    let writer: HanziWriter;
    mountStrokeWriter(ref.current, char).then((w) => {
      writer = w;
      if (reduceMotion) writer.showOutline(); else writer.animateCharacter();
    });
    return () => writer?.hideCharacter();
  }, [open, char, reduceMotion]);

  return (
    <Sheet open={open} onClose={onClose} title="How to write">
      <div ref={ref} className="mx-auto" />
      <Button3D variant="blue" onClick={() => writer?.quiz()}>Practice strokes</Button3D>
    </Sheet>
  );
}
```

🎁 icon in the action row opens this sheet. `kanji.strokes` from API shown as caption
(“15 strokes”). **Stroke color is bright brand green** (`#58cc02`) against a faint outline so
each stroke pops as it draws (radical in sky blue) — not gray-on-gray. The glyph sits in a soft
brand→sky gradient tile to keep the study sheet vibrant rather than monotone.

---

## 10. Action icon row (back face)

| Icon | Action | Online | Quota |
|------|--------|--------|-------|
| 🔊 `Volume2` | Play reading (same icon, wave ripple while playing — §7b) | yes (cached) | no |
| ✨ `Sparkles` | LLM explain sheet | yes | tokens |
| 🎁 `Gift` | Stroke animation sheet | offline OK | no |

Icons are `IconButton` with `aria-label`; decorative when disabled with `opacity-40`.

---

## 11. Feedback & motion

| Event | Visual |
|-------|--------|
| Mic listening | the mic’s two sound arcs pulse in sequence (`speaker-arc`, same as the speaker); reduced-motion → solid |
| Voice heard | transcript fills input → auto-check (no extra tap) |
| Check correct | green ring + soft chime (opt-in) → auto reveal |
| Check wrong | gentle shake + coral hint → still reveal |
| Rate tapped (saving) | `SavingOverlay` — bouncing sakura dots tinted by outcome over the card while `/srs/review` is in flight, so the network wait is a beat, not a freeze |
| Rate Good/Easy | existing bounce + XP float |
| Explain loaded | sheet spring in |
| Stroke complete | optional confetti micro-burst (lazy) |

Copy never shames (“Nice try — here’s the reading”).

---

## 12. Dependencies (new)

| Package | Purpose |
|---------|---------|
| `wanakana` | romaji → hiragana live |
| `hanzi-writer` | stroke order + quiz ([Hanzi Writer](https://hanziwriter.org/demo.html)) |

Add to bundle budget in [`20-environment-and-build.md`](20-environment-and-build.md); lazy-load
both (stroke writer only when 🎁 opens).

---

## 13. Acceptance criteria (extends doc 14 §10)

| AC | Test |
|----|------|
| Typing `hon` shows `ほん` in input | `KanaInput.test` |
| Check → reveal for both outcomes | `RecallPanel.test` |
| 音 / 訓 on separate lines | `ReadingLines.test` |
| Audio plays from cached blob | `useKanjiAudio.test` |
| Explain sheet shows grounded sources | MSW + RTL |
| Hanzi Writer mounts lazily; reduced-motion shows static outline | `StrokeSheet.test` |
| Review POST includes `production_correct` | `useReviewSession.test` |
| e2e: type → check → rate → next card | `kanji.recall.spec` |

---

## 14. Migration from MVP (current build)

The existing flip-first UI ([`14-feature-kanji-srs.md`](14-feature-kanji-srs.md) MVP) remains
behind a **session toggle** until rich review ships:

```tsx
// features/kanji/ReviewPage.tsx
const mode = useUi((s) => s.kanjiReviewMode); // "recall" | "classic" (default "recall" once shipped)
```

Remove `classic` once ACs pass.

---

## 14b. Smart order — personalized deck from recall history

Recall outcomes logged in §8 are what make the session **adaptive**: cards the learner keeps
getting wrong or skipping should resurface sooner, weighted with their vocab. The session can
request a **personalized 50-card ordering** instead of plain FSRS due order.

- Hook: `useDueCards()` calls `GET /srs/due/personalized?limit=50` when **Smart order** is on
  (UI toggle on the Kanji home / session start), else `GET /srs/due`. Same `DueResponse` shape,
  so the review loop is unchanged.
- The server orders the due set from `kanji_recall_events` (recent wrong/skipped first) and the
  learner’s vocab, optionally refined by the LLM — see
  [`backend/docs/32`](../../backend/docs/32-kanji-due-personalization.md). Header
  `X-Due-Strategy: fsrs|personalized_v1|personalized_v2` is surfaced as a subtle “Smart” badge.
- **Resilience:** on LLM/quota failure the endpoint returns FSRS order with a 200 — the toggle
  never blocks study. Default OFF in tests for determinism.

Every `check`/`skip` (§5) therefore feeds the next session’s ordering: miss 漢 today → it
floats up tomorrow. This is the “dynamic deck so the user remembers better” loop.

## 15. Open questions

- Default input method: romaji vs native IME (always support both).
- ~~Whether voice recall uses the full speaking WS or a lighter STT clip.~~ **Resolved:** a
  standalone `WS /stt/stream` (VAD streaming), decoupled from checking and shared with the
  translator / AI-speaking. One-shot `POST /stt/transcribe` remains for non-streaming clips.
- Hanzi Writer bundle size vs per-char dynamic import for 200+ deck.

> Related: [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md) (MVP),
> [`06-websocket-client.md`](06-websocket-client.md) (voice),
> [`25-motion-and-gamification.md`](25-motion-and-gamification.md).
