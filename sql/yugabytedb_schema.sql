-- YugabyteDB / PostgreSQL compatible schema mirroring LocalMekoStore.
-- Meko runs on YugabyteDB/Postgres underneath; deploy this schema when
-- promoting audit-ledger state into an AMP Postgres cluster inside a datapack.

CREATE TABLE IF NOT EXISTS meko_memories (
    id              TEXT PRIMARY KEY,
    datapack_id     TEXT NOT NULL,
    namespace       TEXT NOT NULL CHECK (namespace IN ('episodes', 'facts', 'decisions', 'policies')),
    key             TEXT NOT NULL,
    content         TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    conversation_id TEXT,
    source_evidence TEXT NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    authority       INTEGER NOT NULL DEFAULT 1,
    tags_json       TEXT NOT NULL DEFAULT '[]',
    metadata_json   TEXT NOT NULL DEFAULT '{}',
    supersedes_id   TEXT REFERENCES meko_memories(id),
    superseded_by   TEXT REFERENCES meko_memories(id),
    promoted_to_kb  BOOLEAN NOT NULL DEFAULT FALSE,
    access_count    INTEGER NOT NULL DEFAULT 0,
    content_hash    TEXT NOT NULL,
    token_count     INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_meko_memories_dp_ns
    ON meko_memories (datapack_id, namespace, superseded_by);

CREATE TABLE IF NOT EXISTS meko_kb_documents (
    document_id     TEXT PRIMARY KEY,
    datapack_id     TEXT NOT NULL,
    title           TEXT NOT NULL,
    content         TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    metadata_json   TEXT NOT NULL DEFAULT '{}',
    token_count     INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meko_artifacts (
    artifact_id     TEXT PRIMARY KEY,
    datapack_id     TEXT NOT NULL,
    content_hash    TEXT NOT NULL,
    filename        TEXT NOT NULL,
    content_type    TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    content_base64  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    UNIQUE (datapack_id, content_hash)
);

CREATE TABLE IF NOT EXISTS meko_conversations (
    id              TEXT PRIMARY KEY,
    datapack_id     TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    title           TEXT NOT NULL,
    session_id      TEXT,
    metadata_json   TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meko_conversation_messages (
    message_id      TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES meko_conversations(id),
    datapack_id     TEXT NOT NULL,
    agent_id        TEXT NOT NULL,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    token_count     INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meko_audit_ledger (
    seq             BIGINT NOT NULL,
    datapack_id     TEXT NOT NULL,
    entry_id        TEXT PRIMARY KEY,
    conversation_id TEXT,
    agent_id        TEXT NOT NULL,
    action          TEXT NOT NULL,
    namespace       TEXT,
    record_id       TEXT,
    supersedes_id   TEXT,
    source_evidence TEXT NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL,
    access_count    INTEGER NOT NULL DEFAULT 0,
    tokens_input    INTEGER NOT NULL DEFAULT 0,
    tokens_output   INTEGER NOT NULL DEFAULT 0,
    detail_json     TEXT NOT NULL DEFAULT '{}',
    timestamp       TEXT NOT NULL,
    prev_hash       TEXT NOT NULL,
    entry_hash      TEXT NOT NULL,
    UNIQUE (datapack_id, seq)
);

CREATE TABLE IF NOT EXISTS meko_token_usage (
    usage_id        TEXT PRIMARY KEY,
    datapack_id     TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    message_id      TEXT,
    agent_id        TEXT NOT NULL,
    name            TEXT NOT NULL,
    model           TEXT NOT NULL,
    input_tokens    INTEGER NOT NULL,
    output_tokens   INTEGER NOT NULL,
    total_tokens    INTEGER NOT NULL,
    created_at      TEXT NOT NULL
);
