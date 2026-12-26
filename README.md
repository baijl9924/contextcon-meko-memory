# MekoTrace: Shared-Memory IncidentOps with Verifiable Decision Traces

Built for **ContextCon: Remember Everything** (Meko by YugabyteDB x HackerEarth), targeting Challenge 07 (Best Auditability) and Challenge 08 (Token Efficiency).

Live interactive replay, SHA-256 ledger tamper lab, and conflict injection sandbox:
https://baijl9924.github.io/contextcon-meko-memory/

## Why this exists

Multi-agent engineering and support pipelines break in two predictable ways:

1. Passing the entire raw transcript to every agent burns tokens fast and buries active policies under noisy health checks and stale Slack notes.
2. Naive sliding-window truncation drops early SLA/compliance rules and breaks the audit trail across handoffs.

MekoTrace runs three cooperating agents (`TriageAgent`, `InvestigatorAgent`, `ResolverAgent`) over a shared Meko-compatible datapack store. Agents read only targeted typed memory slices under strict token budgets, pass compact handoff cards, quarantine conflicting or superseded claims, and record every read, write, conflict, promotion, and artifact into an append-only SHA-256 hash-chained ledger.

## 20-Scenario Benchmark Results

Measured with `python3 benchmarks/run_benchmark.py` across 20 enterprise incident scenarios (3 agents per run, 60 total executions, tokenizer `cl100k_approx_v1`):

| Strategy | Total Input Tokens | Total Tokens | Avg Tokens / Task | p50 / p95 Latency (ms) | Est. Cost (USD) | Policy Recall | Fact Recall | Contradiction Recall | Quality Score | Agent Audit Events |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline A (Full Replay) | 185,187 | 188,963 | 9,448.1 | 8.59 / 13.00 | $0.6122 | 100.0% | 100.0% | 52.5% | 90.5% | 0.0 (no agent trace) |
| Baseline B (Sliding Window) | 32,289 | 35,353 | 1,767.7 | 1.57 / 2.33 | $0.1428 | 0.0% | 55.0% | 15.0% | 16.8% | 0.0 (no agent trace) |
| Meko Shared Memory | 17,632 | 21,010 | 1,050.5 | 12.36 / 14.43 | $0.1036 | 100.0% | 100.0% | 100.0% | 100.0% | 8.9 (100% verified) |

Input token reduction vs Full Replay: 90.48% (10.50x fewer input tokens). Total token reduction (input + output): 88.88%.

Multi-agent scaling factor across 3, 5, and 8 agent hops (averaged across 5 representative scenarios):

| Agents | Full Replay Input Tokens | Sliding Window Input Tokens | Meko Input Tokens | Reduction vs Full | Multiplier |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 9,840 | 1,594 | 951 | 90.34% | 10.35x |
| 5 | 17,200 | 2,836 | 1,664 | 90.33% | 10.34x |
| 8 | 29,440 | 4,700 | 2,735 | 90.71% | 10.76x |

Latency reflects local Python/SQLite retrieval overhead, not remote LLM inference time. With remote LLMs, sending ~10.5x fewer input tokens lowers time-to-first-token and token billing proportionally. Cost uses an illustrative $3/M input and $15/M output rate matching the ContextCon playground. See [benchmarks/benchmark_summary.md](benchmarks/benchmark_summary.md) for the full methodology note.

## Architecture

```text
Incident Alert + Workspace History
  -> Meko Datapack (typed namespaces: episodes, facts, decisions, policies + KB + artifacts)
       1. TriageAgent       queries policies + episodes (420 tok budget), emits compact triage card
       2. InvestigatorAgent queries facts + KB runbooks (480 tok budget), writes verified finding
       3. ResolverAgent     checks policies + conflict gate (420 tok budget), promotes decision + JSON artifact
  -> Append-only SHA-256 hash-chained audit ledger (verified in Python and browser JS)
```

Key files:

- `src/meko_context/store.py`: zero-dependency SQLite Meko-compatible datapack store (`episodes`, `facts`, `decisions`, `policies`, KB documents, SHA-256 content-addressed artifacts, `memory_promote`, Okapi BM25 + authority retrieval, conflict detection, and `verify_audit_chain()`).
- `src/meko_context/meko_client.py`: pluggable Streamable HTTP client for Meko's real `/mcp` endpoint (`context_search`, `memory_add`, `memory_search`, `memory_promote`, `knowledgebase_search`, `conversation_create`, `conversation_add_message`, `artifact_put`, `track_token_usage`) and `/api/v1` REST API.
- `src/meko_context/agents.py`: `TriageAgent`, `InvestigatorAgent`, `ResolverAgent`, and `IncidentPipeline` supporting `full_replay`, `sliding_window`, `meko`, conflict injection, and scaling measurements.
- `src/meko_context/scenarios.py`: 20 enterprise incident scenarios spanning payments, YugabyteDB hot shards, OAuth replay, GDPR erasure, billing double-charges, DNS failover, canary rollbacks, Redis rate limiting, SAML rotation, webhook replay, vector index skew, and multi-agent token spikes.
- `src/meko_context/tokens.py`: uses `tiktoken` `cl100k_base` when installed, or falls back cleanly to deterministic `cl100k_approx_v1`.
- `sql/yugabytedb_schema.sql`: YugabyteDB / PostgreSQL DDL mirroring the local store for deploying audit-ledger state inside an AMP Postgres cluster.
- `docs/`: zero-CDN interactive replay UI with 20-scenario explorer, pure-JS SHA-256 chain verifier, tamper simulation, live conflict sandbox, and sortable benchmark table.

## Quickstart (local zero-config)

Requires Python 3.10+. Runtime dependencies: none (standard library only).

```bash
git clone https://github.com/baijl9924/contextcon-meko-memory.git
cd contextcon-meko-memory
python3 -m pip install -e ".[dev]"

# Run the 24-test suite
python3 -m pytest -v

# Reproduce the 20-scenario benchmark and regenerate docs/data.js
python3 benchmarks/run_benchmark.py

# Run one scenario from the CLI (with optional conflict injection)
python3 -m meko_context.cli run --scenario INC-002 --mode meko --inject-default-conflict
```

Optional exact `tiktoken` counting:

```bash
python3 -m pip install -e ".[tiktoken]"
```

## Connecting to Meko Cloud or local Meko binary

Copy `.env.example` and configure your Meko Cloud API key from `cloud.mekodata.ai` (Settings > API Keys):

```bash
export MEKO_BACKEND=mcp
export MEKO_MCP_URL=https://mcp.mekodata.ai/mcp
export MEKO_API_URL=https://api.mekodata.ai/api/v1
export MEKO_API_KEY="your_meko_api_key"
export MEKO_DATAPACK_ID="your_datapack_id"
python3 -m meko_context.cli config
```

To target the open-source local Meko binary instead, set `MEKO_MCP_URL=http://127.0.0.1:7777/mcp` and `MEKO_API_URL=http://127.0.0.1:7777/api/v1`.

## License

MIT. See [LICENSE](LICENSE).
