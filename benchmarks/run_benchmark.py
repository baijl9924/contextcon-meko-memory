#!/usr/bin/env python3
"""Reproducible 20-scenario benchmark comparing:
  - Baseline A: Full Transcript Replay
  - Baseline B: Naive Sliding Window
  - Meko Shared-Memory Datapack (selective retrieval + provenance audit chain)

Also evaluates multi-agent scaling at 3, 5, and 8 agent hops and exports
``benchmarks/benchmark_results.json``, ``benchmarks/benchmark_summary.md``,
and ``docs/data.js`` for the interactive zero-CDN GitHub Pages UI.
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from meko_context.agents import IncidentPipeline  # noqa: E402
from meko_context.models import PipelineMode, PipelineRunResult  # noqa: E402
from meko_context.scenarios import build_scenarios  # noqa: E402
from meko_context.tokens import tokenizer_name  # noqa: E402


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    frac = k - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def _summarize_mode(results: list[PipelineRunResult], mode: PipelineMode) -> dict[str, Any]:
    rows = [r for r in results if r.mode == mode]
    total_in = sum(r.input_tokens for r in rows)
    total_out = sum(r.output_tokens for r in rows)
    total_tok = sum(r.total_tokens for r in rows)
    total_cost = sum(r.estimated_cost_usd for r in rows)
    latencies = [r.latency_ms for r in rows]
    # Only count agent-emitted trace actions (baselines only have seed ingest records).
    agent_actions = {"context_search", "memory_add", "memory_read", "memory_supersede", "memory_promote", "conflict_detected", "artifact_put"}
    avg_agent_audit = round(
        statistics.mean(
            sum(1 for e in r.audit_ledger if e.action in agent_actions and e.agent_id in ("triage_agent", "investigator_agent", "resolver_agent"))
            for r in rows
        ),
        1,
    )
    return {
        "mode": mode,
        "runs": len(rows),
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "total_tokens": total_tok,
        "avg_tokens_per_task": round(total_tok / max(1, len(rows)), 1),
        "avg_input_tokens_per_task": round(total_in / max(1, len(rows)), 1),
        "p50_latency_ms": round(_percentile(latencies, 50), 3),
        "p95_latency_ms": round(_percentile(latencies, 95), 3),
        "total_cost_usd": round(total_cost, 5),
        "policy_recall_pct": round(100.0 * statistics.mean(r.policy_recall for r in rows), 2),
        "fact_recall_pct": round(100.0 * statistics.mean(r.fact_recall for r in rows), 2),
        "contradiction_recall_pct": round(100.0 * statistics.mean(r.contradiction_recall for r in rows), 2),
        "action_match_pct": round(100.0 * statistics.mean(1.0 if r.action_match else 0.0 for r in rows), 2),
        "avg_quality_score_pct": round(100.0 * statistics.mean(r.quality_score for r in rows), 2),
        "audit_chain_integrity_pct": round(100.0 * statistics.mean(1.0 if r.audit_chain_valid else 0.0 for r in rows), 2),
        "avg_audit_entries": round(statistics.mean(r.audit_entries_count for r in rows), 1),
        "avg_agent_audit_events": avg_agent_audit,
    }


def _compact_run_for_ui(r: PipelineRunResult) -> dict[str, Any]:
    """Export full observable trace + ledger for the zero-CDN replay UI."""
    return {
        "scenario_id": r.scenario_id,
        "title": r.title,
        "mode": r.mode,
        "input_tokens": r.input_tokens,
        "output_tokens": r.output_tokens,
        "total_tokens": r.total_tokens,
        "raw_corpus_tokens": r.raw_corpus_tokens,
        "latency_ms": round(r.latency_ms, 3),
        "estimated_cost_usd": round(r.estimated_cost_usd, 6),
        "policy_recall": round(r.policy_recall, 4),
        "fact_recall": round(r.fact_recall, 4),
        "contradiction_recall": round(r.contradiction_recall, 4),
        "action_match": r.action_match,
        "quality_score": round(r.quality_score, 4),
        "audit_chain_valid": r.audit_chain_valid,
        "audit_entries_count": r.audit_entries_count,
        "trace": r.trace.to_dict(),
        "audit_ledger": [e.to_dict() for e in r.audit_ledger] if r.mode == "meko" else [],
    }


def run_full_benchmark(
    out_dir: Path | None = None,
    docs_data_path: Path | None = None,
) -> dict[str, Any]:
    out_path = out_dir or (REPO_ROOT / "benchmarks")
    docs_path = docs_data_path or (REPO_ROOT / "docs" / "data.js")
    out_path.mkdir(parents=True, exist_ok=True)
    docs_path.parent.mkdir(parents=True, exist_ok=True)

    scenarios = build_scenarios()
    pipeline = IncidentPipeline()
    modes: tuple[PipelineMode, ...] = ("full_replay", "sliding_window", "meko")

    all_results: list[PipelineRunResult] = []
    scenario_table: list[dict[str, Any]] = []
    for sc in scenarios:
        per_mode: dict[str, PipelineRunResult] = {}
        for mode in modes:
            res = pipeline.run(sc, mode=mode)
            all_results.append(res)
            per_mode[mode] = res
        full_in = per_mode["full_replay"].input_tokens
        meko_in = per_mode["meko"].input_tokens
        scenario_table.append(
            {
                **sc.to_metadata(),
                "full_replay_input_tokens": full_in,
                "full_replay_total_tokens": per_mode["full_replay"].total_tokens,
                "full_replay_quality_pct": round(100.0 * per_mode["full_replay"].quality_score, 1),
                "sliding_window_input_tokens": per_mode["sliding_window"].input_tokens,
                "sliding_window_total_tokens": per_mode["sliding_window"].total_tokens,
                "sliding_window_quality_pct": round(100.0 * per_mode["sliding_window"].quality_score, 1),
                "sliding_window_policy_recall_pct": round(100.0 * per_mode["sliding_window"].policy_recall, 1),
                "meko_input_tokens": meko_in,
                "meko_total_tokens": per_mode["meko"].total_tokens,
                "meko_quality_pct": round(100.0 * per_mode["meko"].quality_score, 1),
                "meko_policy_recall_pct": round(100.0 * per_mode["meko"].policy_recall, 1),
                "meko_contradiction_recall_pct": round(100.0 * per_mode["meko"].contradiction_recall, 1),
                "token_reduction_pct": round(100.0 * (full_in - meko_in) / max(1, full_in), 2),
                "reduction_factor": round(full_in / max(1, meko_in), 2),
                "meko_latency_ms": round(per_mode["meko"].latency_ms, 3),
                "audit_chain_valid": per_mode["meko"].audit_chain_valid,
                "audit_entries": per_mode["meko"].audit_entries_count,
                "runs": {m: _compact_run_for_ui(per_mode[m]) for m in modes},
            }
        )

    summaries = {m: _summarize_mode(all_results, m) for m in modes}
    full_s = summaries["full_replay"]
    meko_s = summaries["meko"]
    sw_s = summaries["sliding_window"]

    input_saved_pct = round(
        100.0 * (full_s["total_input_tokens"] - meko_s["total_input_tokens"]) / max(1, full_s["total_input_tokens"]),
        2,
    )
    total_saved_pct = round(
        100.0 * (full_s["total_tokens"] - meko_s["total_tokens"]) / max(1, full_s["total_tokens"]),
        2,
    )
    reduction_factor = round(full_s["total_input_tokens"] / max(1, meko_s["total_input_tokens"]), 2)

    # Multi-agent scaling curve averaged across 5 representative scenarios.
    scaling_acc: dict[int, list[dict[str, Any]]] = {3: [], 5: [], 8: []}
    for sc in scenarios[:5]:
        for row in pipeline.measure_scaling(sc, agent_counts=(3, 5, 8)):
            scaling_acc[row["agents"]].append(row)
    scaling_summary = []
    for n in (3, 5, 8):
        rows = scaling_acc[n]
        avg_full = round(statistics.mean(r["full_replay_input_tokens"] for r in rows))
        avg_sw = round(statistics.mean(r["sliding_window_input_tokens"] for r in rows))
        avg_meko = round(statistics.mean(r["meko_input_tokens"] for r in rows))
        scaling_summary.append(
            {
                "agents": n,
                "full_replay_input_tokens": avg_full,
                "sliding_window_input_tokens": avg_sw,
                "meko_input_tokens": avg_meko,
                "reduction_pct_vs_full": round(100.0 * (avg_full - avg_meko) / max(1, avg_full), 2),
                "reduction_factor_vs_full": round(avg_full / max(1, avg_meko), 2),
            }
        )

    payload = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "tokenizer": tokenizer_name(),
        "pricing_assumption": {
            "input_usd_per_1m_tokens": 3.0,
            "output_usd_per_1m_tokens": 15.0,
            "note": "Illustrative API rate matching ContextCon playground ($3/M input).",
        },
        "scenario_count": len(scenarios),
        "headline": {
            "input_token_reduction_pct": input_saved_pct,
            "total_token_reduction_pct": total_saved_pct,
            "input_reduction_factor": reduction_factor,
            "policy_recall_delta_vs_sliding_pct": round(meko_s["policy_recall_pct"] - sw_s["policy_recall_pct"], 2),
            "contradiction_recall_pct": meko_s["contradiction_recall_pct"],
            "audit_chain_integrity_pct": meko_s["audit_chain_integrity_pct"],
            "cost_savings_pct": round(100.0 * (full_s["total_cost_usd"] - meko_s["total_cost_usd"]) / max(1e-9, full_s["total_cost_usd"]), 2),
        },
        "summaries": summaries,
        "scaling": scaling_summary,
        "scenarios": [
            {k: v for k, v in row.items() if k != "runs"}
            for row in scenario_table
        ],
    }

    (out_path / "benchmark_results.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # Summary markdown (clean outbound style).
    md_lines = [
        "# 20-Scenario Benchmark Summary",
        "",
        f"Generated: `{payload['generated_at']}` | Tokenizer: `{payload['tokenizer']}` | Scenarios: `{len(scenarios)}`",
        "",
        "## Aggregate Comparison",
        "",
        "| Strategy | Total Input Tokens | Total Tokens | Avg Tokens / Task | p50 / p95 Latency (ms) | Est. Cost (USD) | Policy Recall | Fact Recall | Contradiction Recall | Quality Score | Agent Audit Events |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    labels = {
        "full_replay": "Baseline A (Full Replay)",
        "sliding_window": "Baseline B (Sliding Window)",
        "meko": "Meko Shared Memory",
    }
    for m in modes:
        s = summaries[m]
        audit_col = (
            f"{s['avg_agent_audit_events']:.1f} ({s['audit_chain_integrity_pct']:.0f}% verified)"
            if m == "meko"
            else "0.0 (no agent trace)"
        )
        md_lines.append(
            f"| {labels[m]} | {s['total_input_tokens']:,} | {s['total_tokens']:,} | "
            f"{s['avg_tokens_per_task']:,.1f} | {s['p50_latency_ms']:.2f} / {s['p95_latency_ms']:.2f} | "
            f"${s['total_cost_usd']:.4f} | {s['policy_recall_pct']:.1f}% | {s['fact_recall_pct']:.1f}% | "
            f"{s['contradiction_recall_pct']:.1f}% | {s['avg_quality_score_pct']:.1f}% | "
            f"{audit_col} |"
        )
    md_lines.extend(
        [
            "",
            f"Input token reduction vs Full Replay: **{input_saved_pct:.2f}%** (**{reduction_factor:.2f}x** fewer input tokens).",
            f"Total token reduction (input + output): **{total_saved_pct:.2f}%**.",
            "",
            "## Multi-Agent Scaling Factor",
            "",
            "| Agents | Full Replay Input Tokens | Sliding Window Input Tokens | Meko Input Tokens | Reduction vs Full | Multiplier |",
            "| ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for r in scaling_summary:
        md_lines.append(
            f"| {r['agents']} | {r['full_replay_input_tokens']:,} | {r['sliding_window_input_tokens']:,} | "
            f"{r['meko_input_tokens']:,} | {r['reduction_pct_vs_full']:.2f}% | {r['reduction_factor_vs_full']:.2f}x |"
        )
    md_lines.extend(
        [
            "",
            "## Methodology Note",
            "",
            "All 3 strategies execute the exact same 20 enterprise incident scenarios (TriageAgent, InvestigatorAgent, ResolverAgent) "
            "with deterministic token counting (`tiktoken` `cl100k_base` when installed, otherwise `cl100k_approx_v1`). "
            "Baseline A replays the complete raw transcript and runbooks on every agent turn. "
            "Baseline B keeps the last 5 turns capped at 950 tokens. "
            "Meko Shared Memory queries typed namespaces (`policies`, `facts`, `decisions`, `episodes`) and KB runbooks via Okapi BM25, "
            "authority weighting, and strict per-agent token budgets (420/480/420 tokens), passing compact structured handoff cards between agents "
            "and appending every action to a SHA-256 hash-chained audit ledger. "
            "Quality score weights policy recall (40%), root-cause fact recall (25%), contradiction detection (20%), and action match (15%). "
            "Latency reflects local Python/SQLite pipeline execution and retrieval overhead (not remote LLM API inference time; "
            "with remote LLMs, cutting input tokens by ~10.5x reduces TTFT and token billing proportionally). Cost uses an illustrative "
            "$3/M input and $15/M output rate matching the ContextCon playground.",
            "",
        ]
    )
    (out_path / "benchmark_summary.md").write_text("\n".join(md_lines), encoding="utf-8")

    # Export full interactive dataset to docs/data.js (works on both HTTPS Pages & file://).
    ui_payload = {
        **{k: v for k, v in payload.items() if k != "scenarios"},
        "scenarios": scenario_table,
    }
    docs_path.write_text(
        "// Auto-generated by benchmarks/run_benchmark.py. Do not edit by hand.\n"
        f"window.CONTEXTCON_BENCHMARK = {json.dumps(ui_payload, separators=(',', ':'))};\n",
        encoding="utf-8",
    )

    print(f"Benchmark complete ({len(scenarios)} scenarios x 3 modes, tokenizer={payload['tokenizer']}).")
    print(f"  Full Replay input tokens : {full_s['total_input_tokens']:,}")
    print(f"  Sliding Window input tok : {sw_s['total_input_tokens']:,} (policy recall {sw_s['policy_recall_pct']}%)")
    print(f"  Meko Shared Memory input : {meko_s['total_input_tokens']:,} (saved {input_saved_pct}%, {reduction_factor}x)")
    print(f"  Meko Policy / Fact / Conflict recall: {meko_s['policy_recall_pct']}% / {meko_s['fact_recall_pct']}% / {meko_s['contradiction_recall_pct']}%")
    print(f"  Audit chain integrity    : {meko_s['audit_chain_integrity_pct']}%")
    print(f"  Wrote {out_path / 'benchmark_results.json'}")
    print(f"  Wrote {out_path / 'benchmark_summary.md'}")
    print(f"  Wrote {docs_path}")
    return ui_payload


if __name__ == "__main__":
    run_full_benchmark()
