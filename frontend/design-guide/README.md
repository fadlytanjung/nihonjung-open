# NihonJung — Design System

> **峠 (Tōge) — the mountain pass.** NihonJung is a private, focused, RAG-grounded Japanese
> companion **PWA** for the owner plus a few allow-listed testers — a friendly bridge to living and
> working in Japan. This folder is the design system: tokens, typography, visual foundations,
> content rules, and a high-fidelity UI kit you can compose into mocks and production work.

---

## What this product is

NihonJung blends **Nihon (日本)** with **Jung** — a deeply personal journey of *internalizing*
Japanese. The brand rests on the **Tōge (峠 · mountain pass)** metaphor: you are on one side of the
mountain; Japan is on the other, and the app is the cheerful companion that guides you up and over
the pass. The palette tells a Japanese color story — **藍 (Ai · indigo)**, Japan's classic dye, as
the hero, and **桜 (Sakura · cherry-blossom pink)** as the reward/streak accent.

It is **speaking-first**: capture mic audio, stream it to a server proxying Gemini Live, and get
conversational practice, two-way interpretation, kanji SRS, grammar drills, a RAG tutor grounded
in the owner's own PDFs/slides, and a furigana reader.

Principles that shape every screen:

- **Mobile-first PWA.** Installable, offline-tolerant. On desktop it is the *same* UI centered in
  a `max-w-[480px]` column with dark gutters — **never** a separate desktop layout.
- **Friendly, soft, tactile — its own colors.** The interaction style is playful and Duolingo-tactile
  (chunky **3D buttons**: a bright face over a darker `-edge` base that depresses on press), but the
  hues are NihonJung's own — **NOT Duolingo green, and no gold anywhere.**
- **Dark-native, content-first.** A deep **ink** canvas (`#13141C`) keeps the Japanese (high-contrast
  **cream**) the hero. **Indigo** `#5061E6` is the primary/brand; **Sakura pink** `#FF6B9D` is the
  reward accent (streak 🔥, mastery 🌸); **Sky** `#2F9BE8` is secondary/voice; **Teal** `#13B6A6` is
  success (deliberately not lime green); **Crimson** is error. An accessible **light "paper" mode** exists.
- **Soft, rounded type.** Display/logo = **Baloo 2**; UI body = **Open Sans** (from Google Fonts);
  Japanese = **Zen Maru Gothic** (rounded kanji). No rigid strokes.
- **Bilingual (ID / EN), Japanese always preserved.** UI chrome and glosses switch between
  Indonesian and English; Japanese text is never translated, only optionally furigana'd.
- **No JLPT level in the UI — ever.** "N4/N5" is internal grounding metadata only. Copy frames the
  app as a focused *companion*, never an *exam-prep* tool. (CI test `copy.no-jlpt`.)

### Feature surface (F1–F14)
Speaking session · Two-way Interpreter/Translator · Kanji SRS deck (FSRS) · Spoken-reading drill ·
Grammar drills · RAG grammar tutor (cited answers) · Furigana reader (tap-to-define) · Learner
Dashboard (streak / genki / mastery) · Admin cost & quota panel · Google login (invite-only).

---

## Sources used to build this design system

Derived from a **specs-driven** repository (no app code or image assets yet) plus the supplied
brand brief. The visual language is reconstructed faithfully from the normative design docs +
the Kintsugi/Ink identity.

- **GitHub:** [`fadlytanjung/nihonjung-open`](https://github.com/fadlytanjung/nihonjung-open)
  - `frontend/docs/03-design-system.md` — tokens, component inventory, furigana engine
  - `frontend/docs/25-motion-and-gamification.md` — motion tokens, gamification mechanics, mascot
  - `frontend/docs/26-wireframes-and-ux-flows.md` — low-fi ASCII wireframes of every screen
  - `frontend/docs/12–19` — per-feature UI specs (speaking, translator, kanji, drills, tutor, reader, dashboard, admin)
  - `frontend/docs/11-i18n.md` — bilingual model + the copy/voice rule
- **Brand brief** (Kintsugi × Tōge identity): color tokens, type scale, RAG-card / voice-waveform /
  smart-furigana component rules, "Jung Pass" monogram concept.

> If you have access, explore the repo further — the per-feature docs (`12`–`19`) carry
> component/hook breakdowns and acceptance criteria deeper than this summary.

> **Direction note.** This identity is NihonJung's own: a friendly, soft, Duolingo-*tactile* feel
> (chunky 3D buttons) with a Japanese color story — **藍 indigo** primary + **桜 sakura** accent.
> There is **no gold** and **no Duolingo green** anywhere; those were explicitly ruled out.

---

## Content fundamentals — how NihonJung writes

**Voice:** a quiet, encouraging *companion* — focused and purposeful, never an examiner. The app
walks beside you over the pass.

- **"You" / second person, calm imperative.** Buttons are verbs: *"Review 24 cards", "Hold to
  talk", "Show answer", "End & get feedback", "+ Add to SRS"*. Short, action-first, unhurried.
- **Encouraging, never shaming.** Mistakes get a gentle correction, not a scolding: a wrong answer
  shows the fix inline (*"try: 〜と申します"*), a broken streak says *"let's restart"* — there is an
  explicit guardrail against guilt loops.
- **Bilingual, Japanese-led.** Japanese is the hero string (big, cream); the ID/EN gloss sits under
  it (small, muted). e.g. `店員: いらっしゃいませ` → *"Selamat datang"*. Indonesian copy is
  first-class (`Bicara · Terjemah · Kanji · Belajar · Kamu`) — never assume English length.
- **No exam framing.** Avoid "JLPT", "N4/N5", "exam", "sensei". Prefer "practice", "companion",
  "go further". Internal grounding levels never surface in the UI.
- **Casing.** Sentence case for body and labels; **UPPERCASE only** for the small tracked section
  labels (e.g. `GROUNDED CONTEXT`, `VOICE SESSION`). Big numbers/Kanji use the display size.
- **Emoji & glyphs, semantic not decorative.** A small fixed set: 🔥 streak, ⚡ genki/quota,
  📚 grounded source, 💡 rule/tip, 📎 citation, 🇯🇵/🇮🇩 language. CJK glyphs double as section icons
  (㊐ kanji, 文 grammar, 声 voice, 読 reading, 訳 translate) — rendered in the JP font, in indigo or
  cream, never as loud color blocks.

---

## Visual foundations

**Overall feel:** friendly, soft, tactile, confident. Rounded shapes, chunky 3D buttons, a bright
indigo backbone with a single warm sakura accent. Playful like Duolingo to *touch*, but its own
calm dark canvas keeps the Japanese content the hero.

- **Color.** Hero **Indigo** `#5061E6` (藍, primary/brand/3D button) with edge `#3A47C2`; **Sakura
  pink** `#FF6B9D` (桜) is the reward accent — streak 🔥, mastery 🌸, celebration; **Sky** `#2F9BE8`
  is secondary/links/voice; **Teal** `#13B6A6` is success/correct (deliberately *not* lime green);
  **Crimson** `#F0484D` is error/quota; **Orange** `#FF8A3D` is caution. Neutrals: **Ink** `#13141C`
  canvas, **Cream** `#F5F3EE` text, stepping `bg-main → surface-card → surface-card-2`. **No gold,
  no Duo green.** SRS ratings and quota health each map to a fixed hue.
- **Dark mode is the default.** A full **light "paper" mode** exists via `[data-theme="light"]`.
- **Typography — soft & rounded.** Display/logo/buttons = **Baloo 2** (rounded, chunky, Duolingo-
  feather-like); UI body = **Open Sans** (from Google Fonts, all
  weights); Japanese = **Zen Maru Gothic** (rounded kanji). Scale: **Display 48px** standalone Kanji;
  **H1 24px** module titles; **Body 18px** with `line-height 1.85` so furigana never clips;
  **Annotation 13px** muted for glosses & `source_id`.
- **Furigana is a first-class typographic feature.** Real `<ruby>`/`<rt>` (`rt` is `0.5em`, muted,
  non-selectable). Three modes: **off / all / smart**. Smart mode renders furigana at `opacity:0`
  and reveals on tap — instant self-testing before lookup.
- **Shape & radius.** Extra-round and friendly — `--radius-lg: 20px` for cards/sheets, `--radius-md:
  14px` for inputs/chips/buttons, `--radius-full` for pills/the voice ring.
- **The signature 3D button.** Bright face over a darker `-edge` base (`box-shadow: 0 5px 0 edge`);
  on `:active` the face drops `top: 5px` and the shadow collapses — it depresses with no layout shift.
  Primary = indigo, accent = sakura, voice = sky; ghost/secondary are flat.
- **Cards & elevation.** Soft, low, two-layer shadow on dark (`--shadow-card`). The signature card is
  the **RAG "Grounded Context" card**: surface-card background, a solid **4px indigo left stripe**
  (`.source-stripe`) anchoring it as custom source material, an uppercase `GROUNDED CONTEXT` label and
  a `[source_id: #023]` chip.
- **Accent seam.** A thin sakura rule / underline marks streaks, mastered items and rewards — sparingly.
  Use `--glow-accent` / `--glow-primary` for a faint halo on "mastered"/active states.
- **Voice aura.** The Gemini Live session shows a minimalist, non-skeuomorphic waveform in **Sky**.
  Bars scale on the **Y-axis only** (volume), stationary on X to avoid layout shift / protect low-end
  mobile perf. A `--glow-voice` halo pulses while listening.
- **Hover / press.** Hover = subtle `brightness(1.05)` or a step to `surface-card-2`, never a hue
  swap. Press = the 3D depress (`top` + shadow collapse). Disabled = desaturated + `--text-faint`.
  Focus = a 3px sky outline with offset, always visible.
- **Backgrounds.** Flat, matte, calm — **no gradients, no photography, no busy textures.** Imagery,
  when present, is the geometric **Tōge mark** (rounded twin peaks + a sakura path), not stock photos.
- **Motion.** Purposeful and quiet — **no bounce, no confetti storms.** Tokens: `--ease-out` /
  `--ease-soft`, `--dur-fast 140ms` / `--dur-base 240ms`. Signatures: card flip (`rotateY`) for SRS
  reveal, a gentle sakura flash on "correct/mastered", a soft horizontal nudge (not a harsh shake) on
  "again", the voice aura's Y-axis pulse, a daily-goal ring sweep. Animate **transform/opacity
  only**; everything is suppressed under `prefers-reduced-motion`.
- **Layout.** One phone-first column, `max-w-[480px]`, content padding `px-4`. Primary actions live
  in the **bottom third** (thumb zone). A 5-item bottom tab bar (Speak · Translate · Kanji · Learn ·
  You) sits **inside** the column. `min-h-dvh`; `env(safe-area-inset-*)` padding for installed PWAs.
  Bilingual labels wrap to two lines max; long file names truncate with a tooltip.

---

## Iconography

- **Primary set: [Lucide](https://lucide.dev).** Loaded from CDN, rendered as inline SVG — consistent
  ~1.75px stroke, rounded caps/joins, which suits the soft-rounded brand. Stroke icons are tinted
  `--text-muted` (cream at rest) and `--primary` / `--accent` when active. Decorative icons are `aria-hidden`;
  actionable ones get an `aria-label`.
- **Emoji as semantic glyphs** — a small fixed, *meaningful* set: 🔥 streak, ⚡ genki/quota,
  📚 grounded source, 💡 rule/tip, 📎 citation, 🇯🇵/🇮🇩 language. Used inline, never as big color tiles.
- **CJK characters as section/tab icons:** ㊐ kanji, 文 grammar, 声 voice, 読 reading, 訳 translate —
  in the JP font, indigo or cream.
- **No bespoke hand-drawn icon illustrations.** The brand leans on Lucide + the emoji/CJK vocabulary.
- **Logo / mark — placeholder ⚠️.** The repo ships no logo files. The **Tōge mark** (soft circle,
  rounded twin peaks forming N/J, a sakura-pink path cresting the pass) is rendered as a CSS/SVG
  placeholder beside a **Baloo 2 wordmark**. See the ask at the end — we need the real mark art.

---

## Substitutions & flags

- **Fonts:** all four families load from the Google Fonts CDN: **Open Sans** (UI body) and
  **Nunito** via `fonts.css`, **Baloo 2** (display) and **Zen Maru Gothic** (JP) via the pages. No
  font files are bundled in this repository.
- **Icons:** Lucide via CDN — chosen to match the soft-rounded brand.
- **Tōge mark / logo:** geometric placeholder (no source art exists). **Flagged.**

---

## Index — what's in this folder

| Path | What it is |
|------|------------|
| `README.md` | This file — context, content + visual foundations, iconography, index |
| `colors_and_type.css` | All tokens as CSS vars (Kintsugi/Ink palette, semantic surfaces, type scale, radius, shadow, motion) + furigana engine |
| `SKILL.md` | Agent-Skill manifest so this system can be used inside Claude Code |
| `preview/` | Small specimen cards rendered in the Design System tab (colors, type, components, spacing, brand) |
| `ui_kits/pwa/` | High-fidelity recreation of the NihonJung PWA — interactive screens + reusable JSX components. Start at `ui_kits/pwa/index.html` |

> No `slides/` — the product ships no slide template, so none was created.

---

*Built from specs + brand brief — no production code or image assets existed at build time. Treat
the component visuals as a faithful realization of the Kintsugi/Ink identity, ready to iterate.*
