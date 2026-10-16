# Company Stage Status

원칙은 [ARCHITECTURE.md](ARCHITECTURE.md) 가 source of truth 다. 이 파일은
**어디까지 실제로 검증됐는지**만 기록한다.

`PASS` 는 그 단계의 테스트가 전부 통과한 것을 실행으로 확인했을 때만 적는다.
구현이 끝난 것과 검증된 것은 다르다.

| 상태 | 뜻 |
|---|---|
| `PASS` | 구현 완료 + 전체 회귀 통과를 실행으로 확인 |
| `IN PROGRESS` | 작업 중. 검증되지 않음 |
| `NOT STARTED` | 착수 전 |

---

## 현황

| Stage | 내용 | 상태 |
|---|---|---|
| **C1** | Company Skeleton — State Machine / Artifact Contract / Company DB / Gate / Orchestrator | **PASS** |
| **C2** | Engineering Adapter — Company ↔ Engineering Harness 이음매 | **PASS** |
| **C3** | Product + GTM Harness — Lead 1 + Skill, Evidence 규칙 | **PASS** |
| **C4** | Design Harness — UX + Visual 두 축, Design System, 추적 | **PASS** |
| **C5** | End-to-End Validation — 전체 Flow 통합 검증 + Run 관찰 | **PASS** |
| **C6** | Metrics + Decision Loop — 제품별 기준, 승인 게이트 | **PASS** |
| **C6.5** | Operational Readiness — 영속성 / 실제 엔지니어링 / 출시 기준 | **PASS** |
| **C6.6** | Design Reference & Quality — Router / Budget / Digest | **PASS** |
| **C6.7** | Free Design Stack — 무료 도구 연결 / Motion / shadcn MCP | **PASS** |
| **C7** | Company Evolution | NOT STARTED (진입 조건 미충족) |

> C5 와 C6.5 는 기능 추가가 아니라 검증·운영 준비 단계였다.
> C7 의 이름은 C1 범위에서
> **제외된 항목 목록**에서 가져온 잠정 배치다. 실제 AI 호출은 아직 어느
> 단계에도 배정되지 않았다 — 순서가 확정되면 이 표를 먼저 고친다.

---

## C1 — Company Skeleton · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      561 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 Company 신규 테스트 67건 (`tests/test_company.py`,
`tests/test_company_contracts.py`). 기존 Engineering 494건은 그대로 통과했다.

### 들어간 것

- `company/state.py` — 15개 상태, 허용 전이만 통과. 건너뛰기 차단
- `company/contracts/` — 7개 Artifact 계약 + 공통 필드 + 스키마 검증
- `company/db.py` — `_workspace/company.db` (harness.db 와 분리된 파일)
  표 7개: `projects` `project_transitions` `artifacts` `gate_results`
  `department_runs` `approvals` `decisions`
- `company/gates.py` — 전이 허용 / 필수 Artifact / 스키마 검증 세 가지
- `company/orchestrator.py` — deterministic control plane

### 들어가지 않은 것 (의도)

Product/GTM Agent, Design Agent, 실제 AI 호출, Metrics 계산,
Company Evolution. 부서 실행 통로(`department_runs`)와 승인 통로(`approvals`)는
표와 기록 함수만 있고 그것을 채우는 주체는 아직 없다.

### 확인된 경계

- `company/` 는 `harness` 를 import 하지 않는다 (테스트가 강제)
  — C2 에서 Adapter 한 파일에 대해서만 열렸다. 아래 C2 절 참고
- `harness/` 는 `company` 를 import 하지 않는다 (테스트가 강제)
- 두 DB 는 다른 파일이고 도메인 표를 하나도 공유하지 않는다
- Trusted Core(`harness/policy.py` `guard.py` `gate.py` `validate.py`
  `fingerprint.py` `.claude/hooks/`)는 수정되지 않았다

---

## C2 — Engineering Adapter · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      587 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 Adapter 신규 테스트 26건 (`tests/test_company_adapter.py`).
C1 의 67건과 기존 Engineering 494건은 그대로 통과했다.

### 들어간 것

- `company/adapters/engineering.py` — 이음매 **한 파일**
  - `build_request()` : ProductSpec + DesignSpec -> `EngineeringRequest`
    (하네스 계획과 같은 모양, 결정적)
  - `Runner` 프로토콜 : `submit` / `collect` 두 가지
  - `HarnessRunner` : 기존 Engineering Harness 를 실제로 구동
  - `collect()` : `RunOutcome` -> `EngineeringResult` artifact
- `company/db.py` : `department_runs.external_ref` 추가 (engineering_run_id
  연결). SCHEMA_VERSION 1 -> 2, 누락 열 자동 보강

### 확인된 것

- ProductSpec + DesignSpec -> Goal / task 계획 번역 (진짜 하네스가 받아들임)
- `engineering_run_id` 가 `department_runs.external_ref` 와
  `EngineeringResult.goal_ref` 양쪽에 남는다
- `BUILDING -> BUILD_READY` 는 성공했을 때만 열린다
- 엔지니어링 미완료 -> Artifact 없음 -> Gate 가 `BUILD_READY` 차단
- 실패 -> 재시도 -> 성공 경로에서 상태가 성공 뒤에만 움직인다
- 통합 테스트 1건이 실제 하네스 경로(goal/plan/test/review/complete)를 끝까지 돈다
- 하네스 DB 안에 Company 표가 하나도 생기지 않는다

### 들어가지 않은 것 (의도)

Product/GTM 구현, Design 구현, Company Memory, Company Evolution, Metrics,
Dashboard, 새 Agent framework. ProductSpec / DesignSpec 은 테스트 fixture 다.

---

## C3 — Product + GTM Harness · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      636 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 Product + GTM 신규 테스트 49건 (`tests/test_company_product.py`).
C1 의 67건, C2 의 26건, 기존 Engineering 494건은 그대로 통과했다.

### 들어간 것

- `company/product/lead.py` — 상시 Agent **하나** (`ProductGTMLead`)
  `discover()` / `validate()` / `decide()` / `record_decision()` / `specify()`
- `company/product/skills.py` — `ResearchSkill` 8개 + `SourceProvider` 경계
  (문제·타깃·시장·경쟁·대안·고객근거·가격·유통)
- `company/product/proposals.py` — 고객 연락 / 게시 / 지출은 **제안까지만**
- `company/evidence.py` — 근거 충분성 규칙 (`MODEL_ORIGINS`, `is_supported`)
- `company/contracts/claim.py` — Claim 기록 (claim / evidence / source /
  confidence / assumption / stance)
- `company/gates.py` — 네 번째 검사(근거 충분성) + 빈 목록 검사
- 계약 확장: `OpportunityBrief` v2, `ValidationReport` v2, `ProductSpec` v2
  (새 칸은 전부 선택 필드 또는 Claim 구조화)

### 확인된 것

- Founder Goal -> OpportunityBrief -> `VALIDATION` 전이
- 근거 없는 결과(관측 0건 / 출처가 모델 / confidence 만 0.99)는 게이트에서 막힌다
- `CONTINUE` -> ProductSpec -> `PRODUCT_READY`
- `MORE_RESEARCH` -> 전이 없음, `VALIDATION` 유지
- `PIVOT` -> DecisionRecord 필요, BUILD 경로 차단, `DISCOVERY` 로만 복귀
- `KILL` -> `KILLED` 종료, 어디로도 못 나간다
- `acceptance_criteria` 가 빈 ProductSpec 은 `PRODUCT_READY` 를 열지 못한다
- 반박하는 관측이 보고서에 그대로 남는다
- 고객 연락 / 게시 / 지출은 제안만 생기고 `approvals` 는 비어 있다

### 들어가지 않은 것 (의도)

Design 부서(C4), 실제 AI 호출(C5), Metrics(C6), Company Evolution(C7),
Company Memory, Dashboard, 새 Agent framework.
외부 정보는 `SourceProvider` 인터페이스까지만 있고 실제 조사 도구는 없다.

---

## C4 — Design Harness · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      703 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 Design 신규 테스트 67건 (`tests/test_company_design.py`).
C1 67건 · C2 26건 · C3 49건 · 기존 Engineering 494건은 그대로 통과했다.

### 들어간 것

- `company/design/lead.py` — 상시 Agent **하나** (`DesignLead`)
  `draft()` / `review()` / `design()` / `feedback()` / `trace()`
- `company/design/skills.py` — UX Flow · UI Composition · Design System ·
  Visual Design · Responsive · Accessibility · Motion (Agent 가 아니라 함수)
- `company/design/quality.py` — UX 축 / Visual 축 판정 (구조 기반, 자기평가 없음)
- `company/design/review.py` — 네 관점 리뷰 (ux / visual / consistency / accessibility)
- `company/design/references.py` — 레퍼런스를 원칙으로 옮긴다. 이름은 남기지 않는다
- `company/contracts/design.py` v2 — Flow / Screen / Component / Interaction
  레코드 + 토큰 + Visual Direction (전부 선택 필드로 얹음)
- `company/contracts/feedback.py` — `DesignFeedback` (8번째 artifact type)
- `company/gates.py` — 다섯 번째 축(QUALITY). `DESIGN_READY` 는 ProductSpec 도 요구
- `company/contracts/base.py` — `Field(keys=...)` (dict 필수 칸)

### 확인된 것

- ProductSpec -> DesignSpec, 두 축 모두 통과 -> `DESIGN_READY`
- MVP Feature -> Flow -> Screen -> Component -> Interaction 사슬이 끊기지 않음
- Feature 누락 / User Flow 누락 / loading·empty·error 누락 /
  Visual Direction 누락 / Design Token 누락 -> 각각 FAIL
- UX 만 실패해도, Visual 만 실패해도 `DESIGN_READY` 차단 (state 는 DESIGNING 유지)
- Design 은 ProductSpec 을 쓰지 않는다 (구문 트리로 확인). 문제는 `DesignFeedback` 으로
- 레퍼런스 이름이 디자인 산출물에 남지 않는다
- 리뷰에서 지적이 남으면 DesignSpec 을 저장하지 않는다
- C2 Adapter 가 진짜 ProductSpec + DesignSpec 을 받아 `BUILD_READY` 까지 간다

### 들어가지 않은 것 (의도)

Figma 자동화 / MCP, 이미지 생성 파이프라인, 브랜드 생성, 3D·영상,
Production Frontend, 별도 Design Backend, Design Self-Evolution,
다수의 Design Subagent. 픽셀 단위 산출물도 이 단계의 조건이 아니다.

---

## C5 — End-to-End Validation · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      749 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 E2E 신규 테스트 46건 (`tests/test_company_e2e.py`).
C1 67건 · C2 26건 · C3 49건 · C4 67건 · 기존 Engineering 494건은 그대로 통과했다.

**기능을 더하지 않았다.** 부서 사이에서 실제로 넘어가는지만 확인했다.

### 들어간 것

- `tests/test_company_e2e.py` — Positive / Negative / 격리 / 일관성 / 관찰
- `company/run_report.py` — 이미 기록된 것을 읽어 정리한다. **쓰는 함수가 없다**

### Positive (대역 없이 진짜로)

```
Founder Goal -> OpportunityBrief -> ValidationReport -> ProductSpec
             -> DesignSpec -> Engineering Adapter -> Engineering Harness
             -> EngineeringResult -> BUILD_READY
```

작은 Fixture Project 하나("저장한 링크를 다시 찾지 못한다")로 8개 상태를
순서대로 지난다. 엔지니어링은 통제된 Runner 가 아니라 실제 하네스를
`goal -> plan -> test -> review -> complete` 로 끝까지 민다.

확인된 것: 상태 순서 · Artifact 5종 DB 저장 · 모든 Artifact 의 `project_id` ·
ProductSpec -> DesignSpec 추적(누락 0) · DesignSpec -> Engineering 입력 전달 ·
EngineeringResult -> Company 연결 · 모든 게이트 통과.

### Negative

| 실패 지점 | 확인 |
|---|---|
| Validation FAIL | `PRODUCT_READY` 차단, Design 시작 불가, Engineering 시작 불가, 기록 남음 |
| Design Gate FAIL | `DESIGN_READY` 차단, `BUILDING` 도달 불가, ProductSpec 무변경, 고치면 이어짐 |
| Engineering FAIL | EngineeringResult 없음, `BUILD_READY` 차단, 실패가 run id 와 함께 기록, 끝내면 이어짐 |

세 경우 모두 **다음 부서가 실행되지 않는다.**

### DB 일관성

막힌 전이는 `project_transitions` 에 줄을 남기지 않고 `gate_results` 에는
남긴다. 전이 사슬이 끊기지 않고, 마지막 줄이 현재 상태와 일치한다.
거부된 Artifact 는 행을 남기지 않는다. 하네스 DB 에 Company 표는 생기지 않는다.

### 프로젝트 격리

한 DB 에 두 프로젝트를 두고 확인: Artifact `project_id` · 한쪽 전진이 다른 쪽
상태를 건드리지 않음 · 부서 실행 기록 · 엔지니어링 run id · 게이트 이력 모두
프로젝트 범위를 벗어나지 않는다.

### Run 관찰

새 표를 만들지 않았다. 필요한 것이 이미 전부 기록돼 있다.

| 지표 | 출처 |
|---|---|
| stage duration | `project_transitions.created_at` 간격 |
| gate result | `gate_results.ok` / `reasons` |
| retry count | 같은 목표 상태에서 막힌 횟수 |
| artifact count | `artifacts` |
| failure point | 마지막으로 막힌 게이트 또는 실패한 부서 실행 |

`run_report.build()` 는 읽기만 한다 — 같은 사실을 두 곳에 적으면 언젠가
어긋나고, 그때 어느 쪽이 맞는지 알 수 없게 된다.

### 들어가지 않은 것 (의도)

Metrics 계산, Decision 자동화, 실제 production release, 분석 시스템,
실제 AI 호출, Company Evolution.

---

## C6 — Metrics + Decision Loop · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      795 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 Metrics 신규 테스트 45건 (`tests/test_company_metrics.py`).
C1 40건 · C2 26건 · C3 50건 · C4 67건 · C5 46건 · 기존 Engineering 494건은
그대로 통과했다.

### 들어간 것

- `company/metrics/decision.py` — 측정 -> 판정. **숫자가 하나도 없다**
  (구문 트리 검사로 고정)
- `company/contracts/criterion.py` — `SuccessCriterion`
  (metric / direction / target / window / role)
- `company/contracts/product.py` v3 — `success_metrics` 가 문자열에서 기준 기록으로
- `company/contracts/metrics.py` v2 — `source` 필수, 값은 숫자만, `CORE_METRICS` 6종
- `company/contracts/decision.py` v2 — `metrics_ref` / `next_hypothesis`
- `company/gates.py` — QUALITY 를 (출발, 목표) 쌍으로, `APPROVAL_REQUIRED` 추가
- `company/product/lead.py` — `measure()` / `assess()` / `record_metric_decision()`
- `company/product/proposals.py` — release / scale / pivot / kill 제안 종류
- `company/contracts/base.py` — `Field(value_type=...)` (dict 값 타입)

### 확인된 것

- 낮은 supporting 지표 -> ITERATE / 무너진 core -> PIVOT /
  전부 충족 -> SCALE / 선언된 중단 조건 -> KILL
- **같은 숫자라도 제품이 선언한 기준에 따라 판정이 달라진다**
- 핵심 6지표 외 custom metric 도 같은 방식으로 동작한다
- 기준이 없거나 지표가 빠지면 판정하지 않는다 (`UndecidableError`)
- 숫자와 다른 결정을 적으면 게이트가 막는다
- `metrics_ref` / `next_hypothesis` / 비-모델 `source` 가 없으면 막힌다
- SCALE / PIVOT / KILL / 출시는 사람 승인 없이 넘어가지 않는다.
  다른 사안·다른 프로젝트의 승인은 그 문을 열지 못한다
- ITERATE 는 승인을 요구하지 않고 제안도 만들지 않는다
- 검증 단계(C3)의 PIVOT / KILL 은 측정 없이도 그대로 동작한다

### 들어가지 않은 것 (의도)

실제 production release, 광고비 지출, 고객 메시지 발송, Scale 투자 실행 —
전부 제안까지만 만들고 멈춘다. 실제 AI 호출과 Company Evolution 도 없다.

---

## C6.5 — Operational Readiness · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      832 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 운영 준비 신규 테스트 37건 (`tests/test_company_ops.py`).
C1~C6 795건은 그대로 통과했다. **기능을 더하지 않았다.**

### 실측으로 확인한 것

| 확인 | 결과 |
|---|---|
| `_workspace/company.db` 가 git 에서 무시되는가 | 그렇다 (`_workspace/*`) |
| 추적되는 상태 DB 가 하네스 지문에 섞이는가 | **그렇다.** 한 줄 쓰면 지문이 바뀌고, 지워도 돌아오지 않는다 |
| 빈 프로젝트에서 하네스 기본 build 명령 | **exit 0 — 거짓 통과** |
| 빈 프로젝트에서 하네스 기본 test/regression | exit 1 — 영원히 막힘 |
| Company DB 에 절대 경로가 저장되는가 | 아니다 (전 표 스캔) |

### 고친 것

- **영속성**: DB 는 계속 git 밖에 두고 `company/snapshot.py` 로 텍스트 스냅샷
  내보내기/복원. 바이너리를 추적하면 쓸 때마다 엔지니어링 지문이 무효가 된다
- **엔지니어링 런타임**: `HarnessRunner` 가 `Verification` 없이 만들어지지
  않는다. 빌드 없는 프로젝트는 `NO_BUILD_STEP` 을 명시적으로 쓴다
- **출시 기준**: `RELEASE_READY -> LAUNCHED` 에 SuccessCriterion 최소 1개 요구.
  만드는 것까지는 기준 없이도 된다
- **승인 사안 SSOT**: `company/approvals.py` 한 곳
- **이식성**: `db.db_path()` 가 문자열 루트도 받는다 (다른 프로세스에서 깨졌다)
- **텔레메트리**: `run_report` 에 approvals / external_runs / decisions 추가

### 고치지 않은 것 (근거 있음)

- `harness/fingerprint.py` 의 `EXCLUDED_PREFIXES` — Trusted Core 라 직접 고치지
  않는다. Patch Proposal 로 `company/ARCHITECTURE.md` §11-5 에 남겼다
- `harness/db.py` 의 `DEFAULT_BUILD_COMMAND` — 하네스 자기 저장소에서는 맞는
  값이다. Company 쪽에서 넘어가지 않게 막는 것으로 충분하다
- `sample_size` 기반 통계 임계값, Human metric override — 실제 운영 사례가
  생기기 전에는 만들지 않는다

### Dry Run

작은 합성 프로젝트("개인 할 일 서비스") 하나를 Founder Goal 부터
`RELEASE_READY` 까지 밀고, `LAUNCHED` 직전 **사람 승인 대기**에서 멈춘다.
실제 배포는 하지 않았다.

---

## C6.6 — Design Reference & Quality Integration · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      881 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 레퍼런스 신규 테스트 49건 (`tests/test_company_reference.py`).
C1~C6.5 832건은 그대로 통과했다.

### 들어간 것

- `company/design/router.py` — 작업 종류로 참고처를 고르고 예산을 건다
- `company/design/sources.py` — Provider 인터페이스 · 역할 분리 ·
  `UnavailableProvider`(연결 없음을 명시)
- `company/contracts/reference.py` — `ReferenceDigest` 기록
- `company/design/rules.py` — 내부 규칙 (접근성 7관점 · 플랫폼)
- `company/design/implementation.py` — Design Component -> shadcn primitive
- `company/design/review.py` — 다섯째 축 (Reference Review)
- `company/design/quality.py` — success 상태 · 레이아웃 위계 추가
- `company/contracts/design.py` v3 — `reference_digests` · 컴포넌트 `primitive`

### 확인된 것

- PRODUCT_UI -> Mobbin / LANDING_PAGE -> Landbook / DESIGN_SYSTEM -> 외부 없음
- 외부 참고처 3곳 요청 -> 차단 · 레퍼런스 4건 이상 -> 3건으로 잘림
- 원문(`RAW_BODY_MARKER`)이 digest·라우팅 결과·DesignSpec 어디에도 남지 않는다
- provenance(source·url)는 남는다
- 충돌하는 레퍼런스 -> Reference Review FAIL
- 베끼지 않을 것을 적지 않은 레퍼런스 -> FAIL
- 제품과 이어지지 않은 레퍼런스 -> FAIL
- 레퍼런스가 기존 Visual Direction 을 덮지 않는다
- shadcn 매핑이 디자인 토큰을 건드리지 않는다
- 구현 후보가 엔지니어링 task 로 전달된다

### 외부 연결 (PENDING)

Mobbin / Landbook / Figma 는 이 환경에 연결이 없다. Provider 인터페이스와
라우팅은 완성돼 있고, 실제 연결은 사람이 MCP 를 설정해야 한다.
Architecture PASS · Provider Adapter PASS · Actual External Connection PENDING.

---

## C6.7 — Free Design Stack Live Integration · PASS

검증 시각 기준 실행 결과 (Windows 11 / Python 3.10.11 / `PYTHONUTF8` 미설정):

```
python -m unittest discover -s tests -q      925 tests OK  (failures 0 / errors 0 / skip 0)
python evolution/hardening/verify.py         VERIFIED 41/41
```

이 중 무료 Stack 신규 테스트 44건 (`tests/test_company_freestack.py`).
C1~C6.6 881건은 그대로 통과했다. **필요한 유료 도구 0개.**

### 들어간 것

- `company/design/sources.py` — 무료 Stack 역할 고정 + 가용 상태 4종 +
  `ManualReferenceProvider`
- `company/design/router.py` — 작업 종류 7종 + 모션 예산
- `company/design/motion.py` — 목적 4종 · `NO_MOTION_REFERENCE` ·
  Anime.js 힌트 · reduced-motion 대안
- `company/design/mcp.py` — `.mcp.json` **읽기 전용** 상태 확인
- `company/contracts/reference.py` — 모션 칸 3개 (선택)
- `company/design/implementation.py` — `NO_DIRECT_PRIMITIVE`

### 실제로 가져온 레퍼런스 (2026-08)

공개 페이지에서 실제로 읽어 digest 로 넣은 것:

- **SaaSUI** — 접히는 사이드바 + 상단바 전역 맥락 / 빈 상태는 안내하는 자리
- **Lapa Ninja** — 첫 화면 헤드라인·서브·CTA / 점진적 정보 공개
- **Codrops** — stagger reveal (0.02~0.3s 간격)
- **UIguana** — 인터페이스만 준비. 이번에는 실제 레퍼런스를 넣지 않았다
  (합성 E2E 가 웹 SaaS 라 라우팅되지 않았다)

### 확인된 것

- 모바일/웹 제품, 랜딩, 크리에이티브, 모션, 디자인 시스템이 각각 다른 곳으로
  라우팅된다. 제품 화면에 랜딩·모션 참고가 자동으로 붙지 않는다
- 라우팅된 곳만 열린다 (모든 Source 동시 호출 없음)
- 모션 참고는 2건, 일반 참고는 3건, 외부 참고처는 2곳에서 잘린다
- 목적 없는 모션은 `NO_MOTION_REFERENCE`
- Anime.js 힌트를 지워도 모션 의도와 패턴은 남는다
- 알맞은 primitive 가 없으면 `NO_DIRECT_PRIMITIVE`
- shadcn 매핑이 우리 토큰을 바꾸지 않는다
- 외부가 **전부** 막혀도 DesignSpec 이 나오고 엔지니어링까지 간다
- `NO_RESULTS` 와 `UNAVAILABLE` 을 구분한다

### MCP 연결 상태 (사람이 설정 완료)

`.mcp.json` 은 헌법 파일이라 에이전트가 쓸 수 없다 (Guard 가 막는다).
사람이 shadcn MCP 를 설정했고, 그 뒤 실제 호출로 확인했다.

| 서버 | CONFIGURED | SMOKE_TESTED | 비고 |
|---|---|---|---|
| shadcn | O | **O** | 실제 호출 성공 |
| figma | X | X | OPTIONAL_UNAVAILABLE. 없어도 파이프라인이 돈다 |

**shadcn smoke test 실측** (`npx shadcn@latest mcp`, JSON-RPC 직접 호출):

```
initialize          -> serverInfo {name: shadcn, version: 1.0.0}
tools/list          -> 7개 (search / list / view / examples / add / audit)
search "button"     -> @shadcn 레지스트리에서 33건
list ui 항목        -> 61건
```

매핑 검증: `implementation.PRIMITIVES` 의 **12개 모두** 실제 레지스트리에
존재한다 (button · input · card · dialog · sheet · tabs · select · alert ·
skeleton · navigation-menu). 없는 것을 가리키는 매핑은 하나도 없다.

주의: Claude Code 세션의 도구 목록에는 아직 `mcp__shadcn__*` 이 올라오지
않았다. 세션 시작 뒤에 설정된 MCP 는 **세션을 다시 시작해야** 도구로 잡힌다.
서버 자체는 위와 같이 동작한다.

주의: `npx shadcn` 을 저장소 루트에서 처음 돌리면 `package.json` /
`node_modules/` 가 생길 수 있다. 이 저장소는 "외부 의존성 0" 이 감사 대상이라
(`test_no_requirements_file_crept_in`) 생기면 지워야 한다. 지운 뒤에도 MCP
서버는 정상 동작한다 (확인함).
