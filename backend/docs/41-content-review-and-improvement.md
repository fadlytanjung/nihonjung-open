# backend/41 — Content review & improvement

> **Status: implemented (2026-06, partial).** Core loop live: feedback queue, validate → flag,
> improve → approve/reject. **Deferred:** cohort failure-rate auto-flag, manual `PATCH` exercises,
> archive/revert/resynth HTTP routes. How a generated exercise becomes **trusted**:
> per-item **feedback signal** (learner 👍/👎/flag + cohort failure rate), a **review queue**, and
> two repair paths — **manual edit** and **AI single-item regeneration** — both **versioned** and
> both honoring **edited-protection** ([`38`](38-learning-content-model.md) §5.4). Because content is
> LLM-authored (proprietary model), this loop is how we incrementally fix wrong readings,
> descriptions, distractors, or audio **per item** without re-rolling a whole chapter.

---

## 1. Signals → flags (learner reports pass a **validation gate** first)

> **Firm rule:** a learner report (👎 + reason via `POST /lessons/exercises/{id}/feedback`,
> [`42`](42-lessons-delivery-api.md)) is a **signal, not an edit**. It is stored
> `exercise_feedback.status='pending'` and **an admin must validate it** before it flags the item or
> enables an LLM "improve". One user's tap never auto-mutates shared content. **Cohort failure-rate
> auto-flag is deferred** (not implemented — only validated down-votes flag today).

```mermaid
flowchart TD
  U["learner 👎 report"] --> P["exercise_feedback (status=pending)"]
  P --> Q["admin validation queue (doc 33)"]
  Q -->|valid| V["status=validated → flag exercise (status=flagged) → unlock edit/improve"]
  Q -->|not an issue| R["status=rejected (content untouched)"]
  V --> FIX["manual edit OR AI improve (§3)"]
  FIX --> S["status=resolved (linked to exercise_revisions)"]
  A["cohort failure-rate / validation drift"] -->|deferred| FLAG["flag exercise"]
  FLAG --> FIX
```

| Signal | Source | Acts… |
|--------|--------|-------|
| Learner 👎 / report | `exercise_feedback` (`down` + `reason`) | **only after admin `validated`** |
| Learner 👍 | `exercise_feedback` (`up`) | informational; auto-resolved, never flags |
| High failure rate | `exercise_attempts` aggregate (correct-rate < X% over ≥M) | **deferred** — not wired |
| Validation drift | re-validate after a prompt-version bump | **deferred** |
| Manual flag | reviewer marks `status='flagged'` | immediate |

A small aggregator (`app/services/content_review_service.py`, on demand or a light job) recomputes
the statistical flags and the **validation queue counts**. Validation endpoints:

```jsonc
// GET  /admin/feedback?status=pending&chapter_id=&reason=     → the validation queue
// POST /admin/feedback/{id}/validate   { valid: true,  note }  → status=validated + flags the exercise
// POST /admin/feedback/{id}/validate   { valid: false, note }  → status=rejected (no content change)
```
Only a `validated` report sets the exercise to `flagged` and **unlocks** the repair paths (§3); an
`improve` call on an exercise with no validated report (and no statistical flag) is refused, so LLM
spend can't be triggered by an unvetted single report.

---

## 2. The review queue (admin)

Flagged items surface via:

```jsonc
// GET /admin/feedback?status=validated&chapter_id=   → reports embed full exercise + grading
// GET /admin/chapters/{chapter_id}/exercises?status=flagged&limit=&offset=
{ "items": [ { "id":"uuid","type":"mcq","status":"flagged","content":{...},"grading":{...}, ... } ],
  "total": 3, "limit": 10, "offset": 0 }
```

Resolve a report after fix ships:

```jsonc
// POST /admin/feedback/{feedback_id}/resolve   → status=resolved
```

Material snippets for review:

```jsonc
// GET /admin/exercises/{exercise_id}/evidence   → { chunks: [{ id, page, md, section_path }] }
```

Reviewers see the full item **including `grading`, `evidence_chunk_ids`, and a deep link to the
reader** at `(source_id, page)` ([`40`](40-content-merge-back-and-chapter-read.md)) so they can
verify against the actual material. (Learners never see these — [`38`](38-learning-content-model.md) §6.)

---

## 3. Repair paths

> **Precondition (the gate):** repair is allowed only on an exercise that is `flagged` — i.e. it has
> a **validated** report (§1) or a statistical auto-flag. This is what guarantees user feedback is
> vetted *before* an LLM-integrated improvement runs. (Manual edit of an unflagged item is allowed
> for typos but still requires admin role + writes a revision.)

### 3.1 Manual edit

> **NOT IMPLEMENTED** as `PATCH /admin/exercises/{id}`. Today: propose via **`POST …/improve`** →
> **`POST …/revisions/{id}/approve`**, or direct DB tooling.

### 3.2 AI single-item regeneration
```jsonc
// POST /admin/exercises/{id}/improve     (admin, token-metered; exercise must be flagged)
{ "instruction": "The 'kun' reading is wrong; fix the answer and explanation",
  "regenerate": ["content","grading","explanation"] }   // default all three
// → RevisionOut { status: "proposed", snapshot: { patch… } }

// POST /admin/exercises/revisions/{revision_id}/approve   → applies patch, status=applied
// POST /admin/exercises/revisions/{revision_id}/reject    → discards proposal
```
- Reuses the generation graph ([`39`](39-content-generation-pipeline.md)) scoped to **one item**,
  re-grounded on the item's `evidence_chunk_ids` (+ optional fresh merge-back of its page), with the
  reviewer instruction in the prompt. Produces a structured patch → same validator → preview.
- Approve sets `edited=true`, bumps `version`, clears flag (`status='active'`), writes history row.
- **Edited-protection:** improve on an already-edited item is refused unless forced (admin-only future).

### 3.3 Quick actions

> **NOT IMPLEMENTED** as HTTP routes: `archive`, `revert`, `resynth`. Rebuild mode on generate
> archives exercises linked to feedback (`39` §6).

---

## 4. Versioning & history

```sql
CREATE TABLE exercise_revisions (
    id           uuid PRIMARY KEY,
    exercise_id  uuid NOT NULL REFERENCES exercises(id) ON DELETE CASCADE,
    version      integer NOT NULL,
    snapshot     jsonb NOT NULL,            -- full prior row (content+grading+explanation+meta)
    change_kind  text NOT NULL,             -- 'manual' | 'ai_improve' | 'rebuild' | 'archive'
    changed_by   uuid REFERENCES users(id) ON DELETE SET NULL,
    note         text,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_exercise_revisions_ex ON exercise_revisions (exercise_id, version);
```

Every repair writes the **prior** state here before mutating, so any change is auditable and
revertible (`POST /admin/exercises/{id}/revert?to=version`). This is what makes "improve per item"
safe.

---

## 5. Why this matters (the incremental quality loop)

1. Generate a chapter cheaply ([`39`](39-content-generation-pipeline.md)).
2. Learners use it; 👎 reports queue as **pending** and failure rates flag weak items
   ([`38`](38-learning-content-model.md) §4.5/4.6).
3. An admin **validates** each report (real issue vs not) — the gate that stops a single user's
   opinion (or a flood) from auto-mutating shared content or spending LLM tokens.
4. A reviewer fixes **validated/flagged** items one at a time (manual or AI), each verified against
   the real material, versioned, then marked `resolved`.
5. Edited items are protected from future regenerations — corrections accumulate, never regress.

The bank gets monotonically better with use, at per-item granularity, without re-paying to
regenerate whole chapters.

---

## 6. Acceptance criteria

- A 👎 report lands `status='pending'` and does **not** flag the item or allow `improve` until
  validated. (`test_report_pending_gate`)
- Admin `validate(valid=true)` sets the report `validated` and flags the exercise; `valid=false` →
  `rejected`, content untouched. (`test_report_validation`)
- `improve` on an item with no validated report and no statistical flag is refused. (`test_improve_requires_flag`)
- A low correct-rate auto-flags directly (no validation needed — statistical). (`test_failrate_autoflag`)
- `PATCH` an item → `edited=true`, version bumped, revision snapshot written, flag cleared. (`test_manual_edit_versioned`)
- Editing JA re-synthesizes audio. (`test_edit_resynth_audio`)
- `improve` proposes a validated patch grounded on the item's evidence; accept sets `edited=true`. (`test_ai_improve_patch`)
- `revert` restores a prior version from history. (`test_revert_version`)
- Learner-facing reads never expose `grading`/evidence even for flagged items. (`test_flagged_hidden_fields`)

---

> Related: model [`38`](38-learning-content-model.md) · generation [`39`](39-content-generation-pipeline.md)
> · delivery/feedback ingest [`42`](42-lessons-delivery-api.md) · admin UI
> [FE 33](../../frontend/docs/33-admin-content-studio.md).
