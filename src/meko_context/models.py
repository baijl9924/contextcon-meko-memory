"""Core domain models for Meko-compatible shared memory and audit traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

MemoryNamespace = Literal["episodes", "facts", "decisions", "policies"]
PipelineMode = Literal["full_replay", "sliding_window", "meko"]

VALID_NAMESPACES: tuple[MemoryNamespace, ...] = (
    "episodes",
    "facts",
    "decisions",
    "policies",
)

# Illustrative pricing used in ContextCon playground ($3 / 1M input tokens).
DEFAULT_INPUT_PRICE_PER_M = 3.0
DEFAULT_OUTPUT_PRICE_PER_M = 15.0


@dataclass(frozen=True)
class MemoryRecord:
    """A single typed memory entry stored inside a Meko-compatible datapack."""

    id: str
    datapack_id: str
    namespace: MemoryNamespace
    key: str
    content: str
    agent_id: str
    conversation_id: str | None
    source_evidence: str
    confidence: float
    authority: int
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    supersedes_id: str | None = None
    superseded_by: str | None = None
    promoted_to_kb: bool = False
    access_count: int = 0
    content_hash: str = ""
    token_count: int = 0
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SearchHit:
    """Ranked memory or knowledge-base hit returned from selective retrieval."""

    record_id: str
    source: Literal["memory", "knowledge_base", "conversation"]
    namespace: str
    key: str
    content: str
    score: float
    raw_bm25_score: float
    confidence: float
    authority: int
    agent_id: str
    source_evidence: str
    token_count: int
    supersedes_id: str | None = None
    superseded_by: str | None = None
    content_hash: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AuditEntry:
    """Immutable SHA-256 hash-chained provenance record."""

    seq: int
    datapack_id: str
    entry_id: str
    conversation_id: str | None
    agent_id: str
    action: str
    namespace: str | None
    record_id: str | None
    supersedes_id: str | None
    source_evidence: str
    confidence: float
    access_count: int
    tokens_input: int
    tokens_output: int
    detail: dict[str, Any]
    timestamp: str
    prev_hash: str
    entry_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PolicyConflict:
    """A contradiction or stale override detected during retrieval or resolution."""

    conflict_id: str
    key: str
    winning_record_id: str
    winning_content: str
    winning_authority: int
    conflicting_record_id: str
    conflicting_content: str
    conflicting_authority: int
    reason: str
    detected_by: str
    resolution: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AgentStepTrace:
    """One agent turn's complete observable execution and token accounting."""

    step_index: int
    agent_id: str
    role: str
    query: str
    retrieved_ids: list[str]
    rejected_count: int
    rejected_sample: list[str]
    written_ids: list[str]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    context_tokens_available: int
    latency_ms: float
    summary: str
    handoff_payload: dict[str, Any]
    conflicts_detected: list[PolicyConflict] = field(default_factory=list)
    memory_hits: list[SearchHit] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["conflicts_detected"] = [c.to_dict() for c in self.conflicts_detected]
        data["memory_hits"] = [h.to_dict() for h in self.memory_hits]
        return data


@dataclass(frozen=True)
class DecisionTrace:
    """End-to-end multi-agent decision trace explainable in under 2 minutes."""

    trace_id: str
    scenario_id: str
    datapack_id: str
    conversation_id: str
    mode: PipelineMode
    decision: str
    severity: str
    action_code: str
    rationale: str
    plain_english_explanation: str
    required_policies_checked: list[str]
    policies_recalled: list[str]
    facts_recalled: list[str]
    expected_conflicts: int
    detected_conflicts: int
    conflicts: list[PolicyConflict]
    steps: list[AgentStepTrace]
    audit_chain_valid: bool
    audit_entry_count: int
    head_hash: str
    artifact_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "scenario_id": self.scenario_id,
            "datapack_id": self.datapack_id,
            "conversation_id": self.conversation_id,
            "mode": self.mode,
            "decision": self.decision,
            "severity": self.severity,
            "action_code": self.action_code,
            "rationale": self.rationale,
            "plain_english_explanation": self.plain_english_explanation,
            "required_policies_checked": self.required_policies_checked,
            "policies_recalled": self.policies_recalled,
            "facts_recalled": self.facts_recalled,
            "expected_conflicts": self.expected_conflicts,
            "detected_conflicts": self.detected_conflicts,
            "conflicts": [c.to_dict() for c in self.conflicts],
            "steps": [s.to_dict() for s in self.steps],
            "audit_chain_valid": self.audit_chain_valid,
            "audit_entry_count": self.audit_entry_count,
            "head_hash": self.head_hash,
            "artifact_hash": self.artifact_hash,
        }


@dataclass(frozen=True)
class PipelineRunResult:
    """Measured outcome of running one scenario under one context strategy."""

    scenario_id: str
    title: str
    mode: PipelineMode
    input_tokens: int
    output_tokens: int
    total_tokens: int
    raw_corpus_tokens: int
    latency_ms: float
    estimated_cost_usd: float
    policy_recall: float
    fact_recall: float
    contradiction_recall: float
    action_match: bool
    quality_score: float
    audit_chain_valid: bool
    audit_entries_count: int
    trace: DecisionTrace
    audit_ledger: list[AuditEntry]

    def to_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "mode": self.mode,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "raw_corpus_tokens": self.raw_corpus_tokens,
            "latency_ms": round(self.latency_ms, 3),
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            "policy_recall": round(self.policy_recall, 4),
            "fact_recall": round(self.fact_recall, 4),
            "contradiction_recall": round(self.contradiction_recall, 4),
            "action_match": self.action_match,
            "quality_score": round(self.quality_score, 4),
            "audit_chain_valid": self.audit_chain_valid,
            "audit_entries_count": self.audit_entries_count,
            "trace": self.trace.to_dict(),
            "audit_ledger": [e.to_dict() for e in self.audit_ledger],
        }


@dataclass(frozen=True)
class TranscriptTurn:
    """One raw turn in an enterprise incident workspace history."""

    turn: int
    speaker: str
    channel: str
    text: str
    is_noise: bool = False
    fact_key: str | None = None
    policy_key: str | None = None
    namespace: MemoryNamespace = "episodes"
    authority: int = 1
    confidence: float = 0.85
    supersedes_key: str | None = None
    conflict_note: str | None = None
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class KBRunbook:
    """Reference document indexed once inside the datapack knowledge base."""

    doc_id: str
    title: str
    content: str
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Scenario:
    """A realistic multi-turn enterprise engineering/support incident scenario."""

    scenario_id: str
    title: str
    category: str
    customer_tier: str
    severity: str
    incident_prompt: str
    symptoms: list[str]
    turns: list[TranscriptTurn]
    runbooks: list[KBRunbook]
    required_policies: list[str]
    required_facts: list[str]
    expected_conflicts: int
    expected_action: str
    expected_decision_summary: str
    injected_conflict_default: dict[str, Any] = field(default_factory=dict)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "category": self.category,
            "customer_tier": self.customer_tier,
            "severity": self.severity,
            "incident_prompt": self.incident_prompt,
            "symptoms": self.symptoms,
            "required_policies": self.required_policies,
            "required_facts": self.required_facts,
            "expected_conflicts": self.expected_conflicts,
            "expected_action": self.expected_action,
            "expected_decision_summary": self.expected_decision_summary,
            "turn_count": len(self.turns),
            "runbook_count": len(self.runbooks),
            "injected_conflict_default": self.injected_conflict_default,
        }
