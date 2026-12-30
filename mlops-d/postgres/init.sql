BEGIN;

CREATE SCHEMA IF NOT EXISTS assistant;
CREATE SCHEMA IF NOT EXISTS building_api;

SET search_path TO assistant, public;

-- Пользователи и организации
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'operator')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_tenant
    ON users(tenant_id);

-- Диалоги
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    title TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE INDEX IF NOT EXISTS idx_conversations_user
    ON conversations(user_id, updated_at DESC);

-- Сообщения
CREATE TABLE IF NOT EXISTS messages (
    message_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL
        REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (
        role IN ('system', 'user', 'assistant', 'tool')
    ),
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (
        status IN ('pending', 'completed', 'failed', 'cancelled')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages(conversation_id, created_at);

-- Состояния запросов агента
CREATE TABLE IF NOT EXISTS agent_requests (
    request_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(conversation_id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN ('running', 'completed', 'cancelled', 'failed')
    ),
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    UNIQUE(user_id, idempotency_key)
);

-- Долговременная память
CREATE TABLE IF NOT EXISTS memory_facts (
    fact_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    fact_text TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_memory_user
    ON memory_facts(user_id, is_deleted);

-- Предложения создания обращений
CREATE TABLE IF NOT EXISTS ticket_proposals (
    proposal_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    tenant_id TEXT NOT NULL,
    payload JSONB NOT NULL,
    payload_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'confirmed', 'submitted', 'expired', 'cancelled')
    ),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    confirmed_at TIMESTAMPTZ,
    external_ticket_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_ticket_proposals_user
    ON ticket_proposals(user_id, status);

-- Идемпотентность пользовательских запросов
CREATE TABLE IF NOT EXISTS idempotency_records (
    user_id TEXT NOT NULL REFERENCES users(user_id),
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    request_id UUID REFERENCES agent_requests(request_id),
    response JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY(user_id, idempotency_key)
);

-- База знаний: документы
CREATE TABLE IF NOT EXISTS knowledge_documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT,
    owner_user_id TEXT REFERENCES users(user_id),
    access_scope TEXT NOT NULL CHECK (
        access_scope IN ('public', 'tenant', 'operator')
    ),
    title TEXT NOT NULL,
    source_name TEXT,
    created_by TEXT REFERENCES users(user_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    source_kind TEXT NOT NULL DEFAULT 'manual',
    source_document_id TEXT,
    CONSTRAINT knowledge_documents_scope_check CHECK (
        (access_scope = 'public'
            AND tenant_id IS NULL
            AND owner_user_id IS NULL)
        OR
        (access_scope IN ('tenant', 'operator')
            AND tenant_id IS NOT NULL
            AND owner_user_id IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_tenant
    ON knowledge_documents(tenant_id);

CREATE INDEX IF NOT EXISTS idx_knowledge_documents_owner
    ON knowledge_documents(owner_user_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_source_document_id
    ON knowledge_documents(source_document_id)
    WHERE source_document_id IS NOT NULL;

-- Версии документов базы знаний
CREATE TABLE IF NOT EXISTS knowledge_document_versions (
    version_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL
        REFERENCES knowledge_documents(document_id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    content_sha256 TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'processing' CHECK (
        status IN ('processing', 'active', 'superseded', 'failed')
    ),
    chunk_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    indexed_at TIMESTAMPTZ,
    source_status TEXT NOT NULL DEFAULT 'current'
        CHECK (source_status IN ('current', 'obsolete')),
    UNIQUE(document_id, version_number)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_knowledge_one_active_version
    ON knowledge_document_versions(document_id)
    WHERE status = 'active';

CREATE INDEX IF NOT EXISTS idx_knowledge_versions_document
    ON knowledge_document_versions(document_id, version_number DESC);

-- Фрагменты документов
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version_id UUID NOT NULL
        REFERENCES knowledge_document_versions(version_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL,
    token_count INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(version_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_chunks_version
    ON knowledge_chunks(version_id, chunk_index);

COMMIT;
