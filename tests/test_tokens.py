"""Tests for deterministic token counting and budget-capping guarantees."""

from __future__ import annotations

from meko_context.store import LocalMekoStore
from meko_context.tokens import (
    count_tokens,
    estimate_cost_usd,
    pack_items_under_budget,
    tokenizer_name,
    truncate_to_token_budget,
)


def test_count_tokens_deterministic_and_empty():
    assert count_tokens("") == 0
    assert count_tokens("hello world") > 0
    sample = "EU card checkout 504 timeouts jumped to 18.4% after issuer gateway patch v2.14.1."
    assert count_tokens(sample) == count_tokens(sample)
    assert tokenizer_name() in ("cl100k_base", "cl100k_approx_v1")


def test_truncate_strictly_respects_token_budget():
    long_text = " ".join(f"log_entry_{i}=GET_/healthz_200_OK_latency_12ms" for i in range(120))
    for cap in (20, 50, 120):
        truncated = truncate_to_token_budget(long_text, cap)
        assert count_tokens(truncated) <= cap
        assert len(truncated) > 0
    assert truncate_to_token_budget(long_text, 0) == ""


def test_pack_items_under_budget_drops_overflow():
    items = [f"item_{i}: " + ("policy constraint " * 12) for i in range(10)]
    selected, used, dropped = pack_items_under_budget(items, lambda x: x, max_tokens=120, per_item_overhead=2)
    assert len(selected) >= 1
    assert dropped >= 1
    assert used <= 120


def test_memory_search_enforces_token_budget_cap():
    with LocalMekoStore() as store:
        for i in range(20):
            store.memory_add(
                namespace="episodes",
                key=f"ep_{i}",
                content=f"Incident episode {i}: checkout 3DS timeout metrics " + ("verbose trace detail " * 30),
                agent_id="bot",
                source_evidence=f"log:{i}",
                confidence=0.8,
            )
        hits, used, rejected = store.memory_search(
            "checkout 3DS timeout",
            agent_id="triage_agent",
            token_budget=250,
            top_k=20,
        )
        assert used <= 250
        assert len(rejected) > 0
        assert len(hits) < 20


def test_estimate_cost_usd_exact():
    cost = estimate_cost_usd(1_000_000, 100_000, input_rate_per_m=3.0, output_rate_per_m=15.0)
    assert abs(cost - 4.5) < 1e-9
