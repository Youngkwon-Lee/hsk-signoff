"""HTTP smoke test of the demo console (no network, no server process)."""
from __future__ import annotations

import asyncio
import os
import pathlib
import sys

os.environ["HSP_MODE"] = "live"
os.environ["HSP_MCP_URL"] = "asgi://mock"
os.environ.pop("LEDGER_ADDRESS", None)

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from signoff.app import app  # noqa: E402


async def main() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://app") as c:
        r = await c.get("/")
        assert r.status_code == 200 and "SignOff" in r.text
        print("GET /            200", len(r.text), "bytes")

        r = await c.get("/api/state")
        state = r.json()
        print("GET /api/state   200  sessions:", len(state["sessions"]))

        r = await c.post("/api/terms", json={"rate_usd": 45, "days": 30})
        assert r.status_code == 200, r.text
        print("POST /api/terms  200  tx:", r.json()["tx"][:12], "…")

        r = await c.post("/api/attest", json={"session_id": "SES-UI-001"})
        assert r.status_code == 200, r.text
        print("POST /api/attest 200  evidence:", r.json()["evidence_hash"][:12], "…")

        r = await c.post("/api/pay", json={"session_id": "SES-UI-001"})
        assert r.status_code == 200, r.text
        paid = r.json()
        assert paid["settled"], paid
        print("POST /api/pay    200  settled", paid["amount_raw"], "raw")

        r = await c.post("/api/negative", json={"case": "duplicate"})
        print("POST /api/negative 200", r.json())

        r = await c.get("/api/state")
        s = r.json()
        assert any(x["status"] == "settled" for x in s["sessions"])
        print("state reflects settlement ·", len(s["events"]), "audit events")
    print("\nUI + API SMOKE TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())
