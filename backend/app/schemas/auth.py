"""Auth request/response DTOs + the in-request CurrentUser principal."""
import uuid

from pydantic import BaseModel

from app.schemas.user import UserPublic


class CurrentUser(BaseModel):
    """The authenticated principal, decoded from the access JWT (set on request.state)."""

    id: uuid.UUID
    role: str
    ui_lang: str


class GoogleLoginRequest(BaseModel):
    credential: str  # Google ID-token credential (GIS One-Tap / button / a raw id_token)
    timezone: str | None = None  # browser IANA tz, stored for the local day-boundary


class GoogleExchangeRequest(BaseModel):
    code: str  # authorization code from Google's redirect (?code=...)
    redirect_uri: str  # MUST byte-match the redirect_uri the FE used to obtain the code
    timezone: str | None = None  # browser IANA tz, stored for the local day-boundary


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # access-token lifetime in seconds


class LoginResponse(TokenResponse):
    user: UserPublic
