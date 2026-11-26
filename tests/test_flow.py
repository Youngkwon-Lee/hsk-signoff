"""End-to-end flow test: local EVM ledger + in-process mock HSP MCP.

Run: HSP_MODE=live HSP_MCP_URL=asgi://mock CLINIC_KEY= python3 tests/test_flow.py
(The script sets the env itself, so a bare `python3 tests/test_flow.py` works.)
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import sys

os.environ.setdefault("HSP_MODE", "live")          # "live" = real MCP client code path
os.environ["HSP_MCP_URL"] = "asgi://mock"          # ...pointed at the in-process mock
os.environ.pop("LEDGER_ADDRESS", None)             # -> in-process EVM ledger

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from signoff.agents import get_service  # noqa: E402


async def main() -> None:
    svc = get_service()
    print(f"ledger: {svc.ledger.kind} {svc.ledger.address}")

    terms = await svc.open_terms(rate_usd=45, days=30)
    print("1. clinic-agent opened terms:", terms["tx"][:18], "…")

    r1 = await svc.attest("SES-2026-11-25-0900", "Dr. Kim (expert network)")
    print("2. expert-agent attested session:", r1["tx"][:18], "… evidence", r1["evidence_hash"][:12], "…")

    paid = await svc.pay("SES-2026-11-25-0900")
    assert paid["settled"], paid
    print("3. HSP payment finalized, settlement recorded:", paid["settle_tx"][:18], "…")
    print("   amount raw:", paid["amount_raw"])

    # second session, then the guardrail demonstrations
    await svc.attest("SES-2026-11-25-1100", "Dr. Park (expert network)")
    await svc.pay("SES-2026-11-25-1100")
    print("4. second session settled")

    for case in ("over_rate", "duplicate", "no_evidence"):
        res = await svc.negative(case)
        assert res["blocked"], f"{case} should have reverted: {res}"
        print(f"5. guardrail '{case}' blocked: {res['reason']}")

    snap = svc.snapshot()
    settled = [s for s in snap["sessions"] if s["status"] == "settled"]
    assert len(settled) == 2
    total = sum(s["amount_usd"] for s in settled)
    print(f"\nOK - {len(settled)} sessions settled, total {total:.2f} USDC, "
          f"{len(snap['events'])} audit events")
    onchain = settled[0]["onchain"]
    assert onchain["status"] == 2, onchain
    print("on-chain receipt:", {k: onchain[k] for k in ("status", "amount_raw", "settled_at")})


if __name__ == "__main__":
    asyncio.run(main())
