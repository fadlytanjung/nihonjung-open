"""Current-user profile + quota (api-contract §4)."""
from fastapi import APIRouter

from app.core.deps import CurrentUserDep, SessionDep, SettingsDep
from app.schemas.user import MeResponse, OnboardingPatch, PreferencesPatch, ProfileUpdate
from app.services.auth_service import AuthService

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeResponse)
async def me(user: CurrentUserDep, session: SessionDep, settings: SettingsDep) -> MeResponse:
    return await AuthService(session, settings).get_me(user.id)


@router.patch("/me", response_model=MeResponse)
async def update_me(
    body: ProfileUpdate, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> MeResponse:
    """Update display name / UI language / timezone (the browser posts its IANA tz here)."""
    return await AuthService(session, settings).update_profile(
        user.id,
        display_name=body.display_name,
        ui_lang=body.ui_lang,
        timezone=body.timezone,
    )


@router.patch("/me/onboarding", response_model=MeResponse)
async def update_onboarding(
    body: OnboardingPatch, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> MeResponse:
    """Mark first-run UI step(s) seen/done — e.g. dismissing a page intro banner so it never
    shows again on any device. Shallow-merges `steps` into the user's `onboarding` map."""
    return await AuthService(session, settings).merge_onboarding(user.id, body.steps)


@router.patch("/me/preferences", response_model=MeResponse)
async def update_preferences(
    body: PreferencesPatch, user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> MeResponse:
    """Persist cross-device learner prefs (kanji smart order, …). Shallow-merges `prefs`."""
    return await AuthService(session, settings).merge_preferences(user.id, body.prefs)
