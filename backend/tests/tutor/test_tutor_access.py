"""Who gets the live tutor engine — spec 004c. Pure rules, and the admin patch validation."""
import pytest

from app.services.tutor_access import effective_engine, session_secs, validate_patch


@pytest.mark.parametrize(
    ("live_enabled", "user_engine", "requested", "want"),
    [
        (True, "live", None, "live"),
        (True, "live", "live", "live"),
        (True, "live", "classic", "classic"),   # the learner may decline live…
        (True, "classic", "live", "classic"),   # …but can never obtain it by asking
        (True, None, None, "classic"),
        (False, "live", None, "classic"),       # global switch off → everyone classic
        (False, "live", "live", "classic"),
    ],
)
def test_ac004c_1_engine_is_live_only_when_switched_on_and_activated(live_enabled, user_engine, requested, want):
    assert effective_engine(live_enabled=live_enabled, user_engine=user_engine, requested=requested) == want


def test_ac004c_10_session_length_is_the_users_or_the_default_and_clamped():
    assert session_secs(default_secs=180, user_secs=None) == 180
    assert session_secs(default_secs=180, user_secs=300) == 300
    assert session_secs(default_secs=180, user_secs=5) == 60
    assert session_secs(default_secs=180, user_secs=9999) == 540


def test_ac004c_2_admin_patch_validation():
    assert validate_patch("live", 300) == []
    assert validate_patch(None, None) == []
    assert validate_patch("turbo", None)
    assert validate_patch(None, 59) and validate_patch(None, 541)
