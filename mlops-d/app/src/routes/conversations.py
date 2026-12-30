from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import get_current_user
from ..database import get_session


router = APIRouter(prefix="/conversations", tags=["Conversations"])


class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=200)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text("""
            INSERT INTO assistant.conversations (user_id, title)
            VALUES (:user_id, :title)
            RETURNING conversation_id, user_id, title, created_at, updated_at
        """),
        {
            "user_id": user["user_id"],
            "title": body.title,
        },
    )
    await session.commit()

    return dict(result.mappings().one())


@router.get("")
async def list_conversations(
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text("""
            SELECT conversation_id, user_id, title, created_at, updated_at
            FROM assistant.conversations
            WHERE user_id = :user_id
              AND is_active = TRUE
            ORDER BY updated_at DESC
        """),
        {"user_id": user["user_id"]},
    )

    return [dict(row) for row in result.mappings().all()]


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: UUID,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text("""
            SELECT conversation_id, user_id, title, created_at, updated_at
            FROM assistant.conversations
            WHERE conversation_id = :conversation_id
              AND user_id = :user_id
              AND is_active = TRUE
        """),
        {
            "conversation_id": conversation_id,
            "user_id": user["user_id"],
        },
    )

    conversation = result.mappings().first()

    if conversation is None:
        # Не раскрываем, существует ли чужой диалог.
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    return dict(conversation)
