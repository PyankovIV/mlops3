
import hashlib
import json
from datetime import datetime, timedelta, timezone
import httpx
from uuid import UUID

from ..config import settings
from ..auth import get_token_for_user
from sqlalchemy import text

from ..database import SessionLocal


VALID_SERVICES = {"upload", "auth", "search"}
VALID_PRIORITIES = {"P1", "P2", "P3"}


def calculate_payload_hash(payload: dict) -> str:
    canonical = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


async def propose_ticket(
    user: dict,
    service_id: str,
    subject: str,
    description: str,
    priority: str = "P3",
) -> dict:

    # Проверяем входные данные
    if service_id not in VALID_SERVICES:
        return {"error": "unknown_service"}

    if priority not in VALID_PRIORITIES:
        return {"error": "invalid_priority"}

    if not 3 <= len(subject) <= 200:
        return {"error": "invalid_subject"}

    if not 3 <= len(description) <= 5000:
        return {"error": "invalid_description"}

    # Формируем неизменяемое содержимое предложения
    payload = {
        "service_id": service_id,
        "subject": subject,
        "description": description,
        "priority": priority,
    }

    payload_hash = calculate_payload_hash(payload)

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=15
    )

    async with SessionLocal() as session:
        result = await session.execute(
            text("""
                INSERT INTO assistant.ticket_proposals (
                    user_id,
                    tenant_id,
                    payload,
                    payload_hash,
                    status,
                    expires_at
                )
                VALUES (
                    :user_id,
                    :tenant_id,
                    CAST(:payload AS JSONB),
                    :payload_hash,
                    'pending',
                    :expires_at
                )
                RETURNING proposal_id, created_at, expires_at
            """),
            {
                "user_id": user["user_id"],
                "tenant_id": user["tenant_id"],
                "payload": json.dumps(
                    payload,
                    ensure_ascii=False,
                ),
                "payload_hash": payload_hash,
                "expires_at": expires_at,
            },
        )

        proposal = result.mappings().one()
        await session.commit()

    return {
        "proposal_id": str(proposal["proposal_id"]),
        "status": "pending",
        "payload": payload,
        "expires_at": proposal["expires_at"].isoformat(),
        "message": (
            "Предложение сохранено. "
            "Заявка ещё не создана. "
            "Требуется подтверждение пользователя."
        ),
    }
async def confirm_ticket_proposal(
    user: dict,
    proposal_id: str,
) -> dict:
    try:
        proposal_uuid = UUID(proposal_id)
    except (ValueError, TypeError):
        return {"error": "invalid_proposal_id"}

    async with SessionLocal() as session:
        async with session.begin():

            # Блокируем предложение, чтобы два параллельных
            # подтверждения не обрабатывали его одновременно.
            result = await session.execute(
                text("""
                    SELECT *
                    FROM assistant.ticket_proposals
                    WHERE proposal_id = :proposal_id
                    FOR UPDATE
                """),
                {"proposal_id": proposal_uuid},
            )

            proposal = result.mappings().first()

            if proposal is None:
                return {"error": "proposal_not_found"}

            # Проверяем владельца и организацию.
            if (
                proposal["user_id"] != user["user_id"]
                or proposal["tenant_id"] != user["tenant_id"]
            ):
                return {"error": "proposal_not_found"}

            # Повторное подтверждение уже отправленной заявки.
            if proposal["status"] == "submitted":
                return {
                    "status": "submitted",
                    "ticket_id": proposal["external_ticket_id"],
                    "duplicate": True,
                }

            if proposal["status"] != "pending":
                return {
                    "error": "proposal_not_pending",
                    "status": proposal["status"],
                }

            # Проверяем срок действия.
            if proposal["expires_at"] <= datetime.now(timezone.utc):
                await session.execute(
                    text("""
                        UPDATE assistant.ticket_proposals
                        SET status = 'expired'
                        WHERE proposal_id = :proposal_id
                    """),
                    {"proposal_id": proposal_uuid},
                )

                return {"error": "proposal_expired"}

            payload = proposal["payload"]

            # Проверяем целостность содержимого.
            actual_hash = calculate_payload_hash(payload)

            if actual_hash != proposal["payload_hash"]:
                return {"error": "payload_hash_mismatch"}

            # Помечаем предложение подтверждённым.
            await session.execute(
                text("""
                    UPDATE assistant.ticket_proposals
                    SET status = 'confirmed',
                        confirmed_at = NOW()
                    WHERE proposal_id = :proposal_id
                """),
                {"proposal_id": proposal_uuid},
            )

            # Вызываем Domain API с постоянным ключом.
            token = get_token_for_user(user["user_id"])

            headers = {
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": str(proposal_uuid),
            }

            try:
                async with httpx.AsyncClient(
                    base_url=settings.domain_api_url,
                    timeout=10.0,
                ) as client:

                    response = await client.post(
                        "/tickets",
                        headers=headers,
                        json=payload,
                    )

                response.raise_for_status()
                ticket = response.json()

            except httpx.HTTPStatusError as exc:
                raise RuntimeError(
                    f"Domain API returned HTTP "
                    f"{exc.response.status_code}"
                ) from exc

            # Сохраняем ID созданной заявки.
            await session.execute(
                text("""
                    UPDATE assistant.ticket_proposals
                    SET status = 'submitted',
                        external_ticket_id = :ticket_id
                    WHERE proposal_id = :proposal_id
                """),
                {
                    "ticket_id": ticket["ticket_id"],
                    "proposal_id": proposal_uuid,
                },
            )

            return {
                "status": "submitted",
                "ticket": ticket,
                "duplicate": False,
            }
