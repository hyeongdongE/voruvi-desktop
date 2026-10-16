# AI Supervisor 기존 구현 감사

## 고객 소유 영속 저장 후속 감사 — 2026-10-15

기존 Company namespace가 고객 authoring에 안전한 것은 아니다. 새 Gateway/DB 없이 같은 Ledger의 Source/Revision을 재사용하고 두 ownership/head metadata 표로 격리한 **Raw 사본**만 추가했다. Web의 기존 principal+Project grant+명시 manage scope와 배포 allowlist를 함께 적용한다. 조회는 schema를 만들지 않고 첫 승인 write만 초기화한다. 현재 live metadata 표/allowlist는 비활성이며 Company rows/원본 Vault를 이동·변경하지 않았다. 실제 검증과 한계는 [STATUS](STATUS.md), 저장/Runner/Context 경계는 [SECOND_BRAIN_INTEGRATION](SECOND_BRAIN_INTEGRATION.md)에 연결한다. semantic 후보/승격, 지속 Runner, 실제 Agent 활용과 개선은 여전히 미완료다.

## Second Brain 제품 연결 감사 — 2026-10-15

[SECOND_BRAIN_INTEGRATION.md](SECOND_BRAIN_INTEGRATION.md)에 실제 호출 관계·상태 분류·공식 Obsidian 조건을 기록했다. 기존 Company Vault는 실제 연결되어 있으나 고객 Vault가 아니다. Ledger의 단일 namespace, 고객 Local Runner 부재, 영속 고객 authoring과 Agent/Skill 동일 조건 평가 부재를 확인했다. 기존 Gateway/Ledger를 재작성하지 않고 scoped read-only projection과 동의한 로컬 snapshot 미리보기부터 추가했다. 고객 allowlist 기본값은 빈 상태다. 새 DB·auth·승격 엔진은 없다.

기존 Knowledge 회귀 최초 202개에서 FAIL 1/ERROR 14를 확인했다. 12열 Artifact 테이블에 예전 11열 positional INSERT를 쓰는 fixture와 주간 dashboard의 실제 날짜/고정 fixture 날짜 불일치였다. 명시 열 이름과 fixture 시계를 맞췄으며 정책/검증 조건을 바꾸지 않았다. 자세한 최종 재검증 수와 변경 파일은 STATUS에 남긴다. 기존 역사적 Evidence를 덮거나 이 테스트 결과를 실제 Agent 개선/운영 준비로 바꾸지 않는다.

## 최신 사업모델 감사: 고객 소유 도구와 회사 유지보수 분리

고객의 기존 Claude Code/Codex 구독을 연결하는 관리 플랫폼이 최신 의도다. 월 19,900원은 관리료 가설이다. 앞선 API 우선 순서와 Company 유지보수 비용을 고객 온보딩 선행 조건으로 일반화한 판단은 부정확했으며 철회한다. existing Authority/Gate/Claim/Evidence와 API 비용 보장은 재사용한다.

실제 코드의 Provider routing은 CLI adapter이고, 고객별 OAuth/원본 client 인증 binding이나 subscription usage contract는 없었다. `Outcome.cost_usd=0.0` 기본값도 자격/청구 0 증거가 아니다. 새 계약은 CUSTOMER_SUBSCRIPTION / CUSTOMER_API / DETERMINISTIC을 구분하고, 고객 소유권·과금자와 Company maintenance를 분리한다. 테스트-only 승인이나 구독 이름만으로 비용 Guard를 우회하지 않는다.

공식 문서는 Codex의 상용 partner/client 자격과 Claude 원본 client hosting 조건을 구별한다. CLI가 설치됐다는 이유로 상용 SaaS 연결을 지원한다고 표시하지 않는다. 상세 출처·차이·구독 계약 설계와 최소 변경은 [CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md)에 기록했다. 현재 실제 고객 인증 연결은 BLOCKED이며 가짜 로그인/키 추출/비공식 OAuth/프록시를 구현하지 않았다. 새 Adapter 선언과 scoped API/GUI는 자격 현황의 읽기 모델이지 인증/실행 권한이 아니다.

## 추가 P0 감사: 실제 검증 환경과 비용

현재 계정은 Docker socket 권한이 없다. 임의 권한 상승 없이 systemd user cgroup과 Bubblewrap를 점검했고, 실제 제한 값을 확인한 namespace 실행이 가능했다. 기존 `harness/isolate.py`의 Git worktree 비교는 OS sandbox가 아니므로 외부 고객 코드에 그대로 사용하지 않는다. 기존 Dispatcher/Claim/ExecutionUnit/Test/Evidence/Gate에 결정적 profile adapter만 연결했다. 실행 경계와 TEST/LIVE 구분은 [VERIFICATION_EXECUTION.md](VERIFICATION_EXECUTION.md)에 기록한다.

Codex/Claude CLI adapter와 공식 비용 계약을 대조한 결과 guaranteed per-Task USD ceiling은 현재 증명되지 않는다. timeout/추정 단가/월별 지출 알림을 강제 상한으로 대체하지 않는다. 유료 실행은 BLOCKED이며 [PROVIDER_COST_CONTRACT.md](PROVIDER_COST_CONTRACT.md)에 근거를 기록했다.

추가 기존 회귀에서 `validate.evaluate`도 없는 Task의 존재 검사 전에 Project source를 해석하여 ERROR를 내는 것을 재현했다. 이번 작업 시작 시 있던 순서 오류이며 Gate의 앞선 동일 오류와 별개인 completion 조회 경로다. 없는 대상은 source나 fingerprint를 만들지 않고 네 조건 모두 DENY하도록 존재 검사를 앞당겼다. 알려진 대상의 검증 기준은 완화하지 않았다. 최초 112 cases 중 ERROR 1을 보존하고 수정 뒤 validate 27 cases OK를 기록했다.

## 저장소와 보존 범위

2026-10-15 실제 확인한 정본은 `/srv/ai-company/repo`다. `pyproject.toml`의 배포 이름은 aisupervisor이며 Company, Harness, Registry, Supervisor와 Web Control Plane이 같은 저장소에 있다. 자료 경로 `/srv/ai-company/AI-Supervisor-Audit-First-v5`는 소스가 아니다.

Git HEAD는 `ff3dd596b5b8f2d1996a906965ea02c2642c2a5c`, 브랜치는 `feature/context-efficiency`다. 시작 시 약 390개의 수정 또는 미추적 항목이 있다. 이를 커밋하거나 되돌리지 않는다. Shared Session `cs_1ee926f7be5b444f88a0bc8ab9e35f35`의 시작 버전은 531이며 Task 373은 BLOCKED다. 기존 보호 소스 변경은 미채택 상태이고 SELF_INTEGRITY는 TAMPERED다. 이번 화면 개발이 과거 채택 실패나 Project 10의 미완료를 해소했다는 뜻은 아니다.

## 구현과 연결 관계

| 영역 | 실제 경로와 연결 | 상태와 한계 |
|---|---|---|
| Company | `company/lifecycle.py`, `gates.py`, `delivery_spine.py`, `db.py`가 Project, Artifact와 전이를 관리 | PRESENT_UNVERIFIED. 구현과 현행 Project 10 이력은 존재하며 전체 사업계획의 고객 경로까지 검증된 것은 아님 |
| Harness | `harness/tasks.py`, `dispatcher.py`, `execution_authority.py`, `read_only_results.py`, `gate.py`가 claim, 실행, 검토와 완료를 결속 | PRESENT_UNVERIFIED. 현재 Task 373의 실패와 차단을 실제 조회함. 현재 소스 회귀 결과는 STATUS에 별도 기록 |
| Human Authority | `web_control_plane/server.py`의 인증과 CSRF 검사에서 `sanctioned_commands.py`의 명시적 adapter로 전달 | PARTIAL. Founder 운영 경로이며 외부 SaaS 고객 격리나 일반 대화 승인을 제공하는 것은 아님 |
| Session Evidence | `company_session/store.py`의 버전 CAS와 Evidence 해시 등록, `_workspace/harness.db` | VERIFIED_EXISTING 범위는 읽기 모델의 실제 조회와 테스트. 등록과 baseline adoption 전체를 신규 통과로 주장하지 않음 |
| Registry | `registry/models.py`, `store.py`, `verify.py`, seed가 역할, 권한, capability와 검증 상태를 관리 | VERIFIED_EXISTING 범위는 seed 동기화 회귀. `register`는 기존 같은 ID를 덮어쓸 수 있고 검증 상태를 초기화하므로 immutable registry라고 표현하지 않음 |
| Provider 실행 | `supervisor/cli.py`, `pipeline.py`, `runtime_assignment.py`, `adapters/` | PARTIAL. 실제 기존 실행 이력이 있지만 개발 세션과 고객 SaaS 실행은 다름. 이번 감사에서 유료 호출 안 함 |
| 비용 | `supervisor/pipeline.py`의 비용 및 시간 상한, `harness/governor.py`의 실행 수와 시간 제약 | PARTIAL. 고객별 통화와 단가 버전을 가진 원자적 사전 예약 및 미정산 정산 원장은 확인되지 않음 |
| Web UI | `web_control_plane/static/index.html`, `app.js`, `styles.css`에서 기존 오피스, 업무, 시스템과 승인 UI 제공 | VERIFIED_EXISTING 범위는 실제 Chromium과 읽기 API. GUI-first 변경 검증 제품으로는 PARTIAL |
| API와 실시간 | `/api/snapshot`, `/api/tasks/{id}`, `/api/events`와 server-local invalidation monitor | VERIFIED_EXISTING. 읽기 전용 projection과 SSE이며 상태 소유자가 아님 |
| 고객과 연결 | 기존 Web HumanPrincipal은 운영자 인증. 조사한 Web 명령은 task 생성/해제, Company 승인, 질문 답변과 TrustRoot 채택 | PARTIAL 또는 MISSING. 일반 고객별 연결과 결과 접근 격리, GitHub App 연결, 결제와 구독 경로는 조사 범위에서 찾지 못함 |
| 격리 실행 | 기존 cross-root source binding과 `deploy/authority/` 경계는 존재 | BLOCKED 또는 PARTIAL. Production LEGACY, Worker Isolation DEFERRED. 외부 고객용 격리 완료가 아님 |

## 직접 추적한 실제 경로

`기존 업무 선택 → GET /api/tasks/373 → MonitorHandler._task_detail → TaskDetailBuilder.build → read_only.connect_read_only → harness.db의 tasks, transitions, runs, findings와 Session Evidence → 원본 BLOCKED 상태와 이력 반환 → 기존 detail drawer`

조회는 DB를 생성하거나 migration하지 않으며 query_only와 SQLite authorizer가 쓰기를 거부한다. 원시 shell 명령은 상세 응답에 포함하지 않는다. 이후 구현할 작업 공간도 이 API를 그대로 사용한다. GET 조회로 새 Provider 실행, Approval, Evidence 또는 완료 판정을 생성하지 않는다.

기존 실행 경로는 `Task → Dispatcher claim → ExecutionUnit → Supervisor → RuntimeAssignment → 결과와 독립 Review → read_only_results의 provenance 검증 → Harness 완료 Gate`다. 마지막 실제 Task 373 실행에서는 독립 Review가 FAIL하여 Task가 차단되었다. UI는 이를 성공으로 바꾸어 표시해서는 안 된다.

## 기준선

### GUI 연결 감사와 재설계 판단

기존 화면은 상단 회사 통계, Office 중심 내비게이션, 업무 표, System 승인 폼과 독립된 읽기 작업 공간으로 나뉜다. `ShellNavigation`이 패널을 전환하고 `OperatorAuthClient`가 세션, CSRF, exact revision 및 idempotency를 사용해 기존 명령 API를 호출한다. `AssuranceWorkspace`는 snapshot과 Task Detail을 읽는다. 새 프레임워크나 API 복제 없이 이 세 경로를 재사용한다.

재사용: 원본 PNG, Task 선택과 URL 복원, 늦은 응답 거부, textContent 안전 렌더링, 실제 Findings와 Evidence, 인증과 업무 접수. 교체: Office가 제품 첫 화면인 구조, 균등한 두 열 기록 배치, 접수 폼과 기록의 분리. 미구현: 프로젝트별 대화 저장, 승인된 요구사항 편집, 대상 Commit 변경 승인, 원가 예약 기반 실행. 이들은 새 디자인만으로 완료 처리하지 않는다.

`python -m unittest tests.test_web_read_model tests.test_web_task_detail tests.test_web_live_monitor tests.test_work_request_structure tests.test_registry_seed_sync -q`: 51 tests, OK, 64.556초.

기존 서버를 명령 비활성 상태로 `127.0.0.1:8876`에 실행하여 실제 Chromium 1440x1000과 390x844로 열었다. Task 373 상세 응답 HTTP 200과 BLOCKED를 확인했다. 최초 캡처는 렌더러 로딩 중 상태다. 최종 렌더 완료나 디자인 통과의 증거로 쓰지 않는다. 캡처는 `_workspace/audit-first-v5-before-*.png`에 있으며 비공개 개발 증거다.

새 GUI와 추가 회귀는 STATUS 및 DESIGN_QA에서 현행 결과로 이어 기록한다. 키트의 37개 기능 시나리오와 20개 디자인 항목을 기존 테스트 수로 바꾸어 해석하지 않는다.
