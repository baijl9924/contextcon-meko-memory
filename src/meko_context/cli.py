"""Command-line entry point for MekoTrace (ContextCon shared-memory pipeline)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agents import IncidentPipeline
from .meko_client import MekoConfig
from .scenarios import build_scenarios
from .tokens import tokenizer_name


def _find_scenario(scenario_id: str):
    for sc in build_scenarios():
        if sc.scenario_id.lower() == scenario_id.lower():
            return sc
    raise SystemExit(f"Unknown scenario_id: {scenario_id!r}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MekoTrace shared-memory multi-agent CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run one incident scenario")
    run_p.add_argument("--scenario", default="INC-001")
    run_p.add_argument("--mode", choices=["meko", "full_replay", "sliding_window"], default="meko")
    run_p.add_argument("--inject-default-conflict", action="store_true")
    run_p.add_argument("--json", action="store_true")

    cfg_p = sub.add_parser("config", help="Display redacted Meko configuration")
    cfg_p.add_argument("--json", action="store_true")

    list_p = sub.add_parser("list", help="List all 20 benchmark scenarios")
    list_p.add_argument("--json", action="store_true")

    bench_p = sub.add_parser("benchmark", help="Run the 20-scenario benchmark script")
    bench_p.add_argument("--out-dir", default="benchmarks")
    bench_p.add_argument("--docs-data", default="docs/data.js")

    args = parser.parse_args(argv)

    if args.command == "config":
        cfg = MekoConfig.from_env().redact()
        cfg["tokenizer"] = tokenizer_name()
        print(json.dumps(cfg, indent=2))
        return 0

    if args.command == "list":
        rows = [s.to_metadata() for s in build_scenarios()]
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            for r in rows:
                print(f"{r['scenario_id']}  {r['severity']:4s}  {r['category']:14s}  {r['title']}")
        return 0

    if args.command == "run":
        sc = _find_scenario(args.scenario)
        pipe = IncidentPipeline()
        conflict = sc.injected_conflict_default if args.inject_default_conflict else None
        res = pipe.run(sc, mode=args.mode, injected_conflict=conflict)
        if args.json:
            print(json.dumps(res.to_dict(), indent=2))
        else:
            print(f"[{res.scenario_id}] mode={res.mode} action={res.trace.action_code}")
            print(f"Tokens: {res.total_tokens} (input={res.input_tokens}, output={res.output_tokens}, corpus={res.raw_corpus_tokens})")
            print(f"Recall: policy={res.policy_recall*100:.0f}% fact={res.fact_recall*100:.0f}% conflict={res.contradiction_recall*100:.0f}% quality={res.quality_score*100:.1f}%")
            print(f"Audit chain valid: {res.audit_chain_valid} ({res.audit_entries_count} entries, head={res.trace.head_hash[:16]}...)")
            print()
            print(res.trace.plain_english_explanation)
        return 0

    if args.command == "benchmark":
        repo_root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(repo_root))
        from benchmarks.run_benchmark import run_full_benchmark

        run_full_benchmark(out_dir=Path(args.out_dir), docs_data_path=Path(args.docs_data))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
