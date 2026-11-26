"""Minimal MCP client (Streamable HTTP) for HSP Agentic Payment.

Works against the real QA endpoint (https://mcp-qa.hashkeymerchant.com/) once the
egress IP is allowlisted, and against the local mock (signoff.mock_hsp) for
development without network access.
"""
from __future__ import annotations

import json
from typing import Any

import httpx

PROTOCOL_VERSION = "2025-06-18"


class HSPError(RuntimeError):
    pass


def _extract_sse(text: str) -> list[dict]:
    """Parse `data: {...}` lines out of an SSE body."""
    out: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            out.append(json.loads(payload))
        except json.JSONDecodeError:
            continue
    return out


class HSPClient:
    def __init__(self, url: str, client: httpx.AsyncClient | None = None, timeout: float = 45.0):
        self.url = url
        self._client = client or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
        self._owns_client = client is None
        self._next_id = 0
        self.session_id: str | None = None
        self.server_info: dict | None = None

    # -- transport ---------------------------------------------------------
    def _headers(self) -> dict:
        h = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    async def _post(self, payload: dict) -> tuple[dict | None, httpx.Response]:
        resp = await self._client.post(self.url, json=payload, headers=self._headers())
        if resp.status_code == 403:
            raise HSPError(
                "403 from HSP MCP: this egress IP is not on the QA allowlist "
                "(send your public IP to HSP Operations, see docs/hsp-allowlist-request.md)"
            )
        if resp.status_code >= 400:
            raise HSPError(f"HSP MCP HTTP {resp.status_code}: {resp.text[:300]}")
        sid = resp.headers.get("mcp-session-id")
        if sid:
            self.session_id = sid
        if not resp.content:
            return None, resp
        ctype = resp.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            msgs = _extract_sse(resp.text)
            for m in msgs:
                if "id" in m and ("result" in m or "error" in m):
                    return m, resp
            return (msgs[-1] if msgs else None), resp
        try:
            return resp.json(), resp
        except json.JSONDecodeError:
            return None, resp

    async def _rpc(self, method: str, params: dict | None = None) -> Any:
        self._next_id += 1
        request_id = self._next_id
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
        msg, _ = await self._post(payload)
        if msg is None:
            raise HSPError(f"empty response for {method}")
        if "error" in msg:
            err = msg["error"]
            raise HSPError(f"{method} failed: {err.get('message', err)}")
        return msg.get("result")

    # -- MCP surface -------------------------------------------------------
    async def initialize(self) -> dict:
        result = await self._rpc(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "clientInfo": {"name": "signoff", "version": "0.1.0"},
            },
        )
        self.server_info = result or {}
        # notification, no id, no response body expected
        note = {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        try:
            await self._client.post(self.url, json=note, headers=self._headers())
        except httpx.HTTPError:
            pass
        return result or {}

    async def list_tools(self) -> list[str]:
        result = await self._rpc("tools/list", {})
        tools = (result or {}).get("tools", [])
        return [t.get("name", "") for t in tools]

    async def call_tool(self, name: str, arguments: dict) -> dict:
        result = await self._rpc("tools/call", {"name": name, "arguments": arguments})
        if result is None:
            raise HSPError(f"{name} returned no result")
        if result.get("isError"):
            raise HSPError(f"{name} tool error: {result.get('content')}")
        # MCP returns content blocks; HSP tools answer with structured JSON in text.
        if "structuredContent" in result:
            return result["structuredContent"]
        for block in result.get("content", []):
            if block.get("type") == "text":
                try:
                    return json.loads(block["text"])
                except (json.JSONDecodeError, KeyError):
                    return {"raw": block.get("text")}
        return result

    # -- required precondition --------------------------------------------
    async def verify(self) -> list[str]:
        await self.initialize()
        names = await self.list_tools()
        required = {
            "get_chain_config",
            "create_order",
            "get_order",
            "prepare_payment",
            "finalize_payment",
            "estimate_fee",
            "submit_payment",
            "query_payment",
        }
        missing = required - set(names)
        if missing:
            raise HSPError(f"HSP MCP is missing required tools: {sorted(missing)}")
        return names

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
