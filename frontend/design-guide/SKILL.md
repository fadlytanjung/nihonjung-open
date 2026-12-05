---
name: nihonjung-design
description: Use this skill to generate well-branded interfaces and assets for NihonJung, either for production or throwaway prototypes/mocks/etc. Contains essential design guidelines, colors, type, fonts, assets, and UI kit components for prototyping. NihonJung is a private, RAG-grounded Japanese-learning companion PWA — soft, friendly, Duolingo-tactile, with a 藍 indigo + 桜 sakura palette (no gold, no Duo green).
user-invocable: true
---

Read the `README.md` file within this skill, and explore the other available files.

If creating visual artifacts (slides, mocks, throwaway prototypes, etc), copy assets out and
create static HTML files for the user to view. If working on production code, you can copy assets
and read the rules here to become an expert in designing with this brand.

Key files:
- `README.md` — full context, content fundamentals, visual foundations, iconography, index.
- `colors_and_type.css` — all design tokens (Kintsugi/Ink palette, semantic surfaces, type scale,
  radius, shadow, motion) + the furigana engine. Import this in any artifact.
- `preview/` — small specimen cards (colors, type, components, brand monogram).
- `ui_kits/pwa/` — interactive recreation of the PWA + reusable JSX components. Start at
  `ui_kits/pwa/index.html`; lift `components.jsx` primitives and the screen patterns.

Brand essentials to honor:
- **Soft, friendly, Duolingo-tactile — its own colors.** Chunky **3D buttons** (bright face over a
  darker `-edge` base; press depresses with no layout shift). **NO gold, NO Duolingo green.**
- **Dark-native canvas, content-first.** Ink `#13141C` ground, cream `#F5F3EE` text. **Indigo**
  `#5061E6` primary; **Sakura pink** `#FF6B9D` reward accent (streak/mastery); **Sky** `#2F9BE8`
  secondary/voice; **Teal** `#13B6A6` success; **Crimson** error.
- **Soft rounded type:** Baloo 2 (display/logo), Open Sans (UI body, from Google Fonts),
  Zen Maru Gothic (Japanese). Import `colors_and_type.css` (which pulls in `fonts.css`).
- **Japanese is the hero**; furigana is first-class (`<ruby>/<rt>`, off/smart/all). Bilingual ID/EN
  glosses, muted. **Never** surface JLPT/exam framing.
- **Phone-first PWA**, `max-w-480px` column on desktop too. Lucide icons + a small semantic emoji set.
- Signature components: the indigo-stripe **RAG "Grounded Context"** card and the Sky **voice
  waveform** (Y-axis only).

If the user invokes this skill without other guidance, ask them what they want to build or design,
ask some questions, and act as an expert designer who outputs HTML artifacts _or_ production code,
depending on the need.
