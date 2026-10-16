---
name: harness-loop
description: 개발 작업을 Goal → Planner → Task → Implementer → Test → Reviewer → Fix → Re-test → Complete 루프로 끝까지 진행한다. 기능 추가, 버그 수정, 리팩터링처럼 "구현하고 검증해야 하는" 요청을 받았을 때 사용한다. 단순 질문, 코드 읽기, 설명 요청에는 쓰지 않는다.
---

# 하네스 개발 루프

너는 이 루프의 **오케스트레이터**다. 직접 구현하지 말고, 각 단계에 맞는 서브에이전트를
띄우고 상태를 진행시켜라. 상태는 SQLite(`_workspace/harness.db`)에 남는다.

```
Goal ─▶ Planner ─▶ Task(PLANNED→READY) ─▶ Implementer(RUNNING)
                                              │
                                              ▼
                                    Test(VERIFYING)
                                       │pass      │fail
                                       ▼          ▼
                              Reviewer(REVIEWING) FAILED ──▶ retry
                                 │pass    │fail      │
                                 ▼        ▼          ▼ 시도 소진
                            COMPLETED   FAILED    BLOCKED (사람 호출)
```

## 매 턴 시작 시

```bash
python -m harness status
```

`next_task` 의 `status` 와 `next_action` 이 다음에 무엇을 할지 알려준다. 추측하지 마라.

## 단계별

### 1. Goal

```bash
python -m harness goal new "<한 문장 목표>"
```

목표가 모호하면 여기서 사용자에게 물어라. 모호한 목표로 세운 계획은 전부 낭비다.

### 2. Plan — `planner` 서브에이전트

planner 가 계획 JSON 을 쓰고 `harness plan load` 로 등록한다.
등록된 task 목록을 사용자에게 보이고 범위가 맞는지 확인한 뒤 진행하라.

```bash
python -m harness board     # goal 전체 진행 현황
```

### 3. Implement — `implementer` 서브에이전트

착수 전에 컨텍스트 브리프를 만들어 서브에이전트에게 넘겨라. 프로젝트 전체를
설명하지 말고 이것만 주면 된다:

```bash
python -m harness context --task <id> --out _workspace/context/task-<id>.md
```

```bash
python -m harness task next     # 다음에 처리할 task
```

implementer 에게 **task id 하나만** 넘겨라. 여러 개를 한꺼번에 시키지 마라.
implementer 가 `task start` → 구현 → `task verify` → `test run` 까지 수행한다.

### 4. Test

`test run` 이 종료 코드로 자동 전이시킨다:
pass → **REVIEWING**, fail → **FAILED**.

### 5. Review — `reviewer` 서브에이전트

reviewer 가 7개 항목(acceptance / correctness / regression / architecture /
security / error handling / test quality)을 검사하고 판정한다.
**implementer 를 띄웠던 것과 별개의 서브에이전트로 띄워라.** 같은 맥락에서 판정하면
독립적인 검토가 아니다.

### 6. Fix → Re-test

```bash
python -m harness task retry <id>    # FAILED → READY
```

지적사항을 implementer 에게 넘겨 고치고 **3번부터 다시** 한다.
코드를 고치는 순간 코드 지문이 바뀌어 이전 통과 기록이 무효가 되므로,
Re-test 와 Re-review 를 건너뛸 방법은 없다.

`retry` 가 BLOCKED 를 반환하면 자동 시도 한도(`max_attempts`)에 도달한 것이다.
**더 시도하지 말고 사용자에게 상황과 지금까지의 지적사항을 보고하라.**

### 7. Complete

```bash
python -m harness complete --task <id>
```

네 항목(**acceptance / build / tests / regression**)을 모두 통과해야 COMPLETED 가 된다.
build/regression 근거가 없으면 `complete` 가 직접 실행한 뒤 판정한다.
미리 보고 싶으면 `python -m harness validate --task <id>`.

네 근거는 모두 현재 코드 지문에서 나온 것이어야 한다. 완료되면 의존하던 task 들이
자동으로 READY 가 된다. 남은 task 가 있으면 3번으로.

## 상태 확인 명령

```bash
python -m harness board                # goal 진행 현황 + 다음 할 일
python -m harness task show <id>       # task 상세, 지적사항, STALE 표시
python -m harness findings --task <id> # 리뷰 지적사항 전체
python -m harness transitions --task <id>  # 상태 전이 이력
python -m harness gate --task <id>     # 완료 가능 여부만 확인 (부작용 없음)
```

## 7-b. 배운 것을 남긴다 (완료 직후)

검증된 것만 남긴다. **추측은 저장하지 않는다.**

```bash
# 실제로 통과한 run 을 근거로
python -m harness memory add episodic <slug> "<무슨 일이 있었고 어떻게 끝났나>"   --evidence-type test --ref "run:<test run id> run:<review run id>" --scope <경로> --task <id>
```

- 저장소에서 확인되는 사실 → `semantic`, `--evidence-type repo_fact --ref file:경로#문자열`
- **같은 방법이 두 번 이상 통했을 때만** → `procedural`,
  `--evidence-type repeated_pattern --ref "run:.. run:.. task:.."`
- 남길 만한 것이 없으면 남기지 마라. 기억은 많을수록 좋은 것이 아니다.

## Goal 을 접어야 할 때

요구사항이 바뀌었거나 더 진행하지 않기로 했다면:

```bash
python -m harness goal abandon --reason "<왜 접는가>"
```

**완료와 중단은 다른 상태로 기록된다.** 접은 것을 완료라고 보고하지 마라.

## Hard Constraint — 시도해도 막힌다

아래는 프롬프트로 우회할 수 없다. Hook 이 도구 호출 자체를 거부한다.

- 헌법 파일 수정 (`.claude/settings.json`, `.claude/hooks/**`, `harness/policy.py`,
  `guard.py`, `gate.py`, `validate.py`) — 읽기는 허용
- 위험한 `rm`, git force push, 프로젝트 밖 쓰기
- 자격증명 파일 읽기/전송, 비밀 환경변수 출력
- 테스트 파일 삭제, 테스트 개수를 줄이는 덮어쓰기, skip 추가
- `--no-verify`, `core.hooksPath` 변경 등 보안 검사 제거
- **상태 DB 직접 조작** (`sqlite3 harness.db "UPDATE tasks ..."`)

차단당하면 우회하려 들지 말고 **사용자에게 무엇이 왜 막혔는지 보고하라.**
정말 필요한 변경이면 사람이 직접 한다.

## 절대 하지 않는 것

- 게이트가 막았는데 사용자에게 "완료했다" 고 말하는 것
- BLOCKED 된 task 를 사람 확인 없이 `task unblock` 으로 풀고 계속 돌리는 것
- 실패하는 테스트를 지우거나 skip 처리해서 통과시키는 것
- reviewer 역할을 오케스트레이터가 대신 판정하는 것
- 보호된 파일(`.claude/settings.json`, `.claude/hooks/`, `harness/gate.py`)을 고쳐
  게이트를 완화하는 것 — hook 이 막는다. 필요하면 사람에게 근거를 설명하라.

## 테스트 품질 점검 (p-0002)

리뷰에서 `test_quality/major` 지적이 서로 다른 task 2건에서 반복됐다. 두 번 다
"테스트가 있긴 한데 통과만 시킨다" 는 문제였다. reviewer 에게 넘기기 전에 아래를
직접 확인하라.

- **실패 케이스가 없다면 그 테스트는 아직 아무것도 증명하지 않는다.**
  정상 입력만 넣은 테스트는 구현이 틀려도 통과한다. 잘못된 입력에 대해
  무엇이 일어나야 하는지 적은 테스트를 함께 써라.
- **`validation_requirements.checks` 를 다시 읽어라.** 계획이 요구한 항목이 거기
  적혀 있다. 요구한 검사가 없다는 지적이 이미 두 번 나왔다.
- **불변식을 주장하려면 깨질 만한 입력을 넣어야 한다.** 정상 문자열만 검사한다면
  그 불변식은 검사된 적이 없는 것이다. 개행, 앞뒤 공백, 빈 값, 경계값을 넣어
  실제로 깨지는지 확인하고, 표현할 수 없는 입력은 거부되는지도 확인하라.
- 테스트가 무엇을 증명하는지 한 줄로 말할 수 없으면 그 테스트는 지우지 말고 다시 써라.

## 오류 메시지 점검 (p-0003)

리뷰에서 acceptance/blocker 지적이 서로 다른 task 2건에서 반복됐다. 두 번 다
"기준은 충족했는데 그 방식이 기준을 만족하지 않는다" 는 문제였다.

- **예외 메시지는 무엇이 틀렸는지 알려줘야 한다.** 입력이 무엇이었고 어떤 형식을
  기대했는지 없이 'invalid' 만 던지면 호출자는 고칠 수 없다.
- **불변식을 주장했으면 그 불변식이 깨지는 입력을 직접 넣어 보라.** round-trip 이
  유지된다고 적었으면 후행 개행처럼 깨질 만한 값으로 확인하라.
- acceptance criteria 를 한 줄씩 짚으며 "어디서 충족되는가" 를 말할 수 없으면
  아직 끝난 것이 아니다.
