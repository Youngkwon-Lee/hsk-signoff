"""Runtime configuration for SignOff.

Everything is env-driven so the same code runs three ways:
  mock  : in-process mock HSP MCP + in-memory EVM-ish ledger (demo without allowlist)
  test  : eth-tester ledger (contract behaviour, no network)
  live  : HSK Chain RPC + HSP QA MCP over Streamable HTTP
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ROOT / "build"
WEB_DIR = ROOT / "web"


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # --- chain -------------------------------------------------------------
    hsk_rpc: str = os.getenv("HSK_RPC", "https://mainnet.hsk.xyz")
    hsk_chain_id: int = int(os.getenv("HSK_CHAIN_ID", "177"))
    ledger_address: str = os.getenv("LEDGER_ADDRESS", "")
    explorer_base: str = os.getenv("EXPLORER_BASE", "https://hsk.blockscout.com")
    # agent keys: demo keys only. Never put a funded mainnet key in .env on a shared box.
    clinic_key: str = os.getenv("CLINIC_KEY", "")
    expert_key: str = os.getenv("EXPERT_KEY", "")

    # --- HSP ---------------------------------------------------------------
    hsp_mode: str = os.getenv("HSP_MODE", "mock")          # mock | live
    # default points at the in-process mock; set the QA URL for live mode
    hsp_mcp_url: str = os.getenv("HSP_MCP_URL", "asgi://mock")
    merchant_name: str = os.getenv("MERCHANT_NAME", "SignOff")

    # --- product defaults --------------------------------------------------
    session_rate_usd: float = float(os.getenv("SESSION_RATE_USD", "45"))
    bearer_currency: str = os.getenv("BEARER_CURRENCY", "USDC")

    # --- ui ----------------------------------------------------------------
    demo_operator: str = os.getenv("DEMO_OPERATOR", "Dr. Lee")

    # mutable runtime state
    events: list[dict] = field(default_factory=list)


SETTINGS = Settings()
