import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_exception_handlers
from app.core.middleware import AuthMiddleware, RequestIdMiddleware
from app.db.checkpointer import close_checkpointer, init_checkpointer
from app.db.session import dispose_engine, init_engine, session_scope
from app.realtime.bus import get_bus
from app.routers import (
    admin,
    admin_content,
    auth,
    content,
    dashboard,
    exam,
    health,
    ime,
    ingest,
    kanji,
    lessons,
    me,
    notifications,
    retrieve,
    srs,
    stt,
    translator,
    tutor,
)
from app.services.auth_service import AuthService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_engine()
    async with session_scope() as session:
        await AuthService(session, settings).seed_allowlist()
    try:
        await init_checkpointer()  # durable translator transcript persistence (doc 34)
    except Exception:  # noqa: BLE001 — never block startup if checkpoint DB is unreachable
        logging.getLogger(__name__).warning("checkpointer init failed; translator will degrade", exc_info=True)
    try:
        await get_bus().start()  # realtime notification transport (in-process, or GCP if enabled)
    except Exception:  # noqa: BLE001 — degrade to no realtime, never block startup
        logging.getLogger(__name__).warning("notification bus start failed; realtime disabled", exc_info=True)
    yield
    await get_bus().close()
    await close_checkpointer()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="NihonJung API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_prod else "/docs",
        swagger_ui_parameters={"persistAuthorization": True},
    )

    def custom_openapi():
        if app.openapi_schema:
            return app.openapi_schema

        openapi_schema = FastAPI.openapi(app)

        # Add the security scheme definitions
        if "components" not in openapi_schema:
            openapi_schema["components"] = {}

        openapi_schema["components"]["securitySchemes"] = {
            "HTTPBearer": {
                "type": "http",
                "scheme": "bearer",
                "bearerFormat": "JWT",  # Optional, good for documentation clarity
                "description": "Enter your JWT token here.",
            }
        }

        # Apply it globally to all API routes
        openapi_schema["security"] = [{"HTTPBearer": []}]

        app.openapi_schema = openapi_schema
        return app.openapi_schema

    app.openapi = custom_openapi  # type: ignore[method-assign]

    # Execution order: request-id (outermost) → CORS → auth. Starlette runs middleware in
    # reverse add-order, so add request-id last.
    app.add_middleware(AuthMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIdMiddleware)

    install_exception_handlers(app)

    for r in (
        health,
        auth,
        me,
        ingest,
        retrieve,
        content,
        admin,
        admin_content,
        lessons,
        srs,
        kanji,
        ime,
        dashboard,
        stt,
        translator,
        tutor,
        exam,
        notifications,
    ):
        app.include_router(r.router, prefix="/api/v1")
    return app


app = create_app()
