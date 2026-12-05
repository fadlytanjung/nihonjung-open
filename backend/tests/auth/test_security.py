"""Unit tests for token + refresh primitives (core/security.py)."""
import uuid
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.core.security import decode_access, hash_refresh, mint_access, new_refresh
from tests.conftest import make_settings


def _user():
    return SimpleNamespace(id=uuid.uuid4(), role="learner", ui_lang="id")


def test_mint_decode_roundtrip():
    s = make_settings()
    u = _user()
    cu = decode_access(mint_access(u, s), s)
    assert str(cu.id) == str(u.id)
    assert cu.role == "learner"
    assert cu.ui_lang == "id"


def test_expired_token_rejected():
    s = make_settings(jwt_access_ttl_minutes=-1)
    with pytest.raises(AppError) as e:
        decode_access(mint_access(_user(), s), s)
    assert e.value.code == "unauthenticated"
    assert e.value.status == 401


def test_tampered_token_rejected():
    s = make_settings()
    with pytest.raises(AppError):
        decode_access(mint_access(_user(), s) + "tamper", s)


def test_wrong_secret_rejected():
    s = make_settings()
    tok = mint_access(_user(), s)
    with pytest.raises(AppError):
        decode_access(tok, make_settings(jwt_secret="a-different-secret"))


def test_refresh_is_opaque_and_hash_is_deterministic():
    raw = new_refresh()
    assert len(raw) > 30
    assert hash_refresh(raw) == hash_refresh(raw)
    assert hash_refresh(raw) != raw
