# frontend/26 — Wireframes & UX Flows (low-fidelity)

> Low-fi ASCII mockups of every key screen so we can **picture the app** before building.
> All frames are drawn at the **phone column width** (`max-w-[480px]`,
> [`03-design-system.md`](03-design-system.md) §5); on desktop, imagine each centered with grey
> gutters. Fancy bits (3D buttons `╔═╗`, mascot **Jun**, streak 🔥, genki ⚡, XP/級 ranks,
> confetti 🎉) come from [`25-motion-and-gamification.md`](25-motion-and-gamification.md).
> **Scope note (2026-06):** §6 Grammar tutor/drills and §7 Reader are **historical** — won't ship.
> Grammar/reading = **F15 Lessons** ([`31`](31-feature-lessons-path.md)). Remaining learner tab:
> **AI Tutor** (`/speaking`, §3). See [`docs/02-features.md`](../../docs/02-features.md) §Product scope decisions.

---

## Legend

```
╔══╗  3D primary button (Button3D)      🔥 streak     ⚡ genki/quota
[  ]  secondary/ghost button            ㊐ kanji tab   🈂 translate
((◉)) mic, pulsing while listening      🌸 kanji mastery "crown" petals
▓▓░░  progress / ring                   📎 source citation chip
◑     profile/theme                     🧠 mnemonic
```

---

## 0. Navigation map

```mermaid
flowchart TD
    login["/login"] --> home["/ Dashboard"]
    home --> speak["/speaking - AI Tutor"]
    home --> trans["/translator"]
    home --> kanji["/kanji review"]
    home --> learn["/learn - F15 lessons"]
    home --> admin["/admin - admin only"]
    kanji --> levelup["級-up celebration"]
```

Bottom tab bar is always: **Speak · Translate · Kanji · Learn · You** (the 5 primary
destinations); `/grammar` and `/reader` are **not** in the product path.

---

## 1. Login / request access (F9)

```text
┌──────────────────────────────┐
│                              │
│        ╭───────────╮         │
│        │   ( Jun )  │  🐕      │   mascot waves
│        ╰───────────╯         │
│         NihonJung  🇯🇵         │
│  Japanese for travel & life   │
│                              │
│   ╔══════════════════════╗   │
│   ║  G   Sign in w/ Google║   │   3D button
│   ╚══════════════════════╝   │
│                              │
│    invite-only · allowlist    │
│                              │
└──────────────────────────────┘
```
- Non-allowlisted → `/request-access`: Jun shrugs, "Ask the owner for access" (no session).
- Flow: [`07-auth-and-session.md`](07-auth-and-session.md).

---

## 2. Dashboard / Home (F13 + gamification)

Profile card follows Duolingo's **OVERVIEW** grid (reference: learner profile stats row).

```text
┌──────────────────────────────┐
│ 🔥12   ⚡580/600   ID/EN    ◑ │   top bar: streak · genki · lang · profile
├──────────────────────────────┤
│  (avatar)  display name       │
│                              │
│  OVERVIEW                    │
│  ⚡ 545 XP      🔥 2 days     │   2×2: icon chip + bold value + sublabel
│  +30 today      On fire      │
│  ◎ 0 / 15       🏆 2 Best    │
│  cards today    record       │
│                              │
│  THIS WEEK                   │
│  M T W T F S S  (flame dots) │
│                              │
│  TODAY'S USAGE  (quota bars) │
├──────────────────────────────┤
│  🎤    🈂    ㊐    📖    🧑   │   tab bar
└──────────────────────────────┘
```

**Later on home:** Jun hero, daily-goal ring, 級 rank bar, Review CTA, stat tiles (see
[`18-feature-dashboard.md`](18-feature-dashboard.md) §1b).

```text
┌──────────────────────────────┐
│ 🔥12   ⚡580/600   ID/EN    ◑ │   top bar: streak · genki · lang · profile
├──────────────────────────────┤
│       ╭───────────╮          │
│       │  ( Jun )  │  おかえり！ │   mascot greets by name
│       ╰───────────╯  Welcome  │
│                              │
│   ┌──── Daily goal ───────┐  │
│   │      ◜◝               │  │
│   │     ◟  ◞   72%        │  │   animated ring
│   │      18 / 25 XP       │  │
│   └──────────────────────┘  │
│                              │
│   級 5級  ▓▓▓▓▓░░  → 4級      │   rank progress
│                              │
│   ╔══════════════════════╗   │
│   ║  ▶  Review 24 cards  ║   │   3D primary CTA
│   ╚══════════════════════╝   │
│   [  Speak  ]  [ Translate ] │
│                              │
│   This week                  │
│   ┌────┬────┬────┬────┐      │
│   │㊐182│文18 │声36m│読 5 │      │   stats tiles (count-up anim)
│   └────┴────┴────┴────┘      │
├──────────────────────────────┤
│  🎤    🈂    ㊐    📖    🧑   │   tab bar (active = bounce)
└──────────────────────────────┘
```
- Numbers **count up** on load; ring fills with spring; Jun idles (breathing).
- "Review N cards" is the single most-prominent action (habit anchor).

---

## 3. Speaking session (F1/F2/F5)

```text
┌──────────────────────────────┐
│ ✕  Self-intro       ⚡ 9:32 ◔ │   scenario · remaining audio (drains)
├──────────────────────────────┤
│  Tutor                       │
│  はじめまして。お名前は？      │
│  hajimemashite, onamae wa?   │
│  ───────────────────         │
│  You                         │
│  わたしは ブディ です。      │
│  ✓ いいね！ try: 〜と申します   │   live nudge (green ✓)
│                              │
│         ((  ◉  ))            │   mic pulse rings
│          listening…          │
│                              │
│   ╔══════════════════════╗   │
│   ║   ●  Hold to talk    ║   │   3D mic button
│   ╚══════════════════════╝   │
│   [   End & get feedback   ] │
└──────────────────────────────┘
```
End → **feedback sheet** (errors, better phrasings, under-used words) + `[+ Add N cards]`
(confetti + Jun cheer on completion). At cap → graceful stop. Flow:
[`35-feature-ai-tutor-realtime.md`](35-feature-ai-tutor-realtime.md).

---

## 4. Translator / interpreter (F14)

```text
┌──────────────────────────────┐
│ ✕  Interpreter        ⚡ 8:10 │
├──────────────────────────────┤
│      🇮🇩/EN    ⇄    🇯🇵        │   tap ⇄ to swap direction
│  ──────────────────────────  │
│  店員: いらっしゃいませ        │   their Japanese (small)
│  → Selamat datang             │   translation (BIG)
│  ──────────────────────────  │
│  You: Saya cari ramen halal   │   your ID/EN (small)
│  → ハラルのラーメンを探しています │   BIG Japanese
│    hararu no raamen wo…       │   romaji (optional)
│                              │
│         ((  ◉  ))  listening  │
│   ╔══════════════════════╗   │
│   ║   ●  Hold to talk    ║   │
│   ╚══════════════════════╝   │
│   ☐ Save transcript           │   ephemeral by default (privacy)
└──────────────────────────────┘
```
Lighter/utility tone (no XP). Captions spring in. Flow:
[`13-feature-translator.md`](13-feature-translator.md).

---

## 5. Kanji review — front, then flip to back (F3/F4/F5)

```text
   FRONT                          BACK (rotateY flip)
┌──────────────────────────┐   ┌──────────────────────────┐
│ ✕      ▓▓▓▓▓░░░  12/24    │   │ ✕      ▓▓▓▓▓░░░  12/24    │
├──────────────────────────┤   ├──────────────────────────┤
│   reading + meaning?      │   │       論   →  ろん        │
│        ┌────────┐         │   │  on ロン · kun —          │
│        │        │         │   │  meaning: teori / theory  │
│        │   論   │         │   │  🧠 言(words)+侖(order)→  │
│        │        │         │   │     "ordering words"      │
│        └────────┘         │   │  例 論文(ろんぶん)thesis  │
│       🌸🌸🌸○○  mastery    │   │     — Minna Bab 47        │
│                          │   ├──────────────────────────┤
│   ╔══════════════════╗   │   │ Again  Hard  Good  Easy   │
│   ║   Show answer    ║   │   │ ╔══╗  ╔══╗  ╔══╗  ╔══╗    │
│   ╚══════════════════╝   │   │ ║🟥║  ║🟧║  ║🟩║  ║🟦║    │
│   🎤 …or say the reading  │   │ ╚══╝  ╚══╝  ╚══╝  ╚══╝    │
└──────────────────────────┘   │  <1m   8m    4d    9d     │ next interval
                               └──────────────────────────┘
```
- Correct → green flash + bounce + "+10 XP" floats up; a mastery petal 🌸 fills.
- Wrong → gentle shake (no shame). Deck clear → 🎉 + Jun cheer.
- Spoken mode: mic instead of buttons; STT checks the reading. Flow:
  [`14-feature-kanji-srs.md`](14-feature-kanji-srs.md).

---

## 5b. Kanji review — rich recall (phase 2)

> Full spec: [`27-feature-kanji-rich-review.md`](27-feature-kanji-rich-review.md). Replaces
> flip-first front face with **type or speak → check → reveal → rate**.

```text
   RECALL (front)                    REVEAL (back)
┌──────────────────────────┐   ┌──────────────────────────┐
│ ✕   ▓▓▓░░░  3/24         │   │  本                       │
│                          │   │  音 ホン                    │  ← on own line
│        ┌────┐            │   │  訓 もと                    │  ← kun own line
│        │ 本 │            │   │  meaning: book / buku      │
│        └────┘            │   │  🧠 mnemonic…             │
│     🌸🌸○○○              │   │  例 日本(にほん)           │
│                          │   │  🔊  ✨ Explain  🎁 Write  │
│  ┌────────────────────┐  │   ├──────────────────────────┤
│  │ ほん               │  │   │ Again Hard Good Easy      │
│  └────────────────────┘  │   │ ╔🟥╗ ╔🟧╗ ╔🟩╗ ╔🟦╗       │
│  suggest: 本 本当 …      │   └──────────────────────────┘
│  🎤 Speak   [ Check ]    │
│  skip → reveal           │
└──────────────────────────┘
```

- **Kana input:** romaji live → hiragana (`hon` → `ほん`). Suggestions from `/kanji/suggest`.
- **Check:** correct OR wrong → same reveal; then learner self-rates.
- **🔊** proxied TTS · **✨** LLM explain sheet · **🎁** Hanzi Writer strokes
  ([hanziwriter.org](https://hanziwriter.org/demo.html); not legacy [dmak](https://github.com/mbilbille/dmak)).

---

## 6. Grammar — tutor chat + drills (F6/F7) — *won't ship*

> **Historical wireframe.** Product path = **F15 Lessons** (`/learn`). Do not build this tab.

```text
   TUTOR                           DRILLS
┌──────────────────────────┐   ┌──────────────────────────┐
│ [ Tutor ] [ Drills ]      │   │ [ Tutor ] [ Drills ]      │
├──────────────────────────┤   ├──────────────────────────┤
│ You: beda ばかり/ところ?   │   │ 〜はず · Q3 / 8           │
│ ─────────────────         │   │ 怖いです → ？             │
│ Tutor (ID):               │   │  ( ) 怖そう               │
│ 「〜たばかり」= baru saja  │   │  ( ) 怖よう               │
│ 例 食べたばかり            │   │  (•) 怖いそう  ✗ shake    │
│ 📎 Minna Bab47 · p.305    │   │                          │
│                          │   │  → 怖そう  ✓ explanation  │
│ ┌──────────────────────┐ │   │  [ + Add to SRS ]         │
│ │ Tanya buku teks…   ➤ │ │   │ ╔══════════════════╗     │
│ └──────────────────────┘ │   │ ║      Next        ║     │
└──────────────────────────┘   │ ╚══════════════════╝     │
                               └──────────────────────────┘
```
Grounded answers cite sources (📎). Out-of-corpus → honest "not in your materials". Flows:
`15-feature-grammar-drills.md`, `16-feature-rag-tutor.md` (both removed — superseded by F15 lessons).

---

## 7. Reader + tap-to-define (F8) — *won't ship*

> **Historical wireframe.** Reading practice = F15 exercise types + chapter merge-back for admins.

```text
┌──────────────────────────────┐
│ ✕  Bab 47 dialogue   ふ: smart│   furigana mode: off/all/smart
├──────────────────────────────┤
│              ろんぶん          │
│   彼は 論文 を 書いて います。  │   ruby only on kanji you don't know
│   かれ        か              │
│                              │
│   ╭─ tap 論文 ─────────────╮  │   define popover (sheet)
│   │ ろんぶん  ·  thesis      │  │
│   │ 🧠 ordering words → …   │  │
│   │ 📎 Bab47   ╔═══════╗    │  │
│   │            ║+ Add  ║    │  │   3D add-to-deck
│   │            ╚═══════╝    │  │
│   ╰─────────────────────────╯  │
└──────────────────────────────┘
```
"Smart" furigana keys off the reader's own SRS retention. Flow:
`17-feature-reader.md` (removed — F8 won't ship).

---

## 8. Admin — cost & quota (F13, admin only)

```text
┌──────────────────────────────┐
│  Admin · this month   $71/200 │
├──────────────────────────────┤
│  ▓▓▓▓▓▓▓░░░░░░░  36% of cap   │
│                              │
│  user         audio  tok   $  │
│  ──────────────────────────  │
│  you (admin)  9.0h  1.2M  7.8 │
│  learner_a     2.1h  210k  1.9 │
│    └ [ edit quota ]           │
│  learner_b     0.4h   44k  0.5 │
│  ──────────────────────────  │
│  Σ est. spend          $71.2  │
└──────────────────────────────┘
```
Flow: [`19-feature-admin.md`](19-feature-admin.md), data from
[`backend/docs/15-rest-library-admin-dashboard.md`](../../backend/docs/15-rest-library-admin-dashboard.md).

---

## 9. Celebration overlay (级-up / streak milestone)

```text
┌──────────────────────────────┐
│           ✨ 🎉 ✨            │   confetti burst (lazy)
│        ╭───────────╮         │
│        │ ( Jun!! ) │  🐕✨     │   cheer Lottie
│        ╰───────────╯         │
│           級 UP!              │
│            4級                │   rank stamp (spring bounce)
│        ▓▓▓▓▓▓▓▓▓▓ 100%        │
│                              │
│   ╔══════════════════════╗   │
│   ║       Continue       ║   │
│   ╚══════════════════════╝   │
└──────────────────────────────┘
```
Brief (<1.2s of motion), skippable, and **fully suppressed under reduced-motion** (shows a
static "级 UP! 4級" card instead). Spec: [`25`](25-motion-and-gamification.md) §4–5.

---

## 10. Desktop = the same column, centered

```text
   grey gutter        grey gutter
░░░░░░┌────────────────┐░░░░░░░
░░░░░░│ 🔥12 ⚡580 ID ◑ │░░░░░░░
░░░░░░│                │░░░░░░░
░░░░░░│  (same mobile  │░░░░░░░
░░░░░░│   UI, centered)│░░░░░░░
░░░░░░│  max-w 480px   │░░░░░░░
░░░░░░│  soft frame +  │░░░░░░░
░░░░░░│  shadow        │░░░░░░░
░░░░░░│ 🎤 🈂 ㊐ 📖 🧑 │░░░░░░░
░░░░░░└────────────────┘░░░░░░░
```
No separate desktop layout — one mobile-first UI, centered with a soft device frame
([`03-design-system.md`](03-design-system.md) §5).

---

## Screen → feature/spec index

| Screen | Feature | Spec |
|--------|---------|------|
| Login / request-access | F9 | [`07`](07-auth-and-session.md) |
| Dashboard | F13 + gamification | [`18`](18-feature-dashboard.md), [`25`](25-motion-and-gamification.md) |
| Speaking | F1/F2/F5 | [`35`](35-feature-ai-tutor-realtime.md) |
| Translator | F14 | [`13-feature-translator.md`](13-feature-translator.md) |
| Kanji review | F3/F4/F5 | [`14`](14-feature-kanji-srs.md) |
| Grammar drills / tutor | F6 / F7 | superseded by F15 — [`31`](31-feature-lessons-path.md), [`32`](32-feature-lesson-player.md) |
| Reader | F8 | won't ship (spec removed) |
| Admin | F13 | [`19`](19-feature-admin.md) |
| Celebration overlay | gamification | [`25`](25-motion-and-gamification.md) |

> Each feature doc embeds the relevant frame above + its component/hook breakdown. These
> sketches are the shared mental model for "what NihonJung looks like".
