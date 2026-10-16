# Company Architecture

이 문서는 Company 레이어의 **source of truth** 다. 이후 Stage 는 여기서 확정된
원칙을 따른다. 원칙이 바뀌면 코드보다 이 문서를 먼저 고친다.

Stage C6.7 시점 기준. 아직 없는 것(실제 AI 호출, Company Evolution)은 여기
적지 않는다 — 적는 순간 없는 것을 있다고 말하게 된다.

---

## 1. Company State Machine

프로젝트는 아래 상태 중 하나에 있고, 정의된 길로만 움직인다. 임의 상태
건너뛰기는 차단된다.

```
        ┌───────────────┐   `MORE_RESEARCH` 판정이면 다시 조사하러 돌아간다
        ▼               │   (ACP-0026). 게이트가 그 판정을 확인한다.
IDEA ─▶ DISCOVERY ─▶ VALIDATION ─┬─▶ PRODUCT_READY ─▶ DESIGNING ─▶ DESIGN_READY
                                 │                                      │
                                 ├─▶ PIVOT ─▶ DISCOVERY                 ▼
                                 └─▶ KILLED (종료)                   BUILDING
                                                                        │
LAUNCHED ◀─ RELEASE_READY ◀─ BUILD_READY ◀──────────────────────────────┘
   │
   ▼
MEASURING ─┬─▶ ITERATING ─▶ PRODUCT_READY
           ├─▶ PIVOT ─▶ DISCOVERY
           ├─▶ SCALE ─▶ MEASURING
           └─▶ KILLED (종료)
```

- 정의: `company/state.py` 의 `ALLOWED`.
- `KILLED` 는 유일한 종료 상태다. 되살리려면 새 프로젝트를 만든다.
- `PIVOT ─▶ DISCOVERY`, `SCALE ─▶ MEASURING` 두 줄은 요구 명세에 없었고
  이 레이어가 정했다. 피벗과 스케일이 막다른 길이 되지 않게 하는 최소한이다.
- 상태 변경은 `Orchestrator.transition()` 하나로만 일어난다.

## 2. 책임 경계 — Product+GTM / Design / Engineering

부서는 **Artifact 를 만들어 넣을 뿐 상태를 바꾸지 못한다.** 상태를 바꾸는
권한은 Orchestrator 에만 있다. 만드는 쪽이 스스로 다음 단계로 넘어갈 수 있으면
게이트는 자기 서명이 된다.

| 부서 | 담당 | 산출 Artifact |
|---|---|---|
| **Product + GTM** | 문제 정의, 가설, 검증, 제품 명세, 시장 진입 | `OpportunityBrief` `ValidationReport` `ProductSpec` `DecisionRecord` |
| **Design** | UX 구조 + Visual 언어. 두 축을 모두 책임진다 | `DesignSpec` `DesignFeedback` |
| **Engineering** | 구현과 검증 결과 | `EngineeringResult` |
| **(측정)** | 출시 후 관측값 | `MetricsSnapshot` |

- 부서는 서로를 직접 호출하지 않는다. 주고받는 것은 저장된 Artifact 뿐이다.
- 부서 실행 기록은 `department_runs` 에 남는다.
- 상시로 서 있는 것은 부서마다 **담당 하나**다. 전문 기능(시장조사·경쟁분석·
  고객조사·가격·유통)은 Agent 를 늘리지 않고 **Skill** 로 붙였다 뗀다.
  Product + GTM Lead 가 그 첫 사례다 (Stage C3).
- 외부 정보가 필요한 기능은 인터페이스(`SourceProvider`)로 경계를 긋는다.
  테스트는 결정적인 fixture 를 넣는다 — 조사 결과가 실행할 때마다 달라지면
  게이트 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.
- 부서는 다른 부서의 산출물을 **고치지 않는다.** 문제가 보이면 되돌려 보낸다
  (Design -> Product 는 `DesignFeedback`). 고칠 수 있으면 두 판단의 경계가
  사라지고, 나중에 누가 무엇을 정했는지 알 수 없게 된다.

### Product + GTM Lead 계약 (Stage C3)

```
Founder Goal ─discover()─▶ OpportunityBrief
             ─validate()─▶ ValidationReport
             ─decide()───▶ CONTINUE | MORE_RESEARCH | PIVOT | KILL
             ─specify()──▶ ProductSpec
```

| 판정 | 다음 |
|---|---|
| `CONTINUE` | `specify()` 로 ProductSpec → `PRODUCT_READY` |
| `MORE_RESEARCH` | `record_decision()` 후 `DISCOVERY` 로 되돌아가 다시 조사한다 (ACP-0026). 판정 자체는 상태를 옮기지 않는다 — 되돌아가는 것은 전이이고, 게이트가 그 판정을 확인한다 |
| `PIVOT` | `record_decision()` 후 `PIVOT` → 다시 `DISCOVERY` |
| `KILL` | `record_decision()` 후 `KILLED` (종료) |

- 상시 Agent 는 `ProductGTMLead` **하나**. 문제 발견·타깃·시장·경쟁·대안·
  고객 근거·가격·유통 여덟 가지는 `skills.ResearchSkill` 로 붙는다.
- `verdict` 는 **관측의 무게**로 정해진다. 뒷받침되는 Claim 과 반박하는
  Claim 의 수를 비교하고, `confidence` 는 들어가지 않는다.
- `decide()` 는 **저장된 ValidationReport 만** 본다. 같은 보고서면 몇 번을
  불러도 같은 답이 나온다.
- 관측이 없으면 Skill 은 출처가 `assumption` 인 Claim 을 남긴다. 지어내지
  않는다. 그 Claim 은 게이트를 열지 못한다.
- Lead 도 **상태를 바꾸지 않는다.** Artifact 를 만들고 무엇을 해야 하는지
  알려줄 뿐이다.

## 3. Artifact Contract

모든 Artifact 는 공통 필드를 갖는다.

```
artifact_id      전역 식별자
project_id       어느 프로젝트의 산출물인가
schema_version   이 타입의 스키마 판번호
artifact_type    타입 이름 (레지스트리 키)
created_at       생성 시각 (UTC ISO-8601)
```

| 타입 | 본문 필드 |
|---|---|
| `OpportunityBrief` | problem, segment, hypotheses(Claim[]), sources, *target_user*, *alternatives* |
| `ValidationReport` | hypothesis, method, evidence(Claim[]), **verdict** (validated / invalidated / inconclusive) |
| `ProductSpec` | problem, scope, acceptance_criteria, non_goals, *target_user*, *value_proposition*, *success_metrics*(SuccessCriterion[]), *gtm_plan* |
| `DesignSpec` | flows, screens, constraints, *user_flows*, *screen_specs*, *components*, *interactions*, *responsive_rules*, *accessibility_rules*, *design_tokens*, *states*, *visual_direction* |
| `EngineeringResult` | goal_ref, tasks_completed, tests_passed, fingerprint |
| `MetricsSnapshot` | window, metrics(숫자만), sample_size, **source** |
| `DecisionRecord` | question, **decision** (proceed / iterate / pivot / scale / kill), rationale, evidence, *metrics_ref*, *next_hypothesis* |
| `DesignFeedback` | design_issue, reason, affected_requirement, suggested_change, **severity** |

*기울임*은 선택 필드다. 나중에 붙은 칸이 예전 기록을 막지 않게 한다.

### Claim 기록 (Stage C3)

주장을 담는 자리는 한 줄 문자열이 아니라 다섯 칸이다. 붙어 있으면 근거가
없다는 사실이 드러나지 않는다.

```
claim        무엇을 주장하는가
evidence     그렇게 말하는 근거 (관측된 것)
source       그 근거가 어디서 왔는가
confidence   얼마나 확신하는가 (기록만 된다)
assumption   근거가 메우지 못한 자리에 무엇을 가정했는가
stance       가설을 뒷받침하는가 반박하는가
```

**반박하는 관측도 지우지 않고 남긴다.** 지우면 왜 그런 판정이 나왔는지
되짚을 수 없다.

### 어느 가설을 향하는 관측인가 (G1)

```
hypothesis_ref   이 관측이 향하는 가설. 비면 지금 판정 중인 가설을 향한다
```

`sources.json` 의 관측마다 선택으로 적는다. 적지 않으면 예전 그대로다.

**왜 생겼나 — G0 실측 F-02.** `pricing` 에 정직한 관측 3건(전부 반박)을 넣자
판정이 `validated` 에서 `invalidated` 로 뒤집혔다. 그 관측들은 **지불 의사**에
대한 것이고 판정 중인 가설은 "집중 세션 웹앱을 만든다" 였다. `_weigh()` 가 모든
topic 의 Claim 을 한 통에 넣고 세었기 때문이다. **성실하게 조사할수록(반박 관측을
정직하게 남길수록) 판정이 나빠지는 역인센티브**였다.

- 빠지는 것은 **집계에서**뿐이다. 그 Claim 은 `evidence` 에 그대로 남는다.
- 비교는 `NFC` 정규화 + 공백 제거 뒤에 한다. 한글은 조합형과 완성형이 바이트로
  다르고, 어긋난 ref 는 **언제나 근거를 버리는 쪽**이라 조용히 판정이 좋아진다.
- 문자열이 아닌 값은 거부한다 (`stance` 와 같은 규칙).
- 어느 가설로 몇 건이 빠졌는지 `department_runs` 에 남는다 — 건수만 남기면
  오타와 진짜 다른 물음을 구분할 수 없다.
- **적지 않으면 F-02 는 그대로 재발한다.** 기본값은 "지금 가설을 향한다" 이고,
  그것이 예전 기록을 살리는 유일한 길이었다. 관측 파일이 귀속을 밝히는 것이
  이 장치가 작동하는 조건이다.

- 정의: `company/contracts/`. 값이 정해진 자리는 열거형으로 막는다 — 자유
  문자열이면 오타가 그대로 판정 근거가 된다.
- 검증은 **저장할 때와 게이트에서 읽을 때 두 번** 한다. 게이트는 저장소를
  신뢰하지 않는다.
- 스키마를 바꾸면 `schema_version` 을 올린다. 예전 판 기록은 게이트에서 걸린다.

## 4. Company Orchestrator

**AI Agent 가 아니라 deterministic control plane 이다.** 같은 DB 상태에서는
언제 몇 번을 돌려도 같은 결론이 나온다.

담당:

```
프로젝트 생성 · 현재 state 조회 · Artifact 저장/조회
필수 Artifact 확인 · Gate 실행 · State transition · Transition history 기록
```

담당하지 않음: 시장 조사, 디자인, 코드 작성, 판단, AI 호출.

- 상태를 바꾸는 유일한 경로는 `transition()` 이고, 게이트를 먼저 돌린다.
  게이트를 건너뛰는 우회로는 두지 않는다 — 하나라도 있으면 게이트는
  권고사항이 된다.
- 통과와 실패 **둘 다** `gate_results` 에 기록된다. 무엇이 막혔는지가
  통과보다 중요하다.

## 5. Human Approval 원칙

- 승인은 `approvals` 표에 **사람이 결정한 것만** 들어온다. Orchestrator 는
  스스로 승인하지 않는다.
- 되돌리거나 접는 전이(`PIVOT`, `KILLED`)는 `DecisionRecord` 를 요구한다.
  근거 없는 중단은 기록이 아니다.
- 사람이 내린 전이는 `project_transitions.actor = "human"` 으로 남는다.
- 사람 승인은 게이트를 **대체하지 않는다.** 게이트의 마지막 축이다.
  아래 전이는 승인 없이 넘어가지 않는다 (`gates.APPROVAL_REQUIRED`).

  | 전이 | 사안 |
  |---|---|
  | `RELEASE_READY -> LAUNCHED` | production release |
  | `MEASURING -> SCALE` | scale investment |
  | `MEASURING -> PIVOT` | major pivot |
  | `MEASURING -> KILLED` | shut down |

  승인은 `approvals` 표에 **사람이 남긴 것만** 인정한다. 다른 사안이나 다른
  프로젝트의 승인은 그 문을 열지 못한다.
- 실제 고객에게 연락하거나, 밖에 게시하거나, 돈을 쓰는 일은 **자동 실행하지
  않는다.** 부서는 `department_runs(status="proposal")` 로 제안만 남긴다
  (`company/product/proposals.py`). 실행 함수 자체가 없다 — 없으면 실수로도
  실행되지 않는다.

## 6. Evaluation Gate 원칙

게이트가 보는 것은 **일곱**이다. (`company/gates.py::_judge` 가 이 순서로 본다.)

1. 지금 상태에서 그 상태로 가는 길이 있는가
2. 그 상태가 요구하는 Artifact 가 존재하는가 (`REQUIRED`)
3. 그 Artifact 들이 계약을 지키는가 (**모양**)
4. 적힌 근거가 실제로 뒷받침되는가 (**내용**, Stage C3 — `SUFFICIENCY` / `NON_EMPTY`)
5. 그 전이 고유의 품질 기준을 넘는가 (**부서 기준**, Stage C4 — `QUALITY`)
6. 그 결과가 **현재 명세에서 나온 것인가** (**신선도**, `FRESHNESS` — §6-2)
7. 사람 승인이 필요한 전이면 승인이 있는가 (Stage C6 — `APPROVAL_REQUIRED`, §5)

넷째 규칙 — 주장이 뒷받침된다는 것은 둘 다 참일 때다.

- `evidence` 에 빈 문자열이 아닌 항목이 하나 이상 있다
- `source` 가 모델 자신이 아니다 (`company/evidence.py::MODEL_ORIGINS`)

보지 않는 것:

- **Agent 의 자기평가.** 만든 쪽이 "잘 됐다"고 말하는 것은 근거가 아니다.
- **LLM confidence.** 숫자가 붙어도 자기 서명인 것은 같다. `confidence` 는
  기록되지만 판정에 들어가지 않는다.
- **`assumption` 을 적었다는 사실.** 정직한 것이지 근거가 생긴 것은 아니다.

다섯째 규칙은 상태마다 다르다. 판정 코드는 그 부서 쪽에 두고 게이트는 부르기만
한다 — 게이트가 부서마다의 기준을 다 알고 있으면 부서가 늘 때마다 게이트가 커진다.

판정은 저장소에 실제로 존재하는 것만 근거로 한다. `evaluate()` 는 부작용이
없고, 기록과 상태 변경은 `transition()` 에서만 일어난다.

여섯째(신선도)와 일곱째(승인)는 `(출발 상태, 목표 상태)` 로 키잉된다. 같은 목표
상태라도 어디서 왔느냐에 따라 걸리는 검사가 다르다.

## 6-1. Design Gate — 두 축 (Stage C4)

`DESIGN_READY` 는 **UX 축과 Visual 축을 둘 다** 넘어야 한다. 기능이 다 놓여
있어도 쓰기 불편하면 UX 가 실패한 것이고, 흐름이 완벽해도 화면마다 스타일이
다르면 Visual 이 실패한 것이다. 둘은 서로를 메우지 못한다.

| 축 | 보는 것 |
|---|---|
| **UX** | 모든 MVP Feature 가 흐름에 연결됨 · User Flow 존재 · Happy Path 존재 · Screen 존재 · 흐름이 가리키는 화면이 실재 · loading / empty / error 상태 커버 · Responsive 규칙 · Accessibility 규칙 |
| **Visual** | Design Token 5묶음(color/typography/spacing/radius/elevation) · Typography 위계 3단계+ · Color 3개+ · Spacing 3단계+ · 컴포넌트 카탈로그 · 화면이 카탈로그 밖 컴포넌트를 쓰지 않음 · 컴포넌트가 토큰 밖 값을 쓰지 않음 · 여러 화면에서 재사용 · 화면마다 주 행동 1개 · Visual Direction 13칸 |

**"예쁘다" 를 묻지 않는다.** 물어볼 상대도 없고, 물어봤자 답은 자기평가다.
대신 셀 수 있는 것만 센다.

    "Typography 가 아름다운가"          -> 물어볼 수 없다
    "Typography 위계가 3단계 이상인가"    -> 셀 수 있다

이것이 좋은 디자인을 보장하지는 않는다. 다만 **나쁜 디자인이 조용히 통과하는
것**은 막는다. 그것이 게이트가 할 수 있는 일의 전부다.

### Design Review (게이트 앞)

생성 다음에 독립된 통과를 한 번 둔다. 만드는 눈과 보는 눈은 다르다.
Reviewer Agent 를 따로 세우지 않고 Design Lead 가 **네 관점**으로 나눠 본다:
`ux` / `visual` / `consistency` / `accessibility`. 지적이 남으면 저장하지
않는다 — 저장소에 있는 것과 통과한 것이 달라지면 안 된다.

## 6-2. 신선도 — 결과가 **어느 명세의** 결과인가 (`company/freshness.py`)

Artifact 가 **있는가**만 보면, 명세가 개정된 뒤에도 개정 전 결과 하나로 상태가
유지된다. Project #3 에서 실제로 일어난 일이다: `EngineeringResult` 는
`ProductSpec-8453adfa6923 + DesignSpec-4c06bf1ec644` 에서 나왔는데 명세는 그 뒤
개정됐고, 프로젝트는 `RELEASE_READY` 를 유지했다. 그대로 출시하면 개정된 명세는
아무도 만들지 않은 채로 나간다.

판정 근거는 세 겹이고, 앞의 것이 있으면 그것만 본다.

| 근거 | 무엇 |
|---|---|
| `source_artifacts` | 결과가 스스로 밝힌 출처 명세 id. 가장 정확하다 |
| `request_ref` | 출처 명세들의 지문. 현재 명세로 다시 계산해 대조한다 |
| 적재 기록 | 둘 다 없는 예전 결과는 `department_runs` 의 submitted 행 note 첫 토큰 `request=<12자리>` 로 되짚는다 |

셋 다 없으면 **통과시키지 않는다.** 출처를 알 수 없는 결과를 통과시키면 이
검사는 있으나 마나다. 풀리는 길은 하나 — 현재 명세로 다시 적재(submit)하고 다시
collect 한다. 상태를 되돌리는 경로는 만들지 않았다.

요청 지문 계산은 `freshness.request_fingerprint()` 한 곳에 있고 적재하는
쪽(Adapter)이 그것을 가져다 쓴다. 계산이 두 곳에 있으면 언젠가 어긋나서 낡은
결과가 통과하거나 신선한 결과가 막힌다.

걸리는 전이는 셋이다 — `BUILDING → BUILD_READY`, `BUILD_READY → RELEASE_READY`,
`RELEASE_READY → LAUNCHED`. 처음에는 뒤의 둘뿐이었다("만드는 것까지는 낡은
명세로도 된다"). 그러나 §6-3 의 재평가가 같은 표를 읽으면서 **결과가 태어나는
자리에 규칙이 없으면 그 자리가 스스로를 건강하다고 보고한다**는 것이 드러나
`BUILDING → BUILD_READY` 를 더했다.

## 6-3. 라벨은 전이 시점의 사실이다 — 점유 상태 재평가

게이트는 `transition()` 시점에만 소비된다. 그 뒤 명세가 개정되면 라벨은
그대로인데 진입 조건은 더 이상 만족되지 않는다. 다음 게이트가 전진을 막긴 하지만
**라벨을 읽는 사람은 그 사실을 알 방법이 없었다.**

`gates.revalidate(conn, project_id)` 가 그 물음에 답한다.

- 전이 허용 검사(`state.check`)만 빼고 판정 본문(`_judge`)을 `evaluate()` 와
  **공유한다.** 규칙을 복제하면 두 판정이 언젠가 어긋난다.
- `(출발, 목표)` 로 키잉된 검사는 `project_transitions` 에서 **지금 상태로 들어온
  마지막 전이**의 출발 상태로 찾는다. 이력이 없으면(갓 만든 IDEA) 그 검사들은
  걸리지 않는다.
- **부작용이 없다.** 아무 표에도 쓰지 않고 상태도 되돌리지 않는다. 강등 간선은
  만들지 않았다 — 개정 경로는 그대로 `ITERATING` 이다.

문구는 `company/labels.py` 한 곳에 있다. 라벨을 찍는 표면이 네 곳(`lifecycle.show`,
`run_report.report`, `cli project list`, `cli status`)이라, 각자 적으면 같은
사실이 화면마다 다른 말로 나온다.

| 함수 | 쓰이는 곳 | 만족하면 | 낡았으면 |
|---|---|---|---|
| `annotate` | 목록·보고서 한 줄 | **그 줄 그대로** (한 글자도 다르지 않다) | `(낡음)` 표시 + 이유 |
| `note` | `show` 의 자세히 보기 | "지금 다시 봐도 X" | 어긋난 이유 |
| `next_action` | `show` 의 다음 할 일 | `state.NEXT_ACTION` 그대로 | 라벨을 되살리는 방법(`freshness.REMEDY`) |

만족하면 조용한 이유는 하나다 — 경고는 드물어야 읽힌다. 낡았을 때 안내를
바꾸는 이유도 하나다 — "조건을 만족하지 않는다" 바로 아래에 "출시" 가 붙으면
화면이 스스로 모순된다. 라벨 자체는 바꾸지 않는다. 지금 상태가 무엇인지는
여전히 `projects.state` 만이 말한다.

## 7. Engineering Harness 는 Adapter 뒤에 있다

기존 Engineering Harness(`harness/`)는 **독립된 subsystem 으로 유지된다.**

```
company/  ──(Engineering Adapter)──▶  harness/
   │                                     │
_workspace/company.db            _workspace/harness.db
```

- 저장소가 다르다. 같은 SQLite 파일을 나눠 쓰면 한쪽 스키마 변경이 다른 쪽을
  깨뜨리고, 결국 두 subsystem 이 하나가 된다.
- 이음매는 **`company/adapters/engineering.py` 한 파일**이다. `company/` 안에서
  `harness` 를 import 할 수 있는 것은 그 파일뿐이고, 테스트가 강제한다.
  이음매가 여러 곳이면 경계가 아니라 습관이다.
- `harness/` 는 `company` 를 import 하지 않는다. 하네스 안에는 Company 개념
  (프로젝트·상태·Artifact)이 하나도 없다. 이것도 테스트가 강제한다.
- Trusted Core(`harness/policy.py`, `guard.py`, `gate.py`, `validate.py`,
  `fingerprint.py`, `.claude/hooks/`)와 기존 Trust Boundary 는 Company 레이어가
  건드리지 않는다.

### Engineering Adapter 계약 (Stage C2)

```
ProductSpec + DesignSpec ─build_request()─▶ EngineeringRequest
EngineeringRequest ──────Runner.submit()──▶ engineering_run_id
engineering_run_id ─────Runner.collect()──▶ RunOutcome
RunOutcome ─────────────collect()────────▶ EngineeringResult artifact
engineering_run_id ─────Runner.cancel()───▶ CancelOutcome   (자리를 넘긴다)
```

- `Runner` 는 `submit` / `collect` / `cancel` 세 가지를 요구한다. 실제 하네스를
  쓰는 것은 `HarnessRunner` 이고, 테스트는 통제된 Runner 로 갈아 끼운다.

#### 재적재는 이전 적재를 **먼저 닫는다** (Pre-G1)

`submit()` 은 새 요청을 넣기 전에 그 프로젝트의 **열려 있는 적재를 전부 닫는다.**
열려 있다는 것은 `department_runs` 에 submit 기록이 있고 결말 기록(`ok` / `cancelled`)이
없다는 뜻이다.

```
open_runs()  ─▶  Runner.cancel(run, 사유)  ─▶  submit()  ─▶  department_runs
                    goal abandoned              새 run       cancelled 한 줄
                    미완료 task BLOCKED                       (superseded_by=<새 run>)
                    실행 단위 release
```

- **닫지 못하면 열지 않는다.** `cancel` 이 실패하거나 Runner 에 `cancel` 이 없으면
  `AdapterError` 이고 새 goal 은 만들어지지 않는다. 조용히 넘어가면 닫히지 않은 실행이
  하네스의 실행 자리를 쥔 채 새 실행이 들어온다.
- **이미 `collect` 한 실행은 닫지 않는다.** 결과로 옮긴 것은 끝난 것이다.
- 취소는 실패도 완료도 아닌 **세 번째 결말**이라 `department_runs.status` 에
  `cancelled` 로 따로 적는다. 셋을 한 낱말로 적으면 "왜 이 실행이 끝났나" 에 답할 수 없다.
- Company 상태 기계는 그대로다. `submit()` 은 여전히 프로젝트 상태를 옮기지 않는다.

**왜 생겼나 — G0 파일럿 F-18.** 검증 명령 오류로 재적재했을 때 이전 하네스 goal 을
접었는데, `harness goal abandon` 은 `goals` 표만 고치고 그 goal 의 task 는 `RUNNING`
인 채로 남긴다. `governor.occupancy()` 는 RUNNING task 를 실행 자리의 바닥으로 쓰면서
goal 이 접혔는지 묻지 않으므로, 접힌 실행이 자리를 104분간 점유했고 **정상 task 세 건이
`live_units 5/4` 로 멈춰 자율 실행이 끝났다.** 하네스 쪽 근본 수정은 `harness/cli.py`
가 판정 폐포 안이라 사람 몫이고(`evolution/proposals/ACP-0020-*`), Adapter 는 자기
이음매에서 같은 사건을 닫는다.
- Adapter 는 **상태를 바꾸지 않는다.** Artifact 를 만들어 넣을 뿐이고,
  상태를 옮기는 것은 `Orchestrator.transition()` 이다.
- 번역은 결정적이다. 같은 입력이면 같은 `request_ref` 가 나오므로, 재시도가
  같은 요청의 재시도인지 기록만 보고 알 수 있다.
- **끝나지 않은 실행에는 `EngineeringResult` 가 없다.** 그 Artifact 는
  "엔지니어링이 끝났다"는 증거이고, 실패는 증거가 아니라 기록이라
  `department_runs` 에만 남는다. 그래서 Gate 에 규칙을 새로 넣지 않아도
  `BUILD_READY` 가 자동으로 막힌다.
- 바깥 시스템의 실행 id 는 `department_runs.external_ref` 와
  `EngineeringResult.goal_ref` 두 곳에 남는다.

#### 무엇이 task 가 되는가

번역은 `company/planning` 을 거친다. 세 입력이 먼저 **Requirement**("무엇이
참이어야 하는가")가 되고, requirement 들이 **ExecutionUnit**("누가 한 번에
하는 일")으로 묶이고, unit 들이 **CapabilityBundle**("무엇을 할 수 있게
되는가")로 순서를 얻는다. **task 는 requirement 가 아니라 unit 하나당
하나다.**

```
ProductSpec.acceptance_criteria[i] ─▶ requirement c{i} (1부터)
DesignSpec.screen_specs[n]         ─▶ requirement s-<screen_id>
DesignSpec.user_flows[n]           ─▶ requirement f-<flow_id>

requirement ─plan_bundles()─▶ unit(같은 capability 의 같은 kind 끼리)
unit ─▶ task entry 하나 (ref = unit_id `u1`.., requirements 칸이 실은 요구를 말한다)
```

- **묶음 규칙은 `<capability>/<kind>` 다.** capability 는
  `Requirement.feature_ref` 에서 나온다(공유 표면은 `*shared`, 모르는 요구는
  자기 이름으로 혼자 선다). 요구 하나를 task 하나로 펴면 "요구 하나 = 착수
  한 번 = 리뷰 한 번 = 회귀 한 번"이 된다 — Project #3 Phase A 에서 계정
  관련 완료 조건 6개가 코드 한 덩어리로 함께 충족되는데 절차는 여섯 번 돈
  것이 실측이다. task 개수는 고정된 규칙이 아니라 **명세를 세어 본 결과**라
  기능 수·화면 공유 여부에 따라 변한다.
- **task 목록 순서는 bundle 위상 정렬 순서다.** capability 의존은 데이터에서
  나온다 — 흐름의 `steps` 가 다른 capability 의 화면을 지나면 그 capability
  를 기다린다. 각 entry 의 `depends_on` 은 bundle 안에서는 바로 앞 unit,
  bundle 의 첫 unit 은 기다리는 capability 의 마지막 unit 을 가리키므로,
  **항상 목록에서 앞선 ref 만** 가리킨다. (하네스에 `depends_on` 을 전달하는
  것은 아직 Adapter 의 일이 아니다 — 여기서는 기록과 순서만 보장한다.)
- unit 의 acceptance criteria 는 실린 요구를 한 줄씩 편 것이다. 완료 조건은
  문자열 그대로, 화면은 `primary_action` / `states` / `responsive_behavior` /
  `components` 를 **한 줄씩**, 흐름은 걸음을 한 줄씩. 한 줄로 몰면 어느
  상태·걸음이 빠졌는지 보이지 않는다.
- 흐름의 `steps` 는 requirement 로 내려간 screen_id 만 가리킬 수 있고, 없는
  화면을 가리키면 요청을 만들지 않는다.
- `DesignSpec.constraints` 와 구현 참고(디자인 시스템 컴포넌트 후보)는 모든
  unit 의 완료 조건 뒤에 공통으로 붙는다.
- 검증 등급(`planning.assign_tiers`)도 entry 에 실린다 — bundle 의 마지막
  unit 은 `integration`, phase 마지막 bundle 의 마지막 unit 은 `full`,
  나머지는 `targeted`.
- `screen_specs` / `user_flows` 는 계약상 선택 필드다. 둘 다 없거나 빈
  예전(v1) DesignSpec 은 완료 조건 요구만 unit 으로 묶여 내려간다.

#### 화면 누락은 커버리지 자기검사가 막는다

`build_request()` 는 **반환 직전에** `_assert_design_went_down()` 을 돈다.
비교하는 두 쪽은 이것이다.

```
선언된 것                      실제 내려간 것
DesignSpec.screen_specs[].screen_id   vs   request.screen_ids()   (requirement `s-` 접두)
DesignSpec.user_flows[].flow_id       vs   request.flow_ids()     (requirement `f-` 접두)
```

- 오른쪽은 **task entry 가 실제로 실은 `requirements` 칸에서 읽는다.** 명세를
  다시 읽어 계산하지 않는다 — 그러면 번역과 검사가 같은 계산을 두 번 하는
  것이고, 번역이 화면을 빠뜨렸을 때 검사도 똑같이 빠뜨려 항상 통과한다.
  검사가 보는 것은 "요청 안에 실제로 무엇이 있는가" 하나뿐이다.
- 완료 조건도 같은 방식으로 막는다 — `_assert_criteria_went_down()` 이
  `c{i}` 전부가 어느 unit 엔가 실렸는지 보고, 실리지 않은 조건을 전부 담아
  `AdapterError` 를 던진다.
- 하나라도 빠지면 빠진 id 를 **전부** 담아 `AdapterError` 를 던진다. 요청
  객체 자체가 만들어지지 않으므로 빠뜨린 채로는 하네스에 적재할 수 없다.
- id 를 읽을 수 없는 기록(기록이 아니거나 id 가 빈 값)은 `screen_specs[i]` 로
  불러 누락으로 센다. 읽을 수 없는 것을 없는 것으로 세면 검사가 스스로 눈을
  감는다.
- 선언한 것이 없는 v1 기록은 빠진 것도 없으므로 조용히 통과한다. 새 검사가
  예전 기록을 막으면 되돌릴 수 없는 것을 막는 것이다.
- `department_runs.note` 와 `company engineering submit` 출력에는 `tasks=`
  옆에 `screens=` / `flows=` 가 함께 남는다. `tasks=` 만 남기면 화면 0개로
  적재된 실행과 화면 21개로 적재된 실행이 기록상 같아 보인다. `request=` 는
  첫 토큰 자리를 지킨다 — 읽는 쪽이 `note.split()[0]` 으로 본다.

#### 왜 이 검사가 생겼나 — Company Project #3

Project #3(1인 사업자 초간단 CRM)의 DesignSpec 에는 화면 21개가 적혀 있었는데
**사용자 화면이 하나도 만들어지지 않은 채 `RELEASE_READY` 까지 갔다.** 원인은
화면이 task 로 내려가지 않고 모든 task 에 붙는 제약 문자열 몇 줄로 압축되어
사라진 것이었다. 제약은 "만들 때 지켜라" 이지 "만들어라" 가 아니다. 화면은
어느 task 의 완료 조건도 아니었으므로 아무도 만들지 않았고 아무도 판정하지
않았다.

판정하려면 판정할 것이 하나씩 있어야 한다. 화면 21개를 제약 다섯 줄로
요약하는 것은 언제나 매력적인 최적화로 보이므로(요청이 짧아진다), 규칙을
문서에 적는 것만으로는 다시 막지 못한다. 그래서 코드가 스스로를 검사한다.

#### 규모 — Project #3 실측

`_workspace/company.db` 에 현재 저장된 Project #3 명세(기능 10개, 구(舊)
생성기 DesignSpec — 화면 30개, `f1-…-entry` 형 화면 id)로
`EngineeringAdapter.build_request(3)` 를 실제로 불러 센 값이다 (추정치가
아니다). `TranslationContractIsWrittenDownTest` 가 같은 모양(기능 10 / 완료
조건 16 / 화면 30 / 흐름 10)의 입력으로 이 숫자를 실제 번역 결과와 대조한다.
여정 기반 명세로 다시 번역하면 task 21 / capability 11 / edge 20 이 나온다
(replay 실측).

| 항목 | 값 |
|---|---|
| `ProductSpec.acceptance_criteria` | 16 |
| `DesignSpec.screen_specs` | 30 |
| `DesignSpec.user_flows` | 10 |
| `DesignSpec.constraints` | 5 |
| **requirement (실린 요구)** | **56** (`c*` 16 / `s-*` 30 / `f-*` 10) |
| **`len(request.tasks)` (= unit 수)** | **30** |
| capability (bundle 수) | 10 |
| `len(request.screen_ids())` | 30 |
| `len(request.flow_ids())` | 10 |
| 검증 등급 분포 | `targeted` 20 / `integration` 9 / `full` 1 |
| 전체 task 의 acceptance criteria 줄 수 합 | 776 |

즉 **요구 56개가 하네스 task 30개로 내려간다.** 요구 하나당 task 하나로 펴면
56개다 — 착수·리뷰 26번이 절차만 남는 반복이었다는 뜻이다. 반대 방향의
사고도 있었다. 예전(평평한 번역 이전) Project #3 이 실제로 적재한 기록은
이것이다.

```
department_runs  project 3  engineering  submitted
  note: request=338987fc3e2c tasks=7        external_ref: harness:goal:5
```

화면 21개짜리 명세가 task 7개로 내려갔고, 그 7개는 전부 완료 조건 task 였다.
task 수를 줄이는 것 자체는 목적이 아니다 — **요구가 하나도 빠지지 않는다는
것**(커버리지 자기검사)을 지킨 채로, 함께 끝나는 일만 묶는다. 그때 `note` 에
`screens=` 가 없었기 때문에 기록만 봐서는 화면이 0개로 내려간 것을 알 수
없었다.

#### 회귀 기준선

`python -m unittest discover -s tests -q` 전체 (2026-08-20 실측):

```
Ran 1217 tests in 328.6s     OK
```

이전 기준선은 1150건 / 약 220초였다. 화면 task·흐름 task·커버리지 자기검사에
붙은 테스트로 67건 늘었고, 그만큼 느려졌다 (약 220초 -> 약 329초).

> Windows 에서 `PYTHONIOENCODING=utf-8` 을 켠 채 돌리면 `tests/test_isolate.py`
> 의 CompareTest 두 건이 `TypeError: can only concatenate str (not "NoneType")`
> 로 깨진다. 자식 프로세스가 UTF-8 로 쓴 한글을 부모가 cp949 로 디코드하다
> 실패해 `proc.stderr` 가 `None` 이 되는 것이고, 코드 결함이 아니다. 그 환경
> 변수 없이 돌려라.


## 8. Design Harness (Stage C4)

```
ProductSpec ─draft()───▶ UX 구조 + Visual Direction + Design System + Interaction
            ─review()──▶ 네 관점 점검
            ─design()──▶ DesignSpec ─▶ Design Gate ─▶ DESIGN_READY
            ─feedback()▶ DesignFeedback (Product 로 되돌려 보냄)
```

- 상시 Agent 는 `DesignLead` **하나**. UX Researcher / UI Designer /
  Interaction Designer 를 각각 세우지 않는다. 전문 능력은 `skills` 함수로 붙는다.
- 전부 결정적이다. 같은 ProductSpec 이면 같은 디자인이 나온다 — 실행할 때마다
  화면 구조가 달라지면 게이트 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.

### 추적 가능성

```
MVP Feature -> Flow -> Screen -> Component -> Interaction
```

각 기록이 앞 단계를 가리킨다 (`feature_ref`, `steps`, `components`,
`screen_ref`). 사슬이 끊기면 UX Gate 가 막는다. **기능이 디자인에서 조용히
사라지지 않게** 하는 곳이다.

### Visual Direction 은 시스템의 기준이다

화면마다 정하는 것이 아니라 한 곳에서 한 번 정하고, Design System 이 그것을
토큰 값으로 옮긴다. 밀도가 `compact` 면 간격 단계가 좁아지고, 장식이
`minimal` 이면 그림자 단계가 얕아진다.

### Reference 는 원칙만 가져온다

```
Reference -> Visual Principle -> 우리 Product Intent 로 재해석 -> 우리 Design System
```

해석 결과에 **레퍼런스 이름을 남기지 않는다.** 이름이 남으면 나중에 그 이름을
보고 화면을 따라 그리게 된다. 출처는 `cited` 로 따로 기록한다. 모르는
레퍼런스는 지어내지 않고 `unresolved` 로 알린다.

### Engineering Handoff

`ProductSpec + DesignSpec` 이 그대로 Engineering Adapter 의 입력이다.
Engineering 이 UX/UI 를 다시 설계해야 한다면 Handoff 가 실패한 것이다.
다만 픽셀 단위 산출물은 이 단계의 조건이 아니다.

### 아직 없는 것

Figma 연동, 이미지 생성, 브랜드 생성, 3D/영상, Production Frontend,
별도 Design Backend, Design Self-Evolution, 다수의 Design Subagent.
붙이게 된다면 `references.SourceProvider` 자리처럼 인터페이스 하나로 붙인다.


## 9. Run 관찰 (Stage C5)

한 프로젝트가 어디까지 갔고 어디서 막혔는지는 **새 표 없이** 읽는다.

| 지표 | 어디서 나오나 |
|---|---|
| stage duration | `project_transitions.created_at` 사이의 간격 |
| gate result | `gate_results.ok` / `reasons` |
| retry count | 같은 목표 상태에서 막힌 횟수 |
| artifact count | `artifacts` |
| failure point | 마지막으로 막힌 게이트 또는 실패한 부서 실행 |

`company/run_report.py` 는 **읽기만 한다.** 쓰는 함수가 없다. 같은 사실을 두
곳에 적으면 언젠가 둘이 어긋나고, 그때 어느 쪽이 맞는지 알 수 없게 된다.

기록의 해상도는 초 단위다. 빠르게 끝난 구간은 0초로 나온다 — 없는 정밀도를
있는 척하지 않는다.


## 10. Metrics + Decision Loop (Stage C6)

```
LAUNCHED -> MEASURING -> MetricsSnapshot -> Decision Gate
         -> ITERATE / PIVOT / SCALE / KILL
```

### 임계값은 제품의 것이다

`company/metrics/decision.py` 에는 **숫자가 하나도 없다.** 테스트가 구문
트리로 그것을 확인한다.

"activation 20% 미만이면 개선" 같은 상수가 판정 코드에 있으면, 그것은 이
저장소의 모든 제품에 적용되는 보편적 진리가 된다. 그런 진리는 없다. 링크
저장 도구의 좋은 재방문율과 세금 신고 도구의 좋은 재방문율은 다르다.

기준은 `ProductSpec.success_metrics` 에 **측정하기 전에** 선언한다
(`SuccessCriterion`: metric / direction / target / window / role). 측정한 뒤에
정하면 숫자를 보고 골대를 옮기게 된다.

### role 이 판정을 가른다

| role | 뜻 | 무너지면 |
|---|---|---|
| `core` | 제품 가설을 지탱하는 지표 | PIVOT |
| `supporting` | 다듬을 여지를 가리키는 지표 | ITERATE |
| `stop` | 접기로 미리 정해 둔 조건 | KILL (조건이 **참일 때**) |

```
stop 이 걸렸다        -> KILL
아니면 core 가 무너졌다 -> PIVOT
아니면 supporting 미달  -> ITERATE
아니면 (전부 충족)     -> SCALE
```

### 판정할 수 없으면 판정하지 않는다

기준이 없거나, 기준이 가리키는 지표가 측정에 없으면 `UndecidableError` 다.
없는 것을 그럴듯하게 채우면 그때부터 숫자는 장식이다.

### 게이트가 판정을 다시 계산한다

`MEASURING` 에서 나가는 전이는 게이트가 기록된 결정을 **다시 계산해서
대조**한다. 숫자를 옆에 두고 다른 결론을 적을 수 있으면 숫자는 장식이다.
다르게 가고 싶으면 결정이 아니라 **기준**을 고쳐야 하고, 기준을 고치는 것은
Product 의 결정이라 그 자체로 기록에 남는다.

함께 요구하는 것: `metrics_ref`(어느 측정을 보고 내렸나) ·
`next_hypothesis`(다음에 무엇을 확인하나) · `MetricsSnapshot.source` 가
모델 자신이 아닐 것 (C3 의 근거 규칙과 같은 `MODEL_ORIGINS`).

### 새 부서를 세우지 않았다

측정을 읽고 판정하는 것은 Product + GTM 의 일이다 (`DecisionRecord` 도 원래
그쪽 산출물이다). `company/metrics/` 에 있는 것은 그 판단에 쓰이는 규칙이고,
`ProductGTMLead` 에 `measure()` / `assess()` / `record_metric_decision()` 이
붙었다.


## 11. Operational Readiness (Stage C6.5)

실제 프로젝트에 투입해도 실행 기록·엔지니어링 실행·성공 기준·상태 데이터가
깨지지 않게 하는 규칙들이다. 기능이 아니라 운영 조건이다.

### 11-1. Company 상태는 어디에 사나

**`_workspace/company.db` 가 source of truth 다. git 은 이것을 추적하지 않는다.**

추적하지 않는 이유는 편의가 아니다. 하네스 지문(`harness/fingerprint.py`)은
추적 중인 파일 전부를 읽는데, 상태 DB 를 추적하면 이렇게 된다 (실측):

```
지문 계산 -> harness.db 에 한 줄 -> 지문이 바뀐다
그 줄을 지워도 지문은 돌아오지 않는다 (SQLite 페이지 재사용)
```

즉 **추적되는 상태 DB 는 자기가 쓸 때마다 자기 지문을 무효로 만든다.**
`harness test run` 이 결과를 기록하는 순간 그 기록이 STALE 이 되고
`harness complete` 가 영원히 막힌다. `_workspace/company.db` 를 같은 방식으로
추적하면 Company 가 Artifact 를 저장할 때마다 엔지니어링이 막힌다.

그래서 이식은 **텍스트 스냅샷**으로 한다 (`company/snapshot.py`).

| | 바이너리 DB 추적 | 텍스트 스냅샷 |
|---|---|---|
| diff / 병합 | 불가 | 가능 |
| 워크트리 흔들림 | 쓸 때마다 | 내보낼 때만 |
| 하네스 지문 영향 | 실행마다 무효화 | 체크포인트 때만 |

```bash
python -c "from company import db, snapshot; snapshot.export(db.connect())"
```

스냅샷은 재생성할 수 없는 표 일곱 개를 담는다 (projects · project_transitions ·
artifacts · gate_results · department_runs · approvals · decisions). 캐시나
임시 출력은 애초에 Company DB 에 없다. 복원은 **빈 DB 에만** 한다 — 덮으면
무엇이 어디서 왔는지 알 수 없게 된다.

`_workspace/harness.db` 는 이미 추적되고 있고 위 함정을 그대로 안고 있다.
이것은 Trusted Core(`harness/fingerprint.py`)의 문제라 여기서 고치지 않았다.
아래 Patch Proposal 참고.

### 11-2. 검증 방법은 프로젝트가 말한다

하네스의 기본 검증 명령은 **이 저장소를 가리킨다**. 다른 프로젝트
워크스페이스에서 그대로 돌면 (실측):

```
build       exit 0   대상 디렉터리가 없어도 통과한다   <- 거짓 통과
test        exit 1   Start directory is not importable: 'tests'
regression  exit 1   같은 이유
```

그래서 `HarnessRunner` 는 `Verification` 없이 만들어지지 않는다. 빌드 단계가
없는 프로젝트는 `build_command` 를 비워 두면 되고, 그때는 하네스 기본값이
아니라 `NO_BUILD_STEP` 이 명시적으로 들어간다 — **검사하지 않는 것과 통과한
것은 다르다.**

### 11-3. 성공 기준 없이 만들 수는 있어도 내보낼 수는 없다

```
PRODUCT_READY   기준 없이도 통과한다 (프로토타입은 만들어 보고 판단한다)
LAUNCHED        SuccessCriterion 이 최소 하나 있어야 통과한다
```

내보낸 뒤에 기준을 정하면 숫자를 보고 골대를 옮기게 되고, 그 기준은 판정이
아니라 사후 설명이 된다. 이 검사는 **기준이 있는지만** 본다 — 숫자를 새로
정하지 않는다 (C6 의 threshold-free 원칙 유지).

### 11-4. 승인 사안은 한 곳에서 정의된다

`company/approvals.py` 하나다. 제안을 올리는 쪽(부서)과 문을 여는 쪽(게이트)이
각자 문자열을 들고 있으면, 이름을 다듬는 순간 **승인이 있는데도 문이 열리지
않는다.** 그런 실패는 어느 쪽도 틀려 보이지 않아 원인을 찾기 어렵다.

### 11-5. Patch Proposal — Trusted Core (적용하지 않음)

`harness/fingerprint.py` 는 Trusted Core 라 에이전트가 고치지 않는다.
사람이 판단할 사안으로 남긴다.

**문제**: `EXCLUDED_PREFIXES = ("memory/",)` 가 상태 DB 를 제외하지 않아,
추적되는 `_workspace/harness.db` 가 자기 쓰기로 자기 지문을 무효화한다.

**제안**: `EXCLUDED_PREFIXES` 에 `_workspace/` 를 더한다. 상태 DB 는 코드가
아니므로 "테스트 결과에 영향을 줄 수 없는 것" 이라는 그 상수의 기존 기준
(`memory/` 를 뺀 이유)과 같은 근거다.

**적용하지 않은 이유**: 지문은 완료 게이트의 핵심이고, 제외 목록을 넓히는
것은 게이트를 넓히는 것이다. 사람이 판단해야 한다. 지금은 Company 쪽에서
`_workspace/` 를 추적하지 않는 것으로 우회한다.

## 12. C7 Entry Gate

C7(Company Memory / Evolution)은 **데이터가 쌓이기 전에는 시작하지 않는다.**
반복되는 것을 찾는 기능인데 반복이 없으면 찾을 것이 없고, 그러면 만들어지는
것은 진화가 아니라 추측이다.

아래가 **전부** 만족될 때까지 C7 구현 금지:

| 조건 | 왜 |
|---|---|
| 실제 Company Run >= 3 | 한 번은 일화, 두 번은 우연 |
| `LAUNCHED` 이후까지 간 프로젝트 >= 1 | 측정·판정 루프를 한 번은 돌아 봐야 한다 |
| 반복된 Gate Failure 패턴 >= 2회 | 같은 곳에서 두 번 막혀야 패턴이다 |
| Human Intervention 기록 존재 | 사람이 무엇을 뒤집었는지가 학습의 재료다 |
| Gate Failure Trace 존재 | 왜 막혔는지가 `gate_results.reasons` 에 남아 있어야 한다 |
| Baseline 비교 가능 | 개선을 주장하려면 이전 수치가 있어야 한다 |

전부 `company/run_report.py` 가 이미 읽을 수 있는 것들이다. 새 계측을 만들
필요는 없다.

**데이터 없음 -> C7 구현 금지.** 이 Entry Gate 자체는 Evolution 을 실행하는
기능이 아니다. 언제 시작해도 되는지를 적어 둔 것뿐이다.


## 13. Design Reference (Stage C6.6)

```
DESIGN LEAD -> REFERENCE ROUTER -> ReferenceDigest -> Design Harness
            -> DesignSpec -> Engineering Adapter
```

### 도구마다 역할이 다르다

한 도구가 다른 역할까지 침범하면 무엇을 근거로 디자인했는지 알 수 없게 된다.

| 도구 | 역할 | 예산 |
|---|---|---|
| **Mobbin** | 실제 제품 UI · User Flow · 온보딩 · 내비게이션 | 외부 (예산 적용) |
| **Landbook** | 랜딩/마케팅 페이지 · Hero · Pricing · CTA | 외부 (예산 적용) |
| **Local Rules** | WCAG · 플랫폼 규칙 (`company/design/rules.py`) | 내부 (상시) |
| **Company DS** | 이미 있는 우리 디자인 시스템 | 내부 (상시) |
| **shadcn/ui** | **구현** 후보 primitive | 내부 (구현용) |
| **Figma** | 작업 공간 · 핸드오프 경로 | **참고처가 아니다** |

Figma 를 참고처로 분류하면 "피그마에 있던 화면" 이 디자인 근거가 되어 버린다.
shadcn 도 시각적 영감이 아니다 — 디자인 시스템이 먼저이고, shadcn 은 그 의도를
무엇으로 만들 수 있는지에 대한 답이다.

### Reference Router

작업 종류를 먼저 정하고 필요한 곳만 연다. 모든 곳을 매번 뒤지면 대시보드를
만들면서 랜딩 페이지를 참고하게 되고, 그러면 화면마다 언어가 달라진다.

```
PRODUCT_UI      -> Mobbin                        + 내부 규칙
LANDING_PAGE    -> Landbook (필요하면 Mobbin)     + 내부 규칙
MARKETING_PAGE  -> Landbook                      + 내부 규칙
DESIGN_SYSTEM   -> 우리 시스템 + shadcn           + 내부 규칙   (외부 시각 참고 없음)
```

`DESIGN_SYSTEM` 에 외부 참고가 없는 것은 의도다. 시스템을 정하는 일은 남의
사례를 보는 일이 아니라 이미 가진 것을 정리하는 일이다.

### Reference Budget

```
MAX_REFERENCE_SOURCES_PER_TASK = 2
MAX_REFERENCES_PER_TASK        = 3
```

예산은 **외부에만** 건다. 내부 규칙은 골라 온 사례가 아니라 항상 적용되는
기준이다. 부족하면 더 찾자고 제안할 수는 있으나 자동으로 늘리지 않는다.

### ReferenceDigest

원본은 라우터에서 끝난다. 다음 단계로 넘어가는 것은 압축된 기록뿐이다.

```
reference_id · source · task_type · reference_type
observed_pattern · why_relevant
adopt_principles · avoid_copying · risks
related_screen_or_flow · principles · url
```

원문을 계속 넘기면 두 가지가 나빠진다. **비용**이 늘고, 눈앞에 화면이 있으면
원칙이 아니라 모양을 **따라 그리게** 된다. `adopt` 와 `avoid` 를 나눠 적는
이유도 같다 — 나누지 않으면 리뷰가 복제 여부를 확인할 수 없다.

참고는 실제 흐름에 이어진다 (`router.relate`). 어디에도 이어지지 않은 참고는
참고가 아니라 장식이고, Reference Review 가 그것을 잡는다.

### 우선순위

```
1. Product Intent
2. 이미 있는 우리 Design System
3. UX / Accessibility 규칙
4. 고른 레퍼런스
5. 구현 참고 (shadcn)
```

레퍼런스의 원칙은 **비어 있는 축만 채운다** (`skills.design_system`). 외부
참고 때문에 우리 시각 언어가 화면마다 바뀌면 안 된다.

### Reference Review (다섯째 축)

레퍼런스를 쓴 경우에만 돈다. 제품 문제와 관련 있는가 · 서로 충돌하는 스타일을
가져오지 않았는가 · 복제하지 않았는가 · 원칙이 분명한가.

### 외부 연결 상태

이 환경에는 Mobbin / Landbook / Figma MCP 가 **없다** (레지스트리 검색 0건,
`.mcp.json` 없음, 그리고 `.mcp.json` 은 헌법 파일이라 에이전트가 만들 수 없다).
`UnavailableProvider` 가 "연결되지 않았다" 를 명시적으로 말하고, 라우터는
그것을 `skipped` 에 남긴다 — **"레퍼런스가 없었다" 와 "연결이 없었다" 는
다르다.** 연결된 척하지 않는다.


## 14. Free Design Stack (Stage C6.7)

무료로 쓸 수 있는 것만으로 디자인 파이프라인을 채웠다. **필요한 유료 도구 0개.**

| 도구 | 역할 | 접근 |
|---|---|---|
| **UIguana** | 모바일 앱 UI · UX Flow | 무료 갤러리 (공식 API 없음) |
| **SaaSUI** | 웹 / SaaS 제품 UI | 무료 갤러리 (공식 API 없음) |
| **Lapa Ninja** | 랜딩 · 마케팅 | 무료 갤러리 (공식 API 없음) |
| **Codrops** | 크리에이티브 · 인터랙션 · 모션 | 무료 공개 글 (공식 API 없음) |
| **Anime.js** | 모션 **구현** 후보 | 내부 매핑 |
| **shadcn/ui** | 컴포넌트 **구현** 후보 | 공식 MCP (사람이 설정) |
| **Figma Starter** | 선택적 작업 공간 · 사람 검토 | 선택. 없어도 파이프라인이 돈다 |

### 라우팅

```
PRODUCT_UI          -> SaaSUI          (웹 / SaaS)
PRODUCT_UI_MOBILE   -> UIguana         (모바일 앱)
LANDING_PAGE        -> Lapa Ninja
MARKETING_PAGE      -> Lapa Ninja
CREATIVE_LANDING    -> Lapa Ninja  (+ 필요할 때만 Codrops)
MOTION              -> Codrops     (+ Anime.js 구현 힌트)
DESIGN_SYSTEM       -> 우리 시스템 + shadcn   (외부 참고 없음)
```

제품 화면에 랜딩/모션 참고가 자동으로 붙지 않는다. 랜딩의 언어와 제품의
언어는 다르고, 섞으면 화면마다 인상이 달라진다. 모든 Source 를 동시에
부르지도 않는다 — 라우팅된 곳만 열린다.

### 예산

```
MAX_REFERENCE_SOURCES_PER_TASK  = 2
MAX_REFERENCES_PER_TASK         = 3
MAX_MOTION_REFERENCES_PER_TASK  = 2
```

모션을 더 좁게 본 것은 의도다. 참고가 많을수록 장식이 는다.

### 공식 API 가 없으면 만들어 내지 않는다

갤러리 넷 다 공식 무료 MCP/API 가 없다 (2026-08 확인). 스크래퍼도 비공식
API 도 만들지 않는다 — 비공식 접근은 언제 깨질지 모르고, 깨진 줄도 모르는
채 빈 결과를 디자인 근거로 쓰게 된다.

대신 `ManualReferenceProvider` 로 **찾는 일과 쓰는 일을 나눈다.** 웹 검색이나
직접 열람으로 찾은 것을 넣으면 그 뒤는 MCP 로 붙은 것과 똑같이 흐른다.

가용 상태를 넷으로 구분한다: `AVAILABLE` / `NO_RESULTS` / `UNAVAILABLE` /
`PAID_ONLY`. **`PAID_ONLY` 는 이번 Stack 에서 쓰지 않는다.**

### Motion — 목적이 없으면 넣지 않는다

```
Comprehension · Feedback · Hierarchy · Continuity
```

넷 중 아무것도 아니면 `NO_MOTION_REFERENCE` 다. 참고를 찾지 않고 모션도
넣지 않는다.

Codrops 는 "이런 패턴이 있다"(영감), Anime.js 는 "그 패턴은 이렇게 만든다"
(구현 후보)다. **Anime.js 코드가 Design Contract 의 정본이 아니다** — 힌트를
지워도 의도와 패턴은 남는다. 모든 모션 결정에 `prefers-reduced-motion` 대안이
함께 간다.

### shadcn — 없으면 없다고 한다

알맞은 primitive 가 없으면 `NO_DIRECT_PRIMITIVE` 로 남긴다. 비슷해 보이는
것을 억지로 붙이면 엔지니어링이 그것을 정답으로 읽는다. 매핑은 토큰을
건드리지 않는다 — shadcn 기본 디자인이 제품 디자인 시스템이 되면 안 된다.

### MCP 설정은 사람이 한다

`.mcp.json` 은 헌법 파일이라 Guard 가 에이전트의 수정을 막는다. **그것이
설계다** — 에이전트가 자기가 쓸 도구를 스스로 붙일 수 있으면 경계가 없다.

`company/design/mcp.py` 는 설정 파일을 **읽기만** 하고 상태를 셋으로 말한다:
`NOT_CONFIGURED` / `CONFIGURED` / `SMOKE_TESTED`. **설정돼 있다는 것과
동작한다는 것은 다르다** - 그래서 실제 호출로 가른다.

현재: shadcn 은 사람이 설정했고 실제 호출로 확인됐다 (33건 검색 성공,
매핑 12개 전부 레지스트리에 존재). Figma 는 미설정이며 선택이다.

### 외부는 Enhancement 이지 의존이 아니다

외부가 전부 막혀도 Local Rules + Company Design System 만으로 DesignSpec 이
나오고 엔지니어링까지 간다. Figma 가 없다고 Design Gate 가 실패하지 않는다.
