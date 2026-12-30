
import json
import hmac

from fastapi import Depends, Header, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import get_session


def load_token_map() -> dict[str, str]:
    if not settings.user_tokens_json:
        return {}

    try:
        result = json.loads(settings.user_tokens_json)
        if not isinstance(result, dict):
            raise ValueError("Token map must be a JSON object")

        return {
            str(token): str(user_id)
            for token, user_id in result.items()
        }
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise RuntimeError("Invalid USER_TOKENS_JSON configuration") from exc


TOKEN_MAP = load_token_map()


def resolve_user_id(token: str) -> str | None:
    for stored_token, user_id in TOKEN_MAP.items():
        if hmac.compare_digest(token, stored_token):
            return user_id

    return None


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
):
    if not authorization:
        raise HTTPException(
            status_code=401,
            detail="Authorization header is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, separator, token = authorization.partition(" ")

    if not separator or scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=401,
            detail="Invalid authorization format",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id = resolve_user_id(token.strip())

    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    result = await session.execute(
        text("""
            SELECT user_id, tenant_id, role
            FROM assistant.users
            WHERE user_id = :user_id
        """),
        {"user_id": user_id},
    )

    user = result.mappings().first()

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User is not registered",
        )

    return dict(user)

def get_token_for_user(user_id: str) -> str:
    matches = [
        token
        for token, mapped_user in TOKEN_MAP.items()
        if mapped_user == user_id
    ]

    if not matches:
        raise RuntimeError(
            f"No domain token configured for user: {user_id}"
        )

    return matches[0]