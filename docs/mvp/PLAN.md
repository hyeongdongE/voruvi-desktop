# AI Supervisor 기존 코드 확장 계획

## 현재: GitHub Private 이전 준비 / Windows Remote SSH 우선

실제 시작 state581. 기존 origin은 read-only GitHub metadata에서 Private 확인.
UID996 canonical DEV 성공은 user report + 읽을 수 있는 Fixture trace의 Task/
Claim/Context/Evidence·3 pidfd/cgroup REMOVED/GateDENY로 범위를 구분해 기록한다.
Root 원문0600은 현재 계정에서 읽지 않으며 old FAIL/UNKNOWN/PASS 불변.

현재 Push는 BLOCKED:32 commits/362 history+index blobs 검사에서 역사적
`_workspace/harness.db` SQLite8버전/31commits가 확인됐다. 기존 Git DB 추적은
해제하지 않았고 .gitignore만으로 과거 blob이 제거된다고 주장하지 않는다.
민감값 후보43건은 테스트/코드 오탐을 포함하며 실제 유효키라고 단정하지 않는다.
로컬 redacted audit/ignore·LF/문서/PR template/비활성 CI안을 구현했다.

[이전 정본](GITHUB_MIGRATION.md) 및 [Windows 안내](../development/WINDOWS.md).
다음은 원본 보존+별도 migration copy의 이력 정제 방식과 Private 대상/ref에 대한
명시적 결정이다. 원본 history rewrite/commit/staging/push/remote 생성은 수행하지
않는다. A Remote SSH는 기존 Linux 작업 환경을 그대로 쓸 수 있고 B WSL은 별도
setup 안내만 준비, clean source 확인 전 clone/DB 전달은 차단한다. GitHub PR/CI는
TrustRoot adoption/Root Worker/Gate/독립 Review가 아니다. 보호 차단 유지.

## 현재: 실환경 Bubblewrap parent 권한 수리 후 ONE canonical 재검증 준비

state579에서 관리자 minimal Bwrap PASS(UID1001/Python/dir0755/tmp1777)를
canonical E2E 성공과 분리한다. 새 /run/ai-canonical-worker-fp4rvvy9/result.json의
UNKNOWN 및 db687d Frozen은 보존한다. fixture_command에 private /usr,/lib64를
명시적0755로 먼저 만든 뒤 기존 readonly bind하도록 최소 수정했다. 새3개 포함
집중98 PASS, Root actual 실행은 하지 않는다. 다음 의존성은
[새2c0ee113 일회성 관리자 TEST](CANONICAL_WORKER_BWRAP_RETEST.md) 결과의 exact
Task/Claim/Context/Evidence·실UID996·namespace/cgroup 종료/GateDENY 확인이다.
설치/서비스 재시작/보호 adoption/LIVE는 범위 밖이며 기존 차단을 유지한다.

## 현재: 실제 관리자 canonical TEST의 초기 IPC 종료 진단

state577 이후 관리자3a5eac TEST는 BLOCKED였다. 과거 NOT_RUN 준비 기록은
이력으로 보존한다. Root private /tmp가 기본0755/Root 소유인 채 setpriv1001로
전환되는 경로 결함을 찾았다. DEV에서 쓰기 거부를 재현하면 실제 frozen
administrator_scenario가 tempfile 실패→첫 IPC EOF로 종료하고, private tmp1777
수정만으로 실제 인증된 Task/Claim/Context 요청까지 복구됨을 비교했다.
기존 Root stderr 자체는 미보존이므로 과거 정확한 traceback은 UNKNOWN이다.
출력/exit code를 모든 실패 경로에 보존하고 Fixture namespace 종료 proof와
Worker exact-unit proof를 분리한다. 현 정책/실행기/서비스는 재작성하지 않는다.
[진단 정본](CANONICAL_WORKER_IPC_DIAGNOSIS.md)의 새 소스/pins만 관리자가 검토하고
ONE 일회성 TEST로 actual Root/UID996 경계를 검증한다. Codex는 실행하지 않는다.
추가 오류가 나오면 원본 stderr와 phase로 해당 원인만 수리, blind retry 금지.
현재 Gate/Review/credential/adoption/LIVE/T4 차단은 그대로다.

## 현재: 관리자 canonical TEST 직전 최종 점검 완료

state575의 마지막 감사에서 missing expected_worker/default 경로를 수리하고
mutable Fixture import와 guardian 실패/외부 timeout 경계를 제한했다. 기존
canonical Harness·Task·Knowledge·Evidence·Gate는 재사용, 정책/운영 전환 없음.
집중83 PASS이며 actual UID996 실행은 NOT_RUN이다. 추가 기능/반복 감사 대신
[새3a5eac… 일회성 명령](CANONICAL_WORKER_FINAL_AUDIT.md)을 별도 관리자에게
인계한다. 기존9ea9ea command는 superseded, frozen/result/Evidence는 보존한다.
다음은 실제 출력의 canonical lineage/Kernel cleanup/GateDENY 확인이며 그 전
Credential Isolation/Review/adoption/LIVE/T4 차단은 그대로다.

## 현재: Canonical Task-to-Worker Integration

state573 기준 기존 설치/5개 PASS/새 cancel-only PASS(관리자 전달)를 보존하고
OS 준비를 반복하지 않는다. 기존 Task/Company approval/verification_contract/
Dispatcher/Claim/Unit/Context/Gateway/sandbox/Evidence/Gate에 최소 dedicated
transport와 internal service-manager port를 연결했다. 개발 UID1001의 실제
canonical IPC 실행·변조/철회/소실 UNKNOWN·GUI를 검증한다. Root output을
Authority로 취급하거나 untrusted TEST를 trusted Test/Review로 승격하지 않는다.

다음 선행 조건은 [일회성 관리자 canonical TEST](CANONICAL_WORKER_INTEGRATION.md).
실제UID996 종단은 NOT_RUN이며 현재 개발 계정의 무권한 Root 전환/Worker bus
부재를 우회하지 않는다. 설치·sudoers·지속 service/listener·운영 활성화 없이
frozen guardian과 승인된 disposable Task로 같은 Harness loop를 시험한다.
성공 출력 수신 후 Root proof/Claim/Context/Evidence를 조정하고 dedicated UID
failure-path matrix를 검증한다. 생산 전환/실제 AI/auth/독립 Review/보호 adoption은
각 기존 별도 절차가 필요하다. TAMPERED/Task373/LIVE/cost 차단을 유지한다.

## 현재: detached cancellation 독립 종료 증거 재검증

사용자의 실제 UID996 시험5 PASS/취소FAIL 및 전체FAIL을 보존한다. `systemd-run`
코드0은 취소 판정 근거가 아니다. 기존 finite TEST 도구의 pidfd/namespace/
start ticks/exact unit invocation/stop ack/recursive cgroup 증거를 보완했다.
개발 계정44 tests PASS는 새 UID996 재검증을 대체하지 않는다.
[새 해시·취소1개 재검증 명령](WORKER_CANCELLATION_VERIFICATION.md)을 관리자에게
인계한다. 원본 Root source/result는 read-only 보존하며 새 Root target과 새
artifact만 쓴다. 원본5개 성공을 중복 실행하거나 전체6 PASS로 재분류하지 않는다.
실제 결과 수신 후 다음단계의 current Claim/Contract/Commit/Knowledge/Context
lease와 기존 Launcher/backend의 동일 종단 경로를 연결·검증한다. Root 진단은
Task completion/Review/Gate가 아니며 현재 protected/adoption/cost/LIVE 차단 유지.

## 현재: 실제 Worker 설치 이후 Launcher 검증

실제 state567을 기준으로 OS 설치는 완료된 사실로 재조회했으며 반복하지 않는다.
현재 UID996/GID988와 Root native 전체 files/hash를 확인했다. 기존 C exit1은
유지하며 Harvest 정상 timer cycle 증거를 별도 연결한다. Dispatcher는 과거
BudgetExhausted5/4 이후 실패, 현재1/4이며 승인 없이 운영 재시작하지 않는다.

다음 의존성은 [WORKER_LAUNCHER_VALIDATION.md](WORKER_LAUNCHER_VALIDATION.md)의
**관리자 일회성 TEST 실행**이다. 새 계정/설치/sudoers/Launcher 활성화가 아니다.
Root가 pinned source를 private copy로 검증한 뒤 기존 sandbox worker를 실UID996
개발 cgroup에서 검증한다. 현재 Actor1001로 그 결과를 대체하지 않는다.
그 결과 이후 current Claim/Contract/Knowledge/Commit lease와 기존 Launcher의
자원·취소/철회·crash/전체 descendant 경계를 연결한다. backend TEST만으로
canonical Launcher completion을 주장하지 않는다. 기존 adoption/Review/LIVE
차단 및 원자적 비용/UNKNOWN/Knowledge lifecycle을 보존한다.

## 관리자 인계: OS 준비 명령 (2026-10-16)

state565에서 root 작업 미수행을 재확인했다. 현재 우선 작업은
[완전한 관리자 A/B/C 명령](WORKER_OS_ADMIN_COMMANDS.md)을 별도 관리자 터미널에서
사전 검토·실행하는 것이다. frozen 소스/배포 파일을 root-private로 복사하고
해시를 재검사한다. 기존 --probe의 mutable repo imports를 실행하지 않는다.
Codex의 sudo 재시도·계정 생성·권한 변경은 하지 않는다. 실제 결과 수신 후
실UID 접근/CLI version·운영 보존 확인을 기록하고 기존 TEST Launcher의
Claim/Contract/Context·자원/취소/자식 정리 경로를 검증한다. OS filesystem PASS는
Launcher/LIVE/독립 Review/Gate 통과가 아니다. 기존 모든 P0 차단을 유지한다.

## 현재: Dedicated Worker OS Preparation — 2026-10-16

Founder가 계정/private home·제한 디렉터리·별도 trusted CLI 설치·TEST 검증에 한정한 OS 준비를 승인했다. 시작 canonical state563이며 실제 sudo 권한은 별도다. 현재 `aicompany`의 `sudo -n -l`은 암호 필요로 거절됐다. 승인 재요청이나 credential 탐색으로 반복하지 않는다.

| 단계 | 실제 수행/구현 | 상태 |
|---|---|---|
| 디렉터리 | absent/no-symlink ancestor 확인 후 worker-runs0711 및 private metadata3개0700, trusted UID/GID1001 생성·재조회 | VERIFIED_EXISTING. 실제 생성됨; Worker 계정/실행 준비 PASS는 아님 |
| 공식 배포 | Claude2.1.284 official key fingerprint/GPG manifest/native hash 일치; Codex0.160.1 official release/package/checksums digest 및 full native layout 검증 | STAGED_ONLY. Sigstore 도구 없어 signature NOT_RUN. operator 설치 변경 없음 |
| 관리자 준비 도구 | 기존 deploy/authority 아래 finite `prepare_worker_os.py`: default PLAN_ONLY, root --apply만 absent private account/home와 pinned root-owned full CLI layout, exact drift/링크/버전/해시 거절. optional 기존 access-only Worker probe | PARTIAL. root 실제 적용은 BLOCKED. Source/test tooling이며 설치된 Launcher/Provider 엔진 아님 |
| 실행 경계 | 기존 preflight/probe/고정 provider 경로 재사용. DB read/write 거부 검사·private group·empty credential env·same-UID credential risk 명시 | 실제 Worker UID 미존재로 OS proof NOT_RUN. metadata/Mock을 대체 증거로 쓰지 않음 |
| GUI/회귀 | 실제 서버 상태에 workspace-only/account·CLI·Launcher·인증 필요·AI 미승인·Review 차단 구분, 영한/desktop/mobile 실 Chromium | 신규 결과/증거는 STATUS. Gate/비용/UNKNOWN/Raw 동의 유지 |
| 다음 | 승인된 관리자 계정에서 frozen/hash-checked 준비 도구를 한 번 실행 후 실제 계정/CLI/access 결과 재조회 | **새 정책 승인 아닌 관리자 실행 필요**. 운영 Launcher/sudoers/service/인증/AI/adoption/Task373 unlock 제외 |

정확한 대상·고정 명령·영향·복구·관리자 실행 절차는 [Ubuntu readiness](UBUNTU_PROVIDER_READINESS.md)의 OS preparation 절을 따른다. 전용 Worker 계정만 생겨도 host /tmp·network·동일UID credential·child containment가 자동 해결되는 것은 아니다. 실제 Claim/Context/자원/철회/crash TEST와 정식 보호 소스 채택 전 customer Provider LIVE는 차단한다.

## 현재: Dedicated Worker & Provider LIVE Readiness — 2026-10-16

시작 canonical state561/기존 dirty tree와 Ubuntu Runner·Adapter·지식·GUI를 보존한다. 이번 요청은 전용 Worker 경계의 준비/검증이며 **OS 계정·설치·권한·서비스 변경은 별도 명시 승인 전 수행하지 않는다**. 운영 LEGACY를 자동 전환하거나 기존 DEFERRED hardening 전체를 재개하지 않는다.

| 순서 | 실제 이번 안전 단위 | 판정 / 다음 의존성 |
|---|---|---|
| A 감사 | OS 계정/그룹, repo/store/home/CLI metadata, 기존 launcher/workspace/Dispatcher 연결, 공식 배포·상용 인증 조건 | Worker/launcher/root 부재. aiworker는 privileged 계정. Canonical/credential 교차UID 거부 증명 NOT_RUN |
| B 진단·GUI | 기존 preflight에 무실행 metadata 진단, operator-only server projection을 기존 Runner API/영한 UI에 연결 | installed와 Worker-safe/고객 기기·인증·실행·Review/Gate 구분. 어떠한 launch grant도 생성하지 않음 |
| C 기존 코드 수리 | isolated Adapter의 exact start/terminal 결속·실제 terminal 오류 거절. isolated test freshness는 기존 no-follow scanner 사용, Worker Git를 trusted UID로 실행하지 않음 | TEST 단위 검증. root receipt ≠ current Claim/Contract/Knowledge admission·OS containment |
| D 결정적 종단 | 기존 Task/Contract/Claim/Context/Knowledge→실제 DEV Runner/sandbox/fake CLI→Test/Evidence/Gate DENY 재검증 | 같은 UID TEST 프로세스. 전용 Worker UID에서의 E2E/LIVE 증거로 승격 금지 |
| E 관리자 준비 | private Worker 계정/홈·workspace와 별도 root-owned 공식 native CLI 배포 | 대상/영향은 UBUNTU_PROVIDER_READINESS의 승인 요청안. 승인 전 미실행. 현재 staged launcher는 바로 설치/활성화하지 않음 |
| F 미완료 실행 경계 | 기존 Claim/Unit/RuntimeAssignment 경로에 current Contract/Context lease 결속, OS 제한·취소/철회·crash/child containment 및 실제 UID 증명 | 정식 protected delta Review/채택과 관리자 단계 필요. 기존 8개 Harness validation route + shared native transport 경계 미해결을 유지 |
| G 최초 LIVE | 조건 충족 후 exact Provider/model/Task/Commit/Knowledge/권한·구독/전송·중지 조건을 고정한 1회안 | 현재 실행 가능한 승인안 아님. 별도 직접 인증·사용 동의, Codex 제품 자격 및 maintenance Review 비용은 독립 BLOCKED |

같은 차단을 코드/Review 반복으로 해결했다고 처리하지 않는다. 상세 감사·관리자 요청·LIVE 조건은 [Ubuntu readiness](UBUNTU_PROVIDER_READINESS.md), 실제 실행 결과와 실패 이력은 STATUS 최신 절이 정본이다. 새 서비스/DB/Runner/Authority/Gate 없음.

## 현재: Ubuntu Server Local Provider Integration — 2026-10-16

현재 Ubuntu Server만 개발/로컬 시험 환경으로 사용한다. 이전 별도 호스트/Windows/VM/Tailscale 작업은 이번 단계의 선행 조건이 아니며 구성하지 않는다. 시작 canonical state559를 조회·기존 dirty worktree를 보존했다. 상세 실제 설치/권한 감사와 LIVE 승인 조건은 [Ubuntu Provider readiness](UBUNTU_PROVIDER_READINESS.md)에 연결한다.

| 순서 | 이번 안전 작업 | 범위/차단 |
|---|---|---|
| A 설치·환경 | 실제 Claude2.1.284/Codex0.160.1 version/help, Claude native auth whitelist 상태·기존 sandbox/launcher 확인 | 일반 계정 관측이지 고객/Worker 자격 아님. Codex mode775 진단 거절 유지 |
| B/C Adapter | 기존 Claude bounded I/O 재사용, Codex opt-in stdin/events/cancel/revalidate/result bounds·엄격한 terminal 연결 | 기존 default/모델/재시도/비용 guard 유지. Provider launch profile 미활성 |
| D/E 실제 TEST 경로 | 승인 TEST source+Context→기존 Claim/Runner/OS sandbox→양 Adapter의 fake CLI→Test/Evidence/Gate deny | 원본 CLI/인증/네트워크 미노출. 실제 AI/독립 Review로 표시 금지 |
| F GUI | 명시적 local remember+share 동의, 기존 native auth poll에 최소 상태 관측·Project/고객 범위·TTL·철회 연결, 영한/실 브라우저 | device assertion 미검증·TEST badge·LIVE blocked. 새 DB/API engine 없음 |
| G LIVE 준비 | 기존 source adoption/maintenance Review funding, 안전 Worker 계정/Provider OS profile·공식 고객 인증/자격/usage-data consent | launcher/전용 Worker 계정 부재, Codex 파일권한/상용 자격 미확인. 승인 없이 setup/실호출 안 함 |

다음은 이번 서버의 **기존 보호 채택 및 안전 Provider 실행 경계** 선행 조건 해결이다. 사용자 직접 인증/모델·exact Task/data/사용량·비용 동의가 준비되면 명확한 1회 호출안을 제시한 후 승인받는다. 지금은 임의 호출·credential 복사·root 실행·API fallback 금지. 검증 수치/원문 Evidence는 STATUS를 따른다.

## 현재: External Runner / native Provider transport — 2026-10-16

시작 state_version557을 실제 조회했다. 별도 호스트가 없어 물리적 two-host 검증은 NOT_RUN/BLOCKED이며 네트워크를 공개하거나 보호/비용 차단을 해제하지 않는다. [별도 호스트 TEST runbook](EXTERNAL_RUNNER_VALIDATION.md)에 설정·절차·실패 조건을 연결한다.

- A/B: 기존 TLS·페어링·lease·sandbox·journal/재제출·untrusted Evidence 재사용. 새 Runner/DB/Control Plane 없음.
- C: 기존 Claude Adapter에 **opt-in** bounded streaming transport. stdin, metadata-only 실시간 이벤트, 취소/timeout/재인가 실패/출력 제한, process group 정리. OS sandbox/비용 상한이 아니며 기존 run 기본 경로·고객 실행 허가 불변.
- D: 기존 Adapter 공통 준비 계약에 명시 로컬 executable/hash/진단 동의 후 고정 version/status 명령을 추가. 원문 auth 출력은 버리고 whitelist 관측만 로컬 반환. Codex 상용 app-server/SIWC 자격 BLOCKED 유지.
- E: 기존 exact Context/Commit/Knowledge 검사와 Provider=None 실행 금지 보존. Provider 전달/Agent 활용/개선을 대역으로 완료 처리하지 않음.
- F: GUI에 로컬 진단·재인증/UNKNOWN 다음 행동 안내, 영한·desktop/mobile/기존 API 검증. 서버 auth는 NOT_PROBED, 가짜 login/다운로드/연결 버튼 없음.

다음 의존성은 승인된 별도 Linux TEST 호스트/HTTPS·현재 소스 채택, 고객 Provider 공식 자격/직접 인증·usage/data consent 및 OS profile이다. maintenance Review 비용은 별개다. 실제 결과/범위별 판정은 STATUS에 기록한다.

## 현재: Real Runner validation / Provider preparation — 2026-10-16

고객 PC와 Provider LIVE 완료가 아닌 **검증 범위 확장 + 기존 Adapter의 실행 전 준비 계약**이다. 이전 Runner·지식·GUI/Authority/Gate/비용 보장은 보존한다.

| 순서 | 구현·검증 단위 | 완료 범위 / 다음 조건 |
|---|---|---|
| A/B 연결 경계 | 기존 TLS 기본 검증/redirect 거부와 native session 재사용. 실제 loopback TLS terminator + 별도 Runner process 시험 | 동일 호스트 TEST만 검증. 별도 Linux 호스트·고객 PC/방화벽은 접근 환경 없어 NOT_RUN/BLOCKED. 공개/방화벽 변경 금지 |
| C 결정적 실행 | TLS pairing→Context→actual sandbox→Evidence, 통신 단절/저장 RESULT 재제출·Claim 중복 거절 | 기존 UNKNOWN/취소/철회 보장 유지. CP 재시작 복구는 별도 잔여 시험 |
| D 독립 검증 | 기존 승인된 새 Task 버전으로 같은 Commit의 CP 격리 테스트를 실제 재실행 | 원격 PASS 복사 금지. 새 trusted Test가 있어도 독립 AI Review/기존 completion 없으면 Gate DENY. 외부 CI adapter는 만들지 않음 |
| E/F Provider 준비 | 기존 Claude/Codex Adapter에 같은 read-only preparation 인터페이스. 명시 binary metadata/hash, Context 입력 provenance와 fresh lease 재검사 | 어떤 입력도 launch grant가 아님. 고객 auth/공식 entitlement·usage consent/Provider OS profile/보호 채택 전 실제 호출 BLOCKED |
| G GUI | 실제 서버 계약에 연결된 Provider/인증 미확인/기기 보고와 검증의 차이/재페어링 안내 | fake login/download 없음. 영한·desktop/mobile 실 브라우저 결과는 STATUS 참조 |

다음 외부 선행 조건은 승인된 별도 Linux 검증 호스트와 기존 maintenance Review/보호 채택 절차다. 실제 고객 계정 로그인·AI 사용·데이터 외부 전송은 별도 동의 후에만 한다. CLI 설치/로컬 hash를 원본 증명·상용 자격·구독 승인으로 승격하지 않는다. Provider별 공식 근거/판단은 CUSTOMER_OWNED_PROVIDERS, 신뢰 경계는 SECOND_BRAIN_INTEGRATION 및 VERIFICATION_EXECUTION이 정본이다.

## 현재: Customer Local Runner — 2026-10-16

기존 co-located Context 전달을 보존하고, **같은 Harness worker 아래에 Linux 고객 기기의 outbound transport adapter**를 추가한다. 아래 이전 Local Runner 절은 직전 단계 이력이다. 새 앱/DB/Task 엔진/Gate/인증 시스템은 만들지 않는다. 실제 고객 PC·Provider LIVE·최종 VERIFIED는 이번 DEV 시험과 구분한다.

| 단계 | 현재 구현 | 잔여 의존성 / 판정 |
|---|---|---|
| A 감사 | existing auth grant/session/audit/witness, Dispatcher/Claim/Unit, fixed profile, Context/Gateway, Test/Evidence/GUI 재사용 | canonical Claim은 CP 프로세스 소유. 원격 PID나 Agent assignment를 만들지 않음 |
| B Pairing | 기존 인증 사용자+Project 권한+명시 동의, owner/Project/device-bound private proof와 5분·3회 제한 일회성 code. 별도 30분 이하 native scope, 철회/만료 재검사 | DEV VERIFIED. live principal의 explicit runner scope/profile/adopted source 미설정. installer/자동 reauth 미구현 |
| C 전달 | 원격 기기가 TLS outbound polling. exact Task/계약/Commit/Knowledge/Context/Claim/Unit/기기 session/hash/권한/120초 만료, 시작·lease·종료 재검사 | CP restart 시 ephemeral transport 소실. 기존 Claim recovery 사용, 자동 replay 없음. CP에 sanctioned readable Git mirror 필요 |
| D 실제 실행 | 기존 Linux systemd/Bubblewrap unittest profile을 별도 DEV Python 프로세스가 실행. private client state/journal, 중복 방어, 중지, bounded report, 기존 Evidence | DEV VERIFIED. 원격 고객 OS의 실행 진위/teardown은 attested 아님. 반환 PASS는 신뢰된 Test로 Gate에 인정하지 않음 |
| E GUI | 실제 등록·heartbeat·동의·Task/Context 선택·취소·철회·결과/상세. 원본 브랜드/영한/mobile 유지 | Chromium 개발 시험. 운영 웹 restart/deploy 없음 |
| F Provider | 공식 native CLI 조건과 기존 cost-type 선언 유지. local-first도 상용 entitlement 면제 아님 | Claude 직접 인증/usage consent 및 Codex commercial client 자격 미검증. 내부 maintenance Review 비용/보호 채택 별개 BLOCKED |

다음 안전 작업은 고객 PC의 실제 Linux 설치/네트워크/재인증 시험과 server-restart 기존 Claim recovery 연결이다. 원격 결과를 기존 trusted Test로 승격하려면 **기존 보장을 충족하는 검증 출처**가 필요하며 device bearer 인증만으로 이를 충족했다고 처리하지 않는다. 별도 attestation 플랫폼이나 새 Review 엔진을 이 단계에서 만들지 않는다. 운영 enablement·Provider usage·보호 채택은 기존 승인 후에만 한다. 상세 정본 계약은 SECOND_BRAIN_INTEGRATION 최신 절과 STATUS다.

## 현재: Governed local Context delivery

이번 안전 단위는 **기존 control plane과 같은 호스트의 인증된 결정적 worker 어댑터**다. 고객 PC remote pairing/daemon, Provider 인증과 Agent 실행 완료가 아니다. 기존 PID-bound Claim/Unit을 원격 결과로 가장하지 않는다. 신규 앱/DB/Harness/Gate/Authority/인증 체계를 만들지 않는다.

| 단계 | 구현·검증 대상 | 남은 조건 |
|---|---|---|
| LR-01 기존 실행 재사용 | protected VerificationAdapter가 live HumanPrincipal + Project + start/manage 권한과 명시적 동의를 검사. scoped prepared Context를 정확히 재구성 | export JSON은 bearer 권한 아님. remote 고객 PC 연결은 미구현 |
| LR-02 패키지/실행 | Task/계약/Commit/Knowledge hash/owner scope/Claim/Unit/ephemeral runner/만료/고정 profile 결속, 실제 기존 sandbox의 read-only context mount + trusted receipt | adopted source·운영 profile·정식 고객 enrollment 없이는 live 차단 |
| LR-03 provenance/GUI | 기존 immutable Test Evidence의 수신·시작·종료 기록을 scoped Explorer에서 조회. 지식 변경/철회는 Test evidence freshness 재평가 | Agent delivery NOT_RUN, Review/OUTCOME_VERIFIED BLOCKED, improvement NOT_MEASURED |
| LR-04 실제 고객 실행 | 기존 Claim의 원격 executor/채널·폴더 권한을 정식으로 결속하는 최소 enrollment/transport, 공식 Provider 자격/직접 인증·usage 계약 | 다음 미완료 작업. 무단 API fallback/토큰 수집/서버 shell 실행 금지 |

결정 계약은 [SECOND_BRAIN_INTEGRATION.md](SECOND_BRAIN_INTEGRATION.md)의 Local Runner 절, 실제 결과와 한계는 STATUS 최신 절이 우선한다. 기존 보호 채택/Company maintenance Review 차단은 독립적으로 유지한다.

## 현재: 고객 Task Context 통합

기존 Gateway/Compiler/REUSE Ledger를 재사용하는 준비 경로를 구현한다. 검증 기준은 승인된 exact customer Task + own Raw 명시 동의/허용된 Canonical 검색 → 기존 Compiler/assurance → exact version/source/contract 참조 기록 → 변경 후 STALE → 실제 GUI 이력이다. Provider 없이 시험하며 운영 활성화·Review/채택 차단은 보존한다.

| 단계 | 현재 개발 결과 | 남은 조건 |
|---|---|---|
| Context 감사/권한 | Project-granted source와 private owner scope, lifecycle/hash 검증, 다른 Project Session 정보 제외 | 운영 store 및 공식 고객 runtime 미활성 |
| Task 준비/참조 | 기존 승인 계약과 Commit, Raw 별도 선택/사용 동의, WARM 발췌, existing Compiler와 필수 assurance, Ledger manifest/이력 | 실제 Provider 전달은 별도 sanctioned 재인증 adapter와 기존 Claim/Unit 필요 |
| 유효성/GUI | exact source/version, library/session/contract 변화와 supersession 파생, pre-execution 재검사, actual Task/Evidence 화면 연결 | 전달/활용/결과 개선은 NOT_RUN/UNKNOWN/NOT_MEASURED |
| 데이터 보존/삭제 | 원본/현재 copy/전 버전/Context 참조/backup 범위·tombstone/복구 조건 설계 | retention/legal hold 정책 확정과 별도 삭제 구현 전 운영 purge 금지 |

후속 안전 작업은 정식 고객 실행의 reauthorization/RuntimeAssignment에 이 manifest를 결속하는 adapter다. 현재 비용/entitlement/보호 채택 선행 조건을 만족하기 전 실제 Provider를 호출하지 않는다. 본문 참고자료로 Authority나 Gate를 변경하지 않는다. 상세는 `SECOND_BRAIN_INTEGRATION.md`의 Task Context 절이 우선한다.

## Customer-Owned Persistent Second Brain — 현재 실행 계획

이번 확장은 기존 읽기 전용 통합을 보존한다. [SECOND_BRAIN_INTEGRATION.md](SECOND_BRAIN_INTEGRATION.md)의 고객 소유 Raw Source 경계가 우선한다. 고객 canonical authoring이 없는데 Company namespace로 우회하지 않는다.

| 작업 | 실제 구현 및 완료 기준 | 남은 의존성 |
|---|---|---|
| SB-P01 소유권/영속 저장 | 같은 Ledger의 Source/Revision + 두 ownership/head metadata 표. owner+Project별 private raw copy, 명시 opt-in write에서만 schema 활성화 | 운영 allowlist 비활성. 보호 채택/정식 권한 설정 후 운영 검증 필요 |
| SB-P02 가져오기/변경 관리 | 선택·policy 동의·exact hash·store/note CAS·원자적 등록·중복 억제·새 revision 복원·archive·disconnect/reconnect. 원본 삭제와 서버 삭제 분리 | 영구 삭제/보관 기간 관리 미구현. 민감 데이터 수집 금지, 암호화 저장 제품화 별도 |
| SB-P03 기존 GUI 연결 | preview/linked/managed 구분, 개별 선택, 보관 범위 설명, 실제 재조회/graph/history, 버전·권한 변경 시 cache 제거, 영/한·mobile | 실제 OS 폴더 dialog/지속 파일 접근은 Runner 없이 보장하지 않음 |
| SB-P04 Context 사전 검증 | 동일 owner/Project의 현재 hash/version 검색 결과만 반환. Raw는 INCLUDED/APPLIED가 아니며 injection은 명령으로 해석하지 않음 | 고객 validated/canonical namespace·Task별 usage consent·기존 compiler inclusion/application 결속 미완료 |
| SB-P05 Local Runner | 기존 Supervisor runner가 고객 로컬 folder daemon이 아님을 확인. 통신/경로 경계 설계 | authenticated scoped local runtime이 없어서 지속 연결 BLOCKED. 새 daemon/credential proxy 생성하지 않음 |
| SB-P06 Evolution | 기존 Experience/Lesson/reuse/outcome 유지. 이번 저장은 Raw이지 Candidate/검증/성능 개선 아님 | 독립 Review·공식 고객 Provider·동등 조건 평가 전 NOT_MEASURED |

다음 안전한 개발은 고객 namespace의 검증·승격 계약과 Task별 사용 동의를 기존 Gateway/Context 계약에 결속하는 것이다. 운영 활성화, 실제 모델 호출 및 보호 채택은 별도 기존 선행 조건을 충족해야 한다. 테스트 통과로 이 차단들을 해소하지 않는다.

## Second Brain 통합 우선순위 — 2026-10-15

[SECOND_BRAIN_INTEGRATION.md](SECOND_BRAIN_INTEGRATION.md)에 기존 Gateway/Ledger/Harvest/Outcome/Context 및 고객 경계 감사를 연결했다. 이번 범위는 새 Memory Engine이 아니라 기존 Gateway의 읽기 projection과 GUI다. Provider 비용·Authority·Gate·채택의 기존 차단은 유지한다.

| 단계 | 의존성과 현재 결과 | 다음 완료 조건 |
|---|---|---|
| A Audit | 실제 Company Vault 34 notes, 기존 lifecycle·신뢰·outcome 경로와 테스트 드리프트 확인 | 최신 STATUS의 집중 회귀 참조. 파일 존재만으로 완료 판정하지 않음 |
| B Local Knowledge | 명시 동의한 브라우저 폴더 snapshot의 읽기/비밀정보 제외/변경 비교 구현. 서버 임의 경로 입력 불가 | 지속 Local Runner/자동 변경 감지는 BLOCKED. 영속 store/쓰기·승격은 미구현 |
| C Workspace | 기존 Project grant → Gateway exact note allowlist → read-only Ledger/안전한 파일 읽기 → 검색·본문·revision·오류 UI | 배포 allowlist는 빈 상태. 고객 self-service 연결과 영속 namespace 필요 |
| D Graph | 실제 Ledger/wikilink, scoped Task/Evidence, 명시 supersedes만 표현. node 선택·zoom/pan·유형 필터·모바일 목록 | Agent 사용 관계는 exact RuntimeAssignment/manifest/Skill binding이 준비된 뒤 확장 |
| E Context | versioned 고객 verification Task는 Company Vault나 임의 snapshot으로 fallback하지 않음. 기존 assurance context 보존 | 고객별 retrieval/명시 usage consent 및 exact revision inclusion을 기존 compiler에 결속한 뒤 허용 |
| F Evolution | 기존 Experience/Candidate/reuse/outcome 이력 조회, 개선 NOT_MEASURED | 실제 동일 조건 Agent/Skill 버전별 독립 평가 필요. 승격 Review 차단 유지 |
| G Obsidian | 공식 CLI/Headless/Sync/Plugin 범위와 조건 조사 | optional. 실제 login/sync는 NOT_RUN. 기존 Syncthing 변경 없음 |

안전한 다음 작업은 고객 영속 지식 소유권/namespace를 기존 Ledger에서 설계·시험하고, 승인된 프로젝트 binding의 self-service 경로를 연결하는 것이다. 현행 Company 단일 namespace를 완성된 고객 지식 저장소로 광고하지 않는다. Native Local Runner가 없는 상태에서 지속 동기화나 원본 편집을 흉내 내지 않는다. 실제 Agent 실행/검증 승격, 보호 코드 운영 반영은 기존 선행 조건 후에만 한다.

## 최신 Founder 사업모델 정정

AI Supervisor는 고객이 이미 사용하는 AI 개발 도구의 관리·오케스트레이션·검증 플랫폼이다. 월 19,900원은 관리 구독료 가설이며 무제한 외부 AI 사용료를 포함하지 않는다. 구독 연결, 고객 소유 metered API, AI 호출 없는 결정적 실행을 분리한다. 플랫폼 결제 API는 기본값이 아니다. Company 내부 유지보수 Review와 고객 모델 비용은 별도다.

[CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md)가 Provider 우선순위를 정한다. 기존 API 우선 제안과 고객에게 유지보수 API Project/예산을 먼저 요구하는 계획은 취소한다. API 비용 guard, Authority/Gate와 채택 절차는 유지한다. 공식 구독 자격/usage 계약 없이 USD 0 또는 고객 명의 문자열로 실행하지 않는다.

첫 안전한 구현은 기존 Adapter의 cost-type/연결 선언, scoped API/GUI 안내와 실제 deterministic Evidence의 유형 결속이다. 이후 Claude 원본 client의 공식 고객 직접 인증·고객별 runtime 계약, Codex 상용 partner/client 자격을 확인한다. 원본 client hosting과 자체 앱 OAuth를 혼동하지 않는다. 미지원·미설정 경로는 BLOCKED로 유지한다. 기존 고객 Task 생성/승인/테스트/결과는 보존하며 라이선스 변경·새 auth/DB/엔진/Worker Isolation은 만들지 않는다.

## 범위와 결정

정본 소스는 `/srv/ai-company/repo`, 키트는 `/srv/ai-company/AI-Supervisor-Audit-First-v5`에 유지한다. 기존 stdlib Python API와 SQLite, 순수 JavaScript/CSS 및 Playwright를 재사용한다. 새 앱, DB, 프레임워크, Provider 프로세스와 배포를 만들지 않는다. 원본 브랜드는 딥 그린과 웜 아이보리다.

이 문서는 상용화 작업의 실행 계획이며 기존 Harness 상태를 대신하는 Task DB가 아니다. 기존 완료와 BLOCKED 상태는 그대로다. SELF_INTEGRITY를 임의 갱신하거나 과거 후보를 재승인하지 않는다.

## 단계별 작업

## GUI 방향 변경 2026-10-15

기존 관리 화면 배치를 보존하는 제약은 취소한다. 기존 API, 인증, 명령과 Evidence 계약은 유지한다. 대표 화면은 왼쪽 작업 탐색, 중앙 자연어 요청과 실행 기록, 오른쪽 기준과 근거로 재설계한다. Office와 System은 보조 운영 화면으로 남긴다. 원본 로고, 아이보리 캔버스와 포레스트 그린을 브랜드 토대로 사용하되 패널 구조, 타이포그래피와 상호작용은 교체한다.

첫 구현은 실제 snapshot/Task Detail과 기존 인증된 업무 접수 명령을 새 화면에 통합한다. 서버에 없는 기준 수정 승인, 영속 후속 대화와 재검증을 작동하는 것처럼 표시하지 않는다. 다음 P0에서 정확한 버전 승인과 비용 예약을 연결한 뒤 활성화한다. 영어가 기본이며 한국어 라벨 사전을 분리한다. 실제 브라우저에서 빈 화면, 긴 기록, 오류, 키보드와 작은 화면을 확인한다. 기존 조회 기능은 폐기하지 않는다.

| 작업 | 요구와 출처 | 수정 범위 | 의존성과 완료 조건 | 검증 |
|---|---|---|---|---|
| V5-A01 | 요청과 실제 근거를 한 화면에서 이해, USER와 PLAN p4/p5/p9 | 기존 static index, app와 styles | 기존 Task Detail과 snapshot 사용. 원본 요청, criteria, Findings, run/evidence 이력, 오류와 빈 상태를 표시. Task 완료와 현재 검증을 분리 | Node unit, 실제 API 연결과 Chromium 5개 viewport, 저장소 무변경 조회 |
| V5-A02 | 새로고침과 선택 복원, USER와 GUI-07 | 같은 작업 공간 | A01 뒤 URL의 정확한 task ID 복원, 늦은 응답이 다른 Task를 덮지 않음. 조회 및 새로고침은 GET만 | 응답 역전, 실패 재시도, reload, XSS와 키보드 시험 |
| V5-A03 | 명시 기준과 승인, PLAN p4와 AC-06/16 | 기존 work_request와 sanctioned command 계약의 최소 확장 | A01/A02 이후 server-side version, owner, target 및 승인 경계 설계. 보호 코드 변경은 기존 채택 절차 필요 | stale/cross-scope/무승인 부정 시험과 현재 완료 계약 회귀 |
| V5-B01 | 유료 호출 이전 비용 통제, PLAN p7과 COST-01/02/03 | 현행 영속 상태와 Provider 경계의 연결 | 고객 소유권, 예약 및 정산 정책이 명확해진 뒤 합성 비용으로 검증. 실제 과금 금지 | 동시 예약, timeout 불명확 청구와 중복 정산 시험 |
| V5-B02 | 영속 대화와 실제 AI 제안/설명, USER와 GUI-02/05 | 기존 Session/Provider 연결 | B01, 승인된 공식 연동과 예산이 선행. TEST는 LIVE 증거 아님 | 기준 초안과 근거 연결, 설명이 검사 실행을 발생시키지 않음 |
| V5-C/D | 검증 신뢰성과 변경 후 재검증, PLAN p4/p8 | 현행 Harness와 freshness 연계 | 정상 및 결함 과제를 승인된 격리 경로에서 실제 실행. 과거 결과 보존 | 실제 변경 대상, 0 tests/skip, 변조, 재시작과 중복 이벤트 |
| V5-E/F | 외부 GUI 베타와 유료 준비, PLAN p9/p11/p15 | 최소 GitHub 연결, 고객 격리, 상품 및 결제 연결 | 실행 격리, 소유권, 실연동과 원가 검증 필요. 공개와 실결제는 별도 승인 | 고객 GUI journey, 디자인 전체 기준과 결제 샌드박스 |

자동 코드 수정은 OPTIONAL 기본 비활성이다. 범용 앱 생성, Marketplace, Product Twin과 Guardian, 자율 배포와 복구는 DEFERRED다. 기존 안전 기능을 축소하여 단계 완료로 처리하지 않는다.

## 첫 구현 경계

## P0 연결 현황 갱신

### 현재 우선순위: 채택 / 비용 / 실제 Review 분리

최신 조사에서 공식 SDK 단일 요청 경로를 조건부 대안으로 구체화했다. [PROVIDER_REVIEW_DECISION.md](PROVIDER_REVIEW_DECISION.md)의 API 계정/Project와 유지보수 총예산 결정, 실제 비용 보장 증명 및 7-file MVP scope proposal이 선행이다. 이미 존재하는 guard를 반복 수정하지 않는다. 이번 독립 작업은 기존 scoped API의 실제 Review blocker를 GUI에서 원인/필요 조치로 설명하고 stale/언어 전환/모바일 회귀를 확인하는 것이다. SDK 설치, 유료 실행, Task 373 해제, 후보 생성과 채택은 하지 않는다.

이번 선행 작업은 [채택 의존성 감사](ADOPTION_REVIEW_DEPENDENCIES.md), 비용 guard 우회 차단, exact Test/Evidence의 read-only Review target preflight, UNKNOWN 비용의 완료 Gate 차단과 GUI Test/Review/최종 완료 구분이다. 새 Review 엔진이나 성공 기록을 만들지 않으며 TEST worker에 Agent producer를 붙이지 않는다.

Task 373의 옛 후보는 current delta를 충족하지 않아 retry 해제로 해결되지 않는다. 새 결정 코드 다섯 파일의 보호 의존성을 보완하되 baseline은 갱신하지 않는다. 현재 MVP 변경이 기존 승인된 adoption scope에 맞는지도 선행 확인하고, scope 검사를 넓혀 자동 채택하지 않는다.

다음 순서는 (1) 강제 가능한 유지보수/고객 Provider 비용·usage 계약과 별도 명시적 승인, (2) 허용된 exact protected delta의 fresh candidate + 실제 governed Review, (3) 인증 Web 채택 및 SELF_INTEGRITY OK, (4) 승인된 live Project profile, (5) 실제 producer/reviewer provenance와 full completion 검증이다. 선행 조건 전 유료 Review/최종 VERIFIED/상용화 완료는 BLOCKED다. 독립적인 결정적 실행·부정 시험과 기존 GUI 연결은 계속 검증한다.

### 결정적 실행 P0 확장

V5-C/D의 첫 profile인 `python-unittest-v1`을 기존 Dispatcher에 연결했다. control-plane allowlist, exact approved Commit/profile hash, 일회성 read-only snapshot, Bubblewrap namespaces와 systemd cgroup 제한을 사용한다. 기존 Claim/ExecutionUnit, atomic budget reservation, Test run과 Session Evidence를 재사용하며 Gate의 독립 Review를 면제하지 않는다. Web은 실행 request/cancel만 기록하며 고객 코드는 Web 프로세스가 실행하지 않는다. 상세 계약은 [VERIFICATION_EXECUTION.md](VERIFICATION_EXECUTION.md)다.

운영 profile allowlist는 빈 상태로 유지하며 TAMPERED 보호 소스와 Task 373은 변경하지 않는다. TEST store에서 실제 isolated test → Evidence → Gate DENY(Review 누락) 및 GUI 결과/재검증을 확인한다. 이것은 전체 VERIFIED 또는 운영 준비 완료가 아니다. 유료 호출은 [PROVIDER_COST_CONTRACT.md](PROVIDER_COST_CONTRACT.md)의 상한 결론에 따라 BLOCKED다.

다음 의존성은 기존 보호 코드 채택, 승인된 Project profile의 운영 연결, 보장 가능한 Provider 비용/usage 계약, 기존 독립 Review 및 build/regression completion 계약의 안전한 연결이다. 그 뒤 실제 고객 종단 VERIFIED를 검증한다. GitHub 셀프 연결과 영속 AI 대화는 이 경계 뒤에 유지한다.

V5-A03의 immutable Task 버전, Company 승인/Harness policy proof 및 source/Commit freshness를 개발 경로에 구현했다. 고객 작업 공간 모드는 Project-scope SQL 조회와 기존 전체 projection 차단을 제공한다. V5-B01은 새 versioned Tasks의 원자적 claim 예약과 usage 기반 정산을 구현했지만 공식 Provider 비용 상한 및 실제 사용량 연결은 BLOCKED다. 기존 LEGACY 전체가 예산 통제되었다고 표시하지 않는다.

GUI는 기준 저장 및 승인까지 실제 API로 연결했다. 승인되지 않은 버전 및 source 변경은 새 실행이나 현재 VERIFIED 근거로 사용할 수 없다. 실제 모델 실행/고객 코드 검증/재검증은 sanctioned 검증 profile, 비용 계약과 실행 환경이 선행해야 한다. 이 의존성이 없는 상태에서는 버튼을 비활성으로 유지한다. 이후 GitHub 연결 및 셀프 온보딩, 실제 AI 후속 대화, Project 예산 amendment와 전체 국제화를 이어간다. 보호 코드 채택과 배포는 별도 기존 절차다.

A01과 A02는 읽기 전용이다. 자연어 AI 응답이나 검사 시작을 흉내 내지 않는다. 기존 요청과 시스템 기록을 대화형 배치로 보여주며 기록 검색은 로컬 검색이라고 명시한다. 원시 실행 명령과 파일 URL을 실행하지 않는다. 승인과 해제는 기존 시스템 화면으로 안내하고 새 화면에서 대신 수행하지 않는다.

대표 화면은 현재 작업과 원본 요청을 중앙에, 기준과 결과 기록을 오른쪽에 둔다. 모바일은 두 패널 탭으로 전환한다. 기존 오피스 화면을 유지하며 기본 경로를 강제로 바꾸지 않는다. 기존 서버의 `img-src data:` 정책을 사용해 원본 로고만 inline 표시하므로 static 경로 허용 목록이나 보호된 서버 코드를 바꾸지 않는다.

되돌릴 때는 이번 static 변경과 추가 테스트만 역패치하고 기존 dirty 파일을 checkout하지 않는다. 운영 웹 서비스를 자동 재시작하지 않는다. 개발 검증은 명령 비활성 loopback 서버에서 수행한다.
