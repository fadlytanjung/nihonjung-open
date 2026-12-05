"""Mint a short-lived access token for the seeded dev owner — for local e2e / curl only.

Prints a JSON line: {"token": "...", "user_id": "...", "ui_lang": "...", "api_base": "..."}.
Never use in prod (it bypasses Google login by signing with the local JWT secret). The dev owner
is the same user `seed_allowlist()` creates on startup; we create it here too if missing so the
token resolves to a real row.

    uv run python -m scripts.mint_dev_token
"""
import asyncio
import json
import os
import uuid

from app.core.config import get_settings
from app.core.security import mint_access
from app.db.session import dispose_engine, init_engine, session_scope
from app.services.auth_service import AuthService


async def mint_dev_token() -> str:
    """Mint an access token for the seeded dev owner (admin). Local use only."""
    settings = get_settings()
    init_engine()
    try:
        async with session_scope() as session:
            svc = AuthService(session, settings)
            await svc.seed_allowlist()  # idempotent — ensures the dev owner row exists
            user = await svc.users.get_by_id(uuid.UUID(settings.dev_owner_id))
            if user is None:
                raise SystemExit("dev owner not found after seed")
            return mint_access(user, settings)
    finally:
        await dispose_engine()


def resolve_token(explicit: str | None = None) -> str:
    """Token for script→API calls: --token arg, then $API_TOKEN, then a local mint."""
    token = explicit or os.getenv("API_TOKEN")
    return token if token else asyncio.run(mint_dev_token())


async def main() -> None:
    settings = get_settings()
    token = await mint_dev_token()
    base = os.getenv("API_BASE", "http://localhost:8080/api/v1")
    print(json.dumps({
        "token": token,
        "user_id": settings.dev_owner_id,
        "api_base": base,
    }))


if __name__ == "__main__":
    asyncio.run(main())
