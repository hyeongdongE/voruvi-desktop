# 고객 소유 AI 도구 — 사업모델 및 연동 계약

## 2026-10-16 Ubuntu Server 실제 관측과 실행 전 경계

현재 Ubuntu24.04.4/aicompany UID1001에서 **Claude Code2.1.284 / Codex CLI0.160.1** version/help를 실행해 옵션을 대조했다. Claude native status는 이 계정의 `AUTHENTICATED_REPORTED / claude.ai`만 관측했다. 고객/Worker login으로 재사용하지 않으며 raw auth output은 출력/저장하지 않고 credential 파일을 직접 열지 않았다. Codex launcher mode775는 기존 executable preparation guard가 거절해 계정 상태 NOT_PROBED다. chmod/재설치·로그인/로그아웃·AI 작업은 수행하지 않았다. [실제 경로/권한·공식 근거·LIVE 선행 조건](UBUNTU_PROVIDER_READINESS.md).

기존 Codex Adapter에도 opt-in bounded stdin/JSONL/progress/cancel/validate/timeout 및 bounded final-file 경로를 연결했다. 기본 run/모델·기존 비용/Authority/Gate는 그대로다. 새 streaming은 strict terminal-file+turn.completed를 요구하며 임의 자동 report continuation을 하지 않는다. 실제 고객 Provider profile은 여전히 없음/차단이다.

로컬 관측은 기본적으로 로컬 전용이다. 고객이 진단에 **--remember-local-status**, Runner 시작에 **--share-provider-status**를 각각 명시하면 최소 version/hash/auth method-state/time/TEST marker만 기존 authenticated poll에 실을 수 있다. 계정/email/path/token/원문은 허용하지 않는다. 고객/Project/device session 범위의 ephemeral cache·5분 currentness·no-share/철회 제거·GUI 미검증/TEST 표시를 적용하며 **실행/비용/상용 자격 증거로 사용하지 않는다**. 계정 식별정보/자격증명이 아닌 최소 상태 관측이며 실제 실행 시 별도 공식 인증·currentness 검사가 필요하다.

구독/API/결정적/maintenance funding 분리, UNKNOWN 유지와 API fallback 금지는 불변이다. 현재 dedicated Worker/launcher 미설치·정식 source adoption/Review funding·고객 자격·명시 usage/data consent가 없어 **양 Provider LIVE BLOCKED**다. 현재 계정 구독을 고객 실행이나 내부 Review에 소비하지 않았다.

## 2026-10-16 External Runner / local diagnostic / streaming transport

기존 준비 계약은 BLOCKED다. `diagnose_customer_local`/native `diagnose-provider`는 고객이 **직접 선택하고 신뢰한** absolute CLI·기대 SHA·명시 로컬 진단 동의가 있을 때만 `--version`과 고정 auth-status 명령을 실행한다. 새 로그인/OAuth/인증 store는 없다. 형식 미확인→UNKNOWN, 확인된 logged-out→REAUTHENTICATION_REQUIRED다. API method를 구독으로 변경하지 않으며 Codex API-key status 원문도 반환하지 않는다. whitelist version/method/status만 로컬 출력하고 email/token/config path/raw stderr를 버린다. server 업로드 없음. hash·status·exit0은 원본 증명/상용 자격/실제 account 권한/비용 상한이 아니다. native 계정/config/network 접근 가능성이 있어 자동 수행하지 않는다. **시험은 fake CLI뿐이며 실제 고객 설치/auth 진단 NOT_RUN**이다.

기존 `ClaudeCodeAdapter(streaming=True)`는 **opt-in I/O 구현**이다. prompt를 argv 대신 stdin으로 전달하며 stream-json metadata 이벤트·기존 terminal parser·session ref를 연결한다. bounded input/output·timeout·취소·재인가 callback 실패를 처리하고 process group을 종료한다. process group은 탈출한 자식까지 증명하는 OS 격리가 아니다. 기존 deterministic Runner에 Provider launch를 연결하지 않았으며 Context permissions는 Provider=None이다. LIVE 전에는 기존 Claim/RuntimeAssignment, exact Task/Commit/Knowledge·connection auth method 재검사와 허용 OS profile이 필수다. usage 누락/invalid는 NOT_AVAILABLE, Provider cost는 **추정치**이지 청구 상한이 아니다. 기존 UNKNOWN/API 비용 guard는 불변이다.

공식 문서를 재조회했다: [Claude CLI status](https://code.claude.com/docs/en/cli-reference), [streaming/stdin과 hooks·bare 차이](https://code.claude.com/docs/en/headless), [원본 hosting 조건](https://code.claude.com/docs/en/legal-and-compliance). 원본 native CLI에서 고객이 직접 인증하는 조건부 경로이지 현재 배포/고객 조건을 확인한 것은 아니다. `auth login`은 자동 실행하지 않는다. API/Console/additional credits는 별도 비용·동의다.

Codex [CLI](https://learn.chatgpt.com/docs/cli/reference)의 고객 직접 local login/exec/JSONL과 [App Server auth 범위](https://learn.chatgpt.com/docs/app-server), [SIWC 선정 commercial/private clients](https://developers.openai.com/siwc/quickstart)는 별도다. CLI 설치/진단/개인 구독은 AI Supervisor commercial integration 승인을 증명하지 않는다. 자격은 **NOT_VERIFIED/BLOCKED**이고 managed auth/계정토큰을 우회 사용하지 않는다. 기존 Codex 실행 parser/adapter 보존, 새 auth client 없음.

별도 호스트·실제 고객 CLI/AI 사용·외부 Context 전송·독립 Review·보호 채택은 NOT_RUN/BLOCKED다. [외부 TEST 절차](EXTERNAL_RUNNER_VALIDATION.md)/STATUS의 실제 증거를 따른다. 고객 구독/API/결정적 실행/maintenance Review는 별개이며 자동 API fallback은 없다.

## 2026-10-16 Real validation / 최소 Provider 입력 계약

기존 `ClaudeCodeAdapter`/`CodexAdapter`가 동일한 `prepare_customer_local` 인터페이스를 제공한다. 기존 base의 공통 read-only preparation을 재사용하며 별도 실행 엔진/인증 서비스는 없다. 명시 executable의 resolved path·regular/executable/mode·bounded SHA256·read 중 변화만 관측한다. 실행/버전 조회/계정 상태 조회는 하지 않으며 **PRESENT_UNVERIFIED / vendor NOT_VERIFIED / auth NOT_PROBED / launch false**다. 로컬 `inspect-provider`는 네트워크·로그인·모델 호출 없이 이 계약을 표시한다. raw Context/credential은 출력하지 않는다.

`Runner.prepare_provider`는 기존 exact package 검사와 local Commit/fingerprint, CP native lease를 재확인한 뒤 같은 계약에 Task/Contract/Commit/Knowledge ID/version/hash/Context hash를 결속한다. 현재 승인된 deterministic profile은 Provider=None이므로 입력이 current여도 **CURRENT_CONTEXT_PROFILE_DOES_NOT_AUTHORIZE_PROVIDER_EXECUTION**이다. 이를 AI 실행 권한으로 재해석하지 않는다. 원문 전달·Agent 활용·효과 측정도 NOT_RUN/NOT_MEASURED다.

### Claude Code — 공식 조건/기술과 이 설치의 상태

- 원본 binary와 내장 인증을 보존하고 최종 사용자가 직접 자기 계정으로 인증·부담하는 조건부 제품 실행 경로와, 자체 서비스가 Claude.ai 토큰을 수집/중계하는 행위는 다르다. 실제 AI Supervisor 배포/계약 적합성은 아직 검증하지 않았다. [공식 legal/auth 조건](https://code.claude.com/docs/en/legal-and-compliance).
- Linux native release는 vendor-signed manifest의 GPG signature와 고정된 공식 키 fingerprint를 검증한 다음 binary checksum을 비교할 수 있다. 로컬 SHA 하나만으로는 이 증명이 안 된다. 현재 inspector는 관측만 하며 **signed-manifest 검증 및 실제 고객 binary 확인은 NOT_RUN**이다. 서명 도구/키를 운영 keyring에 설치하거나 binary를 내려받지 않았다. [공식 설치/무결성 절차](https://code.claude.com/docs/en/setup#binary-integrity-and-code-signing).
- 공식 CLI의 `-p`/stdin·stream-json은 입력/진행/terminal-result 수집 후보이고 기존 Adapter parser를 유지한다. 일반 `-p`는 local hooks/config를 읽으며 `--bare`는 구독 OAuth를 읽지 않는다. 지금의 no-network Python sandbox를 Claude 실행 sandbox로 가장하지 않는다. [공식 programmatic CLI](https://code.claude.com/docs/en/headless).
- native `claude auth status`의 authMethod 관측, 사용자가 직접 수행하는 native 인증·재인증, limit/expiry 처리는 후속 동의·환경이 필요하다. 특히 `-p`에서 환경 API credential이 구독보다 선택될 수 있으므로 account/method 변경은 비용 유형·승인을 재평가해야 한다. **로그인 방법 제거/대리 인증/API fallback 구현 없음**. [CLI](https://code.claude.com/docs/en/cli-reference), [인증 선택과 갱신](https://code.claude.com/docs/en/authentication).

### Codex — 직접 CLI와 앱 인증 구분

개인이 공식 CLI에서 직접 ChatGPT 또는 API 인증으로 사용하는 기능은 존재한다. 그것이 비공개 상용 Supervisor가 그 로그인 자격을 재사용할 수 있다는 증거는 아니다. 이 특정 local-first 유료 wrapper의 허용 범위를 일반 CLI 문서만으로 확정하지 않았으며 **NOT_VERIFIED**로 유지한다. [공식 auth](https://learn.chatgpt.com/docs/auth), [CLI](https://learn.chatgpt.com/docs/cli/reference).

상용/hosted app-server의 기존 managed auth는 허용된 우회로가 아니며, 외부 앱 Sign in with ChatGPT의 commercial/selected private client 자격은 별도다. 현재 자격은 미확보이므로 app-server account/login endpoint나 다른 client identity를 사용하지 않는다. 원본 CLI의 `exec --json -`/stdin는 준비 계약의 인터페이스 설명이지 현재 실행 허가가 아니다. [App Server auth 범위](https://learn.chatgpt.com/docs/app-server), [SIWC 현재 대상](https://developers.openai.com/siwc/quickstart).

고객 구독·고객 API·결정적 실행 및 Company maintenance Review의 funding은 그대로 분리한다. CLI 설치/연결 성공·보고된 cost/exit0은 cost ceiling/독립 Review/최종 Gate의 증명이 아니다. 실제 계정/구독 사용/유료 호출·외부 customer Context 전송은 수행하지 않았다. native 입력/진행/취소/종료 계약은 기존 Claim/권한/자원 제한·UNKNOWN 정책에 결속되어야 하며 그 선행 조건 전에는 LIVE BLOCKED다.

## 2026-10-16 Customer Local Runner 후속 (이전 단계)

공식 원본 CLI 연결 조건은 아래/SECOND_BRAIN_INTEGRATION에 연결한 공식 문서로 재확인했다. 이번 별도 Linux native process는 기존 결정적 unittest profile만 실행하며, device pairing은 **Provider 인증이나 구독 사용 동의가 아니다**. 고객 device bearer/CLI state는 Claude/Codex login token을 담지 않는다. 원본 CLI 실행·계정/entitlement 조회·구독 사용·유료 API·maintenance Review는 수행하지 않았다. 상용 Codex client 자격 미확인과 Claude 직접 인증/usage consent/native runtime 미검증은 LIVE BLOCKED다. 실패 시 API 자동 fallback도 없다.

`harness.customer_runner` 소스 실행과 실제 outbound DEV 시험이 추가됐지만 실제 고객 PC/OS별 설치·Provider 연결 완료는 아니다. model charge 0과 infrastructure NOT_MEASURED를 GUI에서 구분한다. 원격 PASS는 기존 Gate의 신뢰된 Test나 독립 Review를 대체하지 않는다. 보호 source 채택·sanctioned live profile/store/runner scope와 기존 비용 보장은 유지한다.

## 2026-10-15 Local Runner 재확인 (이전 단계)

공식 App Server/Sign in with ChatGPT와 Claude Code legal/auth/headless 문서를 재조회했다. 상용 자격이나 고객 native 인증을 확인하지 않았으므로 기존 BLOCKED 선언은 유지한다. 원본 Claude client 직접 사용은 조건부 경로이지 자체 구독 OAuth 권한이 아니다. 특히 Claude `--bare`는 현재 공식 설명상 구독 OAuth를 읽지 않으므로 이를 구독 실행의 보안 옵션으로 무조건 적용하면 안 된다. 실제 코드/공식 조건·local-first 경계는 [Second Brain Local Runner 계약](SECOND_BRAIN_INTEGRATION.md)에 연결했다. 이번 구현은 외부 AI 없는 기존 co-located isolated worker의 Context 전달뿐이며 고객 PC/Provider 연결 완료가 아니다. API 대체, 모델 호출, credentials 조회나 전송을 수행하지 않았다.

2026-10-15. 최신 Founder 정정이 앞선 API 우선 제안보다 우선한다.

## 사업모델과 감사 결과

AI Supervisor는 모델 판매/사용료 대납 서비스가 아니라 고객의 기존 AI 개발 도구를 관리하는 플랫폼이다. 월 19,900원은 관리 서비스 구독료 **가설**이며 외부 모델 무제한 사용료가 아니다. 작업 구성, Agent 오케스트레이션, 권한, 검증, Rework, Evidence 및 GUI는 기존 Company/Registry/Harness/Authority/Gate로 제공한다.

앞선 구현의 잘못된 일반화와 교정:

| 감사 항목 | 교정 |
|---|---|
| 모든 AI 연결을 플랫폼 유료 API 한도 해결 뒤로 배치 | 고객 구독, 고객 API, 무모델 테스트를 분리한다. API는 선택지이며 기본 결제 경로가 아니다 |
| Company 유지보수 Review 비용 문제를 고객 온보딩 요구로 전파 | 유지보수 funding/consent는 별도다. 고객 구독/예산을 내부 Review에 사용하지 않는다 |
| dollar quote가 없으면 모든 구독 사용도 같은 API 오류로 설명 | 구독은 공식 자격·usage consent 계약을 요구한다. USD 0 quote로 우회하지 않는다 |
| CLI/SDK가 있으면 비공개 상용 구독 연결도 허용된다고 추정 | 제품 형태와 공식 권한을 별도로 검증한다. 인증 성공/설치/모델 목록은 상용 자격 증거가 아니다 |
| 원본 Claude Code 호스팅과 자체 앱의 Claude.ai 로그인 혼동 | 원본 클라이언트 직접 인증의 조건부 경로와 금지된 토큰 중계/자체 로그인은 구분한다 |
| 일반 API 제한을 구독용 요청에도 동일 적용 | Sign in with ChatGPT preview의 별도 request contract를 따른다. 현재 transport를 무단 복제하지 않는다 |

## 세 실행·비용 유형

| 유형 | 고객 credential/사용료 | 필요한 실행 계약 | 현행 상태 |
|---|---|---|---|
| CUSTOMER_SUBSCRIPTION | 고객 소유, Provider allowance/plan | 공식 상용 자격, 고객별 native/OAuth identity, scope/usage consent, 만료·취소·quota 처리, 무단 API 전환 금지 | 유형/Adapter 선언과 조회 UI 구현. 실제 고객 연결 BLOCKED |
| CUSTOMER_API | 고객 소유 key/계정에 metered 청구 | 기존 USD upper-bound/reservation/UNKNOWN/settlement 보장 + 고객 identity binding | 선택 경로, 자격·보장 비용 계약 미구성으로 BLOCKED |
| DETERMINISTIC | 모델 credential/호출 없음 | 기존 승인 Commit/profile/claim/sandbox/Test/Evidence/Gate | TEST에서 실제 실행. live는 채택/profile 조건 필요 |

`COMPANY_MAINTENANCE`는 위 고객 funding scope가 아니다. 회사 자신의 허용된 도구/계정/예산·consent 및 기존 actual governed Review가 필요하다. 어떤 유형도 Authority 또는 Gate를 대체하지 않는다. Provider charge 0과 인프라 미측정/관리료는 별개다.

## 공식 문서와 현재 지원 판단

### Codex / ChatGPT plan

구독과 API key 인증은 별도다. [공식 인증](https://learn.chatgpt.com/docs/auth). 상용 Sign in with ChatGPT는 선정 파트너 대상이며 현재 서비스의 client 등록/자격은 확인되지 않았다. [상용 client 등록](https://developers.openai.com/siwc/request-client-id). 로컬/오픈소스 앱의 등록 흐름을 비공개 유료 서비스에 재사용하지 않는다. [지원 범위](https://developers.openai.com/siwc/token-sharing-open-source).

기존 app-server authentication은 상용/hosted 서비스용 허용으로 해석할 수 없다. [App Server](https://learn.chatgpt.com/docs/app-server). 승인된 제품은 자기 등록 client의 공식 consent/token 흐름만 사용하며 고객 Codex auth.json 추출, 다른 client 사칭, 임의 OAuth/프록시를 만들지 않는다. 구독 usage는 별도 Responses scope가 필요하며 identity sign-in만으로 인정하지 않는다. [Quickstart](https://developers.openai.com/siwc/quickstart).

승인된 plan request도 일반 API와 다르다: preview는 stream/store 및 지원 필드를 제한하고 `max_output_tokens`, `max_tool_calls` 등 일부 필드를 허용하지 않는다. 기존 API cap adapter를 그대로 복사하지 않는다. [Preview limitations](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). 현재 **COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED**로 BLOCKED다. 파트너 신청을 대신 제출하거나 계정을 등록하지 않았다.

### Claude Code

공식 원본 binary를 호스팅하고 고객이 직접 자기 계정으로 인증하는 경로는 조건부로 명시돼 있다. Commercial Terms 준수, 원본 binary/내장 인증 방법 보존, 사용자 직접 부담이 전제다. 자체 제품의 Claude.ai 로그인·credential/session 수집·사용량 대납은 별개로 제한된다. [공식 조건](https://code.claude.com/docs/en/legal-and-compliance). Agent SDK에 구독 로그인 권한이 자동 생기는 것도 아니다. [SDK](https://code.claude.com/docs/en/agent-sdk/overview).

현재 서버의 공용 운영자 credentials를 고객 credential로 간주하지 않는다. 고객별 원본 client runtime/직접 인증/조건 준수·실제 사용 method가 검증되지 않았으므로 **CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED**다. 연결 지원 완료로 표시하지 않는다. native 인증 선택지는 임의 제거하지 않으며, 인증 방식이 API로 바뀌면 사용자 동의 없이 구독 실행으로 계속하지 않는다. [인증 우선순위](https://code.claude.com/docs/en/authentication).

## 구독 실행의 별도 계약 — 설계, 미활성

기존 Registry/RuntimeAssignment/Task validation 및 승인·Evidence 참조를 재사용한다. 새 auth store/DB/Task/검증 엔진은 만들지 않는다. 활성화 전 다음 결속이 필요하다:

Provider 로그인은 기존 Web HumanPrincipal이나 Company Authority 승인을 대체하지 않는다. 외부 계정과 Project grant의 정식 결속 없이 로그인 성공만으로 실행 권한을 부여하지 않는다. 연결 revision/인증 방식이 바뀌면 기존 Task 승인/usage consent의 효력을 재평가하며 과거 Evidence를 재작성하지 않는다.

1. Project, Task/승인 버전, 선택 Provider와 connection revision, funding scope/credential owner.
2. 해당 제품 형태의 공식 권한/계약 참조. OpenAI는 등록 client와 허용된 plan scope, Claude는 원본 client/직접 인증 경로.
3. 고객 subject/account/workspace와 실제 runtime/session의 검증 가능한 binding. 계정 display name이나 caller의 `payer=customer` 문자열은 증거가 아니다.
4. Provider가 관리하는 auth/만료/갱신/철회. 비밀 token은 Evidence에 저장하지 않는다.
5. 사용량 단위, Provider quota/credit 정책, 고객의 사용 허용, 제한/취소/재시도 계약. quota가 없거나 불명확하면 허용으로 추정하지 않는다.
6. 추가 과금/credit/API 전환은 별도 명시 승인과 그 경로의 비용 guard. 고객이 선택하지 않은 플랫폼 API 결제로 전환하지 않는다.
7. 실제 Claim → RuntimeAssignment → 결과/독립 Review → Evidence → current Gate. 채택 전 보호 코드를 활성화하지 않는다.

현재 구독 유형을 주장해도 공식 entitlement/usage 계약이 없으면 Provider 전에 거부한다. 구독을 USD 0으로 처리하지 않고 기존 API guard/UNKNOWN 예약도 유지한다. 이 거부를 구독 영구 미지원 또는 API 결제 강요로 해석하지 않는다.

## 최소 변경과 완료 범위

- 기존 Adapter base에 세 cost type 및 고객 연결 declaration을 추가하고 Codex/ClaudeCode Adapter가 이를 제공한다. 자격 조회나 실행 허가가 아닌 metadata다. 모든 미설정 AI 연결은 BLOCKED이고 자동 API fallback은 false다.
- 기존 scoped Project API에 declaration/가격 가설/결정적 경로를 표시한다. 인증/SQL 범위/command envelope는 그대로다. 연결 유형·payer 문자열을 POST해 승인할 수 없다.
- 기존 deterministic report/Evidence에 실제 `execution_cost_type=DETERMINISTIC`를 남긴다. 과거 Evidence는 수정하지 않는다.
- GUI에 실제 서버 declaration을 연결한다. 가짜 Connect/login/성공 표시, 키 입력란, 자체 OAuth는 없다. 요청·기준 승인·실제 테스트/결과의 기존 흐름은 유지한다.

다음 우선순위는 Claude 원본 client 경로의 고객별 runtime/공식 직접 인증·usage 계약 설계와 Codex 상용 자격 확인이다. 후자는 해당 사업자의 외부 절차가 필요하다. 공개 전환, 별도 Worker Isolation 플랫폼 또는 운영 배포는 이번 범위가 아니다. 실제 고객 구독 연결이 준비되지 않았다고 플랫폼 API 결제를 기본 실행 경로로 강요하지 않는다.
