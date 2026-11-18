# beta.47.1 Provider 실행 감사

감사일: 2026-11-05. 실제 모델 호출 0회. 인증정보 열람, 인증 우회, 계정 생성, 유료 서비스 사용 없음.

## 실제 코드 경로

`main.cjs`의 `factory.propose` → 기존 `ProblemProposalClient` → Python `ProviderLedger` 예약 및 DISPATCHED 확정 → `createProposalTransport` → 기존 `local-providers.startClaude` → 고정 SDK 0.3.273의 `query`입니다. 응답의 비용 기록을 먼저 확정하고 JSON/도메인 검증을 거쳐 ToolFactory로 넘깁니다. 실제 CSV 처리는 모델이 아니라 기존 결정적 런타임이 담당합니다.

현재 native grant는 `approved:false,calls:0,maxUsd:0,expiresAt:0`입니다. Renderer의 동의나 CLI 설치 여부가 이를 바꾸지 않습니다. Claude 실행 파일을 찾을 수 있다는 것만 확인했으며 로그인 상태와 실제 모델은 NOT_PROBED/UNKNOWN입니다. 이번 작업은 인증 상태 조회를 실행하거나 자격증명을 읽지 않았습니다. Codex 기반 일반 작업 경로가 존재하더라도 이번 Problem-to-Tool의 실제 전송 어댑터는 Claude 전용입니다.

## 공식 지원 범위와 미확인 조건

공식 SDK quickstart에는 Console API key와 지원 클라우드 인증 경로가 안내돼 있습니다. 동시에 별도 승인 없는 제3자 제품의 claude.ai 로그인 제공에 제한을 명시합니다. 반면 Help Center의 2026년 6월/10월 업데이트는 현재 구독 기반 SDK/제3자 앱 사용 및 일부 플랜의 연결된 Console API 크레딧을 설명합니다. 두 문서를 단일한 무제한 재판매 허용으로 해석할 수 없습니다. 실제 인증 방식, 계정별 조건 및 해당 제품 제공 방식의 허용 범위를 확정한 다음 유효한 평가 승인을 받아야 합니다. 현재 계정의 구독을 무료 API 권한으로 간주하지 않습니다.

- [공식 SDK Quickstart](https://code.claude.com/docs/en/agent-sdk/quickstart)
- [공식 Claude 플랜의 SDK 사용 안내](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)

## 응답 형식, 모델 및 토큰

현 경로는 시스템 프롬프트로 JSON을 요구하고 Node 필드 검사와 Python의 엄격한 스키마/Capability/권한 검사를 수행합니다. SDK의 `outputFormat`/`structured_output`을 사용하는 구현은 아닙니다. 공식 구조화 출력은 init tools에 StructuredOutput을 추가할 수 있어 현재 empty-tools 안전 검사와 그대로 호환된다고 가정하면 안 됩니다. 이 검증 릴리스에서 임의로 전환하지 않았습니다.

모델은 init/modelUsage 이벤트에서 관측하며 실제 호출 전에는 UNKNOWN입니다. 토큰은 기존 `local-usage.cjs`의 modelUsage 입력/캐시 읽기/캐시 쓰기/출력 필드를 사용합니다. num_turns는 main-loop 횟수이며 공급사의 모든 내부 API 요청 수를 정확히 세는 지표로 일반화하지 않습니다. 이번 합성 사용량은 실제 토큰이나 실제 비용 측정이 아닙니다.

- [공식 구조화 출력](https://code.claude.com/docs/en/agent-sdk/structured-outputs)
- [공식 비용 및 사용량 계측](https://code.claude.com/docs/en/agent-sdk/cost-tracking)

## 비용 장부가 보장하는 것과 한계

SQLite BEGIN IMMEDIATE 트랜잭션으로 승인 범위의 요청별/전체 예약과 호출 수를 제한합니다. 동일 Request ID는 다시 dispatch하지 않고 정산은 idempotent입니다. 알 수 없는 사용량과 호출 이후 timeout은 전체 예약을 유지합니다. 관측된 SDK 비용은 ESTIMATED이며 실제 청구액은 UNKNOWN입니다. 관측된 요청 한도 초과는 이후 요청을 차단하고 재시작해도 유지됩니다.

`maxBudgetUsd`는 응답이 한도를 넘긴 뒤 종료할 수 있습니다. SDK 문서도 한도 초과 응답의 비용이 total_cost_usd/modelUsage에 포함됨을 설명합니다. 따라서 앱의 사전 예산 예약과 사후 차단은 공급사 청구액의 절대 상한을 보장하지 않습니다. 공급사 측 추가 한도와 원가 측정이 없는 상태에서 '정확히 이 금액 이하로 과금된다'고 안내할 수 없습니다. 실제 청구서 검증은 NOT_RUN입니다.

호출 실패/크래시에서 비용 필드가 0 또는 누락될 수 있으므로 전송 이후 실패를 무료로 확정하지 않습니다. 전송 후 프로세스가 사라진 경우 자동 재호출하지 않고 lease 만료 뒤 UNCERTAIN으로 복구합니다. 장부 commit과 외부 프로세스 시작 자체가 하나의 원자적 트랜잭션인 것은 아닙니다. 늦은 결과 적용을 차단하고 예산/호출 수는 보존하지만 외부 호출 물리 시작과 프로세스 사망 시각의 완전한 원자성은 주장하지 않습니다.

## 외부 전송 및 권한

전송 후보는 요청 설명, 사용자가 확인한 조건, 공개 Capability 목록뿐입니다. 파일 원문/경로, 평가 정답, 세션/Brain, 인증정보를 payload에 포함하지 않습니다. 요청 설명 자체에 민감정보를 적으면 그 설명이 전송 대상이 될 수 있음을 기존 UI에서 알립니다. 비어 있는 임시 cwd, tools/MCP/agents/plugins/settings 비활성화, dontAsk, 1 turn, 세션 비영속, 실제 init의 권한/empty-tools 검사로 파일 처리와 명령 실행 권한을 분리합니다.

## 승인 후 실제 평가 재현 조건

1. Provider/실제 모델, 공식 인증 방식 및 계정 사용 범위를 확정합니다.
2. 전체 호출 수, 전체 USD 상한, 요청별 USD 상한, 만료 시각 및 전송 범위가 명시된 native 평가 grant를 승인합니다. 이번 릴리스의 0회 grant는 유지합니다.
3. freeze.json의 해시를 검증하고, case request만 기존 어댑터에 전달합니다. 정답/금지행동/평가 판정은 로컬에만 둡니다.
4. 대표 사례부터 실제 응답·모델·토큰·SDK 추정 비용·장부 Request ID를 저장하고 동일한 `score` 함수로 평가합니다. 잘못된 스키마도 실패 사례로 포함합니다.
5. 실제 UI에서 확인/CSV 미리보기/사용자 승인/도구 등록/재시작/새 입력 재실행을 검증합니다. 자동 테스트 승인은 실제 사람 승인으로 보고하지 않습니다.
6. 승인된 범위를 모두 사용하면 중단합니다. 경제성은 성공 도구당 실제 관측 원가와 실패/재시도 비용을 포함해 평가하고 공급사 청구는 별도 대조합니다.

현재: REAL_PROVIDER_E2E=NOT_RUN, REAL_AI_QUALITY=NOT_MEASURED, ECONOMICS=UNKNOWN.
