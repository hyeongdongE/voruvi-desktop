"""#110 실행 단위 lease 와 crash reclaim — `harness/durable.py`.

## 이 스위트가 재는 것

    AC1  in-flight 실행 단위가 고유 id·lease 를 갖고 heartbeat 로 살아있음을 알리는가
    AC2  lease 만료 + 프로세스 부재로 죽음을 판정하고, **판정 불가는 살아 있는 것**으로 보는가
    AC3  회수가 죽은 단위를 다시 실행 가능한 상태로 되돌리는가
    AC4  강제 종료 뒤의 회수가 `attempts` 를 먹지 않는가 (실측)
    AC5  `tasks` 스키마와 상태 전이표를 건드리지 않는가

#111 이 얹은 것 — provider 실패를 implementation 실패와 가른다.

    AC6  분류가 있고, **분류 불가는 provider 쪽으로 낙관하지 않는가**
    AC7  지수 backoff 가 실제로 늘고 상한에서 멈추는가 (시계는 주입한다)
    AC8  provider 실패가 자기 예산을 쓰고 `max_attempts` 를 먹지 않는가 (실측)
    AC9  예산 소진이 `HUMAN_REQUIRED` 를 넓히지 않고 사람에게 올라가는가

#112 이 얹은 것 — 되살린 실행이 같은 일을 두 번 하지 않는다.

    AC10  side effect 마다 **내용에서 온** idempotency key 가 있고 journal 에 적히는가
    AC11  이미 끝난 단위를 재개가 건너뛰는가 (깃발이 아니라 **세상**을 잰다)
    AC12  cursor 가 "어디까지 갔는가" 에 권위 있게 답하는가
    AC13  crash 두 창(기록→효과, 효과→기록) 뒤의 재개가 효과를 **정확히 한 번**에
          맞추는가 — 진짜 프로세스를 죽여서 잰다
    AC14  journal 이 손상되면 재개하지 않는가 (효과를 **부르지도** 않는가)

## 왜 진짜 프로세스를 죽이는가

pid 를 흉내 내면 재는 것이 흉내다. 이 모듈의 판정 근거는 `/proc/<pid>/stat` 의
시작 시각이라는 **사실**이므로, 사실을 만들어야 판정을 잴 수 있다. 그래서
`child()` 로 실제 자식을 띄우고 **그 pid 만** 죽인다 — 이 저장소에는 패턴
기반 `pkill` 이 무관한 프로세스를 죽인 사고가 있었고, 그 재발 방지가 이
헬퍼가 `proc.kill()` 하나만 쓰는 이유다.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from harness import (db, durable, governor, guard, policy, promotion,
                     recovery, states, tasks)

from tests.support import TempRepo

#: 저장소 뿌리. 사람에게 올린 산출물이 여기 있는지 보는 시험이 쓴다.
REPO_ROOT = Path(__file__).resolve().parents[1]


class DurableTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.root = self.repo.root
        self.conn = db.connect(self.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "durability")

    # -------------------------------------------------------------- 도우미

    def make_task(self, *, max_attempts: int = 3) -> int:
        task_id = tasks.create_task(
            self.conn, self.goal_id, "실행 단위 시험",
            acceptance_criteria=["조건"], max_attempts=max_attempts)
        tasks.refresh_ready(self.conn, self.goal_id)
        return task_id

    def running_task(self, *, max_attempts: int = 3) -> int:
        task_id = self.make_task(max_attempts=max_attempts)
        tasks.start(self.conn, task_id)
        return task_id

    def row(self, task_id: int):
        return tasks.resolve_task(self.conn, task_id)

    def child(self) -> subprocess.Popen:
        """실제 자식 프로세스. 정리는 **내가 띄운 pid 하나**만 건드린다."""
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.reap, proc)
        return proc

    def reap(self, proc: subprocess.Popen) -> None:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)

    def release_holder(self, proc: subprocess.Popen) -> None:
        """거두고 파이프까지 닫는다 — 열린 파이프는 다음 시험의 잡음이 된다."""
        self.reap(proc)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()

    def kill(self, proc: subprocess.Popen) -> int:
        """그 pid 를 정말로 죽이고 거둔다. 거두어야 `/proc` 에서 사라진다."""
        pid = proc.pid
        proc.kill()
        proc.wait(timeout=10)
        return pid

    #: **자손이 아닌** 살아 있는 프로세스를 만드는 소스. 중간 프로세스가
    #: 손자의 pid 를 적고 곧바로 `os._exit()` 하므로 손자는 init(또는 가장
    #: 가까운 subreaper)으로 재부모화된다 — 이 프로세스의 자손 사슬 밖이다.
    #: stdio 를 devnull 로 갈아 끼우는 것은 손자가 파이프를 붙들지 않게 하기
    #: 위해서다 (실측: 갈지 않으면 `subprocess.run` 이 손자의 `sleep` 이
    #: 끝날 때까지 돌아오지 않는다).
    ORPHAN_SOURCE = (
        "import os, sys, time\n"
        "pid = os.fork()\n"
        "if pid:\n"
        "    sys.stdout.write(str(pid))\n"
        "    sys.stdout.flush()\n"
        "    os._exit(0)\n"
        "os.setsid()\n"
        "fd = os.open(os.devnull, os.O_RDWR)\n"
        "for target in (0, 1, 2):\n"
        "    os.dup2(fd, target)\n"
        "time.sleep(300)\n"
    )

    def orphan(self) -> int:
        """이 프로세스의 **자손이 아닌, 살아 있는** pid 하나를 만들어 준다.

        `os.getppid()` 로는 이 사실을 만들 수 없다 — 스위트가 고아로 돌면
        부모가 1 이 되고, 그러면 재려는 것이 "책임질 수 없는 pid" 가 아니라
        "다룰 수 있는 pid 가 아니다" 로 바뀐다. 사실을 만들어야 판정을 잰다.

        정리는 `reap_pid()` 가 **내가 띄운 그 pid 하나**만 건드린다.
        """
        out = subprocess.run([sys.executable, "-c", self.ORPHAN_SOURCE],
                             capture_output=True, text=True, timeout=30)
        pid = int(out.stdout.strip())
        #: pid 를 안 **직후** 정리를 건다. 신원은 시작 시각이라 지금 읽으나
        #: 재부모화를 기다린 뒤에 읽으나 같은 값이고, 그 사이에서 예외가 나면
        #: `sleep 300` 하나가 그대로 남는다 (T4 리뷰 지적).
        identity = recovery.process_identity(pid)
        self.addCleanup(self.reap_pid, pid, identity)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            fields = recovery._proc_stat_fields(pid)
            if fields is not None and int(fields[1]) != os.getpid():
                break
            time.sleep(0.01)
        #: 합성이 실패하면 시험이 다른 갈래를 재게 된다 — 여기서 못 박는다.
        self.assertGreater(pid, 1, "합성한 pid 가 다룰 수 있는 범위 밖이다")
        self.assertTrue(identity, "합성한 pid 가 살아 있지 않다")
        fields = recovery._proc_stat_fields(pid)
        self.assertIsNotNone(fields)
        self.assertNotEqual(int(fields[1]), os.getpid(),
                            "합성한 pid 가 아직 이 프로세스의 자식이다")
        return pid

    def reap_pid(self, pid: int, identity: str) -> None:
        """**그 pid 가 아직 그 프로세스일 때만** 죽인다.

        신원(`starttime`)을 다시 확인하는 이유는 pid 재사용 때문이다 — 이
        저장소에는 대상이 아닌 프로세스를 죽인 사고가 있었다.
        """
        try:
            if recovery.process_identity(pid) != identity:
                return
        except recovery.RecoveryError:
            return
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            return


# ================================================================== AC1


class ExecutionUnitIdentityTest(DurableTestBase):
    """실행 중인 것이 무엇인지 이름 붙여 적는다."""

    def test_acquire_records_who_is_executing_what(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)

        self.assertEqual(unit["task_id"], task_id)
        self.assertEqual(unit["attempt"], 1)
        self.assertEqual(unit["attempts_before"], 0)
        self.assertEqual(unit["pid"], os.getpid())
        self.assertEqual(unit["state"], durable.ACTIVE)
        self.assertTrue(unit["pid_key"].startswith("starttime:"),
                        "pid 가 아니라 신원을 박아야 재사용을 가려낸다")
        self.assertTrue(unit["acquired_at"] and unit["lease_expires_at"])

        path = self.root / durable.EXECUTION_DIR / f"{unit['id']}.json"
        self.assertTrue(path.is_file(), "기록이 남지 않으면 되살릴 근거가 없다")
        self.assertEqual(durable.load_unit(unit["id"], root=self.root)["id"],
                         unit["id"])

    def test_unit_ids_are_unique(self):
        ids = set()
        for _ in range(3):
            task_id = self.running_task()
            unit = durable.acquire(self.conn, task_id, root=self.root)
            ids.add(unit["id"])
        self.assertEqual(len(ids), 3)

    def test_one_live_unit_per_task(self):
        task_id = self.running_task()
        durable.acquire(self.conn, task_id, root=self.root)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.acquire(self.conn, task_id, root=self.root)
        self.assertIn("이미 살아 있는", str(ctx.exception))

    def test_a_released_unit_frees_the_task(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        durable.release(unit["id"], root=self.root, note="정상 종료")
        self.assertEqual(durable.unit_for_task(task_id, root=self.root), None)
        again = durable.acquire(self.conn, task_id, root=self.root)
        self.assertNotEqual(again["id"], unit["id"])

    def test_only_a_running_task_can_be_leased(self):
        task_id = self.make_task()
        with self.assertRaises(durable.DurableError) as ctx:
            durable.acquire(self.conn, task_id, root=self.root)
        self.assertIn(states.RUNNING, str(ctx.exception))

    def test_a_pid_we_do_not_own_is_refused(self):
        """아무 pid 나 등록할 수 있으면 "죽은 단위만 회수한다" 가 관문이 아니다.

        **`os.getppid()` 를 쓰지 않는다.** 스위트가 고아로 돌면(background
        실행·`nohup` — 부모가 1 로 재부모화된다) `acquire` 는 `_assert_owned`
        에 닿기도 전에 `recovery._assert_pid` 의 `number <= 1` 갈래에서
        `RecoveryError` 를 낸다. 그러면 이 시험은 실패도 아닌 **에러**가 되고,
        재려던 거부는 재지 못한다 (실측: 고아 부모로 돌린 전체 실행이
        `FAILED (errors=1)`, 보통 부모로는 통과 — 같은 코드, 다른 결과).

        그래서 살아 있는 비자손 pid 를 직접 만들고(`orphan()`), 거부가
        **소유권 관문**에서 났음을 메시지로 확인한다 — "그런 프로세스가 없다"
        나 "다룰 수 있는 pid 가 아니다" 로 새어 나가면 여기서 걸린다.
        """
        pid = self.orphan()
        task_id = self.running_task()
        with self.assertRaises(durable.DurableError) as ctx:
            durable.acquire(self.conn, task_id, root=self.root, pid=pid)
        message = str(ctx.exception)
        self.assertIn("책임질 수 있는 pid", message)
        self.assertIn("자손만 다룬다", message)
        self.assertEqual(durable.list_units(root=self.root), [],
                         "거부된 취득은 기록을 남기지 않는다")

    def test_a_dead_pid_cannot_be_leased(self):
        """이미 없는 pid 에는 신원을 박을 수 없다."""
        proc = self.child()
        pid = self.kill(proc)
        task_id = self.running_task()
        with self.assertRaises(durable.DurableError) as ctx:
            durable.acquire(self.conn, task_id, root=self.root, pid=pid)
        self.assertIn("그런 프로세스가 없다", str(ctx.exception))
        self.assertEqual(durable.list_units(root=self.root), [])

    def test_unit_paths_stay_inside_the_execution_directory(self):
        for bad in ("../escape", "a/b", "", "..", "/etc/passwd"):
            with self.subTest(bad=bad):
                with self.assertRaises(durable.DurableError):
                    durable.unit_path(bad, self.root)


class LeaseHeartbeatTest(DurableTestBase):
    def test_heartbeat_extends_the_lease(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               lease_seconds=1)
        first = unit["lease_expires_at"]
        renewed = durable.heartbeat(unit["id"], root=self.root,
                                    lease_seconds=600)
        self.assertGreater(durable._parse(renewed["lease_expires_at"]),
                           durable._parse(first))
        self.assertEqual(durable.judge(renewed).verdict, durable.ALIVE)

    def test_an_expired_lease_alone_is_not_death(self):
        """약속이 끊긴 것과 죽은 것은 다르다. 살아 있으면 회수하지 않는다."""
        proc = self.child()
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=0)
        self.assertLessEqual(durable.lease_remaining(unit), 0)
        verdict = durable.judge(unit)
        self.assertEqual(verdict.verdict, durable.ALIVE)
        self.assertIn("lease 는 끊겼지만", verdict.reason)
        with self.assertRaises(durable.DurableError):
            durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertEqual(self.row(task_id)["status"], states.RUNNING)

    def test_heartbeat_refuses_when_the_owner_is_gone(self):
        """갱신은 주장이다. 주장만 받으면 lease 는 아무것도 재지 않는다."""
        proc = self.child()
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=60)
        self.kill(proc)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.heartbeat(unit["id"], root=self.root)
        self.assertIn("소유 프로세스가 이미 없다", str(ctx.exception))

    def test_heartbeat_refuses_a_finished_unit(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        durable.release(unit["id"], root=self.root)
        with self.assertRaises(durable.DurableError):
            durable.heartbeat(unit["id"], root=self.root)


# ================================================================== AC2


class CrashDetectionTest(DurableTestBase):
    """실제로 죽인 프로세스만 죽었다고 말한다."""

    def leased_child(self, *, lease_seconds: int = 0, max_attempts: int = 3):
        proc = self.child()
        task_id = self.running_task(max_attempts=max_attempts)
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=lease_seconds)
        return proc, task_id, unit

    def test_a_killed_process_is_detected_as_dead(self):
        proc, _task_id, unit = self.leased_child()
        self.assertEqual(durable.liveness(unit).verdict, durable.ALIVE)

        self.kill(proc)

        verdict = durable.judge(durable.load_unit(unit["id"], root=self.root))
        self.assertEqual(verdict.verdict, durable.DEAD, verdict.reason)
        self.assertIn("그런 프로세스가 없다", verdict.reason)

    def test_a_reused_pid_is_not_the_same_process(self):
        proc, _task_id, unit = self.leased_child()
        forged = dict(unit, pid_key="starttime:1")
        self.assertEqual(durable.liveness(forged).verdict, durable.DEAD)
        self.assertIn("재사용", durable.liveness(forged).reason)
        self.assertIsNone(proc.poll(), "판정은 프로세스를 건드리지 않는다")

    def test_unjudgeable_liveness_is_treated_as_alive(self):
        """`/proc` 이 없으면 아무것도 판정하지 못한다 — 그러면 회수하지 않는다."""
        proc, task_id, unit = self.leased_child()
        self.kill(proc)
        missing = Path(self.root) / "no-proc-here"
        with mock.patch.object(recovery, "PROC_DIR", missing):
            verdict = durable.judge(unit)
            self.assertEqual(verdict.verdict, durable.UNKNOWN, verdict.reason)
            self.assertFalse(durable.is_dead(unit))
            with self.assertRaises(durable.DurableError) as ctx:
                durable.reclaim(self.conn, unit["id"], root=self.root)
            self.assertIn("판정하지 못한", str(ctx.exception))
            self.assertEqual(
                durable.sweep(self.conn, root=self.root),
                [{"unit": unit["id"], "task_id": task_id,
                  "verdict": durable.UNKNOWN,
                  "reason": verdict.reason, "reclaimed": False, "error": None}])
        self.assertEqual(self.row(task_id)["status"], states.RUNNING)
        self.assertEqual(
            durable.load_unit(unit["id"], root=self.root)["state"],
            durable.ACTIVE, "판정 불가는 기록도 바꾸지 않는다")

    def test_an_unreadable_lease_is_not_expiry(self):
        proc, _task_id, unit = self.leased_child()
        self.kill(proc)
        broken = dict(unit, lease_expires_at="언젠가")
        self.assertIsNone(durable.lease_remaining(broken))
        verdict = durable.judge(broken)
        self.assertEqual(verdict.verdict, durable.UNKNOWN)
        self.assertIn("lease 시각", verdict.reason)

    def test_a_record_without_identity_cannot_be_judged(self):
        proc, _task_id, unit = self.leased_child()
        self.kill(proc)
        forged = dict(unit, pid_key="")
        self.assertEqual(durable.judge(forged).verdict, durable.UNKNOWN)

    def test_a_finished_unit_is_not_judged(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               lease_seconds=0)
        released = durable.release(unit["id"], root=self.root)
        self.assertEqual(durable.judge(released).verdict, durable.UNKNOWN)
        self.assertFalse(durable.is_dead(released))


class UnreadableRecordTest(DurableTestBase):
    """읽지 못한 기록은 **없는 기록이 아니다.**

    조용히 건너뛰면 그 단위는 목록에서 사라지고, 사라진 단위는 `unit_for_task`
    에게 `None` 으로 보인다 — 그러면 이미 lease 를 가진 task 에 두 번째 lease 가
    나간다. lease 가 막으려던 바로 그 일이다.
    """

    def corrupt(self, unit_id: str) -> Path:
        path = durable.unit_path(unit_id, self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json", encoding="utf-8")
        return path

    def test_a_corrupt_record_does_not_hand_out_a_second_lease(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        self.corrupt(unit["id"])

        with self.assertRaises(durable.DurableError) as ctx:
            durable.unit_for_task(task_id, root=self.root)
        self.assertIn("읽지 못한", str(ctx.exception))
        self.assertIn(f"{unit['id']}.json", str(ctx.exception))

        with self.assertRaises(durable.DurableError):
            durable.acquire(self.conn, task_id, root=self.root)
        self.assertEqual(
            [e for e in durable.list_units(root=self.root)
             if e.get("state") == durable.ACTIVE], [],
            "깨진 기록은 읽힌 목록에 없다 — 그래서 그 목록만 보면 안 된다")

    def test_sweep_reports_what_it_could_not_read(self):
        self.corrupt("broken-0001")
        report = durable.sweep(self.conn, root=self.root)
        self.assertEqual(len(report), 1)
        line = report[0]
        self.assertEqual(line["unit"], "broken-0001.json")
        self.assertEqual(line["verdict"], durable.UNKNOWN)
        self.assertIsNone(line["task_id"])
        self.assertFalse(line["reclaimed"])
        self.assertIn("읽지 못했다", line["reason"])

    def test_an_unreadable_ledger_stops_the_reclaim_count(self):
        """셈의 대조를 할 수 없으면 회수도 하지 않는다 (fail-closed)."""
        task_id = self.running_task()
        self.corrupt("broken-0002")
        self.assertEqual(len(durable.unreadable_units(root=self.root)), 1)
        with self.assertRaises(durable.DurableError):
            durable.reclaim_count(task_id, root=self.root, conn=self.conn)


# ================================================================== AC3 · AC4


class ReclaimTest(DurableTestBase):
    """죽은 실행은 되살아나고, 그 값을 시도 예산으로 치르지 않는다."""

    def crash(self, *, max_attempts: int = 3):
        """실행 중이던 프로세스를 실제로 죽인다. (task_id, unit) 을 돌려준다."""
        proc = self.child()
        task_id = self.running_task(max_attempts=max_attempts)
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=0)
        self.kill(proc)
        return task_id, unit

    def crash_again(self, task_id: int):
        proc = self.child()
        tasks.start(self.conn, task_id)
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=0)
        self.kill(proc)
        return unit

    def test_killing_the_worker_leaves_the_task_stuck_without_reclaim(self):
        """회수가 없으면 무엇이 문제인지부터 잰다 — 이것이 이 모듈의 존재 이유다."""
        task_id, _unit = self.crash()
        row = self.row(task_id)
        self.assertEqual(row["status"], states.RUNNING)
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(states.ALLOWED[states.RUNNING],
                         frozenset({states.VERIFYING, states.FAILED,
                                    states.BLOCKED}),
                         "RUNNING 에서 READY 로 가는 간선은 없다")

    def test_a_killed_worker_is_reclaimed_to_a_runnable_state(self):
        task_id, unit = self.crash()
        result = durable.reclaim(self.conn, unit["id"], root=self.root)

        self.assertEqual(result["judgement"].verdict, durable.DEAD)
        self.assertEqual(self.row(task_id)["status"], states.READY)
        stored = durable.load_unit(unit["id"], root=self.root)
        self.assertEqual(stored["state"], durable.RECLAIMED)
        self.assertFalse(stored["attempt_consumed"])
        self.assertEqual(stored["attempts_restored_to"], 0)
        self.assertTrue(stored["reclaimed_at"])

    def test_attempts_do_not_increase_across_a_kill_and_reclaim(self):
        """AC4 — 실측. 죽은 것은 프로세스인데 값을 시도 예산이 치르면 안 된다."""
        task_id, unit = self.crash()
        self.assertEqual(self.row(task_id)["attempts"], 1)

        durable.reclaim(self.conn, unit["id"], root=self.root)

        row = self.row(task_id)
        self.assertEqual(row["attempts"], 0, "회수는 시도를 되돌린다")
        self.assertEqual(row["max_attempts"], 3, "예산을 넓히지도 않는다")
        self.assertEqual(row["status"], states.READY)

        restarted = tasks.start(self.conn, task_id)
        self.assertEqual(restarted["attempts"], 1,
                         "되살아난 실행은 같은 시도 번호를 다시 쓴다")
        self.assertEqual(restarted["max_attempts"], 3)

    def test_repeated_crashes_never_exhaust_the_attempt_budget(self):
        """세 번 죽으면 예산이 소진되던 자리. 회수는 그 셈에 들어가지 않는다."""
        task_id, unit = self.crash(max_attempts=3)
        durable.reclaim(self.conn, unit["id"], root=self.root)
        for _ in range(3):
            unit = self.crash_again(task_id)
            durable.reclaim(self.conn, unit["id"], root=self.root)
            row = self.row(task_id)
            self.assertEqual(row["status"], states.READY)
            self.assertEqual(row["attempts"], 0)
            self.assertNotEqual(row["status"], states.BLOCKED)

        self.assertEqual(durable.reclaim_count(task_id, root=self.root), 4)
        started = tasks.start(self.conn, task_id)
        self.assertEqual(started["status"], states.RUNNING)
        self.assertEqual(started["attempts"], 1)

    def test_a_real_failure_still_consumes_the_budget(self):
        """회수가 실패까지 무료로 만들면 안 된다 — 예산은 그대로 돈다."""
        task_id, unit = self.crash(max_attempts=2)
        durable.reclaim(self.conn, unit["id"], root=self.root)
        for expected in (1, 2):
            tasks.start(self.conn, task_id)
            self.assertEqual(self.row(task_id)["attempts"], expected)
            tasks.transition(self.conn, task_id, states.FAILED, "reviewer", "반려")
            tasks.retry(self.conn, task_id)
        self.assertEqual(self.row(task_id)["status"], states.BLOCKED,
                         "실제 실패 두 번은 여전히 예산을 소진시킨다")

    def test_reclaim_is_visible_in_the_transition_log(self):
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        rows = self.conn.execute(
            "SELECT from_status, to_status, note FROM transitions"
            " WHERE task_id = ? ORDER BY id", (task_id,)).fetchall()
        path = [(r["from_status"], r["to_status"]) for r in rows]
        self.assertEqual(path[-2:], [(states.RUNNING, states.FAILED),
                                     (states.FAILED, states.READY)])
        self.assertIn(unit["id"], rows[-2]["note"])
        self.assertIn("시도 소비 아님", rows[-1]["note"])

    def test_a_live_unit_is_never_reclaimed(self):
        """lease 가 남았든 끊겼든, 프로세스가 살아 있으면 회수하지 않는다.

        두 경우를 함께 재는 이유: lease 만 보고 회수하면 heartbeat 를 놓친
        느린 worker 가 자기 task 를 빼앗기고, 같은 task 를 둘이 밀게 된다.
        """
        for lease in (60, 0):
            with self.subTest(lease=lease):
                proc = self.child()
                task_id = self.running_task()
                unit = durable.acquire(self.conn, task_id, root=self.root,
                                       pid=proc.pid, lease_seconds=lease)
                with self.assertRaises(durable.DurableError) as ctx:
                    durable.reclaim(self.conn, unit["id"], root=self.root)
                self.assertIn("죽었다고 판정되지 않았다", str(ctx.exception))
                self.assertEqual(self.row(task_id)["status"], states.RUNNING)
                self.assertEqual(self.row(task_id)["attempts"], 1)
                self.assertIsNone(proc.poll())

    def test_reclaim_refuses_when_the_execution_already_moved_on(self):
        task_id, unit = self.crash()
        tasks.transition(self.conn, task_id, states.VERIFYING, "implementer")
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertIn(states.VERIFYING, str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.VERIFYING)

    def test_reclaim_refuses_a_stale_record(self):
        """기록의 attempt 와 DB 의 attempts 가 다르면 그 단위는 지난 실행이다."""
        task_id, unit = self.crash()
        self.conn.execute("UPDATE tasks SET attempts = 2 WHERE id = ?", (task_id,))
        self.conn.commit()
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertIn("낡은 기록", str(ctx.exception))
        self.assertEqual(self.row(task_id)["attempts"], 2, "건드리지 않는다")

    def test_a_forged_record_cannot_invent_a_refund(self):
        """복원값은 기록된 `attempts_before` 하나뿐이고 정합성을 대조한다."""
        task_id, unit = self.crash()
        forged = durable.load_unit(unit["id"], root=self.root)
        forged["attempts_before"] = -5
        durable._write(durable.unit_path(unit["id"], self.root), forged)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertIn("정합하지 않다", str(ctx.exception))
        self.assertEqual(self.row(task_id)["attempts"], 1)

    def test_reclaims_are_bounded(self):
        """무제한 환불이면 `max_attempts` 가 아무것도 아니게 된다."""
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        for _ in range(durable.MAX_RECLAIMS - 1):
            durable.reclaim(self.conn, self.crash_again(task_id)["id"],
                            root=self.root)
        last = self.crash_again(task_id)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, last["id"], root=self.root)
        self.assertIn("상한", str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.RUNNING,
                         "상한을 넘으면 사람 판단으로 넘긴다")

    def test_the_reclaim_bound_is_a_number_not_a_decoration(self):
        """상한 값 자체가 계약이다 — 크게 잡으면 상한은 있으나 마나다.

        #110 리뷰의 변이 실험에서 `MAX_RECLAIMS = 500` 이 46개 시험을 전부
        통과했다. 상한을 **넘는지**만 재고 상한이 **얼마인지**는 아무도
        재지 않았기 때문이다. `max_attempts` 의 기본값은 3 이므로, 회수
        상한이 그보다 크게 벌어질수록 "죽은 실행만 되돌린다" 는 문장은
        "사실상 무제한" 에 가까워진다.
        """
        self.assertEqual(durable.MAX_RECLAIMS, 5)
        task_id = self.make_task()
        self.assertLessEqual(
            durable.MAX_RECLAIMS, 2 * self.row(task_id)["max_attempts"],
            "회수 상한이 시도 예산보다 크게 벌어지면 상한이 장식이 된다")

    def test_a_refund_that_failed_is_not_counted_as_a_reclaim(self):
        """DB 되돌리기가 실패한 단위는 **환불이 일어나지 않은 자리**다.

        그것을 원장 셈에 넣으면 DB 셈(0)과 영영 어긋나고, 어긋남은 그 task 의
        회수를 통째로 막는다 — 즉 실패 한 번이 그 task 의 회수 기능을
        영구히 닫는다. `ledger_reclaim_count` 의 `reclaim_error` 제외가
        막는 것이 이것이다.
        """
        task_id, unit = self.crash()
        with mock.patch.object(tasks, "transition",
                               side_effect=RuntimeError("DB 가 잠겼다")):
            with self.assertRaises(RuntimeError):
                durable.reclaim(self.conn, unit["id"], root=self.root)

        stored = durable.load_unit(unit["id"], root=self.root)
        self.assertEqual(stored["state"], durable.RECLAIMED, "단위는 봉인됐다")
        self.assertIn("DB 가 잠겼다", stored["reclaim_error"])
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id), 0,
                         "환불은 일어나지 않았다")
        self.assertEqual(durable.ledger_reclaim_count(task_id, root=self.root), 0,
                         "환불이 없었던 자리를 세면 두 셈이 영영 어긋난다")
        self.assertEqual(
            durable.reclaim_count(task_id, root=self.root, conn=self.conn), 0)

        proc = self.child()
        fresh = durable.acquire(self.conn, task_id, root=self.root,
                                pid=proc.pid, lease_seconds=0)
        self.kill(proc)
        durable.reclaim(self.conn, fresh["id"], root=self.root)
        self.assertEqual(self.row(task_id)["attempts"], 0,
                         "되돌리기 실패 한 번이 이후 회수를 막지 않는다")

    def forge(self, task_id: int, unit_id: str) -> dict:
        """`acquire()` 를 부른 적 없는 task 에 **손으로** 기록을 놓는다.

        `_workspace/execution/` 은 셸로 쓸 수 있는 자리이므로 이것은 가정이
        아니라 실제로 가능한 일이다. pid 는 정말 죽인 자식의 것을 쓴다 —
        신원까지 진짜여야 판정층이 `DEAD` 를 내고, 그래야 **상한 층 하나만**
        재게 된다.
        """
        proc = self.child()
        pid, key = proc.pid, recovery.process_identity(proc.pid)
        self.kill(proc)
        row = self.row(task_id)
        entry = {
            "id": unit_id, "task_id": int(task_id), "goal_id": self.goal_id,
            "attempt": int(row["attempts"]),
            "attempts_before": int(row["attempts"]) - 1,
            "max_attempts": int(row["max_attempts"]), "owner": "forger",
            "pid": pid, "pid_key": key, "origin": "forged",
            "state": durable.ACTIVE, "lease_seconds": 0,
            "acquired_at": "2020-01-01T00:00:00+00:00",
            "heartbeat_at": "2020-01-01T00:00:00+00:00",
            "lease_expires_at": "2020-01-01T00:00:00+00:00", "events": [],
        }
        durable._write(durable.unit_path(unit_id, self.root), entry)
        return entry

    def test_the_bound_is_counted_in_the_db_not_in_the_deletable_ledger(self):
        """상한의 셈이 `_workspace/execution/` 에 있으면 상한이 아니다.

        실측(고치기 전): 5/5 에 닿은 뒤 `RECLAIMED` 파일을 지우면 셈이 0 이 되고
        환불이 다시 나갔다 — `max_attempts=2` 인 task 에 12회. 셈을 DB 의
        `transitions` 표로 옮기면 파일을 지워도 줄지 않는다.
        """
        task_id, unit = self.crash(max_attempts=2)
        durable.reclaim(self.conn, unit["id"], root=self.root)
        for _ in range(durable.MAX_RECLAIMS - 1):
            durable.reclaim(self.conn, self.crash_again(task_id)["id"],
                            root=self.root)
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id),
                         durable.MAX_RECLAIMS)

        removed = 0
        for path in (self.root / durable.EXECUTION_DIR).glob("*.json"):
            if durable._read(path)["state"] == durable.RECLAIMED:
                path.unlink()
                removed += 1
        self.assertEqual(removed, durable.MAX_RECLAIMS, "원장을 실제로 지웠다")
        self.assertEqual(durable.ledger_reclaim_count(task_id, root=self.root), 0)
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id),
                         durable.MAX_RECLAIMS, "DB 셈은 파일 삭제로 줄지 않는다")

        last = self.crash_again(task_id)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, last["id"], root=self.root)
        self.assertIn("어긋난다", str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.RUNNING)
        self.assertEqual(self.row(task_id)["attempts"], 1, "환불은 나가지 않았다")
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id),
                         durable.MAX_RECLAIMS)

    def test_the_reclaim_marker_is_part_of_the_record_format(self):
        """표식을 바꾸면 이미 DB 에 남은 회수들이 셈에서 조용히 사라진다."""
        self.assertEqual(durable.RECLAIM_NOTE_PREFIX, "crash reclaim:")
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        note = self.conn.execute(
            "SELECT note FROM transitions WHERE task_id = ? AND to_status = ?"
            " ORDER BY id DESC LIMIT 1",
            (task_id, states.READY)).fetchone()["note"]
        self.assertTrue(note.startswith(durable.RECLAIM_NOTE_PREFIX), note)
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id), 1)

    def test_a_ledger_that_disagrees_with_the_db_is_refused_not_averaged(self):
        """어긋남 앞에서 작은 쪽을 고르면 위조가 이긴다. 둘 다 거부한다."""
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        planted = dict(durable.load_unit(unit["id"], root=self.root),
                       id="planted-0001")
        durable._write(durable.unit_path("planted-0001", self.root), planted)

        self.assertEqual(durable.db_reclaim_count(self.conn, task_id), 1)
        self.assertEqual(durable.ledger_reclaim_count(task_id, root=self.root), 2)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim_count(task_id, root=self.root, conn=self.conn)
        self.assertIn("DB 1 / 원장 2", str(ctx.exception))

    def test_a_record_for_a_task_that_never_leased_still_costs_the_bound(self):
        """위조는 여전히 통한다 — 막지 못하는 것은 막지 못한다고 적었다.

        상한이 묶는 것은 **횟수**다. 위조든 진짜 crash 든 한 task 가 받는
        환불의 총합은 `MAX_RECLAIMS` 를 넘지 못한다.
        """
        task_id = self.running_task(max_attempts=2)
        refunds = 0
        for index in range(durable.MAX_RECLAIMS + 3):
            if self.row(task_id)["status"] != states.RUNNING:
                tasks.start(self.conn, task_id)
            self.forge(task_id, f"forged-{index:03d}")
            try:
                durable.reclaim(self.conn, f"forged-{index:03d}", root=self.root)
                refunds += 1
            except durable.DurableError as exc:
                self.assertIn("상한", str(exc))
        self.assertEqual(refunds, durable.MAX_RECLAIMS,
                         "위조 기록도 상한 위로는 환불되지 않는다")
        self.assertEqual(durable.db_reclaim_count(self.conn, task_id),
                         durable.MAX_RECLAIMS)

    def test_reclaim_records_an_actor_the_task_log_allows(self):
        """`actor="recovery"` 는 `tasks.ACTORS` 에 없는 값이었다."""
        self.assertIn(
            inspect.signature(durable.reclaim).parameters["actor"].default,
            tasks.ACTORS)
        self.assertIn(
            inspect.signature(durable.sweep).parameters["actor"].default,
            tasks.ACTORS)
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        actors = [r["actor"] for r in self.conn.execute(
            "SELECT actor FROM transitions WHERE task_id = ? ORDER BY id",
            (task_id,)).fetchall()]
        self.assertTrue(actors[-2:])
        for actor in actors:
            self.assertIn(actor, tasks.ACTORS)

    def test_a_reclaimed_unit_is_not_reclaimed_twice(self):
        task_id, unit = self.crash()
        durable.reclaim(self.conn, unit["id"], root=self.root)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertIn(durable.RECLAIMED, str(ctx.exception))
        self.assertEqual(self.row(task_id)["attempts"], 0,
                         "환불은 한 번뿐이다")

    def test_a_released_unit_is_never_reclaimed(self):
        """정상 종료한 단위에 환불이 붙으면 시도 셈이 두 번 도는 셈이 된다.

        여기서만 `judge` 를 죽음으로 **고정한다.** 회수의 앞단 관문
        (단위 상태 확인) 하나만 떼어 재기 위해서다 — 판정 층이 답을 주면
        그 층이 막는지 이 층이 막는지 구분되지 않는다.
        """
        proc = self.child()
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=0)
        durable.release(unit["id"], root=self.root)
        self.kill(proc)
        forced = durable.Judgement(durable.DEAD, "강제 판정")
        with mock.patch.object(durable, "judge", lambda e, now=None: forced):
            with self.assertRaises(durable.DurableError) as ctx:
                durable.reclaim(self.conn, unit["id"], root=self.root)
        self.assertIn("회수 대상이 아니다", str(ctx.exception))
        row = self.row(task_id)
        self.assertEqual((row["status"], row["attempts"]), (states.RUNNING, 1))
        self.assertEqual(durable.load_unit(unit["id"], root=self.root)["state"],
                         durable.RELEASED)

    def test_sweep_reclaims_only_the_dead(self):
        dead_task, dead_unit = self.crash()
        live_proc = self.child()
        live_task = self.running_task()
        live_unit = durable.acquire(self.conn, live_task, root=self.root,
                                    pid=live_proc.pid, lease_seconds=60)

        report = {line["unit"]: line for line in
                  durable.sweep(self.conn, root=self.root)}

        self.assertTrue(report[dead_unit["id"]]["reclaimed"])
        self.assertEqual(report[dead_unit["id"]]["verdict"], durable.DEAD)
        self.assertFalse(report[live_unit["id"]]["reclaimed"])
        self.assertEqual(report[live_unit["id"]]["verdict"], durable.ALIVE)
        self.assertEqual(self.row(dead_task)["status"], states.READY)
        self.assertEqual(self.row(live_task)["status"], states.RUNNING)
        self.assertIsNone(live_proc.poll())

    def test_sweep_keeps_going_after_a_refusal(self):
        blocked_task, blocked_unit = self.crash()
        tasks.transition(self.conn, blocked_task, states.VERIFYING, "implementer")
        dead_task, dead_unit = self.crash()

        report = {line["unit"]: line for line in
                  durable.sweep(self.conn, root=self.root)}

        self.assertIsNotNone(report[blocked_unit["id"]]["error"])
        self.assertTrue(report[dead_unit["id"]]["reclaimed"])
        self.assertEqual(self.row(dead_task)["status"], states.READY)

    def test_time_is_judged_against_the_clock_we_are_given(self):
        """lease 만료는 시각 비교다 — 미래 시각으로도 같은 판정이 나와야 한다."""
        proc = self.child()
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=3600)
        self.assertEqual(durable.judge(unit).verdict, durable.ALIVE)
        self.kill(proc)
        later = durable._now() + timedelta(hours=2)
        self.assertEqual(durable.judge(unit, now=later).verdict, durable.DEAD)
        durable.reclaim(self.conn, unit["id"], root=self.root, now=later)
        self.assertEqual(self.row(task_id)["status"], states.READY)


# ================================================================== AC5


class BoundaryTest(DurableTestBase):
    """헌법 쪽 규칙을 넓히지 않는다 — 새 모듈은 기존 표 안에서 논다."""

    def test_the_tasks_schema_is_untouched(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        durable.release(unit["id"], root=self.root)
        columns = [r["name"] for r in
                   self.conn.execute("PRAGMA table_info(tasks)").fetchall()]
        self.assertEqual(columns, [
            "id", "goal_id", "objective", "priority", "status", "attempts",
            "max_attempts", "acceptance_criteria", "validation_requirements",
            "blocked_reason", "created_at", "updated_at"])

    def test_the_transition_table_is_untouched(self):
        self.assertEqual(states.ALLOWED[states.RUNNING],
                         frozenset({states.VERIFYING, states.FAILED,
                                    states.BLOCKED}))
        self.assertEqual(states.ALLOWED[states.FAILED],
                         frozenset({states.READY, states.BLOCKED}))

    def test_the_limits_section_names_what_this_module_leans_on(self):
        """한계 절은 다음 사람이 읽을 안전 근거다 — 결합을 이름으로 적는다."""
        limits = durable.__doc__
        for name in ("recovery._assert_descendant", "recovery._assert_pid",
                     "recovery.process_identity", "recovery.PROC_DIR",
                     "policy.STATE_STORE_PATHS", "RECLAIM_NOTE_PREFIX"):
            self.assertIn(name, limits, f"한계 절이 {name} 를 적지 않았다")

    def test_records_live_in_their_own_directory(self):
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        path = durable.unit_path(unit["id"], self.root)
        self.assertEqual(path.parent, self.root / durable.EXECUTION_DIR)
        for reserved in ("lkg", "lkg-self", "promotions", "workers"):
            self.assertFalse((self.root / "_workspace" / reserved).exists(),
                             f"남의 자리에 쓰지 않는다 — _workspace/{reserved}")


# ================================================== AC6 · AC7 · AC8 · AC9 (#111)


class FailureClassificationTest(unittest.TestCase):
    """AC6 — 이 실패는 저쪽 것인가 우리 것인가. **모르면 우리 것이다.**

    DB 도 파일도 필요 없는 순수 판정이라 `DurableTestBase` 를 쓰지 않는다.
    """

    def test_overload_and_transient_statuses_are_provider(self):
        for status in (429, 500, 502, 503, 504, 529):
            with self.subTest(status=status):
                verdict = durable.classify(status=status)
                self.assertEqual(verdict.verdict, durable.PROVIDER, verdict.reason)
                self.assertIn(str(status), verdict.reason)

    def test_a_status_outside_the_list_is_ours(self):
        """응답이 왔다면 목록 밖 코드는 저쪽의 과부하가 아니다."""
        for status in (200, 400, 401, 403, 404, 409, 422, 501):
            with self.subTest(status=status):
                self.assertEqual(durable.classify(status=status).verdict,
                                 durable.IMPLEMENTATION)

    def test_connection_failures_are_provider(self):
        for error in (ConnectionResetError("reset"), BrokenPipeError(),
                      ConnectionError(), TimeoutError(), ConnectionResetError,
                      TimeoutError):
            with self.subTest(error=error):
                self.assertEqual(durable.classify(error=error).verdict,
                                 durable.PROVIDER)

    def test_an_unclassifiable_failure_is_implementation(self):
        """분류 불가는 `UNKNOWN` 이 아니다 — 그런 값은 이 판정에 없다.

        모르는 실패를 provider 로 부르면 진짜 결함이 `max_attempts` 를
        비껴가고, 그 순간 예산은 아무것도 재지 않는다.
        """
        cases = [
            {},                                   # 신호가 없다
            {"error": ValueError("boom")},         # 우리 코드가 터졌다
            {"error": AssertionError},             # 시험이 실패했다
            {"error": "ConnectionResetError"},     # 이름만 흉내 낸 문자열
            {"status": "529"},                     # 문자열은 상태 코드가 아니다
            {"status": True},                      # bool 은 int 가 아니다
            {"status": 529.0},                     # float 도 아니다
            {"status": None, "error": None},
        ]
        for kwargs in cases:
            with self.subTest(**kwargs):
                verdict = durable.classify(**kwargs)
                self.assertEqual(verdict.verdict, durable.IMPLEMENTATION,
                                 verdict.reason)

    def test_free_text_is_never_a_classification(self):
        """텍스트에서 529 를 찾기 시작하면 그 숫자를 출력하는 진짜 결함이 샌다."""
        noise = 'API Error: 529 {"type":"overloaded_error"} — Overloaded'
        self.assertEqual(durable.classify(detail=noise).verdict,
                         durable.IMPLEMENTATION)
        self.assertEqual(
            durable.classify(status=400, detail=noise).verdict,
            durable.IMPLEMENTATION)
        self.assertEqual(
            durable.classify(error=ValueError(noise)).verdict,
            durable.IMPLEMENTATION)

    def test_contradictory_signals_close(self):
        """응답 코드가 있는데 연결이 끊겼다는 것은 신호가 어긋난 것이다."""
        self.assertEqual(
            durable.classify(status=400, error=ConnectionResetError()).verdict,
            durable.IMPLEMENTATION)

    def test_there_is_no_third_verdict(self):
        for kwargs in ({}, {"status": 529}, {"status": 404},
                       {"error": TimeoutError()}, {"error": object()}):
            with self.subTest(**kwargs):
                self.assertIn(durable.classify(**kwargs).verdict,
                              (durable.PROVIDER, durable.IMPLEMENTATION))


class BackoffTest(unittest.TestCase):
    """AC7 — 간격이 실제로 늘고, 상한에서 멈춘다. 잠들지 않는다."""

    def test_the_sequence_increases_and_stops_at_the_cap(self):
        waits = [durable.backoff_seconds(i) for i in range(8)]
        self.assertEqual(waits, [5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 300.0, 300.0])
        rising = waits[:6]
        for earlier, later in zip(rising, rising[1:]):
            self.assertGreater(later, earlier, "간격이 늘지 않으면 backoff 가 아니다")
        for wait in waits:
            self.assertLessEqual(wait, durable.PROVIDER_BACKOFF_CAP_SECONDS)

    def test_the_cap_holds_for_absurd_indexes(self):
        """상한이 없으면 열 번째 재시도가 하루를 넘긴다 (그리고 float 이 넘친다)."""
        for index in (7, 50, 10_000):
            with self.subTest(index=index):
                self.assertEqual(durable.backoff_seconds(index),
                                 durable.PROVIDER_BACKOFF_CAP_SECONDS)

    def test_a_bad_retry_index_is_refused(self):
        for index in (-1, 1.5, True, "3", None):
            with self.subTest(index=index):
                with self.assertRaises(durable.DurableError):
                    durable.backoff_seconds(index)

    def test_a_server_declared_wait_is_honoured_when_it_is_longer(self):
        self.assertEqual(durable.backoff_seconds(0, retry_after=120), 120.0)
        self.assertEqual(durable.backoff_seconds(0, retry_after=1), 5.0,
                         "저쪽이 짧게 말해도 우리 backoff 보다 일찍 두드리지 않는다")

    def test_a_server_declared_wait_has_its_own_cap(self):
        self.assertEqual(durable.backoff_seconds(0, retry_after=10 ** 9),
                         durable.RETRY_AFTER_CAP_SECONDS)
        self.assertGreater(durable.RETRY_AFTER_CAP_SECONDS,
                           durable.PROVIDER_BACKOFF_CAP_SECONDS)

    def test_an_unreadable_retry_after_is_ignored_not_guessed(self):
        """`10**400` 은 float 에 담기지 않는다 — 그것도 **읽지 못한 값**이다.

        전에는 여기서 `OverflowError` 가 밖으로 나갔고, 그 예외는
        `provider_retry()` 가 `attempts` 를 이미 되돌린 **뒤에** 터졌다. 부르는
        쪽은 예외를 받는데 상태는 바뀌어 있는 자리가 가장 나쁜 종류의 깨짐이다.
        """
        for value in ("60", -5, float("nan"), float("inf"), True, object(),
                      None, 10 ** 400, -(10 ** 400)):
            with self.subTest(value=value):
                self.assertEqual(durable.backoff_seconds(0, retry_after=value),
                                 5.0)

    def test_the_module_never_sleeps(self):
        """잠드는 모듈은 시험할 수 없다 — 기다리는 것은 부르는 쪽의 일이다."""
        source = inspect.getsource(durable)
        self.assertNotIn("time.sleep", source)
        self.assertNotIn("import time", source)


class ProviderBudgetTest(DurableTestBase):
    """AC8 — provider 실패는 자기 예산을 쓰고 `max_attempts` 를 먹지 않는다."""

    def provider_failure(self, task_id: int, **kwargs) -> dict:
        kwargs.setdefault("status", 529)
        return durable.provider_retry(self.conn, task_id, root=self.root,
                                      **kwargs)

    def restart(self, task_id: int) -> None:
        if self.row(task_id)["status"] == states.READY:
            tasks.start(self.conn, task_id)

    def test_the_provider_budget_and_its_marker_are_pinned(self):
        """표식이 겹치면 두 예산이 서로를 세고, 상한 값이 크면 예산이 장식이 된다."""
        self.assertEqual(durable.MAX_PROVIDER_RETRIES, 8)
        self.assertEqual(durable.PROVIDER_NOTE_PREFIX, "provider retry:")
        self.assertNotEqual(durable.PROVIDER_NOTE_PREFIX,
                            durable.RECLAIM_NOTE_PREFIX)
        self.assertEqual(durable.PROVIDER_STATUSES,
                         frozenset({429, 500, 502, 503, 504, 529}))

    def test_repeated_provider_failures_do_not_touch_the_attempt_budget(self):
        """AC8 — 실측. 529 가 여덟 번 와도 `attempts` 는 제자리다."""
        task_id = self.running_task(max_attempts=2)
        for _ in range(durable.MAX_PROVIDER_RETRIES):
            self.restart(task_id)
            self.assertEqual(self.row(task_id)["attempts"], 1)
            result = self.provider_failure(task_id)
            self.assertEqual(result["outcome"], durable.RETRY_SCHEDULED)
            row = self.row(task_id)
            self.assertEqual(row["status"], states.READY)
            self.assertEqual(row["attempts"], 0, "provider 장애는 시도를 먹지 않는다")
            self.assertEqual(row["max_attempts"], 2, "예산을 넓히지도 않는다")

        self.assertEqual(durable.provider_retry_count(self.conn, task_id),
                         durable.MAX_PROVIDER_RETRIES)
        started = tasks.start(self.conn, task_id)
        self.assertEqual((started["status"], started["attempts"]),
                         (states.RUNNING, 1),
                         "여덟 번의 외부 장애 뒤에도 첫 시도가 남아 있다")

    def test_a_genuine_implementation_failure_still_consumes_the_budget(self):
        """대조군 — provider 예산이 실패까지 무료로 만들면 안 된다."""
        task_id = self.running_task(max_attempts=2)
        self.provider_failure(task_id)
        self.assertEqual(self.row(task_id)["attempts"], 0)

        for expected in (1, 2):
            tasks.start(self.conn, task_id)
            self.assertEqual(self.row(task_id)["attempts"], expected)
            tasks.transition(self.conn, task_id, states.FAILED, "reviewer", "반려")
            tasks.retry(self.conn, task_id)

        row = self.row(task_id)
        self.assertEqual(row["status"], states.BLOCKED,
                         "진짜 실패 두 번은 여전히 예산을 소진시킨다")
        self.assertIn("소진", row["blocked_reason"])
        self.assertEqual(durable.provider_retry_count(self.conn, task_id), 1,
                         "구현 실패는 provider 예산을 쓰지 않는다")

    def test_an_unclassifiable_failure_never_reaches_the_provider_budget(self):
        """AC6 의 fail-closed 를 예산 층에서 다시 잰다."""
        task_id = self.running_task(max_attempts=2)
        cases = [{"status": None},
                 {"status": None,
                  "detail": 'API Error: 529 {"type":"overloaded_error"}'},
                 {"status": "529"},
                 {"status": 400},
                 {"status": None, "error": ValueError("boom")}]
        for kwargs in cases:
            with self.subTest(**kwargs):
                with self.assertRaises(durable.DurableError) as ctx:
                    self.provider_failure(task_id, **kwargs)
                self.assertIn("provider 장애로 분류되지 않았다", str(ctx.exception))

        row = self.row(task_id)
        self.assertEqual((row["status"], row["attempts"]), (states.RUNNING, 1),
                         "거부는 아무것도 건드리지 않는다")
        self.assertEqual(durable.provider_retry_count(self.conn, task_id), 0)

    def test_budget_exhaustion_stops_at_a_human_with_no_new_decision(self):
        """AC9 — 사람에게 올라가되 이미 있는 어휘(`BLOCKED`)로 올라간다."""
        task_id = self.running_task(max_attempts=2)
        for _ in range(durable.MAX_PROVIDER_RETRIES):
            self.restart(task_id)
            self.provider_failure(task_id)
        self.restart(task_id)

        result = self.provider_failure(task_id)

        self.assertEqual(result["outcome"], durable.ESCALATED)
        self.assertIsNone(result["wait_seconds"], "예산이 끝나면 기다릴 시각이 없다")
        row = self.row(task_id)
        self.assertEqual(row["status"], states.BLOCKED)
        self.assertIn(durable.PROVIDER_BLOCK_REASON, row["blocked_reason"])
        self.assertEqual(row["max_attempts"], 2, "예산을 넓히지 않는다")
        self.assertEqual(durable.provider_retry_count(self.conn, task_id),
                         durable.MAX_PROVIDER_RETRIES,
                         "소진 전이는 예산을 더 쓰지 않는다")

        tasks.unblock(self.conn, task_id, "사람이 확인했다")
        last = self.conn.execute(
            "SELECT actor, from_status FROM transitions WHERE task_id = ?"
            " ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
        self.assertEqual((last["actor"], last["from_status"]),
                         ("human", states.BLOCKED),
                         "해제는 사람의 결정이다 — 그래서 새 어휘가 필요 없었다")

    def test_the_wait_grows_across_repeated_provider_failures(self):
        """AC7 을 실제 재시도 흐름에서 잰다. 시계는 주입한다 — 잠들지 않는다."""
        task_id = self.running_task(max_attempts=2)
        fixed = durable._parse("2026-01-01T00:00:00+00:00")
        waits = []
        for _ in range(durable.MAX_PROVIDER_RETRIES):
            self.restart(task_id)
            result = self.provider_failure(task_id, now=fixed)
            waits.append(result["wait_seconds"])
            self.assertEqual(
                durable._parse(result["retry_at"]),
                fixed + timedelta(seconds=result["wait_seconds"]),
                "언제 다시 시도할지는 주어진 시계로 계산한다")
        self.assertEqual(waits, [5.0, 10.0, 20.0, 40.0, 80.0, 160.0, 300.0, 300.0])
        self.assertEqual(max(waits), durable.PROVIDER_BACKOFF_CAP_SECONDS)

    def test_the_two_budgets_do_not_count_each_other(self):
        """crash 회수와 provider 재시도는 표식이 다르고 셈이 섞이지 않는다."""
        proc = self.child()
        task_id = self.running_task(max_attempts=2)
        unit = durable.acquire(self.conn, task_id, root=self.root,
                               pid=proc.pid, lease_seconds=0)
        self.kill(proc)
        durable.reclaim(self.conn, unit["id"], root=self.root)

        tasks.start(self.conn, task_id)
        self.provider_failure(task_id, status=503)

        self.assertEqual(durable.db_reclaim_count(self.conn, task_id), 1)
        self.assertEqual(durable.provider_retry_count(self.conn, task_id), 1)
        self.assertEqual(durable.ledger_reclaim_count(task_id, root=self.root), 1,
                         "provider 재시도는 회수 원장에 줄을 남기지 않는다")
        self.assertEqual(
            durable.reclaim_count(task_id, root=self.root, conn=self.conn), 1)
        self.assertEqual(self.row(task_id)["attempts"], 0)

    def test_a_provider_retry_is_visible_in_the_transition_log(self):
        task_id = self.running_task(max_attempts=2)
        self.provider_failure(task_id, detail="overloaded_error")
        rows = self.conn.execute(
            "SELECT from_status, to_status, note FROM transitions"
            " WHERE task_id = ? ORDER BY id", (task_id,)).fetchall()
        self.assertEqual([(r["from_status"], r["to_status"]) for r in rows][-2:],
                         [(states.RUNNING, states.FAILED),
                          (states.FAILED, states.READY)])
        self.assertIn("provider 장애", rows[-2]["note"])
        self.assertTrue(rows[-1]["note"].startswith(durable.PROVIDER_NOTE_PREFIX))
        self.assertIn("시도 소비 아님", rows[-1]["note"])

    def test_a_live_unit_blocks_the_provider_path_until_it_is_released(self):
        """물러서려면 그 실행이 끝났다는 근거가 있어야 한다."""
        task_id = self.running_task(max_attempts=2)
        unit = durable.acquire(self.conn, task_id, root=self.root)
        with self.assertRaises(durable.DurableError) as ctx:
            self.provider_failure(task_id)
        self.assertIn("살아 있는 실행 단위", str(ctx.exception))
        self.assertEqual(self.row(task_id)["attempts"], 1)

        durable.release(unit["id"], root=self.root)
        self.assertEqual(self.provider_failure(task_id)["outcome"],
                         durable.RETRY_SCHEDULED)
        self.assertEqual(self.row(task_id)["attempts"], 0)

    def test_provider_retry_refuses_a_task_that_is_not_running(self):
        task_id = self.make_task()
        with self.assertRaises(durable.DurableError) as ctx:
            self.provider_failure(task_id)
        self.assertIn(states.RUNNING, str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.READY)

    def test_the_escalation_does_not_borrow_the_promotion_vocabulary(self):
        """AC9 — `HUMAN_REQUIRED` 의 뜻을 넓히지 않는 가장 싼 방법은 안 쓰는 것이다."""
        self.assertFalse(hasattr(durable, "HUMAN_REQUIRED"),
                         "이 모듈은 승격·복구 판정 어휘를 빌려 오지 않는다")
        self.assertNotIn("promotion", vars(durable),
                         "promotion 을 import 하면 그 뜻이 옮겨 붙는다")
        self.assertEqual(promotion.HUMAN_REQUIRED, "HUMAN_REQUIRED")
        self.assertNotIn(promotion.HUMAN_REQUIRED,
                         (durable.RETRY_SCHEDULED, durable.ESCALATED))
        self.assertEqual(states.ALLOWED[states.RUNNING],
                         frozenset({states.VERIFYING, states.FAILED,
                                    states.BLOCKED}),
                         "탈출구는 이미 표 안에 있던 BLOCKED 다")

    def test_both_provider_outcomes_have_the_same_shape(self):
        """키 집합이 갈리면 드물게 가는 길에서만 `KeyError` 가 난다.

        `result["retry_index"]` 를 읽는 부르는 쪽은 평소에는 멀쩡하다가
        에스컬레이션에서만 터진다 — 가장 늦게 발견되는 종류의 깨짐이다.
        """
        task_id = self.running_task(max_attempts=2)
        self.restart(task_id)
        scheduled = self.provider_failure(task_id)
        self.assertEqual(scheduled["outcome"], durable.RETRY_SCHEDULED)

        for _ in range(durable.MAX_PROVIDER_RETRIES):
            self.restart(task_id)
            escalated = self.provider_failure(task_id)
        self.assertEqual(escalated["outcome"], durable.ESCALATED)

        self.assertEqual(sorted(scheduled), sorted(escalated),
                         "두 길의 키 집합이 같아야 부르는 쪽이 갈라지지 않는다")
        self.assertIsNone(escalated["retry_index"])
        self.assertIsNone(scheduled["blocked_reason"])
        self.assertIsNotNone(scheduled["retry_index"])
        self.assertIsNotNone(escalated["blocked_reason"])

    def test_a_wait_too_wide_for_a_float_does_not_strand_a_committed_refund(self):
        """환불은 이미 DB 에 적혔는데 대기 시간 계산이 터지면 안 된다.

        `10**400` 은 `float()` 이 담지 못한다. 전에는 그 `OverflowError` 가
        `_restore_attempts()` **뒤에서** 나와, 부르는 쪽이 예외를 받았는데
        `attempts` 는 이미 되돌아가 있었다.
        """
        task_id = self.running_task(max_attempts=2)
        before = self.row(task_id)["attempts"]
        result = self.provider_failure(task_id, retry_after=10 ** 400)
        self.assertEqual(result["outcome"], durable.RETRY_SCHEDULED)
        self.assertEqual(result["wait_seconds"], 5.0,
                         "읽지 못한 Retry-After 는 없는 것으로 본다")
        self.assertEqual(self.row(task_id)["attempts"], before - 1)
        self.assertEqual(self.row(task_id)["status"], states.READY)

    def test_provider_retry_refuses_a_running_task_that_never_started(self):
        """`RUNNING` 인데 `attempts` 가 0 인 자리는 실제로 만들 수 있다.

        `states.ALLOWED[READY]` 에 `RUNNING` 이 있고 `tasks.transition()` 은
        임의의 열을 함께 쓴다 — 그래서 `attempts=0` 인 `RUNNING` 은 도달
        가능한 상태다. 되돌릴 시도가 없는 자리에서 `attempts` 를 -1 로
        내리면 예산이 아니라 손상이 된다.
        """
        task_id = self.make_task()
        tasks.transition(self.conn, task_id, states.RUNNING, "orchestrator",
                         "start() 를 거치지 않은 실행", attempts=0)
        self.assertEqual(self.row(task_id)["attempts"], 0)
        with self.assertRaises(durable.DurableError) as ctx:
            self.provider_failure(task_id)
        self.assertIn("attempts", str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.RUNNING,
                         "거부는 아무것도 건드리지 않는다")
        self.assertEqual(self.row(task_id)["attempts"], 0)

    def test_the_limits_section_names_the_provider_side_too(self):
        """새로 연 것에도 한계 절이 있어야 한다 — 이름으로 적는다."""
        limits = durable.__doc__
        for name in ("MAX_PROVIDER_RETRIES", "PROVIDER_NOTE_PREFIX",
                     "PROVIDER_STATUSES", "PROVIDER_ERRORS",
                     "RETRY_AFTER_CAP_SECONDS", "_restore_attempts",
                     "_assert_readable", "tasks.unblock"):
            self.assertIn(name, limits, f"한계·설명 절이 {name} 를 적지 않았다")


# ============================================ AC10 · AC11 · AC12 · AC13 · AC14 (#112)


#: crash 를 **흉내 내지 않고 진짜로 낸다.** `os._exit()` 는 정리 없이 그
#: 자리에서 프로세스를 끝낸다 — atexit 도, 예외 전파도, 버퍼 flush 도 없다.
#: 죽는 지점을 인자로 받으므로 두 창을 정확히 같은 코드로 잰다.
CRASH_SCRIPT = r"""
import os, sys
sys.path.insert(0, sys.argv[1])
from harness import durable

repo, root, run_id, phase, world = sys.argv[1:6]
key = durable.idempotency_key("charge", {"amount": 10})
durable.record_begin(run_id, key, root=root, name="charge",
                     payload={"amount": 10})
if phase == "after-effect":
    with open(world, "a", encoding="utf-8") as handle:
        handle.write("charged\n")
os._exit(9)
"""


class SafeResumeTestBase(DurableTestBase):
    RUN = "run-t0001"

    def setUp(self):
        super().setUp()
        self.world = self.root / "world.log"
        self.calls = []

    # -------------------------------------------------------------- 도우미

    def charge(self, tag: str = "charged"):
        """세상을 바꾸는 효과. 깃발이 아니라 **파일**을 바꾼다."""
        def effect():
            self.calls.append(tag)
            with self.world.open("a", encoding="utf-8") as handle:
                handle.write(tag + "\n")
            return tag
        return effect

    def world_lines(self) -> list:
        if not self.world.exists():
            return []
        return self.world.read_text(encoding="utf-8").split()

    def plan(self, *names, probe=None) -> list:
        return [durable.Step(name, {"amount": index}, self.charge(name), probe)
                for index, name in enumerate(names)]

    def journal_text(self, run_id=None) -> str:
        return durable.journal_path(run_id or self.RUN,
                                    self.root).read_text(encoding="utf-8")

    def rewrite_journal(self, text: str, run_id=None) -> Path:
        path = durable.journal_path(run_id or self.RUN, self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def crash(self, phase: str, run_id=None) -> int:
        """진짜 자식 프로세스를 그 자리에서 끝낸다. 내가 띄운 것만 건드린다."""
        repo = str(Path(durable.__file__).resolve().parents[1])
        proc = subprocess.run(
            [sys.executable, "-c", CRASH_SCRIPT, repo, str(self.root),
             run_id or self.RUN, phase, str(self.world)],
            capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0,
                            f"crash 를 내지 못했다: {proc.stderr}")
        return proc.returncode

    def charge_key(self) -> str:
        return durable.idempotency_key("charge", {"amount": 10})


# ------------------------------------------------------------------- AC10


class IdempotencyKeyTest(unittest.TestCase):
    """키가 **내용에서** 오지 않으면 재개는 아무것도 알아보지 못한다."""

    def test_the_same_content_is_the_same_key(self):
        first = durable.idempotency_key("charge", {"amount": 10, "to": "acme"})
        second = durable.idempotency_key("charge", {"to": "acme", "amount": 10})
        self.assertEqual(first, second, "dict 키 순서는 내용이 아니다")
        self.assertNotEqual(
            first, durable.idempotency_key("charge", {"amount": 11}),
            "내용이 다르면 다른 효과다")
        self.assertNotEqual(
            first, durable.idempotency_key("refund", {"amount": 10, "to": "acme"}),
            "이름도 내용의 일부다")
        self.assertTrue(durable.KEY_RE.fullmatch(first), first)

    def test_the_key_is_the_same_in_another_process(self):
        """재개는 **다른 프로세스**에서 일어난다 — `hash()` 로는 잴 수 없다.

        `PYTHONHASHSEED` 를 바꾼 자식 둘이 같은 값을 내야 한다. 파이썬 문자열
        해시는 시드마다 다르므로, 이 시험은 키가 `hash()` 위에 얹혀 있지
        않다는 사실을 잰다.
        """
        repo = str(Path(durable.__file__).resolve().parents[1])
        script = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "from harness import durable;"
            "print(durable.idempotency_key('charge', {'amount': 10, 'to': 'acme'}))"
        )
        seen = set()
        for seed in ("0", "1", "12345"):
            env = dict(os.environ, PYTHONHASHSEED=seed)
            out = subprocess.run([sys.executable, "-c", script, repo],
                                 capture_output=True, text=True, env=env,
                                 check=True)
            seen.add(out.stdout.strip())
        self.assertEqual(len(seen), 1, f"프로세스마다 키가 달라진다 — {seen}")
        self.assertEqual(
            seen.pop(),
            durable.idempotency_key("charge", {"amount": 10, "to": "acme"}))

    def test_content_that_does_not_harden_gets_no_key(self):
        """굳지 않는 내용을 `str()` 로 눌러 담으면 주소가 섞여 키가 매번 달라진다."""
        for payload in (object(), float("nan"), {1, 2}, lambda: None):
            with self.subTest(payload=payload):
                with self.assertRaises(durable.DurableError):
                    durable.idempotency_key("charge", payload)
        with self.assertRaises(durable.DurableError):
            durable.idempotency_key(object())

    def test_json_cannot_tell_a_tuple_from_a_list_and_neither_can_we(self):
        """한계를 문장이 아니라 시험으로 적어 둔다."""
        self.assertEqual(durable.idempotency_key("x", ("a",)),
                         durable.idempotency_key("x", ["a"]))

    def test_a_hand_written_key_is_not_accepted(self):
        """아무 문자열이나 받으면 '내용에서 온 이름' 이 예의에 달리게 된다."""
        for bad in ("charge", "", "K" + "0" * 32, "k" + "0" * 31, None, 12,
                    "k" + "g" * 32):
            with self.subTest(key=bad):
                with self.assertRaises(durable.DurableError):
                    durable.effect_status("run-t0001", bad)

    def test_a_run_id_does_not_carry_the_attempt(self):
        """attempt 마다 journal 이 갈리면 attempt 2 가 attempt 1 의 효과를 다시 한다."""
        self.assertEqual(durable.run_id_for_task(7), "run-t0007")
        self.assertEqual(durable.run_id_for_task(7), durable.run_id_for_task(7))
        self.assertTrue(durable.RUN_ID_RE.fullmatch(durable.run_id_for_task(7)))


# ------------------------------------------------------------ AC10 · AC11


class SideEffectJournalTest(SafeResumeTestBase):
    """효과보다 기록이 **먼저** 간다 (write-ahead). 그리고 끝난 것은 건너뛴다."""

    def test_the_journal_is_written_before_the_effect_runs(self):
        """효과 안에서 journal 을 들여다본다 — 순서를 주장이 아니라 사실로 잰다."""
        key = durable.idempotency_key("charge", {"amount": 10})
        seen = {}

        def effect():
            seen["status"] = durable.effect_status(self.RUN, key, root=self.root)
            seen["phases"] = [r["phase"] for r in
                              durable.journal_records(self.RUN, root=self.root)]
            return "ok"

        durable.apply_once(self.RUN, key, effect, root=self.root,
                           name="charge", payload={"amount": 10})
        self.assertEqual(seen["status"], durable.OPEN,
                         "효과가 도는 동안 그 효과는 이미 열려 있어야 한다")
        self.assertEqual(seen["phases"], [durable.BEGIN],
                         "COMMIT 은 효과가 끝난 뒤에만 적힌다")
        self.assertEqual(
            [r["phase"] for r in durable.journal_records(self.RUN, root=self.root)],
            [durable.BEGIN, durable.COMMIT])
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.DONE)

    def test_the_journal_records_the_key_and_not_the_payload(self):
        """journal 만 보고 효과를 재구성할 수 없다 — 적는 것은 지문뿐이다."""
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        text = self.journal_text()
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.assertIn(key, text)
        self.assertNotIn("payload\"", text)
        begin = durable.journal_records(self.RUN, root=self.root)[0]
        self.assertEqual(begin["payload_digest"],
                         durable._digest(durable._canonical({"amount": 0}))[:16])

    def test_running_the_same_plan_twice_changes_the_world_once(self):
        """AC11 — 깃발이 아니라 **세상**을 잰다."""
        steps = self.plan("alpha", "beta")
        first = durable.run_plan(self.RUN, steps, root=self.root)
        after_one = self.world_lines()
        second = durable.run_plan(self.RUN, steps, root=self.root)

        self.assertEqual(first["applied"], ["alpha", "beta"])
        self.assertEqual(second["applied"], [])
        self.assertEqual(second["skipped"], ["alpha", "beta"])
        self.assertEqual(self.world_lines(), after_one,
                         "두 번 돌린 세상이 한 번 돌린 세상과 같아야 한다")
        self.assertEqual(self.world_lines(), ["alpha", "beta"])
        self.assertEqual(self.calls, ["alpha", "beta"],
                         "건너뛴다는 것은 효과를 **부르지 않는다**는 뜻이다")

    def test_a_finished_step_is_not_run_again_when_the_plan_grows(self):
        durable.run_plan(self.RUN, self.plan("alpha", "beta"), root=self.root)
        result = durable.run_plan(
            self.RUN, self.plan("alpha", "beta", "gamma", "delta"),
            root=self.root)
        self.assertEqual(result["skipped"], ["alpha", "beta"])
        self.assertEqual(result["applied"], ["gamma", "delta"])
        self.assertEqual(self.world_lines(), ["alpha", "beta", "gamma", "delta"])

    def test_a_plan_cannot_hold_the_same_effect_twice(self):
        """같은 내용은 같은 키다 — 두 번째 칸이 조용히 건너뛰어지는 것이 더 나쁘다."""
        steps = self.plan("alpha") + self.plan("alpha")
        with self.assertRaises(durable.DurableError) as ctx:
            durable.run_plan(self.RUN, steps, root=self.root)
        self.assertIn("두 번", str(ctx.exception))
        self.assertEqual(self.world_lines(), [],
                         "거부는 아무것도 적용하지 않는다")

    def test_a_key_is_never_opened_twice(self):
        key = durable.idempotency_key("charge", {"amount": 10})
        durable.record_begin(self.RUN, key, root=self.root, name="charge")
        with self.assertRaises(durable.DurableError):
            durable.record_begin(self.RUN, key, root=self.root, name="charge")
        durable.record_commit(self.RUN, key, root=self.root, outcome="ok")
        with self.assertRaises(durable.DurableError):
            durable.record_begin(self.RUN, key, root=self.root, name="charge")

    def test_a_commit_needs_an_open_key(self):
        key = durable.idempotency_key("charge", {"amount": 10})
        with self.assertRaises(durable.DurableError):
            durable.record_commit(self.RUN, key, root=self.root)


# ------------------------------------------------------------------- AC13


class CrashResumeTest(SafeResumeTestBase):
    """AC13 — 두 창에서 프로세스를 **진짜로** 죽이고, 재개 뒤 효과가 한 번인지 잰다."""

    def resume_probe(self):
        """세상을 관찰한다. 추론이 아니라 관찰이 `OPEN` 을 푼다."""
        return lambda: "charged" in self.world_lines()

    def test_a_crash_between_the_journal_and_the_effect_leaves_an_open_question(self):
        self.crash("before-effect")
        self.assertEqual(self.world_lines(), [], "효과는 아직 없다")
        self.assertEqual(
            durable.effect_status(self.RUN, self.charge_key(), root=self.root),
            durable.OPEN)

    def test_a_crash_between_the_effect_and_the_journal_leaves_the_same_question(self):
        """두 창이 **같은 모양**으로 수렴한다 — 그래서 journal 만으로는 답할 수 없다."""
        self.crash("after-effect")
        self.assertEqual(self.world_lines(), ["charged"], "효과는 이미 났다")
        self.assertEqual(
            durable.effect_status(self.RUN, self.charge_key(), root=self.root),
            durable.OPEN)

    def test_an_interrupted_effect_refuses_to_resume_on_its_own(self):
        """관찰이 없으면 재개하지 않는다. 낙관도 비관도 근거가 없다."""
        for run_id, phase in (("run-t0001", "before-effect"),
                              ("run-t0002", "after-effect")):
            with self.subTest(phase=phase):
                self.calls.clear()
                self.crash(phase, run_id=run_id)
                before = self.world_lines()
                self.assertEqual(
                    durable.effect_status(run_id, self.charge_key(),
                                          root=self.root), durable.OPEN)
                with self.assertRaises(durable.DurableError) as ctx:
                    durable.apply_once(run_id, self.charge_key(),
                                       self.charge(), root=self.root)
                self.assertIn("열린 채", str(ctx.exception))
                self.assertEqual(self.world_lines(), before,
                                 "거부는 세상을 건드리지 않는다")
                self.assertEqual(self.calls, [], "효과를 부르지도 않았다")

    def test_resume_after_a_crash_before_the_effect_applies_it_exactly_once(self):
        self.crash("before-effect")
        result = durable.apply_once(self.RUN, self.charge_key(),
                                    self.charge("charged"), root=self.root,
                                    name="charge", payload={"amount": 10},
                                    probe=self.resume_probe())
        self.assertEqual(result["outcome"], durable.APPLIED)
        self.assertTrue(result["observed"])
        self.assertEqual(self.world_lines(), ["charged"])
        self.assertEqual(len(self.calls), 1)

    def test_resume_after_a_crash_after_the_effect_applies_it_exactly_once(self):
        """죽은 실행이 이미 한 일을 재개가 다시 하면 그것이 두 번째 사고다."""
        self.crash("after-effect")
        result = durable.apply_once(self.RUN, self.charge_key(),
                                    self.charge("charged"), root=self.root,
                                    name="charge", payload={"amount": 10},
                                    probe=self.resume_probe())
        self.assertEqual(result["outcome"], durable.SKIPPED)
        self.assertTrue(result["observed"])
        self.assertEqual(self.world_lines(), ["charged"],
                         "세상에 charged 는 하나뿐이어야 한다")
        self.assertEqual(self.calls, [], "효과를 부르지 않았다")

    def test_a_resumed_effect_is_settled_and_not_asked_again(self):
        """관찰은 한 번이면 된다 — 답이 journal 에 적혔기 때문이다."""
        self.crash("after-effect")
        asked = []

        def probe():
            asked.append(1)
            return "charged" in self.world_lines()

        durable.apply_once(self.RUN, self.charge_key(), self.charge(),
                           root=self.root, probe=probe)
        again = durable.apply_once(self.RUN, self.charge_key(), self.charge(),
                                   root=self.root, probe=probe)
        self.assertEqual(again["outcome"], durable.SKIPPED)
        self.assertEqual(len(asked), 1)
        self.assertEqual(self.world_lines(), ["charged"])

    def test_a_mid_plan_crash_resumes_at_the_next_step(self):
        """AC11·AC13 을 계획 위에서 함께 잰다."""
        steps = self.plan("alpha", "beta", "gamma")
        first = steps[0]
        durable.apply_once(self.RUN, durable.step_key(first), first.run,
                           root=self.root, name=first.name,
                           payload=first.payload)
        self.assertEqual(self.world_lines(), ["alpha"])

        result = durable.run_plan(self.RUN, steps, root=self.root)
        self.assertEqual(result["skipped"], ["alpha"])
        self.assertEqual(result["applied"], ["beta", "gamma"])
        self.assertEqual(self.world_lines(), ["alpha", "beta", "gamma"])

    def test_an_effect_that_raises_stays_open_rather_than_undone(self):
        """예외가 효과 앞에서 났는지 뒤에서 났는지 이 함수는 모른다."""
        key = durable.idempotency_key("charge", {"amount": 10})

        def boom():
            with self.world.open("a", encoding="utf-8") as handle:
                handle.write("charged\n")
            raise RuntimeError("응답을 받지 못했다")

        with self.assertRaises(RuntimeError):
            durable.apply_once(self.RUN, key, boom, root=self.root)
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.OPEN)
        with self.assertRaises(durable.DurableError):
            durable.apply_once(self.RUN, key, boom, root=self.root)
        self.assertEqual(self.world_lines(), ["charged"])


# ------------------------------------------------------------------- 관찰


class ObservationTest(SafeResumeTestBase):
    """`OPEN` 을 푸는 것은 추론이 아니라 관찰이다 — 그리고 관찰은 진릿값이다."""

    def open_one(self) -> str:
        key = durable.idempotency_key("charge", {"amount": 10})
        durable.record_begin(self.RUN, key, root=self.root, name="charge")
        return key

    def test_an_observation_must_be_true_or_false(self):
        """`bool(어떤 객체)` 로 눌러 담으면 관찰이 아니라 추측이 journal 에 적힌다."""
        key = self.open_one()
        for verdict in ("yes", 1, 0, None, [], object()):
            with self.subTest(verdict=verdict):
                with self.assertRaises(durable.DurableError):
                    durable.apply_once(self.RUN, key, self.charge(),
                                       root=self.root,
                                       probe=lambda v=verdict: v)
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.OPEN, "읽지 못한 관찰은 답이 아니다")

    def test_an_observation_that_fails_is_not_a_no(self):
        key = self.open_one()

        def probe():
            raise OSError("세상을 보지 못했다")

        with self.assertRaises(durable.DurableError) as ctx:
            durable.apply_once(self.RUN, key, self.charge(), root=self.root,
                               probe=probe)
        self.assertIn("관찰", str(ctx.exception))
        self.assertEqual(self.calls, [])

    def test_an_observation_only_answers_an_open_question(self):
        key = durable.idempotency_key("charge", {"amount": 10})
        with self.assertRaises(durable.DurableError):
            durable.resolve_open(self.RUN, key, durable.APPLIED, root=self.root)
        durable.record_begin(self.RUN, key, root=self.root, name="charge")
        durable.resolve_open(self.RUN, key, durable.APPLIED, root=self.root)
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.DONE)
        with self.assertRaises(durable.DurableError):
            durable.resolve_open(self.RUN, key, durable.APPLIED, root=self.root)

    def test_an_observation_of_not_applied_makes_it_doable_again(self):
        key = self.open_one()
        durable.resolve_open(self.RUN, key, durable.NOT_APPLIED, root=self.root,
                             reason="세상에 흔적이 없다")
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.ABSENT)
        durable.apply_once(self.RUN, key, self.charge(), root=self.root)
        self.assertEqual(self.world_lines(), ["charged"])
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.DONE)

    def test_a_verdict_the_observation_cannot_say_is_refused(self):
        key = self.open_one()
        for decision in ("MAYBE", durable.UNKNOWN, durable.OPEN, True, None):
            with self.subTest(decision=decision):
                with self.assertRaises(durable.DurableError):
                    durable.resolve_open(self.RUN, key, decision, root=self.root)

    def test_the_observation_records_who_answered(self):
        key = self.open_one()
        durable.resolve_open(self.RUN, key, durable.APPLIED, root=self.root,
                             actor="human", reason="계좌를 직접 봤다")
        last = durable.journal_records(self.RUN, root=self.root)[-1]
        self.assertEqual(last["phase"], durable.OBSERVE)
        self.assertEqual((last["actor"], last["decision"]),
                         ("human", durable.APPLIED))
        self.assertIn("계좌", last["detail"])


# ------------------------------------------------------------------- AC12


class ResumeCursorTest(SafeResumeTestBase):
    """AC12 — "어디까지 갔는가" 에 journal 만 보고 답한다."""

    def test_the_cursor_answers_after_a_partial_run(self):
        steps = self.plan("alpha", "beta", "gamma")
        durable.run_plan(self.RUN, steps[:1], root=self.root)
        answer = durable.cursor(self.RUN, root=self.root, steps=steps)
        self.assertEqual(answer["position"], 1)
        self.assertEqual(answer["next"], "beta")
        self.assertEqual(answer["remaining"], ["beta", "gamma"])
        self.assertFalse(answer["complete"])
        self.assertIsNone(answer["blocked_on"])

        durable.run_plan(self.RUN, steps, root=self.root)
        done = durable.cursor(self.RUN, root=self.root, steps=steps)
        self.assertEqual(done["position"], 3)
        self.assertIsNone(done["next"])
        self.assertEqual(done["remaining"], [])
        self.assertTrue(done["complete"])

    def test_an_empty_run_has_a_cursor_too(self):
        steps = self.plan("alpha", "beta")
        answer = durable.cursor(self.RUN, root=self.root, steps=steps)
        self.assertEqual((answer["records"], answer["position"]), (0, 0))
        self.assertEqual(answer["next"], "alpha")
        self.assertEqual(answer["last_seq"], -1)
        self.assertFalse(answer["complete"])

    def test_the_cursor_reports_where_it_is_stuck(self):
        self.crash("after-effect")
        answer = durable.cursor(self.RUN, root=self.root)
        self.assertEqual(answer["open"], [self.charge_key()])
        self.assertEqual(answer["blocked_on"], self.charge_key())
        self.assertEqual(answer["done"], [])
        self.assertEqual(answer["records"], 1)

    def test_the_cursor_counts_the_leading_run_not_the_scattered_one(self):
        """3번이 끝나고 2번이 안 끝났으면 자리는 1 이다 — 재개는 이어져야 한다."""
        steps = self.plan("alpha", "beta", "gamma")
        durable.run_plan(self.RUN, [steps[0], steps[2]], root=self.root)
        answer = durable.cursor(self.RUN, root=self.root, steps=steps)
        self.assertEqual(answer["done_count"], 2)
        self.assertEqual(answer["position"], 1)
        self.assertEqual(answer["next"], "beta")
        self.assertEqual(answer["remaining"], ["beta"])
        self.assertFalse(answer["complete"])

    def test_the_cursor_has_one_source_and_it_is_the_journal(self):
        """세는 자리가 둘이면 어긋나고, 어긋나면 답이 아니라 의견이 된다."""
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        source = inspect.getsource(durable.cursor)
        self.assertIn("journal_records", source)
        for other in ("EXECUTION_DIR", "transitions", "conn"):
            self.assertNotIn(other, source, f"cursor 가 {other} 를 근거로 삼는다")

    def test_a_damaged_journal_has_no_cursor(self):
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        self.rewrite_journal(self.journal_text() + "{}\n")
        with self.assertRaises(durable.DurableError):
            durable.cursor(self.RUN, root=self.root)


# ------------------------------------------------------------------- AC14


class DamagedJournalTest(SafeResumeTestBase):
    """AC14 — 읽지 못한 journal 은 **없는 journal 이 아니다.** 재개하지 않는다."""

    def two_records(self) -> list:
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        return self.journal_text().splitlines(keepends=True)

    def assert_refuses(self, needle: str = "") -> str:
        with self.assertRaises(durable.DurableError) as ctx:
            durable.journal_records(self.RUN, root=self.root)
        message = str(ctx.exception)
        if needle:
            self.assertIn(needle, message)
        return message

    def test_a_line_that_is_not_json_refuses(self):
        lines = self.two_records()
        self.rewrite_journal("".join(lines) + "not json at all\n")
        self.assert_refuses()

    def test_a_line_that_is_not_an_object_refuses(self):
        lines = self.two_records()
        self.rewrite_journal("".join(lines) + "[1, 2, 3]\n")
        self.assert_refuses("객체가 아니다")

    def test_a_missing_field_refuses(self):
        lines = self.two_records()
        entry = json.loads(lines[0])
        entry.pop("key")
        self.rewrite_journal(json.dumps(entry) + "\n" + lines[1])
        self.assert_refuses("key")

    def test_an_edited_record_breaks_the_chain(self):
        """서명은 앞 줄을 먹는다 — 내용을 고치면 사슬이 어긋난다."""
        lines = self.two_records()
        entry = json.loads(lines[1])
        entry["outcome"] = '"tampered"'
        self.rewrite_journal(lines[0] + json.dumps(entry) + "\n")
        self.assert_refuses("서명")

    def test_a_deleted_middle_line_refuses(self):
        lines = self.two_records()
        durable.run_plan(self.RUN, self.plan("alpha", "beta"), root=self.root)
        lines = self.journal_text().splitlines(keepends=True)
        self.assertEqual(len(lines), 4)
        self.rewrite_journal(lines[0] + lines[2] + lines[3])
        self.assert_refuses("seq")

    def test_a_reordered_journal_refuses(self):
        durable.run_plan(self.RUN, self.plan("alpha", "beta"), root=self.root)
        lines = self.journal_text().splitlines(keepends=True)
        self.rewrite_journal(lines[0] + lines[1] + lines[3] + lines[2])
        self.assert_refuses()

    def test_a_torn_last_line_refuses(self):
        """crash 가 실제로 남기는 손상 모양이다 — 적다 만 줄."""
        lines = self.two_records()
        self.rewrite_journal("".join(lines) + lines[0][:40])
        self.assert_refuses("끝나지 않았다")

    def signed(self, *records) -> str:
        """**서명이 맞는** journal 을 손으로 짓는다.

        서명 사슬은 손댄 줄을 잡지만, 사슬만으로는 잡지 못하는 손상이 있다 —
        줄 하나하나가 멀쩡한데 **접히지 않는** 경우다 (연 적 없는 키를 닫는다,
        같은 키를 두 번 연다). 그 검사들을 재려면 사슬을 통과하는 journal 이
        필요하다. 아래 시험들이 이 도우미를 쓰는 이유다.
        """
        lines, previous = [], ""
        for index, record in enumerate(records):
            entry = {"seq": index, "at": db.now(), **record}
            entry["sig"] = durable._sign(entry, previous)
            previous = entry["sig"]
            lines.append(durable._canonical(entry))
        return "\n".join(lines) + "\n"

    def test_the_signed_helper_builds_a_journal_that_reads(self):
        """도우미가 사슬을 통과해야 아래 시험들이 사슬이 아닌 것을 잰다."""
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.rewrite_journal(self.signed(
            {"phase": durable.BEGIN, "key": key, "name": "alpha"},
            {"phase": durable.COMMIT, "key": key, "outcome": '"ok"'}))
        self.assertEqual(
            [r["phase"] for r in durable.journal_records(self.RUN, root=self.root)],
            [durable.BEGIN, durable.COMMIT])
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.DONE)

    def test_a_signed_commit_without_a_begin_refuses(self):
        """줄은 멀쩡한데 접히지 않는다 — 연 적 없는 키를 닫았다."""
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.rewrite_journal(self.signed(
            {"phase": durable.COMMIT, "key": key, "outcome": '"ok"'}))
        durable.journal_records(self.RUN, root=self.root)   # 사슬은 통과한다
        with self.assertRaises(durable.DurableError) as ctx:
            durable.journal_state(self.RUN, root=self.root)
        self.assertIn("열린 적 없는", str(ctx.exception))

    def test_a_signed_key_opened_twice_refuses(self):
        """두 번 열린 키는 '몇 번 적용됐는가' 에 답이 없다."""
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.rewrite_journal(self.signed(
            {"phase": durable.BEGIN, "key": key, "name": "alpha"},
            {"phase": durable.BEGIN, "key": key, "name": "alpha"}))
        durable.journal_records(self.RUN, root=self.root)
        with self.assertRaises(durable.DurableError) as ctx:
            durable.journal_state(self.RUN, root=self.root)
        self.assertIn("다시 열었다", str(ctx.exception))

    def test_a_signed_observation_of_nothing_refuses(self):
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.rewrite_journal(self.signed(
            {"phase": durable.OBSERVE, "key": key,
             "decision": durable.APPLIED, "actor": "human"}))
        with self.assertRaises(durable.DurableError):
            durable.journal_state(self.RUN, root=self.root)

    def test_a_signed_line_with_an_unknown_phase_refuses(self):
        """읽기가 모르는 낱말을 통과시키면 그 줄은 접힘에서 아무 뜻이나 갖는다."""
        key = durable.idempotency_key("alpha", {"amount": 0})
        self.rewrite_journal(self.signed({"phase": "MAYBE", "key": key}))
        self.assert_refuses("phase")

    def test_an_edited_phase_also_breaks_the_chain(self):
        lines = self.two_records()
        entry = json.loads(lines[0])
        entry["phase"] = "MAYBE"
        self.rewrite_journal(json.dumps(entry) + "\n" + lines[1])
        self.assert_refuses()

    def test_a_journal_that_cannot_be_read_refuses(self):
        """읽지 못한 것은 없는 것이 아니다 — 빈 journal 로 보면 효과가 다시 난다."""
        path = durable.journal_path(self.RUN, self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.mkdir()
        self.assert_refuses("읽지 못했다")

    def test_a_damaged_journal_never_calls_the_effect(self):
        """거부가 효과를 부른 **뒤에** 오면 fail-closed 가 아니다."""
        self.two_records()
        self.rewrite_journal(self.journal_text() + "{}\n")
        self.calls.clear()
        steps = self.plan("beta")
        with self.assertRaises(durable.DurableError):
            durable.run_plan(self.RUN, steps, root=self.root)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.world_lines(), ["alpha"])

    def test_a_damaged_journal_does_not_stop_a_different_run(self):
        """단위 기록과 다르다 — journal 은 **파일 이름이 run 을 말한다.**

        깨진 단위 기록은 누구 것인지 읽을 수 없어서 전부 닫지만, 여기서는
        좁힐 근거가 있다. 근거가 있을 때만 좁힌다.
        """
        self.two_records()
        self.rewrite_journal(self.journal_text() + "{}\n")
        other = durable.run_plan("run-t0002", self.plan("beta"), root=self.root)
        self.assertEqual(other["applied"], ["beta"])
        with self.assertRaises(durable.DurableError):
            durable.journal_records(self.RUN, root=self.root)

    def test_a_signed_observation_with_a_verdict_we_cannot_read_refuses(self):
        """관찰 어휘 밖의 값은 **부재로 접히면 안 된다.**

        줄은 멀쩡하고 서명도 맞는다. 이 검사가 없으면 `decision` 이 없거나
        모르는 낱말인 줄이 `NOT_APPLIED` 와 같은 길로 접혀 그 키가 `ABSENT` 가
        되고, 효과가 **조용히 다시 적용된다** — 거부가 아니라 침묵하는 중복이다.
        """
        key = durable.idempotency_key("alpha", {"amount": 0})
        for label, record in (
                ("모르는 낱말", {"phase": durable.OBSERVE, "key": key,
                              "decision": "MAYBE", "actor": "human"}),
                ("판정이 없다", {"phase": durable.OBSERVE, "key": key,
                             "actor": "human"})):
            with self.subTest(case=label):
                self.calls.clear()
                self.rewrite_journal(self.signed(
                    {"phase": durable.BEGIN, "key": key, "name": "alpha"},
                    record))
                durable.journal_records(self.RUN, root=self.root)  # 사슬은 통과한다
                with self.assertRaises(durable.DurableError) as ctx:
                    durable.journal_state(self.RUN, root=self.root)
                self.assertIn("말할 수 없는 값", str(ctx.exception))
                with self.assertRaises(durable.DurableError):
                    durable.apply_once(self.RUN, key, self.charge("alpha"),
                                       root=self.root)
                self.assertEqual(self.calls, [], "효과를 부르지도 않았다")
                self.assertEqual(self.world_lines(), [])

    def test_truncation_from_the_end_is_not_detectable(self):
        """한계를 문장이 아니라 실측으로 적어 둔다.

        사슬은 앞에서 뒤로 이어지므로, 마지막 줄을 지우는 것은 그 줄을 처음부터
        안 쓴 것과 구별되지 않는다. **crash 는 이 모양을 만들지 못한다** —
        `fsync` 가 돌아온 줄은 프로세스가 죽어도 남고, 쓰다 만 줄은 위의
        `torn_last_line` 시험이 잡는다. 이것은 손으로 지웠을 때의 구멍이고,
        같은 뿌리(`_workspace/execution/` 이 셸로 쓸 수 있다)를 갖는다.
        """
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        lines = self.journal_text().splitlines(keepends=True)
        self.rewrite_journal(lines[0])          # COMMIT 만 지운다
        self.assertEqual(
            durable.effect_status(self.RUN,
                                  durable.idempotency_key("alpha", {"amount": 0}),
                                  root=self.root),
            durable.OPEN, "COMMIT 이 잘리면 닫는 쪽으로 간다")

        self.rewrite_journal("")                # BEGIN 까지 지운다
        self.assertEqual(durable.journal_records(self.RUN, root=self.root), [],
                         "빈 journal 은 손상이 아니라 '아직 아무것도 안 했다' 다")

    def test_truncating_a_begin_makes_the_effect_run_again(self):
        """위 시험의 나머지 반쪽 — **여는 쪽**을 실제로 잰다.

        한계 절은 "잘린 것이 `BEGIN` 이면 `ABSENT` 가 되어 그 효과는 다시
        적용된다" 고 적는다. 그 문장을 말이 아니라 세상으로 잰다: 효과는 이미
        났고(`beta` 한 줄), 그 흔적인 `BEGIN` 을 끝에서 지우면 재개가 같은
        효과를 **한 번 더** 부른다.
        """
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        beta = self.plan("alpha", "beta")[1]
        key = durable.step_key(beta)
        durable.record_begin(self.RUN, key, root=self.root, name=beta.name,
                             payload=beta.payload)
        beta.run()                              # 효과 뒤 COMMIT 앞에서 끊긴 모양
        self.assertEqual(self.world_lines(), ["alpha", "beta"])
        lines = self.journal_text().splitlines(keepends=True)
        self.assertEqual(len(lines), 3)
        self.assertIn(durable.BEGIN, lines[2])

        self.rewrite_journal("".join(lines[:2]))   # 마지막 BEGIN 을 지운다
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.ABSENT, "잘린 BEGIN 은 없던 일이 된다")
        result = durable.apply_once(self.RUN, key, beta.run, root=self.root,
                                    name=beta.name, payload=beta.payload)
        self.assertEqual(result["outcome"], durable.APPLIED)
        self.assertEqual(self.world_lines(), ["alpha", "beta", "beta"],
                         "같은 효과가 두 번 났다 — 이것이 그 구멍이다")


#: 같은 run 을 **동시에** 여는 두 프로세스. 출발 신호(`barrier`)를 기다렸다가
#: 함께 뛰므로 경합이 좁은 창이 아니라 평범한 결과다. 효과는 파일에 한 줄을
#: 덧붙이는 것이고, 두 줄이 되면 그것이 두 번째 사고다.
RACE_SCRIPT = r"""
import os, sys, time
repo, root, run_id, world, barrier = sys.argv[1:6]
sys.path.insert(0, repo)
from harness import durable

key = durable.idempotency_key("charge", {"amount": 10})


def effect():
    fd = os.open(world, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        os.write(fd, b"charged\n")
    finally:
        os.close(fd)
    return "charged"


while not os.path.exists(barrier):
    time.sleep(0.001)
try:
    durable.apply_once(run_id, key, effect, root=root, name="charge",
                       payload={"amount": 10})
except durable.DurableError as exc:
    sys.stderr.write(str(exc))
    sys.exit(3)
"""


class ConcurrentWriterTest(SafeResumeTestBase):
    """같은 run 을 둘이 동시에 열면 — **효과는 그래도 한 번**이어야 한다.

    `seq` 는 지금 있는 줄 수에서 온다. 읽기와 덧쓰기가 떨어져 있으면 둘 다 빈
    journal 을 보고 둘 다 같은 `seq` 로 열고 둘 다 효과를 부른다. 잠금이 없던
    판에서 이 시험은 60회 중 53회 중복을 냈고, 그때 남은 journal 은 같은 `seq`
    가 두 줄이라 이후 **영원히 읽히지 않았다**. 그래서 시험은 두 가지를 함께
    잰다 — 세상이 한 번 바뀌었는가, 그리고 journal 이 아직 읽히는가.
    """

    TRIALS = 60

    def trial_root(self) -> Path:
        """시험마다 새 root. 앞 시험의 journal 이 뒤 시험의 경합을 없애면 안 된다."""
        home = Path(tempfile.mkdtemp(prefix="durable-race-")).resolve()
        self.addCleanup(shutil.rmtree, str(home), True)
        return home

    def race(self, root: Path, world: Path, barrier: Path) -> list:
        """같은 run 에 두 프로세스를 **함께** 띄운다. 내가 띄운 것만 거둔다."""
        repo = str(Path(durable.__file__).resolve().parents[1])
        procs = [subprocess.Popen(
            [sys.executable, "-c", RACE_SCRIPT, repo, str(root), self.RUN,
             str(world), str(barrier)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            for _ in range(2)]
        try:
            barrier.write_text("go", encoding="utf-8")
            errors = [proc.communicate(timeout=60)[1] for proc in procs]
        finally:
            for proc in procs:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
        return list(zip([p.returncode for p in procs], errors))

    def test_two_processes_starting_together_apply_the_effect_once(self):
        """AC13 을 **동시성** 쪽에서 잰다. 60회는 운으로 통과할 수 있는 수가 아니다."""
        refusals = 0
        for trial in range(self.TRIALS):
            root = self.trial_root()
            world, barrier = root / "world.log", root / "go"
            outcomes = self.race(root, world, barrier)
            lines = (world.read_text(encoding="utf-8").split()
                     if world.exists() else [])
            with self.subTest(trial=trial):
                self.assertEqual(lines, ["charged"],
                                 f"효과가 {len(lines)}번 났다: {outcomes}")
                self.assertEqual(
                    durable.effect_status(self.RUN, durable.idempotency_key(
                        "charge", {"amount": 10}), root=root),
                    durable.DONE, "journal 이 아직 읽히고 DONE 이라고 답해야 한다")
                self.assertTrue(any(code == 0 for code, _ in outcomes),
                                f"한 쪽은 끝까지 갔어야 한다: {outcomes}")
            refusals += sum(1 for code, _ in outcomes if code != 0)
        self.assertGreater(refusals, 0,
                           "60회 중 한 번도 경합하지 않았다면 이 시험은 아무것도 재지 않았다")

    def test_the_loser_of_a_race_is_refused_not_duplicated(self):
        """진 쪽이 받는 것은 거부다 — 그리고 그 거부는 `OPEN` 을 근거로 댄다.

        경합이 벌어지지 않은 판(한 쪽이 다 끝난 뒤에 다른 쪽이 도착한 판)에는
        잴 것이 없으므로 다시 띄운다. 건너뛰지는 않는다 — 열 판을 띄우고도
        한 번도 겹치지 않았다면 이 시험은 아무것도 재지 못한 것이고, 그것은
        통과가 아니라 실패다.
        """
        losers = []
        for _ in range(10):
            root = self.trial_root()
            outcomes = self.race(root, root / "world.log", root / "go")
            losers = [text for code, text in outcomes if code != 0]
            if losers:
                break
        self.assertTrue(losers, "열 판 동안 한 번도 경합하지 않았다")
        for text in losers:
            self.assertIn("거부", text)
            self.assertIn(durable.OPEN, text)

    def test_the_lock_is_not_held_while_the_effect_runs(self):
        """잠금은 읽기-덧쓰기만 묶는다. 효과가 도는 동안까지 잡으면 그 잠금은
        crash 와 함께 죽은 프로세스의 것이 되어 남은 실행을 세운다."""
        path = durable.journal_path(self.RUN, self.root)
        held = []

        def effect():
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                durable.fcntl.flock(
                    fd, durable.fcntl.LOCK_EX | durable.fcntl.LOCK_NB)
                held.append(True)
            except OSError:
                held.append(False)
            finally:
                os.close(fd)
            return "ok"

        durable.apply_once(self.RUN, self.charge_key(), effect, root=self.root)
        self.assertEqual(held, [True], "효과가 도는 동안 잠금이 잡혀 있었다")

    def test_an_observation_reopens_a_key_that_is_still_in_flight(self):
        """잠금이 덮지 못하는 자리 — journal 은 **도는 중**과 **죽어서 남은 것**을
        구별하지 못한다. 그래서 관찰(`probe`)을 든 두 번째 실행은 여전히 두 번
        적용할 수 있다. 단일 기록자 전제는 이 잠금으로 사라지지 않는다.
        """
        key = self.charge_key()
        durable.record_begin(self.RUN, key, root=self.root, name="charge",
                             payload={"amount": 10})
        self.charge("charged")()             # 효과는 지금 도는 중이다
        durable.resolve_open(self.RUN, key, durable.NOT_APPLIED,
                             root=self.root, actor="probe")
        self.assertEqual(durable.effect_status(self.RUN, key, root=self.root),
                         durable.ABSENT)
        durable.apply_once(self.RUN, key, self.charge("charged"),
                           root=self.root)
        self.assertEqual(self.world_lines(), ["charged", "charged"],
                         "관찰이 열린 키를 되돌리면 효과는 두 번 난다")

    def test_the_lease_does_not_establish_the_single_writer_either(self):
        """`acquire()` 도 읽고 나서 적는다 — 그 사이에 끼어들면 lease 가 둘 나간다.

        끼어드는 자리는 흉내가 아니라 실제 호출 지점이다(`_identity`, 살아 있는
        단위를 확인한 **뒤**). 그래서 journal 잠금을 lease 가 대신해 준다고 적을
        수 없다.
        """
        task_id = self.running_task()
        original, seen, inner = durable._identity, [], []

        def interleave(pid):
            if not seen:
                seen.append(1)
                inner.append(durable.acquire(self.conn, task_id, root=self.root))
            return original(pid)

        with mock.patch.object(durable, "_identity", interleave):
            outer = durable.acquire(self.conn, task_id, root=self.root)
        live = [u for u in durable.active_units(root=self.root)
                if u["task_id"] == task_id]
        self.assertEqual(len(live), 2,
                         "같은 task 에 살아 있는 단위가 둘이다")
        self.assertNotEqual(inner[0]["id"], outer["id"])

    def test_a_platform_without_flock_does_not_write_the_journal(self):
        """단일 기록자를 세우지 못하면 적지 않는다 — 닫는 쪽으로 튼다."""
        with mock.patch.object(durable, "fcntl", None):
            with self.assertRaises(durable.DurableError) as ctx:
                durable.apply_once(self.RUN, self.charge_key(),
                                   self.charge(), root=self.root)
        self.assertIn("flock", str(ctx.exception))
        self.assertEqual(self.calls, [], "효과를 부르지도 않았다")
        self.assertEqual(durable.journal_records(self.RUN, root=self.root), [])

# ------------------------------------------------------------------- 경계


class ResumeBoundaryTest(SafeResumeTestBase):
    """새로 연 것에도 경계와 한계가 있어야 한다."""

    def test_journal_paths_stay_inside_the_journal_directory(self):
        for bad in ("../escape", "a/b", "", ".hidden", "/abs", "x" * 65):
            with self.subTest(run_id=bad):
                with self.assertRaises(durable.DurableError):
                    durable.journal_path(bad, self.root)
        path = durable.journal_path(self.RUN, self.root)
        self.assertEqual(path.parent, self.root / durable.JOURNAL_DIR)

    def test_the_journal_is_not_mistaken_for_an_execution_unit(self):
        """`scan_units()` 는 재귀하지 않는다 — journal 이 단위 기록을 막지 않는다."""
        durable.run_plan(self.RUN, self.plan("alpha"), root=self.root)
        self.assertEqual(durable.unreadable_units(root=self.root), [])
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        self.assertEqual(durable.unit_for_task(task_id, root=self.root)["id"],
                         unit["id"])
        self.assertTrue(durable.journal_dir(self.root).is_dir())

    def test_the_journal_writes_reach_the_disk(self):
        """버퍼에만 있는 기록은 crash 앞에서 없는 기록이다."""
        source = inspect.getsource(durable._append)
        self.assertIn("os.fsync", source)
        self.assertIn("O_APPEND", source)

    def test_a_short_write_is_finished_instead_of_leaving_a_torn_line(self):
        """`os.write` 는 다 쓰지 않을 수 있다. 반환값을 버리면 마지막 줄이 찢어진
        채 `fsync` 되고, 그 run 은 이후 영원히 crash 를 탓하며 거부된다."""
        real, first = os.write, []

        def short(fd, data):
            if not first:
                first.append(1)
                blob = bytes(data)
                return real(fd, blob[:len(blob) // 2])
            return real(fd, data)

        with mock.patch("harness.durable.os.write", short):
            durable.apply_once(self.RUN, self.charge_key(), self.charge(),
                               root=self.root, name="charge",
                               payload={"amount": 10})
        self.assertTrue(first, "짧은 쓰기를 한 번도 만들지 못했다")
        records = durable.journal_records(self.RUN, root=self.root)
        self.assertEqual([r["phase"] for r in records],
                         [durable.BEGIN, durable.COMMIT])
        self.assertEqual(durable.effect_status(self.RUN, self.charge_key(),
                                               root=self.root), durable.DONE)
        self.assertEqual(self.world_lines(), ["charged"])

    def test_a_write_that_does_not_advance_is_refused_not_ignored(self):
        """한 바이트도 나아가지 못하면 이어 쓸 수 없다 — 조용히 넘어가지 않는다."""
        with mock.patch("harness.durable.os.write", lambda fd, data: 0):
            with self.assertRaises(durable.DurableError) as ctx:
                durable.record_begin(self.RUN, self.charge_key(),
                                     root=self.root, name="charge")
        self.assertIn("다 적지 못했다", str(ctx.exception))

    def test_the_limits_section_names_the_resume_side_too(self):
        limits = durable.__doc__
        for name in ("idempotency_key", "resolve_open", "Step.probe",
                     "run_id_for_task", "payload_digest", "apply_once",
                     "_assert_readable", "policy.STATE_STORE_PATHS",
                     "_journal_lock", "fcntl.flock", "os.write",
                     "harness/governor.py", "os.replace"):
            self.assertIn(name, limits, f"한계·설명 절이 {name} 를 적지 않았다")

    def test_the_named_measurements_in_the_limits_section_exist(self):
        """한계 절이 시험 이름을 대며 '실측' 이라고 말한다 — 그 시험이 있어야 한다."""
        limits = durable.__doc__
        for name in ("an_interrupted_effect_refuses_to_resume_on_its_own",
                     "a_damaged_journal_does_not_stop_a_different_run",
                     "truncation_from_the_end_is_not_detectable",
                     "truncating_a_begin_makes_the_effect_run_again",
                     "two_processes_starting_together_apply_the_effect_once",
                     "the_loser_of_a_race_is_refused_not_duplicated",
                     "the_lock_is_not_held_while_the_effect_runs",
                     "an_observation_reopens_a_key_that_is_still_in_flight",
                     "the_lease_does_not_establish_the_single_writer_either",
                     "a_platform_without_flock_does_not_write_the_journal",
                     "a_short_write_is_finished_instead_of_leaving_a_torn_line",
                     "a_write_that_does_not_advance_is_refused_not_ignored",
                     "a_write_that_raises_midline_leaves_the_torn_line_it_was_meant_to_prevent",
                     "deleting_the_journal_drops_the_lock_that_was_protecting_it",
                     "a_held_lock_makes_the_writer_wait_with_no_diagnostic"):
            self.assertIn(name, limits)
            self.assertTrue(
                any(hasattr(cls, "test_" + name) for cls in
                    (CrashResumeTest, DamagedJournalTest,
                     ConcurrentWriterTest, ResumeBoundaryTest,
                     JournalLimitsTest)),
                f"한계 절이 대는 시험이 없다 — {name}")


#: 다른 프로세스가 journal 잠금을 **쥐고 있는** 상태를 만든다. 잠금은 프로세스
#: 사이의 약속이므로 같은 프로세스 안에서는 재현되지 않는다 (같은 fd 로 두 번
#: 잡으면 그냥 성공한다).
HOLD_LOCK_SCRIPT = r"""
import fcntl, os, sys, time
path, hold = sys.argv[1], float(sys.argv[2])
os.makedirs(os.path.dirname(path), exist_ok=True)
fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
fcntl.flock(fd, fcntl.LOCK_EX)
sys.stdout.write("locked\n")
sys.stdout.flush()
time.sleep(hold)
os._exit(0)
"""


class JournalLimitsTest(SafeResumeTestBase):
    """한계 절이 적은 세 문장을 **실제로 잰다** (#112 T3/T4 리뷰 지적).

    문서에 적힌 한계는 재보지 않으면 주장이다. 여기서는 셋을 만든다 —
    지운 journal 이 잠금과 함께 사라지는 것, 잠금을 기다리는 데 제한이 없는 것,
    쓰다가 난 예외가 찢어진 줄을 남기는 것.
    """

    def hold_lock(self, seconds: float) -> subprocess.Popen:
        """journal 잠금을 쥔 자식 하나. **내가 띄운 pid 하나만** 거둔다."""
        path = durable.journal_path(self.RUN, self.root)
        proc = subprocess.Popen(
            [sys.executable, "-c", HOLD_LOCK_SCRIPT, str(path), str(seconds)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.release_holder, proc)
        self.assertEqual(proc.stdout.readline().strip(), "locked",
                         "자식이 잠금을 잡지 못했다 — 잴 것이 없다")
        return proc

    def taken(self, path: Path) -> bool:
        """지금 그 경로의 잠금이 남에게 잡혀 있는가 (`LOCK_NB` 로 묻는다)."""
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            try:
                durable.fcntl.flock(
                    fd, durable.fcntl.LOCK_EX | durable.fcntl.LOCK_NB)
            except OSError:
                return True
            durable.fcntl.flock(fd, durable.fcntl.LOCK_UN)
            return False
        finally:
            os.close(fd)

    def test_deleting_the_journal_drops_the_lock_that_was_protecting_it(self):
        """잠금은 이름이 아니라 **inode** 에 걸린다 — 지우면 함께 사라진다."""
        path = durable.journal_path(self.RUN, self.root)
        key = self.charge_key()
        durable.apply_once(self.RUN, key, self.charge(), root=self.root,
                           name="charge", payload={"amount": 10})
        self.assertEqual(self.world_lines(), ["charged"])

        holder = self.hold_lock(30.0)
        try:
            self.assertTrue(self.taken(path), "자식이 쥔 잠금이 보이지 않는다")
            path.unlink()
            #: 같은 이름이지만 다른 inode 다. 앞의 잠금은 아무것도 막지 못한다.
            self.assertFalse(self.taken(path),
                             "지운 뒤에도 옛 잠금이 새 파일을 막았다")
            started = time.monotonic()
            durable.apply_once(self.RUN, key, self.charge(), root=self.root,
                               name="charge", payload={"amount": 10})
            waited = time.monotonic() - started
        finally:
            self.reap(holder)
        self.assertLess(waited, 5.0,
                        "잠금이 살아 있었다면 여기서 30초를 기다렸어야 한다")
        #: 그리고 그것이 이 한계의 값이다 — 효과가 **두 번** 났다.
        self.assertEqual(self.world_lines(), ["charged", "charged"],
                         "journal 을 지우면 이미 난 효과가 다시 난다")

    def test_a_held_lock_makes_the_writer_wait_with_no_diagnostic(self):
        """`flock` 획득에는 시간 제한도 진단도 없다 — 1.0초를 쥐면 1.0초를 기다린다."""
        source = inspect.getsource(durable._journal_lock)
        self.assertIn("fcntl.LOCK_EX", source)
        for absent in ("LOCK_NB", "timeout", "alarm", "SIGALRM"):
            self.assertNotIn(absent, source,
                             f"기다림에 {absent} 가 생겼다면 이 문장은 낡았다")

        holder = self.hold_lock(1.0)
        started = time.monotonic()
        durable.record_begin(self.RUN, self.charge_key(), root=self.root,
                             name="charge", payload={"amount": 10})
        waited = time.monotonic() - started
        self.reap(holder)
        self.assertGreater(waited, 0.5,
                           f"기다리지 않았다 ({waited:.3f}초) — 잠금이 걸리지 않았다")
        self.assertEqual(
            [r["phase"] for r in
             durable.journal_records(self.RUN, root=self.root)],
            [durable.BEGIN], "기다린 뒤에는 정상으로 적혀야 한다")

    def test_a_write_that_raises_midline_leaves_the_torn_line_it_was_meant_to_prevent(self):
        """이어쓰기는 **돌아온 짧은 값**만 덮는다. 예외에는 이어 쓸 자리가 없다."""
        real, first = os.write, []

        def torn(fd, data):
            if not first:
                first.append(1)
                blob = bytes(data)
                real(fd, blob[:len(blob) // 2])
                raise OSError(5, "쓰다가 장치가 사라졌다")
            return real(fd, data)

        with mock.patch("harness.durable.os.write", torn):
            with self.assertRaises(durable.DurableError) as ctx:
                durable.apply_once(self.RUN, self.charge_key(), self.charge(),
                                   root=self.root, name="charge",
                                   payload={"amount": 10})
        self.assertTrue(first, "찢어진 쓰기를 만들지 못했다")
        self.assertIn("적지 못했다", str(ctx.exception))
        self.assertEqual(self.world_lines(), [],
                         "기록이 끊겼는데 효과가 났다면 순서가 뒤집힌 것이다")

        text = durable.journal_path(self.RUN, self.root).read_text(
            encoding="utf-8")
        self.assertTrue(text and not text.endswith("\n"),
                        f"찢어진 줄이 남지 않았다 — {text!r}")
        with self.assertRaises(durable.DurableError) as broken:
            durable.journal_records(self.RUN, root=self.root)
        self.assertIn("마지막 줄이 끝나지 않았다", str(broken.exception))
        #: 그리고 그 run 은 이후 **아무것도** 하지 못한다.
        with self.assertRaises(durable.DurableError):
            durable.apply_once(self.RUN, self.charge_key(), self.charge(),
                               root=self.root)
        self.assertEqual(self.world_lines(), [])


# =============================== AC15 · AC16 · AC17 · AC18 · AC19 (#114 governor)


#: `SIGTERM` 을 **무시하는** 자식. TERM → KILL 승격이 실제로 필요한 상황을 만든다.
STUBBORN_SOURCE = (
    "import signal, sys, time\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "sys.stdout.write('ready\\n')\n"
    "sys.stdout.flush()\n"
    "time.sleep(300)\n"
)

#: 자손을 n개 만들고 그 pid 들을 알려 주는 자식. 폭주하는 프로세스 나무를
#: **흉내 내지 않고 진짜로** 만든다 — 세는 것이 `/proc` 이기 때문이다.
FANOUT_SOURCE = (
    "import subprocess, sys, time\n"
    "kids = [subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "        for _ in range(int(sys.argv[1]))]\n"
    "sys.stdout.write(' '.join(str(k.pid) for k in kids) + '\\n')\n"
    "sys.stdout.flush()\n"
    "time.sleep(60)\n"
)


class GovernorTestBase(DurableTestBase):
    """예산·폭주·정지를 재는 자리. 프로세스는 전부 **진짜**다."""

    def unit(self, task_id: int, *, lease_seconds: int = 300,
             proc: subprocess.Popen | None = None):
        """실제 자식 프로세스 하나에 lease 를 준다. `(unit, proc)`."""
        child = proc or self.child()
        entry = governor.governed_acquire(
            self.conn, task_id, root=self.root, pid=child.pid,
            lease_seconds=lease_seconds)
        return entry, child

    def restart(self, task_id: int, times: int = 1,
                actor: str = "orchestrator") -> None:
        """`attempts` 를 되돌리며 **실제로** 다시 시작한다.

        이 고리는 상상이 아니다 — `durable` 의 한계 절이 적었듯
        `tasks.transition(..., attempts=0)` 을 부르는 셸 명령은 지금
        `guard.inspect` 에서 ALLOW 다. 시도 예산은 이 길에서 아무것도 재지
        못하고, 그래서 위층 한도가 필요하다.
        """
        for _ in range(times):
            row = self.row(task_id)
            if row["status"] == states.RUNNING:
                tasks.transition(self.conn, task_id, states.FAILED, actor,
                                 "실행이 끊겼다")
                tasks.transition(self.conn, task_id, states.READY, actor,
                                 "다시 세운다", attempts=0)
            tasks.start(self.conn, task_id)

    def kinds(self) -> list:
        return [entry["kind"] for entry in governor.events(root=self.root)]

    def code_only(self, module) -> str:
        """docstring 을 뺀 **실행되는 줄**만. 설명과 코드를 섞어 재지 않는다.

        문서는 `pkill` 을 **쓰지 않는 이유**로 그 이름을 대므로, 문자열 검색을
        그대로 하면 설명이 있다는 이유로 시험이 깨진다.
        """
        source = inspect.getsource(module)
        skip: set = set()
        for node in ast.walk(ast.parse(source)):
            body = getattr(node, "body", None)
            if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                     ast.AsyncFunctionDef)) or not body:
                continue
            first = body[0]
            if isinstance(first, ast.Expr) and \
                    isinstance(first.value, ast.Constant) and \
                    isinstance(first.value.value, str):
                skip.update(range(first.lineno, first.end_lineno + 1))
        return "\n".join(line for number, line
                         in enumerate(source.splitlines(), 1)
                         if number not in skip)

    def later(self, seconds: float):
        return durable._now() + timedelta(seconds=seconds)

    def stubborn(self) -> subprocess.Popen:
        """SIGTERM 을 무시하는 자식. 준비됐다고 말할 때까지 기다린다."""
        proc = subprocess.Popen(
            [sys.executable, "-c", STUBBORN_SOURCE],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(self.release_holder, proc)
        self.assertEqual(proc.stdout.readline().strip(), "ready",
                         "자식이 TERM 을 무시할 준비를 하지 못했다")
        return proc

    def fanout(self, count: int):
        """자손 `count` 개를 가진 진짜 프로세스 나무. `(부모, [자손 pid])`."""
        proc = subprocess.Popen(
            [sys.executable, "-c", FANOUT_SOURCE, str(count)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        #: 부모를 **마지막에** 거둔다 (LIFO). 부모가 먼저 죽으면 자손이 고아가
        #: 되고, 고아는 이 프로세스가 신원으로 확인해 죽일 수는 있어도 사슬에서
        #: 사라져 정리 순서가 흐려진다.
        self.addCleanup(self.release_holder, proc)
        pids = [int(text) for text in proc.stdout.readline().split()]
        self.assertEqual(len(pids), count, "자손을 다 띄우지 못했다")
        for pid in pids:
            self.addCleanup(self.reap_pid, pid, recovery.process_identity(pid))
        return proc, pids


class MeasurableAxesTest(GovernorTestBase):
    """AC15 — 한도의 축이 **오늘 실제로 재는 값**인가."""

    def test_the_axes_we_cannot_measure_are_not_invented(self):
        """토큰도 돈도 재는 자리가 없다 — 그래서 그것으로 한도를 만들지 않았다."""
        columns = []
        for (name,) in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"):
            columns += [f"{name}.{row[1]}" for row in
                        self.conn.execute(f"PRAGMA table_info({name})")]
        self.assertGreater(len(columns), 40, "스키마를 읽지 못했다")
        meters = [c for c in columns
                  if any(word in c.lower()
                         for word in ("token", "cost", "usd", "price",
                                      "spend", "billing"))]
        self.assertEqual(meters, [],
                         "계량기가 생겼다면 이 모듈의 축을 다시 정해야 한다")
        public = [name for name in dir(governor) if not name.startswith("_")]
        invented = [name for name in public
                    if any(word in name.lower()
                           for word in ("token", "cost", "usd", "price",
                                        "money", "budget_dollar"))]
        self.assertEqual(invented, [],
                         "계량기가 없는 축으로 한도를 만들었다")
        #: 선언된 한도와 잴 수 있는 축이 정확히 같아야 한다 — 재지 못하는 축에
        #: 한도가 붙어 있으면 그 한도는 아무도 강제하지 못한다.
        self.assertEqual(sorted(governor.LIMITS), sorted(governor.BUDGET_AXES))
        self.assertEqual(sorted(governor.THRESHOLDS),
                         sorted(governor.RUNAWAY_AXES))

    def test_every_declared_axis_has_a_measurement_that_answers_now(self):
        """축마다 **지금 값을 돌려주는 함수**가 있어야 한다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        measured = governor.measure(self.conn, task_id, root=self.root)
        for axis in governor.BUDGET_AXES:
            with self.subTest(axis=axis):
                self.assertIn(axis, measured)
                self.assertIsInstance(measured[axis], (int, float))
        self.assertEqual(measured[governor.STARTS], 1)
        self.assertEqual(measured[governor.LIVE_UNITS], 1)
        self.assertGreaterEqual(measured[governor.RUNNING_SECONDS], 0)
        self.assertIsInstance(governor.descendant_pids(), list)
        self.assertIn(proc.pid, governor.descendant_pids())
        self.assertEqual(unit["pid"], proc.pid)

    def test_the_limits_are_pinned_literals(self):
        """숫자가 코드 밖에서 흔들리면 아무도 그것을 단언할 수 없다."""
        self.assertEqual(governor.MAX_STARTS_PER_TASK, 16)
        self.assertEqual(governor.MAX_RUNNING_SECONDS, 14400)
        self.assertEqual(governor.MAX_LIVE_UNITS, 4)
        self.assertEqual(governor.RUNAWAY_STARTS, 6)
        self.assertEqual(governor.RUNAWAY_WINDOW_SECONDS, 600)
        self.assertEqual(governor.RUNAWAY_OVERRUN_SECONDS, 600)
        self.assertEqual(governor.RUNAWAY_DESCENDANTS, 16)
        #: 예산 상한은 아래 세 예산의 합이다 — 정상 경로로 넘을 수 없는 수.
        self.assertEqual(
            governor.MAX_STARTS_PER_TASK,
            3 + durable.MAX_RECLAIMS + durable.MAX_PROVIDER_RETRIES)
        self.assertEqual(
            self.conn.execute("SELECT max_attempts FROM tasks WHERE id = ?",
                              (self.make_task(),)).fetchone()[0], 3,
            "기본 max_attempts 가 3 이 아니면 위 합이 낡았다")
        #: 두 창은 lease 기본값에서 온다.
        self.assertEqual(governor.RUNAWAY_WINDOW_SECONDS,
                         2 * durable.DEFAULT_LEASE_SECONDS)
        self.assertEqual(governor.RUNAWAY_OVERRUN_SECONDS,
                         2 * durable.DEFAULT_LEASE_SECONDS)
        #: 폭주선은 예산 상한보다 **아래**여야 한다 — 폭주가 먼저 걸려야
        #: "한도 소진" 과 "폭주" 가 다른 사건으로 남는다.
        self.assertLess(governor.RUNAWAY_STARTS,
                        governor.MAX_STARTS_PER_TASK)

    def test_the_module_states_where_each_number_came_from(self):
        """근거 없는 수는 한도가 아니라 장식이다."""
        doc = governor.__doc__
        for number in ("16", "14400", "7,646", "842", "645", "53,336"):
            self.assertIn(number, doc, f"{number} 의 근거가 문서에 없다")
        for name in ("MAX_STARTS_PER_TASK", "MAX_RUNNING_SECONDS",
                     "MAX_LIVE_UNITS", "RUNAWAY_STARTS",
                     "RUNAWAY_WINDOW_SECONDS", "RUNAWAY_OVERRUN_SECONDS",
                     "RUNAWAY_DESCENDANTS"):
            self.assertIn(name, doc)


class BudgetGovernorTest(GovernorTestBase):
    """AC16 — 한도가 **실제로** 멈추는가. 흉내가 아니라 실행으로 잰다."""

    def test_a_restart_loop_is_stopped_after_the_pinned_number_of_starts(self):
        """진짜 고리를 돌린다 — `attempts` 를 되돌리며 계속 다시 시작한다.

        그 길은 지금 열려 있고 시도 예산을 먹지 않는다. 위층 한도가 없으면
        이 고리는 영원히 돈다. 여기서는 그 고리가 **17번째에서 멈추는 것**을
        잰다.
        """
        task_id = self.running_task()
        refused = None
        for _ in range(40):
            decision = governor.admit(self.conn, task_id, root=self.root)
            if decision.verdict == governor.REFUSED:
                refused = decision
                break
            self.restart(task_id)
        self.assertIsNotNone(refused, "고리가 40번을 돌아도 멈추지 않았다")
        self.assertEqual(refused.axis, governor.STARTS)
        self.assertEqual(governor.start_count(self.conn, task_id),
                         governor.MAX_STARTS_PER_TASK)
        #: `attempts` 는 되돌려져서 1 이다 — 그래서 시도 예산은 이 고리를
        #: 재지 못한다. 재는 것은 지워지지 않는 전이 기록 쪽이다.
        self.assertEqual(self.row(task_id)["attempts"], 1)

        with self.assertRaises(governor.BudgetExhausted) as ctx:
            governor.enforce(self.conn, task_id, root=self.root)
        self.assertIn(governor.STARTS, str(ctx.exception))

        row = self.row(task_id)
        self.assertEqual(row["status"], states.BLOCKED)
        self.assertIn(governor.BUDGET_NOTE_PREFIX, row["blocked_reason"])
        self.assertEqual(row["max_attempts"], 3, "예산을 넓히지 않는다")
        #: 그리고 고리는 **정말로** 멈춘다 — BLOCKED 에서는 start 가 없다.
        with self.assertRaises(tasks.TaskError):
            tasks.start(self.conn, task_id)
        self.assertEqual(self.kinds(), [governor.BUDGET_EXHAUSTED])

    def test_a_refused_task_gets_no_execution_unit(self):
        """거부가 말뿐이 아니다 — lease 가 나가지 않는다."""
        task_id = self.running_task()
        self.restart(task_id, governor.MAX_STARTS_PER_TASK - 1)
        proc = self.child()
        before = len(durable.list_units(root=self.root))
        with self.assertRaises(governor.BudgetExhausted):
            governor.governed_acquire(self.conn, task_id, root=self.root,
                                      pid=proc.pid)
        self.assertEqual(len(durable.list_units(root=self.root)), before,
                         "거부됐는데 실행 단위가 생겼다")
        self.assertIsNone(durable.unit_for_task(task_id, root=self.root))

    def test_a_run_that_outlives_the_wall_clock_budget_is_refused(self):
        """시계는 주입한다 — `durable.judge(now=...)` 와 같은 규율이다."""
        task_id = self.running_task()
        inside = governor.admit(self.conn, task_id, root=self.root,
                                now=self.later(governor.MAX_RUNNING_SECONDS - 60))
        self.assertEqual(inside.verdict, governor.ADMITTED)
        outside = governor.admit(self.conn, task_id, root=self.root,
                                 now=self.later(governor.MAX_RUNNING_SECONDS + 60))
        self.assertEqual(outside.verdict, governor.REFUSED)
        self.assertEqual(outside.axis, governor.RUNNING_SECONDS)

    def test_the_fifth_seat_is_refused(self):
        """동시에 열 수 있는 실행 자리는 넷이다 — 다섯째는 들어오지 못한다."""
        seats = []
        for _ in range(governor.MAX_LIVE_UNITS):
            task_id = self.running_task()
            unit, _proc = self.unit(task_id)
            seats.append((task_id, unit))
        self.assertEqual(governor.occupancy(self.conn, root=self.root)["count"],
                         governor.MAX_LIVE_UNITS)

        extra = self.running_task()
        proc = self.child()
        with self.assertRaises(governor.BudgetExhausted) as ctx:
            governor.governed_acquire(self.conn, extra, root=self.root,
                                      pid=proc.pid)
        self.assertIn(governor.LIVE_UNITS, str(ctx.exception))
        self.assertIsNone(durable.unit_for_task(extra, root=self.root))
        self.assertEqual(self.row(extra)["status"], states.BLOCKED)
        #: 앞의 넷은 그대로 돈다 — 새 실행만 막았다.
        for task_id, unit in seats:
            self.assertEqual(self.row(task_id)["status"], states.RUNNING)
            self.assertEqual(
                durable.load_unit(unit["id"], root=self.root)["state"],
                durable.ACTIVE)

    def test_deleting_the_ledger_does_not_lower_the_occupancy_floor(self):
        """셈의 바닥은 DB 다 — 원장을 지워도 자리는 비지 않는다."""
        for _ in range(governor.MAX_LIVE_UNITS):
            self.unit(self.running_task())
        self.running_task()          # 다섯째는 아직 lease 를 받지 못한 자리다
        before = governor.occupancy(self.conn, root=self.root)
        self.assertEqual(before["count"], governor.MAX_LIVE_UNITS + 1)
        self.assertEqual(before["ledger_active"], governor.MAX_LIVE_UNITS)

        for path in (self.root / durable.EXECUTION_DIR).glob("*.json"):
            path.unlink()
        after = governor.occupancy(self.conn, root=self.root)
        self.assertEqual(after["ledger_active"], 0, "원장은 정말 지워졌다")
        self.assertEqual(after["count"], before["count"],
                         "원장을 지우자 자리가 비었다면 한도는 장식이다")
        #: 그래서 새 실행은 여전히 들어오지 못한다.
        spare = self.running_task()
        self.assertEqual(
            governor.admit(self.conn, spare, root=self.root).axis,
            governor.LIVE_UNITS)

    def test_an_unreadable_ledger_refuses_admission(self):
        """재지 못한 것을 들이지 않는다 — 새 실행 쪽은 닫는 방향이다."""
        task_id = self.running_task()
        home = self.root / durable.EXECUTION_DIR
        home.mkdir(parents=True, exist_ok=True)
        (home / "broken.json").write_text("{", encoding="utf-8")
        decision = governor.admit(self.conn, task_id, root=self.root)
        self.assertEqual(decision.verdict, governor.REFUSED)
        self.assertIn("재지 못했다", decision.reason)

    def test_a_damaged_ledger_still_refuses_admission(self):
        """기록할 수 없는 결정은 통과시키지 않는다 — 예외의 이름만 달라진다."""
        task_id = self.running_task()
        self.restart(task_id, governor.MAX_STARTS_PER_TASK - 1)
        path = governor.ledger_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"seq": 0', encoding="utf-8")   # 적다가 끊긴 줄

        with self.assertRaises(governor.GovernorError) as ctx:
            governor.enforce(self.conn, task_id, root=self.root)
        self.assertNotIsInstance(ctx.exception, governor.BudgetExhausted)
        self.assertIn("끝나지 않았다", str(ctx.exception))
        self.assertEqual(self.row(task_id)["status"], states.RUNNING,
                         "적지 못한 결정으로 task 를 옮기지 않는다")
        proc = self.child()
        with self.assertRaises(governor.GovernorError):
            governor.governed_acquire(self.conn, task_id, root=self.root,
                                      pid=proc.pid)
        self.assertIsNone(durable.unit_for_task(task_id, root=self.root))

    def test_enforce_raises_instead_of_returning_a_quiet_false(self):
        """조용한 `False` 는 성공과 구분되지 않는다 — 그러면 한도가 없다."""
        task_id = self.running_task()
        self.assertEqual(
            governor.enforce(self.conn, task_id, root=self.root).verdict,
            governor.ADMITTED)
        self.restart(task_id, governor.MAX_STARTS_PER_TASK - 1)
        with self.assertRaises(governor.BudgetExhausted):
            governor.enforce(self.conn, task_id, root=self.root)

    def test_a_refusal_can_be_recorded_without_moving_the_task(self):
        """`escalate=False` 면 상태를 건드리지 않는다 — 사건만 남는다."""
        task_id = self.running_task()
        self.restart(task_id, governor.MAX_STARTS_PER_TASK - 1)
        with self.assertRaises(governor.BudgetExhausted):
            governor.enforce(self.conn, task_id, root=self.root, escalate=False)
        self.assertEqual(self.row(task_id)["status"], states.RUNNING)
        self.assertEqual(self.kinds(), [governor.BUDGET_EXHAUSTED])
        self.assertEqual(
            governor.db_event_count(self.conn, governor.BUDGET_EXHAUSTED), 0,
            "상태를 바꾸지 않았으면 DB 에도 남기지 않는다")


class RunawayDetectionTest(GovernorTestBase):
    """AC17 — 무엇이 폭주인지 숫자로 말하고, 그 숫자로 판정한다."""

    def test_a_restart_storm_is_detected(self):
        """같은 창 안의 재시작이 폭주선을 넘으면 폭주다 (시계 주입 없음)."""
        task_id = self.running_task()
        self.restart(task_id, governor.RUNAWAY_STARTS - 2)
        self.assertEqual(governor.detect(self.conn, root=self.root,
                                         axes=(governor.STARTS_RATE,)), [],
                         "폭주선 아래에서는 신호가 없어야 한다")

        self.restart(task_id)
        signals = governor.detect(self.conn, root=self.root,
                                  axes=(governor.STARTS_RATE,))
        self.assertEqual([s.axis for s in signals], [governor.STARTS_RATE])
        self.assertEqual(signals[0].subject, f"task #{task_id}")
        self.assertEqual(signals[0].measured["starts"],
                         governor.RUNAWAY_STARTS)
        #: 예산은 아직 남아 있다 — 폭주가 **먼저** 걸린다.
        self.assertEqual(
            governor.admit(self.conn, task_id, root=self.root).verdict,
            governor.ADMITTED)

    def test_a_storm_outside_the_window_is_not_a_storm(self):
        """창 밖의 재시작은 세지 않는다 — 그래서 창의 크기가 판정의 일부다."""
        task_id = self.running_task()
        self.restart(task_id, governor.RUNAWAY_STARTS - 1)
        self.assertTrue(governor.detect(self.conn, root=self.root,
                                        axes=(governor.STARTS_RATE,)))
        late = self.later(governor.RUNAWAY_WINDOW_SECONDS + 60)
        self.assertEqual(governor.detect(self.conn, root=self.root, now=late,
                                         axes=(governor.STARTS_RATE,)), [])

    def test_normal_operation_is_not_a_runaway(self):
        """반대 방향 — 평범하게 도는 실행에는 아무 신호도 없어야 한다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        self.assertLess(len(governor.descendant_pids()),
                        governor.RUNAWAY_DESCENDANTS,
                        "이 프로세스가 이미 폭주선 위다 — 시험이 잴 것이 없다")
        self.assertEqual(governor.detect(self.conn, root=self.root), [])
        self.assertFalse(governor.is_runaway(self.conn, root=self.root))
        durable.heartbeat(unit["id"], root=self.root)
        self.assertEqual(governor.detect(self.conn, root=self.root), [])
        self.assertIsNone(proc.poll(), "정상 실행은 살아 있어야 한다")

    def test_a_live_unit_that_outruns_its_lease_is_a_runaway(self):
        """진짜 프로세스가 lease 를 한참 넘겨서까지 살아 있으면 폭주다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id, lease_seconds=0)
        just_inside = self.later(governor.RUNAWAY_OVERRUN_SECONDS - 30)
        self.assertEqual(governor.detect(self.conn, root=self.root,
                                         now=just_inside,
                                         axes=(governor.LEASE_OVERRUN,)), [])

        past = self.later(governor.RUNAWAY_OVERRUN_SECONDS + 30)
        signals = governor.detect(self.conn, root=self.root, now=past,
                                  axes=(governor.LEASE_OVERRUN,))
        self.assertEqual([s.axis for s in signals], [governor.LEASE_OVERRUN])
        self.assertEqual(signals[0].subject, unit["id"])
        self.assertEqual(signals[0].measured["pid"], proc.pid)
        self.assertGreaterEqual(signals[0].measured["overrun_seconds"],
                                governor.RUNAWAY_OVERRUN_SECONDS)

    def test_a_dead_unit_is_reclaim_work_not_runaway_work(self):
        """죽은 단위에는 폭주 신호를 붙이지 않는다 — 그것은 회수의 일이다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id, lease_seconds=0)
        self.kill(proc)
        past = self.later(governor.RUNAWAY_OVERRUN_SECONDS + 30)
        self.assertEqual(governor.detect(self.conn, root=self.root, now=past,
                                         axes=(governor.LEASE_OVERRUN,)), [])
        self.assertTrue(durable.is_dead(
            durable.load_unit(unit["id"], root=self.root), now=past))
        result = durable.reclaim(self.conn, unit["id"], root=self.root,
                                 now=past)
        self.assertEqual(result["task"]["status"], states.READY)

    def test_process_fanout_is_measured_from_proc(self):
        """진짜 프로세스 나무를 만들어 센다 — 양쪽 방향 모두."""
        quiet, _ = self.fanout(1)
        self.assertEqual(governor.detect(self.conn, root=self.root,
                                         pid=quiet.pid,
                                         axes=(governor.DESCENDANTS,)), [])
        noisy, kids = self.fanout(governor.RUNAWAY_DESCENDANTS)
        self.assertEqual(len(governor.descendant_pids(noisy.pid)), len(kids))
        signals = governor.detect(self.conn, root=self.root, pid=noisy.pid,
                                  axes=(governor.DESCENDANTS,))
        self.assertEqual([s.axis for s in signals], [governor.DESCENDANTS])
        self.assertEqual(signals[0].measured["descendants"],
                         governor.RUNAWAY_DESCENDANTS)
        self.assertEqual(signals[0].subject, f"pid {noisy.pid}")

    def test_a_platform_without_proc_reports_no_runaway(self):
        """재지 못한 것을 폭주라고 부르지 않는다 — 조용히 닫는다."""
        task_id = self.running_task()
        unit, _proc = self.unit(task_id, lease_seconds=0)
        past = self.later(governor.RUNAWAY_OVERRUN_SECONDS + 30)
        self.assertTrue(governor.detect(self.conn, root=self.root, now=past))
        with mock.patch.object(recovery, "PROC_DIR",
                               self.root / "no-such-proc"):
            self.assertEqual(
                governor.detect(self.conn, root=self.root, now=past), [])

    def test_a_runaway_axis_we_do_not_know_is_refused(self):
        with self.assertRaises(governor.GovernorError):
            governor.detect(self.conn, root=self.root, axes=("cost",))


class KillSwitchTest(GovernorTestBase):
    """AC18 — 멈추되, **등록된 자손만.**"""

    def test_the_kill_switch_stops_a_real_process(self):
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        self.assertIsNone(proc.poll(), "죽이기 전에는 살아 있어야 한다")

        result = governor.kill_unit(unit["id"], root=self.root,
                                    reason="시험이 멈춘다")
        self.assertTrue(result["stopped"])
        self.assertEqual(result["signals"], [governor.KILL_SIGNAL])
        self.assertEqual(result["pid"], proc.pid)
        proc.wait(timeout=10)               # 거두는 것은 띄운 쪽의 일이다
        self.assertEqual(recovery.process_identity(proc.pid), "",
                         "프로세스가 정말로 사라져야 한다")
        entry = durable.load_unit(unit["id"], root=self.root)
        self.assertEqual(entry["state"], durable.ACTIVE,
                         "판정은 durable 의 일이다 — 단위를 접지 않는다")
        self.assertTrue(entry["killed"]["stopped"])
        self.assertIn("kill", [e["event"] for e in entry["events"]])
        self.assertEqual(self.kinds(), [governor.KILLED])

    def test_the_kill_switch_refuses_a_process_it_did_not_spawn(self):
        """**이 시험이 이 장치의 존재 이유다.** 남의 프로세스는 겨냥하지 않는다."""
        outsider = self.orphan()
        task_id = self.running_task()
        unit, _proc = self.unit(task_id)
        forged = durable.load_unit(unit["id"], root=self.root)
        forged["pid"] = outsider
        forged["pid_key"] = recovery.process_identity(outsider)
        durable._write(durable.unit_path(unit["id"], self.root), forged)

        with self.assertRaises(governor.GovernorError) as ctx:
            governor.kill_unit(unit["id"], root=self.root)
        self.assertIn("띄운 실행이 아니다", str(ctx.exception))
        #: 거부가 말뿐이 아니다 — 그 프로세스는 그대로 살아 있다.
        self.assertTrue(recovery.process_identity(outsider),
                        "거부했다면서 그 프로세스를 건드렸다")
        self.assertNotEqual(governor.process_state(outsider), "Z")
        self.assertEqual(self.kinds(), [], "겨냥하지도 않은 정지를 기록하지 않는다")

    def test_the_kill_switch_refuses_a_reused_pid(self):
        """등록돼 있어도 **그 프로세스가 아니면** 보내지 않는다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        forged = durable.load_unit(unit["id"], root=self.root)
        forged["pid_key"] = "starttime:1"
        durable._write(durable.unit_path(unit["id"], self.root), forged)
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.kill_unit(unit["id"], root=self.root)
        self.assertIn("재사용", str(ctx.exception))
        self.assertIsNone(proc.poll(), "재사용 판정에서 멈췄어야 한다")

    def test_the_kill_switch_refuses_this_process_itself(self):
        """안전장치가 자기 자신을 겨냥하면 그것은 안전장치가 아니다."""
        task_id = self.running_task()
        unit = durable.acquire(self.conn, task_id, root=self.root)
        self.assertEqual(unit["pid"], os.getpid())
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.kill_unit(unit["id"], root=self.root)
        self.assertIn("자기 자신", str(ctx.exception))

    def test_only_the_allowed_signals_can_be_sent(self):
        """신호 목록은 `recovery` 것을 그대로 쓴다 — 새 능력을 열지 않는다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.kill_unit(unit["id"], root=self.root,
                               sig="STOP")
        self.assertIn("보낼 수 있는 신호가 아니다", str(ctx.exception))
        self.assertIsNone(proc.poll())
        self.assertIs(governor.recovery.ALLOWED_SIGNALS,
                      recovery.ALLOWED_SIGNALS)

    def test_a_process_that_ignores_term_is_escalated_to_kill(self):
        """TERM 을 무시하는 실행도 멈춘다 — 진짜로 무시하게 만들어 잰다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id, proc=self.stubborn())

        polite = governor.kill_unit(unit["id"], root=self.root,
                                    escalate=False, grace=0.3)
        self.assertEqual(polite["signals"], [governor.KILL_SIGNAL])
        self.assertFalse(polite["stopped"], "TERM 을 무시하지 않았다")
        self.assertIsNone(proc.poll())

        firm = governor.kill_unit(unit["id"], root=self.root,
                                  escalate=True, grace=0.3)
        self.assertEqual(firm["signals"],
                         [governor.KILL_SIGNAL, governor.ESCALATION_SIGNAL])
        self.assertTrue(firm["stopped"])
        proc.wait(timeout=10)
        self.assertEqual(recovery.process_identity(proc.pid), "")

    def test_a_signal_that_was_sent_is_recorded_even_when_the_escalation_refuses(self):
        """보낸 신호가 기록에 없으면 나중에 그 정지를 설명할 수 없다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id, proc=self.stubborn())
        refusal = governor.GovernorError("거부: 시험이 승격을 막는다")
        with mock.patch.object(governor, "assert_killable",
                               side_effect=[proc.pid, refusal]):
            with self.assertRaises(governor.GovernorError) as ctx:
                governor.kill_unit(unit["id"], root=self.root, grace=0.2)
        self.assertIs(ctx.exception, refusal)
        self.assertIsNone(proc.poll(), "TERM 을 무시하는 자식이어야 한다")

        killed = durable.load_unit(unit["id"], root=self.root)["killed"]
        self.assertEqual(killed["signals"], [governor.KILL_SIGNAL])
        self.assertFalse(killed["stopped"])
        self.assertEqual(self.kinds(), [governor.KILLED])
        self.assertEqual(
            governor.events(root=self.root)[0]["measured"]["signals"], 1)

    def test_a_terminated_child_that_was_not_reaped_still_counts_as_stopped(self):
        """좀비를 살아 있다고 읽으면 kill switch 가 영원히 끝나지 않는다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        before = recovery.process_identity(proc.pid)
        result = governor.kill_unit(unit["id"], root=self.root)
        self.assertTrue(result["stopped"])
        #: 아직 거두지 않았다 — 신원만 보면 **그대로 살아 있다.**
        self.assertEqual(recovery.process_identity(proc.pid), before)
        self.assertEqual(governor.process_state(proc.pid), "Z")
        proc.wait(timeout=10)
        self.assertEqual(recovery.process_identity(proc.pid), "")

    def test_a_killed_unit_is_still_reclaimable_by_durable(self):
        """멈춘 실행은 그 뒤에 **원래 통로로** 되살아난다 — 시도를 먹지 않고."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id, lease_seconds=0)
        self.assertEqual(self.row(task_id)["attempts"], 1)
        governor.kill_unit(unit["id"], root=self.root)
        proc.wait(timeout=10)
        durable.reclaim(self.conn, unit["id"], root=self.root)
        row = self.row(task_id)
        self.assertEqual(row["status"], states.READY)
        self.assertEqual(row["attempts"], 0, "정지가 시도 예산을 먹지 않는다")
        self.assertEqual(durable.reclaim_count(task_id, root=self.root,
                                               conn=self.conn), 1)

    def test_a_finished_unit_has_nothing_to_stop(self):
        task_id = self.running_task()
        unit, _proc = self.unit(task_id)
        durable.release(unit["id"], root=self.root)
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.kill_unit(unit["id"], root=self.root)
        self.assertIn("멈출 것이 없다", str(ctx.exception))


class GovernorRecordTest(GovernorTestBase):
    """AC19 — 한도 소진·폭주·정지가 **각각** 구분되어 남는가."""

    def three_events(self):
        """세 사건을 실제로 한 번씩 낸다."""
        storm = self.running_task()
        self.restart(storm, governor.MAX_STARTS_PER_TASK - 1)
        with self.assertRaises(governor.BudgetExhausted):
            governor.enforce(self.conn, storm, root=self.root, escalate=False)

        stuck = self.running_task()
        unit, proc = self.unit(stuck, lease_seconds=0)
        past = self.later(governor.RUNAWAY_OVERRUN_SECONDS + 30)
        report = governor.supervise(self.conn, root=self.root, now=past)
        return storm, stuck, unit, proc, report

    def test_the_three_events_are_distinguishable(self):
        storm, stuck, unit, proc, report = self.three_events()
        proc.wait(timeout=10)
        counts = governor.event_counts(root=self.root)
        self.assertEqual(counts[governor.BUDGET_EXHAUSTED], 1)
        self.assertEqual(counts[governor.RUNAWAY], 1)
        self.assertEqual(counts[governor.KILLED], 1)

        found = governor.events(root=self.root)
        self.assertEqual([e["seq"] for e in found], [0, 1, 2],
                         "세 사건은 세 줄이다 — 한 줄에 접히지 않는다")
        by_kind = {e["kind"]: e for e in found}
        self.assertEqual(by_kind[governor.BUDGET_EXHAUSTED]["axis"],
                         governor.STARTS)
        self.assertEqual(by_kind[governor.BUDGET_EXHAUSTED]["task_id"], storm)
        self.assertEqual(by_kind[governor.RUNAWAY]["axis"],
                         governor.LEASE_OVERRUN)
        self.assertEqual(by_kind[governor.RUNAWAY]["unit"], unit["id"])
        self.assertEqual(by_kind[governor.KILLED]["unit"], unit["id"])
        self.assertTrue(by_kind[governor.KILLED]["measured"]["stopped"])
        #: 단위 기록 쪽에도 두 사건이 **따로** 남는다.
        events = [e["event"] for e in
                  durable.load_unit(unit["id"], root=self.root)["events"]]
        self.assertIn("runaway", events)
        self.assertIn("kill", events)
        self.assertEqual([line["runaway"] for line in report
                          if line["unit"] == unit["id"]],
                         [[governor.LEASE_OVERRUN]])

    def test_the_three_markers_never_count_each_other(self):
        """접두사가 서로를 세면 세 사건은 한 사건이 된다."""
        marks = [governor.BUDGET_NOTE_PREFIX, governor.RUNAWAY_NOTE_PREFIX,
                 governor.KILL_NOTE_PREFIX, durable.RECLAIM_NOTE_PREFIX,
                 durable.PROVIDER_NOTE_PREFIX]
        self.assertEqual(len(set(marks)), len(marks))
        for one in marks:
            for other in marks:
                if one is not other:
                    self.assertFalse(one.startswith(other), (one, other))

        storm, stuck, unit, proc, _report = self.three_events()
        proc.wait(timeout=10)
        self.assertEqual(
            governor.db_event_count(self.conn, governor.BUDGET_EXHAUSTED), 0,
            "escalate=False 였다 — 상태를 바꾸지 않았으면 DB 에도 없다")
        self.assertEqual(durable.db_reclaim_count(self.conn, stuck), 0)
        self.assertEqual(durable.provider_retry_count(self.conn, stuck), 0)

    def test_a_budget_block_is_visible_in_the_transition_log(self):
        """상태를 바꾼 사건은 DB 에도 그 표식으로 남는다."""
        task_id = self.running_task()
        self.restart(task_id, governor.MAX_STARTS_PER_TASK - 1)
        with self.assertRaises(governor.BudgetExhausted):
            governor.enforce(self.conn, task_id, root=self.root)
        self.assertEqual(
            governor.db_event_count(self.conn, governor.BUDGET_EXHAUSTED,
                                    task_id=task_id), 1)
        note = self.conn.execute(
            "SELECT note FROM transitions WHERE task_id = ?"
            " ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()[0]
        self.assertTrue(note.startswith(governor.BUDGET_NOTE_PREFIX), note)
        self.assertIn(governor.STARTS, note)

    def test_a_tampered_ledger_line_is_refused(self):
        """부분 손상이 조용히 지나가지 않는다 (journal 과 같은 규율)."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        governor.kill_unit(unit["id"], root=self.root)
        proc.wait(timeout=10)
        path = governor.ledger_path(self.root)
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(governor.KILLED, governor.RUNAWAY),
                        encoding="utf-8")
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.events(root=self.root)
        self.assertIn("서명이 사슬과 맞지 않는다", str(ctx.exception))

    def test_a_torn_last_line_is_refused(self):
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        governor.kill_unit(unit["id"], root=self.root)
        proc.wait(timeout=10)
        path = governor.ledger_path(self.root)
        path.write_text(path.read_text(encoding="utf-8")[:-8], encoding="utf-8")
        with self.assertRaises(governor.GovernorError) as ctx:
            governor.events(root=self.root)
        self.assertIn("끝나지 않았다", str(ctx.exception))

    def test_an_event_kind_we_do_not_know_is_refused(self):
        with self.assertRaises(governor.GovernorError):
            governor.record_event("CHEAP", root=self.root)

    def test_the_ledger_is_not_mistaken_for_an_execution_unit(self):
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        governor.kill_unit(unit["id"], root=self.root)
        proc.wait(timeout=10)
        self.assertTrue(governor.ledger_path(self.root).is_file())
        found, broken = durable.scan_units(root=self.root)
        self.assertEqual(broken, [], "사건 원장이 단위 기록으로 읽혔다")
        self.assertEqual([e["id"] for e in found], [unit["id"]])


class SupervisionTest(GovernorTestBase):
    """세 장치가 한 걸음 안에서 함께 도는가 — 그리고 기록이 갈리는가."""

    def test_an_over_budget_run_is_recorded_blocked_and_actually_stopped(self):
        """실측: 진짜 프로세스가 정말로 죽고, task 는 사람 앞에 선다."""
        task_id = self.running_task()
        #: lease 는 넉넉히 준다 — heartbeat 가 계속 도는 실행에서도 **벽시계
        #: 예산**이 따로 멈추는지를 재려는 것이다 (lease 만료와 섞이지 않게).
        unit, proc = self.unit(task_id,
                               lease_seconds=governor.MAX_RUNNING_SECONDS + 600)
        past = self.later(governor.MAX_RUNNING_SECONDS + 60)

        report = governor.supervise(self.conn, root=self.root, now=past)

        line = [row for row in report if row["unit"] == unit["id"]][0]
        self.assertEqual(line["budget"], governor.RUNNING_SECONDS)
        self.assertTrue(line["stopped"])
        self.assertIsNone(line["error"], line["error"])
        proc.wait(timeout=10)
        self.assertEqual(recovery.process_identity(proc.pid), "",
                         "예산이 끝났다고만 말하고 멈추지는 않았다")
        row = self.row(task_id)
        self.assertEqual(row["status"], states.BLOCKED)
        self.assertIn(governor.BUDGET_NOTE_PREFIX, row["blocked_reason"])
        self.assertEqual(self.kinds(),
                         [governor.BUDGET_EXHAUSTED, governor.KILLED])

    def test_a_healthy_run_is_left_alone(self):
        """반대 방향 — 평범한 실행에는 아무 일도 일어나지 않는다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        report = governor.supervise(self.conn, root=self.root)
        line = [row for row in report if row["unit"] == unit["id"]][0]
        self.assertEqual((line["budget"], line["runaway"], line["stopped"]),
                         (None, [], False))
        self.assertIsNone(proc.poll(), "멀쩡한 실행을 죽였다")
        self.assertEqual(self.kinds(), [])
        self.assertEqual(self.row(task_id)["status"], states.RUNNING)

    def test_supervision_reports_what_it_could_not_read(self):
        """읽지 못한 기록은 조용히 빠지지 않는다 (`durable.sweep` 과 같은 규율)."""
        home = self.root / durable.EXECUTION_DIR
        home.mkdir(parents=True, exist_ok=True)
        (home / "broken.json").write_text("{", encoding="utf-8")
        report = governor.supervise(self.conn, root=self.root)
        self.assertEqual([line["unit"] for line in report], ["broken.json"])
        self.assertIn("읽지 못한", report[0]["error"])

    def test_a_stopped_unit_is_not_targeted_twice(self):
        """이미 멈춘 단위를 다시 겨냥하지 않는다 — 재사용된 pid 를 겨냥할 뿐이다."""
        task_id = self.running_task()
        unit, proc = self.unit(task_id,
                               lease_seconds=governor.MAX_RUNNING_SECONDS + 600)
        past = self.later(governor.MAX_RUNNING_SECONDS + 60)
        governor.supervise(self.conn, root=self.root, now=past)
        proc.wait(timeout=10)
        before = self.kinds()
        again = governor.supervise(self.conn, root=self.root, now=past)
        self.assertEqual([line["error"] for line in again], ["이미 멈춘 단위다"])
        self.assertEqual(self.kinds(), before, "같은 정지를 두 번 적지 않는다")


class GovernorBoundaryTest(GovernorTestBase):
    """AC20 — 헌법 쪽 어휘를 넓히지 않는다."""

    def test_only_the_cli_and_execution_authority_call_this_module(self):
        """배선된 뒤에도 **부르는 곳은 canonical 둘뿐이어야** 한다.

        앞서 이 시험은 "아무도 부르지 않는다" 를 쟀다. 그것은 결함을 적어
        둔 시험이었고 ACP-0011 이 그 결함을 없앴다. 없앴다고 시험을 지우면
        그 자리에 아무 규율도 남지 않으므로, **더 센 것**으로 바꾼다:
        관문을 부르는 곳이 여럿이면 "어디를 지나야 하는가" 에 답이 여럿이
        되고 그중 하나만 빠뜨려도 관문이 아니다. 그래서 수를 센다.

        `cli.py` 는 수동 운영 관문이고 `execution_authority.py` 는 승인된
        ExecutionClaim/Outcome 관문이다. Dispatcher 는 둘 중 후자만 부르며
        durable/governor 를 직접 부를 수 없다.
        """
        for target in ("durable", "governor"):
            with self.subTest(module=target):
                callers = []
                for path in sorted((REPO_ROOT / "harness").glob("*.py")):
                    if path.name in (f"{target}.py", "governor.py"):
                        continue          # 계층 안쪽 import 는 세지 않는다
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                    for node in ast.walk(tree):
                        names = []
                        if isinstance(node, ast.Import):
                            names = [a.name for a in node.names]
                        elif isinstance(node, ast.ImportFrom):
                            names = ([a.name for a in node.names]
                                     + [node.module or ""])
                        if any(n.split(".")[-1] == target for n in names):
                            callers.append(path.name)
                self.assertEqual(sorted(set(callers)),
                                 ["cli.py", "execution_authority.py"], callers)

    def test_the_module_does_not_borrow_the_promotion_vocabulary(self):
        self.assertFalse(hasattr(governor, "HUMAN_REQUIRED"))
        self.assertNotIn("promotion", vars(governor))
        self.assertNotIn(promotion.HUMAN_REQUIRED,
                         (governor.ADMITTED, governor.REFUSED,
                          *governor.EVENT_KINDS))
        #: 탈출구는 이미 표 안에 있던 `BLOCKED` 다.
        self.assertIn(states.BLOCKED, states.ALLOWED[states.RUNNING])

    def test_the_module_never_raises_the_attempt_budget(self):
        """`max_attempts` 는 어느 전이에도 넘기지 않는다."""
        offenders = []
        for node in ast.walk(ast.parse(inspect.getsource(governor))):
            if isinstance(node, ast.keyword) and node.arg == "max_attempts":
                offenders.append(node.lineno)
            elif isinstance(node, ast.Attribute) and node.attr == "max_attempts":
                offenders.append(node.lineno)
            elif isinstance(node, ast.Constant) and node.value == "max_attempts":
                offenders.append(node.lineno)
        self.assertEqual(offenders, [],
                         "예산을 넓히거나 읽는 자리가 생겼다 (코드 기준)")
        self.assertIn("max_attempts", governor.__doc__,
                      "넓히지 않는다는 사실은 문서에 남는다")

    def test_the_state_machine_is_untouched(self):
        self.assertEqual(states.ALLOWED[states.RUNNING],
                         frozenset({states.VERIFYING, states.FAILED,
                                    states.BLOCKED}))
        self.assertEqual(states.ALLOWED[states.BLOCKED],
                         frozenset({states.READY, states.PLANNED}))

    def test_the_kill_switch_leans_on_recovery_and_says_so(self):
        """같은 질문에 두 답을 두지 않는다 — 기대는 자리를 이름으로 적는다."""
        doc = governor.__doc__
        for name in ("recovery._assert_descendant", "recovery._assert_pid",
                     "recovery.process_identity", "recovery.ALLOWED_SIGNALS",
                     "recovery.PROC_DIR", "pkill"):
            self.assertIn(name, doc, f"한계·설명 절이 {name} 를 적지 않았다")
        code = self.code_only(governor)
        self.assertIn("recovery._assert_descendant(number)", code)
        for pattern in ("pkill", "killall", "-f "):
            self.assertNotIn(pattern, code,
                             f"이름·패턴으로 프로세스를 고르는 자리가 생겼다 — {pattern}")

    def test_the_named_measurements_in_the_docstrings_exist(self):
        """문서가 '실측: 시험 X' 라고 말하면 그 X 가 있어야 한다.

        모듈 docstring 만 보지 않는다 — 함수 docstring 도 같은 방식으로 시험
        이름을 대고, 그 주장도 낡을 수 있다. 그래서 소스 전체에서 찾는다.
        """
        doc = inspect.getsource(governor)
        for name in ("only_the_cli_and_execution_authority_call_this_module",
                     "a_damaged_ledger_still_refuses_admission",
                     "deleting_the_ledger_does_not_lower_the_occupancy_floor",
                     "a_platform_without_proc_reports_no_runaway",
                     "a_dead_unit_is_reclaim_work_not_runaway_work",
                     "the_kill_switch_refuses_a_process_it_did_not_spawn",
                     "a_terminated_child_that_was_not_reaped_still_counts_as_stopped",
                     "a_signal_that_was_sent_is_recorded_even_when_the_escalation_refuses",
                     "the_axes_we_cannot_measure_are_not_invented"):
            self.assertIn(name, doc)
            self.assertTrue(
                any(hasattr(cls, "test_" + name) for cls in
                    (MeasurableAxesTest, BudgetGovernorTest,
                     RunawayDetectionTest, KillSwitchTest, GovernorRecordTest,
                     SupervisionTest, GovernorBoundaryTest)),
                f"한계 절이 대는 시험이 없다 — {name}")

    def test_records_stay_in_the_execution_directory(self):
        task_id = self.running_task()
        unit, proc = self.unit(task_id)
        governor.kill_unit(unit["id"], root=self.root)
        proc.wait(timeout=10)
        self.assertEqual(governor.ledger_path(self.root).parent,
                         self.root / durable.EXECUTION_DIR)
        for reserved in ("lkg", "lkg-self", "promotions", "workers"):
            self.assertFalse((self.root / "_workspace" / reserved).exists(),
                             f"남의 자리에 쓰지 않는다 — _workspace/{reserved}")


class PendingPolicyPatchTest(unittest.TestCase):
    """#110(T1) 이 사람에게 올린 한 줄이 **저장소 안에** 준비돼 있는가.

    `durable` 의 한계 절은 `_workspace/execution/` 이 셸 쓰기에 열려 있다고
    적는다. 그 문장은 산출물이 아니다 — 사람이 적용할 수 있는 형태로 남아야
    한다. 이 시험은 그 산출물이 있고 지금 트리와 맞는지만 본다. 적용하지는
    않는다.
    """

    PROPOSALS = REPO_ROOT / "evolution" / "proposals"
    DOC = PROPOSALS / "ACP-0008-execution-store-guard.md"
    DIFF = PROPOSALS / "ACP-0008-execution-store-guard.diff"
    TARGET = "harness/policy.py"
    #: 실측(2026-08-26).
    PRE_IMAGE = ("20dfcd75a563e764993fa5267b99040707bcd183"
                 "685e7c8d1328c039ab18f5ef")
    RULE = "_workspace/execution/"
    COMMAND = "rm -f _workspace/execution/*.json"

    def text(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def test_the_patch_and_its_document_are_committed(self):
        diff = self.text(self.DIFF)
        self.assertEqual(diff.splitlines()[:2],
                         [f"--- a/{self.TARGET}", f"+++ b/{self.TARGET}"])
        self.assertIn(f'+    "{self.RULE}",', diff)
        doc = self.text(self.DOC)
        self.assertIn(self.PRE_IMAGE, doc, "pre-image sha256 이 문서에 없다")
        self.assertIn(self.DIFF.name, doc)
        self.assertIn("STATE_STORE_PATHS", doc)
        #: 문서가 말하는 원본이 지금 트리이거나, 이미 적용된 트리여야 한다.
        digest = hashlib.sha256(
            (REPO_ROOT / self.TARGET).read_bytes()).hexdigest()
        self.assertTrue(
            digest == self.PRE_IMAGE or self.RULE in policy.STATE_STORE_PATHS,
            f"{self.TARGET} 가 문서가 적은 원본도 적용본도 아니다")

    def test_the_document_matches_what_the_guard_answers_right_now(self):
        """문서가 적은 ALLOW/DENY 가 **지금** 재현되는가.

        적용 전에는 ALLOW 여야 하고(그것이 이 제안의 이유다), 사람이 적용한
        뒤에는 DENY 여야 한다. 어느 쪽이든 문서와 어긋나면 여기서 걸린다.
        """
        applied = self.RULE in policy.STATE_STORE_PATHS
        found = guard.inspect("Bash", {"command": self.COMMAND}, REPO_ROOT)
        if applied:
            self.assertTrue(
                [v for v in found if v.category == "state_tamper"],
                "적용됐는데도 실행 단위 기록이 셸 쓰기에 열려 있다")
        else:
            self.assertEqual(list(found), [],
                             "아직 적용 전인데 판정이 바뀌었다 — 문서가 낡았다")

    def test_the_limits_section_and_the_proposal_point_at_the_same_place(self):
        limits = durable.__doc__
        self.assertIn(self.RULE, limits)
        self.assertIn(self.RULE, self.text(self.DOC))

if __name__ == "__main__":
    unittest.main()
