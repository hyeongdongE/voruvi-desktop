# 승인된 결정적 검증 경로

## 고객 Runner 결과와 독립 재검증 — 2026-10-16

현재 고객 Runner PASS가 Gate를 만족하지 못하는 이유는 `verification_execution.test_evidence_valid`가 **UNATTESTED_CUSTOMER_RUNNER**를 명시 거절하기 때문이다. device 인증·Context hash·report schema 확인은 출처/연결 검증이지 실행의 진위나 테스트의 독립성 증명이 아니다. `gate.review_eligible`의 exact Task/attempt/source·독립 producer/reviewer RuntimeAssignment와 현재 completion/budget 조건도 별도로 유지한다.

기존 control-plane 격리 profile을 **새 승인 Task 버전**에서 같은 exact Commit에 다시 실행하는 경로는 재사용할 수 있다. 이번 TEST는 remote report가 Test admission INELIGIBLE인 것을 먼저 확인한 뒤, 정상 draft(parent Task)→version2→명시 승인→request→새 Claim/Unit→scoped 새 Context→실제 CP sandbox Test/Evidence를 거친다. 새 trusted Test만 eligible이며 기존 remote PASS를 새 Task로 복사/승격하지 않는다. 그래도 독립 AI Review가 없으므로 Gate DENY다. trusted execution은 테스트 실행 출처의 신뢰일 뿐, 고객이 작성한 테스트의 품질/제품 요구사항 충족까지 자동 증명하지 않는다.

외부 CI를 사용하려면 회사가 통제하는 실행 identity/설정, exact approved Commit/profile/environment, scoped permissions/no production secrets, immutable artifact hash와 canonical Claim/Task association 및 receipt/Review 검증이 필요하다. 고객이 workflow/script/runner/artifact 또는 업로드 결과를 통제하는 CI는 자동 trusted가 아니다. 서명·GitHub check 이름만으로 admission을 추가하지 않는다. 현재 외부 CI 연결/권한/증거 admission은 **미구현/NOT_RUN**이며 새 CI/검증 엔진을 만들지 않는다.

완료 상태는 (1) 기기 실행 종료 assertion (2) 인증된 report 수신/immutable Evidence (3) CP의 독립 trusted Test 재실행 (4) 실제 독립 AI Review (5) 기존 Gate/완료 검증으로 나눈다. 앞 단계는 뒷 단계의 PASS가 아니다. source/criteria/Knowledge/권한 변경은 새 실행 전 다시 검사하며 과거 Evidence를 재작성하지 않는다.

## 현재 Review 연결 경계

`verification_execution.assurance_status`는 기존 Gate와 `validate.evaluate`를 매 조회에 재평가하는 읽기 projection이다. Test/Review/완료 검사와 budget settlement를 분리하며 새 상태 DB/Gate를 만들지 않는다. `require_review_target`은 현재 Task/Project/contract/Commit/source/Test run/immutable Evidence hash를 재확인할 뿐 모델 호출이나 Review PASS 권한을 부여하지 않는다. 유형이나 대상이 달라지거나 source/criteria/Evidence/Claim/Unit provenance가 사라지면 이전 target을 재사용할 수 없다.

현재 profile은 Provider 호출 0이며 이 승인으로 Review를 호출할 수 없다. 정식 Review의 실제 independent producer/reviewer RuntimeAssignment를 만들어야 하지만 결정적 test worker는 Agent producer가 아니다. 이 provenance와 별도 bounded cost/consent 경로가 미구성인 동안 Review는 BLOCKED이며 최종 VERIFIED도 BLOCKED다. 수동 PASS/모의 Review로 연결하지 않는다.

이번 실제 TEST trace는 `_workspace/mvp-review-readiness/integration-trace-20261015.json`이다. 임시 canonical stores에서 Project/Task #1 → 정확한 Commit → 승인 → Claim `ec_ea660e8e1adb4822b04f9fa8e6103cdd` → Unit `u0001-a1-65684b0b` → isolated Test Run #1 PASS → Evidence `ev_5890812462d44f7a84367e1209b2dd32` → Gate DENY를 관찰했다. 사용료 SETTLED 0, Provider calls 0이며 build/regression/acceptance completion은 아직 PASS가 아니다. TEST stores는 정리됐으며 IDs를 LIVE 고객 또는 Task 373 근거로 재사용하지 않는다.

현재 판정: 개발 및 TEST 경로 구현. 운영 활성화와 전체 VERIFIED 종단 경로는 BLOCKED다. 기존 Task 373과 보호 코드 채택 상태를 변경하지 않았다.

## 재사용과 최소 확장

기존 Company Project/source binding, immutable verification Task, Web HumanPrincipal/CSRF/command receipt, 실행 정책, Dispatcher, ExecutionClaim, ExecutionUnit, Test `runs`, Session Evidence, Gate를 사용한다. 새 DB, Task 상태, Provider 또는 Review 엔진을 만들지 않았다. 결정적 실행은 Agent 실행이 아니므로 가짜 Agent RuntimeAssignment나 Provider session을 만들지 않는다. 실제 transient systemd unit과 Claim/ExecutionUnit을 기록한다.

기존 `harness/isolate.py`는 Git worktree에서 회사 코드 후보를 비교하며 shell 명령을 실행한다. 고객 코드에 대한 OS/자원 격리를 제공하지 않으므로 이를 안전한 고객 sandbox라고 간주하지 않는다. 기존 source snapshot의 안전한 Git 조회 helper를 재사용하고 정확한 승인 Commit의 regular blob만 별도 일회성 디렉터리에 복사한다. worktree fingerprint와 일치하지 않으면 실행하지 않는다.

## 프로필

`deploy/verification_profiles.json`은 control-plane 소유의 Project allowlist다. 배포본은 빈 allowlist로 유지했다. 고객 HTTP 입력으로 명령, 경로, image, 환경 변수나 profile을 지정할 수 없다. 해당 설정의 기존 운영 변경/채택 절차가 선행해야 한다. TEST fixture만 자신의 임시 control root에 프로필을 연결한다.

`python-unittest-v1`은 Python 3.12 stdlib unittest와 committed `tests/`만 지원한다. 설치, 외부 의존성과 네트워크는 지원하지 않는다. 프로필 hash는 runner, sandbox 코드와 limits를 포함하고 Task validation의 일부로 승인된다. 프로필이 바뀌면 기존 결과는 STALE다. 0 tests, 전체 skip, assertion fail과 결과 없이 exit 0은 PASS가 아니다. 고객 소유 테스트가 보고한 assertion/count는 독립 Review나 제품 정확성의 증명이 아니다.

## 격리

- Bubblewrap: 별도 user/PID/network/IPC/UTS/cgroup namespace, 추가 user namespace 차단, capability 제거, 환경 초기화, read-only source/runtime.
- 노출 파일: system Python/stdlib/shared libs, read-only `/source`, trusted runner, 새 `/proc`와 `/dev`, private `/tmp`. 회사 소스/DB, home, `.git`, host `/tmp`, `/run` 및 운영 자격 증명은 mount하지 않는다.
- transient systemd user service: memory 256 MiB, swap 0, 16 processes, CPU 50%, wall 30 seconds, KillMode control-group, NoNewPrivileges. trusted setup이 실제 cgroup memory/swap/pids/CPU 값을 읽어 확인한 후에만 고객 코드를 시작한다.
- private tmpfs 32 MiB, 파일 크기 32 MiB, output 64 KiB, open files 64. source는 1,000개 파일, 파일당 1 MiB, 합계 16 MiB까지다. symlink, submodule, 알려진 private path/credential 파일을 거부한다. Git의 local fsmonitor/hooks를 실행하지 않는다.
- timeout/cancel/output 초과는 정확한 무작위 service unit 전체를 중지한다. 시작과 취소가 경합할 때 unit 가시성을 확인하며, 종료를 증명하지 못하면 UNKNOWN이다. no-isolation/host shell fallback은 없다. 커널 취약점까지 막는 VM 보장 또는 일반 Worker Isolation 완료를 의미하지 않는다.

## 종단 상태

인증된 `/request`는 승인된 exact 계약과 실행 가능 여부를 검사하고 기존 `execution.request` event만 기록한다. Web 서버는 고객 코드를 실행하지 않는다. 기존 Dispatcher가 같은 정책으로 원자적 Claim/예약을 얻고 ExecutionUnit을 만든 뒤 deterministic adapter를 실행한다. 중복 claim과 이미 시작된 Task 재실행은 거절한다. `/cancel`도 인증과 exact contract hash를 요구하며 오래된 source도 중지할 수 있다. 재검증은 새 Task 버전과 새 승인이다.

실행 report는 `_workspace/verification/<claim>.json`에 남고 SessionStore의 정상 Evidence 등록 경로로 해시와 Task/Run을 연결한다. 기존 Gate는 exact Test evidence 및 content hash를 재검사하고 독립 Review를 그대로 요구한다. 테스트만 PASS이면 REVIEWING이며 NOT_VERIFIED다. build/regression을 포함한 기존 completion 조건도 면제하지 않는다. 기존 host `harness test run`과 `validate.collect`는 고객 verification Task에 대해 차단한다.

Provider 호출이 0인 결정적 실행은 해당 Provider 증분 청구를 0으로 정산할 수 있다. 이는 전체 서비스/인프라 비용이 0이라는 뜻이 아니다. Provider의 기존 UNKNOWN 예약은 그대로 유지한다. 비용 상한에 대한 감사는 [PROVIDER_COST_CONTRACT.md](PROVIDER_COST_CONTRACT.md)를 참조한다.

## 운영 차단

실제 설치된 control-plane source의 SELF_INTEGRITY가 현재가 아니면 실행 요청과 Dispatcher 진입을 거부한다. 현재 TAMPERED, Task 373 BLOCKED는 유지한다. 프로필 allowlist도 빈 상태다. 기존 채택이 끝나지 않았고 bounded Provider/독립 Review 경로가 검증되지 않았으므로 운영 준비 또는 MVP 전체 완료를 선언하지 않는다.
