# frontend/33 — Admin: Content studio (generate & review)

> **Status: partial implementation (2026-06).** `ChapterDetail.tsx` (generate, exercises, material,
> runs tabs), `ReportsPage.tsx`, shared `ExerciseReviewPanel` + **`ExercisePreview`** (learner UI
> preview in exercise detail). The admin surface to **build and curate the exercise
> bank**: register/upload a chapter, **trigger per-chapter generation** with explicit params, watch the
> run, then **review & fix** flagged items (manual edit or AI per-item improvement) with a reader
> deep-link to verify against materials. Consumes the admin routes in
> [`backend/docs/39`](../../backend/docs/39-content-generation-pipeline.md) +
> [`41`](../../backend/docs/41-content-review-and-improvement.md). Admin-only — this is the **Studio**
> + **Laporan** sections of the desktop Admin Console ([`34-admin-console.md`](34-admin-console.md),
> which owns the shell, routing, role gate, and web-security model).

> Workflow is deliberately **chapter-by-chapter**: upload a chapter → generate for that chapter with
> a question budget → review → publish. No "one big file, let the LLM decide everything."

---

## 1. Screens

### 1.1 Generate (per chapter)
```text
┌───────────────────────────────────────┐
│  Content Studio › Bab 2 — Ini apa?     │
├───────────────────────────────────────┤
│  Source: MODUL…page_16_to_26.pdf ✓ingested
│  Level (internal): [N5 ▾]   Lang: ☑ID ☐EN
│  Audio: ☑ pre-generate (TTS)           │
│  Mode:  ( ) Top-up   (•) Rebuild       │
│  Questions per type:                   │
│    MCQ        [ 8 ]   Match     [ 4 ]  │
│    Build      [ 4 ]   Listen    [ 3 ]  │
│    Speak      [ 3 ]   Translate [ 4 ]  │
│   ╔═════════════════════════════════╗  │
│   ║        Generate chapter         ║  │
│   ╚═════════════════════════════════╝  │
├───────────────────────────────────────┤
│  Run abc123 · running ▰▰▰▱▱            │   live poll
│  created 22 · skipped 4 · audio 11     │
│  est. cost $0.18                       │
└───────────────────────────────────────┘
```

### 1.2 Report validation queue (learner 👎 → validate **before** any fix)
```text
┌───────────────────────────────────────┐
│  Reports · Bab 2 · [pending ▾]         │
├───────────────────────────────────────┤
│  👎 mcq · "wrong_answer"               │
│     "Apa arti 本?" → Buku             │
│     komentar: "本 itu buku, bukan…"    │
│     📎 Bab 2 · p.17  [ Open in reader ]│   verify vs material first
│     ┌──────────┐  ┌──────────────────┐ │
│     │ ✓ Valid  │  │ ✗ Bukan masalah  │ │   validate → flags item / reject → close
│     └──────────┘  └──────────────────┘ │
│  👎 speak · "bad_audio" ×2 (digabung)  │   multiple reports on one item grouped
│     [ ✓ Valid ] [ ✗ Bukan masalah ]    │
└───────────────────────────────────────┘
```
- A learner report arrives `pending`; the admin **verifies against the real material** (reader
  deep-link) then **Valid** (→ flags the exercise, unlocking edit/AI-improve) or **Bukan masalah**
  (→ rejected, content untouched). This is the gate that prevents one user's tap (or a flood) from
  auto-mutating shared content or spending LLM tokens
  ([`backend/docs/41`](../../backend/docs/41-content-review-and-improvement.md) §1). Multiple reports
  on one item are grouped. `up` votes are informational (not shown here).

### 1.3 Review queue (validated reports + statistical flags)
```text
┌───────────────────────────────────────┐
│  Review · Bab 2 · [flagged ▾] [type ▾] │
├───────────────────────────────────────┤
│  ⚠ mcq · vocab · ✗41% · 👎3            │
│     "Apa arti 本?"  → Buku             │
│     [ Open ]                           │
│  ⚠ speak · ✗ bad audio · 👎2           │
│     三十一日に…      [ Open ]          │
└───────────────────────────────────────┘
        ↓ Open one item
┌───────────────────────────────────────┐
│  mcq · Bab 2 · v1 · 👍1 👎3 · ✗41%     │
│  stem: Apa arti 本?                    │
│  options: Buku✓ · Air · Koran · Meja   │
│  explanation(ID): 本 = buku … (romaji) │
│  📎 Bab 2 · p.17  [ Open in reader ]   │   verify vs material (merge-back)
│  ─────────────────────────────────────│
│  [ Edit ]  [ ✨ AI improve ]  [Archive]│
│  history: v1 (ai) · …                  │
└───────────────────────────────────────┘
```

### 1.4 AI-improve (per item — only on a flagged/validated item)
```text
│  ✨ Improve this item                  │
│  What's wrong?                         │
│  ┌───────────────────────────────────┐│
│  │ The kun reading is wrong; fix the  ││
│  │ answer + explanation               ││
│  └───────────────────────────────────┘│
│  Regenerate: ☑ answer ☑ explanation   │
│   ╔═══════════════════════════════╗   │
│   ║      Propose fix              ║   │  → preview diff → Accept (sets edited)
│   ╚═══════════════════════════════╝   │
```

---

## 2. Slice (implemented)

```
features/admin/
├── ChaptersPage.tsx             # chapter list → /admin/chapters/:id
├── ChapterDetail.tsx            # tabs: Generate · Material · Soal · Riwayat
│   ├── generate form (counts_by_type, langs, audio=false default, mode)
│   ├── BackfillEvidenceControls → POST …/backfill-evidence
│   ├── publish / unpublish controls
│   └── exercise modal → ExerciseReviewPanel + ExercisePreview
├── ExerciseReviewPanel.tsx      # improve → approve/reject; improveEnabled when flagged
├── ExercisePreview.tsx          # learner ExerciseView with preview prop
├── ReportsPage.tsx              # /admin/reports (NOT a studio tab)
├── UploadsPage.tsx · MaterialsPage.tsx
└── AdminShell.tsx

entities/admin/api.ts            # adminApi.* (React Query in page components)
```

Routes: `/admin/chapters`, `/admin/chapters/:chapterId`, `/admin/reports`. Upload/material at
`/admin/uploads`, `/admin/materials` ([`34`](34-admin-console.md)).

---

## 3. Behavior notes

- **Generation is sync (v1)**: `useGenerateChapter` awaits `POST …/generate` and receives
  `GenerationRunOut` inline (200). Runs history is in the **Riwayat** tab; no in-flight poll UI yet.
  Re-running with **Top-up** is safe (no dupes, keeps edited); **Rebuild** archives non-edited then regenerates.
- **Exercise detail preview**: `ExercisePreview.tsx` maps admin exercise → learner `Exercise` shape and
  renders `ExerciseView` with `preview` (interactive tiles/audio, no CHECK/mic). Shown at the top of
  `ExerciseReviewPanel` before JSON blocks — same panel in chapter detail modal and Reports flow.
- **AI improve gate**: from chapter detail, `improveEnabled={ex.status === "flagged"}` — non-flagged
  exercises show a locked message, not "already fixed".
- **Backfill evidence**: `BackfillEvidenceControls` on chapter detail resolves legacy `page-N` chunk refs to chunk UUIDs.
- **Language control** mirrors the rule: ID checked by default; EN optional. Leaving both at default
  produces ID+EN ([`backend/docs/38`](../../backend/docs/38-learning-content-model.md) §5.1) — the
  form makes ID the locked default and EN an opt-in.
- **Reports are validated before they act**: **`ReportsPage`** at `/admin/reports` lists feedback by
  status tab (`pending` / `validated` / `resolved`). Admin verifies via reader deep-link then **Valid**
  (flags the item, unlocking improve) or **Bukan masalah** (rejects). Resolved after approve/fix.
  Flagged exercises also appear via the **Soal** tab status filter `flagged`.
- **Review shows the truth**: `ReviewItem` displays `grading`, `evidence_chunk_ids`, and a **"Open in
  reader"** deep-link to `(source_id, page)` via merge-back
  ([`backend/docs/40`](../../backend/docs/40-content-merge-back-and-chapter-read.md)) so the reviewer
  verifies against the actual textbook before fixing.
- **Edit & AI-improve both re-validate** and are **versioned**; accepting a fix sets `edited=true`
  (protected from future regenerations). `RevisionHistory` can revert
  ([`backend/docs/41`](../../backend/docs/41-content-review-and-improvement.md)).
- **Cost is visible**: the run shows est. cost; AI-improve is token-metered and shows a small "this
  spends tokens" note. Generation/improve are the *only* token spends in this whole feature.
- **No level/JLPT leaks to learners**: `level` appears **only** in this admin form as internal
  grounding metadata; it is never echoed to learner surfaces (guarded by `copy.no-jlpt`).

---

## 4. Acceptance criteria

| AC | Test |
|----|------|
| Generate form posts params; monitor polls run to done w/ totals+cost | `GenerateForm.test`, `RunMonitor.test` |
| Top-up vs Rebuild conveyed and sent correctly | `GenerateForm.test` |
| Reports tab lists pending 👎; Valid flags the item, Bukan-masalah rejects (no content change) | `ReportQueue.test`, `useValidateReport.test` |
| AI-improve/Edit are disabled until an item is flagged (validated/statistical) | `ReviewItem.test` |
| Review list shows flagged items with stats + reason | `ReviewList.test` |
| Review item exposes grading/evidence + reader deep-link (admin only) | `ReviewItem.test` |
| Edit re-validates, versions, sets edited | `EditExerciseForm.test`, e2e |
| AI-improve previews a diff; accept applies + protects | `ImproveDialog.test` |
| Revert restores a prior version | `useRevert.test` |
| Whole studio gated to role=admin | `admin.guard.spec` |

## 5. Open questions
- Bulk actions (archive all below X% correct) — later.
- Inline audio playback/regenerate per item in the reviewer (resynth button).
- Publish workflow (chapter `draft → published`) UI affordance + gating on the path.

> Related: backend generation [`39`](../../backend/docs/39-content-generation-pipeline.md) · review
> [`41`](../../backend/docs/41-content-review-and-improvement.md) · merge-back/reader
> [`40`](../../backend/docs/40-content-merge-back-and-chapter-read.md) · admin console (shell +
> security) [`34-admin-console.md`](34-admin-console.md).
