CREATE TABLE IF NOT EXISTS assistant.knowledge_documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    tenant_id TEXT,
    owner_user_id TEXT REFERENCES assistant.users(user_id),

    access_scope TEXT NOT NULL CHECK (
        access_scope IN ('global', 'tenant', 'private')
    ),

    title TEXT NOT NULL,
    source_name TEXT,

    created_by TEXT REFERENCES assistant.users(user_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CHECK (
        (access_scope = 'global'
            AND tenant_id IS NULL
            AND owner_user_id IS NULL)
        OR
        (access_scope = 'tenant'
            AND tenant_id IS NOT NULL
            AND owner_user_id IS NULL)
        OR
        (access_scope = 'private'
            AND tenant_id IS NOT NULL
            AND owner_user_id IS NOT NULL)
    )
);


CREATE TABLE IF NOT EXISTS assistant.knowledge_document_versions (
    version_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    document_id UUID NOT NULL
        REFERENCES assistant.knowledge_documents(document_id)
        ON DELETE CASCADE,

    version_number INTEGER NOT NULL CHECK (version_number > 0),

    content_sha256 TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'processing' CHECK (
        status IN ('processing', 'active', 'superseded', 'failed')
    ),

    chunk_count INTEGER NOT NULL DEFAULT 0,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    indexed_at TIMESTAMPTZ,

    UNIQUE(document_id, version_number)
);


CREATE UNIQUE INDEX IF NOT EXISTS
    idx_knowledge_one_active_version
ON assistant.knowledge_document_versions(document_id)
WHERE status = 'active';


CREATE TABLE IF NOT EXISTS assistant.knowledge_chunks (
    chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    version_id UUID NOT NULL
        REFERENCES assistant.knowledge_document_versions(version_id)
        ON DELETE CASCADE,

    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),

    content TEXT NOT NULL,

    token_count INTEGER,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE(version_id, chunk_index)
);


CREATE INDEX IF NOT EXISTS idx_knowledge_documents_tenant
    ON assistant.knowledge_documents(tenant_id);

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_owner
    ON assistant.knowledge_documents(owner_user_id);

CREATE INDEX IF NOT EXISTS idx_knowledge_versions_document
    ON assistant.knowledge_document_versions(document_id, version_number DESC);

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_version
    ON assistant.knowledge_chunks(version_id, chunk_index);