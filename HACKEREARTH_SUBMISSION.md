# ContextCon: Remember Everything Submission Draft

Deadline: 2027-01-17 11:59 PM PT (2027-01-18 07:59 UTC).
Primary tracks: Challenge 08 (Token Efficiency) and Challenge 07 (Best Auditability).
Also applicable to Best Use of Shared Memory ($1,000) and Grand Prize ($4,000).

## Submission fields

Project name:
MekoTrace: Shared-Memory IncidentOps with Verifiable Decision Traces

Repository URL:
https://github.com/baijl9924/contextcon-meko-memory

Live interactive demo URL:
https://baijl9924.github.io/contextcon-meko-memory/

Demo video:
Upload local file `demo.mp4` (1280x720 H.264, under 2 minutes, gitignored from repo) to YouTube (unlisted or public) or Loom, and paste the link into the HackerEarth submission form.

## Short summary (paste into HackerEarth description)

MekoTrace is a 3-agent enterprise incident resolution pipeline (`TriageAgent`, `InvestigatorAgent`, `ResolverAgent`) built around Meko's datapack model, MCP/REST endpoints, and YugabyteDB-compatible schema.

Across 20 realistic multi-turn incident scenarios (payments, YugabyteDB hot shards, OAuth token replay, GDPR erasure, billing double-charges, DNS failover, canary rollback, SAML rotation, vector index skew, and more), MekoTrace compares Baseline A (full transcript replay), Baseline B (5-turn sliding window capped at 950 tokens), and Meko Shared Memory (typed namespaces `episodes`, `facts`, `decisions`, `policies`, budgeted Okapi BM25 retrieval, compact handoff cards, and contradiction checks).

Measured results (60 total runs, deterministic tokenizer `cl100k_approx_v1`):
- Meko Shared Memory cut input tokens from 185,187 to 17,632 (90.48% saved, 10.50x reduction) and total tokens from 188,963 to 21,010 (88.88% saved).
- Sliding Window dropped early SLA/compliance rules (0.0% policy recall, 55.0% fact recall, 16.8% composite quality). Meko Shared Memory kept 100.0% policy recall, 100.0% fact recall, 100.0% contradiction recall, and 100.0% composite quality.
- Full Replay missed superseded policy chains without a typed ledger (52.5% contradiction recall) and produced zero agent trace events.
- Scaling across 3, 5, and 8 agent hops held steady at 90.3% to 90.7% input token savings (10.35x to 10.76x reduction).
- Every agent read, write, conflict detection, memory promotion, and SHA-256 content-addressed artifact is recorded in an append-only SHA-256 hash-chained audit ledger. All 20/20 chains are independently re-verified in the browser on the live GitHub Pages app.

Judges can explore all 20 scenarios side by side, read a 2-minute plain-English explanation of each decision, trigger a simulated ledger tamper to watch SHA-256 verification fail immediately, and inject conflicting policies in the live Conflict Sandbox.

## How Meko is used

- Datapacks: isolated workspace state per incident context with typed namespaces (`episodes`, `facts`, `decisions`, `policies`), conversations, knowledge-base runbooks, and SHA-256 content-addressed artifacts.
- MCP and REST adapter: `src/meko_context/meko_client.py` implements Streamable HTTP JSON-RPC 2.0 calls to `https://mcp.mekodata.ai/mcp` (`context_search`, `memory_add`, `memory_search`, `memory_promote`, `knowledgebase_search`, `conversation_create`, `conversation_add_message`, `artifact_put`, `track_token_usage`) and REST calls to `https://api.mekodata.ai/api/v1` (`/datapacks`, `/token-savings`, `/decision-trace`, `/promote-memories`), with `LocalMekoStore` (SQLite) for deterministic zero-config CI and offline benchmarking.
- YugabyteDB readiness: `sql/yugabytedb_schema.sql` provides PostgreSQL/YugabyteDB DDL mirroring the local store for AMP Postgres deployment inside a Meko datapack.
- Token accounting and observability: every turn records input/output tokens (`track_token_usage`) and writes structured trace records into the hash-chained audit ledger.

## Manual submission steps (before 2027-01-18 07:59 UTC)

1. Sign up or log in on https://www.hackerearth.com/challenges/hackathon/contextcon-remember-everything/ (requires name, email, company, LinkedIn profile, and GitHub profile).
2. Optional live cloud demo: create a free account at https://cloud.mekodata.ai/signup, generate an API key under Settings > API Keys, create a datapack, and set `MEKO_BACKEND=mcp`, `MEKO_API_KEY`, and `MEKO_DATAPACK_ID` locally to verify against live Meko Cloud.
3. Upload `demo.mp4` from the project root to YouTube (unlisted or public) or Loom.
4. Submit the repo URL (`https://github.com/baijl9924/contextcon-meko-memory`), live demo URL (`https://baijl9924.github.io/contextcon-meko-memory/`), video link, and the short summary above on HackerEarth.
5. Join https://mekodata.ai/discord/ if you need additional Meko Cloud credits or updates on Final Demo Day.
