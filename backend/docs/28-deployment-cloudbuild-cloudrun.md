# backend/28 — Deployment: Cloud Build + Cloud Run

> The backend CI/CD pipeline (`cloudbuild.yaml`), Artifact Registry, Cloud Run **service**
> (api) + **Job** (ingest), database migrations on release, secret wiring, and rollout/
> rollback. Region: **`asia-southeast1` (Singapore)** (ADR-012). Builds the image from
> [`27-containerization.md`](27-containerization.md).

---

## 1. Topology

```mermaid
flowchart LR
    dev[push to main / tag] --> trig[Cloud Build trigger]
    trig --> cb[cloudbuild.yaml]
    cb --> t[lint + type + test]
    t --> b[docker build]
    b --> ar[(Artifact Registry)]
    b --> scan[vuln scan]
    cb --> mig[alembic upgrade head]
    cb --> dsvc[deploy Cloud Run: api]
    cb --> djob[deploy Cloud Run Job: ingest]
    ar --> dsvc
    ar --> djob
    sm[[Secret Manager]] --> dsvc
    sm --> djob
```

One image → migrate → deploy service + job. The Job is **deployed** (definition updated)
each release but **executed** on demand (when ingesting material).

---

## 2. Resource names (all `nihonjung`-themed, easy to remember)

Every named resource is prefixed/derived from **`nihonjung`** so they're trivial to recall:

| Resource | Name |
|----------|------|
| GCP project | **`nihonjung`** (already created) |
| Region | `asia-southeast1` (Singapore, ADR-012) |
| Postgres database | **`nihonjung`** |
| Vector store | pgvector table **`chunks`** in the `nihonjung` DB (ADR-018; Qdrant retired) |
| GCS bucket (raw + assets) | **`nihonjung-materials`** |
| Artifact Registry repo | **`nihonjung`** |
| Cloud Run service (api) | **`nihonjung-api`** |
| Cloud Run Job (ingest) | **`nihonjung-ingest`** |
| Cloud Run Job (migrate) | **`nihonjung-ingest-migrate`** |
| Runtime service account | **`nihonjung-run@nihonjung.iam…`** |
| Secret (entire env) | **`nihonjung-env`** — one secret = the whole `.env` (ADR-017) |
| Staging service | `nihonjung-api-staging` |

> Secret IDs below use the short form (`gemini-key`…) for brevity; in the real project they
> are `nihonjung-`prefixed as above. The Postgres database name is plain **`nihonjung`**
> (see `DATABASE_URL` in [`26-environment-and-config.md`](26-environment-and-config.md)).

---

## 3. Prerequisites (one-time, IaC-able)

```bash
PROJECT=nihonjung
REGION=asia-southeast1
gcloud config set project $PROJECT

# APIs
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com

# Artifact Registry repo
gcloud artifacts repositories create nihonjung \
  --repository-format=docker --location=$REGION

# Runtime service account (least privilege)
gcloud iam service-accounts create nihonjung-run --display-name "NihonJung runtime"
SA=nihonjung-run@$PROJECT.iam.gserviceaccount.com
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" --role="roles/secretmanager.secretAccessor"
gcloud projects add-iam-policy-binding $PROJECT \
  --member="serviceAccount:$SA" --role="roles/storage.objectAdmin"   # GCS materials bucket

# Secret (ADR-017): ONE secret holds the entire env (not one secret per var).
gcloud services enable secretmanager.googleapis.com --project=$PROJECT
make secret-push        # publishes backend/.env -> secret `nihonjung-env`
```

> **Decision delta (ADR-017):** we use a **single** secret `nihonjung-env` containing the whole
> `.env`. Cloud Run mounts it as a file and the app loads it via `ENV_FILE`
> (`app/core/config.py`) — so the per-variable `--set-secrets` shown below is replaced by:
> ```
> --set-secrets /secrets/env=nihonjung-env:latest --set-env-vars ENV_FILE=/secrets/env
> ```
> The prod `.env` (in the secret) carries the prod `DATABASE_URL`, `GEMINI_API_KEY`,
> `LLAMA_CLOUD_API_KEY`, etc. Rotate by `make secret-push` (adds a new version).

The **Cloud Build** service account also needs `run.admin`, `iam.serviceAccountUser`, and
`artifactregistry.writer`.

---

## 4. `cloudbuild.yaml` (root of repo)

```yaml
substitutions:
  _REGION: asia-southeast1
  _REPO: nihonjung
  _SERVICE: nihonjung-api
  _JOB: nihonjung-ingest
  _RUNTIME_SA: nihonjung-run@${PROJECT_ID}.iam.gserviceaccount.com

options:
  logging: CLOUD_LOGGING_ONLY
  machineType: E2_HIGHCPU_8

images:
  - ${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:${SHORT_SHA}
  - ${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:latest

steps:
  # 1) Quality gates (fail fast before building)
  - id: lint-type-test
    name: python:3.12-slim
    dir: backend
    entrypoint: bash
    args:
      - -ceu
      - |
        pip install uv
        uv sync --frozen
        uv run ruff check .
        uv run ruff format --check .
        uv run mypy app
        uv run pytest -q --maxfail=1

  # 2) Build image (multi-stage, see backend/docs/27)
  - id: build
    name: gcr.io/cloud-builders/docker
    dir: backend
    args:
      - build
      - -t=${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:${SHORT_SHA}
      - -t=${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:latest
      - .

  # 3) Push
  - id: push
    name: gcr.io/cloud-builders/docker
    args: [push, --all-tags, "${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api"]

  # 4) Run DB migrations as a one-off, BEFORE deploying new code
  - id: migrate
    name: gcr.io/google.com/cloudsdktool/cloud-sdk
    entrypoint: bash
    args:
      - -ceu
      - |
        gcloud run jobs deploy ${_JOB}-migrate \
          --image ${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:${SHORT_SHA} \
          --region ${_REGION} --service-account ${_RUNTIME_SA} \
          --set-secrets DATABASE_URL=database-url:latest \
          --command alembic --args "upgrade,head" --max-retries 1
        gcloud run jobs execute ${_JOB}-migrate --region ${_REGION} --wait

  # 5) Deploy the api service
  - id: deploy-api
    name: gcr.io/google.com/cloudsdktool/cloud-sdk
    entrypoint: bash
    args:
      - -ceu
      - |
        gcloud run deploy ${_SERVICE} \
          --image ${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:${SHORT_SHA} \
          --region ${_REGION} --service-account ${_RUNTIME_SA} \
          --platform managed --no-allow-unauthenticated \
          --min-instances 1 --max-instances 10 --concurrency 20 \
          --cpu 1 --memory 1Gi --timeout 3600 \
          --set-env-vars ENV=production,VECTOR_DIM=1536,GCS_BUCKET=nihonjung-materials \
          --set-secrets GEMINI_API_KEY=gemini-key:latest,DATABASE_URL=database-url:latest,GOOGLE_OAUTH_CLIENT_SECRET=oauth-secret:latest,JWT_SECRET=jwt-secret:latest,LLAMA_CLOUD_API_KEY=llama-key:latest

  # 6) Update the ingest Job definition (executed on demand, not now)
  - id: deploy-ingest-job
    name: gcr.io/google.com/cloudsdktool/cloud-sdk
    entrypoint: bash
    args:
      - -ceu
      - |
        gcloud run jobs deploy ${_JOB} \
          --image ${_REGION}-docker.pkg.dev/${PROJECT_ID}/${_REPO}/api:${SHORT_SHA} \
          --region ${_REGION} --service-account ${_RUNTIME_SA} \
          --task-timeout 3600 --max-retries 1 --memory 2Gi --cpu 2 \
          --set-env-vars ENV=production,GCS_BUCKET=nihonjung-materials \
          --set-secrets GEMINI_API_KEY=gemini-key:latest,DATABASE_URL=database-url:latest,LLAMA_CLOUD_API_KEY=llama-key:latest \
          --command python --args "-m,app.jobs.ingest"
```

**Ordering rationale:** migrations run **before** the service deploy so new code never hits
an un-migrated schema. Migrations are additive/backward-compatible
([`05-database-schema.md`](05-database-schema.md) §9) so the old revision keeps working during
the brief overlap.

> `--timeout 3600` on the api allows long-lived voice/translator WebSockets (Cloud Run max
> request timeout). Verify current Cloud Run WS limits (deep-research item).

---

## 5. Cloud Build trigger

```bash
gcloud builds triggers create github \
  --name=deploy-backend \
  --repo-name=nihonjung --repo-owner=<owner> \
  --branch-pattern='^main$' \
  --included-files='backend/**,cloudbuild.yaml' \
  --build-config=cloudbuild.yaml
```

- **`--included-files`** scopes the trigger so frontend-only changes don't rebuild the
  backend (frontend has its own pipeline, [`frontend/docs/22`](../../frontend/docs/22-deployment-cloudbuild-ci.md)).
- **Environments:** a `staging` trigger on a `staging` branch with `_SERVICE=nihonjung-api-staging`
  and staging secret versions; prod on `main`. Same `cloudbuild.yaml`, different substitutions.

---

## 6. Running an ingestion (on demand)

The Job is deployed every release but executed when you add material:

```bash
# upload happens via POST /library/uploads (registers source, status=pending),
# which triggers the job; or manually:
gcloud run jobs execute nihonjung-ingest --region asia-southeast1 \
  --args="-m,app.jobs.ingest,--source-id,<uuid>" --wait
```

`POST /library/uploads` ([`15-rest-library-admin-dashboard.md`](15-rest-library-admin-dashboard.md))
kicks the job via the Run Admin API using the runtime SA.

---

## 7. Rollout, rollback & safety

| Concern | Mechanism |
|---------|-----------|
| **Zero-downtime** | Cloud Run revisions; traffic shifts to the new healthy revision |
| **Canary (optional)** | `gcloud run services update-traffic --to-revisions NEW=10,OLD=90` then ramp |
| **Rollback** | `gcloud run services update-traffic ${_SERVICE} --to-revisions <PREV>=100` (image already in AR) |
| **Migration rollback** | forward-fix preferred; down-migrations exist for dev (§schema doc) |
| **Secrets rotation** | add a new Secret Manager version → next deploy picks `:latest`; or pin versions |
| **Budget guard** | GCP budget alerts ($100/$175) + per-user quotas ([`12-security-and-quota.md`](12-security-and-quota.md)) |

---

## 8. CI quality gates (must pass to deploy)

```mermaid
flowchart LR
    A[ruff lint+format] --> B[mypy strict]
    B --> C[pytest unit+integration]
    C --> D[image build]
    D --> E[vuln scan threshold]
    E --> F[deploy]
```

Gate thresholds and the test matrix (unit, integration with testcontainers, contract, RAG
eval) are specified in [`30-testing.md`](30-testing.md). A failing gate aborts the build before
any deploy step.

---

## 9. Open questions / to verify

- Exact Cloud Run **WebSocket** max duration / idle timeout vs. voice/translator session
  length — may require client-side reconnect/resume.
- Whether to split migrations into their own trigger/approval for production safety.
- Cloud Deploy (vs. inline `gcloud run deploy`) if we later want richer promotion/approval.
- Confirm Artifact Registry vuln-scan severity gate policy.

> Prev: [`27-containerization.md`](27-containerization.md) · Frontend pipeline:
> [`frontend/docs/22-deployment-cloudbuild-ci.md`](../../frontend/docs/22-deployment-cloudbuild-ci.md).
