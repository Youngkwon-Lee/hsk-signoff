"""Deploy SessionLedger to HSK Chain (testnet 133 or mainnet 177).

Usage:
  export DEPLOYER_KEY=0x...            # funded with HSK for gas only
  export HSK_RPC=https://testnet.hsk.xyz HSK_CHAIN_ID=133   # testnet
  python3 scripts/deploy.py

Mainnet: HSK_RPC=https://mainnet.hsk.xyz HSK_CHAIN_ID=177
Gas at 500 gwei is roughly 0.1-0.5 HSK for this contract (~$0.01-0.05).
"""
from __future__ import annotations

import os
import pathlib
import sys
from decimal import Decimal

from eth_account import Account
from web3 import HTTPProvider, Web3

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from compile import load_artifact  # noqa: E402


def main() -> None:
    key = os.getenv("DEPLOYER_KEY", "").strip()
    if not key:
        raise SystemExit("DEPLOYER_KEY is required (a wallet holding a few HSK for gas)")
    rpc = os.getenv("HSK_RPC", "https://mainnet.hsk.xyz")
    chain_id = int(os.getenv("HSK_CHAIN_ID", "177"))

    w3 = Web3(HTTPProvider(rpc, request_kwargs={"timeout": 30}))
    if not w3.is_connected():
        raise SystemExit(f"cannot reach RPC {rpc}")
    acct = Account.from_key(key)
    balance = Decimal(w3.eth.get_balance(acct.address)) / Decimal(10**18)
    gas_price = w3.eth.gas_price
    print(f"rpc={rpc} chain_id={w3.eth.chain_id} (expected {chain_id})")
    print(f"deployer={acct.address} balance={balance} HSK  gasPrice={gas_price/1e9:.1f} gwei")

    est = 1_000_000 * gas_price / 10**18
    if balance < Decimal(str(est)):
        raise SystemExit(f"balance too low for deployment (~{est:.4f} HSK at 1M gas); top up HSK first")

    art = load_artifact()
    contract = w3.eth.contract(abi=art["abi"], bytecode=art["bin"])
    latest = w3.eth.get_block("latest")
    base = latest.get("baseFeePerGas")
    fees = (
        {"maxFeePerGas": int(base * 2), "maxPriorityFeePerGas": max(1_000_000_000, int(base // 10))}
        if base
        else {"gasPrice": int(gas_price * 1.2)}
    )
    tx = contract.constructor().build_transaction(
        {
            "from": acct.address,
            "nonce": w3.eth.get_transaction_count(acct.address),
            "chainId": w3.eth.chain_id,
            "gas": 1_500_000,
            **fees,
        }
    )
    signed = acct.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(f"deploy tx: {tx_hash.hex()}")
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    print(f"status={receipt['status']} gasUsed={receipt['gasUsed']} block={receipt['blockNumber']}")
    if receipt["status"] != 1:
        raise SystemExit("deployment reverted")
    print(f"\nSESSION_LEDGER={receipt['contractAddress']}")
    print(f"explorer: https://hsk.blockscout.com/address/{receipt['contractAddress']}" if chain_id == 177
          else f"explorer: https://testnet-explorer.hsk.xyz/address/{receipt['contractAddress']}")
    print("\nAdd to your .env:\nLEDGER_ADDRESS=" + receipt["contractAddress"])


if __name__ == "__main__":
    main()
