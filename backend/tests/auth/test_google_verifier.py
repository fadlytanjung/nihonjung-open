"""Unit tests for Google ID-token verification (core/security.GoogleVerifier)."""
import pytest

from app.core import security
from app.core.errors import AppError
from app.core.security import GoogleVerifier

_OK = {
    "iss": "https://accounts.google.com",
    "sub": "google-123",
    "email": "user@example.com",
    "email_verified": True,
    "name": "User",
    "picture": "http://p",
}


def _patch(monkeypatch, claims=None, raises=False):
    def fake(credential, request, audience, **kwargs):
        if raises:
            raise ValueError("invalid token")
        return claims

    monkeypatch.setattr(security.google_id_token, "verify_oauth2_token", fake)


async def test_verify_ok(monkeypatch):
    _patch(monkeypatch, _OK)
    out = await GoogleVerifier("client").verify("cred")
    assert out["sub"] == "google-123"
    assert out["email"] == "user@example.com"
    assert out["picture"] == "http://p"


async def test_verify_bad_issuer(monkeypatch):
    _patch(monkeypatch, {**_OK, "iss": "evil.example.com"})
    with pytest.raises(AppError) as e:
        await GoogleVerifier("client").verify("cred")
    assert e.value.code == "unauthenticated"


async def test_verify_unverified_email(monkeypatch):
    _patch(monkeypatch, {**_OK, "email_verified": False})
    with pytest.raises(AppError) as e:
        await GoogleVerifier("client").verify("cred")
    assert e.value.code == "not_allowlisted"


async def test_verify_invalid_credential(monkeypatch):
    _patch(monkeypatch, raises=True)
    with pytest.raises(AppError) as e:
        await GoogleVerifier("client").verify("cred")
    assert e.value.code == "unauthenticated"


async def test_verify_missing_client_id():
    with pytest.raises(AppError) as e:
        await GoogleVerifier("").verify("cred")
    assert e.value.status == 500
