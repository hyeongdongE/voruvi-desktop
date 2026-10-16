"""런타임 안전장치 — **예산·폭주·정지**. 실행이 스스로 멈출 수 있게 한다.

## 무엇을 푸는가 (실측된 문제)

`harness/durable.py` 는 죽은 실행을 되살린다. 그러나 그 모듈이 스스로 적어 둔
한계 중 하나가 이것이다 — **"살아 있지만 멈춘(hang) worker 는 회수하지
않는다."** 판정 규율상 프로세스가 살아 있으면 `ALIVE` 이고, `ALIVE` 인 단위는
영원히 그 자리에 있어도 된다. 되살리는 장치는 있는데 **멈추는 장치가 없다.**

그리고 재시작에는 위층 예산이 없다. `attempts` 는 `tasks.start()` 가 올리지만
`tasks.transition(..., attempts=0)` 을 부르는 셸 명령은 `guard.inspect` 에서
ALLOW 다 (실측 — `durable` 의 한계 절이 이미 적어 둔 사실이다). 즉 시도 예산을
되돌리며 같은 task 를 무한히 다시 시작하는 고리가 **지금 열려 있다.**

이 모듈은 그 둘을 닫는다. 세 장치이고 셋 다 자기 숫자를 갖는다.

    budget governor   측정 가능한 축 셋에 한도를 걸고, 넘으면 **들이지 않는다**
    runaway 탐지      무엇을 폭주로 볼지 숫자로 선언하고, 그 숫자로 판정한다
    kill switch       등록된 자손 하나를 신원 확인 뒤에 멈춘다

## 잴 수 없는 것을 기준으로 삼지 않는다

이 하네스에는 **토큰도 돈도 재는 자리가 없다.** 실측: `harness/db.py` 의 스키마
전체(`goals`·`tasks`·`runs`·`transitions`·`tool_trace`·`events`·`memories` …)에
token·cost·usd 를 담는 **열이 하나도 없다** (시험
`the_axes_we_cannot_measure_are_not_invented` 가 그 사실 자체를 잰다).
`harness/*.py` 에서 `token` 이라는 낱말이 나오는 자리는 전부 다른 뜻이다 —
텍스트 토큰화(`context.py`·`evolve.py`·`cli.py`·`plane.py`), 비밀값
마스킹(`redact.py`·`policy.py`·`tools.py`), 신뢰 평면의 인증
토큰(`trust_monotonic.py`), 디자인 색 토큰(`semantics.py`). **LLM 토큰을 세는
자리는 하나도 없다.** 그래서 이 모듈에는 비용 한도가 없다 — 계량기가 없는
한도는 한도가 아니라 장식이고, 장식은 지켜지는 척하면서 아무것도 막지 않는다.

대신 **오늘 실제로 잴 수 있는 것**만 축으로 삼는다.

    starts            그 task 의 `→ RUNNING` 전이 개수          (DB)
    running_seconds   마지막 `→ RUNNING` 이후 흐른 벽시계 시간   (DB)
    live_units        지금 실행 중인 자리의 개수                 (DB ∪ 원장)
    starts_rate       한 창(window) 안의 `→ RUNNING` 개수        (DB)
    lease_overrun     lease 만료 뒤에도 살아 있는 시간           (원장 + /proc)
    descendants       한 pid 아래 살아 있는 자손 프로세스 수      (/proc)

## 숫자는 어디서 왔는가 (전부 이 저장소에서 잰 값이다 — 실측 2026-08-26)

핀으로 박은 리터럴이고, 근거는 상태 DB 의 645건 전이 기록과 회귀 실행의
프로세스 표본이다. 근거를 댈 수 없는 수는 넣지 않았다. 상태 DB 는 계속
자라므로 이 관측치들은 **그날의 값**이다 — 수를 다시 정할 때는 다시 재라.

    MAX_STARTS_PER_TASK    16   구조 상한: 3(기본 max_attempts) + 5(MAX_RECLAIMS)
                                + 8(MAX_PROVIDER_RETRIES). 정상 경로로 이 수를
                                넘을 방법이 없다. 관측 최대는 4다(task #94).
    MAX_RUNNING_SECONDS 14400   관측된 93개 RUNNING 스팬의 최대는 7,646초(task
                                #100), 중앙값 842초다. 4시간은 관측 최대의
                                1.88배다. 3시간(1.41배)은 여유가 얇고 8시간은
                                하루 작업을 통째로 덮어 아무것도 막지 못한다.
    MAX_LIVE_UNITS          4   관측된 동시 RUNNING task 의 최대는 **1**이다
                                (645건 전이를 시간순으로 접어서 잰 값). 1로
                                굳히면 사람이 둘을 병렬로 미는 순간 하네스가
                                막고, 그것은 이 모듈이 결정할 일이 아니다.
                                관측의 4배를 상한으로 둔다.
    RUNAWAY_STARTS          6   같은 600초 창 안의 `→ RUNNING` 최대 관측치는
                                2다. 3배를 폭주선으로 잡는다. 예산 상한(16)보다
                                한참 아래이므로 **폭주가 먼저 걸린다** — 그것이
                                탐지와 예산을 따로 두는 이유다.
    RUNAWAY_WINDOW_SECONDS 600  `durable.DEFAULT_LEASE_SECONDS`(300)의 2배.
    RUNAWAY_OVERRUN_SECONDS 600 같은 값. heartbeat 는 lease 를 300초씩 다시
                                세우므로, 만료 뒤 600초까지 살아 있다는 것은
                                갱신을 세 번 놓쳤다는 뜻이다. 하나를 놓치는
                                것은 느린 것이고 셋을 놓치는 것은 멈춘 것이다.
    RUNAWAY_DESCENDANTS    16   실측(20ms 표본): #114 이전 판의 `test_durable`
                                + `test_recovery` 371개를 도는 동안 프로세스
                                트리의 최대 크기는 4(자신 + 자손 3)였다 — 60회
                                경합 시험이 포함된 값이다. 16은 그 5배다.
                                (지금 판의 전체 회귀 2,730개를 같은 방법으로
                                재면 13이지만, 그 값에는 이 폭주선을 재려고
                                시험이 **일부러** 세우는 16짜리 나무가 섞여
                                있다 — 하네스 자신이 만든 수가 아니다.)

## 셋은 서로 다른 사건이다 (기록이 그것을 말해야 한다)

한도 소진·폭주·정지를 한 낱말로 적으면, 나중에 "무엇이 이 실행을 멈췄는가" 에
답할 수 없다. 그래서 **세 종류**로 적는다.

    BUDGET_EXHAUSTED   한도가 찼다. 새 실행을 들이지 않는다.
    RUNAWAY            숫자가 폭주선을 넘었다. 아직 아무것도 죽이지 않았다.
    KILLED             등록된 자손 하나에 신호를 보냈다.

적히는 자리도 셋이다 — (1) append-only 원장 `_workspace/execution/governor.jsonl`
(`durable` 의 journal 과 같은 규율: `flock` 으로 읽기-덧쓰기를 묶고, `fsync`
하고, 앞 줄의 서명을 먹는 사슬로 잇는다), (2) 실행 단위 기록의 `events`,
(3) task 상태가 바뀌는 사건은 DB 전이 note (`BUDGET_NOTE_PREFIX` ·
`RUNAWAY_NOTE_PREFIX`). 세 접두사는 서로의 접두사가 아니다 — 하나를 세는
질의가 다른 하나를 세면 두 사건이 같은 사건이 된다.

## fail-closed 의 방향은 질문마다 다르다

`durable` 은 "판정하지 못하면 살아 있는 것으로 본다" 로 닫는다. 이 모듈은
질문이 둘이라 방향도 둘이다. 규칙은 하나다 — **틀릴 때 덜 실행되는 쪽으로
틀린다.**

    새 실행을 들일까?   재지 못하면 **거부한다.** 셀 수 없는 실행을 들이면
                        예산은 그 순간부터 아무것도 재지 않는다.
    도는 것을 죽일까?   재지 못하면 **죽이지 않는다.** 폭주라고 말할 근거가
                        없는데 죽이면, 그것은 안전장치가 아니라 사고다.

## kill switch 는 새 능력을 열지 않는다

`recovery` 의 규율을 **그대로** 쓴다. 같은 질문에 더 약한 답을 새로 만들면
약한 쪽이 통로가 되기 때문이다.

    recovery._assert_pid          pid 의 모양
    recovery.process_identity     신원 = `/proc/<pid>/stat` 22번 필드(시작 시각)
    recovery._assert_descendant   **이 프로세스의 자손인가** — 신호 직전에 다시 묻는다
    recovery.ALLOWED_SIGNALS      보낼 수 있는 신호 (TERM·KILL·INT) 밖은 거부
    recovery.PROC_DIR             신원을 읽는 자리 (없으면 아무것도 죽이지 않는다)

`pkill` 류는 쓰지 않는다. 이름·패턴으로 프로세스를 고르는 순간 무엇을 죽일지
이쪽이 모르게 된다 — 이 저장소에는 `pkill -f "unittest discover"` 가 무관한
세션의 회귀 프로세스를 죽인 사고가 있고, 그 재발 방지가 `recovery` 의 저 관문이다.

## 이 모듈이 강제하지 못하는 것 (한계 — 문장마다 실측이다)

- **이제 실행 경로가 지나간다** (ACP-0011). `harness/cli.py` 가
  `task start` 에서 `governed_acquire()` 와 `detect()` 를, `exec supervise`
  에서 `supervise()` 를 부른다. 부르는 곳은 `cli.py` **하나**이고 그 파일은
  canonical 관문 파일이다 (실측: 시험
  `test_only_the_cli_and_execution_authority_call_this_module`).
  그 전까지 이것은 **부를 수 있는 판정**이었지 지나가는 관문이 아니었다.
- **예산은 시작을 막지 못하고 lease 를 막는다.** `attempts` 를 올리는 자리도
  `RUNNING` 으로 보내는 자리도 `tasks.start()` 하나이고 `tasks.py` 는 헌법
  파일이다. 그래서 `enforce()` 가 막는 것은 **실행 단위 취득**이고, 넘친
  task 는 `tasks.block()` 으로 사람 앞에 세운다 (`BLOCKED` 해제는
  `tasks.unblock()` 이고 그 함수가 전이 actor 를 `"human"` 으로 못박는다).
  `HUMAN_REQUIRED` 를 쓰지 않고 `max_attempts` 도 올리지 않는다.
- **`live_units` 의 바닥은 DB 이고 원장은 그 위에만 더한다.** 셈은
  `tasks.status = RUNNING` 인 행 수에서 시작하고, 원장(`_workspace/execution/`)
  이 말하는 ACTIVE 단위 중 **DB 가 RUNNING 이라고 말하지 않는 task 의 것**만
  더한다. 그래서 원장 파일을 지워도 셈은 DB 아래로 내려가지 않는다 (실측:
  시험 `deleting_the_ledger_does_not_lower_the_occupancy_floor`). 읽지 못한
  원장 파일이 하나라도 있으면 `durable._assert_readable` 이 셈 자체를
  거부하므로, 그 상태에서는 새 실행이 들어오지 못한다.
- **사건 원장이 손상되면 사건을 적지 못한다 — 그러면 판정도 나가지 못한다.**
  `enforce()` 는 거부를 **적고 나서** 던지므로, 원장이 깨져 있으면
  `BudgetExhausted` 가 아니라 `GovernorError` 가 나온다 (실측: 시험
  `a_damaged_ledger_still_refuses_admission`). 어느 쪽이든 **들이지 않는다**
  는 점은 같지만, 부르는 쪽이 두 예외를 구분한다면 그 차이를 알고 있어야
  한다. 기록할 수 없는 결정을 조용히 통과시키지 않는 쪽을 골랐다.
- **폭주 탐지는 `/proc` 위에 서 있다.** `/proc` 이 없으면 `descendants` 축은
  신호를 내지 않는다 (실측: 시험 `a_platform_without_proc_reports_no_runaway`).
  기능이 조용히 넓어지는 것보다 조용히 닫히는 것이 낫다 — `durable` 이
  `/proc` 없는 플랫폼에서 아무것도 회수하지 않는 것과 같은 방향이다.
- **죽은 단위는 폭주가 아니다.** `lease_overrun` 은 **살아 있는** 단위에만
  붙는다. 죽은 단위는 `durable.reclaim()` 의 일이고, 이 모듈이 그 판정을 다시
  하지 않는다 (실측: 시험 `a_dead_unit_is_reclaim_work_not_runaway_work`).
- **kill 은 그 프로세스가 만든 것을 되돌리지 못한다.** 신호를 보낼 뿐이고,
  그 프로세스가 하던 side effect 가 어디까지 갔는지는 `durable` 의 journal 이
  `OPEN` 으로 남긴다. 그 자리를 푸는 것은 관찰(`resolve_open`)이지 이 모듈이
  아니다.
- **자손이 아닌 것은 멈추지 못한다.** Supervisor 를 재시작하면 그전에 띄운
  실행은 더 이상 자손이 아니고, 그러면 이 kill switch 로는 멈출 수 없다
  (실측: 시험 `the_kill_switch_refuses_a_process_it_did_not_spawn` 이 실제로
  고아 프로세스 하나를 만들어 거부를 단언한다). 멈추지 못하는 것이 엉뚱한
  것을 멈추는 것보다 낫다.
- **"멈췄다" 는 `/proc` 이 답한다 — 그리고 거두는 것은 이 모듈의 일이 아니다.**
  신호를 보낸 뒤 신원이 사라지거나 상태가 `Z`(zombie) 가 되면 멈춘 것으로
  본다. 좀비를 함께 세는 이유는 실측이다: 자식을 `wait()` 로 거두지 않으면
  `/proc/<pid>/stat` 은 계속 남고 시작 시각도 그대로여서, 신원만 보면
  **죽은 프로세스가 영원히 살아 있는 것으로 읽힌다** (시험
  `a_terminated_child_that_was_not_reaped_still_counts_as_stopped`). 거두는
  것은 그 자식을 띄운 쪽의 일이다.
- **한도는 실행을 잘게 쪼개는 것을 막지 못한다.** 축이 task 하나이므로, 같은
  일을 task 여럿으로 나누면 각각이 새 예산을 받는다. 이 모듈은 goal 단위
  예산을 갖고 있지 않다 — 그 축을 재려면 goal 의 벽시계 시간을 무엇으로 볼지
  부터 정해야 하고, 지금 DB 의 goal 행에는 `created_at`·`updated_at` 뿐이라
  "실행에 쓴 시간" 과 "사람이 자리를 비운 시간" 이 구분되지 않는다 (실측:
  first RUNNING → COMPLETED 로 재면 최댓값이 53,336초인데, 같은 task 의
  RUNNING 스팬 합은 그보다 훨씬 작다).
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db, durable, recovery, states, tasks

__all__ = [
    "GovernorError",
    "BudgetExhausted",
    "STARTS",
    "RUNNING_SECONDS",
    "LIVE_UNITS",
    "BUDGET_AXES",
    "STARTS_RATE",
    "LEASE_OVERRUN",
    "DESCENDANTS",
    "RUNAWAY_AXES",
    "MAX_STARTS_PER_TASK",
    "MAX_RUNNING_SECONDS",
    "MAX_LIVE_UNITS",
    "LIMITS",
    "RUNAWAY_STARTS",
    "RUNAWAY_WINDOW_SECONDS",
    "RUNAWAY_OVERRUN_SECONDS",
    "RUNAWAY_DESCENDANTS",
    "THRESHOLDS",
    "KILL_GRACE_SECONDS",
    "KILL_POLL_SECONDS",
    "KILL_SIGNAL",
    "ESCALATION_SIGNAL",
    "ADMITTED",
    "REFUSED",
    "BUDGET_EXHAUSTED",
    "RUNAWAY",
    "KILLED",
    "EVENT_KINDS",
    "BUDGET_NOTE_PREFIX",
    "RUNAWAY_NOTE_PREFIX",
    "KILL_NOTE_PREFIX",
    "NOTE_PREFIXES",
    "LEDGER_NAME",
    "Decision",
    "Signal",
    "ledger_path",
    "record_event",
    "events",
    "event_counts",
    "db_event_count",
    "start_count",
    "start_times",
    "running_since",
    "running_seconds",
    "occupancy",
    "descendant_pids",
    "process_state",
    "measure",
    "admit",
    "enforce",
    "governed_acquire",
    "detect",
    "is_runaway",
    "assert_killable",
    "kill_unit",
    "supervise",
]


# ------------------------------------------------------------------- 어휘

#: 예산의 축. 셋 다 오늘 이 저장소에서 실제로 재는 값이다.
STARTS = "starts"                    #: `→ RUNNING` 전이 개수 (DB)
RUNNING_SECONDS = "running_seconds"  #: 마지막 `→ RUNNING` 이후 벽시계 초 (DB)
LIVE_UNITS = "live_units"            #: 지금 실행 중인 자리 수 (DB ∪ 원장)
BUDGET_AXES = (STARTS, RUNNING_SECONDS, LIVE_UNITS)

#: 폭주 신호의 축.
STARTS_RATE = "starts_rate"          #: 한 창 안의 재시작 수 (DB)
LEASE_OVERRUN = "lease_overrun"      #: lease 만료 뒤에도 살아 있는 초 (원장 + /proc)
DESCENDANTS = "descendants"          #: 한 pid 아래 자손 프로세스 수 (/proc)
RUNAWAY_AXES = (STARTS_RATE, LEASE_OVERRUN, DESCENDANTS)

#: task 하나가 받을 수 있는 `→ RUNNING` 전이의 총 개수.
#: 3(기본 max_attempts) + 5(`durable.MAX_RECLAIMS`) + 8(`durable.MAX_PROVIDER_RETRIES`).
#: 정상 경로로는 이 수를 넘을 방법이 없다 — 넘었다면 시도 예산을 우회해 다시
#: 시작한 것이고, 그 우회로는 지금 셸에 열려 있다(모듈 docstring 참고).
#: 관측 최대는 4다(`_workspace/harness.db`, 645건 전이).
MAX_STARTS_PER_TASK = 16

#: 한 실행 스팬(마지막 `→ RUNNING` 이후)이 쓸 수 있는 벽시계 초.
#: 관측된 93개 스팬의 최대 7,646초 · 중앙값 842초. 4시간은 최대의 1.88배다.
MAX_RUNNING_SECONDS = 14400

#: 동시에 열려 있어도 되는 실행 자리 수. 관측 최대는 1이고 그 4배로 둔다.
MAX_LIVE_UNITS = 4

#: 축 이름 → 한도. `enforce()` 가 이 표만 보고 판정한다 — 한도가 코드 여기저기에
#: 흩어지면 "지금 한도가 얼마인가" 에 답이 둘이 된다.
LIMITS = {
    STARTS: MAX_STARTS_PER_TASK,
    RUNNING_SECONDS: MAX_RUNNING_SECONDS,
    LIVE_UNITS: MAX_LIVE_UNITS,
}

#: 폭주선. 같은 창 안의 재시작이 이 수 **이상**이면 폭주다. 관측 최대 2의 3배.
RUNAWAY_STARTS = 6

#: 재시작을 세는 창(초). `durable.DEFAULT_LEASE_SECONDS`(300)의 2배.
RUNAWAY_WINDOW_SECONDS = 600

#: lease 가 만료된 뒤에도 살아 있는 시간이 이 초 **이상**이면 폭주다.
#: heartbeat 갱신을 세 번 놓친 것과 같다.
RUNAWAY_OVERRUN_SECONDS = 600

#: 한 pid 아래 자손이 이 수 **이상**이면 폭주다. 실측: #114 이전 판의 회귀
#: 371개를 도는 동안 프로세스 트리 최대 크기는 4(자신 + 자손 3)였고, 16은 그 5배다.
RUNAWAY_DESCENDANTS = 16

THRESHOLDS = {
    STARTS_RATE: RUNAWAY_STARTS,
    LEASE_OVERRUN: RUNAWAY_OVERRUN_SECONDS,
    DESCENDANTS: RUNAWAY_DESCENDANTS,
}

#: TERM 을 보낸 뒤 이만큼 기다리고도 살아 있으면 KILL 로 올린다.
KILL_GRACE_SECONDS = 5.0
KILL_POLL_SECONDS = 0.02
KILL_SIGNAL = "TERM"
ESCALATION_SIGNAL = "KILL"

#: `admit()` 의 판정.
ADMITTED = "ADMITTED"
REFUSED = "REFUSED"

#: 기록되는 사건의 종류. **셋은 서로 다른 사건이다.**
BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
RUNAWAY = "RUNAWAY"
KILLED = "KILLED"
EVENT_KINDS = (BUDGET_EXHAUSTED, RUNAWAY, KILLED)

#: DB 전이 note 의 앞머리. 서로의 접두사가 아니어야 세 셈이 섞이지 않는다.
#: `durable` 의 두 표식(`crash reclaim:` · `provider retry:`)과도 다르다.
BUDGET_NOTE_PREFIX = "budget limit:"
RUNAWAY_NOTE_PREFIX = "runaway:"
KILL_NOTE_PREFIX = "kill switch:"
NOTE_PREFIXES = {
    BUDGET_EXHAUSTED: BUDGET_NOTE_PREFIX,
    RUNAWAY: RUNAWAY_NOTE_PREFIX,
    KILLED: KILL_NOTE_PREFIX,
}

#: 사건 원장. `durable.EXECUTION_DIR` 아래에 두되 확장자가 `.jsonl` 이라
#: `durable.scan_units()` 의 `glob("*.json")` 에 걸리지 않는다 (journal 과 같은 규율).
LEDGER_NAME = "governor.jsonl"

#: 원장 한 줄에 반드시 있어야 하는 칸과 그 형.
EVENT_FIELDS = (("seq", int), ("at", str), ("kind", str), ("axis", str),
                ("sig", str))

#: 예산 소진으로 사람 앞에 세울 때 쓰는 문구의 앞머리.
BLOCK_REASON = "실행 예산 소진"

Decision = namedtuple("Decision", "verdict axis reason measured")
Signal = namedtuple("Signal", "axis subject reason measured")


class GovernorError(RuntimeError):
    """안전장치가 받아들일 수 없는 것."""


class BudgetExhausted(GovernorError):
    """한도가 찼다. 폭주(`RUNAWAY`)와도 정지(`KILLED`)와도 다른 사건이다."""


# --------------------------------------------------------------- 시각·경로


def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _parse(text) -> datetime | None:
    """ISO 시각을 읽는다. 읽지 못하면 `None` — 그것은 **판정 불가**다."""
    if not isinstance(text, str) or not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def ledger_path(root=None) -> Path:
    return durable.execution_dir(root) / LEDGER_NAME


# ------------------------------------------------------------------- 기록


def _sign(record: dict, previous: str) -> str:
    """`durable._sign` 을 그대로 쓴다 — 같은 규율에 두 구현을 두지 않는다."""
    return durable._sign(record, previous)


def events(*, root=None) -> list:
    """원장의 모든 줄. **하나라도 이상하면 아무것도 돌려주지 않는다.**

    `durable.journal_records()` 와 같은 규율이다: 부분 복구를 하면 잘려 나간
    뒷부분에 있던 사건이 조용히 사라지고, 사라진 사건은 아무도 고치지 않는다.
    """
    path = ledger_path(root)
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise GovernorError(
            f"거부: 사건 원장을 읽지 못했다 — {path}: {exc}") from exc

    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    elif lines:
        raise GovernorError(
            f"거부: 사건 원장의 마지막 줄이 끝나지 않았다 — {path.name}\n"
            "  적다가 끊긴 줄이다. 무슨 사건이었는지 알 수 없다.")

    records, previous = [], ""
    for index, line in enumerate(lines):
        where = f"{path.name} {index}번째 줄"
        try:
            entry = json.loads(line)
        except ValueError as exc:
            raise GovernorError(f"거부: {where} 을 읽지 못했다 — {exc}") from exc
        if not isinstance(entry, dict):
            raise GovernorError(f"거부: {where} 이 객체가 아니다")
        for field, kind in EVENT_FIELDS:
            value = entry.get(field)
            if isinstance(value, bool) or not isinstance(value, kind):
                raise GovernorError(
                    f"거부: {where} 의 {field} 칸이 {kind.__name__} 가 아니다 — "
                    f"{value!r}")
        if entry["seq"] != index:
            raise GovernorError(
                f"거부: {where} 의 seq 가 {entry['seq']} 다 — 줄이 지워졌거나 "
                "순서가 바뀌었다.")
        if entry["kind"] not in EVENT_KINDS:
            raise GovernorError(
                f"거부: {where} 의 사건 종류를 모른다 — {entry['kind']!r}")
        body = {k: v for k, v in entry.items() if k != "sig"}
        if _sign(body, previous) != entry["sig"]:
            raise GovernorError(
                f"거부: {where} 의 서명이 사슬과 맞지 않는다 — 내용이 손대졌거나 "
                "앞줄이 바뀌었다.")
        previous = entry["sig"]
        records.append(entry)
    return records


def record_event(kind: str, *, root=None, axis: str = "", task_id=None,
                 unit=None, reason: str = "", measured=None,
                 actor: str = "orchestrator") -> dict:
    """사건 하나를 append-only 원장에 적는다.

    `durable` 의 journal 과 **같은 쓰기 규율**을 쓴다 (`_journal_lock` 으로
    읽기와 덧쓰기를 묶고, `_append` 가 `O_APPEND` + 짧은 쓰기 이어쓰기 +
    `fsync` 를 한다). 같은 질문에 두 구현을 두지 않으려는 것이고, 그래서 그
    함수들의 한계도 그대로 물려받는다 — 모듈 docstring 의 한계 절을 보라.
    """
    if kind not in EVENT_KINDS:
        raise GovernorError(
            f"거부: 기록할 수 있는 사건이 아니다 — {kind!r} (허용: {list(EVENT_KINDS)})")
    path = ledger_path(root)
    with durable._journal_lock(path):
        records = events(root=root)
        record = {
            "seq": len(records),
            "at": db.now(),
            "kind": str(kind),
            "axis": str(axis or ""),
            "task_id": None if task_id is None else int(task_id),
            "unit": None if unit is None else str(unit),
            "actor": str(actor)[:120],
            "reason": str(reason)[:400],
            "measured": measured if isinstance(measured, dict) else {},
        }
        return durable._append(path, record,
                               records[-1]["sig"] if records else "")


def event_counts(*, root=None) -> dict:
    """종류별 사건 수. **세 종류가 서로를 세지 않는다.**"""
    found = {kind: 0 for kind in EVENT_KINDS}
    for entry in events(root=root):
        found[entry["kind"]] += 1
    return found


def db_event_count(conn: sqlite3.Connection, kind: str, *,
                   task_id: int | None = None) -> int:
    """DB 쪽에 남은 사건 수 — 전이 note 의 접두사로 센다.

    `KILLED` 는 task 상태를 바꾸지 않으므로 DB 쪽 셈이 항상 0 이다. 원장에만
    남는 사건이 있다는 사실 자체를 감추지 않으려고 그대로 0 을 돌려준다.
    """
    if kind not in EVENT_KINDS:
        raise GovernorError(f"거부: 기록할 수 있는 사건이 아니다 — {kind!r}")
    sql = ("SELECT COUNT(*) FROM transitions WHERE note LIKE ?"
           + (" AND task_id = ?" if task_id is not None else ""))
    args = [NOTE_PREFIXES[kind] + "%"]
    if task_id is not None:
        args.append(int(task_id))
    return int(conn.execute(sql, args).fetchone()[0])


# --------------------------------------------------------------- 측정 (DB)


def start_times(conn: sqlite3.Connection, task_id: int) -> list:
    """이 task 의 `→ RUNNING` 전이 시각들. 읽지 못한 시각은 **거부한다.**

    새 실행을 들일지 판단하는 데 쓰는 값이므로, 읽지 못한 값을 건너뛰면 셈이
    조용히 작아지고 예산이 조용히 넓어진다. 닫는 쪽으로 답한다.
    """
    found = []
    for (at,) in conn.execute(
            "SELECT created_at FROM transitions"
            " WHERE task_id = ? AND to_status = ? ORDER BY id",
            (int(task_id), states.RUNNING)):
        moment = _parse(at)
        if moment is None:
            raise GovernorError(
                f"거부: task #{int(task_id)} 의 전이 시각을 읽지 못했다 — {at!r}\n"
                "  세지 못한 실행을 들이면 예산이 그 순간부터 아무것도 재지 않는다.")
        found.append(moment)
    return found


def start_count(conn: sqlite3.Connection, task_id: int) -> int:
    """이 task 가 지금까지 시작된 횟수. **근거는 DB 다.**

    `attempts` 를 세지 않는 이유: 그 값은 되돌릴 수 있다(`durable` 의 환불,
    그리고 셸에서 부를 수 있는 `tasks.transition(..., attempts=0)`). 전이
    기록은 되돌려도 지워지지 않는다 — 되돌리기는 **줄을 하나 더** 남긴다.
    """
    return len(start_times(conn, task_id))


def running_since(conn: sqlite3.Connection, task_id: int) -> datetime | None:
    """지금 돌고 있는 실행 스팬이 시작된 시각. 돌고 있지 않으면 `None`."""
    task = tasks.resolve_task(conn, task_id)
    if task["status"] != states.RUNNING:
        return None
    moments = start_times(conn, task_id)
    if not moments:
        raise GovernorError(
            f"거부: task #{int(task_id)} 는 {states.RUNNING} 인데 시작 기록이 없다.\n"
            "  언제부터 돌고 있는지 셀 수 없으면 이 실행에는 한도가 없다.")
    return moments[-1]


def running_seconds(conn: sqlite3.Connection, task_id: int, *,
                    now: datetime | None = None) -> float | None:
    """지금 스팬이 흘려보낸 벽시계 초. 돌고 있지 않으면 `None`.

    **여기서 시각을 만들지 않고 받는다.** `durable.judge(now=...)` 와 같은
    이유다 — 시계를 주입할 수 없으면 시간 한도를 시험이 잴 수 없고, 잴 수 없는
    한도는 한도가 아니다.
    """
    since = running_since(conn, task_id)
    if since is None:
        return None
    return (_now(now) - since).total_seconds()


def occupancy(conn: sqlite3.Connection, *, root=None) -> dict:
    """지금 열려 있는 실행 자리. **바닥은 DB 이고 원장은 그 위에만 더한다.**

    원장(`_workspace/execution/*.json`)은 셸로 지울 수 있는 자리다. 그것을
    셈의 바닥으로 삼으면 파일 몇 개를 지우는 것으로 동시 실행 한도가 사라진다.
    그래서 `tasks.status = RUNNING` 인 행 수에서 시작하고, 원장이 말하는 ACTIVE
    단위 중 **DB 가 RUNNING 이라고 말하지 않는** task 의 것만 더한다.

    읽지 못한 원장 파일이 있으면 `durable._assert_readable` 이 여기서 거부한다.
    """
    durable._assert_readable(root, "지금 열려 있는 실행 자리")
    running = {int(row[0]) for row in conn.execute(
        "SELECT id FROM tasks WHERE status = ?", (states.RUNNING,))}
    active = durable.active_units(root=root)
    extra = [entry for entry in active
             if int(entry.get("task_id", -1)) not in running]
    return {
        "count": len(running) + len(extra),
        "db_running": sorted(running),
        "unbacked_units": sorted(str(e.get("id")) for e in extra),
        "ledger_active": len(active),
    }


# ------------------------------------------------------------ 측정 (/proc)


def process_state(pid) -> str:
    """`/proc/<pid>/stat` 의 상태 문자 (`R`·`S`·`D`·`Z`·…). 없으면 `""`.

    `recovery._proc_stat_fields` 를 그대로 쓴다. `/proc` 이 없으면 그 함수가
    거부하고, 판정하지 못한 pid 에는 아무 일도 하지 않는다.
    """
    number = recovery._assert_pid(pid)
    fields = recovery._proc_stat_fields(number)
    if fields is None:
        return ""
    return str(fields[0]) if fields else ""


def descendant_pids(pid=None) -> list:
    """이 pid 아래 살아 있는 자손 pid 들. `/proc` 이 없으면 거부한다.

    `recovery.PROC_DIR` 를 읽는다 — 시험이 그 상수를 갈아끼워 "`/proc` 이 없는
    플랫폼" 을 만들 수 있어야 fail-closed 를 잴 수 있다.
    """
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    home = recovery.PROC_DIR
    if not home.is_dir():
        raise GovernorError(
            "거부: 이 플랫폼에서는 프로세스 사슬을 읽을 수 없다 (/proc 이 없다)\n"
            "  세지 못한 것을 폭주라고 부르지 않는다.")
    children: dict = {}
    try:
        names = sorted(entry.name for entry in home.iterdir())
    except OSError as exc:
        raise GovernorError(f"거부: /proc 을 읽지 못했다 — {exc}") from exc
    for name in names:
        if not name.isdigit():
            continue
        try:
            fields = recovery._proc_stat_fields(int(name))
        except recovery.RecoveryError:
            continue                     # 읽는 사이에 사라진 프로세스
        if not fields:
            continue
        try:
            parent = int(fields[1])
        except (IndexError, ValueError):
            continue
        children.setdefault(parent, []).append(int(name))
    found, stack, seen = [], list(children.get(number, [])), {number}
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        found.append(current)
        stack.extend(children.get(current, []))
    return sorted(found)


# ------------------------------------------------------------------- 예산


def measure(conn: sqlite3.Connection, task_id: int, *, root=None,
            now: datetime | None = None) -> dict:
    """이 task 에 대해 세 축을 **전부** 잰다. 재지 못하면 예외다."""
    seconds = running_seconds(conn, task_id, now=now)
    seats = occupancy(conn, root=root)
    return {
        STARTS: start_count(conn, task_id),
        RUNNING_SECONDS: seconds,
        LIVE_UNITS: seats["count"],
        "limits": dict(LIMITS),
        "seats": seats,
        "task_id": int(task_id),
    }


def admit(conn: sqlite3.Connection, task_id: int, *, root=None,
          now: datetime | None = None) -> Decision:
    """이 task 에 새 실행을 들여도 되는가. **재지 못하면 거부한다.**

    축은 셋이고 **순서가 있다** — `starts` → `running_seconds` → `live_units`.
    task 하나에 대한 사실을 먼저 보고, 판 전체를 나중에 본다. 거부 사유는
    하나만 돌려주므로, 순서가 없으면 같은 상황에서 다른 사유가 나온다.

    ## 부등호가 축마다 다른 이유

    `starts`·`running_seconds` 는 **이미 쓴 값**이라 `>=` 에서 막고,
    `live_units` 는 `>` 에서 막는다. 자리 셈에는 **지금 들이려는 실행이 이미
    들어 있기** 때문이다 — `acquire()` 는 `RUNNING` 인 task 에만 lease 를
    주므로, 물어보는 그 task 는 DB 에서 이미 한 자리를 차지하고 있다. `>=`
    로 막으면 넷째가 아니라 셋째에서 막힌다.
    """
    try:
        measured = measure(conn, task_id, root=root, now=now)
    except (GovernorError, durable.DurableError) as exc:
        return Decision(REFUSED, "", f"재지 못했다 — {exc}", {})

    started = measured[STARTS]
    if started >= MAX_STARTS_PER_TASK:
        return Decision(
            REFUSED, STARTS,
            f"task #{int(task_id)} 는 이미 {started}번 시작됐다 "
            f"({started}/{MAX_STARTS_PER_TASK}). 다시 시작할 자리가 없다.",
            measured)

    seconds = measured[RUNNING_SECONDS]
    if seconds is not None and seconds >= MAX_RUNNING_SECONDS:
        return Decision(
            REFUSED, RUNNING_SECONDS,
            f"task #{int(task_id)} 의 지금 실행이 {seconds:.0f}초째다 "
            f"({seconds:.0f}/{MAX_RUNNING_SECONDS}). 한 실행 스팬의 한도를 넘었다.",
            measured)

    seats = measured[LIVE_UNITS]
    if seats > MAX_LIVE_UNITS:
        return Decision(
            REFUSED, LIVE_UNITS,
            f"지금 열려 있는 실행 자리가 {seats}개다 "
            f"({seats}/{MAX_LIVE_UNITS}). 새 실행을 들이지 않는다.",
            measured)

    return Decision(ADMITTED, "", "세 축 모두 한도 안이다", measured)


def enforce(conn: sqlite3.Connection, task_id: int, *, root=None,
            now: datetime | None = None, escalate: bool = True,
            actor: str = "orchestrator") -> Decision:
    """한도를 **실제로 강제한다.** 넘었으면 `BudgetExhausted` 를 던진다.

    조용히 `False` 를 돌려주지 않는다 — 부르는 쪽이 그것을 성공과 구분하지
    않으면 한도는 있으나 마나다 (`durable.provider_retry` 가 분류 실패에
    예외를 던지는 것과 같은 이유).

    `escalate` 면 그 task 를 `tasks.block()` 으로 사람 앞에 세운다. 새 결정을
    만들지 않는다 — `BLOCKED` 는 이미 있는 어휘이고 해제는 `tasks.unblock()`,
    그 함수가 전이 actor 를 `"human"` 으로 못박는다. `HUMAN_REQUIRED` 는 쓰지
    않고 `max_attempts` 도 올리지 않는다.
    """
    decision = admit(conn, task_id, root=root, now=now)
    if decision.verdict == ADMITTED:
        return decision

    reason = f"{BUDGET_NOTE_PREFIX} {decision.axis or '판정 불가'} — {decision.reason}"
    record_event(BUDGET_EXHAUSTED, root=root, axis=decision.axis,
                 task_id=int(task_id), reason=decision.reason,
                 measured=_numbers(decision.measured), actor=actor)
    blocked = False
    if escalate:
        task = tasks.resolve_task(conn, task_id)
        if states.can(task["status"], states.BLOCKED):
            tasks.block(conn, task_id, f"{reason} ({BLOCK_REASON})", actor=actor)
            blocked = True
    raise BudgetExhausted(
        f"거부: {decision.reason}\n"
        f"  축: {decision.axis or '(판정 불가)'} / 한도: {LIMITS}\n"
        + ("  task 를 BLOCKED 에 세웠다 — 해제는 사람의 일이다.\n" if blocked
           else "  task 상태는 그대로다 (escalate=False 이거나 전이가 불가능하다).\n"))


def _numbers(measured: dict) -> dict:
    """기록에 남길 수 있는 형태로 줄인다 (원장은 canonical JSON 으로 굳는다)."""
    if not isinstance(measured, dict):
        return {}
    out = {}
    for axis in BUDGET_AXES:
        value = measured.get(axis)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        out[axis] = round(float(value), 3) if axis == RUNNING_SECONDS else int(value)
    return out


def governed_acquire(conn: sqlite3.Connection, task_id: int, *, root=None,
                     now: datetime | None = None, escalate: bool = True,
                     actor: str = "orchestrator", **kwargs) -> dict:
    """한도를 통과한 실행에만 lease 를 준다.

    `durable.acquire()` 를 감싸는 것이지 대신하는 것이 아니다 — 취득의 규율
    (`RUNNING` 인 task, 살아 있는 자손 pid, 신원 박기)은 그쪽 것이고, 여기서
    더하는 것은 **들여도 되는가** 하나다.
    """
    enforce(conn, task_id, root=root, now=now, escalate=escalate, actor=actor)
    return durable.acquire(conn, task_id, root=root, **kwargs)


# ---------------------------------------------------------------- 폭주 탐지


def _starts_rate_signals(conn: sqlite3.Connection, now: datetime) -> list:
    """한 창 안에 너무 여러 번 시작된 task 들. **근거는 DB 다.**"""
    window = now - timedelta(seconds=RUNAWAY_WINDOW_SECONDS)
    counted: dict = {}
    for task_id, at in conn.execute(
            "SELECT task_id, created_at FROM transitions WHERE to_status = ?",
            (states.RUNNING,)):
        moment = _parse(at)
        if moment is None or moment < window or moment > now:
            continue
        counted[int(task_id)] = counted.get(int(task_id), 0) + 1
    found = []
    for task_id in sorted(counted):
        if counted[task_id] < RUNAWAY_STARTS:
            continue
        found.append(Signal(
            STARTS_RATE, f"task #{task_id}",
            f"{RUNAWAY_WINDOW_SECONDS}초 안에 {counted[task_id]}번 시작됐다 "
            f"(폭주선 {RUNAWAY_STARTS}). 다시 시작하는 고리가 돌고 있다.",
            {"starts": counted[task_id], "window_seconds": RUNAWAY_WINDOW_SECONDS,
             "threshold": RUNAWAY_STARTS, "task_id": task_id}))
    return found


def _overrun_signals(root, now: datetime) -> list:
    """lease 를 한참 넘겨서까지 **살아 있는** 단위들.

    죽은 단위는 여기서 신호를 내지 않는다 — 그것은 `durable.reclaim()` 의
    일이고, 같은 사실에 두 장치가 서로 다른 이름을 붙이면 기록이 갈린다.
    판정하지 못한 단위(`UNKNOWN`)도 신호를 내지 않는다: 죽일 근거가 없다.
    """
    found = []
    for entry in durable.active_units(root=root):
        remaining = durable.lease_remaining(entry, now=now)
        if remaining is None:
            continue                       # lease 시각을 읽지 못했다 — 판정 불가
        overrun = -remaining
        if overrun < RUNAWAY_OVERRUN_SECONDS:
            continue
        if durable.liveness(entry).verdict != durable.ALIVE:
            continue                       # 죽었거나 판정 불가 — 폭주가 아니다
        # `durable.liveness()` 는 닻(`anchor_pid`)이 있으면 닻을 본다. 그런데
        # 이 문장은 취득 pid 를 적었다 — **판정하지 않은 pid 를 지목하는
        # 진단문**이다. G0 파일럿에서 그 pid 를 `ps` 로 확인한 조사자가
        # "거버너가 죽은 프로세스를 살아 있다고 오판한다" 는 틀린 결론을
        # 48분간 유지했다. 진단문이 틀린 곳을 가리키면 조사가 그리로 간다.
        judged = entry.get("anchor_pid") or entry.get("pid")
        found.append(Signal(
            LEASE_OVERRUN, str(entry.get("id")),
            f"lease 가 {overrun:.0f}초 전에 끊겼는데 pid {judged} 가 아직 "
            f"살아 있다 (폭주선 {RUNAWAY_OVERRUN_SECONDS}초). 되살릴 수 없는 실행이다.",
            {"overrun_seconds": round(overrun, 3),
             "threshold": RUNAWAY_OVERRUN_SECONDS,
             "unit": str(entry.get("id")),
             "task_id": entry.get("task_id"), "pid": judged,
             # 취득 pid 도 남긴다. 닻이 있는 단위에서 이것이 죽어 있는 것은
             # 정상이고, 그 사실이 기록에서 사라지면 안 된다.
             "acquired_pid": entry.get("pid")}))
    return found


def _descendant_signals(pid) -> list:
    """한 pid 아래 프로세스가 너무 많다. `/proc` 이 없으면 **신호를 내지 않는다.**"""
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    try:
        kids = descendant_pids(number)
    except (GovernorError, recovery.RecoveryError):
        return []                          # 재지 못한 것을 폭주라고 부르지 않는다
    if len(kids) < RUNAWAY_DESCENDANTS:
        return []
    return [Signal(
        DESCENDANTS, f"pid {number}",
        f"pid {number} 아래 자손이 {len(kids)}개다 (폭주선 {RUNAWAY_DESCENDANTS}). "
        "프로세스를 만드는 고리가 돌고 있다.",
        {"descendants": len(kids), "threshold": RUNAWAY_DESCENDANTS,
         "pid": number, "pids": kids[:RUNAWAY_DESCENDANTS]})]


def detect(conn: sqlite3.Connection, *, root=None, now: datetime | None = None,
           pid=None, axes=RUNAWAY_AXES) -> list:
    """무엇이 폭주하고 있는가. **판정만 하고 아무것도 죽이지 않는다.**

    탐지와 정지를 나눠 둔 이유: 둘이 한 함수면 "폭주라고 판정했다" 와 "죽였다"
    가 같은 사건이 되고, 그러면 기록에서 둘을 구분할 수 없다.
    """
    moment = _now(now)
    unknown = sorted(set(axes) - set(RUNAWAY_AXES))
    if unknown:
        raise GovernorError(f"거부: 폭주 축이 아니다 — {unknown}")
    found = []
    if STARTS_RATE in axes:
        found.extend(_starts_rate_signals(conn, moment))
    if LEASE_OVERRUN in axes:
        found.extend(_overrun_signals(root, moment))
    if DESCENDANTS in axes:
        found.extend(_descendant_signals(pid))
    return found


def is_runaway(conn: sqlite3.Connection, **kwargs) -> bool:
    return bool(detect(conn, **kwargs))


# --------------------------------------------------------------- kill switch


def assert_killable(entry: dict) -> int:
    """이 단위의 프로세스에 신호를 보내도 되는가. **관문은 여기 하나다.**

    네 가지를 **신호 직전에** 묻는다. 기록 파일은 셸로 쓸 수 있는 자리이므로
    취득 시점의 검사만으로는 위조된 줄을 막지 못한다 —
    `recovery.assert_registered_pid()` 가 등록부를 믿지 않고 다시 묻는 것과
    같은 이유이고, 같은 함수들을 쓴다.

        1. pid 의 모양                     `recovery._assert_pid`
        2. 자기 자신(또는 부모)이 아닐 것
        3. 신원이 취득 시점과 같을 것        `recovery.process_identity`
        4. **이 프로세스의 자손일 것**       `recovery._assert_descendant`

    4번이 이 kill switch 의 전부다. 등록만으로 죽일 수 있으면 기록 한 줄이
    곧 무기가 된다 — 이 저장소에는 패턴 기반 `pkill` 이 무관한 프로세스를
    죽인 사고가 있다.
    """
    try:
        number = recovery._assert_pid(entry.get("pid"))
    except recovery.RecoveryError as exc:
        raise GovernorError(f"거부: 다룰 수 있는 pid 가 아니다 — {exc}") from exc
    if number in (os.getpid(), os.getppid()):
        raise GovernorError(
            f"거부: 이 프로세스 자신(또는 부모)의 pid 다 — {number}\n"
            "  안전장치가 자기 자신을 겨냥하면 그것은 안전장치가 아니다.")
    recorded = str(entry.get("pid_key") or "")
    if not recorded:
        raise GovernorError(
            f"거부: 취득 시점의 신원이 기록에 없다 — {entry.get('id')} (pid {number})\n"
            "  신원을 확인하지 못한 pid 에는 신호를 보내지 않는다.")
    try:
        current = recovery.process_identity(number)
    except recovery.RecoveryError as exc:
        raise GovernorError(
            f"거부: pid {number} 의 신원을 확인할 수 없다 — {exc}") from exc
    if not current:
        raise GovernorError(
            f"거부: 그런 프로세스가 없다 — pid {number}\n"
            "  이미 없는 것을 멈출 수는 없다.")
    if current != recorded:
        raise GovernorError(
            f"거부: pid 가 재사용됐다 — {number}\n"
            f"  취득 시점 {recorded} / 지금 {current}\n"
            "  등록된 프로세스는 이미 끝났고 그 자리에 다른 것이 있다.")
    try:
        recovery._assert_descendant(number)
    except recovery.RecoveryError as exc:
        raise GovernorError(
            f"거부: 이 프로세스가 띄운 실행이 아니다 — pid {number}\n"
            f"  {exc}") from exc
    return number


def _stopped(pid: int, identity: str) -> bool:
    """멈췄는가. 신원이 사라졌거나 좀비면 멈춘 것이다.

    좀비를 함께 세는 이유는 실측이다 — 자식을 `wait()` 로 거두지 않으면
    `/proc/<pid>/stat` 이 그대로 남고 시작 시각도 같아서, 신원만 보면 이미
    끝난 프로세스가 영원히 살아 있는 것으로 읽힌다. 거두는 것은 그 자식을
    띄운 쪽의 일이고 이 모듈의 일이 아니다.
    """
    try:
        current = recovery.process_identity(pid)
    except recovery.RecoveryError:
        return False                       # 판정 불가는 멈춤이 아니다
    if not current or current != identity:
        return True
    try:
        return process_state(pid) == "Z"
    except recovery.RecoveryError:
        return False


def _send(pid: int, name: str) -> None:
    try:
        os.kill(pid, recovery.ALLOWED_SIGNALS[name])
    except OSError as exc:
        raise GovernorError(
            f"거부: 신호를 보내지 못했다 — pid {pid}: {exc}") from exc


def _wait_stopped(pid: int, identity: str, grace: float) -> bool:
    """`grace` 초까지 기다리며 멈췄는지 본다. **여기서만 잠든다.**"""
    deadline = time.monotonic() + max(float(grace), 0.0)
    while not _stopped(pid, identity) and time.monotonic() < deadline:
        time.sleep(KILL_POLL_SECONDS)
    return _stopped(pid, identity)


def kill_unit(unit_id, *, root=None, sig: str = KILL_SIGNAL, reason: str = "",
              actor: str = "orchestrator", escalate: bool = True,
              grace: float = KILL_GRACE_SECONDS, axis: str = "") -> dict:
    """실행 중인 단위 하나를 멈춘다 — **등록된 자손만, 신원을 다시 확인하고.**

    ## 순서

        1. 단위를 읽는다. `ACTIVE` 가 아니면 거부한다 (멈출 것이 없다).
        2. `assert_killable()` — 네 관문. 하나라도 걸리면 신호를 보내지 않는다.
        3. 신호를 보낸다 (`recovery.ALLOWED_SIGNALS` 밖은 거부).
        4. `grace` 초까지 기다렸다가, 아직 살아 있고 `escalate` 면 `KILL`.
           올려 보내기 전에 **관문을 다시 지난다** — 기다리는 사이에 그 pid 가
           사라지고 다른 프로세스가 그 자리에 들어왔을 수 있다.
        5. 기록한다 — 단위 기록의 `events`, 그리고 사건 원장(`KILLED`).

    ## 상태 DB 를 받지 않는다

    이 함수는 `conn` 을 받지 않는다. 정지는 **task 상태를 바꾸지 않기**
    때문이다 — 바꾸는 것은 한도 소진(`enforce`) 쪽뿐이고, 그래서 DB 전이
    기록에 남는 것도 그쪽뿐이다. 안 쓰는 손잡이를 받아 두면 "이 함수도 DB 를
    건드린다" 는 오해가 그 서명 하나에서 시작된다.

    ## 단위 상태를 바꾸지 않는 이유

    `ACTIVE` 로 남긴다. 멈춘 프로세스는 잠시 뒤 `durable.judge()` 에서
    `DEAD` 로 판정되고, 그때 `durable.reclaim()` 이 **그 모듈의 규율대로**
    시도를 되돌린다. 여기서 단위를 접어 버리면 그 통로가 막히고, 그러면 이
    모듈이 회수 판정을 다시 구현해야 한다 — 같은 질문에 두 답을 두지 않는다.

    ## 보낸 신호는 실패해도 기록한다

    승격 관문에서 거부되거나 두 번째 신호가 실패해도, **이미 보낸 신호**는
    기록하고 나서 예외를 올린다. 보낸 신호가 기록에 없으면 나중에 그 정지를
    설명할 수 없다 (실측: 시험
    `a_signal_that_was_sent_is_recorded_even_when_the_escalation_refuses`).
    """
    entry = durable.load_unit(unit_id, root=root)
    if entry.get("state") != durable.ACTIVE:
        raise GovernorError(
            f"거부: {entry.get('state')} 인 단위는 멈출 것이 없다 — {entry.get('id')}")
    name = str(sig).upper()
    if name not in recovery.ALLOWED_SIGNALS:
        raise GovernorError(
            f"거부: 보낼 수 있는 신호가 아니다 — {sig!r}"
            f" (허용: {sorted(recovery.ALLOWED_SIGNALS)})")

    pid = assert_killable(entry)
    identity = str(entry["pid_key"])
    said = reason or "kill switch"
    sent: list = []

    def written(stopped: bool) -> dict:
        record = durable.load_unit(unit_id, root=root)
        record["killed"] = {"at": db.now(), "pid": pid, "signals": list(sent),
                            "stopped": bool(stopped), "reason": str(said)[:400],
                            "axis": str(axis or ""), "actor": str(actor)[:120]}
        durable._event(
            record, "kill",
            f"{KILL_NOTE_PREFIX} {'+'.join(sent)} -> pid {pid}: {said}")
        durable._save(record, root)
        record_event(KILLED, root=root, axis=axis,
                     task_id=record.get("task_id"),
                     unit=str(record.get("id")), actor=actor,
                     reason=f"{'+'.join(sent)} -> pid {pid}: {said}",
                     measured={"pid": pid, "stopped": bool(stopped),
                               "signals": len(sent)})
        return {"unit": record, "pid": pid, "signals": list(sent),
                "stopped": bool(stopped), "reason": said,
                "axis": str(axis or "")}

    try:
        _send(pid, name)
        sent.append(name)
        stopped = _wait_stopped(pid, identity, grace)
        if not stopped and escalate and name != ESCALATION_SIGNAL:
            pid = assert_killable(durable.load_unit(unit_id, root=root))
            _send(pid, ESCALATION_SIGNAL)
            sent.append(ESCALATION_SIGNAL)
            stopped = _wait_stopped(pid, identity, grace)
    except Exception:
        if sent:
            written(_stopped(pid, identity))
        raise
    return written(stopped)


# ------------------------------------------------------------------- 감독


def supervise(conn: sqlite3.Connection, *, root=None,
              now: datetime | None = None, pid=None,
              actor: str = "orchestrator", stop: bool = True) -> list:
    """살아 있는 단위를 전부 보고, 한도와 폭주선을 넘은 것을 멈춘다.

    `durable.sweep()` 과 같은 걸음이다 — 한 건의 거부가 전체를 멈추지 않는다.
    한 줄이 두 사건을 낼 수 있고(한도 소진 **그리고** 정지), 그 둘은 원장에
    **따로** 적힌다. 하나로 적으면 나중에 "왜 멈췄는가" 에 답할 수 없다.

    **여기서 보는 것은 단위 하나에 붙는 축뿐이다** — `running_seconds`(예산)와
    `lease_overrun`(폭주). 판 전체에 걸리는 축(`live_units`·`descendants`)은
    보지 않는다: 자리가 넘쳤을 때 **어느** 실행을 죽일지 이 함수는 고를 수
    없고, 고르면 그것은 판정이 아니라 취향이다. 그 두 축은 `admit()` 이
    새 실행을 들이지 않는 것으로 강제되고, 보고만 필요하면 `detect()` 를
    부르면 된다.
    """
    moment = _now(now)
    report = []
    for name, why in durable.unreadable_units(root=root):
        report.append({"unit": name, "task_id": None, "budget": None,
                       "runaway": [], "stopped": False,
                       "error": f"읽지 못한 실행 기록 — {why}"})
    overruns = {s.subject: s for s in _overrun_signals(root, moment)}
    for entry in durable.active_units(root=root):
        line = {"unit": str(entry.get("id")), "task_id": entry.get("task_id"),
                "budget": None, "runaway": [], "stopped": False, "error": None}
        report.append(line)
        if entry.get("killed"):
            #: 이미 멈춘 단위를 다시 겨냥하지 않는다. 그 pid 는 사라졌거나
            #: 사라지는 중이고, 사라진 pid 를 다시 겨냥하는 것은 재사용된
            #: pid 를 겨냥할 위험만 늘린다.
            line["stopped"] = bool(entry["killed"].get("stopped"))
            line["error"] = "이미 멈춘 단위다"
            continue
        try:
            seconds = running_seconds(conn, int(entry["task_id"]), now=moment)
            if seconds is not None and seconds >= MAX_RUNNING_SECONDS:
                line["budget"] = RUNNING_SECONDS
                _act(conn, entry, BUDGET_EXHAUSTED, RUNNING_SECONDS,
                     f"실행이 {seconds:.0f}초째다 "
                     f"({seconds:.0f}/{MAX_RUNNING_SECONDS})",
                     {RUNNING_SECONDS: round(float(seconds), 3)},
                     root=root, actor=actor, block=True)
            signal = overruns.get(str(entry.get("id")))
            if signal is not None:
                line["runaway"].append(signal.axis)
                _act(conn, entry, RUNAWAY, signal.axis, signal.reason,
                     signal.measured, root=root, actor=actor, block=False)
            if (line["budget"] or line["runaway"]) and stop:
                result = kill_unit(
                    entry["id"], root=root, actor=actor,
                    axis=line["budget"] or line["runaway"][0],
                    reason=(BLOCK_REASON if line["budget"] else "폭주 판정"))
                line["stopped"] = bool(result["stopped"])
        except Exception as exc:           # 한 건의 실패가 나머지를 막지 않는다
            line["error"] = str(exc)
    return report


def _act(conn: sqlite3.Connection, entry: dict, kind: str, axis: str,
         reason: str, measured: dict, *, root, actor: str, block: bool) -> None:
    """사건 하나를 원장에 적고, 필요하면 DB 에도 남긴다.

    DB 쪽 표식은 전이 note 의 접두사다. task 상태를 바꿀 수 없는 자리(이미
    `BLOCKED` 이거나 전이표가 허락하지 않는 상태)에서는 **원장에만** 남는다 —
    없는 전이를 지어내지 않는다.
    """
    record_event(kind, root=root, axis=axis, task_id=entry.get("task_id"),
                 unit=str(entry.get("id")), reason=reason, measured=measured,
                 actor=actor)
    durable._event(entry, kind.lower().replace("_", "-"),
                   f"{NOTE_PREFIXES[kind]} {axis} — {reason}")
    durable._save(entry, root)
    if not block:
        return
    task = tasks.resolve_task(conn, int(entry["task_id"]))
    if states.can(task["status"], states.BLOCKED):
        tasks.block(conn, int(entry["task_id"]),
                    f"{NOTE_PREFIXES[kind]} {axis} — {reason} ({BLOCK_REASON})",
                    actor=actor)
