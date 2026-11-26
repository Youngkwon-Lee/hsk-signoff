# SignOff — clinical sign-off is the payment approval

Session-scoped A2A settlement for an expert network, built for **HSK Chain Horizon Hackathon · Seoul, Track 2 (Agent Payments & A2A Settlement)**.

A clinic agent commits a per-session budget on HSK Chain. An expert agent attests that a session happened (evidence hash only — no patient data). The therapist then signs **one** thing: the HSP EIP-712 payment authorization, which doubles as the clinical sign-off. HSP moves the money, and the payer agent writes the settlement receipt back to the ledger only after HSP reaches `payment-finalized`.

```
expert agent ──quote──────────────▶ clinic agent
      │                                  │
      │ attestSession(evidenceHash)      │ openTerms(rate cap, window, payee)
      ▼                                  ▼
            SessionLedger (HSK Chain mainnet, 177)
      ▲                                  ▲
      │                          recordSettlement(paymentRequestId, amountRaw, txHash)
      │                                  │
      └──── HSP Agentic Payment (MCP) ───┘
            create_order → prepare_payment → wallet signature
            → finalize_payment → submit_payment → query_payment = payment-finalized
```

## Why this is not another mandate guard

| Generic mandate guards | SignOff |
|---|---|
| protects a payment from being wrong | settles the payment the moment the service is proven |
| abstract demo counterparties | clinic ↔ expert with a real payer, real rate card, real audit need |
| one happy path | five contract-enforced refusals demonstrated live |
| no linkage to the real world | every payment is bound to an evidence hash of the work |

## Repository layout

```
contracts/SessionLedger.sol     evidence + settlement ledger (no funds held)
scripts/compile.py              solc 0.8.24 compile -> build/
scripts/deploy.py               deploy to HSK testnet 133 / mainnet 177
scripts/hsp_check.py            verify HSP MCP tools + get_chain_config
signoff/hsp_client.py           MCP Streamable-HTTP client (same code for QA and mock)
signoff/mock_hsp.py             in-process HSP MCP mock (8 tools, real status machine)
signoff/chain.py                one ledger interface for HSK + in-process EVM
signoff/agents.py               clinic agent, expert agent, payment orchestration
signoff/app.py + web/index.html demo console
tests/test_contract.py          contract guardrails (eth-tester)
tests/test_flow.py              end-to-end settlement over mock HSP
tests/test_app.py               HTTP smoke test of the console
scripts/check.sh               compile + all three suites in one command
docs/demo-script.md             5-minute demo script
docs/submission-draft.md        DoraHacks submission text
docs/hsp-allowlist-request.md   the message sent to HSP Operations (IP allowlist)
```

## Run it (no network, no allowlist, no funds)

```bash
git clone https://github.com/Youngkwon-Lee/hsk-signoff.git && cd hsk-signoff
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 scripts/compile.py

# contract guardrails
python3 tests/test_contract.py

# full settlement flow against the mock HSP MCP
HSP_MODE=live HSP_MCP_URL=asgi://mock python3 tests/test_flow.py

# console HTTP smoke test
python3 tests/test_app.py

# or all three in one go
scripts/check.sh

# demo console -> http://127.0.0.1:8080
HSP_MODE=live HSP_MCP_URL=asgi://mock uvicorn signoff.app:app --port 8080
```

The mock is a stand-in for HSP, not a simulation of it: no funds move and no HSP
transaction exists. The console labels the mode, so a demo is never presented as a
live HSP payment by accident.

## Run it against the real HSP QA

1. Get our egress IP allowlisted (see `docs/hsp-allowlist-request.md`; `scripts/hsp_check.py` returns 403 until then).
2. `HSP_RPC` irrelevant — HSP QA settles on the network named in `get_chain_config`.
3. Deploy the ledger and point the app at both:

```bash
export DEPLOYER_KEY=0x...                 # testnet key
export HSK_RPC=https://testnet.hsk.xyz HSK_CHAIN_ID=133
python3 scripts/deploy.py                 # prints LEDGER_ADDRESS

export HSP_MODE=live
export HSP_MCP_URL=https://mcp-qa.hashkeymerchant.com/
export LEDGER_ADDRESS=0x...               # from the deploy step
export CLINIC_KEY=0x... EXPERT_KEY=0x...
export MERCHANT_NAME=SignOff
python3 scripts/hsp_check.py              # must list all 8 tools
uvicorn signoff.app:app --port 8080
```

Mainnet deploy: same command with `HSK_RPC=https://mainnet.hsk.xyz HSK_CHAIN_ID=177`
and a wallet holding a few HSK (≈$0.01–0.05 at 500 gwei).

## Contract guarantees

`SessionLedger` holds no funds and stores no personal data. It enforces:

| Guard | Error |
|---|---|
| only the committed payee may attest a session | `NotPayee()` |
| only the committed payer may record a settlement | `NotPayer()` |
| a session can be attested once and settled once | `AlreadySettled()` |
| settlement amount ≤ committed per-session cap | `AmountAboveRate()` |
| settlement requires an attested session | `UnknownSession()` / `NotAttested()` |
| attestation requires a non-zero evidence hash | `ZeroEvidence()` |
| attestation only inside the committed window | `OutsideWindow()` |
| no settlements after the payer closes terms | `TermsInactive()` |

`evidenceDigest(sessionId, expert, performedAt, recordHash)` is the deterministic
digest the expert agent signs off-chain; only the digest reaches the chain.

## HSP flow mapping (guide step → code)

| Guide step | Code |
|---|---|
| 1 IP allowlist | `docs/hsp-allowlist-request.md`, checked by `scripts/hsp_check.py` |
| 3 connect MCP, confirm 8 tools | `HSPClient.verify()` |
| 5 `get_chain_config` is authoritative | `SignOffService.hsp_client()` |
| 6 `create_order` (x402 v2 cart mandate) | `SignOffService._cart_mandate()` |
| 7 `prepare_payment` → sign → `finalize_payment` → `submit_payment` | `SignOffService.pay()` |
| 8 `query_payment` 15s polling, terminal `payment-finalized` | `SignOffService.pay()` polling loop |

`payment-safe` is never treated as final: settlement is recorded on chain only on
`payment-finalized`, and a payment that stalls is reported as pending, not settled.

## Compliance posture (deliberate)

- No patient identifiers, notes, or media on chain — only a keccak256 digest.
- Synthetic sessions in all demos; the repository ships no real clinical data.
- The ledger holds no custody: HSP moves the token, the contract only records.
- One human signature per paid session; the app cannot pay without it.

## Status (2026-11-26)

- Contract compiles (solc 0.8.24, 27 ABI entries, 3,584 B runtime) and passes 11 guardrail checks on an in-process EVM.
- Full settlement flow (terms → attest → HSP order → signature → finalize → submit → poll → record) passes against the mock MCP; audit trail captured.
- Console serves and drives the same flow over HTTP.
- `scripts/check.sh` runs the three suites in order (compile → guardrails → flow → console).
- All of the above was re-run from a clean clone of this repository on 2026-11-26.
- Blocked on: HSP QA IP allowlist (403 today), HSK mainnet gas for the ledger deploy.

## Demo Day material

`docs/demo-script.md` is the timed 5-minute stage script (English lines, Korean stage
notes) including the three guardrail clicks and the Q&A. `docs/submission-draft.md` is the
DoraHacks BUIDL text.

## License

No license is granted yet; the code is published for judging and review during the
HSK Chain Horizon Hackathon. Ask before reusing it elsewhere.
