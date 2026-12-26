"""Benchmark invariant tests ensuring committed metrics stay reproducible and truthful."""

from __future__ import annotations

import json
from pathlib import Path

from meko_context.scenarios import build_scenarios

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_twenty_unique_scenarios_loaded():
    scenarios = build_scenarios()
    assert len(scenarios) == 20
    ids = [s.scenario_id for s in scenarios]
    assert len(set(ids)) == 20
    for sc in scenarios:
        assert len(sc.required_policies) >= 2
        assert len(sc.required_facts) >= 2
        assert len(sc.turns) >= 20
        assert sc.expected_action


def test_committed_benchmark_results_invariants():
    path = REPO_ROOT / "benchmarks" / "benchmark_results.json"
    assert path.exists(), "Run benchmarks/run_benchmark.py first"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["scenario_count"] == 20
    assert data["headline"]["input_token_reduction_pct"] >= 80.0
    assert data["headline"]["input_reduction_factor"] >= 5.0
    assert data["headline"]["audit_chain_integrity_pct"] == 100.0
    assert data["headline"]["contradiction_recall_pct"] == 100.0

    full_s = data["summaries"]["full_replay"]
    sw_s = data["summaries"]["sliding_window"]
    meko_s = data["summaries"]["meko"]
    assert meko_s["total_input_tokens"] < full_s["total_input_tokens"]
    assert meko_s["policy_recall_pct"] > sw_s["policy_recall_pct"]
    assert meko_s["contradiction_recall_pct"] > full_s["contradiction_recall_pct"]
    assert meko_s["avg_quality_score_pct"] >= full_s["avg_quality_score_pct"]
    assert len(data["scaling"]) == 3


def test_docs_data_js_exists_and_matches_benchmark():
    data_js = REPO_ROOT / "docs" / "data.js"
    assert data_js.exists()
    raw = data_js.read_text(encoding="utf-8")
    prefix = "window.CONTEXTCON_BENCHMARK = "
    idx = raw.index(prefix)
    parsed = json.loads(raw[idx + len(prefix):].rstrip().rstrip(";"))
    assert parsed["scenario_count"] == 20
    assert len(parsed["scenarios"]) == 20
    assert len(parsed["scenarios"][0]["runs"]["meko"]["audit_ledger"]) >= 10
