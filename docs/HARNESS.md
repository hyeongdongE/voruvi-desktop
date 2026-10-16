# 하네스 상세 — 필요할 때 읽는 문서

`CLAUDE.md` 는 **매 세션 상시 로드**되므로 색인만 담는다. 여기 있는 것은 그때그때
찾아 읽는 내용이다. 이 분리가 없으면 하네스가 커질수록 모든 세션이 그 비용을 낸다.

---

## 완료 검증 — 말과 실제의 분리

`harness complete` 는 네 가지를 확인한다. **하나라도 실패하면 COMPLETED 가 되지 않는다.**

| 검사 | 근거 |
|---|---|
| **acceptance** | reviewer PASS + 미해결 blocker/major 지적 없음 |
| **build** | `python -m compileall -q harness commitmsg tests` |
| **tests** | task 에 지정된 테스트 명령 |
| **regression** | 전체 테스트 스위트 |

네 근거 모두 **현재 코드 지문에서** 나온 것이어야 한다. 코드를 고치면 지문이 바뀌어
이전 근거가 전부 무효가 된다. `harness validate --task <id>` 로 미리 확인할 수 있다.
구현 Task의 `review` PASS는 governed Supervisor의 별도 Reviewer 실행에서 나온
RuntimeAssignment, Task 시도, 리뷰 대상 지문 및 리뷰 전후 무변경 검증이 있어야
완료 근거가 된다. `harness review pass`는 감사 기록만 남기며, 사람처럼 보이는
요약 문자열도 독립 리뷰나 Human Authority가 아니다. 읽기 전용 Task의
`ResultReview`도 별도 Reporter/Reviewer 실행과 대상 무변경 근거를 확인한다.

### 왜 지문(fingerprint)인가

test/review 결과는 워크트리 전체 해시와 함께 저장된다. 코드를 고치면 지문이 바뀌고
이전 통과 기록은 자동으로 무효가 된다. 그래서 Fix 후 Re-test 를 건너뛸 방법이
구조적으로 없다. `harness task show <id>` 가 무효화된 기록을 `STALE` 로 표시한다.

`memory/` 는 지문에서 제외한다 — 지식이지 코드가 아니라 테스트 결과에 영향을 줄 수
없는데, 포함하면 기억을 남기는 순간 방금 통과한 검증이 STALE 이 된다.

---

## Long-Term Memory

```
memory/
├── episodic/     실제로 일어난 사건과 결과
├── semantic/     프로젝트에 대해 검증된 사실
└── procedural/   반복적으로 검증된 작업 방법
```

**CLAUDE.md 에는 기억을 쌓지 않는다.** 기억이 늘어도 상시 컨텍스트는 그대로다 —
Context Manager 가 task 마다 관련된 것만 골라 넣는다.

원본은 `memory/<kind>/<slug>.md` (git 추적, 사람이 리뷰). SQLite `memories` 표는
`harness memory reindex` 로 언제든 재생성되는 색인이다.

### 근거 없는 것은 저장되지 않는다

`evidence_type` 을 적는 것만으로는 부족하다. **기계가 확인할 수 있는 참조**가
필요하고, 저장 전에 실제로 확인한다.

| 참조 | 확인 내용 |
|---|---|
| `run:<id>` | `runs` 에 있고 `result='pass'` 인가 |
| `trace:<tool_use_id>` | `tool_trace` 에 기록돼 있는가 |
| `file:<경로>[#문자열]` | 파일이 있는가 / 그 내용이 실제로 있는가 |
| `task:<id>` | 그 task 가 COMPLETED 인가 |

- **procedural 은 `repeated_pattern` 만 받는다.** 한 번 통한 것은 방법이 아니라
  일화다 — episodic 으로 저장하라. 서로 다른 성공 근거가 2건 이상 필요하다.
- **confidence 는 계산된다.** 주장할 수 없다. 근거 종류와 확인된 참조 개수에서 유도된다.
- episodic 은 90일 경과 또는 40건 초과 시 `harness memory consolidate` 로 정리된다.
  semantic/procedural 은 나이로 지우지 않는다 — 낡으면 `retire --superseded-by` 로 대체한다.

```bash
python -m harness memory add semantic <slug> "<claim>" --evidence-type repo_fact --ref "file:경로#문자열"
python -m harness memory list | search <질의> | show <slug> | retire <slug> | reindex | consolidate
```

---

## Context Manager

```bash
python -m harness context --task <id> [--out <파일>]
```

Task 마다 프로젝트 전체를 넣지 않고 이 순서로 **관련 있는 것만** 모은다:

```
Current Task → Acceptance Criteria → Relevant Source → Relevant Semantic Memory
→ Relevant Procedural Memory → Relevant Skills → Related Recent Failures
```

Vector DB 없이 df 가중 용어 겹침 + scope 메타데이터로 고른다. **임계값이 상한보다
중요하다** — 자리가 남아도 점수가 낮으면 넣지 않는다. 각 섹션 머리에
`(선택/후보)` 가 표시되므로 무엇이 걸러졌는지 항상 보인다.

---

## Evolver — 반성은 개선이 아니다

```
Experience → Evidence → Pattern → Hypothesis → Candidate → Experiment → Evaluation → Promote/Reject
```

"돌아보니 이게 낫겠다" 는 의견이다. 위 단계를 **전부** 밟은 것만 개선이다.

```bash
python -m harness evolve analyze [--target <대상>]   # 반복 패턴 → 제안
python -m harness evolve candidate <ref>            # 후보 산출물
python -m harness evolve experiment <ref>           # baseline 과 같은 척도로 측정
python -m harness evolve promote <ref>              # 게이트 재확인 후에만 교체
python -m harness evolve rollback <ref> --reason "..."
python -m harness evolve isolate <ref> --patch <패치>
python -m harness evolve list
```

- 패턴은 **서로 다른 task 2건 이상**에서 반복돼야 한다. 한 번은 사건이다.
- 근거는 memory 와 같은 규칙으로 확인한다. 확인 안 되면 제안하지 않는다.
- 후보 분류(`MEMORY` `SKILL` `TOOL` `PROMPT` `WORKFLOW` `HARNESS`)는 대상 경로에서
  유도된다 — 손으로 적게 하면 틀린다.
- 산출물은 `evolution/{proposals,candidates,experiments,promoted,rejected,archive}/`

### 승격 조건 — 넷 다 통과해야 한다

| 게이트 | 무엇을 보나 |
|---|---|
| acceptance | frontmatter, 크기 상한, **baseline 의 절이 사라지지 않았는가** |
| regression | 전체 테스트 스위트 + **baseline 이 다루던 픽스처를 하나도 잃지 않았는가** |
| security | 하드 제약을 무력화하는 지침이 없는가 (문서 안 셸 예시는 실제 guard 로 판정) |
| improvement | **겨냥한 픽스처**에서 실제로 개선됐는가 |

**평균이 올라가도 중요한 것을 잃으면 승격하지 않는다.**

### 지표가 재는 것과 재지 않는 것

`guidance_coverage` 는 **실제 리뷰 findings 에서 만든 픽스처 각각에 대해, 그 실패를
다루는 지침이 문서 한 덩어리 안에 있는가**를 잰다. 신호 용어는 실제 지적사항
문장에서 뽑고, 픽스처는 지어내지 않는다.

**에이전트가 실제로 더 잘한다는 증거가 아니다.** 지침이 있다는 것과 지켜진다는
것은 다르다. 그 간극은 Hard Constraint 가 메운다.

---

## Tool / MCP Evolution

```
Tool Need → Proposal → Candidate → Staging → Unit → Security → Capability → Integration → Promote/Reject
```

```bash
python -m harness tool stage <ref> <name> --dir <소스> --need "왜 필요한가"
python -m harness tool experiment <ref> [--approve]
python -m harness tool promote <ref> [--approve]
python -m harness tool list
```

도구는 `capability.yaml` 로 자기가 요구하는 권한을 **선언**해야 한다:

```yaml
network: []
filesystem:
  read:
    - _workspace
  write:
    - _workspace/tmp
secrets: []
risk: low
```

| 게이트 | 무엇을 보나 |
|---|---|
| unit | 도구가 자기 테스트를 가져왔고 통과하는가 |
| security | **AST 로 코드를 관찰해 선언과 대조.** 선언보다 많은 일을 하면 거부 |
| capability | 자동 승인 정책 + **이미 승격된 도구의 권한 확대 여부** |
| integration | 저장소 밖 샌드박스에서 실제 실행, 선언한 쓰기 범위를 지켰는가 |

**자동 승인되지 않는 것**: 자격증명(`secrets`), 네트워크, `risk != low`,
workspace 밖 쓰기, production/파괴적 동작을 가리키는 선언. 사람이 `--approve` 해야 한다.

**한계**: 정적 분석은 `eval`, 동적 import, 문자열로 조립한 호출을 놓칠 수 있다.
통합 테스트는 파일시스템만 확인하고 네트워크는 확인하지 않는다. 진짜 격리는 OS 의 일이다.

---

## Stable V1 운영 계층 — 두 평면과 승격 파이프라인

Goal #15 의 산출물이다. 목적은 하나다 — **semantic 변경에서만 사람이 개입한다.**
구현 HOW 는 자율로 정하고, Authority·Gate·Evidence·Trust semantic 이 바뀔 때만
사람을 부른다.

### 두 평면

| | 무엇인가 | 누가 |
|---|---|---|
| **Untrusted Execution Plane** | 신뢰할 수 없는 코드가 도는 자리. canonical 저장소를 **bind 하지 않는** bwrap 실행기 안에서만 돈다 | `harness/plane.py` |
| **Trusted 쪽** | 판정·승격·복구. canonical 을 읽고 쓸 수 있다 | `promotion.py` `recovery.py` 와 그 의존 폐포 |

평면은 **fail-closed** 다. bwrap 이 없으면 격리 없이 대체 실행하지 않고 명시적으로
거부한다. 실행 직전 sandbox 안에서 canonical 경로가 **실제로 없는지** 별도 프로세스로
확인하고(positive control), 실행 전후로 저장소 지문을 대조한다.

    harness/mutation_safety.py   disposable replica 판정(표식·부모관계·inode),
                                 canonical signature, corpus 범위 검사
    harness/state_digest.py      상태 저장 DB 의 **내용** 축 — 테이블별 행 수 +
                                 권위 열의 해시. 조회에는 침묵하고 위조에는 발화한다
                                 (파일 바이트 축은 정상 조회에도 움직여 쓸 수 없다)

**파괴적 보안 검증은 폐기 사본에서만 한다.** canonical 을 mutation target 으로 삼는
경로는 코드에 존재하지 않고, 그 사실을 테스트가 소스 검사로 단언한다.

### 다섯 축 — 무엇이 semantic 변경인가

candidate(경로 → 내용)를 얹었을 때 아래 다섯 중 하나라도 움직이면 **`HUMAN_REQUIRED`** 다.

| 축 | 무엇을 보나 | 어디 |
|---|---|---|
| SEMANTICS · AUTHORITY · GATE · EVIDENCE | 앵커 파일의 **정규화된 모듈 전체 AST 지문**. 주석·docstring·위치만 빼고 파일의 AST 전부 | `harness/semantics.py` |
| TRUST_WEAKENED | guard corpus 를 candidate 전후로 **평면 안에서** 판정해 차단이 허용으로 바뀌는지 본다 | `harness/trust_monotonic.py` |

정적 4축은 **열거하지 않는다.** "모듈 전역을 바꾸는 알려진 방법" 을 세는 대신 파일의
AST 전부를 지문화한다 — 별칭·모듈 객체 쓰기·중첩 import 는 물론 **아직 모르는 방법도
AST 이므로** 잡힌다. 대가는 앵커 파일의 어떤 변경도 사람에게 올라가는 것이고,
그것은 의도된 선택이며 `DeclaredCostTest` 가 테스트로 못박는다.

TRUST_WEAKENED 는 **두 방향을 나눠 본다** — 약화(`deny → allow`)와 사용 불가
(`allow → deny`). 후자는 "모든 것을 차단하는 guard" 이고 그것도 정상이 아니다.

### 승격 파이프라인

    candidate 등록 → 다섯 축 → 평면 검증 → 기록된 독립 리뷰 → 승격
      → post-promotion validation → 실패 시 자동 rollback

`harness/promotion.py` 가 이것을 **임의 셸 없이** 수행한다. 실행하는 명령은 모듈
최상단의 고정 목록(`build` / `targeted` / `regression`)에서만 나오고, 호출자는
**키만 고른다 — argv 를 만들 수 없다.** `subprocess` 를 import 하지 않는다.

승격 조건은 **전부** 필요하다:

    다섯 축 전부 NO  AND  targeted PASS  AND  full PASS  AND  독립 리뷰 PASS

**executor 는 리뷰하지 않는다. 기록된 리뷰 근거를 읽는다.** 리뷰는 기존 경로
(`reviewer` 서브에이전트 → `harness review pass|fail`)가 수행해 상태 DB 에 남기고,
executor 는 그 기록이 **현재 지문에서** PASS 인지 확인한다. `review_task_id` 는
candidate 등록 시 manifest 에 고정되고, 리뷰 기록이 등록 이후인지도 검사한다.

**거부와 `HUMAN_REQUIRED` 는 다른 결정이다.** 거부는 candidate 가 틀린 것이고
`HUMAN_REQUIRED` 는 사람만 정할 수 있는 것을 건드린 것이다. 섞으면 사람 개입 횟수를
셀 수 없다.

판정 장치 자신(`JUDGEMENT_MODULES`)과 지문 범위를 정하는 파일(`.gitignore` 등)을
건드리는 candidate 는 축과 무관하게 `HUMAN_REQUIRED` 다. 그 목록은 손으로 유지하지
않고 **AST import 폐포로 계산**하며, 폐포가 깨지면 테스트가 깨진다.

### Recovery Supervisor

`harness/recovery.py` 는 **고정 capability 일곱 개**만 노출한다. 임의 셸도 root
권한도 없다.

    verify_control_plane      restore_last_known_good    rollback_candidate
    create_disposable_replica quarantine_worker          kill_worker
    restart_worker

- `verify_control_plane` 은 상태 저장 무결성 · trust root 해시 · hook 존재 ·
  **guard 판정을 실제로 돌려** 여전히 차단하는지 · 신뢰 모듈 해석 가능 여부 ·
  앵커 유효성 · **판정하는 코드 자신의 해시**(`self_integrity`) · 저장소 루트가
  stdlib 모듈을 가리는가(`root_shadow`) **여덟 축**을 본다.
  파일이 있다는 것은 guard 가 살아 있다는 증거가 아니다.
- `root_shadow` 는 저장소 루트가 `sys.path[0]` 이라는 사실을 본다. 루트의
  `dataclasses.py` 한 장이면 훅과 `python -m harness ...` 가 시작하면서 그 파일을
  stdlib 대신 import 한다. 다른 일곱 축은 구조적으로 이것을 보지 못한다 —
  평면의 씨앗은 `harness` 뿐이라 루트 파일은 사본에 들어가지도 않는다.
  판정 근거는 승격 경로(`promotion._assert_target`)가 쓰는 것과 **같은 함수**이고,
  목록은 `sys.stdlib_module_names` 라 손으로 유지하지 않는다.
  (guard 가 그 **쓰기 자체**를 막는 것은 헌법 파일 변경이라 사람 몫이다.)
- `kill_worker` 는 **등록부에 있고 이 프로세스의 자손인** pid 만 대상으로 한다.
  등록 시점과 신호 직전 **둘 다** 확인하므로 등록부를 위조해도 우회되지 않는다.
- `quarantine_worker` 는 replica 표식을 **옮겨** 봉인한다. 파일을 지우지 않으므로
  사후 조사가 가능하고, 봉인된 사본은 평면 실행도 파괴도 거부된다.
- `restore_last_known_good` 은 **LKG 스냅샷에서만** 복원하고 복원 후 다시 검사한다.
  복원해도 손상이면 그때가 `HUMAN_REQUIRED` 다.

### 자기 무결성

`harness/self_integrity.py` 는 Trust Boundary 등록 **전까지** executor 가 자기 파일
해시를 known-good 기준선과 대조한다. 상태는 셋이고 **"변조" 와 "판정 불가" 를 한 낱말로
접지 않는다** — 하나는 조사할 일이고 하나는 기준선을 기록할 일이다.

    OK · TAMPERED · UNVERIFIED

`TAMPERED` 는 **다른 내용을 실제로 봤을 때**만 나온다(해시 불일치 · 기준선에 있던 파일이
지금 없다). 기준선이 없거나·읽히지 않거나·대상이 기준선에 없으면 `UNVERIFIED` 다.

**누가 부르는가** — 검사 함수가 있는 것과 감지하는 것은 다르다.

| 자리 | 하는 일 |
|---|---|
| `promotion.promote()` | 파이프라인 0단계. `TAMPERED` 면 판정하지 않고 `RECOVERY_REQUIRED` |
| `promotion._snapshot()` | 모든 신규 LKG 경로의 공통 신뢰 검증 경계. 기존 LKG가 손상됐으면 정확한 adoption Review·Authority 없이는 provenance를 남기지 않는다 |
| `recovery.verify_control_plane()` | 여덟 축 중 `self_integrity` 축 (fail-closed) |

**검증이 기준선을 만들지 않는다.** `verify()` 는 `record()` 하지 않는다 — 없으면 만들어
주는 검사는 언제나 통과한다. 이미 기록된 canonical 저장소가 `TAMPERED` 또는
`UNVERIFIED` 라면 일반 `python -m harness.self_integrity --record` 는 거부된다.
현재 신뢰 루트 변경은 내용 주소가 붙은 adoption manifest, 실제 서로 다른
READ_ONLY_REPORT Reporter/Reviewer RuntimeAssignment, 현재 소스 지문, 그리고
Web HumanPrincipal의 `trust_root.adopt` 명령 receipt가 모두 일치해야 기록할 수 있다.
집중 시험 결과는 실제 실행 출력·소스 지문을 담은 아티팩트로 보존하고 기존
Company Session Evidence에 등록한다. Reviewer는 그 아티팩트 경로·해시를
직접 대조한다. 이전 Task #187의 FAIL은 보존하며, 발견된 내부 `_snapshot()`
우회는 공개·승격 경로가 공유하는 LKG 기록 경계에서 차단한다.
Task #191의 FAIL도 보존한다. LEGACY 승격은 검증·Review 전에 기존 source identity를
고정하고, promotion lock을 얻은 **후** 같은 source인지 CAS로 확인한다. 잠금 대기
중 다른 승격이 소스를 변경하면 옛 Review로 새 소스를 snapshot/apply하지 않는다.
Task #192의 FAIL도 보존한다. 같은 producer Task에 둘 이상의 candidate가 있어도
Review PASS는 재사용되지 않는다. 후보별 READ_ONLY_REPORT TaskResult·독립 Reviewer
RuntimeAssignment를 candidate ID·내용 해시·소스 지문에 결속하고 승격 시 다시 검증한다.
Web의 인증된 Founder 승인은 **기준선을 바로 기록하지 않는다**. 그 receipt를
검증하는 `python -m harness.trust_root_adoption apply <candidate_id> <receipt_id>`
만 기존 self-integrity 기록과 provenance가 남는 LKG snapshot을 호출한다.
실패하거나 소스가 바뀌면 이전 승인으로 새 바이트를 채택하지 않는다.

현재 Founder가 수용한 한계: `mutation_safety` canonical signature에서 `.git`
디렉터리 자체는 volatile이다. 정상 Git metadata 쓰기로 생기던 false positive를
피하는 대신 해당 signature 축은 `.git` 디렉터리 교체·mode·mtime 변화를
탐지하지 않는다. `.git/` 하위 내용은 이전부터 대상이 아니었으며 다른 소스,
self-integrity, protected-source 검사는 이 예외로 제외되지 않는다. Worker
Isolation은 계속 DEFERRED HARDENING이고 production 실행은 LEGACY이다.

등록은 1회 부트스트랩이 준비하고 **사람이 적용한다**:
`evolution/proposals/apply_trust_boundary_v1.py --check` 로 확인하고 `--apply` 로
적용한다. 에이전트가 헌법 파일을 고칠 수 없다는 것이 이 저장소의 Hard Constraint 이고
그 예외를 만들지 않는다. `semantics.ANCHORS` 확장은 그 스크립트가 하지 않는다 —
**Trust Boundary 의 의도된 범위** 변경이라 사람 판단 사안이다.

### 종료 코드

새 CLI 명령(`candidate` `promote` `promotions` `recover`)은 셋을 구분한다.

    0  성공 (승격됨 / 검증 통과)
    1  실패 (거부 / 오류)
    2  HUMAN_REQUIRED

`promotion.UNGATED_FUNCTIONS`(`apply_candidate` · `rollback` ·
`recover_incomplete`)는 게이트 없이 canonical 을 쓰는 함수다. **CLI 표면이 아니고**,
CLI 가 그것을 부르지 않음을 테스트가 AST 로 단언한다.

---

## Git 격리와 Rollback

하네스 코드(agent instructions, routing, context selection, retry strategy,
validation workflow)는 돌려 봐야 안다. 활성 저장소를 고치지 않고 **별도 worktree**
에서 baseline 과 후보를 같은 명령으로 돌린다.

워크트리와 도구 샌드박스는 **저장소 밖**(시스템 임시 디렉터리)에 만든다 — 안에 두면
코드 지문이 흔들려 진행 중 task 의 검증 근거가 무효가 된다. git 커밋이 하나도 없으면
격리를 만들 수 없으므로 그 사실을 알리고 멈춘다.

승격 기록에는 되돌리기에 필요한 넷이 남는다: `candidate_id`, `eval_result`,
`promotion_reason`, `commit_hash`. 되돌려도 승격 기록을 지우지 않고 `rolled_back`
으로 표시한다 — 되돌린 것도 이력이다.

---

## Hook 적용

`.claude/settings.json` 의 hook 은 세션 시작 시 로드된다. 바꾸면 Claude Code 를
재시작해야 적용된다. 등록된 이벤트: `PreToolUse`, `PostToolUse`,
**`PostToolUseFailure`**, `Stop`.

`PostToolUse` 는 도구 호출이 **성공했을 때만** 발화한다. 실패까지 기록하려면
`PostToolUseFailure` 를 함께 걸어야 한다 — 둘 다 걸려 있다.

<!-- Stable V1 canonical promotion verification. -->

<!-- Operational Durability V1.1 canonical promotion verification. -->
