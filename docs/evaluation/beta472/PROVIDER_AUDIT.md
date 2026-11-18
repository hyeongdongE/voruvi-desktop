# beta.47.2 Provider 및 호출 승인 감사

2026-11-05 확인. 실제 AI 호출 승인 0회, 실제 모델 요청 0회입니다. 인증정보 원문을 출력하거나 저장하지 않았습니다.

## 연결과 인증

고정 Claude Agent SDK 0.3.273과 기존 `local-providers.startClaude`를 사용합니다. 설치된 CLI 2.1.302의 `auth status --json`을 저장소 밖의 빈 작업 디렉터리에서 읽고, 기존 정책 파서가 반환하는 로그인 여부와 인증 방식만 보관했습니다. 결과는 로컬 로그인 표시 true / SUBSCRIPTION입니다. 이메일, 조직, 토큰, 인증 원문은 저장하지 않았습니다. 이는 공급사에 실제 요청하여 인증 유효성을 입증하거나 API 평가 비용을 승인한 결과가 아닙니다. 실제 모델은 UNKNOWN입니다.

공식 quickstart는 API key/지원 클라우드 인증을 안내하고 제3자 제품의 claude.ai 로그인 제공에 제한을 명시합니다. Help Center는 현재 구독 기반 SDK 사용과 연결된 Console 크레딧의 조건을 설명합니다. 이를 무제한 무료 API 사용이나 Voruvi의 별도 상용 제공 승인으로 해석하지 않습니다. 현재 계정·연결 방식에 맞는 공식 허용 범위를 확인해야 합니다.

- [공식 SDK Quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart)
- [공식 플랜 및 SDK 안내](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)

## 이번에 보강한 승인 경계

새 평가 grant는 기존 비용/횟수/만료/Provider 외에 명시적인 model과 `VORUVI_BETA47_2_EVALUATION` scope가 있어야 합니다. 모델 alias/UNKNOWN 또는 과거 scope를 새 평가로 사용하지 않습니다. 승인 모델은 기존 SDK options.model로 전달하며, init 모델과 사용량의 모델이 모두 일치해야 제안을 적용합니다. 문자열 형식 검사는 공급사의 실제 모델 지원 여부를 증명하지 않습니다.

모델 불일치는 해당 승인의 신규 예약, 이전 예약의 dispatch, 다른 진행 중인 결과 적용 및 분석 성공 note까지 차단합니다. 관측한 비용/토큰과 원래 timeout 사유는 보존하며 늦은 사용량이 불일치를 없애지 못합니다.

기존 grants.policy JSON에만 네이티브 취소 시각을 추가해 영속 취소합니다. 새 테이블/스키마 마이그레이션은 없습니다. 아직 사용하지 않은 승인도 호출을 예약하지 않고 취소할 수 있습니다. 미실행 예약만 환급하고 dispatch 뒤에는 비용 hold를 유지합니다. 결과 확정 도중 취소와 재시작을 검증합니다. 과거 모델 없는 grant는 읽기/취소가 가능하지만 새 호출을 승인하지 않습니다. Renderer에는 내부 장부나 revoke 권한을 추가하지 않았습니다.

현재 production native grant는 계속 approved:false/calls:0/maxUsd:0입니다. 합성 시험의 모델·비용·승인은 실제 호출 권한이 아닙니다. inactive-approval.json은 미승인 문서 템플릿이며 실행 설정이 아닙니다.

## 비용과 남은 차단

SDK가 내보내는 total_cost_usd/modelUsage는 관측 가능한 추정치이며 공급사 청구서는 아닙니다. 실패 run의 관측 사용량도 장부에 전달하고, 미관측·timeout을 0원으로 확정하지 않습니다. 모델 누락/불일치로 결과를 거부하더라도 발생했을 수 있는 비용을 지우지 않습니다.

SDK maxBudgetUsd는 응답이 한도를 넘긴 뒤 종료될 수 있어 절대적인 공급사 청구 상한을 증명하지 못합니다. 새 모델 지정·예약·취소·정산 통제도 그 보장을 대신하지 않습니다. 이번 지시의 엄격한 모델별 비용 상한을 충족하는 증거가 없으므로, 새 호출 예산 승인이 생기더라도 해당 기술적 조건이 확인되기 전에는 실호출을 보류해야 합니다.

- [공식 비용/실패 계측 설명](https://code.claude.com/docs/en/agent-sdk/cost-tracking)

외부 전송 후보는 요청 설명·명시적인 확인 답변·공개 Capability뿐입니다. CSV 원문/경로, 사용자 프로젝트/Brain, 평가 정답과 인증정보를 모델에 보내지 않습니다. 실제 모델 평가·청구 대조·단위경제는 NOT_RUN/UNKNOWN으로 유지합니다.

## 실제 평가 인수 조건

Provider/고정 모델, 최대 호출 수, 전체 및 요청별 USD 상한, 평가 한정 scope, 만료, 허용 전송 범위와 명시적 승인 기록이 모두 필요합니다. 과거 장부와 '최대5회 권고'는 승인이 아닙니다. 실제 공급사 비용 제한의 충족 여부를 확인한 뒤 대표 사례부터 실행하고, 추가 승인이 있는 범위에서만 확대합니다. 정답은 로컬에 두고 같은 scorer를 적용하며 실제 모델/사용량/지연/실행 성공/실패 원가를 구분해 기록합니다.
