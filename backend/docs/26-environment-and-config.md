# 06 — Environment & Configuration

> Authoritative reference for every environment variable, how config is loaded and
> validated, and how secrets flow from Secret Manager to the running process. The
> template is [`backend/.env.example`](../backend/.env.example); the real `.env` is
> gitignored and **never** committed.

---

## 1. Config principles

1. **12-factor:** all config from the environment; no environment-specific code branches
   beyond `ENV`.
2. **Fail fast:** the app validates config at boot (Pydantic `Settings`) and refuses to
   start on a missing/invalid required var — better a crash on deploy than a 500 at runtime.
3. **Secrets never in the repo or image:** local from gitignored `.env`; prod from Secret
   Manager mounted as env vars.
4. **One template:** `backend/.env.example` lists every var with safe placeholders and is
   the only committed env file.

---

## 2. Variable reference

> Legend: **R** required · **O** optional · **S** secret (Secret Manager in prod).

### App runtime
| Var | R/O | Default | Notes |
|-----|-----|---------|-------|
| `ENV` | R | `development` | `development|staging|production` — drives logging, CORS, min-instances |
| `LOG_LEVEL` | O | `INFO` | `DEBUG|INFO|WARNING|ERROR` |
| `PORT` | O | `8080` | Cloud Run injects this; app must bind it |
| `APP_BASE_URL` | R | — | public URL of the api (OAuth redirect base) |
| `FRONTEND_ORIGIN` | R | — | CORS allow-origin(s), comma-separated |

### Postgres
| Var | R/O | Notes |
|-----|-----|-------|
| `DATABASE_URL` | R, S | **transaction-mode pooler** URL; `postgresql+asyncpg://…` |
| `DATABASE_POOL_SIZE` | O | per-instance pool (default 5) |
| `DATABASE_MAX_OVERFLOW` | O | burst (default 10) |

### Vectors (pgvector in `DATABASE_URL`, ADR-018)
| Var | R/O | Notes |
|-----|-----|-------|
| `VECTOR_DIM` | O | default `1536` (MRL); must equal the `chunks.embedding` column type |

No separate vector-DB URL/key: chunks live in the same Postgres. Leftover `QDRANT_*` vars in an
old `.env`/secret are ignored (`extra="ignore"`) and can be deleted.

### Gemini
| Var | R/O | Notes |
|-----|-----|-------|
| `GEMINI_API_KEY` | R, S | text + embeddings + Live |
| `GEMINI_MODEL_FLASH` | O | workhorse id |
| `GEMINI_MODEL_PRO` | O | hard-reasoning id |
| `GEMINI_MODEL_FLASH_LITE` | O | cheap structured tasks |
| `GEMINI_EMBED_MODEL` | O | `gemini-embedding-001` |
| `GEMINI_LIVE_MODEL` | O | Live native-audio id |

### Auth / session
| Var | R/O | Notes |
|-----|-----|-------|
| `GOOGLE_OAUTH_CLIENT_ID` | R, S | OAuth client |
| `GOOGLE_OAUTH_CLIENT_SECRET` | R, S | OAuth secret |
| `OAUTH_REDIRECT_URI` | R | must match console config |
| `JWT_SECRET` | R, S | ≥32 bytes (`openssl rand -hex 32`) |
| `JWT_ALGORITHM` | O | `HS256` |
| `JWT_ACCESS_TTL_MINUTES` | O | default 60 |
| `JWT_REFRESH_TTL_DAYS` | O | default 30 |

### Access control & quota seeds
| Var | R/O | Notes |
|-----|-----|-------|
| `ALLOWED_EMAILS` | O | comma-separated seed; DB `allowed_emails` is canonical |
| `ADMIN_EMAILS` | O | comma-separated; these provision as `admin` |
| `DEFAULT_DAILY_AUDIO_LIMIT_SECONDS` | O | default 600 |
| `DEFAULT_DAILY_TOKEN_LIMIT` | O | default 200000 |
| `DEFAULT_MONTHLY_AUDIO_LIMIT_SECONDS` | O | default 18000 |

### Ingestion / storage / optional
| Var | R/O | Notes |
|-----|-----|-------|
| `GCS_BUCKET` | R (ingest) | raw + assets bucket |
| `LLAMA_CLOUD_API_KEY` | O, S | LlamaParse fallback; ingest only |
| `GOOGLE_SPEECH_ENABLED` | O | default `true`; `false` → voice routes answer 503 (ADR-019) |
| `GOOGLE_STT_LOCATION` | O | default `asia-southeast1` (`chirp_3` is not GA here — see ADR-019) |
| `GOOGLE_STT_MODEL` | O | default `chirp_2` |
| `GOOGLE_TTS_VOICE_JA` / `_EN` / `_ID` | O | Chirp 3 HD voice per language; default `*-Chirp3-HD-Kore`. No API key — auth is the GCS service account / ADC |

---

## 3. Config loader (Pydantic Settings — normative)

```python
# backend/app/core/config.py
from functools import lru_cache
from pydantic import Field, PostgresDsn, AnyHttpUrl
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # runtime
    env: str = "development"
    log_level: str = "INFO"
    port: int = 8080
    app_base_url: AnyHttpUrl
    frontend_origin: str  # comma-separated; split in a validator/property

    # postgres
    database_url: str
    database_pool_size: int = 5
    database_max_overflow: int = 10

    # vectors live in DATABASE_URL (pgvector `chunks`, ADR-018)
    vector_dim: int = 1536

    # gemini
    gemini_api_key: str
    gemini_model_flash: str = "gemini-3-flash"
    gemini_model_pro: str = "gemini-3-pro"
    gemini_model_flash_lite: str = "gemini-3.1-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    gemini_live_model: str = "gemini-live-native-audio"

    # auth
    google_oauth_client_id: str
    google_oauth_client_secret: str
    oauth_redirect_uri: str
    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 60
    jwt_refresh_ttl_days: int = 30

    # access control / quota seeds
    allowed_emails: str = ""
    admin_emails: str = ""
    default_daily_audio_limit_seconds: int = 600
    default_daily_token_limit: int = 200_000
    default_monthly_audio_limit_seconds: int = 18_000

    # ingestion / storage / optional
    gcs_bucket: str | None = None
    llama_cloud_api_key: str | None = None
    # Google Cloud voice (ADR-019) — no key; auth via GCS_CREDENTIALS_PATH / ADC
    google_speech_enabled: bool = True
    google_speech_project: str = ""  # empty → gcs_project
    google_stt_location: str = "asia-southeast1"
    google_stt_model: str = "chirp_2"
    google_tts_voice_ja: str = "ja-JP-Chirp3-HD-Kore"
    google_tts_voice_en: str = "en-US-Chirp3-HD-Kore"
    google_tts_voice_id: str = "id-ID-Chirp3-HD-Kore"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.frontend_origin.split(",") if o.strip()]

    @property
    def is_prod(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # raises at boot if required vars are missing/invalid
```

Handlers receive settings via a FastAPI dependency (`Depends(get_settings)`), keeping them
testable (override in tests).

---

## 4. Secrets flow (local → prod)

```mermaid
flowchart LR
    subgraph local[Local dev]
        ex[.env.example] -->|cp + fill| env[.env gitignored]
        env --> app1[uvicorn]
    end
    subgraph prod[Cloud Run]
        sm[[Secret Manager]] -->|--set-secrets| run[container env]
        run --> app2[uvicorn]
    end
```

- **Local:** `cp backend/.env.example backend/.env`, fill secrets, run.
- **Prod deploy** (illustrative):
  ```bash
  gcloud run deploy api \
    --image $IMAGE \
    --region asia-southeast1 \
    --set-env-vars ENV=production,APP_BASE_URL=$URL \
    --set-secrets GEMINI_API_KEY=gemini-key:latest,\
DATABASE_URL=database-url:latest,\
GOOGLE_OAUTH_CLIENT_SECRET=oauth-secret:latest,\
JWT_SECRET=jwt-secret:latest,\
LLAMA_CLOUD_API_KEY=llama-key:latest
  ```
- Non-secret config (`ENV`, model ids, collection name) goes via `--set-env-vars`; secrets
  via `--set-secrets`. Full deploy config in [`07-deployment-and-cicd.md`](28-deployment-cloudbuild-cloudrun.md).

---

## 5. Frontend config (Vite)

The PWA only takes **public** config (no secrets — ADR-004). Vite exposes vars prefixed
`VITE_`:

```bash
# frontend/.env.example
VITE_API_BASE_URL=http://localhost:8080/api/v1
VITE_WS_BASE_URL=ws://localhost:8080/api/v1
VITE_GOOGLE_CLIENT_ID=__public_oauth_client_id__   # public by design
VITE_DEFAULT_LOCALE=id
```

> A `frontend/.gitignore` mirrors the root rules for `node_modules`, `dist`, and `.env*`.

---

## 6. Environments

| Env | DB (+ pgvector) | Vectors | Gemini | min-instances | Notes |
|-----|----|--------|--------|--------------:|-------|
| `development` | local Postgres 16 + pgvector | own `chunks` (rebuild from cache) | real (low quota) | 0 | `.env`, verbose logs |
| `staging` | shared managed | own `chunks` | real | 0–1 | mirrors prod config, separate secrets |
| `production` | Supabase (pgvector enabled) | own `chunks` | real | 1 | `asia-southeast1` (Singapore), budget alerts |

> Next: [`07-deployment-and-cicd.md`](28-deployment-cloudbuild-cloudrun.md) (planned).
