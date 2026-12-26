# 20-Scenario Benchmark Summary

Generated: `2026-12-26T14:22:04Z` | Tokenizer: `cl100k_approx_v1` | Scenarios: `20`

## Aggregate Comparison

| Strategy | Total Input Tokens | Total Tokens | Avg Tokens / Task | p50 / p95 Latency (ms) | Est. Cost (USD) | Policy Recall | Fact Recall | Contradiction Recall | Quality Score | Agent Audit Events |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline A (Full Replay) | 185,187 | 188,963 | 9,448.1 | 11.48 / 13.79 | $0.6122 | 100.0% | 100.0% | 52.5% | 90.5% | 0.0 (no agent trace) |
| Baseline B (Sliding Window) | 32,289 | 35,353 | 1,767.7 | 2.15 / 2.96 | $0.1428 | 0.0% | 55.0% | 15.0% | 16.8% | 0.0 (no agent trace) |
| Meko Shared Memory | 17,632 | 20,999 | 1,050.0 | 14.64 / 21.52 | $0.1034 | 100.0% | 100.0% | 100.0% | 100.0% | 8.9 (100% verified) |

Input token reduction vs Full Replay: **90.48%** (**10.50x** fewer input tokens).
Total token reduction (input + output): **88.89%**.

## Multi-Agent Scaling Factor

| Agents | Full Replay Input Tokens | Sliding Window Input Tokens | Meko Input Tokens | Reduction vs Full | Multiplier |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 9,840 | 1,594 | 950 | 90.35% | 10.36x |
| 5 | 17,200 | 2,836 | 1,664 | 90.33% | 10.34x |
| 8 | 29,440 | 4,700 | 2,734 | 90.71% | 10.77x |

## Methodology Note

All 3 strategies execute the exact same 20 enterprise incident scenarios (TriageAgent, InvestigatorAgent, ResolverAgent) with deterministic token counting (`tiktoken` `cl100k_base` when installed, otherwise `cl100k_approx_v1`). Baseline A replays the complete raw transcript and runbooks on every agent turn. Baseline B keeps the last 5 turns capped at 950 tokens. Meko Shared Memory queries typed namespaces (`policies`, `facts`, `decisions`, `episodes`) and KB runbooks via Okapi BM25, authority weighting, and strict per-agent token budgets (420/480/420 tokens), passing compact structured handoff cards between agents and appending every action to a SHA-256 hash-chained audit ledger. Quality score weights policy recall (40%), root-cause fact recall (25%), contradiction detection (20%), and action match (15%). Latency reflects local Python/SQLite pipeline execution and retrieval overhead (not remote LLM API inference time; with remote LLMs, cutting input tokens by ~10.5x reduces TTFT and token billing proportionally). Cost uses an illustrative $3/M input and $15/M output rate matching the ContextCon playground.
