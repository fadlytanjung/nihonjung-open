"""Token + Google primitives.

We use **PyJWT** to mint/verify our own HS256 access tokens and **google-auth** to verify the
Google ID-token credential. (Doc 11 sketched python-jose; PyJWT is the lighter standard and is
functionally identical.) Refresh tokens are opaque random strings stored only as a SHA-256 hash.
"""
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import jwt
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.auth import CurrentUser

_GOOGLE_ISS = {"https://accounts.google.com", "accounts.google.com"}
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105


def mint_access(user, settings: Settings) -> str:
    """Mint a short-lived HS256 access token for an ORM User (or anything with id/role/ui_lang)."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "role": str(user.role),
        "ui_lang": str(user.ui_lang),
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_access_ttl_minutes),
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access(token: str, settings: Settings) -> CurrentUser:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as e:
        raise AppError("unauthenticated", 401, "Invalid or expired token") from e
    try:
        return CurrentUser(
            id=uuid.UUID(claims["sub"]), role=claims["role"], ui_lang=claims["ui_lang"]
        )
    except (KeyError, ValueError) as e:
        raise AppError("unauthenticated", 401, "Malformed token") from e


def new_refresh() -> str:
    """A fresh opaque refresh token (never a JWT; the server record is the source of truth)."""
    return secrets.token_urlsafe(48)


def hash_refresh(raw: str) -> str:
    """SHA-256 hex of a refresh token — we store the hash, never the raw value."""
    return hashlib.sha256(raw.encode()).hexdigest()


class GoogleVerifier:
    """Server-side Google identity: code→token exchange + ID-token verification.

    The client secret lives only here (backend), so the code exchange and the audience-checked
    ID-token verification both happen server-side (audience = our OAuth client id).
    """

    def __init__(self, client_id: str, client_secret: str = ""):
        self.client_id = client_id
        self.client_secret = client_secret

    async def verify(self, id_token_str: str) -> dict:
        """Verify a Google ID token (signature, audience, issuer, email_verified)."""
        if not self.client_id:
            raise AppError("internal", 500, "Google client id not configured")
        try:
            claims = await run_in_threadpool(
                google_id_token.verify_oauth2_token,
                id_token_str,
                google_requests.Request(),
                self.client_id,
                clock_skew_in_seconds=10,
            )
        except ValueError as e:
            raise AppError("unauthenticated", 401, "Invalid Google credential") from e
        if claims.get("iss") not in _GOOGLE_ISS:
            raise AppError("unauthenticated", 401, "Bad token issuer")
        if not claims.get("email_verified"):
            raise AppError("not_allowlisted", 403, "Email not verified by Google")
        return {
            "sub": claims["sub"],
            "email": claims["email"],
            "name": claims.get("name"),
            "picture": claims.get("picture"),
        }

    async def exchange_and_verify(self, code: str, redirect_uri: str) -> dict:
        """Exchange an authorization code for Google tokens, then verify the id_token."""
        if not self.client_id or not self.client_secret:
            raise AppError("internal", 500, "Google OAuth client not configured")
        data = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(GOOGLE_TOKEN_URL, data=data)
        if resp.status_code != 200:
            raise AppError("unauthenticated", 401, "Google code exchange failed")
        id_token_str = resp.json().get("id_token")
        if not id_token_str:
            raise AppError("unauthenticated", 401, "No id_token in Google response")
        return await self.verify(id_token_str)
