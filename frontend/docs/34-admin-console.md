# frontend/34 — Admin Console (desktop) & web security

> **Status: partial implementation (2026-06).** Shell + routes live: `/admin/uploads`, `/materials`,
> `/chapters`, `/chapters/:id`, `/reports`. **Not built:** Ringkasan overview (`/admin` usage gauge),
> Pengguna allowlist UI. A **desktop-first, responsive Admin Console** living
> in the **same PWA / same account** as the learner app. The owner uses one login to (a) use every
> learner feature on mobile **and** (b) open `/admin/*` for ingestion, generation, content review +
> report validation, usage/cost, and user/allowlist management. The learner UI stays mobile-first
> (`max-w-[480px]`, ADR-F7); **the admin area is the one deliberate exception** — full-width desktop
> layout with a sidebar, responsive down to a phone so the owner can upload on the go.

> **Security is server-enforced.** Client role-gating + a lazy admin bundle are **UX/defense-in-depth,
> not the boundary** — every admin/ingestion/generation endpoint enforces `require_role("admin")`
> server-side ([`backend/docs/12`](../../backend/docs/12-security-and-quota.md) §ADMIN). A `learner`
> who calls an admin API directly gets `403`. See §3.

> **Role term:** non-admin users are **`learner`** (renamed from `tester`). See §7.

---

## 1. Layout (desktop shell)

```text
┌───────────────────────────────────────────────────────────────────────┐
│  🏮 NihonJung · Admin            owner@…  [ ▣ Buka app belajar ]  [⎋]   │  top bar + switch-to-learner
├───────────────┬───────────────────────────────────────────────────────┤
│  ◫ Ringkasan  │                                                         │
│  ⬆ Materi      │   <SECTION CONTENT — full width, tables/forms/charts>   │
│  ✦ Studio      │                                                         │
│  ⚑ Laporan     │                                                         │
│  👥 Pengguna   │                                                         │
│  ─────────────│                                                         │
│  💲 $71 / 200  │   sidebar collapses to icons < 1024px;                  │
│  ⚡ status      │   becomes a top drawer < 640px (mobile upload)          │
└───────────────┴───────────────────────────────────────────────────────┘
```

- **Separate layout, same app.** `/admin/*` renders `<AdminShell>` (sidebar + wide content), **not**
  the mobile `<AppShell>`. Switching is a link both ways ("Buka app belajar" ↔ a small "Admin" entry
  in the learner profile menu, shown only when `role==='admin'`).
- **Responsive:** ≥1024px sidebar; 640–1024px icon-rail; <640px a top drawer + stacked cards so the
  owner can upload/trigger from a phone.
- Uses the design tokens ([`03`](03-design-system.md)) but a **denser, utilitarian** admin skin
  (data tables, forms) — not the gamified learner styling.

---

## 2. Navigation / sections

| Section | Route (implemented) | Purpose | Status |
|---------|---------------------|---------|--------|
| **Unggah & Slice** | `/admin/uploads` | upload once → process slices | ✅ |
| **Sumber** | `/admin/materials` | browse sources, reingest, signed preview | ✅ |
| **Chapters** | `/admin/chapters`, `/admin/chapters/:id` | register, generate, publish, exercises | ✅ |
| **Laporan** | `/admin/reports` | validate learner reports (not a studio tab) | ✅ |
| **Ringkasan** | `/admin` → redirects uploads | usage gauge + audit | ❌ not built |
| **Pengguna** | `/admin/users` | users + allowlist CRUD | ❌ not built |
| **Paket** | `/admin/plans` | subscriptions | deferred ([`44`](../../backend/docs/44-plans-and-entitlements.md)) |

> The previously mobile-column admin panel ([`19`](19-feature-admin.md)) and the content studio
> ([`33`](33-admin-content-studio.md)) become **sections of this console** rather than standalone
> mobile screens.

---

## 3. Security model (the part that actually protects you)

### 3.1 The boundary is the server
- **Every** admin/ingestion/generation/validation endpoint enforces `require_role("admin")` on the
  server ([`backend/docs/12`](../../backend/docs/12-security-and-quota.md) §ADMIN). The client cannot
  grant access. A `learner` (or an unauthenticated caller, or someone who edits the JS) hitting an
  admin route gets **`403`**, full stop.
- **No admin-only data in learner responses.** `grading`, `evidence_chunk_ids`, raw report PII, other
  users' usage — only ever returned by admin endpoints ([`backend/docs/38`](../../backend/docs/38-learning-content-model.md) §6).

### 3.2 Client gating = UX + defense-in-depth (never trusted alone)
- **Route guard:** `/admin/*` is wrapped in `<RequireRole role="admin">` ([`07-auth-and-session.md`](07-auth-and-session.md));
  a non-admin is redirected home. The "Admin" entry is hidden unless `role==='admin'`.
- **Lazy, code-split admin bundle:** `/admin/*` is a separate chunk imported **after** the role check,
  so the admin UI isn't shipped/parsed for learners. (This reduces surface + bundle; it is **not** a
  security control by itself — client code is always inspectable; §3.1 is the control.)
- **403 handling:** any admin API `403` (defense in depth) → "Khusus admin" + redirect, so a stale
  client never appears to work.

### 3.3 XSS hardening — the real risk here is rendered content
We render **parser- and LLM-authored** content (ingested `md`/`table_html`, generated exercises,
explanations, reports). All of it is **untrusted**.

- **Never `dangerouslySetInnerHTML` on untrusted HTML.** `table_html`/`md` from merge-back/ingestion
  ([`backend/docs/40`](../../backend/docs/40-content-merge-back-and-chapter-read.md)) is rendered
  **either** via a safe markdown renderer with **raw-HTML disabled** (e.g. `react-markdown`,
  `skipHtml`/no `rehype-raw`) **or** sanitized with **DOMPurify** (allowlist: `table tr td th thead
  tbody b i strong em ul ol li p br h1-h4`; strip `script`/`on*`/`style`/`href` js:). Prefer rendering
  tables **structurally from `blocks[]` data**, not raw HTML, wherever possible.
- **Exercise content / explanations / reports** are LLM/learner text → rendered as **text** (React
  escapes by default). Japanese in `lang="ja"`; romaji is plain text. No HTML interpolation.
- **CSP** (set at the API for app responses + at Firebase Hosting for static, [`backend/docs/12`](../../backend/docs/12-security-and-quota.md) §ADMIN):
  `default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none';
  img-src 'self' https://<gcs>; media-src 'self' https://<gcs>; connect-src 'self' <api> <ws>`. No
  `unsafe-inline` scripts. This neuters most injection even if a sink is missed.
- **Tokens:** access token **in memory only**; refresh in an **HttpOnly, Secure, SameSite=Lax**
  cookie (ADR-F3) — so an XSS bug can't read the refresh token, and CSRF is limited (state-changing
  calls use the bearer header, not cookie auth). Admin actions are just authed API calls; no separate
  cookie-trusting form posts.
- **Uploads** (ingestion): client validates type/size; the **server** re-validates MIME/size, stores
  to GCS (never executes), and serves user content from a **separate origin / `Content-Disposition`**
  so an uploaded file can't run as script on the app origin.
- **Dependencies/secrets:** no provider keys in the browser (ADR-004); admin still proxies everything
  through the API. Keep deps patched; SRI for any third-party script (ideally none).

### 3.4 Audit + least privilege
- Every admin **mutation** (ingest, generate, validate report, edit/improve, quota change, allowlist
  add/role change) is **audit-logged** server-side with actor + action + target + timestamp
  ([`backend/docs/12`](../../backend/docs/12-security-and-quota.md) §ADMIN; generation already logs via
  `generation_runs`). Surfaced read-only in **Ringkasan**.
- Only `admin` can change roles / allowlist; a new allowlisted user defaults to **`learner`**.
- (Open q §8) optional **step-up** (re-enter password / short confirm) for destructive actions
  (delete source, bulk archive) — likely overkill for owner + few learners, noted not specced.

---

## 4. Screens (desktop low-fi)

### 4.1 Ringkasan (overview / cost)
```text
┌── Ringkasan ─────────────────────────────────────────────────────────┐
│  Bulan ini: $71 / $200   ▓▓▓▓▓▓▓░░░░░░ 36%                            │
│  ┌ Pengguna ───────────────┬ audio ┬ token ┬  $  ┬ kuota ┐           │
│  │ owner@…  (admin)         │ 9.0h  │ 1.2M  │ 7.8 │  ∞    │           │
│  │ a@…      (learner)       │ 2.1h  │ 210k  │ 1.9 │ edit  │           │
│  └──────────────────────────┴───────┴───────┴─────┴───────┘           │
│  Audit terbaru:  owner generated Bab 2 (22 item, $0.18) · 12:04       │
└───────────────────────────────────────────────────────────────────────┘
```

### 4.2 Materi — upload once, slice into chapters
```text
┌── Materi ─────────────────────────────────────────────────────────────┐
│  ① Unggah file (sekali)                                                │
│  ┌─────────────────────────────┐  → MODUL_SHOKYUU.pdf · 100 halaman    │
│  │  seret file ke sini / pilih │     (POST /admin/uploads → upload_id)  │
│  └─────────────────────────────┘                                       │
│                                                                         │
│  ② Bagi jadi bab (slice — baris dinamis)        Level:[N5▾] Bahasa:[ID▾]│
│  ┌ hal. ┬ s/d ┬ Bab ┬ Judul ──────────────┬ visib. ┬   ┐               │
│  │  3   │ 15  │  1  │ Salam & angka         │ shared │ ✕ │              │
│  │ 16   │ 26  │  2  │ Ini apa?              │ shared │ ✕ │              │
│  │ 27   │ 37  │  3  │ Di mana?              │ shared │ ✕ │              │
│  └──────┴─────┴─────┴───────────────────────┴────────┴───┘   [+ slice] │
│   ☐ Materi referensi saja (tanpa bab / tanpa soal)  ← kanji card dll.  │
│   ╔════════════════════════════════════╗                              │
│   ║  Proses 3 bab                       ║  → POST /admin/uploads/:id/process
│   ╚════════════════════════════════════╝     (slices PDF + ingest each) │
│                                                                         │
│  ── Sumber ──────────────────┬ Bab ┬ status  ┬ chunks ┬            ── │
│  MODUL…hal_16_26.pdf          │  2  │ ready   │  41    │ [reader][↻][⊘]│
│  MODUL…hal_3_15.pdf           │  1  │ parsing │  …     │               │
└───────────────────────────────────────────────────────────────────────┘
```
- **One upload, many chapters.** Upload the file **once** (`POST /admin/uploads` → `upload_id` +
  detected `page_count`), then add **dynamic slice rows** (page range + Bab + title + visibility;
  level/lang default once at top). **Proses** → `POST /admin/uploads/:id/process` slices the stored
  PDF per range and ingests **one source per slice** ([`backend/docs/18`](../../backend/docs/18-ingestion-overview-and-job.md) §7).
  No more re-uploading the same file per chapter.
- **Reference-only toggle** → ingest the whole file with no chapter and no Generate button (e.g. a
  kanji card image/PDF that only enriches kanji/vocab) — `process {reference:true}`.
- Each row polls status (pending→parsing→ready/failed) + chunk count. `[reader]` opens merge-back
  ([`40`](../../backend/docs/40-content-merge-back-and-chapter-read.md)); `[↻]` reingest; `[⊘]`
  supersede/delete. **Generation is a separate step** in **Studio** ([`33`](33-admin-content-studio.md)).

### 4.3 Pengguna (users & allowlist) — full CRUD + deactivate
```text
┌── Pengguna ───────────────────────────────────────────────────────────┐
│  + Tambah ke allowlist:  [ email…           ]  peran:[learner▾] [Tambah]│
│  ── Pengguna ───────────────┬ peran    ┬ kuota ┬ status   ┬ aktif ──   │
│  owner@…                    │ admin    │  ∞    │ aktif    │ baru saja  │
│  a@…                        │ learner  │ edit  │ aktif    │ 2 jam lalu │
│     └ [ ubah peran ][ kuota ][ ⏸ nonaktifkan ]                         │
│  b@…                        │ learner  │ edit  │ nonaktif │ 5 hari lalu│
│     └ [ ▶ aktifkan ][ 🗑 hapus (ketik email utk konfirmasi) ]          │
└───────────────────────────────────────────────────────────────────────┘
```
- **CRUD:** edit role (`learner`/`admin`) + quota; **Nonaktifkan** (`POST …/deactivate`,
  `is_active=false` → blocks login/refresh) is the **default off-switch** — soft, reversible, and the
  foundation for subscription lapse ([`backend/docs/44`](../../backend/docs/44-plans-and-entitlements.md)).
  **Hapus** (hard delete, cascades) requires typing the email to confirm. All admin-guarded + audited.

### 4.4 Paket (plans & packages) — *deferred*
A placeholder section (hidden until subscriptions are enabled): a **feature × package** matrix with
prices and per-user subscription/`is_active`, per [`backend/docs/44`](../../backend/docs/44-plans-and-entitlements.md).
Designed now so today's role/quota/feature surfaces don't need reshaping later; **not built yet**.

(**Studio** and **Laporan** screens are specified in [`33-admin-content-studio.md`](33-admin-content-studio.md);
here they're just sidebar sections of the same console. **Ringkasan** is powered by the usage/cost SQL
in [`backend/docs/15`](../../backend/docs/15-rest-library-admin-dashboard.md) §2b.)

---

## 5. Slice (implemented)

```
features/admin/
├── AdminShell.tsx               # sidebar nav (uploads, materials, chapters, reports)
├── UploadsPage.tsx              # POST/GET /admin/uploads, process slices
├── MaterialsPage.tsx            # GET /admin/sources, reingest, signed-url
├── ChaptersPage.tsx             # GET /admin/chapters
├── ChapterDetailPage.tsx        # wrapper → ChapterDetail
├── ChapterDetail.tsx            # tabs: generate, material, exercises, runs, publish
│   ├── BackfillEvidenceControls
│   └── ExerciseReviewPanel (improveEnabled when status=flagged)
├── ExercisePreview.tsx          # ExerciseView preview prop
├── ExerciseReviewPanel.tsx
└── ReportsPage.tsx              # GET /admin/feedback, validate, resolve

entities/admin/
├── api.ts                       # adminApi (all content-studio endpoints)
└── types.ts

app/router.tsx                   # lazy /admin/* behind RequireRole admin
```
- Admin routes are a **lazy chunk** under `RequireRole role="admin"` in `app/router.tsx`.
- `RequireRole` reads `role` from `authStore`; the server remains the boundary (§3.1).

---

## 6. Responsive (mobile admin / upload)
- <640px: sidebar → top drawer; tables → stacked cards; the **upload + ingest + generate** forms stay
  fully usable so the owner can ingest/generate from a phone. Drag-drop falls back to a file picker.
- The learner app is untouched (still `max-w-[480px]`); only `/admin/*` goes wide.

---

## 7. Role rename: `tester` → `learner`

`role` is stored as plain text (not a PG enum), so this is a **data update + code change**, no
`ALTER TYPE`. Scope ([`backend/docs/12`](../../backend/docs/12-security-and-quota.md) §ADMIN tracks the
canonical list): a data migration `UPDATE users SET role='learner' WHERE role='tester'` (+
`allowed_emails`); backend `UserRole.learner→learner`, default/server_default, provisioning + JWT role
claim, config comments; frontend `Role` type, `guards.tsx`, any `=== 'tester'`. Contract `Role` type
becomes `"admin" | "learner"` ([`backend/docs/10`](../../backend/docs/10-api-contract.md) §9). UI copy
prefers neutral words ("pengguna"/"learner"), never a level.

---

## 8. Acceptance criteria

| AC | Test |
|----|------|
| `/admin/*` renders the desktop AdminShell, not the mobile column | `AdminShell.test` |
| Non-admin → redirected from `/admin/*`; Admin entry hidden for learners | `RequireRole.test`, e2e |
| Admin API `403` for a learner even if the route guard is bypassed (server boundary) | `admin.rbac.spec` (BE) |
| Untrusted `table_html`/`md` rendered sanitized; a `<script>`/`onerror` payload does not execute | `sanitize.xss.test` |
| CSP present; no `unsafe-inline` script; token not in storage (memory only) | `csp.headers.spec`, `auth.token.test` |
| Upload → ingest → status/chunk-count; mobile drawer usable | `LibrarySection.test`, e2e |
| Allowlist add defaults role=`learner`; role change is admin-only | `UsersSection.test`, BE `rbac` |
| Admin mutations are audit-logged + shown in Ringkasan | `audit.test` |

## 9. Open questions
- Step-up re-auth for destructive actions (delete source / bulk archive) — likely skip for now.
- Separate admin subdomain later if the team grows (would isolate the bundle entirely).
- CSV/export of usage + audit.

> Related: backend security/RBAC [`12`](../../backend/docs/12-security-and-quota.md) · content studio
> [`33`](33-admin-content-studio.md) · cost panel (absorbed) [`19`](19-feature-admin.md) · auth/session
> [`07`](07-auth-and-session.md) · backend library/admin [`15`](../../backend/docs/15-rest-library-admin-dashboard.md).
