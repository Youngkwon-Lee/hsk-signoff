"""Compile SessionLedger.sol with solc 0.8.24 and write artifacts to build/."""
from __future__ import annotations

import json
import pathlib

import solcx

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "contracts" / "SessionLedger.sol"
OUT = ROOT / "build"

SOLC_VERSION = "0.8.24"


def ensure_solc() -> None:
    if SOLC_VERSION in {str(v) for v in solcx.get_installed_solc_versions()}:
        return
    solcx.install_solc(SOLC_VERSION)


def compile_contracts() -> dict:
    ensure_solc()
    compiled = solcx.compile_files(
        [str(SRC)],
        output_values=["abi", "bin"],
        solc_version=SOLC_VERSION,
        optimize=True,
        optimize_runs=200,
    )
    key = next(k for k in compiled if k.endswith(":SessionLedger"))
    abi = compiled[key]["abi"]
    bytecode = compiled[key]["bin"]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "SessionLedger.abi.json").write_text(json.dumps(abi, indent=2))
    (OUT / "SessionLedger.bin").write_text(bytecode)
    return {"abi": abi, "bin": bytecode}


def load_artifact() -> dict:
    abi_path = OUT / "SessionLedger.abi.json"
    bin_path = OUT / "SessionLedger.bin"
    if not abi_path.exists() or not bin_path.exists():
        return compile_contracts()
    return {"abi": json.loads(abi_path.read_text()), "bin": bin_path.read_text()}


if __name__ == "__main__":
    art = compile_contracts()
    print(f"compiled SessionLedger: abi entries={len(art['abi'])} bytecode_bytes={len(art['bin'])//2}")
