# DoraHacks BUIDL submission draft — SignOff

> Draft for the DoraHacks BUIDL form. Fill before submitting: `VIDEO_URL`, `LEDGER_MAINNET`, `DEMO_URL`.
> Submission deadline 2026-12-03 13:00 KST. Team name (HSP `merchant_name`) and project name are **SignOff**.

## Basics

| Field | Value |
|---|---|
| Project name | SignOff |
| Track | Agent Payments & A2A Settlement (HSP) |
| Tagline | Clinical sign-off is the payment approval: per-session settlement between a clinic agent and an expert agent on HSK Chain. |
| Team | SignOff (solo, Seoul) |
| Repo | https://github.com/Youngkwon-Lee/hsk-signoff |
| Demo video | `VIDEO_URL` (2–3 min) |
| Contracts (HSK Chain mainnet 177) | `SessionLedger` = `LEDGER_MAINNET` |
| Live console | `DEMO_URL` (or local run instructions in README) |
| Built with | HSK Chain (177), HSP Agentic Payment MCP (x402 v2 cart mandate, EIP-712), Python 3.12 / FastAPI / web3.py, Solidity 0.8.24 |

## Short description (≤ 500 chars)

SignOff settles expert-network sessions the moment a clinician signs off. A clinic agent commits a per-session budget on HSK Chain; an expert agent attests the session with an evidence hash (no patient data on chain); the therapist signs one HSP EIP-712 authorization that is both clinical sign-off and payment approval. HSP moves the funds, and the settlement receipt is written to `SessionLedger` only after HSP reports `payment-finalized`. Five contract-enforced refusals (over-cap, duplicate, no-evidence, wrong party, closed terms) are demonstrable live.

## Long description

### Problem

A rehabilitation or coaching session ends. Somewhere a human must decide that the work happened, then key it into billing, then wait days or weeks for the money to reach the therapist. For expert networks that pay across borders, the last step costs 3–5% and takes up to a week, and the audit trail linking "this session" to "this payment" exists only in a spreadsheet. Agentic commerce does not fix this: an agent can book or deliver a session, but it cannot prove the work or move the money with a compliant trail.

### What SignOff does

1. **Commit terms (clinic agent).** `SessionLedger.openTerms()` fixes the payee, a per-session cap, a validity window and the currency. A human approves this once.
2. **Attest the session (expert agent).** `attestSession()` stores only `keccak256(sessionId, expert, performedAt, recordHash)` — an evidence digest, never patient data.
3. **One signature (human).** HSP's `prepare_payment` returns the EIP-712 payload; the therapist's signature is simultaneously the clinical sign-off and the payment authorization. `finalize_payment` builds the payment mandate, `submit_payment` hands it to the HSP Gateway.
4. **Verify before recording (payment agent).** `query_payment` is polled until `payment-finalized`. `payment-safe` (half the confirmations) is explicitly *not* treated as final, so nothing is recorded on chain prematurely.
5. **Record the receipt (payer agent).** `recordSettlement()` writes the payment request id, raw amount and payment tx hash against the attested session, emitting an auditable event. Idempotent, capped, and bound to the committed payee.

### Why it matters

- **Instant, per-session settlement** instead of monthly invoicing.
- **One audit trail** from work → evidence → payment → settlement, exportable for tax and audit.
- **Regulatory-aware design**: the ledger holds no funds and no personal data; the healthcare scenario is always cross-border expert payouts, not domestic medical billing.
- **Autonomy with a boundary**: agents execute, contracts bound, a human signs once.

### What is novel versus typical mandate guards

Most Track 2 entries protect a payment from being wrong. SignOff makes a payment *happen* at the moment the service is proven, and demonstrates refusal as a first-class feature: over-cap, duplicate, unattested, wrong-party and closed-terms attempts all revert on chain in front of the judges.

### Demo

- Console drives the whole flow visually (two agents + one human signature, live audit trail).
- Offline mode runs the real contract on an in-process EVM with an in-process HSP MCP mock, so the demo survives venue networks.
- Live mode uses the same client code against HSP QA MCP (`https://mcp-qa.hashkeymerchant.com/`) with `merchant_name = SignOff`.

### Roadmap

1. Reusable HSP orders so a clinic approves a package once and each verified session settles autonomously within the committed cap.
2. Multi-expert payouts and split settlement (clinic → lead expert → assistant).
3. Evidence adapters: EMR/session-booking webhooks produce the record hash without exposing clinical content.
4. Read-only audit export (CSV/JSON) for tax authorities and insurer audit.

## Required checks before submitting

- [ ] `SessionLedger` deployed on HSK Chain mainnet (177), address + explorer link in the form
- [ ] At least one `SettlementRecorded` event on mainnet with the matching session attestation
- [ ] HSP QA payment reaching `payment-finalized` with the tx hash captured (or documented blocker)
- [ ] Demo video ≤ 3 min uploaded (YouTube unlisted) and linked
- [ ] Repo public, README quickstart verified from a clean clone
- [ ] Team name `SignOff` consistent in the BUIDL form and in HSP `merchant_name`
