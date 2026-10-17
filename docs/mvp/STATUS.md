# AI Supervisor MVP 진행 상태

2026-10-16. 최신 범위는 Audit-First v5다. 원본 자료는 소스 밖에 보관하며 신규 앱 생성 지시는 적용하지 않는다.

## 최신 작업: GitHub Private 이전 및 Windows 개발 준비

시작 정본 state581, 기존 branch feature/context-efficiency / HEAD
ff3dd596b5b8f2d1996a906965ea02c2642c2a5c. 판정 **PREPARATION PARTIAL / PUSH BLOCKED**.
read-only GitHub metadata에서 기존 origin(hyeongdongE/my-first-harness)의
visibility=private를 확인했다. remote 생성/설정변경/코드 upload/fetch/push 없음.
기존 index는 준비 전후 audit SHA가 동일하며 staged/dirty 구현 변경을 보존했다.

마지막 UID996 실제 canonical DEV 성공은 `/run/ai-canonical-worker-l83uwsm2`.
Root result0600/9278bytes metadata 관측, 원문은 현재1001에서 못 읽으므로 관리자
성공 전달과 별도 readable Fixture trace를 구분한다. trace SHA256
974fca2589f1c3c795e380c725090d689be918daefebc67ce349ceff911219fb에서 disposable
Task1/Contractv1, Claim ec_6a70add76e5a43f2b9ab726d5d6406a9, Unit u0001-a1-6b3e7241,
Run1, Context kctx_441a955cbf9c4632870223a16b92da01, Worker996/GID988, cleanup true,
3 pidfd 종료, cgroup REMOVED, Evidence refs와 **Gate DENY** 확인. 독립 Root 원본
검증·Review·운영 준비·전체6개/T4 PASS로 확대하지 않는다. old FAIL/UNKNOWN/PASS
보존, full-six NOT_REEVALUATED, AI0. 이번에 Root test를 재실행하지 않았다.

실제 준비 변경:

- `development/migration_audit.py`: 기존 Knowledge SECRET_PATTERNS 재사용,
  current tree/index 및 모든 local ref의 commit/blob/tag metadata redacted 검사.
  UTF16/SQLite·binary ASCII 검사, parent/leaf symlink/hardlink 읽기 거부, 크기
  제한/누락/후보 표시. 출력은 경로·commit·rule·line/offset뿐, 비밀값 없음.
  새 제품 Gate/Authority가 아니며 publication clearance를 발행하지 않는다.
- `.gitignore`: DB 예외 제거 및 향후 인증/DB/Raw Evidence/Vault/cache/build
  추가 방지. **이미 tracked DB 및 이력은 그대로**이며 파일 삭제·untrack 없음.
  `.gitattributes`: source LF, binary 구분; renormalize 없음.
- Windows A Remote SSH/기존계정·host fingerprint 확인/같은 worktree one writer,
  B 별도 WSL2 setup·clean clone 전 차단·새 local session/DB 복사 금지를 문서화.
  원본 CLI/auth/Worker systemd는 clone으로 복원되지 않음.
- PR checklist와 비활성 CI proposal `.example`만 준비. `.github/workflows`에
  활성 workflow 없음. action SHA 확인 불가를 NOT_VERIFIED로 표시, 임의값 없음.

최신 로컬 redacted scan snapshot:
`_workspace/github-migration/audit-5239f9fa55944aba8d670e571d364139/audit.json`,
SHA25676cd1c897dc05c537c85b376c5d4bb4637259908881d6c0962f1367e5ee1f9f0.
tracked255/untracked799/ignored69319, **32commits/362blobs/8,909,517bytes** 검사.
`_workspace/harness.db`는 **8 historical SQLite versions/31commits**에 존재,
첫 DB 변경1eb6107f62245c29ef4b366f18617302751e62a8. 현재 tracked DB는8MiB 한도로
contents NOT_SCANNED이며 runtime이므로 이미 blocked. secret-pattern후보43건은
오탐/테스트 리터럴 포함, 실제 유효 credential43개라고 주장하지 않는다.
이력의 후보는 tests/test_crm.py,test_crm_auth.py,test_guard.py,test_redact.py,
test_trace.py,test_web_control_details.py,test_web_control_store.py에 있다.
8 SQLite/87 opaque binary/고객 source·운영기록은 내용/소유권 확인 대상이다.
반복 commit별 이유는 독립 결함 개수로 세지 않는다. 유지보수 scanner 미설치,
external credential validation/remote-only refs/LFS/submodules/압축 내용 완전검증
NOT_RUN. ignored auth/cache/운영 파일은 path inventory만, 값은 읽지 않았다.

검증: Python **61 PASS /26.730초 / FAIL0 ERROR0**, Node static **24 PASS /FAIL0**.
Python은 migration13개 및 기존 Knowledge schema/contract/registry 집중 회귀다.
삭제된 과거 secret, 숨은 index secret, annotated tag, UTF16/binary, link 거부와
실제 ignore rule을 시험했다. compileall/git diff --check PASS. scan exit1은
예상된 PUSH BLOCKED 판정이며 test FAIL이 아니다. Windows/WSL/Chromium/외부
Actions/전체T4 NOT_RUN. 이전98개/실UID996 success는 별도 이전 범위로 보존.

이력 재작성 금지와 runtime history 제외를 동시에 지켜 지금 Push할 수는 없다.
필요한 결정: 원본 repo/runtime/Evidence를 보존한 **별도 복제본의 history 정제**
또는 동일 monorepo source-only 새 history 중 허용 방식 및 Private 대상/ref.
그 결정 전 실행 가능한 upload 명령은 제공하지 않는다. 실제 Push도 별도 승인.
암호화 백업/키보관/SQLite 일관성/Root /run 영구보존·복원 시험은 계획만 작성,
DB 이전/복원·데이터 복사/삭제·서비스/계정/권한/adoption/baseline 변경 없음.

Evidence 정본: `docs/evidence/github-migration-preparation-20261016-state581.json`
/ PARTIAL, SHA256
0505f771c9fd60d06235d9d167d8e756881cedf77526bb57328a5c5a4a14cc4a.
등록 ID `ev_6a73e84b70cb4c1faab10a14094ad25b`, checkpoint
`cp_f0b672c8b0834cefb5174f727297a92b`, 기록 후 정본 state583.
이 문서의 후속 기록은 감사 당시 exact source/index snapshot과 구분한다.
SELF_INTEGRITY TAMPERED, Task373 BLOCKED/attempts2 재조회 및 유지,
Credential Isolation NOT_PROVEN, Review/LIVE BLOCKED, Gate DENY 유지.

## 최신 작업: 실환경 Bubblewrap parent 권한 수정·canonical 재시험 준비

시작 정본 state579 / cp_3f883c2aeb194cd0bd8d615ca78f374f. 관리자 전달:
implicit /usr가 Root0700으로 생성되어 UID1001 true/python 실행 EACCES,
호스트 실행은 정상. private /usr0755·/lib640755를 먼저 생성하고 기존 tmp1777을
유지한 최소 Root/setpriv 시험에서 UID1001/Python/private tmp write/exit0 PASS.
이는 **USER_REPORTED MINIMAL_BWRAP PASS**, canonical Task나 UID996 PASS가 아니다.
새 과거 결과 `/run/ai-canonical-worker-fp4rvvy9/result.json`은 Root0600/1651bytes를
직접 관측했으나 원문은1001에서 읽을 수 없다. 사용자 전달 **UNKNOWN** 그대로
보존한다. db687d Frozen·원본 BLOCKED·격리5 PASS/1 FAIL·cancel-only PASS 불변.
이전 private tmp 결함 수리는 유지하며, 그 결함만으로 과거 Root traceback의
배타적 원인을 입증했다고 확대하지 않는다.

실제 코드 수정은 두 파일뿐이다:

- `deploy/authority/validate_claim_worker.py`: fixture_command에
  `--perms 0755 --dir /usr --perms 0755 --dir /lib64`를 readonly bind보다 먼저
  추가. host chmod/UID/Capability/namespace/NNP/IPC/Task/Claim/Context/cleanup/
  Gate 변경 없음. 기존 tmp1777와 보호 조건 유지.
- `tests/test_worker_ipc_diagnostics.py`: Root 명령 옵션 순서/보안 유지, 실제 DEV
  UID1001·umask0077에서 Python/SQLite/dir modes/readonly source/운영 경로 없음/
  host listener 차단/cap0·NNP1/사설4개 namespace·pidfd 종료 확인, Worker cleanup
  없을 때 PASS 차단 등3개 추가. Root 또는 UID996 proof로 보고하지 않는다.

최종 집중 Python **98 PASS /52.575초 / FAIL0 ERROR0**. 기존95개를 포함한 한 번의
결과이며 앞선3개 시험과 합산하지 않는다. stdout/stderr 보존·IPC 소실·timeout·
자식 종료·위변조/권한/비용·Gate 기존 회귀 포함. compileall/git diff --check,
8 runtime·194 fixture pins PASS. pins/manifest 내용은 이번에 **변경하지 않았다**.
새 관리자 Bash/embedded Python syntax PASS(미실행). GUI 변경 없음/Chromium
NOT_RUN, 전체T4 NOT_RUN. 실제 AI0/로그인 없음/운영 서비스 재시작 없음.

새 고유 시험 증거:

- `_workspace/mvp-bwrap-parents/dev-ef40ea4de9974763acd07b4e58b98a2e/mount-contract.json`
- `_workspace/mvp-worker-final-audit/dev-9779b1494a264c7282298ec4050b196e/guardian-interruption.json`
- `_workspace/mvp-canonical-worker/dev-3d1955a6903e4e6c98437fd643adaed1/trace.json`

새 Guardian SHA256 **2c0ee11371ecd1f08e90ce09aa6e7bd34f2ab52616cb055ab0832182dc745f5f**,
새 reserved Root target **/root/ai-canonical-worker-2c0ee11371ec.py**(Codex 미생성).
manifest **aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9**.
[현재 전체 관리자 명령·판정 기준](CANONICAL_WORKER_BWRAP_RETEST.md). 기존9ea/
3a5/db687 명령은 이력이며 재사용 금지. 새 명령은 source/hash/manifest를 확인하고
old UNKNOWN/BLOCKED/fullFAIL/cancelPASS/Frozen hashes를 실행 전후 비교한다.
Root-child mask0022는 새 bundle의 의도된 directory mode용이며 private 파일은
명시적0600, host chmod/시스템 정책 변경이 아니다. 일회성 TEST만 허용한다.

신규 Evidence 정본 `docs/evidence/canonical-worker-bwrap-parents-20261016-state579.json`
/ PARTIAL. actual Root/UID996 canonical 재시험 **NOT_RUN**. Credential Isolation
NOT_PROVEN, SELF_INTEGRITY TAMPERED(재조회), Task373 BLOCKED/attempts2(재조회),
Review/LIVE BLOCKED, Gate DENY, full-six NOT_REEVALUATED 유지. 보호 source adoption/
baseline/잠금 해제/Launcher 활성화 없음. 다음은 관리자 새 ONE TEST 출력의 실제
Task/Contract/Claim/Knowledge Context/Evidence·namespace/Worker cleanup 확인이다.

정식 Evidence **ev_e58f5851a55c476ab0435b938f4b348a** / PARTIAL,
artifact SHA256 **a13fc42cc797a1aec450986eb3cf8965c2d91ae08acb87231af3f8e2a54faf57**.
checkpoint **cp_24883a67fbe8471da9c38f8cfd788d99**, **state_version581**.

## 최신 작업: Canonical Worker IPC 실패 진단·최소 수리

시작 state577. 기존 관리자3a5eac 실행은 **BLOCKED**로 보존한다.
`/run/ai-canonical-worker-wbtl7xh5/result.json` Root0600/702bytes, jobs/results
empty를 직접 확인했지만 원문은 현재1001에서 읽을 수 없다. 사용자 전달 오류는
ValueError/Worker channel disconnected; execution lease lost. 과거 Fixture
stderr는 예외 경로에서 anonymous file을 읽지 않고 닫아 유실됐다. 원래 Root
traceback을 복구했다고 주장하지 않는다. Root Frozen/과거 실패 Evidence 불변.

확정한 코드 경로 결함: bwrap0.9.0 기본 tmpfs0755를 Root가 만든 후 setpriv1001로
전환해 private /tmp 쓰기가 거절된다. private code는 read-only이고 다른 temp
fallback도 없어 Fixture의 임시 Git/DB 생성이 실패→첫 요청 전 EOF로 보인다.
DEV1001은 자기 tmpfs0755의 소유자라 이전 smoke가 이를 놓쳤다. 실제 frozen
administrator_scenario에서 CapEff0/쓰기가 거절된 DEV0555 조건으로
`No usable temporary directory found`+EOF를 재현했고, **private tmp1777만**
변경하면 실제 Task1/Claim/Context 요청이 도달·검증된다. Root0755의 쓰기 거부와
등가인 DEV 재현이지 Root 실행 증거는 아니다. 과거 원본 traceback의 배타적 원인은
UNKNOWN이지만 실제 Root-plan 결함과 일치하는 실패 경로는 확인했다.

수정 파일: `deploy/authority/validate_claim_worker.py`의 private tmp mode/실행 전
검사, 정상·예외 공통 stdout/stderr/exit 수집(각128KiB head/tail, 초과 UNKNOWN,
private path/credential redact), bwrap native info-fd/parent/NSpid1/private PIDns/
pidfd 종료 증거. monitor exit만으로 자식 정리 PASS 금지. 기존 Worker exact unit/
InvocationID/pidfd/cgroup은 별도이며 missing proof는 UNKNOWN이다.
`harness/worker_channel.py`에는 단계 진단만 추가, auth/protocol/Task/Claim/비용/
Gate 정책 변경 없음. 기존 manifest/pins 갱신. 신규
`tests/test_worker_ipc_diagnostics.py`12개, 기존 final-audit mock assertion은
Worker FAIL 보존+unobserved fixture 전체 UNKNOWN이라는 더 엄격한 조건을 확인.

최종 집중 Python **95 PASS /52.305초 / FAIL0 ERROR0**. 원본 bwrap 옵션 거부,
exec 실패, import/인자 오류, 조기0 종료/실제 EOF, Guardian timeout, unit 전/후
결과 소실, 출력 상한/redaction, private namespace init 종료를 포함한다. Unit
주입과 실제 DEV subprocess 시험을 구분했다. 앞선92 PASS/14 PASS는 중복 가산하지
않는다. 중간 mock 기대값1 FAIL은 이력에 남겼다. compileall, git diff --check,
8 runtime/194 fixture pins, 관리자 Bash/embedded Python syntax PASS(미실행).

새 DEV 원인 비교 증거:

- `_workspace/mvp-worker-ipc/dev-66606bd0a89a47e7a1f7ce0c18cc2ff2/tmp-permission.json` (거부/EOF)
- `_workspace/mvp-worker-ipc/dev-26ee34fa4d7f41b68d211d7920509a12/tmp-permission.json` (실제 요청 도달)
- `_workspace/mvp-canonical-worker/dev-cc671827679f41229d36716ffdd1e6eb/trace.json` (기존 DEV 실행/Gate DENY)

새 Guardian SHA256 **db687d789f11bb8ad5fc4c7d99dabba1d28c203e343571061939234bf5c31d55**,
새 reserved Root path **/root/ai-canonical-worker-db687d789f11.py**(미생성), manifest
**aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9**.
진단/전체 명령/성공·실패 조건은
[CANONICAL_WORKER_IPC_DIAGNOSIS.md](CANONICAL_WORKER_IPC_DIAGNOSIS.md).
3a5eac Root frozen/report는 재사용·덮어쓰기 금지, 읽기 전용 비교만 한다.

신규 Evidence 정본:
`docs/evidence/canonical-worker-ipc-diagnosis-20261016-state577.json` / PARTIAL.
수정 후 관리자 UID996 canonical 재검증은 **NOT_RUN**. 이번 actual AI0,
Credential Isolation NOT_PROVEN, SELF_INTEGRITY TAMPERED(실제 재조회), Task373
BLOCKED/attempts2(실제 재조회), Gate DENY/독립 Review·LIVE BLOCKED 유지.
기존5개 성공/별도 cancel-only PASS/full-six NOT_REEVALUATED 보존. 현재 GUI 변경
없음/Chromium NOT_RUN, 전체T4 NOT_RUN. 서비스/운영 Launcher/adoption/baseline
변경 및 sudo/관리자 실행 없음. 다음은 새 pinned ONE 관리자 TEST 결과 확인이다.

정식 등록 Evidence **ev_6a1de0173f9f4b5183cca0cbcaf4b881** / PARTIAL,
artifact SHA256 **6002b787309000f86729529308d165010f4643181ac0a18b8ac1d804dc821bec**.
checkpoint **cp_3f883c2aeb194cd0bd8d615ca78f374f**, **state_version579**.

## 최신 작업: Canonical Worker 관리자 TEST 직전 최종 코드 감사

시작 state575. 판정: **요청된 3개 경계 수리·집중 회귀 PASS / 관리자 UID996
실행 NOT_RUN**. 기존9ea9ea 명령은 사용하지 않는다. 새 전체 소스/해시/복사 가능한
일회성 명령은 [CANONICAL_WORKER_FINAL_AUDIT.md](CANONICAL_WORKER_FINAL_AUDIT.md).
현재 계정1001, 실제 Root/관리자 명령·로그인·AI·서비스 변경은 수행하지 않았다.

1. `expected_worker` 미초기화는 실제 결함이었다. serve_once.return 뒤의 도달
   불가 대입을 제거하고 WorkerChannel 생성자에 trusted(996,988)을 초기화했다.
   connect/default exchange를 DEV 대상값 주입 없이 검증해 AttributeError를
   가렸던 시험 공백을 닫았다. 메시지의 UID는 실행 정책을 변경할 수 없다.
2. setUp/dispatch/doCleanups와 DB PRAGMA를 추적했다. 실제 데이터 경로는 모두
   임시 control/customer Git/Company·Harness·인증 DB·Gateway managed store다.
   그러나 mutable repo import를 같은1001로 실행하는 것은 별도 위험이었다.
   reviewed194개 Python manifest를 고정·Root 사본으로 동결하고 읽기 전용
   fixture-code/사설 PID·network·tmp/전용 results로 실행한다. /srv,/home,/run와
   운영 DB·자격 증명·서비스 소켓은 mount하지 않는다. fixture Python은 실제
   UID/GID1001·groups없음·CapEff0를 확인한 뒤 시작한다. Root는 고정 native
   bwrap/setpriv 준비만 수행하며 fixture Python을 Root로 실행하지 않는다.
   SCM_CREDENTIALS의 Root0를65534로 혼동하지 않도록 Root variant는 USER
   namespace를 유지·검사한다. DEV variant만 명시적인 비특권 namespace를 쓴다.
3. Root guardian의 SIGTERM/SIGINT/150초 deadline이 기존 sandbox finally로
   정리되도록 했다. serve_once는 예상 밖 예외에도 exact unit cleanup/abort를
   기록한다. 미확인 종료·fixture 잔존은 UNKNOWN. 외부180초 timeout은 먼저
   SIGTERM과60초 정리 기회를 주고 이후 강제 종료 시 전체 UNKNOWN/exit124다.
   SIGKILL/호스트 손실은 정리 증명이 불가능함을 명시한다. Root-private
   active-worker-unit.json에 정확한 UUID를 O_EXCL 기록해 해당 unit만 진단할
   수 있게 한다. PREPARED는 실행/종료 proof가 아니다. 기존 RuntimeMax30초/
   control-group 제한은 backstop일 뿐 독립 종료 증거로 대체하지 않는다.

최종 Python **83 PASS /49.254초 / FAIL0 ERROR0**:
`test_worker_final_audit`, `test_worker_claim_context`,
`test_worker_isolation_validation`, `test_worker_cancellation_evidence`,
`test_worker_cancel_systemd`, `test_verification_execution`,
`test_authority_launch_client`, `test_authority_isolated_provider`.
Root 예외·timeout·실패·SIGTERM은 명시된 unit regression이고 Root로 실행한
증거는 아니다. 실제 DEV UID1001의 guardian 중단/분리 자식 pidfd·cgroup 종료와
frozen Fixture Context 준비/운영 경로 없음/코드 읽기 전용/IPC identity/정리를
별도 실프로세스로 검증했다. 테스트 기준 삭제·완화 없음.

최종 고유 경로:

- `_workspace/mvp-worker-final-audit/dev-fc80322f8ab64674a1c9a1ba56830ed6/guardian-interruption.json`
- `_workspace/mvp-worker-final-audit/cp-4a4d13320df34abdbee2ea6e09ab1652/fixture-isolation.json`
- `_workspace/mvp-canonical-worker/dev-12cf2f8a7ca843798c984f85dca77715/trace.json`
- `_workspace/mvp-worker-cancellation/dev-ffa81ea67db04db7a143705dd96bd327/trace.json`

도입 중 Fixture 동결 smoke와8개 시험 묶음에서 runtime이 직접 읽는
verification_test_runner.py 누락을 발견(동일 root cause), 실패 이력으로 남기고
명시적 manifest에 추가했다. 최종83 PASS는 수정 후다. 앞선 기존82/8개 성공은
중복 개수에 가산하지 않는다. compileall/Root+fixture pins/관리자 Bash·Python
syntax/git diff --check PASS. GUI 변경 없음, 이번 Chromium **NOT_RUN**, 이전
브라우저 PASS는 보존. 전체 **T4 NOT_RUN**.

기존 UID996 CPU/메모리/timeout5개와 별도 cancel-only PASS, 원본 FAIL·frozen
Root code·Evidence는 불변. 이번 새 Root setup/UID996 canonical E2E는 여전히
NOT_RUN이며 전체6 PASS로 묶지 않는다. Credential Isolation NOT_PROVEN,
SELF_INTEGRITY TAMPERED, Task373 BLOCKED2/2, Gate DENY/Review·LIVE 차단 유지.
운영 Dispatcher 재시작·Launcher 활성화·source adoption·baseline 갱신 없음.

새 Guardian SHA256 **3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9**,
새 Root target **/root/ai-canonical-worker-3a5eac8c037c.py**,
fixture manifest SHA256 **40159246a64b6ec30843b3f90cea62ab9c40e857201ca949a6d526e02133d44e**.
코드 감사는 여기까지이며 다음은 새 명령의 실제 관리자 일회성 TEST다. 실제
결과 없이 완료·운영 준비로 승격하지 않는다.

최종 Session Evidence **ev_b0b01c1c587343c5acbb17fa44951288** / PARTIAL,
`docs/evidence/canonical-worker-final-audit-20261016-state575.json`,
SHA256 **b94c53f834c0c7c3ecc89a9a37c0eb7d80b5d66ca3eeefe33e39e0cfc4d57d31**.
checkpoint **cp_c196d554c2a04b0c81446eef8898f9cd**, **state_version577**.

## 최신 작업: Canonical Task-to-Worker Integration

판정: **PARTIAL — 기존 canonical 실행 루프와 전용 Worker 전송 경계를 연결·DEV
검증, 실제 UID996 Claim/Contract/Context 종단 실행은 관리자 일회성 TEST 대기**.
시작 실제 state573 / cp_856900cc96184db1af5261a041e4cf78, HEAD ff3dd596b5b8f2d1996a906965ea02c2642c2a5c,
기존 dirty feature/context-efficiency를 보존했다. Actor1001/권한 우회 없음.

사용자가 새 Root 결과 `/run/ai-worker-validation-ufyjuzs_/result.json`의 cancel-only
PASS / CANCELLED_VERIFIED / normal_task_completion=false / ACKNOWLEDGED /
pidfd4개 종료 / cgroup REMOVED·잔존 없음 / AI0을 전달했다. 실제 Root0600,
12940bytes를 관측했지만 원문은 현재 계정에서 읽을 수 없으므로 USER_REPORTED로
기록한다. 원본 nkow2i91 전체FAIL·5 PASS와 이전 frozen Root 파일은 불변으로
보존했다. **full_six_case_verdict=NOT_REEVALUATED**, 과거 전체6 PASS로 승격하지
않았다. 새 janitor 분류는 CalledProcessError를 독립 종료 proof와 현재 explicit
GC/cgroup/pidfd 증거가 맞을 때만 already-removed로 설명한다. timeout·잔존·기록
누락·manager 불명·loaded 실패는 거부하며 과거 오류를 덮어쓰지 않는다.

실제 재사용: GUI/Web 권한·Work Request·verification_contract의 task/series/version/
Company approval, 기존 Dispatcher/Claim/Unit/원자적 예산, Knowledge Gateway 및
Compiler·Raw 동의, committed-only snapshot, `verification_sandbox.run`/worker,
Session Evidence/run/event, Gate. 새 DB·스케줄러·Authority·Gate·AI engine 없음.

이번 변경:

- `harness/verification_execution.py`: 실행 중에도 current approval/계약/source/
  Claim/Unit 재검사. Context가 없는 경로에도 적용. Context에 기존 contract task/
  series 식별자를 추가 결속한다. 별도 Living Outcome Contract 정본을 만들지 않는다.
- `harness/dedicated_worker_delivery.py`, `worker_channel.py`: 기존 authenticated
  delivery를 한 작업용 inherited Unix IPC에 연결한다. Linux SCM_CREDENTIALS로
  packet sender를 검사하며 request/Context/snapshot hash, fixed profile, expiry,
  sequence·결과 결속을 검사한다. 임의 shell/host path/UID/Provider 입력 없음.
  live admission·취소/철회·중복 경계 유지, 전송 소실/종료 proof 없음은 UNKNOWN
  예약 유지. 전달 성공을 Agent 활용/개선/Review로 표시하지 않는다.
- `harness/verification_sandbox.py`: 기존 단일 실행·limit·cancel·output·teardown
  루프에 내부 service-manager port만 추가. 기본 user manager 동작 유지.
- `deploy/authority/worker_profile.py`: frozen runtime만 사용하는 fixed systemd
  User996/Group988/no-network/readonly/bwrap, 기존 cgroup limit, exact invocation/
  UID/start ticks/pidfd·cgroup 종료 관찰. 새 범용 Root 명령 통로는 없다.
- `deploy/authority/validate_claim_worker.py`: 기본 PLAN_ONLY, 별도 관리자만 실행
  가능한 **일회성 DEV** guardian. Root는 pinned bundle만 import하고 canonical
  disposable fixture는 UID1001로 내려 실행한다. 서로 승인·DB를 바꿀 수 없는
  UID996 Worker 결과를 기존 Evidence/Gate로 반환한다. 아직 실행하지 않았다.
- `preflight.py`/Web UI/Chromium test: 실제 설치 metadata와 staging/NOT_RUN/
  미활성·고객 인증·Review·Credential Isolation 차단을 분리한다. GUI가 CLI를
  직접 실행하거나 무승인 bridge를 켜는 버튼은 없다.

실제 개발 종단 proof는 UID1001이며 ACTUAL_DEV_UID_NOT_996로 표시한다. 기존
canonical Task/Claim/Unit/Context/Run/Evidence와 실제 separate-process IPC/
systemd/bwrap 실행을 확인했고 Gate는 **DENY**다. 이 새 DEV 전송 결과는 기존
UNATTESTED_CUSTOMER_RUNNER 정책상 trusted Test도 Review도 아니다. TEST PASS로
Task 완료/VERIFIED·Agent 성능 개선을 만들지 않는다. 정확한 최신 trace/테스트
집계와 Evidence 등록은 아래 최종 기록을 따른다.

Dispatcher readonly: 기존2026-10-05 BudgetExhausted live_units5/4의 failed 상태,
NRestarts4, 이번 read StateChange06:43:59 KST. 과거 governor5/4를 현재 count로
표시하지 않는다. production 자동 실행은 unavailable, DEV dispatch_once는 별도
재시작 없이 시험했다. OS 설치·Worker 계정·그룹·운영 CLI·서비스 변경 없음.

Credential Isolation **NOT_PROVEN**: 동일 UID0600 읽기 위험 그대로. 이 결정적
profile은 auth/home/network를 안 주지만 실제 authenticated AI profile의 credential
isolation을 증명하지 않는다. 고객 auth 별도 process/principal 경계 및 공식
Provider 인증·상용 자격·사용 동의 전 LIVE 차단. 실제 모델/AI/구독/API 호출0회.
SELF_INTEGRITY TAMPERED / Task373 BLOCKED2/2 / 보호 adoption 미완료 / 내부 독립
Review 비용 계약 차단 / 전체 T4 NOT_RUN 유지. 기준선·잠금·운영 활성화 없음.

관리자 실행이 필요한 정확한 원인·fixed hashes·검토/전체 복사 명령·복구:
[CANONICAL_WORKER_INTEGRATION.md](CANONICAL_WORKER_INTEGRATION.md).
이는 계정/CLI 재설치도 운영 Launcher 설치/활성화도 아닌 새 개발 종단 TEST다.
현재 계정에서는 root system unit User996 전환 권한·Worker user bus가 없으므로
실행하지 않았으며 관리자 결과 없이 actual UID996 E2E 완료라고 주장하지 않는다.

### 최종 집중 검증 / Evidence

- 최종 명령의 Python **89 PASS /96.335초 / FAIL0 ERROR0**:
  `test_worker_claim_context`, `test_verification_execution`, `test_local_context_delivery`,
  `test_worker_isolation_validation`, `test_worker_cancellation_evidence`,
  `test_worker_cancel_systemd`, `test_authority_launch_client`, `test_authority_isolated_provider`.
- 계약/고객 Runner 별도 **53 PASS /122.521초 / FAIL0 ERROR0**: 위 authority16개와
  `test_verification_contract`, `test_customer_runner`. 중복16개를 빼 **고유 Python126개**.
  추가 trace export smoke1 PASS/5.795초는 재실행이며 고유 개수에 가산하지 않는다.
  승인/계약·Commit/Knowledge stale/다른 고객·Project/동시 Claim·예약/UNKNOWN/
  replay·latePASS/empty·timeout·memory·cgroupcancel·pidfd 등 실제 수행 범위를 포함한다.
  단, 전부 actual UID996 신규 transport 시험이라고 표시하지 않는다.
- Chromium **1 PASS /18.697초**, actual DEV process pairing/Context/Evidence/
  권한 철회·refresh, desktop1440×1050/mobile390×844 EN/KO, overflow0/scoped axe0/
  page errors0. 캡처 직접 검토(영문 desktop/mobile 및 한국어 mobile), 브랜드·정렬·
  가독성 확인. 고유 경로:
  `_workspace/mvp-customer-runner/task-1-1792132058709-fb730552-9ae3-4b6a-b1c2-c7dc66018183/`.
- focused compileall PASS, JavaScript syntax PASS, git diff --check PASS,
  관리자 Bash/내장 Python syntax PASS. Root 명령은 실행하지 않았다. **T4 NOT_RUN**.
- 중간 이력 보존: UI 구형 문구 assertion1 FAIL→정확한 새 다음조치 assertion으로
  수정 후 PASS. lost transport UNKNOWN 처리 추가 시 known-revocation/verified-exit
  상태1 FAIL→종료 proof 있는 경우만 BLOCKED로 정정하고 kernel 실제 시작 후
  철회하도록 강화 후 PASS. 테스트 모듈명 오기 선택2 ImportError→기존 정확한
  authority 모듈명으로 정정, 위 최종89개 전체 ERROR0. 보안 조건 삭제/완화 없음.

최종 actual DEV canonical trace:
`_workspace/mvp-canonical-worker/dev-bd92024c826f4ce5b5e409eaf4a82587/trace.json`
SHA2563394ba938e27a231401933dc04bdbddd974fb672feaa91f2c995e9d28e9e732a.
disposable TEST Task1 / Claim ec_d86dec1ea3b240a2addd23173efd1962 /
Unit u0001-a1-39431ccb / Run1 / Context kctx_decedb9ff67d49859549d31cbd36a528 /
Commit d6a9a75ffbb0f85f59a96a4338d8da0945359ae3 /
실제 fixture Evidence ev_f95c0b67a178498e89d8c2031def78be (PARTIAL),
artifact SHA a401e9c2c1010eea042b43da9c4b3cb74c646ff94aeb8517cb7942c2c7df946e.
Test PASS/Kernel observer actualUID1001, GateDENY(trusted Test/독립 Review 미충족),
normal_task_completion=false. 원래 fixture store는 임시 TEST이며 live Task373/
Project10 실행 증거로 치환하지 않는다. 실제 관찰·결속을 위 보존 trace에 export했다.

정식 Session Evidence **ev_bf26a4ae45354618bd16f755099622d8** / PARTIAL,
`docs/evidence/canonical-worker-integration-20261016-state573.json`,
SHA256 **d5662e5965ca7f6463679a67f6efdd110c1882acc649dae2dcaafcdf59d8bb2f**.
checkpoint **cp_8ababe4fb85e4bff9bc80b538aec801a**, **state_version575**.
이는 채택/Review PASS 또는 운영 실행 권한이 아니다.

## 최신 작업: Detached Cancellation Verification 수정

판정: **수정·개발 계정 회귀 PASS / 실제 UID996 재검증은 관리자 실행 대기**.
시작 state569 / cp_bd4be6b848dd4cd197732fba076c5ba9. 저장소 branch/HEAD/기존 변경을
보존했다. 현재 UID1001/CapEff0, root/sudo/서비스 변경·Provider 실행은 하지 않았다.

### 원본 FAIL 보존 및 원인

사용자가 실제 UID996 관리자 시험에서 pass/failure/empty/timeout/memory PASS,
cancel_detached FAIL, 전체FAIL/exit1을 확인했다. 원본은
`/run/ai-worker-validation-nkow2i91/result.json`, 실제 metadata root:root0600,
7785 bytes다. 현재 계정의 내용 읽기는 PermissionError이며 권한을 바꾸거나
sudo로 우회하지 않았다. 원문 hash는 여기서 측정하지 못했으므로 만들어내지
않는다. 사용자 전달 cancel_requested=true / returncode0 / unit_resultsuccess /
빈·제거 cgroup / plain DETACHED_CHILD_READY /2.139s는 USER_REPORTED로 보존한다.
원본 JSON·Root frozen script `/root/ai-worker-validation-9b59df7c1d3c.py`·이전
Evidence를 수정하지 않았다. Root444 public old fixture의 plain marker도 확인했다.

원인은 `code != 0 and cancelled`가 systemd-run wait-client의 반환값을 취소의
증거와 혼동한 것이다. 기존 출력에는 실행 직전 PID/namespace/start ticks,
pidfd·정확한 stop/InvocationID·janitor 이전 종료 기록이 없으므로 과거 FAIL을
사후 PASS로 재분류할 수 없다. 새 실UID1001 systemd 시험에서 **wait return0**과
실제 세션 분리 자식의 종료를 함께 재현했고, 새로운 증거 경로로만 통과시켰다.

### 수정한 계약·파일

- 기존 `deploy/authority/validate_worker_isolation.py`: cancel fixture가 부모와
  setsid 자식의 namespace PID/PPID/session/start ticks/namespace inode를 기록한다.
  Root observer는 exact UUID unit/InvocationID/MainPID/cgroup, 모든 멤버의 UID/
  host PID/start ticks/NSpid/namespace를 독립 `/proc`에서 확인하고 pidfd를 연다.
- stop 직전 unit 및 프로세스 신원을 재검사하고 정확한 unit stop의 제출/승인/
  실패·timeout을 기록한다. **janitor 이전**에 모든 pidfd 종료, MainPID0 또는
  명시적 unit GC, recursive cgroup population0+빈 PID 목록 또는 제거를 요구한다.
  PID 재사용은 기존 pidfd로 구별하며 출력 PID에 signal을 보내지 않는다.
- Root 관찰자는 subject cgroup 밖의 UID0이어야 한다. stdout/boolean/returncode만
  으로는 통과하지 않는다. 반환0/비0 모두 같은 종료 증거가 필요하고 성공 의미는
  `CANCELLED_VERIFIED`, `normal_task_completion=false`뿐이다. 정상 완료 counts,
  live process/멤버십·Invocation 변경/기록 누락/control 실패/unknown은 거부한다.
- 기존5개 판정과 sandbox/runtime source hashes는 그대로다. 새 `--case
  cancel_detached`는 한 항목만 재검증하며 `full_six_case_verdict=NOT_REEVALUATED`다.
  원본 전체FAIL을6 PASS로 올리지 않는다. 새 Root target/새 /run artifact만 사용한다.
- `tests/test_worker_cancellation_evidence.py`: control 실패·timeout, parent/main/
  child 잔존, 기록 누락/변조, PID reuse, 정상 완료 오분류, wrong unit/UID/observer/
  boot, cgroup 교체, unit GC와 관리 불가, 이전5개 판정 보존을 시험했다.
- `tests/test_worker_cancel_systemd.py`: **실제 개발 UID1001** transient user unit,
  실제 부모·setsid child·pidfd·cgroup·stop을 검사한다. 관리자 UID996 시험이 아니다.

### 실제 검증·다음 실행

최종 focused **44 PASS /0.195초 / FAIL0 ERROR0**: 기존 tool8, 취소 증거19,
실제 dev systemd1, 기존 launch-client/isolated-result16. 실측 trace
`_workspace/mvp-worker-cancellation/dev-e7ff9f58c07845e6b04f8d3fc3c51a8b/trace.json`
는 wait_returncode0, 모든 pidfd 종료·cgroup 정리와 request/after 기록을 포함한다.
앞선 임시 테스트 trace들도 고유 경로로 보존하며 중복 개수를 가산하지 않는다.
Mock/개발 UID를 actual UID996 PASS로 보고하지 않는다. compileall/diff checks와
새 관리자 Bash/Python syntax를 검사한다. GUI 변경 없음, current Chromium
NOT_RUN, **T4 NOT_RUN**. 이전 브라우저/전체 시험을 재실행했다고 하지 않는다.

정본 새 계약·전체 검토/실행 명령:
[WORKER_CANCELLATION_VERIFICATION.md](WORKER_CANCELLATION_VERIFICATION.md).
새 frozen source SHA256 **fc1bd9c2b9d831bde81310e4c58987dfca08414caa12ac001a00a3b023782a25**,
새 Root target **/root/ai-worker-cancel-fc1bd9c2b9d8.py**. 관리자 명령은 원본 FAIL과
old Root code를 read-only로 hash·상태 확인하고 전후 불변을 검사한다. 현재 Codex는
명령을 실행하지 않고 실제 결과를 기다린다. 새 selected-case PASS만 얻어도
기존 Claim/Contract/Commit/Knowledge/Context와 동일 Launcher의 E2E는 후속이다.

Credential Isolation **NOT_PROVEN** (동일 UID의0600 파일 읽기 가능), customer
auth/AI/API/구독 사용0. **SELF_INTEGRITY=TAMPERED / Task373 BLOCKED2/2 / 독립
Review·보호 adoption·LIVE 차단** 유지. baseline 갱신/운영 재시작/잠금 해제 없음.

새 원문 진단/사용자 전달 원본 실패 관측/실제 개발 PIDFD trace/소스 해시는
`docs/evidence/worker-cancel-repair-20261016-state569.json`에 PARTIAL로 기록했다.
원본 Root 파일 내용/해시는 현재 계정에서 NOT_AVAILABLE이며 실제 관리자
재시험 명령이 read-only로 측정·출력하고 전후 불변을 확인한다.

최종 인계 전 실제 runner와 같은 verbosity2로 개발 통합 시험을 강화하면서
추가 **1 FAIL/8.042초**를 재현했다. unittest의 줄바꿈 없는 stderr 진행 문구가
parent marker 앞에 붙어 기록을 놓쳤다. fixture가 각 marker 앞에 flush된 새 줄을
출력하도록 고쳤고, 통합 시험을 verbosity2로 유지한 위 최종44 PASS를 확인했다.
앞선9e813ed6...는 준비 중 Source이며 최종 관리자안은 fc1bd9c...로 교체했다.
그 시점 Evidence/checkpoint는 이력으로 보존하고 새 revision Evidence를 추가한다.
관리자 Root 실행·원본 nkow2i91 수정은 여전히 수행하지 않았다.

최종 Evidence **ev_85325b546f22428990a3cb8572739c58** (PARTIAL),
`docs/evidence/worker-cancel-repair-final-20261016-state571.json`, SHA256
**e581d0f58746b6cfda2ea7a6eb2525b0ca4ad220c99b9ee89288ce71175f2dd5**,
checkpoint **cp_856900cc96184db1af5261a041e4cf78**, **state_version573**.
앞선 ev_d550f86096984d7a98177b71941c9b0e / cp_b1413373e42b4da29e5a2530350adc59와
그 report a08cfe29...는 최종 framing 검증 이전 이력으로 그대로 보존했다.

## 최신 작업: Worker Isolation / Launcher Validation

판정: **PARTIAL — OS 준비 실제 관측·서비스 실패 분석·검증 방법·GUI·DEV 회귀 완료. UID996 자원/Launcher 시험은 관리자 실행 대기**. 시작 실제 state567,
checkpoint cp_ec28ff8a4c4e42daa4f910463f948791. 기존 dirty branch/HEAD를 보존했다.
현재 Actor는 UID1001/CapEff0, Worker는 실제 **UID996/GID988/private group만,
/home/aicompany-worker0700/nologin**이다. Root Claude2.1.284 전체 bytes와
Codex0.160.1 **44개 파일 전체 bytes/mode/ancestor**를 public pinned 배포와
재검증했다. 설치 재실행·sudo 시도·Root/UID 전환·서비스 재시작은 하지 않았다.

### 관리자 결과와 C 실패 보존

사용자는 B 성공, C의 실제 Worker 접근/차단·네트워크 없는 CLI version·원래
운영자 CLI3개 보존을 확인했다. 이 항목은 **USER_REPORTED**이며 현 UID에서
재실행했다고 표시하지 않는다. C 전체 **exit1은 그대로 보존**한다. Root-private
before.json은 현재 계정이 읽을 수 없어 읽거나 수정하지 않았다. 과거 runbook
SHA bab7605655c9cf765299fa33414b81a01e3881d5e0fb6bcf7c4c9ea85d02619f와
준비 report SHA97aeffab8d68bab8a1380bd76dfd125a6de2e8de61b12263732b056d312db8be
불변. 새 진단이 과거 C를 PASS로 덮어쓰지 않는다.

독립 read-only systemd/journal 재조회로 **Harvest oneshot, timer trigger,
2026-10-16 11:43:08 시작·11:43:11 종료·success/status0**, InvocationID
5e11a0e5c5614852a746958d2518a713를 확인했다. 이후 주기 실행의 ID 변화도 정상일
수 있다. 새로운 `service_preservation.py`는 known Harvest timer의 완료·성공·
monotonic trigger/실행 구간과 서비스/타이머 config/link/hash, bounded manager
journal 실패 유무를 검사한다. 오래된 baseline에 없는 설정 증거는 추정하지
않는다. 장기 서비스 PID/InvocationID/NRestarts/config 변경·실제 실패는 거부한다.
새 post-install 구간 capture/compare는 PRESERVATION_CHECK_PASS지만 **서비스
건강/과거 C/Authority/Gate PASS가 아니다**. 기존 Dispatcher failure는 별도 표시.

### Dispatcher 읽기 전용 원인

OS 준비 전 **2026-10-05 06:43:49**, governor live_units **5/4** BudgetExhausted가
Unit materialization에서 전파되어 dispatcher.run_forever가 종료하고 systemd가
4회 재시도 후 start-limit에 도달했다. admission은 fail-closed였다. 현재 occupancy는
**1/4 (DB RUNNING Task332, ledger active0)**이므로 과거5를 현재 측정값으로
사용하지 않는다. 기존 Task/lease/서비스를 정리·해제·재시작하지 않았다. 자동
운영 Dispatcher는 중지돼 있으나 임시 TEST Dispatcher는 독립 실행 가능하다.

### 이번 구현과 실행 경계

- `service_preservation.py` 및13 tests: timer 정상 cycle과 restart/failure/config
  변경 분리. 실제 unit link 및 systemctl의 timer timespan 형식을 확인한 뒤 link
  identity를 기록하고 D-Bus uint64를 사용했다. 초기 실제 capture가 정상 unit
  symlink를 거부한 오류를 수정하고 실제 구간 재조회로 확인했다.
- `validate_worker_isolation.py` 및8 tests: **수동·유한 관리자 TEST 도구**다.
  기존 sandbox worker/test runner의 exact hash를 Root read-only snapshot으로
  사용해 User996/Group988 transient TEST cgroup만 만든다. 정상·의도 실패·빈 suite·
  CPU busy/timeout·memory pressure·setsid child 이후 취소6개; memory/timeout은
  nonzero exit만으로 통과시키지 않고 systemd의 정확한 원인을 요구한다. 자신의
  UUID cgroup 종료만 검사하며 기존 서비스/계정/설치/Launcher/sudoers 변경은 없다.
  Root --run은 **미수행**, PLAN_ONLY와 단위/구문 시험은 실UID proof가 아니다.
- preflight/기존 GUI: 실제 계정/Root CLI 존재, Launcher 미설치/실UID 시험 차단,
  Provider 인증 미확인·AI 미승인, 독립 Review 차단을4개 단계로 분리한다. public
  projection에는 path/UID/group/credential을 노출하지 않는다. 실제 access/자원
  Evidence가 없는 설치 metadata를 VERIFIED로 올리지 않는다.
- 기존 root Launcher에는 current Claim/Contract/Knowledge lease 및 OS cgroup/
  취소/crash 경로 증명이 여전히 없다. naked setuid/exec 경로를 활성화하거나
  작업을 보내지 않았다. 일회성 TEST는 **sandbox backend** 검증일 뿐 이 gap을
  해결한 것으로 계산하지 않는다. 이후 동일 기존 Launcher/Harness에 결속 필요.

### 실제 집중 검증

- 첫 회귀 **63 PASS /1.434초**. 이후 추가2개 결과 판정 시험 및 Context15개를
  포함한 묶음 **42 PASS /47.329초**. 중복은 합산하지 않는다.
- 실제 기존 Ubuntu composite **1 PASS /6.347초**: 임시 approved TEST Task2,
  Claim ec_53ffea0970a74126bb7516372aaba5f6, Unit u0002-a1-57e2704f, Run1,
  Context kctx_8c7e8c9f59264465aaa4e8f0555479e5,
  Evidence ev_056b4de660214fd88d8bcf9b984c9e7a. **UID1001 DEV**이며 양 fake CLI
  Adapter/실제 기존 sandbox/Test/Evidence/중복 거부/Gate DENY 확인. NOT UID996,
  NOT Provider AI, NOT independent Review. distinct Python 시험 총 **81개**다.
- Chromium **1 PASS /18.085초** (suite18.470초), desktop1440x1050/mobile390x844,
  EN/KO, 실제 scoped API/pair/Context/DEV result/revoke/reload. overflow0,
  scoped axe0, pageerror0. 고유 캡처
  `_workspace/mvp-customer-runner/task-1-1792119624176-4c878fd4-8f70-474c-9b43-e4cbe540d586/`.
  desktop/mobile overview 이미지를 직접 열어 설치/TEST/검증 차단의 구분과 가독성을
  확인했다. 로고·green/ivory 유지, 이전 파일 덮어쓰기 없음.
- compileall / JS syntax / diff --check PASS; 새 관리자 명령은 syntax-only.
  **전체 T4 NOT_RUN**, 실제 UID996 자원·취소·자식 정리·canonical Launcher E2E
  **NOT_RUN_ADMINISTRATOR_REQUIRED**. 고객 인증/AI/유료 API/Review/adoption/deploy0.

상세 정본과 **관리자 터미널의 고정 해시 일회성 TEST 명령**:
[WORKER_LAUNCHER_VALIDATION.md](WORKER_LAUNCHER_VALIDATION.md).
새 원문 진단/서비스 metadata·journal 근거/소스·이미지 해시:
`docs/evidence/worker-isolation-20261016-state567.json` (PARTIAL).
같은 UID의0600 TEST 파일은 다른 같은-UID 코드가 읽을 수 있으므로 credential
isolation은 NOT_PROVEN, 고객 인증정보를 넣지 않는다. 실제 Root TEST 출력 수신
후 기존 Evidence에 등록하고 current Claim/Contract/Knowledge/Commit admission과
동일 Launcher backend의 종단 경로를 검증한다. OS 설치를 반복하지 않는다.
**SELF_INTEGRITY=TAMPERED / Task373 BLOCKED 2/2 / 미채택 보호 소스 / 내부 Review
비용 / Codex 상용 자격 / LIVE 차단**은 유지한다. 전체 MVP 완료가 아니다.

최종 Evidence **ev_e4b1743406b143189f9869f702827171** (PARTIAL), report SHA256
**a635f616638a961209bade8fc2999a5eb900413be4c04e57a80c5d0b16a44a6e**,
checkpoint **cp_bd4be6b848dd4cd197732fba076c5ba9**, **state_version569**.

## 최신 작업: 관리자 터미널용 OS 준비 인계

판정: **COMMANDS_PREPARED / 실제 관리자 실행 대기**. 시작 state565,
checkpoint cp_085d89a476d64a33b2bebe0db813b0df. hostname aiworker / Ubuntu24.04.4
x86_64 / aicompany UID1001, 기존 branch/HEAD와 약415개 dirty/untracked를
보존했다. Worker 계정·home·root native 설치는 아직 없다. sudo 명령 재시도,
root 변경, 서비스 재시작·배포, AI·로그인·Review·adoption·baseline·unlock은 0회다.

신규 [WORKER_OS_ADMIN_COMMANDS.md](WORKER_OS_ADMIN_COMMANDS.md)에 독립적으로
복사 가능한 A 사전 점검 / B OS 준비 / C 실제 Worker UID 검증을 완성했다.
기존 finite 준비 도구 bytes와 pinned Claude/Codex 배포 bytes·메타데이터·owner/
parent/no-link를 재검증했다. 소스 SHA b5c9f464...49b75는 그대로다. root가
mutable repo 파일을 직접 실행하지 않고 root-private code+public payload 사본을
검증한다. **--probe는 mutable repo dependencies를 불러오므로 이번 명령에서
제외**, 검증은 인라인 코드로 실제 UID에서 수행하게 한다. 기존 단기 예시는
과거 이력일 뿐 현재 runbook을 우선한다. 새 DB/Launcher/검증 엔진이 아니다.

B는 새 root-private snapshot/audit를 만들고 기존 동일 디렉터리가 있으면
재실행하지 않는다. exact account/home/설치 충돌·hash/링크/권한 이상은 fail
closed, 자동 덮어쓰기/재귀 권한 수정/삭제 없음. C는 실제 Worker UID로 source
쓰기·3개 DB 읽기/쓰기·operator realm·privileged socket·sudo 거부와 home/tmp
canary를 검사한다. root installation 전체 byte/mode 검증 후 **network namespace
차단·empty env의 --version만** 실행한다. namespace 실패 시 host fallback 없음.
운영자 Claude/Codex JS/native와 기존 user service state/PID/InvocationID를
기록·비교한다. 현재 web/watchdog active, dispatcher failed, harvest inactive를
그대로 보존하며 기존 dispatcher 실패를 이번 설치 성공으로 숨기지 않는다.

이번 실제 검증: A/B/C Bash syntax 3개, Python AST 3개+Worker 인라인 AST PASS
(명령 실행 아님). 기존 OS preparation 집중 **15 PASS / 0.045초 / FAIL0 ERROR0**.
compileall와 git diff --check PASS. Claude 공식 saved manifest와 Codex release
metadata의 pinned payload hash 일치 PASS. 이전 validated-report SHA
97aeffab8d68bab8a1380bd76dfd125a6de2e8de61b12263732b056d312db8be 불변.
Codex Sigstore verification **NOT_RUN**, checksum 일치를 서명 검증으로 올리지
않는다. GUI 코드 변경/브라우저 재시험 없음(NOT_RUN), 전체 T4 NOT_RUN.

실제 root 명령/Worker UID/CLI version/OS 접근 결과는 **NOT_RUN**이다. 기존
SELF_INTEGRITY=TAMPERED / Task373 BLOCKED 2/2 / 미채택 보호 소스 / maintenance
Review 비용 / Codex 상용 client 자격 / LIVE 차단을 유지했다. 관리자 A→본문 검토
→B→C 결과를 기다린다. 결과 수신 후 canonical state·실UID·hash·오류를 기록하고
기존 current Claim/Contract/Context·자원·취소/철회/crash/자식 정리 TEST를 이어간다.
이번 filesystem/version 검사는 그 TEST나 독립 Review/Gate/전체 MVP 완료가 아니다.

인계 Evidence **ev_d5780351b9dc465e859a18647aad50e6** (PARTIAL, runbook SHA256
bab7605655c9cf765299fa33414b81a01e3881d5e0fb6bcf7c4c9ea85d02619f), checkpoint
**cp_ec28ff8a4c4e42daa4f910463f948791**, 최종 **state_version567**.
문서의 마지막 빈 줄을 초기 whitespace 검사에서 발견해 제거한 뒤 tracked 및
untracked diff --check를 재통과했다. 이는 관리자 실행 성공 Evidence가 아니다.

## 최신 작업: Dedicated Worker OS Preparation

판정: **PARTIAL — 승인된 디렉터리4개 실제 생성·권한 검증, 공식 배포 검증/별도 staging, bounded 관리자 준비 도구·접근 probe 보완·GUI/TEST 회귀 완료. 실제 Worker 계정/root CLI 설치는 관리자 권한이 없어 BLOCKED**. OS 승인 자체는 이미 받았으며 다시 정책 승인을 요청하지 않는다. 새 Company/DB/Harness/Gate/Runner/Provider 엔진/Authority 없음.

### 실제 상태와 OS 변경

- 시작 machine state **563**, checkpoint `cp_25ba90f31cf841af8108d72811ab9698`, Evidence `ev_0b6019a3a81c440092bf6549c9fe8947`; branch feature/context-efficiency, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`, 기존 약413건 dirty/untracked 변경을 보존했다. AGENTS/필수문서·실제 Worker/launcher/계정·그룹·권한/Provider/프로세스 격리 계약을 확인했다. 환경 상태 tool/policy snapshot은 가용하지 않았고 이를 root/network 권한 증거로 쓰지 않았다.
- 실제 계정은 **aicompany UID/GID1001 (aicompany/users)**. `sudo -n -l` exit1 **password required**. 암호/credentials/aiworker의 로그인 세션을 탐색하거나 root 권한 우회를 하지 않았다. `aicompany-worker`/home/fixed Launcher/root-native 경로는 실제 **미존재**다. aiworker는 sudo/adm/docker/lxd 그룹이라 재사용하지 않았다.
- OS 변경 전 대상 부재·ancestor owner/non-symlink/other-write를 확인하고 명령·영향·복구를 readiness 문서에 기록했다. 그 뒤 실제 `mkdir --mode=0711 /srv/ai-company/worker-runs`, `mkdir --mode=0700 /srv/ai-company/repo/_workspace/worker-isolation`, 동일 mode0700의 `workspaces`, `launches`를 생성했다. 모두 **UID/GID1001**, 기존 ancestor mode/owner 변경 없음. 루트0711은 Worker에게 root 생성/rename 권한을 주지 않고0700 metadata는 Worker 접근을 막는 구성이다. **실제 UID 거부 증명은 계정 생성 전 NOT_RUN**. 작업/launch 파일은 없고 rollback은 해당 새 디렉터리가 비어 있을 때만 leaf-first rmdir, 데이터가 생기면 보존한다.
- 계정 생성·root 파일 설치·chown·sudoers·서비스 변경은 **0건**. 운영자 CLI의 UID/GID/mode/bytes를 보존했다. Claude original755/SHA `5cd90a...f88f`, Codex JS775/SHA `61b019...cf70`, native775/SHA `f34a4d...1e35`다. Codex guard를 우회/완화하거나 원본 CLI를 실행하지 않았다.

### 실제 배포 검증·구현·신뢰 경계

- private `_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj/`: 공식 Claude2.1.284 public key fingerprint **31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE**, manifest GPG **VALIDSIG PASS**, linux-x64 native SHA256 **5cd90aabd83f8a15136c35aa37bb1d92b348993573316643dc3fe4e04afbf88f** 일치를 확인했다. public 실행파일 bytes만 별도0555 파일로 staging했으며 **owner는 아직1001, root trusted installation 아님**. 임시 GPG home만 사용했고 실제 운영 keyring/로그인/인증 파일은 읽거나 복사하지 않았다.
- 공식 Codex standalone installer는 HTTPS redirect 후 releases.openai.com에서 받아 **읽기만** 했다. 처음 redirect 미추적으로0-byte 파일이 반환된 것을 발견해 HTTPS-only follow로 수정해34564-byte script를 받았다. 파이프 실행/root installer/업데이트/로그인은 하지 않았다. 공식0.160.1 release metadata/체크섬 목록/전체 native package160785122 bytes SHA **340801565906a7028f6baaa9ab6853addaef221f0016a1417a7c1ffdd96c21f0** 일치,54 members/44 regular files/링크 없음/ELF·helper/resource 전체 레이아웃·version을 검증했다. native entry는 기존 operator native와 동일 SHA다. **Sigstore signature 검증 NOT_RUN**(tool 없음); bundle digest 일치를 signer 검증으로 보고하지 않는다. 공식 출처·digest와 root ownership은 다른 보장이다.
- 신규 `deploy/authority/prepare_worker_os.py`: 기존 배포 모듈 아래의 **수동·유한 OS 준비 도구**다. 기본 PLAN_ONLY; root --apply만 pinned public bytes/native archive·version·링크/크기/기존 account/group/home/설치 충돌을 검사한 뒤 absent 비특권 system account/private group/nologin·private home/tmp/cache/config/data를 준비하고 separate root-owned versions를 설치한다. installer script/Provider를 실행하지 않으며 임의 shell/cwd/target API가 아니다. root dirs0755, 실행 members0555/기타0444; native full layout 보존, old 설치 overwrite/blanket chmod/계정 group 변경/자동 cleanup 없음. optional 기존 access-only probe는 실제 Worker UID로만 실행되며 malformed/wrong-UID 보고를 거절하고 **filesystem-only**, 실행/Review/Gate/성능 증거와 분리한다. 현재 process에서 --apply는 **root 확인 즉시 exit1**, 실제 적용 0건.
- root source frozen SHA **b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75**. 관리자에게 private root copy→해시 검사→한 번의 --apply --probe 절차를 준비했다. 아직 root-owned script를 생성하지도 않았다. 상세 command/대상/689814717-byte 설치 payload·idempotence/실패 후 복구는 [Ubuntu readiness](UBUNTU_PROVIDER_READINESS.md#exact-administrator-action-already-scope-authorized-not-performed)에 있다. 관리자 실행은 새 Founder 정책/AI 사용 승인이 아니다.
- 기존 `worker_launcher_entry.py`의 **staged fixed path**, preflight/probe를 versioned native layout으로 맞췄다: `/usr/local/lib/ai-supervisor/providers/{claude/2.1.284/claude,codex/0.160.1/bin/codex}`. default Dispatcher LEGACY/실행 policy/모델·Gate 불변. root helper나 Launcher를 OS 서비스로 등록/활성화하지 않았다. source는 여전히 정식 미채택이다.
- 기존 `worker_probe.py`에 canonical DB **읽기 거부** 검사도 추가하고 fixed native file/parent chain을 기존 launch client 검사로 재사용한다. preflight probe의 환경 상속을 제거했다. source read-only 검사·private groups/sudo/socket·home write canary·unknown service/network scope를 보존한다. 현재 실제 Worker가 없으므로 실UID 검사 결과는 생성하지 않았다.
- 같은 UID의0600 **TEST 파일**을 별도 subprocess가 읽을 수 있음을 실제 검증했다. 따라서 Worker home700은 고객 credential 분리가 아니다. 기본 고객 auth 미저장, 향후 원본 client/direct-auth realm과 untrusted tool 실행의 UID/filesystem/process/network 경계 및 실제 검증 필요를 기록했다. 아직 그런 credential-broker/새 인증 아키텍처를 만들지 않았고 원본 auth method를 제거/중계하지 않았다.
- 기존 GUI는 server metadata의 workspace-only/Worker 미설치/CLI 보안 실패·미설치/Launcher 미설치/고객 인증 필요/AI 미승인·미실행/독립 Review 차단을 실제로 보여준다. 서버 진단은 기존 founder-only scoped API를 유지하고 customer TEST 기기 관측과 분리한다. 영한·green/ivory/logo 보존. 미동작 login/download/가짜 AI 결과 없음. 다음 auth/profile 조건을 충족하지 않은 설치를 Ready/VERIFIED로 표시하지 않는다.

### 실제 검증과 증거

- 최종 focused 선택 **82 PASS, 19.675초, FAIL0/ERROR0** 범위(Worker OS15, 기존 authority/receipt/workspace/isolated/freshness/security, observation/connection). 새 mock-root 시험은 실제 root/Worker 시험이 아니라고 명시했다. 마지막 작은 home-dir 보완 후 OS15도 별도 PASS, 중복 가산 없음. account/CLI 실제 적용·cross-UID resource/cancel/setsid·Claim/Context Worker E2E는 **BLOCKED/NOT_RUN**이다. 과거374/384 전체 재실행 또는 T4 완료가 아니다.
- 실제 기존 Ubuntu composite **1 PASS, 7.082초**: approved disposable TEST Task/Contract/Commit/Knowledge→Dispatcher/Claim/Unit→현재 DEV Runner/real systemd·bwrap→양 Adapter/fake CLI→실제 Test/Evidence→Gate DENY. **원래1001 실행 환경**이며 새 dedicated UID로 표시하지 않는다. selected Raw 참고자료 동의/hash·stale/다른 고객/중복/결과 거부와 기존 비용·Review 보장을 보존한다.
- 실제 Chromium **1 PASS, 18.835초**, desktop1440×1050/mobile390×844, EN/KO, scoped API/pair/Context/실제 deterministic report·철회·refresh·서버 준비 상태. overflow0/scoped axe0/pageerror0. 새 고유 `_workspace/mvp-customer-runner/task-1-1792105872392-61b4270c-a4cd-40e7-8023-1621dd42be95/`의 desktop/mobile overview/connected·Korean 캡처와 trace를 보존했고 양 overview 이미지를 직접 검수했다. root 미설치/TEST 결과가 시각적으로 혼동되지 않음을 확인했다. 이전 파일 덮어쓰기 없음.
- compileall / JS syntax / git diff --check PASS. **전체 T4 NOT_RUN**. 실제 Claude/Codex 실행·구독 소비·유료 API·maintenance independent Review·고객 코드 외부 전송 **0회**. 공개 배포·운영 서비스 restart·baseline/adoption·Task373 unlock **0회**. 실제 비용/토큰 데이터 NOT_AVAILABLE, 인프라 비용 NOT_MEASURED.

### 남은 상태와 필요한 행동

현재 **SELF_INTEGRITY=TAMPERED / Task373 BLOCKED 2/2 / 정식 adoption 미완료 / 내부 Review 비용 미확보 / Codex commercial eligibility 미확인**을 재조회했다. 기존 Authority/Harness/Gate/UNKNOWN/Knowledge 승격/Raw consent를 유지한다. OS 승인이 이 조건을 대체하지 않는다.

다음은 **관리자 터미널에서 이미 승인된 준비 절차 1회 실행**이다. 소스/공식 배포 증거 검토 후 frozen root copy/hash 검사를 거친 명령을 사용하고 결과를 확인해야 한다. sudo 비밀번호·로그인 정보를 AI에게 전달하거나 광범위한 passwordless sudo를 추가하지 않는다. 이 단계 후 실제 UID/owner/native file/access 결과를 재조회하며, 원래 staged Launcher의 current Claim/Contract/Context lease·자원/child containment/취소/crash·trusted Test/독립 Review/정식 adoption 없이는 LIVE는 여전히 차단한다. 고객 credential은 공유 Worker 홈에 넣지 않는다. 최초 AI1회 계획은 정확한 Provider/model·새 approved TEST Task/Commit/Knowledge/전송/사용량·중지 범위가 준비된 후 별도 승인하며 현재는 실행 가능한 승인안이 아니다.

OpenAI Docs 지침은 공식 standalone 설치/상용 인증과 로컬 설치를 구분하는 데, 환경 지침은 주어진 관리자/네트워크 권한을 가정하지 않는 데 적용했다. 정식 **PARTIAL Evidence `ev_3c84a91dd59e466ca40c43078d7e642c`**, report `_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj/validated-report.json`, SHA256 **`97aeffab8d68bab8a1380bd76dfd125a6de2e8de61b12263732b056d312db8be`**다. source/문서/시험12개와 고유 artifact19개의 hash를 검증했고, 이전 report bytes/SHA를 보존했다. STATUS 등록 후 bookkeeping/checkpoint는 hash 대상에서 제외했다. checkpoint **`cp_085d89a476d64a33b2bebe0db813b0df`**, 최종 **state_version565**. 전체 MVP/Worker 격리/Provider LIVE/Agent Evolution 완료 선언이 아니다.

## 최신 작업: Dedicated Worker & Provider LIVE Readiness

판정: **PARTIAL — 실제 Worker/CLI 권한 감사, 기존 isolated Adapter의 거짓 성공·receipt 결속 수리, Worker Git freshness 회귀 수리, 기존 preflight/GUI 진단 연결 및 결정적 시험 완료. 전용 Worker 설치·교차UID E2E·고객 인증·Provider LIVE는 BLOCKED/NOT_RUN**. 새 Company/Harness/Gate/DB/Runner/Provider 엔진 없음. OS 계정·설치·권한·서비스 변경 승인 전에는 실행 환경 완성이라고 보고하지 않는다.

### 실제 조회·원인·재사용

- 시작 canonical **state_version561**, checkpoint `cp_87944e40c9824bd8ae2b46361dcffdde`, PARTIAL Evidence `ev_fa6a0f0b948a4198a27be990e7333e8f`, branch feature/context-efficiency, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`와 기존 약412건의 dirty/untracked 상태를 보존했다. bootstrap/harness status 및 적용 AGENTS/필수 문서/기존 fixed launcher·Dispatcher·Knowledge/Context·Adapter·web 경계를 읽었다. 운영 Vault를 편집/초기화하지 않았다.
- 실제 **aicompany-worker 없음**, fixed launcher `/usr/local/libexec/aicompany-worker-launch` 없음, worker-runs/private worker-isolation metadata 없음, fixed `/usr/local/bin/{claude,codex}` 없음. `aicompany` UID/GID1001 aicompany/users. `aiworker` UID/GID1000은 adm/sudo/docker/lxd 그룹이라 대체 불가. repo775/_workspace700/DB 및 home 권한은 metadata만 읽었으며 **Worker 실UID 접근 거부·ACL/socket/capability 증명은 NOT_RUN**이다. source/DB/human auth 접근을 허용하도록 바꾸지 않았다.
- **Codex 실제 결함은 symlink777이 아니라 최종 codex.js의 group-write775**다. owner/group1001, parents775/home750. 설치 package metadata0.160.1과 JS의 native package 해석 경로도 확인했다. 실제 `.../codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex`도775다. leaf 하나 chmod로 원본/실행 체인/Worker 안전성이 확보되지 않는다. Claude2.1.284 native leaf755도 operator-owned mutable parents라 Worker용 trusted installation은 아니다. 이번에는 CLI/auth를 다시 실행하지 않았고, 이전 version/help/operator-auth 관측은 과거 증거로 유지했다. 새 auth 상태 **NOT_PROBED**, 인증정보 내용 조회/복제 없음.
- 기존 root launcher는 Task/Unit/source/고정 executable과 UID drop·일회성 receipt를 표현하지만, **current canonical Claim lease/승인 Contract/Knowledge Context 재검사**를 증명하지 않는다. timeout 요청 필드 ≠ root launcher의 OS 제한. process-group kill ≠ cross-UID/setsid 자식 containment·철회/crash recovery. staged 파일을 즉시 설치하거나 default LEGACY를 바꾸지 않았다. 기존8개 Harness validation 경계도 그대로 미해결이다.

### 실제 수정 파일과 기능

- `supervisor/adapters/isolated_worker.py`: root-owned receipt를 읽는 기존 launch client는 그대로 재사용한다. start callback 전에 launch/workspace/Task/Unit/source/provider/Worker UID/PID/start-key 결속, 완료 시 terminal launch/정수 returncode 일치를 검증한다. Claude 기존 terminal parser 재사용 + 빈/오류/잘못된 output 거절; Codex message/thread/최종 completion과 failure/순서/누락/모순/잘못된 JSON 검사. exit0만으로 COMPLETED 금지, 실패 원문을 error에 복사하지 않는다. Mock receipt 통과를 실제 Worker/Claim/Review/Gate 증거로 쓰지 않는다.
- `supervisor/workspace.py`, `supervisor/pipeline.py`: 기존 no-follow bounded Worker 파일 수집기로 내용·mode 지문을 계산하고 isolated test 전후 freshness에 쓴다. Worker `.git`를 trusted UID에서 실행하지 않으며 binding 누락은 실패한다. identity 종류를 명시하고 LEGACY fingerprint/Gate 의미를 변경하지 않았다. source 변화·symlink는 성공 처리하지 않는다.
- `deploy/authority/preflight.py`: 기존 read-only preflight에 `--provider-readiness` metadata 관측을 추가한다. binary/credential 원문·auth·CLI·AI 실행·계정 생성/권한 변경 없음. immutable leaf와 lexical/resolved parents를 구분한다. Codex `_run_once`와 shared bounded native process를 기존 inventory에 반영해 **23 sites / unresolved9**(원래8 + caller isolation 필요한 shared transport1). 기준을 줄여 PASS하지 않는다.
- `web_control_plane/verification.py`, `static/app.js`, `styles.css`: 기존 authenticated Project API에 server 진단의 allowlisted 상태만 연결한다. human_founder 운영자만 보며 다른 고객에는 null; 서버 paths/UID/groups/credentials 미노출. 고객 기기 opt-in 보고와 별도 카드. 설치·Worker 보안 실패·인증 미확인·미실행·독립 Review/최종 검증 미완료를 영한으로 구분한다. 새 login/download/실행 허용 버튼 없음; 원본 logo·green/ivory 보존.
- 시험: 기존 isolated/preflight/project execution/workspace/provider observation/browser case 확장, `tests/test_worker_provider_readiness.py` 추가. PLAN 및 [Ubuntu readiness](UBUNTU_PROVIDER_READINESS.md)에 실제 경계·관리자 대상/영향·후속 1회 LIVE 준비안을 기록했다. 승인·비용·Knowledge 수명주기·Raw 동의·UNKNOWN·독립 Review/Gate 조건은 불변이다.

### 실제 시험과 실패 이력

- 최종 focused Python은 **373개 clean suite(27.378초, FAIL0/ERROR0) + 별도 실제 composite1개 = 서로 다른374 PASS** 범위다. 관련 isolated11·project execution5 재검증은 중복 가산하지 않는다. 과거384/189건 전체 또는 T4 재실행이라고 하지 않는다.
- 초기28개 중1 FAIL은 빈 Claude result를 기존 parser가 JSON 원문으로 대체하는 문제로, 실제 비어 있는 result를 사전 거절했다. 다음60개 중1 ERROR는 오래된 test Context fixture에 build/regression 필드가 빠진 오류였다. fixture를 맞춘 재실행60개 중1 FAIL은 **실제 Worker Git freshness 경계 회귀**를 드러냈다. shell/Git 거부 assertion을 삭제하지 않고 기존 scanner로 수리했고, mode/source/symlink/missing-binding 시험을 추가해63개 clean PASS를 확인했다. 실패 이력을 숨기지 않는다.
- Provider/native transport/connection/runtime/policy/기기 관측116 PASS; Supervisor/team194 PASS. root receipt 위조 target·잘못된 결과/terminal·timeout/output bound·무권한/no-fallback, TEST subprocess stdin/cancel/철회/stale Commit/지식/다른 고객/비밀 상태 유출 거부를 검증한다. 이들 중 Provider/receipt 대역은 명시 TEST/Mock이며 root·Worker 실UID 증명이 아니다.
- 기존 Ubuntu composite **1 PASS, 5.912초**. 실제 승인 TEST source/Task/Contract/Knowledge→Dispatcher Claim/Unit→별도 DEV Runner와 실제 Linux sandbox→양 Adapter/fake CLI→Test/Evidence→Gate DENY. 운영 vendor binary/개인 auth/DB/network를 sandbox에 노출하지 않았다. 전용 Worker 프로세스라고 보고하지 않는다.
- **실제 Chromium1 PASS, 18.080초**(단일 복합 case): 실제 scoped API·페어링·Context 실행/Evidence·철회·refresh, 서버 준비 상태·TEST CLI 관측 분리, 영한, desktop1440×1050/mobile390×844. overflow0/scoped axe0/pageerror0. 고유 `task-1-1792103974815-6019d994-0ab9-4b6e-902b-af49f6a385c4/`의 overview/connected desktop/mobile 및 Korean 캡처를 생성하고 desktop/mobile 이미지를 직접 검수했다. 기존 디자인/출처 가독성과 정렬을 확인했다. 과거 Node129 전체 재실행 아님.
- compileall/JS syntax/git diff --check PASS. **전체 T4 NOT_RUN**. AI 추론/구독 사용량 소비/유료 API/유지보수 독립 Review **0회**, 인프라 비용 NOT_MEASURED. 새 TrustRoot candidate/approval 재사용/채택/잠금 해제/기준선 갱신/운영 서비스 restart/공개 배포 없음.

### TEST lineage, 차단과 다음 행동

고유 composite `_workspace/mvp-runner-validation/ubuntu-provider-TEST-a4upqqj0/trace.json`: disposable TEST Project1/Task2/contractv1, Commit `2045710ee86a6f7be74fca42f4061d29cd2114c6`, Claim `ec_81b0bbc31ab948e0a0652250c961ae8a`, Unit `u0002-a1-9a9442b6`, Run1, Evidence `ev_a0f64af8cf394120850aeffcc66c4942`, Context `kctx_385f720218dd43a181499f5486ea7a3e`다. selected Raw Knowledge ID/version/hash/consent와 source fingerprint를 보존한다. **UNATTESTED_CUSTOMER_RUNNER / Test INELIGIBLE / Review NOT_RUN / Gate DENY / Agent NOT_RUN / improvement NOT_MEASURED**다. live Task373의 완료 증거로 연결하지 않는다.

현재 **SELF_INTEGRITY=TAMPERED / Task373 BLOCKED 2/2 / protected adoption 미완료 / maintenance Review 비용 미확보 / Codex commercial eligibility 미확인**을 재조회·보존했다. Git/운영 Vault·사용자 원본은 보존했다. OpenAI Docs skill로 공식 CLI/App Server/SIWC를 확인해 entitlement 미검증을 유지했고, cloud environment 지침에 따라 이 서버 밖 환경이나 권한을 가정하지 않았다.

다음은 **한 번의 명확한 관리자 준비 승인**이다: absent Worker private 계정/홈, trusted-owned workspace·metadata 디렉터리, 기존 operator CLI를 보존하는 root-owned official native CLI 고정 설치(원본 검증 후). 정확한 대상·권한·영향·되돌림 시 보존 범위는 Ubuntu readiness의 관리자 요청안을 따른다. **현재 미설치 Launcher/sudoers 활성화·서비스 전환·고객 로그인·구독 사용·baseline 채택은 이 준비 승인에 포함하지 않는다.** Worker가 생긴 뒤에만 실제 UID 접근 거부/TEST E2E가 가능하며, current Claim/Context lease·OS 자원/자식 containment·crash/revoke 증명과 정식 protected delta adoption을 충족해야 한다. 이후 exact model/새 승인 TEST Task/Commit/Knowledge/usage/data 범위의 1회 LIVE안을 별도 요청한다. 현재는 모델·LIVE Task/Contract를 선정/승인했다고 꾸미지 않는다.

정식 **PARTIAL Evidence `ev_0b6019a3a81c440092bf6549c9fe8947`**, 보고서 `_workspace/mvp-runner-validation/report-worker-readiness-20261016-6wkU3FA9/validated-report.json`, SHA-256 `b706f09e3e8e466588728efe35d886c205ff0dd30412a520fd2c773628b2a03d`다. source/문서/시험16개 및 고유 artifact8개의 hash와 이전 보고서 보존을 검증했다. STATUS의 등록 후 bookkeeping과 checkpoint-summary는 hash 대상에서 제외했다. checkpoint **`cp_25ba90f31cf841af8108d72811ab9698`**, 최종 **state_version563**. checkpoint CLI의 큰 Git 출력이 tool에서 잘려 등록 결과 JSON을 읽지 못했지만, 중복 실행하지 않고 canonical checkpoint row로 성공/ID를 재확인했다. 전체 MVP·Agent Evolution·전용 Worker 또는 Provider LIVE 완료 선언이 아니다.

## 최신 작업: Ubuntu Server Local Provider Integration

판정: **PARTIAL — 실제 설치·도움말/허용 native 상태 감사, 양 Adapter의 bounded 실행 제어·명시 상태 공유 GUI·실제 Runner/Context/격리 fake CLI 종단 검증 완료. 고객 AI LIVE는 BLOCKED**. 이번 환경은 현재 Ubuntu Server뿐이며 별도 PC/VM/WSL/Tailscale/서버를 구성하지 않았다. 새 Control Plane/DB/Runner/Gate/Authority는 없다.

### 실제 시작 상태·설치·보안 경계

- canonical **state559**, checkpoint `cp_dad784026c3f46f28158d4c553ec2d2c`, Evidence `ev_01c4bf3674624d60a4173652c72ac0e9`, branch feature/context-efficiency, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`와 약410건의 dirty/untracked 상태를 확인·보존했다. SELF_INTEGRITY **TAMPERED**, Task373 **BLOCKED 2/2**를 직접 재조회했다. Gateway CLI의 운영 Knowledge notes34/canonical33/sources2는 그대로다. 새 후보/승인 재사용/잠금 해제/기준선/운영 서비스 재시작 없음.
- 실제 Ubuntu **24.04.4 LTS x86_64**, `aicompany` UID1001. **Claude Code2.1.284**, `/home/aicompany/.local/bin/claude`→`/home/aicompany/.local/share/claude/versions/2.1.284`, mode755. **Codex CLI0.160.1**, `/home/aicompany/.local/bin/codex`→`/home/aicompany/.local/lib/node_modules/@openai/codex/bin/codex.js`, mode775. 실제 `--version`과 Claude/Codex help/auth-help/exec-help/app-server-help에서 옵션을 확인했다. 모델 prompt/exec/App Server listener/update/login/logout은 수행하지 않았다.
- 기존 safe diagnostic으로 Claude native 상태는 **이 운영자 계정의 AUTHENTICATED_REPORTED / claude.ai**만 관측했다. raw auth 출력/email/token/config/account는 출력·저장하지 않았고 credential 파일을 직접 열지 않았다. 이는 고객/Worker 자격 증거가 아니다. Codex 파일의 group-write775는 기존 preparation guard가 **정상 거절**해 auth NOT_PROBED다. 예외를 우회하거나 파일 권한/설치를 바꾸지 않았다. 고객 세션 복사/중계 없음.
- 실제 deterministic sandbox readiness PASS. 그러나 현 프로필은 Python stdlib·승인 snapshot/Context만 노출하고 CLI/home/DB/인증/network는 없다. 기존 `IsolatedWorkerAdapter`·workspace·고정 launcher 계약도 읽었다. **aicompany-worker 계정과 `/usr/local/libexec/aicompany-worker-launch`가 없다**. `aiworker`를 전용 Worker로 사용하지 않는다. Production LEGACY / Worker Isolation DEFERRED 유지. ordinary trusted UID/CLI tool flags/process group을 OS 분리로 표시하거나 root Provider를 실행하지 않았다. 교차UID 인증/실행 검증은 BLOCKED/NOT_RUN이다.

### 실제 구현·재사용

- `supervisor/adapters/codex.py`: 기존 Adapter 기본 경로/모델/권한 정책을 보존하고 Claude와 같은 **opt-in bounded streaming**을 추가했다. 짧은 Context도 stdin, JSONL metadata-only progress, cancel/validate callback·timeout/output bound, process group 정리, 1MB regular/no-symlink terminal file·terminal event 검사를 연결한다. 누락/상충 result·실제 failure event는 성공이 아니며 이 모드에서 report 자동 continuation을 금지한다. `claude_code.py`는 기존 제어를 재사용하고 실패한 native auth의 재인증 필요 관측을 보완했다. 어느 모드도 고객 실행 권한/비용 상한/OS 격리를 만들지 않는다.
- `base.py`/`harness/customer_runner.py`: secret-free 상태 allowlist, 명시 `--remember-local-status`로 private State에 최소 관측을 기억하고 **별도 `run --share-provider-status`**일 때만 기존 authenticated poll에 전송한다. 기본 진단은 로컬 전용이다. version/hash/auth method-state/time/TEST flag만 허용하며 path/account/token/raw output/임의 성공·실행권한 필드는 거절한다. CLI 진단은 네이티브 config/network 접근 가능성이 있어 자동 수행하지 않는다.
- `web_control_plane/verification.py`: 기존 native auth/등록 소유권·고객/Project/device session으로 scope를 결속한 display-only ephemeral cache다. 2개 Provider/1000 cache 상한, 5분 currentness, 미연결 STALE, no-share poll/철회 후 즉시 제거. 다른 고객/Project는 접근 불가. **RUNNER_REPORTED_UNVERIFIED / launch false / actual execution NOT_RECORDED**를 서버에서 붙이며 Provider/Review/Gate를 허용하는 근거로 쓰지 않는다. 새 table/DB/인증 store/실행 endpoint 없음.
- `static/app.js`, `styles.css`, 기존 browser case: 실제 Runner API 관측에 버전·재인증 다음 행동·미검증/TEST·LIVE blocked/사용량 미측정을 연결했다. 기술 hash는 접이식 출처에 둔다. 처음 이미지에서 두 Provider가 붙어 보이는 문제를 발견해 기존 아이보리 카드/그린 라인·여백으로 분리하고 재렌더링 검수했다. 영한·원본 logo/브랜드 유지. 실제 지원되지 않는 login/download/Run 버튼 없음.
- 신규 `tests/test_provider_observations.py`/`test_ubuntu_provider_contract.py`, 기존 native transport/browser 시험 확장. TEST 승인 snapshot에 **현재 실제 Adapter 모듈 bytes와 fake CLI**를 결속해 기존 native Runner·systemd/Bubblewrap에서 실행한다. 실제 선택 Raw Context stdin/hash·parser/진행·duplicate result/Evidence/Gate까지 확인한다. 외부 원본 CLI/credentials/Company DB는 sandbox에 없고 Provider=None/no-network를 유지한다. fake CLI를 Agent/AI Review/실제 추론으로 보고하지 않는다.
- PLAN/Provider/Second Brain/adoption 문서를 갱신하고 [Ubuntu readiness](UBUNTU_PROVIDER_READINESS.md)에 실제 CLI·실행 경로의 미연결 지점·안전 실행 계정·LIVE 승인안을 내기 전 조건을 기록했다. 이전 별도 호스트 runbook은 이력이며 이번 단계의 선행 조건이 아니다. 비용 guard/UNKNOWN·Raw 동의·지식 승격·독립 Review/Gate 조건은 불변이다.

### 실제 검증 결과·오류 이력

- 최종 `tests.test_native_provider_transport` + `test_provider_observations` + 기존 provider runtime/Supervisor/connection/static protected import-frontier: **144 OK, 23.366초, FAIL0/ERROR0**. native I/O34·새 scoped observation7·기존103이다. actual fake subprocess/대용량 stdin·출력/timeout/cancel/stale/auth-expiry/quota/상충 terminal·secret/future/duplicate payload·A/B/Project·no-share/철회/TTL을 검증했다. 고객 인증/추론은 별개다.
- 기존 Runner19 + transport10 + Local Context15: **44 OK, 174.933초, FAIL0/ERROR0**. 실제 TLS·불신 CA/hostname/redirect 거절·Claim/Context/sandbox·단절/재제출·철회/중복·freshness·별도 trusted 재검사를 보존했다. 전체 T4/과거 전체384건 재실행이라고 하지 않는다.
- 최종 Ubuntu 실제 composite TEST **1 OK, 5.990초**. 새 테스트 첫 실행1 ERROR(6.576초)는 report의 없는 `result.output`을 assert 메시지에서 참조한 테스트 코드 오류였다. 실제 schema의 `output`으로 수정해 통과, 마지막 Adapter 변경 후 재실행도 통과했다. 기존 보안 조건을 삭제/완화하지 않았다. **서로 다른 Python 189 PASS(144+44+1)**이고 중복 실행을 더하지 않는다.
- Node/Chromium 전체 선택 **129 PASS, FAIL0/SKIP0, 22.660초**. 카드 시각 수정 후 해당 actual native Runner browser case **1 PASS, 18.575초**로 재검수(129에 중복 가산하지 않음). 1440×1050/390×844 영한, 실제 scoped API/pair/Context/실행·미검증 상태/철회·refresh 확인, overflow0/scoped axe0/pageerror0. desktop/mobile·한글 상세 이미지를 직접 봤다.
- compileall / JS syntax / git diff --check PASS. **전체 T4 NOT_RUN**. 실제 고객 AI 추론/구독 사용량 소비/유료 API/maintenance Review/외부 코드 전송 **0회**. native version/help/auth status 관측과 모델 호출을 구분한다. 인프라 비용 NOT_MEASURED.

### 실제 TEST lineage / GUI / 남은 작업

최종 `_workspace/mvp-runner-validation/ubuntu-provider-TEST-rosj476u/trace.json`: disposable TEST Project1, Task2/contract v1, Commit `1fc954340a8537639f0b0fd759eadbe87c810899`, source `9468eea9bf1feeb87a8d26f14b9757c2215ab72e9c9aa5ff3e7d1a783e9a53d4`, Claim `ec_afd3af4e2af54e7482ceb0e3b7c9cf6a`, Unit `u0002-a1-a1ecb704`, Run1, Evidence `ev_d9869966f37d4c859e7a1ac119635c9c`다. exact Raw Knowledge ID/version/hash와 Context `kctx_69320de9921e411c9040f437e7c3e5e5`를 결속했다. actual test PASS/중복 report idempotent/Claim1개지만 **UNATTESTED_CUSTOMER_RUNNER / Test INELIGIBLE / Review NOT_RUN / Gate DENY / Agent NOT_RUN / improvement NOT_MEASURED**다. live Task373에 넣은 증거가 아니다.

실제 기존 TLS/복구/trusted 재검사는 `tls-positive-e5ip7hav`, `network-reconnect-o7tur50t`, `trusted-rerun-u1elh_0e`의 고유 trace를 남겼다. 최종 GUI 경로는 `_workspace/mvp-customer-runner/task-1-1792103005668-76a85f89-71a3-491c-9d2f-ea140fdfca1b/`의 connected/overview desktop/mobile, Korean mobile 및 dev trace다. TEST 상태 카드는 실제 고객 계정/Provider 실행처럼 보이지 않게 **TEST CLI·미검증**을 명시했다.

LIVE는 **승인만 받으면 바로 호출 가능한 상태가 아니다**. (1) 기존 maintenance Review 비용과 정식 protected source 채택, (2) 안전한 전용 실행 계정/기존 launcher와 Provider-compatible OS/credential/network profile에 필요한 별도 권한·관리자 설정, (3) Codex safe install permissions/원본 및 상용 client 자격, (4) 고객이 실제 실행 환경에서 직접 하는 공식 인증·terms/usage 계약이 필요하다. 일반 계정 credential 복사/root/LEGACY fallback/새 Worker platform으로 우회하지 않는다. 이후 Provider·허용 모델·exact Task/Commit/Knowledge·외부 전송 범위·구독/추가요금·중단/성공 기준을 정한 **명확한 1회 호출안**으로 별도 사용 동의를 요청한다. 지금 모델은 선정/변경하지 않았고 무제한/비용0을 약속하지 않는다.

이번에는 OpenAI Docs 지침으로 공식 Codex CLI/App Server/SIWC를, 환경 지침으로 현 서버 범위·네트워크/자격 경계를 확인했다. 환경 status tool 및 policy snapshot은 가용하지 않았고, 이를 권한 확보로 해석하지 않았다. 정식 PARTIAL 보고서는 `_workspace/mvp-runner-validation/report-ubuntu-provider-20261016-WyrQTMdr/validated-report.json`에 등록한다. 전체 MVP/Agent Evolution/LIVE/Review/채택 완료 선언이 아니다.

등록 결과: **PARTIAL Evidence `ev_fa6a0f0b948a4198a27be990e7333e8f`**, report SHA-256 `07d115eed13750ac7361c7adcc185ad2756f14c4aa5e1675a15faf047f5d7487`, checkpoint **`cp_87944e40c9824bd8ae2b46361dcffdde`**, 최종 **state_version561**. 소스/문서/시험16개와 고유 TEST artifact10개의 hash를 고정하고 STATUS의 등록 후 bookkeeping만 제외했다. 이전 PARTIAL report SHA `4ef88b1c8600f66801d8a35c5545e12d811c22ab1cce3d713db76c416bc64842`는 보존했다. 별도 Task 완료/Review PASS/보호 채택/운영 활성화 증거로 쓰지 않는다.

## 최신 작업: External Runner & native Provider readiness

판정: **PARTIAL**. 기존 실제 Linux DEV Runner/TLS/Context/결정적 실행/Evidence/trusted 재검사를 보존하고, 명시 로컬 CLI 진단과 기존 Claude Adapter의 opt-in streaming I/O를 구현했다. **별도 호스트·고객 PC·Claude/Codex LIVE·독립 Review·보호 채택은 NOT_RUN/BLOCKED**다. 새 앱/DB/Control Plane/Gate/Harness/Runner 엔진/Authority/로그인을 만들지 않았다.

### 실제 조회·재사용·변경

- 시작 canonical **state_version557**, checkpoint `cp_6d2bbb464b5a44d2aa7873992f247938`, Evidence `ev_23d0ca78b3344e8486f2cb909f145f17`, branch feature/context-efficiency, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`와 약410건의 기존 dirty/untracked 상태를 보존했다. 직접 조회에서도 **SELF_INTEGRITY=TAMPERED / Task373 BLOCKED 2/2**다. Company Knowledge는 Gateway CLI 조회만 했으며 notes34/canonical33/sources2다. 운영 Vault/원본/기준선/allowlist를 수정하지 않았다.
- `supervisor/adapters/base.py`: 기존 Adapter에 bounded native subprocess I/O 도우미와 명시 로컬 진단을 추가했다. stdin≤1MiB/총 출력≤1MiB, callback·취소·timeout·출력 초과·입력 pipe 거부 처리, interactive stdin 미상속, process group 정리다. **OS sandbox/탈출 자식 teardown 증명/비용 상한이 아니다.** `diagnose_customer_local`은 absolute executable·기대 SHA·명시 local-probe 동의 후 고정 version/status 명령만 실행한다. 5초/16KiB 제한, 빈 임시 cwd, 실행 전후 hash 재확인. hash/vendor authenticity·상용 자격은 별개이며 실행 파일 교체를 metadata hash로 봉쇄한다고 주장하지 않는다.
- `supervisor/adapters/claude_code.py`: 기존 `run` 기본 경로를 유지하고 `streaming=True` opt-in만 추가했다. prompt는 stdin, 공식 stream-json/verbose·기존 allow/disallow·환경 credential 경계를 유지한다. metadata-only 진행 이벤트, 취소/재인가 callback, Provider session ref와 intended input hash/pipe-written bytes를 기록한다. pipe 기록은 Provider 수신 ACK나 실제 지식 활용 증거가 아니다. 불완전 stdin·실행 중 철회·조기 success 후 취소는 성공 처리하지 않는다. malformed JSON/usage/숫자 처리에서 거짓 청구액을 만들지 않으며 누락/invalid usage는 NOT_AVAILABLE, 정상 client cost도 추정치다.
- `harness/customer_runner.py`: 기존 소스 CLI에 `diagnose-provider`만 추가했다. private State lock을 사용하며 기기에 명시된 원본 program의 `--version`, `claude auth status`/`codex login status`만 요청한다. 계정 email/token/config 경로/raw stdout/stderr를 버리고 whitelist 상태만 **로컬** 출력한다. native config/network 접근 가능성이 있어 자동 실행하지 않는다. 고객 로그인/계정 조회는 이번 세션에서 수행하지 않았다. CP credential/Knowledge 업로드·로그인 대행·AI 호출·API fallback 없음.
- 기존 `Runner.prepare_provider`의 exact Task/계약/Commit/Knowledge/hash/lease 검사와 **Provider=None 실행 금지**를 보존했다. 새 streaming/diagnostic은 이를 우회하는 launch API가 아니다. 기존 Claim/Unit/RuntimeAssignment, Provider-compatible OS/credential profile·공식 자격·사용/전송 동의·비용/UNKNOWN 계약이 준비되기 전 LIVE는 계속 BLOCKED다. Codex 기존 실행 adapter/parser는 변경하지 않았다.
- `static/app.js`/기존 browser case: 실제 서버 Provider declaration 아래에 접이식 로컬 진단·재인증·UNKNOWN 다음 행동 안내를 영/한으로 추가했다. server auth는 계속 NOT_PROBED이며 로컬 보고로 연결 완료를 표시하지 않는다. 가짜 login/download 없음. 기본 화면은 기술 설명을 접고, 자세한 CLI는 필요할 때만 연다. 브랜드/logo/green/ivory 보존.
- 신규 `tests/test_native_provider_transport.py`, 기존 `test_customer_runner_transport.py` 확장. PLAN/Provider/Second Brain/adoption/cost 문서를 연결했고 [외부 TEST runbook](EXTERNAL_RUNNER_VALIDATION.md)에 두 호스트·private HTTPS·프로필/미러/명시 승인·철회/단절/재시작·증거 수집 조건을 구체화했다. 이용 가능한 승인된 별도 호스트/credential이 없어 SSH/Tailscale 스캔·외부 공개/배포를 하지 않았다.

### 실제 시험·실패 이력

- 최종 Adapter/기존 runtime·Supervisor/연결 계약/보호 import-frontier 선택 **128 OK, 2.555초, FAIL0/ERROR0**. 이 중 새 native I/O/진단/streaming **25개**는 실제 별도 **fake CLI** 프로세스 시험이며 real Provider/고객 account 증거가 아니다. 200KB 양방향 pipe, 80KB Context stdin/실시간 event, cancel/timeout/revoke/descendant cleanup, bounded output, closed stdin, malformed usage, auth redaction/expiry/API 구분/hash mutation/사전 동의 거절을 검증했다.
- Runner/transport 선택 실행 **29개 중 28 PASS / 1 fixture ERROR, 120.954초**였다. 새 진단 시험을 setup 없는 preparation 클래스에 넣은 테스트 코드 오류로, 기존 기능/보안 FAIL은 아니다. 해당 시험을 기존 실제 TLS fixture 클래스로 이동하고 **1 OK, 3.583초**로 재검증했다. 잘못된 class 선택자로 실행한 1건도 loader ERROR였으며 실제 정확한 class 재실행이 PASS다. 기존 28개를 다시 2분 중복 실행하지 않았다. 최종 서로 다른 Python 검증 범위는 **128 + 28 + 수정 후1 = 157 PASS**이고, 한 번의 157건 clean suite/T4라고 하지 않는다. 이전 384건 전체 재실행 주장 없음.
- Node **129 PASS / FAIL0 / SKIP0**: 실제 Chromium 포함 cjs26(23.081초) + js103(0.201초)이다. actual API pairing→선택 Context→별도 native DEV process→실제 sandbox→untrusted report/Evidence→Gate DENY, 재조회·철회·영한·diagnostic 안내를 확인했다. 1440×1050/390×844의 기본·상세 화면을 직접 검수했다. 가로 overflow0, scoped axe violation0, pageerror0. 이전 browser129에 새 시험을 중복 가산하지 않는다.
- compileall / JS syntax / git diff --check PASS. **전체 T4 NOT_RUN**. 실제 AI 호출·고객 구독 소비·유료 API·유지보수 Review 0회. 인프라 비용 NOT_MEASURED. 프로그램 대역 설치/CLI I/O·진단은 고객 원본/서명/계정/AI LIVE 검증이 아니다.

### 실제 Evidence / Gate 및 남은 조건

TLS trace `_workspace/mvp-runner-validation/tls-positive-zzc2k4jm/trace.json`: TLS1.3, TEST Task1/Commit `1b9ece9b660ea2a8c74caf3599e8a2974b5d247d`, Claim `ec_47f5a2de157d44999ac4ba7f7a585cc0`, Run1, Evidence `ev_351af590a49646ea971f3d68988d57a6`. 고객 제어 기기 PASS는 Test INELIGIBLE/최종 NOT_VERIFIED다. `network-reconnect-ju0g0pqu/trace.json`은 단절/종료 후 저장 RESULT 재제출, `trusted-rerun-5dbnimx0/trace.json`은 같은 Commit의 새 승인 Task2/Claim `ec_a42cc415742a408fbbaf653fb777f392`/Run2에서 실제 CP sandbox 재실행이다. trusted Test2는 eligible이지만 **독립 Review 누락으로 Gate DENY**다. 이 IDs는 disposable TEST stores이며 live Task373 증거가 아니다.

최종 GUI 고유 경로: `_workspace/mvp-customer-runner/task-1-1792081448585-85e97f91-6aec-4b62-8b18-9745173b83f5/`의 overview/connected desktop·mobile, Korean mobile, dev-runner-trace.json. TEST Claim `ec_0d06a1db0cb2425486d6e7dd0c95dc3d`, Unit `u0001-a1-a76acbe8`, Evidence `ev_9be8249bd4b94364a067ccfd3f041def`, Context ID/version/hash와 Task/Run 실제 연결을 보존한다. 기기 전달/receipt와 Agent 활용/최종 검증/개선 효과는 별개다.

| 잔여 항목 | 현재 상태 / 필요한 조치 |
|---|---|
| 별도 Linux host HTTPS / 실제 외부 고객 PC | NOT_RUN/BLOCKED. 승인된 독립 TEST Linux host·private HTTPS/CA·접근/실행 범위가 필요. 같은 호스트 시험을 외부 고객 시험으로 표시하지 않음 |
| Claude | I/O/진단 준비 PARTIAL, LIVE BLOCKED. 실제 원본 배포 서명·직접 인증/usage·상용 제품 조건·Provider OS profile·전송 동의 필요 |
| Codex | 기존 CLI I/O/진단 준비 PARTIAL, LIVE BLOCKED. 개인 CLI와 commercial app-server/SIWC는 별개; 해당 제품 자격 미확인. token 추출/다른 client 사칭 없음 |
| Provider Context 전달/Agent 개선 | 실제 Provider NOT_RUN, 개선 NOT_MEASURED. pipe 입력이나 검색/노트 수를 활용·개선 증거로 쓰지 않음 |
| 보호 소스/maintenance Review | TAMPERED / Task373 BLOCKED 2/2 / current adoption 미완료 / 내부 Review 비용 미확보. 새 후보·Review·승인 요청·잠금/기준선 갱신 없음 |

공식 조건은 CUSTOMER_OWNED_PROVIDERS 최신 절에 근거를 연결했다. OpenAI Docs skill로 Codex CLI/App Server/SIWC 범위를 확인했고 cloud-environment-runtime skill에 따라 제공되지 않은 외부 호스트를 추정·공개하지 않았다. 환경 status 도구/정책 snapshot은 가용하지 않았다.

다음 우선순위는 **승인된 별도 Linux TEST 호스트와 private HTTPS 설정 확보** 후 runbook 실행이다. 그와 별개로 기존 maintenance Review 비용/정식 protected delta 채택, 고객 Provider 공식 자격·직접 인증·usage/data consent·OS profile을 해결해야 LIVE를 연결할 수 있다. 추가 구현만으로 이 외부 조건이 충족되었다고 표시하지 않는다. 실제 고객 AI 사용·구독/유료 호출·데이터 외부 전송·운영 반영 승인을 이번 요청으로 추정하지 않았다.

정식 **PARTIAL Evidence `ev_01c4bf3674624d60a4173652c72ac0e9`**, 보고서 `_workspace/mvp-runner-validation/report-external-native-20261016-4FHUo89w/validated-report.json`, SHA-256 `4ef88b1c8600f66801d8a35c5545e12d811c22ab1cce3d713db76c416bc64842`다. checkpoint **`cp_dad784026c3f46f28158d4c553ec2d2c`**, 최종 **state_version559**. 소스/설계/시험 파일13개와 고유 artifact9개의 hash를 고정했으며 STATUS의 등록 후 bookkeeping은 제외했다. 이전 보고서 SHA `96413da0722f729db0b029f8a057ae17210d35c3f5aff222c64fb7150242b460`를 보존했다. 이 보고서는 독립 Review PASS/최종 VERIFIED/보호 채택 또는 전체 MVP 완료 증거가 아니다.

## 최신 작업: Real Local Runner validation & Provider preparation

판정: **PARTIAL — 동일 호스트의 실제 TLS·독립 DEV 프로세스·기존 sandbox/Evidence 재검증과 최소 Provider 준비 계약 구현. 별도 호스트·실제 고객 PC·Claude/Codex LIVE는 미검증/BLOCKED**. 이전 Runner/페어링/지식/GUI와 기존 차단을 보존한다. 새 앱/DB/Control Plane/Runner 엔진/Authority/Harness/Gate를 만들지 않았다.

### 실제 상태·변경 및 재사용

시작 canonical state_version **555**, checkpoint `cp_2cdb456ef88f4aecb1b90824cb8f6b25`, PARTIAL Evidence `ev_ccd7896fc1c045118dd042f8be1aa3d6`, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`, feature/context-efficiency dirty worktree를 조회·보존했다. SELF_INTEGRITY TAMPERED/Task373 BLOCKED 2/2/live Managed schema 미활성도 재조회했다. 과거 555를 추정 최신값으로 쓰지 않고 실제 API에서 확인했다.

- `harness/customer_runner.py`: 기존 packet 검사를 `validate_package`로 재사용한다. 신규 `prepare_provider`는 local exact Git/Commit/fingerprint와 CP native lease에서 Task·계약·Knowledge/Context/권한 currentness를 재확인하되 **현재 deterministic profile이 Provider 실행을 금지하므로 항상 launch blocked**다. `inspect-provider --provider ... --binary <explicit absolute executable>`는 로컬 metadata/hash만 관측하며 CLI/로그인/Provider를 실행하지 않는다. 사전 state/연결 계약을 유지하고 Provider token은 읽지 않는다.
- 기존 `supervisor/adapters/base.py`, `claude_code.py`, `codex.py`: 같은 `prepare_customer_local` 인터페이스와 공통 준비 계약을 제공한다. executable regular/executable/mode/최대 512MiB·read 중 변경 검사와 SHA, stdin/structured output·권한·취소/UNKNOWN·인증/usage·정식 자격 선행 조건을 분리한다. binary hash는 vendor proof가 아니며 `PRESENT_UNVERIFIED`, version NOT_RUN, auth NOT_PROBED다. Task 입력은 ID/version/hash만 반환하고 원문 Context를 다시 출력하지 않는다. 양 Provider의 기존 `run` 경로/글로벌 model/비용 guard는 변경하지 않았다. 고객용 launch API나 원래 계정을 대리하는 인증을 만들지 않았다.
- 기존 `static/app.js`: 실제 서버 Provider declaration에 연결된 접이식 AI 도구·검증 경계 패널을 추가했다. 원본 CLI/상용 auth 차이, 인증 미확인·usage 출처·준비 CLI·철회/만료 후 새 pairing 안내를 영/한으로 표시한다. 설치/login 버튼이나 connected 성공을 꾸미지 않는다. 로고/green/ivory·기존 GUI 구조는 유지한다.
- `tests/test_customer_runner_transport.py` 신규, 기존 browser case 확장: 기존 TEST fixture/auth/Claim/Context/sandbox를 그대로 이용한다. ephemeral 127.0.0.1 TLS terminator와 별도 native Python 프로세스를 사용하며 모든 고객 자료는 TEST다. self-signed TEST CA는 command-local SSL_CERT_FILE로만 지정하고 certificate/hostname 검증을 끄지 않는다. 외부 서비스·방화벽·DNS/공용 trust store를 변경하지 않는다.
- PLAN/SECOND_BRAIN_INTEGRATION/CUSTOMER_OWNED_PROVIDERS/VERIFICATION_EXECUTION/ADOPTION_REVIEW_DEPENDENCIES를 현재 검증 범위와 공식 조건에 맞춰 갱신했다. 원격 보고를 믿게 하는 Gate 수정이나 새 CI adapter는 없다.

### 실제 검증 결과와 실패 이력

- 최종 선택 `python -m unittest tests.test_customer_runner.CustomerRunnerTests tests.test_customer_runner_transport tests.test_provider_connection_contracts -q`: **36 OK, FAIL 0, ERROR 0, 114.238초**. 기존 Runner19·새 TLS/Provider/독립 재실행9·계약8이다. assertion을 HTTPError/ValueError로 더 좁힌 Provider Context case는 **1 OK, 5.795초**로 별도 확인했으며 중복 가산하지 않는다. 전체 384건/full T4 검증이라고 하지 않는다.
- 기존 Adapter/provider runtime/Supervisor/보호 import-frontier 회귀: **95 OK, 2.062초**. Provider mock/CLI 대역 기반 runtime 단위 시험은 실제 AI 호출 증거가 아니다. 실제 TLS/sandbox 시험과 구분한다.
- Node/Chromium 선택 전체 **129 PASS, FAIL 0, SKIP 0, 22.692초**. 실제 native device process/기존 HTTP API·Gateway·sandbox·Evidence/Gate deny, Provider/auth 설명과 가짜 실행 버튼 부재, 영한/refresh/revoke를 확인했다. 1440×1050/390×844, horizontal overflow 0, Second Brain scoped axe 0, page error 0. 최종 desktop/mobile 이미지를 직접 검수했고 긴 CLI는 작은 화면에서 줄바꿈된다. 기본 화면은 기술 설명이 접힌 상태다.
- 실제 TLS positive: **TLSv1.3**. native pairing→poll→start→lease→actual sandbox→result/Evidence 통과. 불신 cert 및 SAN hostname mismatch는 app request가 한 건도 도착하기 전에 거절한다. redirect로 bearer를 다른 origin에 넘기지 않는다. runtime의 기존 TLS 기본 검증이 정상이라 이를 완화/대체하지 않았다.
- 실제 실행 중 TEST TLS upstream 503 단절: native lease 손실로 sandbox 종료·RESULT journal 보존, 연결 회복 후 새 CLI 프로세스는 **저장 report만 재제출**한다. Claim은 **1개**, PASS 아님. endpoint로 report가 실제 회수되면 BLOCKED라는 관측 결과이고, 회수 불가/teardown 불명확인 경우는 기존 UNKNOWN 경로를 유지한다. 일반 인터넷/방화벽/NAT 전체나 CP process restart 검증으로 확대하지 않는다.
- 독립 검증: remote Task #1 PASS는 Test admission INELIGIBLE이다. 같은 Commit으로 정상 GUI API draft(parent)→Task #2/version2→명시 승인→execution request→새 Context→새 Claim/Unit→실제 CP sandbox를 실행했다. trusted Test Run #2만 eligible, 독립 Review 없음으로 **Gate DENY**다. remote PASS/옛 Evidence를 복사하거나 Review로 바꾸지 않았다.
- 최초 transport fixture는 ManagedFixture mixin을 누락해 5개 setup ERROR가 발생했고, import한 TestCase alias 때문에 기존 19개도 중복 탐색됐다(27건 중 22개 통과/5 ERROR). 별도 단일 case도 같은 setup ERROR였다. mixin을 재사용하고 module import로 고쳐 중복 탐색을 제거했다. 다음 9건 중 8 PASS/1 FAIL은 새 trusted Task에 정상 execution request를 누락해서 기존 Dispatcher가 RACE_LOST로 거절한 것이었다. 실제 `/request` API를 거친 뒤 9건 clean PASS(39.276초), 최종 36건 clean PASS다. 기존 보장/테스트를 삭제하거나 기준을 낮추지 않았다.
- compileall/JS syntax/git diff --check PASS. **전체 T4 NOT_RUN**. 실제 별도 고객 Linux 호스트·외부 PC·외부 HTTPS/방화벽·고객 CLI 인증/계정·AI 호출·독립 Review·보호 채택·배포는 NOT_RUN/BLOCKED다. paid/customer-subscription/maintenance Review 호출 0회, infrastructure NOT_MEASURED다.

### 검증 수준 / Provider / 남은 조건

| 구분 | 이번 실제 상태 |
|---|---|
| 동일 호스트 격리 TEST 및 TLS | VERIFIED (DEV): 별도 native process, 실제 TLS1.3/PKI·SAN 거절·연결 단절/복구·기존 sandbox·Evidence |
| 별도 Linux 호스트 간 TLS | NOT_RUN/BLOCKED: 이용 가능한 승인 호스트·접근 설정 없음 |
| 외부 고객 PC/네트워크 | NOT_RUN/BLOCKED: 설치·방화벽/NAT·네트워크 정책 미검증. 임의 외부 공개 없음 |
| Claude Code | PREPARATION PARTIAL / LIVE BLOCKED: 원본 binary·직접 인증/usage·상용 조건·Provider 격리 필요. 실제 고객 설치·signed manifest·auth NOT_RUN |
| Codex | PREPARATION PARTIAL / LIVE BLOCKED: 개인 원본 CLI 직접 사용과 commercial app auth는 별개. 이 배포 형태의 직접 wrapper 허용 미확인, SIWC commercial client 자격 미확보 |
| trusted Test / independent Review / Gate | 별도 승인 CP sandbox 재실행은 Test eligible. 실제 독립 AI Review·completion 조건 누락으로 최종 NOT_VERIFIED |
| GUI 및 재인증 | 실제 등록/철회/새로고침·영한·모바일 검증. native/Provider 실제 재로그인은 NOT_RUN, 다음 행동 안내만 제공 |

공식 문서는 CUSTOMER_OWNED_PROVIDERS 최신 절에 연결했다. Claude `-p` local config/hook와 subscription `--bare`의 차이, API credential 선택 시 별도 과금 유형을 확인했고 자동 API fallback은 없다. Codex의 CLI가 존재한다는 이유로 commercial app-server auth/구독 자격을 추정하지 않는다. 로컬 실행 파일을 해시했다고 원본 배포 서명이나 고객 인증이 확인된 것도 아니다. 유료 SDK/모델 호출이나 서버의 기존 운영자 계정을 고객 계정으로 사용하지 않았다.

새 trace는 `_workspace/mvp-runner-validation/tls-positive-4ufcx72f/trace.json`, `network-reconnect-vqet32p8/trace.json`, `trusted-rerun-i4ryoxia/trace.json`이다. TEST TLS Task #1 Claim `ec_7c7db59a56e04b719649ed43f63bfe26`, Evidence `ev_1ce78f55210a4875ab3484ba39065b1b`; trusted 재실행 Task #2/version2 Claim `ec_513bdb1fb69b49059cad3efaad322ed9`, Run #2다. 모두 disposable stores의 TEST 증거이며 live 고객/Task373 기록이 아니다. 브라우저 고유 경로는 `_workspace/mvp-customer-runner/task-1-1792079964394-85e4db53-f58e-48eb-98ae-316451ddc01e/`다.

다음은 기존 maintenance Review 비용/정식 protected delta·adoption 절차 이후, 승인된 별도 Linux 검증 호스트에서 HTTPS·재인증·CP restart recovery를 확인하는 것이다. 실제 고객 CLI 직접 인증·AI usage/외부 Context 전송은 공식 자격/격리 계약과 별도 동의 후에만 한다. 현재는 SELF_INTEGRITY=TAMPERED, Task373 BLOCKED 2/2, 보호 채택/내부 Review 비용/고객 Codex 상용 자격 차단을 유지한다. 새 후보/잠금 해제/기준선/운영 allowlist·배포·공개·원본 Vault 수정은 하지 않았다.

정식 PARTIAL Evidence `ev_23d0ca78b3344e8486f2cb909f145f17`, report `_workspace/mvp-runner-validation/report-20261016-fiy45BrW/validated-report.json`, SHA-256 `96413da0722f729db0b029f8a057ae17210d35c3f5aff222c64fb7150242b460`다. checkpoint `cp_6d2bbb464b5a44d2aa7873992f247938`, 최종 state_version **557**. source/doc 12개와 trace/browser artifact 7개 hash를 고정했다. STATUS의 등록 후 bookkeeping은 hash map에서 제외하며 등록 보고서/기존 증거를 수정하지 않는다. 이 기록은 실제 customer/Provider 실행·독립 Review PASS·보호 채택 또는 최종 MVP 완료 승인이 아니다.

## 최신 작업: Customer Local Runner integration

판정: **PARTIAL — 인증된 별도 DEV Runner 프로세스의 실제 outbound 작업 수신·격리 unittest·Context·Evidence·GUI 연결 구현. 실제 고객 PC 및 AI Provider LIVE/최종 VERIFIED는 미완료**. 같은 TEST 호스트의 별도 native 프로세스를 실제 고객 기기/구독 실행으로 보고하지 않는다. 아래 co-located-only 절은 보존한 이전 단계 이력이다.

### 실제 상태·재사용 및 구현 파일

시작 state_version **553**, checkpoint `cp_306cf6f9bb6245219bd343f5fc7b1245`, 이전 PARTIAL Evidence `ev_6122931dd1f44cbea299e2d499c529c6`, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`와 feature/context-efficiency dirty worktree를 보존했다. 기존 Session/Task/immutable verification contract/원자적 예산/Claim/Unit/Dispatcher, Gateway/Managed Knowledge/Context Compiler, sandbox/Test/Evidence/Gate 및 GUI를 재사용한다. 새 앱/DB/표/인증 플랫폼/Task 엔진/Gate/Review 엔진을 만들지 않았다.

- `web_control_plane/operator_auth.py`: 기존 exchange/session/audit 및 canonical witness에 좁은 Runner delegation을 결속했다. 사전 명시된 runner scope+live 사람 session/start/manage/Project+별도 동의, owner/Project/device-proof, 5분 일회성 code·실패 3회, 최대 30분/원래 session 이내 별도 bearer, 재사용·다른 사용자/Project·native 권한 상승 거절. 기존 TrustRoot Founder/Tailscale/receipt 보장은 유지했다. live registry/권한을 확장하지 않았다.
- `web_control_plane/verification.py`, `server.py`: 기존 서버에 native HTTPS outbound poll/start/lease/result와 human GUI pair/disconnect/request를 최소 연결했다. native는 bearer-only/모든 Origin 거절/임의 path·command 거절이며 human은 기존 auth/Origin/CSRF/CommandCoordinator/idempotency다. one-use code는 GUI 메모리 한 번만 표시하고 command receipt/Evidence에 저장하지 않는다. secret은 고객 PC state에만 있다. 미인증 로컬 서비스/새 port/daemon은 열지 않는다.
- `harness/customer_runner.py` 신규: 명시 local Git root와 owner/Project init, private 0700/0600 regular single-link NOFOLLOW state, process lock, HTTPS redirect 거절, native pairing, exact Context/profile/expiry/local Commit/hash 검사, 기존 committed snapshot/Bubblewrap/systemd 실행, start 전 journal, duplicate RESULT 재제출·ambiguous STARTED → UNKNOWN, lease 취소/네트워크 손실 시 exact cgroup 정리. 정식 Provider나 CP DB를 읽지 않는다. 소스 CLI만 있고 installer/자동 업데이트/macOS/Windows는 미지원이다.
- `harness/dispatcher.py`, `verification_execution.py`, `verification_sandbox.py`: 기존 CP 프로세스가 Claim/Unit/예약을 소유한 채 exact delegation만 수락한다. 원격 PID/가짜 Agent RuntimeAssignment를 만들지 않는다. sandbox/profile 정의를 공유하며 별도 검증 엔진은 없다. Context에 기존 모든 version/source/Knowledge identity와 native grant/session/device binding을 포함한다. code/credential 없이 기존 Test run/immutable execution artifact/Session Evidence를 생성한다.
- 원격 결과는 서버가 **UNATTESTED_CUSTOMER_RUNNER**로 표시하고 기존 Test admission은 **INELIGIBLE**로 거절한다. 인증된 고객 기기 보고는 OS 실행 진위/독립 Review 증명이 아니다. source/Knowledge/auth 변동·철회 후 원격 teardown을 확인하지 못하면 UNKNOWN 예약을 유지한다. 늦은 PASS로 취소를 덮을 수 없다. co-located trusted 결과와 이 경로를 혼동하지 않는다.
- 기존 `static/app.js`, `index.html`, `styles.css`: Second Brain의 Task 선택 전에도 Runner 연결 방법, 실제 등록/heartbeat, 권한 범위·pairing·Task 실행의 별도 동의, 실제 결과·취소·철회·Evidence 상세와 연결했다. 기기 보고 PASS/최종 미검증, Provider BLOCKED, model charge 0/infra 미측정을 구분한다. 원본 로고/green/ivory, 영한·desktop/mobile을 유지했고 기술 IDs는 상세로 옮겼다. mock 채팅/가짜 download/연결된 척하는 UI는 없다.

### 검증 결과·실패 보존

`tests/test_customer_runner.py`와 `tests/browser/customer_runner.test.cjs`는 TEST Vault/임시 Git/기존 TEST auth+canonical stores/API를 사용한다. actual 별도 `python -m harness.customer_runner` 프로세스가 HTTP로 등록·인증·수신하고 실제 systemd/Bubblewrap unittest를 실행한다. Mock Review/Provider PASS는 최종 증거가 아니다.

- 신규 Python 최종 **19 OK, FAIL 0, ERROR 0, 79.589초**. pairing secret/owner/Project/expiry/replay/3회 제한, native scope/Origin/임의 command 거절, customer B device의 A Task 접근 거절, local source 변경, Knowledge 변경, process lock/symlink, duplicate report/substitution/restart journal, 실제 실행 취소·연결 철회/UNKNOWN retention, 늦은 취소 PASS 거절을 포함한다. 이전 18건 clean run 100.970초와 중복 가산하지 않는다.
- 기존 auth/co-located delivery/verification execution/Provider contract/보호 import-frontier **121 OK, 258.267초**; Dispatcher/customer Context/Managed Knowledge **54 OK, 134.637초**. 별도 선택 실행이며 전체 384건 또는 단일 final frozen-source full regression이라고 하지 않는다.
- Node/Chromium **129 PASS, FAIL 0, SKIP 0, 23.207초**. 실제 GUI pairing/독립 native process/Context 준비/실행/보고·Gate deny·영한·refresh·철회가 포함된다. 마지막 UNKNOWN/취소 race guard 후 같은 실제 browser case **1 PASS, 17.596초**(중복 가산 안 함). 1440px/390px, overflow 0, Second Brain scoped axe 0, page error 0을 확인하고 캡처를 직접 검수했다. 좁은 화면의 긴 기술 ID는 접이식으로 정리했다.
- 최초 실제 E2E는 HTTP thread에서 worker 소유 SQLite 연결을 참조해 503으로 거절됐다. exact claim/unit를 같은 기존 검증 함수로 **별도 canonical read connection**에서 재검사하도록 고쳤다. 정책/확인 조건을 삭제하지 않았다. 초기 fixture expected_revision 형식도 실제 digest envelope로 바로잡았다.
- 추가 18건 시험은 **17 PASS/1 FAIL, 92.376초**였다. 실제 device 철회가 Context freshness도 바꿔 BLOCKED로 종료되면서, 원격 teardown 미확인 상태에 UNKNOWN이 보존되지 않는 문제가 드러났다. 발행된 원격 assignment의 권한/입력 변화는 UNKNOWN으로 정리하도록 수정한 뒤 18건 clean PASS를 확인했다. 실패 이력을 지우거나 assertion을 완화하지 않았다. 이어 취소 후 도착한 PASS 거절 시험을 추가했다.
- compileall/JS syntax/git diff --check PASS. **full T4 NOT_RUN**, 실제 고객 PC/외부 HTTPS 네트워크/OS별 installer/Claude·Codex/유료 API/독립 Review/보호 채택/운영 활성화는 NOT_RUN 또는 BLOCKED다. 실제 유료 AI 호출 0회, infra 비용 NOT_MEASURED다.

### 최소 성과별 판정 및 남은 작업

| 항목 | 실제 판정 |
|---|---|
| 실제 프로세스 pairing/인증 | VERIFIED (DEV): 별도 Python 프로세스, one-use code+private proof, 전용 session. 실제 고객 PC NOT_RUN |
| 고객/Project 제한 전달 | VERIFIED (DEV): own scope/Task/계약/Context/Knowledge/Commit/device/expiry, 다른 customer device 거절 |
| 실제 로컬 테스트/무결성 | VERIFIED (DEV Linux): 기존 OS sandbox/정확한 source와 Context/readonly/no-network. Git worktree를 격리로 주장하지 않음 |
| Harness/Evidence 회수 | PARTIAL: 실제 immutable 결과/trace, 원격 주장임을 표시. trusted Test admission INELIGIBLE/Review 없음/Gate DENY |
| GUI 상태/철회 | VERIFIED (DEV browser): heartbeat/영한/모바일/동의/결과 상세/새로고침 후 revoked |
| 중복·재시작·복구 | PARTIAL: device journal의 no-replay/동일 RESULT idempotence/철회/만료 확인. CP restart는 ephemeral job 소실, existing Claim recovery/실제 외부 재연결 시험 남음 |
| Provider LIVE/Agent Evolution | BLOCKED / NOT_MEASURED: native pairing은 AI 사용 승인이나 개선 증거가 아님 |

CP는 여전히 sanctioned **readable Project Git root/mirror**에서 Commit/source identity를 재검사한다. 고객 PC에만 존재하는 repository를 CP가 검증할 방법은 미구현이다. 고객 파일을 무단 업로드/sync하거나 임의 path를 승인 source로 신뢰하지 않는다. native root는 고객 init에서 명시한 Git 폴더뿐이며 Vault 전체 권한은 없다. local 원본/Vault 수정·삭제는 없고 운영 Knowledge CLI도 notes34/canonical33/sources2를 유지한다.

마지막 live 재조회: state_version **553**(이번 기록 전), **SELF_INTEGRITY=TAMPERED**, **Task373 BLOCKED 2/2**, Managed schema 없음. live store/profile/runner principal scope는 활성화하지 않았다. 옛 후보 재승인·새 candidate·baseline·잠금 해제·Provider 로그인/credential 추출·배포/restart/외부 공개를 수행하지 않았다. 유지보수 Review 비용/정식 보호 채택과 Codex commercial client 자격·Claude 고객 직접 인증/usage consent 차단은 그대로다.

다음은 (1) 기존 보호 채택/maintenance Review 비용·scope의 정식 선행 절차, (2) 지원 Linux의 실제 고객 PC/HTTPS·재인증·CP restart recovery 시험 및 source identity 입증, (3) 기존 보장을 만족하는 원격 테스트 검증 출처, (4) 공식 고객 Provider 자격/직접 인증/별도 usage 승인이다. 실제 AI나 독립 Review 없이 Gate를 완료시키지 않는다. 자세한 계약은 SECOND_BRAIN_INTEGRATION 최신 절을 따른다.

최종 browser artifacts: `_workspace/mvp-customer-runner/task-1-1792078837617-e1823453-6f92-44cc-a993-4a28c19310d0/`의 `device-connected-1440.png`, `device-connected-390.png`, `device-result-ko-390.png`, `dev-runner-trace.json`. disposable TEST Task #1/Commit `e22b6895208c6b26baca655135fe4fccba7cf189`, Claim `ec_702c21eaddc54f1c86891745c97d7993`, Unit `u0001-a1-5b7472f3`, Run #1, Context `kctx_075ed1f5052c4b5ba215c626de039d0e`, TEST Evidence `ev_39c3b2d905d048bd8b3da95e502d91d2`다. 실제 보고 PASS/Test INELIGIBLE/Gate DENY/NOT_VERIFIED다. 이 IDs는 DEV disposable stores의 trace이며 live Task373 실행 증거가 아니다. 이전 보고서 SHA `2d2b2f4b8d81361b193f41adf1646d96a9e03d8db6f3ecee9821a92a5d9785b0`를 보존했다.

정식 PARTIAL Evidence `ev_ccd7896fc1c045118dd042f8be1aa3d6`, report `_workspace/mvp-customer-runner/report-20261016-2kpzDtc7/validated-report.json`, SHA-256 `ed71344d54892b662fe36f6a4380bbbfb03006975919253652d681288e6d107e`다. checkpoint `cp_2cdb456ef88f4aecb1b90824cb8f6b25`, 최종 state_version **555**. 구현/문서 15개 및 고유 browser artifact 4개의 hash를 report에 고정했고 STATUS의 등록 후 bookkeeping만 제외했다. 이 등록은 실제 고객/Provider 실행, 독립 Review PASS, Task373 완료, 보호 채택 또는 운영 활성화 승인이 아니다.

## 최신 작업: Local Runner & governed Context execution

판정: **PARTIAL — 동일 호스트의 기존 격리 worker에 인증된 Context 전달/실제 Test/Evidence/GUI 연결. 고객 PC pairing 및 실제 Agent LIVE는 BLOCKED**. 고객 PC용 완성 Runner나 Agent Evolution 완료로 보고하지 않는다. 새 앱/DB/Task 엔진/Gate/인증 체계를 만들지 않았다.

### 감사·재사용·실제 구현

- 시작 state_version **551**, checkpoint `cp_cd6140be36584ab085eb989745aa2742`, HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`, branch feature/context-efficiency와 dirty worktree를 보존했다. 기존 Dispatcher/Claim/Unit/원자적 예산, fixed profile/systemd/Bubblewrap, Test/Evidence/Gate와 Gateway/Compiler/REUSE를 그대로 사용한다.
- 기존 Claim은 로컬 PID/process identity에 결속돼 있고 서버 Supervisor runner는 고객 PC 등록 서비스가 아니다. 따라서 원격 runner가 연결된 것처럼 표시하거나 외부 결과를 canonical Claim으로 위장하지 않는다. 이번 구현은 기존 trusted worker 프로세스의 **ephemeral in-process adapter**다. remote enrollment/transport/폴더 grant/reconnect는 미구현이다. 새 loopback HTTP API나 미인증 daemon을 열지 않았으며 기존 HTTP auth/Origin/CSRF는 유지한다.
- `web_control_plane/verification.py`: 기존 protected 어댑터에서 live HumanPrincipal 재인증, Project/start/manage 권한, private owner, exact current prepared Context와 별도 동의를 강제한다. `knowledge.py`는 기존 scoped 자료 조회/실제 컴파일을 재사용하는 wrapper다. 원문/권한을 caller label로 재구성하지 않는다. credential은 메모리에만 있고 패키지/증거에 저장하지 않는다.
- `harness/verification_execution.py`: Context package에 exact Task/contract version/Commit/Project source/workspace identity, Knowledge/version/source/hash/excerpt, manifest/view/text hashes, Claim/Unit/runner ID, 고정 읽기 전용·network/provider 없음·임의 명령 금지 권한, 120초 이하 만료를 결속한다. JSON export는 bearer 권한이 아니다. 준비된 private Context가 있는데 인증 adapter가 없으면 조용히 제외하는 대신 차단한다. revalidation/freshness의 결정 로직은 기존 protected 실행 모듈에 두며 Knowledge Ledger가 Authority가 되지 않는다. 기존 보호 inventory/import-frontier를 완화하지 않았다.
- `harness/dispatcher.py`: 기존 deterministic branch의 Claim/Unit/예산 경로에만 명시 adapter를 전달한다. `verification_sandbox.py`, `verification_test_runner.py`: 기존 isolated worker에 임시 read-only Context만 mount하며 고객 tests import 전에 hash/만료/권한을 검사하고 수신 receipt를 남긴다. 실행 직전·monitor·종료 후 재인가/재검사한다. 철회 시 exact cgroup을 정지하고, teardown UNKNOWN이면 기존 UNKNOWN 예약을 유지한다. source 원본/운영 Vault/Company source를 수정하지 않는다. 결정적 worker에 가짜 Agent RuntimeAssignment를 만들지 않는다.
- `knowledge/task_context.py`, 기존 Knowledge API: 본문 없는 기존 immutable execution Evidence의 owner-scoped projection을 제공한다. 지식/권한/원문/배포 binding 변화는 기존 Test의 current evidence 재사용을 차단한다. 새 Knowledge 상태/표/승격 엔진, APPLIED 또는 개선 점수를 만들지 않는다.
- 기존 `static/app.js`, `index.html`: Local Runner 미연결/필요 조치, Provider 차단과 비용 유형, 실제 수신·실행·Evidence 참조를 연결했다. 준비 snapshot STALE와 execution inputs CURRENT는 별도로 설명한다. Agent NOT_RUN/최종 검증 대기/개선 NOT_MEASURED를 유지한다. 기술 ID와 단계는 접이식 상세에, 기본 화면은 다음 행동 설명을 둔다. 원본 로고/green/ivory·영한·mobile 구조를 유지한다.

### 실제 시험·실패 이력

- 신규 `tests/test_local_context_delivery.py` **15 tests OK, 69.032초**(마지막 변경 후 집중 재실행). 실제 승인된 임시 Task/Gateway/Compiler → Claim/Unit → Context mount와 trusted receipt → 실제 Python tests → Test/Evidence → Gate DENY를 확인했다. A/B·Project 경계, 선택 동의 누락, 권한/인증 만료·철회, 연결 해제, changed Commit/Knowledge, JSON/permission/hash 위조, context 없는 silent execution, 실행 중 disconnect, 재시작/중복 claim, worker 도착 전 변조를 거부한다. 고객 test는 실제 Context bytes와 readonly/no-network/no-Provider 권한을 확인한다. 모델의 prompt-injection 저항성 시험으로 확대하지 않는다.
- 기존 실행/완료/Context/Dispatcher **64 OK, 166.215초**, 계약/HTTP/Provider **42개 개별 통과** 및 잘못된 frontier class 이름 1 loader ERROR를 기록했다. 실제 `CandidateContractTests`로 바로잡은 frontier+실행 2개는 OK다. 통합 집중 **157개, 322.695초: 156 OK/FAIL 0/ERROR 1**이었다. factory 이동 뒤 `KnowledgeUnavailable` import 누락을 고친 뒤 해당 오류 case+frontier **2 OK, 4.264초**, 마지막 phase/currentness 변경 후 신규 전체 **15 OK, 69.032초**다. 선택 고유 157개는 최종 개별 PASS 근거가 있지만 단일 frozen-source 157건 clean run 또는 전체 T4라고 보고하지 않는다. 정책 오류를 테스트 이름/재실행 수로 숨기지 않고 중복 가산하지 않는다.
- Node/Chromium 전체 선택 **128 PASS, FAIL 0, SKIP 0, 15.990초**. 마지막 실제 Evidence/Gate assertion 강화 case도 **1 PASS, 10.566초**이며 중복 가산하지 않는다. 실제 loopback TEST stores/API, live authenticated TEST principal, 실제 isolated process 결과를 조회한다. mock Review/Provider 성공을 근거로 쓰지 않았다. 데스크톱 1440px/mobile 390px·영한·refresh·source/Evidence 상세·가로 넘침 0·scoped axe 0을 검증했고 이미지를 직접 검수했다.
- 최종 browser/trace 경로: `_workspace/mvp-local-runner/task-1-1792075301956-ba2acf40-a75a-499f-a72e-d0f811f58901/`. `runner-context-{1440,390}.png`, `runner-context-ko-390.png`, `isolated-test-trace.json`은 고유 경로다. TEST Task #1, Claim `ec_6dfd2b601cf44e8c9561b84d8a1baf6e`, Unit `u0001-a1-e2c729ad`, Run #1, Context `kctx_3f3880cbb47240978c013ca4e48b054b`, TEST Evidence `ev_eea34b515a6046929de1ed2b00389b8b`다. 검증은 Test PASS/Review 없음/Gate DENY/NOT_VERIFIED다. 이 IDs는 정리된 disposable stores의 trace이며 LIVE Task/373 증거가 아니다.
- 최초 새 검사는 compiler의 provider-view hash를 header 포함 text hash와 혼동해 worker 시작 전에 안전하게 BLOCKED됐다. 두 hash를 구분해 고쳤다. wrong-Task 시험의 nonexistent Task 예외는 먼저 exact Task를 확인하도록 고쳤다. 브라우저 첫 실행은 이미 열린 details를 다시 닫아 빈 innerText를 읽었고, 다음에는 Axe가 요구하는 explicit browser context를 빠뜨렸다. 실제 사용 흐름/context fixture를 바로잡았다. protected factory 이동 뒤 누락 import도 집중 재검증했다. 조건/보안 assertion 삭제·완화는 없다.
- compileall/JS syntax/git diff --check PASS. full T4, 실제 고객 PC/Provider/독립 Review/운영 활성화는 **NOT_RUN/BLOCKED**다. 원본 운영 Vault 및 기존 등록 보고서/SHA는 그대로이며 실제 유료 AI 호출 0회, 인프라 비용은 NOT_MEASURED다.

### 공식 계약·현재 차단·다음 작업

OpenAI Docs와 cloud-environment 스킬에 따라 공식 자료와 환경 제약을 확인했다. Codex 상용 partner/client 자격은 미확인이며 기존 app-server login을 상용 우회로로 사용하지 않는다. Claude 원본 binary/내장 인증 보존·고객 직접 인증/부담 조건은 유지한다. 특히 공식 `--bare`가 subscription OAuth를 읽지 않는다는 점을 확인했으므로 임의 적용/API 전환하지 않았다. 자세한 출처/후속 auth·permission 조건은 SECOND_BRAIN_INTEGRATION 및 CUSTOMER_OWNED_PROVIDERS에 연결했다.

재확인: **SELF_INTEGRITY=TAMPERED**, Task **373 BLOCKED 2/2**, live Managed schema 없음/customer context rows **0**, store/profile allowlist 미활성. Company Knowledge CLI는 notes 34/canonical 33/sources 2, candidates/conflicts 0이다. 내부 maintenance Review 비용·보호 채택, Codex commercial 자격, 실제 고객 native runtime/직접 인증/usage consent는 여전히 미확보다. 새 candidate/채택/기준선/잠금 해제·SDK 설치/로그인/구독 사용·유료 호출·배포/공개를 수행하지 않았다.

다음 미완료 단위는 **고객 PC 등록·인증 transport/폴더 권한과 기존 executor identity 결속**이며 이번 co-located JSON을 원격 bearer로 재활용하면 안 된다. 공식 고객 Provider 활성화는 자격·직접 인증·usage consent와 기존 보호 채택 이후다. maintenance 비용은 고객과 분리한다. 그 전에는 Agent delivery NOT_RUN, independent outcome BLOCKED, improvement NOT_MEASURED를 유지한다. 이번 결과는 전체 MVP나 Agent Evolution 완료가 아니다.

정식 PARTIAL Evidence `ev_6122931dd1f44cbea299e2d499c529c6`, artifact `_workspace/mvp-local-runner/report-20261015-waaWyChq/validated-report.json`, SHA-256 `2d2b2f4b8d81361b193f41adf1646d96a9e03d8db6f3ecee9821a92a5d9785b0`로 등록했다. checkpoint `cp_306cf6f9bb6245219bd343f5fc7b1245`, 최종 state_version **553**이다. 등록은 고객 연결/Task 완료/Review PASS/보호 채택 승인이 아니다. source hash map에서 STATUS의 등록 후 bookkeeping만 제외하며 보고서와 최종 캡처는 수정하지 않는다.

## 최신 작업: Second Brain → 실제 Task Context 준비

판정: **준비/참조/유효성/GUI 기반 구현·검증, 실제 Agent 실행은 BLOCKED, 전체 MVP PARTIAL**. 운영 store는 활성화하지 않았다. 아래 기존 영속 Raw 기능·접근 경계·통과 이력은 보존한다.

### 구현과 연결

- 신규 `knowledge/task_context.py`, 기존 `Gateway`: 같은 `knowledge_reuse`에 scoped manifest와 source-resolution/INCLUDED 이력을 append-only로 저장한다. 새 DB/표/Gateway/검증 엔진은 없다. Knowledge ID/version/full hash/source refs/excerpt hash, Task/Project/계약/Commit/source fingerprint, Session/store revision, receipt, provider-view hash를 보존하며 metadata/범위를 검증한다. 본문·credential은 새로 복제하지 않는다.
- 기존 `web_control_plane/knowledge.py`, `server.py`: 기존 인증·Project grant·knowledge.manage·opt-in allowlist 및 CommandCoordinator/CSRF/idempotency로 Task별 Context GET/준비 POST를 연결했다. exact approved verification Task/요구사항/Commit을 재검사한다. Raw는 버전·hash를 직접 선택하고 가져오기와 별개의 Task 한정 사용 동의를 받아야 한다. 허용된 Project-linked Canonical만 검색하며 Raw/Superseded/contested를 자동 포함하지 않는다. 다른 owner/Project의 지식과 private Context 덮어쓰기는 거부한다.
- 기존 `context_efficiency/execution.py`, `harness/dispatcher.py`: 기존 Compiler/ContextPackage/HOT-WARM-COLD/assurance를 재사용한다. 고객 Context에 다른 Project의 Session Task/결정/전역 checkpoint가 섞이지 않도록 scoped source를 사용한다. 승인 기준·validation·Task 권한·해당 Finding은 HOT 필수로 유지하고 Knowledge는 WARM/untrusted reference data다. UTF-8 JSON 6KB/개별 최대 2,000문자 안에서 발췌한다. 한글도 byte 예산으로 안전하게 줄이며 원본 hash와 실제 발췌 hash를 구분한다. 선택 참고자료가 최종 view에서 탈락하면 조용히 실행하지 않는다.
- `before_execution()`은 권한·Task 계약·Commit·store/source/version을 다시 검사한다. 실제 런타임 자격을 저장하거나 owner 문자열로 재인증을 대신하지 않는다. prepared private Context가 있는데 정식 재인증 adapter가 없는 기본 AI Dispatcher 경로는 `CUSTOMER_KNOWLEDGE_RUNTIME_REAUTHENTICATION_NOT_CONFIGURED`로 거부한다. 기존 deterministic test/비용/Gate 기준을 바꾸지 않았다.
- 기존 Graph/Explorer: 실제 Task 선택·승인 기준·Raw 선택·동의·Context 준비·새로고침 이력·CURRENT/STALE·exact 원본/버전/계약 참조를 연결했다. 실제 Task/Evidence 화면으로 이동할 수 있다. Context 포함과 실제 Agent 전달/활용/검증을 구분하여 전달 NOT_RUN, Context에 결속된 실행 근거 UNKNOWN, 개선 NOT_MEASURED를 표시한다. Task의 일반 Test PASS를 지식 개선 증거로 귀속시키지 않는다.
- 기존 `knowledge/growth.py`, `workspace.py`에서 private customer-context consumer가 Company 전체 성장/linked reuse 이력에 섞이지 않게 했다. 기존 Company canonical/validated Experience 정책, Harvest/Outcome·Review·승격은 재작성하지 않았다.
- 모든 관련 browser regression의 screenshot 출력도 날짜/Task/프로세스 또는 UUID가 붙은 고유 실행 경로로 분리했다. 이번 이전 보고서 및 이미지 hash를 대조하여 덮어쓰지 않았음을 확인했다. 과거 milestone의 이미 덮어써진 이미지 손실 기록은 삭제하지 않았다.

### 실제 시험과 실패 이력

- 신규 실제 Task/승인/Gateway/HTTP/Compiler **15 tests OK, 60.337초**. A의 exact Raw 선택/Canonical 검색, B/다른 Project 거부, Raw 자동 사용 거부, Superseded 제외, CSRF·권한·stale 선택 거부, Context supersession·metadata 변조 거부, Commit/원문 변경 STALE, 연결 해제 후 preflight 거부, 다른 Project Session 데이터 제외, 한국어 발췌, 초기 read-only 이력 조회 무변경, 실제 Task/예산/Claim 미변경과 no APPLIED를 검증했다. 기존 source mutation/예산/Review 요건을 대체하지 않는다.
- Context/Dispatcher/Knowledge nonregression/frontier **83 OK, 79.672초**, 기존 Raw/Workspace/계약/완료/Web/Provider 계약/growth **99 OK, 214.687초**, 기존 Knowledge schema/Gateway/lifecycle/context/outcome/harvest **202 OK, 174.727초**. 마지막 Raw+Workspace+신규 Context 집중 재실행 **49 OK, 125.458초**, 이후 한글 발췌 추가를 포함한 신규 15개 최종 OK다. 선택 module의 고유 test ID는 **388개**이며 중복 실행을 합산하지 않는다. full T4 또는 기존 모든 시험의 단일 frozen-source 실행은 아니다.
- 최종 Node/Chromium **127 PASS, FAIL 0, 16.702초**. 실제 loopback 앱, 정식 TEST Project/Task/승인/Source, 실제 Compiler와 Ledger를 사용했다. GUI에서 선택 동의 → 준비 기록 → reload → actual Graph/Task detail → Source 변경 → STALE → 한국어를 검증했다. 추가 연결 시험 1개도 **PASS, 7.485초**로 상세의 Task/Evidence 버튼을 실제 클릭해 기존 Task 화면과 NOT_VERIFIED 서버 결과를 확인했다(동일 case 강화, 고유 수에 중복 가산하지 않음). 1440/390px, scoped axe 위반 0, overflow 0이며 캡처를 직접 검수했다. 최종 캡처 경로는 `_workspace/mvp-task-context/task-1-1792073247562-e5abce6f-9df0-4e86-b748-b26c358c2d1e/`다. mock Review/Provider 성공을 완료 근거로 사용하지 않았다.
- 초기 신규 Canonical fixture에서 기존 supersede API의 필수 reason 누락 1 ERROR를 수정했다. 브라우저 전체 회귀에서 빈 초기 Ledger의 아직 없는 knowledge_reuse 표를 조회해 500이 발생하는 결함을 확인했다. GET에서 schema를 만들지 않고 이력 없음으로 처리했으며 무변경 regression을 추가했다. 실패를 timeout 증가나 성공 fixture로 가리지 않았다.
- compileall/JS syntax/git diff --check PASS. 실제 Provider/독립 Review/런타임 전달/운영 활성화/T4/Local Runner/영구 삭제는 **BLOCKED/NOT_RUN**. 인프라 비용은 NOT_MEASURED이고 product Provider 호출은 0회다.

### 보존·한계·다음 작업

시작/등록 전 Session version **549**, checkpoint `cp_32cca4bf354d487483c7131aaa7cfe64`, SELF_INTEGRITY **TAMPERED**, Task 373 **BLOCKED 2/2**를 재확인했다. live Managed schema는 없고 customer context rows도 **0**, allowlist는 빈 상태다. Company Knowledge CLI는 notes 34/canonical 33/sources 2다. 원본 운영 Vault를 초기화·편집·삭제하지 않았고, 실제 유료 Provider·로그인·후보/채택·기준선/잠금 해제·배포/공개를 수행하지 않았다.

기존 보고서 SHA `b0245fbeafd4e35d1f09781ef870fd0895edc16edb59d457ca627296821a1efd`와 세 Raw milestone screenshot의 hash도 그대로다. 원본 TEST Raw는 source 변경 시험에 명시적으로 바꾼 경우를 제외하고 읽기/Context 준비가 수정하지 않는다.

현재 store의 revision/epoch는 모든 library 변경에 증가하므로 관련 없는 노트 변경도 보수적으로 Context를 stale시킬 수 있다. 첫 private Context의 owner binding은 다른 principal이 덮어쓰지 못하며 공유/이전은 미구현이다. 실제 모델의 prompt-injection 저항성, Agent/모델/Skill 효과, 실제 전달/활용은 시험하지 않았으며 성능 개선을 주장하지 않는다.

`SECOND_BRAIN_INTEGRATION.md`에 원본/Managed 사본·전 버전·검색/link/cache·Context 참조·백업 삭제 범위, tombstone 우선 접근 철회, Task/Evidence 역사 보존·최소 metadata, backup 복원 시 재생성 방지와 미확정 retention/legal hold 정책을 설계했다. 영구 삭제나 운영 DB migration은 실행하지 않았다.

다음은 **공식 고객 Provider + 정식 runtime 재인증 + Claim/ExecutionUnit/RuntimeAssignment**에 exact prepared manifest를 연결하는 adapter다. 내부 독립 Review 비용 계약과 보호 채택은 별도 선행 조건이고 우회하지 않는다. 이후에만 실제 전달·활용·독립 outcome과 Agent Evolution 평가를 기록한다. Local Runner의 기존 인증/Origin/OS 경계 역시 준비 전에는 BLOCKED다.

이번 정식 PARTIAL Evidence는 `ev_a37d236101c24c32a15138c94cc0e2dd`, artifact는 `_workspace/mvp-task-context/context-integration-20261015-dSCTRMbE/validated-report.json`, SHA-256 `e464e8b52a8630a73d476ff4dc1cbbd64611496e9ce72258a27383923019d0ce`다. checkpoint `cp_cd6140be36584ab085eb989745aa2742`, 최종 state_version **551**. 같은 고유 작업 폴더의 초기 `report.json`은 미등록 초안이며 canonical Evidence가 아니다. 이 등록은 고객 실행·검증 승격·보호 채택 또는 운영 활성화 승인이 아니다.

## 최신 작업: Customer-Owned Persistent Second Brain

판정은 **PARTIAL — 고객 소유 Raw 영속 저장/GUI는 격리 TEST에서 구현·검증, 운영 미활성**이다. Preview를 저장/승격으로 바꾸지 않았다. 고객 semantic Candidate/Validated/Canonical authoring, 지속 Local Runner, 실제 Agent context/application과 Agent Evolution 전체 완료는 아니다. 아래 이전 읽기 전용 작업 기록과 통과한 기능을 보존한다.

### 구현과 재사용

- `knowledge/managed.py`와 `Gateway.managed_sources`: 기존 harness.db의 `knowledge_sources`/`knowledge_revisions`, parser/secret scanner/search/links를 재사용한다. 기존 global canonical namespace는 고객 authoring에 부적합하여 ownership/connection epoch와 logical source head용 metadata 표 두 개만 같은 Ledger에 추가했다. 조회는 표를 만들지 않고 첫 명시 opt-in write에서만 활성화한다. 새 앱/DB/Gateway/Task·승격 엔진은 없다.
- Web의 기존 인증 principal(company/principal)+exact Project grant+`knowledge.manage`와 배포 allowlist를 함께 강제한다. owner/root는 caller가 정할 수 없다. 생성 blob은 Company repo/Vault 및 고객 source 밖 deterministic private root에만 저장한다. 디렉터리 0700, immutable blob 0400, component O_NOFOLLOW/hardlink 거부 및 source envelope/payload/owner/Project/version/hash 대조를 구현했다.
- 선택 파일만 원문 plaintext 사본으로 보관한다. store token/note base version/hash CAS + BEGIN IMMEDIATE, append-only revision, 같은 내용 중복 억제, 대소문자 충돌 거부, 이전 bytes 검증 후 새 버전 복원, archive, disconnect/reconnect를 연결했다. archive는 비활성 표시이고 연결 중 이력은 읽을 수 있다. 로컬 삭제는 서버 사본을 삭제하지 않는다. 영구 삭제/보관 기간 관리와 crash orphan 복구는 미구현이며 승인 화면에 보존 정책을 표시한다.
- `ledger/query/growth`, `web_control_plane/sources/knowledge.py`는 customer-managed-raw를 Company source/canonical provenance/성장 집계에서 제외한다. reserved managed ID는 Company candidate/commit으로 들어갈 수 없다. 외부 frontmatter의 canonical 선언이나 prompt injection은 상태·권한을 바꾸지 않는다.
- `web_control_plane/knowledge.py`, `server.py`: 기존 auth/CSRF/CommandCoordinator/receipt/idempotency를 재사용하는 exact import/archive/restore/disconnect/reconnect API다. 승인 자체가 Review PASS가 아니다. IO 후 재인가하며 미설정 또는 권한 없는 쓰기는 거부한다. 기존 linked store와 managed root의 겹침도 거부한다.
- 기존 `static/app.js/index.html/styles.css`: Linked Source/Preview/Managed 구분, 기본 선택 없음, 개별 파일 변경 비교, plaintext·이력·영구 소거 미지원 동의, 저장 후 Gateway 재조회, 실제 Graph/버전 복원/연결 해제·재연결을 구현했다. 메모리 cache는 refresh/Project 변경/탭 비활성/권한 오류와 15초 metadata 재검사에서 무효화한다. 이미 사용자가 본 bytes를 소급 회수한다는 보장은 없다. 긴 노트는 키보드 접근 가능한 bounded scroll 영역으로 개선했다. 원본 브랜드·영어/한국어 및 모바일 목록을 유지한다.
- Context 준비 API는 own Project/owner의 exact source/version/hash 검색 metadata만 반환한다. Raw/archive/손상/연결 해제 데이터는 INCLUDED/APPLIED로 만들지 않는다. 기존 customer Task의 Company brain fallback 차단·assurance context는 유지했다. Provider 호출/실제 Agent 활용은 NOT_RUN, 개선은 NOT_MEASURED다.

### 실제 시험

- 새 Managed Gateway/HTTP **20 tests OK**: opt-in/인증/scope/CSRF/정확한 consent, 재조회·동일 내용·새 revision·복원·보관·연결 해제, Project/owner 격리, 동시 수정 CAS, 중간 실패 rollback, path/secret/frontmatter/대소문자 충돌, symlink/hardlink/손상 blob/history 거부, source 변경/삭제의 비자동 반영, Company provenance/승격 경계와 revocation 중 buffered response 차단.
- 기존 Knowledge schema/Gateway/lifecycle/context/outcome/harvest/nonregression **241 tests OK, 130.236초**. P0/Context/HTTP/Provider 계약/Registry/frontier **100 tests OK, 189.965초**. 마지막 경계 변경 후 Workspace+Managed **35 tests OK, 83.930초**, growth/overview/frontier **34 tests OK, 38.490초**. 중복 실행을 제외한 선택 Python test ID는 **379개**다. 하나의 전체 T4나 기존 모든 384건 재실행으로 표시하지 않는다.
- 최종 Node/실제 Chromium **126 PASS / FAIL 0, 15.852초**. TEST 폴더 선택 → 일시 Preview → 두 파일만 명시 선택/승인 → 실제 Gateway 등록 → 새로고침 영속 조회 → 실제 wikilink Graph → reimport v2 → v1 내용을 새 v3로 복원 → 원본 파일 삭제 후 사본 보존 → 연결 해제/새로고침 접근 거부 → 명시 재연결을 시험했다. TEST 원본 hash가 import 전후 동일하며 실제 고객 Vault는 시험 자료로 쓰지 않았다. 고객 B 거부는 실제 HTTP에서 검증했다.
- 1440/390px에서 실제 화면 이미지 확인, 가로 overflow 없음, WCAG scoped axe 위반 0, untrusted HTML text-only, 영/한, 긴 노트 키보드 스크롤, 권한 철회 후 DOM/preview cache 제거를 확인했다. 이미지: `_workspace/mvp-managed-knowledge/import-consent-1440.png`, `managed-library-{1440,390}.png`. OS 자체 folder dialog/실물 모바일 및 Local Runner 시험은 NOT_RUN이다.
- compileall, JS syntax, git diff --check PASS. 유료 Provider/독립 Review/승격/full T4/운영 활성화/배포/공개는 NOT_RUN 또는 BLOCKED다. 파일/검색/graph에 AI 호출을 추가하지 않았다. Provider 비용 0회와 인프라 비용 미측정은 별개다.

### 실패·감사 이력과 차단

초기 새 Python 시험은 fixture가 Ledger 메서드의 connection 인자를 누락한 1 ERROR 및 존재하지 않는 다른 소유자의 restore 거부 예외 분류 1 ERROR였다. 호출/거부 assertion을 수정해 최종 통과했다. 잘못된 unittest class 이름 1 ERROR도 정확한 기존 class로 실행했다. Chromium은 axe의 context 생성 요구와 keyboard scroll 반영 대기를 수정했으며 원래 보안/접근성/scroll assertion을 삭제하지 않았다. 실제 서버 결함인 overview metadata merge가 content lists를 덮는 문제와 IO 후 config revocation 재검사도 수리했다.

기존 browser 회귀 스크립트의 고정 출력 경로가 이전 milestone의 screenshot 3개를 덮어쓴 **HISTORICAL_SCREENSHOT_OVERWRITE**를 발견했다. 이전 immutable JSON/SHA는 그대로지만 그 JSON에 적힌 옛 이미지 hash와 현재 파일은 불일치한다. 과거 화면 증거가 온전하다고 주장하지 않는다. 옛 원본 이미지 복구는 NOT_AVAILABLE이며 기록을 재작성하지 않았다. 이후 출력은 이번 milestone의 `readonly-regression/`로 분리하고 새 보고서는 새 이미지의 hash만 사용한다.

세션 시작/등록 전 version 547, SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED 2/2를 재확인했다. live `knowledge_managed_spaces`는 없고 `managed_project_ids=[]`다. 기존 Company Knowledge CLI는 notes 34/canonical 33/sources 2, candidates/open conflicts 0을 반환했다. 운영 고객 store/schema를 활성화하거나 원본 Vault를 초기화/편집하지 않았다. 새 candidate/채택/기준선/잠금 해제·유료 AI·로그인·운영 재시작·공개는 수행하지 않았다.

Local Runner는 MISSING, 지속 연결 BLOCKED다. 현재 Supervisor runner/격리 test runner는 고객 로컬 folder service가 아니다. 인증·Origin·opaque folder binding·epoch 철회·OS path 안전 경계를 문서화했지만 credential proxy/새 daemon은 만들지 않았다. 고객 공식 Claude/Codex 연결, 내부 maintenance Review 비용 계약, 보호 채택 차단을 그대로 유지한다.

다음 우선순위는 (1) 기존 Gateway의 고객 semantic candidate/validated namespace와 Task별 지식 사용 동의·revision inclusion 계약, (2) 해당 기존 절차에 필요한 실제 독립 Review/공식 Provider 및 보호 소스 채택, (3) authenticated Local Runner OS 경계다. 실제 검증 이후에만 Agent/Skill 동등 조건 평가를 연결한다. `PLAN.md`와 `SECOND_BRAIN_INTEGRATION.md`에 단계별 의존성과 저장 정책을 갱신했다.

이번 immutable 보고서: `_workspace/mvp-managed-knowledge/recovery-report-20261015.json`, SHA-256 `b0245fbeafd4e35d1f09781ef870fd0895edc16edb59d457ca627296821a1efd`. PARTIAL Evidence `ev_5fc573ce45eb4c6da53de3ef55e28655`(version 548), checkpoint `cp_32cca4bf354d487483c7131aaa7cfe64`(version 549). 등록은 승격/채택/운영 활성화 승인이 아니다. Checkpoint CLI의 `--summary`가 JSON 문자열이 아니라 파일 경로임을 잘못 사용한 호출 1건은 상태 변경 전 실패했으며, 기존 SessionStore.checkpoint API로 같은 CAS 548을 사용해 정상 기록했다.

## 최신 작업: Second Brain 읽기 전용 1차 제품 통합

판정은 **PARTIAL**이다. Phase A 감사와 B–D의 안전한 조회/snapshot/GUI 연결을 구현했다. 지속 Local Runner, 고객별 영속 지식 authoring, 승인된 고객 Knowledge의 실제 Agent context/application과 Agent/Skill 버전별 개선 평가는 완료하지 않았다. 사용자가 폴더를 미리 볼 수 있는 것과 서버 지식 저장소가 정식 연결·저장·검증된 것은 별개다. 기본 customer store allowlist는 빈 상태이며 운영 활성화·배포하지 않았다.

### 재사용과 실제 수정

- `knowledge/gateway.py`, `ledger.py`, 신규 `workspace.py`: 기존 Gateway에 read-only Project projection과 transient folder preview를 추가했다. 기존 schema/parser/secret scanner/links/revisions/candidate/reuse를 사용한다. 같은 harness.db를 query-only로 읽고 init/migration/승격/충돌 기록을 만들지 않는다. 노트 allowlist, hash/version 확인, 파일 및 history 상한을 적용했다. 원본을 수정하지 않으며 component별 openat/O_NOFOLLOW, symlink/hardlink/특수 파일 거부, 변경·삭제·secret 제외를 시험했다. 새 Memory/DB/학습 엔진은 없다.
- 신규 `web_control_plane/knowledge.py`, 기존 `server.py`, `deploy/knowledge_workspaces.json`: 기존 HumanPrincipal/Project grant → Company Project/Goal → scoped Task/Evidence 참조 → Gateway로 연결한다. 배포 설정만 server Vault root/note IDs를 지정하며 browser source_root/다른 Project/겹치는 roots 또는 IDs는 거부한다. Company Vault/control-plane/customer source fallback을 금지한다. authenticated GET 및 명시 consent+CSRF transient preview POST만 있다. 미설정 store는 NOT_CONNECTED, 원본 변경/삭제는 STALE_OR_UNAVAILABLE다. 고객 self-service 영속 연결은 미구현이다.
- 기존 `context_efficiency/execution.py`: versioned 고객 verification Task에 Company 공용 Vault나 caller-supplied snapshot이 Agent 지식으로 들어가는 fallback을 차단한다. 고객 scoped execution consent가 아직 없으므로 Knowledge는 fail-soft DEGRADED이며 원본 요청·수용 기준·필수 assurance context는 유지한다. 실제 고객 inclusion/APPLIED를 만들어내지 않는다. 일반 Company Context 경로는 보존했다.
- 기존 `web_control_plane/static/{app.js,index.html,styles.css}`: Second Brain 메뉴·Project picker·검색·유형 필터·Markdown 본문·출처/hash/revision·candidate 상태·오류·관계 상세를 연결했다. 실제 Ledger 관계와 선택한 원본 wikilink만 그래프로 표시하고 node 선택/키보드/zoom/pan/관계 필터를 제공한다. 모바일 목록 대안을 구현했다. 선택한 Markdown은 읽기 전용 snapshot이며 reselect로 추가/변경/삭제를 비교한다. disconnect/Project 변경/새로고침에서 브라우저 임시 데이터를 비운다. 원본 logo, 딥 그린/아이보리를 재사용했다.
- Evolution은 실제 scope의 reuse stage/revision/history를 표시하고 개선은 NOT_MEASURED다. Agent/모델/Skill version이 결속되지 않은 데이터에 가상의 Agent edge/점수/개선율을 붙이지 않는다. 후보 생성·승격·실제 모델 평가를 실행하지 않았다.
- `tests/test_knowledge_workspace.py` 15개와 Node unit 2개/실제 Chromium 1개를 추가했다. `tests/test_knowledge_outcome.py`, `test_knowledge_harvest.py`의 기존 fixture drift를 수리했다. `test_trust_root_adoption.py`의 import-frontier에 새 adapter를 기존 read-only Task Detail/Knowledge advisory와 같은 비승격·비실행 dependency로 명시 분류했다. 보호 target/scope 또는 baseline을 늘려 자동 채택하지 않았고, 실행/승격 결정 코드로 이 adapter를 사용하지 않는다.

### 실제 검증과 실패 이력

- 기존 Knowledge schema/Gateway/lifecycle/context/outcome/harvest: 최초 **202개, FAIL 1/ERROR 14**. Artifact 테이블이 12열인데 예전 positional 11값을 쓰는 fixture와 9월 fixed clock/현재 주간 보고 시각 불일치였다. 명시 열과 fixture clock으로 수리했다. 중간 clock patch import 누락 5 ERROR도 고쳤다. 해당 22개 최종 OK 뒤 전체 **202 tests OK, 135.990초**다. 정책·증거·신뢰·승격 조건을 낮추거나 테스트를 삭제하지 않았다.
- 새 Workspace/HTTP/경로/Context 차단, 기존 automatic context, 계약/예산/completion/HTTP/Provider 계약/Registry 및 보호 frontier: **91 tests OK, 143.515초**. 마지막 metadata/history 상한 이후 Workspace 15개를 재실행하여 **OK, 16.160초**다. 29개 집중 재실행도 OK(33.296초)다. 이번 고유 선택 case는 **293개 최종 개별 PASS**이며 재실행을 합산하지 않는다. 이전 384개 전체 또는 frozen-source T4 결과가 아니다.
- 새 초기 HTTP 테스트는 CSRF 누락을 403으로 기대했으나 기존 인증 계약이 401이라 거부 상태를 정확히 수정했다. 실제 기존 인증을 바꾸지 않았다. 새 Graph fixture의 유사 문장도 정상 중복 탐지에 걸려 서로 다른 실제 주제의 시험 문장으로 바꿨다. 중복 탐지기를 완화하지 않았다.
- Node/Chromium **125 PASS, FAIL 0, SKIP 0**, 최초 전체 통과 15.033초. 기존 122개 + 신규 3개다. 후속 dot 전체 실행 중 기존 refresh helper가 요청 자체의 readback과 경합해 null을 읽는 1 FAIL을 발견했다. 실제 서버 PASS가 나올 때만 통과하는 bounded polling은 유지하고 null 동안 대기하도록 수리했다. 마지막 전체 dot 실행도 exit 0이다. Provider/Review 성공을 mock으로 대체하지 않는다.
- 실제 loopback 앱과 임시 TEST stores에서 기존 인증 → exact Project store/Gateway note → local folder consent → file input → 실제 parser/API → search/detail/graph/zoom/keyboard → Korean → 삭제 비교 → clear/reload를 시험했다. 다른 Project 접근, CSRF/consent 누락, arbitrary path, stale/deleted note, sensitive/frontmatter 문제, duplicate/oversized payload를 거부한다. customer source context는 Company Vault 및 미승인 노트를 포함하지 않는다.
- 1440px/390px screenshot과 모바일 목록 이미지를 직접 검수했다. 초기 빈 nav label·작은 graph·모바일 heading·선택 tab hover 대비 문제를 고쳤다. graph/list scoped axe 위반 0, 가로 넘침 0이다. `_workspace/mvp-second-brain/knowledge-graph-{1440,390}.png`, `knowledge-list-390.png`다. 실제 고객 데이터가 아닌 명시 TEST 자료이며 모바일 viewport 검증이지 실물 모바일 OS folder dialog 인증 시험은 아니다.
- compileall, JavaScript syntax, git diff --check PASS. full T4, actual Provider/독립 Review/승격, 운영 고객 store 활성화, Obsidian login/sync/plugin 실행은 **NOT_RUN/BLOCKED**다. 결정적 조회/그래프에 유료 AI를 요구하지 않았다.

### 공식 지원·현재 차단·다음 작업

[SECOND_BRAIN_INTEGRATION.md](SECOND_BRAIN_INTEGRATION.md)에 항목별 VERIFIED_EXISTING/PARTIAL/MISSING/BLOCKED 분류, 공식 출처와 최소 계획을 기록했다. 실제 Company Vault /srv/ai-company/brain와 wiki가 존재하고 status는 notes 34/canonical 33이다. Company 내부 Vault를 고객 기본 store로 노출하지 않았다. Obsidian desktop CLI는 host에 없고 `ob` binary는 존재, Node v22.22.2다. 계정/자격/remote vault를 조회하지 않았으며 Syncthing service는 active 상태를 읽기 확인만 했다.

공식 CLI는 desktop app와 설치 조건이 있고 Headless는 Node 22+/Sync 구독 등 별도 조건이 있다. `ob login`은 범용 third-party OAuth 근거가 아니다. 공개 SaaS OAuth/remote Vault API 계약은 확인되지 않아 UNSUPPORTED로 관리한다. 일반 Obsidian 사용의 Commercial license는 공식 설명상 선택이지만 서비스 재판매/제3자 계정 권한을 뜻하지 않는다. 기존 Syncthing을 교체하지 않는다.

시작/등록 전 Session version 545, SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED 2/2를 유지했다. 과거 PARTIAL Evidence `ev_77c408d92ff3476da5c8d3ff6d5f3e03`의 보고서 SHA-256 `727c15c6a116abe71f7d47b8a6e0cd3f24c42c743306617a8a707b16ca2e38e0`도 그대로다. 새 후보/채택/기준선 갱신/잠금 해제/유료 호출/실결제/운영 재시작/공개는 수행하지 않았다. 변경된 보호 server/context 코드는 미채택이다.

다음 우선순위는 (1) 기존 Ledger의 고객 영속 namespace/소유권 및 Gateway authoring 설계·격리 시험, (2) customer self-service store binding과 안전한 지속 Local Runner 계약, (3) 승인된 exact Knowledge revision의 기존 Context inclusion/application 연결, (4) 공식 고객 Provider와 실제 동일 조건 Agent/Skill 독립 평가다. 사용자에게 별도 유료 API를 기본 경로로 강제하지 않고 기존 내부 유지보수 Review 비용·채택 차단을 별도로 유지한다. 아직 고객 영속 Second Brain 또는 Agent Evolution 전체 완료가 아니다.

이번 immutable 보고서는 `_workspace/mvp-second-brain/recovery-report-20261015.json`, PARTIAL Evidence는 `ev_59cd01940d044883b3c0e52c9966123d`다. SHA-256 `70a4bc69e3b01e91b48f78fe88851d83776f141777afb3039da580706a2e1b44`, 등록 후 state_version 546이다. 등록은 고객 연결·승격·실제 Review·보호 코드 채택 또는 Task 완료 승인이 아니다.

## 최신 Founder 정정 반영: 고객 소유 AI 도구와 관리 서비스

이 절이 이전 API 우선 권장안보다 우선한다. AI Supervisor는 모델 판매/사용료 대납이 아니라 고객의 기존 도구를 관리하는 플랫폼이며, 월 19,900원은 관리 구독료 가설이다. 무제한 외부 AI 사용료를 포함하지 않는다. 고객 온보딩에 플랫폼 API 결제나 Company 유지보수 API 예산 지정을 먼저 요구하던 제안은 철회했다. 기존 API 비용 보장과 Company Authority/Gate는 유지한다.

### 공식 지원 및 설계 감사

- Codex 구독 인증과 API key 인증은 별도다. 상용 Sign in with ChatGPT는 선정 partner/client 자격 확인이 필요하며 현재 자격은 미확인이다. OSS/local flow 또는 기존 app-server login을 비공개 hosted 제품의 허용으로 간주하지 않는다. 현재 Codex 고객 구독 연결은 BLOCKED다.
- Claude Code는 원본 binary와 내장 인증을 보존하고 고객이 직접 자기 계정으로 인증·부담하는 hosted 경로가 조건부로 명시돼 있다. 자체 앱의 Claude.ai 로그인, credential/token 수집·중계 또는 Agent SDK에서의 임의 구독 로그인은 별개다. 현재 고객별 native runtime/인증 binding과 해당 조건 준수는 미검증이므로 연결 완료로 표시하지 않는다.
- 구독 실행에는 별도 공식 entitlement/usage consent/quota 계약이 필요하다. API용 dollar cap을 구독 전체에 일반화하거나 USD 0으로 우회하지 않는다. 내부 maintenance Review는 회사 자신의 도구·자격·funding/consent가 필요하며 고객 구독/예산을 빌리지 않는다.
- 앞선 API-first 순서, 모든 모델 사용의 동일 dollar guard 해석, maintenance 비용의 고객 요구 전파가 잘못된 일반화였다. 자세한 공식 출처·감사/교정·세 유형·계약 필드와 다음 순서는 [CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md)다. 새 auth/DB/엔진 또는 비공식 OAuth/프록시를 만들지 않는다.

### 실제 최소 구현

- `supervisor/adapters/base.py`: CUSTOMER_SUBSCRIPTION / CUSTOMER_API / DETERMINISTIC의 세 유형과 고객 연결 declaration. credential owner/payer는 CUSTOMER, funding scope는 CUSTOMER_PROJECT다. 구독 meter는 Provider allowance이며 USD quote는 None이지 0이 아니다. API는 선택지이고 자동 API fallback은 false다. 이 선언은 인증/실행 권한이 아니다.
- 기존 `codex.py`, `claude_code.py` Adapter가 `connection_options()`를 제공한다. CLI/model 실행과 global routing은 바꾸지 않았다. 설치/CLI 조회/credential 읽기/로그인/Provider 호출 없이 현재 상용 지원 조건과 미연결 상태를 반환한다.
- `harness/verification_contract.py`: 구독 유형을 주장해도 공식 entitlement/usage 계약이 없으면 Provider/RuntimeAssignment 전에 명시적으로 차단한다. 구독 label/0 quote로 API 비용 guard를 건너뛰거나 플랫폼 API로 전환하지 않는다. API reservation/UNKNOWN/중복 정산 보장은 유지한다.
- `harness/verification_execution.py`: 실제 기존 isolated Test report와 Evidence에 `execution_cost_type=DETERMINISTIC`를 남긴다. 과거 report/Evidence는 수정하지 않았다. Test PASS를 Review 또는 VERIFIED로 올리지 않는다.
- `web_control_plane/verification.py`: 기존 인증/Project-scoped context에 연결 옵션, fee hypothesis와 실제 test-path 유형을 추가했다. default AI connection은 None이고 platform-funded API default는 false다. 직접 보낸 cost-type/payer 필드나 존재하지 않는 connect 명령은 권한이 되지 않는다.
- 기존 `static/app.js`, `index.html`, `styles.css`: 고객 구독/API/무모델 테스트와 관리료 구분, 실제 BLOCKED 사유, 영어/한국어 안내를 추가했다. 가짜 Connect 버튼·로그인·채팅·키 입력란은 없다. 요청/기준 승인/실제 isolated test/결과와 재검증은 기존 API로 계속 동작한다.
- 테스트: `tests/test_provider_connection_contracts.py` 8개, Web 2개, completion 1개 및 Node presentation 4개를 추가했다. 실제 HTTP/Chromium 시험에서 read-only 옵션, caller spoof 거부, no API fallback, 구독의 별도 usage 계약 차단, typed Test Evidence와 기존 Gate 차단을 확인한다.

### 검증 결과와 이력

- 최종 집중 Python **88 tests OK**, 147.581초: adapter 계약, HTTP/scoping, 실제 test/evidence, completion/budget, RuntimeAssignment. 기존 실행 17개 PASS와 보호 import-frontier 2개 PASS를 포함해 이번 선택 고유 case는 **107개 최종 PASS**다. 재실행 수를 합산하지 않았다. 이전 384개 전체를 다시 통과했다고 주장하지 않는다.
- 비용/완료 31개 OK(77.730초), 실행/비용/RuntimeAssignment 63개 OK(115.288초), 앞선 41개 OK(83.564초)는 중복된 집중 시험이다. 최종 88개와 별도 수를 합산하지 않는다.
- Node/Chromium **122 PASS, FAIL 0, SKIP 0**, 13.748초. 화면 검수 후 desktop 2×2/mobile 1열로 고친 최종 source에서 전체 dot-reporter도 exit 0이다. 기존 118개와 새 4개다. 초기 시험은 인증 후 System 화면에서 Workspace 연결 pane을 읽어 실패했고 실제 화면 이동을 먼저 하도록 수정했다. 두 번째에는 800ms 단일 refresh의 timing 가정 때문에 재검증 결과 대기가 실패했다. 실제 GUI refresh를 bounded polling으로 수행하도록 고쳐 최종 15개 집중 및 122개 전체가 PASS했다. 테스트 기준/실제 PASS 조건을 완화하지 않았다.
- 캡처 `_workspace/mvp-customer-owned-tools/test-pass-review-blocked-{1440,390}.png`를 직접 읽어 가독성, 카드 정렬과 모바일 줄바꿈을 검수했다. scoped axe 위반 0, 가로 넘침 0. 이번 캡처는 새 경로로 분리했고 이전 등록 보고서/Evidence는 변경하지 않았다. 다른 기존 브라우저 시험의 임시 출력은 해당 시험이 재생성한다. 모두 임시 TEST stores이며 실제 고객 연결 또는 제품 완료 근거가 아니다.
- compileall, JavaScript syntax, git diff --check PASS. full T4, 실제 OAuth/계정 등록/credential/API 조회, Provider/독립 Review 실행, live activation/배포는 NOT_RUN이다.

### 보존 상태·차단·다음 P0

시작 state_version 543, SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED(2/2)를 유지했다. 기존 후보 재승인, 잠금 해제, baseline 갱신, protected-source adoption, 실결제/외부 공개/운영 재시작을 하지 않았다. 기존 Git 변경과 완료 기능을 보존했다. 이번 수정도 미채택 보호 코드이므로 live 실행을 허용하지 않는다.

구독 인증·usage 실행 계약 자체와 실제 고객 연결은 **미완료/BLOCKED**다. 이번 구현은 유형별 Adapter 계약 선언, 명시적 차단과 조회/GUI 연결이며 이를 실제 연결 성공으로 확대하지 않는다. 다음은 Claude 원본 client의 고객별 runtime/직접 인증·usage 계약과 Codex 상용 client 자격 확인이다. 실제 활성화 전 기존 Project 권한·provider identity·승인 버전 결속과 protected-source 채택이 필요하다. API는 고객이 선택하는 경우에만 기존 보장 아래 연결한다. Company maintenance Review도 고객과 분리해 해결하며 고객에게 플랫폼 API 예산을 기본 경로로 다시 요구하지 않는다.

이번 immutable 보고서는 `_workspace/mvp-customer-owned-tools/recovery-report-20261015.json`이며 PARTIAL Evidence `ev_77c408d92ff3476da5c8d3ff6d5f3e03`로 등록했다. SHA-256은 `727c15c6a116abe71f7d47b8a6e0cd3f24c42c743306617a8a707b16ca2e38e0`, 등록 후 state_version은 544다. 이 등록은 고객 연결, 유료 호출, 독립 Review PASS, 보호 코드 채택 또는 Task 완료 승인이 아니다.

## 최신 조사/실행: 공식 Provider 대안과 단일 외부 결정

판정은 **PARTIAL / EXTERNAL_DEPENDENCY_BLOCKED**다. 이전 Python 고유 384개 최종 개별 PASS와 Node/Chromium 114개 이력은 보존한다. 이를 전체 T4 또는 운영 준비 완료로 바꾸지 않는다.

### 확인한 근본 차단

- 현재 공식 Codex/Claude Code CLI는 호출 전체 입력·출력·tool·retry·청구의 USD upper bound를 제공하지 않는다. `max_cost`, subprocess timeout, Claude의 추정 `--max-budget-usd`를 보장값으로 사용하지 않는다.
- 공식 OpenAI Responses/Anthropic Messages SDK에는 출력 hard token cap과 `max_retries=0`이 있다. 단일 sealed text-only request/no tools/no resume는 조건부 대안이다. 모델 context/input envelope, cache write/long context/서비스 tier/지역 등 모든 요금 범주, 계정 조건과 정산·동시 예약까지 결속되어야 한다. 현재 이 설치에는 SDK도 없고 이 계약/계정 자격/정식 maintenance funding 경로가 미구성이다. “공식 API 자체에 자원 제한이 없다”는 뜻은 아니며 현재 `guaranteed_max_cost_micros`는 발행하지 않았다.
- Claude Enterprise included-usage-only effective limit도 조사했으나 Enterprise/usage credits/member identity/no-fallback 조건이 미확인이다. 일반 구독을 $0 모델 호출로 간주하지 않는다. 추정액 또는 초과 허용은 현재 정책을 충족하지 않는다.
- 기존 read-only 유지보수 producer/reviewer는 정식 인터페이스다. 미채택 소스 검토가 허용되므로 논리적 adoption 순환은 없지만, 실제 bounded 비용 계약과 별도 consent가 없어 Provider 호출 전에 차단된다. 테스트 worker를 Agent producer로 만들거나 고객 예산을 빌리지 않는다.
- Task 373은 여전히 BLOCKED, attempts 2/2다. 옛 후보 `tra_842b6cef45eab44d574653d8`의 stored manifest hash는 intact지만 110-target 목록이 현재 inventory와 달라 `load_candidate`에서 기존 `candidate manifest integrity failed`로 거부된다. 저장된 파일 변조라고 단정하지 않는다. LKG 대비 current delta에는 schema-22 scope 밖 7개 파일(`harness/cli.py`, `fingerprint.py`, `gate.py`, `tasks.py`, `validate.py`, `web_control_plane/__main__.py`, `server.py`)이 있다. 이를 옛 후보에 넣거나 허용 predicate를 넓히지 않았다.

공식 출처·제한별 의미·해결 후보별 보장 충족 여부·설정/비용/승인 범위·미선택 시 상태는 [PROVIDER_REVIEW_DECISION.md](PROVIDER_REVIEW_DECISION.md)에 정리했다. 비용 정책 완화 대신 OpenAI 공식 단일 요청 transport의 무과금 준비와 MVP-limited adoption scope proposal을 권장한다. 사용할 API Project/account와 제안 유지보수 Review 총USD예산을 한 번에 지정하는 요청이다. 키는 채팅으로 받지 않는다. 선택만으로 실제 호출, 과금, 후보 승인 또는 채택을 허용하지 않는다. 현재 승인할 Web 후보는 없다.

### 실제 구현한 독립 작업

- 보호 backend/Provider/Authority/Gate를 다시 수정하지 않았다. 이전 등록 보고서의 code hashes와 비교해 이들의 바이트가 그대로임을 확인했다. 같은 비용 guard를 반복 추가하거나 SDK를 추측으로 연결하지 않는다.
- `web_control_plane/static/app.js`, `index.html`, `styles.css`만 기능 수정했다. 기존 Task detail의 실제 CURRENT Review blockers를 접이식 원인·조치 목록으로 표시한다. 비용 계약과 정식 독립 실행 근거를 구분하며 테스트 예산 재승인이 해결책이 아님을 안내한다. 원문 server reason은 textContent로 표시한다. 새 앱/DB/엔진/Review 실행 버튼은 없다.
- `tests/browser/verification_presentation.test.js`에 실제 blocker만 사용, 이전 상태 제거, 알 수 없는 사유의 안전한 표시, 영어/한국어 및 크기 제한 4개를 추가했다. `verification_execution.test.cjs`는 실제 API/격리 Test → reload → 조치 펼침 → desktop/mobile → 언어 전환 → 새 버전/재검증을 확인한다. source/criteria/비용 또는 승인 상태는 UI가 바꾸지 않는다.
- 캡처 `_workspace/mvp-provider-decision/test-pass-review-blocked-{1440,390}.png` 두 장을 직접 확인했다. 접은 기본 흐름과 펼친 긴 사유/필요 조치가 반응형으로 표시되며 기존 로고/브랜드/구조는 유지했다. 실제 데이터는 임시 TEST stores이며 LIVE 고객 결과로 사용하지 않는다. 이전 Evidence 및 캡처를 덮어쓰지 않았다.

### 이번 재검증

- Python 계약/비용/완료 경계/실제 HTTP **35 tests OK**, 71.463초. 미승인·다른 Project·stale source·변조된 근거·수동 Review·UNKNOWN 정산·비용 guard와 실제 isolated Test/Evidence/Gate DENY를 재확인했다. 384개 전체를 다시 실행했다고 주장하지 않는다.
- Node/실제 Chromium **118 PASS, FAIL 0, SKIP 0**, 13.264초. 기존 114개와 신규 4개다. scoped axe 위반 0, 가로 넘침 0. 최초 새 시험은 reload 후 접힌 details의 innerText를 읽어 실패했으며 실제로 펼치는 사용 흐름을 추가했다. 집중 11개와 최종 118개가 모두 PASS했다. 서버 조건이나 제품 기준은 완화하지 않았다.
- JavaScript syntax, compileall 및 git diff --check PASS. full T4, 실제 SDK 호출/독립 Review, LIVE 고객 실행은 NOT_RUN/BLOCKED다. 공식 문서만 읽었고 계정 자격이나 secret 존재를 추정하지 않았다.

### 보존 상태와 다음 순서

HEAD `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`, branch `feature/context-efficiency`, 시작 Git 항목 399개를 보존했다. 시작 state_version 541, SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED를 유지했다. 잠금 해제, 후보 생성, 실제 Review, SDK 설치, 보호 채택/기준선 변경, DB activation, 운영 배포/재시작, 공개와 실결제를 시도하지 않았다.

다음 미완료 P0는 단일 결정 문서의 API/account/예산·scope proposal 선택 → 조건부 resource/currency bound와 실제 사용량/정식 maintenance consent의 증명 → 기존 governed 실행에 연결 → 적격 exact candidate/실제 Review → 인증 Web 채택이다. 그 전에는 유료 Review/최종 VERIFIED를 활성화하지 않는다. 외부 결정 없이 같은 guard 수리나 장시간 Review 재시도를 반복하지 않는다.

이번 보고서 `_workspace/mvp-provider-decision/recovery-report-20261015.json`을 PARTIAL Evidence `ev_76aa163d2a9949629e95262124b53320`로 등록했다. 등록 후 state_version 542다. 이전 Evidence `ev_6926072caf9c451980c7dae886ed1fed`의 파일 해시 `31576cc1140491abba95c2cb5a1576fc21abc53b937a5856237ffb58b795495a`도 그대로임을 확인했다. 이 등록은 Provider 실행 승인이나 채택/고객 완료 승인이 아니다.

## 최신 P0: 비용·채택 의존성과 실제 Review 완료 경계

이 절이 아래 이전 기록보다 최신이다. 판정은 **PARTIAL / 실제 독립 Review 및 최종 VERIFIED BLOCKED**다. 기존 격리된 결정적 실행과 보안 경계를 보존했고 신규 앱, DB, Task/Review/Gate 엔진은 만들지 않았다.

### 구현한 파일과 연결

- `harness/verification_contract.py`: legacy TrustRoot 보고 Task도 bounded maintenance 비용 계약 없이 Provider를 호출하지 못한다. 테스트 프로필의 `provider_calls=0` 승인으로 AI Review를 요청하는 것도 nominal 0 quote 여부와 무관하게 거부한다. 현재 attempt의 reservation/call usage가 일관된 SETTLED인지 확인한다. UNKNOWN 유지, 중복 정산 거부, Project 공유 한도는 완화하지 않았다.
- `harness/gate.py`: versioned verification의 현재 비용 정산을 추가 완료 전제조건으로 검사한다. 기존 Test/독립 Review 조건은 그대로다.
- `harness/verification_execution.py`: Task/Claim/Unit/attempt/released 상태, Commit/source, Evidence producer/session/hash를 다시 확인한다. `assurance_status`는 기존 Gate와 full validation을 읽기 평가해 Test/Review/최종 완료/비용을 분리한다. exact Review input target과 재검사 preflight는 호출 권한이나 PASS를 만들지 않는다.
- `web_control_plane/verification.py`: 기존 인증/Project-scope detail에 위 projection을 연결한다. 변조되거나 연결이 없는 Test report를 현재 PASS로 표시하지 않는다. 승인/예산/취소의 기존 권한 계약은 유지한다.
- `web_control_plane/static/{app.js,index.html,styles.css}`: 기존 로고/레이아웃에 Test, independent Review, final completion 세 상태를 표시한다. AI usage charge $0과 hosting/compute 미측정, total unknown을 구분한다. 영어/한국어 표시 전환 및 reload/재검증을 실제 API와 연결한다. 가짜 채팅이나 전체 GUI 재설계는 없다.
- 보안 회귀가 새 결정 코드의 보호 의존성 누락을 탐지했다. `harness/policy.py`, `harness/trust_root_adoption.py`, `evolution/proposals/apply_trust_boundary_v1.py`, `.claude/settings.json`의 기존 선언에 contract/execution/sandbox/runner/Web adapter 5개를 추가했다. baseline이나 승인 scope 검사를 완화하지 않았다. 이 선언도 미채택 변경이다.
- 신규 `tests/test_verification_completion.py` 12개와 `tests/browser/verification_presentation.test.js` 6개, 실제 HTTP/Chromium 및 역사적 adoption/bootstrap fixture를 보강했다. 역사적 accepted hash는 바꾸지 않고 TEST fixture에서 후속 MVP start guard만 제거해 해당 옛 버전을 재구성했다. 새 보호 선언 128개에 정확한 Edit/Write 256쌍을 검사한다.

### 실제 연결 trace와 GUI

`_workspace/mvp-review-readiness/integration-trace-20261015.json`에 이번 임시 TEST 실행을 보존했다. Project/Task #1, Commit `8863c46c47bb80e29e607f3bcecd492816c5a642`, Claim `ec_ea660e8e1adb4822b04f9fa8e6103cdd`, Unit `u0001-a1-65684b0b`, Test Run #1 PASS, Evidence `ev_5890812462d44f7a84367e1209b2dd32`다. 예약 SETTLED 0, Provider calls 0, 현재 Test 근거만 Gate에 인정되고 독립 Review 누락으로 DENY했다. acceptance/build/regression completion도 통과로 조작하지 않았다. 저장소는 시험 후 정리되었으며 이 IDs는 LIVE 고객 또는 Task 373 완료 근거가 아니다.

Chromium 1440/390px에서 인증 → 기준/Commit 승인 → 실제 격리 테스트 → reload → 새 버전/승인/재검증을 확인했다. scoped axe 위반 0, 가로 넘침 없음. `_workspace/mvp-review-readiness/test-pass-review-blocked-{1440,390}.png`를 직접 열어 가독성·정렬·줄바꿈·버튼을 확인했다. 이전 Evidence 파일과 캡처는 덮어쓰지 않았다.

### 이번 실제 테스트 결과와 실패 이력

- 계약/비용/실제 실행/HTTP/완료 경계: **66 tests OK**, 156.507초. missing Review, wrong Project/Task/hash/Commit, criteria/source 변경, 누락/변경 Unit/Evidence, 수동 Review PASS, UNKNOWN/상충 정산, 테스트 승인의 AI 호출 재사용, 유지보수 비용 우회를 포함한다. 기존 timeout/cancel/동시 예약/중복 실행/정산/격리 시험도 유지한다.
- 기존 adoption/Founder evidence/Gate/RuntimeAssignment/read-only 결과: 최초 **162 중 FAIL 3**. 보호 의존성 누락 2개, 옛 tasks.py fixture hash 1개다. 검사를 삭제하지 않고 위 보호 선언/옛 fixture 재구성으로 고친 뒤 직접 실패 지점 포함 4개 OK, 28.136초. 이후 candidate/import-frontier + bootstrap **74개 OK**, 11.706초; 실제 exact adoption/mutation/reporter-reviewer/Web auth/validate 회귀도 재검증했다.
- 후속 adoption/Web auth/validate 묶음은 실제 **124개 PASS**와 잘못 입력한 test module명 `tests.test_project_clarifications`의 loader ERROR 1개였다. 정확한 `tests.test_project_clarification` **3개 PASS**를 별도 실행했다. 제품 오류를 숨긴 것이 아니라 시험 선택 오타이며 full command를 PASS로 표시하지 않는다.
- bootstrap fixture는 선언/deny 개수의 이전 123/246 고정값으로 FAIL했고 실제 새 128/256 선언을 검사하도록 고쳤다. 중간 재실행에서 프로세스가 수정 전 deny 기대값을 이미 읽은 실패도 보존한다. 최종 bootstrap 46개는 위 74개 묶음에서 모두 PASS다. 동일 묶음 중 completion 12개도 PASS했다.
- 선택한 Python 모듈의 **고유 384 cases는 최종 개별 결과 기준 PASS**다. 예비/재실행 수를 더하지 않았으며 단일 frozen-source T4 결과가 아니다. 초기 FAIL/loader ERROR와 최종 결과를 구분한다.
- Node 및 실제 Chromium **114 PASS, FAIL 0, SKIP 0**, 14.690초. 초기 새 언어 전환 시험이 닫힌 모바일 탐색 메뉴를 선택해 timeout했다. 실제 메뉴를 열어 전환하는 시험 흐름으로 수리한 후 전체 묶음이 PASS했다.
- compileall, JS syntax, git diff --check PASS. actual paid Provider/Review, live customer execution 및 full T4는 NOT_RUN/BLOCKED다.

### 채택, 비용 계약 및 남은 P0

1. LIVE Task 373은 BLOCKED, attempts 2/2이고 SELF_INTEGRITY는 TAMPERED 그대로다. 현재 state_version은 등록 전 539다. LIVE DB에는 아직 verification schema를 활성화하지 않았다. Task 해제/DB 직접 수정/기준선 갱신/운영 재시작/공개/실결제를 수행하지 않았다.
2. 후보 `tra_842b6cef45eab44d574653d8`는 현재 소스와 불일치한다. 과거 실제 두 attempt의 RA/결과와 FAIL 원문을 감사했다. [ADOPTION_REVIEW_DEPENDENCIES.md](ADOPTION_REVIEW_DEPENDENCIES.md)에 기록했다. 현재 승인할 후보가 없으므로 같은 후보 입력이나 #373 해제를 요청하지 않는다.
3. 읽기 adoption Review는 미채택 소스를 검사할 수 있어 논리적 self-adoption 순환은 없다. 실제 유지보수 Provider 비용 계약 부재와 current MVP protected delta의 기존 adoption scope 적격성이 별도 선행 차단이다. 기존 scope를 넓혀 자동 채택하지 않았다. fresh candidate/실제 governed Review PASS 뒤에만 기존 인증 Web 승인을 요청할 수 있다.
4. 공식 OpenAI/Claude 문서와 실제 CLI 인자 재확인 결과 호출별 강제 USD ceiling은 여전히 NOT_AVAILABLE다. timeout, 월별 hard limit, 추정 cap, 구독 포함 사용량을 보장 상한으로 위장하지 않는다. 대체 bounded API 경로는 입증된 adapter/자격/비용 계약이 있어야 하며 추정 노출 허용은 별도 정책 결정이다. [PROVIDER_COST_CONTRACT.md](PROVIDER_COST_CONTRACT.md).
5. 현재 deterministic worker는 Agent producer RA가 없다. 실제 독립 producer/reviewer 실행과 별도 비용 승인이 맞는 기존 Review composition은 미구성이다. 이 차단을 preflight와 GUI에 드러냈으며 가짜 producer/Review PASS를 만들지 않았다.
6. 다음 순서는 bounded 유지보수/고객 Provider·usage 계약 및 명시 승인 → 허용된 exact protected delta의 fresh candidate/실제 Review → 인증 Web 채택/SELF_INTEGRITY OK → 승인된 live Project profile → actual governed Review/full validation → 현재 고객 source의 최종 VERIFIED 증명이다. GitHub 셀프 연결/영속 AI 대화 등 후속 P0는 이후다. 기능 TEST PASS를 상용화 준비 완료로 계산하지 않는다.

이번 immutable 보고서는 `_workspace/mvp-review-readiness/recovery-report-20261015.json`이며 Evidence `ev_6926072caf9c451980c7dae886ed1fed`로 PARTIAL 등록했다. 등록 후 state_version은 540이며 이 등록은 Task 완료나 TrustRoot 채택이 아니다. 이전 Evidence/보고서와 역사적 FAIL 기록을 보존한다.

## 최신 P0: 격리된 결정적 실행

현재 전체 판정은 PARTIAL / 운영 BLOCKED다. 아래 과거 절의 "profile 미구성"은 기존 기준선이며 이번 개발/TEST 경로 구현으로 대체한다. 운영 활성화 및 유료 Provider 차단은 유지한다.

### 구현한 경로

- `harness/verification_execution.py`, `verification_sandbox.py`, `verification_test_runner.py`: 기존 Dispatcher/Claim/ExecutionUnit을 사용해 exact 승인 Commit의 Python stdlib 테스트를 일회성 read-only snapshot에서 실행한다. 새 DB/Task/Review 엔진을 만들지 않았다. 실제 Agent 실행이 아닌 테스트를 가짜 RuntimeAssignment나 Provider invocation으로 기록하지 않는다.
- 프로필은 control-plane `deploy/verification_profiles.json`의 Project allowlist다. 기본 allowlist는 빈 상태이며 운영 Project를 활성화하지 않았다. 브라우저는 임의 명령/경로/프로필을 제출할 수 없다. runner/sandbox/limits hash도 기존 immutable 계약의 validation에 결속한다. 변경은 새 버전과 새 승인이 필요하다.
- Bubblewrap namespaces, 추가 user namespace 차단, capability 제거, 초기화된 환경, 격리된 PID/network와 read-only filesystem을 적용한다. systemd user cgroup의 실제 memory 256 MiB, swap 0, pids 16, CPU 50% 값을 trusted setup에서 검사한다. wall 30s, tmp 32 MiB, output 64 KiB다. source/파일 수 제한과 credential/symlink/submodule 거부를 적용한다. Docker socket은 현재 권한이 없어 사용하지 않았고 관리자 권한을 높이지 않았다. 새 auth, Worker Isolation 플랫폼이나 외부 서비스는 만들지 않았다.
- timeout/cancel은 정확한 transient unit 전체를 중지한다. 취소와 서비스 시작 경합을 실제 시험에서 발견해 unit 가시성 확인과 종료 재검증을 추가했다. 종료를 증명하지 못하면 UNKNOWN이다. UNKNOWN 예약을 no-call finalizer가 실수로 해제하지 못하게 보존했다.
- Test 결과를 기존 `runs`에, exact Claim/Unit/contract/source가 포함된 immutable JSON을 기존 Session Evidence에 등록한다. Gate는 Test evidence의 해시와 lineage를 다시 확인한다. manual/unlinked PASS는 이 profile의 근거가 아니다. PASS는 REVIEWING까지만 진행하며 독립 Review 누락 시 NOT_VERIFIED다. build/regression을 포함한 완료 계약도 면제하지 않는다.
- 기존 CLI `harness test run` 및 `validate.collect`는 고객 verification Task에서 host shell 실행을 거부한다. source fingerprint 조회도 Git의 repo-local fsmonitor/hooks를 실행하지 않는다. 승인된 검증 외 경로를 안전한 sandbox로 오인하지 않는다.
- 기존 인증/CSRF/idempotency를 사용한 `/request`와 `/cancel`, 실행 상태 새로고침, actual Provider cost/reservation, profile 상세와 재검증 준비를 기존 GUI에 연결했다. 예전 결과는 STALE에서 historical로 표시한다. 결과 요약을 기준 편집보다 위로 올리고 승인된 budget 입력은 접어 모바일 흐름을 줄였다. 로고 및 브랜드는 유지한다.

### 현재 검증과 차단

- 신규 계약/비용/HTTP/실행 pack 51 tests OK, 167.128초. 이후 claim/unit substitution 및 unlinked PASS 거부를 추가한 execution 17 cases OK, 53.291초. core Gate만으로 full completion을 주장하지 않는 HTTP case와 실제 HTTP 실행 5개를 최종 6 cases로 검증해 OK, 19.078초. 신규 관련 고유 case는 54개이며 재실행을 중복 합산하지 않는다.
- 기존 Gate, Project source, Dispatcher, execution authority, RuntimeAssignment 148 tests OK, 157.426초.
- Node 및 Chromium 108 PASS, FAIL 0, SKIP 0. 화면 재배치 후 같은 전체 묶음을 dot reporter로 재실행하여 exit 0. 실제 Python tests를 실행하는 TEST Dispatcher와 authenticated GUI를 사용했다. live 고객 결과 또는 유료 AI 실행이 아니다.
- 기존 validate/Web HumanPrincipal/Task Detail 묶음은 112 tests 중 ERROR 1을 발견했다. 없는 Task의 source를 먼저 해석하는 기존 completion 순서 오류로, 관련 코드의 시작 상태에서도 존재했다. 알려진 대상의 기준을 완화하지 않고 존재 검사를 앞당긴 뒤 validate 27 tests를 최종 재실행하여 OK, 33.377초다. 나머지 auth/detail 85 cases는 최초 묶음에서 PASS했다. 이번에 선택한 Python 고유 314 cases의 최종 결과는 PASS이나, 하나의 frozen-source T4 실행 결과는 아니다.
- 실제 memory OOM, output 제한, bare exit 0 거부, timeout, 실행 중 cancel, no-network/no-credentials/read-only source, 0/all-skip 거부를 시험했다. 초기 TEST fixture의 session/Git bootstrap 불일치와 axe의 explicit browser context 누락을 수리하고 통과시켰다. 취소 경합의 UNKNOWN을 성공 취소로 숨기지 않고 종료 확인을 고쳤다.
- compileall, JavaScript syntax와 git diff --check PASS. screenshot 두 장을 직접 읽고 구조를 수정한 뒤 다시 검증했다. Scoped axe 위반 0, desktop/mobile 가로 넘침 없음이다. full T4 및 실제 유료 Review는 NOT_RUN이다.
- 최종 provenance/취소 정리 후 execution + 실제 HTTP 22 cases를 재실행하여 OK, 46.737초다. 실제 TEST 연결 trace는 `_workspace/mvp-isolated-verification/integration-trace-20261015.json`에 보존했다. TEST Project/Task #1, Commit `4cda5dc3fa1377730d98a7af5a10afb855d92865`, Claim `ec_9ab807c03d1445929131cc08d4aebd13`, Unit `u0001-a1-f91cea79`, test Run #1, Evidence `ev_f23320b88b714f3c9f0b833e60bf1178`이다. 이 IDs는 시험 중 존재한 임시 canonical stores의 값이며 저장소는 시험 후 제거했다. LIVE 고객 #10 또는 Task 373의 완료 근거로 재사용하지 않는다. Gate는 test Run #1만 인정하고 독립 Review 누락으로 DENY했다.
- 실제 독립 Review, 최종 VERIFIED와 운영 실행은 BLOCKED/NOT_RUN이다. 공식 Provider 한도는 추정/전파 지연 또는 현재 adapter의 호출별 상한 부재 때문에 guaranteed USD ceiling이 아니다. [비용 감사](PROVIDER_COST_CONTRACT.md)에 공식 문서와 실제 인자를 기록했다. 임의 단가/요금 0으로 유료 호출을 허용하지 않았다.
- canonical Task 373은 BLOCKED, attempts 2/2이고 SELF_INTEGRITY는 여전히 TAMPERED다. 기준선/기존 receipt/Task 상태를 수정하지 않았으며 새 후보나 유료 Review를 호출하지 않았다. 운영 서버 재시작, 공개, 실결제, 기존 데이터 삭제는 수행하지 않았다.

다음 P0는 보호 소스의 기존 채택 의존성을 해소한 뒤 승인된 Project profile의 운영 연결, bounded Provider/usage 및 독립 Review/completion 연결, 실제 고객 현재 source의 전체 VERIFIED 증명이다. 그 전에는 버튼 또는 TEST PASS를 제품 전체 완료로 계산하지 않는다.

이 단계의 immutable 보고서는 `_workspace/mvp-isolated-verification/recovery-report-20261015.json`이며 기존 Session Evidence `ev_88e848e975d14ad4bcda3e051243146c`에 PARTIAL로 등록했다. 기능 TEST 근거의 등록이며 보호 소스 채택이나 고객 VERIFIED 승인이 아니다.

## 최신 P0 계약 및 고객 작업 공간 연결

이 절은 아래 GUI 재설계 기록보다 최신이다. 전체 상용화 MVP 판정은 여전히 PARTIAL이며 운영 반영은 하지 않았다.

### 실제 구현

- `harness/verification_contract.py`: 기존 Task에 요구사항/원문/검증 설정 해시, 정확한 Commit 및 Project source 지문을 결속한다. 수정은 원본 Task 변경이 아니라 같은 계열의 새 Task 버전이다. 과거 기록은 유지하며 이전 버전은 STALE다. 승인 이후 validation command를 바꾸어도 효력이 유지되지 않는다.
- 승인은 기존 Company `approvals`에 저장하고 기존 Harness execution-policy approval proof로 연결한다. 기존 인증된 HumanPrincipal의 `harness.task.start` 권한과 정확한 Web command receipt를 확인한다. 임의 founder 문자열은 승인 입력으로 받지 않는다. 승인과 실행 요청은 별개이며 승인만으로 Dispatcher가 실행하지 못한다.
- 기존 Harness DB에 계약과 예산 메타데이터를 additive schema v10으로 확장했다. 새 DB나 Task/Review/Gate 엔진은 없다. 실행 claim의 동일한 write transaction에서 Project 지출 상한을 검사하고 비용을 예약한다. Provider 직전에도 active claim과 남은 예약을 확인한다.
- 금액은 정수 USD millionths다. 중복 정산은 동일한 actual/usage reference만 허용한다. 호출 전 취소는 예약을 해제하지만, timeout/사용량 누락은 UNKNOWN으로 남아 예약을 유지하고 같은 Project의 더 작은 새 예약도 차단한다. 실제 초과 청구는 버리지 않고 기록하며 미정산을 해소하기 전 추가 예약을 허용하지 않는다. 승인 금액은 최대 USD 1,000,000이며 표현 범위를 벗어난 사용량은 정산 성공이나 0으로 인정하지 않는다. 이 계약은 새 versioned verification Tasks에 적용되며 기존 LEGACY 전체 실행의 원가 통제가 완료되었다는 뜻이 아니다.
- `web_control_plane/verification.py`: 인증된 Project grant에서 SQL 범위를 먼저 제한한다. 명시적인 `--customer-workspace` 모드에서는 기존 전체 Snapshot, Office, Task Detail, SSE와 기존 mutation route를 차단한다. 고객 API가 기존 Task Detail과 Evidence를 허용된 Project/Goal 범위에서만 재사용한다. 내부 운영 모드는 보존하며 외부 SaaS 격리 완료라고 주장하지 않는다.
- GUI에 연결된 Project 선택, 기준 새 버전 저장, 정확한 기준/Commit 및 예산 승인, reload 후 서버 상태 조회를 연결했다. 후속 요청은 같은 Task 계열의 새 버전으로 남기고 이전 요청을 표시한다. AI 답변을 생성하는 영속 채팅이 구현된 것은 아니다.
- 현재 서버 Gate/소스에 따라 미승인, 미검증, FAILED 및 STALE를 구분한다. 승인만으로 VERIFIED가 되지 않는다. Evidence는 기존 canonical run 및 참조이며 새 성공 기록을 조작하지 않는다.
- 상세 근거와 원시 기록은 접이식으로 정리하고, 모바일 Project/이력 탐색도 접을 수 있게 했다. 기존 로고와 브랜드, 영어 기본 및 한국어 라벨 구조를 유지했다. 신규 승인 패널 라벨에도 한국어를 추가했지만 동적 메시지 전체의 번역은 미완료다.

### 최종 집중 검증

- 신규 계약/비용/HTTP: 30개 묶음 OK, 62.068초. 이후 더 작은 예약의 UNKNOWN 우회 방지 1개를 추가하고 계약/비용 18개를 최종 재실행하여 OK, 26.422초. 신규 고유 case는 31개다. 미승인 실행, Commit-only 변경, 기준/검증 설정 변경, 중복 승인, 다른 Task URL receipt replay, 고객 scope/CSRF, 동시 예산 예약, 취소, UNKNOWN, 중복 정산, 초과 실제 사용량, 현재 실패 표시를 포함한다.
- 기존 Gate/execution authority/RuntimeAssignment/Web auth/Dispatcher: 211 tests OK, 313.835초.
- 기존 Project source/read-only 결과/Company atomicity: 63 tests OK, 53.263초.
- Node 및 실제 Chromium: 최종 104 PASS, FAIL 0, SKIP 0, 8.958초. 기존 기능과 새 고객 GUI의 인증 → 기준 저장 → 승인 → reload → 새 버전 → 이전 STALE를 실제 서버 및 임시 TEST canonical DB로 확인했다.
- Python 고유 case 합계는 305개이며, 예비 실행과 재실행 수를 중복 합산하지 않았다. 하나의 frozen-source full T4 결과는 아니다.
- desktop/mobile scoped axe 위반 0. 5개 기존 viewport 및 새 고객 화면의 desktop/mobile 가로 넘침 검사를 통과했다. 최종 screenshot을 직접 읽어 정렬, 긴 기록, 입력 및 모바일 탐색을 확인했다.
- compileall, JavaScript 구문 검사와 git diff --check PASS.
- 첫 신규 CSRF 시험의 예상 HTTP 코드를 기존 인증 계약의 401로 바로잡았다. 인증 거부를 완화하지 않았다. 기존 browser reload 시험은 비동기 health 초기화 전에 controller를 참조해 실패하여 존재를 기다리도록 수정했다.

### 정확한 차단과 미완료

1. 공식 Provider adapter에는 신뢰할 수 있는 `guaranteed_max_cost_micros`가 없다. 임의 단가나 비용 0을 만들지 않고 실행을 차단한다. 사용량/청구 근거가 없으면 정산을 완료하지 않는다. 실제 유료 호출 및 LIVE 비용 검증은 NOT_RUN이다.
2. 새 고객 Task의 sanctioned verification profile과 외부 고객 코드 실행 격리는 미구성이다. AI Company 기본 테스트 명령을 고객 검증 완료로 사용하지 않는다. 따라서 Run verification은 비활성이고 API 요청도 명시적으로 거절한다. 실제 고객 검증/재검증과 Evidence 갱신의 종단 경로는 아직 미완료다.
3. Project picker는 이미 정식 연결 및 권한 부여된 Project만 선택한다. 신규 GitHub App 연결/고객 계정 셀프 온보딩, Project 예산 상한 변경, 전체 국제화는 미완료다. 승인된 공유 지출 상한을 Task 승인으로 몰래 올리지 않는다.
4. 모든 연결 시험은 임시 TEST 저장소다. 운영 Task를 생성/승인하거나 Provider를 실행하지 않았다. 화면 속 Version fixture는 시험 데이터이며 실제 고객 제품이나 실행 결과가 아니다.
5. 보호 코드 변경은 기존 미채택 변경과 함께 남아 있다. SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED를 유지한다. 새 후보/독립 AI Review 호출/채택/기준선 갱신/운영 재시작/공개/실결제는 수행하지 않았다.

고객 모드는 개발 및 시험에서만 활성화했다. 현재 운영 Web을 customer-workspace로 전환하지 않았으므로 운영 화면에서 이 신규 승인 기능이 이미 활성화되었다고 해석하지 않는다.

다음은 검증 프로필과 비용 상한을 실제 승인된 실행 환경에 결속하는 P0다. 신뢰할 수 있는 adapter 비용 계약과 실행 환경 없이 버튼만 활성화하지 않는다. 그 뒤 정상 claim → 실행 → 기존 Test/Review/Evidence → Gate 경로를 실제 검증하고 새 소스 버전의 재검증을 연결한다.

## 최신 GUI 재설계 및 Gate 수리

이 절이 아래 최초 읽기 전용 구현 기록보다 최신이다. 기존 UI 배치를 유지하는 제약은 취소했다. 신규 앱, DB와 백엔드 복제 없이 기존 static shell 안에서 대표 화면을 재설계했다.

- 첫 진입은 Workspace다. 왼쪽에 실제 Project 및 Task 이력, 중앙에 원본 요청과 실제 활동 및 자연어 요청 접수, 오른쪽에 완료 기준과 checks, Findings, Evidence와 provenance를 통합했다. Office, Tasks, System은 보존한다.
- 기존 접수 폼과 `OperatorAuthClient`를 이동해 재사용한다. 인증, CSRF, scope, revision과 idempotency는 기존 서버가 검증한다. 제출 후 서버가 반환한 정확한 Task로 이동하며 reload 후 같은 API에서 다시 읽는다. 입력만으로 승인이나 검증 PASS를 만들지 않는다.
- 선택적인 Office 투영이 실패해도 canonical snapshot의 Project/Goal로 서버의 요청 context를 조회할 수 있게 수정했다. 이 ID는 권한이 아니며 서버의 인증 및 범위 검사는 그대로다.
- 영어 기본 라벨 및 한국어 사전을 분리했다. 원본 요청과 근거는 번역하거나 변조하지 않는다. System 운영 화면과 모든 동적 문구까지 번역 완료한 것은 아니다.
- 원본 로고 바이트를 유지하며 새 sidebar, typography, composer와 inspector, 모바일 패널 및 오류/빈 상태를 구현했다. 5개 화면 폭의 넘침 검사와 실제 screenshot을 검수했다.

### Gate 기준선 오류

GUI 변경 전 발생하던 `test_unknown_task_is_blocked`의 ERROR를 단독 재현했다. `gate.evaluate`가 Task 존재 검사보다 먼저 `source_root.for_task`를 호출해 TaskError를 냈다. 없는 Task를 승인하는 취약점은 아니지만 fail-closed 구조화 응답 대신 예외가 발생한다. 존재 검사만 앞당기고 없는 대상은 fingerprint 없이 DENY한다. 알려진 Project의 root 해석, freshness, 독립 Review와 completion 조건을 완화하지 않았다. 회귀에 경로/지문 함수 미호출, 빈 Evidence 및 DB 무변경을 추가했다.

### 이번 검증

- Gate 및 Project source: 39 tests OK, 43.614초. 잘못된 root와 source 변경 거부를 유지한다.
- Web auth, Task Detail, 요청 구조: 91 tests OK, 153.999초.
- read-only 결과와 Company atomicity: 46 tests OK, 17.470초.
- Node와 실제 Chromium 기존 통합 묶음: 101 tests PASS. 기존 98개에 새 대표 화면 3개를 추가했다.
- 별도 실제 GUI 접수 연결: 1 test PASS, 3.682초. 임시 TEST canonical DB와 기존 auth/API로 원문 및 기준을 저장하고 reload 후 READY를 재조회했다. Dispatcher 및 Provider를 실행하지 않았다. LIVE 고객 검증 완료 증거가 아니다.
- 대표 화면 시험 중 모바일 select 접근성 이름 누락을 수정했다. 최종 desktop/mobile scoped axe 위반 0. 전체 접근성 인증은 아니다.
- 처음 접수 연결 시험은 Office 의존 context로 timeout했고, 해당 연결을 수정한 뒤 통과했다. 실패 이력을 숨기지 않는다.
- compileall, JavaScript 구문 검사, git diff --check PASS. full T4, 외부 API, 실결제, 공개 배포는 NOT_RUN이다.

### 완료하지 않은 P0와 다음 순서

현재는 GUI 대표 화면과 기존 명령 연결까지다. 요구사항 및 Commit의 승인 버전 계약, 변경 후 효력 재평가, 고객별 모든 조회 격리, 원자적 비용 예약/정산은 아직 미완료다. 현재 UNKNOWN은 현재 소스의 Gate 판정으로 대체되지 않았다. 영속 후속 대화, 후속 요청의 부모 관계, 기준 수정 승인 및 재검증 버튼은 이 계약을 연결한 뒤 구현한다. 과거 Task 생성 기능을 이 기능들의 완료로 계산하지 않는다.

다음 작업은 V5-A03의 append-only 기준/대상 버전과 인증된 exact-version 승인부터다. 이후 고객 조회 격리, 비용 예약을 연결하고 실제 검증 실행 UI를 활성화한다. 기존 Authority나 비용 보장을 건너뛰어 동작하는 것처럼 만들지 않는다.

`harness/gate.py` 수리는 보호 코드 변경이다. 기존 미채택 변경과 Task 373 BLOCKED를 유지하며 baseline을 갱신하지 않았다. SELF_INTEGRITY는 기존 TAMPERED이며 상용화 준비 완료가 아니다. 운영 서비스 재시작, 새 승인 후보, Provider/Review 호출과 외부 비용은 추가하지 않았다.

## 완료

실제 저장소, Git 상태, Shared Session와 차단 작업을 확인했다. 기존 API와 Chromium으로 Task 373의 BLOCKED 상태를 조회했다. 코드 연결은 AUDIT, 재사용 판단은 REUSE_MAP, 사업 요구 공백은 GAP_ANALYSIS에 기록했다.

기준선 읽기 모델, Task Detail, 실시간, 요청 구조와 Registry 동기화 51 tests OK. 이는 전체 제품의 37개 수용 시나리오 통과가 아니다.

## 구현한 범위

V5-A01과 V5-A02의 읽기 전용 범위를 구현하고 검증했다. 기존 Web static 세 파일에 작업 공간 진입점, 원본 요청과 상태 기록, 기준과 Findings, Evidence 참조, 로컬 기록 검색과 새로고침을 연결했다. URL의 Task ID를 복원하고 응답 순서가 역전돼도 다른 Task 결과로 덮이지 않는다. 원본 앱 아이콘 바이트와 비율을 유지했다.

현재 검증은 UNKNOWN으로 표시한다. Task COMPLETED, 기록된 PASS, Evidence 등록을 현재 소스의 VERIFIED로 올리지 않는다. 대화형 배치의 기록 열람이며 영속 AI 대화나 실행 승인까지 구현된 것은 아니다. DB, Gate, Authority, Provider 설정과 기존 보호 대상 110개 파일 바이트는 변경하지 않았다.

## 현재 검증

- Node 및 실제 Chromium 통합: 최종 98 tests, 98 PASS, FAIL 0, SKIP 0. 이 중 브라우저 작업 공간 시험은 11개다.
- 변경 후 Python 읽기 모델, 작업 상세와 요청 구조화: 35 tests OK, 45.283초.
- 기존 Gate, read-only 결과, Web auth와 Company atomicity 기준선: 148 tests 중 ERROR 1. `test_unknown_task_is_blocked`가 없는 Task ID 9999의 source_root 해석에서 TaskError를 낸다. 이번 GUI 변경 이전에 시작한 검사이며 해당 보호 코드는 바꾸지 않았다. 전체 회귀 PASS라고 보고하지 않는다.
- 실제 canonical Task 373을 명령 비활성 서버에서 조회한 Chromium 검사: 5개 viewport, DB 해시 전후 동일, mutation request 0, UI 소스 해시 전후 동일.
- 작업 공간에 한정한 axe 검사: violations 0, incomplete 0. 전체 제품 접근성 인증 아님.
- `node --check web_control_plane/static/app.js`, `python -m compileall -q web_control_plane`, `git diff --check` 통과.
- 실제 화면 검수 기록: `DESIGN_QA.md`. canonical 캡처와 해시 기록: `_workspace/audit-first-v5-workspace/canonical-inspection.json`.

## 차단과 한계

- 기존 Task 373 BLOCKED와 미채택 보호 소스를 유지한다. 기존 SELF_INTEGRITY는 TAMPERED다.
- 외부 고객 격리, 비용 예약 및 정산, 공식 AI와 GitHub 연동이 없으므로 외부 GUI 베타는 완료가 아니다.
- 운영 서비스는 자동 재시작하지 않는다. 개발 화면은 loopback read-only preview로 검증한다.
- 기존 서버가 동일한 static 디렉터리를 읽으므로 새로고침 시 화면 변경이 보일 수 있다. 새 외부 주소, 운영 재시작과 Provider 실행을 추가하지 않았다.

## 다음 작업

다음 P0는 기존 Gate의 unknown-task 오류와 V5-A03의 대상 및 기준 버전 계약을 정리하는 것이다. 수정이 보호된 코드를 포함하면 기존 승인 절차를 따르며 Task 373을 자동 해제하거나 같은 Review를 재시도하지 않는다. 그 뒤 고객 소유권과 비용 예약 경계를 연결하고 실제 AI 대화로 확장한다. 외부 연동과 과금이 필요한 검증은 승인된 자격과 예산이 선행한다.


## Windows Desktop 0.3.0 — Dynamic Agent Registry (local development PARTIAL)

기존 Registry Manifest, Supervisor capability/team/permission, Task validation hash, scoped Company HTTP와 Authority/Dispatcher/TEST/Gate를 연결했다. 고정 UI Agent 배열을 추가하지 않았다. 로컬 Manifest runtime 메타데이터, 결정적 최소 구성, 정확한 버전·권한·계획 지문, 교체 후 새 계약/승인, 실제 API/IPC 표시를 지원한다. 계약 및 한계는 `docs/development/DYNAMIC_AGENTS.md` 참조.

기본 Windows 설치본은 16개 기존 Manifest를 조회하지만 검증된 Provider/Runner가 없어 선택·실행 조건을 BLOCKED로 표시한다. 격리된 합성 Fixture에서의 선택은 TEST 메타데이터 검증이며 실제 Agent/LLM 실행이 아니다. 기존 Dispatcher가 생성한 TEST Evidence와 실제 Gate DENY를 구분한다. 사용자 데이터·0.2.0 프로필 형식은 유지한다.

이번 시험 묶음은 전체 T4가 아니다. 원본 Pilot 3개·Principal Adoption 8건과 독립 Review는 계속 BLOCKED다. SELF_INTEGRITY=TAMPERED, Task373 BLOCKED, Gate DENY, Credential Isolation NOT_PROVEN, LIVE0, T4 NOT_RUN, Export/Push BLOCKED를 유지한다. 신규 결정 파일의 보호 목록만 선언했으며 과거 v22 targets, 기준선, 채택 이력은 갱신하지 않았다.


## Windows Desktop 0.4.0 — Runtime foundation (PARTIAL)

Bounded engine lifecycle, safe explicit retry, sanitized diagnostics, immutable
approval recovery and stale-response guards extend the existing 0.3.0 contracts.
The native package includes a fixed synthetic AppContainer/atomic Job Object
probe; it accepts no arbitrary Agent executable or Provider credentials.

Actual Windows tests found that a supplied synthetic DPAPI blob was decryptable
by the tested Worker. Credential Isolation remains NOT_PROVEN; native Dispatcher
admission remains BLOCKED. Loopback timeout is not proof of an explicit network
deny; Internet egress is NOT_RUN. The existing WSL verification-profile TEST
Evidence/Gate flow remains separate from native diagnostic TEST output.

Historical startup/navigation and approval waits, and intermittent 401, remain
NOT_REPRODUCED. One native bootstrap WinError5 file-replacement observation has
no confirmed cause; five isolated follow-ups passed without establishing a fix.
See `docs/development/WINDOWS_RUNTIME_0_4.md` and
`docs/development/PROVIDER_READINESS_0_4.md` for exact boundaries and next work.
SELF_INTEGRITY=TAMPERED, Task373 BLOCKED, Gate DENY, governed Review BLOCKED,
T4 NOT_RUN, Provider LIVE0 and GitHub Export/Push BLOCKED are unchanged.
