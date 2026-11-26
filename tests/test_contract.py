"""Local EVM tests for SessionLedger using eth-tester (no network needed).

Run: python3 tests/test_contract.py
"""
from __future__ import annotations

import pathlib
import sys

from eth_tester.exceptions import TransactionFailed
from web3 import EthereumTesterProvider, Web3

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from compile import load_artifact  # noqa: E402

ART = load_artifact()

w3 = Web3(EthereumTesterProvider())
ACCOUNTS = w3.eth.accounts
CLINIC = ACCOUNTS[1]      # payer agent key
EXPERT = ACCOUNTS[2]      # payee agent key
STRANGER = ACCOUNTS[3]

CONTRACT = w3.eth.contract(abi=ART["abi"], bytecode=ART["bin"])
tx = CONTRACT.constructor().transact({"from": ACCOUNTS[0]})
receipt = w3.eth.wait_for_transaction_receipt(tx)
ledger = w3.eth.contract(address=receipt.contractAddress, abi=ART["abi"])

RATE = 45_000_000          # 45 USDC at 6 decimals
NOW = w3.eth.get_block("latest").timestamp
USDC = Web3.keccak(text="USDC")
T1 = Web3.keccak(text="terms-kinelo-2026-11")
S1 = Web3.keccak(text="session-2026-11-25-0900")
EV1 = Web3.keccak(text="evidence-1")
PR1 = Web3.keccak(text="payment-request-1")
TX1 = Web3.keccak(text="0xtxhash")


def open_terms(rate: int = RATE):
    return ledger.functions.openTerms(
        T1, EXPERT, rate, NOW - 60, NOW + 86_400, USDC
    ).transact({"from": CLINIC})


def attest(session=S1, evidence=EV1, frm=EXPERT):
    return ledger.functions.attestSession(session, T1, evidence).transact({"from": frm})


def settle(session=S1, amount=RATE, pr=PR1, frm=CLINIC):
    return ledger.functions.recordSettlement(session, pr, amount, TX1).transact({"from": frm})


def expect_fail(label: str, fn) -> None:
    try:
        fn()
    except (TransactionFailed, ValueError) as exc:
        print(f"  ok  {label}: reverted ({type(exc).__name__})")
        return
    raise AssertionError(f"{label}: expected revert, but transaction succeeded")


def main() -> None:
    print(f"deployed SessionLedger at {receipt.contractAddress}")

    open_terms()
    t = ledger.functions.getTerms(T1).call()
    assert t[0].lower() == CLINIC.lower() and t[1].lower() == EXPERT.lower()
    assert t[2] == RATE and t[6] is True
    print("  ok  terms opened with rate cap", RATE)

    print("negative paths before attestation")
    expect_fail("settle before attestation", lambda: settle(amount=1))
    expect_fail("attest from stranger", lambda: attest(frm=STRANGER))
    expect_fail("attest with zero evidence", lambda: attest(evidence=b"\x00" * 32))

    attest()
    s = ledger.functions.getSession(S1).call()
    assert s[3] == 1, s  # ATTESTED
    print("  ok  session attested by payee (evidence hash stored)")

    print("settlement guardrails")
    expect_fail("amount above committed rate", lambda: settle(amount=RATE + 1))
    expect_fail("settlement from stranger", lambda: settle(amount=RATE, frm=STRANGER))

    settle(amount=RATE)
    s = ledger.functions.getSession(S1).call()
    assert s[3] == 2 and s[4] == RATE
    assert ledger.functions.isSettled(S1).call() is True
    print("  ok  settlement recorded, session settled")

    print("idempotency")
    expect_fail("duplicate settlement of same session", lambda: settle(amount=RATE))
    expect_fail("second attestation of same session", lambda: attest(evidence=Web3.keccak(text="other")))

    print("window + terms control")
    ledger.functions.closeTerms(T1).transact({"from": CLINIC})
    S2 = Web3.keccak(text="session-closed-terms")
    expect_fail("attest after terms closed", lambda: attest(session=S2))
    expect_fail("open duplicate terms id", open_terms)

    print("evidence digest is deterministic")
    d1 = ledger.functions.evidenceDigest(S1, EXPERT, 1_764_000_000, EV1).call()
    d2 = ledger.functions.evidenceDigest(S1, EXPERT, 1_764_000_000, EV1).call()
    assert d1 == d2 and len(d1) == 32
    print("  ok  digest", d1.hex()[:16], "...")

    print("\nALL CONTRACT CHECKS PASSED")


if __name__ == "__main__":
    main()
