# NihonJung — PWA UI Kit

A high-fidelity, interactive recreation of the **NihonJung** companion PWA in the soft, friendly
藍-indigo × 桜-sakura identity (chunky 3D buttons, no gold). Phone-first, dark-native, bilingual.
Open **`index.html`** and tap through the bottom tab bar.

## Run
Just open `index.html` (it loads React + Babel + Lucide from CDN). No build step.

## Screens (bottom tabs)
| Tab | File | What it shows |
|-----|------|---------------|
| **You** (君) | `screens-home.jsx` → `DashboardScreen` | Home: daily-goal ring, 🔥 streak + ⚡ genki tiles, "峠 over the pass" progress, today's actions, 🌸 mastery grid |
| **Kanji** (㊐) | `screens-home.jsx` → `KanjiScreen` | SRS deck: flashcard with a cross-fade+pop reveal, Show answer → again/hard/good/easy rating, deck-clear state |
| **Speak** (声) | `screens-features.jsx` → `SpeakScreen` | Gemini Live voice session: mic with pulse rings → listening waveform (Y-axis bars, Sky aura) → End & get feedback |
| **Translate** (訳) | `screens-features.jsx` → `TranslateScreen` | Two-way interpreter: ID↔JA direction toggle, indigo-stripe result card with reading |
| **Learn** (文) | `screens-features.jsx` → `LearnScreen` | Furigana reader (off/smart/all, tap-to-reveal) + the signature **RAG "Grounded Context"** card with `source_id` + citation |

## Components (`components.jsx`)
`Icon` (Lucide wrapper) · `StatusBar` · `TabBar` · `AppBar` · `LangToggle` (ID/EN) · `Ring`
(conic progress) · `Ruby` (furigana engine with smart tap-to-reveal).

## Conventions
- All color/type/spacing comes from `../../colors_and_type.css` via `styles.css` — components
  reference **semantic tokens**, never raw hex.
- Each `.jsx` file exports its symbols onto `window` (Babel script scopes don't share) — load
  order in `index.html` matters: components → screens → app.
- Japanese text uses the `.jp` class (Zen Maru Gothic, `line-height: 1.85`); furigana via real
  `<ruby>/<rt>`.
- The whole app lives in a `.device` column (`max-w-480px`) — the same UI on phone and desktop.

## Fidelity notes
Recreated from the repo's normative specs + brand brief (no production code or image assets
existed). The **"Jung Pass" monogram/logo is a placeholder** and the mascot art is omitted —
flagged for real assets. Interactions are cosmetic mocks (no real mic/Gemini/RAG backend).
