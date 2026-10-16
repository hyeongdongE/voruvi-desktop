# Provider 비용 계약 감사

2026-10-16 native transport 후속: stream/stdin/output/time 제한과 process 중단은 **금전 상한이 아니다**. 새 로컬 version/auth 진단도 quota/credits/상용 entitlement를 확인하지 않는다. Claude result의 cost는 정상 숫자여도 PROVIDER_ESTIMATE_NOT_BILLING_CEILING이고, 누락/invalid는 NOT_AVAILABLE다. 기존 Outcome의 숫자 기본값0을 실제 무료/정산 증거로 재해석하지 않는다. 이번 단계의 모델 호출0회와 infrastructure NOT_MEASURED를 구분하며 API 예약/UNKNOWN·고객과 maintenance funding 분리는 불변이다.

## 최신 적용 범위: 비용 유형과 소유권 분리

현재 비용 감사의 guaranteed-USD 문제는 **사용량 기반 API 및 내부 유지보수 funding**에 관한 것이다. 고객 소유 구독을 플랫폼 API 과금으로 대체하거나 모든 구독 연동을 API 예산 해결 뒤로 미루는 사업 전제는 철회한다. 월 19,900원 관리료는 모델 사용료 무제한 포함 가격이 아니다.

실행 유형은 CUSTOMER_SUBSCRIPTION / CUSTOMER_API / DETERMINISTIC이다. API에는 기존 upper-bound·원자적 예약·UNKNOWN 유지·중복 정산 거부를 그대로 적용한다. 구독에는 공식 제품 자격, 고객 identity/runtime, usage consent/quota/추가 credit·과금 정책이 결속된 별도 계약이 필요하다. 이 계약은 현재 미활성으로, 구독을 주장하거나 0 quote를 제시해도 호출하지 않는다. 결정적 테스트만 no-model-call 증분 비용 0을 기록하고 인프라 비용은 미측정이다.

공식 상용 지원 범위, 계약 설계와 최소 구현은 [CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md)를 따른다. 내부 Review는 회사 자신의 허용된 도구·자격·funding/consent가 필요하며 고객 구독/예산을 빌리지 않는다. 기존 예약을 해제하거나 비용을 0으로 재작성하지 않았다.

## 최신 공식 SDK 대안 조사 — 외부 결정 필요

이전 CLI 차단 결론은 유지한다. 이번에는 공식 OpenAI Responses와 Anthropic Messages SDK까지 조사했다. 출력 token cap과 SDK 자동 retry 비활성화는 실제로 존재하지만, 입력·모든 요청·가격 및 사용량 정산이 결속된 이 설치의 currency bound는 아직 없다. “공식 API에도 한도가 전혀 없다”는 결론은 아니다. 단일 sealed request/no-tools 경로는 **조건부 해결 후보**이며 계정·요율·transport·정식 유지보수 예산/Review provenance가 준비되지 않아 현재 BLOCKED다.

OpenAI `max_output_tokens`는 reasoning을 포함하고, `max_tool_calls`는 built-in tool 호출만 제한한다. SDK `max_retries=0`과 외부 retry 차단을 함께 써야 한다. input_tokens count와 고정 payload/model context envelope를 사용하더라도 가격/정산 승인이 되는 것은 아니다. Claude `max_tokens`는 hard cap이지만 count_tokens는 estimate이고 task_budget은 advisory다. cancel/timeout은 청구 취소가 아니다. 기존 UNKNOWN 예약과 동시 Project 한도는 그대로 필요하다.

기본 모델 `gpt-6-sol`의 공식 API 지원도 확인했다. 모델을 바꾸거나 글로벌 설정을 바꾸지 않았다. cache-write, long-context, service tier/region 등 해당 계정의 모든 요금 범주를 상한에 포함해야 하므로 uncached input 단가만 곱해 quote를 발행하지 않는다. 별도 API 요금은 Codex 구독에 자동 포함된다고 보지 않는다. SDK 설치/키 조회/계정 API 호출/유료 시험은 하지 않았다.

공식 제한별 근거, 대안별 보장 충족 여부, 필요한 계정·예산·승인 범위와 미선택 시 상태는 [PROVIDER_REVIEW_DECISION.md](PROVIDER_REVIEW_DECISION.md)에 단일 결정 요청으로 정리했다. 포함 사용량 전용 Enterprise 설정도 조건부 검토했지만 해당 계정 자격과 실행 identity는 미검증이며 임의 비용 0으로 활성화하지 않는다.

## 현재 재감사: 유지보수 Review도 비용 guard 우회 불가

공식 OpenAI spend-limit와 Claude CLI reference를 다시 열어 실제 adapter와 대조했다. enforcement 전파 지연과 client 추정 cap을 호출별 보장액으로 바꿀 근거가 없다. 내부 `max_cost=25.0`, timeout과 continuation 횟수도 청구 상한 증거가 아니다. 호출 중 청구, 취소 지연, tool, resume/retry, 병렬 호출과 누락된 usage를 포함한 최대 노출액은 **NOT_AVAILABLE**이다. 실제 과금 호출은 NOT_RUN이다.

- 단일 요청, tool 비활성, 최대 입력/출력, 요율과 모든 retry/동시 호출을 통제하는 공식 API 경로가 입증되면 조건부 대안이다. 현재 CLI에 있는 보장이 아니며 별도 adapter/자격/비용 승인 검증 전에는 활성화하지 않는다.
- 구독 포함 사용량을 고객 호출마다 $0 보장으로 보지 않는다. 추가 credit/API fallback, 계정별 한도와 청구 계약은 미확인이다.
- 추정 cap + 여유분 + 초과 허용은 현재 guaranteed-bound 정책과 다르다. 별도 정책 승인 대상이며 이번 수리의 우회 경로가 아니다.
- Company 유지보수 Review는 고객 Project 예산이 없다. 과거 `trust_root_candidate_id` Task도 bounded maintenance 계약 없이는 Provider 직전에 거부한다. 새 Company 비용 DB나 암묵적 예산은 만들지 않았다.
- `provider_calls=0` 테스트 프로필 승인은 AI Review 승인이 아니다. adapter가 0 quote를 제시해도 재사용할 수 없다.
- 현재 attempt의 reservation과 call usage가 일치하는 SETTLED인지 기존 Gate도 검사한다. 실제 Test PASS라도 UNKNOWN/미정산/상충 사용량은 완료를 막는다. 중복 정산과 Project 공유 한도/동결은 유지한다.

GUI는 `AI usage charge`와 `Hosting / compute: unmeasured; Total cost: unknown`을 구분한다. Provider 증분 비용 0은 전체 실행 무료가 아니다. 채택과 실제 Review composition의 공백은 [ADOPTION_REVIEW_DEPENDENCIES.md](ADOPTION_REVIEW_DEPENDENCIES.md)에 기록했다.

2026-10-15. 실제 유료 호출, 계정 설정 변경 및 과금 시험은 NOT_RUN이다. OpenAI Docs 지침에 따라 공식 문서를 확인한 뒤 실제 adapter 인자와 대조했다. 숫자로 된 고객 호출 상한은 현재 증명할 수 없다.

## 현재 실행 계약

| 경로 | 실제 구현 | 강제 가능한 고객 USD 상한 |
|---|---|---|
| `supervisor/adapters/codex.py` | `codex exec`, sandbox/permissions, timeout. 일부 보고서만 bounded continuation. 내부 모델 요청별 입력/출력/유료 tool 수의 청구 상한 계약 없음 | NOT_AVAILABLE |
| `supervisor/adapters/claude_code.py` | `claude -p`, 도구 허용/거부, model, subprocess timeout. 현재 max-budget/max-turns 미전달 | NOT_AVAILABLE |
| `supervisor/providers.py` | role routing과 필요한 독립 Review. 한 CLI 실행을 한 번의 모델 요청 또는 고정 가격으로 볼 수 없음 | NOT_AVAILABLE |
| 승인된 `python-unittest-v1` | Provider를 호출하지 않는 isolated stdlib 테스트. 네트워크 없음. 실제 Claim/실행/정산으로 확인 | Provider 증분 비용 0. 인프라 비용은 NOT_AVAILABLE |

## 공식 보장과 보장하지 않는 것

- OpenAI API는 모델별 입력, 캐시 및 출력과 해당 도구의 요금을 구분한다. Codex의 API-key 사용도 API 과금 경로다. 구독 포함 사용량과 API 청구를 같은 USD 단가로 간주하지 않는다. [API pricing](https://developers.openai.com/api/docs/pricing), [Codex pricing](https://developers.openai.com/codex/pricing).
- OpenAI의 조직/Project hard spend limit은 추적된 지출에 따라 요청을 거부하지만 전파 지연으로 설정값을 넘을 수 있다. 월별 차단 설정만으로 단일 Task의 정확한 노출 상한을 증명하지 못한다. [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits).
- Claude Code의 `--max-budget-usd`는 client 추정액을 검사하며 실제 청구와 차이가 나거나 cap을 초과할 수 있다. 현재 adapter에 이 flag를 추가하는 것만으로 guaranteed ceiling을 선언할 수 없다. [CLI reference](https://code.claude.com/docs/en/cli-reference), [Costs](https://code.claude.com/docs/en/costs).
- Claude API의 advisory task budget은 hard cap이 아니다. per-request 출력 제한과도 다르며 현재 Claude Code adapter가 쓰는 API 계약이 아니다. [Task budgets](https://platform.claude.com/docs/en/build-with-claude/task-budgets).

위 공식 문서와 실제 실행 설정을 대조한 결론은 **현재 유료 Provider 실행 BLOCKED**다. 단가가 존재한다는 것과 agentic 호출 전체의 상한이 증명된다는 것은 다르다. 출력 제한만으로 입력, 도구, 추가 요청, 동시 처리, resume와 retry를 모두 제한할 수 없다. CLI timeout이나 취소는 이미 처리 중인 외부 요청의 미청구를 증명하지 않는다.

## 유지하는 강제 경계

기존 버전 계약의 `begin_provider_call`은 실제 adapter의 보장 상한이 없으면 호출 전에 거부한다. 상한을 임의로 채우지 않았다. Claim과 Project 공유 한도 예약은 동일 write transaction이다. 실제 청구 근거 누락, 초과 또는 표현 불가 사용량은 UNKNOWN이며 예약과 Project 동결을 유지한다. 중복 청구는 동일 usage reference와 금액만 idempotent하다. UNKNOWN 예약은 호출 기록이 없다는 이유만으로 finalizer가 정산하지 않는다.

조건부 상한을 계산하려면 요청별 최대 입력/출력/유료 tool, 허용 모델의 고정 요율, 모든 retry/resume/동시 요청 수, 진행 중 요청의 청구와 취소 계약을 모두 강제할 수 있어야 한다. 현재 CLI adapter에서는 이 항들을 모두 증명할 수 없으므로 추정값을 보장값으로 저장하지 않는다. 향후 공식 bounded adapter 계약과 authenticated 예산/자격이 확보된 뒤 별도 검증한다.
