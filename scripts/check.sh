#!/usr/bin/env bash
# Run every check the README promises, in order. No network, no funds, no HSP allowlist.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== compile =="
python3 scripts/compile.py

echo "== contract guardrails =="
python3 tests/test_contract.py

echo "== settlement flow (mock HSP) =="
HSP_MODE=live HSP_MCP_URL=asgi://mock python3 tests/test_flow.py

echo "== console smoke test =="
python3 tests/test_app.py

echo "ALL CHECKS PASSED"
