# Second Brain 제품 통합 — 기존 구현 감사와 연결 범위

## Ubuntu native Adapter TEST 연결 — 2026-10-16

기존 Gateway/Compiler의 실제 고객 Raw 명시 선택과 exact Task/Contract/Commit/Knowledge ID/version/hash·출처·Context package/Claim/Unit을 재사용했다. disposable 승인 TEST snapshot에 현재 Adapter 모듈 사본과 **fake CLI** 시험을 결속하고, 실제 native Runner/OS sandbox에서 양 Adapter의 stdin 수신/hash·structured output을 확인한다. 이것은 Provider=None/no-network 프로필 안의 결정적 unittest다. 기존 Evidence/기기 수신 단계만 기록하고 Agent delivery NOT_RUN/최종 Gate DENY/개선 NOT_MEASURED를 유지한다. canonical Provider RuntimeAssignment나 독립 Review를 꾸미지 않는다.

옵션으로 GUI에 전달되는 Provider 상태 관측에는 Knowledge 본문/계정/token/path가 없다. 이는 미검증·만료되는 display data일 뿐 Task/Knowledge/Authority/비용 권한을 바꾸지 않는다. 실제 AI에 Context를 전달하려면 기존 approved profile·고객 직접 인증/공식 자격/usage-data consent·실행 전후 currentness가 추가로 충족돼야 한다. [Ubuntu 실제 실행 경계](UBUNTU_PROVIDER_READINESS.md), 시험/고유 artifact는 STATUS를 따른다. 전체 Vault/운영 source 변경 없음.

## External Runner / native Provider 전달 경계 — 2026-10-16

현재 state557의 exact Task/contract/Commit/Knowledge ID/version/hash·Context/lease 검사와 Provider=None 프로필을 보존한다. CLI 대역을 사용하는 stdin/진행/취소 I/O 시험은 **실제 Agent 지식 전달/활용/Evolution 증거가 아니다**. 고객용 Provider 실행 권한은 추가하지 않았다. Context 준비·기기 전달·remote 보고·trusted Test·독립 Review·Gate·개선 측정의 기존 구분을 유지한다.

공유 Adapter의 opt-in streaming은 callback으로 기존 실행 직전/실행 중 currentness를 재검사할 수 있지만 그 자체가 canonical 승인/OS 격리/비용 계약은 아니다. 실제 고객 프로필·직접 인증·공식 자격·usage/data consent가 없으면 LIVE BLOCKED다. local auth 진단은 whitelist 관측만 로컬에 반환하며 Knowledge나 계정 token을 CP에 전송하지 않는다. native Provider 실제 호출/Agent 활용/개선은 NOT_RUN/NOT_MEASURED다.

별도 Linux host·실제 고객 PC 검증은 NOT_RUN/BLOCKED다. [외부 TEST runbook](EXTERNAL_RUNNER_VALIDATION.md)와 [Provider 계약](CUSTOMER_OWNED_PROVIDERS.md), STATUS의 고유 TEST 증거를 참조한다. 운영 Vault·Managed 원본·Knowledge 승격/Authority/Gate는 변경하지 않는다.

## Real Local Runner validation / Provider preparation — 2026-10-16

검증 범위는 세 단계로 나눈다. (1) 동일 호스트 TEST: 실제 별도 Python 프로세스·기존 OS sandbox와 **실제 loopback TLS**가 이번 검증 범위다. 임시 TEST 인증서/CA는 command-local SSL_CERT_FILE로만 지정하고 기본 certificate chain/hostname 검증을 끄지 않는다. TLS terminator는 127.0.0.1에만 bind하며 기존 TEST CP에 loopback forwarding한다. (2) 별도 Linux 호스트 사이 TLS: **NOT_RUN/BLOCKED**. (3) 실제 외부 고객 PC·인터넷·방화벽: **NOT_RUN/BLOCKED**. 관리 환경 status 도구/정책 snapshot과 별도 호스트 접근 설정을 확보하지 못했으므로 임의 Tailscale/SSH 탐색·외부 공개·방화벽 변경을 하지 않았다.

기존 Runner/인증 프로토콜은 그대로다. 신뢰한 TLS chain/SAN의 pairing→Context→actual test→Evidence를 시험하고, 불신 cert/hostname mismatch는 application request 전에 거절한다. credential-forwarding redirect 거절, 실행 중 통신 중단·local RESULT journal·재시작 후 report만 재제출/Claim 1개를 시험한다. 이는 방화벽/NAT 전체 또는 CP 프로세스 재시작 recovery의 완료가 아니다. 기존 임시 transport 소실/UNKNOWN 예약·Claim recovery 조건은 유지한다.

기존 Adapter의 공통 `prepare_customer_local`은 결정적 read-only 준비 인터페이스다. inspector는 사용자가 명시한 executable의 metadata/hash만 읽고 실행/계정 credential/환경 비밀값을 읽지 않는다. original vendor provenance는 별도이며 local hash만으로 증명하지 않는다. `Runner.prepare_provider`는 기존 authenticated lease와 source/Context/Gateway 재검사를 통과한 정보만 결속하지만, 현재 deterministic 권한이 Provider를 금지하므로 launch=false다. 정보 출력에 원문 Context를 재복제하지 않는다. 이는 CONTEXT_DELIVERED/AI APPLIED/독립 Review/개선 효과가 아니다.

GUI의 기존 Runner 접이식 패널에 실제 서버 Provider declaration·auth NOT_PROBED·공식 직접 인증·요금 유형과 연결 철회/만료 후 다음 조치를 표시한다. 동작하지 않는 로그인/설치 버튼은 없다. 대표 화면은 기존 로고/브랜드/영한을 유지하고 실제 desktop/mobile Chromium으로 시험한다. 공식 Provider 조건과 잔여 사용 동의는 CUSTOMER_OWNED_PROVIDERS, exact 시험/고유 증거 경로는 STATUS 최신 절에 연결한다.

## Customer Local Runner transport — 2026-10-16

이 절은 아래 co-located-only 단계의 후속이다. 고객 Vault daemon/전체 동기화와 실제 AI 실행을 완성했다는 뜻은 아니다. 현재 소스 CLI는 **Linux + Python 3.12 + Bubblewrap + 위임된 systemd cgroup**만 지원한다. macOS/Windows/설치 패키지 및 실제 고객 PC 시험은 NOT_RUN/BLOCKED다.

### 역할·인증·저장 재사용

- Trusted CP는 기존 Task/승인/예산/Claim/Unit/Gateway/Context/Evidence/Gate를 소유한다. 실제 CP worker PID가 Claim을 소유하며, 원격 PID/RuntimeAssignment/Review를 꾸미지 않는다. Dispatcher의 기존 deterministic branch가 고정 sandbox 실행 부분만 native transport에 위임한다. canonical `execution.delegate` event의 exact request와 일치하지 않는 일반 Dispatcher는 이 Task를 선점하지 않는다.
- `OperatorAuthStore`의 **기존** exchange_grants/operator_sessions/auth_audit_receipts 및 기존 Session Evidence witness를 재사용한다. 새 DB/표/계정/Authority는 없다. 사전 principal 정책에 `local_runner.execute`가 명시 허용돼야 한다. 기존 HumanPrincipal의 start/manage 및 Project 권한, live session과 별도 GUI 동의를 재확인한다. 기본 live registry/allowlist는 변경하지 않는다.
- 로컬 `init`이 private device secret과 random runner ID를 만들고 **공개** `{runner_id,device_hash,label,owner,project_id}`만 출력한다. hash는 secret+owner+Project+runner ID에 결속한다. GUI는 이 exact 요청에 대해 최대 300초 code를 한 번 표시한다. code는 단독으로 사용할 수 없고 원래 로컬 secret이 필요하다. 오류 3회 뒤 거부하며, 원래 browser exchange로 runner grant를 소비할 수 없다. code/secret/native bearer는 command receipt/Context/Evidence/localStorage에 기록하지 않는다.
- 정상 교환은 code와 다른 native bearer를 기존 session에 발급하며 RUNNER scope 하나/Project 하나/Company Session/owner/device에 한정한다. 최대 30분 및 authorizing human session 잔여 수명을 넘지 않는다. 원래 사람 session의 철회/Project grant 축소/만료와 현재 principal 정책을 매 요청에 다시 검사한다. native 자격으로 조회/Task 승인/TrustRoot 채택을 할 수 없다.
- `harness/customer_runner.py`는 고객이 시작하는 HTTPS outbound 연결만 사용한다. HTTP는 loopback DEV 예외뿐이고 redirect는 거부한다. 기존 서버의 `/api/local-runner/*`는 native bearer만 사용하며 **모든 Origin 요청을 거부**한다. 로컬 HTTP listener나 사설 IP 직접 호출이 없다. Human GUI 명령은 기존 Origin/CSRF/CommandCoordinator/idempotency를 그대로 따른다.
- 로컬 JSON 상태/실행 journal은 사용자 전용 0700 directory/0600 regular single-link files, component-wise NOFOLLOW 및 process flock를 사용한다. canonical DB 경로는 클라이언트에 주지 않는다. 장기 refresh credential/자동 token 수집은 없다. 만료·철회 시 새 private state/init/pair가 필요하다.

### 작업·Context·원격 결과의 신뢰 경계

기존 exact approved Context에 runner ID/owner/device hash/session/grant identity를 추가 결속한다. TLS bearer 채널과 CP의 exact immutable package 비교로 배달 대상을 확인하며 **JSON digest 자체를 서명된 bearer 권한으로 취급하지 않는다**. profile hash/readonly source/no-network/no-Provider/no arbitrary command, Task 계약/version, Commit/source fingerprint, Knowledge ID/version/source/hash/excerpt, Context text/manifest hash, Claim/Unit과 최대 120초 만료를 유지한다.

고객 root는 로컬 `init --project-root`에서만 정한다. 메시지의 cwd/path/command로 root를 바꿀 수 없다. local HEAD/fingerprint와 committed snapshot을 검사하고 기존 OS sandbox에서만 실행한다. .git/Vault/home/운영 credential/CP stores를 sandbox에 mount하지 않는다. runtime 부족 시 host shell fallback 없이 거부한다. CPU 50%, memory 256MiB, 16 pids, 30초, tmp 32MiB, 기존 output 64KiB 제한과 transport log 8KiB 제한을 적용한다. 원본 고객 소스/Vault는 쓰지 않는다. git worktree는 OS 격리가 아니다.

현재 CP 역시 sanctioned Project Git root/mirror가 있어야 기존 approved Commit/source 계약을 재평가할 수 있다. **고객 PC에만 있고 CP에 source identity를 확인할 방법이 없는 저장소는 아직 지원 완료가 아니다.** 임의 로컬 path를 CP source binding으로 신뢰하지 않는다. 전체 repository 업로드/sync 서비스를 추가하지 않았다.

시작 전 durable STARTED journal을 쓰고 exact start ack를 받는다. 같은 packet 재전송은 저장 RESULT 재제출만 하며 같은 Claim을 재실행하지 않는다. crash 후 STARTED만 있으면 UNKNOWN을 보고한다. client 중복 프로세스는 lock으로 거절한다. 약 0.4초 lease 재검사와 네트워크/auth 손실 시 기존 sandbox의 exact cgroup teardown을 사용한다. CP는 15초 heartbeat 부재/120초 deadline 또는 이미 발행된 원격 입력의 변경 시 **UNKNOWN**을 기록하고 UNKNOWN 예약을 유지한다. 철회 후 report 제출도 거부되므로 로컬 종료 관측을 CP가 아는 것처럼 꾸미지 않는다. CP restart는 in-memory transport를 복구하지 않으며 기존 Claim recovery가 선행한다.

원격 기기 결과는 **UNATTESTED_CUSTOMER_RUNNER**다. 인증은 보고 기기를 증명할 뿐 고객 소유 OS의 실행 진위를 증명하지 않는다. schema/길이/Task/Commit/profile/package/receipt를 검사하고 CP가 기존 immutable execution artifact/Session Evidence를 기록한다. 기존 `test_evidence_valid`는 이 결과를 **신뢰된 Test로 인정하지 않는다**. Test run의 보고 PASS, Review PASS, 최종 Gate VERIFIED는 서로 다르다. trusted sandbox를 악성 고객 기기까지 확장했다고 주장하지 않는다. 새 attestation/Review/Gate를 만들지 않는다.

### GUI·관측·남은 범위

Second Brain에서 Project별 실제 등록/연결 heartbeat, 설치 소스 CLI와 Linux 조건, 공개 요청 및 별도 연결 동의, 일회성 code, exact Task/Context 실행 동의, 취소·철회, 실제 Evidence/Task 상세를 제공한다. 연결 안 된 기기를 connected로 표시하지 않는다. 기술 IDs는 상세에 두고 보고된 PASS는 **기기 보고·미검증**으로 표시한다. Context 준비/송신/수신·시작·종료 assertion과 실제 Agent 전달/최종 검증/성능 개선을 구분한다. Agent NOT_RUN, final BLOCKED, improvement NOT_MEASURED다.

native 연결이 Vault 전체 권한을 부여하지 않는다. Raw 명시 동의, Canonical scope, stale Knowledge/contract/source/권한 차단과 Gateway lifecycle은 유지한다. 본문은 기존 bounded Context만 전달한다. 지식의 지시문은 실행 권한이나 API 명령으로 해석하지 않는다. 모델 prompt-injection 저항성 실험이나 Agent Evolution 검증은 하지 않았다.

공식 Provider 조사와 링크는 아래 표/CUSTOMER_OWNED_PROVIDERS를 따른다. Claude 원본 binary/내장 인증·고객 직접 인증 조건 및 Codex 상용 client 자격은 별도다. 실제 subscription/API/maintainer Review 호출 0회, infrastructure NOT_MEASURED다. SELF_INTEGRITY TAMPERED, Task373 BLOCKED와 보호 채택·maintenance Review 비용 차단은 유지한다. 실제 시험 수치·실패 이력·고유 이미지/trace는 STATUS 최신 절에 기록한다.

## Local Runner / governed Context — 2026-10-15

### 감사 결과와 이번 경계

- VERIFIED_EXISTING: Dispatcher → atomic Claim/예산 예약 → ExecutionUnit → fixed verification profile → Bubblewrap/systemd → Test run → Session Evidence → 기존 Gate. server Supervisor/Provider RuntimeAssignment와 고객 PC runner는 다른 경로다.
- VERIFIED_EXISTING: 고객별 Gateway/Managed Source/REUSE manifest/Context Compiler/immutable contract. browser consent와 원문 import는 Agent 실행 권한을 부여하지 않는다.
- 이번 구현: 기존 **동일 호스트** 실행기에 연결되는 ephemeral authenticated Context 어댑터와 실제 격리 프로세스 전달. 별도 daemon/HTTP listener/원격 결과 접수/Task 엔진은 없다. arbitrary command/path API도 추가하지 않았다.
- MISSING/BLOCKED: 고객 PC 설치·등록/장기 pairing·인증 채널·폴더 grant/heartbeat·원격 재연결. 기존 Claim은 PID/process identity를 확인하므로 원격 프로세스가 정식 canonical store에 접근 가능한 것처럼 가장하지 않는다. UI의 고객 Runner는 NOT_CONNECTED다. 이번 시험은 고객 PC나 실제 Claude/Codex 시험이 아니다.

### 실제 계약과 코드 위치

권한 판단은 기존 protected `web_control_plane/verification.py`, `harness/verification_execution.py`에 둔다. Knowledge는 source reader/metadata projection이고 독립 승인 권한이 아니다. `VerificationAdapter.local_context_delivery`는 기존 live OperatorSession을 재인증하고 Project, `harness.task.start`, `knowledge.manage`, private owner scope, current manifest 및 별도 동의를 확인한다. credential은 기존 session 객체의 메모리에만 있으며 파일/Context/증거/로그로 보내지 않는다. 권한 축소·로그아웃·만료·Managed disconnect·지식 변경은 재검사에서 거부한다. 기존 보호 inventory/import-frontier를 약화하거나 채택하지 않았다.

`LocalContextDelivery`는 export JSON이 아니라 인증 callback을 가진 trusted-process adapter다. 패키지는 Task ID/계약 version/hash, Company Session/Project/private scope, Commit/source fingerprint/workspace identity, Knowledge ID/version/hash/source/excerpt identity, prepared manifest hash, provider-view hash와 실제 전달 text hash, Claim/Unit/ephemeral runner ID, 고정 profile/읽기 전용·no-network·no-provider 권한, 발행/만료를 결속한다. 수명은 최대 120초이며 기존 인증 만료를 넘지 않는다. 연결은 한 실행에만 bind되고 restart하면 소실된다. JSON 자체는 서명된 원격 bearer ticket이 아니며 어떤 브라우저 명령도 이것만으로 실행할 수 없다. 원격 channel signing/등록 계약은 미구현이다.

Dispatcher의 기존 deterministic branch에만 명시 adapter를 전달한다. 준비된 private Context가 있는데 adapter가 없으면 조용히 빼고 실행하지 않는다. 명시적 adapter가 없는 기존 Provider 전달 차단도 유지한다. 실행 직전과 sandbox monitor에서 Task·승인·source·Knowledge·권한·만료를 재확인하고 실패하면 exact cgroup을 중지한다. 이미 프로세스가 읽은 bytes를 소급 회수한다는 뜻은 아니다.

패키지는 일회성 private 디렉터리의 read-only `/context.json`으로만 mount한다. trusted runner는 고객 tests를 import하기 **전** exact package/text hash와 만료·권한을 확인하고 receipt를 flush한다. source와 원본 Vault는 수정하지 않으며 전체 Vault를 mount하지 않는다. OS/메모리/시간/출력/네트워크 제한과 실제 Test/Evidence/독립 Review 조건은 기존 실행기를 그대로 사용한다. 실행 직후 임시 패키지는 기존 TemporaryDirectory와 함께 정리한다. artifact에는 본문이나 credential을 새로 저장하지 않고 ID/hash/단계만 남긴다. 고객 test가 본문을 출력하면 기존 bounded test output에는 들어갈 수 있으므로 범용 DLP를 보장하지 않는다.

### 상태와 현재성

기존 report/Evidence의 관측 필드를 사용하며 새 상태 머신은 없다. CONTEXT_PREPARED는 기존 REUSE manifest, EXECUTION_STARTED는 실제 local service invocation, RUNNER_RECEIVED/CONTEXT_DELIVERED는 trusted pre-test receipt, EXECUTION_COMPLETED는 확인된 프로세스 종료다. 실패/취소여도 전달 사실을 지우지 않는다. Provider/Agent 전달은 NOT_RUN, independent outcome은 BLOCKED, improvement는 NOT_MEASURED다. deterministic worker에는 가짜 RuntimeAssignment를 만들지 않는다.

새 `context_delivery_current`는 기존 Test evidence admission의 freshness adapter다. exact manifest/source/hash, 최신 Context, Managed active/epoch/원본 bytes, linked Canonical 상태 및 배포 binding을 다시 확인한다. 지식/연결/승인된 source가 바뀌면 과거 Test를 current로 재사용하지 않는다. 조회/Graph는 기존 Execution Evidence hash를 확인한 owner-scoped projection이며 APPLIED/outcome/진화 점수를 생성하지 않는다. Event registration으로 Company Session version이 증가하면 준비 snapshot은 보수적으로 STALE일 수 있다. 실행 당시 입력과 현재 source freshness는 별도 표시하고 과거 manifest를 다시 쓰지 않는다.

### 공식 Provider 검토 — 문서만 조회, 계정/실행 미시험

| Provider | 공식 인터페이스와 조건 | 이 설치의 상태 |
|---|---|---|
| Codex | [App Server](https://learn.chatgpt.com/docs/app-server): stdio JSON-RPC, initialize/thread/turn, item events, approval requests, turn interrupt, account/auth lifecycle. 기존 app-server 인증은 commercial/hosted용 허용이 아님 | 상용 [Sign in with ChatGPT](https://developers.openai.com/siwc/quickstart) 선정 partner/client 자격 미확인. Local-first라고 예외로 단정하지 않음. LIVE BLOCKED |
| Claude Code | [조건](https://code.claude.com/docs/en/legal-and-compliance): Commercial Terms 및 원본 binary/내장 인증 보존, 최종 사용자 직접 인증·부담. [CLI](https://code.claude.com/docs/en/headless): `claude -p`, JSON/stream-json, permission 처리와 signal 종료. CLI reported 비용은 실제 청구 상한이 아님 | 고객 native runtime/직접 인증·계정/usage consent/조건 준수 미검증. LIVE BLOCKED |
| Auth/cost 구분 | [Codex auth](https://learn.chatgpt.com/docs/auth), [Claude auth](https://code.claude.com/docs/en/authentication): 구독과 API credential/우선순위는 다름. 계정 전환/재인증 후 실행 계약 재평가 필요 | credential/token 조회·중계·로그인·실제 구독 사용·API fallback 없음. 별도 Company maintenance Review 차단 유지 |

Claude의 `--bare`는 host hook/MCP 격리에 유용해 보여도 현재 공식 설명상 subscription OAuth를 읽지 않는다. 구독 고객에게 이 옵션을 적용하고 몰래 API key를 요구하지 않는다. native login 보존과 untrusted repo hooks/tools 차단을 함께 충족하는 설정/사용자 승인 및 실제 버전 시험이 후속 선행 조건이다. `--allowedTools`는 자동 승인 축이지 OS 파일 경계의 대체물이 아니다. 이 조사는 연결 권한이나 비용 승인이 아니다.

### 다음 미완료 작업

고객 PC pairing/transport와 canonical executor identity의 최소 계약, 사용자 folder binding/철회·reconnect, 공식 고객 Provider 직접 인증·usage contract가 남는다. 현재 코드를 live에서 쓰려면 기존 보호 source 채택·sanctioned profile/store도 선행이다. 운영 활성화·새 후보·Task 373 해제·기준선 갱신·실비용·자동 Knowledge 승격은 수행하지 않는다. 실제 Agent/Skill/model 버전별 비교와 Evolution 효과는 여전히 미측정이다.

## Task Context 통합 — 2026-10-15, 기존 확장의 후속

이 절이 아래 이전 준비 단계 설명을 갱신한다. 실제 승인된 customer verification Task와 저장 지식을 기존 Context Compiler로 구성하고 같은 Ledger에 exact 참조를 기록한다. **Context 준비는 Agent 전달/활용, Review PASS 또는 Gate VERIFIED가 아니다.** 실제 고객 Provider와 런타임 재인증 adapter는 BLOCKED이며 운영 활성화·보호 채택을 수행하지 않는다.

### 감사 결과 / 재사용 결정

| 경계 | 확인된 구조와 이번 상태 |
|---|---|
| 고객/Project 조회 | 기존 Web HumanPrincipal·Project grant와 private Managed owner+Project scope 재사용. linked Canonical은 정식 Project root/note allowlist만 허용 |
| 신뢰/버전 | Gateway의 현재 hash 검증·lifecycle 재사용. 고객 자동 검색은 canonical/uncontested만, Raw는 exact version/hash의 명시 선택만. 기존 Company의 validated Experience 정책은 변경하지 않음 |
| Compiler/tier | `ContextPlanner`, `ContextPackage`, 기존 `compile_execution_context` 재사용. 요구사항/권한/Findings는 HOT 필수, 고객 Knowledge는 WARM 참고 데이터만. 예산 때문에 필수 조건을 지우지 않고 선택 참고자료가 빠져도 조용히 진행하지 않음 |
| Task 바인딩 | 기존 immutable verification contract/승인/Commit/source fingerprint를 재검증. 새 Task 엔진·승인 엔진 없음. 고객 working set에 다른 Project의 Session Task/결정/전역 checkpoint가 들어가지 않도록 scope 축소 |
| 사용 기록 | 기존 `knowledge_reuse`의 REFERENCED/RETRIEVED/INCLUDED와 detail metadata 재사용. 새 표/DB 없음. prepared manifest/참조는 owner+Project+Task+contract+source/revision/package hash에 결속 |
| 실행/Unit | 기존 Dispatcher→Claim/Unit→Compiler→Supervisor→RuntimeAssignment 구조 유지. `before_execution()` 재검사 hook 추가. 실제 Provider/재인증 경로가 없는 준비 manifest는 정상 Dispatcher에서 누락시켜 실행하지 않고 명시 거부 |
| Evidence/결과 | Context 준비를 Task Test/Review Evidence로 만들지 않음. 실제 Task 결과는 기존 scoped detail/Evidence UI로 조회. Context에 결속된 실제 전달/결과는 NOT_RUN/UNKNOWN |
| Local Runner | 기존 `supervisor/runner.py`는 고객 로컬 Vault service가 아님. OS/Origin/철회/정식 고객 runtime 계약 미완료. 실제 실행/인증 우회 없이 preparation/preflight 시험만 수행 |

### 계약과 이력

기존 `knowledge.manage` + Project grant + 비활성 기본 배포 allowlist가 선행이다. GUI에서 Task를 고르면 실제 승인 상태·기준을 읽고, Raw 참고자료를 개별 선택한 뒤 그 **정확한 Task 계약**에 대한 별도 사용 동의를 받는다. 가져오기 동의는 Context 동의가 아니다. Canonical 검색도 사용자 옵션과 정식 Project binding 아래에서만 가능하다. 선택되지 않은 Raw, superseded/archived/contested, 다른 owner/Project, 손상되거나 변경된 source는 자동 포함하지 않는다.

각 발췌는 최대 2,000 문자, 전체 Knowledge value는 UTF-8 JSON 6KB 이하다. 최종 provider view는 기존 80KB 상한과 ContextAssuranceGate를 통과해야 한다. `knowledge_reference`의 content는 JSON string 데이터이고 `authority=NONE`/untrusted-reference 표식을 갖는다. 노트 frontmatter/본문의 지시문을 정책·요구사항·도구 명령으로 파싱하지 않는다. 이것은 실제 모델의 prompt-injection 저항성 평가 완료를 뜻하지 않는다. 실제 모델 평가 전 runtime은 차단한다.

같은 Ledger의 `customer-context-v1:<owner/Project scope>` consumer에 append-only manifest와 source-resolution/INCLUDED rows를 남긴다. 원문·비밀 credential은 새로 복제하지 않는다. 기록은 Knowledge ID/version/full source hash/source refs/excerpt hash, exact Task contract/Commit/Project source fingerprint, Company Session version, store revision, receipt 및 provider-view SHA를 보존한다. 범위·target·manifest hash도 읽을 때 검증한다. 기존 Company growth/linked reuse projection은 이 private consumer를 제외한다.

검색된 Canonical은 RETRIEVED, 직접 선택한 Raw는 REFERENCED, 실제 Compiler view에 들어간 경우만 INCLUDED(`phase=CONTEXT_PREPARED`)다. 실제 Provider 수신/RuntimeAssignment는 미생성이고 APPLIED/SUPPORTED_BY_OUTCOME도 기록하지 않는다. Agent 전달·모델/Skill 정보는 실행 근거가 없으므로 NOT_RUN/UNKNOWN, 개선은 NOT_MEASURED다. GUI는 실제 Task/Evidence 화면으로 이동할 수 있으나 그 Task의 PASS를 이 Context의 개선 증거로 귀속시키지 않는다.

Context는 Task/승인/Commit, exact source/version/state, library revision/access, Company Session 변경 및 새로운 Context 선택 시 다시 평가한다. 과거 manifest는 수정하지 않고 STALE/CONTEXT_SUPERSEDED를 파생한다. 현재 private Raw store의 epoch는 모든 변경에 증가하므로 **관련 없는 다른 노트 수정도 보수적으로 Context를 stale시킬 수 있다**. 이는 별도 세밀한 access epoch를 새로 도입하지 않은 현재 제한이다. 연결 해제 후 재연결도 이전 Context 동의를 자동 부활시키지 않는다.

동일 Project의 다른 principal이 private Context를 덮어쓰는 것을 거부한다. Task 소유권을 옮긴 것은 아니며 첫 private Context의 owner binding을 보수적으로 유지한다. 공유/owner 이전은 미구현이고 다른 owner는 새 Task를 사용해야 한다. 실행 직전에는 현재 권한·계약·Knowledge를 재검사해야 하므로 Web credential을 저장하거나 임의 owner 문자열로 background runtime을 승인하지 않는다. 준비 manifest가 있는데 sanctioned reauthorization callback이 없는 Dispatcher 경로는 `CUSTOMER_KNOWLEDGE_RUNTIME_REAUTHENTICATION_NOT_CONFIGURED`로 fail closed 한다.

### 삭제 설계 — 실행하지 않음

영구 삭제는 아직 구현하지 않는다. 요청 범위는 (a) Linked Source 연결 철회, (b) Managed 현재 사본, (c) 모든 과거 raw/revisions/링크·검색 데이터, (d) Context 참조 metadata, (e) 백업/복제본을 구분해야 한다. 원본 Obsidian Vault/Project source는 소유 범위 밖이며 삭제 대상이 아니다. archive/disconnect를 물리 삭제로 표시하면 안 된다.

향후 삭제는 먼저 owner/Project별 tombstone·revocation을 확정하여 새 읽기/검색/Context 사용을 막고, 참조 중인 Context를 UNAVAILABLE/STALE로 처리해야 한다. Task·Review·Evidence의 역사적 사실을 재작성하지 않는다. 최소 식별자/hash 및 과거 검증 사실의 보존 범위, 사용자 요청 범위와 법적 보존 필요성은 아직 확정되지 않은 제품 정책이며 무기한 보존 가능하다고 가정하지 않는다. 준비 manifest는 plaintext를 복제하지 않지만 기존 Raw source metadata의 파일명 등도 삭제 범위에서 검토해야 한다.

실제 purge 전 exact Source ID 및 owner/Project 계보로 대상 파일·전 버전·link/index·SQLite/WAL·백업을 열거하고 별도 승인된 보존 정책과 충돌 검사를 거쳐야 한다. root/glob 기반 재귀 삭제는 금지다. immutable metadata/삭제 ledger만으로 plaintext가 삭제되었다고 주장할 수 없다. 현재 encrypted-at-rest/crypto-erasure는 미구현이며 SSD의 물리 잔존 제거도 이 앱이 보장하지 않는다.

현재 customer store의 backup 계약/보관 기간/법적 hold는 미확정이다. Company Syncthing을 고객 backup으로 간주하지 않는다. 백업 복원에는 삭제·철회 tombstone을 먼저 적용하여 삭제 지식이 되살아나지 않도록 해야 한다. 향후 시험은 현재/과거 source, 검색/link/cache, Context 재생성, 다른 owner 영향, backup restore 부활 방지 및 감사 metadata 최소화를 포함해야 한다. 이번 작업에서는 운영 파일/DB row를 삭제하거나 초기화하지 않았다.

## 고객 소유 영속 Raw Source 확장 — 2026-10-15

기존 Company canonical namespace를 고객 authoring에 강제로 재사용하지 않는다. 새 앱/DB/Gateway 없이 기존 Ledger의 `knowledge_sources`와 `knowledge_revisions`를 재사용하고, 고객·Project 소유권/연결 epoch와 원본 경로별 현재 revision을 가리키는 두 metadata 표만 명시 활성화한다. 기존 Company rows를 이동/재키잉하지 않는다. 관리형 원문은 canonical `knowledge_notes`에 넣지 않으며 `knowledge_candidates`의 검증을 흉내 내지 않는다. 따라서 저장 이후에도 RAW이고 실제 Lesson/Knowledge 승격은 별도 기존 절차다.

소유권은 현재 정식 HumanPrincipal의 company/principal identity + canonical Project grant다. 조직 공유 tenant 모델을 새로 만들지 않는다. 두 principal이 같은 Project grant를 가져도 서로의 Managed Source를 자동 공유하지 않는다. Company Vault 및 고객 Project 코드와 분리된 deterministic private storage를 사용하며 browser가 root/owner를 지정할 수 없다. 배포 allowlist와 `knowledge.manage` 명시 scope가 모두 필요한 opt-in이며 운영 기본값은 비활성이다. 개발 중 live schema/store를 활성화하지 않는다.

Linked Source는 기존 정식 server binding 또는 향후 Local Runner로 읽는 원본이다. Browser Preview는 transient snapshot이고 연결 권한/영속 저장이 아니다. Managed Knowledge는 사용자가 선택한 원문의 **서버 plaintext 사본**과 version/provenance다. 경로와 metadata만으로는 오프라인 재조회/복원이 안 되므로 선택한 원문만 보관한다. 비밀정보 검사·제외·파일/총량 제한을 유지한다. 로컬 삭제/변경은 Managed 사본의 자동 변경/삭제를 일으키지 않는다.

기본 보관은 명시 archive까지이며 archive도 이력은 보존한다. 이전 버전 복원은 새로운 revision이고 과거 bytes/revision을 덮어쓰지 않는다. 영구 소거/기간별 법적 retention 정책은 이번에 구현·가정하지 않는다. 연결 해제는 추가 읽기/쓰기 차단이며 삭제가 아니다. 재연결은 별도 명시 작업이다. Raw Source 사본·소유권·version 무결성은 기존 Ledger의 트랜잭션/CAS와 source hash 및 private immutable blob로 검증한다. 노트 원문은 명령/Authority/Gate 입력으로 해석하지 않는다.

Context 준비는 scoped 검색·현재 hash/version 확인과 미검증 Raw 배제까지다. 검색은 INCLUDED/APPLIED가 아니며, Preview/import는 Agent usage consent가 아니다. Provider/독립 Review 및 보호 채택이 차단된 상태에서 실제 활용/개선 성공을 주장하지 않는다. Local Runner는 여전히 없고 기존 Provider 인증을 중계하지 않는다.

### 실제 저장/변경 계약

- Gateway `managed_sources(owner_id, project_id)`가 제품 등록 표면이다. Web은 기존 principal의 company/principal identity, exact Project grant와 `knowledge.manage` scope를 사용하며 owner/root를 요청에서 받지 않는다. `deploy/knowledge_workspaces.json`의 `managed_project_ids`가 빈 현재 운영에서는 저장이 비활성이다. 배포 allowlist는 고객 권한이 아니고 auth scope도 배포 허용을 대신하지 않는다.
- 저장 위치는 Company repo 옆 `customer-knowledge/<control-root SHA prefix>/<owner+Project SHA>/`다. Company repo/Vault, 고객 source, linked Vault와 분리한다. 디렉터리 0700/동일 OS owner, blob 0400, 각 component O_NOFOLLOW, hardlink/특수 파일 거부다. 원문은 generated Source ID의 immutable JSON envelope에만 들어간다. Ledger source hash는 envelope bytes, head/revision hash는 원문 bytes를 검증한다. 소유권·Project·path·version·source identity도 대조한다.
- store revision token + 선택 파일별 base version/hash를 승인에 결속한다. BEGIN IMMEDIATE 안에서 재확인하고 append-only Source/Revision과 head를 함께 commit한다. 충돌은 409이며 자동 overwrite하지 않는다. 미커밋 blob만 rollback cleanup한다. crash 후 기존 command receipt가 pending이면 자동 재실행하지 않는다. orphan 복구/영구 소거는 미구현이다.
- 같은 경로/내용은 새 내용 revision을 만들지 않는다. 대소문자 충돌은 거부한다. 모호한 동명 stem 링크는 edge를 만들지 않는다. 복원은 이전 bytes/hash를 검증한 새 revision이다. archive는 inactive 표시이며 연결 중에는 이력을 읽을 수 있고 graph/context에서 제외한다. disconnect는 읽기/변경을 거부하고 reconnect는 명시 승인이 필요하다. 로컬 변경/삭제는 어떤 서버 revision도 자동 생성/삭제하지 않는다.
- import당 1–20개, scope당 80 logical entries, 원문 파일 24KB, scope history 8MiB의 개발 안전 상한이다. GUI preview는 기존 20개/10KB와 HTTP 16KB 상한을 유지한다. 범용 요금/retention 정책이 아니다. 알려진 secret 패턴과 sensitive/conflict/hidden paths를 거부하지만 포괄적 DLP나 encrypted-at-rest를 보장하지 않는다. 민감 자료는 가져오지 않도록 승인 화면에 표시한다.
- 같은 Ledger라도 `customer-managed-raw`/`managed-*`를 Company source 검색·canonical provenance·growth/운영 Web projection에서 제외한다. reserved `mkn-` ID는 Company candidate/commit에 넣을 수 없다. 원문의 `status: canonical`은 신뢰하지 않는다. 기존 Company 데이터/키/상태를 이동하거나 재작성하지 않는다.
- GUI는 기본 선택이 없다. 선택 원문의 plaintext 사본/history/영구 삭제 미지원 정책에 별도 동의해야 저장한다. 저장 후 Gateway를 재조회한다. 임시 preview 원문은 메모리에만 보관하며 Project 변경·refresh·탭 비활성·권한 오류에 비운다. 15초 metadata 재검사와 다음 요청에서 권한/epoch 변경 시 캐시를 제거한다. 이미 읽은 bytes/사용자 screenshot을 소급 회수하는 보장은 없다. 서버는 새 요청과 IO 후 다시 권한을 검사한다.

### Local Runner / Context 연결의 다음 경계

실제 코드에는 `supervisor/runner.py`와 격리된 `harness/verification_test_runner.py`만 있고 고객 PC의 authenticated Vault service는 없다. browser file selection은 snapshot upload이지 영구 Linked Source/OS path 권한이 아니다. Runner는 **MISSING**, 지속 sync는 **BLOCKED**다.

후속 Runner에는 기존 scoped HumanPrincipal/Project 자격에 로컬 사용자가 고른 opaque folder binding/revocation epoch를 결속하는 계약이 필요하다. 서버 임의 client 경로/현재 cwd 추론은 금지다. 로컬 loopback/Unix socket 경계, 인증·정확한 Origin allowlist, 경로 정규화/O_NOFOLLOW, 명시 파일 manifest/hash, bounded read, 변경·삭제·동시 수정 검출, 철회 후 추가 읽기 거부가 선행이다. 이 인증·OS 경계를 구현하기 전 daemon/API를 외부에 열지 않는다. Provider native login/token을 수집·중계하지 않는다.

현재 `context-preview`는 기존 검색기로 own Project/owner Raw의 exact ID/version/hash를 최대 5개 **조회 metadata**로 보여준다. Raw/archive/integrity failure/disconnected source를 Agent context로 포함하지 않는다. `included=[]`, `agent_application=NOT_RUN`, reason을 명시하고 가짜 `knowledge_reuse`/APPLIED event를 기록하지 않는다. 기존 Context Compiler의 customer fallback 차단과 필수 assurance는 그대로다. 고객 canonical namespace, Task별 사용 동의, exact revision provenance, 실제 RuntimeAssignment inclusion 및 독립 outcome이 준비된 뒤 기존 compiler/reuse 계약에 연결한다. 저장 증가나 검색 자체로 Evolution 개선을 주장하지 않는다.

2026-10-15. Knowledge 계약의 정본은 기존 `knowledge/schema.py`, Ledger와 Gateway다. 이 문서는 MVP 연결 감사이며 새 Memory/학습 정본이 아니다. 고객 Provider 정책은 [CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md)를 따른다.

## A. 실제 시작 상태와 호출 경로

HEAD ff3dd596b5b8f2d1996a906965ea02c2642c2a5c, feature/context-efficiency, dirty worktree 보존. Session cs_1ee926f7be5b444f88a0bc8ab9e35f35, 시작 version 545, checkpoint cp_4dd684d278c54dc0aa1e8f357b017fcf. SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED 2/2. 실제 `company knowledge status`는 /srv/ai-company/brain 사용, notes 34/canonical 33/sources 2, open conflicts 0을 반환했다. wiki 폴더도 존재한다. 운영 Vault 초기화/수정, Sync 변경 또는 모델 호출은 하지 않는다.

`company knowledge` → knowledge.cli → Gateway → Vault + 기존 harness.db의 Knowledge Ledger. `company bootstrap` → compile_working_set → 기존 ContextPlanner의 HOT/WARM/COLD. `context_efficiency.execution` → 동일 compiler → Supervisor/RuntimeAssignment. `harvest` → Experience judge → submit/validate candidate → 별도 independence/cooling/conflict 검토 → promote. `outcome`은 exact revision/application과 관련 canonical quality check를 결속한다. 기존 Web KnowledgeSource는 전체 Company Ledger의 작은 참조만 내보내므로 고객용으로 재사용하면 안 된다.

| 감사 항목 | 판정 | 근거/한계 |
|---|---|---|
| Vault init/layout, Markdown/frontmatter/schema, optimistic revisions | VERIFIED_EXISTING | bootstrap/vault/schema/Gateway 및 기존 집중 회귀. Company Vault 운영 read도 확인 |
| Ledger/link/conflict/supersede | VERIFIED_EXISTING | knowledge_*, Gateway의 validation/commit/reconcile; 새 DB 없음 |
| lifecycle | VERIFIED_EXISTING | note candidate/canonical/superseded/archived, candidate CANDIDATE/VALIDATED/PROMOTED/REJECTED/SUPERSEDED. Raw는 sources. 용어 맞추기용 상태 추가 안 함 |
| trust/outcomes | VERIFIED_EXISTING | provisional/established/contested는 별도 파생 판단. 참조 횟수로 승격하지 않음 |
| 검색/Context/Working Set | VERIFIED_EXISTING | search/context/planner. Vault 장애 fail-soft. 고객 범위는 별도 미완료 |
| Harvest/typed Experience/독립 Lesson review | PARTIAL | 코드·과거 실제 review와 실패 이력 존재. 이번 실제 모델 실행/승격은 BLOCKED |
| Registry capability/manifest version | VERIFIED_EXISTING | registry 모델/검증 및 기존 RuntimeAssignment. Registry 상태는 model 성능 향상 점수가 아님 |
| 동일 조건 Agent/Skill 전후 성능 평가 | MISSING | 결과 없는 개선율 생성 안 함. NOT_MEASURED |
| 고객별 영속 Knowledge authoring/승격 | PARTIAL | opt-in Raw 사본/소유권/버전 구현. 고객 semantic candidate/validated/canonical 승격 및 운영 활성화는 미완료 |
| 인증된 고객 Local Runner | MISSING | Supervisor runner는 서버 Agent 실행기이지 고객 PC folder service가 아님 |
| 지속 로컬 폴더 연결/자동 sync | BLOCKED | Runner/OS permission/revocation 계약 없음. 브라우저 snapshot 미리보기와 구분 |
| 고객 GUI/Graph | PARTIAL | 아래 bounded read-only 연결부터 구현. Company 전체 Vault fallback 금지 |

## B–F. 이전 읽기 전용 연결 계약 — 위 영속 확장과 함께 유지

새 DB/engine 없이 기존 Gateway의 read-only scoped projection을 사용한다. Control-plane 설정의 Project별 Vault root 및 정확한 note ID allowlist만 사용하며 기본 설정은 비어 있다. Company Vault/control-plane/customer source와 겹치는 root 및 다른 Project와 겹치는 root/ID는 거부한다. 브라우저가 서버 source_root를 정할 수 없다. 기존 인증된 HumanPrincipal Project grant가 먼저 적용되고, 파일은 심볼릭 링크를 따라가지 않는 bounded reader로 읽는다. DB는 read-only/query-only이며 GET이 revision/충돌/승격을 만들지 않는다. 잘못되거나 변경된 파일은 STALE/오류로 표시한다.

로컬 폴더는 명시 선택한 Markdown 파일의 **브라우저 snapshot 미리보기**부터 제공한다. 원본 쓰기 API가 없고, 서버에는 명시 consent 후 bounded 텍스트만 transient preview로 보낸다. dot/config/credential/conflict 파일과 알려진 secret은 제외/거부한다. 파일 경로는 상대 경로만 허용한다. continuous access, symlink 정보 보장, 영속 import/자동 변경 감지 또는 canonical 승격으로 부르지 않는다. 재선택 snapshot 비교로 변경/삭제를 표시하며 disconnect/Project 변경 시 메모리를 비운다. Local Runner의 OS 경계는 미구현/BLOCKED다.

Graph는 실제 wikilink/Ledger link, scoped Task source, scoped Evidence source, supersedes 및 exact APPLIED/reuse 이벤트만 사용한다. 후보/검증되지 않은 노트와 browsing은 실행 context 권한이 아니다. Agent 개선은 NOT_MEASURED이며 수집량을 점수로 바꾸지 않는다. 고객 작업의 Context는 Company 전체 Vault로 fallback하면 안 된다. 고객 scoped retrieval/approval/runtime binding이 준비되기 전에는 fail-soft unavailable로 유지하고 필수 assurance context는 기존대로 보존한다.

## G. 공식 Obsidian 범위

| 기능 | 공식 근거/조건 | 이번 실제 연동 |
|---|---|---|
| Local Markdown Vault | [파일 저장](https://obsidian.md/help/Files+and+folders/How+Obsidian+stores+data): 일반 로컬 파일. Obsidian 설치 없이 Markdown 탐색 가능 | 임시 folder/snapshot 및 read-only path 시험. 운영 Vault 수정 없음 |
| Desktop CLI | [CLI](https://obsidian.md/help/cli): installer 1.12, 현재 안내 1.12.7+, General에서 활성화, desktop app 필요. `obsidian help`, `search`, `read` | NOT_RUN. 서버 headless runner로 오인 안 함 |
| Headless | [Headless](https://obsidian.md/help/headless): open beta, Node 22+, `ob login`은 해당 client의 계정 인증 | NOT_RUN. 인증/설치/계정 조회 없음 |
| Headless Sync | [Sync](https://obsidian.md/help/sync/headless): 유효 Sync 구독, `ob sync-list-remote`, `sync-setup`, `sync`, `sync-status`, `sync-unlink`. 암호화·충돌/백업 주의 | NOT_RUN/BLOCKED. 기존 Syncthing을 바꾸거나 동일 Vault에 중복 적용하지 않음 |
| Plugin API | [Vault](https://docs.obsidian.md/Plugins/Vault): 앱 내 Vault 읽기/쓰기 API, remote SaaS OAuth 아님. [개발 정책](https://docs.obsidian.md/community-directory/developer-policies) 별도 준수 | NOT_RUN, plugin 생성/배포 안 함 |
| 제3자 OAuth / 공개 remote Vault API | 공식 문서에서 상용 제3자 OAuth client 등록/범용 원격 Vault API 계약 확인 못 함 | UNSUPPORTED. `ob login`으로 제공 가능하다고 추론 안 함 |

일반 로컬 Markdown 호환성은 Obsidian 서비스 재판매/계정 접근 권한을 뜻하지 않는다. Headless의 실제 상용 배포/서비스 사용 조건은 선택 도입 전에 별도 확인한다. CLI 존재 여부만으로 계정·구독·사업자 허용을 확인했다고 주장하지 않는다.

[현재 License overview](https://obsidian.md/license)는 개인·상업·비영리 사용 모두 무료이며 paid Commercial license는 선택이라고 명시한다. 이는 제3자 OAuth/remote API 계약 또는 서비스 재판매 허가와는 다르다. 일반 파일 읽기에 계정·Sync 구독을 요구하지 않는다.

### 구현 경계와 남은 제품 작업

- 새 `knowledge/workspace.py`는 기존 schema/parser·Ledger의 bounded read-only projection이다. Gateway가 공개 표면이고 DB 추가·초기화·migration·promotion을 수행하지 않는다. 파일/폴더 component마다 openat/O_NOFOLLOW를 사용하고 symlink/hardlink/비일반 파일·외부 편집·삭제는 현재 Knowledge로 반환하지 않는다. note 최대 80, 파일 24KB, 합계 512KB, revision 최근 50/candidate metadata 최근 20/reuse 최근 100 per note다. 서버 연결은 신뢰된 배포 설정 `deploy/knowledge_workspaces.json`에서만 받고 default는 빈 상태다.
- `web_control_plane/knowledge.py`는 기존 `_authorize`/HumanPrincipal/Project grant와 같은 DB의 SQL을 사용한다. GET과 명시 consent의 transient POST만 있고 credential·Provider·Claim·승인·승격 mutation은 없다. 이 파일은 기존 read-only Task Detail/Knowledge advisory와 같은 import-frontier로 분류한다. 실행 안전 판정 또는 baseline/adoption scope를 넓히는 방식으로 처리하지 않는다. 변경된 보호 server/context 코드는 여전히 미채택이다.
- 브라우저 folder input의 File API는 선택 파일 bytes만 제공한다. 이 경로는 OS symlink metadata를 증명할 수 없으며 Local Runner의 경로 보장으로 주장하지 않는다. 경로가 서버 파일 접근을 일으키지 않고 transient text로만 처리된다. UI 미리보기 한도는 Markdown 20개/10KB이며 기존 HTTP 16KB 상한을 유지한다. 민감정보 탐지는 알려진 패턴뿐이고 포괄적 DLP 보장이 아니다.
- Experience와 Lesson Candidate는 기존 `type: experience`/candidate의 같은 정체성이다. 별개의 두 노드를 꾸며 Experience→Lesson 선을 만들지 않는다. typed supersedes가 없는 legacy 본문은 lifecycle/history 및 실제 Knowledge link만 보여주고 새 의미를 추정하지 않는다. Agent↔Knowledge는 exact Agent/RuntimeAssignment version 결속이 없으면 만들지 않는다. 화면은 개선 NOT_MEASURED와 실제 scoped reuse stage/revision/history만 보여준다.
- 고객 store self-service 생성·영속 쓰기·후보 생성/승격, Obsidian 원본 열기의 로컬 identity binding, OS Runner의 auth/Origin/path/revocation, 실제 Agent/Skill 버전별 평가와 승인된 고객 Context inclusion은 미완료다. 설정 기반 기존 store의 조회와 브라우저 미리보기를 이 기능들의 완료로 확대하지 않는다. Company 공용 Ledger의 고객 authoring namespace가 검증되기 전 live 고객 store를 활성화하지 않는다.

## 다음 선행 조건

고객별 영속 store namespace/authoring과 적법한 연결 소유권 → 동일 Gateway의 candidate/provenance 검증에 연결 → 실제 고객 usage 계약/공식 Provider → 독립 Review → outcome 평가. 현재 내부 maintenance 비용, protected adoption 및 고객 AI 연결 차단은 그대로다. 결정적 조회/그래프에 유료 API를 요구하지 않는다. 전체 T4와 실제 Agent 개선 증명은 NOT_RUN/NOT_MEASURED다.
