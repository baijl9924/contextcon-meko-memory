"""Tests for Meko MCP and REST client adapters (mock HTTP transport, zero network)."""

from __future__ import annotations

import json

import pytest

from meko_context.meko_client import (
    DEFAULT_API_URL,
    DEFAULT_MCP_URL,
    MekoAPIError,
    MekoConfig,
    MekoMCPClient,
    MekoRESTClient,
    create_memory_backend,
)
from meko_context.store import LocalMekoStore


def test_config_defaults_to_local_and_redacts_secret():
    cfg = MekoConfig.from_env({})
    assert cfg.backend == "local"
    assert cfg.mcp_url == DEFAULT_MCP_URL
    assert cfg.api_url == DEFAULT_API_URL
    assert cfg.redact()["api_key"] == "not_set"

    secret_val = "dummy_placeholder_key_value"
    cfg_mcp = MekoConfig.from_env({"MEKO_API_KEY": secret_val, "MEKO_DATAPACK_ID": "dp_123"})
    assert cfg_mcp.backend == "mcp"
    assert cfg_mcp.redact()["api_key"] == "configured"
    assert secret_val not in json.dumps(cfg_mcp.redact())


def test_create_memory_backend_returns_local_or_mcp():
    assert isinstance(create_memory_backend(MekoConfig.from_env({})), LocalMekoStore)
    with pytest.raises(ValueError):
        create_memory_backend(MekoConfig(backend="mcp", api_key=""))
    client = create_memory_backend(MekoConfig(backend="mcp", api_key="dummy_key"))
    assert isinstance(client, MekoMCPClient)


def test_mcp_client_builds_exact_jsonrpc_headers_and_parses_structured_reply():
    captured = {}

    def fake_transport(method, url, headers, body):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = headers
        captured["body"] = json.loads(body.decode("utf-8"))
        resp = {
            "jsonrpc": "2.0",
            "id": captured["body"]["id"],
            "result": {
                "structuredContent": {"result": json.dumps({"results": {"memory": []}, "token_savings": {"saved_pct": 91.2}})},
                "content": [{"type": "text", "text": json.dumps({"results": {"memory": []}})}],
                "isError": False,
            },
        }
        return 200, {"content-type": "application/json"}, json.dumps(resp).encode("utf-8")

    cfg = MekoConfig(backend="mcp", api_key="test_bearer_value", datapack_id="dp_demo_01")
    client = MekoMCPClient(cfg, transport=fake_transport)
    out = client.context_search("why did checkout fail", conversation_id="conv_01", agent_id="triage_agent")

    assert captured["method"] == "POST"
    assert captured["url"] == DEFAULT_MCP_URL
    assert captured["headers"]["Authorization"] == "Bearer test_bearer_value"
    assert "text/event-stream" in captured["headers"]["Accept"]
    assert captured["body"]["method"] == "tools/call"
    assert captured["body"]["params"]["name"] == "context_search"
    assert captured["body"]["params"]["arguments"]["datapack_id"] == "dp_demo_01"
    assert out["token_savings"]["saved_pct"] == 91.2


def test_mcp_client_handles_http_error_and_track_token_usage():
    def err_transport(method, url, headers, body):
        return 401, {}, b'{"error":"unauthorized"}'

    client = MekoMCPClient(MekoConfig(backend="mcp", api_key="bad"), transport=err_transport)
    with pytest.raises(MekoAPIError) as exc_info:
        client.track_token_usage(conversation_id="c1", name="turn1", input_tokens=120, output_tokens=30)
    assert exc_info.value.status_code == 401


def test_rest_client_endpoints_and_user_agent():
    seen = []

    def fake_rest(method, url, headers, body):
        seen.append((method, url, headers))
        return 200, {}, json.dumps({"ok": True}).encode("utf-8")

    rest = MekoRESTClient(MekoConfig(backend="mcp", api_key="rest_tok", datapack_id="dp_x"), transport=fake_rest)
    assert rest.health() == {"ok": True}
    assert rest.get_token_savings() == {"ok": True}
    assert rest.get_decision_trace("dp_x", "c_1", "m_1") == {"ok": True}
    assert seen[0][0] == "GET" and seen[0][1].endswith("/health")
    assert "Authorization" not in seen[0][2]
    assert seen[0][2]["User-Agent"].startswith("contextcon-meko-memory/")
    assert seen[1][1].endswith("/datapacks/dp_x/token-savings")
    assert seen[1][2]["Authorization"] == "Bearer rest_tok"
    assert seen[2][1].endswith("/datapacks/dp_x/conversations/c_1/messages/m_1/decision-trace")
