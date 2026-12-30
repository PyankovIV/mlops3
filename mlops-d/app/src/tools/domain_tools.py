
import httpx

from ..config import settings
from ..auth import get_token_for_user


VALID_SERVICES = {"upload", "auth", "search"}


async def domain_get(path: str, user: dict) -> dict:
    token = get_token_for_user(user["user_id"])

    headers = {
        "Authorization": f"Bearer {token}"
    }

    async with httpx.AsyncClient(
        base_url=settings.domain_api_url,
        timeout=5.0,
    ) as client:
        response = await client.get(
            path,
            headers=headers,
        )

    if response.status_code == 404:
        return {"error": "not_found"}

    if response.status_code in (401, 403):
        raise RuntimeError(
            "Domain API authentication failed"
        )

    response.raise_for_status()

    return response.json()


async def get_account(user: dict) -> dict:
    return await domain_get("/account", user)


async def get_service_status(
    user: dict,
    service_id: str,
) -> dict:
    if service_id not in VALID_SERVICES:
        return {"error": "unknown_service"}

    return await domain_get(
        f"/service-status/{service_id}",
        user,
    )
    
    
async def search_tickets(user: dict) -> dict:
    return await domain_get("/tickets", user)


async def get_ticket(
    user: dict,
    ticket_id: str,
) -> dict:
    if not ticket_id or len(ticket_id) > 64:
        return {"error": "invalid_ticket_id"}

    return await domain_get(
        f"/tickets/{ticket_id}",
        user,
    )