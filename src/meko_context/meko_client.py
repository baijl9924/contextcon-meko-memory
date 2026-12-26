"""Pluggable Meko Cloud / local-binary MCP & REST client adapter.

Targets the exact Meko Streamable HTTP MCP endpoint (``/mcp``) and REST API
(``/api/v1``) documented at https://api.mekodata.ai/openapi.json and
https://github.com/yugabyte/meko/blob/main/src/meko/docs/api.md.

When ``MEKO_API_KEY`` is unset (or ``MEKO_BACKEND=local``), ``create_memory_backend``
returns ``LocalMekoStore`` with zero configuration required.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from .store import LocalMekoStore

DEFAULT_MCP_URL = "https://mcp.mekodata.ai/mcp"
DEFAULT_API_URL = "https://api.mekodata.ai/api/v1"
DEFAULT_USER_AGENT = "contextcon-meko-memory/0.1.0"

TransportFn = Callable[[str, str, dict[str, str], bytes | None], tuple[int, dict[str, str], bytes]]


def _default_http_transport(
    method: str,
    url: str,
    headers: dict[str, str],
    body: bytes | None,
) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return int(resp.status), resp_headers, resp.read()
    except urllib.error.HTTPError as exc:
        resp_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return int(exc.code), resp_headers, exc.read()


@dataclass(frozen=True)
class MekoConfig:
    """Environment-driven Meko connection configuration."""

    backend: str = "local"
    mcp_url: str = DEFAULT_MCP_URL
    api_url: str = DEFAULT_API_URL
    api_key: str = ""
    datapack_id: str = ""
    local_db_path: str = ":memory:"
    user_agent: str = DEFAULT_USER_AGENT

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> MekoConfig:
        source = os.environ if env is None else env
        api_key = source.get("MEKO_API_KEY", "").strip()
        backend = source.get("MEKO_BACKEND", "").strip().lower()
        if not backend:
            backend = "mcp" if api_key else "local"
        return cls(
            backend=backend,
            mcp_url=source.get("MEKO_MCP_URL", DEFAULT_MCP_URL).strip() or DEFAULT_MCP_URL,
            api_url=source.get("MEKO_API_URL", DEFAULT_API_URL).strip().rstrip("/") or DEFAULT_API_URL,
            api_key=api_key,
            datapack_id=source.get("MEKO_DATAPACK_ID", "").strip(),
            local_db_path=source.get("MEKO_LOCAL_DB", ":memory:").strip() or ":memory:",
            user_agent=source.get("MEKO_USER_AGENT", DEFAULT_USER_AGENT).strip() or DEFAULT_USER_AGENT,
        )

    def redact(self) -> dict[str, str]:
        """Return safe config dictionary with API key masked."""
        return {
            "backend": self.backend,
            "mcp_url": self.mcp_url,
            "api_url": self.api_url,
            "datapack_id": self.datapack_id or "(default)",
            "api_key": "configured" if self.api_key else "not_set",
            "local_db_path": self.local_db_path,
        }


class MekoAPIError(RuntimeError):
    """Raised when Meko MCP or REST returns a non-success response."""

    def __init__(self, message: str, status_code: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class MekoMCPClient:
    """Stateless Streamable HTTP JSON-RPC 2.0 client for Meko's ``/mcp`` server."""

    def __init__(
        self,
        config: MekoConfig,
        transport: TransportFn | None = None,
    ) -> None:
        self.config = config
        self._transport = transport or _default_http_transport
        self._req_id = 0

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": self.config.user_agent,
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def build_tool_request(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Construct the JSON-RPC 2.0 ``tools/call`` envelope."""
        self._req_id += 1
        args = dict(arguments)
        if self.config.datapack_id and "datapack_id" not in args:
            args["datapack_id"] = self.config.datapack_id
        return {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": args,
            },
        }

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Invoke a Meko MCP tool and parse its JSON text / structuredContent reply."""
        envelope = self.build_tool_request(tool_name, arguments or {})
        body = json.dumps(envelope).encode("utf-8")
        status, _resp_headers, raw = self._transport("POST", self.config.mcp_url, self._headers(), body)
        if status >= 400:
            raise MekoAPIError(
                f"Meko MCP {tool_name} failed with HTTP {status}",
                status_code=status,
                payload=raw.decode("utf-8", errors="replace")[:400],
            )
        decoded = json.loads(raw.decode("utf-8"))
        if "error" in decoded:
            raise MekoAPIError(f"Meko MCP JSON-RPC error: {decoded['error']}", status_code=status, payload=decoded)
        result = decoded.get("result", {})
        if result.get("isError"):
            raise MekoAPIError(f"Meko MCP tool {tool_name} returned error", status_code=status, payload=result)
        structured = result.get("structuredContent", {})
        if isinstance(structured, dict) and isinstance(structured.get("result"), str):
            try:
                return json.loads(structured["result"])
            except json.JSONDecodeError:
                return {"raw": structured["result"]}
        content = result.get("content", [])
        if content and isinstance(content[0], dict) and isinstance(content[0].get("text"), str):
            try:
                return json.loads(content[0]["text"])
            except json.JSONDecodeError:
                return {"raw": content[0]["text"]}
        return result

    def datapack_create(self, name: str, description: str = "") -> dict[str, Any]:
        return self.call_tool("datapack_create", {"name": name, "description": description})

    def datapack_describe(self, datapack_id: str | None = None) -> dict[str, Any]:
        args = {"datapack_id": datapack_id} if datapack_id else {}
        return self.call_tool("datapack_describe", args)

    def context_search(
        self,
        query: str,
        *,
        conversation_id: str,
        agent_id: str = "meko_agent",
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "query": query,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
        }
        if filters:
            args["filters"] = filters
        return self.call_tool("context_search", args)

    def memory_add(
        self,
        *,
        messages: list[dict[str, str]] | str,
        agent_id: str,
        conversation_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {"messages": messages, "agent_id": agent_id}
        if conversation_id:
            args["conversation_id"] = conversation_id
        if metadata:
            args["metadata"] = metadata
        return self.call_tool("memory_add", args)

    def memory_search(
        self,
        query: str,
        *,
        conversation_id: str = "",
        agent_id: str = "meko_agent",
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "query": query,
            "conversation_id": conversation_id,
            "agent_id": agent_id,
        }
        if filters:
            args["filters"] = filters
        return self.call_tool("memory_search", args)

    def memory_promote(self, memory_ids: list[str]) -> dict[str, Any]:
        return self.call_tool("memory_promote", {"memory_ids": memory_ids})

    def knowledgebase_search(self, query: str, *, conversation_id: str = "", limit: int = 5) -> dict[str, Any]:
        return self.call_tool(
            "knowledgebase_search",
            {"query": query, "conversation_id": conversation_id, "limit": limit},
        )

    def conversation_create(self, *, agent_id: str, title: str, session_id: str | None = None) -> dict[str, Any]:
        args: dict[str, Any] = {"agent_id": agent_id, "title": title}
        if session_id:
            args["session_id"] = session_id
        return self.call_tool("conversation_create", args)

    def conversation_add_message(
        self,
        *,
        conversation_id: str,
        agent_id: str,
        role: str,
        content: str,
    ) -> dict[str, Any]:
        return self.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "role": role,
                "content": content,
            },
        )

    def artifact_put(self, *, filename: str, content_bytes: bytes, content_type: str = "application/json") -> dict[str, Any]:
        return self.call_tool(
            "artifact_put",
            {
                "filename": filename,
                "content_type": content_type,
                "content_base64": base64.b64encode(content_bytes).decode("ascii"),
            },
        )

    def track_token_usage(
        self,
        *,
        conversation_id: str,
        name: str,
        input_tokens: int,
        output_tokens: int,
        model: str = "deterministic-pipeline-v1",
        message_id: str | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {
            "conversation_id": conversation_id,
            "name": name,
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
            "total_tokens": int(input_tokens) + int(output_tokens),
            "model": model,
        }
        if message_id:
            args["message_id"] = message_id
        return self.call_tool("track_token_usage", args)


class MekoRESTClient:
    """Client for Meko's REST API (``https://api.mekodata.ai/api/v1`` or local binary)."""

    def __init__(
        self,
        config: MekoConfig,
        transport: TransportFn | None = None,
    ) -> None:
        self.config = config
        self._transport = transport or _default_http_transport

    def _headers(self, auth: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": self.config.user_agent,
        }
        if auth and self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None, auth: bool = True) -> Any:
        url = f"{self.config.api_url}/{path.lstrip('/')}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        status, _headers, raw = self._transport(method, url, self._headers(auth=auth), body)
        if status >= 400:
            raise MekoAPIError(
                f"Meko REST {method} {path} failed with HTTP {status}",
                status_code=status,
                payload=raw.decode("utf-8", errors="replace")[:400],
            )
        return json.loads(raw.decode("utf-8")) if raw else {}

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", auth=False)

    def list_datapacks(self) -> Any:
        return self._request("GET", "/datapacks")

    def create_datapack(self, name: str, description: str = "") -> dict[str, Any]:
        return self._request("POST", "/datapacks", {"name": name, "description": description})

    def get_token_savings(self, datapack_id: str | None = None) -> dict[str, Any]:
        dp = datapack_id or self.config.datapack_id
        if not dp:
            raise ValueError("datapack_id required for get_token_savings")
        return self._request("GET", f"/datapacks/{dp}/token-savings")

    def get_decision_trace(self, datapack_id: str, conversation_id: str, message_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/datapacks/{datapack_id}/conversations/{conversation_id}/messages/{message_id}/decision-trace",
        )

    def promote_memories(self, memory_ids: list[str]) -> dict[str, Any]:
        return self._request("POST", "/promote-memories", {"memory_ids": memory_ids})


def create_memory_backend(
    config: MekoConfig | None = None,
    *,
    datapack_id: str = "dp_incidentops_default",
    transport: TransportFn | None = None,
) -> LocalMekoStore | MekoMCPClient:
    """Instantiate the configured backend (local SQLite default, MCP when configured)."""
    cfg = config or MekoConfig.from_env()
    if cfg.backend == "mcp":
        if not cfg.api_key:
            raise ValueError("MEKO_API_KEY is required when MEKO_BACKEND=mcp")
        return MekoMCPClient(cfg, transport=transport)
    return LocalMekoStore(db_path=Path(cfg.local_db_path) if cfg.local_db_path != ":memory:" else ":memory:", datapack_id=datapack_id)
