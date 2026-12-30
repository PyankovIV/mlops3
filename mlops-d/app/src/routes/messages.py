
import asyncio
import hashlib
import json
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ..agent.streaming import create_stream, read_events
from ..agent.processor import process_request
from ..auth import get_current_user
from ..database import get_session

router = APIRouter(tags=["Messages"])


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=12000)


@router.get("/conversations/{conversation_id}/messages")
async def get_messages(
    conversation_id: UUID,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    # Сначала проверяем владельца диалога.
    owner = await session.execute(
        text("""
            SELECT 1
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

    if owner.first() is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    result = await session.execute(
        text("""
            SELECT message_id, role, content, status, created_at, metadata
            FROM assistant.messages
            WHERE conversation_id = :conversation_id
              AND status = 'completed'
            ORDER BY created_at, message_id
        """),
        {"conversation_id": conversation_id},
    )

    return [dict(row) for row in result.mappings().all()]



@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_user_message(
    conversation_id: UUID,
    body: MessageCreate,
    background_tasks: BackgroundTasks,
    idempotency_key: str = Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=128,
    ),
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    request_hash = hashlib.sha256(
        body.content.encode("utf-8")
    ).hexdigest()

    # Транзакция уже начата при проверке пользователя.
    # Используем её, не вызывая session.begin() повторно.
    conversation = await session.execute(
        text("""
            SELECT conversation_id
            FROM assistant.conversations
            WHERE conversation_id = :conversation_id
              AND user_id = :user_id
              AND is_active = TRUE
            FOR UPDATE
        """),
        {
            "conversation_id": conversation_id,
            "user_id": user["user_id"],
        },
    )

    if conversation.first() is None:
        await session.rollback()
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    existing = await session.execute(
        text("""
            SELECT request_id, request_hash, status
            FROM assistant.agent_requests
            WHERE user_id = :user_id
              AND idempotency_key = :idempotency_key
        """),
        {
            "user_id": user["user_id"],
            "idempotency_key": idempotency_key,
        },
    )

    previous = existing.mappings().first()

    if previous is not None:
        await session.rollback()

        if previous["request_hash"] != request_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency key was already used with different content",
            )

        return {
            "request_id": str(previous["request_id"]),
            "status": previous["status"],
            "duplicate": True,
        }

    running = await session.execute(
        text("""
            SELECT request_id
            FROM assistant.agent_requests
            WHERE conversation_id = :conversation_id
              AND status = 'running'
            LIMIT 1
        """),
        {"conversation_id": conversation_id},
    )

    if running.first() is not None:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Another request is already running in this conversation",
        )

    request_result = await session.execute(
        text("""
            INSERT INTO assistant.agent_requests (
                conversation_id,
                user_id,
                idempotency_key,
                request_hash,
                status
            )
            VALUES (
                :conversation_id,
                :user_id,
                :idempotency_key,
                :request_hash,
                'running'
            )
            RETURNING request_id, conversation_id, status, started_at
        """),
        {
            "conversation_id": conversation_id,
            "user_id": user["user_id"],
            "idempotency_key": idempotency_key,
            "request_hash": request_hash,
        },
    )

    request = request_result.mappings().one()

    await session.execute(
        text("""
            INSERT INTO assistant.messages (
                conversation_id,
                role,
                content,
                status,
                metadata
            )
            VALUES (
                :conversation_id,
                'user',
                :content,
                'completed',
                jsonb_build_object('request_id', CAST(:request_id AS TEXT))
            )
        """),
        {
            "conversation_id": conversation_id,
            "content": body.content,
            "request_id": str(request["request_id"]),
        },
    )

    await session.execute(
        text("""
            UPDATE assistant.conversations
            SET updated_at = NOW()
            WHERE conversation_id = :conversation_id
        """),
        {"conversation_id": conversation_id},
    )

    await session.commit()

    create_stream(str(request["request_id"]))

    background_tasks.add_task(process_request,str(request["request_id"]))
    
    return {
        "request_id": str(request["request_id"]),
        "conversation_id": str(request["conversation_id"]),
        "status": "running",
        "duplicate": False}


@router.get("/requests/{request_id}")
async def get_request_status(
    request_id: UUID,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text("""
            SELECT request_id, conversation_id, status,
                   error_message, started_at, finished_at
            FROM assistant.agent_requests
            WHERE request_id = :request_id
              AND user_id = :user_id
        """),
        {
            "request_id": request_id,
            "user_id": user["user_id"],
        },
    )

    request = result.mappings().first()

    if request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    return dict(request)


@router.get("/requests/{request_id}/stream")
async def stream_request(
    request_id: UUID,
    last_event_id: str | None = Header(
        default=None,
        alias="Last-Event-ID",
    ),
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text("""
            SELECT request_id
            FROM assistant.agent_requests
            WHERE request_id = :request_id
              AND user_id = :user_id
        """),
        {
            "request_id": request_id,
            "user_id": user["user_id"],
        },
    )

    if result.first() is None:
        raise HTTPException(
            status_code=404,
            detail="Request not found",
        )

    try:
        last_id = int(last_event_id or 0)
        if last_id < 0:
            raise ValueError
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid Last-Event-ID",
        )


    async def event_generator():
        current_id = last_id

        while True:
            events, finished = await read_events(
                str(request_id),
                current_id,
                timeout=15,
            )

            for event in events:
                current_id = event["id"]

                yield (
                    f"id: {event['id']}\n"
                    f"event: {event['event']}\n"
                    f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
                )

            if finished and not events:
                break

            if not events:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
