import logging

from sqlalchemy import text

from ..database import SessionLocal


logger = logging.getLogger(__name__)

MAX_MEMORY_FACTS = 20


async def get_user_memory(user_id: str) -> list[str]:
    """
    Возвращает активные факты только указанного пользователя.
    """

    async with SessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT fact_text
                FROM assistant.memory_facts
                WHERE user_id = :user_id
                  AND is_deleted = FALSE
                ORDER BY updated_at DESC
                LIMIT :limit
            """),
            {
                "user_id": user_id,
                "limit": MAX_MEMORY_FACTS,
            },
        )

        return [
            row.fact_text
            for row in result.fetchall()
        ]
        
async def save_memory_fact(
    user_id: str,
    fact_text: str,
) -> dict:
    """
    Сохраняет факт в персональную память пользователя.
    Повторный факт обновляет существующую запись.
    """

    fact_text = fact_text.strip()

    if not fact_text or len(fact_text) > 1000:
        return {"error": "invalid_fact_text"}

    async with SessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT fact_id
                FROM assistant.memory_facts
                WHERE user_id = :user_id
                  AND is_deleted = FALSE
                  AND lower(trim(fact_text)) = lower(trim(:fact_text))
                LIMIT 1
            """),
            {
                "user_id": user_id,
                "fact_text": fact_text,
            },
        )

        existing = result.first()

        if existing:
            await session.execute(
                text("""
                    UPDATE assistant.memory_facts
                    SET fact_text = :fact_text,
                        version = version + 1,
                        updated_at = now()
                    WHERE fact_id = :fact_id
                      AND user_id = :user_id
                      AND is_deleted = FALSE
                """),
                {
                    "fact_id": existing.fact_id,
                    "user_id": user_id,
                    "fact_text": fact_text,
                },
            )
            await session.commit()

            return {"status": "updated"}

        await session.execute(
            text("""
                INSERT INTO assistant.memory_facts (
                    user_id,
                    fact_text
                )
                VALUES (
                    :user_id,
                    :fact_text
                )
            """),
            {
                "user_id": user_id,
                "fact_text": fact_text,
            },
        )

        await session.commit()

        return {"status": "saved"}
    
async def delete_memory_fact(
    user_id: str,
    fact_text: str,
) -> dict:
    fact_text = fact_text.strip()

    if not fact_text:
        return {"error": "invalid_fact_text"}

    async with SessionLocal() as session:
        result = await session.execute(
            text("""
                UPDATE assistant.memory_facts
                SET is_deleted = TRUE,
                    deleted_at = now(),
                    updated_at = now(),
                    version = version + 1
                WHERE user_id = :user_id
                  AND is_deleted = FALSE
                  AND lower(trim(fact_text)) = lower(trim(:fact_text))
            """),
            {
                "user_id": user_id,
                "fact_text": fact_text,
            },
        )

        await session.commit()

        if result.rowcount == 0:
            return {"status": "not_found"}

        return {"status": "deleted"}