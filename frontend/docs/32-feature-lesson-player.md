# frontend/32 — Feature: Lesson player

> **Status: partial implementation (2026-06).** All eight exercise types render in `ExerciseView.tsx`;
> route `/learn/:chapterId` (`LessonPlayer.tsx`). Gaps vs wireframe: no XP burst in header, explain
> API not called (stored explanation only), no 👍 report, TTS via `GET /lessons/tts` not audio assets.
> **`preview` prop** on `ExerciseView` reuses learner UI in admin detail (no submit/mic) — see
> [`33-admin-content-studio.md`](33-admin-content-studio.md). The in-lesson experience:
> chapter's exercises one at a time, per **exercise type**, with audio, romaji hints, instant
> correct/wrong feedback, a stored explanation (romaji always), an XP earn moment, a learner
> **report/feedback** step (validated before it ever drives content changes), and a completion
> summary. Consumes `GET /lessons/chapters/:id`, `POST /lessons/exercises/:id/answer|explain|feedback`,
> `GET /lessons/audio/:id` ([`backend/docs/42`](../../backend/docs/42-lessons-delivery-api.md)).
> A learner "report" is the `feedback` endpoint with a `down` vote + reason; it is **queued as
> `pending`** and validated by an admin before anything changes (§9).
> **Supersedes** the grammar-drills runner (`15-feature-grammar-drills.md`, removed).

> **Our design, our concept.** Duolingo's screenshots (`data/ss/`) are *concept* references, not a
> skin to copy. We use **our** system: the pure-CSS 3D button, Jun mascot, genki ⚡ / streak 🔥 / XP /
> 級 ranks, washi/sakura palette, Motion springs — all from [`03-design-system.md`](03-design-system.md)
> + [`25-motion-and-gamification.md`](25-motion-and-gamification.md). Everything honors
> `prefers-reduced-motion`, WCAG-AA, 60fps (transform/opacity only). One column, `max-w-[480px]`.

> **Grading is server-side from the bank** (no LLM on answer). The client renders `content` (never the
> answer), submits the learner's input, shows the returned result + stored explanation. Learner
> **reports** are queued + **validated by an admin before** any LLM "improve" runs — see §9 and
> [`backend/docs/41`](../../backend/docs/41-content-review-and-improvement.md).

---

## 1. Anatomy & shared chrome

Every exercise screen shares the same frame; only the **prompt body** (the middle) changes by type.

```text
┌────────────────────────────────┐
│ ✕   ▰▰▰▰▰▱▱▱▱▱   ⚡16   🔥12     │  A  header: quit · progress · genki · streak
├────────────────────────────────┤
│  Pilih arti yang benar          │  B  instruction line (ID/EN, never a level)
│                                 │
│        <TYPE-SPECIFIC BODY>     │  C  the renderer (§3) — fills available height
│                                 │
│                                 │
├────────────────────────────────┤
│   ╔══════════════════════════╗  │  D  primary action (3D): PERIKSA → LANJUT
│   ║          PERIKSA          ║  │     disabled until an answer is selectable
│   ╚══════════════════════════╝  │
└────────────────────────────────┘
```

- **A — Header.** `✕` opens a "Keluar dari pelajaran?" confirm (progress in a frozen session is
  safe to resume). Progress bar = `completed/total`; it animates forward on each correct answer.
  Genki ⚡ and streak 🔥 mirror `/me`.
- **B — Instruction.** One short imperative per type ("Cocokkan pasangan", "Ucapkan kalimat",
  "Susun kalimat"). Localized; romaji-free here (romaji lives on the JA content + explanation).
- **C — Body.** The per-type renderer (§3). Scrolls internally if needed; the action bar stays pinned.
- **D — Action.** The 3D button. State machine: `disabled` → (answer ready) `PERIKSA` → (graded)
  result banner replaces it with `LANJUT`. Enter key / large tap target (≥44px).

After grading, a **result banner** slides up over D (§7), then `LANJUT` advances.

---

## 2. Slice (implemented)

```
features/lessons/
├── hooks.ts                     # useLessonSession, useAnswerExercise, useLessonTts, …
└── player/
    ├── LessonPlayer.tsx         # runner: session, submit, result, completion
    ├── ExerciseView.tsx         # monolithic switch(type) renderer (+ preview prop for admin)
    ├── ResultBanner.tsx         # ✓/✗ + explanation + report sheet trigger
    ├── CompletionScreen.tsx
    ├── AudioButton.tsx          # GET /lessons/tts (on-demand; not audio_assets)
    ├── BuildTiles.tsx · TokenTiles.tsx · KanaField.tsx
    ├── Sheets.tsx               # ExplanationSheet + ReportSheet (report only — no thumbs-up)
    ├── effects.ts · useSpeech.ts
    └── (no XpBurst, no per-type view files yet)

entities/lessons/api.ts          # lessonsApi.answer, .tts, …
```

**Gaps vs spec:**
- No `XpBurst` animation; XP shown inline in `ResultBanner`.
- `ExplanationSheet` UI exists but **`POST /lessons/exercises/:id/explain` is not called** yet.
- No thumbs-up (`vote: up`); down-report only via `ReportSheet`.
- TTS via **`GET /lessons/tts?text=`** (Google TTS `ja-JP-Chirp3-HD-Kore` voice), not pre-generated `audio_assets`.
- `ExerciseView` accepts a **`preview` prop** — admin `ExercisePreview` reuses the same renderer.

Reuses shared `FuriganaText`, `Button3D`, `Sheet`, the STT stream
([`28`](28-feature-voice-translator.md)), and the audio idb cache (`lesson-audio` store).

---

## 3. Screen gallery — one mockup per type, with states

> Each renderer receives `content` (no answers) + `disabled` (true after grading) + `onAnswer`.
> "Pre-answer" and "graded" states shown where they differ.

> **Token tiles are universal.** Every JA sentence/phrase is rendered as a row of `[ JA / romaji ]`
> tiles from the content **token map** (`tokens` + aligned `token_romaji`,
> [`backend/docs/38`](../../backend/docs/38-learning-content-model.md) §4.2) via the shared
> `TokenTile`/`TokenRow`. `mcq`/`fill_blank` tile the sentence and blank `tokens[blank_index]`
> (server-masked to `"___"`); `speak` shows **boxed** tiles and colors each **green live** as the
> partial transcript matches it; `build`/`listen` reorder via **drag-and-drop** (`@dnd-kit`, touch +
> pointer) plus tap-to-add/remove; `match_pairs` tiles show 私 / watashi, accept **either column
> first**, animate **only the just-matched pair**, and fire a haptic pulse. A token map absent
> (legacy items) → fall back to the full `romaji` line.
>
> **Audio without TTS assets:** a 🔊 button (target sentence + result banner) speaks the JA via the
> browser's `speechSynthesis` (`ja-JP`) so a learner can hear it before/after answering — no backend
> audio asset required. **Bilingual:** explanations, sentence **meanings** (`meaning_id`/`meaning_en`,
> shown as "Meaning: …" in the result banner) and cues (`prompt_en`/`instruction_en`) follow the
> learner's `lang`; the JA + romaji are shared. The result banner reads "Nicely done!"/"Almost!",
> keeps correct items colored, and exposes 🔊 + report + an explanation reveal.

### 3.1 `mcq` — sentence-completion (fill the blank from JA options)
> **Not a meaning/translation quiz** (those are forbidden, [`backend/docs/38`](../../backend/docs/38-learning-content-model.md) §3).
> The stem is a Japanese sentence with a blank (`content.sentence_id`); the options are Japanese
> words that fill it. The full answer sentence (`content.ja`) is only revealed in the result banner.
```text
┌────────────────────────────────┐        ┌────────────────────────────────┐
│ Lengkapi kalimatnya             │        │ Lengkapi kalimatnya             │
│  きょうは とても ____ です。     │        │  きょうは とても ____ です。     │
│                                 │        │                                 │
│  ┌───────────┐ ┌───────────┐    │        │  ┌───────────┐ ┌───────────┐    │
│  │ さむい  A │ │ さむく  B │    │        │  │ さむい✓ A │ │ さむく  B │    │
│  └───────────┘ └───────────┘    │ ◀ pick │  └───────────┘ └───────────┘    │
│  ┌───────────┐                  │        │  ┌───────────┐                  │
│  │ さむくて C│                  │        │  │ さむくて✗C│ ◀ wrong pick shakes
│  └───────────┘                  │        │  └───────────┘                  │
│   ╔════════════════════════╗    │        │   (result banner slides up §7)  │
│   ║        PERIKSA         ║    │        │                                 │
└────────────────────────────────┘        └────────────────────────────────┘
```
- JA options are tappable cards; one selected (raised/tinted) → `PERIKSA` enables. Optional 🔊 on the
  stem. **Submitted = `{index}`** (chosen option index; the server also tolerates `{option_id}`).
  Graded: correct card turns washi-green ✓, a wrong pick turns coral ✗ + the correct one highlights;
  the banner reveals the full sentence `ja` + romaji. Keyboard: A–D / arrows.

### 3.2 `match_pairs` — word matching
```text
┌────────────────────────────────┐   selecting:        matched pair locks:
│ Cocokkan pasangan               │   ┌────────┐        ┌────────┐
│  ┌──────────┐   ┌────────────┐  │   │ Buku ◉ │──┐     │ Buku  ✓│
│  │  Buku    │   │ ほん  (hon) │  │   └────────┘  │     └────────┘  (both fade to green,
│  ├──────────┤   ├────────────┤  │   ┌────────┐ ◀─┘     ┌────────┐   then disappear)
│  │  Koran   │   │ しんぶん    │  │   │ ほん ◉ │        │しんぶん │
│  ├──────────┤   ├────────────┤  │   └────────┘        └────────┘
│  │  Majalah │   │ ざっし      │  │   wrong link:  both flash coral + shake, deselect
│  └──────────┘   └────────────┘  │
│  4/6 cocok                      │   progress within the item (pairs matched)
│   ╔════════════════════════╗    │
│   ║   PERIKSA (auto saat    ║    │   auto-completes when all pairs matched
│   ║      semua cocok)       ║    │
└────────────────────────────────┘
```
- Two columns (gloss ↔ JA). Tap a left tile then a right tile → if a real pair, both lock green and
  recede; else flash coral + shake. Romaji hint under each JA (toggle). Submitted = the full pairing
  map. Completes the item when all pairs matched (no separate PERIKSA needed; CTA shows "LANJUT").

### 3.3 `build_sentence` — order/grammar (arrange tiles)
```text
┌────────────────────────────────┐
│ Susun kalimat: "Ada pesta…"     │   🔊 (optional model audio)
│  answer line ───────────────    │
│  ┌─────┐┌──┐┌────────┐          │   tap a tray tile → moves up to the line
│  │ 31日 ││に││パーティー│ _ _ _  │   tap a line tile → returns to the tray
│  └─────┘└──┘└────────┘          │
│  ── word bank ──                │
│  ┌──┐ ┌──────┐ ┌────┐ ┌──────┐  │
│  │が│ │あります│ │の │ │ です │  │   distractor tiles included
│  └──┘ └──────┘ └────┘ └──────┘  │
│  romaji hint: sanjūichinichi ni…│   per-tile romaji (toggle)
│   ╔════════════════════════╗    │
│   ║        PERIKSA         ║    │   enabled when the line is non-empty
└────────────────────────────────┘
```
- Word-tile tray → answer line; reorderable by tap-out/tap-in. Submitted = token order. Graded:
  correct order locks green; wrong shows the corrected order in the banner. (Same renderer powers
  grammar "ordering" items — it's an order-tokens problem.)

### 3.4 `translate_word` — produce JA
```text
┌────────────────────────────────┐
│ Tulis dalam bahasa Jepang       │
│            🍍🧀                  │   optional image/icon, or a gloss word
│           "makanan"             │
│  ┌────────────────────────────┐ │
│  │ ketik di sini…             │ │   JA input; IME or kana keypad
│  └────────────────────────────┘ │
│  [あ aA] kana keypad toggle     │   helper for non-IME devices (nice-to-have)
│   ╔════════════════════════╗    │
│   ║        PERIKSA         ║    │
└────────────────────────────────┘
```
- Free JA input; server normalizes (kana/long-vowel tolerant, alias set). Graded banner reveals the
  accepted answer(s) + romaji.

### 3.5 `listen_choose` — listening (audio)
```text
┌────────────────────────────────┐
│ Ketuk yang kamu dengar          │
│        ┌──────────────┐         │
│        │   🔊  ▶       │         │   big play; tap to replay
│        │   〜〜〜〜〜  │         │   waveform affordance
│        └──────────────┘         │
│        [ 🐢 PELAN ]             │   SLOW variant (separate audio asset)
│  ── assemble (tiles) ──         │   reuses build_sentence tile UI
│  ┌──────┐┌────┐┌──────┐┌──────┐ │
│  │スペイン││ご ││ の  ││どう… │ │
│  └──────┘└────┘└──────┘└──────┘ │
│   ╔════════════════════════╗    │
│   ║        PERIKSA         ║    │
└────────────────────────────────┘
```
- Audio-first; no JA shown until graded (then it appears with furigana+romaji). SLOW = 🐢. Romaji
  hints on tiles optional (off by default for listening, so it stays a listening task).

### 3.6 `speak_repeat` — speaking (mic + STT)
```text
  idle:                       listening:                   processing / result:
┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
│ Ucapkan kalimat ini   │   │ Mendengarkan…         │   │ Memeriksa…            │
│ 三十一日にパーティー   │   │ 三十一日にパーティー   │   │ kamu: さんじゅういち… │
│  が あります。 🔊      │   │  が あります。         │   │                       │
│ (romaji + meaning)    │   │   ▁▃▅▇▅▃▁  (VAD)      │   │  ✓ Bagus! / ↻ Coba…  │
│      ╭───────╮        │   │      ╭───────╮        │   │   (Jun thinking)      │
│      │  🎤   │        │   │      │  ⏹   │ tap stop │   │                       │
│      ╰───────╯        │   │      ╰───────╯        │   │                       │
│  [ Lewati ]           │   │  auto-stops on pause  │   │                       │
└──────────────────────┘   └──────────────────────┘   └──────────────────────┘
```
- One-tap flow: tap 🎤 → stream STT → VAD auto-stop (or ⏹, 30s cap) → submit transcript → graded
  (kana-normalized vs expected reading, reuse F5 [`27`](27-feature-kanji-rich-review.md) §5a).
  `Lewati` (skip) reveals without penalty. Mic-permission denied → inline help + "ketik saja"
  fallback to a text input. Honors no-autoplay; announces mic state for a11y.

### 3.7 `fill_blank` — particle/word in context
```text
┌────────────────────────────────┐
│ Lengkapi partikelnya            │
│   わたし ___ がくせい です。     │   blank is an inline input chip
│            [ ___ ]              │
│   ┌──┐ ┌──┐ ┌──┐ ┌──┐           │   optional quick-chips (は/が/を/に)
│   │は│ │が│ │を│ │に│           │   or free type
│   └──┘ └──┘ └──┘ └──┘           │
│   ╔════════════════════════╗    │
│   ║        PERIKSA         ║    │
└────────────────────────────────┘
```

### 3.7a Candidate bar on typed answers (`KanaField`) — spec 003

Every typed answer field (`fill_blank`, `transform`, `translate_word`, the typed fallback of
`speak_repeat`) is a `KanaField`: romaji becomes hiragana as it is typed, and a **candidate bar**
sits directly above the field, like a Japanese keyboard.

```text
│  ( 学生 ) ( 星 ) ( 正 ) ( ガクセイ )      │   candidate bar — 44px, scrolls sideways
│  ┌────────────────────────────────┐   │
│  │ わたしはがくせい                  │   │   tap 学生 → わたしは学生
│  └────────────────────────────────┘   │
```

| Rule | Behaviour |
|------|-----------|
| What is converted | the run of hiragana at the end of the field (`trailingKana`), i.e. what was typed since the last choice |
| Candidates | library words whose reading is the end of that run, longest first; then words that start with its tail (`がくせ` → 学生); then the katakana spelling, computed in the browser |
| Source | `GET /ime/candidates?q=` (`entities/ime`), debounced 150 ms, cached; a failed request only means fewer candidates |
| Choosing | replaces exactly `replace` trailing characters with the surface; focus stays in the field |
| Quiet states | field empty, ends with a romaji letter / kanji / space, disabled, or the OS IME is composing → no chips; the bar keeps its height so nothing jumps |
| Kanji recall | the same bar is on the kanji recall input (`features/kanji/components/KanaInput`), with two differences because the answer there is a reading: words containing the card's kanji are never offered, and a picked word is checked as its reading (`toReading`) — see `frontend/docs/27` §4 |

Pure logic in `shared/lib/ime.ts` (`ime.test.ts`); rendered behaviour in `KanaField.test.tsx`.

### 3.8 `transform` — conjugate / change form
```text
┌────────────────────────────────┐
│ Ubah ke bentuk lampau (〜ました) │
│   たべます  →  [ ________ ]     │
│   romaji: tabemasu →            │
│   ╔════════════════════════╗    │
│   ║        PERIKSA         ║    │
└────────────────────────────────┘
```

---

## 4. Per-type contract (props · submit shape · audio · romaji)

| type | submit shape | audio | romaji hints | graded reveal |
|------|--------------|-------|--------------|---------------|
| `mcq` | `{ index }` (tolerates `{ option_id }`) | optional stem | on option JA | correct card + wrong pick + full `ja` |
| `match_pairs` | `{ pairs: {left:ja} }` | optional per tile | under each JA | auto-locks |
| `build_sentence` | `{ order: [token_index…] }` | optional model | per tile (`token_romaji`) | corrected order |
| `translate_word` | `{ text }` | optional | n/a (input) | accepted answers |
| `listen_choose` | `{ order: [token_index…] }` | **required** (degrades if null) | tiles off by default | JA revealed |
| `speak_repeat` | `{ spoken_text }` | **prompt** (degrades if null) | under JA | transcript vs expected |
| `fill_blank` | `{ text }` | optional | n/a (blank hidden) | answer + romaji |
| `transform` | `{ text }` | optional | on base | answer + romaji |

Romaji hint visibility is a global Zustand toggle (off/on); **explanations always include romaji**
regardless ([`backend/docs/38`](../../backend/docs/38-learning-content-model.md) §5.2).

---

## 5. Runner

```tsx
// features/lessons/player/LessonPlayer.tsx
export function LessonPlayer({ chapterId }: { chapterId: string }) {
  const { data: s } = useLessonSession(chapterId);          // frozen, resumable
  const answer = useAnswerExercise();
  const xp = useLessonXp();
  const [i, setI] = useState(0);
  const [result, setResult] = useState<AnswerResult | null>(null);

  const ex = s?.exercises[i];
  const submit = async (a: unknown, spokenText?: string) => {
    const r = await answer.mutateAsync({ exerciseId: ex!.id, sessionId: s!.session.id,
                                         answer: a, spokenText });
    setResult(r);
    if (r.correct) xp.award(r.xp);          // optimistic XP burst (§6), reconciled from /me
  };
  const next = () => {
    setResult(null);
    i + 1 < s!.exercises.length ? setI(i + 1) : finish();   // → CompletionScreen
  };
  // render <PlayerHeader/> + <ExerciseView ex disabled={!!result} onAnswer={submit}/>
  //        + (result ? <ResultBanner/> : <Button3D>PERIKSA</Button3D>) + <XpBurst/>
}
```
- **Server-authoritative**: never grade client-side; `result` (correct + expected + explanation +
  xp + source) comes from `/answer`. Resumable via the frozen session
  ([`backend/docs/42`](../../backend/docs/42-lessons-delivery-api.md) §3).

---

## 6. XP & gamification moments (the earn animation)

XP is real (server, [`backend/docs/33`](../../backend/docs/33-streak-and-activity.md)); the client
plays the *feel*. Choreography (all transform/opacity; reduced-motion → numbers update with no
motion):

```text
correct answer:                 combo building:              completion roll-up:
  ┌───────────┐                  "Combo ×3 🔥"  near header     header genki/streak pulse,
  │  +10 XP ↑ │  floats up,       (in-session correct streak,    XP bar fills L→R with a
  └───────────┘  fades            separate from daily streak)    count-up 0→total, then 級
   progress bar tick + Jun        wrong answer → combo resets    rank chip nudges if leveled
   "yatta" micro-bounce
```

- **`XpBurst`**: a `+N XP` chip springs up from the answered card and fades; the header progress bar
  ticks; Jun does a micro-bounce. Lazy-loaded; pure transform/opacity.
- **Combo**: an in-session correct streak (`×2, ×3…`) shows near the header and can scale XP
  (server decides the multiplier; client just displays `r.xp` + `r.combo`). Resets on a miss.
- **Completion roll-up** (§8): the big moment — XP count-up, accuracy ring, time, and 級/genki
  deltas, reusing the streak-celebration pattern ([`25`](25-motion-and-gamification.md),
  [`29`](29-notification-system.md)).

---

## 7. Result banner (correct vs wrong)

```text
   CORRECT                              WRONG
┌────────────────────────────────┐  ┌────────────────────────────────┐
│ ✓ Benar!            +10 XP      │  │ ✗ Hampir!                       │
│ 本 = Buku (ほん · hon)          │  │ Jawabanmu: Air                  │
│ 💡 〜 dipakai utk…  (romaji)    │  │ Jawaban benar: Buku (ほん·hon)  │
│ 📎 Bab 2 · p.17   [Tanya?] 👍👎 │  │ 💡 …penjelasan + romaji…        │
│   ╔══════════════════════════╗  │  │ 📎 Bab 2 · p.17   [Tanya?] 👍👎 │
│   ║         LANJUT          ║  │  │   ╔══════════════════════════╗  │
│   ╚══════════════════════════╝  │  │   ║         LANJUT          ║  │
└────────────────────────────────┘  └────────────────────────────────┘
```
- Slides up over the action bar; green (correct) / coral (wrong) accent. Explanation is the
  **stored** bilingual text with romaji — instant, no network. `📎` source chip opens the reader at
  `(source_id, page)` via merge-back ([`backend/docs/40`](../../backend/docs/40-content-merge-back-and-chapter-read.md)).
  `[Tanya?]` = "ask why" (§ below). `👍/👎` = learner report (§9).

**"Ask why" sheet** (`ExplainSheet`): tap `Tanya?` → bottom sheet with a free question →
`POST :explain` (server returns cached or a one-time LLM answer, then caches). Jun "think" spinner on
miss; shows body + romaji.

---

## 8. Completion screen

```text
┌────────────────────────────────┐
│            🎉  Jun melompat      │   mascot celebration (lazy lottie/confetti)
│         "Pelajaran selesai!"    │
│                                 │
│   ╭───────╮ ╭───────╮ ╭───────╮ │
│   │  XP   │ │ Tepat │ │ Waktu │ │   count-up · accuracy ring · time
│   │  +80  │ │  88%  │ │ 3:25  │ │
│   ╰───────╯ ╰───────╯ ╰───────╯ │
│   級: 9級 ▰▰▰▰▱  +80 menuju 8級 │   rank progress bar (martial-arts flavor, not JLPT)
│   🔥 12 hari · ⚡ genki +5       │   streak + genki deltas
│   ─ item yang perlu diulang ─   │   optional: missed items re-queued (open q §11)
│   ╔══════════════════════════╗  │
│   ║         LANJUT          ║  │   3D → back to path (chapter progress updated)
│   ╚══════════════════════════╝  │
│   [ Ulangi yang salah ]         │   secondary: redo missed items
└────────────────────────────────┘
```
- Numbers come from the server (XP, accuracy, time, rank). The XP card counts up; the accuracy ring
  draws; the rank bar fills. Reduced-motion → final values, no animation.
- **A lesson = one chapter PART** ([`backend/docs/42`](../../backend/docs/42-lessons-delivery-api.md) §3).
  The completion screen shows **Bagian k/N** + the part's **perfect/⭐ stars** (from `answer`'s
  `perfect`/`stars`); the CTA is "Lanjut ke bagian berikutnya" → the next part, **unless** this was
  the last part (`chapter_done`), which adds the bigger chapter-complete burst from
  [`31`](31-feature-lessons-path.md) §1.4.

---

## 9. Learner report (feedback) — **validated before it changes anything**

> Important process rule: a learner 👎/report is a **signal, not an edit**. It is **queued as
> `pending`** and **must be validated by an admin** before it flags an item or triggers the LLM
> "improve" API ([`backend/docs/41`](../../backend/docs/41-content-review-and-improvement.md) §1–§3,
> admin [`33`](33-admin-content-studio.md)). We never let a single user's tap auto-mutate shared
> content.

```text
   tap 👎 →  ReportSheet                       after submit:
┌────────────────────────────────┐        ┌────────────────────────────────┐
│ Ada yang salah?                 │        │ ✓ Terima kasih!                 │
│ ◯ Jawaban salah                 │        │ Laporanmu akan ditinjau dulu    │
│ ◯ Audio buruk                   │        │ sebelum kami perbaiki.          │
│ ◯ Salah ketik / typo            │        │   (no immediate content change) │
│ ◯ Membingungkan                 │        └────────────────────────────────┘
│ ◯ Lainnya …                     │
│ ┌────────────────────────────┐  │
│ │ komentar (opsional)        │  │        👍 = quick positive (no sheet),
│ └────────────────────────────┘  │        just a toast + optimistic store.
│   ╔══════════════════════════╗  │
│   ║         KIRIM           ║  │  → POST /lessons/exercises/:id/feedback
│   ╚══════════════════════════╝  │     { vote:"down", reason, comment } → status=pending
└────────────────────────────────┘
```
- 👍 is a one-tap positive (fire-and-forget). 👎 opens `ReportSheet` with reason chips + optional
  comment → `POST :feedback`. The confirmation **sets expectations**: it's a report under review, not
  an instant fix. Idempotent per (user, exercise). Feeds the admin validation queue
  ([`33`](33-admin-content-studio.md) §) — only **validated** reports flag the item / enable AI-improve.

---

## 10. Errors / quota / offline / a11y

- **Online-only** (server grades) — offline shows the ADR-F4 empty state ("butuh internet untuk
  belajar"); the path itself stays viewable ([`31`](31-feature-lessons-path.md)).
- `quota_exceeded` only affects **`explain`** (answering + reporting are free). `upstream_unavailable`
  on STT/explain → retry affordance.
- Audio fetch fail → "audio tidak tersedia"; non-audio items still answerable; listening/speaking
  items offer retry.
- **a11y:** every tile/option is a real button with a label; mic state announced (`aria-live`); JA in
  `lang="ja"`; focus order top→bottom; 44px targets; color never the only signal (✓/✗ icons too).

---

## 11. Acceptance criteria

| AC | Test |
|----|------|
| Each of the 8 types renders pre-answer + graded states + submits the right shape | per-type `*.test` + e2e |
| Result + explanation come from server; romaji always present | `ResultBanner.test` |
| XP burst on correct; combo resets on miss; reduced-motion parity | `XpBurst.test`, `a11y.reducedmotion.test` |
| match_pairs auto-completes; wrong link shakes then deselects | `MatchPairsView.test` |
| speak: idle→listening→auto-stop→submit; mic-denied fallback to text | `SpeakRepeatView.test`, e2e |
| listen: SLOW plays slow asset; JA hidden until graded | `ListenChooseView.test` |
| "Ask why" cached on 2nd identical question | `ExplainSheet.test` |
| 👎 report is queued (status pending) + shows "akan ditinjau"; no content change client-side | `ReportSheet.test` |
| Completion roll-up shows server XP/accuracy/time/rank | `CompletionScreen.test` |
| Session resumes after reload at the same item | `lessons.resume.spec` |

## 12. Open questions
- Re-queue missed items at lesson end vs a separate "Ulangi yang salah" pass.
- Word-by-word audio highlight when `words` timings exist (nice-to-have).
- Hearts/energy gating vs genki ([`backend/docs/12`](../../backend/docs/12-security-and-quota.md)).
- Kana keypad helper for `translate_word`/`fill_blank` on non-IME devices.

> Sibling: path [`31-feature-lessons-path.md`](31-feature-lessons-path.md) · admin (report validation +
> improve) [`33-admin-content-studio.md`](33-admin-content-studio.md) · backend delivery
> [`42`](../../backend/docs/42-lessons-delivery-api.md) · review/validate
> [`41`](../../backend/docs/41-content-review-and-improvement.md) · design system
> [`03`](03-design-system.md) · motion [`25`](25-motion-and-gamification.md).
