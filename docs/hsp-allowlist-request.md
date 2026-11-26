# HSP QA allowlist 신청 문안 (SignOff)

보내는 곳: DoraHacks HSK Chain 조직 메시지(우선) → 반응 없으면 Q&A 공개 질문 → 텔레그램 지원방
팀 표기: **SignOff** (HSP `merchant_name`으로도 동일 사용)
DoraHacks 핸들: hacker4f6062c (2026-11-25 등록 완료)

---

## English (발송본)

Subject: HSP QA allowlist request — Team SignOff (HSK Chain Horizon Hackathon · Seoul, Track 2)

Hello HSK Chain / HSP team,

We have registered for the Seoul edition on DoraHacks and are building **SignOff** for **Track 2 (Agent Payments & A2A Settlement)**.

Following Step 1 of the HSP Agentic Payment Setup and Execution Guide, we need our egress IP added to the HSP QA allowlist before we can connect to the MCP endpoint. From our build environment today, `GET https://mcp-qa.hashkeymerchant.com/health` returns **403**.

**IP to allowlist**
- `34.222.148.147` — current public egress IP of our build/demo environment (GCP, us-west)

**Three questions that would unblock us**
1. Is the QA allowlist per single IP (/32) or can you allow a small range? Our cloud egress IP can change if the instance is recreated, so we can pin a static IP and send you the new value if needed.
2. Which network/token pair does QA `get_chain_config` currently return (HashKey Chain Testnet 133, or Ethereum Sepolia with Circle USDC `0x1c7D4B196Cb0C7B01d743Fbc6116a902379C7238`)? And where should the payer wallet obtain the matching test token listed in `tokens[]`?
3. What is the correct channel for an allowlist update if our IP changes before the December 3 submission deadline?

**Team reporting name**
We will use exactly `SignOff` as `merchant_name` in `create_order` and `query_payment`, per the guide.

For context, our project settles per-session payouts between a clinic agent and an expert agent in an expert network: the expert agent attests session evidence (hash only, no patient data) on HSK Chain, the human therapist signs the HSP EIP-712 payment, and the payer agent records the settlement on chain only after `payment-finalized`. We will deploy our `SessionLedger` contract to HSK Chain mainnet before the deadline.

Thank you,
Team SignOff (DoraHacks: hacker4f6062c)

---

## 한국어 요약 (참고용, 발송하지 않음)

HSK Chain/HSP 팀에 ① 이그레스 IP `34.222.148.147` QA allowlist 등록 ② 단일 IP/대역 여부 ③ QA `get_chain_config`가 돌려주는 네트워크·토큰과 테스트 토큰 확보 경로 ④ IP 변경 시 갱신 채널, 네 가지를 묻는다. 팀 표기는 `SignOff`.
