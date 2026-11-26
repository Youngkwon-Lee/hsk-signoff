"""In-process mock of the HSP Agentic Payment MCP server.

Purpose: develop and demo SignOff before/without the QA IP allowlist. It mirrors
the documented tool surface and status machine so the client code is identical
when HSP_MODE=live. It is NOT an HSP endpoint: responses are simulated, no funds
move, and no transaction is broadcast.

Run standalone:  uvicorn signoff.mock_hsp:app --port 8787
Then:            HSP_MODE=live HSP_MCP_URL=http://127.0.0.1:8787/ uvicorn signoff.app:app
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="HSP Agentic Payment (mock)")

USDC_SEPOLIA = "0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238"
CHAIN_ID = 11155111
QUOTE_TTL = 300  # seconds, matches the live 5-minute quote

TOOLS = [
    {
        "name": "get_chain_config",
        "description": "Supported payment networks/tokens/protocols for this environment.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_order",
        "description": "Create a cart mandate and a checkout flow.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "merchant_name": {"type": "string"},
                "pay_to": {"type": "string"},
                "cart_mandate": {"type": "object"},
            },
            "required": ["merchant_name", "pay_to", "cart_mandate"],
        },
    },
    {
        "name": "get_order",
        "description": "Read a flow by flow_id.",
        "inputSchema": {"type": "object", "properties": {"flow_id": {"type": "string"}}},
    },
    {
        "name": "prepare_payment",
        "description": "Lock a quote and return the EIP-712 payload to sign.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "flow_id": {"type": "string"},
                "payer": {"type": "string"},
                "protocol": {"type": "string"},
            },
            "required": ["flow_id", "payer", "protocol"],
        },
    },
    {
        "name": "finalize_payment",
        "description": "Attach the wallet signature and build the payment mandate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "signature": {"type": "string"},
                "payment_payload": {"type": "object"},
                "payment_mandate_contents": {"type": "object"},
                "cart_hash": {"type": "string"},
            },
            "required": ["signature", "payment_payload", "payment_mandate_contents", "cart_hash"],
        },
    },
    {
        "name": "estimate_fee",
        "description": "Estimate network fee for a flow.",
        "inputSchema": {"type": "object", "properties": {"flow_id": {"type": "string"}}},
    },
    {
        "name": "submit_payment",
        "description": "Submit the finalized payment mandate to the Gateway.",
        "inputSchema": {"type": "object", "properties": {"payment_mandate_json": {"type": "object"}}},
    },
    {
        "name": "query_payment",
        "description": "Poll payment status by flow_id or payment_request_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "flow_id": {"type": "string"},
                "payment_request_id": {"type": "string"},
                "expected_merchant_name": {"type": "string"},
            },
        },
    },
]

FLOWS: dict[str, dict] = {}
STATUS_PATH = [
    "payment-submitted",
    "payment-verified",
    "payment-processing",
    "payment-included",
    "payment-safe",
    "payment-finalized",
]


def _hex32(*parts: str) -> str:
    h = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return "0x" + h


def _id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def _err(req_id: Any, message: str, code: int = -32602) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})


def _ok(req_id: Any, result: dict) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(result)}]}}
    )


def _find_flow(flow_id: str | None, payment_request_id: str | None) -> dict | None:
    if flow_id and flow_id in FLOWS:
        return FLOWS[flow_id]
    for f in FLOWS.values():
        if payment_request_id and f["payment_request_id"] == payment_request_id:
            return f
    return None


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "mode": "mock"}


@app.post("/")
async def rpc(request: Request):
    body = await request.json()
    req_id = body.get("id")
    method = body.get("method")
    params = body.get("params", {})

    if method == "initialize":
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "hsp-agentic-payment-mock", "version": "0.1.0"},
                },
            }
        )
    if method == "notifications/initialized":
        return JSONResponse({}, status_code=202)
    if method == "tools/list":
        return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
    if method != "tools/call":
        return _err(req_id, f"unknown method {method}", -32601)

    name = params.get("name")
    args = params.get("arguments", {})

    if name == "get_chain_config":
        return _ok(
            req_id,
            {
                "network": f"eip155:{CHAIN_ID}",
                "network_name": "ethereum-sepolia",
                "chain_id": CHAIN_ID,
                "tokens": [
                    {
                        "symbol": "USDC",
                        "address": USDC_SEPOLIA,
                        "decimals": 6,
                        "payment_protocol": "eip3009",
                    }
                ],
            },
        )

    if name == "create_order":
        merchant = args.get("merchant_name")
        pay_to = args.get("pay_to", "")
        cart = args.get("cart_mandate") or {}
        if not merchant:
            return _err(req_id, "merchant_name is required")
        if not (pay_to.startswith("0x") and len(pay_to) == 42):
            return _err(req_id, "pay_to must be a 42-character EVM address")
        contents = cart.get("contents") or {}
        if not contents.get("id"):
            return _err(req_id, "cart_mandate.contents.id is required")
        if not contents.get("cart_expiry"):
            return _err(req_id, "cart_mandate.contents.cart_expiry is required (RFC3339)")
        pr = contents.get("payment_request") or {}
        methods = pr.get("method_data") or []
        if not methods:
            return _err(req_id, "cart_mandate.contents.payment_request.method_data[] is required")
        for m in methods:
            if "https://www.x402.org/" not in (m.get("supported_methods") or []):
                return _err(req_id, "method_data.supported_methods must be ['https://www.x402.org/']")
            data = m.get("data") or {}
            if data.get("x402Version") != 2:
                return _err(req_id, "method_data.data.x402Version must be 2")
            data["pay_to"] = pay_to
        details = pr.get("details") or {}
        amount_usd = details.get("total_usd")
        if amount_usd is None:
            return _err(req_id, "details.total_usd is required in this mock")
        if amount_usd <= 0:
            return _err(req_id, "details.total_usd must be positive")
        if (cart.get("amount") or {}).get("currency") not in ("USD", None):
            return _err(req_id, "cart amount.currency must be USD")

        flow_id = _id("flow")
        FLOWS[flow_id] = {
            "flow_id": flow_id,
            "payment_request_id": _id("pr"),
            "merchant_name": merchant,
            "pay_to": pay_to,
            "amount_usd": float(amount_usd),
            "network": f"eip155:{CHAIN_ID}",
            "token": USDC_SEPOLIA,
            "decimals": 6,
            "prepared": None,
            "submitted": False,
            "polls": 0,
            "created": time.time(),
        }
        return _ok(
            req_id,
            {
                "flow_id": flow_id,
                "payment_request_id": FLOWS[flow_id]["payment_request_id"],
                "payment_url": f"mock://checkout/{flow_id}",
                "status": "created",
            },
        )

    if name == "get_order":
        flow = _find_flow(args.get("flow_id"), args.get("payment_request_id"))
        if not flow:
            return _err(req_id, "order not found", -32001)
        return _ok(
            req_id,
            {
                "flow_id": flow["flow_id"],
                "payment_request_id": flow["payment_request_id"],
                "merchant_name": flow["merchant_name"],
                "pay_to": flow["pay_to"],
                "amount_usd": flow["amount_usd"],
                "status": "submitted" if flow["submitted"] else "created",
            },
        )

    if name == "estimate_fee":
        flow = _find_flow(args.get("flow_id"), None)
        if not flow:
            return _err(req_id, "order not found", -32001)
        return _ok(req_id, {"gas_fee_advanced": True, "gas_fee_usd": 0.0, "currency": "USD"})

    if name == "prepare_payment":
        flow = _find_flow(args.get("flow_id"), None)
        if not flow:
            return _err(req_id, "order not found", -32001)
        payer = args.get("payer", "")
        if not (payer.startswith("0x") and len(payer) == 42):
            return _err(req_id, "payer must be a 42-character EVM address")
        protocol = args.get("protocol", "eip3009")
        if protocol not in ("eip3009", "permit2"):
            return _err(req_id, "protocol must be eip3009 or permit2")
        raw = int(round(flow["amount_usd"] * 10**flow["decimals"]))
        now = int(time.time())
        nonce = _hex32(flow["flow_id"], "nonce")
        eip712 = {
            "domain": {
                "name": "USDC",
                "version": "2",
                "chainId": CHAIN_ID,
                "verifyingContract": flow["token"],
            },
            "types": {
                "TransferWithAuthorization": [
                    {"name": "from", "type": "address"},
                    {"name": "to", "type": "address"},
                    {"name": "value", "type": "uint256"},
                    {"name": "validAfter", "type": "uint256"},
                    {"name": "validBefore", "type": "uint256"},
                    {"name": "nonce", "type": "bytes32"},
                ]
            },
            "primaryType": "TransferWithAuthorization",
            "message": {
                "from": payer,
                "to": flow["pay_to"],
                "value": raw,
                "validAfter": now - 60,
                "validBefore": now + QUOTE_TTL,
                "nonce": nonce,
            },
        }
        cart_hash = _hex32(flow["flow_id"], "cart", str(raw))
        flow["prepared"] = {
            "eip712": eip712,
            "payer": payer,
            "token_total_raw": raw,
            "quote_expires_at": now + QUOTE_TTL,
            "cart_hash": cart_hash,
            "payment_payload": {"payload": {"signature": "", "x402Version": 2}},
        }
        return _ok(
            req_id,
            {
                "eip712": eip712,
                "cart_hash": cart_hash,
                "token_total_raw": str(raw),
                "quote_expires_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + QUOTE_TTL)),
                "pay_to": flow["pay_to"],
                "payer": payer,
                "payment_request_id": flow["payment_request_id"],
                "payment_payload": flow["prepared"]["payment_payload"],
                "payment_mandate_contents": {
                    "flow_id": flow["flow_id"],
                    "cart_hash": cart_hash,
                    "token_total_raw": str(raw),
                    "pay_to": flow["pay_to"],
                    "payer": payer,
                },
            },
        )

    if name == "finalize_payment":
        flow = None
        for f in FLOWS.values():
            if f["prepared"] and f["prepared"]["cart_hash"] == args.get("cart_hash"):
                flow = f
                break
        if not flow:
            return _err(req_id, "no prepared quote matches cart_hash", -32001)
        if time.time() > flow["prepared"]["quote_expires_at"]:
            return _err(req_id, "quote expired (30043); call prepare_payment again", 30043)
        sig = args.get("signature", "")
        if not (sig.startswith("0x") and len(sig) == 132):
            return _err(req_id, "signature must be a 65-byte 0x-prefixed hex string")
        mandate = {
            "payment_request_id": flow["payment_request_id"],
            "flow_id": flow["flow_id"],
            "merchant_name": flow["merchant_name"],
            "pay_to": flow["pay_to"],
            "payer": flow["prepared"]["payer"],
            "token_total_raw": flow["prepared"]["token_total_raw"],
            "cart_hash": flow["prepared"]["cart_hash"],
            "signature": sig,
            "payment_hash": _hex32(flow["flow_id"], sig[:20]),
        }
        flow["mandate"] = mandate
        return _ok(req_id, {"payment_mandate_json": mandate, "status": "finalized"})

    if name == "submit_payment":
        mandate = args.get("payment_mandate_json") or {}
        flow = _find_flow(mandate.get("flow_id"), mandate.get("payment_request_id"))
        if not flow or "mandate" not in flow:
            return _err(req_id, "unknown mandate; finalize_payment first", -32001)
        if flow["submitted"]:
            return _ok(req_id, {"status": "payment-submitted", "tx_signature": flow["tx"]})
        flow["submitted"] = True
        flow["tx"] = _hex32(flow["flow_id"], flow["mandate"]["signature"])
        flow["polls"] = 0
        return _ok(req_id, {"status": "payment-submitted", "tx_signature": flow["tx"]})

    if name == "query_payment":
        flow = _find_flow(args.get("flow_id"), args.get("payment_request_id"))
        if not flow:
            return _err(req_id, "unknown flow_id or payment_request_id", -32001)
        expected = args.get("expected_merchant_name")
        attribution = bool(expected) and expected == flow["merchant_name"]
        if not flow["submitted"]:
            status = "created"
        else:
            flow["polls"] = min(flow["polls"] + 1, len(STATUS_PATH) - 1)
            status = STATUS_PATH[flow["polls"]]
        return _ok(
            req_id,
            {
                "status": status,
                "attribution_verified": attribution,
                "payment": {
                    "network": flow["network"],
                    "token_total_raw": str(flow["prepared"]["token_total_raw"]) if flow["prepared"] else "0",
                    "to_pay_address": flow["pay_to"],
                    "payer_address": flow["prepared"]["payer"] if flow["prepared"] else None,
                    "tx_signature": flow.get("tx", ""),
                    "status_reason": None,
                },
            },
        )

    return _err(req_id, f"unknown tool {name}", -32601)
