"""Agents + settlement orchestration for SignOff.

Two agents and one human:
  ExpertAgent  - proposes payment terms, attests sessions with an evidence hash
  ClinicAgent  - commits on-chain terms, creates the HSP order and payment mandate
  Human        - one wallet signature per settled session (clinical sign-off == payment approval)
"""
from __future__ import annotations

import asyncio
import hashlib
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from eth_account import Account
from eth_account.messages import encode_typed_data

from .chain import RevertError, b32, get_ledger
from .config import SETTINGS
from .hsp_client import HSPClient, HSPError

TERMS_LABEL = "kinelo-clinic-terms-2026-11"
TERMS_TTL_DAYS = 30


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SessionRecord:
    label: str
    expert_ref: str
    performed_at: int
    record_hash: str
    evidence_hash: str = ""
    status: str = "scheduled"      # scheduled -> attested -> settled
    amount_raw: int = 0
    flow_id: str = ""
    payment_request_id: str = ""
    payment_tx: str = ""
    attest_tx: str = ""
    settle_tx: str = ""
    hsp_status: str = ""
    trail: list[dict] = field(default_factory=list)


@dataclass
class SignOffState:
    rate_raw: int = 0
    terms_open: bool = False
    terms_tx: str = ""
    valid_until: int = 0
    sessions: dict[str, SessionRecord] = field(default_factory=dict)
    events: list[dict] = field(default_factory=list)


class SignOffService:
    def __init__(self) -> None:
        self.ledger = get_ledger()
        self.state = SignOffState()
        self.hsp: HSPClient | None = None
        self.chain_config: dict | None = None
        self._lock = asyncio.Lock()

    # -- helpers -----------------------------------------------------------
    def _event(self, actor: str, action: str, status: str, detail: str = "", **extra: Any) -> dict:
        ev = {
            "at": now().isoformat(timespec="seconds"),
            "actor": actor,
            "action": action,
            "status": status,
            "detail": detail,
            **extra,
        }
        self.state.events.append(ev)
        self.state.events[:] = self.state.events[-200:]
        return ev

    async def hsp_client(self) -> HSPClient:
        if self.hsp is None:
            if SETTINGS.hsp_mcp_url.startswith("asgi://"):
                # in-process mock: same client code, no network, no allowlist needed
                import httpx

                from .mock_hsp import app as mock_app

                transport = httpx.ASGITransport(app=mock_app)
                client = httpx.AsyncClient(transport=transport, base_url="http://mock")
                self.hsp = HSPClient("http://mock/", client=client)
            else:
                self.hsp = HSPClient(SETTINGS.hsp_mcp_url)
            tools = await self.hsp.verify()
            self._event("system", "hsp.connect", "ok", f"{len(tools)} tools available")
            self.chain_config = await self.hsp.call_tool("get_chain_config", {})
            self._event(
                "system",
                "hsp.chain_config",
                "ok",
                f"{self.chain_config.get('network')} · "
                + ", ".join(f"{t['symbol']}({t['payment_protocol']})" for t in self.chain_config.get("tokens", [])),
            )
        return self.hsp

    def _token(self) -> dict:
        assert self.chain_config
        return self.chain_config["tokens"][0]

    # -- agent actions -----------------------------------------------------
    async def open_terms(self, rate_usd: float, days: int = TERMS_TTL_DAYS) -> dict:
        async with self._lock:
            rate_raw = int(round(rate_usd * 10**6))
            start = int(time.time()) - 60
            end = int(time.time()) + days * 86_400
            tx = self.ledger.open_terms(TERMS_LABEL, rate_raw, start, end)
            self.state.rate_raw = rate_raw
            self.state.terms_open = True
            self.state.terms_tx = tx
            self.state.valid_until = end
            self._event(
                "clinic-agent",
                "terms.open",
                "ok",
                f"per-session cap {rate_usd:.2f} USDC · valid {days}d",
                tx=tx,
            )
            return {"tx": tx, "explorer": self.ledger.state().tx_url(tx), "rate_raw": rate_raw}

    async def attest(self, session_label: str, expert_ref: str = "Dr. Kim (expert network)") -> dict:
        async with self._lock:
            rec = self.state.sessions.get(session_label) or SessionRecord(
                label=session_label,
                expert_ref=expert_ref,
                performed_at=int(time.time()),
                record_hash="",
            )
            if rec.status != "scheduled":
                raise ValueError(f"session {session_label} is already {rec.status}")
            if not self.state.terms_open:
                raise ValueError("open terms before attesting a session")

            record_hash = hashlib.sha256(
                f"{session_label}|{rec.expert_ref}|{rec.performed_at}|session-note".encode()
            ).digest()
            rec.record_hash = "0x" + record_hash.hex()
            tx, evidence = self.ledger.attest(session_label, TERMS_LABEL, record_hash, rec.performed_at)
            rec.evidence_hash = evidence
            rec.attest_tx = tx
            rec.status = "attested"
            self.state.sessions[session_label] = rec
            self._event(
                "expert-agent",
                "session.attest",
                "ok",
                f"{session_label} · evidence {evidence[:12]}… (hash only, no patient data)",
                tx=tx,
            )
            return {"tx": tx, "explorer": self.ledger.state().tx_url(tx), "evidence_hash": evidence}

    def _cart_mandate(self, rec: SessionRecord, amount_usd: float) -> dict:
        token = self._token()
        chain_id = int(str(self.chain_config["network"]).split(":")[-1])
        return {
            "amount": {"currency": "USD", "value": f"{amount_usd:.2f}"},
            "contents": {
                "id": f"kinelo-{rec.label}",
                "cart_expiry": iso(now() + timedelta(hours=2)),
                "payment_request": {
                    "method_data": [
                        {
                            "supported_methods": ["https://www.x402.org/"],
                            "data": {
                                "x402Version": 2,
                                "network": self.chain_config["network"],
                                "chain_id": chain_id,
                                "token": token["address"],
                                "decimals": token["decimals"],
                            },
                        }
                    ],
                    "details": {
                        "items": [
                            {
                                "name": "Verified rehabilitation session",
                                "session_id": rec.label,
                                "evidence_hash": rec.evidence_hash,
                                "expert": rec.expert_ref,
                            }
                        ],
                        "total_usd": round(amount_usd, 2),
                    },
                },
            },
        }

    def _sign_eip712(self, eip712: dict) -> str:
        key = self.ledger.clinic_key
        if not key:
            raise RuntimeError("no clinic signing key configured (CLINIC_KEY)")
        types = {k: [{"name": f["name"], "type": f["type"]} for f in v] for k, v in eip712["types"].items()}
        message = {
            "types": types,
            "primaryType": eip712["primaryType"],
            "domain": eip712["domain"],
            "message": eip712["message"],
        }
        signable = encode_typed_data(full_message=message)
        signed = Account.sign_message(signable, private_key=key)
        return signed.signature.to_0x_hex()

    async def pay(self, session_label: str, poll_rounds: int = 8) -> dict:
        async with self._lock:
            rec = self.state.sessions.get(session_label)
            if rec is None or rec.status != "attested":
                raise ValueError("session must be attested before payment (contract enforces the same)")
            if rec.status == "settled":
                raise ValueError("session already settled")

            client = await self.hsp_client()
            terms = self.ledger.get_terms(TERMS_LABEL)
            amount_usd = terms["rate_raw"] / 10**6
            pay_to = terms["payee"]
            payer = self.ledger.state().clinic

            order = await client.call_tool(
                "create_order",
                {
                    "merchant_name": SETTINGS.merchant_name,
                    "pay_to": pay_to,
                    "cart_mandate": self._cart_mandate(rec, amount_usd),
                },
            )
            rec.flow_id = order["flow_id"]
            rec.payment_request_id = order["payment_request_id"]
            rec.trail.append({"step": "create_order", "status": "ok", "flow_id": rec.flow_id})
            self._event("clinic-agent", "hsp.create_order", "ok", f"{rec.label} · {amount_usd:.2f} USD", flow=rec.flow_id)

            protocol = self._token()["payment_protocol"]
            prep = await client.call_tool(
                "prepare_payment", {"flow_id": rec.flow_id, "payer": payer, "protocol": protocol}
            )
            rec.trail.append(
                {"step": "prepare_payment", "status": "ok", "token_total_raw": prep["token_total_raw"]}
            )
            self._event(
                "clinic-agent",
                "hsp.prepare_payment",
                "ok",
                f"quote locked · {prep['token_total_raw']} raw units · expires {prep['quote_expires_at']}",
            )

            signature = self._sign_eip712(prep["eip712"])
            rec.trail.append({"step": "wallet_signature", "status": "ok", "signature": signature[:18] + "…"})
            self._event(
                "human",
                "wallet.sign",
                "ok",
                f"{SETTINGS.demo_operator} signed: clinical sign-off + payment approval (EIP-712 {prep['eip712']['primaryType']})",
            )

            finalized = await client.call_tool(
                "finalize_payment",
                {
                    "signature": signature,
                    "payment_payload": prep["payment_payload"],
                    "payment_mandate_contents": prep["payment_mandate_contents"],
                    "cart_hash": prep["cart_hash"],
                },
            )
            rec.trail.append({"step": "finalize_payment", "status": "ok"})
            self._event("payment-agent", "hsp.finalize_payment", "ok", "payment mandate built")

            submitted = await client.call_tool(
                "submit_payment", {"payment_mandate_json": finalized["payment_mandate_json"]}
            )
            rec.payment_tx = submitted.get("tx_signature", "")
            rec.trail.append({"step": "submit_payment", "status": submitted["status"]})
            self._event(
                "payment-agent",
                "hsp.submit_payment",
                submitted["status"],
                f"gateway accepted · tx {rec.payment_tx[:14]}…",
            )

            status = submitted["status"]
            for round_no in range(poll_rounds):
                q = await client.call_tool(
                    "query_payment",
                    {"flow_id": rec.flow_id, "expected_merchant_name": SETTINGS.merchant_name},
                )
                status = q["status"]
                rec.hsp_status = status
                self._event(
                    "payment-agent",
                    "hsp.query_payment",
                    status,
                    f"round {round_no + 1} · attribution={q.get('attribution_verified')}",
                )
                if status in ("payment-finalized", "payment-failed"):
                    break
                await asyncio.sleep(0 if SETTINGS.hsp_mode == "mock" else 15)

            if status != "payment-finalized":
                rec.trail.append({"step": "query_payment", "status": status})
                note = (
                    "on-chain with half the required confirmations, not final yet — "
                    "settlement is not recorded on the ledger until payment-finalized"
                    if status == "payment-safe"
                    else "payment not finalized yet — do not record settlement on chain"
                )
                return {"status": status, "settled": False, "message": note}

            settle_tx = self.ledger.record_settlement(
                rec.label, rec.payment_request_id, int(prep["token_total_raw"]), rec.payment_tx
            )
            rec.settle_tx = settle_tx
            rec.amount_raw = int(prep["token_total_raw"])
            rec.status = "settled"
            rec.trail.append({"step": "record_settlement", "status": "ok", "tx": settle_tx})
            self._event(
                "payment-agent",
                "chain.record_settlement",
                "ok",
                f"{rec.label} settled · receipt on HSK Chain",
                tx=settle_tx,
            )
            return {
                "status": "settled",
                "settled": True,
                "amount_raw": rec.amount_raw,
                "payment_tx": rec.payment_tx,
                "settle_tx": settle_tx,
                "explorer": self.ledger.state().tx_url(settle_tx),
            }

    # -- guardrail demonstrations -----------------------------------------
    async def negative(self, case: str) -> dict:
        """Try to break the contract on purpose; the revert reason is the evidence."""
        terms = self.ledger.get_terms(TERMS_LABEL)
        rec = next((s for s in self.state.sessions.values() if s.status == "settled"), None)
        try:
            if case == "over_rate":
                label = f"DEMO-OVER-{int(time.time())}"
                tx, _ = self.ledger.attest(label, TERMS_LABEL, b32("demo"), int(time.time()))
                self.ledger.record_settlement(label, "demo-over", terms["rate_raw"] + 1, "0x" + "11" * 32)
            elif case == "duplicate":
                if not rec:
                    raise ValueError("settle a session first, then try a duplicate settlement")
                self.ledger.record_settlement(rec.label, rec.payment_request_id, rec.amount_raw, rec.payment_tx)
            elif case == "no_evidence":
                self.ledger.record_settlement(f"DEMO-NOEV-{int(time.time())}", "demo-noev", 1, "0x" + "22" * 32)
            else:
                raise ValueError(f"unknown case {case}")
        except RevertError as exc:
            self._event("judge", f"guardrail.{case}", "blocked", str(exc))
            return {"case": case, "blocked": True, "reason": str(exc)}
        self._event("judge", f"guardrail.{case}", "unexpected", "transaction succeeded")
        return {"case": case, "blocked": False, "reason": "transaction succeeded (unexpected)"}

    # -- views -------------------------------------------------------------
    def snapshot(self) -> dict:
        st = self.ledger.state()
        terms = self.ledger.get_terms(TERMS_LABEL) if self.state.terms_open else None
        sessions = []
        for rec in self.state.sessions.values():
            onchain = self.ledger.get_session(rec.label) or {}
            sessions.append(
                {
                    "label": rec.label,
                    "expert": rec.expert_ref,
                    "status": rec.status,
                    "evidence_hash": rec.evidence_hash,
                    "amount_usd": rec.amount_raw / 10**6 if rec.amount_raw else (self.state.rate_raw / 10**6),
                    "flow_id": rec.flow_id,
                    "payment_request_id": rec.payment_request_id,
                    "hsp_status": rec.hsp_status,
                    "payment_tx": rec.payment_tx,
                    "attest_tx": rec.attest_tx,
                    "settle_tx": rec.settle_tx,
                    "onchain": onchain,
                    "trail": rec.trail,
                }
            )
        return {
            "chain": {
                "kind": st.kind,
                "chain_id": st.chain_id,
                "ledger": st.address,
                "clinic": st.clinic,
                "expert": st.expert,
                "explorer": st.explorer_base,
            },
            "hsp": {
                "mode": SETTINGS.hsp_mode,
                "url": SETTINGS.hsp_mcp_url,
                "merchant_name": SETTINGS.merchant_name,
                "network": (self.chain_config or {}).get("network"),
            },
            "terms": {
                "open": self.state.terms_open,
                "rate_usd": (terms["rate_raw"] / 10**6) if terms else self.state.rate_raw / 10**6,
                "valid_until": terms["valid_until"] if terms else 0,
                "tx": self.state.terms_tx,
            },
            "sessions": sessions,
            "events": self.state.events[-60:],
        }


SERVICE: SignOffService | None = None


def get_service() -> SignOffService:
    global SERVICE
    if SERVICE is None:
        SERVICE = SignOffService()
    return SERVICE
