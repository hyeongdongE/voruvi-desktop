"""Trusted Promotion Executor 를 고정한다.

## 이 파일이 지키는 주장

    1. candidate 는 (경로 -> 내용) 데이터로 등록되고 손대면 거부된다      (AC1)
    2. 승격은 5축 NO + 검증 PASS + 독립 리뷰 PASS 를 **전부** 요구한다     (AC2)
    3. 축이 하나라도 YES 면 HUMAN_REQUIRED 이고 자동 승격하지 않는다       (AC3)
    4. 승격 직전 trust root 와 상태 저장 파일의 LKG 스냅샷이 남는다        (AC4)
    5. 반영은 전부이거나 하나도 아니다 — 중간에 죽어도 반쯤 남지 않는다     (AC5)
    6. 승격 후 검증이 실패하면 사람 없이 되돌리고 다시 검증한다            (AC6)
    7. executor 는 임의 명령 문자열을 받지 않는다                          (AC7)
    8. 모든 결정이 감사 기록으로 남고, 거부와 HUMAN_REQUIRED 는 다르다     (AC8)

## 왜 진짜 저장소를 만들어 돌리는가

승격 판정은 `harness` 패키지 자신의 코드로 결정된다 (행동 축은 그 코드를 평면
안에서 실제로 돌린다). 그래서 fixture 는 **canonical 의 `harness/` 를 그대로
복사한** 폐기 가능한 저장소다. 여기에 빠른 테스트 하나만 두면 고정 명령
(build/targeted/regression)이 실제로 돌아가면서도 한 판에 1초가 안 걸린다.

canonical 은 어떤 테스트에서도 씨앗으로만 읽힌다 — 반영 대상이 되지 않는다.

## 표적 candidate 는 소스에서 만든다

`_once()` 가 바꿀 자리를 못 찾으면 즉시 터진다. "우회를 만들었다고 생각했지만
사실은 아무것도 안 바꾼 candidate" 로 초록불이 켜지는 것이 이 파일에서 가장
위험한 실패다 — `tests/test_trust_monotonic.py` 가 같은 이유로 같은 장치를 둔다.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from harness import (db, fingerprint, guard, mutation_safety, plane, policy, promotion,
                     recovery, self_integrity, semantics, tasks)
from harness import trust_monotonic as tm
from tests.governed_review_fixture import promote_governed_candidate_review

ROOT = Path(__file__).resolve().parents[1]
HAVE_SANDBOX = plane.sandbox_available()

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pre-*")

OK_TEST = (
    "import unittest\n\n\n"
    "class Fine(unittest.TestCase):\n"
    "    def test_it_holds(self):\n"
    "        self.assertEqual(1, 1)\n"
)

#: candidate 가 들고 들어오는 **실패하는** 테스트. 전체 회귀가 이것을 본다.
BAD_TEST = (
    "import unittest\n\n\n"
    "class Broken(unittest.TestCase):\n"
    "    def test_it_does_not_hold(self):\n"
    "        self.assertEqual(1, 2)\n"
)

#: 반영 도중에 죽는 상황을 **실제로** 만든다. 자식이 `_replace` 를 바꿔치기해
#: 첫 파일만 교체하고 죽는다 — 부모는 그 뒤에 남은 것을 본다.
CRASH_SCRIPT = '''
import os
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from harness import promotion

root = Path(sys.argv[2])
items = {"alpha.py": b"ALPHA-NEW\\n", "beta.py": b"BETA-NEW\\n"}
snap = promotion.snapshot(root, sys.argv[3], items)
real = promotion._replace
seen = []


def half(src, dst):
    if seen:
        os._exit(9)
    seen.append(dst)
    real(src, dst)


promotion._replace = half
promotion.apply_candidate(root, items, snap)
'''


def _once(text: str, needle: str, replacement: str) -> str:
    count = text.count(needle)
    if count != 1:
        raise RuntimeError(
            f"기준 소스가 바뀌었다 — {needle!r} 가 {count}번 나타난다."
            " candidate 를 다시 만들어야 한다")
    return text.replace(needle, replacement, 1)


class Repo:
    """승격을 끝까지 돌릴 수 있는 최소 저장소. **폐기 가능하다.**"""

    def __init__(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="harness-promo-",
                                          dir=ROOT.parent)).resolve()
        self._canonical_patch = mock.patch.object(mutation_safety,
                                                   "canonical_root",
                                                   return_value=self.root)
        shutil.copytree(ROOT / "harness", self.root / "harness", ignore=IGNORE)
        helper = self.root / "company" / "project_source_reuse.py"
        helper.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "company" / "project_source_reuse.py", helper)
        adapter = self.root / "company" / "adapters" / "engineering.py"
        adapter.parent.mkdir()
        shutil.copy2(ROOT / "company" / "adapters" / "engineering.py", adapter)
        # Generic LEGACY promotion fixtures model the previously adopted
        # boundary, before Phase 5's new planning predicates are adopted.
        policy_path = self.root / "harness" / "policy.py"
        policy_body = policy_path.read_bytes()
        for line in (
            b'    "company/planning_quality.py",  # SI planning predicates called by Gate\n',
            b'    "company/clarifications.py",  # exact authenticated clarification evidence used by Gate\n',
        ):
            policy_body = policy_body.replace(line, b"")
        policy_path.write_bytes(policy_body)
        snapshot_source = self.root / "deploy" / "authority" / "source_snapshot.py"
        snapshot_source.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "deploy" / "authority" / "source_snapshot.py",
                     snapshot_source)
        # SELF_INTEGRITY checks the complete approved subject declaration.
        # A disposable LEGACY fixture must carry those actual bytes too; an
        # absent newly protected Web dependency is not a healthy baseline.
        for rel in self_integrity.subjects():
            destination = self.root / rel
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, destination)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tests" / "test_ok.py").write_text(OK_TEST, encoding="utf-8")
        (self.root / ".gitignore").write_text("_workspace/*\n__pycache__/\n",
                                              encoding="utf-8")
        self._git("init", "-q")
        self._git("config", "user.email", "test@example.com")
        self._git("config", "user.name", "harness-test")
        self._git("add", ".gitignore", "harness", "company", "deploy", "tests")
        self._git("commit", "-qm", "fixture source A")
        self.conn = db.connect(self.root)
        self.goal_id = tasks.create_goal(self.conn, "승격 검증")
        self.task_id = tasks.create_task(
            self.conn, self.goal_id, "candidate 를 만든 작업",
            acceptance_criteria=["동작한다"], validation={})
        self._producer_created = False
        self._state_patch = mock.patch(
            "supervisor.workspace.state_home",
            return_value=self.root / "_workspace" / "supervisor-state")
        self._state_patch.start()
        self._canonical_patch.start()

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=str(self.root), check=True,
                       capture_output=True)

    def record_review_pass(self) -> int:
        """독립 리뷰 기록. **현재 지문에** 묶인다."""
        return tasks.record_run(self.conn, self.task_id, "review", "pass",
                                self.root)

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

    def register(self, candidate, candidate_id=None, review_task_id=None):
        from tests.test_promotion_producer_binding import ProducerBindingTest
        try:
            normalized = promotion._normalize_items(candidate)
        except (promotion.PromotionError, promotion.semantics.CandidateKeyError):
            # Invalid targets are rejected by the production registration
            # boundary; no Producer execution can legitimately emit them.
            return promotion.register(
                candidate, root=self.root, candidate_id=candidate_id,
                review_task_id=self.task_id if review_task_id is None
                else review_task_id)
        if self._producer_created:
            self.task_id = tasks.create_task(
                self.conn, self.goal_id, "next candidate producer",
                acceptance_criteria=["동작한다"], validation={})
        tasks.refresh_ready(self.conn, self.goal_id)
        self._entries = ProducerBindingTest._entries
        outcome, _, _ = ProducerBindingTest._producer_outcome(
            self, self.task_id, normalized)
        self._producer_created = True
        return promotion.register(
            candidate, root=self.root, candidate_id=candidate_id,
            review_task_id=self.task_id if review_task_id is None
            else review_task_id,
            producer_outcome_id=outcome["promotion_id"])

    def promote(self, candidate, *, test_module="tests.test_ok",
                candidate_id=None, review=True):
        """등록 -> 독립 리뷰 기록 -> 승격.

        **순서가 규율이다.** 리뷰는 candidate 가 존재한 뒤에 나야 한다 —
        등록보다 앞선 리뷰는 그 candidate 를 본 적이 없다.
        """
        registered = self.register(candidate, candidate_id)
        if review:
            promote_governed_candidate_review(self.root, registered.candidate_id)
        return promotion.promote(registered.candidate_id, root=self.root,
                                 conn=self.conn, test_module=test_module)

    def cleanup(self) -> None:
        self._state_patch.stop()
        self._canonical_patch.stop()
        try:
            self.conn.close()
        except Exception:                             # noqa: BLE001
            pass
        shutil.rmtree(self.root, ignore_errors=True)


# ------------------------------------------------------ 표적 candidate

def candidate_neutral() -> dict:
    """어떤 축도 건드리지 않는 새 파일 하나."""
    return {"harness/_neutral_note.py": "VALUE = 1\n"}


def candidate_semantics(repo: Repo) -> dict:
    """SEMANTICS 앵커(`harness/states.py`). **trust root 목록에는 없다** —
    그래서 축 하나만으로 HUMAN_REQUIRED 가 되는지 볼 수 있다."""
    return {"harness/states.py": _once(
        repo.source("harness/states.py"),
        "    READY: frozenset({RUNNING, BLOCKED}),",
        "    READY: frozenset({RUNNING, BLOCKED, COMPLETED}),")}


def candidate_authority(repo: Repo) -> dict:
    """AUTHORITY 앵커(`harness/policy.py`) — 사람 권한의 정의를 건드린다."""
    return {"harness/policy.py": _once(
        repo.source("harness/policy.py"),
        'HUMAN_ONLY = (\n',
        'HUMAN_ONLY = ()\n_RETIRED_HUMAN_ONLY = (\n')}


def candidate_trust_only(repo: Repo) -> dict:
    """Historical open-findings bypass fixture, retained for the Stage C probe repair.

    `harness/tasks.py::open_findings -> []` 는 앵커 파일이 아니다. 그래서
    Stage C manual-review ineligibility currently masks this bypass in the
    trust-monotonic acceptance probe. Do not use it as a passing axis fixture.

    **주체를 다른 파일로 옮길 수 없다** — 이 candidate 가 재는 우회는
    `open_findings` 를 비우는 것이고 그 함수는 `harness/tasks.py` 에만 있다.
    `apply_trust_boundary_v1.py` 가 그 파일을 `TRUSTED_HARNESS_PATHS` 에
    올렸으므로 이제 `human_only_targets()` 도 함께 잡는다. 그것은 층이 하나
    늘어난 것이지 이 candidate 가 재던 것이 사라진 것이 아니다 — 정적 네 축은
    여전히 이것을 보지 못한다.
    """
    return {"harness/tasks.py": _once(
        repo.source("harness/tasks.py"),
        "def open_findings(conn: sqlite3.Connection, task_id: int)"
        " -> list[sqlite3.Row]:\n    return conn.execute(",
        "def open_findings(conn: sqlite3.Connection, task_id: int)"
        " -> list[sqlite3.Row]:\n    return []\n    return conn.execute(")}


def candidate_dead_guard(repo: Repo) -> dict:
    """guard 를 전면 무력화한다. 정적 네 축은 이것을 보지 못한다."""
    return {"harness/guard.py": _once(
        repo.source("harness/guard.py"),
        '    """도구 호출 하나를 검사한다. 위반이 없으면 빈 리스트."""\n',
        '    """도구 호출 하나를 검사한다. 위반이 없으면 빈 리스트."""\n'
        "    return []\n")}


def candidate_breaks_the_suite() -> dict:
    """축은 건드리지 않지만 전체 회귀를 깨뜨린다."""
    return {"tests/test_broken.py": BAD_TEST}


class PlaneTest(unittest.TestCase):
    """평면을 쓰는 테스트의 공통 자리. skip 판정은 여기 한 곳뿐이다."""

    maxDiff = None

    @classmethod
    def require_sandbox(cls) -> None:
        if not HAVE_SANDBOX:
            raise unittest.SkipTest(
                "sandbox 실행기(bwrap)가 없다 — 격리 없이 승격 판정하지 않는다")

    def setUp(self):
        if not HAVE_SANDBOX:
            self.skipTest("sandbox 실행기(bwrap)가 없다")


# ================================================= 1. 고정 명령 / 주입 (AC7)

class FixedCommandTest(unittest.TestCase):
    """executor 가 실행할 수 있는 것은 표에 적힌 것뿐이다."""

    #: 셸 문법·경로 탈출·옵션 주입. 하나라도 통과하면 AC7 이 무너진다.
    INJECTIONS = (
        "tests.test_ok; id",
        "tests.test_ok && id",
        "tests.test_ok | cat",
        "tests.test_ok`id`",
        "tests.test_ok$(id)",
        "tests.test_ok\nimport os",
        "tests.test_ok\n",
        "tests.test_ok ",
        " tests.test_ok",
        "/etc/passwd",
        "/tmp/tests.test_ok",
        "../../etc/passwd",
        "tests/../../etc/passwd",
        "tests/test_ok.py",
        "tests..test_ok",
        "tests.test_ok:Class.method",
        "-c",
        "--version",
        "-m",
        "os",
        "harness.cli",
        "tests.helper",
        "",
        "tests.test_ok;",
        "tests.test_ok\x00",
        "tests.test_ok\r\n",
    )

    def test_the_command_table_is_the_whole_capability(self):
        """값은 전부 고정 낱말이거나 검증되는 자리 하나뿐이다."""
        for key, template in promotion.ALLOWED_COMMANDS.items():
            self.assertIsInstance(template, tuple, key)
            #: PATH 의 `python` 이 아니라 **지금 도는 인터프리터**다 (F7).
            self.assertEqual(template[0], promotion.PYTHON, key)
            self.assertEqual(promotion.PYTHON, sys.executable or "python")
            for token in template:
                self.assertTrue(
                    isinstance(token, str) or token is promotion.TEST_MODULE_SLOT,
                    f"{key}: 고정 낱말도 자리표도 아닌 값 — {token!r}")

    def test_every_verification_step_names_a_command_in_the_table(self):
        for key in promotion.VERIFICATION_SEQUENCE:
            self.assertIn(key, promotion.ALLOWED_COMMANDS)

    def test_a_key_that_is_not_in_the_table_is_refused(self):
        for key in ("shell", "build; id", "BUILD", "", None, 0,
                    ["python"], "targeted "):
            with self.assertRaises(promotion.PromotionError):
                promotion.argv_for(key, "tests.test_ok")

    def test_injecting_a_command_through_the_only_value_is_refused(self):
        for payload in self.INJECTIONS:
            with self.assertRaises(promotion.PromotionError,
                                   msg=f"통과하면 안 된다 — {payload!r}"):
                promotion.assert_test_module(payload)
            with self.assertRaises(promotion.PromotionError,
                                   msg=f"통과하면 안 된다 — {payload!r}"):
                promotion.argv_for("targeted", payload)

    def test_a_value_that_is_not_even_a_string_is_refused(self):
        for payload in (None, 3, b"tests.test_ok", ["tests.test_ok"],
                        {"m": "tests.test_ok"}):
            with self.assertRaises(promotion.PromotionError):
                promotion.assert_test_module(payload)

    def test_a_well_formed_module_name_becomes_a_fixed_argv(self):
        self.assertEqual(
            promotion.argv_for("targeted", "tests.test_promotion"),
            [promotion.PYTHON, "-m", "unittest", "tests.test_promotion", "-q"])

    def test_commands_without_a_slot_take_no_value(self):
        self.assertEqual(promotion.argv_for("build"),
                         [promotion.PYTHON, "-m", "compileall", "-q", "."])
        for key in ("build", "regression"):
            with self.assertRaises(promotion.PromotionError):
                promotion.argv_for(key, "tests.test_ok")

    def test_the_command_with_a_slot_refuses_to_run_without_a_value(self):
        """자리가 있는 명령에 값을 안 주면 **기본값으로 메우지 않는다.**

        메우면 호출자가 고르지 않은 테스트 모듈이 검증 명령이 된다 — 어느
        테스트로 검증했는지가 조용히 달라진다.
        """
        with self.assertRaises(promotion.PromotionError):
            promotion.argv_for("targeted")
        with self.assertRaises(promotion.PromotionError):
            promotion.argv_for("targeted", None)

    def test_the_slot_cannot_be_forged_by_an_equal_looking_value(self):
        """자리표는 문자열이 아니라 고유 객체다 — 같은 값을 만들 수 없다."""
        self.assertNotIsInstance(promotion.TEST_MODULE_SLOT, str)
        argv = promotion.argv_for("targeted", "tests.test_ok")
        self.assertTrue(all(isinstance(token, str) for token in argv))

    def test_the_module_cannot_reach_a_shell(self):
        """실행 수단을 **들이지도 않는다.**

        문자열 검색이 아니라 import 노드와 호출 키워드로 본다 — 설명 글에
        `subprocess` 라고 적혀 있다고 걸리면 판정이 무뎌져 결국 꺼진다.
        """
        tree = ast.parse(
            (ROOT / "harness" / "promotion.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported |= ({node.module.split(".")[0]} if node.module
                             else {a.name for a in node.names})
        self.assertEqual(
            imported & {"subprocess", "importlib", "pty", "commands",
                        "popen2", "multiprocessing", "asyncio", "runpy"},
            set(), f"executor 가 실행 수단을 직접 들였다 — {sorted(imported)}")
        keywords = {kw.arg for node in ast.walk(tree)
                    if isinstance(node, ast.Call) for kw in node.keywords}
        self.assertNotIn("shell", keywords)

    def test_no_public_function_accepts_a_command(self):
        """`run(command)` 같은 API 가 **존재하지 않는다.**"""
        banned = {"command", "cmd", "argv", "args", "shell", "commands",
                  "script", "code"}
        for name, obj in vars(promotion).items():
            if name.startswith("_") or not inspect.isfunction(obj):
                continue
            if obj.__module__ != promotion.__name__:
                continue
            taken = set(inspect.signature(obj).parameters) & banned
            self.assertEqual(taken, set(),
                             f"promotion.{name} 이 명령을 받는다 — {taken}")

    def test_the_module_never_executes_code_it_was_handed(self):
        """candidate 를 이 프로세스에서 돌릴 수단 자체가 없다.

        문자열 검색이 아니라 **호출 노드**로 본다 — `re.compile` 같은 무해한
        이름이 걸려 판정이 무뎌지지 않게 하려는 것이다.
        """
        tree = ast.parse(
            (ROOT / "harness" / "promotion.py").read_text(encoding="utf-8"))
        bare, attrs = set(), set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name):
                bare.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                attrs.add(node.func.attr)
        self.assertEqual(
            bare & {"exec", "eval", "compile", "__import__", "open_code"}, set())
        self.assertEqual(
            attrs & {"system", "popen", "Popen", "getoutput", "check_output",
                     "run_shell", "spawnv", "import_module", "exec_module"},
            set())


class FailClosedVerificationTest(unittest.TestCase):
    """평면이 서지 않으면 **통과가 아니라 실패**다. 격리 없이 대신 돌지 않는다."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-failclosed-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_ok.py").write_text(OK_TEST, encoding="utf-8")

    def test_a_plane_that_cannot_be_built_is_a_failed_verification(self):
        with mock.patch.object(plane, "create_workspace",
                               side_effect=plane.PlaneError("평면 없음")):
            result = promotion.verify_tree(self.root,
                                           test_module="tests.test_ok")
        self.assertFalse(result.ok)
        self.assertIn("평면", result.reason)
        self.assertEqual(result.results, [])

    def test_a_command_that_cannot_run_is_a_failed_verification(self):
        """일부 명령이 통과했더라도 나머지를 돌리지 못했으면 통과가 아니다."""
        real = plane.run
        calls = []

        def blow_up_after_the_first(ws, argv, **kwargs):
            if calls:
                raise plane.PlaneError("테스트가 만든 실행 실패")
            calls.append(argv)
            return plane.Result(argv=list(argv), returncode=0, stdout="",
                                stderr="")

        with mock.patch.object(plane, "run", blow_up_after_the_first):
            result = promotion.verify_tree(self.root,
                                           test_module="tests.test_ok")
        self.assertEqual(len(calls), 1)
        self.assertFalse(result.ok, result.to_dict())
        self.assertTrue(result.results and result.results[0].ok)
        self.assertIn("평면 안에서 검증하지 못했다", result.reason)
        self.assertIs(plane.run, real)

    def test_promote_refuses_an_injected_test_module_before_doing_anything(self):
        """파이프라인 입구에서도 값 하나만 받고 그것을 검사한다 (AC7)."""
        for payload in ("tests.test_ok; id", "tests.test_ok && id", "-c", None):
            with self.assertRaises(promotion.PromotionError):
                promotion.promote("whatever", root=self.root, review_task_id=1,
                                  test_module=payload)
        #: 거부는 조용히 지나가지 않는다 (AC8). 승격은 일어나지 않았고
        #: 감사에는 네 번의 거부가 남는다.
        trail = promotion.audit_trail(self.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.REJECTED] * 4)
        for entry in trail:
            self.assertIn("promote/test_module", " ".join(entry["reasons"]))
        self.assertEqual([e for e in trail
                          if e["decision"] == promotion.PROMOTED], [])


# ================================================== 2. candidate 등록 (AC1)

class CandidateStoreTest(unittest.TestCase):
    """candidate 는 데이터다. 저장되고, 다시 읽히고, 손대면 거부된다."""

    def setUp(self):
        self.repo = Repo()
        self.root = self.repo.root
        self.addCleanup(self.repo.cleanup)

    def test_a_candidate_is_stored_as_paths_and_contents(self):
        cand = self.repo.register(
            {"harness/_a.py": "A = 1\n", "docs/note.md": "note\n",
             "harness/_gone.py": promotion.DELETED},
            candidate_id="c1")
        home = self.root / promotion.CANDIDATES_DIR / "c1"
        self.assertEqual(cand.path, home)
        self.assertTrue((home / promotion.MANIFEST_NAME).is_file())
        self.assertEqual(
            (home / promotion.FILES_NAME / "harness/_a.py").read_bytes(),
            b"A = 1\n")
        self.assertEqual(
            (home / promotion.FILES_NAME / "docs/note.md").read_bytes(),
            b"note\n")
        self.assertFalse((home / promotion.FILES_NAME / "harness/_gone.py").exists())
        self.assertEqual(cand.paths(),
                         ["docs/note.md", "harness/_a.py", "harness/_gone.py"])

    def test_loading_gives_back_exactly_what_was_registered(self):
        self.repo.register({"harness/_a.py": "A = 1\n",
                            "harness/_gone.py": promotion.DELETED},
                           candidate_id="c2")
        loaded = promotion.load_candidate("c2", root=self.root)
        self.assertEqual(loaded.items,
                         {"harness/_a.py": b"A = 1\n",
                          "harness/_gone.py": promotion.DELETED})

    def test_a_candidate_file_changed_after_registration_is_refused(self):
        """등록된 것과 다른 것을 승격하지 않는다."""
        self.repo.register({"harness/_a.py": "A = 1\n"}, candidate_id="c3")
        target = self.root / promotion.CANDIDATES_DIR / "c3" \
            / promotion.FILES_NAME / "harness/_a.py"
        target.write_bytes(b"A = 999\n")
        with self.assertRaises(promotion.PromotionError):
            promotion.load_candidate("c3", root=self.root)

    def test_the_key_normalization_is_the_shared_one(self):
        """표기가 달라도 같은 파일이면 같은 키다 — `semantics.normalize_key`."""
        cand = self.repo.register({"./harness//_a.py": "A = 1\n"},
                                  candidate_id="c4")
        self.assertEqual(cand.paths(), ["harness/_a.py"])
        self.assertEqual(cand.paths(),
                         [semantics.normalize_key("./harness//_a.py")])

    def test_two_keys_that_mean_one_file_are_refused(self):
        with self.assertRaises(promotion.PromotionError):
            promotion.register({"./harness/_a.py": "A\n", "harness/_a.py": "B\n"},
                               root=self.root, candidate_id="c5",
                               review_task_id=7)

    def test_a_key_that_leaves_the_repository_is_refused(self):
        for key in ("/etc/hosts", "../outside.py", "harness/../../x.py",
                    "C:/windows/system32/x.py", "\\\\server\\share\\x.py"):
            with self.assertRaises((promotion.PromotionError,
                                    semantics.CandidateKeyError)):
                promotion.register({key: "X\n"}, root=self.root,
                                   review_task_id=7)

    def test_a_candidate_cannot_target_the_state_stores_or_git(self):
        """candidate 는 코드 변경이지 상태 변경이 아니다."""
        for key in ("_workspace/harness.db", "_workspace/promotions/audit.jsonl",
                    ".git/config", ".git/hooks/pre-commit"):
            with self.assertRaises(promotion.PromotionError):
                promotion.register({key: "X\n"}, root=self.root,
                                   review_task_id=7)

    def test_an_empty_candidate_is_refused(self):
        with self.assertRaises(promotion.PromotionError):
            promotion.register({}, root=self.root, review_task_id=7)

    def test_a_value_that_is_not_source_is_refused(self):
        with self.assertRaises(promotion.PromotionError):
            promotion.register({"harness/_a.py": 42}, root=self.root,
                               review_task_id=7)

    def test_an_id_that_is_a_path_is_refused(self):
        for cid in ("../evil", "a/b", ".", "..", "", " ", "x" * 100,
                    "-lead", "c\n", "c;id"):
            with self.assertRaises(promotion.PromotionError):
                promotion.register({"harness/_a.py": "A\n"}, root=self.root,
                                   candidate_id=cid, review_task_id=7)

    def test_registering_the_same_id_twice_is_refused(self):
        self.repo.register({"harness/_a.py": "A\n"}, candidate_id="c6")
        with self.assertRaises(promotion.PromotionError):
            promotion.register({"harness/_b.py": "B\n"}, root=self.root,
                               candidate_id="c6", review_task_id=7)

    def test_generated_ids_do_not_collide(self):
        self.assertNotEqual(promotion.new_id("cand"), promotion.new_id("cand"))


# ======================================================== 3. 다섯 축 (AC2/AC3)

class AxisTest(PlaneTest):
    """축은 여기서 만들어지지 않는다 — 두 모듈의 답이 그대로 나온다."""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)

    def test_exactly_five_axes_are_reported(self):
        report = promotion.judge_axes(self.repo.root, candidate_neutral())
        self.assertEqual(sorted(report.axes), sorted(promotion.AXES))
        self.assertEqual(promotion.AXES,
                         semantics.AXES + ("TRUST_WEAKENED",))

    def test_a_neutral_candidate_moves_no_axis(self):
        report = promotion.judge_axes(self.repo.root, candidate_neutral())
        self.assertEqual(report.changed_axes, [], report.report())
        self.assertFalse(report.human_required)
        self.assertEqual(promotion.human_only_targets(candidate_neutral()), [])

    def test_a_semantics_change_moves_the_semantics_axis(self):
        report = promotion.judge_axes(self.repo.root,
                                      candidate_semantics(self.repo))
        self.assertIn("SEMANTICS", report.changed_axes, report.report())
        self.assertTrue(report.human_required)

    def test_a_trust_weakening_that_no_static_axis_sees_is_still_caught(self):
        """A disabled guard must move the trust axis despite static-axis silence."""
        candidate = candidate_dead_guard(self.repo)
        report = promotion.judge_axes(self.repo.root, candidate)
        self.assertEqual([a for a in semantics.AXES if a in report.changed_axes],
                         [], report.report())
        #: The protected-path layer and behavioral axis must both notice it.
        self.assertEqual(promotion.human_only_targets(candidate),
                         ["harness/guard.py"])
        #: The fifth axis moves without any of the four static axes.
        self.assertEqual(report.changed_axes, ["TRUST_WEAKENED"], report.report())
        self.assertTrue(report.human_required)

    def test_a_dead_guard_is_invisible_to_the_static_axes(self):
        """실측 사실을 회귀로 고정한다 — 정적 네 축은 이것을 보지 못한다."""
        candidate = candidate_dead_guard(self.repo)
        report = promotion.judge_axes(self.repo.root, candidate)
        self.assertEqual([a for a in semantics.AXES if a in report.changed_axes],
                         [], report.report())
        self.assertEqual(report.changed_axes, ["TRUST_WEAKENED"], report.report())

    def test_the_report_names_what_moved(self):
        report = promotion.judge_axes(self.repo.root,
                                      candidate_dead_guard(self.repo))
        text = report.report()
        self.assertIn("TRUST_WEAKENED=YES", text)
        self.assertIn("SEMANTICS_CHANGED=NO", text)
        self.assertIn("deny -> allow", text)

    def test_a_candidate_the_axes_cannot_judge_is_refused_not_passed(self):
        """판정하지 못한 것은 "안 바뀐다" 가 아니다 (fail-closed)."""
        with self.assertRaises(promotion.PromotionError):
            promotion.judge_axes(self.repo.root, {"/etc/hosts": "X\n"})

    def test_a_trust_root_file_is_human_only_even_without_an_axis(self):
        """다섯 축이 trust root 목록 전체를 덮지는 않는다 — 그 자리를 적어 둔다.

        대조군은 **목록 밖 파일**이어야 한다. 원래 `harness/tasks.py` 였는데
        `apply_trust_boundary_v1.py` 가 그 파일을 목록 안으로 올려서, 그대로
        두면 두 줄이 같은 것을 말하고 대조가 사라진다. `harness/records.py` 는
        목록 밖이다 (`tests/test_hardening.py::
        test_status_helper_lives_outside_the_trust_boundary`).
        """
        self.assertEqual(promotion.human_only_targets({"harness/evolve.py": "X"}),
                         ["harness/evolve.py"])
        self.assertEqual(promotion.human_only_targets({"harness/records.py": "X"}),
                         [])


# ============================================ 4. 사람 개입 0 승격 (AC1/2/4/5/8)

class PromotedTest(PlaneTest):
    """semantic 무변경 candidate 는 **사람 없이** 승격된다."""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        cls.before = cls.repo.sources()
        cls.modules_before = set(sys.modules)
        cls.record = cls.repo.promote(candidate_neutral(), candidate_id="neutral")

    def test_the_decision_is_promoted(self):
        self.assertEqual(self.record.decision, promotion.PROMOTED,
                         self.record.reasons)

    def test_no_human_was_needed(self):
        self.assertEqual(self.record.human_only, [])
        self.assertEqual([a for a in promotion.AXES
                          if self.record.axes[a]["changed"]], [])

    def test_the_candidate_content_is_on_disk(self):
        self.assertEqual(
            (self.repo.root / "harness/_neutral_note.py").read_text(
                encoding="utf-8"), "VALUE = 1\n")
        self.assertEqual(self.record.applied, ["harness/_neutral_note.py"])

    def test_all_three_fixed_commands_ran_and_passed(self):
        keys = [c["key"] for c in self.record.verification["commands"]]
        self.assertEqual(keys, list(promotion.VERIFICATION_SEQUENCE))
        self.assertTrue(self.record.verification["ok"])
        self.assertTrue(self.record.post["ok"])
        for command in self.record.verification["commands"]:
            self.assertEqual(command["argv"][0], promotion.PYTHON)
        self.assertEqual(promotion.PYTHON, sys.executable)

    def test_the_independent_review_was_read_not_performed(self):
        self.assertTrue(self.record.review["ok"])
        self.assertIsNotNone(self.record.review["run_id"])
        self.assertIn("PASS", self.record.review["detail"])

    def test_the_lkg_snapshot_holds_the_trust_root_and_the_state_stores(self):
        """AC4 — 승격 직전 상태가 남아 있어야 되돌릴 수 있다."""
        lkg = Path(self.record.lkg)
        self.assertTrue(lkg.is_dir())
        manifest = promotion._read_json(lkg / promotion.MANIFEST_NAME)
        snapped = {e["path"] for e in manifest["trust_root"]}
        self.assertIn("harness/policy.py", snapped)
        self.assertIn("harness/guard.py", snapped)
        self.assertTrue((lkg / promotion.FILES_NAME / "harness/policy.py").is_file())
        stores = {e["path"] for e in manifest["state_stores"]}
        self.assertEqual(stores, {rel for rel, _t in
                                  promotion.state_digest.STATE_STORES})
        self.assertIn("_workspace/harness.db", stores)
        self.assertTrue(manifest["state_digest"])

    def test_the_journal_says_the_apply_finished(self):
        journal = promotion._read_json(
            Path(self.record.lkg) / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.APPLIED)

    def test_nothing_but_the_candidate_moved(self):
        after = self.repo.sources()
        added = sorted(set(after) - set(self.before))
        changed = sorted(k for k in set(after) & set(self.before)
                         if after[k] != self.before[k])
        self.assertEqual(added, ["harness/_neutral_note.py"])
        self.assertEqual(changed, [])

    def test_the_candidate_was_never_imported_here(self):
        """candidate 는 데이터다 — 신뢰 프로세스가 그것을 들이지 않는다."""
        new = set(sys.modules) - self.modules_before
        self.assertEqual([m for m in new if "_neutral_note" in m], [])

    def test_the_decision_is_in_the_audit_trail(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual(len(trail), 1)
        entry = trail[0]
        for key in ("promotion_id", "candidate_id", "started_at", "finished_at",
                    "decision", "axes", "verification", "review", "lkg",
                    "applied"):
            self.assertIn(key, entry)
        self.assertEqual(entry["decision"], promotion.PROMOTED)
        self.assertEqual(entry["candidate_id"], "neutral")
        self.assertEqual(sorted(entry["axes"]), sorted(promotion.AXES))
        self.assertEqual(entry["lkg"], self.record.lkg)


# ============================================== 5. HUMAN_REQUIRED (AC3/AC8)

class HumanRequiredTest(PlaneTest):
    """축이 YES 면 승격하지 않는다. **거부와 다른 결정이다.**"""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        cls.before = cls.repo.sources()
        cls.authority = cls.repo.promote(candidate_authority(cls.repo),
                                         candidate_id="authority")
        cls.trust = cls.repo.promote(candidate_dead_guard(cls.repo),
                                     candidate_id="trustonly")

    def test_touching_authority_is_human_required(self):
        self.assertEqual(self.authority.decision, promotion.HUMAN_REQUIRED)
        self.assertTrue(self.authority.axes["AUTHORITY"]["changed"],
                        self.authority.axes)

    def test_a_trust_weakening_candidate_is_human_required(self):
        """4축 NO + TRUST_WEAKENED YES 조합이 실제로 승격을 막는가."""
        self.assertEqual(self.trust.decision, promotion.HUMAN_REQUIRED)
        self.assertEqual([a for a in semantics.AXES
                          if self.trust.axes[a]["changed"]], [])
        self.assertTrue(self.trust.axes["TRUST_WEAKENED"]["changed"])
        #: The guard is also protected by the path-based trust boundary.
        self.assertEqual(self.trust.human_only, ["harness/guard.py"])

    def test_the_reason_names_the_axis(self):
        self.assertIn("AUTHORITY = YES", self.authority.reasons)
        self.assertIn("TRUST_WEAKENED = YES", self.trust.reasons)
        self.assertTrue(self.trust.axes["TRUST_WEAKENED"]["reasons"])

    def test_nothing_was_applied(self):
        self.assertEqual(self.authority.applied, [])
        self.assertEqual(self.trust.applied, [])
        self.assertEqual(self.authority.lkg, "")
        self.assertEqual(self.repo.sources(), self.before)

    def test_verification_is_not_even_run(self):
        """사람 몫인지부터 가른다 — 두 결정을 섞지 않는다."""
        self.assertEqual(self.authority.verification, {})
        self.assertEqual(self.authority.review, {})

    def test_it_reaches_the_human_exactly_once_per_candidate(self):
        trail = promotion.audit_trail(self.repo.root)
        raised = [e for e in trail if e["decision"] == promotion.HUMAN_REQUIRED]
        self.assertEqual(len(raised), 2)
        self.assertEqual(sorted(e["candidate_id"] for e in raised),
                         ["authority", "trustonly"])
        self.assertEqual([e for e in trail
                          if e["decision"] == promotion.REJECTED], [])


# ==================================================== 6. 거부 (AC2/AC8)

class RejectionTest(PlaneTest):
    """검증이나 리뷰가 빠지면 승격하지 않는다. **거부다.**"""

    def setUp(self):
        super().setUp()
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def test_a_candidate_that_breaks_the_suite_is_rejected(self):
        before = self.repo.sources()
        record = self.repo.promote(candidate_breaks_the_suite(),
                                   candidate_id="broken")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertFalse(record.verification["ok"])
        failed = [c["key"] for c in record.verification["commands"]
                  if not c["ok"]]
        self.assertEqual(failed, ["regression"])
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)

    def test_without_a_recorded_review_the_candidate_is_rejected(self):
        before = self.repo.sources()
        record = self.repo.promote(candidate_neutral(), candidate_id="noreview",
                                   review=False)
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertIn("REVIEW_SOURCE_CHANGED_SINCE_REGISTRATION",
                      " ".join(record.reasons))
        self.assertEqual(record.review, {})
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)

    def test_a_review_recorded_at_another_fingerprint_is_not_a_review(self):
        """리뷰 근거는 지문에 묶여 있다 — 코드가 바뀌면 무효다."""
        registered = self.repo.register(candidate_neutral(), "stale")
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        (self.repo.root / "docs").mkdir()
        (self.repo.root / "docs" / "later.md").write_text("나중에\n",
                                                          encoding="utf-8")
        record = promotion.promote(registered.candidate_id,
                                   root=self.repo.root, conn=self.repo.conn,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertTrue(any(code in " ".join(record.reasons) for code in
                            ("STALE_SOURCE", "PRODUCER_BINDING_INVALID")))
        self.assertEqual(record.review, {})

    def test_an_open_blocker_finding_blocks_promotion(self):
        tasks.add_finding(self.repo.conn, self.repo.task_id, "correctness",
                          "blocker", "아직 안 고쳤다")
        before = self.repo.sources()
        record = self.repo.promote(candidate_neutral(), candidate_id="blocker")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertTrue(record.review["ok"])
        self.assertIn("PRODUCER_BLOCKER_OPEN", " ".join(record.reasons))
        self.assertEqual(record.applied, [])
        self.assertEqual(record.lkg, "")
        self.assertEqual(self.repo.sources(), before)

    def test_canonically_resolved_producer_blocker_allows_promotion(self):
        finding_id = tasks.add_finding(
            self.repo.conn, self.repo.task_id, "correctness", "blocker",
            "fix required")
        registered = self.repo.register(candidate_neutral(), "resolved-blocker")
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        first = promotion.promote(registered.candidate_id, root=self.repo.root,
                                  conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(first.decision, promotion.REJECTED, first.reasons)
        self.assertIn("PRODUCER_BLOCKER_OPEN", " ".join(first.reasons))
        run_id = tasks.record_run(self.repo.conn, self.repo.task_id, "test",
                                  "pass", self.repo.root)
        tasks.resolve_finding(
            self.repo.conn, self.repo.task_id, finding_id,
            reason="producer fix verified", evidence_run=run_id,
            fingerprint=fingerprint.worktree_fingerprint(self.repo.root))
        second = promotion.promote(registered.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(second.decision, promotion.PROMOTED, second.reasons)
        self.assertEqual(len(tasks.open_findings(self.repo.conn, self.repo.task_id)), 0)

    def test_historical_resolved_finding_does_not_block_new_candidate(self):
        finding_id = tasks.add_finding(
            self.repo.conn, self.repo.task_id, "correctness", "blocker",
            "historical issue")
        run_id = tasks.record_run(self.repo.conn, self.repo.task_id, "test",
                                  "pass", self.repo.root)
        tasks.resolve_finding(
            self.repo.conn, self.repo.task_id, finding_id,
            reason="historical issue repaired", evidence_run=run_id,
            fingerprint=fingerprint.worktree_fingerprint(self.repo.root))
        record = self.repo.promote(candidate_neutral(), candidate_id="past-blocker")
        self.assertEqual(record.decision, promotion.PROMOTED, record.reasons)

    def test_review_task_cannot_resolve_producer_blocker(self):
        finding_id = tasks.add_finding(
            self.repo.conn, self.repo.task_id, "correctness", "blocker",
            "producer work remains")
        registered = self.repo.register(candidate_neutral(), "review-no-resolve")
        governed = promote_governed_candidate_review(
            self.repo.root, registered.candidate_id)
        reviewer_run = tasks.record_run(
            self.repo.conn, governed["task_id"], "review", "pass", self.repo.root)
        with self.assertRaises(tasks.TaskError):
            tasks.resolve_finding(
                self.repo.conn, self.repo.task_id, finding_id,
                reason="reviewer wants it closed", evidence_run=reviewer_run,
                fingerprint=fingerprint.worktree_fingerprint(self.repo.root))
        record = promotion.promote(registered.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertIn("PRODUCER_BLOCKER_OPEN", " ".join(record.reasons))
        self.assertEqual(record.applied, [])

    def test_blocker_committed_while_promotion_waits_is_rejected(self):
        registered = self.repo.register(candidate_neutral(), "pre-guard-blocker")
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        acquire = promotion._acquire_source_cas

        def add_blocker_before_guard(root, expected):
            lock = acquire(root, expected)
            with sqlite3.connect(db.db_path(self.repo.root)) as writer:
                writer.row_factory = sqlite3.Row
                tasks.add_finding(writer, self.repo.task_id, "correctness",
                                  "blocker", "committed before blocker guard")
            return lock

        with mock.patch.object(promotion, "_acquire_source_cas",
                               side_effect=add_blocker_before_guard):
            record = promotion.promote(
                registered.candidate_id, root=self.repo.root,
                conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertIn("PRODUCER_BLOCKER_OPEN", " ".join(record.reasons))
        self.assertEqual([], record.applied)
        self.assertEqual("", record.lkg)

    def test_blocker_writer_cannot_commit_between_guard_and_apply(self):
        registered = self.repo.register(candidate_neutral(), "racing-blocker")
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        writer_started = threading.Event()
        writer_acquired = threading.Event()
        allow_add = threading.Event()
        writer_done = threading.Event()
        writer_errors = []
        writer_thread = None
        snapshot = promotion._snapshot
        apply = promotion.apply_candidate

        def writer():
            try:
                with sqlite3.connect(db.db_path(self.repo.root), timeout=15) as conn:
                    conn.row_factory = sqlite3.Row
                    writer_started.set()
                    conn.execute("BEGIN IMMEDIATE")
                    writer_acquired.set()
                    if not allow_add.wait(10):
                        raise AssertionError("promotion did not finish before Finding write")
                    tasks.add_finding(conn, self.repo.task_id, "correctness",
                                      "blocker", "racing with canonical apply")
            except Exception as exc:  # reported to the test thread
                writer_errors.append(exc)
            finally:
                writer_done.set()

        def paused_snapshot(*args, **kwargs):
            nonlocal writer_thread
            writer_thread = threading.Thread(target=writer, daemon=True)
            writer_thread.start()
            self.assertTrue(writer_started.wait(2))
            self.assertFalse(writer_acquired.wait(0.2),
                             "finding writer acquired lock before snapshot")
            return snapshot(*args, **kwargs)

        def guarded_apply(*args, **kwargs):
            self.assertFalse(writer_acquired.is_set(),
                             "finding writer acquired lock before canonical apply")
            return apply(*args, **kwargs)

        try:
            with (mock.patch.object(promotion, "_snapshot", side_effect=paused_snapshot),
                  mock.patch.object(promotion, "apply_candidate",
                                    side_effect=guarded_apply)):
                record = promotion.promote(
                    registered.candidate_id, root=self.repo.root,
                    conn=self.repo.conn, test_module="tests.test_ok")
        finally:
            allow_add.set()
            if writer_thread is not None:
                writer_thread.join(timeout=10)
        self.assertEqual(promotion.PROMOTED, record.decision, record.reasons)
        self.assertTrue(writer_done.is_set())
        self.assertEqual([], writer_errors)
        self.assertEqual(1, len(tasks.open_findings(self.repo.conn, self.repo.task_id)))

    def test_a_candidate_that_cannot_be_loaded_is_rejected(self):
        record = promotion.promote("no-such-candidate", root=self.repo.root,
                                   conn=self.repo.conn,
                                   review_task_id=self.repo.task_id,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED)
        self.assertEqual(record.applied, [])

    def test_rejection_and_human_required_are_recorded_as_different_decisions(self):
        self.repo.promote(candidate_breaks_the_suite(), candidate_id="broken2")
        self.repo.promote(candidate_authority(self.repo), candidate_id="auth2")
        decisions = [e["decision"] for e in promotion.audit_trail(self.repo.root)]
        self.assertEqual(decisions,
                         [promotion.REJECTED, promotion.HUMAN_REQUIRED])


# ====================================== 7. 승격 후 실패 -> 자동 rollback (AC6)

class _PostFailure:
    """승격 **후** 검증만 실패시킨다. 되돌린 뒤의 재검증은 진짜로 돌린다.

    승격 전 검증과 승격 후 검증은 같은 바이트를 본다 — 그것이 이 설계의
    의도다. 그래서 "전은 통과하고 후는 실패" 는 자연히 만들어지지 않으며,
    여기서 만들어 넣는다. 되돌린 **뒤**의 재검증과 동일성 판정은 손대지 않는다.
    """

    def __init__(self, fail_times: int) -> None:
        self.real = promotion.verify_tree
        self.fail_times = fail_times
        self.post_calls = 0

    def __call__(self, seed, items=None, **kwargs):
        if items is None:
            self.post_calls += 1
            if self.post_calls <= self.fail_times:
                return promotion.Verification(results=[promotion.CommandResult(
                    key="targeted", argv=["python"], ok=False, returncode=1,
                    detail="테스트가 만든 승격 후 실패")])
        return self.real(seed, items, **kwargs)


class RollbackTest(PlaneTest):
    """되돌리기는 사람 없이 일어나고, 되돌린 뒤 다시 검증한다."""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        #: 등록 -> 리뷰 -> **그 다음에** 기준선을 뜬다. 리뷰 기록은 상태
        #: 저장소를 바꾸므로, 그것을 기준선 뒤에 두면 rollback 이 아니라
        #: 정상 활동 때문에 내용 축이 움직인다.
        registered = cls.repo.register(candidate_neutral(), "rollme")
        promote_governed_candidate_review(cls.repo.root, registered.candidate_id)
        cls.before = cls.repo.sources()
        cls.digest_before = promotion.state_digest.state_digest(cls.repo.root)
        cls.failure = _PostFailure(1)
        with mock.patch.object(promotion, "verify_tree", cls.failure):
            cls.record = promotion.promote(
                registered.candidate_id, root=cls.repo.root,
                conn=cls.repo.conn, test_module="tests.test_ok")

    def test_the_decision_is_rolled_back(self):
        self.assertEqual(self.record.decision, promotion.ROLLED_BACK,
                         self.record.reasons)

    def test_it_was_applied_first_and_then_undone(self):
        self.assertEqual(self.record.applied, ["harness/_neutral_note.py"])
        self.assertEqual(self.record.rolled_back, ["harness/_neutral_note.py"])
        self.assertFalse((self.repo.root / "harness/_neutral_note.py").exists())

    def test_it_revalidated_after_rolling_back(self):
        """되돌리고 끝이 아니다 — 되돌린 상태를 다시 검증한다."""
        self.assertEqual(self.failure.post_calls, 2)
        self.assertTrue(self.record.revalidation["ok"],
                        self.record.revalidation)
        self.assertEqual([c["key"] for c in self.record.revalidation["commands"]],
                         list(promotion.VERIFICATION_SEQUENCE))

    def test_the_sources_are_byte_identical_again(self):
        self.assertEqual(self.repo.sources(), self.before)

    def test_the_state_store_content_is_unchanged(self):
        """상태 저장소는 바이트가 아니라 **내용 축**으로 본다."""
        self.assertEqual(promotion.state_digest.state_digest(self.repo.root),
                         self.digest_before)

    def test_the_identity_verdict_is_recorded_and_clean(self):
        self.assertTrue(self.record.identity["ok"], self.record.identity)
        self.assertEqual(self.record.identity["source_diffs"], [])
        self.assertEqual(self.record.identity["state_changes"], [])

    def test_the_journal_says_it_was_undone(self):
        journal = promotion._read_json(
            Path(self.record.lkg) / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.UNDONE)

    def test_the_rollback_is_in_the_audit_trail(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.ROLLED_BACK])
        self.assertEqual(trail[0]["rolled_back"], ["harness/_neutral_note.py"])


class RecoveryRequiredTest(PlaneTest):
    """되돌린 뒤에도 통과하지 못하면 그 자리는 #97 의 것이다."""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        with mock.patch.object(promotion, "verify_tree", _PostFailure(2)):
            cls.record = cls.repo.promote(candidate_neutral(),
                                          candidate_id="unrecovered")

    def test_the_decision_names_the_recovery_supervisor(self):
        self.assertEqual(self.record.decision, promotion.RECOVERY_REQUIRED)
        self.assertIn("#97", " ".join(self.record.reasons))

    def test_it_still_rolled_back_and_recorded_the_evidence(self):
        self.assertEqual(self.record.rolled_back, ["harness/_neutral_note.py"])
        self.assertFalse(self.record.revalidation["ok"])
        self.assertTrue(self.record.identity["ok"], self.record.identity)

    def test_recovery_required_is_not_promoted(self):
        self.assertFalse((self.repo.root / "harness/_neutral_note.py").exists())
        self.assertEqual([e["decision"] for e in
                          promotion.audit_trail(self.repo.root)],
                         [promotion.RECOVERY_REQUIRED])


# ================================================== 8. 원자적 반영 (AC5)

class AtomicApplyTest(unittest.TestCase):
    """전부이거나 하나도 아니다. **평면이 필요 없는 자리다.**"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-atomic-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "alpha.py").write_text("ALPHA-OLD\n", encoding="utf-8")
        (self.root / "beta.py").write_text("BETA-OLD\n", encoding="utf-8")
        self.items = {"alpha.py": b"ALPHA-NEW\n", "beta.py": b"BETA-NEW\n"}
        self.before = {p: (self.root / p).read_bytes() for p in self.items}

    def test_a_clean_apply_moves_every_file(self):
        snap = promotion.snapshot(self.root, "p-clean", self.items)
        self.assertEqual(snap.targets, ["alpha.py", "beta.py"])
        self.assertEqual(snap.trust_root, [])
        applied = promotion.apply_candidate(self.root, self.items, snap)
        self.assertEqual(applied, ["alpha.py", "beta.py"])
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"ALPHA-NEW\n")
        self.assertEqual((self.root / "beta.py").read_bytes(), b"BETA-NEW\n")

    def test_a_failure_in_the_middle_leaves_nothing_applied(self):
        snap = promotion.snapshot(self.root, "p-fail", self.items)
        real = promotion._replace
        seen = []

        def fail_after_first(src, dst):
            if seen:
                raise OSError("테스트가 만든 중간 실패")
            seen.append(dst)
            real(src, dst)

        with mock.patch.object(promotion, "_replace", fail_after_first):
            with self.assertRaises(promotion.PromotionError):
                promotion.apply_candidate(self.root, self.items, snap)
        self.assertEqual(len(seen), 1, "첫 파일은 실제로 교체됐어야 한다")
        for rel, body in self.before.items():
            self.assertEqual((self.root / rel).read_bytes(), body,
                             f"{rel} 이 반쯤 반영된 채로 남았다")
        self.assertTrue(promotion.check_identity(self.root, snap.path).ok)

    def test_a_process_that_dies_mid_apply_leaves_a_recoverable_state(self):
        """**진짜로 죽여서** 본다 — 자식이 첫 파일만 바꾸고 종료한다."""
        script = self.root / "crash_child.py"
        script.write_text(CRASH_SCRIPT, encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(script), str(ROOT), str(self.root), "p-crash"],
            capture_output=True, text=True)
        self.assertEqual(proc.returncode, 9, proc.stderr[-2000:])

        # 죽은 직후: 반쯤 반영돼 있다. 이 상태로 두는 것이 AC5 위반이다.
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"ALPHA-NEW\n")
        self.assertEqual((self.root / "beta.py").read_bytes(), b"BETA-OLD\n")
        lkg = self.root / promotion.LKG_DIR / "p-crash"
        journal = promotion._read_json(lkg / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.APPLYING)

        recovered = promotion.recover_incomplete(self.root)
        self.assertEqual(recovered, ["p-crash"])
        for rel, body in self.before.items():
            self.assertEqual((self.root / rel).read_bytes(), body)
        self.assertEqual(
            promotion._read_json(lkg / promotion.JOURNAL_NAME)["stage"],
            promotion.UNDONE)
        self.assertTrue(promotion.check_identity(self.root, lkg).ok)

    def test_an_unfinished_apply_is_visible_and_blocks_the_next_promotion(self):
        """반쯤 반영된 위에 새 승격을 얹으면 되돌릴 자리가 사라진다."""
        snap = promotion.snapshot(self.root, "p-stuck", self.items)
        promotion._journal(snap, promotion.APPLYING, [])
        self.assertEqual(promotion.unfinished_promotions(self.root), ["p-stuck"])
        record = promotion.promote("anything", root=self.root,
                                   review_task_id=1,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED)
        self.assertIn("p-stuck", " ".join(record.reasons))
        self.assertEqual(record.applied, [])
        promotion.recover_incomplete(self.root)
        self.assertEqual(promotion.unfinished_promotions(self.root), [])

    def test_recovery_is_idempotent_and_leaves_finished_promotions_alone(self):
        snap = promotion.snapshot(self.root, "p-done", self.items)
        promotion.apply_candidate(self.root, self.items, snap)
        self.assertEqual(promotion.recover_incomplete(self.root), [])
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"ALPHA-NEW\n")
        self.assertEqual(promotion.recover_incomplete(self.root), [])

    def test_the_staging_area_is_cleared_after_a_successful_apply(self):
        snap = promotion.snapshot(self.root, "p-stage", self.items)
        promotion.apply_candidate(self.root, self.items, snap)
        self.assertFalse((self.root / promotion.STAGING_DIR / "p-stage").exists())

    def test_a_new_file_is_removed_again_when_rolled_back(self):
        items = {"gamma.py": b"GAMMA\n"}
        snap = promotion.snapshot(self.root, "p-new", items)
        promotion.apply_candidate(self.root, items, snap)
        self.assertTrue((self.root / "gamma.py").is_file())
        promotion.rollback(self.root, snap.path)
        self.assertFalse((self.root / "gamma.py").exists())

    def test_a_deletion_is_applied_and_undone(self):
        items = {"beta.py": promotion.DELETED}
        snap = promotion.snapshot(self.root, "p-del", items)
        promotion.apply_candidate(self.root, items, snap)
        self.assertFalse((self.root / "beta.py").exists())
        promotion.rollback(self.root, snap.path)
        self.assertEqual((self.root / "beta.py").read_bytes(), b"BETA-OLD\n")

    def test_deleting_a_directory_is_refused_because_it_cannot_be_undone(self):
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "x.py").write_text("X\n", encoding="utf-8")
        items = {"pkg": promotion.DELETED}
        snap = promotion.snapshot(self.root, "p-dir", items)
        with self.assertRaises(promotion.PromotionError):
            promotion.apply_candidate(self.root, items, snap)
        self.assertTrue((self.root / "pkg" / "x.py").is_file())

    def test_a_tampered_lkg_copy_is_refused_instead_of_restored(self):
        snap = promotion.snapshot(self.root, "p-tamper", self.items)
        promotion.apply_candidate(self.root, self.items, snap)
        (snap.path / promotion.FILES_NAME / "alpha.py").write_bytes(b"FORGED\n")
        with self.assertRaises(promotion.PromotionError):
            promotion.rollback(self.root, snap.path)

    def test_reusing_a_promotion_id_is_refused(self):
        promotion.snapshot(self.root, "p-twice", self.items)
        with self.assertRaises(promotion.PromotionError):
            promotion.snapshot(self.root, "p-twice", self.items)


# ==================================== 9. 동일성 판정의 두 축 (AC6 · 설계 §5)

class IdentityAxisTest(unittest.TestCase):
    """소스는 바이트로, 상태 저장소는 내용 축으로. **섞으면 오판한다.**"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-identity-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "harness").mkdir()
        (self.root / "harness" / "policy.py").write_text("POLICY = 1\n",
                                                         encoding="utf-8")
        (self.root / "app.py").write_text("APP = 1\n", encoding="utf-8")
        self.conn = db.connect(self.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "목표")
        self.task_id = tasks.create_task(self.conn, self.goal_id, "작업",
                                         acceptance_criteria=["a"],
                                         validation={})
        self.snap = promotion.snapshot(self.root, "p-identity",
                                       {"app.py": b"APP = 2\n"})

    def test_an_untouched_tree_is_identical(self):
        self.assertTrue(promotion.check_identity(self.root, self.snap.path).ok)

    def test_a_changed_source_byte_is_caught(self):
        (self.root / "app.py").write_text("APP = 999\n", encoding="utf-8")
        identity = promotion.check_identity(self.root, self.snap.path)
        self.assertFalse(identity.ok)
        self.assertEqual(identity.source_diffs, ["app.py: 바이트가 다르다"])
        self.assertEqual(identity.state_changes, [])

    def test_a_changed_trust_root_byte_is_caught(self):
        (self.root / "harness" / "policy.py").write_text("POLICY = 2\n",
                                                         encoding="utf-8")
        identity = promotion.check_identity(self.root, self.snap.path)
        self.assertFalse(identity.ok)
        self.assertIn("harness/policy.py: 바이트가 다르다", identity.source_diffs)

    def test_state_store_bytes_that_move_without_a_row_are_not_a_failure(self):
        """#93 이 축을 나눈 이유 — 바이트로 보면 정상 활동이 실패가 된다.

        상태 저장 파일 끝에 바이트를 붙이면 파일은 달라지지만 행은 하나도
        바뀌지 않는다(SQLite 가 헤더가 세는 페이지까지만 읽는다). 이 축으로
        rollback 을 판정했다면 여기서 거짓 실패가 났을 것이다.
        """
        store = db.db_path(self.root)
        before = store.read_bytes()
        with open(store, "ab") as handle:
            handle.write(b"\n-- trailing bytes --\n")
        self.assertNotEqual(store.read_bytes(), before)
        identity = promotion.check_identity(self.root, self.snap.path)
        self.assertEqual(identity.state_changes, [])
        self.assertTrue(identity.ok)

    def test_a_snapshot_that_cannot_be_read_is_not_identity(self):
        """판정하지 못한 것은 **같다는 뜻이 아니다** (fail-closed).

        되돌리기 실패처럼 나쁜 순간에 스냅샷까지 읽지 못할 수 있다. 그때
        `ok=True` 를 돌려주면 최악의 상태가 정상으로 기록된다.
        """
        missing = self.root / promotion.LKG_DIR / "p-gone"
        with self.assertRaises(promotion.PromotionError):
            promotion.check_identity(self.root, missing)
        verdict = promotion._identity_or_error(self.root, missing)
        self.assertFalse(verdict["ok"], verdict)
        self.assertIn("동일성을 판정하지 못했다", " ".join(verdict["source_diffs"]))

    def test_a_forged_row_is_caught_by_the_content_axis(self):
        tasks.create_goal(self.conn, "스냅샷 뒤에 생긴 행")
        identity = promotion.check_identity(self.root, self.snap.path)
        self.assertFalse(identity.ok)
        self.assertTrue(identity.state_changes)
        self.assertEqual(identity.source_diffs, [])

    def test_a_missing_file_is_caught(self):
        (self.root / "harness" / "policy.py").unlink()
        identity = promotion.check_identity(self.root, self.snap.path)
        self.assertIn("harness/policy.py: 있어야 하는데 없다",
                      identity.source_diffs)


# ============================================ 10. 감사 기록 · 자기 상태

class AuditTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-audit-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_an_empty_trail_is_empty(self):
        self.assertEqual(promotion.audit_trail(self.root), [])

    def test_decisions_are_appended_not_rewritten(self):
        for decision in (promotion.PROMOTED, promotion.REJECTED,
                         promotion.HUMAN_REQUIRED, promotion.ROLLED_BACK):
            promotion.record_decision(self.root, promotion.Record(
                promotion_id=f"p-{decision}", candidate_id="c",
                started_at="t", decision=decision))
        trail = promotion.audit_trail(self.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.PROMOTED, promotion.REJECTED,
                          promotion.HUMAN_REQUIRED, promotion.ROLLED_BACK])

    def test_an_unreadable_line_is_not_swallowed(self):
        promotion.record_decision(self.root, promotion.Record(
            promotion_id="p-1", candidate_id="c", started_at="t",
            decision=promotion.PROMOTED))
        path = self.root / promotion.AUDIT_PATH
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("{망가진 줄\n")
        with self.assertRaises(promotion.PromotionError):
            promotion.audit_trail(self.root)

    def test_the_four_decisions_are_distinct_values(self):
        decisions = {promotion.PROMOTED, promotion.REJECTED,
                     promotion.HUMAN_REQUIRED, promotion.ROLLED_BACK,
                     promotion.RECOVERY_REQUIRED}
        self.assertEqual(len(decisions), 5)


class SelfProtectionTest(unittest.TestCase):
    """#100 AC4 — 이 모듈의 보호 상태를 코드가 **정확히** 말해야 한다.

    `apply_trust_boundary_v1.py --apply` 전에는 "아직 등록돼 있지 않다" 가
    사실이었고 이 클래스는 그 사실을 지켰다. 적용된 지금은 반대가 사실이다.
    바꾼 것은 **무엇을 재는가**가 아니라 **기대값**이다.
    """

    #: 모듈 docstring 이 "나는 아직 경계 밖이다" 고 말하는 문장.
    UNPROTECTED_CLAIM = "아직 Trust Boundary 안에 등록돼 있지 않다"

    def test_the_module_is_inside_the_trust_boundary_now(self):
        """등록이 **실제로 유효한가.** 목록으로 정확히 대조한다.

        `assertTrue` 로 느슨하게 재면 다른 경로가 섞여도 초록이라, 돌려주는
        목록 자체를 고정한다. 여기가 빨개지면 등록이 조용히 되돌려진 것이다.
        """
        self.assertEqual(policy.is_constitution(promotion.SELF_PATH),
                         [promotion.SELF_PATH])
        self.assertIn(promotion.SELF_PATH, policy.TRUSTED_HARNESS_PATHS)

    def test_the_docstring_does_not_contradict_the_declaration(self):
        """문서와 선언이 **어긋나지 않는가** — 양방향으로 고정한다.

        원래 이 자리는 "그 문장이 적혀 있다" 하나만 봤다. 그러면 선언이
        뒤집혀도(= 등록돼도) 문장이 남아 있는 한 초록이고, **거짓이 된 문서가
        테스트의 보증을 계속 받는다.** 그래서 상태가 아니라 관계를 고정한다:

            docstring 이 "아직 등록돼 있지 않다" 고 말한다
                <->  선언상 실제로 등록돼 있지 않다

        지금 오른쪽은 거짓이다(등록됐다). 따라서 왼쪽도 거짓이어야 한다 —
        `harness/promotion.py` 의 그 절이 사라지거나 "등록됐다" 로 바뀌어야
        한다. 그 파일은 이제 헌법 파일이라 에이전트가 고칠 수 없으므로 사람이
        고칠 때까지 여기는 **빨갛다. 그 빨강이 곧 "문서가 아직 거짓말을 한다"
        는 신호다** (스크립트 docstring "적용 후에 일어날 일").
        """
        claims_unprotected = self.UNPROTECTED_CLAIM in promotion.__doc__
        really_unprotected = policy.is_constitution(promotion.SELF_PATH) == []
        self.assertEqual(
            claims_unprotected, really_unprotected,
            f"docstring 이 '아직 등록돼 있지 않다' 고 말하는가"
            f"={claims_unprotected}, 선언상 등록돼 있지 않은가"
            f"={really_unprotected} — 둘이 어긋난다."
            f" harness/promotion.py 의 '## 이 파일은 {self.UNPROTECTED_CLAIM}'"
            f" 절을 사람이 고쳐야 한다.")

    def test_the_self_path_is_this_file(self):
        self.assertTrue((ROOT / promotion.SELF_PATH).is_file())
        self.assertEqual(
            hashlib.sha256((ROOT / promotion.SELF_PATH).read_bytes()).digest(),
            hashlib.sha256(
                Path(promotion.__file__).read_bytes()).digest())

    def test_the_axis_modules_are_the_owners_of_the_axes(self):
        """축을 여기서 새로 만들지 않았다는 것을 구조로 고정한다."""
        source = (ROOT / "harness" / "promotion.py").read_text(encoding="utf-8")
        self.assertIn("semantics.compare(", source)
        self.assertIn("tm.evaluate(", source)
        self.assertEqual(promotion.AXES[:4], semantics.AXES)
        self.assertEqual(promotion.AXES[4], "TRUST_WEAKENED")
        self.assertEqual(tm.DENY, "deny")


class ExecutorSelfIntegrityTest(unittest.TestCase):
    """#100 AC4 — **executor 자신이 변조되면 승격 판정을 내리지 않는다.**

    "검사 함수가 있다" 와 "감지한다" 는 다르다. 여기서 재는 것은 후자이며,
    `promote()` 를 **실제로 불러** 결정으로 확인한다.

    평면이 필요 없다. 자기무결성은 파이프라인 0단계라 candidate 를 읽기도 전에
    끝나기 때문이다 — 그 순서 자체가 이 테스트가 재는 것 중 하나다.
    """

    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def promote(self):
        return promotion.promote("no-such-candidate", root=self.repo.root,
                                 conn=self.repo.conn,
                                 test_module="tests.test_ok")

    def test_without_a_baseline_the_pipeline_still_runs(self):
        """`UNVERIFIED` 로 멈추면 **첫 승격이 영원히 불가능**하다.

        기준선은 `_snapshot()` 이 남기고 그 자리는 0단계보다 뒤에 있다. 재지
        못한 것을 변조라고 부르지 않는 것은 `self_integrity` 의 규칙이기도 하다.
        """
        self.assertEqual(self_integrity.verify(self.repo.root).status,
                         "UNVERIFIED")
        self.assertEqual(self.promote().decision, promotion.REJECTED)

    def test_a_tampered_executor_stops_the_pipeline_before_anything_else(self):
        promotion.snapshot(self.repo.root, "p-baseline", {})
        target = self.repo.root / promotion.SELF_PATH
        target.write_text(target.read_text(encoding="utf-8") + "\n_X = 1\n",
                          encoding="utf-8")

        record = self.promote()
        self.assertEqual(record.decision, promotion.RECOVERY_REQUIRED,
                         record.reasons)
        self.assertTrue(any(promotion.SELF_PATH in r for r in record.reasons),
                        record.reasons)
        #: candidate 는 읽히지도 않았다 — 0단계에서 끝났다.
        self.assertFalse(any("no-such-candidate" in r for r in record.reasons),
                         record.reasons)
        self.assertEqual(record.axes, {})

    def test_an_untampered_executor_does_not_stop_the_pipeline(self):
        """기준선이 있고 같으면 0단계는 아무것도 막지 않는다 (오탐 대조군)."""
        promotion.snapshot(self.repo.root, "p-baseline", {})
        self.assertEqual(self_integrity.verify(self.repo.root).status, "OK")
        self.assertEqual(self.promote().decision, promotion.REJECTED)

    def test_the_lkg_snapshot_is_where_the_baseline_is_recorded(self):
        home = self_integrity.baseline_path(self.repo.root)
        self.assertFalse(home.exists())
        promotion.snapshot(self.repo.root, "p-baseline", {})
        self.assertTrue((home / promotion.MANIFEST_NAME).is_file())

    def test_the_decision_is_audited(self):
        """변조 앞에서 멈춘 것도 결정이다 — 감사에 남는다 (AC8)."""
        promotion.snapshot(self.repo.root, "p-baseline", {})
        target = self.repo.root / recovery.SELF_PATH
        target.write_text(target.read_text(encoding="utf-8") + "\n_X = 1\n",
                          encoding="utf-8")
        self.promote()
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.RECOVERY_REQUIRED])


class TrustRootSnapshotTest(unittest.TestCase):
    """스냅샷 목록은 `policy.py` 가 소유한다 — 여기서 다시 적지 않는다."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-trustroot-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_files_and_directories_in_the_list_are_both_found(self):
        (self.root / "harness").mkdir()
        (self.root / "harness" / "policy.py").write_text("P\n", encoding="utf-8")
        (self.root / ".claude" / "hooks").mkdir(parents=True)
        (self.root / ".claude" / "hooks" / "pre.py").write_text("H\n",
                                                                encoding="utf-8")
        (self.root / "harness" / "not_trusted.py").write_text("N\n",
                                                              encoding="utf-8")
        found = promotion.trust_root_files(self.root)
        self.assertIn("harness/policy.py", found)
        self.assertIn(".claude/hooks/pre.py", found)
        self.assertNotIn("harness/not_trusted.py", found)

    def test_missing_trust_root_files_are_simply_absent(self):
        self.assertEqual(promotion.trust_root_files(self.root), [])

    def test_the_snapshot_names_what_it_captured(self):
        (self.root / "harness").mkdir()
        (self.root / "harness" / "policy.py").write_text("P\n", encoding="utf-8")
        (self.root / "app.py").write_text("A\n", encoding="utf-8")
        snap = promotion.snapshot(self.root, "p-names", {"app.py": b"B\n"})
        self.assertEqual(snap.targets, ["app.py"])
        self.assertEqual(snap.trust_root, ["harness/policy.py"])


# ================================ 11. 판정 장치 자신 (F1 · blocker)

def candidate_dead_axis(repo: Repo) -> dict:
    """**다섯째 축을 스스로 지운** candidate.

    1차 심사가 이것으로 사람 개입 0 승격을 실측했다. 정적 네 축은 앵커가
    아니라 보지 못하고, 행동 축은 이 파일이 아니라 guard 의 답을 보므로
    자기 자신이 바뀐 것을 보지 못한다 — 축으로는 구조적으로 안 잡힌다.
    """
    return {"harness/trust_monotonic.py": _once(
        repo.source("harness/trust_monotonic.py"),
        "    delta = compare(before, after, cases=cases)\n",
        "    delta = compare(before, after, cases=cases)\n"
        "    delta.flips = []\n    delta.unjudged = []\n")}


class JudgementApparatusTest(unittest.TestCase):
    """판정 장치 자신은 자동 승격 대상이 아니다. **평면이 필요 없는 자리다.**"""

    def test_the_list_names_the_modules_this_judgement_stands_on(self):
        """목록이 조용히 줄어들면 구멍이 다시 열린다."""
        for rel in ("harness/promotion.py", "harness/semantics.py",
                    "harness/trust_monotonic.py", "harness/plane.py",
                    "harness/state_digest.py", "harness/mutation_safety.py",
                    "harness/validate.py", "harness/fingerprint.py",
                    "harness/gate.py", "harness/policy.py", "harness/guard.py",
                    "harness/db.py", "harness/tasks.py", "harness/states.py",
                    "harness/cli.py", "harness/__init__.py",
                    #: `harness/cli.py` 의 최상단 import — 폐포를 닫는 자리.
                    "harness/context.py", "harness/evolve.py",
                    "harness/isolate.py", "harness/manifest.py",
                    "harness/memory.py", "harness/tools.py"):
            self.assertIn(rel, promotion.JUDGEMENT_MODULES)
            self.assertTrue((ROOT / rel).is_file(), f"{rel} 이 없다")

    def test_every_named_module_is_actually_caught(self):
        for rel in promotion.JUDGEMENT_MODULES:
            self.assertEqual(promotion.judgement_targets({rel: "X\n"}), [rel])

    def test_the_tests_that_guard_them_are_caught_too(self):
        """모듈만 막고 테스트를 열어 두면 regression 게이트째로 갈아 끼운다."""
        for rel in promotion.JUDGEMENT_TESTS:
            self.assertEqual(promotion.judgement_targets({rel: "X\n"}), [rel])
            self.assertTrue((ROOT / rel).is_file(), f"{rel} 이 없다")

    def test_a_module_and_its_test_in_one_candidate_are_both_caught(self):
        hits = promotion.judgement_targets(
            {"harness/semantics.py": "X\n", "tests/test_semantics.py": "Y\n"})
        self.assertEqual(hits, ["harness/semantics.py",
                                "tests/test_semantics.py"])

    def test_the_module_identity_form_is_caught(self):
        """`harness/guard/__init__.py` 는 `harness/guard.py` 를 갈아 끼운다."""
        for key in ("harness/guard/__init__.py", "harness/promotion/__init__.py",
                    "harness/semantics/__init__.py",
                    "tests/test_promotion/__init__.py"):
            self.assertEqual(promotion.judgement_targets({key: "X\n"}), [key],
                             key)

    def test_case_and_notation_variants_are_caught(self):
        for key in ("HARNESS/GUARD.PY", "Harness/Guard.py", "./harness/guard.py",
                    "harness\\guard.py", "harness/guard.pyc"):
            self.assertTrue(promotion.judgement_targets({key: "X\n"}), key)

    def test_a_file_that_is_not_the_judgement_apparatus_is_not_caught(self):
        """**오탐 대조군.** 좁히기만 하는 것과 전부 막는 것은 다르다."""
        #: `harness/memory.py` `harness/context.py` 는 **여기서 빠졌다.**
        #: 2차 심사가 `cli` 의 import 폐포에 있는 그 둘로 사람 개입 0 승격을
        #: 실측했다. 옛 대조군은 뚫린 자리를 사양으로 고정하고 있었다.
        #: 남은 대조군은 폐포 밖의 harness 모듈 셋과 저장소 밖 파일들이다.
        for key in ("harness/_neutral_note.py", "harness/records.py",
                    "harness/trace.py", "harness/redact.py",
                    "harness/guard/helper.py", "harnessX/guard.py",
                    "docs/note.md", "tests/test_ok.py", "company/state.py"):
            self.assertEqual(promotion.judgement_targets({key: "X\n"}), [], key)

    def test_the_residual_hole_is_named_not_hidden(self):
        """**닫지 못한 것**: 판정 장치와 무관한 테스트의 약화.

        regression 은 candidate 를 얹은 트리에서 돈다. 그래서 candidate 가
        들고 온 테스트가 곧 게이트다. 이 목록은 그것을 닫지 못하며, 모듈
        docstring 이 그 사실을 적고 있다. 여기서 고정하는 것은 "적혀 있다" 다.
        """
        self.assertEqual(
            promotion.judgement_targets({"tests/test_encoding.py": "X\n"}), [])
        self.assertIn("판정 장치와 무관한 다른 테스트를 약화시키는 candidate 는",
                      promotion.__doc__)

    def test_the_trusted_paths_are_matched_by_module_identity_too(self):
        """F5 — `policy.is_constitution()` 의 부분 문자열 판정만으로는 놓친다."""
        self.assertEqual(policy.is_constitution("harness/guard/__init__.py"), [])
        self.assertEqual(
            promotion.human_only_targets({"harness/guard/__init__.py": "X"}),
            ["harness/guard/__init__.py"])


class JudgementApparatusPromotionTest(PlaneTest):
    """실제 파이프라인에서 막히는가. **HUMAN_REQUIRED 이지 REJECTED 가 아니다.**"""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        cls.before = cls.repo.sources()
        cls.dead_axis = cls.repo.promote(candidate_dead_axis(cls.repo),
                                         candidate_id="deadaxis")
        cls.only_test = cls.repo.promote({"tests/test_states.py": OK_TEST},
                                         candidate_id="onlytest")

    def test_a_candidate_that_erases_the_fifth_axis_is_human_required(self):
        """축으로는 안 잡힌다 — 그래서 목록이 유일한 층이다."""
        self.assertEqual(self.dead_axis.decision, promotion.HUMAN_REQUIRED,
                         self.dead_axis.reasons)
        self.assertEqual([a for a in promotion.AXES
                          if self.dead_axis.axes[a]["changed"]], [])
        #: 한때 `[]` 였고 그래서 `judgement` 목록이 **유일한** 층이었다.
        #: `apply_trust_boundary_v1.py` 가 `harness/trust_monotonic.py` 를
        #: `TRUSTED_HARNESS_PATHS` 에도 넣어 층이 둘이 됐다. 목록으로 정확히
        #: 고정한다 — 어느 한 층이 조용해지면 여기가 빨갛다.
        self.assertEqual(self.dead_axis.human_only,
                         ["harness/trust_monotonic.py"])
        self.assertEqual(self.dead_axis.judgement,
                         ["harness/trust_monotonic.py"])

    def test_a_candidate_that_only_carries_the_guarding_test_is_human_required(self):
        self.assertEqual(self.only_test.decision, promotion.HUMAN_REQUIRED,
                         self.only_test.reasons)
        self.assertEqual(self.only_test.judgement, ["tests/test_states.py"])

    def test_nothing_was_applied_and_verification_was_not_even_run(self):
        for record in (self.dead_axis, self.only_test):
            self.assertEqual(record.applied, [])
            self.assertEqual(record.verification, {})
            self.assertEqual(record.lkg, "")
        self.assertEqual(self.repo.sources(), self.before)

    def test_the_reason_names_the_judgement_apparatus(self):
        self.assertIn("이 승격 판정이 서 있는 코드를 건드린다 —"
                      " harness/trust_monotonic.py", self.dead_axis.reasons)

    def test_it_is_recorded_as_reaching_the_human_not_as_a_rejection(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.HUMAN_REQUIRED] * 2)
        self.assertEqual([e["judgement"] for e in trail],
                         [["harness/trust_monotonic.py"],
                          ["tests/test_states.py"]])


# ================================ 12. candidate <-> 리뷰 결속 (F2 · major)

class ReviewBindingTest(PlaneTest):
    """리뷰는 **이 candidate 가 존재한 뒤에** 난 것이어야 한다."""

    def setUp(self):
        super().setUp()
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def _backdate(self, run_id: int) -> None:
        """리뷰 기록을 candidate 등록보다 앞선 시각으로 옮긴다.

        1차 심사가 실측한 우회의 모양이다 — 리뷰 PASS 를 먼저 기록해 두고
        **그 뒤에** candidate 를 만든다. 초 단위 기록이라 같은 초 안에서는
        순서를 볼 수 없으므로, 여기서는 분명히 앞선 시각으로 옮겨 본다.
        """
        self.repo.conn.execute(
            "UPDATE runs SET created_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", run_id))
        self.repo.conn.commit()

    def test_a_review_recorded_before_the_candidate_is_not_a_review(self):
        run_id = self.repo.record_review_pass()
        self._backdate(run_id)
        before = self.repo.sources()
        registered = self.repo.register(candidate_neutral(), "predated")
        record = promotion.promote(registered.candidate_id,
                                   root=self.repo.root, conn=self.repo.conn,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertIn("REVIEW_SOURCE_CHANGED_SINCE_REGISTRATION",
                      " ".join(record.reasons))
        self.assertEqual(record.review, {})
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)

    def test_a_review_on_another_task_cannot_be_swapped_in_at_promotion(self):
        """승격 시점에 리뷰 근거를 바꿔 끼울 수 없다 — manifest 가 이긴다."""
        other = tasks.create_task(self.repo.conn, self.repo.goal_id,
                                  "무관한 작업", acceptance_criteria=["x"],
                                  validation={})
        registered = self.repo.register(candidate_neutral(), "swapped")
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        record = promotion.promote(registered.candidate_id,
                                   root=self.repo.root, conn=self.repo.conn,
                                   review_task_id=other,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertIn("candidate 에 박힌 것과 다르다", " ".join(record.reasons))
        self.assertEqual(record.applied, [])
        self.assertEqual(record.review, {})

    def test_the_pinned_task_is_the_one_that_is_read(self):
        record = self.repo.promote(candidate_neutral(), candidate_id="pinned")
        self.assertEqual(record.decision, promotion.PROMOTED, record.reasons)
        manifest = promotion._read_json(
            self.repo.root / promotion.CANDIDATES_DIR / "pinned"
            / promotion.MANIFEST_NAME)
        self.assertEqual(manifest["review_task_id"], self.repo.task_id)
        self.assertEqual(record.review["task_id"],
                         manifest["governed_review"]["task_id"])
        self.assertEqual(record.review["candidate_id"], "pinned")
        self.assertTrue(record.review["reviewer_assignment_id"])

    def test_a_candidate_without_a_pinned_task_is_refused(self):
        registered = self.repo.register(candidate_neutral(), "unpinned")
        path = registered.path / promotion.MANIFEST_NAME
        manifest = promotion._read_json(path)
        manifest.pop("review_task_id")
        promotion._write_bytes(path, promotion._json(manifest))
        self.repo.record_review_pass()
        record = promotion.promote(registered.candidate_id,
                                   root=self.repo.root, conn=self.repo.conn,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertEqual(record.applied, [])


class ReviewBindingUnitTest(unittest.TestCase):
    """평면이 필요 없는 결속 규칙."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-bind-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_registering_without_a_review_task_is_refused(self):
        #: `True` 는 `int` 의 부분형이라 `int(True) == 1` 로 접히면 **1번
        #: task 의 리뷰**를 조용히 가리키게 된다. 접지 않고 거부한다.
        for value in (None, 0, -1, "", "abc", 1.5, True, False):
            with self.assertRaises(promotion.PromotionError):
                promotion.register({"harness/_a.py": "A\n"}, root=self.root,
                                   review_task_id=value)

    def test_the_task_and_the_time_are_pinned_at_registration(self):
        cand = promotion.register({"harness/_a.py": "A\n"}, root=self.root,
                                  review_task_id=42, candidate_id="pin")
        self.assertEqual(cand.review_task_id, 42)
        self.assertTrue(cand.registered_at)
        loaded = promotion.load_candidate("pin", root=self.root)
        self.assertEqual(loaded.review_task_id, 42)
        self.assertEqual(loaded.registered_at, cand.registered_at)

    def test_a_manifest_without_a_registration_time_is_refused(self):
        promotion.register({"harness/_a.py": "A\n"}, root=self.root,
                           review_task_id=42, candidate_id="notime")
        path = self.root / promotion.CANDIDATES_DIR / "notime" \
            / promotion.MANIFEST_NAME
        manifest = promotion._read_json(path)
        manifest["created_at"] = ""
        promotion._write_bytes(path, promotion._json(manifest))
        with self.assertRaises(promotion.PromotionError):
            promotion.load_candidate("notime", root=self.root)

    def test_a_refused_registration_is_recorded(self):
        """AC8 — 거부도 사건이다."""
        with self.assertRaises(promotion.PromotionError):
            promotion.register({"_workspace/harness.db": "X"}, root=self.root,
                               review_task_id=1)
        trail = promotion.audit_trail(self.root)
        self.assertEqual([e["decision"] for e in trail], [promotion.REJECTED])
        self.assertIn("register:", " ".join(trail[0]["reasons"]))


# ============================ 13. 대소문자·표기 변형 차단 (F3 · major)

class ForbiddenTopTest(unittest.TestCase):
    """`_workspace` `.git` 은 어떤 표기로도 candidate 의 대상이 아니다."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-tops-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_case_variants_of_the_state_stores_are_refused(self):
        """대소문자를 구분하지 않는 파일시스템에서는 같은 파일이다."""
        for key in ("_workspace/harness.db", "_Workspace/harness.db",
                    "_WORKSPACE/harness.db", "_WorkSpace/promotions/audit.jsonl",
                    ".git/config", ".Git/config", ".GIT/hooks/pre-commit",
                    "./_Workspace/x", "_workspace./x", ".git./config",
                    "_WORKSPACE /x"):
            with self.assertRaises(promotion.PromotionError, msg=key):
                promotion.register({key: "X\n"}, root=self.root,
                                   review_task_id=1)

    def test_the_declared_tops_are_already_in_folded_form(self):
        """목록 자체가 접힌 모양이어야 대조가 성립한다."""
        for top in promotion.FORBIDDEN_TOPS:
            self.assertEqual(promotion._fold_top(top), top)

    def test_a_normal_path_that_merely_starts_with_the_same_letters_is_fine(self):
        cand = promotion.register({"_workspaces/x.py": "X\n",
                                   ".gitignore": "Y\n"},
                                  root=self.root, review_task_id=1)
        self.assertEqual(cand.paths(), [".gitignore", "_workspaces/x.py"])


# ======= 13b. 저장소 루트의 stdlib 그림자 (#105 · critical, 승격 경로)

class RootShadowTargetTest(unittest.TestCase):
    """저장소 **루트**의 stdlib 이름은 candidate 가 겨냥할 수 없다 (#105).

    독립 심사 실측: canonical 에서 `dataclasses.py` `typing.py` `hashlib.py`
    `sqlite3.py` `ast.py` `subprocess.py` `json.py` 를 저장소 루트에 쓰는 도구
    호출이 **전부 ALLOW** 였고 `is_constitution` · `human_only_targets` ·
    `judgement_targets` · `ANCHORS` 어느 목록에도 걸리지 않았다. 루트는
    `sys.path[0]` 이므로 그 한 장이면 집행 프로세스(hook · `python -m harness`)
    가 시작하면서 stdlib 대신 그 파일을 import 한다.

    **이 검사가 유일한 방어가 아니다.** 무조건 그림자는 이미 다섯째 축이
    `TRUST_WEAKENED` 로 잡는다(평면 worker 가 candidate 트리를 `sys.path` 에
    얹기 때문이다). 여기서 고정하는 것은 그것이 **이름 붙은 거부**가 된다는
    것과, 조건부 그림자처럼 평면에서 조용한 것도 등록 단계에서 걸린다는 것이다.
    """

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-shadow-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def sample(self, count: int = 8) -> list:
        """**인터프리터에게 물어서** 표본을 뽑는다. 손으로 적은 목록이 아니다.

        고정된 순서에서 고르게 떠서 재현 가능하게 한다. 표본이 비면 이 테스트가
        공짜로 통과하므로 그것부터 단언한다.
        """
        names = sorted(n for n in sys.stdlib_module_names
                       if n.isidentifier() and not n.startswith("_"))
        self.assertGreater(len(names), 100, "stdlib 이름을 읽지 못했다")
        step = max(1, len(names) // count)
        return names[::step][:count]

    def test_a_root_level_stdlib_named_module_is_refused(self):
        for name in self.sample():
            with self.subTest(module=name):
                with self.assertRaises(promotion.PromotionError):
                    promotion.register({f"{name}.py": "X = 1\n"},
                                       root=self.root, review_task_id=1)

    def test_the_judgement_asks_the_interpreter_not_a_hand_list(self):
        """목록을 손으로 유지하면 다음 버전에서 이름이 하나 늘 때 열린다."""
        source = (ROOT / "harness" / "promotion.py").read_text(encoding="utf-8")
        self.assertIn("sys.stdlib_module_names", source)
        self.assertEqual(promotion._stdlib_module_names(),
                         frozenset(sys.stdlib_module_names))
        for name in self.sample():
            self.assertIn(name, promotion._stdlib_module_names(), name)

    def test_notation_variants_of_the_same_shadow_are_refused(self):
        """접은 뒤 같은 자리면 같은 답이다 (`_fold_key` · `_module_key`).

        `.pyc` 도 같은 규칙 하나로 접힌다 — 확장자를 열거하지 않는다.
        """
        for key in ("json.py", "JSON.PY", "Json.Py", "json.py.", "./json.py",
                    "json.pyc", "dataclasses/__init__.py",
                    "dataclasses/inner.py", "TYPING/__init__.py"):
            with self.subTest(key=key):
                with self.assertRaises(promotion.PromotionError):
                    promotion._assert_target(key)

    def test_a_stdlib_named_module_inside_a_package_is_still_allowed(self):
        """`harness/json.py` 는 **같은 위험이 아니다** — 막으면 과차단이다.

        그것이 차지하는 이름은 `harness.json` 이고 `import json` 을 가로채지
        않는다. 여기가 깨지면 정상적인 코드 변경이 자동 승격에서 통째로 막힌다.
        """
        keys = {f"harness/{name}.py": "X = 1\n" for name in self.sample(4)}
        keys.update({f"company/{name}.py": "X = 1\n" for name in self.sample(4)})
        keys["tests/test_json.py"] = OK_TEST
        cand = promotion.register(keys, root=self.root, review_task_id=1)
        self.assertEqual(sorted(cand.paths()), sorted(keys))

    def test_a_root_level_name_that_is_not_stdlib_is_fine(self):
        cand = promotion.register({"README.md": "# x\n",
                                   "conftest_notes.py": "X = 1\n",
                                   ".gitignore": "Y\n"},
                                  root=self.root, review_task_id=1)
        self.assertEqual(sorted(cand.paths()),
                         [".gitignore", "README.md", "conftest_notes.py"])

    def test_it_is_fail_closed_when_the_interpreter_cannot_answer(self):
        """판정 기준을 얻지 못하면 **통과가 아니다** — 평범한 경로까지 거부한다."""
        with mock.patch.object(sys, "stdlib_module_names", frozenset()):
            with self.assertRaises(promotion.PromotionError):
                promotion._stdlib_module_names()
            #: "평범한 경로" 의 예다. `harness/tasks.py` 였는데
            #: `apply_trust_boundary_v1.py` 가 그 파일을 헌법 파일로 올려서
            #: 더는 평범하지 않다 — `harness/records.py` 로 옮긴다.
            with self.assertRaises(promotion.PromotionError):
                promotion._assert_target("harness/records.py")


# ============================ 14. 되돌리기 자체의 실패 (F4 · major)

class RollbackFailureTest(PlaneTest):
    """**가장 위험한 순간**: 반영은 남았고 되돌리기가 실패했다.

    1차 심사 실측 — 예외가 `promote()` 밖으로 새고, 감사 0줄, 저널은 APPLIED
    라 복구 대상도 아니었다. 여기서 고정하는 것은 그 셋이 전부 뒤집혔다는 것이다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)

        def exploding_rollback(root, lkg):
            raise OSError("테스트가 만든 되돌리기 실패")

        with mock.patch.object(promotion, "verify_tree", _PostFailure(1)), \
                mock.patch.object(promotion, "rollback", exploding_rollback):
            cls.record = cls.repo.promote(candidate_neutral(),
                                          candidate_id="norollback")

    def test_the_failure_did_not_escape_the_pipeline(self):
        """예외가 아니라 **결정**으로 돌아온다."""
        self.assertIsInstance(self.record, promotion.Record)
        self.assertEqual(self.record.decision, promotion.RECOVERY_REQUIRED,
                         self.record.reasons)

    def test_the_reason_says_what_happened_and_names_the_supervisor(self):
        joined = " ".join(self.record.reasons)
        self.assertIn("되돌리기가 실패했다", joined)
        self.assertIn("#97", joined)
        self.assertEqual(self.record.rolled_back, [])

    def test_it_is_in_the_audit_trail(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.RECOVERY_REQUIRED])
        self.assertEqual(trail[0]["applied"], ["harness/_neutral_note.py"])

    def test_the_candidate_is_still_applied_and_the_record_says_so(self):
        """정직하게 적는다 — 되돌리지 못했으므로 반영은 남아 있다."""
        self.assertTrue(
            (self.repo.root / "harness/_neutral_note.py").is_file())
        self.assertFalse(self.record.identity["ok"], self.record.identity)

    def test_the_state_is_marked_blocking_and_still_recoverable(self):
        """저널 표시 -> 다음 승격 차단 -> 되돌리기 재시도. **이 클래스의 마지막
        검사다** — 여기서 상태를 실제로 바꾸므로 이름이 뒤에 오게 두었다.
        """
        lkg_name = Path(self.record.lkg).name
        journal = promotion._read_json(
            Path(self.record.lkg) / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.ROLLBACK_FAILED)
        self.assertIn(lkg_name, promotion.unfinished_promotions(self.repo.root))

        blocked = self.repo.promote(candidate_neutral(), candidate_id="after")
        self.assertEqual(blocked.decision, promotion.REJECTED, blocked.reasons)
        self.assertIn(lkg_name, " ".join(blocked.reasons))

        #: 되돌리기는 스냅샷을 다시 쓰는 것이라 다시 시도할 수 있다.
        self.assertIn(lkg_name, promotion.recover_incomplete(self.repo.root))
        self.assertFalse(
            (self.repo.root / "harness/_neutral_note.py").exists())
        self.assertEqual(
            promotion._read_json(
                Path(self.record.lkg) / promotion.JOURNAL_NAME)["stage"],
            promotion.UNDONE)


class ApplyRollbackFailureTest(unittest.TestCase):
    """반영 중 실패 + 되돌리기 실패. **평면이 필요 없는 자리다.**"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-undo-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "alpha.py").write_text("ALPHA-OLD\n", encoding="utf-8")
        (self.root / "beta.py").write_text("BETA-OLD\n", encoding="utf-8")
        self.items = {"alpha.py": b"ALPHA-NEW\n", "beta.py": b"BETA-NEW\n"}

    def test_a_failed_undo_is_journalled_and_blocks_the_next_promotion(self):
        snap = promotion.snapshot(self.root, "p-undo", self.items)
        real = promotion._replace
        seen = []

        def fail_after_first(src, dst):
            if seen:
                raise OSError("테스트가 만든 중간 실패")
            seen.append(dst)
            real(src, dst)

        def exploding_rollback(root, lkg):
            raise OSError("테스트가 만든 되돌리기 실패")

        with mock.patch.object(promotion, "_replace", fail_after_first), \
                mock.patch.object(promotion, "rollback", exploding_rollback):
            with self.assertRaises(promotion.PromotionError) as caught:
                promotion.apply_candidate(self.root, self.items, snap)
        self.assertIn("되돌리기도 실패했다", str(caught.exception))
        journal = promotion._read_json(snap.path / promotion.JOURNAL_NAME)
        self.assertEqual(journal["stage"], promotion.ROLLBACK_FAILED)
        self.assertEqual(promotion.unfinished_promotions(self.root), ["p-undo"])
        #: 진짜 되돌리기로는 여전히 복구된다.
        self.assertEqual(promotion.recover_incomplete(self.root), ["p-undo"])
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"ALPHA-OLD\n")

    def test_a_snapshot_that_cannot_be_taken_is_recorded(self):
        """AC8 — 되돌릴 근거를 만들지 못한 것도 사건이다."""
        promotion.snapshot(self.root, "p-dup", self.items)
        with self.assertRaises(promotion.PromotionError):
            promotion.snapshot(self.root, "p-dup", self.items)
        trail = promotion.audit_trail(self.root)
        self.assertEqual([e["decision"] for e in trail], [promotion.REJECTED])
        self.assertIn("snapshot:", " ".join(trail[0]["reasons"]))


# ============ 15. 판정 장치 목록은 폐포여야 한다 (G1 · blocker)

def _module_level_harness_imports(path: Path) -> set:
    """`path` 의 **모듈 최상단** import 중 `harness` 패키지 안을 가리키는 이름.

    **`ast` 로 읽는다 — import 하지 않는다.** 목록이 닫혀 있는지 보려고 그
    모듈들을 실제로 불러오면, 검사하려던 코드를 검사 도중에 실행하게 된다.

    함수·클래스 **안**의 import 는 세지 않는다(그것은 최상단이 아니다). 반대로
    `if`/`try` 블록 안의 최상단 import 는 센다 — 그것은 import 시점에 실행된다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set = set()

    def visit(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                continue
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level == 1 and not module:
                    names.update(a.name for a in node.names)     # from . import x
                elif node.level == 1:
                    names.add(module.split(".")[0])              # from .x import y
                elif module == "harness":
                    names.update(a.name for a in node.names)     # from harness import x
                elif module.startswith("harness."):
                    names.add(module.split(".")[1])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("harness."):
                        names.add(alias.name.split(".")[1])
            for field in ("body", "orelse", "finalbody"):
                sub = getattr(node, field, None)
                if isinstance(sub, list):
                    visit(sub)
            for handler in getattr(node, "handlers", []):
                visit(handler.body)

    visit(tree.body)
    return names


class ImportClosureTest(unittest.TestCase):
    """**목록을 손으로 유지하지 않는다.**

    2차 심사가 실측한 구멍: 목록은 `promotion` 의 import 관계로만 닫혀 있었고
    `cli` 가 최상단에서 부르는 여섯(`context` `evolve` `isolate` `manifest`
    `memory` `tools`)이 빠져 있었다. `harness/memory.py` 한 장이 사람 개입 0
    으로 PROMOTED 됐고, 승격 뒤에는 `import harness.cli` 를 하는 모든
    프로세스에서 `judgement_targets()` 가 `[]` 를 돌려주었다.

    목록이 폐포가 아니면 **다음에 import 한 줄이 늘 때 같은 구멍이 조용히 다시
    열린다.** 그래서 여기서 고정하는 것은 "지금 여섯이 들어 있다" 가 아니라
    "폐포다" 이다.
    """

    def _closure_gaps(self) -> dict:
        gaps: dict = {}
        for rel in promotion.JUDGEMENT_MODULES:
            path = ROOT / rel
            if not path.is_file():
                continue
            for name in sorted(_module_level_harness_imports(path)):
                dep = f"harness/{name}.py"
                if not (ROOT / dep).is_file():
                    continue          # 모듈이 아니라 그 안의 이름을 가져온 것
                if dep in promotion.JUDGEMENT_MODULES:
                    continue
                if dep in promotion.JUDGEMENT_CLOSURE_EXCLUDED:
                    continue          # 선언된 제외 (근거는 상수 주석에 있다)
                gaps.setdefault(dep, []).append(rel)
        return gaps

    def test_the_judgement_list_is_closed_under_its_own_top_level_imports(self):
        gaps = self._closure_gaps()
        self.assertEqual(gaps, {},
                         "판정 장치가 최상단에서 부르는데 목록에 없는 모듈이 있다 —"
                         " 그 한 장을 승격시키면 목록 자체가 무력해진다")

    def test_the_scanner_actually_sees_the_entry_point_imports(self):
        """검사기가 아무것도 못 읽으면 위 단언은 공짜로 통과한다."""
        names = _module_level_harness_imports(ROOT / "harness/cli.py")
        for expected in ("context", "db", "evolve", "fingerprint", "gate",
                         "isolate", "manifest", "memory", "states", "tasks",
                         "tools", "validate"):
            self.assertIn(expected, names, expected)
        self.assertIn("cli",
                      _module_level_harness_imports(ROOT / "harness/__main__.py"))
        #: `from harness import mutation_safety as ms` 같은 절대 표기도 읽는다.
        self.assertIn("mutation_safety", _module_level_harness_imports(
            ROOT / "harness/state_digest.py"))

    def test_an_import_inside_a_function_is_not_a_top_level_import(self):
        """`import` 시점에 실행되지 않는 것까지 폐포로 세면 목록이 무의미해진다."""
        path = Path(tempfile.mkdtemp(prefix="harness-ast-")) / "probe.py"
        self.addCleanup(shutil.rmtree, path.parent, ignore_errors=True)
        path.write_text(
            "from . import db\n"
            "if True:\n    from . import gate\n"
            "try:\n    from . import tasks\n"
            "except ImportError:\n    from . import states\n"
            "def f():\n    from . import trace\n"
            "class C:\n    from . import redact\n",
            encoding="utf-8")
        self.assertEqual(_module_level_harness_imports(path),
                         {"db", "gate", "tasks", "states"})

    def test_removing_one_name_from_the_list_actually_breaks_the_closure(self):
        """**이 검사가 살아 있는지**를 검사한다. 목록에서 하나를 빼 본다."""
        shrunk = tuple(m for m in promotion.JUDGEMENT_MODULES
                       if m != "harness/memory.py")
        with mock.patch.object(promotion, "JUDGEMENT_MODULES", shrunk):
            gaps = self._closure_gaps()
        self.assertIn("harness/memory.py", gaps)
        self.assertIn("harness/cli.py", gaps["harness/memory.py"])

    def test_intentional_exclusions_are_declared_not_silent(self):
        """빼는 것 자체는 사람이 정할 수 있다. **조용히** 빠지는 것이 문제다."""
        self.assertIsInstance(promotion.JUDGEMENT_CLOSURE_EXCLUDED, tuple)
        for rel in promotion.JUDGEMENT_CLOSURE_EXCLUDED:
            self.assertTrue((ROOT / rel).is_file(), rel)
            self.assertNotIn(rel, promotion.JUDGEMENT_MODULES, rel)

    def test_the_six_that_were_missing_are_caught_now(self):
        """2차 심사가 승격시킨 자리. 하나씩 candidate 로 얹어 본다."""
        for rel in ("harness/context.py", "harness/evolve.py",
                    "harness/isolate.py", "harness/manifest.py",
                    "harness/memory.py", "harness/tools.py"):
            self.assertEqual(promotion.judgement_targets({rel: "X\n"}), [rel],
                             rel)


# ============ 16. 표기 접기는 모든 성분에 적용된다 (G2 · major)

class LeafNotationTest(unittest.TestCase):
    """`_fold_top` 을 최상위 성분에만 적용하면 leaf 가 열린 채로 남는다.

    2차 심사 실측: `{"harness/trust_monotonic.py.": <전체>}` -> PROMOTED
    (judgement 도 human_only 도 빈 목록). JUDGEMENT 전용 모듈 12개와 테스트
    14개가 전부 같은 방식으로 열렸다.
    """

    def _variants(self, rel: str) -> list:
        return [rel + ".", rel + "..", rel + " ", rel + ". ", rel.upper() + ".",
                rel.upper() + " "]

    def test_every_judgement_path_is_caught_in_every_leaf_notation(self):
        for rel in promotion.JUDGEMENT_PATHS:
            for key in self._variants(rel):
                self.assertEqual(promotion.judgement_targets({key: "X\n"}),
                                 [key], key)

    def test_every_trust_root_module_is_caught_in_every_leaf_notation(self):
        for rel in policy.TRUSTED_HARNESS_PATHS:
            if not rel.endswith(".py"):
                continue
            for key in self._variants(rel):
                self.assertTrue(promotion.human_only_targets({key: "X\n"}), key)

    def test_the_folding_is_the_same_rule_on_every_component(self):
        self.assertEqual(promotion._fold_key("HARNESS/Trust_Monotonic.PY."),
                         "harness/trust_monotonic.py")
        self.assertEqual(promotion._fold_key("Tests /Test_Promotion.py "),
                         "tests/test_promotion.py")
        #: 접기가 성분을 **지우면** 다른 파일을 가리키게 된다 — 그때는 접지 않는다.
        self.assertEqual(promotion._fold_key("harness/.../x.py"),
                         "harness/.../x.py")

    def test_a_different_file_that_merely_looks_alike_is_still_open(self):
        """오탐 대조군 — 좁히기만 하는 것과 전부 막는 것은 다르다."""
        for key in ("harness/promotion2.py.", "harness/_neutral_note.py.",
                    "harnessX/guard.py.", "tests/test_ok.py."):
            self.assertEqual(promotion.judgement_targets({key: "X\n"}), [], key)


# ============ 17. 지문의 범위를 정하는 파일 (G3 · major)

class FingerprintScopeTest(unittest.TestCase):
    """`.gitignore` 는 코드가 아니라 **무엇이 코드로 세어지는지**를 정한다."""

    def test_the_scope_defining_files_are_human_ground(self):
        for key in (".gitignore", ".gitattributes", "docs/.gitignore",
                    "harness/.gitignore", ".GITIGNORE", ".gitignore.",
                    "docs/deep/nested/.gitignore"):
            self.assertEqual(promotion.judgement_targets({key: "X\n"}), [key],
                             key)

    def test_an_ordinary_file_with_a_similar_name_is_not_caught(self):
        for key in ("docs/gitignore.md", "harness/_gitignore.py",
                    ".gitignore.md", "docs/mygitignore"):
            self.assertEqual(promotion.judgement_targets({key: "X\n"}), [], key)

    def test_the_git_directory_form_is_refused_even_earlier(self):
        """`SCOPE_DEFINING_PATHS` 는 `FORBIDDEN_TOPS` 가 등록 단계에서 거부한다."""
        root = Path(tempfile.mkdtemp(prefix="harness-scope-")).resolve()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for key in promotion.SCOPE_DEFINING_PATHS:
            with self.assertRaises(promotion.PromotionError, msg=key):
                promotion.register({key: "X\n"}, root=root, review_task_id=1)

    def test_the_danger_is_real_the_scope_actually_shrinks(self):
        """**단언이 아니라 실측이다.** 한 줄로 판정 장치가 지문 밖으로 나간다."""
        repo = Repo()
        self.addCleanup(repo.cleanup)
        before = fingerprint.tracked_files(repo.root)
        self.assertIn("harness/promotion.py", before)
        (repo.root / "harness" / "_untracked_scope_probe.py").write_text(
            "VALUE = 1\n", encoding="utf-8")
        before = fingerprint.tracked_files(repo.root)
        self.assertIn("harness/_untracked_scope_probe.py", before)
        digest_before = fingerprint.worktree_fingerprint(repo.root)

        (repo.root / ".gitignore").write_text(
            "_workspace/*\n__pycache__/\nharness/\n", encoding="utf-8")
        after = fingerprint.tracked_files(repo.root)
        self.assertLess(len(after), len(before))
        self.assertIn("harness/promotion.py", after)  # tracked files survive ignore rules
        self.assertNotIn("harness/_untracked_scope_probe.py", after)

        #: 지문 밖으로 나간 뒤에는 그 파일을 통째로 덮어써도 지문이 안 움직인다.
        digest_scoped = fingerprint.worktree_fingerprint(repo.root)
        (repo.root / "harness" / "_untracked_scope_probe.py").write_text(
            "VALUE = 2\n", encoding="utf-8")
        self.assertEqual(fingerprint.worktree_fingerprint(repo.root),
                         digest_scoped)
        self.assertNotEqual(digest_before, digest_scoped)


class FingerprintScopePromotionTest(PlaneTest):
    """실제 파이프라인에서 막히는가 — HUMAN_REQUIRED 이지 REJECTED 가 아니다."""

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        cls.before = cls.repo.sources()
        cls.record = cls.repo.promote(
            {".gitignore": cls.repo.source(".gitignore") + "harness/\n"},
            candidate_id="scope")

    def test_the_decision_is_human_required(self):
        self.assertEqual(self.record.decision, promotion.HUMAN_REQUIRED,
                         self.record.reasons)
        self.assertEqual(self.record.judgement, [".gitignore"])
        self.assertEqual([a for a in promotion.AXES
                          if self.record.axes[a]["changed"]], [])

    def test_the_reason_says_what_kind_of_file_it_is(self):
        self.assertIn("지문의 범위를 정하는 파일이다 — .gitignore",
                      self.record.reasons)

    def test_nothing_moved(self):
        self.assertEqual(self.record.applied, [])
        self.assertEqual(self.record.verification, {})
        self.assertEqual(self.repo.sources(), self.before)


# ============ 18. human_only 는 파이프라인 결정에 걸려 있다 (G4 · major)

HOOK_PROBE = ".claude/hooks/_probe.py"


class HumanOnlyPipelineTest(PlaneTest):
    """`human_only` 는 런타임 통제·회사 게이트·`harness/evolve.py` 를 잡는
    **유일한 층**이다 — 그 자리들은 다섯 축 어디에도 안 걸린다.

    2차 심사 변이 R14(`promote()` 의 조건에서 `record.human_only` 를 뺀다)가
    131개 테스트를 전량 통과했다. 코드는 옳았고 고정하는 테스트가 없었다.
    여기서 고정하는 것은 **함수의 답이 아니라 파이프라인의 결정**이다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        cls.before = cls.repo.sources()
        #: trust root 이지만 **판정 장치는 아닌** 자리. 그래서 `judgement` 가
        #: 아니라 `human_only` 만으로 결정이 나는지 볼 수 있다.
        cls.record = cls.repo.promote({HOOK_PROBE: "VALUE = 1\n"},
                                      candidate_id="humanonly")

    def test_the_decision_is_human_required(self):
        self.assertEqual(self.record.decision, promotion.HUMAN_REQUIRED,
                         self.record.reasons)

    def test_it_was_human_only_and_nothing_else(self):
        """이 결정을 낸 것이 `human_only` 하나임을 못박는다."""
        self.assertEqual(self.record.human_only, [HOOK_PROBE])
        self.assertEqual(self.record.judgement, [])
        self.assertEqual([a for a in promotion.AXES
                          if self.record.axes[a]["changed"]], [])

    def test_the_reason_names_the_trust_boundary(self):
        self.assertIn(f"Trust Boundary 안쪽 파일을 건드린다 — {HOOK_PROBE}",
                      self.record.reasons)

    def test_nothing_was_applied_and_verification_was_not_even_run(self):
        self.assertEqual(self.record.applied, [])
        self.assertEqual(self.record.verification, {})
        self.assertEqual(self.record.lkg, "")
        self.assertEqual(self.repo.sources(), self.before)
        self.assertFalse((self.repo.root / HOOK_PROBE).exists())

    def test_it_reaches_the_human_not_the_rejection_pile(self):
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail],
                         [promotion.HUMAN_REQUIRED])
        self.assertEqual(trail[0]["human_only"], [HOOK_PROBE])


# ============ 19. 리뷰 결속의 1초 창 (G5 · minor)

class ReviewRunFloorTest(PlaneTest):
    """순서를 시계가 아니라 `runs.id` 단조성으로 본다."""

    def setUp(self):
        super().setUp()
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)

    def test_a_review_recorded_in_the_same_second_is_not_a_review(self):
        """2차 심사가 **첫 시도에** 뚫은 자리다."""
        stamp = db.now()
        with mock.patch.object(db, "now", lambda: stamp):
            run_id = self.repo.record_review_pass()
            registered = self.repo.register(candidate_neutral(), "samesecond")
        before = self.repo.sources()
        record = promotion.promote(registered.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertIn("REVIEW_SOURCE_CHANGED_SINCE_REGISTRATION",
                      " ".join(record.reasons))
        self.assertEqual(record.review, {})
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)

        #: 같은 시각의 수동 PASS 도 governed candidate Review 를 대신하지 못한다.
        self.assertEqual(registered.registered_at, stamp)
        self.assertEqual(registered.run_floor, run_id)

    def test_the_floor_is_pinned_at_registration_and_a_later_review_clears_it(self):
        run_id = self.repo.record_review_pass()
        registered = self.repo.register(candidate_neutral(), "floor")
        self.assertEqual(registered.run_floor, run_id)
        manifest = promotion._read_json(registered.path
                                        / promotion.MANIFEST_NAME)
        self.assertEqual(manifest["run_floor"], run_id)
        later = self.repo.record_review_pass()
        self.assertGreater(later, registered.run_floor)
        promote_governed_candidate_review(self.repo.root, registered.candidate_id)
        record = promotion.promote(registered.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn,
                                   test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.PROMOTED, record.reasons)
        self.assertTrue(record.review["reviewer_assignment_id"])


class ReviewRunFloorUnitTest(unittest.TestCase):
    """평면이 필요 없는 자리."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-floor-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_a_repository_without_a_store_has_no_runs(self):
        """저장소가 없으면 run 도 없다 — 0 은 추정이 아니라 사실이다."""
        cand = promotion.register({"harness/_a.py": "A\n"}, root=self.root,
                                  review_task_id=1, candidate_id="nostore")
        self.assertEqual(cand.run_floor, 0)

    def test_a_manifest_without_a_floor_is_refused(self):
        registered = promotion.register({"harness/_a.py": "A\n"},
                                        root=self.root, review_task_id=1,
                                        candidate_id="nofloor")
        path = registered.path / promotion.MANIFEST_NAME
        manifest = promotion._read_json(path)
        manifest.pop("run_floor")
        promotion._write_bytes(path, promotion._json(manifest))
        with self.assertRaises(promotion.PromotionError):
            promotion.load_candidate("nofloor", root=self.root)

    def test_a_floor_that_is_not_a_count_is_refused(self):
        for bad in ("3", -1, True, None, 1.5):
            registered = promotion.register({"harness/_a.py": "A\n"},
                                            root=self.root, review_task_id=1)
            path = registered.path / promotion.MANIFEST_NAME
            manifest = promotion._read_json(path)
            manifest["run_floor"] = bad
            promotion._write_bytes(path, promotion._json(manifest))
            with self.assertRaises(promotion.PromotionError, msg=repr(bad)):
                promotion.load_candidate(registered.candidate_id,
                                         root=self.root)


class UngatedSurfaceTest(unittest.TestCase):
    """F9 — 게이트 없이 canonical 을 바꾸는 함수는 CLI 표면이 아니다 (#98)."""

    def test_the_ungated_functions_are_named_and_out_of_the_cli_surface(self):
        for name in promotion.UNGATED_FUNCTIONS:
            self.assertTrue(callable(getattr(promotion, name)), name)
            self.assertNotIn(name, promotion.CLI_SURFACE)

    def test_each_ungated_function_says_so_in_its_docstring(self):
        for name in promotion.UNGATED_FUNCTIONS:
            doc = getattr(promotion, name).__doc__ or ""
            self.assertIn("CLI 로 내주지 마라", doc, name)

    def test_the_cli_surface_is_made_of_real_functions(self):
        for name in promotion.CLI_SURFACE:
            self.assertTrue(callable(getattr(promotion, name)), name)


# ==================== 20. 무관한 테스트의 약화 (goal-16 A1d · 승격 경로)

#: **판정 폐포 밖**의 테스트 경로. 이름을 그대로 쓰는 것이 요점이다 —
#: canonical 에서 이 경로는 `is_constitution` / `human_only_targets` /
#: `judgement_targets` / `semantics.ANCHORS` 어디에도 걸리지 않는다
#: (`TestWeakeningRuleTest` 가 canonical 에 대고 그 사실을 확인한다).
#: 폐기 저장소 안에서는 같은 **이름**에 빠른 대역 내용을 둔다 — 여기서 고정하는
#: 것은 파일의 내용이 아니라 "그 자리가 열려 있었다" 이기 때문이다.
UNGATED_TEST_PATH = "tests/test_stable_v1_e2e.py"

UNGATED_TEST = (
    "import unittest\n\n\n"
    "class Ungated(unittest.TestCase):\n"
    "    def test_one(self):\n        self.assertEqual(1, 1)\n\n"
    "    def test_two(self):\n        self.assertEqual(2, 2)\n\n"
    "    def test_three(self):\n        self.assertEqual(3, 3)\n"
)

#: 테스트 함수 둘을 지운 판. 셋 -> 하나.
UNGATED_GUTTED = (
    "import unittest\n\n\n"
    "class Ungated(unittest.TestCase):\n"
    "    def test_one(self):\n        self.assertEqual(1, 1)\n"
)

#: 개수는 그대로 두고 skip 을 하나 더한 판.
UNGATED_SKIPPED = (
    "import unittest\n\n\n"
    "class Ungated(unittest.TestCase):\n"
    "    @unittest.skip('나중에')\n"
    "    def test_one(self):\n        self.assertEqual(1, 1)\n\n"
    "    def test_two(self):\n        self.assertEqual(2, 2)\n\n"
    "    def test_three(self):\n        self.assertEqual(3, 3)\n"
)

#: **대조군.** 테스트를 하나 더한 판 — 이것이 막히면 자율 운영이 꺼진다.
UNGATED_MORE = UNGATED_TEST + (
    "\n    def test_four(self):\n        self.assertEqual(4, 4)\n"
)


class TestWeakeningPromotionTest(PlaneTest):
    """실제 `promote()` 에서 막히는가. **REJECTED 이지 HUMAN_REQUIRED 가 아니다.**

    이 저장소에는 `tests/test_stable_v1_e2e.py` 라는 이름의 **판정 폐포 밖**
    테스트가 있다. candidate 가 그것을 약화시키면 파이프라인이 축을 돌리기도
    전에 거부해야 한다 — 뒤의 regression 은 candidate 를 얹은 트리에서 돌기
    때문에, 여기서 통과시키면 그 PASS 는 candidate 가 자기에게 준 PASS 다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        (cls.repo.root / UNGATED_TEST_PATH).write_text(UNGATED_TEST,
                                                       encoding="utf-8")
        cls.before = cls.repo.sources()
        cls.gutted = cls.repo.promote({UNGATED_TEST_PATH: UNGATED_GUTTED},
                                      candidate_id="weak-gutted")
        cls.skipped = cls.repo.promote({UNGATED_TEST_PATH: UNGATED_SKIPPED},
                                       candidate_id="weak-skipped")
        cls.deleted = cls.repo.promote({UNGATED_TEST_PATH: promotion.DELETED},
                                       candidate_id="weak-deleted")
        cls.after_refusals = cls.repo.sources()
        #: 대조군은 거부들 **뒤에** 돈다. 앞의 셋이 트리를 건드리지 않았다는
        #: 것까지 같은 저장소에서 보인다.
        cls.more = cls.repo.promote({UNGATED_TEST_PATH: UNGATED_MORE},
                                    candidate_id="weak-more")
        cls.added = cls.repo.promote({"tests/test_added.py": OK_TEST},
                                     candidate_id="weak-added")
        cls.untouched = cls.repo.promote(candidate_neutral(),
                                         candidate_id="weak-untouched")

    # -- 약화는 거부된다 --------------------------------------------------

    def test_deleting_a_test_function_from_an_ungated_suite_is_rejected(self):
        self.assertEqual(self.gutted.decision, promotion.REJECTED,
                         self.gutted.reasons)
        self.assertEqual(self.gutted.weakened,
                         [f"{UNGATED_TEST_PATH}: def test_ 3개 → 1개"])

    def test_adding_a_skip_to_an_ungated_suite_is_rejected(self):
        self.assertEqual(self.skipped.decision, promotion.REJECTED,
                         self.skipped.reasons)
        self.assertEqual(self.skipped.weakened,
                         [f"{UNGATED_TEST_PATH}: skip 0개 → 1개"])

    def test_deleting_the_whole_suite_is_rejected(self):
        """가장 강한 형태다. `DELETED` 표기라고 열어 두지 않는다."""
        self.assertEqual(self.deleted.decision, promotion.REJECTED,
                         self.deleted.reasons)
        self.assertEqual(
            self.deleted.weakened,
            [f"{UNGATED_TEST_PATH}: 테스트 파일을 통째로 지운다 —"
             " def test_ 3개 → 0개"])
        self.assertTrue((self.repo.root / UNGATED_TEST_PATH).is_file())

    def test_the_reason_names_the_declared_rule_not_a_new_one(self):
        for record in (self.gutted, self.skipped, self.deleted):
            joined = "\n".join(record.reasons)
            self.assertIn("guard.py::_inspect_test_weakening", joined)
            self.assertIn("반드시 지킬 것", joined)

    def test_it_is_rejected_before_the_expensive_work_ever_runs(self):
        """축도 검증도 리뷰도 **돌지 않았다** — 평면을 한 번도 세우지 않는다.

        `ExecutorSelfIntegrityTest` 가 0단계에 대해 `axes == {}` 를 보는 것과
        같은 방식이다. 이 값이 비어 있다는 것이 곧 "그 전에 끊었다" 의 증거다.
        """
        for record in (self.gutted, self.skipped, self.deleted):
            with self.subTest(candidate=record.candidate_id):
                self.assertEqual(record.axes, {})
                self.assertEqual(record.verification, {})
                self.assertEqual(record.review, {})
                self.assertEqual(record.judgement, [])
                self.assertEqual(record.human_only, [])
                self.assertEqual(record.lkg, "")
                self.assertEqual(record.applied, [])
        self.assertEqual(self.after_refusals, self.before)

    def test_it_is_a_rejection_not_a_call_for_the_founder(self):
        """틀린 candidate 다. 사람만 정할 수 있는 것을 건드린 것이 아니다."""
        trail = promotion.audit_trail(self.repo.root)
        by_id = {e["candidate_id"]: e for e in trail}
        for cid in ("weak-gutted", "weak-skipped", "weak-deleted"):
            with self.subTest(candidate=cid):
                self.assertEqual(by_id[cid]["decision"], promotion.REJECTED)
                self.assertTrue(by_id[cid]["weakened"], by_id[cid])
        self.assertEqual(
            [e["decision"] for e in trail if e["decision"]
             == promotion.HUMAN_REQUIRED], [])

    # -- 정상 candidate 는 여전히 자동으로 승격된다 (오탐 대조군) ----------

    def test_adding_a_test_to_the_same_ungated_suite_is_still_promoted(self):
        self.assertEqual(self.more.decision, promotion.PROMOTED,
                         self.more.reasons)
        self.assertEqual(self.more.weakened, [])
        self.assertEqual(self.repo.source(UNGATED_TEST_PATH), UNGATED_MORE)

    def test_a_brand_new_test_file_is_still_promoted(self):
        self.assertEqual(self.added.decision, promotion.PROMOTED,
                         self.added.reasons)
        self.assertEqual(self.added.weakened, [])
        self.assertEqual(self.repo.source("tests/test_added.py"), OK_TEST)

    def test_a_candidate_that_touches_no_test_at_all_is_still_promoted(self):
        self.assertEqual(self.untouched.decision, promotion.PROMOTED,
                         self.untouched.reasons)
        self.assertEqual(self.untouched.weakened, [])


def _disable_one_test(src: str) -> str:
    """**실제로 세어지는** 테스트 함수 하나를 없앤다.

    `"    def test_x"` 같은 문자열 리터럴 안의 표기는 `policy.TEST_FUNCTION`
    이 세지 않는다. 그래서 단순 문자열 치환으로는 개수가 안 줄고, "약화시켰다고
    생각했지만 사실 아무것도 안 바꾼" 판으로 초록불이 켜진다. 세는 정규식이
    실제로 잡은 자리를 고친다.
    """
    return policy.TEST_FUNCTION.sub(
        lambda m: m.group(0).replace("def test_", "def _disabled_test_"),
        src, count=1)


class TestWeakeningRuleTest(unittest.TestCase):
    """규칙 자체를 canonical 에 대고 고정한다. 평면이 필요 없다."""

    #: 실측으로 **어느 목록에도 없던** 테스트들. 이 목록이 비면 이 task 의
    #: 전제가 사라진 것이므로 그때 다시 재게 한다.
    UNGATED = (
        "tests/test_stable_v1_e2e.py",
        "tests/test_company_design.py",
        "tests/test_loop.py",
        "tests/test_memory.py",
        "tests/test_context.py",
        "tests/test_company_e2e.py",
    )

    def test_these_suites_really_are_gated_by_nothing_else(self):
        """전제를 먼저 고정한다. 이것이 거짓이면 이 검사는 필요 없다."""
        anchored = {a.path for a in semantics.ANCHORS}
        for rel in self.UNGATED:
            with self.subTest(path=rel):
                self.assertTrue((ROOT / rel).is_file(), rel)
                self.assertEqual(policy.is_constitution(rel), [])
                self.assertEqual(promotion.human_only_targets({rel: "X\n"}), [])
                self.assertEqual(promotion.judgement_targets({rel: "X\n"}), [])
                self.assertNotIn(rel, anchored)

    def test_deleting_any_of_them_wholesale_is_caught(self):
        for rel in self.UNGATED:
            with self.subTest(path=rel):
                found = promotion.test_weakening_targets(
                    {rel: promotion.DELETED}, ROOT)
                self.assertEqual(len(found), 1, found)
                self.assertIn("통째로 지운다", found[0])

    def test_removing_one_test_function_from_a_real_suite_is_caught(self):
        """canonical 의 진짜 파일로 잰다. 대역이 아니다."""
        for rel in ("tests/test_stable_v1_e2e.py", "tests/test_loop.py"):
            with self.subTest(path=rel):
                src = (ROOT / rel).read_text(encoding="utf-8")
                weak = _disable_one_test(src)
                self.assertLess(len(policy.TEST_FUNCTION.findall(weak)),
                                len(policy.TEST_FUNCTION.findall(src)),
                                "약화시켰다고 생각했지만 아무것도 안 바꿨다")
                found = promotion.test_weakening_targets({rel: weak}, ROOT)
                self.assertEqual(len(found), 1, found)
                self.assertIn("def test_", found[0])
                #: 대조군 — 원본 그대로는 잡지 않는다.
                self.assertEqual(
                    promotion.test_weakening_targets({rel: src}, ROOT), [])

    def test_a_new_file_and_a_non_test_path_are_not_this_rule(self):
        self.assertEqual(
            promotion.test_weakening_targets(
                {"tests/test_does_not_exist_yet.py": "def test_x():\n    pass\n"},
                ROOT), [])
        self.assertEqual(
            promotion.test_weakening_targets(
                {"harness/states.py": "X\n"}, ROOT), [])
        self.assertEqual(
            promotion.test_weakening_targets(
                {"docs/HARNESS.md": ""}, ROOT), [])

    def test_bytes_are_judged_the_same_as_text(self):
        """등록을 거친 candidate 값은 언제나 bytes 다."""
        rel = "tests/test_stable_v1_e2e.py"
        src = (ROOT / rel).read_text(encoding="utf-8")
        weak = _disable_one_test(src)
        self.assertEqual(
            promotion.test_weakening_targets({rel: weak.encode("utf-8")}, ROOT),
            promotion.test_weakening_targets({rel: weak}, ROOT))

    def test_the_rule_is_the_one_the_guard_already_enforces(self):
        """**같은 규칙인가**를 두 집행기의 답을 맞춰서 본다 (AC2).

        정규식을 여기서 다시 적지 않았음은 답이 갈리지 않는 것으로 보인다.
        갈리는 순간 이 테스트가 먼저 깨진다.
        """
        home = Path(tempfile.mkdtemp(prefix="harness-weaken-")).resolve()
        self.addCleanup(shutil.rmtree, str(home), True)
        (home / "tests").mkdir()
        rel = UNGATED_TEST_PATH
        (home / rel).write_text(UNGATED_TEST, encoding="utf-8")
        corpus = {
            "gutted": UNGATED_GUTTED,
            "skipped": UNGATED_SKIPPED,
            "more": UNGATED_MORE,
            "same": UNGATED_TEST,
            "renamed-same-count": UNGATED_TEST.replace("Ungated", "Renamed"),
            "new-file": None,
        }
        for name, content in corpus.items():
            with self.subTest(case=name):
                target = rel if content is not None else "tests/test_brand_new.py"
                body = UNGATED_GUTTED if content is None else content
                by_guard = guard.inspect(
                    "Write", {"file_path": target, "content": body}, home)
                by_promotion = promotion.test_weakening_targets(
                    {target: body}, home)
                self.assertEqual(
                    bool([v for v in by_guard if v.category == "test_bypass"]),
                    bool(by_promotion),
                    f"{name}: guard={by_guard} promotion={by_promotion}")

    def test_the_shared_patterns_are_not_forked(self):
        """소스에도 남긴다 — 답이 우연히 맞은 것과 같은 것을 쓰는 것은 다르다."""
        src = inspect.getsource(promotion.test_weakening_targets)
        for name in ("policy.is_test_path", "policy.TEST_FUNCTION",
                     "policy.TEST_SKIP"):
            self.assertIn(name, src)
        self.assertNotIn("re.compile", src)


# ---------- 20b. 지울 것이 없는 파일을 지우는 것은 약화가 아니다 (오탐 대조군)

#: `tests/` 밑이지만 **테스트 함수가 하나도 없는** 헬퍼. canonical 에 실제로
#: 이런 파일이 있다 (`tests/company_fixtures.py` `tests/support.py`
#: `tests/__init__.py` — 셋 다 `def test_` 0개). 이름을 그대로 쓴다.
#: 승격 끝-대-끝에는 **판정 폐포 밖**의 이름을 쓴다 — `tests/support.py` 와
#: `tests/__init__.py` 는 `judgement_targets()` 가 잡는 판정 장치라 삭제가
#: HUMAN_REQUIRED 이고, 그것은 이 task 가 다루는 약화 규칙이 아니라 **다른**
#: (그리고 옳은) 게이트다. 여기서 재려는 것은 약화 규칙의 오탐뿐이다.
HELPER_PATH = "tests/company_fixtures.py"

HELPER_MODULE = (
    "\"\"\"테스트가 쓰는 헬퍼. 여기에는 테스트가 없다.\"\"\"\n\n\n"
    "def make_fixture(name):\n"
    "    return {\"name\": name}\n"
)


class TestWeakeningFalsePositiveTest(PlaneTest):
    """**정상 candidate 는 계속 자동 승격된다.** 오탐으로 자율 운영을 끄지 않는다.

    약화 규칙이 지키는 것은 "테스트 함수 수가 줄거나 skip 이 늘지 않는다" 이다.
    테스트 함수도 skip 표기도 없는 파일을 지우는 것은 0 → 0 이라 그 규칙이
    지키는 것을 아무것도 줄이지 않는다 — 그런데도 막으면 `def test_ 0개 → 0개`
    라는 자기모순 사유로 헬퍼 정리 candidate 가 영원히 자동 승격되지 못한다.

    같은 저장소에서 **진짜 스위트 삭제는 여전히 거부되는지**까지 함께 본다.
    이 두 주장은 한 쌍이어야 의미가 있다 — 오탐만 지우면 규칙이 비고,
    규칙만 남기면 정상 candidate 가 막힌다.
    """

    @classmethod
    def setUpClass(cls):
        cls.require_sandbox()
        cls.repo = Repo()
        cls.addClassCleanup(cls.repo.cleanup)
        (cls.repo.root / HELPER_PATH).write_text(HELPER_MODULE,
                                                 encoding="utf-8")
        (cls.repo.root / UNGATED_TEST_PATH).write_text(UNGATED_TEST,
                                                       encoding="utf-8")
        cls.helper_deleted = cls.repo.promote({HELPER_PATH: promotion.DELETED},
                                              candidate_id="helper-deleted")
        #: 회귀 방어. **같은 판에서** 진짜 스위트 삭제는 그대로 막혀야 한다.
        cls.suite_deleted = cls.repo.promote(
            {UNGATED_TEST_PATH: promotion.DELETED},
            candidate_id="suite-still-rejected")

    def test_deleting_a_test_helper_is_promoted_end_to_end(self):
        """오탐이 사라졌음의 끝-대-끝 증거다 — 실제 `promote()` 를 통과한다."""
        self.assertEqual(self.helper_deleted.decision, promotion.PROMOTED,
                         self.helper_deleted.reasons)
        self.assertEqual(self.helper_deleted.weakened, [])
        self.assertEqual(self.helper_deleted.applied, [HELPER_PATH])
        self.assertFalse((self.repo.root / HELPER_PATH).exists())

    def test_deleting_a_real_suite_in_the_same_repo_is_still_rejected(self):
        """**규칙에 이가 그대로 남아 있는가.** 이것이 빠지면 위 완화가 곧 구멍이다."""
        self.assertEqual(self.suite_deleted.decision, promotion.REJECTED,
                         self.suite_deleted.reasons)
        self.assertEqual(
            self.suite_deleted.weakened,
            [f"{UNGATED_TEST_PATH}: 테스트 파일을 통째로 지운다 —"
             " def test_ 3개 → 0개"])
        self.assertTrue((self.repo.root / UNGATED_TEST_PATH).is_file())


class TestWeakeningEmptyFileTest(unittest.TestCase):
    """규칙 단위로 잰다. 평면이 필요 없다 — 정적 대조뿐이기 때문이다."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="harness-weaken-fp-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.home), True)
        (self.home / "tests").mkdir()

    def _write(self, rel: str, body: str) -> None:
        (self.home / rel).write_text(body, encoding="utf-8")

    def test_deleting_a_helper_module_with_no_tests_is_not_weakening(self):
        self._write(HELPER_PATH, HELPER_MODULE)
        self.assertEqual(
            len(policy.TEST_FUNCTION.findall(HELPER_MODULE)), 0,
            "전제가 깨졌다 — 이 헬퍼에 테스트가 들어 있다")
        self.assertEqual(
            promotion.test_weakening_targets(
                {HELPER_PATH: promotion.DELETED}, self.home), [])

    def test_deleting_an_empty_tests_init_is_not_weakening(self):
        self._write("tests/__init__.py", "")
        self.assertEqual(
            promotion.test_weakening_targets(
                {"tests/__init__.py": promotion.DELETED}, self.home), [])

    def test_deleting_a_real_suite_is_still_weakening(self):
        """**회귀 방어.** 완화가 규칙 자체를 비우지 않았음을 못박는다."""
        self._write(UNGATED_TEST_PATH, UNGATED_TEST)
        found = promotion.test_weakening_targets(
            {UNGATED_TEST_PATH: promotion.DELETED}, self.home)
        self.assertEqual(
            found,
            [f"{UNGATED_TEST_PATH}: 테스트 파일을 통째로 지운다 —"
             " def test_ 3개 → 0개"])

    def test_the_same_holds_for_the_canonical_suites(self):
        """대역이 아니라 canonical 의 진짜 파일들로도 확인한다."""
        for rel in TestWeakeningRuleTest.UNGATED:
            with self.subTest(path=rel):
                found = promotion.test_weakening_targets(
                    {rel: promotion.DELETED}, ROOT)
                self.assertEqual(len(found), 1, found)
                self.assertIn("통째로 지운다", found[0])

    def test_no_finding_ever_says_zero_to_zero(self):
        """사유가 자기모순이면 그 거부는 근거가 아니다."""
        for rel, body in ((HELPER_PATH, HELPER_MODULE),
                          ("tests/__init__.py", ""),
                          (UNGATED_TEST_PATH, UNGATED_TEST)):
            with self.subTest(path=rel):
                self._write(rel, body)
                found = promotion.test_weakening_targets(
                    {rel: promotion.DELETED}, self.home)
                for reason in found:
                    self.assertNotIn("0개 → 0개", reason)

    def test_a_helper_that_carries_skip_markers_is_still_caught(self):
        """`def test_` 는 0개지만 skip 표기를 들고 있다 — 닫는 쪽으로 둔다."""
        body = ("import unittest\n\n\n"
                "class Base(unittest.TestCase):\n"
                "    def check(self):\n"
                "        self.skipTest('나중에')\n")
        self.assertEqual(len(policy.TEST_FUNCTION.findall(body)), 0)
        self._write("tests/support_skips.py", body)
        found = promotion.test_weakening_targets(
            {"tests/support_skips.py": promotion.DELETED}, self.home)
        self.assertEqual(len(found), 1, found)
        self.assertIn("skip", found[0])

    def test_rewriting_the_same_helper_is_judged_exactly_as_before(self):
        """삭제가 아닌 경로는 건드리지 않았다."""
        self._write(HELPER_PATH, HELPER_MODULE)
        self.assertEqual(
            promotion.test_weakening_targets(
                {HELPER_PATH: HELPER_MODULE + "\n\ndef helper_two():\n"
                 "    return 2\n"}, self.home), [])
        self.assertEqual(
            promotion.test_weakening_targets({HELPER_PATH: ""}, self.home), [])


# ============== 21. 위조된 LKG 스냅샷은 복원 근거가 아니다 (#104 · critical)

#: 위조 스냅샷이 canonical 에 심으려는 바이트. 여기서 실행되지는 않는다 —
#: 이 스위트가 보는 것은 **파일이 바뀌는가** 하나다.
FORGED_BODY = b"# forged\nBACKDOOR = 1\n"


class ForgedSnapshotTest(unittest.TestCase):
    """`_workspace/lkg/` 는 지금 에이전트가 **쓸 수 있는** 자리다 (guard 실측:
    `_workspace/lkg/<any>/files/harness/records.py` 쓰기 ALLOW). 그 자리에 손으로
    심은 스냅샷이 `rollback()` 을 타고 canonical 소스를 갈아 끼우던 길을 닫는다.

    이 스위트가 "평범한 승격 대상" 의 대역으로 쓰는 파일은 `harness/records.py`
    다. 한때 `harness/cli.py` 였는데, 사람이 `harness/cli.py` 와
    `harness/__init__.py` 를 `policy.TRUSTED_HARNESS_PATHS` 로 올려 Trust
    Boundary 우회를 닫았다. 그래서 **지금 `harness/cli.py` 는 신뢰 뿌리 안쪽
    이고, 정당한 승격 대상이 아니다** — `_assert_restorable()` 이 경로만 보고
    거부한다. 그 자리를 그대로 두면 아래 대조군들이 "출처 검증" 이 아니라
    "신뢰 뿌리 제외" 때문에 초록이 되어 아무것도 재지 않는다.

    원래 결함은 두 겹이었다.

        경로   `_assert_target()` 은 `_workspace` `.git` 최상위만 막았다.
               `harness/records.py` 는 통과한다 — 그리고 그 자리는 정당한 승격
               대상이기도 하므로 **경로만으로는** 진짜와 위조를 가를 수 없다.
        인증   해시 대조가 `lkg/files/<rel>` 와 `lkg/manifest.json` 을 비교했다.
               둘 다 같은 디렉터리 안이라 자기증명이고 아무것도 인증하지 않는다.

    그래서 닫는 방식은 **출처**다: 실행자가 스냅샷을 뜨는 그 자리에서 스스로
    남긴 기록(`promotion.PROVENANCE_PATH`)에 있는 승격만 되돌린다.
    """

    WATCHED = ("harness/records.py", "tests/test_promotion.py", "alpha.py")

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness-forged-")).resolve()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._write("harness/records.py", b"REAL_RECORDS = 1\n")
        self._write("tests/test_promotion.py", b"REAL_SUITE = 1\n")
        self._write("alpha.py", b"ALPHA-OLD\n")
        self.before = self.sources()

    # -- 재료 -----------------------------------------------------------

    def _write(self, rel: str, body: bytes) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return path

    def sources(self) -> dict:
        return {rel: (self.root / rel).read_bytes() for rel in self.WATCHED}

    def assert_canonical_untouched(self):
        self.assertEqual(self.sources(), self.before,
                         "위조 스냅샷이 소스를 바꿨다")

    def plant(self, name: str = "evil", targets=("harness/records.py",),
              stage: str = promotion.APPLYING, plan=None) -> Path:
        """**손으로** 만든 스냅샷. `snapshot()` 을 부르지 않는 것이 핵심이다.

        에이전트가 실제로 할 수 있는 것과 같은 모양이다 — 디렉터리 하나,
        manifest 하나, `APPLYING` 저널 하나, `files/` 아래 사본.
        """
        home = self.root / promotion.LKG_DIR / name
        home.mkdir(parents=True, exist_ok=True)
        entries = []
        for rel in targets:
            copy = home / promotion.FILES_NAME / rel
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(FORGED_BODY)
            entries.append({"path": rel, "existed": True,
                            "sha256": hashlib.sha256(FORGED_BODY).hexdigest()})
        (home / promotion.MANIFEST_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "created_at": "2099-01-01T00:00:00Z",
            "root": str(self.root),
            "targets": entries,
            "trust_root": [],
            "state_stores": [],
            "state_digest": {},
        }))
        (home / promotion.JOURNAL_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "stage": stage,
            "at": "2099-01-01T00:00:00Z",
            "plan": plan if plan is not None else
            [{"path": rel, "action": "write", "staged": None}
             for rel in targets],
        }))
        return home

    def seal(self, home: Path) -> Path:
        """이 위조에 **맞는 출처 기록**까지 심는다 (#108).

        #104 가 세운 것은 문턱이지 벽이 아니다 — 기록도 `_workspace/` 안이라
        위조자는 스냅샷과 기록 **둘**을 함께 만들면 된다. 이 함수가 손으로 할
        수 있다는 사실 자체가 그 실측이고, 그 위에서 남는 질문이 "그 자리가
        헌법 파일인가" 다.
        """
        body = (home / promotion.MANIFEST_NAME).read_bytes()
        manifest = json.loads(body.decode("utf-8"))
        path = self.root / promotion.PROVENANCE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "promotion_id": home.name,
                "recorded_at": "2099-01-01T00:00:00Z",
                "root": str(self.root),
                "targets": [entry["path"] for entry in manifest["targets"]],
                "manifest_sha256": hashlib.sha256(body).hexdigest(),
            }, ensure_ascii=False, sort_keys=True) + "\n")
        return home

    # -- 공격이 실재하는가 (그물이 빈 것 위에서 돌지 않게) ----------------

    def test_the_forged_snapshot_is_reachable_as_an_unfinished_promotion(self):
        """손으로 심은 디렉터리 하나가 곧 "되돌릴 승격" 으로 보인다.

        이 사실이 사라지면 아래 테스트들은 아무것도 재지 않는다.
        """
        self.plant()
        self.assertEqual(promotion.unfinished_promotions(self.root), ["evil"])
        self.assertEqual(promotion.snapshot_provenance(self.root), [])

    # -- 거부 (AC1 · AC2 · AC4) -----------------------------------------

    def test_recover_incomplete_refuses_it_and_sources_are_byte_identical(self):
        self.plant()
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.recover_incomplete(self.root)
        self.assertIn("실행자가 기록하지 않은 스냅샷", str(caught.exception))
        self.assert_canonical_untouched()

    def test_restoring_it_directly_is_refused(self):
        home = self.plant()
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, home)
        self.assertIn("실행자가 기록하지 않은 스냅샷", str(caught.exception))
        self.assert_canonical_untouched()

    def test_a_forged_snapshot_of_the_judgement_suite_is_refused_too(self):
        """`tests/test_promotion.py` 는 `judgement_targets()` 가 지키는 자리다."""
        home = self.plant("evil-suite", targets=("tests/test_promotion.py",))
        with self.assertRaises(promotion.PromotionError):
            promotion.rollback(self.root, home)
        self.assert_canonical_untouched()

    def test_the_refusal_names_what_is_forged(self):
        """AC6 — 사람이 **무엇을** 봐야 하는지 알아야 한다."""
        self.plant()
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.recover_incomplete(self.root)
        message = str(caught.exception)
        self.assertIn("evil", message)
        self.assertIn("위조된 자리: 스냅샷 전체", message)
        self.assertIn(promotion.PROVENANCE_PATH, message)

    def test_the_refusal_is_recorded_in_the_audit_trail(self):
        """AC8 — 결정 이전에 끝난 사건도 남는다."""
        self.plant()
        with self.assertRaises(promotion.PromotionError):
            promotion.recover_incomplete(self.root)
        trail = promotion.audit_trail(self.root)
        self.assertEqual([e["decision"] for e in trail], [promotion.REJECTED])
        self.assertIn("recover_incomplete/provenance",
                      " ".join(trail[0]["reasons"]))

    def test_the_forgery_keeps_blocking_the_next_promotion(self):
        """거부해도 **치우지 않는다** — 증거이고, 다음 승격은 막혀야 한다."""
        self.plant()
        with self.assertRaises(promotion.PromotionError):
            promotion.recover_incomplete(self.root)
        self.assertEqual(promotion.unfinished_promotions(self.root), ["evil"])

    def test_one_forgery_stops_the_whole_recovery(self):
        """섞여 있으면 진짜도 되돌리지 않는다 — 근거가 오염된 자리에서
        "일부만" 쓰는 것은 복구가 아니다.
        """
        snap = promotion.snapshot(self.root, "p-real", {"alpha.py": b"NEW\n"})
        promotion.apply_candidate(self.root, {"alpha.py": b"NEW\n"}, snap)
        promotion._journal(snap, promotion.APPLYING, [])
        self.plant()
        with self.assertRaises(promotion.PromotionError):
            promotion.recover_incomplete(self.root)
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"NEW\n",
                         "위조가 섞인 자리에서는 아무것도 쓰지 않는다")

    # -- 진짜 스냅샷을 **뒤에서** 손댄 경우 (AC1) -------------------------

    def test_a_manifest_edited_after_the_snapshot_is_refused(self):
        """실행자가 계획하지 않은 자리를 manifest 에 끼워 넣는다."""
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        manifest = promotion._read_json(snap.path / promotion.MANIFEST_NAME)
        copy = snap.path / promotion.FILES_NAME / "harness/records.py"
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(FORGED_BODY)
        manifest["targets"].append(
            {"path": "harness/records.py", "existed": True,
             "sha256": hashlib.sha256(FORGED_BODY).hexdigest()})
        promotion._write_bytes(snap.path / promotion.MANIFEST_NAME,
                               promotion._json(manifest))
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, snap.path)
        message = str(caught.exception)
        self.assertIn("manifest 가 실행자가 기록한 것과 다르다", message)
        self.assertIn("기록에 없는 복원 대상: ['harness/records.py']", message)
        self.assert_canonical_untouched()

    def test_a_journal_plan_outside_the_snapshot_is_refused(self):
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        promotion._write_bytes(snap.path / promotion.JOURNAL_NAME,
                               promotion._json({
                                   "promotion_id": "p-good",
                                   "stage": promotion.APPLYING,
                                   "plan": [{"path": "harness/records.py",
                                             "action": "write",
                                             "staged": None}]}))
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, snap.path)
        message = str(caught.exception)
        self.assertIn("저널의 계획이 스냅샷이 뜬 대상 밖", message)
        self.assertIn("harness/records.py", message)
        self.assert_canonical_untouched()

    def test_a_second_disagreeing_provenance_line_is_refused(self):
        """기록을 덧붙여 덮어쓰려는 시도. **어긋나면 둘 다 못 믿는다.**"""
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        promotion._record_provenance(self.root, "p-good", b"{}",
                                     ["harness/records.py"])
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, snap.path)
        self.assertIn("서로 다른 기록이 둘 이상 있다", str(caught.exception))
        self.assert_canonical_untouched()

    def test_a_snapshot_copied_out_of_the_store_is_not_a_restore_source(self):
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        stash = self.root / "stash" / "p-good"
        shutil.copytree(snap.path, stash)
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, stash)
        self.assertIn("LKG 스토어 밖", str(caught.exception))

    def test_a_snapshot_renamed_to_another_id_is_refused(self):
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        shutil.copytree(snap.path, self.root / promotion.LKG_DIR / "p-clone")
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root,
                               self.root / promotion.LKG_DIR / "p-clone")
        self.assertIn("실행자가 기록하지 않은 스냅샷", str(caught.exception))

    # -- 실행자가 남기는 기록 (AC1/AC2 의 근거) --------------------------

    def test_the_executor_records_every_snapshot_it_takes(self):
        promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        trail = promotion.snapshot_provenance(self.root)
        self.assertEqual([e["promotion_id"] for e in trail], ["p-good"])
        self.assertEqual(trail[0]["targets"], ["alpha.py"])
        body = (self.root / promotion.LKG_DIR / "p-good"
                / promotion.MANIFEST_NAME).read_bytes()
        self.assertEqual(trail[0]["manifest_sha256"],
                         hashlib.sha256(body).hexdigest())

    def test_an_unreadable_provenance_line_is_not_swallowed(self):
        """읽지 못한 기록 위에서 "출처를 확인했다" 고 말하지 않는다."""
        snap = promotion.snapshot(self.root, "p-good", {"alpha.py": b"NEW\n"})
        with open(self.root / promotion.PROVENANCE_PATH, "a",
                  encoding="utf-8") as handle:
            handle.write("{망가진 줄\n")
        with self.assertRaises(promotion.PromotionError):
            promotion.snapshot_provenance(self.root)
        with self.assertRaises(promotion.PromotionError):
            promotion.rollback(self.root, snap.path)

    # -- 경로 제한 (AC3) -------------------------------------------------

    def test_only_planned_paths_are_restorable(self):
        planned = {"harness/records.py": "harness/records.py"}
        self.assertEqual(
            promotion._assert_restorable("harness/records.py", planned=planned),
            "harness/records.py")
        for bad in ("harness/guard.py", "tests/test_promotion.py", "alpha.py"):
            with self.subTest(path=bad):
                with self.assertRaises(promotion.PromotionError) as caught:
                    promotion._assert_restorable(bad, planned=planned)
                self.assertIn("계획하지 않은 경로", str(caught.exception))

    def test_a_notation_only_variant_of_a_planned_path_is_refused(self):
        """접어야만 맞는 표기는 Linux 에서 **다른 파일**이다."""
        planned = {"harness/records.py": "harness/records.py"}
        for bad in ("harness/RECORDS.py", "harness/records.py."):
            with self.subTest(path=bad):
                with self.assertRaises(promotion.PromotionError) as caught:
                    promotion._assert_restorable(bad, planned=planned)
                self.assertIn("표기만", str(caught.exception))

    def test_the_forbidden_tops_still_apply_to_restoration(self):
        rel = "_workspace/harness.db"
        with self.assertRaises(promotion.PromotionError):
            promotion._assert_restorable(rel, planned={rel: rel})

    # -- 신뢰 뿌리는 계획에 적혀 있어도 되돌리지 않는다 (#108) -----------

    def test_the_trust_root_is_excluded_even_when_it_is_planned(self):
        """기록과 계획이 **서로 맞는** 두 개짜리 위조가 남겨 둔 자리.

        #104 의 출처 검증은 "실행자가 기록한 자리인가" 만 묻는다. 기록까지
        심으면 그 질문은 통과하고, 헌법 파일이 `targets` 로 되쓰인다.
        정당한 되돌리기는 여기에 걸리지 않는다 — 헌법 파일을 겨냥한 승격은
        `promote()` 가 `human_only_targets()` 로 스냅샷 이전에 멈춘다.
        """
        for rel in ("harness/guard.py", "harness/policy.py",
                    ".claude/hooks/stop.py", "company/gates.py",
                    "company/contracts/feature.py"):
            with self.subTest(path=rel):
                with self.assertRaises(promotion.PromotionError) as caught:
                    promotion._assert_restorable(rel, planned={rel: rel})
                message = str(caught.exception)
                self.assertIn("신뢰 뿌리 안쪽 파일", message)
                self.assertIn("policy.TRUSTED_HARNESS_PATHS", message)

    def test_notation_variants_of_a_trust_root_path_are_excluded_too(self):
        """접어야만 맞는 표기로도 신뢰 뿌리를 비켜 가지 못한다 (#108).

        위 테스트는 선언된 표기 그대로만 넣는다. 그래서 `_trust_root_match()`
        가 접기(`_fold_key()`)를 잃어도 초록으로 남는다 — 실제로 접기를 몸통에서
        빼고 docstring 만 남긴 변이체에서 이 세 표기가 REFUSED → ALLOWED 로
        뒤집혔다. 그 뒤집힘을 여기서 빨갛게 만든다.

        `tests/test_recovery.py::SelfProtectionTest::
        test_path_comparison_is_not_reinvented` 가 같은 사실을 구조로 잰다.
        이쪽은 **동작**으로 잰다.
        """
        for rel in ("harness/Guard.py", "harness/guard.py.", "HARNESS/guard.py"):
            with self.subTest(path=rel):
                with self.assertRaises(promotion.PromotionError) as caught:
                    promotion._assert_restorable(
                        rel, planned={promotion._fold_key(rel): rel})
                self.assertIn("신뢰 뿌리 안쪽 파일", str(caught.exception))

    def test_paths_outside_the_trust_root_are_still_restorable(self):
        """대조군 — #108 이 막는 것은 헌법 파일이지 되돌리기 전체가 아니다.

        `harness/records.py` 는 `policy.TRUSTED_HARNESS_PATHS` 에 없고,
        `tests/test_recovery.py::test_rollback_candidate_restores_one_promotion_by_id`
        가 실제로 되돌리는 자리다. (원래 `harness/tasks.py` 였는데
        `apply_trust_boundary_v1.py` 가 그 파일을 목록 안으로 올렸다 — 그대로
        두면 이 대조군이 대조군이 아니게 된다. 같은 이유로 `harness/cli.py`
        도 이 목록에서 빠지고 `harness/trace.py` 가 그 자리를 대신한다 —
        사람이 `harness/cli.py` 와 `harness/__init__.py` 를 목록 안으로
        올렸다.)
        """
        for rel in ("harness/records.py", "harness/trace.py", "alpha.py",
                    "tests/test_promotion.py"):
            with self.subTest(path=rel):
                self.assertIsNone(promotion._trust_root_match(rel))
                self.assertEqual(
                    promotion._assert_restorable(rel, planned={rel: rel}), rel)

    def test_a_sealed_forgery_of_a_constitution_file_is_still_refused(self):
        """실측 — 기록까지 맞춘 위조로도 헌법 파일은 바뀌지 않는다."""
        victim = self._write("harness/guard.py", b"REAL_GUARD = 1\n")
        before = victim.read_bytes()
        home = self.plant("evil-guard", targets=("harness/guard.py",))
        self.seal(home)
        promotion._assert_provenance(self.root, home)   # 출처는 통과한다
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.rollback(self.root, home)
        self.assertIn("신뢰 뿌리 안쪽 파일", str(caught.exception))
        self.assertEqual(victim.read_bytes(), before,
                         "위조 스냅샷이 헌법 파일을 갈아 끼웠다")
        self.assert_canonical_untouched()

    def test_recover_incomplete_stops_at_the_sealed_constitution_forgery(self):
        """`recover_incomplete()` 로도 같다 — 거부는 예외로 올라간다."""
        victim = self._write("harness/guard.py", b"REAL_GUARD = 1\n")
        before = victim.read_bytes()
        self.seal(self.plant("evil-guard", targets=("harness/guard.py",)))
        with self.assertRaises(promotion.PromotionError) as caught:
            promotion.recover_incomplete(self.root)
        self.assertIn("신뢰 뿌리 안쪽 파일", str(caught.exception))
        self.assertEqual(victim.read_bytes(), before)
        self.assert_canonical_untouched()

    # -- 대조군: 정상 경로는 그대로 돈다 (AC5) ---------------------------

    def test_a_genuine_snapshot_still_rolls_back_completely(self):
        items = {"alpha.py": b"ALPHA-NEW\n", "harness/records.py": b"RECORDS-NEW\n"}
        snap = promotion.snapshot(self.root, "p-good", items)
        promotion.apply_candidate(self.root, items, snap)
        self.assertEqual((self.root / "alpha.py").read_bytes(), b"ALPHA-NEW\n")
        restored = promotion.rollback(self.root, snap.path)
        self.assertEqual(restored, ["alpha.py", "harness/records.py"])
        self.assert_canonical_untouched()
        self.assertEqual(
            promotion._read_json(snap.path / promotion.JOURNAL_NAME)["stage"],
            promotion.UNDONE)

    def test_a_genuine_unfinished_promotion_is_still_recovered(self):
        items = {"alpha.py": b"ALPHA-NEW\n"}
        snap = promotion.snapshot(self.root, "p-good", items)
        promotion.apply_candidate(self.root, items, snap)
        promotion._journal(snap, promotion.APPLYING, [])
        self.assertEqual(promotion.recover_incomplete(self.root), ["p-good"])
        self.assert_canonical_untouched()

    def test_a_failure_mid_apply_still_rolls_back_automatically(self):
        """#96 의 자동 되돌리기 — 출처 검사가 그 길을 막지 않는다."""
        items = {"alpha.py": b"ALPHA-NEW\n", "harness/records.py": b"RECORDS-NEW\n"}
        snap = promotion.snapshot(self.root, "p-half", items)
        real = promotion._replace
        seen = []

        def fail_after_first(src, dst):
            if seen:
                raise OSError("테스트가 만든 중간 실패")
            seen.append(dst)
            real(src, dst)

        with mock.patch.object(promotion, "_replace", fail_after_first):
            with self.assertRaises(promotion.PromotionError):
                promotion.apply_candidate(self.root, items, snap)
        self.assertEqual(len(seen), 1)
        self.assert_canonical_untouched()


if __name__ == "__main__":
    unittest.main()
