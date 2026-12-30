BEGIN;

ALTER TABLE assistant.knowledge_documents
    ADD COLUMN IF NOT EXISTS source_document_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS
    idx_knowledge_source_document_id
ON assistant.knowledge_documents(source_document_id)
WHERE source_document_id IS NOT NULL;

COMMIT;