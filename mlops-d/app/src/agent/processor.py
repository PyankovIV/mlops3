
import json
import logging
from uuid import UUID

from sqlalchemy import text
from opentelemetry.trace import Status, StatusCode
from ..database import SessionLocal
from ..observability.tracing import get_tracer
from .llm import generate_answer, generate_answer_stream
from .streaming import publish_event, finish_stream

logger = logging.getLogger(__name__)
tracer = get_tracer()


async def process_request(request_id: str):
    with tracer.start_as_current_span("agent.process_request") as span:
        span.set_attribute("agent.request_id", request_id)
        await publish_event(request_id, "start", {"request_id": request_id,"status": "running"})
        try:
            # Загружаем запрос, пользователя и историю диалога.
            with tracer.start_as_current_span("agent.load_history"):
                async with SessionLocal() as session:
                    result = await session.execute(
                        text("""
                            SELECT
                                ar.request_id,
                                ar.conversation_id,
                                ar.user_id,
                                ar.status,
                                u.tenant_id,
                                u.role
                            FROM assistant.agent_requests ar
                            JOIN assistant.users u
                                ON u.user_id = ar.user_id
                            WHERE ar.request_id = :request_id
                            FOR UPDATE OF ar
                        """),
                        {"request_id": UUID(request_id)},
                    )

                    request = result.mappings().first()

                    if request is None or request["status"] != "running":
                        await session.rollback()

                        await publish_event(request_id, "error", {"status": "unavailable","message": "Запрос не найден или уже не выполняется"})
                        await finish_stream(request_id)
                        return

                    conversation_id = request["conversation_id"]

                    user = {
                        "user_id": request["user_id"],
                        "tenant_id": request["tenant_id"],
                        "role": request["role"],
                    }

                    result = await session.execute(
                        text("""
                            SELECT role, content
                            FROM assistant.messages
                            WHERE conversation_id = :conversation_id
                              AND status = 'completed'
                              AND role IN ('user', 'assistant')
                            ORDER BY created_at, message_id
                        """),
                        {"conversation_id": conversation_id},
                    )

                    history = [
                        {
                            "role": row["role"],
                            "content": row["content"],
                        }
                        for row in result.mappings()
                    ]

                    await session.commit()

            # Модель и инструменты работают вне транзакции БД.
            
            with tracer.start_as_current_span("agent.generate_answer"):
                answer = None
                usage = None

                async for event in generate_answer_stream(
                            messages=history,
                            user=user,
                            ):
                    if event["type"] == "delta":
                        await publish_event(request_id,"delta",{"text": event["text"]},)

                    elif event["type"] == "tool":
                        await publish_event(request_id,"tool",
                                        {
                                                "name": event["name"],
                                                "status": event["status"],
                                        },)

                    elif event["type"] == "done":
                        answer = event["answer"]
                        usage = event["usage"]

                if answer is None:
                    raise RuntimeError("Stream completed without an answer")

            # Сохраняем ответ и завершаем запрос.
            with tracer.start_as_current_span("agent.save_answer"):
                async with SessionLocal() as session:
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
                                'assistant',
                                :content,
                                'completed',
                                CAST(:metadata AS JSONB)
                            )
                        """),
                        {
                            "conversation_id": conversation_id,
                            "content": answer,
                            "metadata": json.dumps({
                                "request_id": request_id,
                                "usage": usage,
                            }),
                        },
                    )

                    await session.execute(
                        text("""
                            UPDATE assistant.agent_requests
                            SET status = 'completed',
                                finished_at = NOW()
                            WHERE request_id = :request_id
                              AND status = 'running'
                        """),
                        {"request_id": UUID(request_id)},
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
                    await publish_event(request_id, "completed", {"status": "completed","answer": answer})
                    await finish_stream(request_id)
                    

        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            logger.exception(
                "Agent request %s failed",
                request_id,
            )

            async with SessionLocal() as session:
                await session.execute(
                    text("""
                        UPDATE assistant.agent_requests
                        SET status = 'failed',
                            error_message = :error,
                            finished_at = NOW()
                        WHERE request_id = :request_id
                          AND status = 'running'
                    """),
                    {
                        "request_id": UUID(request_id),
                        "error": str(exc)[:1000],
                    },
                )

                await session.commit()
                await publish_event(request_id, "error", {"status": "failed",
                                    "message": str(exc)})
                await finish_stream(request_id)
