
from qdrant_client import QdrantClient, models
from sqlalchemy import bindparam, text

from ..config import settings
from ..database import engine
from ..observability.tracing import get_tracer
from ..rag.embeddings import embed_query


COLLECTION_NAME = "building_knowledge"
MAX_QUERY_LENGTH = 1000
DEFAULT_LIMIT = 5
MIN_RELEVANCE_SCORE = 0.60

tracer = get_tracer()


async def get_allowed_versions(user: dict) -> list[str]:
    """Получает только активные версии, разрешённые пользователю."""

    query = text("""
        SELECT v.version_id
        FROM assistant.knowledge_document_versions v
        JOIN assistant.knowledge_documents d
            ON d.document_id = v.document_id
        WHERE v.status = 'active'
          AND (
                d.access_scope = 'public'
                OR (
                    d.access_scope = 'tenant'
                    AND d.tenant_id = :tenant_id
                )
                OR (
                    d.access_scope = 'operator'
                    AND d.tenant_id = :tenant_id
                    AND :role = 'operator'
                )
          )
    """)

    async with engine.connect() as conn:
        result = await conn.execute(
            query,
            {
                "tenant_id": user["tenant_id"],
                "role": user["role"],
            },
        )

        return [str(row.version_id) for row in result]


async def validate_chunks(
    chunk_ids: list[str],
    user: dict,
) -> list[dict]:
    """Повторно проверяет найденные фрагменты по PostgreSQL."""

    if not chunk_ids:
        return []

    query = text("""
        SELECT
            c.chunk_id,
            c.content,
            d.source_document_id AS document_id,
            d.title,
            v.version_number,
            d.access_scope,
            d.tenant_id
        FROM assistant.knowledge_chunks c
        JOIN assistant.knowledge_document_versions v
            ON v.version_id = c.version_id
        JOIN assistant.knowledge_documents d
            ON d.document_id = v.document_id
        WHERE c.chunk_id IN :chunk_ids
          AND v.status = 'active'
          AND (
                d.access_scope = 'public'
                OR (
                    d.access_scope = 'tenant'
                    AND d.tenant_id = :tenant_id
                )
                OR (
                    d.access_scope = 'operator'
                    AND d.tenant_id = :tenant_id
                    AND :role = 'operator'
                )
          )
    """).bindparams(bindparam("chunk_ids", expanding=True))

    async with engine.connect() as conn:
        result = await conn.execute(
            query,
            {
                "chunk_ids": chunk_ids,
                "tenant_id": user["tenant_id"],
                "role": user["role"],
            },
        )

        return [dict(row._mapping) for row in result]


async def search_knowledge(
    user: dict,
    query: str,
) -> dict:
    """Ищет знания с проверкой доступа и актуальности."""

    if not isinstance(query, str) or not query.strip():
        return {"error": "empty_query"}

    query = query.strip()

    if len(query) > MAX_QUERY_LENGTH:
        return {"error": "query_too_long"}

    # Получаем разрешённые версии.
    with tracer.start_as_current_span(
        "agent.rag.get_allowed_versions"
    ) as span:
        allowed_versions = await get_allowed_versions(user)

        span.set_attribute(
            "rag.allowed_versions_count",
            len(allowed_versions),
        )

    if not allowed_versions:
        return {
            "query": query,
            "results": [],
            "message": "Доступные документы не найдены.",
        }

    # Создаём embedding запроса.
    with tracer.start_as_current_span("agent.rag.embed_query"):
        vector = embed_query(query)

    client = QdrantClient(url=settings.qdrant_url)

    try:
        # Ищем только по разрешённым версиям.
        with tracer.start_as_current_span(
            "agent.rag.qdrant_search"
        ) as span:
            response = client.query_points(
                collection_name=COLLECTION_NAME,
                query=vector,
                query_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="version_id",
                            match=models.MatchAny(
                                any=allowed_versions
                            ),
                        )
                    ]
                ),
                limit=DEFAULT_LIMIT,
                with_payload=True,
                with_vectors=False,
            )

            points = response.points

            span.set_attribute(
                "rag.qdrant_results_count",
                len(points),
            )

    finally:
        client.close()

    if not points:
        return {
            "query": query,
            "results": [],
            "message": "Подходящие документы не найдены.",
        }

    # Не доверяем payload Qdrant:
    # повторно проверяем chunk_id через PostgreSQL.
    chunk_ids = [
        str(point.payload["chunk_id"])
        for point in points
        if point.payload and point.payload.get("chunk_id")
    ]

    with tracer.start_as_current_span(
        "agent.rag.validate_access"
    ) as span:
        valid_chunks = await validate_chunks(chunk_ids, user)

        span.set_attribute(
            "rag.candidate_chunks_count",
            len(chunk_ids),
        )
        span.set_attribute(
            "rag.valid_chunks_count",
            len(valid_chunks),
        )

    chunks_by_id = {
        str(chunk["chunk_id"]): chunk
        for chunk in valid_chunks
    }

    results = []
    rejected_count = 0
    relevance_scores = []

    for point in points:
        if not point.payload:
            continue

        chunk_id = str(point.payload.get("chunk_id", ""))
        chunk = chunks_by_id.get(chunk_id)

        if chunk is None:
            continue

        score = float(point.score)
        relevance_scores.append(score)

        # Отбрасываем нерелевантные фрагменты.
        if score < MIN_RELEVANCE_SCORE:
            rejected_count += 1
            continue

        results.append({
            "document_id": chunk["document_id"],
            "version": chunk["version_number"],
            "title": chunk["title"],
            "content": chunk["content"],
            "score": round(score, 4),
            "citation": (
                f"{chunk['document_id']}@{chunk['version_number']}"
            ),
        })

    # Записываем статистику поиска в Jaeger.
    with tracer.start_as_current_span(
        "agent.rag.relevance_filter"
    ) as span:
        span.set_attribute(
            "rag.min_relevance_score",
            MIN_RELEVANCE_SCORE,
        )
        span.set_attribute(
            "rag.relevant_results_count",
            len(results),
        )
        span.set_attribute(
            "rag.rejected_results_count",
            rejected_count,
        )

        if relevance_scores:
            span.set_attribute(
                "rag.max_score",
                max(relevance_scores),
            )
            span.set_attribute(
                "rag.min_score",
                min(relevance_scores),
            )

    return {
        "query": query,
        "results": results,
        "min_relevance_score": MIN_RELEVANCE_SCORE,
        "rejected_count": rejected_count,
        "message": (
            "Найдены релевантные документы."
            if results
            else "Релевантные документы не найдены. "
                 "Найденные фрагменты не прошли порог релевантности."
        ),
    }
