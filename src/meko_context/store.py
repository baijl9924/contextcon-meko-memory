"""Local SQLite/JSON Meko-compatible shared-memory datapack store.

Implements Meko's core datapack primitives offline with zero external
dependencies:
- Typed memory namespaces: ``episodes``, ``facts``, ``decisions``, ``policies``
- Knowledge-base document storage & BM25 retrieval
- Content-addressed artifacts (SHA-256 deduplicated)
- Verbatim conversations & token-usage accounting (``track_token_usage``)
- Append-only SHA-256 hash-chained provenance audit ledger
- Supersede tracking, memory promotion to KB, and conflict detection
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from .models import (
    VALID_NAMESPACES,
    AuditEntry,
    MemoryNamespace,
    MemoryRecord,
    PolicyConflict,
    SearchHit,
)
from .tokens import count_tokens, pack_items_under_budget

GENESIS_HASH = "0" * 64
_WORD_RE = re.compile(r"[a-z0-9]+(?:[-_./:][a-z0-9]+)*", re.IGNORECASE)
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
        "has", "have", "in", "is", "it", "of", "on", "or", "that", "the", "this",
        "to", "was", "were", "will", "with", "we", "our", "all", "can", "into",
        "not", "no", "ok", "get", "set", "via", "per",
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _tokenize_search(text: str) -> list[str]:
    tokens: list[str] = []
    for raw in _WORD_RE.findall(text.lower()):
        if raw not in _STOPWORDS and len(raw) > 1:
            tokens.append(raw)
        # Also index sub-parts of identifiers like "eu-west-1" or "policy:gdpr".
        if any(sep in raw for sep in "-_./:"):
            for part in re.split(r"[-_./:]", raw):
                if len(part) > 1 and part not in _STOPWORDS:
                    tokens.append(part)
    return tokens


def compute_entry_hash(payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash over an audit ledger entry payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return _sha256_text(canonical)


def _audit_hash_payload(
    *,
    seq: int,
    datapack_id: str,
    entry_id: str,
    conversation_id: str | None,
    agent_id: str,
    action: str,
    namespace: str | None,
    record_id: str | None,
    supersedes_id: str | None,
    source_evidence: str,
    confidence: float,
    access_count: int,
    tokens_input: int,
    tokens_output: int,
    detail: dict[str, Any],
    timestamp: str,
    prev_hash: str,
) -> dict[str, Any]:
    return {
        "seq": seq,
        "datapack_id": datapack_id,
        "entry_id": entry_id,
        "conversation_id": conversation_id,
        "agent_id": agent_id,
        "action": action,
        "namespace": namespace,
        "record_id": record_id,
        "supersedes_id": supersedes_id,
        "source_evidence": source_evidence,
        "confidence": round(float(confidence), 6),
        "access_count": int(access_count),
        "tokens_input": int(tokens_input),
        "tokens_output": int(tokens_output),
        "detail": detail,
        "timestamp": timestamp,
        "prev_hash": prev_hash,
    }


def _bm25_scores(query_tokens: list[str], documents: Sequence[list[str]]) -> list[float]:
    """Standard Okapi BM25 ranking (k1=1.5, b=0.75) with zero dependencies."""
    n_docs = len(documents)
    if not n_docs or not query_tokens:
        return [0.0] * n_docs
    avg_dl = sum(len(doc) for doc in documents) / max(1, n_docs)
    df: Counter[str] = Counter()
    tfs: list[Counter[str]] = []
    for doc in documents:
        tf = Counter(doc)
        tfs.append(tf)
        for term in set(query_tokens):
            if tf[term] > 0:
                df[term] += 1

    k1 = 1.5
    b = 0.75
    scores: list[float] = []
    q_unique = list(dict.fromkeys(query_tokens))
    for doc, tf in zip(documents, tfs):
        dl = len(doc)
        score = 0.0
        for term in q_unique:
            f = tf.get(term, 0)
            if f == 0:
                continue
            n_q = df.get(term, 0)
            idf = math.log(1.0 + (n_docs - n_q + 0.5) / (n_q + 0.5))
            denom = f + k1 * (1.0 - b + b * dl / max(1.0, avg_dl))
            score += idf * (f * (k1 + 1.0)) / max(1e-9, denom)
        scores.append(score)
    return scores


class LocalMekoStore:
    """SQLite-backed Meko-compatible datapack store with hash-chained ledger."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        datapack_id: str = "dp_incidentops_default",
        clock_fn=None,
    ) -> None:
        self.db_path = str(db_path)
        self.datapack_id = datapack_id
        self._clock_fn = clock_fn or _utc_now
        self._seq_cache: int | None = None
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> LocalMekoStore:
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id              TEXT PRIMARY KEY,
                datapack_id     TEXT NOT NULL,
                namespace       TEXT NOT NULL,
                key             TEXT NOT NULL,
                content         TEXT NOT NULL,
                agent_id        TEXT NOT NULL,
                conversation_id TEXT,
                source_evidence TEXT NOT NULL,
                confidence      REAL NOT NULL,
                authority       INTEGER NOT NULL DEFAULT 1,
                tags_json       TEXT NOT NULL DEFAULT '[]',
                metadata_json   TEXT NOT NULL DEFAULT '{}',
                supersedes_id   TEXT,
                superseded_by   TEXT,
                promoted_to_kb  INTEGER NOT NULL DEFAULT 0,
                access_count    INTEGER NOT NULL DEFAULT 0,
                content_hash    TEXT NOT NULL,
                token_count     INTEGER NOT NULL,
                created_at      TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memories_dp_ns
                ON memories (datapack_id, namespace, superseded_by);

            CREATE TABLE IF NOT EXISTS kb_documents (
                document_id     TEXT PRIMARY KEY,
                datapack_id     TEXT NOT NULL,
                title           TEXT NOT NULL,
                content         TEXT NOT NULL,
                content_hash    TEXT NOT NULL,
                tags_json       TEXT NOT NULL DEFAULT '[]',
                metadata_json   TEXT NOT NULL DEFAULT '{}',
                token_count     INTEGER NOT NULL,
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS artifacts (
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

            CREATE TABLE IF NOT EXISTS conversations (
                id              TEXT PRIMARY KEY,
                datapack_id     TEXT NOT NULL,
                agent_id        TEXT NOT NULL,
                title           TEXT NOT NULL,
                session_id      TEXT,
                metadata_json   TEXT NOT NULL DEFAULT '{}',
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversation_messages (
                message_id      TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                datapack_id     TEXT NOT NULL,
                agent_id        TEXT NOT NULL,
                role            TEXT NOT NULL,
                content         TEXT NOT NULL,
                token_count     INTEGER NOT NULL,
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_ledger (
                seq             INTEGER NOT NULL,
                datapack_id     TEXT NOT NULL,
                entry_id        TEXT PRIMARY KEY,
                conversation_id TEXT,
                agent_id        TEXT NOT NULL,
                action          TEXT NOT NULL,
                namespace       TEXT,
                record_id       TEXT,
                supersedes_id   TEXT,
                source_evidence TEXT NOT NULL,
                confidence      REAL NOT NULL,
                access_count    INTEGER NOT NULL DEFAULT 0,
                tokens_input    INTEGER NOT NULL DEFAULT 0,
                tokens_output   INTEGER NOT NULL DEFAULT 0,
                detail_json     TEXT NOT NULL DEFAULT '{}',
                timestamp       TEXT NOT NULL,
                prev_hash       TEXT NOT NULL,
                entry_hash      TEXT NOT NULL,
                UNIQUE (datapack_id, seq)
            );

            CREATE TABLE IF NOT EXISTS token_usage (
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
            """
        )
        self._conn.commit()

    def _next_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:12]}"

    def _append_audit(
        self,
        *,
        agent_id: str,
        action: str,
        source_evidence: str,
        confidence: float = 1.0,
        conversation_id: str | None = None,
        namespace: str | None = None,
        record_id: str | None = None,
        supersedes_id: str | None = None,
        access_count: int = 0,
        tokens_input: int = 0,
        tokens_output: int = 0,
        detail: dict[str, Any] | None = None,
    ) -> AuditEntry:
        row = self._conn.execute(
            """
            SELECT seq, entry_hash FROM audit_ledger
            WHERE datapack_id = ?
            ORDER BY seq DESC LIMIT 1
            """,
            (self.datapack_id,),
        ).fetchone()
        if row is None:
            seq = 1
            prev_hash = GENESIS_HASH
        else:
            seq = int(row["seq"]) + 1
            prev_hash = str(row["entry_hash"])
        entry_id = self._next_id("aud")
        timestamp = self._clock_fn()
        detail_obj = detail or {}
        payload = _audit_hash_payload(
            seq=seq,
            datapack_id=self.datapack_id,
            entry_id=entry_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            action=action,
            namespace=namespace,
            record_id=record_id,
            supersedes_id=supersedes_id,
            source_evidence=source_evidence,
            confidence=confidence,
            access_count=access_count,
            tokens_input=tokens_input,
            tokens_output=tokens_output,
            detail=detail_obj,
            timestamp=timestamp,
            prev_hash=prev_hash,
        )
        entry_hash = compute_entry_hash(payload)
        self._conn.execute(
            """
            INSERT INTO audit_ledger (
                seq, datapack_id, entry_id, conversation_id, agent_id, action,
                namespace, record_id, supersedes_id, source_evidence, confidence,
                access_count, tokens_input, tokens_output, detail_json,
                timestamp, prev_hash, entry_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seq,
                self.datapack_id,
                entry_id,
                conversation_id,
                agent_id,
                action,
                namespace,
                record_id,
                supersedes_id,
                source_evidence,
                round(float(confidence), 6),
                int(access_count),
                int(tokens_input),
                int(tokens_output),
                json.dumps(detail_obj, sort_keys=True, ensure_ascii=True),
                timestamp,
                prev_hash,
                entry_hash,
            ),
        )
        self._conn.commit()
        return AuditEntry(
            seq=seq,
            datapack_id=self.datapack_id,
            entry_id=entry_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            action=action,
            namespace=namespace,
            record_id=record_id,
            supersedes_id=supersedes_id,
            source_evidence=source_evidence,
            confidence=round(float(confidence), 6),
            access_count=int(access_count),
            tokens_input=int(tokens_input),
            tokens_output=int(tokens_output),
            detail=detail_obj,
            timestamp=timestamp,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )

    def _row_to_memory(self, row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=str(row["id"]),
            datapack_id=str(row["datapack_id"]),
            namespace=row["namespace"],  # type: ignore[arg-type]
            key=str(row["key"]),
            content=str(row["content"]),
            agent_id=str(row["agent_id"]),
            conversation_id=row["conversation_id"],
            source_evidence=str(row["source_evidence"]),
            confidence=float(row["confidence"]),
            authority=int(row["authority"]),
            tags=json.loads(row["tags_json"]),
            metadata=json.loads(row["metadata_json"]),
            supersedes_id=row["supersedes_id"],
            superseded_by=row["superseded_by"],
            promoted_to_kb=bool(row["promoted_to_kb"]),
            access_count=int(row["access_count"]),
            content_hash=str(row["content_hash"]),
            token_count=int(row["token_count"]),
            created_at=str(row["created_at"]),
        )

    # ------------------------------------------------------------------
    # Conversations (matches Meko MCP conversation_create / add_message)
    # ------------------------------------------------------------------
    def conversation_create(
        self,
        *,
        agent_id: str,
        title: str,
        session_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if session_id:
            existing = self._conn.execute(
                "SELECT * FROM conversations WHERE datapack_id = ? AND session_id = ?",
                (self.datapack_id, session_id),
            ).fetchone()
            if existing:
                return dict(existing)
        cid = self._next_id("conv")
        now = self._clock_fn()
        meta = metadata or {}
        self._conn.execute(
            """
            INSERT INTO conversations (id, datapack_id, agent_id, title, session_id, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (cid, self.datapack_id, agent_id, title, session_id, json.dumps(meta, sort_keys=True), now),
        )
        self._conn.commit()
        self._append_audit(
            agent_id=agent_id,
            action="conversation_create",
            source_evidence=f"session:{session_id or cid}",
            conversation_id=cid,
            detail={"title": title},
        )
        return {
            "id": cid,
            "datapack_id": self.datapack_id,
            "agent_id": agent_id,
            "title": title,
            "session_id": session_id,
            "metadata": meta,
            "created_at": now,
        }

    def conversation_add_message(
        self,
        *,
        conversation_id: str,
        agent_id: str,
        role: str,
        content: str,
    ) -> dict[str, Any]:
        mid = self._next_id("msg")
        now = self._clock_fn()
        toks = count_tokens(content)
        self._conn.execute(
            """
            INSERT INTO conversation_messages
                (message_id, conversation_id, datapack_id, agent_id, role, content, token_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (mid, conversation_id, self.datapack_id, agent_id, role, content, toks, now),
        )
        self._conn.commit()
        return {
            "status": "accepted",
            "message_id": mid,
            "conversation_id": conversation_id,
            "token_count": toks,
        }

    # ------------------------------------------------------------------
    # Typed Memory CRUD + Supersede + Promotion
    # ------------------------------------------------------------------
    def memory_add(
        self,
        *,
        namespace: MemoryNamespace,
        key: str,
        content: str,
        agent_id: str,
        source_evidence: str,
        confidence: float = 0.9,
        authority: int = 1,
        conversation_id: str | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        supersedes_id: str | None = None,
        record_id: str | None = None,
    ) -> MemoryRecord:
        if namespace not in VALID_NAMESPACES:
            raise ValueError(f"Invalid namespace {namespace!r}; expected one of {VALID_NAMESPACES}")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError(f"Confidence must be in [0, 1], got {confidence}")
        mid = record_id or self._next_id(namespace[:3])
        now = self._clock_fn()
        tags_list = list(tags or [])
        meta = dict(metadata or {})
        chash = _sha256_text(f"{namespace}|{key}|{content}")
        toks = count_tokens(content)

        # If superseding an existing record, link both directions.
        if supersedes_id:
            existing = self._conn.execute(
                "SELECT id FROM memories WHERE datapack_id = ? AND id = ?",
                (self.datapack_id, supersedes_id),
            ).fetchone()
            if existing is None:
                raise KeyError(f"supersedes_id {supersedes_id!r} not found")
            self._conn.execute(
                "UPDATE memories SET superseded_by = ? WHERE datapack_id = ? AND id = ?",
                (mid, self.datapack_id, supersedes_id),
            )

        self._conn.execute(
            """
            INSERT INTO memories (
                id, datapack_id, namespace, key, content, agent_id, conversation_id,
                source_evidence, confidence, authority, tags_json, metadata_json,
                supersedes_id, superseded_by, promoted_to_kb, access_count,
                content_hash, token_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, 0, ?, ?, ?)
            """,
            (
                mid,
                self.datapack_id,
                namespace,
                key,
                content,
                agent_id,
                conversation_id,
                source_evidence,
                float(confidence),
                int(authority),
                json.dumps(tags_list),
                json.dumps(meta, sort_keys=True),
                supersedes_id,
                chash,
                toks,
                now,
            ),
        )
        self._conn.commit()
        self._append_audit(
            agent_id=agent_id,
            action="memory_supersede" if supersedes_id else "memory_add",
            source_evidence=source_evidence,
            confidence=confidence,
            conversation_id=conversation_id,
            namespace=namespace,
            record_id=mid,
            supersedes_id=supersedes_id,
            access_count=0,
            tokens_input=toks,
            detail={"key": key, "authority": authority, "content_hash": chash[:16]},
        )
        return self.memory_get_by_id(mid, track_access=False)

    def memory_get_by_id(self, record_id: str, track_access: bool = True, agent_id: str | None = None) -> MemoryRecord:
        row = self._conn.execute(
            "SELECT * FROM memories WHERE datapack_id = ? AND id = ?",
            (self.datapack_id, record_id),
        ).fetchone()
        if row is None:
            raise KeyError(f"Memory {record_id!r} not found")
        if track_access:
            new_count = int(row["access_count"]) + 1
            self._conn.execute(
                "UPDATE memories SET access_count = ? WHERE datapack_id = ? AND id = ?",
                (new_count, self.datapack_id, record_id),
            )
            self._conn.commit()
            if agent_id:
                self._append_audit(
                    agent_id=agent_id,
                    action="memory_read",
                    source_evidence=str(row["source_evidence"]),
                    confidence=float(row["confidence"]),
                    namespace=str(row["namespace"]),
                    record_id=record_id,
                    supersedes_id=row["supersedes_id"],
                    access_count=new_count,
                    detail={"key": str(row["key"])},
                )
            row = self._conn.execute(
                "SELECT * FROM memories WHERE datapack_id = ? AND id = ?",
                (self.datapack_id, record_id),
            ).fetchone()
        return self._row_to_memory(row)

    def memory_list(
        self,
        namespace: MemoryNamespace | None = None,
        include_superseded: bool = False,
        key: str | None = None,
    ) -> list[MemoryRecord]:
        clauses = ["datapack_id = ?"]
        params: list[Any] = [self.datapack_id]
        if namespace:
            clauses.append("namespace = ?")
            params.append(namespace)
        if not include_superseded:
            clauses.append("superseded_by IS NULL")
        if key:
            clauses.append("key = ?")
            params.append(key)
        sql = f"SELECT * FROM memories WHERE {' AND '.join(clauses)} ORDER BY rowid ASC"
        rows = self._conn.execute(sql, params).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def memory_promote(self, memory_ids: Iterable[str], agent_id: str) -> dict[str, list[str]]:
        """Promote verified memories into the shared knowledge base."""
        inserted: list[str] = []
        not_found: list[str] = []
        for mid in memory_ids:
            row = self._conn.execute(
                "SELECT * FROM memories WHERE datapack_id = ? AND id = ?",
                (self.datapack_id, mid),
            ).fetchone()
            if row is None:
                not_found.append(mid)
                continue
            self._conn.execute(
                "UPDATE memories SET promoted_to_kb = 1 WHERE datapack_id = ? AND id = ?",
                (self.datapack_id, mid),
            )
            self.kb_add_document(
                title=f"Promoted {row['namespace']}: {row['key']}",
                content=str(row["content"]),
                tags=json.loads(row["tags_json"]) + ["promoted_memory"],
                metadata={
                    "source": "memory",
                    "memory_id": mid,
                    "agent_id": str(row["agent_id"]),
                    "source_evidence": str(row["source_evidence"]),
                },
                document_id=f"kbp_{mid}",
                audit_agent_id=agent_id,
            )
            self._append_audit(
                agent_id=agent_id,
                action="memory_promote",
                source_evidence=str(row["source_evidence"]),
                confidence=float(row["confidence"]),
                namespace=str(row["namespace"]),
                record_id=mid,
                detail={"key": str(row["key"]), "kb_document_id": f"kbp_{mid}"},
            )
            inserted.append(mid)
        self._conn.commit()
        return {"inserted_ids": inserted, "updated_ids": [], "not_found_ids": not_found}

    # ------------------------------------------------------------------
    # Knowledge Base & Content-Addressed Artifacts
    # ------------------------------------------------------------------
    def kb_add_document(
        self,
        *,
        title: str,
        content: str,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        document_id: str | None = None,
        audit_agent_id: str = "system_ingest",
    ) -> dict[str, Any]:
        doc_id = document_id or self._next_id("kb")
        chash = _sha256_text(f"{title}|{content}")
        toks = count_tokens(content)
        now = self._clock_fn()
        self._conn.execute(
            """
            INSERT OR REPLACE INTO kb_documents
                (document_id, datapack_id, title, content, content_hash, tags_json, metadata_json, token_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                doc_id,
                self.datapack_id,
                title,
                content,
                chash,
                json.dumps(list(tags or [])),
                json.dumps(metadata or {}, sort_keys=True),
                toks,
                now,
            ),
        )
        self._conn.commit()
        if not doc_id.startswith("kbp_"):
            self._append_audit(
                agent_id=audit_agent_id,
                action="kb_ingest",
                source_evidence=f"kb:{doc_id}",
                record_id=doc_id,
                tokens_input=toks,
                detail={"title": title, "content_hash": chash[:16]},
            )
        return {"document_id": doc_id, "title": title, "content_hash": chash, "token_count": toks}

    def artifact_put(
        self,
        *,
        filename: str,
        content_bytes: bytes,
        content_type: str = "application/json",
        agent_id: str = "resolver_agent",
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        chash = hashlib.sha256(content_bytes).hexdigest()
        existing = self._conn.execute(
            "SELECT * FROM artifacts WHERE datapack_id = ? AND content_hash = ?",
            (self.datapack_id, chash),
        ).fetchone()
        if existing:
            return {
                "artifact_id": str(existing["artifact_id"]),
                "content_hash": chash,
                "filename": str(existing["filename"]),
                "content_type": str(existing["content_type"]),
                "size_bytes": int(existing["size_bytes"]),
                "stored_in": "sqlite",
                "deduplicated": True,
                "created_at": str(existing["created_at"]),
            }
        aid = self._next_id("art")
        now = self._clock_fn()
        b64 = base64.b64encode(content_bytes).decode("ascii")
        self._conn.execute(
            """
            INSERT INTO artifacts
                (artifact_id, datapack_id, content_hash, filename, content_type, size_bytes, content_base64, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (aid, self.datapack_id, chash, filename, content_type, len(content_bytes), b64, now),
        )
        self._conn.commit()
        self._append_audit(
            agent_id=agent_id,
            action="artifact_put",
            source_evidence=f"artifact:{chash[:16]}",
            conversation_id=conversation_id,
            record_id=aid,
            detail={"filename": filename, "size_bytes": len(content_bytes), "content_hash": chash[:16]},
        )
        return {
            "artifact_id": aid,
            "content_hash": chash,
            "filename": filename,
            "content_type": content_type,
            "size_bytes": len(content_bytes),
            "stored_in": "sqlite",
            "deduplicated": False,
            "created_at": now,
        }

    def artifact_get(self, content_hash: str) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT * FROM artifacts WHERE datapack_id = ? AND content_hash = ?",
            (self.datapack_id, content_hash),
        ).fetchone()
        if row is None:
            raise KeyError(f"Artifact {content_hash!r} not found")
        return {
            "artifact_id": str(row["artifact_id"]),
            "content_hash": str(row["content_hash"]),
            "filename": str(row["filename"]),
            "content_type": str(row["content_type"]),
            "size_bytes": int(row["size_bytes"]),
            "content_base64": str(row["content_base64"]),
            "created_at": str(row["created_at"]),
        }

    # ------------------------------------------------------------------
    # Token usage accounting (matches Meko MCP track_token_usage)
    # ------------------------------------------------------------------
    def track_token_usage(
        self,
        *,
        conversation_id: str,
        name: str,
        agent_id: str,
        input_tokens: int,
        output_tokens: int,
        model: str = "deterministic-pipeline-v1",
        message_id: str | None = None,
    ) -> dict[str, Any]:
        uid = self._next_id("tok")
        total = int(input_tokens) + int(output_tokens)
        now = self._clock_fn()
        self._conn.execute(
            """
            INSERT INTO token_usage
                (usage_id, datapack_id, conversation_id, message_id, agent_id, name, model, input_tokens, output_tokens, total_tokens, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, self.datapack_id, conversation_id, message_id, agent_id, name, model, int(input_tokens), int(output_tokens), total, now),
        )
        self._conn.commit()
        return {
            "usage_id": uid,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
            "name": name,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "total_tokens": total,
            "model": model,
        }

    # ------------------------------------------------------------------
    # Selective BM25 + Authority Retrieval with strict token budget cap
    # ------------------------------------------------------------------
    def memory_search(
        self,
        query: str,
        *,
        agent_id: str,
        conversation_id: str | None = None,
        namespaces: Sequence[MemoryNamespace] | None = None,
        include_superseded: bool = False,
        include_kb: bool = False,
        token_budget: int = 500,
        top_k: int = 8,
        min_score: float = 0.05,
        pinned_namespaces: Sequence[MemoryNamespace] = (),
        record_audit: bool = True,
    ) -> tuple[list[SearchHit], int, list[str]]:
        """Retrieve only relevant memory & KB slices capped at ``token_budget``.

        Returns ``(hits, tokens_used, rejected_summaries)``.
        """
        q_tokens = _tokenize_search(query)
        target_ns = list(namespaces) if namespaces else list(VALID_NAMESPACES)

        placeholders = ",".join("?" for _ in target_ns)
        sup_clause = "" if include_superseded else "AND superseded_by IS NULL"
        mem_rows = self._conn.execute(
            f"""
            SELECT * FROM memories
            WHERE datapack_id = ? AND namespace IN ({placeholders}) {sup_clause}
            ORDER BY rowid ASC
            """,
            [self.datapack_id, *target_ns],
        ).fetchall()

        kb_rows: list[sqlite3.Row] = []
        if include_kb:
            kb_rows = self._conn.execute(
                "SELECT * FROM kb_documents WHERE datapack_id = ? ORDER BY rowid ASC",
                (self.datapack_id,),
            ).fetchall()

        docs: list[list[str]] = []
        entries: list[tuple[str, sqlite3.Row]] = []
        for row in mem_rows:
            if row["id"] and row["metadata_json"] and json.loads(row["metadata_json"]).get("is_noise"):
                # Noise stays out of curated retrieval unless no other records exist.
                pass
            tags = " ".join(json.loads(row["tags_json"]))
            docs.append(_tokenize_search(f"{row['namespace']} {row['key']} {row['content']} {tags}"))
            entries.append(("memory", row))
        for row in kb_rows:
            tags = " ".join(json.loads(row["tags_json"]))
            docs.append(_tokenize_search(f"{row['title']} {row['content']} {tags}"))
            entries.append(("knowledge_base", row))

        bm25 = _bm25_scores(q_tokens, docs)
        max_bm25 = max(bm25) if bm25 else 0.0
        candidates: list[SearchHit] = []
        rejected_summaries: list[str] = []

        for (source, row), raw_s in zip(entries, bm25):
            norm_bm25 = (raw_s / max_bm25) if max_bm25 > 0 else 0.0
            if source == "memory":
                meta = json.loads(row["metadata_json"])
                is_noise = bool(meta.get("is_noise", False))
                ns = str(row["namespace"])
                is_pinned = ns in pinned_namespaces and not is_noise
                authority = int(row["authority"])
                confidence = float(row["confidence"])
                # Weight BM25, authority, confidence, and typed namespace priority.
                ns_boost = 0.28 if ns == "policies" else (0.16 if ns in ("facts", "decisions") else 0.04)
                auth_boost = min(0.20, authority * 0.04)
                noise_penalty = 0.55 if is_noise else 0.0
                score = min(1.0, max(0.0, norm_bm25 * 0.58 + confidence * 0.14 + auth_boost + ns_boost - noise_penalty))
                if is_pinned:
                    score = max(score, 0.82 if ns == "policies" else 0.65)
                if score < min_score or (is_noise and norm_bm25 < 0.7):
                    rejected_summaries.append(f"{ns}:{row['key']} ({score:.2f})")
                    continue
                candidates.append(
                    SearchHit(
                        record_id=str(row["id"]),
                        source="memory",
                        namespace=ns,
                        key=str(row["key"]),
                        content=str(row["content"]),
                        score=round(score, 4),
                        raw_bm25_score=round(raw_s, 4),
                        confidence=confidence,
                        authority=authority,
                        agent_id=str(row["agent_id"]),
                        source_evidence=str(row["source_evidence"]),
                        token_count=int(row["token_count"]),
                        supersedes_id=row["supersedes_id"],
                        superseded_by=row["superseded_by"],
                        content_hash=str(row["content_hash"]),
                        metadata=meta,
                    )
                )
            else:
                meta = json.loads(row["metadata_json"])
                score = min(1.0, max(0.0, norm_bm25 * 0.85 + 0.08))
                if score < max(min_score, 0.18):
                    rejected_summaries.append(f"kb:{row['title']} ({score:.2f})")
                    continue
                candidates.append(
                    SearchHit(
                        record_id=str(row["document_id"]),
                        source="knowledge_base",
                        namespace="knowledge_base",
                        key=str(row["title"]),
                        content=str(row["content"]),
                        score=round(score, 4),
                        raw_bm25_score=round(raw_s, 4),
                        confidence=0.95,
                        authority=2,
                        agent_id="knowledge_base",
                        source_evidence=f"kb:{row['document_id']}",
                        token_count=int(row["token_count"]),
                        content_hash=str(row["content_hash"]),
                        metadata=meta,
                    )
                )

        # Deterministic tie-breaking: higher score, higher authority, shorter/newer key.
        candidates.sort(key=lambda h: (-h.score, -h.authority, h.key, h.record_id))
        top_candidates = candidates[:top_k]
        for overflow in candidates[top_k:]:
            rejected_summaries.append(f"{overflow.namespace}:{overflow.key} (rank_cap)")

        packed, tokens_used, _ = pack_items_under_budget(
            top_candidates,
            lambda h: f"[{h.namespace}:{h.key}|auth={h.authority}|conf={h.confidence:.2f}] {h.content}",
            max_tokens=token_budget,
            per_item_overhead=3,
        )
        packed_ids = {h.record_id for h in packed}
        for dropped in top_candidates:
            if dropped.record_id not in packed_ids:
                rejected_summaries.append(f"{dropped.namespace}:{dropped.key} (budget_cap)")

        # Increment access_count on retrieved memories.
        for hit in packed:
            if hit.source == "memory":
                self._conn.execute(
                    "UPDATE memories SET access_count = access_count + 1 WHERE datapack_id = ? AND id = ?",
                    (self.datapack_id, hit.record_id),
                )
        self._conn.commit()

        if record_audit:
            self._append_audit(
                agent_id=agent_id,
                action="context_search",
                source_evidence=f"query:{_sha256_text(query)[:12]}",
                conversation_id=conversation_id,
                tokens_input=tokens_used,
                access_count=len(packed),
                detail={
                    "query": query[:140],
                    "namespaces": target_ns,
                    "retrieved_ids": [h.record_id for h in packed],
                    "rejected_count": len(rejected_summaries),
                    "token_budget": token_budget,
                    "tokens_used": tokens_used,
                },
            )
        return packed, tokens_used, rejected_summaries

    def context_search(
        self,
        query: str,
        *,
        agent_id: str,
        conversation_id: str | None = None,
        token_budget: int = 550,
        pinned_namespaces: Sequence[MemoryNamespace] = ("policies",),
        top_k: int = 10,
    ) -> dict[str, Any]:
        """Meko-compatible ``context_search`` response shape."""
        hits, tokens_used, rejected = self.memory_search(
            query,
            agent_id=agent_id,
            conversation_id=conversation_id,
            include_kb=True,
            token_budget=token_budget,
            top_k=top_k,
            pinned_namespaces=pinned_namespaces,
        )
        total_available = self.total_corpus_tokens()
        return {
            "results": {
                "memory": [h.to_dict() for h in hits if h.source == "memory"],
                "knowledge_base": [h.to_dict() for h in hits if h.source == "knowledge_base"],
                "conversation": {"hits": [], "thread": []},
            },
            "token_savings": {
                "tokens_sent": tokens_used,
                "tokens_available": total_available,
                "tokens_saved": max(0, total_available - tokens_used),
                "saved_pct": round(100.0 * max(0, total_available - tokens_used) / max(1, total_available), 2),
            },
            "rejected_count": len(rejected),
            "rejected_sample": rejected[:6],
        }

    def total_corpus_tokens(self) -> int:
        mem_toks = self._conn.execute(
            "SELECT COALESCE(SUM(token_count), 0) FROM memories WHERE datapack_id = ?",
            (self.datapack_id,),
        ).fetchone()[0]
        kb_toks = self._conn.execute(
            "SELECT COALESCE(SUM(token_count), 0) FROM kb_documents WHERE datapack_id = ?",
            (self.datapack_id,),
        ).fetchone()[0]
        return int(mem_toks) + int(kb_toks)

    # ------------------------------------------------------------------
    # Contradiction & Policy-Conflict Detection
    # ------------------------------------------------------------------
    def detect_conflicts(
        self,
        *,
        detected_by: str,
        conversation_id: str | None = None,
        record_audit: bool = True,
    ) -> list[PolicyConflict]:
        """Detect active same-key contradictions and superseded policy overrides."""
        rows = self._conn.execute(
            """
            SELECT * FROM memories
            WHERE datapack_id = ?
            ORDER BY rowid ASC
            """,
            (self.datapack_id,),
        ).fetchall()
        records = [self._row_to_memory(r) for r in rows if not json.loads(r["metadata_json"]).get("is_noise")]
        by_key: dict[str, list[MemoryRecord]] = {}
        for rec in records:
            by_key.setdefault(rec.key, []).append(rec)

        conflicts: list[PolicyConflict] = []
        idx = 1
        for key, group in sorted(by_key.items()):
            if len(group) < 2:
                continue
            # Check explicit active conflicts or superseded chains.
            contents = {r.content.strip().lower() for r in group}
            if len(contents) < 2:
                continue
            # Rank winner: non-superseded first, then higher authority, higher confidence, newer.
            order_map = {r.id: pos for pos, r in enumerate(group)}
            ranked = sorted(
                group,
                key=lambda r: (
                    0 if r.superseded_by is None else 1,
                    -r.authority,
                    -r.confidence,
                    -order_map[r.id],
                ),
            )
            winner = ranked[0]
            for loser in ranked[1:]:
                if loser.content.strip().lower() == winner.content.strip().lower():
                    continue
                if loser.superseded_by == winner.id:
                    reason = "superseded_record"
                    resolution = (
                        f"Enforced newer authoritative record {winner.id} (auth={winner.authority}); "
                        f"quarantined superseded {loser.id}."
                    )
                elif winner.authority > loser.authority:
                    reason = "authority_override_conflict"
                    resolution = (
                        f"Blocked lower-authority conflicting claim {loser.id} (auth={loser.authority}); "
                        f"kept {winner.id} (auth={winner.authority})."
                    )
                else:
                    reason = "concurrent_contradiction"
                    resolution = (
                        f"Resolved concurrent contradiction on key '{key}' toward {winner.id} "
                        f"(conf={winner.confidence:.2f}, latest verified); flagged {loser.id} for review."
                    )
                conflict = PolicyConflict(
                    conflict_id=f"cnf_{idx:03d}_{_sha256_text(winner.id + loser.id)[:6]}",
                    key=key,
                    winning_record_id=winner.id,
                    winning_content=winner.content,
                    winning_authority=winner.authority,
                    conflicting_record_id=loser.id,
                    conflicting_content=loser.content,
                    conflicting_authority=loser.authority,
                    reason=reason,
                    detected_by=detected_by,
                    resolution=resolution,
                )
                conflicts.append(conflict)
                idx += 1
                if record_audit:
                    self._append_audit(
                        agent_id=detected_by,
                        action="conflict_detected",
                        source_evidence=f"conflict:{winner.id}<>{loser.id}",
                        confidence=winner.confidence,
                        conversation_id=conversation_id,
                        namespace=winner.namespace,
                        record_id=winner.id,
                        supersedes_id=loser.id,
                        detail={
                            "conflict_id": conflict.conflict_id,
                            "key": key,
                            "reason": reason,
                            "winning_authority": winner.authority,
                            "conflicting_authority": loser.authority,
                            "resolution": resolution,
                        },
                    )
        return conflicts

    # ------------------------------------------------------------------
    # Immutable SHA-256 Audit Ledger Verification & Export
    # ------------------------------------------------------------------
    def get_audit_ledger(self) -> list[AuditEntry]:
        rows = self._conn.execute(
            """
            SELECT * FROM audit_ledger
            WHERE datapack_id = ?
            ORDER BY seq ASC
            """,
            (self.datapack_id,),
        ).fetchall()
        return [
            AuditEntry(
                seq=int(r["seq"]),
                datapack_id=str(r["datapack_id"]),
                entry_id=str(r["entry_id"]),
                conversation_id=r["conversation_id"],
                agent_id=str(r["agent_id"]),
                action=str(r["action"]),
                namespace=r["namespace"],
                record_id=r["record_id"],
                supersedes_id=r["supersedes_id"],
                source_evidence=str(r["source_evidence"]),
                confidence=float(r["confidence"]),
                access_count=int(r["access_count"]),
                tokens_input=int(r["tokens_input"]),
                tokens_output=int(r["tokens_output"]),
                detail=json.loads(r["detail_json"]),
                timestamp=str(r["timestamp"]),
                prev_hash=str(r["prev_hash"]),
                entry_hash=str(r["entry_hash"]),
            )
            for r in rows
        ]

    def verify_audit_chain(self) -> tuple[bool, list[str]]:
        """Verify every SHA-256 link in the append-only audit ledger."""
        entries = self.get_audit_ledger()
        errors: list[str] = []
        expected_prev = GENESIS_HASH
        for expected_seq, entry in enumerate(entries, start=1):
            if entry.seq != expected_seq:
                errors.append(f"Sequence gap at entry {entry.entry_id}: expected seq={expected_seq}, got {entry.seq}")
            if entry.prev_hash != expected_prev:
                errors.append(
                    f"Broken chain link at seq={entry.seq} ({entry.entry_id}): "
                    f"expected prev_hash={expected_prev[:12]}, got {entry.prev_hash[:12]}"
                )
            recomputed = compute_entry_hash(
                _audit_hash_payload(
                    seq=entry.seq,
                    datapack_id=entry.datapack_id,
                    entry_id=entry.entry_id,
                    conversation_id=entry.conversation_id,
                    agent_id=entry.agent_id,
                    action=entry.action,
                    namespace=entry.namespace,
                    record_id=entry.record_id,
                    supersedes_id=entry.supersedes_id,
                    source_evidence=entry.source_evidence,
                    confidence=entry.confidence,
                    access_count=entry.access_count,
                    tokens_input=entry.tokens_input,
                    tokens_output=entry.tokens_output,
                    detail=entry.detail,
                    timestamp=entry.timestamp,
                    prev_hash=entry.prev_hash,
                )
            )
            if entry.entry_hash != recomputed:
                errors.append(
                    f"Hash mismatch at seq={entry.seq} ({entry.entry_id}): "
                    f"stored={entry.entry_hash[:12]}, recomputed={recomputed[:12]}"
                )
            expected_prev = entry.entry_hash
        return (len(errors) == 0, errors)

    def head_hash(self) -> str:
        row = self._conn.execute(
            "SELECT entry_hash FROM audit_ledger WHERE datapack_id = ? ORDER BY seq DESC LIMIT 1",
            (self.datapack_id,),
        ).fetchone()
        return str(row["entry_hash"]) if row else GENESIS_HASH

    def _tamper_entry_for_test(self, seq: int, **updates: Any) -> None:
        """Mutate a ledger row directly in SQLite strictly to test tamper detection."""
        allowed = {"source_evidence", "confidence", "action", "agent_id", "detail_json", "tokens_input"}
        bad = set(updates) - allowed
        if bad:
            raise ValueError(f"Unsupported tamper columns: {bad}")
        assignments = ", ".join(f"{col} = ?" for col in updates)
        values = list(updates.values()) + [self.datapack_id, seq]
        self._conn.execute(
            f"UPDATE audit_ledger SET {assignments} WHERE datapack_id = ? AND seq = ?",
            values,
        )
        self._conn.commit()

    def export_json(self, output_path: str | Path) -> dict[str, Any]:
        """Export full datapack state (memories, KB, ledger, chain status) as JSON."""
        valid, errors = self.verify_audit_chain()
        payload = {
            "datapack_id": self.datapack_id,
            "audit_chain_valid": valid,
            "audit_chain_errors": errors,
            "head_hash": self.head_hash(),
            "memories": [m.to_dict() for m in self.memory_list(include_superseded=True)],
            "audit_ledger": [e.to_dict() for e in self.get_audit_ledger()],
        }
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload
