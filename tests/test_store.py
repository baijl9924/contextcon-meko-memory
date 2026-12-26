"""Tests for LocalMekoStore provenance, namespaces, artifacts, and hash-chain integrity."""

from __future__ import annotations

import hashlib
import json

import pytest

from meko_context.store import GENESIS_HASH, LocalMekoStore


def test_memory_namespaces_and_access_count():
    with LocalMekoStore(datapack_id="dp_test_ns") as store:
        pol = store.memory_add(
            namespace="policies",
            key="policy_eu",
            content="EU tenant data must stay in eu-central-1.",
            agent_id="gov_agent",
            source_evidence="doc:eu-residency-v3",
            confidence=0.99,
            authority=5,
        )
        assert pol.namespace == "policies"
        assert pol.access_count == 0
        assert len(pol.content_hash) == 64

        fetched_1 = store.memory_get_by_id(pol.id, track_access=True, agent_id="triage_agent")
        fetched_2 = store.memory_get_by_id(pol.id, track_access=True, agent_id="resolver_agent")
        assert fetched_1.access_count == 1
        assert fetched_2.access_count == 2
        assert store.verify_audit_chain() == (True, [])


def test_invalid_namespace_and_confidence_rejected():
    with LocalMekoStore() as store:
        with pytest.raises(ValueError):
            store.memory_add(
                namespace="invalid_ns",  # type: ignore[arg-type]
                key="k",
                content="x",
                agent_id="a",
                source_evidence="e",
            )
        with pytest.raises(ValueError):
            store.memory_add(
                namespace="facts",
                key="k",
                content="x",
                agent_id="a",
                source_evidence="e",
                confidence=1.4,
            )


def test_supersede_links_and_conflict_detection():
    with LocalMekoStore() as store:
        old = store.memory_add(
            namespace="policies",
            key="cfg_ttl",
            content="Old TTL is 3600 seconds.",
            agent_id="legacy",
            source_evidence="wiki:v1",
            authority=2,
            confidence=0.70,
        )
        new = store.memory_add(
            namespace="policies",
            key="cfg_ttl",
            content="New TTL is 30 seconds.",
            agent_id="principal_sre",
            source_evidence="chg:v2",
            authority=4,
            confidence=0.98,
            supersedes_id=old.id,
        )
        assert new.supersedes_id == old.id
        reloaded_old = store.memory_get_by_id(old.id, track_access=False)
        assert reloaded_old.superseded_by == new.id

        # Active list excludes superseded record.
        active = store.memory_list(namespace="policies", include_superseded=False)
        assert [m.id for m in active] == [new.id]

        conflicts = store.detect_conflicts(detected_by="resolver_agent")
        assert len(conflicts) == 1
        assert conflicts[0].reason == "superseded_record"
        assert conflicts[0].winning_record_id == new.id
        assert conflicts[0].conflicting_record_id == old.id


def test_memory_promote_adds_to_kb_and_audits():
    with LocalMekoStore() as store:
        rec = store.memory_add(
            namespace="decisions",
            key="dec_01",
            content="Always cap 3DS retries at 2 with jitter.",
            agent_id="resolver_agent",
            source_evidence="inc:001",
            authority=4,
        )
        res = store.memory_promote([rec.id, "nonexistent_id"], agent_id="resolver_agent")
        assert res["inserted_ids"] == [rec.id]
        assert res["not_found_ids"] == ["nonexistent_id"]
        assert store.memory_get_by_id(rec.id, track_access=False).promoted_to_kb is True
        hits, _, _ = store.memory_search("3DS retries jitter", agent_id="triage_agent", include_kb=True, token_budget=400)
        assert any(h.source == "knowledge_base" and "3DS" in h.content for h in hits)


def test_artifact_put_deduplicates_by_sha256():
    with LocalMekoStore() as store:
        payload = json.dumps({"decision": "ok"}).encode("utf-8")
        expected_hash = hashlib.sha256(payload).hexdigest()
        first = store.artifact_put(filename="trace.json", content_bytes=payload)
        second = store.artifact_put(filename="trace_copy.json", content_bytes=payload)
        assert first["content_hash"] == expected_hash
        assert first["deduplicated"] is False
        assert second["deduplicated"] is True
        fetched = store.artifact_get(expected_hash)
        assert fetched["artifact_id"] == first["artifact_id"]


def test_audit_chain_tamper_detection_catches_mutation():
    with LocalMekoStore() as store:
        store.memory_add(
            namespace="policies",
            key="sla",
            content="P1 response in 15 minutes.",
            agent_id="gov",
            source_evidence="contract:v1",
            authority=5,
        )
        store.memory_add(
            namespace="facts",
            key="symptom",
            content="HTTP 504 on EU issuer pool.",
            agent_id="triage_agent",
            source_evidence="alert:4471",
            authority=3,
        )
        valid, errors = store.verify_audit_chain()
        assert valid is True
        assert errors == []

        ledger = store.get_audit_ledger()
        assert ledger[0].prev_hash == GENESIS_HASH
        assert ledger[1].prev_hash == ledger[0].entry_hash

        # Mutate entry 1 silently in SQLite and verify chain breaks.
        store._tamper_entry_for_test(1, source_evidence="forged:evidence")
        valid_after, errors_after = store.verify_audit_chain()
        assert valid_after is False
        assert any("Hash mismatch at seq=1" in e for e in errors_after)


def test_export_json_includes_verified_chain(tmp_path):
    with LocalMekoStore(datapack_id="dp_export") as store:
        store.memory_add(
            namespace="facts",
            key="f1",
            content="Pool exhausted.",
            agent_id="inv",
            source_evidence="log:1",
        )
        out = tmp_path / "export.json"
        data = store.export_json(out)
        assert out.exists()
        assert data["audit_chain_valid"] is True
        assert len(data["audit_ledger"]) == 1
        assert json.loads(out.read_text(encoding="utf-8"))["datapack_id"] == "dp_export"
