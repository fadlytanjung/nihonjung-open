"""Unit tests for AuthService (provisioning, refresh rotation, seed)."""

import uuid

import pytest

from app.core.errors import AppError
from tests.conftest import FakeVerifier, build_service, make_settings

CLAIMS = {
    "sub": "google-123",
    "email": "User@Example.com",  # mixed case → must normalize to lowercase
    "name": "User",
    "picture": "http://p",
}


async def test_new_user_provisioned_as_learner():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    resp = await svc.google_login("cred")
    assert resp.user.email == "user@example.com"
    assert resp.user.role == "learner"
    assert resp.access_token and resp.refresh_token
    assert resp.token_type == "bearer"
    assert resp.user.id in svc.quotas.store  # quota provisioned
    assert len(svc.tokens.rows) == 1


async def test_code_exchange_provisions_user():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    resp = await svc.google_exchange("auth-code", "http://localhost:5173/")
    assert resp.user.email == "user@example.com"
    assert resp.access_token and resp.refresh_token
    assert len(svc.tokens.rows) == 1


async def test_admin_role_from_admin_emails():
    svc = build_service(
        make_settings(admin_emails_list={"user@example.com"}), verifier=FakeVerifier(CLAIMS)
    )
    resp = await svc.google_login("cred")
    assert resp.user.role == "admin"


async def test_refresh_rotation_and_theft_detection():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")

    rotated = await svc.refresh(login.refresh_token)
    assert rotated.refresh_token != login.refresh_token
    assert svc.tokens.rows[0].revoked_at is not None  # old one revoked (one-time use)

    # replaying the already-used refresh ⇒ family revoked + 401
    with pytest.raises(AppError) as e:
        await svc.refresh(login.refresh_token)
    assert e.value.code == "unauthenticated"
    assert all(r.revoked_at is not None for r in svc.tokens.rows)


async def test_logout_revokes_family():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    await svc.logout(login.refresh_token)
    assert all(r.revoked_at is not None for r in svc.tokens.rows)
    with pytest.raises(AppError):
        await svc.refresh(login.refresh_token)


async def test_get_me_returns_profile_and_quota():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    me = await svc.get_me(login.user.id)
    assert me.email == "user@example.com"
    assert me.quota.daily_token_limit == 200_000
    assert me.quota.tokens_used_today == 0
    assert me.quota.remaining_tokens == 200_000
    assert me.quota.enabled is True
    assert me.quota.audio_seconds_used_month == 0
    assert me.quota.breakdown == []


async def test_get_me_includes_preferences():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    me = await svc.merge_preferences(login.user.id, {"kanji_smart_order": True})
    assert me.preferences == {"kanji_smart_order": True}


async def test_merge_preferences_shallow_merge():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    uid = login.user.id
    await svc.merge_preferences(uid, {"kanji_smart_order": True})
    me = await svc.merge_preferences(uid, {"other_pref": 1})
    assert me.preferences == {"kanji_smart_order": True, "other_pref": 1}


async def test_get_me_includes_usage_breakdown_for_admin():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    user = await svc.users.get_by_id(login.user.id)
    user.role = "admin"
    svc.usage.breakdown = [
        {"operation": "content_generation", "tokens": 5000, "audio_seconds": 0},
        {"operation": "translator_tts", "tokens": 0, "audio_seconds": 30},
    ]
    me = await svc.get_me(login.user.id)
    assert len(me.quota.breakdown) == 2
    assert me.quota.breakdown[0].operation == "content_generation"
    assert me.quota.breakdown[0].tokens == 5000
    assert me.quota.breakdown[1].audio_seconds == 30


async def test_get_me_omits_usage_breakdown_for_learner():
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    svc.usage.breakdown = [
        {"operation": "content_generation", "tokens": 5000, "audio_seconds": 0},
    ]
    me = await svc.get_me(login.user.id)
    assert me.quota.breakdown == []


async def test_onboarding_defaults_empty_then_merges_per_step():
    """First-run UI state lives server-side: a new user starts empty (all intros show), and
    dismissing a step merges into the map (per page) without clobbering the others."""
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    uid = login.user.id

    assert (await svc.get_me(uid)).onboarding == {}  # brand-new → nothing dismissed

    me = await svc.merge_onboarding(uid, {"profile": True})
    assert me.onboarding == {"profile": True}

    me = await svc.merge_onboarding(uid, {"kanji": True})  # second step doesn't drop the first
    assert me.onboarding == {"profile": True, "kanji": True}


async def test_seed_allowlist_idempotent_and_owner_created():
    s = make_settings(allowed_emails_list={"a@x.com"}, admin_emails_list={"b@x.com"})
    svc = build_service(s, verifier=FakeVerifier(CLAIMS))
    await svc.seed_allowlist()
    assert svc.users.allowed["a@x.com"].role == "learner"
    assert svc.users.allowed["b@x.com"].role == "admin"
    assert uuid.UUID(s.dev_owner_id) in svc.users.by_id  # dev owner seeded
    await svc.seed_allowlist()  # second run must not raise
