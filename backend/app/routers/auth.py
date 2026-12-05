"""Auth endpoints — Google credential login, refresh rotation, logout (api-contract §4)."""
from fastapi import APIRouter, Response

from app.core.deps import SessionDep, SettingsDep
from app.schemas.auth import (
    GoogleExchangeRequest,
    GoogleLoginRequest,
    LoginResponse,
    RefreshRequest,
    TokenResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/google/exchange", response_model=LoginResponse)
async def google_exchange(
    body: GoogleExchangeRequest, session: SessionDep, settings: SettingsDep
) -> LoginResponse:
    """FE redirect flow: exchange the Google auth code, then issue our tokens."""
    return await AuthService(session, settings).google_exchange(
        body.code, body.redirect_uri, timezone=body.timezone
    )


@router.post("/google", response_model=LoginResponse)
async def google_login(
    body: GoogleLoginRequest, session: SessionDep, settings: SettingsDep
) -> LoginResponse:
    """GIS One-Tap / raw id_token path: verify the credential, then issue our tokens."""
    return await AuthService(session, settings).google_login(
        body.credential, timezone=body.timezone
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    body: RefreshRequest, session: SessionDep, settings: SettingsDep
) -> TokenResponse:
    return await AuthService(session, settings).refresh(body.refresh_token)


@router.post("/logout", status_code=204)
async def logout(body: RefreshRequest, session: SessionDep, settings: SettingsDep) -> Response:
    await AuthService(session, settings).logout(body.refresh_token)
    return Response(status_code=204)
