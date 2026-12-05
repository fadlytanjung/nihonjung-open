import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# In prod the whole env is one Secret Manager secret mounted as a file; point ENV_FILE at it.
# Locally it defaults to backend/.env. (Secret Manager concept: 1 secret = entire env.)
ENV_FILE = os.environ.get("ENV_FILE", str(BACKEND_DIR / ".env"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore"
    )

    env: str = "development"

    # Postgres (app uses asyncpg; Alembic swaps to psycopg — see migrations/env.py)
    database_url: str = ""
    # The LangGraph Postgres checkpointer needs SESSION-mode features (prepared statements +
    # pipeline) that a transaction-mode pooler (Supabase :6543 / PgBouncer) can't provide. Point
    # this at a session-mode/direct URL. If empty, we auto-derive it from database_url by switching
    # Supabase's transaction-pooler port (:6543 → :5432 session pooler).
    checkpointer_database_url: str = ""

    # Vector store = pgvector `chunks` table in DATABASE_URL (ADR-018). Embedding output dim; must
    # equal the `chunks.embedding` column type (vector(1536)) — changing it needs a migration.
    vector_dim: int = 1536

    # Parser selection (ADR-013): swap providers by env, never by reshaping the vector schema.
    # "llamaparse" (default) | "landingai" — flip to landingai when the LlamaParse quota is hit.
    parser_provider: str = "llamaparse"

    # LlamaParse
    llama_cloud_api_key: str = ""
    llama_base_url: str = "https://api.cloud.llamaindex.ai"

    # Landing AI ADE (alternate parser; only required when parser_provider == "landingai")
    landing_ai_api_key: str = ""
    landing_ai_model: str = "dpt-2"

    # Gemini (REST)
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_embed_model: str = "gemini-embedding-001"
    # Embedding ingest throttling. AI Studio "RPM/TPM" charts ≠ batchEmbedContents RPM
    # (the python SDK always calls :batchEmbedContents — a separate per-minute quota).
    embed_batch_size: int = 4
    embed_batch_delay_seconds: float = 6.0
    embed_min_interval_seconds: float = 6.0
    embed_max_retries: int = 8
    embed_retry_max_delay_seconds: float = 120.0
    ingest_max_concurrent: int = 1

    # GCS — store source files (sliced/full). Empty bucket = skip upload.
    gcs_bucket: str = "nihonjung-materials"
    gcs_project: str = "nihonjung"
    # service-account creds (file path OR inline JSON); empty -> ADC / Workload Identity.
    # NOT gcloud-CLI dependent, so it works in Cloud Build / Cloud Run.
    gcs_credentials_path: str | None = None
    gcs_signed_url_expiration: int = 3600

    # LangSmith tracing of all LLM invokes (LangChain) — set LANGSMITH_API_KEY to enable
    langsmith_api_key: str | None = None
    langsmith_project: str = "nihonjung"

    # default source language of the materials + default translations (owner-known)
    default_source_lang: str = "id"

    # Day-boundary for daily quota reset + streak. Cloud Run runs in UTC, so we never key the
    # daily rollup on server-local `date.today()`; instead each user's `users.timezone` (falling
    # back here) defines when "today" rolls over. See app/utils/time.py.
    default_timezone: str = "Asia/Singapore"

    # How many due cards one study "session" serves (the FE batches a session to this size; the
    # learner can restart freely — the real cost guardrail is the daily token quota). Dev=3 keeps
    # the loop short for debugging; prod default 15.
    session_card_count: int = 15
    # Coverage-first delivery (doc 36): at most this many brand-new kanji per session — the rest is
    # filled with due reviews (longest-unseen). Early on, with no reviews yet, a session backfills
    # to `session_card_count` with new cards.
    session_new_kanji_max: int = 10
    # Lessons (doc 42): a chapter's active exercises are sliced into ordered parts of this size that
    # the learner clears one at a time (Duolingo-style 1/3 → 2/3 → 3/3). Dev=3 keeps each part short
    # for debugging; prod default 7. Unlocking is part/chapter completion, never XP.
    lesson_part_size: int = 7

    # TTL for the per-user LLM result cache (kanji explain, doc 31). A cache hit skips the LLM
    # invoke + the token quota, so the same kanji isn't re-billed within this window. 7 days.
    explain_cache_ttl_seconds: int = 604_800

    # ── Auth: Google Sign-In (credential flow) + our own JWTs ────────────────
    # Two server-side entry points, both ending in OUR minted tokens (we own
    # expiry/rotation/revocation):
    #   1. code-exchange (primary, FE redirect flow): FE sends an auth `code` + redirect_uri;
    #      we exchange it at Google's token endpoint (needs client_id + client_secret) → id_token.
    #   2. id-token (GIS One-Tap / testing): FE sends the id_token credential directly.
    # Either way we verify the id_token (audience = this client id) before provisioning.
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""

    jwt_secret: str = "dev-insecure-change-me"
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 60
    jwt_refresh_ttl_days: int = 30

    # Allowlist + admin seeds (comma-separated). The DB allowed_emails table is canonical;
    # these only seed it (and grant admin) on startup. See auth_service.seed_allowlist().
    allowed_emails: str = ""
    admin_emails: str = ""

    # Default quota seeds (per-user overrides live in Postgres `quotas`).
    default_daily_audio_limit_seconds: int = 300  # 5 min/day for learners (cost defense)
    default_daily_token_limit: int = 50_000  # learner daily LLM token cap
    default_monthly_audio_limit_seconds: int = 18_000

    monthly_cost_ceiling_usd: float = 200.0

    # Google Cloud voice (ADR-019): Text-to-Speech **Chirp 3 HD** + Speech-to-Text **v2**. Replaced
    # ElevenLabs (2026-10) — no monthly subscription, billed on the project's GCP credit, and no API
    # key: both clients authenticate with the same service account / ADC as GCS (gcp_auth.py).
    google_speech_enabled: bool = True  # False → TTS/STT routes answer 503 (offline dev / tests)
    google_speech_project: str = ""  # empty → gcs_project
    # STT v2 location + model. `chirp_2` in asia-southeast1 (ADR-012 region) transcribes ja/en/id;
    # `chirp_3` is US/EU-only as of 2026-10 (403 elsewhere). Flip to location=us + chirp_3 to try it.
    google_stt_location: str = "asia-southeast1"
    google_stt_model: str = "chirp_2"
    # One Chirp 3 HD voice per language we speak (kanji/lessons/tutor = ja; translator = target
    # language). Same persona name across locales so the app sounds like ONE voice. 30 voices per
    # locale: Kore/Aoede/Leda/Zephyr… (F), Puck/Charon/Fenrir… (M). Tune via env, no code change.
    google_tts_voice_ja: str = "ja-JP-Chirp3-HD-Kore"
    google_tts_voice_en: str = "en-US-Chirp3-HD-Kore"
    google_tts_voice_id: str = "id-ID-Chirp3-HD-Kore"
    # Exam choukai voices (spec 005): narrator, female and male speakers of a dialogue.
    exam_voice_narrator: str = "ja-JP-Chirp3-HD-Aoede"
    exam_voice_female: str = "ja-JP-Chirp3-HD-Kore"
    exam_voice_male: str = "ja-JP-Chirp3-HD-Charon"

    # STT tuning — standalone transcription (kanji recall, translator, tutor)
    stt_vad_silence_secs: float = 1.1  # silence that ends a spoken segment; high enough that a
    #                                    slow speaker's gap between morae ("ひ … と") isn't cut
    #                                    into two segments ("ヘ、ト")
    stt_max_stream_secs: int = 30  # hard cap on a single open mic stream

    # Voice translator (F14, doc 34). Translation runs on the LLM's own fluency (natural, idiomatic
    # — see app/prompts/translator.md), with our materials as an OPTIONAL bias.
    # `translator_model` lets the interpreter use a stronger model than the cheap generation default
    # (`gemini_model`) for nuance/register; empty → reuse `gemini_model` (no change). Set e.g.
    # TRANSLATOR_MODEL=gemini-3.1-flash (or -pro) in .env to upgrade quality.
    translator_model: str = ""
    # RAG grounding is OFF by default (faithful-first, doc 34 §9). When on, the hints node pulls a
    # few short phrasings from the learner's own materials (pgvector) to nudge word choice/register —
    # never content. Best-effort: any failure degrades to a pure-LLM translation. Flip
    # TRANSLATOR_RAG_ENABLED=true to ground translations in your ingested vocabulary/examples.
    translator_rag_enabled: bool = False
    translator_hint_k: int = 3  # how many material snippets the hints node may surface
    translator_context_turns: int = 6  # prior turns fed to the translate node as context
    # Tap-to-talk: the user controls start/stop, so use a longer silence gate than kanji recall
    # — natural mid-sentence pauses ("Permisi … saya ingin …") must NOT split one turn into many.
    translator_vad_silence_secs: float = 2.5
    # Daily-streak achievement thresholds (doc 33). A local day only counts toward the streak once
    # the learner clears a real goal — not on the first incidental token/second of usage:
    #   • kanji: one full round = `session_card_count` reviews
    #   • translator: at least this many translated turns
    translator_streak_min_turns: int = 2
    #   • tutor: at least this many seconds of conversation audio (STT + TTS) in one session
    tutor_streak_min_secs: int = 30
    # Hard wall-clock cap on a tutor session (a 3-min countdown). Ends the session even if the
    # learner is silent — so an idle WebSocket can't linger. Separate from XP/quota metering.
    tutor_session_secs: int = 180

    # Live tutor engine (spec 004c, ADR-020): a Gemini Live session relayed through this server.
    # Off unless this switch is on AND an admin activated the user (`quotas.tutor_engine='live'`).
    # Turning the switch off returns every user to the classic engine at once.
    tutor_live_enabled: bool = False
    tutor_live_model: str = "gemini-3.1-flash-live-preview"  # S2: follows silent steering notes
    tutor_live_voice: str = "Kore"
    tutor_live_checkin_secs: float = 12.0   # silence before the tutor asks once
    tutor_live_idle_end_secs: float = 12.0  # further silence before the session ends
    tutor_live_wrapup_secs: float = 20.0    # cue the tutor to wrap up this long before the end
    tutor_live_meter_secs: float = 5.0      # usage is recorded and caps are checked this often
    # Who decides that the learner's turn is over: "ours" (the relay, `tutor_turns.py` — waits
    # through thinking pauses) or "model" (Gemini's fixed-silence detector). "model" is the
    # fallback if manual turn control misbehaves.
    tutor_live_turns: str = "ours"

    # Realtime notifications (doc 35). Default transport is single-process (in-memory fan-out) —
    # correct for local dev, the e2e harness, and a single Cloud Run instance. Flip `pubsub_enabled`
    # in multi-instance prod so an event on one instance reaches WebSockets on the others.
    pubsub_enabled: bool = False
    pubsub_notifications_topic: str = "nihonjung-user-notifications"
    notifications_history_limit: int = 50  # max rows returned by GET /notifications

    # Kanji data enrichment (doc 37): LLM fills missing readings/meanings/strokes/examples for a
    # glyph, optionally grounded by a Tavily web search. Empty Tavily key → LLM-only (no web).
    tavily_api_key: str = ""
    kanji_enrich_enabled: bool = True

    # CORS allow-origin (the PWA dev server / prod origin).
    frontend_origin: str = "http://localhost:5173"

    # local storage for raw uploads (gitignored)
    data_dir: Path = BACKEND_DIR / "data" / "raw"

    # fixed dev owner (seeded in migration 0001) — no auth in this slice
    dev_owner_id: str = "00000000-0000-7000-8000-000000000001"
    # email of the seeded dev owner row; set OWNER_SEED_EMAIL to the owner's Google account
    owner_seed_email: str = "owner@example.com"

    @property
    def is_prod(self) -> bool:
        return self.env.lower() in {"production", "prod"}

    @property
    def allowed_emails_list(self) -> set[str]:
        return {e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()}

    @property
    def admin_emails_list(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}


def _enable_langsmith(s: "Settings") -> None:
    """Turn on LangChain/LangSmith tracing for all LLM invokes (must run before LangChain use)."""
    if not s.langsmith_api_key:
        return
    for k, v in {
        "LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": s.langsmith_api_key,
        "LANGSMITH_PROJECT": s.langsmith_project,
        # legacy names for older langchain versions
        "LANGCHAIN_TRACING_V2": "true", "LANGCHAIN_API_KEY": s.langsmith_api_key,
        "LANGCHAIN_PROJECT": s.langsmith_project,
    }.items():
        os.environ.setdefault(k, v)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    _enable_langsmith(s)
    return s
