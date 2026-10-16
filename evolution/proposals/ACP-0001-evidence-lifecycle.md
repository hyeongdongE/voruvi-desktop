# ACP-0001 — Evidence Lifecycle: REVIEWING 에서 증거를 다시 세울 길이 없다

> **상태: 진단은 유효. 제안(D안)은 폐기됐다. — 2026-08-20 사람 결정**
>
> 이 문서의 **§3~§5(원인 분석)와 §8(대안 비교)은 그대로 유효하다.**
> 그러나 §2 와 §4 가 제안한 **`REVIEWING → VERIFYING` 전이 신설(D안)은
> 채택하지 않는다.** 사람이 §8 의 **대안 C**(완료 시점 재검증)를 선택했다.
>
> 채택된 안: [`ACP-0002-completion-time-revalidation.md`](ACP-0002-completion-time-revalidation.md)
> 함께 채택된 절차: [`docs/EVIDENCE-HYGIENE.md`](../../docs/EVIDENCE-HYGIENE.md) (대안 A + B)
>
> 아래 D안 설계는 **기록으로 남긴다** — 왜 그것을 택하지 않았는지가
> ACP-0002 §10 의 근거이기 때문이다. 구현하지 마라.

이 문서는 사람이 채택 여부를 결정하기 위한 것이었다. 결정은 끝났다.

---

## 1. 변경 대상 파일 — **constitution-protected 파일은 0건이다**

`guard.inspect("Write", {...})` 를 직접 돌려 확인했다 (추측이 아니다):

| 파일 | 판정 | ACP-0001 이 건드리나 |
|---|---|---|
| `harness/states.py` | ALLOWED | **예** — `ALLOWED[REVIEWING]` 에 1개 추가 |
| `harness/tasks.py` | ALLOWED | **예** — 함수 1개 추가 |
| `harness/cli.py` | ALLOWED | **예** — 명령 1개 추가 |
| `harness/db.py` | ALLOWED | 아니오 (스키마 변경 없음) |
| `harness/validate.py` | **BLOCKED** (constitution) | 아니오 |
| `harness/gate.py` | **BLOCKED** (constitution) | 아니오 |
| `harness/fingerprint.py` | **BLOCKED** (constitution) | 아니오 |
| `harness/policy.py` · `guard.py` | **BLOCKED** (constitution) | 아니오 |
| `.claude/**` · `.git/hooks/**` · `.mcp.json` | **BLOCKED** (constitution) | 아니오 |

> reviewer 는 판정 문서 §B-3 에서 `states.py` 와 `cli.py` 를 헌법 파일로 적고
> "사람이 적용해야 한다"고 결론냈다. **그것은 사실과 다르다.**
> `policy.TRUSTED_HARNESS_PATHS` 에 그 둘은 없다. 다만 상태 기계를 바꾸는
> 변경이므로 사람 판단 사안으로 올리는 결론 자체는 유지한다.

DB 마이그레이션 없음. 새 의존성 없음. 새 파일 없음.

---

## 2. 현재 코드와 변경 후 코드

### 2-1. `harness/states.py` — 전이 1개 추가

```python
# 현재
    VERIFYING: frozenset({REVIEWING, FAILED, BLOCKED}),
    REVIEWING: frozenset({COMPLETED, FAILED, BLOCKED}),
    FAILED: frozenset({READY, BLOCKED}),
```

```python
# 변경 후
    VERIFYING: frozenset({REVIEWING, FAILED, BLOCKED}),
    #: REVIEWING -> VERIFYING 은 **증거 재수립 전용**이다.
    #: 구현을 다시 하는 길이 아니다 - 그 길은 여전히 FAILED -> READY -> RUNNING
    #: 뿐이고 attempts 를 쓴다. 여기로 돌아가는 것은 "같은 구현을 현재 지문에서
    #: 다시 증명한다" 는 뜻이며, 통과하지 못하면 FAILED 로 간다.
    REVIEWING: frozenset({COMPLETED, FAILED, BLOCKED, VERIFYING}),
    FAILED: frozenset({READY, BLOCKED}),
```

`NEXT_ACTION[REVIEWING]` 문구는 그대로 둔다 (정상 경로는 여전히 리뷰다).

### 2-2. `harness/tasks.py` — 함수 1개 추가 (기존 함수 수정 없음)

```python
def revalidate(
    conn: sqlite3.Connection, task_id: int, root: Path, actor: str = "orchestrator"
) -> sqlite3.Row:
    """REVIEWING -> VERIFYING. **증거 재수립 전용.**

    test 근거는 `test run` 만이 만들 수 있고 그것은 VERIFYING 에서만 돈다.
    그런데 REVIEWING 에서 지문이 바뀌면 근거가 STALE 이 되고 돌아갈 길이
    없다. 그래서 없는 결함으로 반려하는 것 말고는 방법이 없었다.

    attempts 를 올리지 않는다. attempts 는 **구현 시도** 횟수이지 증거 갱신
    횟수가 아니다. 구현을 고치려면 여전히 반려 -> retry -> start 를 거쳐야
    하고 그때 attempts 를 쓴다.
    """
    task = resolve_task(conn, task_id)
    if task["status"] != states.REVIEWING:
        raise TaskError(
            f"task #{task_id} 는 {task['status']} 다. 증거 재수립은 REVIEWING 에서만 한다.\n"
            f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
        )

    current = fingerprint.worktree_fingerprint(root)
    row = conn.execute(
        "SELECT fingerprint FROM runs"
        " WHERE task_id = ? AND kind = 'test' AND result = 'pass'"
        " ORDER BY id DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is not None and row["fingerprint"] == current:
        raise TaskError(
            f"task #{task_id} 의 test 근거는 현재 지문({current[:12]})에서 유효하다. "
            f"다시 세울 것이 없다 - 그대로 리뷰를 받아라."
        )

    was = row["fingerprint"][:12] if row is not None else "없음"
    return transition(
        conn, task_id, states.VERIFYING, actor,
        f"증거 재수립: {was} -> {current[:12]}",
    )
```

### 2-3. `harness/cli.py` — 명령 1개 추가

```python
def cmd_task_revalidate(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.id)
    updated = tasks.revalidate(conn, task["id"], _root())
    print(f"task #{task['id']} → VERIFYING (증거 재수립, 시도 "
          f"{updated['attempts']}/{updated['max_attempts']} 그대로)")
    print(f"  `python -m harness test run --task {task['id']}` 로 다시 증명하라.")
    return 0
```

```python
    # 서브파서 등록 (t7 = retry 바로 뒤)
    t7b = task.add_parser(
        "revalidate",
        help="REVIEWING → VERIFYING (증거 재수립 전용, attempts 소모 없음)")
    t7b.add_argument("id", type=int, nargs="?")
    t7b.set_defaults(fn=cmd_task_revalidate)
```

**`--command` 인자를 주지 않는다.** 이유는 §6-4.

---

## 3. 정확한 root cause

**증거 생산이 구현 진행의 부수효과로만 모델링돼 있다.**

test 근거를 만드는 유일한 통로는 `cmd_test_run` 이고, 그것은 VERIFYING 에서만
돈다. VERIFYING 에는 RUNNING 에서만 들어갈 수 있고, RUNNING 에는 READY 에서
`start()` 로만 들어가며 그때 **attempts 가 +1** 된다
(`harness/tasks.py:284-291`).

그래서 **"증거의 신선도"와 "구현 시도 횟수"라는 서로 독립인 두 개념이 하나의
경로에 묶여 있다.** 증거만 다시 세우고 싶어도 구현을 다시 시도하는 문을 통과할
수밖에 없다.

여기에 두 번째 사실이 겹친다: 지문은 `git ls-files -c -o --exclude-standard` 가
돌려준 **ignore 되지 않은 파일 전부**의 내용 해시다
(`harness/fingerprint.py`). 제외는 `memory/` 와 하네스 상태 DB 둘뿐이다.
따라서 문서, 생성된 상태 export, **같은 워크트리에서 도는 다른 작업의 산출물**이
바뀌기만 해도 지문이 움직인다.

### 실증 (이번 세션에서 재현됨)

reviewer 가 task #77 을 판정하는 동안 지문이 `585e2722b233` → `40de62bb25eb` 로
움직였다. task #77 의 코드는 한 글자도 바뀌지 않았다. 원인은 오케스트레이터가
같은 워크트리에 만든 `evolution/portability/` 파일 2개다 (지문 대상 195 → 197개).

저장소를 바꾸지 않고 지문만 다시 계산해 확인했다:

```
tracked files: 197
current full fingerprint : 40de62bb25eb
  585e2722b233  <- 위 두 파일을 '없던 것' 으로 두면 정확히 재현된다
```

### 증명되지 **않은** 것 — run#108 의 원인

run#108/#109 의 지문 `f5b1e9ca5521` 이 무엇 때문에 무효가 됐는지는 되짚지
못했다. `PROJECT_HANDOFF.md` · `company/ARCHITECTURE.md` ·
`company/snapshot.json` 을 테스트 시점 상태로 되돌린 조합 2³ 을 전부 계산했지만
어느 것도 `f5b1e9ca5521` 을 재현하지 않았다. **테스트 이후 소스 파일도 바뀌었을
수 있고, 그렇다면 그 STALE 은 정당하다.**

그래서 "#77 의 STALE 은 문서 변경 탓" 이라고 말하지 않는다. 말할 수 있는 것은
(a) 기전은 실재하며 리뷰 도중 재현됐다, (b) #77 구현은 현재 checkout 에서
독립 리뷰어가 직접 실행해 PASS 판정했다 — 이 둘뿐이다.

---

## 4. 왜 기존 Evidence Lifecycle 이 막히는지

| 사실 | 위치 |
|---|---|
| `test run` 은 VERIFYING 에서만 허용 | `harness/cli.py:335-339` |
| `ALLOWED[REVIEWING] = {COMPLETED, FAILED, BLOCKED}` | `harness/states.py:39` |
| `start()` 가 attempts +1 | `harness/tasks.py:284-291` |
| `complete` 는 build/regression 이 없거나 낡으면 **스스로 다시 돌린다** | `harness/cli.py:449-453` |
| `validate.collect()` 는 build 와 regression 만 돌린다 | `harness/validate.py:166-195` |
| `gate.evaluate()` 는 현재 지문의 test + review pass 를 요구 | `harness/gate.py:54-84` |

**비대칭이 핵심이다.** build 와 regression 은 자가 치유되는데 test 만 치유
경로가 없다. REVIEWING 에서 test 근거가 낡으면 남는 길은 셋뿐이다:

1. **있지도 않은 결함으로 `review fail`** → `retry` → `start`.
   CLAUDE.md 규칙 3("근거 없는 반려는 CLI 가 거부한다")과 정면 충돌하고,
   기록에 거짓 finding 을 남기며, attempts 를 태운다.
2. **사람 개입** (`task block` → `task unblock`). `unblock` 은
   `max_attempts = attempts + 1` 로 시도 예산까지 건드린다.
3. **바뀐 파일을 되돌린다.** 다른 작업의 산출물이면 불가능하다.

**정직하게 빠져나갈 길이 없다.** 이것이 결함이다.

---

## 5. Source Fingerprint / Runtime State Fingerprint / Artifact Lineage

ACP-0001 은 **지문을 쪼개지 않는다.** 세 개념은 이미 서로 다른 층에 있고,
이번 결함은 그중 어느 것도 건드리지 않아야 고쳐진다.

| 개념 | 지금 어디에 있나 | ACP-0001 이 하는 일 |
|---|---|---|
| **Source Fingerprint** | `fingerprint.worktree_fingerprint()` — ignore 되지 않은 파일 전부의 내용 해시 | **손대지 않는다** |
| **Runtime State Fingerprint** | 이미 분리돼 있다. `_workspace/` 는 `.gitignore` 대상이고 상태 DB 는 `EXCLUDED_PREFIXES` 에 있다. 지문 대상 197개 중 `_workspace/` 는 **0개** (직접 확인) | **할 일 없음** |
| **Artifact / Spec Lineage** | Company 층의 개념 (ProductSpec/DesignSpec → EngineeringResult). 현재 `EngineeringResult` v1 에 upstream 식별자가 **없다** | **범위 밖.** task #80(필드 추가) / #81(게이트가 대조) 의 일이다 |

### 왜 Source Fingerprint 를 쪼개지 않는가

"코드가 아닌 것은 지문에서 빼자" 는 직관은 이 저장소에서 **게이트에 구멍을 낸다.**
`tests/test_memory_boundary.py` 가 실제로 `CLAUDE.md` 의 크기를 단언하고,
`tests/test_hardening.py` · `test_guard.py` · `test_context.py` 도 문서 경로를
다룬다. `.md` 를 지문 밖으로 내보내면 **그 테스트들이 감시하는 대상이 지문 밖으로
나가** 고쳐도 검증이 무효화되지 않는다.

파일 단위 예외 목록(`company/snapshot.json` 만 제외 같은)도 답이 아니다.
이번 실증의 원인은 snapshot 이 아니라 `evolution/` 아래 **새로 생긴 파일**이었다.
예외 목록으로는 "앞으로 생길 파일"을 담을 수 없다.

그리고 `fingerprint.py` 는 헌법 파일이다. 제외 목록을 넓히는 것은 **게이트를
넓히는 것**이고, 그 파일 자신이 그렇게 적어 두었다.

→ 결론: 지문의 정의는 그대로 두고, **막힌 전이만 연다.**

---

## 6. freshness 와 Trust 의미가 약해지는가 — 아니다

### 6-1. 게이트는 그대로다
`harness/gate.py` 를 손대지 않는다. 완료는 여전히 **현재 지문에서 통과한
test 기록 + review 기록**을 요구한다. `REQUIRED_KINDS` 도, 지문 대조도 그대로다.

### 6-2. 지문의 정의도 그대로다
`harness/fingerprint.py` 를 손대지 않는다. 무엇이 증거를 무효화하는지에 대한
기준이 바뀌지 않는다.

### 6-3. 리뷰를 건너뛰는 경로가 생기지 않는다
지문이 바뀌면 **review 근거도 함께 무효**가 된다 (`gate.evaluate` 가 두 kind
모두 현재 지문으로 조회한다). 따라서 revalidate 후에는 test 뿐 아니라 **리뷰도
다시 받아야** 완료된다. 리뷰를 우회하는 문이 아니다.

### 6-4. 명령을 고정한다
revalidate 에는 `--command` 를 주지 않는다. task 에 기록된 `test_command` 만
쓴다. 자유 입력을 받으면 그것은 증거 재수립이 아니라 **증거 날조**다.

> **별건으로 보고할 기존 약점**: 현재 `cmd_test_run` 은 `--command` 를 받고
> `command = args.command or tasks.test_command(task)` 로 덮어쓴다
> (`harness/cli.py:341`). 즉 지금도 임의의 명령(`true` 등)의 종료 코드를
> `test` 근거로 기록할 수 있다. `runs.command` 에 남으므로 감사는 가능하지만
> 게이트는 막지 못한다. ACP-0001 이 만든 문제가 아니고, ACP-0001 은 이 모양을
> **따라 하지 않는다.** 이 인자를 없앨지는 별도 판단 사안이다.

### 6-5. FAILED 로 가는 문은 열지 않는다
`ALLOWED[FAILED]` 는 그대로 `{READY, BLOCKED}` 다. 반려된 것은 여전히
READY → RUNNING 을 거쳐야 하고 attempts 를 쓴다.

### 6-6. 재실행이 실패하면 지금과 같다
`cmd_test_run` 은 실패 시 FAILED 로 보낸다. revalidate 를 거쳐도 같다.

### 6-7. 남는 위험 (정직하게)
revalidate 는 **소스가 바뀌었는지 아닌지를 구분하지 않는다.** 구분하려면 지문을
소스/비소스로 쪼개야 하고 그것은 §5 의 이유로 하지 않는다.

따라서 이론상 "revalidate → 코드 수정 → test run" 을 반복해 attempts 를 태우지
않고 구현을 고칠 수 있다. 완화되는 지점은 셋이다:
(a) 매번 **실제 테스트가 돈다**, (b) 완료하려면 그 지문에서 **리뷰를 다시**
받아야 한다, (c) 리뷰어가 반려하면 그때 attempts 를 쓴다.
게이트가 요구하는 것은 그대로이므로 **완료 기준은 낮아지지 않는다.**
낮아지는 것은 "몇 번 만에 거기 도달했는가" 의 기록 정확도다.

이것이 이 제안의 유일한 실질적 대가다. 사람이 판단할 지점이다.

---

## 7. 임시 우회인가 근본 해결인가

**둘 다 아니고, 정확히는 이렇다.**

| 결함 | ACP-0001 의 성격 |
|---|---|
| REVIEWING 에서 증거를 다시 세울 정직한 경로가 없다 | **근본 해결.** 원인(증거 생산이 구현 진행에만 묶여 있음)을 직접 제거한다. |
| 문서·타 작업 산출물이 소스 지문에 섞인다 | **해결하지 않는다.** 완화도 아니다 — 그대로 둔다. |

두 번째를 고치려면 `fingerprint.py`(헌법)를 고쳐야 하고, 고치면 §5 의 이유로
게이트에 구멍이 난다. **그래서 의도적으로 고치지 않는다.** ACP-0001 이 하는
말은 "지문이 흔들리는 것은 정상으로 두되, 흔들린 뒤 정직하게 다시 증명할 길을
만든다" 이다.

즉 **증상이 아니라 원인을 고치지만, 고치는 원인은 둘 중 하나다.**

---

## 8. 더 작은 대안 — 사람이 고를 것

작은 것부터.

### 대안 A — 절차만 바꾼다 (코드 변경 0)
문서·snapshot 갱신을 `task verify` **이전**이나 `complete` **이후**에만 한다.

- 비용: 0. 위험: 0.
- 한계: **같은 워크트리에서 다른 작업이 도는 경우를 막지 못한다.**
  이번에 실제로 그렇게 깨졌다 (리뷰 도중 다른 작업이 파일 2개를 만들었다).

### 대안 B — 동시 작업을 워크트리로 격리 (코드 변경 0)
`harness/isolate.py` 와 `harness evolve isolate` 가 **이미 있다.**
리뷰 중인 task 와 무관한 작업은 별도 git worktree 에서 돌린다.

- 비용: 0 (기존 기능). 위험: 0.
- 한계: 사람과 에이전트가 규율을 지켜야 한다 (Soft constraint). 잊으면 재발한다.
- **A + B 를 먼저 시도해 볼 가치가 있다.** 둘 다 공짜다.

### 대안 C — `complete` 가 tests 도 자가 치유
build/regression 과 똑같이, tests 근거가 없거나 낡으면 그 자리에서
`test_command` 를 돌려 기록한다.

- 개념적으로 가장 작다 (이미 있는 규칙을 한 kind 더 적용).
- **막힌다: `harness/validate.py` 가 헌법 파일이다.** `cli.py` 에만 넣으면
  같은 규칙이 두 곳에 흩어져 나중에 어긋난다.
- 사람이 헌법 변경을 승인한다면 이쪽이 ACP-0001 보다 낫다.

### 대안 D — ACP-0001 (제안)
전이 1개 + 함수 1개 + 명령 1개. 헌법 파일 0건.

- 규율에 기대지 않는다 (Hard 하게 경로가 생긴다).
- 대가: §6-7 의 attempts 정확도.

### 권고
**A + B 를 즉시 채택**하고 (공짜이고 지금 재발을 막는다),
C 와 D 중 무엇을 할지는 "헌법 변경을 승인할 의사가 있는가" 로 가른다.
승인 의사가 있으면 **C 가 더 낫다** — 새 전이를 만들지 않고 기존 불변식을
한 kind 더 적용하는 것이기 때문이다.

---

## 9. Regression / Security 영향

### 9-1. 기존 테스트

`tests/test_states.py` 를 전부 읽고 확인했다. `ALLOWED[REVIEWING]` 을
**남김없이 단언하는 테스트는 없다.**

| 테스트 | ACP-0001 영향 |
|---|---|
| `test_all_eight_states_exist` | 없음 (상태를 추가하지 않는다) |
| `test_every_state_has_transition_table_and_hint` | 없음 |
| `test_happy_path` | 없음 (기존 경로 유지) |
| `test_completed_is_terminal` | 없음 |
| `test_cannot_skip_verification` | 없음 — `VERIFYING → COMPLETED` 는 여전히 False |
| `test_failed_returns_to_ready_not_to_running` | 없음 — `FAILED` 표 불변 |
| `test_blocked_reachable_from_every_non_terminal_state` | 없음 |
| `tests/test_audit.py:108` | 없음 — 교집합만 본다 (`& {COMPLETED}`) |

→ **깨지는 기존 테스트는 없다.** 다만 `test_cannot_skip_verification` 의 취지가
넓어지므로, "REVIEWING → VERIFYING 은 증거 재수립 전용" 을 단언하는 테스트를
새로 넣어야 한다.

### 9-2. 새로 필요한 테스트 (실패 케이스 포함)

1. 지문이 같으면 revalidate 가 **거부**된다.
2. REVIEWING 이 아닌 상태에서 revalidate 가 거부된다 (8개 상태 전부).
3. revalidate 후 `attempts` 가 **변하지 않는다**.
4. revalidate 후 `test run` 실패 → FAILED (retry 는 여전히 attempts 를 쓴다).
5. revalidate → test run pass → **리뷰가 없으면 `complete` 가 여전히 거부**된다.
6. revalidate 는 `transitions` 에 두 지문을 남긴다.
7. test 근거가 아예 없는 REVIEWING task 에서도 동작한다 (`row is None`).
8. `FAILED → VERIFYING` 은 여전히 불가능하다.

### 9-3. Security

| 축 | 영향 |
|---|---|
| 새 파일 쓰기 | 없음 |
| 새 subprocess | 없음 — `test run` 이 이미 하는 것을 재사용한다 |
| 사용자 입력이 shell 로 | **늘지 않는다.** revalidate 는 `--command` 를 받지 않는다. 기존 `test run --command` 의 `shell=True` 는 그대로이며 이 제안이 만든 것이 아니다 (§6-4) |
| `guard.py` / `policy.py` | 손대지 않는다 |
| 하네스 보호 우회 | 없음 — 게이트·지문 불변 |
| DB 마이그레이션 | 없음 (기존 `runs.fingerprint` 열만 읽는다) |
| 권한 상승 | 없음 |

`evolution/hardening/verify.py` 41건은 guard/policy 를 보므로 영향받지 않는다
(이 머신에서 현재 VERIFIED 41/41).

### 9-4. 이 제안과 무관하게 회귀가 지금 실패한다

이 머신에서 `python -m unittest discover -s tests -q` 는 **항상 실패한다**
(1379 tests, failures=1, `tests/test_guard.py`). 원인은 `harness/guard.py` 의
플랫폼 의존 경로 판정이고 `2e4c79b~1` 에서도 같다 —
**task #77 이전부터 있던 별개 결함**이다.
`evolution/portability/02-path-portability-analysis.md` 와
`apply_path_portability_fix.py` 가 그 건이다.

**그것이 적용되기 전에는 ACP-0001 을 채택하더라도 어떤 task 도 `complete` 할 수
없다.** 두 건의 순서는 포트abilty 수정이 먼저다.

---

## 결정 항목

1. 대안 A(절차) + B(워크트리 격리)를 채택하는가? — 공짜, 즉시 가능
2. C(헌법 `validate.py` 수정) 와 D(ACP-0001) 중 무엇인가? 아니면 둘 다 보류인가?
3. `test run --command` 를 없앨 것인가? (§6-4, 별건)
4. 포터빌리티 수정을 먼저 적용하는가? (§9-4, 다른 모든 것의 선행 조건)
