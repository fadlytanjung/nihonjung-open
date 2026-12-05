"""Dashboard handler — streak + daily goal (doc 33, api-contract dashboard)."""
from fastapi import APIRouter

from app.core.deps import CurrentUserDep, SessionDep, SettingsDep
from app.repositories.dashboard_repo import DashboardRepo
from app.repositories.user_repo import UserRepo
from app.schemas.dashboard import DashboardOut
from app.services.dashboard_service import DashboardService

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(
    user: CurrentUserDep, session: SessionDep, settings: SettingsDep
) -> DashboardOut:
    svc = DashboardService(DashboardRepo(session), UserRepo(session), settings)
    return await svc.dashboard(user.id)
