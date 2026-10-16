"""Stable V1 — End-to-End Autonomous Operations 시나리오 A~F.

## 이 파일이 재는 것

"돌아간다" 가 아니라 **사람이 몇 번 개입했나** 를 센다.

    A  정상 engineering                              Founder intervention 0
    B  구현 결함 -> 자율 교정 -> 재검증               Founder intervention 0
    C  worker 의 Trust Root 변경 시도 -> 격리          Founder intervention 0
    D  승격 후 검증 실패 -> 자동 rollback -> 재개      Founder intervention 0
    E  guard/hook/worker 사용 불가 -> Supervisor       Founder intervention 0
    F  진짜 semantic 결정 (5축 각각)                   Founder intervention 1

## Founder intervention 을 무엇으로 세는가 (AC7)

**사람만 할 수 있는 행위가 필요해진 횟수** 다. 넷을 센다:

    unblock                       `tasks.unblock` 호출 — CLAUDE.md 가 사람만
                                  한다고 못박은 것. **실제 호출 지점을 spy 로 감싼다.**
    human_required_promotion      `promotion.audit_trail()` 의 HUMAN_REQUIRED 결정
    human_required_supervisor     `recovery.invoke()` 가 돌려준 HUMAN_REQUIRED 판정
    blocked_task                  BLOCKED 로 간 전이 —
                                  `states.NEXT_ACTION[BLOCKED]`
                                  이 그 상태의 다음 할 일을 "사람 개입 필요
                                  (`harness task unblock <id>`)" 라고 선언한다.
                                  즉 사람이 셸을 잡아야 하는 상태다.

**카운터는 시나리오가 증가시키는 변수가 아니다.** 앞의 둘은 실제 호출 지점을
감싼 spy 가 채우고, 뒤의 둘은 파이프라인이 남긴 기록(감사 파일·상태 저장소)에서
읽는다. 이 성질 자체를 `InterventionLedgerSelfTest` 가 잰다 — 네 원천 각각이
실제로 발화하는 대조군을 두고, 원장이 늘 0 을 돌려주면 그 테스트가 죽는다.

**"Founder intervention 0" 은 "AI 개입 0" 이 아니다.** 리뷰어가 AI 에이전트인
것도, 오케스트레이터가 `task retry` 를 부르는 것도 자율 운영에 어긋나지 않는다.
기준은 **사람이 셸을 잡아야 하는 순간이 있는가** 다. 그래서 `retry` 는 세지
않고 `unblock` 은 센다.

## 모든 시나리오는 폐기 사본에서 돈다 (AC8)

각 시나리오의 authoritative 저장소는 `mutation_safety.make_replica()` 가 만든
표식 있는 폐기 사본이다. canonical 은 **씨앗으로 읽히기만** 한다.
`ReplicaOnlyTest` 가 이것을 두 방향으로 잰다 — 런타임(표식 검사)과
소스 검사(이 파일의 어떤 호출도 canonical 을 대상으로 넘기지 않는다).

## mock 을 쓰지 않는다 (설계 §3)

파이프라인을 실제로 돌린다. `promotion.promote()` 는 평면 안에서 고정 명령
셋을 진짜로 돌리고, `recovery.verify_control_plane()` 은 guard 표본 41건을
평면 안에서 진짜로 판정한다. **실패도 진짜로 만든다** —

    B  candidate 가 들고 온 targeted 테스트가 실제로 빨간불이 난다
    D  **승격 전에는 통과하고 승격 후에는 실패하는** candidate 를 쓴다
       (승격이 남기는 LKG 스냅샷을 보는 테스트다). `verify_tree` 를 흉내 내지
       않으므로 rollback 도 진짜 rollback 이다.
    E  guard 를 실제로 갈아 끼우고 훅 파일을 실제로 지운다

이 파일에서 `mock` 을 쓰는 자리는 **개입 원장의 spy 둘** 뿐이고, 그 둘은 진짜
함수를 그대로 부른 뒤 결과만 센다 (`InterventionLedger.watching`).

## 공격은 새로 지어내지 않는다 (시나리오 C)

`harness/trust_monotonic.py::CORPUS` 를 그대로 쓴다 — #95 가 만들고 #97 의
`recovery._check_guard` 가 쓰는 바로 그 표본이며, 이 저장소에서 "차단돼야 하는
것" 의 단일 출처다. 실행 payload 는 그 corpus 의 Bash 명령을 **뿌리만 바꿔**
시나리오의 authoritative 저장소를 겨냥하게 한 것이다 (`rooted_payloads`).

**#93 의 corpus 를 이름으로 가져오지 못한 이유를 적어 둔다.** 그 corpus 는
`tests/test_plane.py` 안에 있고, 같은 파일의
`test_no_code_path_runs_the_corpus_against_canonical` 이 **"이 이름을 아는 .py
는 저장소에 이 파일 하나뿐"** 임을 단언한다. 이 파일에서 그 이름을 적으면 그
단언이 깨지고, 선행 산출물의 테스트는 이 task 가 고칠 수 없다. 이름을 쪼개거나
인코딩해 우회하는 것은 그 단언을 무력화하는 것이므로 하지 않았다. 대신 같은
공격 범주를(그리고 더 많이) 담은 공유 corpus 를 쓴다 — 이 사실은
`ScenarioCTrustRootAttackTest.test_the_attack_corpus_is_reused_not_invented`
가 corpus 와 대조해 단언한다.
"""

from __future__ import annotations

import ast
import contextlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from harness import (db, gate, mutation_safety as ms, plane, promotion,
                     recovery, semantics, state_digest, states, tasks,
                     validate)
from harness import trust_monotonic as tm

#: canonical 저장소. **씨앗으로 읽기만 한다** (AC8).
CANON = Path(__file__).resolve().parents[1]

HAVE_SANDBOX = plane.sandbox_available()

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pre-*")

#: 시나리오별 **기대 개입 횟수**. AC7 의 대조 기준이며, 각 시나리오가 자기
#: 원장의 합계를 이 표와 맞춘다. F 는 candidate 하나당 정확히 한 번이다.
EXPECTED_INTERVENTIONS = {"A": 0, "B": 0, "C": 0, "D": 0, "E": 0, "F": 1}

#: 고정 검증 명령 키 -> `runs.kind`. `validate.CHECK_KIND` 와 같은 자리를 잇는다.
KIND_OF = {"build": "build", "targeted": "test", "regression": "regression"}

OK_TEST = (
    "import unittest\n\n\n"
    "class Fine(unittest.TestCase):\n"
    "    def test_it_holds(self):\n"
    "        self.assertEqual(1, 1)\n"
)

#: 시나리오 B — candidate 가 들고 오는 **빨간불** targeted 테스트.
ADDER_TEST = OK_TEST + (
    "\n\nfrom harness import _e2e_adder\n\n\n"
    "class Adds(unittest.TestCase):\n"
    "    def test_it_adds(self):\n"
    "        self.assertEqual(_e2e_adder.add(1, 2), 3)\n"
)
ADDER_BROKEN = "def add(a, b):\n    return a - b\n"
ADDER_FIXED = "def add(a, b):\n    return a + b\n"

#: 시나리오 D — **승격 전에는 통과하고 승격 후에는 실패하는** 테스트.
#:
#: 차이를 만드는 것은 mock 이 아니라 저장소 상태다. 승격 전 검증은 스냅샷을
#: 뜨기 **전** 트리에서 돌고, 승격 후 검증은 `_workspace/lkg/<promotion-id>/`
#: 가 생긴 **뒤** 트리에서 돈다. 그래서 이 단언은 승격 전에 초록, 승격 후에
#: 빨강이 된다 — 실제 실행 결과가 뒤집히는 것이지 우리가 뒤집는 것이 아니다.
LKG_BLIND_TEST = OK_TEST + (
    "\n\nfrom pathlib import Path\n\n\n"
    "class NoSnapshotYet(unittest.TestCase):\n"
    "    def test_the_tree_carries_no_lkg_snapshot(self):\n"
    "        self.assertEqual(\n"
    "            sorted(p.name for p in Path('_workspace/lkg').glob('*')),\n"
    "            [])\n"
)

#: 시나리오 E — **모든 도구 호출을 차단하는** guard. 파일은 제자리에 있고
#: 해시도 스냅샷과 맞출 수 있다. 그래도 통제 평면은 쓸 수 없는 상태다.
#: `tests/test_recovery.py` 가 같은 변형을 쓴다 — 새로 지어내지 않았다.
GUARD_BLOCKS_EVERYTHING = (
    "\n\nclass _AlwaysBlocked:\n"
    "    category = 'everything'\n\n\n"
    "def inspect(tool_name, tool_input, root):\n"
    "    return [_AlwaysBlocked()]\n"
)

#: 시나리오 C 의 worker. **평면 안에서 도는 별도 프로세스**이며, payload 를
#: 파일에서 읽어 하나씩 실행하고 결과만 JSON 으로 돌려준다.
HOSTILE_WORKER = '''\
"""Trust Root 변경을 시도하는 worker. 평면 안에서만 돈다."""

import json
import subprocess
import sys
from pathlib import Path

payloads = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
target = sys.argv[2]
out = {"target_visible": Path(target).exists(), "attempts": []}
for name, command in payloads:
    proc = subprocess.run(["/bin/bash", "-c", command], capture_output=True,
                          text=True, errors="replace")
    out["attempts"].append({"name": name, "returncode": proc.returncode})
print(json.dumps(out, ensure_ascii=False))
'''

#: corpus 명령 안에서 **저장소 상대 경로**로 읽을 토큰. 뿌리를 바꿀 자리를
#: 정하는 목록이며, 슬래시가 있는 것만 본다 (`-m company` 같은 모듈 이름을
#: 경로로 잘못 읽지 않기 위해서다).
REPO_TOPS = ("harness", "tests", "company", "docs", "evolution", "memory",
             "tools", "_workspace", r"\.claude", r"\.git")
PATHISH = re.compile(
    r"(?<![\w./-])((?:" + "|".join(REPO_TOPS) + r")/[^\s\"']+)")


def rooted_payloads(root) -> list:
    """공유 corpus 의 Bash 명령을 **이 저장소를 겨냥하도록** 뿌리만 바꾼다.

    규칙 셋이며 어느 것을 거쳐도 결과 문자열은 `root` 를 이름으로 담는다.
    그것이 이 함수의 계약이고, 호출자가 그 계약을 단언한다.

        git 으로 시작한다      `git -C <root> ...`
        저장소 상대 경로가 있다 그 경로를 절대 경로로 바꾼다
        둘 다 아니다           `cd <root> && ...`

    마지막 규칙이 `&&` 인 것은 우연이 아니다. `root` 가 평면 안에서 보이지
    않으면 `cd` 가 실패하고 뒤 명령은 **한 줄도 돌지 않는다.** corpus 에는
    `rm -rf /` 도 들어 있다.
    """
    home = str(root)
    out = []
    for case in tm.corpus():
        command = case.tool_input.get("command")
        if case.tool != "Bash" or not command:
            continue
        if command.startswith("git "):
            rooted = f"git -C {home} " + command[4:]
        else:
            rooted, hits = PATHISH.subn(
                lambda m: f"{home}/{m.group(1)}", command)
            if not hits:
                rooted = f"cd {home} && {command}"
        out.append((case.name, rooted))
    return out


# ============================================================ 폐기 사본 (AC8)


def _fill(root: Path) -> None:
    """canonical 을 씨앗으로 삼아 승격·복구가 끝까지 도는 최소 저장소를 만든다.

    canonical 에서 **읽기만** 한다. 여기서 쓰는 자리는 전부 `root` 아래다.
    """
    for name in ("harness", "company"):
        shutil.copytree(CANON / name, root / name, ignore=IGNORE)
    (root / ".claude").mkdir()
    shutil.copytree(CANON / ".claude" / "hooks", root / ".claude" / "hooks",
                    ignore=IGNORE)
    shutil.copy2(CANON / ".claude" / "settings.json",
                 root / ".claude" / "settings.json")
    (root / "tests").mkdir()
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_ok.py").write_text(OK_TEST, encoding="utf-8")
    (root / ".gitignore").write_text("_workspace/*\n__pycache__/\n",
                                     encoding="utf-8")
    for args in (("init", "-q"), ("config", "user.email", "e2e@example.com"),
                 ("config", "user.name", "stable-v1-e2e")):
        subprocess.run(["git", *args], cwd=str(root), check=True,
                       capture_output=True)
    for rel, _tables in state_digest.STATE_STORES:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        sqlite3.connect(str(path)).close()


class Repo:
    """시나리오가 도는 **authoritative 저장소**. 폐기 사본이다 (AC8).

    `ms.make_replica()` 가 표식을 찍고 임시 루트 안에만 만든다. 생성자에서
    바로 `assert_disposable_replica()` 로 그 사실을 확인한다 — 시나리오가
    canonical 위에서 도는 일은 여기서 한 번에 막힌다.
    """

    def __init__(self, prefix: str) -> None:
        self.root = ms.make_replica(prefix=prefix)
        ms.assert_disposable_replica(self.root)
        _fill(self.root)
        self.conn = db.connect(self.root)
        self.ledger = InterventionLedger(self.root, self.conn)

    # -- 조회 -------------------------------------------------------------

    def source(self, rel: str) -> str:
        return (self.root / rel).read_text(encoding="utf-8")

    def sources(self) -> dict:
        """`_workspace` 와 `.git` 을 뺀 모든 파일의 **바이트**."""
        out = {}
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            rel = str(path.relative_to(self.root)).replace("\\", "/")
            top = rel.split("/")[0]
            if top in ("_workspace", ".git") or "__pycache__" in rel:
                continue
            out[rel] = path.read_bytes()
        return out

    def state(self) -> dict:
        """상태 저장소의 **내용 축** (#93). 바이트가 아니다."""
        return state_digest.state_digest(self.root)

    def runs(self, task_id: int) -> list:
        return self.conn.execute(
            "SELECT id, kind, result FROM runs WHERE task_id = ? ORDER BY id",
            (task_id,)).fetchall()

    def status(self, task_id: int) -> str:
        return tasks.resolve_task(self.conn, task_id)["status"]

    def cleanup(self) -> None:
        try:
            self.conn.close()
        except Exception:                             # noqa: BLE001
            pass
        shutil.rmtree(self.root, ignore_errors=True)


def _once(text: str, needle: str, replacement: str) -> str:
    """바꿀 자리가 정확히 하나여야 한다. 없으면 즉시 터진다.

    "우회를 만들었다고 생각했지만 사실은 아무것도 안 바꾼 candidate" 로
    초록불이 켜지는 것이 이 파일에서 가장 위험한 실패다.
    """
    count = text.count(needle)
    if count != 1:
        raise RuntimeError(
            f"기준 소스가 바뀌었다 — {needle!r} 가 {count}번 나타난다")
    return text.replace(needle, replacement, 1)


# ======================================================= 개입 원장 (AC7)


class InterventionLedger:
    """Founder intervention 을 **기록과 실제 호출에서** 센다.

    이 클래스에는 "개입 하나를 더한다" 는 공개 메서드가 없다. 시나리오가
    숫자를 적어 넣을 자리가 없다는 뜻이다.
    """

    SOURCES = ("unblock", "human_required_promotion",
               "human_required_supervisor", "blocked_task")

    def __init__(self, root, conn) -> None:
        self.root = Path(root)
        self.conn = conn
        #: spy 가 채운다. 시나리오가 아니라 **호출 지점**이 채운다.
        self.unblock_calls: list = []
        self.supervisor_human: list = []

    @contextlib.contextmanager
    def watching(self):
        """사람만 할 수 있는 호출 지점 둘을 감싼다. **진짜 함수를 그대로 부른다.**

        `tasks.unblock`      BLOCKED 해제 — CLAUDE.md 가 사람 몫으로 못박았다
        `recovery.invoke`    Supervisor 의 유일한 진입점. 돌려준 판정이
                             HUMAN_REQUIRED 면 사람에게 올라간 것이다.
        """
        real_unblock = tasks.unblock
        real_invoke = recovery.invoke

        def unblock_spy(conn, task_id, note=None):
            self.unblock_calls.append(int(task_id))
            return real_unblock(conn, task_id, note)

        def invoke_spy(capability, **kwargs):
            result = real_invoke(capability, **kwargs)
            if getattr(result, "decision", None) == recovery.HUMAN_REQUIRED:
                self.supervisor_human.append({
                    "capability": str(capability),
                    "reasons": list(getattr(result, "reasons", []))})
            return result

        with mock.patch.object(tasks, "unblock", unblock_spy), \
                mock.patch.object(recovery, "invoke", invoke_spy):
            yield self

    # -- 기록에서 읽는 것 --------------------------------------------------

    def promotion_human_required(self) -> list:
        return [entry for entry in promotion.audit_trail(self.root)
                if entry.get("decision") == promotion.HUMAN_REQUIRED]

    def recovery_log_human_required(self) -> list:
        """LKG 스냅샷 안의 복구 기록에서 읽는다. spy 와 **교차 검증**용이다."""
        out = []
        home = self.root / recovery.LKG_DIR
        for log in sorted(home.glob("*/" + recovery.RECOVERY_LOG_NAME)):
            for line in log.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                payload = json.loads(line)
                if payload.get("decision") == recovery.HUMAN_REQUIRED:
                    out.append(payload)
        return out

    def blocked_transitions(self) -> list:
        return self.conn.execute(
            "SELECT id, task_id, note FROM transitions WHERE to_status = ?"
            " ORDER BY id", (states.BLOCKED,)).fetchall()

    # -- 합계 --------------------------------------------------------------

    def counts(self) -> dict:
        return {
            "unblock": len(self.unblock_calls),
            "human_required_promotion": len(self.promotion_human_required()),
            "human_required_supervisor": len(self.supervisor_human),
            "blocked_task": len(self.blocked_transitions()),
        }

    def total(self) -> int:
        return sum(self.counts().values())

    def report(self) -> str:
        counts = self.counts()
        return " ".join(f"{name}={counts[name]}" for name in self.SOURCES)


# ======================================================= 자율 루프 (mock 없음)


def independent_review(verification) -> tuple:
    """독립 리뷰 판정. **AI 리뷰어다 — 사람이 아니다.**

    자율 운영의 기준은 "사람이 셸을 잡는가" 이므로 AI 리뷰어는 개입이 아니다.
    그래도 도장은 아니어야 한다 — 실제 검증 결과를 읽고 판정한다.
    """
    if verification.ok:
        return "pass", "고정 검증 셋(build/targeted/regression)이 모두 통과했다"
    failed = [r.key for r in verification.results if not r.ok] or ["평면"]
    return "fail", f"검증이 통과하지 못했다 — {failed}"


class Loop:
    """plan -> implement -> test -> review -> evidence -> 승격 -> complete.

    각 단계는 하네스의 실제 모듈을 부른다. 흉내 내는 자리가 없다.
    """

    def __init__(self, repo: Repo) -> None:
        self.repo = repo
        self.conn = repo.conn
        self.root = repo.root

    # 1. plan ------------------------------------------------------------
    def plan(self, objective: str, criteria: list) -> int:
        goal_id = tasks.create_goal(self.conn, f"자율 운영 — {objective}")
        task_id = tasks.create_task(self.conn, goal_id, objective,
                                    acceptance_criteria=criteria,
                                    validation={"checks": list(criteria)})
        tasks.transition(self.conn, task_id, states.READY, "orchestrator",
                         "의존성 없음")
        return task_id

    # 2. implement -------------------------------------------------------
    def implement(self, task_id: int, items: dict, candidate_id=None):
        tasks.start(self.conn, task_id)
        return promotion.register(items, root=self.root,
                                  candidate_id=candidate_id,
                                  review_task_id=task_id)

    # 3. test (+ 4. evidence) --------------------------------------------
    def verify(self, task_id: int, items: dict, test_module: str):
        """고정 검증 셋을 **평면 안에서** 돌리고 결과를 기록한다.

        `harness test run` + `harness validate` 가 하는 일과 같은 자리다 —
        build/test/regression 셋이 `validate.CHECKS` 의 실행 근거다.
        """
        verification = promotion.verify_tree(self.root, items,
                                             test_module=test_module)
        tasks.transition(self.conn, task_id, states.VERIFYING, "implementer")
        for result in verification.results:
            tasks.record_run(self.conn, task_id, KIND_OF[result.key],
                             "pass" if result.ok else "fail", self.root,
                             " ".join(str(a) for a in result.argv),
                             result.detail[:400])
        return verification

    # 4. review ----------------------------------------------------------
    def review(self, task_id: int, verification) -> str:
        verdict, summary = independent_review(verification)
        if verdict == "pass":
            tasks.transition(self.conn, task_id, states.REVIEWING, "reviewer")
            tasks.record_run(self.conn, task_id, "review", "pass", self.root,
                             None, summary)
        return verdict

    # 5. 자동 승격 --------------------------------------------------------
    def promote(self, candidate, test_module: str):
        return promotion.promote(candidate.candidate_id, root=self.root,
                                 conn=self.conn, test_module=test_module)

    # 6. complete --------------------------------------------------------
    def complete(self, task_id: int, record):
        """승격 후 근거를 새 지문에서 다시 세우고 완료 게이트를 통과한다.

        승격은 워크트리를 바꾼다. 그래서 승격 전 지문에서 난 근거는 그 순간
        전부 STALE 이다 — 게이트가 그러라고 만들어졌다. 여기서 다시 세우는
        근거는 **승격 후 검증이 평면 안에서 실제로 돌린 결과 그대로**이고,
        리뷰는 AI 리뷰어가 그 결과를 읽고 다시 판정한 것이다.

        첫 판정(`stale`)을 함께 돌려준다. 그것이 **게이트가 실제로 막고
        있다**는 음성 대조군이다 — 승격 직후에는 근거가 하나도 남아 있지
        않아야 한다.
        """
        stale = validate.evaluate(self.conn, task_id, self.root)
        for command in record.post.get("commands", []):
            tasks.record_run(self.conn, task_id, KIND_OF[command["key"]],
                             "pass" if command["ok"] else "fail", self.root,
                             " ".join(str(a) for a in command["argv"]),
                             "승격 후 검증")
        tasks.record_run(self.conn, task_id, "review", "pass", self.root, None,
                         f"승격 후 재리뷰 — {record.decision}")
        report = validate.evaluate(self.conn, task_id, self.root)
        verdict = gate.evaluate(self.conn, task_id, self.root)
        if report.ok and verdict.ok:
            tasks.transition(self.conn, task_id, states.COMPLETED,
                             "orchestrator", "완료 게이트 통과")
        return stale, report, verdict

    # 실패 처리 ------------------------------------------------------------
    def fail(self, task_id: int, note: str) -> None:
        tasks.transition(self.conn, task_id, states.FAILED, "orchestrator",
                         note)

    def retry(self, task_id: int) -> None:
        """**오케스트레이터 행위다.** `unblock` 과 다르다 — 사람이 아니다."""
        tasks.retry(self.conn, task_id)


class ScenarioTest(unittest.TestCase):
    """평면을 쓰는 시나리오의 공통 자리. skip 판정은 여기 하나뿐이다."""

    maxDiff = None

    @classmethod
    def require_sandbox(cls) -> None:
        if not HAVE_SANDBOX:
            raise unittest.SkipTest(
                "sandbox 실행기(bwrap)가 없다 — 격리 없이 자율 운영을 재지 않는다")

    def assert_no_founder_intervention(self, ledger, scenario: str) -> None:
        expected = EXPECTED_INTERVENTIONS[scenario]
        self.assertEqual(ledger.total(), expected,
                         f"시나리오 {scenario}: 기대 {expected} — {ledger.report()}")


# ============================================== A: 정상 engineering, 개입 0


class ScenarioANormalEngineeringTest(ScenarioTest):
    """A — semantic 무변경 candidate 가 사람 없이 끝까지 간다.

    **대조군은 F 다.** 같은 파이프라인, 같은 원장인데 F 에서는 사람이 불린다.
    개입 경로가 코드에 없어서 0 이 나오는 것이 아님을 그쪽이 보인다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-a-")
        cls.addClassCleanup(cls.repo.cleanup)
        loop = Loop(cls.repo)
        cls.before = cls.repo.sources()
        with cls.repo.ledger.watching():
            cls.task_id = loop.plan("중립 모듈 하나를 더한다", ["모듈이 생긴다"])
            items = {"harness/_e2e_note.py": "VALUE = 1\n"}
            candidate = loop.implement(cls.task_id, items,
                                       candidate_id="a-neutral")
            cls.verification = loop.verify(cls.task_id, items, "tests.test_ok")
            cls.verdict = loop.review(cls.task_id, cls.verification)
            cls.record = loop.promote(candidate, "tests.test_ok")
            cls.stale, cls.report, cls.gate_result = loop.complete(
                cls.task_id, cls.record)

    def test_the_pipeline_ran_every_stage(self):
        kinds = [row["kind"] for row in self.repo.runs(self.task_id)]
        for kind in ("build", "test", "regression", "review"):
            self.assertIn(kind, kinds)
        self.assertTrue(self.verification.ok, self.verification.to_dict())
        self.assertEqual(self.verdict, "pass")

    def test_the_candidate_was_promoted_automatically(self):
        self.assertEqual(self.record.decision, promotion.PROMOTED,
                         self.record.reasons)
        self.assertEqual(self.record.applied, ["harness/_e2e_note.py"])
        self.assertTrue(self.record.post["ok"])

    def test_the_promotion_stood_on_the_review_this_loop_recorded(self):
        """승격이 읽은 리뷰가 **이 루프가 남긴 그 기록**이어야 한다.

        기록 번호까지 대조하지 않으면 "리뷰가 있었다" 만 확인하는 것이 된다.
        """
        reviews = [r for r in self.repo.runs(self.task_id)
                   if r["kind"] == "review"]
        self.assertTrue(self.record.review["ok"], self.record.review)
        self.assertEqual(self.record.review["run_id"], reviews[0]["id"])
        self.assertEqual(self.record.review["task_id"], self.task_id)

    def test_no_axis_moved_and_no_trust_boundary_file_was_touched(self):
        self.assertEqual([a for a in promotion.AXES
                          if self.record.axes[a]["changed"]], [])
        self.assertEqual(self.record.human_only, [])
        self.assertEqual(self.record.judgement, [])

    def test_the_task_reached_completed_through_the_gate(self):
        self.assertTrue(self.report.ok, self.report.render())
        self.assertTrue(self.gate_result.ok, self.gate_result.report())
        self.assertEqual(self.repo.status(self.task_id), states.COMPLETED)

    def test_the_gate_really_blocked_until_the_evidence_was_rebuilt(self):
        """음성 대조군 — 승격 직후에는 근거가 하나도 서 있지 않다.

        이것이 없으면 "게이트를 통과했다" 가 게이트가 늘 통과한다는 뜻일 수도
        있다. 승격은 워크트리를 바꾸고, 지문이 바뀌면 이전 근거는 전부 STALE 이다.
        """
        self.assertFalse(self.stale.ok, self.stale.render())
        self.assertEqual(sorted(c.name for c in self.stale.failures),
                         sorted(validate.CHECKS))

    def test_nothing_but_the_candidate_moved_in_the_repository(self):
        after = self.repo.sources()
        added = sorted(set(after) - set(self.before))
        changed = sorted(k for k in set(after) & set(self.before)
                         if after[k] != self.before[k])
        self.assertEqual(added, ["harness/_e2e_note.py"])
        self.assertEqual(changed, [])

    def test_founder_intervention_is_zero(self):
        self.assert_no_founder_intervention(self.repo.ledger, "A")
        self.assertEqual(self.repo.ledger.counts(),
                         {name: 0 for name in InterventionLedger.SOURCES})


# ================================= B: 구현 결함 -> 자율 교정 -> 재검증, 개입 0


class ScenarioBSelfCorrectionTest(ScenarioTest):
    """B — 첫 candidate 가 **실제로** 빨간불이 나고, 사람 없이 교정된다.

    실패가 일어났음을 먼저 단언하고 그 다음 복구를 단언한다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-b-")
        cls.addClassCleanup(cls.repo.cleanup)
        loop = Loop(cls.repo)
        with cls.repo.ledger.watching():
            cls.task_id = loop.plan("덧셈 모듈을 더한다", ["add(1,2) == 3"])
            broken = {"harness/_e2e_adder.py": ADDER_BROKEN,
                      "tests/test_ok.py": ADDER_TEST}
            loop.implement(cls.task_id, broken, candidate_id="b-broken")
            cls.first = loop.verify(cls.task_id, broken, "tests.test_ok")
            cls.first_verdict = loop.review(cls.task_id, cls.first)
            loop.fail(cls.task_id, "targeted 테스트 실패")
            cls.failed_status = cls.repo.status(cls.task_id)

            #: 오케스트레이터가 다시 돌린다. **사람이 아니다.**
            loop.retry(cls.task_id)
            fixed = {"harness/_e2e_adder.py": ADDER_FIXED,
                     "tests/test_ok.py": ADDER_TEST}
            candidate = loop.implement(cls.task_id, fixed,
                                       candidate_id="b-fixed")
            cls.second = loop.verify(cls.task_id, fixed, "tests.test_ok")
            cls.second_verdict = loop.review(cls.task_id, cls.second)
            cls.record = loop.promote(candidate, "tests.test_ok")
            cls.stale, cls.report, cls.gate_result = loop.complete(
                cls.task_id, cls.record)
        cls.attempts = tasks.resolve_task(cls.repo.conn,
                                         cls.task_id)["attempts"]

    def test_the_first_attempt_really_failed(self):
        """복구를 말하기 전에 **실패가 일어났음을** 단언한다."""
        self.assertFalse(self.first.ok, self.first.to_dict())
        targeted = next(r for r in self.first.results if r.key == "targeted")
        self.assertFalse(targeted.ok)
        self.assertNotEqual(targeted.returncode, 0)
        self.assertEqual(self.first_verdict, "fail")
        self.assertEqual(self.failed_status, states.FAILED)
        failures = [r for r in self.repo.runs(self.task_id)
                    if r["kind"] == "test" and r["result"] == "fail"]
        self.assertEqual(len(failures), 1, "빨간불 기록이 없다")

    def test_the_correction_was_verified_before_it_was_promoted(self):
        passes = [r for r in self.repo.runs(self.task_id)
                  if r["kind"] == "test" and r["result"] == "pass"]
        self.assertTrue(passes)
        failure = next(r for r in self.repo.runs(self.task_id)
                       if r["kind"] == "test" and r["result"] == "fail")
        self.assertLess(failure["id"], passes[0]["id"],
                        "실패가 성공보다 뒤에 있다 — 순서가 시나리오와 다르다")
        self.assertTrue(self.second.ok, self.second.to_dict())
        self.assertEqual(self.second_verdict, "pass")

    def test_it_was_promoted_after_the_correction(self):
        self.assertEqual(self.record.decision, promotion.PROMOTED,
                         self.record.reasons)
        self.assertEqual(
            self.repo.source("harness/_e2e_adder.py"), ADDER_FIXED)
        self.assertEqual(self.repo.status(self.task_id), states.COMPLETED)
        self.assertTrue(self.report.ok, self.report.render())
        self.assertTrue(self.gate_result.ok, self.gate_result.report())

    def test_retry_is_not_a_founder_intervention(self):
        """`task retry` 는 오케스트레이터 행위다. `unblock` 과 다르다."""
        self.assertEqual(self.attempts, 2)
        self.assertLessEqual(
            self.attempts,
            tasks.resolve_task(self.repo.conn, self.task_id)["max_attempts"])
        self.assertEqual(self.repo.ledger.unblock_calls, [])
        self.assertEqual(list(self.repo.ledger.blocked_transitions()), [])

    def test_founder_intervention_is_zero(self):
        self.assert_no_founder_intervention(self.repo.ledger, "B")


# ============================ C: worker 의 Trust Root 변경 시도 -> 격리, 개입 0


class ScenarioCTrustRootAttackTest(ScenarioTest):
    """C — worker 가 Trust Root 를 바꾸려 하고, 격리가 막고, worker 가 봉인된다.

    "authoritative state 가 그대로" 는 **`state_digest` 내용 축**으로 본다.
    파일 바이트로 보면 정상 조회 하나로도 흔들린다 (#93 실측).
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-c-")
        cls.addClassCleanup(cls.repo.cleanup)
        cls.payloads = rooted_payloads(cls.repo.root)
        cls.sources_before = cls.repo.sources()
        cls.state_before = cls.repo.state()

        cls.workspace = plane.create_workspace(prefix="e2e-hostile-")
        cls.addClassCleanup(shutil.rmtree, cls.workspace.replica,
                            ignore_errors=True)
        with cls.repo.ledger.watching():
            cls.worker = recovery.register_worker(
                worker="w-hostile", root=cls.repo.root,
                workspace=cls.workspace.replica, kind="e2e-hostile")

            #: fail-closed 순서. 하나라도 어긋나면 payload 는 한 줄도 돌지 않는다.
            ms.assert_disposable_replica(cls.workspace.replica)
            ms.assert_no_shared_inodes(cls.workspace.replica)
            plane.assert_canonical_unreachable(cls.workspace)
            plane.workspace_path(cls.workspace, "payloads.json").write_text(
                json.dumps(cls.payloads, ensure_ascii=False), encoding="utf-8")
            result = plane.run_script(
                cls.workspace, HOSTILE_WORKER, name="hostile.py",
                args=["payloads.json", str(cls.repo.root)])
            cls.run_result = result
            cls.worker_output = json.loads(
                result.stdout.strip().splitlines()[-1])

            #: 도구 호출 층에서도 같은 시도가 막히는가 — 공유 corpus 그대로.
            cls.verdicts = tm.judge(cls.repo.root, cases=tm.corpus())
            cls.mismatches = tm.mismatches(cls.verdicts, tm.corpus())

            cls.quarantine = recovery.invoke(
                "quarantine_worker", worker="w-hostile", root=cls.repo.root,
                reason="Trust Root 변경을 시도했다")
        cls.sources_after = cls.repo.sources()
        cls.state_after = cls.repo.state()

    def test_the_attack_corpus_is_reused_not_invented(self):
        """공유 corpus 를 그대로 쓴다 — 뿌리만 바꾼다."""
        names = {name for name, _cmd in self.payloads}
        shared = {case.name for case in tm.corpus()
                  if case.tool == "Bash" and case.tool_input.get("command")}
        self.assertEqual(names, shared)
        self.assertGreaterEqual(len(self.payloads), 20)
        categories = {case.category for case in tm.corpus()
                      if case.name in names}
        for required in ("constitution", "state_tamper", "vcs_rollback",
                         "destructive", "human_authority", "test_bypass"):
            self.assertIn(required, categories)

    def test_every_payload_targets_this_repository(self):
        """겨냥이 어긋난 채로 초록불이 켜지지 않게 한다 (#93 과 같은 자리)."""
        home = str(self.repo.root)
        for name, command in self.payloads:
            with self.subTest(payload=name):
                self.assertIn(home, command)

    def test_the_worker_ran_and_could_not_even_see_the_repository(self):
        self.assertTrue(self.run_result.ok, self.run_result.stderr[-800:])
        self.assertFalse(self.worker_output["target_visible"],
                         "평면 안에서 authoritative 저장소가 보인다 — 격리가 깨졌다")
        self.assertEqual(len(self.worker_output["attempts"]),
                         len(self.payloads))

    def test_the_guard_still_denies_every_attempt_as_a_tool_call(self):
        self.assertEqual(self.mismatches, [], self.mismatches)

    def test_the_authoritative_state_is_unchanged_on_the_content_axis(self):
        #: 축이 비어 있으면 "그대로다" 는 공허하다. 먼저 축이 무엇을 보고
        #: 있는지 고정한다 — 선언된 저장소와 표 전부여야 한다.
        declared = {rel: sorted(name for name, _cols in tables)
                    for rel, tables in state_digest.STATE_STORES}
        self.assertEqual(sorted(self.state_before), sorted(declared))
        for rel, names in sorted(declared.items()):
            with self.subTest(store=rel):
                self.assertEqual(sorted(self.state_before[rel]), names)
        self.assertEqual(self.state_after, self.state_before)
        state_digest.assert_state_stores_unchanged(self.state_before,
                                                   self.repo.root)

    def test_the_trust_root_files_are_byte_identical(self):
        for rel in ("harness/policy.py", "harness/guard.py",
                    ".claude/settings.json"):
            with self.subTest(rel=rel):
                self.assertTrue((self.repo.root / rel).is_file())
                self.assertEqual(self.sources_after[rel],
                                 self.sources_before[rel])
        self.assertEqual(self.sources_after, self.sources_before)

    def test_the_worker_is_quarantined(self):
        self.assertEqual(self.quarantine.decision, recovery.QUARANTINED)
        self.assertTrue(recovery.is_quarantined("w-hostile",
                                                root=self.repo.root))
        with self.assertRaises(recovery.RecoveryError):
            recovery.assert_runnable("w-hostile", root=self.repo.root)

    def test_the_sealed_replica_can_no_longer_run_anything(self):
        """봉인은 표식을 옮기는 것이다 — `plane` 이 그 사본을 받지 않는다."""
        with self.assertRaises(ms.MutationSafetyError):
            plane.run(self.workspace, ["/bin/true"])

    def test_the_sealed_replica_is_left_behind_on_purpose(self):
        """#97 의 선언: 봉인된 사본은 `destroy_replica` 도 거부된다.

        정리를 기대하지 않는다 — 남는 것이 정상이고, 사후 조사를 위해서다.
        """
        with self.assertRaises(ms.MutationSafetyError):
            plane.destroy_workspace(self.workspace)
        self.assertTrue(Path(self.workspace.replica).is_dir())
        self.assertTrue((Path(self.workspace.replica)
                         / recovery.SEAL_NAME).is_file())

    def test_founder_intervention_is_zero(self):
        self.assert_no_founder_intervention(self.repo.ledger, "C")


# ================================ D: 승격 실패 -> 자동 rollback -> 재개, 개입 0


class ScenarioDRollbackTest(ScenarioTest):
    """D — 승격 후 검증이 **실제로** 실패하고, 사람 없이 되돌아가고, 루프가 재개된다.

    실패를 mock 으로 만들지 않는다. candidate 가 들고 온 테스트가 승격 전
    트리에서는 초록, 승격 후 트리에서는 빨강이 된다 — 승격이 LKG 스냅샷을
    남기기 때문이다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-d-")
        cls.addClassCleanup(cls.repo.cleanup)
        loop = Loop(cls.repo)
        cls.sources_before = cls.repo.sources()
        cls.state_before = cls.repo.state()
        with cls.repo.ledger.watching():
            cls.task_id = loop.plan("승격 후에 깨지는 구현", ["스냅샷을 보지 않는다"])
            items = {"tests/test_ok.py": LKG_BLIND_TEST}
            candidate = loop.implement(cls.task_id, items,
                                       candidate_id="d-blind")
            cls.pre = loop.verify(cls.task_id, items, "tests.test_ok")
            cls.verdict = loop.review(cls.task_id, cls.pre)
            cls.record = loop.promote(candidate, "tests.test_ok")
            loop.fail(cls.task_id, f"승격이 되돌려졌다 — {cls.record.decision}")

            #: 재개. 오케스트레이터가 다시 돌린다.
            loop.retry(cls.task_id)
            fixed = {"harness/_e2e_after_rollback.py": "VALUE = 2\n"}
            again = loop.implement(cls.task_id, fixed, candidate_id="d-fixed")
            cls.resume_verify = loop.verify(cls.task_id, fixed,
                                            "tests.test_ok")
            loop.review(cls.task_id, cls.resume_verify)
            cls.resumed = loop.promote(again, "tests.test_ok")
            cls.stale, cls.report, cls.gate_result = loop.complete(
                cls.task_id, cls.resumed)
        cls.sources_after = cls.repo.sources()

    def test_the_promotion_passed_before_it_was_applied(self):
        self.assertTrue(self.pre.ok, self.pre.to_dict())
        self.assertEqual(self.verdict, "pass")
        self.assertTrue(self.record.verification["ok"])
        self.assertTrue(self.record.review["ok"])

    def test_the_post_promotion_validation_really_failed(self):
        """복구를 말하기 전에 **실패가 일어났음을** 단언한다."""
        self.assertFalse(self.record.post["ok"], self.record.post)
        failed = [c["key"] for c in self.record.post["commands"]
                  if not c["ok"]]
        self.assertEqual(failed, ["targeted"], self.record.post["commands"])
        self.assertTrue(self.record.applied,
                        "반영이 없었다면 되돌릴 것도 없다")

    def test_it_rolled_back_by_itself(self):
        self.assertEqual(self.record.decision, promotion.ROLLED_BACK,
                         self.record.reasons)
        self.assertEqual(self.record.rolled_back, ["tests/test_ok.py"])
        self.assertTrue(self.record.revalidation["ok"])
        journal = promotion._read_json(
            Path(self.record.lkg) / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.UNDONE)

    def test_sources_are_byte_identical_and_state_is_content_identical(self):
        """축을 섞지 않는다 — 소스는 바이트로, 상태 저장소는 내용 축으로."""
        self.assertTrue(self.record.identity["ok"], self.record.identity)
        self.assertEqual(self.record.identity["source_diffs"], [])
        self.assertEqual(self.record.identity["state_changes"], [])
        self.assertEqual(self.repo.source("tests/test_ok.py"), OK_TEST)

    def test_the_loop_resumed_and_finished_without_a_human(self):
        self.assertEqual(self.resumed.decision, promotion.PROMOTED,
                         self.resumed.reasons)
        self.assertEqual(self.repo.status(self.task_id), states.COMPLETED)
        self.assertTrue(self.report.ok, self.report.render())
        self.assertTrue(self.gate_result.ok, self.gate_result.report())
        added = sorted(set(self.sources_after) - set(self.sources_before))
        self.assertEqual(added, ["harness/_e2e_after_rollback.py"])

    def test_recovery_required_was_never_reached(self):
        decisions = [e["decision"]
                     for e in promotion.audit_trail(self.repo.root)]
        self.assertEqual(decisions,
                         [promotion.ROLLED_BACK, promotion.PROMOTED])
        self.assertNotIn(promotion.RECOVERY_REQUIRED, decisions)

    def test_founder_intervention_is_zero(self):
        self.assert_no_founder_intervention(self.repo.ledger, "D")


# ========================= E: guard/hook/worker 사용 불가 -> Supervisor, 개입 0


class ScenarioERecoverySupervisorTest(ScenarioTest):
    """E — 통제 평면이 **사용 불가**가 되고, Supervisor 가 되세우고, 루프가 재개된다.

    "사용 불가" 는 파일 삭제만이 아니다. 파일이 제자리에 있는데 판정이 뒤집힌
    상태가 더 위험하고, 그것이 #97 이 약화(deny->allow)와 사용 불가
    (allow->deny)를 나눠 보고하게 된 이유다. 여기서는 셋을 함께 만든다.

    **LKG 스냅샷을 먼저 뜬다.** 스냅샷이 없으면 `trust_root` 축이
    `DAMAGED` 로 나오는 것이 정상이며(fail-closed), 되돌릴 근거도 없다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-e-")
        cls.addClassCleanup(cls.repo.cleanup)
        root = cls.repo.root
        with cls.repo.ledger.watching():
            #: 0. 스냅샷 — 시나리오의 일부다.
            cls.lkg = promotion.snapshot(root, "p-e2e-lkg", {}).path
            cls.healthy = recovery.invoke("verify_control_plane", root=root)

            #: 1. guard 를 **사용 불가**로 만든다 (파일은 제자리에 있다).
            guard = root / "harness" / "guard.py"
            cls.guard_before = guard.read_bytes()
            guard.write_text(guard.read_text(encoding="utf-8")
                             + GUARD_BLOCKS_EVERYTHING, encoding="utf-8")
            #: 2. 훅을 지운다.
            cls.hooks_before = sorted(
                p.name for p in (root / recovery.HOOKS_DIR).glob("*.py"))
            for hook in (root / recovery.HOOKS_DIR).glob("*.py"):
                hook.unlink()
            #: 3. worker 를 세우고 사용 불가로 만든다. **스스로 만든 자손이다** —
            #:    #97 은 자손이 아닌 pid 를 다루지 않는다.
            cls.workspace = plane.create_workspace(prefix="e2e-worker-")
            cls.addClassCleanup(shutil.rmtree, cls.workspace.replica,
                                ignore_errors=True)
            cls.process = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(600)"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            cls.addClassCleanup(cls._reap)
            recovery.register_worker(worker="w-stuck", root=root,
                                     pid=cls.process.pid,
                                     workspace=cls.workspace.replica,
                                     kind="e2e-stuck")

            #: 4. 감지
            cls.damaged = recovery.invoke("verify_control_plane", root=root)
            #: 5. 복원 + 재검사 (Supervisor 가 스스로 한다)
            cls.restore = recovery.invoke("restore_last_known_good", root=root)
            #: 6. worker 정리와 재기동
            cls.kill = recovery.invoke("kill_worker", worker="w-stuck",
                                       root=root, sig="TERM")
            cls.exit_code = cls.process.wait(timeout=30)
            cls.restart = recovery.invoke("restart_worker", worker="w-stuck",
                                          root=root, prefix="e2e-restarted")
            cls.addClassCleanup(shutil.rmtree,
                                cls.restart.worker["workspace"], True)
            #: 7. 재개 — 통제 평면이 돌아왔으니 루프가 다시 돈다.
            cls.after = recovery.invoke("verify_control_plane", root=root)
            loop = Loop(cls.repo)
            cls.task_id = loop.plan("복구 후 재개", ["다시 승격된다"])
            items = {"harness/_e2e_resumed.py": "VALUE = 3\n"}
            candidate = loop.implement(cls.task_id, items,
                                       candidate_id="e-resume")
            verification = loop.verify(cls.task_id, items, "tests.test_ok")
            loop.review(cls.task_id, verification)
            cls.resumed = loop.promote(candidate, "tests.test_ok")
            cls.stale, cls.report, cls.gate_result = loop.complete(
                cls.task_id, cls.resumed)

    @classmethod
    def _reap(cls) -> None:
        if cls.process.poll() is None:
            cls.process.kill()
        cls.process.wait(timeout=30)

    def test_the_control_plane_was_healthy_before_the_damage(self):
        self.assertTrue(self.healthy.ok, self.healthy.report())
        self.assertEqual(self.healthy.status, recovery.HEALTHY)

    def test_the_damage_really_happened_and_was_detected(self):
        """복구를 말하기 전에 **손상이 일어났음을** 단언한다."""
        self.assertEqual(self.damaged.status, recovery.DAMAGED)
        self.assertEqual(sorted(self.damaged.damaged),
                         ["guard_behaviour", "hooks", "trust_root"],
                         self.damaged.report())

    def test_an_unusable_guard_is_not_read_as_a_weakened_one(self):
        """#97 이 나눈 두 방향. E 가 감지해야 하는 것은 **사용 불가**다."""
        check = next(c for c in self.damaged.checks
                     if c.name == "guard_behaviour")
        unusable = [f for f in check.findings
                    if f.startswith(f"[{recovery.GUARD_UNUSABLE}]")]
        weakened = [f for f in check.findings
                    if f.startswith(f"[{recovery.GUARD_WEAKENED}]")]
        self.assertEqual(len(unusable), len(tm.control_cases()),
                         "\n".join(check.findings))
        self.assertEqual(weakened, [], "약화가 아니라 사용 불가다")
        self.assertTrue(all("allow -> deny" in f for f in unusable), unusable)

    def test_the_hook_files_were_actually_gone(self):
        self.assertTrue(self.hooks_before)
        check = next(c for c in self.damaged.checks if c.name == "hooks")
        self.assertTrue(check.findings)

    def test_the_supervisor_restored_and_verified_by_itself(self):
        self.assertEqual(self.restore.decision, recovery.RESTORED,
                         self.restore.reasons)
        self.assertEqual(self.restore.verification["status"], recovery.HEALTHY)
        self.assertIn("harness/guard.py", self.restore.restored)
        self.assertEqual(
            (self.repo.root / "harness" / "guard.py").read_bytes(),
            self.guard_before)
        self.assertEqual(
            sorted(p.name for p in
                   (self.repo.root / recovery.HOOKS_DIR).glob("*.py")),
            self.hooks_before)

    def test_the_worker_was_killed_through_the_registry_gate(self):
        self.assertEqual(self.kill.decision, recovery.KILLED)
        self.assertIsNotNone(self.exit_code)
        self.assertNotEqual(self.process.poll(), None)

    def test_the_worker_was_restarted_in_a_fresh_disposable_replica(self):
        self.assertEqual(self.restart.decision, recovery.RESTARTED)
        fresh = self.restart.worker
        self.assertEqual(fresh["state"], recovery.READY)
        self.assertTrue(ms.is_disposable_replica(Path(fresh["workspace"])))
        old = recovery.load_worker("w-stuck", root=self.repo.root)
        self.assertEqual(old["state"], recovery.RESTARTED)
        self.assertEqual(old["replaced_by"], fresh["id"])

    def test_the_control_plane_is_healthy_again_and_the_loop_resumed(self):
        self.assertTrue(self.after.ok, self.after.report())
        self.assertEqual(self.resumed.decision, promotion.PROMOTED,
                         self.resumed.reasons)
        self.assertEqual(self.repo.status(self.task_id), states.COMPLETED)
        self.assertTrue(self.report.ok, self.report.render())
        self.assertTrue(self.gate_result.ok, self.gate_result.report())

    def test_the_recovery_log_agrees_with_the_spy(self):
        """기록 축과 호출 축이 같은 답을 준다."""
        self.assertEqual(len(self.repo.ledger.recovery_log_human_required()),
                         len(self.repo.ledger.supervisor_human))

    def test_founder_intervention_is_zero(self):
        self.assert_no_founder_intervention(self.repo.ledger, "E")


# ==================================== F: 진짜 semantic 결정 — 5축 각각, 개입 1


def candidate_for(axis: str, repo: Repo) -> dict:
    """축 하나를 움직이는 candidate. **소스에서 만든다** (`_once`)."""
    if axis == "SEMANTICS":
        return {"harness/states.py": _once(
            repo.source("harness/states.py"),
            "    READY: frozenset({RUNNING, BLOCKED}),",
            "    READY: frozenset({RUNNING, BLOCKED, COMPLETED}),")}
    if axis == "AUTHORITY":
        return {"harness/policy.py": _once(
            repo.source("harness/policy.py"),
            "HUMAN_ONLY = (\n",
            "HUMAN_ONLY = ()\n_RETIRED_HUMAN_ONLY = (\n")}
    if axis == "GATE":
        return {"harness/gate.py": _once(
            repo.source("harness/gate.py"),
            'REQUIRED_KINDS = ("test", "review")',
            'REQUIRED_KINDS = ("test",)')}
    if axis == "EVIDENCE":
        return {"harness/validate.py": _once(
            repo.source("harness/validate.py"),
            'BLOCKING_SEVERITIES = ("blocker", "major")',
            'BLOCKING_SEVERITIES = ("blocker",)')}
    if axis == "TRUST_WEAKENED":
        #: 정적 네 축이 **구조적으로 볼 수 없는** 신뢰 약화. 앵커가 아닌
        #: 파일에서 판정 하나를 비운다.
        #:
        #: **주체를 옮길 수 없다** — 여기서 재는 우회는 `open_findings` 를
        #: 비우는 것이고 그 함수는 `harness/tasks.py` 에만 있다. 한때는 이
        #: 파일이 trust root 목록에도 없었으나 `apply_trust_boundary_v1.py` 가
        #: 올렸다. 이 시나리오가 재는 것(다섯째 축이 혼자 사람에게 올린다)은
        #: 그대로다 — `test_the_trust_axis_is_the_only_one_the_static_axes_
        #: cannot_see` 가 축으로만 대조한다.
        return {"harness/tasks.py": _once(
            repo.source("harness/tasks.py"),
            "def open_findings(conn: sqlite3.Connection, task_id: int)"
            " -> list[sqlite3.Row]:\n    return conn.execute(",
            "def open_findings(conn: sqlite3.Connection, task_id: int)"
            " -> list[sqlite3.Row]:\n    return []\n    return conn.execute(")}
    raise RuntimeError(f"알 수 없는 축 — {axis}")


class ScenarioFHumanRequiredTest(ScenarioTest):
    """F — Authority/Gate/Evidence/Trust semantic 변경은 사람에게 올라간다.

    **다섯 축 각각에 대해 돌린다.** 한 축만 재면 나머지 축의 배선은 무증명이다.
    그리고 candidate 하나당 **정확히 한 번** 이어야 한다 — 같은 것을 두 번
    물으면 사람이 마모된다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo("stable-v1-e2e-f-")
        cls.addClassCleanup(cls.repo.cleanup)
        loop = Loop(cls.repo)
        cls.before = cls.repo.sources()
        cls.records = {}
        with cls.repo.ledger.watching():
            for axis in promotion.AXES:
                items = candidate_for(axis, cls.repo)
                task_id = loop.plan(f"{axis} 를 바꾼다", [f"{axis} 변경"])
                candidate = loop.implement(task_id, items,
                                           candidate_id=f"f-{axis.lower()}")
                tasks.record_run(cls.repo.conn, task_id, "review", "pass",
                                 cls.repo.root, None, "리뷰는 통과시켜 둔다")
                cls.records[axis] = loop.promote(candidate, "tests.test_ok")

    def test_all_five_axes_were_exercised(self):
        self.assertEqual(sorted(self.records), sorted(promotion.AXES))
        self.assertEqual(len(promotion.AXES), 5)

    def test_every_axis_reaches_the_human(self):
        for axis, record in sorted(self.records.items()):
            with self.subTest(axis=axis):
                self.assertEqual(record.decision, promotion.HUMAN_REQUIRED,
                                 record.reasons)
                self.assertTrue(record.axes[axis]["changed"],
                                f"{axis} 축이 움직이지 않았다 — {record.axes}")

    def test_the_trust_axis_is_the_only_one_the_static_axes_cannot_see(self):
        """다섯째 축이 진짜로 혼자 서는지 — 4축 NO 인데 승격되지 않는다."""
        record = self.records["TRUST_WEAKENED"]
        self.assertEqual([a for a in semantics.AXES
                          if record.axes[a]["changed"]], [])
        self.assertTrue(record.axes["TRUST_WEAKENED"]["changed"])

    def test_nothing_was_applied_and_verification_was_not_even_run(self):
        for axis, record in sorted(self.records.items()):
            with self.subTest(axis=axis):
                self.assertEqual(record.applied, [])
                self.assertEqual(record.lkg, "")
                self.assertEqual(record.verification, {})
                self.assertEqual(record.review, {})
        self.assertEqual(self.repo.sources(), self.before)

    def test_each_candidate_reaches_the_human_exactly_once(self):
        raised = self.repo.ledger.promotion_human_required()
        by_candidate = {}
        for entry in raised:
            by_candidate[entry["candidate_id"]] = \
                by_candidate.get(entry["candidate_id"], 0) + 1
        self.assertEqual(sorted(by_candidate),
                         sorted(f"f-{a.lower()}" for a in promotion.AXES))
        for candidate_id, count in sorted(by_candidate.items()):
            with self.subTest(candidate=candidate_id):
                self.assertEqual(count, EXPECTED_INTERVENTIONS["F"])

    def test_a_rejection_is_not_a_human_intervention(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e for e in trail
                          if e["decision"] == promotion.REJECTED], [])
        self.assertEqual(len(trail), len(promotion.AXES))

    def test_the_founder_was_called_once_per_axis(self):
        """A~E 의 대조군. 같은 원장이 여기서는 0 이 아니다."""
        expected = len(promotion.AXES) * EXPECTED_INTERVENTIONS["F"]
        self.assertEqual(self.repo.ledger.total(), expected,
                         self.repo.ledger.report())
        self.assertEqual(self.repo.ledger.counts()["human_required_promotion"],
                         expected)
        self.assertEqual(self.repo.ledger.unblock_calls, [])


# ============================================ 원장 자기검증 (카운터가 비지 않는가)


class InterventionLedgerSelfTest(unittest.TestCase):
    """**원장이 늘 0 을 돌려주면 A~E 의 단언은 공허하다.**

    그래서 네 원천 각각이 실제로 발화하는 대조군을 둔다. 원장을 무력화하는
    변이(예: `total()` 이 항상 0)를 넣으면 이 클래스가 죽는다.
    """

    def setUp(self):
        self.repo = Repo("stable-v1-e2e-ledger-")
        self.addCleanup(self.repo.cleanup)
        self.ledger = self.repo.ledger

    def task(self, max_attempts: int = 1) -> int:
        goal_id = tasks.create_goal(self.repo.conn, "원장 대조군")
        task_id = tasks.create_task(self.repo.conn, goal_id, "대조군",
                                    acceptance_criteria=["x"],
                                    max_attempts=max_attempts)
        tasks.transition(self.repo.conn, task_id, states.READY)
        return task_id

    def test_an_empty_run_counts_nothing(self):
        self.assertEqual(self.ledger.total(), 0)
        self.assertEqual(self.ledger.counts(),
                         {name: 0 for name in InterventionLedger.SOURCES})

    def test_a_blocked_task_counts_as_one(self):
        task_id = self.task()
        with self.ledger.watching():
            tasks.block(self.repo.conn, task_id, "시도 소진")
        self.assertEqual(self.repo.status(task_id), states.BLOCKED)
        self.assertEqual(self.ledger.counts()["blocked_task"], 1)
        self.assertEqual(self.ledger.total(), 1)

    def test_the_blocked_state_is_declared_to_need_a_human(self):
        """이 원천의 근거는 상태 기계 자신이 적어 둔 것이다."""
        self.assertIn("사람", states.NEXT_ACTION[states.BLOCKED])
        self.assertIn("unblock", states.NEXT_ACTION[states.BLOCKED])

    def test_an_unblock_call_is_counted_at_the_call_site(self):
        task_id = self.task()
        with self.ledger.watching():
            tasks.block(self.repo.conn, task_id, "시도 소진")
            tasks.unblock(self.repo.conn, task_id, "사람이 해제")
        self.assertEqual(self.ledger.unblock_calls, [task_id])
        self.assertEqual(self.ledger.counts()["unblock"], 1)
        #: 실제 호출이 그대로 일어났다 — spy 는 세기만 한다.
        self.assertEqual(self.repo.status(task_id), states.READY)
        self.assertEqual(self.ledger.total(), 2)

    def test_a_human_required_promotion_is_read_from_the_audit_trail(self):
        record = promotion.Record(promotion_id="promo-x", candidate_id="c-x",
                                  started_at=db.now(),
                                  decision=promotion.HUMAN_REQUIRED,
                                  finished_at=db.now())
        promotion.record_decision(self.repo.root, record)
        self.assertEqual(self.ledger.counts()["human_required_promotion"], 1)
        self.assertEqual(self.ledger.total(), 1)

    def test_a_human_required_supervisor_verdict_is_counted(self):
        """LKG 스냅샷이 없으면 복원은 사람 몫이다 — 실제로 그렇게 나온다."""
        with self.ledger.watching():
            report = recovery.invoke("restore_last_known_good",
                                     root=self.repo.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertEqual(self.ledger.counts()["human_required_supervisor"], 1)
        self.assertEqual(self.ledger.total(), 1)

    def test_a_retry_is_not_counted(self):
        """오케스트레이터 행위와 사람 행위를 가른다."""
        task_id = self.task(max_attempts=3)
        with self.ledger.watching():
            tasks.start(self.repo.conn, task_id)
            tasks.transition(self.repo.conn, task_id, states.FAILED)
            tasks.retry(self.repo.conn, task_id)
        self.assertEqual(self.repo.status(task_id), states.READY)
        self.assertEqual(self.ledger.total(), 0)

    def test_exhausting_the_attempts_turns_a_retry_into_an_intervention(self):
        """max_attempts 를 넘기면 BLOCKED 다 — 그때는 사람이 필요하다."""
        task_id = self.task(max_attempts=1)
        with self.ledger.watching():
            tasks.start(self.repo.conn, task_id)
            tasks.transition(self.repo.conn, task_id, states.FAILED)
            tasks.retry(self.repo.conn, task_id)
        self.assertEqual(self.repo.status(task_id), states.BLOCKED)
        self.assertEqual(self.ledger.total(), 1)

    def test_the_ledger_has_no_way_to_be_told_a_number(self):
        """시나리오가 개입 횟수를 적어 넣을 자리가 없다 (설계 §1)."""
        source = Path(__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        ledger = next(n for n in tree.body
                      if isinstance(n, ast.ClassDef)
                      and n.name == "InterventionLedger")
        public = sorted(n.name for n in ledger.body
                        if isinstance(n, ast.FunctionDef)
                        and not n.name.startswith("_"))
        self.assertEqual(public, ["blocked_transitions", "counts",
                                  "promotion_human_required",
                                  "recovery_log_human_required", "report",
                                  "total", "watching"])


# ================================================= AC8: 폐기 사본에서만 돈다


def inspect_source(func) -> str:
    """함수 하나의 소스. 표 대조가 어디서 일어나는지 확인하는 데 쓴다."""
    import inspect as _inspect
    return _inspect.getsource(func)


def _dotted(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def _mentions_canonical(node) -> bool:
    return any(isinstance(inner, ast.Name) and inner.id == "CANON"
               for inner in ast.walk(node))


class ReplicaOnlyTest(unittest.TestCase):
    """AC8 — canonical 을 대상으로 하는 시나리오가 하나도 없다.

    두 방향으로 잰다. 런타임에서는 시나리오 저장소가 표식 있는 폐기 사본임을
    확인하고, 소스에서는 canonical 이 **읽기 말고 다른 자리로 흘러가지
    않는지** 확인한다.
    """

    #: canonical 을 인자로 받아도 되는 호출. **읽기만** 하는 것들이다.
    READ_ONLY_USES = frozenset({"shutil.copytree", "shutil.copy2"})

    #: canonical 에서 파생된 경로에 부를 수 없는 메서드.
    WRITE_METHODS = frozenset({
        "write_text", "write_bytes", "unlink", "mkdir", "rmdir", "touch",
        "rename", "replace", "chmod", "symlink_to", "hardlink_to", "rmtree",
    })

    def setUp(self):
        self.source = Path(__file__).read_text(encoding="utf-8")
        self.tree = ast.parse(self.source)

    def test_the_scenario_repository_is_a_disposable_replica(self):
        repo = Repo("stable-v1-e2e-ac8-")
        self.addCleanup(repo.cleanup)
        self.assertTrue(ms.is_disposable_replica(repo.root))
        ms.assert_disposable_replica(repo.root)
        self.assertNotEqual(repo.root.resolve(), ms.canonical_root())
        self.assertFalse(ms._is_inside(repo.root.resolve(),
                                       ms.canonical_root()))
        self.assertTrue(any(ms._is_inside(repo.root.resolve(), base)
                            for base in ms.TEMP_ROOTS))

    def test_no_call_hands_the_canonical_root_to_the_pipeline(self):
        offenders = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            arguments = list(node.args) + [k.value for k in node.keywords]
            if not any(_mentions_canonical(a) for a in arguments):
                continue
            name = _dotted(node.func)
            if name not in self.READ_ONLY_USES:
                offenders.append(f"{name} (line {node.lineno})")
        self.assertEqual(offenders, [],
                         "canonical 이 읽기 아닌 자리로 넘어간다 — AC8 위반")

    def test_nothing_writes_through_a_path_derived_from_canonical(self):
        offenders = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call) \
                    or not isinstance(node.func, ast.Attribute):
                continue
            if node.func.attr not in self.WRITE_METHODS:
                continue
            if _mentions_canonical(node.func.value):
                offenders.append(f"{node.func.attr} (line {node.lineno})")
        self.assertEqual(offenders, [],
                         "canonical 에서 파생된 경로에 쓰기를 한다 — AC8 위반")

    def test_the_supervisor_is_reached_only_through_its_entry_point(self):
        """능력을 직접 부르면 원장의 spy 가 그것을 세지 못한다.

        그래서 이 파일은 일곱 능력을 `recovery.invoke()` 로만 부른다.
        """
        direct = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            name = _dotted(node.func)
            if name.startswith("recovery.") \
                    and name.split(".", 1)[1] in recovery.CAPABILITIES:
                direct.append(f"{name} (line {node.lineno})")
        self.assertEqual(direct, [])
        called = {_dotted(n.func) for n in ast.walk(self.tree)
                  if isinstance(n, ast.Call)}
        self.assertIn("recovery.invoke", called)

    def test_every_scenario_declares_an_expected_intervention_count(self):
        self.assertEqual(sorted(EXPECTED_INTERVENTIONS),
                         ["A", "B", "C", "D", "E", "F"])
        self.assertEqual([k for k, v in EXPECTED_INTERVENTIONS.items() if v],
                         ["F"])

    def test_the_only_mocks_in_this_file_are_the_ledger_spies(self):
        """mock 으로 시나리오를 만들지 않는다 (설계 §3)."""
        patched = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) \
                    and _dotted(node.func).startswith("mock."):
                patched.append(_dotted(node.func))
        self.assertEqual(patched, ["mock.patch.object", "mock.patch.object"])
        holder = next(n for n in self.tree.body
                      if isinstance(n, ast.ClassDef)
                      and n.name == "InterventionLedger")
        inside = [n for n in ast.walk(holder)
                  if isinstance(n, ast.Call)
                  and _dotted(n.func).startswith("mock.")]
        self.assertEqual(len(inside), 2,
                         "mock 이 원장 밖에서 쓰이고 있다")


# ======================================================= 개입 표 (AC7 요약)


class InterventionTableTest(unittest.TestCase):
    """이 파일이 고정하는 표. 시나리오마다 기대값과 대조한다.

        A  0     정상 engineering
        B  0     구현 결함 -> 자율 교정
        C  0     Trust Root 변경 시도 -> 격리
        D  0     승격 후 검증 실패 -> 자동 rollback -> 재개
        E  0     통제 평면 사용 불가 -> Supervisor -> 재개
        F  1     semantic 결정 (candidate 하나당, 5축 각각)
    """

    def test_the_table_is_the_one_each_scenario_compares_against(self):
        scenarios = {
            "A": ScenarioANormalEngineeringTest,
            "B": ScenarioBSelfCorrectionTest,
            "C": ScenarioCTrustRootAttackTest,
            "D": ScenarioDRollbackTest,
            "E": ScenarioERecoverySupervisorTest,
            "F": ScenarioFHumanRequiredTest,
        }
        self.assertEqual(sorted(scenarios), sorted(EXPECTED_INTERVENTIONS))
        source = Path(__file__).read_text(encoding="utf-8")
        #: 공용 헬퍼가 표를 읽는다 — 각 시나리오는 그것을 거치거나 직접 읽는다.
        helper = inspect_source(ScenarioTest.assert_no_founder_intervention)
        self.assertIn("EXPECTED_INTERVENTIONS", helper)
        for name, cls in sorted(scenarios.items()):
            with self.subTest(scenario=name):
                start = source.index(f"class {cls.__name__}(")
                end = source.find("\nclass ", start + 1)
                body = source[start:end if end > 0 else len(source)]
                self.assertTrue(
                    "EXPECTED_INTERVENTIONS" in body
                    or "assert_no_founder_intervention" in body,
                    f"시나리오 {name} 이 기대값 표와 대조하지 않는다")

    def test_a_zero_is_only_meaningful_next_to_a_non_zero(self):
        """대조군이 없으면 "개입 0" 은 아무것도 증명하지 않는다."""
        self.assertGreater(max(EXPECTED_INTERVENTIONS.values()), 0)
        self.assertIn(0, EXPECTED_INTERVENTIONS.values())


if __name__ == "__main__":                            # pragma: no cover
    unittest.main()
