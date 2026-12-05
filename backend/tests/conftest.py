"""Unit-test fakes + helpers for the auth/quota foundation.

These are pure in-memory fakes (no DB / no network), so the auth + quota *logic* is tested in
isolation. DB-backed integration tests (testcontainers, doc 30) come with the feature work.
"""
from datetime import UTC, datetime
from types import SimpleNamespace

from app.db.base import uuid7
from app.models import AllowedEmail, RefreshToken
from app.services.auth_service import AuthService


# ── settings double ───────────────────────────────────────────────────────────
def make_settings(**over) -> SimpleNamespace:
    base = dict(
        jwt_secret="test-secret",
        jwt_algorithm="HS256",
        jwt_access_ttl_minutes=60,
        jwt_refresh_ttl_days=30,
        google_oauth_client_id="client.apps.googleusercontent.com",
        default_daily_audio_limit_seconds=600,
        default_daily_token_limit=200_000,
        default_monthly_audio_limit_seconds=18_000,
        dev_owner_id="00000000-0000-7000-8000-000000000001",
        owner_seed_email="owner@example.com",
        default_timezone="Asia/Singapore",
        tutor_live_enabled=False,  # spec 004c: the live tutor engine is opt-in
        tutor_session_secs=180,
        gcs_bucket="",  # empty → profile-photo copy short-circuits (no GCS/network in unit tests)
        allowed_emails_list=set(),
        admin_emails_list=set(),
    )
    base.update(over)
    return SimpleNamespace(**base)


# ── fakes ─────────────────────────────────────────────────────────────────────
class FakeSession:
    async def commit(self) -> None:
        return None

    async def get(self, *args, **kwargs):
        # QuotaService builds a real UserRepo over the session to resolve the user's timezone;
        # no user row in unit tests → None → the default timezone is used.
        return None


class FakeVerifier:
    def __init__(self, claims: dict):
        self.claims = claims

    def _norm(self) -> dict:
        return {
            "sub": self.claims["sub"],
            "email": self.claims["email"],
            "name": self.claims.get("name"),
            "picture": self.claims.get("picture"),
        }

    async def verify(self, id_token_str: str) -> dict:
        return self._norm()

    async def exchange_and_verify(self, code: str, redirect_uri: str) -> dict:
        return self._norm()


class FakeUserRepo:
    def __init__(self):
        self.by_id: dict = {}
        self._by_email: dict = {}
        self._by_sub: dict = {}
        self.allowed: dict = {}
        self.touched: list = []

    async def get_by_id(self, user_id):
        return self.by_id.get(user_id)

    async def get_by_email(self, email):
        return self._by_email.get(email.lower())

    async def get_by_google_sub(self, sub):
        return self._by_sub.get(sub)

    async def add(self, user):
        if user.id is None:
            user.id = uuid7()
        self.by_id[user.id] = user
        self._by_email[user.email.lower()] = user
        if user.google_sub:
            self._by_sub[user.google_sub] = user
        return user

    async def touch_last_login(self, user_id):
        self.touched.append(user_id)

    async def update_profile(self, user_id, **fields):
        user = self.by_id.get(user_id)
        if user:
            for k, v in fields.items():
                if v is not None:
                    setattr(user, k, v)

    async def merge_onboarding(self, user_id, patch):
        user = self.by_id.get(user_id)
        if user and patch:
            user.onboarding = {**(user.onboarding or {}), **patch}

    async def merge_preferences(self, user_id, patch):
        user = self.by_id.get(user_id)
        if user and patch:
            user.preferences = {**(getattr(user, "preferences", None) or {}), **patch}

    async def allowed_email_get(self, email):
        return self.allowed.get(email.lower())

    async def allowed_email_add(self, email, role):
        row = AllowedEmail(email=email.lower(), role=role)
        self.allowed[email.lower()] = row
        return row


class FakeQuotaRepo:
    def __init__(self):
        self.store: dict = {}

    async def get(self, user_id):
        return self.store.get(user_id)

    async def add(self, quota):
        self.store[quota.user_id] = quota
        return quota

    async def update(self, user_id, **fields):
        q = self.store.get(user_id)
        for k, v in fields.items():
            setattr(q, k, v)


class FakeUsageRepo:
    def __init__(self):
        self.today = None
        self.month = 0
        self.increments: list = []
        self.events: list = []

    async def add_event(self, event):
        self.events.append(event)
        return event

    async def get_today(self, user_id, today=None):
        return self.today

    async def month_audio_seconds(self, user_id, today=None):
        return self.month

    async def daily_breakdown(self, user_id, today=None, tz_name=None):
        return getattr(self, "breakdown", [])

    async def increment(
        self, user_id, today=None, *, audio_seconds=0, input_tokens=0, output_tokens=0, est_cost=0
    ):
        self.increments.append(
            {"audio": audio_seconds, "in_": input_tokens, "out": output_tokens, "cost": est_cost}
        )
        cur = self.today
        row = SimpleNamespace(
            audio_seconds_used=(cur.audio_seconds_used if cur else 0) + audio_seconds,
            input_tokens_used=(cur.input_tokens_used if cur else 0) + input_tokens,
            output_tokens_used=(cur.output_tokens_used if cur else 0) + output_tokens,
        )
        self.today = row
        return row


class FakeTokenRepo:
    def __init__(self):
        self.rows: list = []

    async def create(self, *, user_id, family_id, token_hash, expires_at):
        rt = RefreshToken(
            user_id=user_id, family_id=family_id, token_hash=token_hash, expires_at=expires_at
        )
        rt.id = uuid7()
        rt.revoked_at = None
        self.rows.append(rt)
        return rt

    async def by_hash(self, token_hash):
        return next((r for r in self.rows if r.token_hash == token_hash), None)

    async def revoke(self, token_id):
        for r in self.rows:
            if r.id == token_id and r.revoked_at is None:
                r.revoked_at = datetime.now(UTC)

    async def revoke_family(self, family_id):
        for r in self.rows:
            if r.family_id == family_id and r.revoked_at is None:
                r.revoked_at = datetime.now(UTC)


def build_service(settings, *, verifier=None) -> AuthService:
    """An AuthService wired to in-memory fakes."""
    svc = AuthService(FakeSession(), settings, verifier=verifier)
    svc.users = FakeUserRepo()
    svc.quotas = FakeQuotaRepo()
    svc.usage = FakeUsageRepo()
    svc.tokens = FakeTokenRepo()
    return svc
