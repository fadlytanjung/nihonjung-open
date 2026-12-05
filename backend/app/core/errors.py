"""Application error type + the uniform error envelope (api-contract §3).

Every 4xx/5xx response is shaped as:
    {"error": {"code", "message", "details"?, "request_id"}}
where `code` is a stable machine string from the catalog below.
"""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger(__name__)

# Stable code -> default HTTP status (api-contract §3). AppError may override the status.
ERROR_STATUS = {
    "validation_error": 400,
    "unauthenticated": 401,
    "not_allowlisted": 403,
    "forbidden_role": 403,
    "exam_not_enabled": 403,
    "not_found": 404,
    "conflict": 409,
    "unprocessable": 422,
    "quota_exceeded": 429,
    "upstream_unavailable": 502,
    "service_unavailable": 503,
    "internal": 500,
}


class AppError(Exception):
    """A handled application error that maps to the uniform envelope."""

    def __init__(
        self,
        code: str,
        status: int | None = None,
        message: str = "",
        details: dict | None = None,
    ):
        self.code = code
        self.status = status or ERROR_STATUS.get(code, 400)
        self.message = message or code.replace("_", " ").capitalize()
        self.details = details
        super().__init__(self.message)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "") or request.headers.get("x-request-id", "")


def _envelope(request: Request, code: str, message: str, details: dict | None) -> dict:
    err: dict = {"code": code, "message": message, "request_id": _request_id(request)}
    if details is not None:
        err["details"] = details
    return {"error": err}


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content=_envelope(request, exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg", "")} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=400,
            content=_envelope(
                request, "validation_error", "Request failed validation", {"fields": fields}
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {401: "unauthenticated", 403: "forbidden_role", 404: "not_found"}.get(
            exc.status_code, "internal"
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(request, code, str(exc.detail), None),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content=_envelope(request, "internal", "Internal server error", None),
        )
