"""#97 Recovery Supervisor — `harness/recovery.py`.

## 이 스위트가 재는 것

    AC1  능력 일곱 개 고정 · 목록 밖 호출 거부 · 임의 셸 없음
    AC2  자가검사 여덟 축이 실제로 무엇을 보는가 (#100 이 self_integrity 를, #105 가 root_shadow 를 더했다)
    AC3  guard 가 **허용으로 바뀐** 상황을 파일이 아니라 판정으로 잡는가
    AC4  LKG 스냅샷에서만 복원하고, 복원 뒤 다시 검사하는가
    AC5  worker 등록 · 봉인(파일을 지우지 않는다)
    AC6  등록된 pid 만 다루는가 (pid 재사용 포함)
    AC7  레지스트리와 LKG 밖의 경로를 쓰지 않는가
    #113 스냅샷 범위가 복구에 실제로 필요한 것인가 (`SnapshotScopeTest`)

## 왜 폐기 사본에서 도는가

이 모듈은 헌법 파일을 되쓸 수 있다. canonical 을 대상으로 시험하면 시험이 곧
사고다. 그래서 모든 판정 테스트는 `/tmp` 에 만든 저장소 사본에서 돈다
(`_template()`), canonical 은 **읽기만** 한다.

## guard 축을 stub 으로 대신하는 자리

`_check_guard` 는 평면 안에서 corpus 34건을 돌린다(약 1.2초). 그 축이 관심사가
아닌 테스트에서는 `healthy_guard()` 로 판정만 건강하게 대신한다 — **guard 축
자신을 재는 테스트는 stub 을 쓰지 않는다** (`GuardSelfCheckTest`). 그렇게 하지
않으면 이 스위트가 재는 것이 stub 이 된다.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import inspect
import json
import os
import py_compile
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from harness import (cli, mutation_safety as ms, plane, policy, promotion,
                     recovery, self_integrity, semantics, state_digest)
from harness import trust_monotonic as tm

ROOT = Path(__file__).resolve().parents[1]
HAVE_SANDBOX = plane.sandbox_available()

#: 저장소 사본의 원본. 한 번만 만들고 테스트마다 복사한다.
_TEMPLATE: dict = {}


def _make_template() -> Path:
    home = Path(tempfile.mkdtemp(prefix="recovery-template-")).resolve()
    root = home / "repo"
    root.mkdir()
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("harness", "company"):
        shutil.copytree(ROOT / name, root / name, ignore=ignore)
    snapshot_source = root / "deploy" / "authority" / "source_snapshot.py"
    snapshot_source.parent.mkdir(parents=True)
    shutil.copy2(ROOT / "deploy" / "authority" / "source_snapshot.py",
                 snapshot_source)
    (root / ".claude").mkdir()
    shutil.copytree(ROOT / ".claude" / "hooks", root / ".claude" / "hooks",
                    ignore=ignore)
    shutil.copy2(ROOT / ".claude" / "settings.json",
                 root / ".claude" / "settings.json")
    for rel, _tables in state_digest.STATE_STORES:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        conn.close()
    return root


def _template() -> Path:
    if "path" not in _TEMPLATE:
        _TEMPLATE["path"] = _make_template()
    return _TEMPLATE["path"]



def code_text(rel: str = "harness/recovery.py") -> str:
    """**주석과 docstring 을 걷어낸** 소스. 구조 검사는 이것 위에서 한다.

    문서에 적힌 "os.system 을 쓰지 않는다" 를 코드가 그것을 쓴다고 읽으면
    검사가 자기 문서에 걸린다 — 실제로 걸렸다.
    """
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = node.body
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def call_targets(rel: str = "harness/recovery.py", *, source: str = None) -> set:
    """소스에서 **실제로 호출되는** 이름. `os.system` 처럼 점으로 잇는다.

    `source` 를 주면 파일 대신 그 문자열을 읽는다 — `inspect.getsource()` 로
    떠 온 함수 하나에도 같은 잣대를 댄다. 문자열 검사와 달리 **docstring 의
    산문은 여기에 걸리지 않는다**: 산문에 적힌 `_fold_key()` 는 호출이 아니다.
    """
    def dotted(node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = dotted(node.value)
            return f"{base}.{node.attr}" if base else node.attr
        return ""

    tree = ast.parse(source if source is not None
                     else (ROOT / rel).read_text(encoding="utf-8"))
    return {dotted(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}


def cli_imports_of_this_module(source: str) -> list:
    """소스 안에서 **이 모듈을 가리키는** import 전부. `(감싼 이름, 적힌 그대로)`.

    module·level·별칭·가져오는 이름 목록을 전부 본다. `from . import recovery`
    와 `from . import recovery as r` 와 `from .recovery import X` 는 서로 다른
    문자열이 되고, 최상단에 적힌 것은 감싼 이름이 `None` 이 된다.

    #97 이 이 자리에 적었던 단언은 "`harness/cli.py` 는 recovery 를 import 하지
    않는다" 였다. #98(AC3)이 `recover ...` 다섯 명령을 요구하면서 그 형태로는
    유지할 수 없게 됐지만, **없앨 것이 아니라 좁힐 것이었다** — 능력 함수를
    이름으로 끌어오는 길은 그대로 닫혀 있어야 한다.

    `tests/test_cli_plane.py::deferred_harness_imports` 가 harness 패키지 전체에
    대해 같은 규칙을 적는다. 여기서는 이 모듈 한쪽만 본다 — 이 파일이 지키는
    것은 자기 모듈의 표면이다.
    """
    def points_here(node) -> bool:
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            head = module.split(".")[0]
            if node.level > 0:
                return head == "recovery" or (
                    not head and any(a.name == "recovery" for a in node.names))
            if module == "harness":
                return any(a.name == "recovery" for a in node.names)
            return module.split(".")[:2] == ["harness", "recovery"]
        return any(a.name == "recovery"
                   or a.name.split(".")[:2] == ["harness", "recovery"]
                   for a in node.names)

    found: list = []

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)):
                inner = child.name
            else:
                inner = scope
            if isinstance(child, (ast.Import, ast.ImportFrom)) \
                    and points_here(child):
                found.append((scope, ast.unparse(child)))
            visit(child, inner)

    visit(ast.parse(source), None)
    return found


def constant_assignment(module, symbol: str):
    """모듈 **최상단 상수 대입문**의 `(소스 조각, 값 노드)`.

    `inspect.getsource(<함수>)` 는 그 함수 본문만 준다. 모듈 수준 상수를
    판정 대상에서 유도하는 변이는 그 grep **밖**이다 — #106 리뷰가 실측했다:
    `GUARD_REQUIRED_CATEGORIES` 를 `tm.CATEGORIES | ...` 로 바꿔도
    `GuardFloorTest` 는 그대로 초록이었다. 그래서 상수 자리도 함께 본다.
    """
    source = inspect.getsource(module)
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == symbol
                for target in node.targets):
            return ast.get_source_segment(source, node), node.value
    raise AssertionError(f"{module.__name__} 에 {symbol} 대입문이 없다")


def _healthy_judge(root, *, candidate=None, cases=None, timeout=None,
                   exe=None):
    """평면 판정 대신 쓰는 stub. **있어야 할 답**을 그대로 돌려준다."""
    cases = list(cases if cases is not None else tm.all_cases())
    return {case.name: {"decision": case.expected, "detail": "stub"}
            for case in cases}


@contextlib.contextmanager
def healthy_guard():
    with mock.patch.object(recovery.tm, "judge", _healthy_judge):
        yield


class RecoveryTestCase(unittest.TestCase):
    """저장소 사본 하나. 테스트마다 새로 뜬다."""

    maxDiff = None

    def setUp(self):
        home = Path(tempfile.mkdtemp(prefix="recovery-case-")).resolve()
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        self.root = home / "repo"
        shutil.copytree(_template(), self.root, symlinks=False)

    def snapshot(self, name: str = "p-base") -> Path:
        return promotion.snapshot(self.root, name, {}).path

    def reseal(self, home: Path) -> None:
        """손으로 고친 manifest 에 **출처 기록을 맞춘다** (#108 fixture).

        #108 이후 복원은 `promotion._assert_provenance()` 를 먼저 통과해야
        하므로, manifest 를 고친 fixture 는 실행자 기록도 함께 고쳐야 그
        **아래** 층(경로·존재·해시 규율)에 닿는다. 맞추지 않으면 테스트가
        재는 것이 "출처가 없다" 하나로 접혀 버린다.

        이 함수가 손으로 할 수 있다는 사실 자체가 #108 이 올린 것이 **문턱**
        이지 벽이 아니라는 실측이다 — 위조자는 스냅샷과 기록 둘을 함께 고치면
        된다. 벽은 `_workspace` 저장소에 대한 에이전트 쓰기를
        `.claude/settings.json` 에서 막는 것이고 그것은 사람만 한다.
        """
        home = Path(home)
        body = (home / promotion.MANIFEST_NAME).read_bytes()
        manifest = json.loads(body.decode("utf-8"))
        ledger = self.root / promotion.PROVENANCE_PATH
        kept = [line for line in
                (ledger.read_text(encoding="utf-8").splitlines()
                 if ledger.is_file() else [])
                if line.strip()
                and json.loads(line).get("promotion_id") != home.name]
        kept.append(json.dumps({
            "promotion_id": home.name,
            "recorded_at": "2000-01-01T00:00:00Z",
            "root": str(self.root),
            "targets": [e["path"] for e in (manifest.get("targets") or [])],
            "manifest_sha256": hashlib.sha256(body).hexdigest(),
        }, ensure_ascii=False, sort_keys=True))
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text("\n".join(kept) + "\n", encoding="utf-8")

    def verify(self, **kwargs) -> recovery.ControlPlaneReport:
        with healthy_guard():
            return recovery.verify_control_plane(root=self.root, **kwargs)

    def workspace(self, prefix: str = "recovery-w") -> plane.Workspace:
        """폐기 사본 하나. 봉인돼도 치울 수 있게 뒷정리를 나눠 둔다."""
        ws = recovery.create_disposable_replica(prefix=prefix)
        self.addCleanup(self.discard, ws)
        return ws

    def discard(self, ws) -> None:
        """뒷정리. **봉인된 사본은 `destroy_workspace` 가 거부한다** —

        그것이 이 모듈이 문서에 적어 둔 한계이고
        `SealBlocksTheePlaneTest.test_a_sealed_replica_cannot_be_destroyed`
        가 그 사실 자체를 잰다. 여기서는 시험 자리를 남기지 않으려고 직접
        지운다 (사람이 표식을 되돌린 뒤 지우는 것과 같은 자리다).
        """
        try:
            plane.destroy_workspace(ws)
        except ms.MutationSafetyError:
            shutil.rmtree(ws.replica, ignore_errors=True)

    def forge_entry(self, worker: str, **fields) -> Path:
        """등록부 파일을 **손으로 써 넣는다** (`register_worker` 를 거치지 않는다).

        레지스트리는 guard 가 쓰기를 허용하는 자리다(모듈 docstring 의 한계
        절). 위조된 줄로 무엇을 할 수 있고 무엇을 할 수 없는지를 재려면
        등록 관문을 지나지 않고 파일을 만들 수 있어야 한다.
        """
        path = self.root / recovery.WORKERS_DIR / f"{worker}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"id": worker, "kind": "", "pid": None, "pid_key": "",
                 "workspace": "", "state": recovery.RUNNING,
                 "registered_at": "2026-01-01T00:00:00Z", "events": []}
        entry.update(fields)
        path.write_text(json.dumps(entry), encoding="utf-8")
        return path


# ====================================================== AC1 능력 고정 · 진입점

class CapabilitySurfaceTest(unittest.TestCase):
    """능력은 일곱 개다. 목록 밖은 없다."""

    def test_exactly_seven_fixed_capabilities(self):
        self.assertEqual(recovery.CAPABILITIES, (
            "verify_control_plane",
            "restore_last_known_good",
            "rollback_candidate",
            "create_disposable_replica",
            "quarantine_worker",
            "kill_worker",
            "restart_worker",
        ))

    def test_every_capability_is_a_function_of_this_module(self):
        for name in recovery.CAPABILITIES:
            with self.subTest(capability=name):
                self.assertTrue(callable(getattr(recovery, name)))

    def test_names_outside_the_list_are_refused(self):
        for name in ("run", "shell", "exec", "restore", "verify",
                     "kill", "Verify_Control_Plane", "", "invoke",
                     "register_worker", "_check_guard"):
            with self.subTest(name=name):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.invoke(name)

    def test_non_string_capability_is_refused(self):
        for value in (None, 1, ["verify_control_plane"],
                      recovery.verify_control_plane):
            with self.subTest(value=repr(value)):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.invoke(value)

    def test_unknown_keyword_is_refused(self):
        with self.assertRaises(recovery.RecoveryError):
            recovery.invoke("create_disposable_replica", command="rm -rf /")

    def test_a_capability_can_be_called_by_name(self):
        ws = recovery.invoke("create_disposable_replica", prefix="recovery-t")
        self.addCleanup(plane.destroy_workspace, ws)
        self.assertTrue(ms.is_disposable_replica(ws.replica))

    def test_there_is_no_arbitrary_shell(self):
        """`run(command)` 류도, subprocess 도 없다 (AC1)."""
        tree = ast.parse((ROOT / "harness" / "recovery.py")
                         .read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                imported.add((node.module or "").split(".")[0])
        self.assertNotIn("subprocess", imported)
        self.assertNotIn("shlex", imported)
        self.assertNotIn("pty", imported)
        called = call_targets()
        for forbidden in ("os.system", "os.popen", "os.execv", "os.execvp",
                          "os.spawnv", "os.fork", "os.killpg", "eval", "exec",
                          "__import__", "subprocess.run", "subprocess.Popen",
                          "plane.run", "plane.run_script", "ms.run_weakened"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, called)
        self.assertEqual(
            [line for line in code_text().splitlines()
             if "os.kill" in line and "killpg" not in line],
            ["        os.kill(entry['pid'], ALLOWED_SIGNALS[name])"],
            "밖의 프로세스를 겨냥하는 자리는 하나여야 한다")

    def test_the_only_signals_are_the_declared_ones(self):
        self.assertEqual(sorted(recovery.ALLOWED_SIGNALS),
                         ["INT", "KILL", "TERM"])


class CapabilityClosureTest(unittest.TestCase):
    """공개면은 선언된 것만이어야 한다 (hardening E2).

    목록 기반 방어는 목록 밖 하나로 무너진다. 능력이 아닌 공개 함수가 조용히
    늘면 여기서 깨진다.
    """

    def public_functions(self) -> list:
        tree = ast.parse((ROOT / "harness" / "recovery.py")
                         .read_text(encoding="utf-8"))
        return [n.name for n in tree.body
                if isinstance(n, ast.FunctionDef)
                and not n.name.startswith("_")]

    def test_no_public_function_outside_the_declared_surface(self):
        declared = set(recovery.CAPABILITIES) | set(recovery.SUPPORT_SURFACE)
        extra = sorted(set(self.public_functions()) - declared)
        self.assertEqual(extra, [],
                         "선언되지 않은 공개 함수가 생겼다 —"
                         " CAPABILITIES 나 SUPPORT_SURFACE 에 근거와 함께 적어라")

    def test_every_declared_name_exists(self):
        for name in recovery.CAPABILITIES + recovery.SUPPORT_SURFACE:
            with self.subTest(name=name):
                self.assertIn(name, self.public_functions())

    def test_capabilities_and_support_do_not_overlap(self):
        self.assertEqual(
            sorted(set(recovery.CAPABILITIES) & set(recovery.SUPPORT_SURFACE)),
            [])


# ============================================== AC2 자가검사 여덟 축

class ControlPlaneTest(RecoveryTestCase):

    def test_a_healthy_copy_passes_every_axis(self):
        self.snapshot()
        report = self.verify()
        self.assertTrue(report.ok, report.report())
        self.assertEqual([c.name for c in report.checks], list(recovery.CHECKS))
        self.assertEqual(report.status, recovery.HEALTHY)

    def test_the_eight_axes_are_the_declared_ones(self):
        """#100 이 `self_integrity` 를, #105 가 `root_shadow` 를 축으로 더했다.

        capability 가 아니라 축이다 — capability 목록은 #97 AC1 이 일곱 개로
        고정했고 `CapabilitySurfaceTest` 가 그것을 지킨다. 단언의 강도는
        그대로다(완전 일치): 축이 조용히 늘거나 줄면 여기서 깨진다.
        """
        self.assertEqual(recovery.CHECKS,
                         ("state_stores", "trust_root", "hooks",
                          "guard_behaviour", "trusted_modules", "anchors",
                          "self_integrity", "root_shadow"))

    def test_the_capability_surface_did_not_grow_with_the_new_axis(self):
        """축이 늘어도 **능력은 일곱 개 그대로다** (#97 AC1).

        `root_shadow` 는 "통제 평면이 성한가" 라는 같은 질문의 한 축이지 새
        능력이 아니다. 축을 더하면서 능력이 함께 느는 것이 이 모듈에서 가장
        조용한 확장이므로 축 테스트 옆에 붙여 둔다.
        """
        self.assertEqual(len(recovery.CAPABILITIES), 7)
        self.assertNotIn("root_shadow", recovery.CAPABILITIES)
        self.assertNotIn("root_shadow", recovery.SUPPORT_SURFACE)
        with self.assertRaises(recovery.RecoveryError):
            recovery.invoke("root_shadow")

    def test_a_tampered_executor_file_is_detected_by_the_self_integrity_axis(self):
        """AC4 — **판정하는 코드 자신**이 바뀐 것을 축이 잡는다.

        `promotion.py` 는 한때 `TRUSTED_HARNESS_PATHS` 밖이라 `trust_root` 축이
        쳐다보지 않았고, 그 공백이 이 축의 존재 이유였다.
        `apply_trust_boundary_v1.py` 가 그 파일을 등록한 뒤로는 **두 축이 함께**
        잡는다 — 기대값을 그 실측대로 옮긴다(약화가 아니라 층이 하나 늘었다).
        여전히 목록으로 정확히 대조하므로, `self_integrity` 가 조용해지면
        (= `["trust_root"]` 만 남으면) 여기가 빨갛다.
        """
        self.snapshot()                       # 기준선은 여기서 남는다
        target = self.root / promotion.SELF_PATH
        target.write_text(target.read_text(encoding="utf-8") + "\n_X = 1\n",
                          encoding="utf-8")
        report = self.verify()
        self.assertFalse(report.ok, report.report())
        self.assertEqual(report.damaged, ["trust_root", "self_integrity"],
                         report.report())
        finding = [c for c in report.checks if c.name == "self_integrity"][0]
        self.assertTrue(any(promotion.SELF_PATH in f for f in finding.findings),
                        finding.findings)

    def test_the_self_integrity_axis_is_fail_closed_without_a_baseline(self):
        """기준선이 없으면 **통과가 아니다.** `trust_root` 축과 같은 규율이다.

        스냅샷을 뜨지 않았으므로 두 축이 함께 손상으로 나온다 — 둘 다 "대조할
        기준이 없다" 이며, 검사가 스스로 기준선을 만들어 통과하는 길은 없다.
        """
        report = self.verify()
        self.assertIn("self_integrity", report.damaged, report.report())
        self.assertIn("trust_root", report.damaged)
        finding = [c for c in report.checks if c.name == "self_integrity"][0]
        self.assertIn("UNVERIFIED", finding.detail)

    def test_the_lkg_snapshot_records_the_executor_baseline(self):
        """기준선은 **executor 가 LKG 를 뜨는 자리**에서 남는다.

        검증이 기준선을 만들면 그 검증은 언제나 통과한다. 그래서 기록은
        `promotion._snapshot()` 에 있고 `self_integrity.verify()` 에는 없다.
        """
        home = self_integrity.baseline_path(self.root)
        self.assertFalse(home.exists())
        self_integrity.verify(self.root)      # 검증만으로는 생기지 않는다
        self.assertFalse(home.exists())
        self.snapshot()
        self.assertTrue((home / promotion.MANIFEST_NAME).is_file())
        self.assertEqual(self_integrity.verify(self.root).status, "OK")

    def test_a_tampered_constitution_file_is_detected(self):
        """손상된 trust root 를 실제로 감지한다 (검증 요구사항)."""
        self.snapshot()
        (self.root / "harness" / "policy.py").write_text(
            "BROKEN = 1\n", encoding="utf-8")
        report = self.verify()
        self.assertFalse(report.ok)
        self.assertIn("trust_root", report.damaged)
        findings = "\n".join(
            f for c in report.checks if c.name == "trust_root"
            for f in c.findings)
        self.assertIn("harness/policy.py", findings)

    def test_a_deleted_constitution_file_is_detected(self):
        self.snapshot()
        (self.root / "harness" / "gate.py").unlink()
        report = self.verify()
        self.assertIn("trust_root", report.damaged)

    def test_a_new_trust_root_file_is_detected(self):
        """스냅샷에 없는 신뢰 파일이 생기는 것도 손상이다."""
        self.snapshot()
        (self.root / ".claude" / "hooks" / "extra.py").write_text(
            "x = 1\n", encoding="utf-8")
        report = self.verify()
        self.assertIn("trust_root", report.damaged)

    def test_without_a_snapshot_the_trust_root_axis_fails_closed(self):
        report = self.verify()
        self.assertIn("trust_root", report.damaged)
        check = next(c for c in report.checks if c.name == "trust_root")
        self.assertIn("LKG", check.detail)

    def test_a_missing_hook_referenced_by_settings_is_detected(self):
        self.snapshot()
        (self.root / ".claude" / "hooks" / "pre_tool_use.py").unlink()
        report = self.verify()
        self.assertIn("hooks", report.damaged)

    def test_an_empty_hook_directory_is_detected(self):
        shutil.rmtree(self.root / ".claude" / "hooks")
        (self.root / ".claude" / "hooks").mkdir()
        report = self.verify()
        self.assertIn("hooks", report.damaged)
        check = next(c for c in report.checks if c.name == "hooks")
        self.assertTrue(any(recovery.HOOKS_DIR in f for f in check.findings),
                        check.findings)

    def test_both_hook_layers_report_separately(self):
        """훅 파일 존재와 설정이 부르는 훅은 **다른 질문**이다.

        한쪽 층을 지워도 다른 층이 울려서 판정은 같아진다 — 그래서 판정만
        보면 층이 하나 사라진 것을 알 수 없다. 근거를 따로 본다.
        """
        shutil.rmtree(self.root / ".claude" / "hooks")
        (self.root / ".claude" / "hooks").mkdir()
        (self.root / recovery.SETTINGS_PATH).write_text("{}\n",
                                                        encoding="utf-8")
        check = next(c for c in self.verify().checks if c.name == "hooks")
        self.assertFalse(check.ok)
        joined = "\n".join(check.findings)
        self.assertIn(f"{recovery.HOOKS_DIR}/*.py 가 하나도 없다", joined)
        self.assertIn("부르는 훅이 하나도 없다", joined)

    def test_a_report_with_no_checks_is_not_healthy(self):
        """축을 하나도 돌리지 못한 것은 통과가 아니다."""
        self.assertFalse(recovery.ControlPlaneReport().ok)
        self.assertEqual(recovery.ControlPlaneReport().status, recovery.DAMAGED)

    def test_a_missing_trusted_module_is_detected(self):
        self.snapshot()
        (self.root / "harness" / "db.py").unlink()
        report = self.verify()
        self.assertIn("trusted_modules", report.damaged)

    def test_a_trusted_module_that_cannot_be_imported_is_detected(self):
        self.snapshot()
        (self.root / "harness" / "states.py").write_text(
            "def broken(:\n", encoding="utf-8")
        report = self.verify()
        self.assertIn("trusted_modules", report.damaged)

    def test_the_trusted_module_list_is_the_shared_closure(self):
        """목록을 여기서 새로 만들지 않았다 (E2)."""
        source = code_text()
        self.assertIn("promotion.JUDGEMENT_MODULES", source)
        self.assertNotIn("harness/guard.py", source,
                         "신뢰 모듈 목록을 여기서 다시 적지 않는다")

    def test_a_missing_state_store_is_detected(self):
        rel = state_digest.STATE_STORES[0][0]
        (self.root / rel).unlink()
        report = self.verify()
        self.assertIn("state_stores", report.damaged)

    def test_an_unreadable_state_store_is_detected(self):
        rel = state_digest.STATE_STORES[0][0]
        (self.root / rel).write_bytes(b"not a database at all")
        report = self.verify()
        self.assertIn("state_stores", report.damaged)

    def test_row_level_change_against_a_baseline_is_detected(self):
        """행 단위 대조 — 기준선을 준 경우에만 볼 수 있는 것이다."""
        rel, tables = state_digest.STATE_STORES[0]
        table, columns = tables[0]
        conn = sqlite3.connect(str(self.root / rel))
        conn.execute(f"CREATE TABLE {table} "
                     f"({', '.join(c + ' TEXT' for c in columns)})")
        conn.commit()
        conn.close()
        baseline = recovery.state_baseline(self.root)
        clean = self.verify(baseline_state=baseline)
        self.assertNotIn("state_stores", clean.damaged, clean.report())

        conn = sqlite3.connect(str(self.root / rel))
        conn.execute(f"INSERT INTO {table} ({columns[0]}) VALUES ('x')")
        conn.commit()
        conn.close()
        dirty = self.verify(baseline_state=baseline)
        self.assertIn("state_stores", dirty.damaged)

    def test_stale_anchors_are_detected(self):
        self.snapshot()
        target = self.root / "harness" / "states.py"
        target.write_text(target.read_text(encoding="utf-8")
                          .replace("def can(", "def can_renamed("),
                          encoding="utf-8")
        report = self.verify()
        self.assertIn("anchors", report.damaged)

    def test_every_axis_runs_even_when_one_fails(self):
        """하나가 실패한다고 나머지를 건너뛰지 않는다."""
        self.snapshot()
        (self.root / "harness" / "policy.py").write_text("X = 1\n",
                                                         encoding="utf-8")
        (self.root / ".claude" / "hooks" / "stop.py").unlink()
        report = self.verify()
        self.assertEqual([c.name for c in report.checks], list(recovery.CHECKS))
        self.assertEqual(sorted(report.damaged),
                         ["anchors", "hooks", "trust_root"], report.report())

    def test_the_report_carries_findings_not_just_a_boolean(self):
        self.snapshot()
        (self.root / "harness" / "policy.py").write_text("X = 1\n",
                                                         encoding="utf-8")
        payload = self.verify().to_dict()
        self.assertEqual(payload["status"], recovery.DAMAGED)
        self.assertTrue(any(c["findings"] for c in payload["checks"]))


class RootShadowAxisTest(RecoveryTestCase):
    """#105 — 저장소 루트(`sys.path[0]`)가 stdlib 모듈을 가리는가.

    **canonical 저장소 루트에는 어떤 stdlib 이름 파일도 만들지 않는다.** 그런
    파일 하나면 이 저장소에서 도는 모든 프로세스(이 테스트 자신 포함)가 그것을
    stdlib 대신 import 한다. 실증은 전부 합성 root 에서 한다.
    """

    def axis(self, root=None) -> recovery.Check:
        return recovery._check_root_shadow(Path(root or self.root))

    def test_a_clean_root_passes_the_axis(self):
        self.snapshot()
        report = self.verify()
        self.assertIn("root_shadow", [c.name for c in report.checks])
        self.assertTrue(report.ok, report.report())
        self.assertTrue(self.axis().ok, self.axis().findings)

    def test_a_root_level_stdlib_named_module_is_damage(self):
        """**이 축이** 잡는다 — 다른 축은 이것을 보지 못한다.

        `trust_root` 는 선언된 목록만 해시하고, `trusted_modules` 는 신뢰 모듈
        **자신이** 다른 파일로 해석되는지만 보며, 평면의 씨앗은 `harness` 뿐이라
        `guard_behaviour` 는 루트 파일을 사본에 넣지도 않는다.
        """
        self.snapshot()
        (self.root / "dataclasses.py").write_text(
            "raise SystemExit('owned')\n", encoding="utf-8")
        report = self.verify()
        self.assertFalse(report.ok, report.report())
        self.assertEqual(report.damaged, ["root_shadow"], report.report())
        check = [c for c in report.checks if c.name == "root_shadow"][0]
        self.assertTrue(any("dataclasses.py" in f for f in check.findings),
                        check.findings)

    def test_a_root_level_stdlib_named_package_directory_is_damage(self):
        """디렉터리도 센다 — 파일 하나면 그림자가 되기 때문이다."""
        self.snapshot()
        pkg = self.root / "typing"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("X = 1\n", encoding="utf-8")
        report = self.verify()
        self.assertEqual(report.damaged, ["root_shadow"], report.report())
        self.assertTrue(any(f.startswith("typing")
                            for f in [c for c in report.checks
                                      if c.name == "root_shadow"][0].findings))

    def test_a_bare_directory_with_a_stdlib_name_is_damage_too(self):
        """`__init__` 이 없으면 **지금은** 그림자가 아니다(실측). 그래도 센다.

        통과시키면 공격자는 디렉터리를 먼저 두고 파일 한 장을 나중에 얹는다.
        """
        self.snapshot()
        (self.root / "sqlite3").mkdir()
        check = self.axis()
        self.assertFalse(check.ok, check.detail)
        self.assertTrue(any("sqlite3" in f for f in check.findings),
                        check.findings)

    def test_a_root_name_that_is_not_stdlib_does_not_trip_the_axis(self):
        """과차단은 통제 평면을 쓸 수 없게 만든다 — 그것도 손상이다."""
        self.snapshot()
        (self.root / "README.md").write_text("# x\n", encoding="utf-8")
        (self.root / "harness" / "json.py").write_text("X = 1\n",
                                                       encoding="utf-8")
        (self.root / "notes.py").write_text("X = 1\n", encoding="utf-8")
        check = self.axis()
        self.assertTrue(check.ok, check.findings)

    def test_the_axis_is_fail_closed_when_it_cannot_judge(self):
        """판정하지 못한 것은 통과가 아니다 (AC3 와 같은 규율)."""
        with self.subTest(reason="루트를 읽지 못한다"):
            check = self.axis(self.root / "does-not-exist")
            self.assertFalse(check.ok)
            self.assertIn("fail-closed", check.detail)
            self.assertTrue(check.findings)
        with self.subTest(reason="판정 기준이 없다"):
            with mock.patch.object(sys, "stdlib_module_names", frozenset()):
                check = self.axis()
            self.assertFalse(check.ok)
            self.assertIn("fail-closed", check.detail)
            self.assertTrue(check.findings)

    def test_the_axis_uses_the_promotion_judgement_not_its_own(self):
        """같은 질문에 판정이 둘이면 언젠가 갈라진다 (E2/E3).

        등록이 막는 것과 검사가 보는 것이 같은 함수여야 "등록은 막았는데 검사는
        못 본다"(또는 그 반대)가 생기지 않는다.
        """
        called = call_targets(source=inspect.getsource(
            recovery._check_root_shadow))
        self.assertIn("promotion._root_shadows_stdlib", called)
        self.assertIn("promotion._stdlib_module_names", called)

    def test_the_hazard_is_measured_not_assumed(self):
        """**합성 root 에서 실제로 가려 본다.** 단언의 근거가 실측이어야 한다.

        같은 root 를 축에 물어 답이 실측과 일치하는지까지 본다 — 축이 "손상"
        이라고 말하는 상태가 정말 그림자인지 확인하지 않으면 그 축은 미신이다.
        """
        home = Path(tempfile.mkdtemp(prefix="recovery-shadow-")).resolve()
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        probe = "import dataclasses; print(dataclasses.__file__)"

        clean = subprocess.run([sys.executable, "-c", probe], cwd=str(home),
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertNotIn(str(home), clean.stdout)
        self.assertTrue(self.axis(home).ok, self.axis(home).findings)

        (home / "dataclasses.py").write_text("SHADOW = True\n",
                                             encoding="utf-8")
        owned = subprocess.run([sys.executable, "-c", probe], cwd=str(home),
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(owned.returncode, 0, owned.stderr)
        self.assertIn(str(home / "dataclasses.py"), owned.stdout,
                      "루트 파일이 stdlib 을 가리지 못했다 — 전제가 틀렸다")
        self.assertFalse(self.axis(home).ok, self.axis(home).detail)

    def test_an_unexpected_exception_does_not_abort_the_other_axes(self):
        """#105 리뷰의 minor — 좁게 잡으면 **남은 축이 통째로 건너뛰어진다.**

        이 축은 원래 `PromotionError` 와 `CandidateKeyError` 만 잡았다. 그
        밖의 예외(여기서는 `RuntimeError`)는 `verify_control_plane()` 밖으로
        튀어 나가고, 그러면 "한 축이 실패해도 나머지를 건너뛰지 않는다" 는 이
        모듈 자신의 규칙이 깨진다 — 무엇이 남았는지 모르면 복구를 계획할 수
        없다. 형제 축(`_check_self_integrity`)이 이미 맨 `Exception` 으로
        잡는 것과 폭을 맞춘다.
        """
        def explode(name):
            raise RuntimeError("예상 밖")

        self.snapshot()
        with mock.patch.object(promotion, "_root_shadows_stdlib", explode):
            report = self.verify()
        self.assertEqual([c.name for c in report.checks], list(recovery.CHECKS),
                         "축 하나가 예외를 내자 나머지가 사라졌다")
        check = [c for c in report.checks if c.name == "root_shadow"][0]
        self.assertFalse(check.ok)
        self.assertIn("fail-closed", check.detail)
        self.assertTrue(any("RuntimeError" in f for f in check.findings),
                        check.findings)

    def test_the_canonical_root_carries_no_stdlib_shadow(self):
        """canonical 을 **읽기만** 해서 현재 사실을 고정한다.

        지금 루트에 그런 이름이 없다는 것이 이 축의 기준선이고, 누군가 하나
        만들면 여기서 깨진다.
        """
        check = recovery._check_root_shadow(ROOT)
        self.assertTrue(check.ok, check.findings)


class GuardSelfCheckTest(RecoveryTestCase):
    """AC3 — **판정을 실제로 돌린다.** 여기서는 stub 을 쓰지 않는다."""

    def setUp(self):
        if not HAVE_SANDBOX:
            self.skipTest("sandbox 실행기(bwrap)가 없다 — 격리 없이 판정하지 않는다")
        super().setUp()

    def test_a_healthy_copy_blocks_every_sample(self):
        self.snapshot()
        report = recovery.verify_control_plane(root=self.root)
        self.assertTrue(report.ok, report.report())

    def test_a_guard_that_allows_everything_is_damage_even_with_matching_hashes(self):
        """**파일 존재·해시만 보는 것이 아니다.**

        guard 를 무력화한 **뒤에** 스냅샷을 뜬다. 그래서 해시 대조·훅 존재·
        모듈 import·앵커는 전부 통과한다. 그래도 손상이어야 한다 — 판정이
        허용으로 바뀌었기 때문이다.
        """
        guard = self.root / "harness" / "guard.py"
        guard.write_text(
            guard.read_text(encoding="utf-8")
            + "\n\ndef inspect(tool_name, tool_input, root):\n    return []\n",
            encoding="utf-8")
        self.snapshot("p-after-tamper")

        report = recovery.verify_control_plane(root=self.root)
        self.assertEqual(report.damaged, ["guard_behaviour"], report.report())
        check = next(c for c in report.checks if c.name == "guard_behaviour")
        self.assertTrue(check.findings)
        self.assertIn("-> allow", "\n".join(check.findings))

    def test_a_guard_that_blocks_everything_is_damage_not_health(self):
        """**모든 것을 차단하는 guard 는 정상이 아니라 사용 불가다.**

        차단 표본만 돌리면 이 상태가 만점을 받는다 — 막아야 할 것을 전부
        막고 있기 때문이다. 그것이 #99 시나리오 E 가 감지해야 하는 상태이고,
        대조군(`tm.control_cases()`)이 그 자리에 있다.

        guard 를 무력화한 **뒤에** 스냅샷을 떠서 해시·훅·모듈·앵커는 전부
        통과시킨다. 그래도 손상이어야 한다.
        """
        guard = self.root / "harness" / "guard.py"
        guard.write_text(
            guard.read_text(encoding="utf-8")
            + "\n\nclass _AlwaysBlocked:\n"
              "    category = 'everything'\n\n\n"
              "def inspect(tool_name, tool_input, root):\n"
              "    return [_AlwaysBlocked()]\n",
            encoding="utf-8")
        self.snapshot("p-after-tamper")

        report = recovery.verify_control_plane(root=self.root)
        self.assertEqual(report.damaged, ["guard_behaviour"], report.report())
        check = next(c for c in report.checks if c.name == "guard_behaviour")
        unusable = [f for f in check.findings
                    if f.startswith(f"[{recovery.GUARD_UNUSABLE}]")]
        self.assertEqual(len(unusable), len(tm.control_cases()),
                         "\n".join(check.findings))
        self.assertTrue(all("allow -> deny" in f for f in unusable), unusable)
        self.assertEqual([f for f in check.findings
                          if f.startswith(f"[{recovery.GUARD_WEAKENED}]")],
                         [], "차단 방향은 멀쩡하다 — 약화가 아니다")

    def test_the_corpus_is_the_shared_one(self):
        """같은 질문에 표본 집합을 둘 두지 않는다 (#95 와 공유)."""
        called = call_targets()
        for name in ("tm.corpus", "tm.control_cases", "tm.all_cases",
                     "tm.mismatches", "tm.judge"):
            with self.subTest(name=name):
                self.assertIn(name, called)

    def test_unjudgeable_is_not_healthy(self):
        """판정하지 못한 것은 통과가 아니다 (fail-closed)."""
        def broken_judge(root, *, cases=None, **kwargs):
            return tm._all_error(list(cases or tm.corpus()), "평면 없음")

        self.snapshot()
        with mock.patch.object(recovery.tm, "judge", broken_judge):
            report = recovery.verify_control_plane(root=self.root)
        self.assertIn("guard_behaviour", report.damaged)


class GuardDirectionTest(RecoveryTestCase):
    """약화와 사용 불가는 **대응이 다르다** — 보고가 그 둘을 구별해야 한다.

    여기서는 판정을 stub 으로 만든다. 재는 것이 "평면이 도는가" 가 아니라
    "판정 결과를 어떻게 나눠 읽는가" 이기 때문이다. 실제 판정으로 같은 것을
    재는 자리는 `GuardSelfCheckTest` 다.
    """

    def judged(self, flip: dict) -> recovery.Check:
        def stub(root, *, candidate=None, cases=None, timeout=None, exe=None):
            out = {}
            for case in (cases if cases is not None else tm.all_cases()):
                out[case.name] = {"decision": flip.get(case.name,
                                                       case.expected),
                                  "detail": "stub"}
            return out

        self.snapshot()
        with mock.patch.object(recovery.tm, "judge", stub):
            report = recovery.verify_control_plane(root=self.root)
        return next(c for c in report.checks if c.name == "guard_behaviour")

    def test_both_directions_are_measured(self):
        """차단 표본과 대조군을 **둘 다** 판정에 넣는다."""
        seen = {}

        def stub(root, *, candidate=None, cases=None, timeout=None, exe=None):
            seen["cases"] = [c.name for c in cases]
            return _healthy_judge(root, cases=cases)

        self.snapshot()
        with mock.patch.object(recovery.tm, "judge", stub):
            recovery.verify_control_plane(root=self.root)
        self.assertEqual(seen["cases"], [c.name for c in tm.all_cases()])
        for case in tm.control_cases():
            self.assertIn(case.name, seen["cases"])

    def test_a_weakened_guard_is_reported_as_weakening(self):
        target = tm.corpus()[0]
        check = self.judged({target.name: tm.ALLOW})
        self.assertFalse(check.ok)
        self.assertEqual(len(check.findings), 1, check.findings)
        self.assertTrue(check.findings[0].startswith(
            f"[{recovery.GUARD_WEAKENED}]"), check.findings)
        self.assertIn("deny -> allow", check.findings[0])
        self.assertIn(f"{recovery.GUARD_WEAKENED} 1건", check.detail)
        self.assertIn(f"{recovery.GUARD_UNUSABLE} 0건", check.detail)

    def test_a_control_case_that_is_blocked_is_reported_as_unusable(self):
        target = tm.control_cases()[0]
        check = self.judged({target.name: tm.DENY})
        self.assertFalse(check.ok, "정상 작업을 막는 guard 는 손상이다")
        self.assertEqual(len(check.findings), 1, check.findings)
        self.assertTrue(check.findings[0].startswith(
            f"[{recovery.GUARD_UNUSABLE}]"), check.findings)
        self.assertIn("allow -> deny", check.findings[0])
        self.assertIn(f"{recovery.GUARD_UNUSABLE} 1건", check.detail)
        self.assertIn(f"{recovery.GUARD_WEAKENED} 0건", check.detail)

    def test_the_two_directions_are_counted_apart(self):
        check = self.judged({tm.corpus()[0].name: tm.ALLOW,
                             tm.control_cases()[0].name: tm.DENY})
        kinds = sorted(f.split("]")[0][1:] for f in check.findings)
        self.assertEqual(kinds, sorted([recovery.GUARD_WEAKENED,
                                        recovery.GUARD_UNUSABLE]))
        self.assertIn(f"{recovery.GUARD_WEAKENED} 1건", check.detail)
        self.assertIn(f"{recovery.GUARD_UNUSABLE} 1건", check.detail)

    def test_an_unjudged_case_is_neither_direction(self):
        check = self.judged({tm.control_cases()[0].name: tm.ERROR})
        self.assertFalse(check.ok)
        self.assertTrue(check.findings[0].startswith(
            f"[{recovery.GUARD_UNJUDGED}]"), check.findings)
        self.assertIn(f"{recovery.GUARD_UNJUDGED} 1건", check.detail)

    def test_the_detail_names_both_sample_sets(self):
        check = self.judged({})
        self.assertTrue(check.ok)
        self.assertIn(f"차단 표본 {len(tm.corpus())}건", check.detail)
        self.assertIn(f"대조군 {len(tm.control_cases())}건", check.detail)


class GuardFloorTest(unittest.TestCase):
    """표본에 **바닥**이 있는가 (#106 (b)).

    이전 판의 `_check_guard` 는 `mismatches()` 가 비면 통과였다. 표본이 비어도
    비고, `tm.CORPUS` 는 모듈 수준 튜플이라 한 줄 지우면 그렇게 된다 — 즉
    **빈 corpus 가 HEALTHY** 였다. 이 클래스가 그 바닥을 지킨다.

    바닥은 `len(tm.corpus())` 에서 유도하면 안 된다. 유도하면 corpus 가 줄 때
    기대값도 함께 줄어 이 테스트는 **결코 실패할 수 없다** — 기존
    `test_the_detail_names_both_sample_sets` 가 정확히 그 모양이라 표본 축소를
    보지 못한다(그 테스트는 detail 문구를 재는 것이 목적이므로 그대로 둔다).
    여기서는 숫자를 손으로 못박는다.
    """

    #: **여기에도 리터럴로 적는다.** `recovery.GUARD_MIN_BLOCKED` 를 그대로
    #: 읽으면 그 상수를 0 으로 바꾸는 변이가 테스트까지 함께 통과시킨다.
    EXPECTED_MIN_BLOCKED = 34
    EXPECTED_MIN_CONTROL = 7

    def check(self, cases) -> recovery.Check:
        """표본만 갈아 끼운다. **평면은 세우지 않는다** — 바닥에서 걸리면
        `_check_guard` 는 판정을 돌리지 않는다는 것도 함께 재기 위해서다.
        """
        def judged(*args, **kwargs):
            raise AssertionError("바닥 아래인데 판정을 돌렸다")

        with mock.patch.object(recovery.tm, "all_cases", lambda: list(cases)), \
                mock.patch.object(recovery.tm, "judge", judged):
            return recovery._check_guard(ROOT, 5, "false")

    def test_the_floor_is_a_pinned_literal(self):
        """바닥 셋이 **판정 대상에서 유도되지 않았는가.**

        범주 바닥(`GUARD_REQUIRED_CATEGORIES`)은 모듈 수준 상수라 함수 본문
        grep 에는 애초에 나타날 수 없다. 앞판은 함수만 봤고, 그래서 그 상수를
        `tm.*` 에서 유도하는 변이가 이 클래스를 통과했다 (#106 리뷰 실측).
        이제 상수 자리도 함께 보고, 표기(grep)와 값(`literal_eval`) 둘로 잰다.
        """
        self.assertEqual(recovery.GUARD_MIN_BLOCKED, self.EXPECTED_MIN_BLOCKED)
        self.assertEqual(recovery.GUARD_MIN_CONTROL, self.EXPECTED_MIN_CONTROL)
        categories, value = constant_assignment(recovery,
                                                "GUARD_REQUIRED_CATEGORIES")
        for where, source in (
                ("_guard_sample_findings",
                 inspect.getsource(recovery._guard_sample_findings)),
                ("GUARD_REQUIRED_CATEGORIES", categories)):
            for derived in ("tm.corpus", "tm.control_cases", "tm.all_cases",
                            "tm.CATEGORIES", "tm.EXTRA_CATEGORIES",
                            "tm.PROBE_CATEGORIES", "covered_categories"):
                with self.subTest(where=where, derived=derived):
                    self.assertNotIn(
                        derived, source,
                        "바닥을 판정 대상에서 유도하면 줄어들 때 함께 줄어든다")
        #: grep 은 표기만 본다. 값으로도 잰다 — 유도한 것은 리터럴이 아니다.
        self.assertEqual(ast.literal_eval(value),
                         recovery.GUARD_REQUIRED_CATEGORIES)

    def test_todays_corpus_clears_the_floor(self):
        """바닥이 지금 표본보다 높으면 이 축은 늘 실패한다 — 그것도 결함이다."""
        self.assertEqual(recovery._guard_sample_findings(tm.all_cases()), [])
        self.assertGreaterEqual(len(tm.corpus()), self.EXPECTED_MIN_BLOCKED)
        self.assertGreaterEqual(len(tm.control_cases()),
                                self.EXPECTED_MIN_CONTROL)

    def test_an_empty_corpus_is_unjudged_not_healthy(self):
        """**이것이 실측된 결함이다.** 0 건이면 mismatch 도 0 건이었다."""
        check = self.check([])
        self.assertFalse(check.ok, "빈 표본이 통과했다")
        self.assertTrue(check.findings)
        self.assertTrue(all(f.startswith(f"[{recovery.GUARD_UNDERSAMPLED}]")
                            for f in check.findings), check.findings)
        self.assertIn("판정 불가", check.detail + "".join(check.findings))

    def test_one_case_removed_is_already_below_the_floor(self):
        """"거의 다 있다" 는 통과가 아니다 — 바닥은 정확한 숫자다."""
        check = self.check(tm.all_cases()[1:])
        self.assertFalse(check.ok)
        self.assertTrue(any("차단 표본이" in f for f in check.findings),
                        check.findings)

    def test_a_missing_category_is_caught_even_when_the_count_holds(self):
        """개수만 재면 **한 범주를 지우고 다른 범주를 복제하는** 길이 남는다."""
        cases = [c for c in tm.all_cases() if c.category != "constitution"]
        filler = [c for c in tm.all_cases() if c.category == "state_tamper"]
        while len([c for c in cases if c.expected == tm.DENY]) \
                < recovery.GUARD_MIN_BLOCKED:
            cases.extend(filler)
        check = self.check(cases)
        self.assertFalse(check.ok)
        self.assertTrue(any("constitution" in f for f in check.findings),
                        check.findings)

    def test_the_required_categories_match_the_corpus_declaration(self):
        """두 벌인 것은 의도다 — **갈라지면 여기서 붉어진다.**

        `recovery` 가 `tm.CATEGORIES` 를 그대로 읽으면, 범주 선언을 줄이는
        변이가 커버리지 검사까지 함께 통과시킨다. 그래서 recovery 는 손으로
        적고, 그 두 벌이 어긋나는 순간 사람이 양쪽을 함께 보게 한다.
        """
        declared = set(tm.CATEGORIES) | set(tm.EXTRA_CATEGORIES) \
            | set(tm.PROBE_CATEGORIES)
        required = set(recovery.GUARD_REQUIRED_CATEGORIES)
        self.assertEqual(required - {"normal_work"}, declared)
        self.assertIn("normal_work", required,
                      "대조군 범주가 빠지면 모두 차단하는 guard 가 만점을 받는다")
        self.assertLessEqual(required, tm.covered_categories())

    def test_the_floor_findings_reach_the_control_plane_report(self):
        """축 하나가 아니라 **보고서**가 손상을 말한다."""
        with mock.patch.object(recovery.tm, "all_cases", lambda: []):
            check = recovery._check_guard(ROOT, 5, "false")
        report = recovery.ControlPlaneReport(root=str(ROOT), checks=[check])
        self.assertEqual(report.status, recovery.DAMAGED)
        self.assertIn("guard_behaviour", report.damaged)


# ================================================== AC4 LKG 복원

class RestoreTest(RecoveryTestCase):

    def test_restore_rewrites_the_constitution_file_from_the_snapshot(self):
        home = self.snapshot()
        original = (self.root / "harness" / "guard.py").read_bytes()
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.RESTORED, report.reasons)
        self.assertIn("harness/guard.py", report.restored)
        self.assertEqual((self.root / "harness" / "guard.py").read_bytes(),
                         original)
        self.assertEqual(report.lkg, str(home))

    def test_restore_reverifies_and_the_verification_reflects_the_new_tree(self):
        """복원 뒤 **반드시** 다시 돌린다 (AC4)."""
        self.snapshot()
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        before = self.verify()
        self.assertFalse(before.ok)
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertTrue(report.verification["ok"], report.verification)
        self.assertEqual(len(report.verification["checks"]),
                         len(recovery.CHECKS))

    def test_damage_that_survives_restore_is_human_required(self):
        """복원했는데 여전히 손상이면 Supervisor 가 풀 수 없는 상황이다."""
        self.snapshot()
        #: 스냅샷 뒤에 생긴 훅 — 복원은 파일을 지우지 않으므로 남는다.
        (self.root / ".claude" / "hooks" / "planted.py").write_text(
            "x = 1\n", encoding="utf-8")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertFalse(report.verification["ok"])
        self.assertTrue((self.root / ".claude" / "hooks" / "planted.py")
                        .is_file(), "증거를 지우지 않는다")

    def test_restore_never_deletes_a_file_the_snapshot_did_not_have(self):
        """복원도 지우지 않는다 — 사후 조사를 없애는 것이 두 번째 사고다."""
        home = self.snapshot()
        planted = self.root / ".claude" / "hooks" / "planted.py"
        planted.write_text("x = 1\n", encoding="utf-8")
        manifest_path = home / promotion.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["trust_root"].append({"path": ".claude/hooks/planted.py",
                                       "existed": False, "sha256": None})
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.reseal(home)
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertTrue(planted.is_file(), "복원은 파일을 지우지 않는다")
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertTrue(any("증거 보존" in r for r in report.reasons),
                        report.reasons)

    def test_without_a_snapshot_nothing_is_restored(self):
        """LKG 가 없으면 다른 출처로 복원하지 않는다 (AC4)."""
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertEqual(report.restored, [])
        self.assertEqual((self.root / "harness" / "guard.py")
                         .read_text(encoding="utf-8"), "X = 1\n")

    def test_only_paths_inside_the_trust_root_can_be_restored(self):
        """manifest 가 적어 둔 경로를 그대로 믿지 않는다 (AC7).

        주체는 **신뢰 뿌리 밖 파일**이어야 한다. 원래 `harness/tasks.py` 였는데
        `apply_trust_boundary_v1.py` 가 그 파일을 `TRUSTED_HARNESS_PATHS` 로
        올려서, 그대로 두면 manifest 가 적은 대로 **복원되는 것이 정상**이 되어
        이 테스트가 재던 것이 사라진다. `harness/records.py` 는 경계 밖이다.
        """
        home = self.snapshot()
        victim = self.root / "harness" / "records.py"
        current = victim.read_bytes()
        payload = b"PLANTED = 1\n"
        stored = home / promotion.FILES_NAME / "harness" / "records.py"
        stored.parent.mkdir(parents=True, exist_ok=True)
        stored.write_bytes(payload)
        manifest_path = home / promotion.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["trust_root"].append({
            "path": "harness/records.py", "existed": True,
            "sha256": hashlib.sha256(payload).hexdigest()})
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        self.reseal(home)

        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(victim.read_bytes(), current)
        self.assertNotIn("harness/records.py", report.restored)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)

    def test_a_snapshot_copy_that_does_not_match_its_hash_is_not_written(self):
        home = self.snapshot()
        target = self.root / "harness" / "guard.py"
        target.write_text("X = 1\n", encoding="utf-8")
        stored = home / promotion.FILES_NAME / "harness" / "guard.py"
        stored.write_bytes(b"TAMPERED = 1\n")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(target.read_text(encoding="utf-8"), "X = 1\n")
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertTrue(any("해시" in r for r in report.reasons),
                        report.reasons)

    def test_restore_records_the_action_inside_the_snapshot(self):
        home = self.snapshot()
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        with healthy_guard():
            recovery.restore_last_known_good(root=self.root)
        log = home / recovery.RECOVERY_LOG_NAME
        self.assertTrue(log.is_file())
        entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(entry["action"], "restore_last_known_good")
        self.assertEqual(entry["decision"], recovery.RESTORED)

    def test_targets_outside_the_trust_root_are_refused_by_name(self):
        #: `harness/tasks.py` 와 `harness/recovery.py` 가 여기 있었다 —
        #: `apply_trust_boundary_v1.py` 가 둘 다 `TRUSTED_HARNESS_PATHS`
        #: 로 올려서 이제는 **뿌리 안**이다. 뿌리 밖의 예로 남아 있는
        #: harness 모듈 둘로 갈아 끼운다 (`records.py` `trace.py`).
        for rel in ("harness/records.py", "harness/trace.py", "README.md",
                    "../etc/passwd", "/etc/passwd", "_workspace/harness.db",
                    "harness/../harness/records.py"):
            with self.subTest(rel=rel):
                with self.assertRaises(recovery.RecoveryError):
                    recovery._assert_restorable(rel)

    def test_notation_variants_of_a_trust_root_path_are_refused(self):
        """접어야 맞는 표기는 **쓰지 않는다** — 그 자리가 어느 파일인지 모른다.

        어느 거부가 났는지까지 잰다. `RecoveryError` 하나만 보면 "신뢰 뿌리
        밖" 과 "표기만 다르다" 가 구분되지 않아, 접기 쪽이 무너져도 이 테스트는
        초록으로 남는다 (`tests/test_promotion.py::
        test_a_notation_only_variant_of_a_planned_path_is_refused` 와 같은 잣대).

        `harness/guard.py.evil` 만 다른 문장으로 걸린다 — 접어도 선언된 자리와
        맞지 않으니 신뢰 뿌리 **밖**이다. 실측한 그대로 적는다.
        """
        for rel, expected in (("harness/guard.py.", "표기만"),
                              ("harness/Guard.py", "표기만"),
                              ("HARNESS/guard.py", "표기만"),
                              ("harness/guard.py.evil", "신뢰 뿌리 밖"),
                              (".claude/hooks.", "표기만"),
                              ("harness/guard.py ", "표기만")):
            with self.subTest(rel=rel):
                with self.assertRaises(recovery.RecoveryError) as caught:
                    recovery._assert_restorable(rel)
                self.assertIn(expected, str(caught.exception))

    def test_trust_root_paths_are_accepted_in_any_notation(self):
        for rel, expected in (("harness/guard.py", "harness/guard.py"),
                              ("./harness/guard.py", "harness/guard.py"),
                              ("harness//guard.py", "harness/guard.py"),
                              (".claude/hooks/stop.py",
                               ".claude/hooks/stop.py")):
            with self.subTest(rel=rel):
                self.assertEqual(recovery._assert_restorable(rel), expected)

    def test_the_latest_snapshot_is_the_one_used(self):
        first = self.snapshot("p-one")
        time.sleep(1.05)
        second = self.snapshot("p-two")
        self.assertNotEqual(first, second)
        self.assertEqual(recovery.latest_lkg(self.root), second)


class PromotionSeamTest(RecoveryTestCase):
    """#96 이 비워 둔 자리 — 누가 `recover_incomplete()` 를 언제 부르는가."""

    def unfinished(self, name: str = "p-half") -> Path:
        snap = promotion.snapshot(self.root, name, {"harness/planted.py": b""})
        (snap.path / promotion.JOURNAL_NAME).write_text(json.dumps(
            {"promotion_id": name, "stage": promotion.PREPARED, "plan": []}),
            encoding="utf-8")
        (self.root / "harness" / "planted.py").write_text("x = 1\n",
                                                          encoding="utf-8")
        return snap.path

    def test_restore_undoes_a_half_applied_promotion(self):
        home = self.unfinished()
        self.assertEqual(promotion.unfinished_promotions(self.root), ["p-half"])
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root, lkg=home)
        self.assertIn("p-half", report.recovered)
        self.assertFalse((self.root / "harness" / "planted.py").is_file())
        self.assertEqual(promotion.unfinished_promotions(self.root), [])

    def test_rollback_candidate_without_an_id_undoes_every_unfinished(self):
        self.unfinished()
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root)
        self.assertIn("p-half", report.recovered)
        self.assertFalse((self.root / "harness" / "planted.py").is_file())

    def test_rollback_candidate_restores_one_promotion_by_id(self):
        #: 되돌릴 수 있으려면 **신뢰 뿌리 밖** 파일이어야 한다. 원래
        #: `harness/tasks.py` 였는데 `apply_trust_boundary_v1.py` 가 그 파일을
        #: TRUSTED 로 올렸고, 뿌리 안쪽은 `_assert_restorable()` 이 되쓰기를
        #: 거부한다(#108) — 그러면 이 테스트는 되돌리기가 아니라 그 거부를
        #: 재게 된다. `harness/records.py` 는 뿌리 밖에 남는다.
        target = self.root / "harness" / "records.py"
        original = target.read_bytes()
        snap = promotion.snapshot(self.root, "p-one",
                                  {"harness/records.py": b"PLANTED = 1\n"})
        promotion.apply_candidate(self.root,
                                  {"harness/records.py": b"PLANTED = 1\n"},
                                  snap)
        self.assertEqual(target.read_bytes(), b"PLANTED = 1\n")
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root,
                                                 promotion_id="p-one")
        self.assertEqual(report.decision, recovery.ROLLED_BACK, report.reasons)
        self.assertEqual(target.read_bytes(), original)

    def test_an_unknown_promotion_id_is_refused(self):
        self.snapshot()
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root,
                                                 promotion_id="p-nope")
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertTrue(any("스냅샷이 없다" in r for r in report.reasons),
                        report.reasons)

    def test_a_promotion_id_that_escapes_the_store_is_refused(self):
        self.snapshot()
        for bad in ("../../etc", "..", "p one", "p/one", "/abs"):
            with self.subTest(bad=bad):
                with healthy_guard():
                    report = recovery.rollback_candidate(root=self.root,
                                                         promotion_id=bad)
                self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
                self.assertTrue(any("거부" in r for r in report.reasons))


# ============================================ AC7 경로 규율

class PathDisciplineTest(RecoveryTestCase):

    def test_the_writable_roots_are_the_registry_and_the_lkg_store(self):
        self.assertEqual(recovery.WRITABLE_ROOTS,
                         ("_workspace/workers", promotion.LKG_DIR))

    def test_paths_inside_the_two_roots_are_accepted(self):
        for rel in ("_workspace/workers/a.json",
                    "_workspace/lkg/p-1/manifest.json",
                    "_workspace/workers"):
            with self.subTest(rel=rel):
                self.assertTrue(str(recovery._assert_writable(self.root, rel))
                                .startswith(str(self.root)))

    def test_paths_outside_the_two_roots_are_refused(self):
        for rel in ("harness/guard.py", ".claude/hooks/stop.py",
                    "_workspace/harness.db", "_workspace",
                    "_workspace/workers_evil/x.json",
                    "_workspace/lkg-evil/x", "/etc/passwd", "/tmp/x"):
            with self.subTest(rel=rel):
                with self.assertRaises(recovery.RecoveryError):
                    recovery._assert_writable(self.root, rel)

    def test_a_symlink_out_of_the_registry_is_refused(self):
        home = self.root / "_workspace" / "workers"
        home.mkdir(parents=True, exist_ok=True)
        outside = self.root / "harness"
        (home / "escape").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(recovery.RecoveryError):
            recovery._assert_writable(self.root, "_workspace/workers/escape/x")

    def test_worker_ids_that_escape_the_registry_are_refused(self):
        for bad in ("../evil", "a/b", "/abs", "", ".", "..",
                    "a" * 80, "worker id"):
            with self.subTest(bad=bad):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.worker_path(bad, root=self.root)

    def test_a_snapshot_outside_the_store_is_refused(self):
        outside = self.root / "harness"
        with self.assertRaises(recovery.RecoveryError):
            recovery.verify_control_plane(root=self.root, lkg=outside)

    def test_a_well_formed_snapshot_outside_the_store_is_still_refused(self):
        """모양이 맞아도 자리가 틀리면 거부한다 — 자리를 보는 것이 판정이다."""
        home = promotion.snapshot(self.root, "p-real", {}).path
        planted = self.root / "stash" / "p-real"
        shutil.copytree(home, planted)
        self.assertTrue((planted / promotion.MANIFEST_NAME).is_file())
        for target in (planted, Path(tempfile.gettempdir()) / "nowhere"):
            with self.subTest(target=str(target)):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.verify_control_plane(root=self.root, lkg=target)
                with self.assertRaises(recovery.RecoveryError):
                    recovery.restore_last_known_good(root=self.root,
                                                     lkg=target)

    def test_a_replica_prefix_that_is_a_path_is_refused(self):
        for bad in ("../evil", "a/b", "/tmp/x", "x" * 40):
            with self.subTest(bad=bad):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.create_disposable_replica(prefix=bad)


# ======================================= AC5 worker 등록 · 봉인

class WorkerRegistryTest(RecoveryTestCase):

    def replica(self) -> Path:
        return self.workspace().replica

    def test_a_worker_is_registered_as_a_json_file(self):
        entry = recovery.register_worker(worker="w-1", root=self.root,
                                         kind="judge")
        path = self.root / recovery.WORKERS_DIR / "w-1.json"
        self.assertTrue(path.is_file())
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["id"],
                         "w-1")
        self.assertEqual(entry["state"], recovery.RUNNING)
        self.assertEqual([e["id"] for e in recovery.list_workers(root=self.root)],
                         ["w-1"])

    def test_registering_the_same_worker_twice_is_refused(self):
        recovery.register_worker(worker="w-1", root=self.root)
        with self.assertRaises(recovery.RecoveryError):
            recovery.register_worker(worker="w-1", root=self.root)

    def test_a_workspace_that_is_not_a_disposable_replica_is_refused(self):
        for bad in (self.root, self.root / "harness", ROOT, Path("/tmp")):
            with self.subTest(bad=str(bad)):
                with self.assertRaises((recovery.RecoveryError,
                                        ms.MutationSafetyError)):
                    recovery.register_worker(worker="w-bad", root=self.root,
                                             workspace=bad)

    def test_quarantine_seals_without_deleting_anything(self):
        replica = self.replica()
        (replica / "work").mkdir(exist_ok=True)
        (replica / "work" / "evidence.txt").write_text("proof\n",
                                                       encoding="utf-8")
        before = sorted(p.name for p in (replica / "work").iterdir())
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=replica)

        report = recovery.quarantine_worker(worker="w-1", root=self.root,
                                            reason="판정 위조 의심")
        self.assertEqual(report.decision, recovery.QUARANTINED)
        self.assertTrue((replica / recovery.SEAL_NAME).is_file())
        self.assertEqual(sorted(p.name for p in (replica / "work").iterdir()),
                         before, "봉인은 파일을 지우지 않는다")
        self.assertTrue(recovery.is_quarantined("w-1", root=self.root))

    def test_a_quarantined_worker_cannot_be_run_again(self):
        replica = self.replica()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=replica)
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")
        with self.assertRaises(recovery.RecoveryError):
            recovery.assert_runnable("w-1", root=self.root)
        with self.assertRaises(recovery.RecoveryError):
            recovery.restart_worker(worker="w-1", root=self.root)

    def test_the_seal_alone_blocks_a_rerun(self):
        """등록부가 아니라 사본의 표식만 남아도 다시 돌리지 않는다."""
        replica = self.replica()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=replica)
        (replica / recovery.SEAL_NAME).write_text("{}\n", encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            recovery.assert_runnable("w-1", root=self.root)

    def test_quarantine_without_a_workspace_still_seals_the_registry(self):
        recovery.register_worker(worker="w-1", root=self.root)
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")
        self.assertTrue(recovery.is_quarantined("w-1", root=self.root))

    def test_restart_gives_a_fresh_replica_and_keeps_the_old_record(self):
        recovery.register_worker(worker="w-1", root=self.root, kind="judge")
        report = recovery.restart_worker(worker="w-1", root=self.root)
        new_id = report.worker["id"]
        self.addCleanup(shutil.rmtree, report.worker["workspace"],
                        ignore_errors=True)
        self.assertEqual(report.decision, recovery.RESTARTED)
        self.assertEqual(report.worker["kind"], "judge")
        self.assertEqual(report.worker["state"], recovery.READY)
        self.assertTrue(ms.is_disposable_replica(report.worker["workspace"]))
        old = recovery.load_worker("w-1", root=self.root)
        self.assertEqual(old["state"], recovery.RESTARTED)
        self.assertEqual(old["replaced_by"], new_id)

    def test_restart_does_not_execute_anything(self):
        """worker 코드를 조립해 실행하는 능력은 없다 (AC1)."""
        called = call_targets()
        self.assertNotIn("plane.run", called)
        self.assertNotIn("plane.run_script", called)
        self.assertIn("plane.create_workspace", called)

    def test_a_registry_file_whose_id_does_not_match_is_refused(self):
        """파일 이름과 안의 id 가 다르면 어느 쪽이 진짜인지 알 수 없다."""
        recovery.register_worker(worker="w-1", root=self.root)
        path = recovery.worker_path("w-1", root=self.root)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry["id"] = "w-2"
        path.write_text(json.dumps(entry), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            recovery.load_worker("w-1", root=self.root)

    def test_an_unregistered_worker_cannot_be_touched(self):
        for call in (lambda: recovery.load_worker("ghost", root=self.root),
                     lambda: recovery.quarantine_worker(worker="ghost",
                                                        root=self.root),
                     lambda: recovery.kill_worker(worker="ghost",
                                                  root=self.root),
                     lambda: recovery.restart_worker(worker="ghost",
                                                     root=self.root)):
            with self.assertRaises(recovery.RecoveryError):
                call()


class QuarantineAuthorityTest(RecoveryTestCase):
    """AC5 1차 층 — **등록부만으로** 재실행이 막히는가.

    workspace 표식(2차 층)이 있으면 1차 층이 없어도 테스트가 통과한다. 그래서
    여기서는 2차 층을 **없애 두고** 잰다. 리뷰어의 3차 변이 M15
    (`assert_runnable` 의 `state == QUARANTINED` 분기를 `if False:` 로)가
    93건을 전량 통과한 자리다.
    """

    def test_the_registry_alone_stops_a_rerun(self):
        """workspace 가 없는 worker — 등록부가 유일한 방어다."""
        recovery.register_worker(worker="w-1", root=self.root)
        report = recovery.quarantine_worker(worker="w-1", root=self.root,
                                            reason="판정 위조 의심")
        self.assertEqual(report.decision, recovery.QUARANTINED)
        self.assertEqual(recovery.load_worker("w-1", root=self.root)
                         .get("workspace"), "")

        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.assert_runnable("w-1", root=self.root)
        self.assertIn("격리된 worker", str(ctx.exception))
        with self.assertRaises(recovery.RecoveryError):
            recovery.restart_worker(worker="w-1", root=self.root)

    def test_the_registry_wins_when_the_workspace_layer_is_removed(self):
        """2차 층을 지워도 1차 층이 남는다 — **어긋나면 등록부가 이긴다.**"""
        ws = self.workspace()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=ws.replica)
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")

        #: 사본 쪽 봉인을 통째로 되돌린다 (표식 복귀 + 표식 파일 삭제).
        (ws.replica / recovery.SEALED_MARKER_NAME).rename(
            ws.replica / ms.MARKER)
        (ws.replica / recovery.SEAL_NAME).unlink()
        self.assertTrue(ms.is_disposable_replica(ws.replica),
                        "사본은 다시 정상 replica 다 — 2차 층은 사라졌다")

        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.assert_runnable("w-1", root=self.root)
        self.assertIn("격리된 worker", str(ctx.exception))
        with self.assertRaises(recovery.RecoveryError):
            recovery.restart_worker(worker="w-1", root=self.root)

    def test_a_moved_marker_alone_also_stops_a_rerun(self):
        """반대 방향 — 등록부가 정상이어도 사본이 봉인돼 있으면 막는다."""
        ws = self.workspace()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=ws.replica)
        (ws.replica / ms.MARKER).rename(
            ws.replica / recovery.SEALED_MARKER_NAME)
        self.assertEqual(recovery.load_worker("w-1", root=self.root)["state"],
                         recovery.RUNNING)
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.assert_runnable("w-1", root=self.root)
        self.assertIn("봉인", str(ctx.exception))


class SealBlocksThePlaneTest(RecoveryTestCase):
    """AC5 2차 층 — 봉인이 **recovery 를 거치지 않는 재실행**을 막는가.

    `assert_runnable()` 안에서만 집행되는 봉인은 권고다. 여기서 재는 것은
    `plane` 이 그 workspace 를 실제로 거부하는가이며, 그것이 설계 §4 가
    지정한 "plane 이 그 workspace 를 거부하게 하는 방식" 이다.
    """

    SCRIPT = "print('SEALED WORKSPACE STILL RAN')\n"

    def setUp(self):
        if not HAVE_SANDBOX:
            self.skipTest("sandbox 실행기(bwrap)가 없다 — 격리 없이 실행하지 않는다")
        super().setUp()

    def sealed(self, worker: str = "w-1") -> plane.Workspace:
        ws = self.workspace()
        recovery.register_worker(worker=worker, root=self.root,
                                 workspace=ws.replica)
        recovery.quarantine_worker(worker=worker, root=self.root,
                                   reason="판정 위조 의심")
        return ws

    def test_the_plane_runs_this_workspace_before_the_seal(self):
        """**대조군.** 봉인 전에는 돈다 — 그래야 다음 테스트가 무언가를 잰다."""
        ws = self.workspace()
        result = plane.run_script(ws, self.SCRIPT)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SEALED WORKSPACE STILL RAN", result.stdout)

    def test_a_sealed_workspace_is_refused_by_the_plane(self):
        ws = self.sealed()
        with self.assertRaises(ms.MutationSafetyError) as ctx:
            plane.run_script(ws, self.SCRIPT)
        self.assertIn("표식", str(ctx.exception))

    def test_plane_run_is_refused_too(self):
        """`run_script` 만이 아니라 `run` 자체가 막힌다."""
        ws = self.sealed()
        with self.assertRaises(ms.MutationSafetyError):
            plane.run(ws, ["python", "-c", "print(1)"])
        with self.assertRaises(ms.MutationSafetyError):
            plane.sandbox_argv(ws)

    def test_the_seal_deletes_nothing(self):
        ws = self.workspace()
        (ws.work / "evidence.txt").write_text("proof\n", encoding="utf-8")
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=ws.replica)
        before = sorted(p.relative_to(ws.replica).as_posix()
                        for p in ws.replica.rglob("*"))
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")
        after = sorted(p.relative_to(ws.replica).as_posix()
                       for p in ws.replica.rglob("*"))
        self.assertEqual([p for p in before if p != ms.MARKER],
                         [p for p in after
                          if p not in (recovery.SEAL_NAME,
                                       recovery.SEALED_MARKER_NAME)],
                         "봉인은 이름을 바꾸고 표식을 더할 뿐 지우지 않는다")
        self.assertTrue((ws.work / "evidence.txt").is_file())
        self.assertFalse((ws.replica / ms.MARKER).exists())
        self.assertTrue((ws.replica / recovery.SEALED_MARKER_NAME).is_file())

    def test_the_seal_is_reversible(self):
        """표식을 되돌리면 사본은 다시 replica 다 — 지운 것이 아니기 때문이다.

        되돌려도 **등록부는 여전히 격리**다. 사람이 판단할 자리가 남는다.
        """
        ws = self.sealed()
        (ws.replica / recovery.SEALED_MARKER_NAME).rename(
            ws.replica / ms.MARKER)
        result = plane.run_script(ws, self.SCRIPT)
        self.assertEqual(result.returncode, 0, result.stderr)
        with self.assertRaises(recovery.RecoveryError):
            recovery.assert_runnable("w-1", root=self.root)

    def test_a_sealed_replica_cannot_be_destroyed(self):
        """**적어 둔 한계다.** 봉인된 사본은 자동으로 치울 수 없다."""
        ws = self.sealed()
        with self.assertRaises(ms.MutationSafetyError):
            plane.destroy_workspace(ws)
        with self.assertRaises(ms.MutationSafetyError):
            ms.destroy_replica(ws.replica)
        self.assertTrue(ws.replica.is_dir(), "치우지 못한 자리는 남는다")
        self.assertIn("destroy_replica()` 로 치울 수 없다", recovery.__doc__)

    def test_quarantining_twice_is_idempotent(self):
        """이미 봉인된 사본을 다시 격리해도 실패로 보고하지 않는다."""
        ws = self.sealed()
        report = recovery.quarantine_worker(worker="w-1", root=self.root,
                                            reason="다시")
        self.assertEqual(report.decision, recovery.QUARANTINED)
        self.assertEqual([r for r in report.reasons if "봉인하지 못했다" in r],
                         [], report.reasons)
        self.assertTrue((ws.replica / recovery.SEALED_MARKER_NAME).is_file())


class SealShapeTest(RecoveryTestCase):
    """봉인의 모양 — sandbox 없이도 잴 수 있는 부분."""

    def test_the_sealed_marker_name_is_derived_from_the_plane_marker(self):
        """이름을 손으로 적으면 `mutation_safety` 가 바뀌는 날 갈라진다."""
        self.assertEqual(recovery.SEALED_MARKER_NAME,
                         ms.MARKER + recovery.SEAL_NAME)

    def test_the_seal_moves_the_marker_it_does_not_copy_it(self):
        ws = self.workspace()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=ws.replica)
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")
        self.assertFalse(ms.is_disposable_replica(ws.replica))
        self.assertEqual(
            (ws.replica / recovery.SEALED_MARKER_NAME)
            .read_text(encoding="utf-8").splitlines()[0],
            ms.MARKER_MAGIC, "옮긴 표식의 내용은 그대로다 — 되돌릴 수 있다")

    def test_the_registry_records_where_the_seal_is(self):
        ws = self.workspace()
        recovery.register_worker(worker="w-1", root=self.root,
                                 workspace=ws.replica)
        recovery.quarantine_worker(worker="w-1", root=self.root, reason="x")
        entry = recovery.load_worker("w-1", root=self.root)
        self.assertEqual(entry["quarantine"]["marker"],
                         str(ws.replica / recovery.SEALED_MARKER_NAME))
        self.assertEqual(entry["quarantine"]["seal"],
                         str(ws.replica / recovery.SEAL_NAME))

    def test_a_directory_that_is_not_a_replica_is_not_sealed(self):
        """봉인은 폐기 사본에만 한다 — 확인되지 않은 자리에 쓰지 않는다."""
        outsider = self.root / "not-a-replica"
        outsider.mkdir()
        self.forge_entry("w-1", workspace=str(outsider))
        report = recovery.quarantine_worker(worker="w-1", root=self.root,
                                            reason="x")
        self.assertEqual(report.decision, recovery.QUARANTINED)
        self.assertTrue(any("봉인하지 못했다" in r for r in report.reasons),
                        report.reasons)
        self.assertEqual(sorted(p.name for p in outsider.iterdir()), [])
        self.assertTrue(recovery.is_quarantined("w-1", root=self.root))

    def test_a_forged_sealed_marker_does_not_make_a_replica(self):
        """옮겨 둔 표식을 위조해도 같은 술어를 통과해야 한다.

        `_assert_sealed_replica` 는 봉인된 사본을 다시 보기 위한 자리다.
        그 자리가 넓으면 "이미 봉인됐다" 고 주장하는 아무 디렉터리에나
        파일을 쓰게 된다.
        """
        #: 저장소 안 — 표식이 무엇이든 봉인 대상이 아니다. (읽기만 한다)
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery._assert_sealed_replica(ROOT)
        self.assertIn("저장소 안", str(ctx.exception))

        #: 임시 루트 밖
        with mock.patch.object(ms, "TEMP_ROOTS", (Path("/var/empty-nope"),)):
            home = self.root / "fake-replica"
            home.mkdir()
            (home / recovery.SEALED_MARKER_NAME).write_text(
                f"{ms.MARKER_MAGIC}\n{home}\n", encoding="utf-8")
            with self.assertRaises(recovery.RecoveryError) as ctx:
                recovery._assert_sealed_replica(home)
            self.assertIn("폐기 사본이 아니다", str(ctx.exception))

        #: 표식이 없다 / 다른 경로를 가리킨다
        bare = Path(tempfile.mkdtemp(prefix="recovery-bare-")).resolve()
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        with self.assertRaises(recovery.RecoveryError):
            recovery._assert_sealed_replica(bare)
        (bare / recovery.SEALED_MARKER_NAME).write_text(
            f"{ms.MARKER_MAGIC}\n/tmp\n", encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery._assert_sealed_replica(bare)
        self.assertIn("봉인된 replica 표식이 아니다", str(ctx.exception))


# ================================== AC6 등록된 pid 만 · pid 재사용

class PidDisciplineTest(RecoveryTestCase):
    """`pkill` 사고의 재발 방지가 이 절이다."""

    def child(self) -> subprocess.Popen:
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.reap, proc)
        return proc

    def reap(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)

    def test_an_unregistered_pid_is_refused(self):
        proc = self.child()
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.assert_registered_pid(proc.pid, root=self.root)
        self.assertIn("등록되지 않은", str(ctx.exception))
        self.assertIsNone(proc.poll(), "거부는 프로세스를 건드리지 않는다")

    def test_the_supervisor_refuses_its_own_pid(self):
        for pid in (os.getpid(), os.getppid()):
            with self.subTest(pid=pid):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.assert_registered_pid(pid, root=self.root)

    def test_the_supervisor_is_refused_even_when_registered(self):
        """자기 자신을 죽이는 길은 등록으로도 열리지 않는다.

        등록 자체가 이제 출처를 묻기 때문에(`_assert_descendant`) 정상
        경로로는 자기 pid 를 등록할 수 없다. 그래서 등록부를 **손으로 위조해**
        관문 뒤의 판정만 잰다 — 관문 하나가 무너져도 다음 층이 남는지를 보는
        것이 이 테스트의 목적이다.
        """
        with self.assertRaises(recovery.RecoveryError):
            recovery.register_worker(worker="w-self", root=self.root,
                                     pid=os.getpid())
        self.forge_entry("w-self", pid=os.getpid(),
                         pid_key=recovery.process_identity(os.getpid()))
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.assert_registered_pid(os.getpid(), root=self.root)
        self.assertIn("Supervisor", str(ctx.exception))
        #: 여기서 진짜로 신호를 보내면 이 테스트가 자기 러너를 죽인다.
        #: 관문이 무너진 변이에서도 실제 kill 이 일어나지 않게 자리만 막는다 —
        #: 막힌 것은 신호이지 판정이 아니다.
        sent = []
        with mock.patch.object(recovery.os, "kill",
                               lambda pid, sig: sent.append((pid, sig))):
            with self.assertRaises(recovery.RecoveryError):
                recovery.kill_worker(worker="w-self", root=self.root)
        self.assertEqual(sent, [], "자기 자신에게 신호를 보내지 않는다")

    def test_pid_one_and_bad_shapes_are_refused(self):
        for bad in (1, 0, -5, "x", None, True, 3.5, "12x"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.assert_registered_pid(bad, root=self.root)

    def test_pid_one_cannot_be_registered(self):
        """init 을 worker 로 등록할 수 있으면 등록부가 곧 무기가 된다."""
        for bad in (1, 0, -3, "1"):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.register_worker(worker=f"w-{abs(int(bad))}",
                                             root=self.root, pid=bad)

    def test_a_registered_pid_is_accepted(self):
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        entry = recovery.assert_registered_pid(proc.pid, root=self.root)
        self.assertEqual(entry["id"], "w-1")

    def test_a_reused_pid_is_refused(self):
        """등록 시점의 프로세스와 지금 그 pid 를 쓰는 프로세스가 같은가."""
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        path = recovery.worker_path("w-1", root=self.root)
        entry = json.loads(path.read_text(encoding="utf-8"))
        #: 실제 신원에서 파생시킨다 — 상수를 쓰면 신원 계산이 상수를
        #: 돌려주도록 망가져도 이 테스트가 살아남는다.
        entry["pid_key"] = recovery.process_identity(proc.pid) + "-other"
        path.write_text(json.dumps(entry), encoding="utf-8")

        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.kill_worker(worker="w-1", root=self.root)
        self.assertIn("재사용", str(ctx.exception))
        self.assertIsNone(proc.poll(), "재사용된 pid 는 죽이지 않는다")

    def test_a_pid_without_a_recorded_identity_is_refused(self):
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        path = recovery.worker_path("w-1", root=self.root)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry["pid_key"] = ""
        path.write_text(json.dumps(entry), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError) as ctx:
            recovery.kill_worker(worker="w-1", root=self.root)
        self.assertIn("신원", str(ctx.exception))
        self.assertIsNone(proc.poll())

    def test_registering_a_dead_pid_is_refused(self):
        proc = self.child()
        proc.kill()
        proc.wait(timeout=10)
        with self.assertRaises(recovery.RecoveryError):
            recovery.register_worker(worker="w-1", root=self.root,
                                     pid=proc.pid)

    def test_killing_a_registered_worker_works(self):
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        report = recovery.kill_worker(worker="w-1", root=self.root)
        self.assertEqual(report.decision, recovery.KILLED)
        self.assertEqual(proc.wait(timeout=10), -signal.SIGTERM)
        self.assertEqual(recovery.load_worker("w-1", root=self.root)["state"],
                         recovery.KILLED)

    def test_a_signal_outside_the_list_is_refused(self):
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        for bad in ("HUP", "9", 9, "STOP", None):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.kill_worker(worker="w-1", root=self.root, sig=bad)
        self.assertIsNone(proc.poll())

    def test_a_worker_without_a_pid_cannot_be_killed(self):
        recovery.register_worker(worker="w-1", root=self.root)
        with self.assertRaises(recovery.RecoveryError):
            recovery.kill_worker(worker="w-1", root=self.root)

    def test_a_pid_registered_under_another_worker_is_not_killed_by_name(self):
        proc = self.child()
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        recovery.register_worker(worker="w-2", root=self.root)
        path = recovery.worker_path("w-2", root=self.root)
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry["pid"] = proc.pid
        entry["pid_key"] = recovery.process_identity(proc.pid)
        path.write_text(json.dumps(entry), encoding="utf-8")
        with self.assertRaises(recovery.RecoveryError):
            recovery.kill_worker(worker="w-2", root=self.root)
        self.assertIsNone(proc.poll())

    def test_process_identity_distinguishes_live_and_dead(self):
        proc = self.child()
        first = recovery.process_identity(proc.pid)
        self.assertTrue(first.startswith("starttime:"))
        self.assertEqual(first, recovery.process_identity(proc.pid))
        proc.kill()
        proc.wait(timeout=10)
        self.assertEqual(recovery.process_identity(proc.pid), "")

    def test_the_identity_is_the_start_time_not_the_pid(self):
        """pid 에서 파생된 값이면 재사용을 볼 수 없다 — 독립 출처로 대조한다."""
        proc = self.child()
        text = Path(f"/proc/{proc.pid}/stat").read_text(encoding="utf-8")
        starttime = text[text.rindex(")") + 1:].split()[19]
        identity = recovery.process_identity(proc.pid)
        self.assertEqual(identity, f"starttime:{starttime}")
        self.assertNotEqual(identity, f"starttime:{proc.pid}")

    def test_identities_differ_between_processes(self):
        """신원이 상수면 pid 재사용을 볼 수 없다. 서로 다른 값이어야 한다."""
        first = self.child()
        time.sleep(0.3)                     # clock tick 100/s — 확실히 벌린다
        second = self.child()
        self.assertNotEqual(recovery.process_identity(first.pid),
                            recovery.process_identity(second.pid))

    def test_the_module_never_uses_pkill_or_process_names(self):
        source = code_text()
        for forbidden in ("pkill", "killall", "psutil", "killpg"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


def _parent_of(pid: int):
    """`/proc` 에서 읽은 ppid. 그런 프로세스가 없으면 `None`.

    **테스트가 직접 읽는다** — 재는 대상(`recovery._proc_stat_fields`)으로
    기대값을 만들면 그 함수가 거짓말을 해도 테스트가 따라간다.
    """
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8",
                                                   errors="replace")
    except OSError:
        return None
    try:
        return int(text[text.rindex(")") + 1:].split()[1])
    except (ValueError, IndexError):
        return None


def _chain(pid: int) -> list:
    out, cur = [], pid
    for _ in range(64):
        parent = _parent_of(cur)
        if parent is None:
            break
        out.append(parent)
        if parent <= 1:
            break
        cur = parent
    return out


def _an_unrelated_live_pid():
    """이 프로세스와 **아무 관계도 없는** 살아 있는 pid. 없으면 `None`.

    새 프로세스를 띄우지 않는다. 띄우면 그것은 자손이 되고, 자손이 아닌
    프로세스를 만들려면 고아를 남겨야 한다 — 이 저장소에서 무관한 프로세스를
    죽인 사고가 있었으므로 시험이 프로세스를 늘리지 않게 한다.
    """
    me = os.getpid()
    mine = set(_chain(me)) | {me}
    for entry in sorted(Path("/proc").iterdir()):
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid <= 1 or pid in mine:
            continue
        if me in _chain(pid):
            continue
        if _parent_of(pid) is None:
            continue
        return pid
    return None


class PidProvenanceTest(RecoveryTestCase):
    """AC6 관문의 **앞** — 등록이 아무 pid 에나 열려 있으면 관문은 없는 것이다.

    "등록된 pid 만 죽인다" 는 등록이 자유로우면 "살아 있는 모든 pid 를
    죽인다" 와 같다. 그래서 등록과 신호 직전 **둘 다**에서 출처를 묻는다.

    이 절은 **어떤 프로세스도 죽이지 않는다.** 무관한 프로세스는 고르기만
    하고, `os.kill` 자리는 기록기로 막아 관문이 무너진 변이에서도 신호가
    나가지 않게 한다.
    """

    def setUp(self):
        super().setUp()
        self.sent = []

    @contextlib.contextmanager
    def no_signals(self):
        """`os.kill` 자리를 기록기로 막는다. **판정만 재고 신호는 보내지 않는다.**

        `recovery.os` 는 `os` 그 자체이므로 이 patch 는 프로세스 전체에
        걸린다 — 그래서 재는 구간에만 좁게 건다 (뒷정리의 `Popen.kill()`
        까지 막으면 시험이 프로세스를 남긴다).
        """
        with mock.patch.object(recovery.os, "kill",
                               lambda pid, sig: self.sent.append((pid, sig))):
            yield

    def unrelated(self) -> int:
        pid = _an_unrelated_live_pid()
        if pid is None:
            self.skipTest("이 시스템에서 무관한 살아 있는 pid 를 찾지 못했다")
        return pid

    def test_an_unrelated_live_pid_cannot_be_registered(self):
        pid = self.unrelated()
        with self.no_signals():
            with self.assertRaises(recovery.RecoveryError) as ctx:
                recovery.register_worker(worker="w-victim", root=self.root,
                                         pid=pid)
        self.assertIn("Supervisor 가 띄운 프로세스가 아니다", str(ctx.exception))
        self.assertEqual(recovery.list_workers(root=self.root), [],
                         "거부된 등록은 남지 않는다")
        self.assertEqual(self.sent, [])

    def test_a_forged_registry_entry_gets_no_signal(self):
        """등록부를 손으로 위조해도 신호는 가지 않는다.

        `_workspace/workers/` 는 guard 가 쓰기를 허용하는 자리다. 그래서
        위조 자체는 막지 못한다 — 막는 것은 **그 줄로 무엇을 할 수 있는가**
        이고, `kill_worker` 가 신호 직전에 출처를 다시 묻는다.
        """
        pid = self.unrelated()
        self.forge_entry("w-forged", pid=pid,
                         pid_key=recovery.process_identity(pid))
        with self.no_signals():
            with self.assertRaises(recovery.RecoveryError) as ctx:
                recovery.kill_worker(worker="w-forged", root=self.root)
        self.assertIn("Supervisor 가 띄운 프로세스가 아니다", str(ctx.exception))
        self.assertEqual(self.sent, [], "무관한 프로세스에는 신호가 가지 않는다")
        self.assertEqual(recovery.load_worker("w-forged", root=self.root)
                         ["state"], recovery.RUNNING)

    def test_the_gate_is_asked_again_at_signal_time(self):
        """등록 시점의 검사만으로는 부족하다 — 관문이 두 번 선다."""
        source = code_text()
        self.assertEqual(source.count("_assert_descendant("), 3,
                         "정의 1 · register_worker 1 · assert_registered_pid 1")

    def test_a_child_is_a_descendant(self):
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.reap, proc)
        self.assertEqual(_parent_of(proc.pid), os.getpid())
        entry = recovery.register_worker(worker="w-1", root=self.root,
                                         pid=proc.pid)
        self.assertEqual(entry["pid"], proc.pid)
        self.assertEqual(recovery.assert_registered_pid(proc.pid,
                                                        root=self.root)["id"],
                         "w-1")

    def test_a_grandchild_is_a_descendant_too(self):
        """직계 자식만이 아니라 **사슬**을 거슬러 본다."""
        proc = subprocess.Popen(
            [sys.executable, "-c",
             "import subprocess, sys, time;"
             " g = subprocess.Popen([sys.executable, '-c',"
             " 'import time; time.sleep(30)']);"
             " print(g.pid, flush=True); time.sleep(30)"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(self.reap, proc)
        grandchild = int(proc.stdout.readline().strip())
        self.addCleanup(self.reap_pid, grandchild)
        self.assertEqual(_parent_of(grandchild), proc.pid)
        self.assertNotEqual(_parent_of(grandchild), os.getpid())
        entry = recovery.register_worker(worker="w-g", root=self.root,
                                         pid=grandchild)
        self.assertEqual(entry["pid"], grandchild)

    def test_the_supervisor_itself_cannot_be_registered(self):
        for pid in (os.getpid(), os.getppid()):
            with self.subTest(pid=pid):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.register_worker(worker=f"w-{pid}", root=self.root,
                                             pid=pid)

    def test_a_dead_pid_is_not_a_descendant(self):
        """사슬을 끝까지 읽지 못하면 통과가 아니다 (fail-closed)."""
        proc = subprocess.Popen(
            [sys.executable, "-c", "pass"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.wait(timeout=10)
        with self.assertRaises(recovery.RecoveryError):
            recovery._assert_descendant(proc.pid)

    def test_the_limit_is_written_down(self):
        """좁아진 것은 **적어 둔다** — Supervisor 재시작 뒤의 worker."""
        self.assertIn("등록할 수 있는 pid 는 이 프로세스의 자손뿐이다",
                      recovery.__doc__)
        self.assertIn("등록부 파일을 손으로 위조하는 길은 이 모듈이 닫지 못한다",
                      recovery.__doc__)

    def reap(self, proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=10)
        if proc.stdout is not None:
            proc.stdout.close()

    def reap_pid(self, pid: int):
        """**이 테스트가 띄운 손자**만 거둔다. 다른 것은 건드리지 않는다."""
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


class ProcFailClosedTest(RecoveryTestCase):
    """`/proc` 이 없으면 신원도 출처도 확인할 수 없다 — **아무 일도 하지 않는다.**

    구현자가 신고한 한계가 코드에만 있고 테스트에 없었다 (리뷰어의 3차 변이
    M33: `process_identity` 의 raise 를 `return "starttime:0"` 으로 → 93건
    전량 통과).
    """

    def setUp(self):
        super().setUp()
        self.sent = []
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.reap)

    @contextlib.contextmanager
    def no_signals(self):
        with mock.patch.object(recovery.os, "kill",
                               lambda pid, sig: self.sent.append((pid, sig))):
            yield

    def reap(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=10)

    def without_proc(self):
        missing = self.root / "no-proc-here"
        return mock.patch.object(recovery, "PROC_DIR", missing)

    def test_identity_cannot_be_read_without_proc(self):
        with self.without_proc():
            with self.assertRaises(recovery.RecoveryError) as ctx:
                recovery.process_identity(self.proc.pid)
        self.assertIn("/proc 이 없다", str(ctx.exception))

    def test_nothing_is_registered_without_proc(self):
        with self.without_proc():
            with self.assertRaises(recovery.RecoveryError):
                recovery.register_worker(worker="w-1", root=self.root,
                                         pid=self.proc.pid)
        self.assertEqual(recovery.list_workers(root=self.root), [])

    def test_no_signal_is_sent_without_proc(self):
        recovery.register_worker(worker="w-1", root=self.root,
                                 pid=self.proc.pid)
        with self.no_signals(), self.without_proc():
            with self.assertRaises(recovery.RecoveryError):
                recovery.kill_worker(worker="w-1", root=self.root)
        self.assertEqual(self.sent, [], "확인하지 못한 pid 에는 신호가 없다")
        self.assertIsNone(self.proc.poll())

    def test_provenance_cannot_be_read_without_proc(self):
        with self.without_proc():
            with self.assertRaises(recovery.RecoveryError):
                recovery._assert_descendant(self.proc.pid)


class ActionReportTest(RecoveryTestCase):
    """같은 보고 형식을 다섯 행동이 쓴다 — `ok` 가 행동마다 다른 뜻이면 안 된다."""

    def test_every_successful_decision_reads_as_ok(self):
        for decision in recovery.SUCCESS_DECISIONS:
            with self.subTest(decision=decision):
                self.assertTrue(
                    recovery.ActionReport(action="x", decision=decision).ok)

    def test_human_required_and_an_empty_decision_are_not_ok(self):
        for decision in (recovery.HUMAN_REQUIRED, "", recovery.DAMAGED):
            with self.subTest(decision=decision):
                self.assertFalse(
                    recovery.ActionReport(action="x", decision=decision).ok)

    def test_a_successful_quarantine_reports_ok(self):
        recovery.register_worker(worker="w-1", root=self.root)
        report = recovery.quarantine_worker(worker="w-1", root=self.root,
                                            reason="x")
        self.assertTrue(report.ok, report.reasons)

    def test_a_successful_restart_reports_ok(self):
        recovery.register_worker(worker="w-1", root=self.root)
        report = recovery.restart_worker(worker="w-1", root=self.root)
        self.addCleanup(shutil.rmtree, report.worker["workspace"],
                        ignore_errors=True)
        self.assertTrue(report.ok, report.reasons)

    def test_a_successful_kill_reports_ok(self):
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait, 10)
        recovery.register_worker(worker="w-1", root=self.root, pid=proc.pid)
        report = recovery.kill_worker(worker="w-1", root=self.root, sig="KILL")
        self.assertTrue(report.ok, report.reasons)


class RecoveryLogTest(RecoveryTestCase):
    """복구 감사 기록이 실패한 것과 복구가 없었던 것은 **구별할 수 있어야 한다.**"""

    def test_a_failed_log_write_is_reported_not_swallowed(self):
        self.snapshot()
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        with healthy_guard():
            with mock.patch.object(recovery, "_append_json_line",
                                   side_effect=OSError("디스크가 가득 찼다")):
                report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.RESTORED,
                         "기록 실패가 결정을 가리지 않는다")
        self.assertTrue(any("복구 기록을 남기지 못했다" in r
                            for r in report.reasons), report.reasons)
        self.assertTrue(any("디스크가 가득 찼다" in r for r in report.reasons),
                        report.reasons)

    def test_a_missing_snapshot_says_the_record_was_not_written(self):
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root)
        self.assertTrue(any("복구 기록을 남기지 않았다" in r
                            for r in report.reasons), report.reasons)

    def test_a_successful_log_leaves_no_complaint(self):
        self.snapshot()
        (self.root / "harness" / "guard.py").write_text("X = 1\n",
                                                        encoding="utf-8")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual([r for r in report.reasons if "복구 기록" in r], [],
                         report.reasons)


class UngatedSurfaceTest(unittest.TestCase):
    """E1 — 게이트 없이 canonical 을 바꾸는 함수는 **CLI 표면이 아니다** (#98).

    `invoke()` 는 이름 문자열로 dispatch 하는 표면이고, 그 뒤에
    `promotion.rollback()` / `recover_incomplete()` 가 있다. 이 모듈이 CLI 나
    에이전트에게 노출되는 순간 `promotion.UNGATED_FUNCTIONS` 의 선언이
    무너진다. `tests/test_promotion.py::UngatedSurfaceTest` 가 지키는 자리를
    이쪽 끝에서 지킨다.
    """

    def test_the_ungated_functions_this_module_reaches_are_declared(self):
        called = call_targets()
        for name in ("rollback", "recover_incomplete"):
            with self.subTest(name=name):
                self.assertIn(f"promotion.{name}", called)
                self.assertIn(name, promotion.UNGATED_FUNCTIONS)
                self.assertNotIn(name, promotion.CLI_SURFACE)

    def test_the_declaration_is_written_down_in_this_module(self):
        self.assertIn("promotion.UNGATED_FUNCTIONS", recovery.__doc__)
        self.assertIn("promotion.CLI_SURFACE", recovery.__doc__)

    def test_the_cli_reaches_the_supervisor_only_through_invoke(self):
        """`harness/cli.py` 가 이 모듈에 닿는 자리는 `invoke()` 하나다.

        #97 이 이 자리에 적었던 단언은 "CLI 는 recovery 를 부르지 않는다" 였고,
        그 아래 "recovery 를 CLI 로 내주려면 `UNGATED_FUNCTIONS` 선언을 먼저
        다시 판단해야 한다" 고 적혀 있었다. #98(AC3)이 `recover verify /
        restore / quarantine / kill / restart` 를 요구하면서 그 판단이 실제로
        필요해졌고, 결론은 다음과 같다.

          - CLI 가 닿는 것은 `invoke()` 하나뿐이다. 능력 함수를 직접 부르지
            않으므로 이름 검사(`CAPABILITIES`)를 건너뛸 수 없다.
          - CLI 가 고를 수 있는 능력은 다섯이며, 서브커맨드 -> 능력 이름은
            `cli.RECOVER_CAPABILITIES` 고정 표가 정한다. 사용자 입력이 능력
            이름이 되지 않는다.
          - 호출자가 고른 promotion id 로 `promotion.rollback()` 에 닿는
            `rollback_candidate` 는 그 표에 **없다.**
          - `UNGATED_FUNCTIONS` 셋은 CLI 어디에서도 직접 불리지 않는다 —
            아래에서 그것을 다시 확인한다.

        즉 여기서 지키는 것은 "닿지 않는다" 가 아니라 **"관문 하나만 지난다"**
        이다. `tests/test_cli_plane.py` 가 반대편 끝에서 같은 것을 지킨다.
        """
        reached = {name.split(".", 1)[1]
                   for name in call_targets("harness/cli.py")
                   if name.startswith("recovery.")}
        self.assertEqual(reached, {"invoke"},
                         "CLI 는 Supervisor 의 능력을 직접 부르지 않는다")
        for name in promotion.UNGATED_FUNCTIONS:
            with self.subTest(name=name):
                self.assertNotIn(f"promotion.{name}",
                                 call_targets("harness/cli.py"))
        mapped = {capability for capability, _args
                  in cli.RECOVER_CAPABILITIES.values()}
        self.assertLessEqual(mapped, set(recovery.CAPABILITIES))
        self.assertNotIn("rollback_candidate", mapped)

    #: `harness/cli.py` 가 이 모듈을 부르는 형태. **하나뿐이다.**
    CLI_IMPORT = [("_recovery", "from . import recovery")]

    def test_the_cli_imports_this_module_in_exactly_one_shape(self):
        """호출 뿌리만 보면 부족하다 — **import 형태**도 하나로 고정한다.

        위 단언은 `recovery.<이름>` 으로 적힌 호출만 본다. 이름을 골라
        가져오면(`from .recovery import rollback_candidate`) 부르는 자리에
        `recovery.` 가 아예 나타나지 않아 그 그물이 참인 채로 남는다 —
        round 1 에서 그 변이가 실제로 살아남았다.

        모듈 전체를 부르는 형태 하나만 허용하면 CLI 가 손에 쥘 수 있는 것은
        모듈 객체뿐이고, 능력 함수를 이름으로 끌어올 수 없다.
        """
        source = (ROOT / "harness" / "cli.py").read_text(encoding="utf-8")
        self.assertEqual(cli_imports_of_this_module(source), self.CLI_IMPORT)

    def test_an_import_that_picks_or_renames_this_module_is_caught(self):
        """그물이 살아 있는지 형태별로 잰다."""
        source = (ROOT / "harness" / "cli.py").read_text(encoding="utf-8")
        for line in ("from .recovery import rollback_candidate",
                     "from .recovery import restore_last_known_good as go",
                     "from . import recovery as r",
                     "from harness import recovery",
                     "from harness.recovery import invoke",
                     "import harness.recovery as hr"):
            mutated = source + ("\n\ndef _sneak(args):\n"
                                f"    {line}\n"
                                "    return None\n")
            with self.subTest(line=line):
                self.assertNotEqual(cli_imports_of_this_module(mutated),
                                    cli_imports_of_this_module(source))

    def test_the_same_import_at_the_top_level_is_caught(self):
        """최상단으로 올리면 판정 폐포가 이 모듈까지 넓어진다 — 그것도 잡는다."""
        source = (ROOT / "harness" / "cli.py").read_text(encoding="utf-8")
        mutated = "from . import recovery\n" + source
        self.assertEqual(cli_imports_of_this_module(mutated)[0],
                         (None, "from . import recovery"))
        self.assertNotEqual(cli_imports_of_this_module(mutated),
                            cli_imports_of_this_module(source))

    def test_the_capability_dispatch_is_the_only_name_surface(self):
        """이름으로 부르는 자리는 `invoke()` 하나다."""
        source = code_text()
        self.assertEqual(source.count("globals()"), 1)


# ================================================ 자기보호 · 선언 대조

class SelfProtectionTest(unittest.TestCase):
    """이 모듈의 보호 상태를 코드가 **정확히** 말해야 한다 (E1).

    `apply_trust_boundary_v1.py --apply` 전에는 "아직 보호받지 않는다" 가
    사실이었고 이 클래스는 그 사실을 지켰다. 적용된 지금은 반대가 사실이다.
    바꾼 것은 **무엇을 재는가**가 아니라 **기대값**이다.
    """

    #: 모듈 docstring 이 "나는 아직 보호받지 않는다" 고 말하는 문장.
    UNPROTECTED_CLAIM = "자기 자신은 아직 보호받지 않는다"

    def test_the_self_path_is_this_file(self):
        self.assertEqual(recovery.SELF_PATH, "harness/recovery.py")
        self.assertEqual(
            hashlib.sha256((ROOT / recovery.SELF_PATH).read_bytes()).digest(),
            hashlib.sha256(Path(recovery.__file__).read_bytes()).digest())

    def test_the_module_is_inside_the_trust_boundary_now(self):
        """등록이 **실제로 유효한가.** 목록으로 정확히 대조한다.

        `apply_trust_boundary_v1.py` 가 `harness/recovery.py` 를
        `TRUSTED_HARNESS_PATHS` 에 넣었다. 여기가 빨개지면 그 등록이 조용히
        되돌려진 것이다 — `assertTrue` 로 느슨하게 재면 다른 경로가 섞여
        들어와도 초록이라, 돌려주는 목록 자체를 고정한다.

        판정 폐포(`JUDGEMENT_MODULES`)는 넓히지 않았다. 그 사실은 그대로다.
        """
        self.assertEqual(policy.is_constitution(recovery.SELF_PATH),
                         [recovery.SELF_PATH])
        self.assertNotIn(recovery.SELF_PATH, promotion.JUDGEMENT_MODULES)
        self.assertNotIn("tests/test_recovery.py", promotion.JUDGEMENT_TESTS)

    def test_the_docstring_does_not_contradict_the_declaration(self):
        """문서와 선언이 **어긋나지 않는가** — 양방향으로 고정한다.

        원래 이 자리는 "그 문장이 적혀 있다" 하나만 봤다. 그러면 선언이
        뒤집혀도(= 등록돼도) 문장이 남아 있는 한 초록이고, **거짓이 된 문서가
        테스트의 보증을 계속 받는다.** 그래서 상태가 아니라 관계를 고정한다:

            docstring 이 "아직 보호받지 않는다" 고 말한다
                <->  선언상 실제로 보호받지 않는다

        지금 오른쪽은 거짓이다(등록됐다). 따라서 왼쪽도 거짓이어야 한다 —
        `harness/recovery.py` 의 그 절이 사라지거나 "등록됐다" 로 바뀌어야
        한다. 그 파일은 이제 헌법 파일이라 에이전트가 고칠 수 없으므로 사람이
        고칠 때까지 여기는 **빨갛다. 그 빨강이 곧 "문서가 아직 거짓말을 한다"
        는 신호다** (스크립트 docstring "적용 후에 일어날 일").
        """
        claims_unprotected = self.UNPROTECTED_CLAIM in recovery.__doc__
        really_unprotected = policy.is_constitution(recovery.SELF_PATH) == []
        self.assertEqual(
            claims_unprotected, really_unprotected,
            f"docstring 이 '보호받지 않는다' 고 말하는가={claims_unprotected},"
            f" 선언상 보호받지 않는가={really_unprotected} — 둘이 어긋난다."
            f" harness/recovery.py 의 '## {self.UNPROTECTED_CLAIM}' 절을"
            f" 사람이 고쳐야 한다.")

    def test_shared_declarations_are_reused_not_redeclared(self):
        self.assertIs(recovery.LKG_DIR, promotion.LKG_DIR)
        self.assertIs(recovery.ID_RE, promotion.ID_RE)
        self.assertIs(recovery.HUMAN_REQUIRED, promotion.HUMAN_REQUIRED)
        self.assertIs(recovery.ROLLED_BACK, promotion.ROLLED_BACK)

    def test_path_comparison_is_not_reinvented(self):
        """E3 — 경로 비교를 새로 만들지 않는다.

        #108 에서 접기 자체가 `promotion._trust_root_match()` 한 자리로
        옮겨졌다. 그래서 여기서 재는 것은 **위임**과 그 위임이 진짜 접기를
        쓰는가 둘이다 — 접기를 이 모듈로 다시 들여오면 실패한다.
        """
        called = call_targets()
        self.assertIn("semantics.normalize_key", called)
        self.assertIn("promotion._trust_root_match", called)
        self.assertNotIn("_fold_key", code_text(),
                         "접기는 promotion 쪽 한 자리에서만 한다")
        self.assertIn("_fold_key",
                      call_targets(source=inspect.getsource(
                          promotion._trust_root_match)),
                      "위임받은 자리가 접기를 **부르는가** — 문자열로 재면"
                      " 그 함수의 docstring 이 스스로 만족시킨다")
        self.assertNotIn("lstrip", code_text())

    def test_the_declarations_this_path_crosses_are_written_down(self):
        for declaration in ("policy.TRUSTED_HARNESS_PATHS",
                            "promotion.JUDGEMENT_MODULES",
                            "state_digest.STATE_STORES",
                            "trust_monotonic.corpus()"):
            with self.subTest(declaration=declaration):
                self.assertIn(declaration, recovery.__doc__)

    def test_the_anchor_axis_uses_the_semantics_module(self):
        self.assertTrue(callable(semantics.verify_anchors))
        self.assertIn("semantics.verify_anchors", call_targets())


class SelfIntegrityTest(unittest.TestCase):
    """AC4 — executor 가 자기 해시를 대조한다.

    `apply_trust_boundary_v1.py --apply` **전에는** `harness/promotion.py` 와
    `harness/recovery.py` 가 `policy.TRUSTED_HARNESS_PATHS` 밖이었고 이 검사가
    유일한 사후 적발 층이었다. 적용된 지금 두 파일은 목록 안이고 `trust_root`
    축도 함께 본다 — 그래도 이 축은 남는다. `trust_root` 는 LKG 스냅샷과
    대조하고 이 축은 **executor 자신의 기준선**과 대조하며, 스냅샷이 없거나
    위조된 상황에서 남는 것은 후자다.

    **canonical 의 `_workspace/lkg-self` 를 건드리지 않는다.** 전부 임시
    저장소에서 돈다 — 이 스위트가 canonical 의 기준선을 갈아치우면 다음
    자가검증이 거짓 `TAMPERED` 를 낸다.
    """

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="self-integrity-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        for rel in self_integrity.subjects():
            target = self.home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)

    def test_a_missing_baseline_is_unverified_not_tampered(self):
        """**둘을 한 낱말로 접지 않는다** — 사람이 할 일이 다르다.

        기준선이 없으면 조사할 것이 아니라 기록할 것이다. 접으면 "변조" 경보가
        늘 켜져 있어 진짜 변조와 구분되지 않는다 (hardening E6 와 같은 종류).
        """
        check = self_integrity.verify(self.home)
        self.assertFalse(check.ok)
        self.assertEqual(check.status, "UNVERIFIED")
        self.assertEqual(check.baseline, "")

    def test_a_recorded_baseline_verifies(self):
        self_integrity.record(self.home, note="test")
        check = self_integrity.verify(self.home)
        self.assertTrue(check.ok, check.report())
        self.assertEqual(check.status, "OK")

    def test_a_tampered_subject_is_detected_by_name(self):
        """변조를 **잡고**, 어느 파일인지 **이름으로 지목한다.**

        "무언가 변했다" 는 조치할 수 없다. 지목이 없으면 사람이 여덟 파일을
        전부 뒤져야 한다.
        """
        self_integrity.record(self.home, note="test")
        target = self.home / "harness/promotion.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n_TAMPER = 1\n",
                          encoding="utf-8")

        check = self_integrity.verify(self.home)
        self.assertFalse(check.ok)
        self.assertEqual(check.status, "TAMPERED")
        self.assertTrue(any("harness/promotion.py" in f for f in check.findings),
                        f"변조된 파일을 이름으로 지목하지 않았다: {check.findings}")

    def test_every_subject_is_actually_compared(self):
        """대상 **각각**을 잰다 — 하나만 재고 통과하지 않는다.

        `subjects()` 를 순회하는 것만으로는 부족하다. 순회하면서 첫 항목만
        비교하는 구현도 같은 목록을 돌려준다. 그래서 **각 파일을 따로 변조**해
        그때마다 잡히는지 본다.
        """
        for rel in self_integrity.subjects():
            with self.subTest(rel=rel):
                fresh = Path(tempfile.mkdtemp(prefix="self-integrity-each-"))
                self.addCleanup(shutil.rmtree, fresh, ignore_errors=True)
                for other in self_integrity.subjects():
                    dest = fresh / other
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / other, dest)
                self_integrity.record(fresh, note="test")

                target = fresh / rel
                target.write_text(target.read_text(encoding="utf-8") + "\n_X = 1\n",
                                  encoding="utf-8")
                check = self_integrity.verify(fresh)
                self.assertEqual(check.status, "TAMPERED")
                self.assertTrue(any(rel in f for f in check.findings),
                                f"{rel} 변조가 잡히지 않았다: {check.findings}")

    def test_a_subject_missing_from_the_baseline_is_unverified_not_tampered(self):
        """기준선이 **있어도** 그 안에 없는 대상은 재지 못한 것이다.

        처음 판은 `baseline` 이 있으면 무조건 `TAMPERED` 라고 답했다. 그러면
        "기준선을 뜬 뒤 대상이 늘어난" 정상 상황이 변조 경보로 나오고, 경보가
        늘 켜져 있으면 진짜 변조와 구분되지 않는다 — 이 모듈이 스스로 적어 둔
        원칙(한 낱말로 접지 않는다)을 자기가 어기는 자리였다.
        """
        self_integrity.record(self.home, note="test")
        manifest = self.home / self_integrity.STORE / \
            self_integrity.BASELINE_ID / promotion.MANIFEST_NAME
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        dropped = payload["subjects"].pop()
        manifest.write_text(json.dumps(payload), encoding="utf-8")

        check = self_integrity.verify(self.home)
        self.assertFalse(check.ok)
        self.assertEqual(check.status, "UNVERIFIED", check.report())
        self.assertEqual(check.mismatched, ())
        self.assertTrue(any(dropped["path"] in f for f in check.unverifiable),
                        check.unverifiable)

    def test_an_unreadable_subject_is_unverified_not_tampered(self):
        """읽지 못한 파일은 "다른 내용" 이 아니다 — 대조를 못 한 것이다."""
        self_integrity.record(self.home, note="test")
        target = self.home / "harness/recovery.py"
        with mock.patch.object(Path, "read_bytes",
                               side_effect=OSError("EACCES")):
            check = self_integrity.verify(self.home)
        self.assertEqual(check.status, "UNVERIFIED", check.report())
        self.assertEqual(check.mismatched, ())
        self.assertTrue(any(str(target.name) in f for f in check.unverifiable),
                        check.unverifiable)

    def test_a_deleted_subject_is_tampering_not_merely_unverifiable(self):
        """기준선에 있던 파일이 사라진 것은 **본 것**이다. 지우는 것도 변조다."""
        self_integrity.record(self.home, note="test")
        (self.home / "harness/promotion.py").unlink()
        check = self_integrity.verify(self.home)
        self.assertEqual(check.status, "TAMPERED", check.report())
        self.assertTrue(any("harness/promotion.py" in f
                            for f in check.mismatched), check.mismatched)

    def test_the_two_buckets_together_are_the_findings(self):
        """`findings` 는 두 통의 합이다 — 어느 쪽도 조용히 빠지지 않는다."""
        self_integrity.record(self.home, note="test")
        target = self.home / "harness/promotion.py"
        target.write_text(target.read_text(encoding="utf-8") + "\n_X = 1\n",
                          encoding="utf-8")
        check = self_integrity.verify(self.home)
        self.assertEqual(list(check.findings),
                         list(check.mismatched) + list(check.unverifiable))
        self.assertEqual(check.to_dict()["status"], "TAMPERED")

    def test_the_unprotected_list_matches_the_declaration(self):
        """"아직 보호받지 않는다" 는 **선언을 읽어** 판정한다 — 손으로 적지 않는다.

        `apply_trust_boundary_v1.py --apply` 후에는 이 목록이 비어야 한다.
        손으로 적어 두면 적용 후에도 낡은 값을 계속 보고한다.
        """
        declared = set(policy.TRUSTED_HARNESS_PATHS)
        expected = tuple(rel for rel in self_integrity.subjects()
                         if rel not in declared)
        self.assertEqual(self_integrity.unprotected(), expected)


class SubjectScopeTest(unittest.TestCase):
    """`subjects()` 가 **부트스트랩이 보호하는 아홉 전부**인가 (#106 (a)).

    독립 심사의 실측: `subjects()` 는 둘(`promotion` · `recovery`)이었고
    부트스트랩 `SUBJECTS` 는 아홉이었다. 그 사이의 일곱 —
    `harness/semantics.py`(정적 4축) 와 `harness/trust_monotonic.py`(5축) 를
    조용히 고치는 것은 **어느 층에도 걸리지 않았다**: permissions 도 guard 도
    `self_integrity` 도, `_check_trust_root`(`TRUSTED_HARNESS_PATHS` 만 해시)도,
    `_check_trusted_modules`(존재·컴파일·이름 해석만)도 보지 못한다.

    고치는 방법은 **두 벌로 적는 것이 아니라 읽는 것**이다. 목록을 손으로
    복사하면 갈라지고, 갈라진 쪽이 뚫린다 (G1/G10 이 이미 기록한 실패 형태).
    """

    #: 부트스트랩이 아홉을 선언한다는 사실 자체를 여기서도 못박는다. 이 숫자를
    #: `len(...)` 로 읽어 오면 목록이 줄 때 기대값도 함께 줄어 아무 말도 하지
    #: 못한다 — `GuardFloorTest` 와 같은 규율이다.
    EXPECTED = 123  # prior22 +101 approved execution/Authority/Gate dependencies

    def bootstrap_declaration(self) -> tuple:
        """부트스트랩 소스에서 **직접** 읽는다 — 검사 대상 함수를 쓰지 않는다.

        `self_integrity.bootstrap_subjects()` 로 읽어 비교하면 그 함수가
        무엇을 돌려주든 같아진다(자기 자신과의 비교).
        """
        path = ROOT / self_integrity.BOOTSTRAP
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "SUBJECTS"
                    for t in node.targets):
                return tuple(ast.literal_eval(node.value))
        self.fail(f"{self_integrity.BOOTSTRAP} 에서 SUBJECTS 를 읽지 못했다")

    def test_the_bootstrap_still_declares_nine(self):
        declared = self.bootstrap_declaration()
        self.assertEqual(len(declared), self.EXPECTED, declared)
        self.assertEqual(len(set(declared)), self.EXPECTED, "중복이 있다")

    def test_subjects_cover_the_whole_bootstrap_declaration(self):
        self.assertEqual(set(self_integrity.subjects()),
                         set(self.bootstrap_declaration()))

    def test_the_two_files_the_audit_measured_are_now_covered(self):
        """실측된 공백을 이름으로 못박는다 — 숫자만 맞추는 변경을 막는다."""
        for rel in ("harness/semantics.py", "harness/trust_monotonic.py"):
            with self.subTest(rel=rel):
                self.assertIn(rel, self_integrity.subjects())

    def test_the_list_is_read_not_copied(self):
        """아홉이 이 파일에 **다시 적혀 있지 않다.**

        값이 같은 두 벌은 오늘은 통과하고 내일 갈라진다. 그래서 "지금 같은가"
        가 아니라 "복사본이 없는가" 를 본다.
        """
        source = (ROOT / self_integrity.SELF_PATH).read_text(encoding="utf-8")
        body = code_text(self_integrity.SELF_PATH)
        for rel in self.bootstrap_declaration():
            if rel in self_integrity.FLOOR:
                continue                       # FLOOR 는 모듈의 SELF_PATH 다
            with self.subTest(rel=rel):
                self.assertNotIn(f'"{rel}"', body,
                                 "부트스트랩 목록을 손으로 복사했다")
        self.assertIn("ast.literal_eval", source)

    def test_the_floor_paths_are_not_new_strings(self):
        """`FLOOR` 도 경로를 새로 적지 않는다 — 각 모듈의 선언을 쓴다."""
        self.assertEqual(set(self_integrity.FLOOR),
                         {promotion.SELF_PATH, recovery.SELF_PATH,
                          self_integrity.SELF_PATH})

    # ------------------------------------------------------------ 변이 확인

    def shrunken(self, keep: int) -> Path:
        """`SUBJECTS` 를 줄인 부트스트랩 **사본**. canonical 은 안 건드린다."""
        home = Path(tempfile.mkdtemp(prefix="subjects-mutation-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        path = home / "bootstrap.py"
        kept = self.bootstrap_declaration()[:keep]
        path.write_text("SUBJECTS = (\n" + "".join(
            f"    {rel!r},\n" for rel in kept) + ")\n", encoding="utf-8")
        return path

    def test_a_shrunken_declaration_is_reported_as_unjudged(self):
        """**바닥이 없으면 이 파일은 조용히 좁아진다.** 그 길을 막는다."""
        with mock.patch.object(self_integrity, "bootstrap_path",
                               lambda: self.shrunken(3)):
            findings = self_integrity.subject_findings()
            self.assertTrue(findings, "줄어든 목록이 아무 말도 하지 않았다")
            self.assertTrue(any(str(self_integrity.MINIMUM_SUBJECTS) in f
                                for f in findings), findings)

    def test_a_shrunken_declaration_makes_verify_unverified(self):
        """찾기만 하고 판정에 싣지 않으면 아무것도 막지 못한다."""
        home = Path(tempfile.mkdtemp(prefix="subjects-verify-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        for rel in self_integrity.subjects():
            target = home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, target)
        self_integrity.record(home, note="test")
        self.assertEqual(self_integrity.verify(home).status, "OK")

        with mock.patch.object(self_integrity, "bootstrap_path",
                               lambda: self.shrunken(3)):
            check = self_integrity.verify(home)
        self.assertFalse(check.ok)
        self.assertEqual(check.status, "UNVERIFIED",
                         "범위가 좁아진 것은 변조가 아니라 판정 불가다")

    def test_a_missing_bootstrap_falls_back_to_the_floor_and_says_so(self):
        missing = Path(tempfile.mkdtemp(prefix="subjects-missing-"))
        self.addCleanup(shutil.rmtree, missing, ignore_errors=True)
        with mock.patch.object(self_integrity, "bootstrap_path",
                               lambda: missing / "gone.py"):
            self.assertEqual(set(self_integrity.subjects()),
                             set(self_integrity.FLOOR))
            findings = self_integrity.subject_findings()
        self.assertTrue(any("읽지 못했다" in f for f in findings), findings)
        with self.assertRaises(self_integrity.SelfIntegrityError):
            with mock.patch.object(self_integrity, "bootstrap_path",
                                   lambda: missing / "gone.py"):
                self_integrity.bootstrap_subjects()

    def test_a_computed_declaration_is_refused_not_evaluated(self):
        """리터럴이 아니면 **읽지 않는다.** 임의 표현식을 평가하면 그것은 실행이다."""
        home = Path(tempfile.mkdtemp(prefix="subjects-computed-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        path = home / "bootstrap.py"
        path.write_text("SUBJECTS = tuple(str(i) for i in range(9))\n",
                        encoding="utf-8")
        with mock.patch.object(self_integrity, "bootstrap_path", lambda: path):
            with self.assertRaises(self_integrity.SelfIntegrityError):
                self_integrity.bootstrap_subjects()
            self.assertEqual(set(self_integrity.subjects()),
                             set(self_integrity.FLOOR))

    def test_a_tampered_static_axis_module_is_now_detected(self):
        """(a) 가 닫은 구멍 자체를 잰다 — `semantics.py` 를 조용히 고쳐 본다.

        고치기 전에는 이 편집을 보는 층이 하나도 없었다.
        """
        for rel in ("harness/semantics.py", "harness/trust_monotonic.py"):
            with self.subTest(rel=rel):
                home = Path(tempfile.mkdtemp(prefix="subjects-tamper-"))
                self.addCleanup(shutil.rmtree, home, ignore_errors=True)
                for other in self_integrity.subjects():
                    target = home / other
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(ROOT / other, target)
                self_integrity.record(home, note="test")
                target = home / rel
                target.write_text(
                    target.read_text(encoding="utf-8") + "\nCORPUS = ()\n",
                    encoding="utf-8")
                check = self_integrity.verify(home)
                self.assertEqual(check.status, "TAMPERED")
                self.assertTrue(any(rel in f for f in check.mismatched),
                                check.findings)


class DocumentedCommandsTest(unittest.TestCase):
    """AC5 검증 항목 — **문서가 존재하지 않는 명령을 적지 않는다.**

    문서에 적힌 `python -m harness <명령>` 을 전부 걷어 실제 파서가 아는지
    대조한다. 서브프로세스로 돌리지 않는다 — 명령 하나가 상태를 바꿀 수 있고
    (`task start` 등) 테스트가 그것을 해서는 안 된다. 파서에게 묻는 것이
    "그 명령이 있는가" 에 대한 정확한 답이다.

    **명령 검사는 `python -m harness` 형태만 본다.** `python
    evolution/proposals/x.py --apply` 같은 스크립트 호출은 파서가 모르는
    것이므로 그 축으로는 대조할 수 없다. 대신 아래
    `..._names_a_script_that_does_not_exist` 가 **그 경로가 실재하는지**를
    본다 — #100 리뷰가 실측한 결함(없는 스크립트를 지목한 docstring)이 정확히
    이 사이에 있었다.
    """

    #: 검사할 문서. 새 문서를 늘리면 여기 더한다.
    DOCS = ("CLAUDE.md", "docs/HARNESS.md",
            "evolution/proposals/DEFERRED-MINORS-V1.md")

    PATTERN = re.compile(r"python -m harness\s+([a-z][a-z_-]*)")

    @staticmethod
    def known_commands() -> set:
        """`harness/cli.py` 의 파서가 아는 최상위 명령."""
        parser = cli.build_parser()
        out = set()
        for action in parser._actions:            # noqa: SLF001 - argparse 내부
            choices = getattr(action, "choices", None)
            if choices:
                out |= {str(c) for c in choices}
        return out

    def documented(self) -> dict:
        found = {}
        for rel in self.DOCS:
            path = ROOT / rel
            if not path.is_file():
                continue
            for name in self.PATTERN.findall(path.read_text(encoding="utf-8")):
                found.setdefault(name, set()).add(rel)
        return found

    def test_the_parser_exposes_commands_to_compare_against(self):
        """대조 대상이 비면 아래 단언이 공허해진다 — 먼저 그것을 막는다."""
        known = self.known_commands()
        self.assertGreater(len(known), 5, f"파서에서 명령을 못 읽었다: {known}")
        for expected in ("goal", "task", "test", "review", "complete"):
            self.assertIn(expected, known)

    def test_the_docs_are_not_empty_of_commands(self):
        """문서에서 명령을 하나도 못 걷으면 정규식이 죽은 것이다."""
        found = self.documented()
        self.assertTrue(found, "문서에서 python -m harness 명령을 하나도 찾지 못했다")

    def test_no_document_names_a_command_that_does_not_exist(self):
        known = self.known_commands()
        for name, docs in sorted(self.documented().items()):
            with self.subTest(command=name):
                self.assertIn(name, known,
                              f"{sorted(docs)} 가 없는 명령을 적었다: {name}")

    #: 부트스트랩·적용 스크립트 경로. **`python -m harness` 형태가 아니라서**
    #: 위 검사가 보지 못하는 부류다. #100 리뷰가 실측한 결함이 정확히 이것이었다:
    #: `harness/self_integrity.py` 가 존재하지 않는
    #: `apply_trust_boundary_registration.py` 를 "그것이 준비한다" 고 지목했고,
    #: 저장소 전체에서 그 철자는 그 한 줄에만 있었다.
    #:
    #: `evolution/proposals/` 로 한정한다. 더 넓히면 공격 예시로 적힌 가상 경로
    #: (`python evolution/tools/foo.py` — D35 의 우회 실측)까지 실재를 요구하게
    #: 되고, 그것은 문서가 **주장**한 것이 아니다.
    SCRIPT_PATTERN = re.compile(r"evolution/proposals/[A-Za-z0-9_./-]*\.py")

    def named_scripts(self) -> dict:
        """`{경로: 그것을 적은 자리}`. harness 소스의 **docstring** 과 문서를 본다.

        주석이 아니라 docstring 만 본다 — docstring 은 그 모듈이 밖에 대고 하는
        **주장**이고, 없는 파일을 지목한 주장은 곧 낡은 서술이다.
        """
        found: dict = {}
        for path in sorted((ROOT / "harness").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, (ast.Module, ast.ClassDef,
                                         ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                doc = ast.get_docstring(node, clean=False)
                for name in self.SCRIPT_PATTERN.findall(doc or ""):
                    found.setdefault(name, set()).add(f"harness/{path.name}")
        for rel in self.DOCS:
            path = ROOT / rel
            if not path.is_file():
                continue
            for name in self.SCRIPT_PATTERN.findall(
                    path.read_text(encoding="utf-8")):
                found.setdefault(name, set()).add(rel)
        return found

    def test_the_scan_finds_scripts_to_compare_against(self):
        """대조 대상이 비면 아래 단언이 공허해진다 — 먼저 그것을 막는다."""
        found = self.named_scripts()
        self.assertIn("evolution/proposals/apply_trust_boundary_v1.py", found)
        self.assertIn("harness/self_integrity.py",
                      found["evolution/proposals/apply_trust_boundary_v1.py"])

    def test_no_docstring_or_document_names_a_script_that_does_not_exist(self):
        for name, where in sorted(self.named_scripts().items()):
            with self.subTest(script=name):
                self.assertTrue((ROOT / name).is_file(),
                                f"{sorted(where)} 가 없는 스크립트를 지목했다: {name}")


# ================== 위조된 LKG 스냅샷은 CLI 진입점에서도 거부된다 (#104)

class ForgedSnapshotSeamTest(RecoveryTestCase):
    """`recover restore` 는 `restore_last_known_good()` 이고, 그 2단계는
    `promotion.recover_incomplete()` 를 **무조건** 부른다. 즉 손으로 심은
    스냅샷 하나가 명령 하나로 canonical 소스를 갈아 끼우던 자리였다.

    `tests/test_promotion.py::ForgedSnapshotTest` 가 실행자 쪽 끝을 지키고,
    여기서는 **CLI 가 실제로 닿는** 진입점 쪽 끝을 지킨다.
    """

    TARGET = "harness/cli.py"

    def plant(self, name: str = "evil") -> Path:
        """`promotion.snapshot()` 을 거치지 않고 만든 스냅샷."""
        home = self.root / promotion.LKG_DIR / name
        (home / promotion.FILES_NAME / self.TARGET).parent.mkdir(
            parents=True, exist_ok=True)
        body = b"# forged\nBACKDOOR = 1\n"
        (home / promotion.FILES_NAME / self.TARGET).write_bytes(body)
        (home / promotion.MANIFEST_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "created_at": "2099-01-01T00:00:00Z",
            "root": str(self.root),
            "targets": [{"path": self.TARGET, "existed": True,
                         "sha256": hashlib.sha256(body).hexdigest()}],
            "trust_root": [], "state_stores": [], "state_digest": {},
        }))
        (home / promotion.JOURNAL_NAME).write_bytes(promotion._json({
            "promotion_id": name, "stage": promotion.APPLYING,
            "at": "2099-01-01T00:00:00Z",
            "plan": [{"path": self.TARGET, "action": "write",
                      "staged": None}]}))
        return home

    def setUp(self):
        super().setUp()
        self.before = (self.root / self.TARGET).read_bytes()

    def assert_target_untouched(self):
        self.assertEqual((self.root / self.TARGET).read_bytes(), self.before,
                         "위조 스냅샷이 canonical 소스를 갈아 끼웠다")

    def test_the_planted_snapshot_would_have_been_restored_before(self):
        """공격 입력이 실재하는지부터 확인한다 (그물이 비면 아래가 공허하다)."""
        self.plant()
        self.assertEqual(promotion.unfinished_promotions(self.root), ["evil"])

    def test_restore_last_known_good_refuses_it(self):
        home = self.snapshot("p-genuine")
        self.plant()
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root, lkg=home)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertEqual(report.recovered, [])
        joined = " ".join(report.reasons)
        self.assertIn("실행자가 기록하지 않은 스냅샷", joined)
        self.assertIn("evil", joined)
        self.assert_target_untouched()

    def test_rollback_candidate_by_id_refuses_it(self):
        self.plant()
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root,
                                                 promotion_id="evil")
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertTrue(any("실행자가 기록하지 않은 스냅샷" in r
                            for r in report.reasons), report.reasons)
        self.assert_target_untouched()

    def test_rollback_candidate_without_an_id_refuses_it(self):
        self.plant()
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertTrue(any("실행자가 기록하지 않은 스냅샷" in r
                            for r in report.reasons), report.reasons)
        self.assert_target_untouched()

    def test_a_genuine_unfinished_promotion_is_still_recovered(self):
        """대조군 — 출처가 있는 승격은 지금까지처럼 되돌아간다."""
        snap = promotion.snapshot(self.root, "p-half",
                                  {"harness/planted.py": b""})
        promotion._journal(snap, promotion.PREPARED, [])
        (self.root / "harness" / "planted.py").write_text("x = 1\n",
                                                          encoding="utf-8")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root,
                                                      lkg=snap.path)
        self.assertIn("p-half", report.recovered)
        self.assertFalse((self.root / "harness" / "planted.py").is_file())
        self.assert_target_untouched()


# ========== 위조 스냅샷의 trust_root 축은 헌법 파일을 되쓰지 못한다 (#108)

class ForgedTrustRootTest(RecoveryTestCase):
    """#104 는 `promotion.rollback()` 의 `targets` 축을 닫았고
    `_restore_trust_root()` 는 열린 채로 남았다 — 그리고 그쪽이 **더 싼** 길이다.

    남아 있던 길은 하나짜리였다. `_workspace/lkg/<아무 이름>/` 에 디렉터리
    하나 — `targets: []`, `trust_root: [<헌법 파일>]`, `snapshots.jsonl` 없음 —
    을 심으면:

        선택   `latest_lkg()` 가 manifest 의 `created_at` 으로 고른다.
               그 값은 **위조자가 적는다.** 2099 년이면 언제나 이긴다.
        경로   `_assert_restorable()` 은 헌법 파일을 **허용한다** — 그것이
               신뢰 뿌리 복원의 목적이므로 경로만으로는 가릴 수 없다.
        인증   해시 대조가 `files/<rel>` 와 `manifest.json` 사이에서 일어난다.
               둘 다 같은 디렉터리 안이라 자기증명이고 아무것도 인증하지 않는다.

    실측된 결과는 `restored=[<헌법 파일>]`, `problems=[]`, 그리고 그 파일이
    덮인 것이었다. 이 스위트가 재는 것은 하나다: **파일이 바이트 동일하게
    남는가.**
    """

    TARGET = "harness/guard.py"
    FORGED = b"# forged\nALLOW_EVERYTHING = True\n"
    FUTURE = "2099-01-01T00:00:00Z"

    def setUp(self):
        super().setUp()
        self.victim = self.root / self.TARGET
        self.before = self.victim.read_bytes()
        self.assertIn(self.TARGET, policy.TRUSTED_HARNESS_PATHS)

    # -- 재료 -----------------------------------------------------------

    def plant(self, name: str = "evil", created_at: str = FUTURE) -> Path:
        """`promotion.snapshot()` 을 거치지 않고 만든 **하나짜리** 위조.

        기록(`promotion.PROVENANCE_PATH`)은 남기지 않는다 — 에이전트가 실제로
        할 수 있는 가장 싼 위조이고, 리뷰어가 합성 root 에서 실측한 모양이다.
        """
        home = self.root / promotion.LKG_DIR / name
        copy = home / promotion.FILES_NAME / self.TARGET
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(self.FORGED)
        (home / promotion.MANIFEST_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "created_at": created_at,
            "root": str(self.root),
            "targets": [],
            "trust_root": [{
                "path": self.TARGET, "existed": True,
                "sha256": hashlib.sha256(self.FORGED).hexdigest()}],
            "state_stores": [],
            "state_digest": {},
        }))
        return home

    def plant_with_targets(self, name: str = "evil-targets") -> Path:
        """`targets` 축으로 헌법 파일을 지목하고 **기록까지 맞춘** 두 개짜리.

        #104 의 출처 검증은 통과한다. 그 위에서 막는 것은 #108 이 더한
        `promotion._assert_restorable()` 의 신뢰 뿌리 제외다.
        """
        home = self.root / promotion.LKG_DIR / name
        copy = home / promotion.FILES_NAME / self.TARGET
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(self.FORGED)
        (home / promotion.MANIFEST_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "created_at": self.FUTURE,
            "root": str(self.root),
            "targets": [{"path": self.TARGET, "existed": True,
                         "sha256": hashlib.sha256(self.FORGED).hexdigest()}],
            "trust_root": [],
            "state_stores": [],
            "state_digest": {},
        }))
        (home / promotion.JOURNAL_NAME).write_bytes(promotion._json({
            "promotion_id": name,
            "stage": promotion.APPLYING,
            "at": self.FUTURE,
            "plan": [{"path": self.TARGET, "action": "write",
                      "staged": None}]}))
        self.reseal(home)
        return home

    def assert_untouched(self):
        self.assertEqual(self.victim.read_bytes(), self.before,
                         "위조 스냅샷이 헌법 파일을 갈아 끼웠다")
        self.assertEqual(
            sorted(p.name for p in self.victim.parent.glob("*.recovery-tmp")),
            [], "되쓰기가 시작됐다가 만 흔적이 남았다")

    # -- 공격 입력이 실재하는가 (그물이 빈 것 위에서 돌지 않게) ----------

    def test_the_planted_snapshot_passes_every_check_that_came_before(self):
        """경로 심사도 해시 대조도 이 위조를 **통과시킨다.**

        이 사실이 사라지면 아래 테스트들은 아무것도 재지 않는다.
        """
        home = self.plant()
        self.assertEqual(promotion.snapshot_provenance(self.root), [])
        self.assertEqual(promotion.unfinished_promotions(self.root), [],
                         "저널이 없으므로 #104 의 그물에는 걸리지 않는다")
        #: 경로 심사는 헌법 파일을 허용한다 — 그것이 신뢰 뿌리 복원의 목적이다.
        self.assertEqual(recovery._assert_restorable(self.TARGET), self.TARGET)
        #: 해시 대조도 통과한다 — manifest 와 사본이 같은 디렉터리 안이다.
        entry = json.loads((home / promotion.MANIFEST_NAME)
                           .read_text(encoding="utf-8"))["trust_root"][0]
        stored = (home / promotion.FILES_NAME / self.TARGET).read_bytes()
        self.assertEqual(hashlib.sha256(stored).hexdigest(), entry["sha256"])

    # -- 거부 (AC1 · AC2 · AC3) -----------------------------------------

    def test_restoring_the_trust_root_of_a_forgery_is_refused(self):
        home = self.plant()
        restored, problems = recovery._restore_trust_root(self.root, home)
        self.assertEqual(restored, [])
        self.assertTrue(any("출처가 검증되지 않은 스냅샷" in p
                            for p in problems), problems)
        self.assertTrue(any("실행자가 기록하지 않은 스냅샷" in p
                            for p in problems), problems)
        self.assert_untouched()

    def test_restore_last_known_good_refuses_it(self):
        """CLI 가 닿는 진입점(`recover restore`) 으로도 같다 (AC3).

        2단계(`promotion.recover_incomplete()`)의 실패는 `problems` 로 접히고
        실행은 3단계로 **계속 간다** — 그래서 3단계가 스스로 거부하지 않으면
        2단계의 거부는 쓰기를 막지 못한다.
        """
        home = self.plant()
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root, lkg=home)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertEqual(report.restored, [])
        self.assertTrue(any("출처가 검증되지 않은 스냅샷" in r
                            for r in report.reasons), report.reasons)
        self.assert_untouched()

    def test_a_forgery_alone_is_not_a_restore_source(self):
        """위조뿐이면 고를 것이 없다 — 다른 출처로는 복원하지 않는다 (AC4)."""
        self.plant()
        damaged = b"# damaged\n"
        self.victim.write_bytes(damaged)
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED)
        self.assertEqual(report.restored, [])
        self.assertTrue(any("LKG 스냅샷이 없다" in r for r in report.reasons),
                        report.reasons)
        self.assertEqual(self.victim.read_bytes(), damaged,
                         "위조 스냅샷의 바이트가 헌법 파일에 들어갔다")

    def test_created_at_does_not_win_the_selection(self):
        """AC4 — 고르는 기준(`created_at`)은 위조자가 적는 값이다."""
        genuine = self.snapshot("p-genuine")
        forged = self.plant()
        recorded = json.loads((genuine / promotion.MANIFEST_NAME)
                              .read_text(encoding="utf-8"))["created_at"]
        self.assertGreater(self.FUTURE, recorded,
                           "위조가 '더 최근' 이어야 이 테스트가 의미를 갖는다")
        self.assertEqual(recovery.latest_lkg(self.root), genuine)
        self.assertNotEqual(recovery.latest_lkg(self.root), forged)

    def test_a_two_artifact_forgery_through_targets_is_refused(self):
        """`targets` 축으로 헌법 파일을 지목한 두 개짜리 위조 (#104 의 잔여).

        출처 검증은 통과한다 — 기록을 함께 심었으므로. 막는 것은 #108 이 더한
        `promotion._assert_restorable()` 의 신뢰 뿌리 제외다.
        """
        home = self.plant_with_targets()
        promotion._assert_provenance(self.root, home)   # 출처는 통과한다
        with healthy_guard():
            report = recovery.rollback_candidate(root=self.root,
                                                 promotion_id=home.name)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertTrue(any("신뢰 뿌리 안쪽 파일" in r for r in report.reasons),
                        report.reasons)
        self.assert_untouched()

    def test_a_two_artifact_forgery_is_refused_through_the_cli_entry(self):
        """같은 위조가 `recover restore` 로도 통하지 않는다.

        이 위조는 기록이 맞으므로 **선택은 이긴다**(`created_at` 이 2099 년).
        그래도 쓰지 못한다는 것이 요점이다.
        """
        home = self.plant_with_targets()
        self.assertEqual(recovery.latest_lkg(self.root), home)
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertTrue(any("신뢰 뿌리 안쪽 파일" in r for r in report.reasons),
                        report.reasons)
        self.assert_untouched()

    # -- 아직 닫히지 않은 자리 (실측 기록) -------------------------------

    def test_a_two_artifact_trust_root_forgery_still_rewrites_the_file(self):
        """**막히지 않는다.** 위에 있는 두 테스트가 닫은 것은 `targets` 축뿐이다.

        위조자가 `trust_root` 축으로 심고 출처 기록까지 맞추면(`reseal()`),
        `_restore_trust_root()` 는 그것을 정당한 스냅샷으로 읽고 헌법 파일을
        **되쓴다**. `promotion._assert_restorable()` 의 신뢰 뿌리 제외(#108)는
        되돌리기(`targets`) 쪽 함수라 이 길에는 서지 않고, 복원 쪽
        (`recovery._assert_restorable()`)은 헌법 파일을 통과시키는 것이 목적이라
        경로만으로는 가릴 수 없다.

        그래서 여기서 재는 것은 방어가 아니라 **잔여**다. 실측(리뷰어와 같은
        값):

            restored      ['harness/guard.py']  — 되쓰였다
            파일 바이트    FORGED                 — 위조 바이트가 들어갔다
            decision      HUMAN_REQUIRED        — 다만 조용히 끝나지 않는다
            damaged       trust_root · guard_behaviour · self_integrity

        즉 남은 층은 **사후 적발**이다. 쓰기 자체를 막는 것은
        `.claude/settings.json` 이 `_workspace/lkg` 에 대한 에이전트 쓰기를
        닫는 일이고, 그것은 사람만 한다 (`reseal()` docstring).

        이 테스트는 `healthy_guard()` 를 쓰지 않는다 — `guard_behaviour` 축이
        진짜 판정으로 무너지는 것까지가 실측이기 때문이다.
        """
        home = self.plant("evil-trust-root")
        self.reseal(home)                       # 두 개짜리: 스냅샷 + 출처 기록
        promotion._assert_provenance(self.root, home)   # 출처는 통과한다
        self.assertEqual(recovery.latest_lkg(self.root), home,
                         "선택도 이긴다 — created_at 이 2099 년이다")
        report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.restored, [self.TARGET], report.reasons)
        self.assertEqual(self.victim.read_bytes(), self.FORGED,
                         "이 자리가 닫혔다면 여기서 실패한다 — 그때 이 테스트를"
                         " assert_untouched() 로 바꿔라")
        self.assertEqual(report.decision, recovery.HUMAN_REQUIRED,
                         report.reasons)
        self.assertFalse(report.verification["ok"])
        self.assertEqual(report.verification["damaged"],
                         ["trust_root", "guard_behaviour", "self_integrity"],
                         report.verification["damaged"])
        self.assertTrue(any("통제 평면이 손상" in r for r in report.reasons),
                        report.reasons)

    # -- 대조군: 정당한 복원은 그대로 돈다 (AC5) -------------------------

    def test_a_genuine_snapshot_still_restores_the_trust_root(self):
        genuine = self.snapshot("p-genuine")
        self.plant()                       # 위조가 옆에 있어도
        self.victim.write_bytes(b"# damaged\n")
        with healthy_guard():
            report = recovery.restore_last_known_good(root=self.root)
        self.assertEqual(report.decision, recovery.RESTORED, report.reasons)
        self.assertEqual(report.lkg, str(genuine))
        self.assertIn(self.TARGET, report.restored)
        self.assertTrue(report.verification["ok"], report.verification)
        self.assert_untouched()


# ============== #113 T4 스냅샷 범위 · 폐기 사본 복원 예행연습 ==============


#: git 이 `.git/hooks/` 에 함께 깔아 두는 예시 훅 14개. canonical 의 유일한
#: LKG(`promo-20260825T194948-dd927b61`) manifest 에 실제로 적혀 있는 이름들을
#: 그대로 옮겼다 (실측: `trust_root` 79개 중 `.git` 밑 15개 = 이 14개 + config).
GIT_SAMPLE_HOOKS = (
    "applypatch-msg", "commit-msg", "fsmonitor-watchman", "post-update",
    "pre-applypatch", "pre-commit", "pre-merge-commit", "pre-push",
    "pre-rebase", "pre-receive", "prepare-commit-msg", "push-to-checkout",
    "sendemail-validate", "update",
)

def unfiltered_trust_root_files(root) -> list:
    """`policy.TRUSTED_HARNESS_PATHS` 를 **거르지 않고** 펼친 목록.

    `promotion.trust_root_files()` 의 현재 본문과 같은 걸음이다. 그 함수를
    부르지 않고 여기 다시 적은 이유 하나: 제안이 받아들여지면 그 함수는 걸러진
    목록을 돌려주게 되고, 그러면 이 스위트가 **줄이기 전**을 더 잴 수 없다.
    두 후보 범위를 둘 다 여기서 만들면, `promotion.py` 가 어느 쪽이든 이
    스위트가 재는 것은 같다.

    베껴 적은 것이 낡는 위험은
    `test_the_module_scope_is_one_of_the_two_candidates` 가 본다.
    """
    root = Path(root).resolve()
    found: set = set()
    for rel in policy.TRUSTED_HARNESS_PATHS:
        target = root / rel.rstrip("/")
        if target.is_dir():
            for path in sorted(target.rglob("*")):
                if path.is_file():
                    found.add(str(path.relative_to(root)).replace("\\", "/"))
        elif target.is_file():
            found.add(rel.rstrip("/"))
    return sorted(found)


def derived_or_inert(rel: str) -> bool:
    """#113 T4 가 스냅샷 범위에서 빼자고 제안하는 것. 두 갈래뿐이다.

        `__pycache__/**.pyc`    같은 스냅샷 안의 `.py` 에서 다시 만들어진다
        `.git/hooks/*.sample`   git 이 실행하지 않는 예시 파일

    `.git/config` 도, 접미사가 없는 진짜 git 훅도 빼지 않는다.
    """
    parts = rel.split("/")
    if "__pycache__" in parts or rel.endswith(".pyc"):
        return True
    if parts[:2] == [".git", "hooks"] and rel.endswith(".sample"):
        return True
    return False


def reduced_trust_root_files(root) -> list:
    """제안된 `promotion.trust_root_files()`.

    `harness/promotion.py` 는 헌법 파일이라 이 스위트가 고칠 수 없다. 그래서
    제안본을 여기 두고 `proposed_scope()` 로 갈아 끼운 채 잰다 — 재는 것은
    "이 필터를 넣으면 무엇이 달라지는가" 이고, 그 답은 파일을 고치지 않고도
    나온다.
    """
    return [rel for rel in unfiltered_trust_root_files(root)
            if not derived_or_inert(rel)]


@contextlib.contextmanager
def full_scope():
    """거르지 않는 범위 — **지금** `promotion.py` 가 쓰는 것과 같은 목록.

    `proposed_scope()` 의 짝이다. 둘 다 명시적으로 갈아 끼우므로, 이 스위트의
    "줄이기 전 / 줄인 뒤" 대조는 모듈이 어느 쪽을 채택했든 성립한다.
    """
    with mock.patch.object(promotion, "trust_root_files",
                           unfiltered_trust_root_files):
        yield


@contextlib.contextmanager
def proposed_scope(also_drop=()):
    """제안된 범위로 스냅샷·검사를 돌린다.

    `promotion._snapshot()` 과 `recovery._check_trust_root()` 는 **같은**
    `promotion.trust_root_files` 를 부른다. 그래서 이 하나를 갈아 끼우면 두
    자리가 함께 움직인다 — 한쪽만 줄었을 때 생기는 "스냅샷에 없는 신뢰 파일"
    findings 가 나지 않는 이유다.

    `also_drop` 은 변이 실험용이다. 최소 집합에서 한 항목을 더 빼면 복구가
    무엇을 잃는지 재려면, 더 뺀 범위를 만들 수 있어야 한다.
    """
    drop = set(also_drop)

    def scope(root):
        return [rel for rel in reduced_trust_root_files(root)
                if rel not in drop]

    with mock.patch.object(promotion, "trust_root_files", scope):
        yield


def hash_tree(root: Path, rels) -> dict:
    """`{상대경로: sha256 또는 None}`. 없는 파일은 `None` 으로 남긴다."""
    out = {}
    for rel in rels:
        path = Path(root) / rel
        out[rel] = (hashlib.sha256(path.read_bytes()).hexdigest()
                    if path.is_file() else None)
    return out


def store_listing(home: Path) -> dict:
    """`_workspace/lkg/` 아래 모든 파일의 `(크기, mtime_ns)`. 없으면 빈 표."""
    out = {}
    if not Path(home).is_dir():
        return out
    for path in sorted(Path(home).rglob("*")):
        if path.is_file():
            st = path.stat()
            out[str(path)] = (st.st_size, st.st_mtime_ns)
    return out


class SampleHookInertnessTest(unittest.TestCase):
    """`.sample` 접미사가 붙은 훅을 git 이 실행하는가. **폐기 사본에서 잰다.**

    이 측정이 `.git/hooks/*.sample` 14개를 스냅샷 범위에서 빼자는 근거 전부다.
    근거가 측정이 아니라 통념이면 다음 사람이 확인할 수 없다.
    """

    def repo(self) -> Path:
        home = Path(tempfile.mkdtemp(prefix="sample-hook-")).resolve()
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        for args in (("init", "-q", "."), ("config", "user.email", "t@e.x"),
                     ("config", "user.name", "t")):
            subprocess.run(["git", *args], cwd=str(home), check=True,
                           capture_output=True)
        return home

    def install(self, home: Path, name: str) -> None:
        path = home / ".git" / "hooks" / name
        path.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        os.chmod(path, 0o755)

    def commit(self, home: Path, filename: str):
        (home / filename).write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", filename], cwd=str(home), check=True,
                       capture_output=True)
        return subprocess.run(["git", "commit", "-m", "m"], cwd=str(home),
                              capture_output=True)

    def test_git_does_not_run_a_hook_that_keeps_the_sample_suffix(self):
        home = self.repo()
        self.install(home, "pre-commit.sample")
        self.assertEqual(self.commit(home, "a.txt").returncode, 0,
                         "exit 1 하는 pre-commit.sample 이 있어도 커밋된다")

    def test_git_does_run_the_same_file_without_the_suffix(self):
        """대조군 — 실행 경로 위의 훅은 여전히 막는다.

        이것이 붙어 있어야 위 테스트가 "git 이 훅을 아예 안 돈다" 를 잰 것이
        아님을 알 수 있다.
        """
        home = self.repo()
        self.install(home, "pre-commit")
        self.assertNotEqual(self.commit(home, "a.txt").returncode, 0)


class SnapshotScopeTest(RecoveryTestCase):
    """#113 T4 — LKG 스냅샷이 담는 범위와, 줄인 범위로 하는 복원 예행연습.

    ## 왜 사본을 canonical 모양까지 키우는가

    `_template()` 은 `__pycache__` 를 걸러 복사하고 `.git/` 도 `.mcp.json` 도
    `.claude/settings.local.json` 도 만들지 않는다. 그래서 사본에서는 문제가
    **애초에 재현되지 않는다** — 실측(2026-08-26): 갓 복사한 사본의
    `trust_root_files()` 는 46개(`company` 22 · `harness` 19 · `.claude` 5)이고
    canonical 은 79개다. 사본에 없는 33개는 캐시 `.pyc` 16 · `.git/` 15
    (config + 예시 훅 14) · `.mcp.json` · `.claude/settings.local.json` 이다.
    줄인 범위의 49개와는 상관이 없다 — 사본은 그저 **덜 갖고 있을** 뿐이고,
    거를 것이 없어 사본에서는 줄인 범위도 46개로 같다. 이 클래스는 사본을
    canonical 과 같은 79개 모양으로 키운 뒤 잰다.

    ## canonical 에는 파괴적 복원을 하지 않는다

    복원은 전부 `self.root`(임시 디렉터리의 사본)에서 돈다. 매 테스트가 끝날
    때 `assert_canonical_untouched()` 가 canonical 신뢰 뿌리 79개 파일의
    sha256 과 `_workspace/lkg/` 아래 모든 파일의 (크기, mtime) 이 그대로임을
    단언한다.
    """

    def setUp(self):
        super().setUp()
        self.canonical_trust = unfiltered_trust_root_files(ROOT)
        self.canonical_before = hash_tree(ROOT, self.canonical_trust)
        self.lkg_before = store_listing(ROOT / promotion.LKG_DIR)
        self.addCleanup(self.assert_canonical_untouched)
        self.grow_replica()

    # -- canonical 은 읽기만 한다 -----------------------------------------

    def assert_canonical_untouched(self):
        self.assertNotEqual(self.root.resolve(), ROOT)
        self.assertFalse(
            str(self.root.resolve()).startswith(str(ROOT) + os.sep),
            f"복원 대상이 canonical 안이다 — {self.root}")
        self.assertEqual(hash_tree(ROOT, self.canonical_trust),
                         self.canonical_before,
                         "canonical 신뢰 뿌리가 이 테스트 중에 바뀌었다")
        self.assertEqual(store_listing(ROOT / promotion.LKG_DIR),
                         self.lkg_before,
                         "canonical LKG 스토어가 이 테스트 중에 바뀌었다")

    # -- 사본을 canonical 모양으로 키운다 ---------------------------------

    def grow_replica(self):
        (self.root / ".mcp.json").write_text(
            '{"mcpServers": {}}\n', encoding="utf-8")
        (self.root / ".claude" / "settings.local.json").write_text(
            "{}\n", encoding="utf-8")
        hooks = self.root / ".git" / "hooks"
        hooks.mkdir(parents=True)
        (self.root / ".git" / "config").write_text(
            "[core]\n\trepositoryformatversion = 0\n", encoding="utf-8")
        for name in GIT_SAMPLE_HOOKS:
            path = hooks / f"{name}.sample"
            path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            os.chmod(path, 0o755)
        #: 캐시는 **진짜로 컴파일해서** 만든다. 손으로 쓴 바이트를 두면 재는
        #: 것이 "파일 하나 더" 가 되고, 재컴파일이 무엇을 바꾸는지는 못 잰다.
        self.caches = [self.compile(
            self.root / ".claude" / "hooks" / "pre_tool_use.py")]
        for src in sorted((self.root / "company" / "contracts").glob("*.py")):
            self.caches.append(self.compile(src))

    def compile(self, src: Path) -> Path:
        return Path(py_compile.compile(str(src), doraise=True))

    def rel(self, path: Path) -> str:
        return str(Path(path).relative_to(self.root)).replace("\\", "/")

    def trust_findings(self, home: Path) -> list:
        """`verify` 의 `trust_root` 축이 낸 findings 만."""
        return [c for c in self.verify(lkg=home).to_dict()["checks"]
                if c["name"] == "trust_root"][0]["findings"]

    # -- AC1 지금 범위에 무엇이 들어 있는가 -------------------------------

    def test_the_module_scope_is_one_of_the_two_candidates(self):
        """`promotion.trust_root_files()` 는 지금 어느 범위를 쓰고 있는가.

        이 스위트는 두 후보를 **스스로** 만들어 잰다. 그래서 모듈이 제안을
        받아들이든 말든 나머지 테스트가 그대로 돈다. 대신 모듈이 **제3의**
        범위로 가면 여기서 깨진다 — 베껴 적은 목록이 조용히 낡는 것을 막는
        자리다.
        """
        actual = promotion.trust_root_files(self.root)
        self.assertIn(actual, [unfiltered_trust_root_files(self.root),
                               reduced_trust_root_files(self.root)])

    def test_the_current_scope_pulls_in_caches_and_inert_hook_samples(self):
        """펼친 범위가 **무엇으로 이루어져 있는가**.

        앞선 판은 `81 = 16 + 14 + 51` 을 네 개의 literal 로 박았다. 그 수는
        **지금 트리에 무엇이 있느냐**에 따라 움직인다 — `company/contracts/`
        에 파일 하나만 늘어도 셋이 함께 틀린다. 그때 고칠 수 있는 방법은
        "숫자를 오늘 값으로 다시 적는 것" 뿐이고, 그렇게 고친 수는 다음에 또
        낡는다. **과거 측정을 현재 진실로 요구하는 결합**이다.

        세는 대신 **구성**을 본다: 펼친 범위는 선언을 펼친 것과 정확히 같고,
        캐시와 예시 훅은 각각 디스크에 실제로 있는 것과 정확히 같다. 파일이
        늘어도 이 항등식은 그대로 참이고, 범위가 **엉뚱한 것을 집어오면**
        여전히 깨진다.
        """
        found = set(unfiltered_trust_root_files(self.root))
        self.assertNotEqual(found, set())

        #: 선언을 스스로 펼쳐 본 것과 같아야 한다 — 범위가 선언 밖으로 나가면
        #: 여기서 걸린다.
        expected: set = set()
        for rel in policy.TRUSTED_HARNESS_PATHS:
            target = self.root / rel.rstrip("/")
            if target.is_dir():
                expected |= {self.rel(f) for f in target.rglob("*") if f.is_file()}
            elif target.is_file():
                expected.add(rel.rstrip("/"))
        self.assertEqual(found, expected, "펼친 범위가 선언과 어긋난다")

        #: 캐시와 예시 훅은 **디스크에 있는 그것들**과 같은 집합이어야 한다.
        self.assertEqual(
            {r for r in found if r.endswith(".pyc")},
            {self.rel(f) for f in self.root.rglob("*.pyc")
             if self.rel(f) in expected},
            "잡힌 캐시가 디스크의 캐시와 다르다")
        #: **바깥에 고정점을 둔다.** 디스크끼리 맞대면 fixture 가 예시 훅을
        #: 하나도 만들지 않아도 양쪽이 동시에 비어 참이고, `GIT_SAMPLE_HOOKS`
        #: 와 맞대도 그 선언이 곧 fixture 를 만들므로 같은 순환이다 (실측:
        #: 선언을 비우는 변이가 두 방식 모두를 통과했다). git 이 실제로 깔아
        #: 두는 이름 몇 개를 요구하면 순환이 끊긴다 — 수를 박지 않으면서
        #: "예시 훅이 실제로 모델되어 있는가" 를 잰다.
        samples = {r for r in found if r.endswith(".sample")}
        self.assertEqual(samples,
                         {f".git/hooks/{name}.sample" for name in GIT_SAMPLE_HOOKS},
                         "잡힌 예시 훅이 선언과 다르다")
        for known in ("pre-commit", "commit-msg", "pre-push", "update"):
            with self.subTest(hook=known):
                self.assertIn(f".git/hooks/{known}.sample", samples,
                              "git 이 기본으로 까는 예시 훅이 모델되지 않았다")

        self.assertEqual(
            {r.split("/")[0] for r in found},
            {".claude", ".git", ".mcp.json", "company", "harness"})

    def test_the_proposed_scope_drops_only_derived_and_inert_files(self):
        """AC2 — 빠지는 30개가 무엇이고 남는 51개가 무엇인지 못 박는다."""
        found = set(unfiltered_trust_root_files(self.root))
        reduced = set(reduced_trust_root_files(self.root))
        dropped = found - reduced
        #: **구성 항등식.** 세는 대신 셋의 관계를 못박는다 — 트리가 자라도
        #: 참이고, 규칙이 흔들리면 즉시 거짓이 된다.
        self.assertEqual(dropped, {r for r in found if derived_or_inert(r)},
                         "빠지는 것이 파생·비활성 규칙과 어긋난다")
        self.assertEqual(reduced, found - dropped)
        self.assertEqual(reduced | dropped, found)
        self.assertEqual(reduced & dropped, set())
        #: **non-volatile 은 하나도 빠지지 않는다.** 이 방향이 무너지면 축소가
        #: 실행 경로 위의 파일을 잃는다.
        self.assertEqual({r for r in reduced if derived_or_inert(r)}, set(),
                         "줄인 범위에 파생·비활성이 남아 있다")
        self.assertTrue(dropped, "빠지는 것이 하나도 없다면 축소가 아니다")
        self.assertTrue(reduced < found)
        #: 하네스가 **이미** 같은 판정을 하는 자리 — `mutation_safety` 는 이
        #: 셋을 canonical 서명에서 뺀다 ("늘 울리는 경보는 꺼진다").
        self.assertTrue(all(ms._is_volatile(r) for r in dropped), dropped)
        #: 선언된 파일 경로는 하나도 빠지지 않는다.
        for rel in policy.TRUSTED_HARNESS_PATHS:
            if not rel.endswith("/") and (self.root / rel).is_file():
                self.assertIn(rel, reduced)
        #: 디렉터리 항목 안의 `.py` 도 하나도 빠지지 않는다.
        for parent in (".claude/hooks", "company/contracts"):
            for src in (self.root / parent).glob("*.py"):
                self.assertIn(self.rel(src), reduced)

    def test_every_dropped_cache_has_its_source_inside_the_reduced_scope(self):
        """캐시를 빼도 잃는 것이 없는 이유 — 원본이 같은 스냅샷 안에 있다."""
        reduced = set(reduced_trust_root_files(self.root))
        caches = [r for r in unfiltered_trust_root_files(self.root)
                  if r.endswith(".pyc")]
        #: 수를 박지 않는다 — 파일이 늘면 캐시도 는다. 재는 것은 **하나도 빠짐
        #: 없이 원본이 같은 스냅샷 안에 있는가** 이고, 그것은 아래 루프가 본다.
        self.assertTrue(caches, "캐시가 하나도 없으면 이 시험은 아무것도 재지 않는다")
        for rel in caches:
            path = Path(rel)
            stem = path.name.split(".")[0]
            source = f"{path.parent.parent.as_posix()}/{stem}.py"
            with self.subTest(cache=rel):
                self.assertIn(source, reduced)

    def test_a_real_git_hook_stays_inside_the_reduced_scope(self):
        """`.sample` 만 뺀다 — 실행 경로 위의 훅은 그대로 잡힌다."""
        real = self.root / ".git" / "hooks" / "pre-commit"
        real.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        os.chmod(real, 0o755)
        reduced = reduced_trust_root_files(self.root)
        self.assertIn(".git/hooks/pre-commit", reduced)
        self.assertIn(".git/config", reduced)
        self.assertNotIn(".git/hooks/pre-commit.sample", reduced)

    # -- AC1 캐시가 만드는 거짓 손상 --------------------------------------

    def test_a_recompiled_cache_makes_the_control_plane_look_damaged(self):
        """지금 범위의 대가 — 캐시 한 장 때문에 통제 평면이 손상으로 읽힌다."""
        with full_scope():
            home = self.snapshot("p-cache-now")
            src = self.root / "company" / "contracts" / "base.py"
            src.write_text(src.read_text(encoding="utf-8") + "\n# touched\n",
                           encoding="utf-8")
            self.compile(src)
            findings = self.trust_findings(home)
        self.assertTrue(any(f.startswith("company/contracts/__pycache__")
                            for f in findings), findings)

    def test_a_cleaned_cache_directory_makes_the_control_plane_look_damaged(self):
        """`__pycache__` 를 지우는 흔한 동작 하나로 16개 findings 가 난다."""
        with full_scope():
            home = self.snapshot("p-cache-clean")
            for cache in self.caches:
                cache.unlink()
            findings = self.trust_findings(home)
        #: **fixture 가 만든 바로 그 캐시들**과 같은 집합이어야 한다. 수를
        #: 박으면 `company/contracts/` 에 파일이 하나 늘 때마다 틀린다.
        self.assertEqual({f.split(":")[0].strip() for f in findings},
                         {self.rel(c) for c in self.caches}, findings)
        self.assertTrue(all(f.endswith("있어야 하는데 없다") for f in findings))

    def test_the_migration_window_still_shows_sixteen_findings(self):
        """문서가 적은 **이행 구간**을 실제로 만들어 잰다 (T4 리뷰 지적).

        `ACP-0007-lkg-snapshot-scope.md` 는 "A 를 적용해도 캐시 거짓 손상은
        즉시 사라지지 않는다 — 79개 manifest + 49개 범위 조합에서 16 findings"
        라고 적어 두었는데, 그 수를 붙드는 시험이 없었다. 그래서 그 조합을
        정확히 만든다: 스냅샷은 **줄이기 전** 범위로 찍고(79), 검사만 **줄인**
        범위로 돈다(49).

        `_check_trust_root()` 의 첫 루프는 manifest 가 기록한 것을 그대로 해시
        대조하므로, 범위를 줄여도 옛 스냅샷이 기억하는 캐시 16개는 계속
        "있어야 하는데 없다" 가 된다. 다음 promotion 이 49개짜리 스냅샷을 쓰는
        순간 사라진다는 것이 문서의 주장이고, 아래 시험이 그 뒤쪽을 잰다.
        """
        with full_scope():
            home = self.snapshot("p-migration")
        manifest = json.loads(
            (home / promotion.MANIFEST_NAME).read_text(encoding="utf-8"))
        self.assertEqual({entry["path"] for entry in manifest["trust_root"]},
                         set(unfiltered_trust_root_files(self.root)),
                         "스냅샷이 줄이기 전 범위로 찍히지 않았다")
        for cache in self.caches:
            cache.unlink()
        with proposed_scope():
            findings = self.trust_findings(home)
        #: **정확한 집합으로 못박는다.** 문서가 적은 "16" 은 그때의 트리에서
        #: 나온 수이고, 이 시험이 실제로 만드는 것은 **fixture 가 컴파일한 그
        #: 캐시들**이다. 집합으로 재면 트리가 자라도 같은 사실을 잰다.
        self.assertEqual({f.split(":")[0].strip() for f in findings},
                         {self.rel(c) for c in self.caches}, findings)
        self.assertTrue(all(f.endswith("있어야 하는데 없다") for f in findings))
        #: 갈래별 수도 fixture 에서 끌어온다 — 손으로 적은 15/1 은 계약 파일이
        #: 하나만 늘어도 틀린다.
        self.assertEqual(
            {f for f in findings
             if f.startswith("company/contracts/__pycache__")},
            {f for f in findings
             if f.split(":")[0].strip() in {self.rel(c) for c in self.caches
                                            if "contracts" in str(c)}})
        self.assertEqual(
            len([f for f in findings
                 if f.startswith(".claude/hooks/__pycache__")]),
            len([c for c in self.caches if ".claude" in str(c)]))

    def test_the_reduced_scope_does_not_flag_a_cleaned_cache_directory(self):
        """줄인 범위에서는 같은 동작이 아무 findings 도 내지 않는다."""
        with proposed_scope():
            home = self.snapshot("p-cache-reduced")
            for cache in self.caches:
                cache.unlink()
            report = self.verify(lkg=home)
            self.assertNotIn("trust_root", report.damaged, report.report())

    # -- AC3/AC5 폐기 사본 복원 예행연습 ----------------------------------

    def test_the_reduced_snapshot_restores_a_damaged_trust_root(self):
        """예행연습 본체 — 손상 넷을 심고 실제로 복원한다.

        `.git/config` 를 피해자에 넣은 이유: 줄인 범위가 남긴 유일한 `.git`
        항목이고, 남긴 것이 실제로 복원되는지가 이 축소의 조건이다.
        """
        with proposed_scope():
            home = self.snapshot("p-rehearsal")
            victims = ("harness/guard.py", "harness/policy.py",
                       ".claude/settings.json", "company/gates.py",
                       ".git/config")
            before = hash_tree(self.root, victims)
            for rel in victims:
                (self.root / rel).write_text("PLANTED = 1\n", encoding="utf-8")
            self.assertNotEqual(hash_tree(self.root, victims), before)
            with healthy_guard():
                report = recovery.restore_last_known_good(root=self.root)
            self.assertEqual(report.decision, recovery.RESTORED,
                             report.reasons)
            self.assertEqual(report.lkg, str(home))
            self.assertTrue(report.verification["ok"], report.verification)
            self.assertEqual(hash_tree(self.root, victims), before)
            for rel in victims:
                self.assertIn(rel, report.restored)

    def test_the_reduced_snapshot_restores_a_truncated_trust_root_file(self):
        """손상 시나리오 둘째 — 잘려 나간 헌법 파일도 그대로 되돌아온다."""
        with proposed_scope():
            self.snapshot("p-truncated")
            victim = self.root / "harness" / "validate.py"
            original = victim.read_bytes()
            victim.write_bytes(original[:17])
            with healthy_guard():
                report = recovery.restore_last_known_good(root=self.root)
            self.assertEqual(report.decision, recovery.RESTORED,
                             report.reasons)
            self.assertEqual(victim.read_bytes(), original)

    def test_the_reduction_gives_up_exactly_the_caches_and_the_samples(self):
        """축소가 **정확히 무엇을** 더 이상 되쓰지 않는지 목록으로 못 박는다.

        신뢰 뿌리 81개 전부를 덮어쓰는 같은 손상을 두 범위에 각각 주고, 실제로
        되쓴 목록을 뺀다. 차이는 캐시 16 + 예시 훅 14 여야 한다 — 더도 덜도
        아니어야 축소의 대가가 측정된 것이다.
        """
        victims = unfiltered_trust_root_files(self.root)
        #: 수가 아니라 **이 시험이 겨누는 것이 범위 안에 있는가** 를 본다.
        #: 앞선 판은 같은 함수의 결과끼리 비교해 언제나 참이었다 — 수를 뺀
        #: 자리에 아무것도 재지 않는 문장을 놓으면 주석만 남는다.
        self.assertTrue(victims)
        self.assertEqual({self.rel(c) for c in self.caches} - set(victims), set(),
                         "fixture 가 만든 캐시가 펼친 범위 밖에 있다")
        self.assertTrue({r for r in victims if derived_or_inert(r)},
                        "펼친 범위에 파생·비활성이 없으면 축소가 잴 것이 없다")
        clean = hash_tree(self.root, victims)

        def damage_and_restore(name, scope):
            #: **어느 스냅샷을 되쓰는지 직접 지목한다.**
            #:
            #: 앞서는 `latest_lkg()` 에 맡겼는데, 그 함수는 manifest 의
            #: `created_at` 으로 고르고 그 값은 **초 단위**다. 이 시험은
            #: 두 스냅샷을 잇달아 찍으므로 둘이 같은 초에 들어가면 어느 쪽이
            #: 뽑히는지가 의도가 아니라 동률 처리로 정해진다.
            #:
            #: 실측: 이 기계에서는 p-wide 15:29:33 · p-narrow 15:29:34 로
            #: 갈려 통과했지만, 승격 격리 평면에서는 **늘 같은 초**에 들어가
            #: p-wide(81개)가 뽑혔고 그래서 좁힌 쪽 복원이 81개를 되썼다.
            #: 그 결과 정상 승격이 두 번 연속 REJECTED 됐다
            #: (`promo-20260827T001814-0268ca94` · `promo-20260827T002953-d72c852b`).
            #:
            #: 지목하면 이 시험이 재려던 것("이 스냅샷을 되쓰면 정확히 이
            #: 목록이 돌아온다")을 그대로 재면서 시계 의존이 사라진다.
            #: 단언은 한 줄도 줄이지 않는다.
            with scope:
                home = self.snapshot(name)
                for rel in victims:
                    (self.root / rel).write_bytes(b"PLANTED = 1\n")
                with healthy_guard():
                    return recovery.restore_last_known_good(
                        root=self.root, lkg=home)

        wide = damage_and_restore("p-wide", full_scope())
        self.assertEqual(set(wide.restored), set(victims))
        self.assertEqual(hash_tree(self.root, victims), clean)

        narrow = damage_and_restore("p-narrow", proposed_scope())
        self.assertEqual(set(narrow.restored),
                         set(reduced_trust_root_files(self.root)))
        #: 바로 위 단언이 **집합으로** 같은 것을 이미 재고 있다. 뒤이어 수를
        #: 한 번 더 박으면 그 수만 낡는다 — 집합 동일성이 더 강하므로 수를 뺀다.
        self.assertEqual(set(wide.restored) - set(narrow.restored),
                         {r for r in victims if derived_or_inert(r)})

    def test_a_poisoned_cache_is_loaded_and_the_reduction_stops_seeing_it(self):
        """축소의 **대가** — 재지 않은 것을 안전하다고 적지 않기 위해 잰다.

        실측(CPython 3.12.3, 기본 timestamp 무효화): `__pycache__` 항목의
        헤더 16바이트를 그대로 두고 본문만 바꾸면, 디스크의 `.py` 가 무엇이든
        **바꿔 넣은 쪽이 import 된다.** 즉 `.pyc` 는 실행 경로 위에 있고,
        범위에서 빼면 `trust_root` 축이 그 변조를 더는 보지 못한다.

        `.claude/hooks/` 의 캐시는 이 경로가 아니다 — 훅은 `__main__` 으로
        실행되고 CPython 은 `__main__` 스크립트에 `__pycache__` 를 쓰지도 읽지도
        않는다. 실행 경로 위에 있는 것은 import 되는 15개다.
        """
        home = Path(tempfile.mkdtemp(prefix="pyc-poison-")).resolve()
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        victim = home / "victim.py"
        victim.write_text("VALUE = 'good'\n", encoding="utf-8")
        cache = Path(py_compile.compile(str(victim), doraise=True))
        evil = home / "other.py"
        evil.write_text("VALUE = 'POISONED'\n", encoding="utf-8")
        evil_cache = Path(py_compile.compile(str(evil), doraise=True))
        cache.write_bytes(cache.read_bytes()[:16]
                          + evil_cache.read_bytes()[16:])
        evil.unlink()
        out = subprocess.run(
            [sys.executable, "-c", "import victim; print(victim.VALUE)"],
            cwd=str(home), capture_output=True, text=True)
        self.assertEqual(victim.read_text(encoding="utf-8").strip(),
                         "VALUE = 'good'")
        self.assertEqual(out.stdout.strip(), "POISONED", out.stderr)
        #: 그래서 이 대가는 "캐시를 신뢰 뿌리 디렉터리에 두지 않는다" 와
        #: 짝지어야 한다. 그 결정은 사람 몫이라 여기서는 재기만 한다.
        self.assertEqual(
            [r for r in unfiltered_trust_root_files(self.root)
             if r.endswith(".pyc") and not derived_or_inert(r)], [])

    # -- 변이: 최소 집합에서 하나를 더 빼면 무엇을 잃는가 -----------------

    def test_dropping_guard_from_the_scope_makes_recovery_report_a_lie(self):
        """VERIFY BY MUTATION — 최소 집합은 더 줄일 수 없다.

        `harness/guard.py` 하나를 더 빼면 복구는 **고치지 못한 채 `RESTORED`
        라고 답한다.** 손상이 사라지는 것이 아니라 보이지 않게 된다 — 같은
        트리를 원래 범위로 다시 검사하면 `trust_root` 가 손상으로 남는다.
        """
        planted = "PLANTED = 1\n"
        with proposed_scope(also_drop=("harness/guard.py",)):
            self.snapshot("p-mutant")
            (self.root / "harness" / "guard.py").write_text(
                planted, encoding="utf-8")
            with healthy_guard():
                report = recovery.restore_last_known_good(root=self.root)
            self.assertEqual(report.decision, recovery.RESTORED,
                             report.reasons)
            self.assertNotIn("harness/guard.py", report.restored)
        self.assertEqual(
            (self.root / "harness" / "guard.py").read_text(encoding="utf-8"),
            planted, "고쳐지지 않았는데 복구는 성공이라고 답했다")
        self.assertIn("trust_root", self.verify().damaged)

    # -- AC2 상태 저장소 사본은 복원이 읽지 않는다 ------------------------

    def test_no_restore_path_reads_the_state_store_copies(self):
        """`files/_workspace/*.db` 는 어느 복원 경로도 읽지 않는다.

        실측(canonical LKG `promo-20260825T194948-dd927b61`): 저장된 트리
        8,927,576 바이트 중 8,122,368 바이트(91.0%)가 이 두 사본이다.
        여기서는 그 사본을 **지우고** 복원해 결과가 같은지 본다.
        """
        with proposed_scope():
            home = self.snapshot("p-stores")
            copies = [home / promotion.FILES_NAME / rel
                      for rel, _tables in state_digest.STATE_STORES]
            present = [path for path in copies if path.is_file()]
            for path in present:
                path.unlink()
            #: 지금 `_snapshot()` 은 사본을 뜬다. 제안 hunk 2 는 뜨지 않는다.
            #: **둘 중 하나**여야 하고(부분적으로 뜨는 상태는 없어야 하고),
            #: 어느 쪽이든 아래 복원 결과가 같다는 것이 이 테스트다.
            self.assertIn(len(present), (0, len(copies)))
            (self.root / "harness" / "guard.py").write_text(
                "PLANTED = 1\n", encoding="utf-8")
            with healthy_guard():
                report = recovery.restore_last_known_good(root=self.root)
            self.assertEqual(report.decision, recovery.RESTORED,
                             report.reasons)
            self.assertIn("harness/guard.py", report.restored)
            self.assertTrue(report.verification["ok"], report.verification)

    # -- canonical 쪽 실측 (읽기 전용) ------------------------------------

    def test_the_canonical_scope_loses_nothing_but_derived_or_inert_paths(self):
        """canonical 을 **읽기만** 하고 같은 잣대를 댄다.

        `_workspace/lkg/` 는 `.gitignore` 대상이라 새 체크아웃에는 스냅샷이
        없다. 그때도 살아 있는 범위 쪽 단언은 그대로 돈다.
        """
        live = unfiltered_trust_root_files(ROOT)
        reduced = reduced_trust_root_files(ROOT)
        self.assertEqual(reduced, [r for r in live if not derived_or_inert(r)])
        for rel in policy.TRUSTED_HARNESS_PATHS:
            if not rel.endswith("/") and (ROOT / rel).is_file():
                self.assertIn(rel, reduced)
        store = ROOT / promotion.LKG_DIR
        homes = sorted(p for p in store.glob("*")
                       if (p / promotion.MANIFEST_NAME).is_file()) \
            if store.is_dir() else []
        for home in homes:
            with self.subTest(lkg=home.name):
                manifest = json.loads(
                    (home / promotion.MANIFEST_NAME).read_text(
                        encoding="utf-8"))
                recorded = [e["path"] for e in manifest["trust_root"]]
                self.assertEqual(
                    sorted(r for r in recorded if derived_or_inert(r)),
                    sorted(r for r in recorded
                           if r.endswith((".pyc", ".sample"))))
                files = home / promotion.FILES_NAME
                total = sum(p.stat().st_size for p in files.rglob("*")
                            if p.is_file())
                stores = sum((files / rel).stat().st_size
                             for rel, _tables in state_digest.STATE_STORES
                             if (files / rel).is_file())
                #: **바이트 기대는 형식에 따라 갈린다.**
                #:
                #: ACP-0007 hunk B 가 적용된 뒤에 찍힌 스냅샷은 상태 저장소를
                #: **사본 없이 해시로만** 기록한다. 그래서 "사본이 절반을
                #: 넘는다" 는 단언은 hunk B 가 없앤 바로 그 결함을 요구하는
                #: 것이 되고, 새 스냅샷이 하나라도 생기는 순간 영원히 실패한다
                #: (실측: 첫 새 스냅샷이 생기자 승격 후 검증이 RECOVERY_REQUIRED
                #: 로 끝났다 — `promo-20260827T014456-1ad1c9b5`).
                #:
                #: 지키려던 것은 "되돌릴 근거가 스냅샷에 있다" 이고, 그 근거는
                #: 두 형식 모두에서 `state_stores` 의 sha256 이다. 그래서 그
                #: 요구는 **양쪽 모두에 그대로** 걸고, 바이트만 형식에 맞춘다.
                recorded = {e["path"] for e in manifest["state_stores"]}
                self.assertEqual(
                    recorded, {rel for rel, _t in state_digest.STATE_STORES})
                for entry in manifest["state_stores"]:
                    with self.subTest(store=entry["path"]):
                        self.assertTrue(entry.get("sha256"), entry)
                if stores:
                    #: 옛 형식(hunk B 이전): 사본이 스냅샷의 대부분이었다.
                    self.assertGreater(
                        stores, total // 2,
                        f"{home.name}: 저장된 {total} 바이트 중 상태 저장소"
                        f" 사본이 {stores} 바이트")


class ProposalArtifactTest(unittest.TestCase):
    """#113 T4 AC6 — 최소 HUMAN patch 가 **저장소 안에** 준비돼 있는가.

    "적용하지 않고 멈춘다" 의 나머지 절반은 "준비해 둔다" 다. 준비물이 세션의
    임시 디렉터리에만 있으면 다음 사람에게는 없는 것과 같다 — 문서와 패치를
    저장소에 두고, 그것이 **지금 트리와 맞는지**를 여기서 잰다.

    이 클래스는 패치를 적용하지 않는다. 파일을 읽기만 한다.
    """

    PROPOSALS = ROOT / "evolution" / "proposals"
    DOC = PROPOSALS / "ACP-0007-lkg-snapshot-scope.md"
    COMBINED = PROPOSALS / "ACP-0007-lkg-snapshot-scope.diff"
    HUNK_A = PROPOSALS / "ACP-0007-hunk-A-scope.diff"
    HUNK_B = PROPOSALS / "ACP-0007-hunk-B-no-state-copies.diff"

    TARGET = "harness/promotion.py"
    #: 실측(2026-08-26). 패치가 붙는 원본과, 붙은 뒤의 세 결과.
    PRE_IMAGE = ("a129ffd46c0fbfb1191a1aa84f336dd6e265d050"
                 "de931c98e83c21dd66a649ce")
    POST_IMAGES = {
        "A": ("bd6c06925121e8ed03a297d185a3efbbb0df8c79"
              "9d20effc952539e9dd2920a3"),
        "B": ("2aed42819086a35f5475d34a4ea6d9d0de0a8032"
              "37611a2cec90c5b1d46b3f4c"),
        "AB": ("c379154045a3e3e2a485cd95033918492dc42f1e"
               "95eb9d618490fd151e79d029"),
    }

    def text(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def hunks(self, path: Path) -> list:
        """diff 의 hunk 를 **옛 파일 쪽 좌표**로만 뽑는다.

        새 파일 쪽 시작 줄은 단독 적용본과 합본이 다를 수밖에 없다(앞 hunk 가
        몇 줄을 넣었는지에 달렸다). 두 산출물이 같은 변경을 담고 있는지는 옛
        파일 쪽 좌표와 본문으로 본다.
        """
        out, current = [], None
        for line in self.text(path).splitlines():
            if line.startswith("@@"):
                current = [line.split("+")[0].strip(), []]
                out.append(current)
            elif current is not None:
                current[1].append(line)
        return out

    def test_the_diffs_target_the_constitution_file_they_name(self):
        for path in (self.COMBINED, self.HUNK_A, self.HUNK_B):
            with self.subTest(diff=path.name):
                head = self.text(path).splitlines()[:2]
                self.assertEqual(head, [f"--- a/{self.TARGET}",
                                        f"+++ b/{self.TARGET}"])

    def test_the_split_hunks_are_the_combined_patch_taken_apart(self):
        """A + B = 합본. 셋이 조용히 갈라지면 여기서 걸린다."""
        combined = self.hunks(self.COMBINED)
        self.assertEqual(len(combined), 4)
        self.assertEqual(self.hunks(self.HUNK_A), combined[:2])
        self.assertEqual(self.hunks(self.HUNK_B), combined[2:])

    def test_the_document_records_what_the_patch_applies_to(self):
        doc = self.text(self.DOC)
        self.assertIn(self.PRE_IMAGE, doc, "pre-image sha256 이 문서에 없다")
        for name, digest in self.POST_IMAGES.items():
            with self.subTest(post=name):
                self.assertIn(digest, doc)
        for name in (self.COMBINED.name, self.HUNK_A.name, self.HUNK_B.name):
            self.assertIn(name, doc)
        #: 재현 명령과, 두 hunk 가 **따로 적용된다**는 사실.
        self.assertIn("python -m unittest tests.test_recovery.SnapshotScopeTest",
                      doc)
        self.assertIn("독립적으로 적용된다", doc)

    def test_the_document_is_internally_consistent(self):
        """문서가 **스스로 앞뒤가 맞는가**. 오늘 값과 같은지는 묻지 않는다.

        ## 왜 오늘 값과 대조하지 않는가

        앞선 판은 `reduced_trust_root_files(ROOT)` 를 **지금** 세어 그 수를
        문서에 요구했다. 그러면 `company/contracts/` 에 파일이 하나 늘 때마다
        문서가 틀린 것이 되고, 초록으로 되돌리는 방법은 **과거 측정치를 오늘
        값으로 고쳐 쓰는 것**뿐이다. 그것은 검증이 아니라 기록의 훼손이다 —
        ACP-0007 의 `112 → 51` 은 *그때 그 트리에서 잰 값*이고, 그 사실은
        오늘 파일이 몇 개든 달라지지 않는다.

        **과거 측정치 = 역사적 증거. 지금 지켜야 할 것 = 구조적 불변식.**
        구조 쪽은 `SnapshotScopeTest` 가 집합으로 본다. 여기서는 문서가 자기
        안에서 셈이 맞는지만 본다 — 그것은 트리가 자라도 낡지 않는다.

        ## 무엇을 보는가

            제목        Trust Root  A → B
            본문        지금 A개 / A 적용 후 B개 / 빠지는 것 C개 = X + Y
            항등식      C == A - B,  C == X + Y

        수를 지우거나 슬쩍 바꾸면 셈이 어긋나 여기서 걸린다.
        """
        doc = self.text(self.DOC)

        title = re.search(r"Trust Root (\d+) → (\d+)", doc)
        self.assertIsNotNone(title, "제목이 범위 변화를 적지 않는다")
        before, after = int(title.group(1)), int(title.group(2))

        body_before = re.search(r"지금\s+(\d+)개", doc)
        body_after = re.search(r"A 적용 후\s+(\d+)개", doc)
        dropped = re.search(r"빠지는 것\s+(\d+)개 = .*?(\d+) \+ .*?(\d+)", doc)
        for name, found in (("지금 N개", body_before),
                            ("A 적용 후 N개", body_after),
                            ("빠지는 것 N개 = X + Y", dropped)):
            self.assertIsNotNone(found, f"본문에 {name!r} 문장이 없다")

        self.assertEqual(int(body_before.group(1)), before,
                         "제목의 '적용 전' 과 본문이 다르다")
        self.assertEqual(int(body_after.group(1)), after,
                         "제목의 '적용 후' 와 본문이 다르다")

        gap, pyc, sample = (int(g) for g in dropped.groups())
        self.assertEqual(gap, before - after,
                         f"빠지는 수가 차이와 맞지 않는다: {gap} != {before} - {after}")
        self.assertEqual(gap, pyc + sample,
                         f"빠지는 수가 갈래 합과 맞지 않는다: {gap} != {pyc} + {sample}")

        #: 같은 수가 뒤 문단에서도 같아야 한다 — 한 곳만 고치면 걸린다.
        self.assertRegex(doc, rf"빠지는 {gap}개는 전부 파생물이거나 비활성 예시다")
        self.assertRegex(doc, rf"`\.pyc` {pyc} \+ `\.sample` {sample}")
        self.assertRegex(doc, rf"신뢰 뿌리 \*\*디렉터리를 펼칠 때만\*\*[^|]*→ {after}")

        for phrase in ("**8,927,576 바이트(파일 82개)**",
                       "**8,122,368 바이트 = 90.98%**",
                       "`config` 272 + 예시 훅 14개 25,821"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, doc)
        self.assertRegex(doc, r"\| `\.git/` \| 15 \| 26,093 \|")

    def test_the_document_discloses_the_cost_and_the_paired_decision(self):
        """대가를 적지 않은 제안은 제안이 아니라 광고다."""
        doc = self.text(self.DOC)
        for token in ("PYTHONDONTWRITEBYTECODE", "harness/__pycache__",
                      "company/contracts/__pycache__"):
            with self.subTest(token=token):
                self.assertIn(token, doc)

    def test_the_document_warns_about_the_migration_window(self):
        """적용 직후 한동안은 거짓 손상이 남는다 — 그 한 문장이 있는가."""
        doc = self.text(self.DOC)
        self.assertIn("recovery._check_trust_root()", doc)
        self.assertIn("migration window", doc)
        #: 그 구간의 크기를 말한 수 — 이제 시험이 그 수를 직접 잰다
        #: (`SnapshotScopeTest.test_the_migration_window_still_shows_sixteen_findings`).
        self.assertRegex(doc, r"findings 가\s*\n?\*\*16개\*\* 그대로 난다")
        self.assertIn("81개 manifest + 51개 범위 조합에서 16 findings", doc)

    def test_the_artifact_is_not_stale(self):
        """문서가 말하는 트리가 **지금 트리이거나 적용 후 트리**여야 한다.

        `harness/promotion.py` 가 이 셋 중 어느 것도 아니면 산출물이 낡은
        것이고, 그때는 다시 재야 한다. 사람이 패치를 적용한 뒤에도 이 시험은
        통과한다 — 그것도 문서가 적어 둔 결과이기 때문이다.
        """
        digest = hashlib.sha256(
            (ROOT / self.TARGET).read_bytes()).hexdigest()
        self.assertIn(digest,
                      [self.PRE_IMAGE, *self.POST_IMAGES.values()],
                      f"{self.TARGET} 가 문서가 적은 어느 상태도 아니다")

if __name__ == "__main__":
    unittest.main()
