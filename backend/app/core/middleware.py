"""HTTP middleware: request-id propagation + bearer-token authentication.

Auth is *non-fatal* here: a valid bearer populates `request.state.user`; anything else leaves it
`None`. Route protection is enforced by the `current_user` dependency (deps.py), so public routes
(health, auth) work without per-path allowlists.
"""
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decode_access


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("x-request-id") or f"req_{uuid.uuid4().hex}"
        request.state.request_id = rid
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        return response


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request.state.user = None
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
            try:
                request.state.user = decode_access(token, get_settings())
            except AppError:
                request.state.user = None
        return await call_next(request)
