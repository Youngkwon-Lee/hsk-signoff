"""Chain layer: one interface over HSK Chain (live) and an in-process EVM (demo).

Both modes sign every transaction with an agent key, so the demo exercises exactly
the code path used on HSK Chain. In local mode two deterministic demo keys are
funded from the in-process chain's first account, and the real contract bytecode
is deployed, so guardrails genuinely revert.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from eth_account import Account
from eth_tester.exceptions import TransactionFailed
from web3 import EthereumTesterProvider, HTTPProvider, Web3
from web3.exceptions import ContractLogicError

from .config import ARTIFACT_DIR, SETTINGS

GAS_LIMIT = 400_000


def load_artifact() -> dict:
    abi_path = ARTIFACT_DIR / "SessionLedger.abi.json"
    bin_path = ARTIFACT_DIR / "SessionLedger.bin"
    if not abi_path.exists():
        raise RuntimeError("contract artifact missing - run `python3 scripts/compile.py` first")
    return {"abi": json.loads(abi_path.read_text()), "bin": bin_path.read_text()}


def b32(text: str) -> bytes:
    return Web3.keccak(text=text)


def _demo_key(seed: str) -> str:
    return Web3.keccak(text=seed).hex()


class RevertError(RuntimeError):
    """A guard in the contract refused the action (this is a feature, not a bug)."""


@dataclass
class LedgerState:
    kind: str            # "local" | "hsk"
    chain_id: int
    address: str
    clinic: str
    expert: str
    explorer_base: str

    def tx_url(self, tx_hash: str) -> str:
        if self.kind == "local":
            return f"local://{tx_hash}"
        return f"{self.explorer_base}/tx/{tx_hash}"


class Ledger:
    def __init__(self, artifact: dict | None = None):
        self.artifact = artifact or load_artifact()
        if SETTINGS.ledger_address:
            self.w3 = Web3(HTTPProvider(SETTINGS.hsk_rpc, request_kwargs={"timeout": 20}))
            if not self.w3.is_connected():
                raise RuntimeError(f"cannot reach HSK RPC {SETTINGS.hsk_rpc}")
            self.kind = "hsk"
            self.chain_id = SETTINGS.hsk_chain_id
            self.address = Web3.to_checksum_address(SETTINGS.ledger_address)
            self.explorer_base = SETTINGS.explorer_base
            self.clinic_key = SETTINGS.clinic_key or _demo_key("signoff-clinic-demo")
            self.expert_key = SETTINGS.expert_key or _demo_key("signoff-expert-demo")
        else:
            self.w3 = Web3(EthereumTesterProvider())
            self.kind = "local"
            self.chain_id = self.w3.eth.chain_id
            self.explorer_base = ""
            self.clinic_key = SETTINGS.clinic_key or _demo_key("signoff-clinic-demo")
            self.expert_key = SETTINGS.expert_key or _demo_key("signoff-expert-demo")
            funder = self.w3.eth.accounts[0]
            for key in (self.clinic_key, self.expert_key):
                self.w3.eth.send_transaction(
                    {"from": funder, "to": Account.from_key(key).address, "value": 10**19}
                )
            contract = self.w3.eth.contract(abi=self.artifact["abi"], bytecode=self.artifact["bin"])
            tx = contract.constructor().transact({"from": funder})
            receipt = self.w3.eth.wait_for_transaction_receipt(tx)
            self.address = receipt.contractAddress
        self.clinic = Account.from_key(self.clinic_key).address
        self.expert = Account.from_key(self.expert_key).address
        self.contract = self.w3.eth.contract(address=self.address, abi=self.artifact["abi"])

    # -- plumbing ----------------------------------------------------------
    def state(self) -> LedgerState:
        return LedgerState(self.kind, self.chain_id, self.address, self.clinic, self.expert, self.explorer_base)

    def _fees(self) -> dict:
        latest = self.w3.eth.get_block("latest")
        base = latest.get("baseFeePerGas")
        if base:
            return {
                "maxFeePerGas": int(base * 2),
                "maxPriorityFeePerGas": max(1_000_000_000, int(base // 10)),
            }
        return {"gasPrice": int(self.w3.eth.gas_price * 1.2)}

    def _send(self, fn, private_key: str) -> str:
        acct = Account.from_key(private_key)
        call_params = {"from": acct.address}
        try:
            # Preflight: surfaces the contract's custom error before broadcast.
            fn.estimate_gas(call_params)
        except (ContractLogicError, TransactionFailed, ValueError) as exc:
            raise RevertError(self._pretty_error(str(exc))) from exc
        try:
            tx = fn.build_transaction(
                {
                    "from": acct.address,
                    "nonce": self.w3.eth.get_transaction_count(acct.address),
                    "chainId": self.chain_id,
                    "gas": GAS_LIMIT,
                    **self._fees(),
                }
            )
            signed = acct.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        except (ContractLogicError, TransactionFailed, ValueError) as exc:
            raise RevertError(self._pretty_error(str(exc))) from exc
        if receipt["status"] != 1:
            raise RevertError("transaction reverted (status 0)")
        return receipt["transactionHash"].hex()

    def _pretty_error(self, message: str) -> str:
        raw = _revert_data(message)
        if raw:
            name = self._error_selectors().get(raw[:4].hex())
            if name:
                return f"{name}()"
            return "revert 0x" + raw.hex()
        return _clean_revert(message)

    def _error_selectors(self) -> dict[str, str]:
        if not hasattr(self, "_sel_cache"):
            cache: dict[str, str] = {}
            for item in self.artifact["abi"]:
                if item.get("type") == "error":
                    sig = f"{item['name']}({','.join(i['type'] for i in item['inputs'])})"
                    cache[Web3.keccak(text=sig)[:4].hex()] = item["name"]
            self._sel_cache = cache
        return self._sel_cache

    # -- writes ------------------------------------------------------------
    def open_terms(
        self,
        terms_label: str,
        rate_raw: int,
        valid_from: int,
        valid_until: int,
        currency: str = "USDC",
        private_key: str | None = None,
    ) -> str:
        fn = self.contract.functions.openTerms(
            b32(terms_label), self.expert, rate_raw, valid_from, valid_until, b32(currency)
        )
        return self._send(fn, private_key or self.clinic_key)

    def attest(self, session_label: str, terms_label: str, record_hash: bytes, performed_at: int) -> tuple[str, str]:
        evidence = self.contract.functions.evidenceDigest(
            b32(session_label), self.expert, performed_at, record_hash
        ).call()
        fn = self.contract.functions.attestSession(b32(session_label), b32(terms_label), evidence)
        return self._send(fn, self.expert_key), evidence.hex()

    def record_settlement(
        self,
        session_label: str,
        payment_request_id: str,
        amount_raw: int,
        payment_tx_hash: str,
        private_key: str | None = None,
    ) -> str:
        fn = self.contract.functions.recordSettlement(
            b32(session_label), b32(payment_request_id), amount_raw, b32(payment_tx_hash)
        )
        return self._send(fn, private_key or self.clinic_key)

    # -- reads -------------------------------------------------------------
    def get_terms(self, terms_label: str) -> dict:
        t = self.contract.functions.getTerms(b32(terms_label)).call()
        return {
            "payer": t[0],
            "payee": t[1],
            "rate_raw": t[2],
            "valid_from": t[3],
            "valid_until": t[4],
            "currency": bytes(t[5]).hex(),
            "active": t[6],
        }

    def get_session(self, session_label: str) -> dict | None:
        s: Any = self.contract.functions.getSession(b32(session_label)).call()
        if s[3] == 0:
            return None
        return {
            "terms_id": bytes(s[0]).hex(),
            "evidence_hash": bytes(s[1]).hex(),
            "attested_at": s[2],
            "status": s[3],       # 1 attested, 2 settled
            "amount_raw": s[4],
            "payment_request_id": bytes(s[5]).hex(),
            "payment_tx_hash": bytes(s[6]).hex(),
            "settled_at": s[7],
        }


def _revert_data(message: str) -> bytes | None:
    """eth-tester packs revert bytes as b'...' inside the message; recover them."""
    import ast
    import re

    match = re.search(r"execution reverted: (b['\"].*?['\"])", message)
    if not match:
        return None
    try:
        value = ast.literal_eval(match.group(1))
    except (ValueError, SyntaxError):
        return None
    return value if isinstance(value, bytes) else None


def _clean_revert(message: str) -> str:
    for marker in ("execution reverted:", "VM Exception while processing transaction: revert"):
        if marker in message:
            return message.split(marker, 1)[1].strip().strip("'\"()")
    if "revert" in message.lower():
        head = message.splitlines()[0]
        return head[:200]
    return message.splitlines()[0][:200]


LEDGER: Ledger | None = None


def get_ledger() -> Ledger:
    global LEDGER
    if LEDGER is None:
        LEDGER = Ledger()
    return LEDGER
