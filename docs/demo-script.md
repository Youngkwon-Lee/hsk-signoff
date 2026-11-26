# SignOff — 5분 데모 스크립트 (2026-12-05 Demo Day)

> 대사는 영어(심사위원 대상), 괄호 안은 진행 메모. 화면은 `uvicorn signoff.app:app` 콘솔.

## 0:00 — 문제 (30초)

**Say**: "A rehabilitation session ends. Who pays the therapist, and when? Today: a human checks the schedule, opens a spreadsheet, and settles in 2–30 days — and across borders it costs 3–5% and takes a week. The work is verified; the payment is not connected to it."

(화면: 아무 것도 하지 않고 타이틀만)

## 0:30 — 아키텍처 (45초)

**Say**: "SignOff connects them. Two agents and one human. The clinic agent commits a per-session budget on HSK Chain. The expert agent attests the session with an evidence hash — no patient data, just a digest. Then the therapist signs exactly one thing: the HSP payment authorization. That signature is the clinical sign-off."

(화면: 왼쪽 패널 = terms, 가운데 = sessions, 오른쪽 = audit trail 을 손으로 짚으며)

## 1:15 — 라이브 1: 조건 커밋 (20초)

**Do**: `Commit terms on-chain` 클릭.

**Say**: "45 USDC per session, 30 days, this expert only. This is the contract's ceiling — not a suggestion."

(오른쪽 로그에 `clinic-agent · terms.open · ok` + tx)

## 1:35 — 라이브 2: 세션 증빙 (20초)

**Do**: `Add session` → `SES-2026-12-05-0900` 입력 → `Attest session` 클릭.

**Say**: "The expert agent signs the session digest. The chain stores a hash — no names, no notes, no video."

(로그: `expert-agent · session.attest · ok`, evidence `0x…`)

## 1:55 — 라이브 3: 서명 1회 = 정산 (90초) ★핵심

**Do**: `Sign & settle` 클릭. 로그가 흐르는 동안 설명.

**Say**: "Now watch the HSP flow, step by step:
— `create_order`: the clinic agent builds an x402 cart mandate for this session.
— `prepare_payment`: HSP locks the quote and returns an EIP-712 payload.
— The therapist signs. One signature. Clinical sign-off and payment approval, together.
— `finalize_payment`, `submit_payment`: HSP Gateway broadcasts.
— `query_payment`: we wait for `payment-finalized`. We do **not** treat `payment-safe` as final.
— Only then: `recordSettlement` writes the receipt on HSK Chain."

(정산 완료 배너: `Settled 45.00 USDC — receipt recorded on chain`)

## 3:25 — 라이브 4: 가드레일 3종 (60초) ★차별점

**Do**: 세 버튼을 차례로 클릭.

**Say**: "Now try to cheat it."
1. `Settle above the cap` → **`AmountAboveRate()`** — "the contract refuses to pay one cent above the committed rate."
2. `Settle the same session twice` → **`AlreadySettled()`** — "no double billing. Ever."
3. `Settle without evidence` → **`UnknownSession()`** — "no proof, no payment record."

**Say**: "These are not UI checks. These are the contract reverting."

## 4:25 — 증거 (20초)

**Do**: 헤더의 컨트랙트 주소 클릭 → HSK Blockscout 새 탭.

**Say**: "SessionLedger on HSK Chain mainnet. Every settlement is an event you can audit — and the HSP payment signature is bound to the same session."

## 4:45 — 다음 (15초)

**Say**: "This is Kinelo's payout rail for a global expert network: per-session, instant, provable. Next: reusable HSP orders so a clinic approves a package once and each verified session settles autonomously."

---

## 예상 질문과 답

| 질문 | 답 |
|---|---|
| 왜 병원이 USDT로 결제하나? | 국내 진료비가 아니라 **국경을 넘는 전문가 지급**이다. 해외·원격 전문가 지급은 지금 3~5%·수일이 걸린다. 규제 산업이라 온체인에는 해시만 남긴다. |
| HSP가 없으면? | 이 데모는 HSP QA MCP 8개 도구를 그대로 사용한다. `payment-finalized` 전에는 절대 정산을 기록하지 않는다. |
| 자율 결제인가? | 자율성의 범위를 계약이 정한다. 상한·기간·대상은 온체인, 실행은 에이전트, 최종 서명은 사람 1회. |
| 개인정보 | 환자 식별자·기록·영상 온체인 저장 없음. 증빙은 keccak256 해시. |
| 실제 매출 | 키넬로(재활·운동 클리닉 SaaS)의 세션 승인 흐름에 붙이는 것이 1차 적용 지점. 데모 데이터는 전부 합성. |

## 리허설 체크리스트

- [ ] `python3 tests/test_contract.py` → ALL CONTRACT CHECKS PASSED
- [ ] `python3 tests/test_flow.py` → 2 sessions settled + 3 guardrails blocked
- [ ] 발표장 네트워크 의존 최소화: 목업 모드로 먼저 리허설, HSP QA 라이브는 2회차에
- [ ] 브라우저 탭 2개: 콘솔 / Blockscout 컨트랙트 페이지
- [ ] 3분 버전도 준비(문제 20초 → 정산 60초 → 가드레일 40초 → 온체인 20초)
