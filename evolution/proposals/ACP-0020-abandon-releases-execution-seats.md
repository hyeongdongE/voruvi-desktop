# ACP-0020 — 접힌 goal 이 실행 자리를 놓게 하기

> **상태: 적용됨 (2026-08-31). 사람이 적용했다.**
>
> 에이전트는 적용하지 않았다 — 헌법 파일이라 런타임이 막는다. 사람이
> `git apply` 를 확정 순서(`ACP-0020 -> ACP-0023 -> ACP-0024`)대로 실행했다.
>
> 적용 뒤 확인된 것 (goal #31 / task #158):
> canonical 전체 회귀 `Ran 2929 OK` (0 failure / 0 error) · trust_root 53 -> 55 ·
> `company/product/lineage.py` 와 `company/research/necessity.py` 가 도구 쓰기와
> **셸 쓰기 양쪽에서** DENY · self_integrity 기준선 재기록 후 OK.
>
> **아래 본문은 적용 전에 쓰인 그대로다.** 제안 시점의 근거와 측정을 기록으로
> 남기기 위해 고치지 않는다.
>
> | | |
> |---|---|
> | 분류 | 결함 수정 (실행 예산 회계 + 진단문) |
> | 대상 A | `harness/cli.py` — `cmd_goal_abandon` |
> | **pre-image sha256 (A)** | `8713517684f962c94e38106dd59d9b52461c0cf8fa0caf8d453e8a1a78f414fc` |
> | 대상 B | `harness/governor.py` — `_overrun_signals` 의 진단 문장 |
> | **pre-image sha256 (B)** | `29d247d286a09bdc1bc71eb4e42ee6c73339c16fc1bd3e88b40a3f3e37f2f532` |
> | 패치 | `ACP-0020-hunk-A-abandon-releases-seats.diff` · `ACP-0020-hunk-B-overrun-names-judged-pid.diff` |
> | 두 hunk 관계 | **서로 독립이다.** 하나만 적용해도 된다 |
> | 재현 | 아래 §재현 |
> | 출처 | Goal #26 (Pre-G1 실행 위생) / task #148. G0 파일럿 실측 F-18 |
> | 실측일 | 2026-08-27 |

### 왜 에이전트가 적용하지 못하나

`harness/cli.py` 는 헌법 파일이고 동시에 `promotion.JUDGEMENT_MODULES` 안에 있다.
후자 때문에 **승격 파이프라인으로도 자동 통과하지 않는다** — 그 목록에 있는 파일을
건드리는 candidate 는 다섯 축과 무관하게 `HUMAN_REQUIRED` 다. `harness/governor.py` 는
판정 폐포 밖이지만, 같은 사건을 다루는 두 hunk 를 갈라 두면 "무엇을 적용했는가" 가
흐려지므로 한 제안서에 묶었다.

---

## PROBLEM

`cmd_goal_abandon` 은 `goals` 표 한 줄만 고친다 (실측):

```python
conn.execute(
    "UPDATE goals SET status = 'abandoned', updated_at = ? WHERE id = ?",
    (db.now(), goal["id"]),
)
```

그 goal 의 task 는 손대지 않는다. 그래서 접힌 goal 의 `RUNNING` task 가 그대로 남고,
`governor.occupancy()` 는 그것을 **실행 자리의 바닥**으로 센다 (실측):

```python
running = {int(row[0]) for row in conn.execute(
    "SELECT id FROM tasks WHERE status = ?", (states.RUNNING,))}
```

**그 task 의 goal 이 접혔는지 묻지 않는다.** 따라서 접힌 실행이 자리를 영구히 차지한다.

### 실측 (G0 파일럿, 2026-08-27)

검증 명령 오타(`node --test <디렉터리>` 가 Node 22 에서 실패)로 engineering 을 재적재해
goal #24 를 접고 #25 를 만들었다. 그 뒤:

```
2026-08-27T05:15:11Z  task #119 (goal #24)  READY -> RUNNING
2026-08-27T05:21:24Z  goal #24 중단          (tasks 는 손대지 않는다)
2026-08-27T06:18:00Z  task #139  RUNNING -> BLOCKED
  budget limit: live_units — 지금 열려 있는 실행 자리가 5개다 (5/4).
  새 실행을 들이지 않는다. (실행 예산 소진)
2026-08-27T07:05:32Z  task #119  RUNNING -> BLOCKED   (사람이 손으로 막았다)

접은 뒤 RUNNING 으로 남은 시간   104분
접은 뒤 예산이 소진되기까지      57분
```

> **정정**: 이 절은 처음에 "45분간 RUNNING" 이라고 적었다. **틀렸다.** 45분에 가까운
> 실제 구간은 `06:18 ~ 07:05` 의 **48분**이고, 그것은 RUNNING 유지 시간이 아니라
> **조사가 틀린 가설에 머문 시간**이다. task #148 리뷰가 `harness transitions` 로
> 잡아냈다. 같은 수치가 hunk A 의 주석과 시험 문자열에도 박혀 있었고 셋 다 고쳤다.
> (task #148 의 완료 조건 6번에도 "45분" 이 적혀 있다 — planner 가 이 오류를 옮긴
> 것이다. 그 조건의 취지는 "F-18 실측을 근거로 적는다" 이므로 **정확한 수치로**
> 충족한다고 판단했다.)

**정상 task 세 건(#139 #141 #143)이 자기 결함이 아닌 이유로 멈췄고, BLOCKED 해제는
사람만 할 수 있으므로 자율 실행이 끝났다.** 그 셋에 의존하던 세 건(#140 #142 #144)도
연쇄로 멈춰 goal #25 는 `7 COMPLETED / 6 BLOCKED` 로 닫혔다.

### 배제된 가설 둘 (조사 과정에서 실제로 틀렸던 것)

**(가설 1) 거버너가 죽은 pid 를 살아 있다고 오판한다 — 틀렸다.**

조사자가 `ps -p 631553` 로 그 pid 의 부재를 확인하고 그렇게 결론지었다. 그러나 unit
기록을 직접 읽으면:

```
pid         631553    pid_key    starttime:66201255
anchor_pid  1223131   anchor_key starttime:16170019
durable.liveness(entry) -> ALIVE  "실행 주체가 살아 있다 — pid 1223131"
```

`durable.liveness()` 는 **닻(`anchor_pid`)** 이 있으면 그것을 본다
(`session_anchor()` 가 조상 사슬에서 닻을 찾지 못하면 `None` 이고, 그때는 취득
프로세스가 주체다 — 둘 다 정상이다). 그 함수의 docstring 이 이유를
적어 두었다 — *"닻이 있는 단위에서 취득 프로세스의 죽음은 정상이다 (명령 하나가 끝난
것뿐이다). 그것을 죽음의 근거로 쓰면 살아 있는 작업이 회수된다."* 닻 1223131 은 세션
프로세스이고 실제로 살아 있다. **판정은 설계대로 옳다.**

**(가설 2) unit 을 reclaim 해야 한다 — 틀렸다.**

닻이 살아 있으므로 회수 대상이 아니다. 그리고 `harness task block 119` 를 부르자
unit 이 정상적으로 놓였다: `실행 단위 u0119-a1-68182e3a 를 놓았다`.
**메커니즘(`_release_unit`)은 이미 있고, `cmd_goal_abandon` 이 그것을 부르지 않을 뿐이다.**

### 왜 조사가 48분 헤맸나 — hunk B 의 이유

폭주 신호 문장이 **판정하지 않은 pid** 를 지목한다 (실측):

```
폭주 신호 [lease_overrun] u0119-a1-68182e3a — lease 가 2637초 전에 끊겼는데
pid 631553 가 아직 살아 있다 (폭주선 600초). 되살릴 수 없는 실행이다.
```

판정에 쓰인 것은 닻 1223131 인데 문장은 취득 pid 631553 을 적는다. 조사자가 그 pid 를
확인하고 "거버너가 틀렸다" 고 **48분간** 믿은 것은 **진단문을 따라간 결과**다.
진단문이 틀린 곳을 가리키면 조사도 그리로 간다.

---

## 패치

### hunk A — `cmd_goal_abandon` 이 자리를 놓는다

접는 goal 의 미완료 task 를 사유와 함께 `BLOCKED` 로 보내고 그 task 가 쥔 실행 단위를
놓는다. **새 장치를 만들지 않는다** — `cmd_task_block` 이 이미 쓰는 두 걸음
(`tasks.block()` + `_release_unit()`)을 goal 크기로 도는 것뿐이다.

이미 `BLOCKED` 인 task 는 건너뛴다 (`states.ALLOWED` 상 `BLOCKED -> BLOCKED` 간선이
없다). `COMPLETED` 는 `pending` 에 애초에 들어오지 않는다 — 종료 상태를 되돌리면
기록이 거짓이 된다.

### hunk B — 진단문이 판정한 pid 를 적는다

`judged = entry.get("anchor_pid") or entry.get("pid")` 를 문장과 `detail` 에 쓰고,
취득 pid 는 `acquired_pid` 로 함께 남긴다. 닻이 있는 단위에서 취득 pid 가 죽어 있는
것은 정상이고, 그 사실이 기록에서 사라져서는 안 된다.

**메시지 문구 자체는 바꾸지 않았다** — `pid {…}` 자리의 값만 바뀐다. `durable.py` 가
비슷한 자리에 *"문장은 예전 그대로 둔다 — 다른 시험이 이 문장을 잰다"* 라고 적어 둔
전례를 따랐다.

---

### 경계 — 루프 도중 실패하면

`tasks.block()` 이나 `_release_unit()` 이 던지면 **앞선 task 는 이미 BLOCKED 로
커밋된 채 goal 은 아직 `abandoned` 가 아닌** 상태가 남는다. 같은 명령을 다시 부르면
이미 막힌 task 는 건너뛰고 나머지부터 이어서 닫히므로 **회복은 된다.** 다만 그때
사람이 보는 출력에는 어디까지 닫혔는지가 나오지 않는다 — 부분 실패를 모아 마지막에
알리는 것은 이 hunk 의 범위 밖으로 두었다 (사람이 적용 시 판단할 사안).

## 이 제안이 하지 **않는** 것

- `governor.occupancy()` 가 goal 상태를 묻게 고치지 않는다. 회계로 덮는 것은 원인
  (접는 절차가 정리하지 않는 것)을 남겨 둔 채 증상만 가린다
- `durable.reclaim` 을 CLI 로 열지 않는다. 가설 2 가 틀렸으므로 필요 없다
- `durable.liveness()` 를 고치지 않는다. 가설 1 이 틀렸으므로 필요 없다
- 새 상태·새 표·새 예산 축을 만들지 않는다. 이 사건은 durability 계층의 결함이
  아니라 **접는 절차의 빈칸**이다

## 적용

```bash
git apply evolution/proposals/ACP-0020-hunk-A-abandon-releases-seats.diff
git apply evolution/proposals/ACP-0020-hunk-B-overrun-names-judged-pid.diff
python -m unittest tests.test_acp_ghost_unit -q
python -m unittest discover -s tests -q          # 전체 회귀
```

두 hunk 는 독립이므로 하나만 적용해도 된다. `tests/test_acp_ghost_unit.py` 는
**적용 전이면 결함이 재현되는 것**을, 적용 후면 **재현되지 않는 것**을 확인한다
(`tests/test_durable.py::PendingPolicyPatchTest` 와 같은 조건부 방식).

## 재현 (적용 전)

임시 저장소에서 goal 하나를 만들고 task 를 착수시킨 뒤 접는다:

```
harness task start <id>        -> RUNNING, 실행 단위 ACTIVE
harness goal abandon --id <g>  -> goals.status = abandoned
그 뒤:  task.status            == RUNNING          (그대로다)
        durable.unit_for_task  is not None         (자리를 쥐고 있다)
        governor.occupancy()   가 그 task 를 센다
```

적용 후에는 셋 다 반대가 된다.

## 이 사건이 남긴 것 (Pre-G1 에서 이미 닫힌 부분)

- **사건 자체**: task #119 를 사유와 함께 막아 `live_units 0/4` 로 되돌렸다
- **재발 경로**: Company 쪽 재적재가 이전 적재를 닫도록
  `EngineeringAdapter` 의 `Runner` 이음매에 `cancel` 을 더했다 (goal #26 / task #145·#146).
  그것으로 **회사 루프는 이 ACP 없이도 막히지 않는다.** 이 제안은 하네스를 직접
  쓰는 다른 경로까지 닫는다
