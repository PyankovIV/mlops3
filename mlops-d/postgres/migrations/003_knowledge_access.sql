BEGIN;

-- Разрешаем исходные значения scope из knowledge.jsonl.
ALTER TABLE assistant.knowledge_documents
    DROP CONSTRAINT IF EXISTS knowledge_documents_access_scope_check;

ALTER TABLE assistant.knowledge_documents
    ADD CONSTRAINT knowledge_documents_access_scope_check
    CHECK (access_scope IN ('public', 'tenant', 'operator'));

-- Проверяем правила заполнения области доступа.
ALTER TABLE assistant.knowledge_documents
    DROP CONSTRAINT IF EXISTS knowledge_documents_check;

ALTER TABLE assistant.knowledge_documents
    ADD CONSTRAINT knowledge_documents_scope_check
    CHECK (
        (
            access_scope = 'public'
            AND tenant_id IS NULL
            AND owner_user_id IS NULL
        )
        OR
        (
            access_scope IN ('tenant', 'operator')
            AND tenant_id IS NOT NULL
            AND owner_user_id IS NULL
        )
    );

-- Сохраняем тип источника документа.
ALTER TABLE assistant.knowledge_documents
    ADD COLUMN IF NOT EXISTS source_kind TEXT NOT NULL DEFAULT 'manual';

-- Храним исходный статус документа.
ALTER TABLE assistant.knowledge_document_versions
    ADD COLUMN IF NOT EXISTS source_status TEXT NOT NULL DEFAULT 'current';

ALTER TABLE assistant.knowledge_document_versions
    ADD CONSTRAINT knowledge_source_status_check
    CHECK (source_status IN ('current', 'obsolete'));

COMMIT;