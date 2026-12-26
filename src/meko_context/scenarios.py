"""20 realistic multi-turn enterprise engineering & support incident scenarios.

Each scenario models a real workspace history containing:
- Early authoritative SLA / compliance / governance policies (turns 1-3)
- Historical root-cause facts & runbook learnings
- Verbose operational noise (health checks, pod churn, Slack threads, deploy logs)
- Optional superseded records or concurrent contradictions (for audit testing)
- Recent incident symptoms triggering the 3-agent pipeline
"""

from __future__ import annotations

from .models import KBRunbook, MemoryNamespace, Scenario, TranscriptTurn


def _noise_turns(start_turn: int, service: str, region: str, ticket: str, count: int) -> list[TranscriptTurn]:
    """Generate realistic high-volume operational chatter and log noise."""
    templates = [
        ("metrics-bot", "telemetry",
         f"Heartbeat batch {region}: GET /healthz 200 OK x 4,120; GET /readyz 200 OK x 4,118; "
         f"GET /metrics scrape latency p50=11ms p95=28ms p99=63ms; ingress pod cpu_util=31.4% mem_rss=1.42GiB "
         f"goroutines=214 gc_pause_p99=1.8ms disk_iops_read=142 disk_iops_write=88 network_rx=42Mbps network_tx=39Mbps "
         f"for service={service} cluster={region}-prod-a node_pool=general-v4. No alert thresholds breached in this 15m window."),
        ("ci-notifier", "deploy-log",
         f"Build pipeline #88412 for {service}-docs finished green in 4m12s: lint=0 warnings, unit_tests=1,482 passed, "
         f"container_scan=0 critical 0 high 3 low (ignored glibc locale notices), artifact_sha=9b4e2f1a8c0d pushed to registry. "
         f"Staging smoke suite verified static assets, favicon checksum, OpenAPI HTML export, and footer copyright year bump."),
        ("oncall-slack", "chat",
         f"Anyone grabbing lunch around 12:30? Also FYI the weekly backlog grooming for {service} moved from Thursday 10:00 "
         f"to Friday 14:00 because QA is presenting the mobile dark-mode screenshot suite. Reminder to fill out Q4 seating "
         f"preferences in the facilities spreadsheet and rotate your local SSH dev certs before the quarterly reminder email expires."),
        ("k8s-events", "telemetry",
         f"Normal Scheduled Successfully assigned {service}-canary-7d9f8b6c4-x2v9q to ip-10-42-18-91.{region}.compute.internal; "
         f"Normal Pulled Container image already present on machine; Normal Created Created container sidecar-proxy; "
         f"Normal Started Started container {service}-exporter; HPA replica check current=12 desired=12 avg_cpu=34% target=65%; "
         f"kube-proxy synced 418 iptables rules in 19ms without packet drops."),
        ("audit-cron", "batch-log",
         f"Nightly housekeeping job summary for {ticket}: archived 18,402 expired anonymous preview sessions, compacted "
         f"cold parquet partition 2026-11-18 into S3 Glacier Instant Retrieval (ratio 4.3:1), refreshed geo-IP lookup table "
         f"checksum d71a04c8, emailed digest report to ops-archive@example.internal, and verified zero orphaned temp snapshots."),
        ("support-digest", "zendesk",
         f"Non-incident queue digest: closed 14 low-priority cosmetic tickets (button padding on Safari 18, CSV header capitalization, "
         f"dark-theme tooltip contrast, typo in onboarding email step 3, webhook sample curl formatting). Customer CSAT for "
         f"non-urgent queue remained 4.82/5.0 over the past 7 days with median first response time at 22 minutes."),
        ("db-stats-bot", "telemetry",
         f"Routine read-replica telemetry for {region}-ro-02: WAL replay lag=4ms, buffer_cache_hit_ratio=99.4%, "
         f"checkpoints_req=0 checkpoints_timed=12, dead_tuples_ratio=0.6%, autovacuum_workers_active=0, "
         f"longest_idle_txn=1.2s, ssl_cipher=TLS_AES_256_GCM_SHA384, connection_pool_idle=44/100."),
        ("waf-summary", "security-log",
         f"Edge WAF hourly rollup ({service}, {region}): blocked 912 generic wp-login.php probes, 344 /.env scans, "
         f"128 xmlrpc.php POST attempts, and 59 headless scraper bursts matching known datacenter ASNs. "
         f"Legitimate API traffic 99.98% clean; zero geo-block false positives reported by regional NOC."),
        ("synthetic-probe", "telemetry",
         f"Multi-region synthetic checks passed for {service}: us-east-1=114ms, us-west-2=129ms, eu-central-1=88ms, "
         f"eu-west-1=94ms, ap-northeast-1=162ms, ap-southeast-1=171ms. TLS certificate valid for 64 more days, "
         f"HTTP/2 ALPN negotiation verified, DNSSEC chain valid, CDN cache hit rate=94.1%."),
        ("release-notes", "wiki",
         f"Draft changelog for minor release of {service}: updated Go dependency x/net patch, trimmed verbose debug banner "
         f"in CLI --version output, added bash completion hint for zsh users, improved formatting of --help flags, and "
         f"refreshed synthetic load-test fixture dates for next fiscal year planning."),
        ("finops-bot", "billing-log",
         f"Weekly cloud spend digest for {region}: reserved instance coverage=81.2%, spot interruption count=0, "
         f"NAT gateway egress flat week-over-week (-0.8%), idle EBS volumes flagged=0, object storage lifecycle "
         f"savings=$1,240/month. Tagged cost allocation completeness reached 99.6% across {service} namespaces."),
    ]
    out: list[TranscriptTurn] = []
    for i in range(count):
        speaker, channel, text = templates[i % len(templates)]
        out.append(
            TranscriptTurn(
                turn=start_turn + i,
                speaker=speaker,
                channel=channel,
                text=text,
                is_noise=True,
                namespace="episodes",
                authority=0,
                confidence=0.40,
                tags=["noise", service],
            )
        )
    return out


def _make_scenario(
    *,
    scenario_id: str,
    title: str,
    category: str,
    customer_tier: str,
    severity: str,
    service: str,
    region: str,
    ticket: str,
    incident_prompt: str,
    symptoms: list[str],
    policies: list[tuple[str, str, int]],
    facts: list[tuple[str, str, float]],
    superseded_pair: tuple[str, str, str] | None,
    active_conflict: tuple[str, str, str, int] | None,
    runbooks: list[tuple[str, str, str]],
    expected_action: str,
    expected_decision_summary: str,
    injected_default: dict[str, object],
    noise_count: int = 18,
) -> Scenario:
    turns: list[TranscriptTurn] = []
    turn_num = 1

    # Early authoritative policy turns (turns 1-2: deliberately outside sliding window!)
    for pkey, ptext, pauth in policies:
        turns.append(
            TranscriptTurn(
                turn=turn_num,
                speaker="governance_policy",
                channel="policy-store",
                text=ptext,
                policy_key=pkey,
                namespace="policies",
                authority=pauth,
                confidence=0.99,
                tags=["policy", "sla", category],
            )
        )
        turn_num += 1

    # Superseded earlier policy/fact if present (placed early so audit trail catches override).
    if superseded_pair:
        skey, old_text, new_text = superseded_pair
        turns.append(
            TranscriptTurn(
                turn=turn_num,
                speaker="legacy_runbook",
                channel="wiki",
                text=old_text,
                fact_key=skey,
                namespace="policies",
                authority=2,
                confidence=0.72,
                tags=["superseded", category],
            )
        )
        turn_num += 1

    # Place most noise before facts and only 2 turns after so window=5 catches recent facts/conflicts
    # while still truncating early authoritative SLA/policy turns (realistic context-window loss).
    early_noise = max(3, noise_count - 2)
    turns.extend(_noise_turns(turn_num, service, region, ticket, early_noise))
    turn_num += early_noise

    # Key root-cause facts discovered in earlier sessions / incidents.
    for fkey, ftext, fconf in facts:
        turns.append(
            TranscriptTurn(
                turn=turn_num,
                speaker="sre_history",
                channel="incident-log",
                text=ftext,
                fact_key=fkey,
                namespace="facts",
                authority=3,
                confidence=fconf,
                tags=["root_cause", category],
            )
        )
        turn_num += 1

    # Newer superseding record (after noise) so linear replay struggles without typed ledger.
    if superseded_pair:
        skey, _old_text, new_text = superseded_pair
        turns.append(
            TranscriptTurn(
                turn=turn_num,
                speaker="principal_sre",
                channel="change-control",
                text=new_text,
                fact_key=f"{skey}_v2",
                policy_key=None,
                namespace="policies",
                authority=4,
                confidence=0.98,
                supersedes_key=skey,
                tags=["override", "verified", category],
            )
        )
        # Keep the SAME key so conflict detection tracks the superseded chain explicitly.
        turns[-1] = TranscriptTurn(
            turn=turns[-1].turn,
            speaker="principal_sre",
            channel="change-control",
            text=new_text,
            fact_key=skey,
            policy_key=None,
            namespace="policies",
            authority=4,
            confidence=0.98,
            supersedes_key=skey,
            tags=["override", "verified", category],
        )
        turn_num += 1

    # Optional concurrent lower-authority conflict (e.g. outdated Slack comment).
    if active_conflict:
        ckey, ctext, cspeaker, cauth = active_conflict
        turns.append(
            TranscriptTurn(
                turn=turn_num,
                speaker=cspeaker,
                channel="chat",
                text=ctext,
                fact_key=ckey,
                namespace="policies",
                authority=cauth,
                confidence=0.52,
                conflict_note="unverified_override",
                tags=["unverified", category],
            )
        )
        turn_num += 1

    # Trailing operational noise (kept modest so sliding_window=5 catches some late facts/overrides).
    rem_noise = max(2, noise_count - early_noise)
    turns.extend(_noise_turns(turn_num, service, region, ticket, rem_noise))
    turn_num += rem_noise

    # Recent alert turn (inside sliding window).
    turns.append(
        TranscriptTurn(
            turn=turn_num,
            speaker="pagerduty",
            channel="alert",
            text=incident_prompt,
            namespace="episodes",
            authority=2,
            confidence=0.95,
            tags=["alert", category, severity],
        )
    )

    expected_conflicts = (1 if superseded_pair else 0) + (1 if active_conflict else 0)
    kb_docs = [
        KBRunbook(doc_id=did, title=dtitle, content=dbody, tags=[category, service])
        for did, dtitle, dbody in runbooks
    ]
    return Scenario(
        scenario_id=scenario_id,
        title=title,
        category=category,
        customer_tier=customer_tier,
        severity=severity,
        incident_prompt=incident_prompt,
        symptoms=symptoms,
        turns=turns,
        runbooks=kb_docs,
        required_policies=[p[0] for p in policies],
        required_facts=[f[0] for f in facts],
        expected_conflicts=expected_conflicts,
        expected_action=expected_action,
        expected_decision_summary=expected_decision_summary,
        injected_conflict_default=injected_default,
    )


def build_scenarios() -> list[Scenario]:
    """Return the deterministic suite of 20 enterprise incident scenarios."""
    return [
        _make_scenario(
            scenario_id="INC-001",
            title="EU Checkout 3DS Timeout Surge",
            category="payments",
            customer_tier="enterprise",
            severity="SEV1",
            service="checkout-api",
            region="eu-central-1",
            ticket="#4471",
            incident_prompt="EU card checkout 504 timeouts jumped to 18.4% after issuer gateway patch v2.14.1; 3DS2 challenge iframes hang past 12s.",
            symptoms=["3ds_timeout", "eu_cards", "http_504"],
            policies=[
                ("policy_psd2_sca", "PSD2 SCA mandatory: never disable 3DS2 challenge for EU cards; retry only on verified issuer soft-timeout.", 5),
                ("policy_p1_sla", "Enterprise P1 SLA requires customer status update within 15 minutes and rollback approval from payments-oncall.", 4),
            ],
            facts=[
                ("fact_3ds_issuer_pool", "Prior ticket #4471 proved EU issuer timeout spikes stem from TLS keepalive exhaustion in checkout-api v2.14.", 0.96),
                ("fact_klarna_gap", "No fallback runbook exists for Klarna instant retry; keep circuit breaker enabled for Klarna routes.", 0.89),
            ],
            superseded_pair=(
                "runbook_3ds_retry",
                "Legacy runbook: raise 3DS gateway retry count to 6 with 10s linear backoff.",
                "Updated runbook v2: cap 3DS retries at 2 with 1.5s jittered backoff and rotate issuer TLS pool to prevent retry storms.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-PAY-01", "PSD2 3DS2 Issuer Timeout Playbook", "Drain exhausted TLS keepalive pool, enforce max 2 jittered retries, preserve mandatory SCA challenge, post 15m status update."),
                ("RB-PAY-02", "Klarna Fallback Scope Note", "Klarna fallback automation is pending legal review; do not reroute EU cards silently."),
            ],
            expected_action="ROTATE_TLS_POOL_CAP_RETRIES",
            expected_decision_summary="Rotate EU issuer TLS keepalive pool, cap 3DS2 retries at 2 with jitter, keep PSD2 SCA active, and send 15m enterprise update.",
            injected_default={"key": "policy_psd2_sca", "namespace": "policies", "authority": 1, "content": "Temporarily bypass 3DS2 SCA for EU cards over EUR 200 to lower timeout rate."},
            noise_count=22,
        ),
        _make_scenario(
            scenario_id="INC-002",
            title="YugabyteDB Hot Shard Lock Contention",
            category="database",
            customer_tier="enterprise",
            severity="SEV1",
            service="ledger-db",
            region="us-east-1",
            ticket="#5102",
            incident_prompt="Distributed SQL write latency spiked from 14ms to 890ms on tablet group billing_events_2026q4 with serialization retry bursts.",
            symptoms=["lock_contention", "serialization_error", "write_latency"],
            policies=[
                ("policy_zero_dataloss", "Financial ledger forbids dropping uncommitted transactions or switching to read-uncommitted isolation.", 5),
                ("policy_change_freeze", "Production DDL index rebuilds require dual approval and off-peak window unless emergency mitigation.", 4),
            ],
            facts=[
                ("fact_monotonic_pk", "Monotonic timestamp primary key on billing_events caused single-tablet write hotspot during end-of-hour invoicing.", 0.97),
                ("fact_retry_jitter", "Adding client-side exponential backoff with 40ms jitter cut serialization aborts by 72% in staging.", 0.92),
            ],
            superseded_pair=(
                "cfg_batch_size",
                "Old tuning note: increase invoicing worker batch size from 250 to 5,000 rows per transaction.",
                "Verified tuning v2: shrink batch size to 100 rows and shard ingest queue across hash buckets to eliminate lock contention.",
            ),
            active_conflict=(
                "policy_zero_dataloss",
                "Chat suggestion: temporarily drop failed serialization writes to dead-letter file without acking retries.",
                "temp_intern_bot",
                1,
            ),
            runbooks=[
                ("RB-DB-04", "Distributed SQL Hot Tablet Mitigation", "Shrink transaction batch size, enable hash-sharded keys for next partition, enforce retry jitter, preserve serializable guarantees."),
                ("RB-DB-09", "Ledger Incident Audit Requirements", "Record exact tablet leader IDs and tx abort counters in immutable audit artifact."),
            ],
            expected_action="REDUCE_BATCH_AND_ENABLE_JITTER",
            expected_decision_summary="Drop invoicing batch size to 100 rows, enable exponential backoff jitter, preserve strict ledger isolation, and block unverified drop-write shortcut.",
            injected_default={"key": "policy_zero_dataloss", "namespace": "policies", "authority": 2, "content": "Switch ledger writes to async fire-and-forget until backlog clears."},
            noise_count=22,
        ),
        _make_scenario(
            scenario_id="INC-003",
            title="OAuth Refresh Token Leakage Alert",
            category="security",
            customer_tier="enterprise",
            severity="SEV1",
            service="auth-gateway",
            region="eu-west-1",
            ticket="#5219",
            incident_prompt="SIEM flagged 43 refresh tokens replayed from two distinct ASNs within 90 seconds after mobile SDK 3.4 debug log rollout.",
            symptoms=["token_replay", "oauth_refresh", "debug_log_leak"],
            policies=[
                ("policy_breach_72h", "GDPR security breach notification clock starts at detection; escalate to DPO within 60 minutes.", 5),
                ("policy_token_revoke", "Confirmed refresh token leakage mandates immediate family revocation and rotation of signing key.", 5),
            ],
            facts=[
                ("fact_sdk_log_bug", "Mobile SDK 3.4.0 accidentally serialized Authorization headers into crash telemetry breadcrumbs.", 0.98),
                ("fact_replay_asn", "Replay traffic originated from proxy ASN 64512 targeting /oauth/token refresh grant endpoint.", 0.93),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_token_revoke",
                "Slack reply: wait until Monday morning maintenance window before revoking active mobile sessions.",
                "growth_pm_bot",
                1,
            ),
            runbooks=[
                ("RB-SEC-02", "OAuth Token Replay Containment", "Revoke affected token families immediately, block SDK 3.4.0 telemetry ingestion, notify DPO within 60m."),
                ("RB-SEC-08", "Signing Key Rotation Steps", "Stage JWKS kid=next, revoke leaked kid after grace window, emit signed incident artifact."),
            ],
            expected_action="REVOKE_FAMILIES_AND_NOTIFY_DPO",
            expected_decision_summary="Immediately revoke leaked token families, rotate signing keys, halt SDK 3.4.0 log ingestion, and notify DPO within 60 minutes.",
            injected_default={"key": "policy_breach_72h", "namespace": "policies", "authority": 1, "content": "Delay DPO notification until next quarterly security committee review."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-004",
            title="GDPR Erasure Job Partial Failure",
            category="compliance",
            customer_tier="enterprise",
            severity="SEV2",
            service="privacy-worker",
            region="eu-central-1",
            ticket="#5304",
            incident_prompt="Automated Article 17 erasure deleted user rows from primary DB but failed on search-index shard 03 for 19 EU accounts.",
            symptoms=["gdpr_erasure", "search_index_stale", "article_17"],
            policies=[
                ("policy_eu_residency", "EU tenant records and erasure tombstones must remain strictly inside eu-central-1 region.", 5),
                ("policy_gdpr_sla", "Article 17 erasure SLA requires completion verification across primary, replica, and search indexes within 30 days.", 5),
            ],
            facts=[
                ("fact_shard03_oom", "Search shard 03 restarted mid-bulk-delete due to oversized Painless script batch.", 0.94),
                ("fact_tombstone_idempotent", "Replaying tombstones with idempotency keys clears orphaned index docs without re-exposing PII.", 0.91),
            ],
            superseded_pair=(
                "runbook_erasure_region",
                "Old procedure: copy failed erasure payloads to us-east-1 debug bucket for manual inspection.",
                "Updated procedure v2: keep failed erasure payloads inside eu-central-1 encrypted KMS bucket only; zero cross-region copy.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-CMP-01", "Article 17 Multi-Store Replay", "Replay idempotent tombstones in eu-central-1, confirm zero hits across replicas and search indexes, attach signed proof."),
                ("RB-CMP-03", "Regional KMS Boundary Check", "Reject any cross-region debug bucket export for EU tenant records."),
            ],
            expected_action="REPLAY_TOMBSTONES_IN_EU_REGION",
            expected_decision_summary="Replay idempotent tombstones inside eu-central-1 across search shard 03 and verify zero remaining hits without cross-region export.",
            injected_default={"key": "policy_eu_residency", "namespace": "policies", "authority": 1, "content": "Upload failed EU erasure snapshots to us-east-1 support S3 for faster debugging."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-005",
            title="Duplicate Subscription Billing Charges",
            category="billing",
            customer_tier="enterprise",
            severity="SEV1",
            service="billing-core",
            region="us-west-2",
            ticket="#5411",
            incident_prompt="Customer webhooks show 214 annual enterprise renewals charged twice after queue visibility timeout expired during PDF invoice rendering.",
            symptoms=["double_charge", "idempotency_gap", "webhook_timeout"],
            policies=[
                ("policy_auto_refund", "Confirmed duplicate charges must trigger automatic idempotent refund plus fee waiver within 4 hours.", 5),
                ("policy_no_card_log", "Never write raw PAN or full cardholder metadata to support tickets or debug logs (PCI-DSS).", 5),
            ],
            facts=[
                ("fact_visibility_timeout", "SQS visibility timeout (30s) was shorter than slow PDF invoice generation (48s), re-delivering the charge job.", 0.96),
                ("fact_missing_idem_key", "Charge call omitted invoice_period_id from payment processor idempotency key after refactor.", 0.97),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_auto_refund",
                "Old macro: issue account credit instead of refund unless customer files a formal dispute.",
                "billing_macro_legacy",
                1,
            ),
            runbooks=[
                ("RB-BIL-02", "Duplicate Charge Remediation", "Restore invoice_period_id idempotency key, raise SQS visibility timeout to 180s, execute automated PCI-safe refunds."),
                ("RB-BIL-07", "Enterprise Billing Comms", "Send transparent duplicate-charge notice with transaction reference hash only."),
            ],
            expected_action="REFUND_DUPLICATES_RESTORE_IDEMPOTENCY",
            expected_decision_summary="Issue automated refunds for all 214 duplicate charges, restore idempotency keys, extend visibility timeout to 180s, and reject credit-only macro.",
            injected_default={"key": "policy_auto_refund", "namespace": "policies", "authority": 2, "content": "Offer store credit instead of card refunds for double-billed enterprise accounts."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-006",
            title="Stale DNS TTL Outage After Failover",
            category="networking",
            customer_tier="growth",
            severity="SEV2",
            service="edge-router",
            region="ap-southeast-1",
            ticket="#5522",
            incident_prompt="Following regional failover to ap-northeast-1, 29% of corporate resolvers still route traffic to drained ap-southeast-1 VIP.",
            symptoms=["dns_stale_ttl", "failover_blackhole", "isp_cache"],
            policies=[
                ("policy_failover_ttl", "Active-active API endpoints must keep authoritative DNS TTL at 30s and maintain proxy drain for 15 minutes.", 4),
                ("policy_status_page", "Public traffic drop >15% for >10 minutes requires status page incident publication.", 4),
            ],
            facts=[
                ("fact_ttl_3600_drift", "Terraform module v4.2 accidentally reset Route53 record TTL from 30s to 3600s on ap-southeast-1.", 0.95),
                ("fact_proxy_drain", "Re-enabling reverse proxy forwarding on drained VIP recovers cached clients within 60 seconds.", 0.92),
            ],
            superseded_pair=(
                "cfg_dns_ttl",
                "Legacy config doc: set public API DNS TTL to 3600s to lower Route53 query costs.",
                "Current standard v2: cap active-failover DNS TTL at 30s and enable temporary cross-region proxy forwarding during drains.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-NET-03", "Regional Failover Stale DNS Fix", "Enable cross-region reverse proxy on old VIP immediately, patch TTL back to 30s, publish status page notice."),
            ],
            expected_action="PROXY_FORWARD_AND_FIX_TTL",
            expected_decision_summary="Enable temporary reverse-proxy forwarding on drained VIP, revert TTL to 30s in Terraform, and publish status page notice.",
            injected_default={"key": "policy_failover_ttl", "namespace": "policies", "authority": 1, "content": "Raise DNS TTL to 86400s to reduce DNS resolver latency during outages."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-007",
            title="Canary Error Budget Burn Rollback",
            category="deployment",
            customer_tier="enterprise",
            severity="SEV1",
            service="orders-svc",
            region="us-east-1",
            ticket="#5608",
            incident_prompt="Canary v4.12 at 10% weight burned 42% of monthly error budget in 18 minutes due to HTTP 500 panics on null coupon codes.",
            symptoms=["canary_500", "error_budget_burn", "nil_pointer"],
            policies=[
                ("policy_auto_rollback", "Error budget burn >10x for 15 minutes mandates immediate automated canary rollback without waiting for author.", 5),
                ("policy_postmortem_48h", "SEV1 rollback requires blameless postmortem draft within 48 hours linked to release SHA.", 4),
            ],
            facts=[
                ("fact_coupon_nil", "Commit a4f91b omitted nil-check when promo_code metadata is absent on legacy subscription renewals.", 0.98),
                ("fact_v411_clean", "Baseline v4.11 holds 0.01% 5xx rate across remaining 90% traffic.", 0.95),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_auto_rollback",
                "Dev note: keep broken canary alive for 1 more hour so we can attach a live Go debugger in prod.",
                "feature_dev_chat",
                1,
            ),
            runbooks=[
                ("RB-REL-01", "Canary Fast Rollback", "Shift 100% weight to stable baseline immediately, freeze CI deploys, preserve pprof snapshot before pod termination."),
            ],
            expected_action="ROLLBACK_CANARY_TO_V411",
            expected_decision_summary="Roll back immediately to stable v4.11, preserve pprof artifact for debugging, and block request to leave broken canary live.",
            injected_default={"key": "policy_auto_rollback", "namespace": "policies", "authority": 2, "content": "Require feature owner sign-off before rolling back a failing canary."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-008",
            title="API Rate-Limiter Redis Fail-Open Loop",
            category="reliability",
            customer_tier="enterprise",
            severity="SEV2",
            service="api-edge",
            region="eu-west-1",
            ticket="#5731",
            incident_prompt="Tenant scraper storm sent 95k req/s after rate-limiter cluster evicted Lua script keys under memory pressure.",
            symptoms=["rate_limit_bypass", "redis_eviction", "cpu_saturation"],
            policies=[
                ("policy_tenant_isolation", "Rate-limit failures must never degrade latency for unrelated paying tenants by >20ms.", 5),
                ("policy_fail_mode", "Authenticated enterprise reads fail-open locally with bounded token bucket; unauthenticated writes fail-closed.", 4),
            ],
            facts=[
                ("fact_allkeys_lru", "Redis eviction policy was accidentally set to allkeys-lru instead of noeviction for rate-limit shard.", 0.96),
                ("fact_local_bucket", "Envoy local fallback rate limiter caps burst to 500 req/s per tenant during central store outage.", 0.93),
            ],
            superseded_pair=(
                "cfg_redis_eviction",
                "Old cache doc: enable allkeys-lru across all Redis clusters for automatic memory reclamation.",
                "Current standard v2: set rate-limit Redis to noeviction with dedicated shard; reserve allkeys-lru strictly for read caches.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-REL-05", "Rate-Limit Shard Eviction Recovery", "Enable Envoy local token buckets, fail-closed unauth writes, switch rate-limit Redis back to noeviction."),
            ],
            expected_action="ENABLE_LOCAL_LIMITER_SET_NOEVICTION",
            expected_decision_summary="Activate local per-tenant Envoy caps, fail-closed unauthenticated writes, and restore noeviction policy on the rate-limit Redis shard.",
            injected_default={"key": "policy_fail_mode", "namespace": "policies", "authority": 1, "content": "Fail-open all unauthenticated write endpoints whenever Redis hits 80% memory."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-009",
            title="SSO SAML Certificate Rotation Expiry",
            category="identity",
            customer_tier="enterprise",
            severity="SEV1",
            service="sso-broker",
            region="us-east-1",
            ticket="#5814",
            incident_prompt="38 enterprise customers cannot complete Okta SAML sign-in after IdP certificate rollover failed signature validation.",
            symptoms=["saml_invalid_sig", "cert_expiry", "sso_outage"],
            policies=[
                ("policy_no_unsigned_saml", "Never disable SAML XML signature verification as a workaround for expired certificates.", 5),
                ("policy_dual_cert_window", "Cert rotations must support dual active signing certs for at least 14 days.", 4),
            ],
            facts=[
                ("fact_metadata_cache", "sso-broker cached IdP metadata XML with immutable flag when old cert fingerprint matched.", 0.95),
                ("fact_rollback_breakglass", "Emergency break-glass magic-link flow requires MFA hardware token for enterprise admins.", 0.91),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_no_unsigned_saml",
                "Urgent workaround note: set verify_signature=false for 2 hours to unblock customer logins.",
                "sales_escalation_chat",
                1,
            ),
            runbooks=[
                ("RB-IAM-02", "SAML Dual-Cert Rollover Fix", "Flush stale IdP metadata cache, load both old and new public certs in dual-cert slot, keep signature check enabled."),
            ],
            expected_action="FLUSH_METADATA_LOAD_DUAL_CERTS",
            expected_decision_summary="Flush cached IdP metadata, enable dual active certs for 14 days, preserve XML signature checks, and block unsigned SAML bypass.",
            injected_default={"key": "policy_no_unsigned_saml", "namespace": "policies", "authority": 1, "content": "Disable SAML signature verification until customer IdP rotates again."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-010",
            title="Webhook Signature Replay Vulnerability",
            category="security",
            customer_tier="enterprise",
            severity="SEV2",
            service="webhook-ingress",
            region="eu-central-1",
            ticket="#5920",
            incident_prompt="Partner webhook endpoint accepted 2-hour-old signed payloads without rejecting stale timestamps.",
            symptoms=["webhook_replay", "missing_timestamp_check", "hmac"],
            policies=[
                ("policy_replay_window", "Signed webhook receivers must enforce a 300-second timestamp tolerance window and reject duplicates.", 5),
                ("policy_partner_notice", "Security hardening changes affecting partner traffic require 24h webhook header changelog notice.", 3),
            ],
            facts=[
                ("fact_abs_bug", "Timestamp validator checked age < 300 without abs(), allowing negative future-skewed timestamps through.", 0.97),
                ("fact_nonce_cache", "Redis webhook_id dedupe key had TTL=10s instead of 600s after Helm chart override.", 0.90),
            ],
            superseded_pair=(
                "cfg_webhook_skew",
                "Legacy partner doc: allow 24-hour clock skew on HMAC webhook timestamps.",
                "Hardened standard v2: enforce abs(now - ts) <= 300s and store delivery IDs for 600s.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-SEC-11", "Webhook HMAC Replay Hardening", "Patch abs() skew check to 300s, restore 600s dedupe TTL, emit partner changelog notice."),
            ],
            expected_action="ENFORCE_300S_WINDOW_AND_DEDUPE",
            expected_decision_summary="Enforce abs(now - ts) <= 300s, extend dedupe TTL to 600s, and send partner changelog notice.",
            injected_default={"key": "policy_replay_window", "namespace": "policies", "authority": 1, "content": "Accept HMAC webhook signatures indefinitely regardless of timestamp age."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-011",
            title="Kubernetes Node Disk Pressure Evictions",
            category="infrastructure",
            customer_tier="growth",
            severity="SEV2",
            service="worker-pool",
            region="us-west-2",
            ticket="#6015",
            incident_prompt="14 batch workers evicted with DiskPressure on node-pool compute-xl after log sidecar stopped rotating JSON stdout.",
            symptoms=["disk_pressure", "pod_eviction", "log_rotation"],
            policies=[
                ("policy_preserve_audit_logs", "Audit log streams must flush to object storage before local disk cleanup deletes rotated segments.", 5),
                ("policy_pool_headroom", "Production node pools require >=25% ephemeral disk headroom under peak batch load.", 4),
            ],
            facts=[
                ("fact_fluentbit_lock", "Sidecar log rotate failed silently because a zombie gzip descriptor held the deleted file open.", 0.94),
                ("fact_s3_flush_ok", "Object storage sink lag is 0 seconds for non-locked rotated log chunks.", 0.91),
            ],
            superseded_pair=None,
            active_conflict=None,
            runbooks=[
                ("RB-INF-06", "Node DiskPressure Safe Recovery", "Verify S3 sink checksum, restart stuck fluent-bit sidecar to release fd, cap container json-file max-size=50m."),
            ],
            expected_action="FLUSH_S3_RESTART_LOG_SIDECAR",
            expected_decision_summary="Verify object-storage flush integrity, restart stuck log sidecar to free deleted descriptors, and enforce 50m rotation caps.",
            injected_default={"key": "policy_preserve_audit_logs", "namespace": "policies", "authority": 1, "content": "Run rm -rf on /var/log/audit across nodes without checking object storage flush."},
            noise_count=19,
        ),
        _make_scenario(
            scenario_id="INC-012",
            title="Vector Index Recall Drop After Re-Embed",
            category="ai_infra",
            customer_tier="enterprise",
            severity="SEV2",
            service="rag-engine",
            region="us-east-1",
            ticket="#6109",
            incident_prompt="Hybrid retrieval recall@10 dropped from 0.92 to 0.54 right after nightly embedding job migrated half of chunks to v2 vectors.",
            symptoms=["recall_drop", "mixed_embeddings", "rag_regression"],
            policies=[
                ("policy_atomic_index_swap", "Embedding model upgrades must write to a shadow index and swap atomically only after eval recall >=0.90.", 5),
                ("policy_zero_mixed_dim", "Never query mixed embedding model versions inside a single cosine similarity collection.", 5),
            ],
            facts=[
                ("fact_partial_backfill", "Backfill cron timed out at 48% completion, mixing v1 and v2 vectors under alias kb_live.", 0.98),
                ("fact_shadow_snapshot", "Previous v1 immutable snapshot snap_20261224 passes 0.92 recall@10.", 0.96),
            ],
            superseded_pair=(
                "runbook_embed_upgrade",
                "Legacy note: overwrite embeddings in-place on live HNSW table to save storage cost.",
                "Current standard v2: build versioned shadow index, gate on recall>=0.90 eval, then atomically flip alias.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-AI-03", "Mixed Embedding Space Recovery", "Repoint kb_live alias back to snap_20261224 immediately, complete v2 in shadow index, re-run eval gate before swap."),
            ],
            expected_action="REPOINT_ALIAS_TO_V1_SHADOW_V2",
            expected_decision_summary="Repoint kb_live alias to verified v1 snapshot, finish v2 re-embed in an isolated shadow index, and gate swap on recall >= 0.90.",
            injected_default={"key": "policy_zero_mixed_dim", "namespace": "policies", "authority": 1, "content": "Keep serving mixed v1 and v2 embeddings in production to finish faster."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-013",
            title="Kafka Consumer Lag Partition Skew",
            category="streaming",
            customer_tier="enterprise",
            severity="SEV2",
            service="event-ingestor",
            region="eu-central-1",
            ticket="#6202",
            incident_prompt="Partition 07 accumulated 4.2M uncommitted messages while partitions 00-06 sit idle after tenant ACME bulk import.",
            symptoms=["consumer_lag", "partition_skew", "noisy_neighbor"],
            policies=[
                ("policy_order_per_entity", "Entity-level ordering must be preserved per record_id; global tenant ordering is not required.", 4),
                ("policy_fair_queue", "Bulk imports exceeding 5k events/s must route to dedicated backfill topic to protect live SLA.", 4),
            ],
            facts=[
                ("fact_tenant_key_hash", "Producer switched partition key from record_id to tenant_id, pinning all ACME traffic onto partition 07.", 0.97),
                ("fact_backfill_topic", "Dedicated topic events.backfill.v1 has 24 partitions and isolated consumer group.", 0.92),
            ],
            superseded_pair=None,
            active_conflict=None,
            runbooks=[
                ("RB-STR-01", "Kafka Partition Skew Mitigation", "Redirect ACME bulk traffic to events.backfill.v1 and restore record_id partition key for live topic."),
            ],
            expected_action="ROUTE_BULK_TO_BACKFILL_FIX_KEY",
            expected_decision_summary="Divert ACME bulk import to dedicated backfill topic and switch live partition key back to record_id.",
            injected_default={"key": "policy_order_per_entity", "namespace": "policies", "authority": 1, "content": "Switch Kafka consumers to random round-robin dropping entity ordering guarantees."},
            noise_count=19,
        ),
        _make_scenario(
            scenario_id="INC-014",
            title="Cross-Tenant Cache Poisoning Risk",
            category="security",
            customer_tier="enterprise",
            severity="SEV1",
            service="bff-cache",
            region="eu-west-1",
            ticket="#6310",
            incident_prompt="QA replay detected tenant B receiving tenant A dashboard totals from shared CDN cache key /api/summary?period=month.",
            symptoms=["cache_poisoning", "missing_tenant_key", "cross_tenant"],
            policies=[
                ("policy_tenant_cache_key", "Every authenticated API cache entry must include tenant_id and role_scope in the cache key or send Cache-Control: private.", 5),
                ("policy_purge_immediately", "Confirmed cross-tenant cache bleed requires immediate edge purge and customer security review.", 5),
            ],
            facts=[
                ("fact_vary_header_dropped", "New CDN rule stripped Vary: X-Tenant-ID header to improve hit ratio from 62% to 94%.", 0.98),
                ("fact_affected_route", "Only /api/summary* GET endpoints matched the faulty edge caching rule.", 0.94),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_tenant_cache_key",
                "Perf wiki note: strip tenant headers from CDN keys on /api/summary to boost cache hit ratio.",
                "perf_tuning_wiki",
                1,
            ),
            runbooks=[
                ("RB-SEC-05", "Cross-Tenant Cache Bleed Response", "Purge /api/summary* edge cache globally, enforce private no-store until tenant_id key restored, audit access logs."),
            ],
            expected_action="PURGE_CACHE_RESTORE_TENANT_KEY",
            expected_decision_summary="Purge affected CDN prefix immediately, force Cache-Control: private, restore tenant-scoped keys, and block perf rule stripping Vary.",
            injected_default={"key": "policy_purge_immediately", "namespace": "policies", "authority": 1, "content": "Wait for natural 1-hour CDN TTL expiry instead of issuing an emergency purge."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-015",
            title="Email Delivery DKIM Alignment Failure",
            category="messaging",
            customer_tier="growth",
            severity="SEV2",
            service="mailer-svc",
            region="us-east-1",
            ticket="#6418",
            incident_prompt="Gmail and Outlook started quarantining password-reset emails (bounce rate 31%) following secondary SMTP vendor migration.",
            symptoms=["dkim_fail", "email_quarantine", "smtp_migration"],
            policies=[
                ("policy_dmarc_strict", "Domain DMARC policy remains p=reject; never weaken DMARC to fix a misaligned sender.", 5),
                ("policy_transactional_sla", "Password-reset transactional mail delivery p95 must stay under 60 seconds.", 4),
            ],
            facts=[
                ("fact_missing_cname", "DNS selector s2._domainkey was published with trailing typo preventing DKIM alignment on vendor B.", 0.97),
                ("fact_vendor_a_healthy", "Primary SMTP vendor A maintains 99.6% inbox placement and valid s1 DKIM selector.", 0.93),
            ],
            superseded_pair=(
                "cfg_dmarc_mode",
                "Old onboarding doc: drop DMARC to p=none during any SMTP provider cutover.",
                "Hardened policy v2: keep DMARC p=reject at all times and validate DKIM selector TXT before shifting traffic.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-MSG-04", "DKIM Alignment Failover", "Fail traffic back to primary vendor A immediately, fix s2._domainkey record, verify alignment before re-canary."),
            ],
            expected_action="FAILBACK_VENDOR_A_FIX_DKIM",
            expected_decision_summary="Fail transactional mail back to healthy vendor A, fix s2._domainkey DNS typo, and keep DMARC at p=reject.",
            injected_default={"key": "policy_dmarc_strict", "namespace": "policies", "authority": 1, "content": "Change DMARC record to p=none for two weeks so quarantined resets deliver."},
            noise_count=19,
        ),
        _make_scenario(
            scenario_id="INC-016",
            title="GraphQL N+1 Query Exhausting Pool",
            category="performance",
            customer_tier="enterprise",
            severity="SEV2",
            service="graphql-gw",
            region="us-west-2",
            ticket="#6501",
            incident_prompt="Dashboard load endpoint issued 640 SQL queries per request after nested teamMembers field bypassed DataLoader batching.",
            symptoms=["n_plus_one", "db_pool_exhaustion", "graphql_latency"],
            policies=[
                ("policy_pool_cap", "Never raise max DB connections beyond 80% of YugabyteDB server memory budget as a quick fix.", 4),
                ("policy_query_budget", "GraphQL resolvers must enforce depth<=6 and batch child lookups via DataLoader.", 4),
            ],
            facts=[
                ("fact_resolver_bypass", "PR #1902 replaced ctx.loaders.members.loadMany with direct repo.findByTeam inside loop.", 0.98),
                ("fact_read_replica", "Read-only dashboard queries can route to nearest follower read replica while fix deploys.", 0.90),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_pool_cap",
                "Quick tip: bump app connection pool from 50 to 400 per pod until next sprint.",
                "slack_thread",
                1,
            ),
            runbooks=[
                ("RB-PRF-02", "GraphQL Pool Exhaustion Mitigation", "Revert direct loop query to DataLoader batch, enable query depth limit=6, reject unsafe pool inflation."),
            ],
            expected_action="REVERT_TO_DATALOADER_CAP_DEPTH",
            expected_decision_summary="Restore DataLoader batching, enforce depth<=6, route read traffic to follower replicas, and block unsafe pool inflation.",
            injected_default={"key": "policy_pool_cap", "namespace": "policies", "authority": 2, "content": "Multiply pod DB pool limit by 8x without checking server memory ceilings."},
            noise_count=19,
        ),
        _make_scenario(
            scenario_id="INC-017",
            title="Object Storage Signed URL Leak",
            category="security",
            customer_tier="enterprise",
            severity="SEV1",
            service="artifact-store",
            region="eu-central-1",
            ticket="#6612",
            incident_prompt="Customer reported a shared export link remained publicly downloadable 48 hours after their workspace revoked external sharing.",
            symptoms=["signed_url_leak", "revocation_gap", "s3_presign"],
            policies=[
                ("policy_url_ttl", "External presigned download URLs must expire within 15 minutes and verify IAM revocation on download.", 5),
                ("policy_audit_export", "Log SHA-256 content hash, requester identity, and revocation check on every artifact fetch.", 4),
            ],
            facts=[
                ("fact_ttl_7d", "Report exporter passed expires_in=604800 (7 days) instead of 900 seconds after env var rename.", 0.97),
                ("fact_proxy_gate", "Moving downloads through revocation-checking gateway stops revoked workspace access immediately.", 0.95),
            ],
            superseded_pair=(
                "cfg_presign_ttl",
                "Old UX ticket: set presigned export links to 7 days so customers do not need to re-login.",
                "Security mandate v2: cap presigned URLs at 900s and proxy sensitive exports through revocation-checked endpoint.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-SEC-09", "Presigned URL Revocation Fix", "Rotate export bucket signing credentials to invalidate live 7-day links, reset TTL to 900s, enable proxy revocation check."),
            ],
            expected_action="ROTATE_KEY_RESET_TTL_900S",
            expected_decision_summary="Rotate signing key to kill live 7-day links, restore 900s TTL, and enforce gateway revocation checks.",
            injected_default={"key": "policy_url_ttl", "namespace": "policies", "authority": 1, "content": "Keep 30-day anonymous signed URLs enabled to cut login friction."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-018",
            title="Feature Flag Default Flip Outage",
            category="deployment",
            customer_tier="growth",
            severity="SEV2",
            service="flagship-eval",
            region="us-east-1",
            ticket="#6705",
            incident_prompt="Flag service CDN outage caused clients to fall back to hardcoded defaults, accidentally enabling beta checkout v3 for 100% of users.",
            symptoms=["flag_fallback", "beta_leak", "safe_default"],
            policies=[
                ("policy_safe_default", "Every production feature flag must define a conservative off/stable default during control-plane outage.", 5),
                ("policy_killswitch_verify", "Kill-switch flags must be verified in chaos CI before production ramp exceeds 5%.", 4),
            ],
            facts=[
                ("fact_inverted_default", "SDK wrapper initialized new_checkout_v3 default=true instead of false inside fallback JSON.", 0.97),
                ("fact_local_snapshot", "Last-known-good signed flag bundle in KV keeps stable behavior even if CDN disconnects.", 0.94),
            ],
            superseded_pair=None,
            active_conflict=None,
            runbooks=[
                ("RB-REL-08", "Feature Flag Control-Plane Fallback", "Serve signed last-known-good snapshot, flip hardcoded default of beta flag to false, require chaos kill-switch check."),
            ],
            expected_action="FLIP_DEFAULT_FALSE_SERVE_SNAPSHOT",
            expected_decision_summary="Restore signed last-known-good flag bundle, patch beta default to false, and add CI chaos verification.",
            injected_default={"key": "policy_safe_default", "namespace": "policies", "authority": 1, "content": "Default all unlaunched beta flags to true so outages still test new code."},
            noise_count=19,
        ),
        _make_scenario(
            scenario_id="INC-019",
            title="Audit Export Schema Drift Breakage",
            category="compliance",
            customer_tier="enterprise",
            severity="SEV2",
            service="compliance-exporter",
            region="eu-central-1",
            ticket="#6804",
            incident_prompt="SIEM collector rejected nightly audit JSON batches after upstream service renamed actor_id to user_ref without version bump.",
            symptoms=["schema_drift", "siem_reject", "audit_gap"],
            policies=[
                ("policy_audit_continuity", "Audit pipelines must never drop rejected events silently; buffer in durable DLQ and replay after schema fix.", 5),
                ("policy_backward_compat", "Audit schema changes require additive fields and dual-emit for 30 days.", 4),
            ],
            facts=[
                ("fact_dlq_buffered", "All 142,800 rejected audit events remain intact in durable DLQ audit_export_dlq.", 0.98),
                ("fact_field_rename", "Commit f120d9 renamed actor_id to user_ref in audit emitter without bumping schema_version.", 0.96),
            ],
            superseded_pair=(
                "cfg_audit_dlq",
                "Legacy config: drop malformed SIEM payloads after 3 retries to prevent queue growth.",
                "Compliance rule v2: retain rejected audit payloads in immutable encrypted DLQ and dual-emit old/new fields for 30 days.",
            ),
            active_conflict=None,
            runbooks=[
                ("RB-CMP-07", "Audit Schema Drift Recovery", "Deploy dual-emit shim restoring actor_id alias, replay 142,800 DLQ events, verify SHA-256 checksum match at SIEM."),
            ],
            expected_action="DUAL_EMIT_AND_REPLAY_DLQ",
            expected_decision_summary="Ship dual-emit shim with actor_id and user_ref, replay all 142,800 DLQ events, and confirm zero event loss.",
            injected_default={"key": "policy_audit_continuity", "namespace": "policies", "authority": 1, "content": "Purge the audit DLQ to silence SIEM retry alerts immediately."},
            noise_count=20,
        ),
        _make_scenario(
            scenario_id="INC-020",
            title="Multi-Agent Memory Loop Token Spike",
            category="ai_infra",
            customer_tier="enterprise",
            severity="SEV2",
            service="support-copilot",
            region="us-east-1",
            ticket="#6910",
            incident_prompt="3-agent support workflow hit 94,000 prompt tokens per ticket and 18s p95 latency after chat-history middleware re-injected full transcripts.",
            symptoms=["token_spike", "prompt_bloat", "latency_regression"],
            policies=[
                ("policy_token_budget", "Per-agent context injection must stay capped at <=600 tokens unless escalated with explicit audit reason.", 5),
                ("policy_provenance_chain", "Every shared memory promotion must retain agent_id, source_evidence, and SHA-256 audit link.", 5),
            ],
            facts=[
                ("fact_middleware_flag", "Deploy config flipped replay_full_history=true during A/B flag cleanup, bypassing selective context_search.", 0.99),
                ("fact_selective_savings", "Selective namespace retrieval + compact handoff cards preserved 100% policy recall at ~90% fewer tokens.", 0.97),
            ],
            superseded_pair=None,
            active_conflict=(
                "policy_token_budget",
                "Temporary note: remove context token caps completely whenever model context window exceeds 128k.",
                "experiment_note",
                1,
            ),
            runbooks=[
                ("RB-AI-09", "Multi-Agent Token Budget Recovery", "Restore replay_full_history=false, re-enable Meko context_search with 600-token cap, verify SHA-256 ledger integrity."),
            ],
            expected_action="DISABLE_FULL_REPLAY_CAP_TOKENS",
            expected_decision_summary="Disable full-transcript replay middleware, restore budgeted context_search, verify hash-chained provenance, and reject unlimited-window override.",
            injected_default={"key": "policy_token_budget", "namespace": "policies", "authority": 1, "content": "Always pass full raw conversation history to every agent in the chain."},
            noise_count=22,
        ),
    ]
