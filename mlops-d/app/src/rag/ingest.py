import asyncio
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid5

from qdrant_client import QdrantClient, models
from sqlalchemy import text

from ..config import settings
from ..database import engine
from .embeddings import embed_passages


SOURCE_FILE = Path("/app/data/domain/knowledge.jsonl")
COLLECTION_NAME = "building_knowledge"
UUID_NAMESPACE = UUID("a18e2b30-5b63-4b6f-9f62-2a7c7f5a1d31")


def stable_uuid(value: str) -> str:
    """Детерминированный UUID для одного и того же объекта."""
    return str(uuid5(UUID_NAMESPACE, value))


def load_records() -> list[dict]:
    if not SOURCE_FILE.exists():
        raise FileNotFoundError(f"Файл не найден: {SOURCE_FILE}")

    records = [
        json.loads(line)
        for line in SOURCE_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    required = {
        "document_id",
        "version",
        "title",
        "text",
        "scope",
        "tenant_id",
        "source_kind",
        "status",
    }

    seen = set()

    for number, record in enumerate(records, start=1):
        missing = required - record.keys()
        if missing:
            raise ValueError(f"Строка {number}: отсутствуют поля {missing}")

        if record["scope"] not in {"public", "tenant", "operator"}:
            raise ValueError(f"Строка {number}: неизвестный scope")

        if record["status"] not in {"current", "obsolete"}:
            raise ValueError(f"Строка {number}: неизвестный status")

        if not isinstance(record["version"], int) or record["version"] < 1:
            raise ValueError(f"Строка {number}: некорректная version")

        if not isinstance(record["text"], str) or not record["text"].strip():
            raise ValueError(f"Строка {number}: пустой text")

        if record["scope"] == "public" and record["tenant_id"] is not None:
            raise ValueError(f"Строка {number}: public не должен иметь tenant_id")

        if record["scope"] in {"tenant", "operator"} and not record["tenant_id"]:
            raise ValueError(f"Строка {number}: для этого scope нужен tenant_id")

        key = (record["document_id"], record["version"])
        if key in seen:
            raise ValueError(f"Дублируется документ и версия: {key}")
        seen.add(key)

    return sorted(
        records,
        key=lambda r: (r["document_id"], r["version"]),
    )


def ensure_collection(client: QdrantClient) -> None:
    if not client.collection_exists(COLLECTION_NAME):
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(
                size=384,
                distance=models.Distance.COSINE,
            ),
        )
        print(f"Создана коллекция Qdrant: {COLLECTION_NAME}")


async def import_record(
    record: dict,
    client: QdrantClient,
) -> str:
    source_id = record["document_id"]
    version_number = record["version"]
    content = record["text"].strip()
    title = record["title"]
    scope = record["scope"]
    tenant_id = record["tenant_id"]
    source_kind = record["source_kind"]
    source_status = record["status"]

    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

    # Сначала создаём или находим документ и версию в PostgreSQL.
    async with engine.begin() as conn:
        result = await conn.execute(
            text("""
                SELECT document_id
                FROM assistant.knowledge_documents
                WHERE source_document_id = :source_id
                FOR UPDATE
            """),
            {"source_id": source_id},
        )
        document_id = result.scalar_one_or_none()

        if document_id is None:
            result = await conn.execute(
                text("""
                    INSERT INTO assistant.knowledge_documents (
                        source_document_id,
                        tenant_id,
                        access_scope,
                        title,
                        source_name,
                        source_kind
                    )
                    VALUES (
                        :source_id,
                        :tenant_id,
                        :scope,
                        :title,
                        'knowledge.jsonl',
                        :source_kind
                    )
                    RETURNING document_id
                """),
                {
                    "source_id": source_id,
                    "tenant_id": tenant_id,
                    "scope": scope,
                    "title": title,
                    "source_kind": source_kind,
                },
            )
            document_id = result.scalar_one()
        else:
            await conn.execute(
                text("""
                    UPDATE assistant.knowledge_documents
                    SET tenant_id = :tenant_id,
                        access_scope = :scope,
                        title = :title,
                        source_kind = :source_kind,
                        source_name = 'knowledge.jsonl'
                    WHERE document_id = :document_id
                """),
                {
                    "tenant_id": tenant_id,
                    "scope": scope,
                    "title": title,
                    "source_kind": source_kind,
                    "document_id": document_id,
                },
            )

        result = await conn.execute(
            text("""
                SELECT version_id, content_sha256
                FROM assistant.knowledge_document_versions
                WHERE document_id = :document_id
                  AND version_number = :version_number
                FOR UPDATE
            """),
            {
                "document_id": document_id,
                "version_number": version_number,
            },
        )
        version = result.mappings().one_or_none()

        if version is not None:
            if version["content_sha256"] != content_hash:
                raise ValueError(
                    f"Содержимое {source_id} v{version_number} изменилось "
                    "без увеличения номера версии"
                )
            version_id = version["version_id"]
        else:
            result = await conn.execute(
                text("""
                    INSERT INTO assistant.knowledge_document_versions (
                        document_id,
                        version_number,
                        content_sha256,
                        status,
                        source_status
                    )
                    VALUES (
                        :document_id,
                        :version_number,
                        :content_hash,
                        'processing',
                        :source_status
                    )
                    RETURNING version_id
                """),
                {
                    "document_id": document_id,
                    "version_number": version_number,
                    "content_hash": content_hash,
                    "source_status": source_status,
                },
            )
            version_id = result.scalar_one()

        await conn.execute(
            text("""
                UPDATE assistant.knowledge_document_versions
                SET source_status = :source_status
                WHERE version_id = :version_id
            """),
            {
                "source_status": source_status,
                "version_id": version_id,
            },
        )

        chunk_id = stable_uuid(f"{source_id}:{version_number}:0")

        await conn.execute(
            text("""
                INSERT INTO assistant.knowledge_chunks (
                    chunk_id,
                    version_id,
                    chunk_index,
                    content,
                    token_count
                )
                VALUES (
                    CAST(:chunk_id AS uuid),
                    :version_id,
                    0,
                    :content,
                    :token_count
                )
                ON CONFLICT (version_id, chunk_index)
                DO UPDATE SET
                    content = EXCLUDED.content,
                    token_count = EXCLUDED.token_count
            """),
            {
                "chunk_id": chunk_id,
                "version_id": version_id,
                "content": content,
                "token_count": len(content.split()),
            },
        )

        await conn.execute(
            text("""
                UPDATE assistant.knowledge_document_versions
                SET chunk_count = 1
                WHERE version_id = :version_id
            """),
            {"version_id": version_id},
        )

    # Устаревшие версии сохраняем в PostgreSQL, но не индексируем.
    if source_status == "obsolete":
        async with engine.begin() as conn:
            await conn.execute(
                text("""
                    UPDATE assistant.knowledge_document_versions
                    SET status = 'superseded'
                    WHERE version_id = :version_id
                """),
                {"version_id": version_id},
            )

        client.delete(
            collection_name=COLLECTION_NAME,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="version_id",
                            match=models.MatchValue(value=str(version_id)),
                        )
                    ]
                )
            ),
        )
        return "obsolete"

    # Вектор строится из заголовка и текста документа.
    vector_text = f"{title}\n{content}"
    vector = embed_passages([vector_text])[0]

    point = models.PointStruct(
        id=stable_uuid(f"{source_id}:{version_number}:0"),
        vector=vector,
        payload={
            "document_id": source_id,
            "internal_document_id": str(document_id),
            "version_id": str(version_id),
            "version_number": version_number,
            "chunk_id": chunk_id,
            "chunk_index": 0,
            "tenant_id": tenant_id,
            "access_scope": scope,
            "source_kind": source_kind,
            "title": title,
        },
    )

    # Сначала успешно записываем вектор.
    client.upsert(
        collection_name=COLLECTION_NAME,
        points=[point],
        wait=True,
    )

    # Только после успешной записи активируем новую версию.
    async with engine.begin() as conn:
        await conn.execute(
            text("""
                UPDATE assistant.knowledge_document_versions
                SET status = 'superseded'
                WHERE document_id = :document_id
                  AND status = 'active'
                  AND version_id != :version_id
            """),
            {
                "document_id": document_id,
                "version_id": version_id,
            },
        )

        await conn.execute(
            text("""
                UPDATE assistant.knowledge_document_versions
                SET status = 'active',
                    indexed_at = NOW()
                WHERE version_id = :version_id
            """),
            {"version_id": version_id},
        )

    return "indexed"


async def main() -> None:
    records = load_records()
    client = QdrantClient(url=settings.qdrant_url)

    try:
        ensure_collection(client)

        indexed = 0
        obsolete = 0

        for record in records:
            result = await import_record(record, client)

            if result == "indexed":
                indexed += 1
            else:
                obsolete += 1

            print(
                f"{record['document_id']} "
                f"v{record['version']}: {result}"
            )

        print("\nИмпорт завершён.")
        print(f"Всего записей: {len(records)}")
        print(f"Проиндексировано: {indexed}")
        print(f"Устаревших: {obsolete}")

    finally:
        client.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
