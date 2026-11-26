"""Check the HSP MCP connection the moment QA allowlisting lands.

Usage:
  HSP_MCP_URL=https://mcp-qa.hashkeymerchant.com/ python3 scripts/hsp_check.py

Prints the tool list (must contain all 8) and the chain config returned by
get_chain_config (network / token contract / decimals / payment protocol).
Exit code 1 means: do not build on this endpoint yet (403 = IP not allowlisted).
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from signoff.hsp_client import HSPClient, HSPError  # noqa: E402

URL = os.getenv("HSP_MCP_URL", "https://mcp-qa.hashkeymerchant.com/")


async def main() -> int:
    client = HSPClient(URL)
    try:
        tools = await client.verify()
        print(f"connected: {URL}")
        print(f"session: {client.session_id}")
        print(f"server: {json.dumps(client.server_info.get('serverInfo', {}))}")
        print("tools:", ", ".join(sorted(tools)))
        cfg = await client.call_tool("get_chain_config", {})
        print("\nget_chain_config:")
        print(json.dumps(cfg, indent=2))
        print("\nNext: fund the payer wallet with the token at tokens[].address on")
        print("network", cfg.get("network"), "and keep merchant_name consistent.")
        return 0
    except HSPError as exc:
        print(f"NOT READY: {exc}")
        return 1
    finally:
        await client.aclose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
