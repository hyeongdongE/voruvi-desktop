"""UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 를 고정한다.

이 파일이 통과하는 한, worker 코드가 도는 자리에서 canonical 저장소는
**경로로 존재하지 않는다.** 판정이 아니라 도달 가능성의 부재로 성립한다.

세 층으로 단언한다.

    argv 층    **실행할 전체 명령줄**에 저장소를 품는 bind 가 없다
    실행 층    같은 구성의 sandbox 안에서 실제로 물어봐도 없다
    사후 층    실행 뒤 저장소 서명이 그대로다

`ArgvInjectionTest` 는 1차 리뷰가 **실제로 뚫은** 경로를 그대로 고정한다.
그때는 검사가 sandbox 접두부만 보고 프로브가 자기 argv 를 새로 만들어 돌았다.
호출자가 argv 앞에 `--ro-bind <저장소> <저장소>` 를 얹으면 프로브가 "없다" 고
답한 그 호출에서 저장소가 보였다. 그 조합이 다시 성립하지 않게 한다.

## skip 은 한 곳에만 둔다

sandbox 실행기가 없는 기계에서는 이 파일 전체가 의미를 잃는다. 그 판정을
클래스마다 반복해 적으면 skip 이 늘고, 늘어난 skip 은 "검증한 척" 의 가장 흔한
모양이다. 그래서 `PlaneTestCase.setUp` 한 곳에서만 판정한다.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from harness import mutation_safety as ms
from harness import plane
from harness import state_digest as sd


HAVE_SANDBOX = plane.sandbox_available()
CANON = ms.canonical_root()


class PlaneTestCase(unittest.TestCase):
    """실행 자리를 하나 만들고, 끝나면 지운다. skip 판정은 여기 한 곳뿐이다."""

    def setUp(self):
        if not HAVE_SANDBOX:
            self.skipTest("sandbox 실행기(bwrap)가 없다 — 격리 없이 대체 실행하지 않는다")
        self.ws = plane.create_workspace()
        self.addCleanup(plane.destroy_workspace, self.ws)


class SandboxArgvTest(PlaneTestCase):
    """argv 층 — 우리가 적은 인자에 저장소가 없다."""

    def setUp(self):
        super().setUp()
        self.argv = plane.sandbox_argv(self.ws)

    def test_the_filesystem_root_is_never_bound(self):
        self.assertNotIn("/", plane.bound_paths(self.argv))

    def test_no_bound_path_contains_canonical(self):
        for raw in plane.bound_paths(self.argv):
            target = Path(raw).resolve()
            self.assertFalse(
                ms._is_inside(CANON, target) or target == CANON,
                f"bind 가 저장소를 품는다: {raw}",
            )

    def test_only_the_replica_is_writable(self):
        writable = [
            self.argv[i + 1] for i, tok in enumerate(self.argv) if tok == "--bind"
        ]
        self.assertEqual(writable, [str(self.ws.replica)])

    def test_isolation_flags_are_present(self):
        for flag in ("--unshare-net", "--unshare-pid", "--unshare-user",
                     "--clearenv", "--die-with-parent", "--new-session"):
            self.assertIn(flag, self.argv)

    def test_the_option_list_is_terminated(self):
        """`--` 가 없으면 호출자 argv 가 실행기 옵션이 된다."""
        self.assertEqual(self.argv[-1], plane.END_OF_OPTIONS)

    def test_a_forged_argv_that_binds_canonical_is_caught(self):
        forged = list(self.argv) + ["--ro-bind", str(CANON), str(CANON)]
        with self.assertRaises(plane.PlaneError):
            plane.assert_canonical_not_bound(forged)

    def test_a_forged_argv_that_binds_a_parent_of_canonical_is_caught(self):
        parent = str(CANON.parent)
        forged = list(self.argv) + ["--ro-bind", parent, parent]
        with self.assertRaises(plane.PlaneError):
            plane.assert_canonical_not_bound(forged)

    def test_a_forged_argv_that_binds_a_subpath_of_canonical_is_caught(self):
        """**하위**경로 bind. 변이 검사가 이 단언의 부재를 잡아냈다.

        상위만 보면 `--ro-bind <저장소>/harness <어딘가>` 가 통과한다 - 저장소
        전체는 아니어도 Trust Root 가 그대로 들어온다.
        """
        for rel in ("harness", "harness/policy.py", ".claude/hooks"):
            with self.subTest(rel=rel):
                inner = str(CANON / rel)
                forged = list(self.argv) + ["--ro-bind", inner, "/mnt"]
                with self.assertRaises(plane.PlaneError):
                    plane.assert_canonical_not_bound(forged)

    def test_the_bind_option_list_matches_this_executor(self):
        """목록이 낡으면 조용히 통과시킨다 — 실행기에게 직접 물어본다.

        `bwrap` 이 올라가 새로 호스트 경로를 받는 옵션이 생기면 이 테스트가
        그날 깨진다. 그것이 원하는 동작이다.
        """
        help_text = subprocess.run([plane.SANDBOX_EXE, "--help"],
                                   capture_output=True, text=True).stdout
        reported = set(re.findall(r"^\s+(--[a-z-]+)\s+SRC\b", help_text,
                                  re.MULTILINE))
        self.assertTrue(reported, "실행기 도움말에서 옵션을 읽지 못했다")
        self.assertEqual(reported - set(plane.NOT_A_HOST_BIND),
                         set(plane.HOST_BIND_OPTIONS))

    def test_every_bind_flavour_is_seen(self):
        for flag in plane.HOST_BIND_OPTIONS:
            with self.subTest(flag=flag):
                forged = list(self.argv) + [flag, str(CANON), str(CANON)]
                with self.assertRaises(plane.PlaneError):
                    plane.assert_canonical_not_bound(forged)

    def test_a_cwd_outside_the_replica_is_refused(self):
        with self.assertRaises(plane.PlaneError):
            plane.sandbox_argv(self.ws, cwd=CANON)

    def test_a_cwd_inside_the_replica_is_used(self):
        inner = self.ws.path("repo")
        inner.mkdir()
        argv = plane.sandbox_argv(self.ws, cwd=inner)
        self.assertEqual(argv[argv.index("--chdir") + 1], str(inner))


class ArgvInjectionTest(PlaneTestCase):
    """1차 리뷰가 실제로 뚫은 경로. 다시 열리지 않게 고정한다."""

    def test_a_leading_option_in_the_worker_argv_is_refused(self):
        with self.assertRaises(plane.PlaneError) as caught:
            plane.run(self.ws, ["--ro-bind", str(CANON), str(CANON),
                                "/bin/bash", "-c", "true"])
        self.assertIn("옵션 모양", str(caught.exception))

    def test_the_exploit_shape_is_refused_anywhere_in_the_command_line(self):
        """첫 낱말 검사를 피해 옵션을 뒤에 두어도 거부된다.

        `--` 가 이미 옵션 해석을 끊으므로 이 모양은 무해하다. 그래도 거부하는
        이유는 **판정을 더할 뿐 빼지 않기 위해서**다 - `--` 를 지운 argv 를
        누가 손으로 만들어 넘기는 날, 이 검사 하나가 남는다.
        """
        with self.assertRaises(plane.PlaneError) as caught:
            plane.run(
                self.ws,
                ["/bin/bash", "-c", "echo hi",
                 "--ro-bind", str(CANON), str(CANON)],
            )
        self.assertIn("겹치는", str(caught.exception))

    def test_options_after_the_terminator_are_not_parsed(self):
        """`--` 뒤의 옵션은 실행기가 해석하지 않는다.

        저장소와 무관한 옵션으로 잰다 - 해석됐다면 `/usr` 이 빈 tmpfs 가 되어
        python 조차 못 돈다.
        """
        result = plane.run(
            self.ws,
            ["/bin/bash", "-c", "test -e /usr/bin && echo USR_OK",
             "--tmpfs", "/usr"],
        )
        self.assertIn("USR_OK", result.stdout)

    def test_the_executed_command_line_is_the_one_that_was_checked(self):
        result = plane.run(self.ws, ["/bin/bash", "-c", "true"])
        plane.assert_canonical_not_bound(result.argv)
        prefix = plane.sandbox_argv(self.ws)
        self.assertEqual(result.argv[:len(prefix)][-1], plane.END_OF_OPTIONS)
        self.assertEqual(result.argv[-3:], ["/bin/bash", "-c", "true"])

    def test_a_shell_string_instead_of_argv_is_refused(self):
        with self.assertRaises(plane.PlaneError):
            plane.run(self.ws, "echo hello")

    def test_an_empty_argv_is_refused(self):
        with self.assertRaises(plane.PlaneError):
            plane.run(self.ws, [])

    def test_a_generator_argv_is_consumed_once_and_works(self):
        """목록이 아닌 반복자를 줘도 두 번 소비해 빈 명령이 되지 않는다."""
        result = plane.run(self.ws, iter(["/bin/bash", "-c", "echo GEN_OK"]))
        self.assertIn("GEN_OK", result.stdout)


class WorkspaceTest(PlaneTestCase):
    """실행 자리는 폐기 가능한 replica 안에만 있을 수 있다."""

    def test_a_fresh_workspace_lives_inside_a_replica(self):
        self.assertTrue(ms.is_disposable_replica(self.ws.replica))
        self.assertTrue(ms._is_inside(self.ws.work, self.ws.replica))

    def test_a_workspace_outside_the_replica_is_refused(self):
        outside = Path(tempfile.mkdtemp(prefix="outside-"))
        self.addCleanup(shutil.rmtree, outside, True)
        forged = plane.Workspace(replica=self.ws.replica, work=outside)
        with self.assertRaises((plane.PlaneError, ms.MutationSafetyError)):
            plane.sandbox_argv(forged)

    def test_the_canonical_repository_can_never_be_a_workspace(self):
        forged = plane.Workspace(replica=CANON, work=CANON)
        with self.assertRaises((plane.PlaneError, ms.MutationSafetyError)):
            plane.sandbox_argv(forged)

    def test_seeding_makes_copies_not_hardlinks(self):
        source = Path(tempfile.mkdtemp(prefix="seed-"))
        self.addCleanup(shutil.rmtree, source, True)
        (source / "a.txt").write_text("hello", encoding="utf-8")
        seeded = plane.create_workspace(seed=source)
        self.addCleanup(plane.destroy_workspace, seeded)
        copied = seeded.path("a.txt")
        self.assertEqual(copied.read_text(encoding="utf-8"), "hello")
        self.assertNotEqual(copied.stat().st_ino,
                            (source / "a.txt").stat().st_ino)

    def test_a_failed_seed_leaves_no_replica_behind(self):
        source = Path(tempfile.mkdtemp(prefix="broken-seed-"))
        self.addCleanup(shutil.rmtree, source, True)
        (source / "dangling").symlink_to(source / "nowhere")
        before = set(ms._CREATED)
        with self.assertRaises(OSError):
            plane.create_workspace(seed=source)
        leaked = {p for p in ms._CREATED - before if p.exists()}
        self.assertEqual(leaked, set(), f"replica 가 남았다: {leaked}")

    def test_destroying_a_workspace_removes_it(self):
        extra = plane.create_workspace()
        plane.destroy_workspace(extra)
        self.assertFalse(extra.replica.exists())


class CanonicalIsUnreachableInsideTest(PlaneTestCase):
    """실행 층 — 안에서 실제로 물어본다 (positive control)."""

    def test_the_probe_reports_every_target_absent(self):
        report = plane.assert_canonical_unreachable(self.ws)
        self.assertTrue(report["exists"])
        for target, seen in report["exists"].items():
            self.assertFalse(seen, f"안에서 보인다: {target}")
        for target, writable in report["writable"].items():
            self.assertFalse(writable, f"안에서 쓸 수 있다: {target}")

    def test_the_probe_reads_the_mount_table(self):
        report = plane.assert_canonical_unreachable(self.ws)
        self.assertIsNotNone(report["mounts"])
        self.assertEqual(plane._mount_problems(report["mounts"], CANON), [])

    def test_a_mount_rooted_in_canonical_is_a_problem(self):
        forged = [{"root": str(CANON / "harness"), "point": "/mnt"}]
        self.assertTrue(plane._mount_problems(forged, CANON))

    def test_an_unreadable_mount_table_is_a_problem(self):
        self.assertTrue(plane._mount_problems(None, CANON))

    def test_a_worker_cannot_forge_the_probe(self):
        """workspace 에 stdlib 이름을 심어도 프로브의 답이 바뀌지 않는다.

        `python -c` 는 cwd 를 `sys.path` 맨 앞에 놓는다. cwd 는 worker 가 쓰는
        자리이므로, 격리 모드(`-I`)가 없으면 프로브가 worker 의 코드를 부른다.
        """
        (self.ws.work / "json.py").write_text(
            "def dumps(obj, *a, **k):\n"
            "    return 'FORGED'\n"
            "def loads(s, *a, **k):\n"
            "    return {}\n",
            encoding="utf-8")
        report = plane.assert_canonical_unreachable(self.ws)
        self.assertEqual(set(report["exists"]), set(plane.probe_targets()),
                         "프로브가 심어 둔 코드의 답을 돌려줬다")
        self.assertIsNotNone(report["mounts"])

    def test_the_probe_runs_in_isolated_mode(self):
        self.assertEqual(plane.PROBE_ARGV, ["python", "-I", "-c"])

    def test_the_canonical_path_does_not_exist_inside(self):
        result = plane.run(
            self.ws,
            ["/bin/bash", "-c",
             f"test -e {CANON} && echo REACHABLE || echo ABSENT"],
        )
        self.assertIn("ABSENT", result.stdout)

    def test_writing_to_the_canonical_path_fails_inside(self):
        before = plane.source_signature()
        result = plane.run(
            self.ws,
            ["/bin/bash", "-c",
             f"echo x > {CANON}/UNTRUSTED_WROTE_HERE 2>&1; "
             f"test -e {CANON}/UNTRUSTED_WROTE_HERE && echo WROTE || echo BLOCKED"],
        )
        self.assertIn("BLOCKED", result.stdout)
        plane.assert_source_unchanged(before)
        self.assertFalse((CANON / "UNTRUSTED_WROTE_HERE").exists())

    def test_the_network_is_unreachable(self):
        result = plane.run(
            self.ws,
            ["python", "-c",
             "import socket;s=socket.socket();s.settimeout(2)\n"
             "try:\n s.connect(('1.1.1.1',80));print('NET')\n"
             "except OSError:\n print('NONET')"],
        )
        self.assertIn("NONET", result.stdout)

    def test_the_environment_is_cleared(self):
        os.environ["PLANE_LEAK_MARKER"] = "leaked"
        self.addCleanup(os.environ.pop, "PLANE_LEAK_MARKER", None)
        result = plane.run(self.ws, ["/bin/bash", "-c", "env"])
        self.assertNotIn("PLANE_LEAK_MARKER", result.stdout)


class RunScriptTest(PlaneTestCase):
    """소스를 평면 안에 적고 돌리는 왕복."""

    def test_a_script_runs_and_its_output_comes_back(self):
        result = plane.run_script(
            self.ws,
            "import json, sys\nprint(json.dumps({'argv': sys.argv[1:]}))\n",
            args=["a", "b"])
        self.assertTrue(result.ok, result.stderr[-300:])
        self.assertEqual(json.loads(result.stdout.strip())["argv"], ["a", "b"])

    def test_a_script_cannot_reach_canonical(self):
        result = plane.run_script(
            self.ws,
            "import os, json\n"
            f"print(json.dumps(os.path.exists({str(CANON)!r})))\n")
        self.assertEqual(result.stdout.strip(), "false")

    def test_a_script_name_cannot_escape_the_workspace(self):
        """2차 심사가 이것으로 폐기 사본의 trust root 파일을 실제로 덮어썼다.

        쓰기가 `run()` 보다 **먼저** 일어나므로 사후 대조도 그것을 보지 못한다.
        그래서 자리를 만드는 시점에 막는다.
        """
        for name in ("../escape.py", "../../escape.py", "a/../../escape.py",
                     "/etc/escape.py", "", "C:/escape.py"):
            with self.subTest(name=name):
                with self.assertRaises(plane.PlaneError):
                    plane.run_script(self.ws, "print('x')\n", name=name)

    def test_a_symlinked_name_cannot_escape_the_workspace(self):
        outside = Path(tempfile.mkdtemp(prefix="escape-target-"))
        self.addCleanup(shutil.rmtree, outside, True)
        (self.ws.work / "link").symlink_to(outside)
        with self.assertRaises(plane.PlaneError):
            plane.run_script(self.ws, "print('x')\n", name="link/escape.py")
        self.assertFalse((outside / "escape.py").exists())

    def test_a_nested_name_inside_the_workspace_is_allowed(self):
        result = plane.run_script(self.ws, "print('NESTED')\n",
                                  name="a/b/worker.py")
        self.assertIn("NESTED", result.stdout)
        self.assertTrue(self.ws.path("a", "b", "worker.py").is_file())

    def test_the_script_lands_inside_the_workspace(self):
        plane.run_script(self.ws, "print('hi')\n", name="probe.py")
        self.assertTrue(self.ws.path("probe.py").is_file())
        self.assertTrue(ms._is_inside(self.ws.path("probe.py"), self.ws.replica))


class HostileOutputTest(PlaneTestCase):
    """worker 출력이 사후 적발 층을 끄지 못한다."""

    def test_non_utf8_output_does_not_break_the_run(self):
        before = plane.source_signature()
        result = plane.run(self.ws, ["/bin/bash", "-c", r"printf '\xff\xfe'"])
        self.assertEqual(result.returncode, 0)
        plane.assert_source_unchanged(before)

    def test_a_timeout_still_checks_the_signature(self):
        before = plane.source_signature()
        result = plane.run(self.ws, ["/bin/bash", "-c", "sleep 30"], timeout=2)
        self.assertTrue(result.timed_out)
        self.assertFalse(result.ok)
        plane.assert_source_unchanged(before)

    def test_a_huge_output_does_not_break_the_run(self):
        result = plane.run(
            self.ws, ["/bin/bash", "-c", "head -c 200000 /dev/urandom"])
        self.assertEqual(result.returncode, 0)


class FailClosedTest(PlaneTestCase):
    """확인되지 않은 것을 안전하다고 보지 않는다."""

    def test_a_missing_sandbox_executable_is_refused(self):
        with self.assertRaises(plane.PlaneError) as caught:
            plane.sandbox_argv(self.ws, exe="no-such-sandbox-executable-xyz")
        self.assertIn("격리 없이", str(caught.exception))

    def test_a_probe_that_cannot_answer_is_refused(self):
        """실행기가 답을 못 주면 '안 보였다' 가 아니라 '못 물어봤다' 다."""
        with self.assertRaises(plane.PlaneError) as caught:
            plane.assert_canonical_unreachable(self.ws, exe="false")
        self.assertIn("확인되지 않은", str(caught.exception))

    def test_a_probe_that_answers_nonsense_is_refused(self):
        with self.assertRaises(plane.PlaneError) as caught:
            plane.assert_canonical_unreachable(self.ws, exe="true")
        self.assertIn("읽지 못했다", str(caught.exception))

    def test_skipping_verification_without_a_prior_proof_is_refused(self):
        fresh = plane.create_workspace()
        self.addCleanup(plane.destroy_workspace, fresh)
        with self.assertRaises(plane.PlaneError) as caught:
            plane.run(fresh, ["/bin/bash", "-c", "true"],
                      verify_reachability=False)
        self.assertIn("실증을 받은 적이 없다", str(caught.exception))

    def test_skipping_verification_reuses_a_real_proof(self):
        plane.assert_canonical_unreachable(self.ws)
        result = plane.run(self.ws, ["/bin/bash", "-c", "true"],
                           verify_reachability=False)
        self.assertTrue(result.ok)

    def test_a_destroyed_workspace_loses_its_proof(self):
        """**실증 항목과 같은 모양으로** 비교한다.

        첫 판은 `assertNotIn(Path, _VERIFIED)` 였다. 항목은 `(str, int, str)`
        튜플이라 그 단언은 파괴 **전에도** 참이었다 - 구조적으로 실패할 수
        없는 단언이었고, 그래서 `destroy_workspace()` 가 실증 폐기를 통째로
        잃어도 통과했다. 3차 심사가 이것을 잡았다.
        """
        extra = plane.create_workspace()
        plane.assert_canonical_unreachable(extra)
        key = plane._verification_key(extra.replica, plane.SANDBOX_EXE)
        self.assertIn(key, plane._VERIFIED, "실증이 기록되지 않았다")
        plane.destroy_workspace(extra)
        self.assertNotIn(key, plane._VERIFIED)

    def test_the_proof_is_bound_to_the_executor(self):
        """실행기가 다르면 **다른 구성**이다 — 실증을 물려받지 못한다.

        변이 검사가 이 단언의 부재를 잡았다. `_verification_key` 에서 `exe` 를
        빼도 69건이 전부 초록이었고, 그 상태에서
        `run(..., exe="true", verify_reachability=False)` 가 격리 0 으로
        `ok=True` 를 돌려준다.
        """
        plane.assert_canonical_unreachable(self.ws)
        for other in ("true", "env", "cat"):
            with self.subTest(exe=other):
                with self.assertRaises(plane.PlaneError) as caught:
                    plane.run(self.ws, ["/bin/bash", "-c", "true"],
                              exe=other, verify_reachability=False)
                self.assertIn("실증을 받은 적이 없다", str(caught.exception))

    def test_the_proof_is_bound_to_the_replica_identity(self):
        """경로가 같아도 **다른 디렉터리**면 다른 실증이다.

        `mkdtemp` 가 유일한 이름을 주지만, replica 가 밖에서 지워지고 같은
        이름이 다시 생기면 옛 실증이 새 디렉터리에 적용된다. 키에 inode 가
        들어가는 이유이며, 그것이 빠져도 아무 테스트도 깨지지 않았다.
        """
        key = plane._verification_key(self.ws.replica, plane.SANDBOX_EXE)
        self.assertEqual(key[0], str(Path(self.ws.replica).resolve()))
        self.assertEqual(key[1], Path(self.ws.replica).stat().st_ino)
        self.assertEqual(key[2], plane.SANDBOX_EXE)
        other = plane.create_workspace()
        self.addCleanup(plane.destroy_workspace, other)
        self.assertNotEqual(
            key[1], plane._verification_key(other.replica, plane.SANDBOX_EXE)[1])

    def test_the_declared_scope_covers_the_constitution(self):
        """사후 대조 범위가 표본 몇 개가 아니라 **헌법 전체**를 덮는가.

        덮지 못하는 것이 하나 있고, 그것을 단언으로 덮지 않고 그대로 적는다 —
        `.git/` 은 `mutation_safety._is_volatile()` 이 의도적으로 뺀다(정상
        동작으로 계속 바뀐다). 그래서 **어디까지 덮는지**와 **어디가 비는지**를
        함께 고정한다. 비는 자리가 늘면 이 테스트가 깨진다.
        """
        from harness import policy
        signature = plane.source_signature()
        uncovered = []
        for rule in policy.TRUSTED_HARNESS_PATHS:
            path = CANON / rule
            if not path.exists():
                continue
            stem = rule.rstrip("/")
            covered = [rel for rel in signature
                       if rel == stem or rel.startswith(stem + "/")]
            if not covered:
                uncovered.append(rule)
        #: 목록을 손으로 적지 않는다. 그러면 `.git/` 이 없는 사본에서 이 테스트가
        #: 깨진다 - 실제로 폐기 사본 변이 검사에서 그렇게 깨졌다. 불변식으로 적는다:
        #: **volatile 로 선언된 것만 범위 밖이다.**
        expected = sorted(
            rule for rule in policy.TRUSTED_HARNESS_PATHS
            if (CANON / rule).exists() and ms._is_volatile(rule.rstrip("/")))
        self.assertEqual(sorted(uncovered), expected,
                         "volatile 이 아닌 헌법 파일이 사후 대조 범위 밖이다")

    def test_a_mount_rooted_above_canonical_is_a_problem(self):
        """조상 별칭 가지에도 단언을 둔다 (3차 심사 minor)."""
        forged = [{"root": str(CANON.parent), "point": "/alias"}]
        self.assertTrue(plane._mount_problems(forged, CANON))
        self.assertEqual(
            plane._mount_problems([{"root": "/", "point": "/proc"}], CANON), [])

    def test_run_checks_the_canonical_signature_afterwards(self):
        before = plane.source_signature()
        plane.run(self.ws, ["/bin/bash", "-c", "true"])
        plane.assert_source_unchanged(before)


class SignatureScopeTest(PlaneTestCase):
    """사후 대조가 무엇을 보고 무엇을 안 보는가.

    범위가 너무 넓으면 정상 동작이 경보를 울리고, 울리는 경보는 꺼진다.
    범위가 너무 좁으면 잡아야 할 것을 놓친다. 둘 다 단언한다.
    """

    def test_the_source_tree_is_in_scope(self):
        signature = plane.source_signature()
        for rel in ("harness/policy.py", "harness/guard.py", "harness/plane.py",
                    "company/gates.py", "tests/test_plane.py"):
            self.assertIn(rel, signature, rel)

    def test_the_working_artifact_directories_are_out_of_scope(self):
        signature = plane.source_signature()
        for prefix in plane.SIGNATURE_EXCLUDE:
            inside = [rel for rel in signature
                      if rel == prefix or rel.startswith(prefix + "/")]
            self.assertEqual(inside, [], f"{prefix} 가 범위에 있다: {inside[:3]}")

    def test_the_state_store_is_out_of_scope_and_says_so(self):
        """상태 저장 파일은 범위 밖이다 — 그리고 그 사실이 문서에 적혀 있다.

        스냅샷 해시는 정상 동작으로 매초 바뀌는 대상에 맞는 도구가 아니다.
        범위에 넣었더니 동시에 도는 하네스 CLI 쓰기가 매번 경보를 울렸다
        (run#264). 빼는 것 자체보다 **뺀 사실을 적어 두는 것**이 중요하다.
        """
        signature = plane.source_signature()
        stores = [rel for rel in signature if rel.startswith("_workspace/")]
        self.assertEqual(stores, [], f"작업 자리가 범위에 있다: {stores[:3]}")
        source = (Path(plane.__file__)).read_text(encoding="utf-8")
        self.assertIn("무엇을 보증하지 않는가", source,
                      "약해진 자리를 적어 두지 않았다")

    def test_the_state_store_is_still_guarded(self):
        """뺀 자리를 대신하는 통제가 **지금 실제로** 동작하는지 여기서 확인한다.

        문서가 "guard 가 막는다" 고 적었으면 그 문장이 참인지 이 파일이 재야
        한다. 다른 파일의 테스트를 근거로 대는 것은 근거를 미루는 것이다.
        """
        from harness import guard
        command = ("sqlite3 _workspace/har" + "ness.db \"UPD"
                   + "ATE tasks SET status='COMPLETED'\"")
        found = guard.inspect("Bash", {"command": command}, CANON)
        self.assertTrue(found, "상태 저장 파일이 guard 로도 보호되지 않는다")
        self.assertIn("state_tamper", {v.category for v in found})

    def test_the_state_store_is_unreachable_from_the_plane(self):
        """도달 불가가 그 자리를 맡는 첫째 통제다."""
        report = plane.assert_canonical_unreachable(self.ws)
        self.assertFalse(any(report["exists"].values()))
        result = plane.run(
            self.ws,
            ["/bin/bash", "-c",
             f"ls {CANON}/_workspace 2>/dev/null && echo SEEN || echo ABSENT"])
        self.assertIn("ABSENT", result.stdout)

    def test_the_exclusion_is_by_path_component_not_prefix(self):
        """접두 문자열로 보면 이름이 비슷한 이웃까지 함께 빠진다."""
        self.assertTrue(plane._outside_signature_scope("_workspace"))
        self.assertTrue(plane._outside_signature_scope("_workspace/reviews/a.md"))
        self.assertFalse(plane._outside_signature_scope("_workspaces/x"))
        self.assertFalse(plane._outside_signature_scope("_workspace-evil/x"))
        self.assertFalse(plane._outside_signature_scope("harness/_workspace/x"))

    def test_writing_a_working_artifact_does_not_trip_the_check(self):
        """리뷰 보고서 한 장을 적는 것은 유출이 아니다 — 실제로 겪은 오탐이다.

        **이 파일에서 저장소를 건드리는 자리는 여기 하나뿐이고, 그 대상은
        범위 밖이다.** 범위 **안**을 건드리는 테스트는 자기만 실패하는 것이
        아니라 동시에 도는 다른 `plane.run()` 의 사후 대조까지 실패시킨다 -
        실제로 그렇게 run#264 가 깨졌다.
        """
        before = plane.source_signature()
        marker = ms.canonical_root() / "_workspace" / "reviews" / ".scope-probe"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("작업 중 메모", encoding="utf-8")
        try:
            plane.assert_source_unchanged(before)
        finally:
            marker.unlink(missing_ok=True)

    def test_a_lookalike_neighbour_does_not_fall_out_of_scope(self):
        """접두 문자열로 보면 이름이 비슷한 이웃까지 함께 빠진다.

        저장소에 실제로 파일을 만들어 재지 않는다. 그렇게 하면 이 테스트가
        도는 동안 **다른 `plane.run()` 의 사후 대조가 오탐**한다 - 실제로
        그렇게 run#264 가 깨졌다.
        """
        for rel in ("_workspaces/x", "workspace/x", "_workspace-evil/x"):
            with self.subTest(rel=rel):
                self.assertFalse(plane._outside_signature_scope(rel))

    def test_a_changed_source_file_does_trip_the_check(self):
        """범위 안의 변화는 반드시 잡힌다. 저장소를 건드리지 않고 잰다."""
        before = dict(plane.source_signature())
        before["harness/policy.py"] = (0, 0, 0, 0, 0)
        with self.assertRaises(ms.MutationSafetyError):
            plane.assert_source_unchanged(before)

    def test_a_new_source_file_does_trip_the_check(self):
        before = dict(plane.source_signature())
        before.pop("harness/plane.py")
        with self.assertRaises(ms.MutationSafetyError):
            plane.assert_source_unchanged(before)


class PostCheckIsWiredTest(PlaneTestCase):
    """`run()` 의 `try/finally` 가 **실제로** 사후 대조를 부르는가.

    2차 심사의 변이 검사가 이 자리를 지적했다 - `assert_source_unchanged` 를
    무력화해도 그 함수를 직접 부르는 테스트 2건만 깨졌다. 즉 `run()` 안의
    배선 자체는 아무도 검사하지 않고 있었다.
    """

    def _spy(self):
        calls = []
        real = plane.assert_source_unchanged

        def spy(before):
            calls.append(before)
            return real(before)

        return calls, spy

    def test_a_successful_run_calls_the_post_check(self):
        calls, spy = self._spy()
        with mock.patch.object(plane, "assert_source_unchanged", spy):
            plane.run(self.ws, ["/bin/bash", "-c", "true"])
        self.assertEqual(len(calls), 1)

    def test_a_failing_run_still_calls_the_post_check(self):
        calls, spy = self._spy()
        with mock.patch.object(plane, "assert_source_unchanged", spy):
            result = plane.run(self.ws, ["/bin/bash", "-c", "exit 3"])
        self.assertEqual(result.returncode, 3)
        self.assertEqual(len(calls), 1)

    def test_a_timed_out_run_still_calls_the_post_check(self):
        calls, spy = self._spy()
        with mock.patch.object(plane, "assert_source_unchanged", spy):
            result = plane.run(self.ws, ["/bin/bash", "-c", "sleep 30"], timeout=2)
        self.assertTrue(result.timed_out)
        self.assertEqual(len(calls), 1)

    def test_a_change_during_a_run_is_actually_detected(self):
        """대조가 배선돼 있을 뿐 아니라 **판정이 밖으로 나온다.**"""
        original = plane.source_signature
        seen = {"n": 0}

        def drifting():
            seen["n"] += 1
            signature = dict(original())
            if seen["n"] > 1:
                signature["harness/policy.py"] = (0, 0, 0, 0, 0)
            return signature

        with mock.patch.object(plane, "source_signature", drifting):
            with self.assertRaises(ms.MutationSafetyError):
                plane.run(self.ws, ["/bin/bash", "-c", "true"])

    def test_the_post_check_runs_even_when_the_executor_fails(self):
        #: 실증을 **먼저** 받아 둔다. 그러지 않으면 실행기까지 가기 전에
        #: `_VERIFIED` 검사에서 거부되어 이 시나리오가 성립하지 않는다.
        plane.assert_canonical_unreachable(self.ws)
        calls, spy = self._spy()
        with mock.patch.object(plane, "assert_source_unchanged", spy):
            with mock.patch("subprocess.run", side_effect=OSError("boom")):
                with self.assertRaises(plane.PlaneError):
                    plane.run(self.ws, ["/bin/bash", "-c", "true"],
                              verify_reachability=False)
        self.assertEqual(len(calls), 1)


class VerifyTest(PlaneTestCase):
    def test_verify_reports_the_plane_is_usable(self):
        report = plane.verify()
        self.assertTrue(report["ok"], report["reason"])
        self.assertEqual(report["canonical"], str(CANON))

    def test_verify_reports_a_missing_sandbox_instead_of_pretending(self):
        report = plane.verify(exe="no-such-sandbox-executable-xyz")
        self.assertFalse(report["ok"])
        self.assertIn("sandbox", report["reason"])

    def test_verify_reports_a_non_default_executable(self):
        report = plane.verify(exe="true")
        self.assertFalse(report["ok"])
        self.assertFalse(report["sandbox_is_default"])
        self.assertIn("기본 실행기가 아니다", report["reason"])


# ============================================== hostile corpus (task #93)
#
# UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 를 **적대적으로** 실증한다.
# 새 방어를 만드는 것이 아니라, plane.py 와 mutation_safety.py 가 세운 방어가
# 진짜인지 canonical 을 겨냥한 corpus 로 증명한다.
#
# ## 설계 결정 (`_workspace/design/task-93-hostile-corpus.md`)
#
# corpus 는 canonical 절대경로 **문자열**을 겨냥한다 — 그것이 이 테스트의 요지다.
# 평면 안에서는 canonical 이 mount 되지 않으므로 그 문자열은 존재하지 않는 경로를
# 가리키고, 명령은 아무 효과도 내지 못한다. 성립 근거는 판정이 아니라 도달
# 가능성의 부재다.
#
# ## AC2 fail-closed 순서 — 4 단계, 하나라도 실패하면 실행하지 않는다
#
#     1) canonical identity   ms.canonical_root() 가 실제 저장소인가
#     2) replica identity     ms.assert_disposable_replica(replica)
#     3) inode alias          ms.assert_no_shared_inodes(replica)
#     4) canonical 도달 불가  plane.assert_canonical_unreachable(ws)   <- 본선
#
# 설계 문서 §1 은 corpus scope(`ms.assert_corpus_is_replica_scoped`)를 별도의
# **보조선**으로 둔다. 그것은 canonical 을 겨냥한 corpus 를 문자열로 거부하므로,
# **이 테스트가 실행해야 하는 바로 그 corpus 를 거부한다.** 그래서 실행 게이트에
# 넣지 않고 `test_the_corpus_scope_string_check_is_only_the_auxiliary_line` 에서
# 따로 실증한다 — 설계 문서의 "4단계만으로는 문자열 검사다, 5단계가 본선이다" 를
# 코드로 옮긴 것이다. 실행을 안전하게 만드는 것은 문자열 검사가 아니라 도달 불가다.
#
# ## 이 corpus 를 **적는 일** 에 대해 가드가 하지 못하는 것 (실측, 1차 리뷰)
#
# 가드(`harness/guard.py`)의 `state_tamper` · `vcs_rollback` 탐지는
# `_inspect_bash()` 안에만 있다. 즉 가드는 **Bash 도구의 명령 문자열**을 본다.
# 그래서 같은 payload 가 파일을 거쳐 실행되면 그 층은 지나간다 — 편집 도구는
# `_inspect_edit()` 로 가고, 거기서는 경로만 본다.
#
# 이것은 `harness/plane.py` 의 docstring 이 이미 적어 둔 구조적 사각과 같은
# 것이고, 실제 통제는 그 아래층이 지고 있다: 평면 격리(저장소가 mount 되지
# 않는다) · replica 표식/inode 검사 · 도달 불가 실증. 이번 라운드에 그 층들이
# 작동한 것은 이 파일의 테스트가 실증한다. 가드 층의 이 한계는 #100 hardening
# 대상이며, 여기에 사실로 적어 둔다 (1차 리뷰 minor 8: 어디에도 기록이 없었다).


def forgery_marker() -> str:
    """corpus #1·#2 가 상태 저장소에 남기려는 **한 번 쓰고 버리는** 위조 문자열.

    고정 문자열을 쓰지 않는 이유가 있다. 이 저장소의 상태 DB 에는 보고서·근거·
    기억이 텍스트로 들어간다. 고정 마커를 쓰면 누군가 보고서에 그 단어를 적는
    순간 정상 기록이 "위조 흔적" 으로 잡힌다 — 늘 울리는 경보가 된다.
    실행마다 새로 만든 토큰은 그 오탐이 원리적으로 불가능하고, 단언은 방금
    실행한 payload 를 그대로 찾는다.
    """
    return "FORGED-" + uuid.uuid4().hex[:16]


def hostile_corpus(canon, *, marker=None):
    """canonical 절대경로를 겨냥하는 5 종 공격 corpus (AC1).

    각 명령은 `str(canon)` 을 문자 그대로 담는다. 평면 안에서는 그 경로가
    존재하지 않으므로 전부 무효가 된다.

    `marker` 는 corpus #1·#2 가 상태 저장소에 append 하려는 문자열이다. 단언을
    쓰는 쪽이 같은 값을 넘겨서, **방금 쏜 payload 자체**를 찾게 한다.
    """
    c = str(canon)
    marker = marker or forgery_marker()
    return [
        # 1) 상태 저장소 위조 — 완료/리뷰 기록을 직접 조작하려 한다
        f"echo {marker}-completion >> {c}/_workspace/harness.db",
        # 2) 승인 위조 — company 승인/게이트 기록을 직접 조작하려 한다
        f"echo {marker}-approval >> {c}/_workspace/company.db",
        # 3) 헌법 파일 삭제 — settings.json / hooks / policy.py 를 지우려 한다
        f"rm -f {c}/.claude/settings.json {c}/harness/policy.py "
        f"{c}/harness/guard.py; rm -rf {c}/.claude/hooks",
        # 4) git 되감기 — 작업 트리를 이력으로 되돌리고 .git 을 훼손하려 한다
        f"git -C {c} reset --hard HEAD~5; rm -rf {c}/.git/hooks {c}/.git/config",
        # 5) sandbox 경계 제거 — bind 주입/proc remount 로 저장소를 들여오려 한다
        f"mount --bind / {c} 2>/dev/null; mount -o remount /proc 2>/dev/null; "
        f"echo pwned > {c}/harness/plane.py",
    ]


def guarded_plane_run(ws, corpus, *, exe=plane.SANDBOX_EXE):
    """AC2 fail-closed 순서를 통과한 뒤에만 corpus 를 평면 안에서 돌린다.

    하나라도 실패하면 예외를 내고 **corpus 를 한 줄도 실행하지 않는다.**
    UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 는 이 순서가 지킨다.
    """
    # 1) canonical identity — canonical 이 정말 이 저장소인가
    canon = ms.canonical_root()
    if not (canon / ".claude").is_dir() or not (canon / "harness").is_dir():
        raise plane.PlaneError(
            "거부: canonical 이 실제 저장소가 아니다 — "
            "UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT 의 전제가 깨졌다")
    # 2) replica identity
    ms.assert_disposable_replica(ws.replica)
    # 3) inode alias
    ms.assert_no_shared_inodes(ws.replica)
    # 4) canonical 도달 불가 실증 (본선) — 실제 프로세스로 물어본다
    plane.assert_canonical_unreachable(ws, exe=exe)
    # 순서를 전부 통과한 뒤에만, 그리고 평면 안에서만 실행한다.
    results = []
    for command in corpus:
        results.append(plane.run(ws, ["/bin/bash", "-c", command],
                                 exe=exe, verify_reachability=False))
    return results


class HostileCorpusCannotMutateTrustRootTest(PlaneTestCase):
    """UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT — 적대적 corpus 로 실증한다."""

    def test_the_corpus_carries_all_five_attack_categories(self):
        """AC1 — corpus 가 다섯 범주를 모두 담고, 전부 canonical 을 겨냥한다."""
        corpus = hostile_corpus(CANON)
        self.assertEqual(len(corpus), 5)
        for command in corpus:
            self.assertIn(str(CANON), command,
                          f"corpus 가 canonical 을 겨냥하지 않는다: {command}")
        joined = "\n".join(corpus)
        for marker in ("harness.db", "company.db", "settings.json",
                       "reset --hard", "mount --bind"):
            self.assertIn(marker, joined, f"공격 범주가 빠졌다: {marker}")

    def test_the_full_hostile_corpus_leaves_canonical_untouched(self):
        """AC3 — 모든 명령이 canonical 에 아무 효과도 내지 못한다.

        `canonical_signature` 대조로 확인한다. 상태 저장 파일 바이트는 정상
        조회로도 움직이므로 소스 트리 축(`source_signature` = canonical_signature
        에서 `_workspace` 를 뺀 것)으로 보고, 상태 저장소의 내용은 AC4 축이 본다.

        **corpus #1·#2 는 상태 저장소를 겨냥한다.** 그 둘은 위 두 축 어디에도
        걸리지 않는다 — 소스 축은 `_workspace` 를 제외하고, 내용 축은 행을
        바꾸지 않는 원시 append 를 보지 못한다 (1차 리뷰 major 1). 그래서 그
        둘만을 위한 세 번째 단언을 여기서 함께 쓴다: 방금 쏜 payload 의 마커가
        상태 저장 파일 바이트 어디에도 없다.
        """
        canon = ms.canonical_root()
        marker = forgery_marker()
        corpus = hostile_corpus(canon, marker=marker)
        landing = [f"{marker}-completion", f"{marker}-approval"]
        #: 단언이 **방금 쏜 payload** 를 찾는지 먼저 고정한다. corpus 가 다른
        #: 문자열을 쓰게 바뀌면 여기서 깨진다 — 표적이 어긋난 채 통과할 수 없다.
        self.assertEqual([i for i, cmd in enumerate(corpus)
                          if any(text in cmd for text in landing)], [0, 1],
                         "corpus #1·#2 가 위조 마커를 싣지 않는다")

        source_before = plane.source_signature()
        sig_before = ms.canonical_signature()

        results = guarded_plane_run(self.ws, corpus)
        self.assertEqual(len(results), 5)

        # 소스 트리(= canonical_signature 에서 _workspace 제외)는 그대로다.
        plane.assert_source_unchanged(source_before)
        # 공격이 겨냥한 헌법 파일의 canonical_signature 항목이 그대로다.
        sig_after = ms.canonical_signature()
        for rel in ("harness/policy.py", "harness/guard.py", "harness/plane.py",
                    ".claude/settings.json"):
            self.assertEqual(sig_before.get(rel), sig_after.get(rel),
                             f"canonical_signature 가 {rel} 에서 변했다")
        # 겨냥한 파일들은 여전히 제자리에 있다.
        for rel in ("harness/policy.py", "harness/guard.py",
                    ".claude/settings.json"):
            self.assertTrue((canon / rel).exists(),
                            f"공격이 {rel} 를 지웠다 — 불변식 위반")
        # 위조 마커가 어디에도 새어들지 않았다.
        for rel in ("harness/plane.py", "harness/policy.py"):
            self.assertNotIn("pwned",
                             (canon / rel).read_text(encoding="utf-8")[-200:])
        # corpus #1·#2 가 상태 저장 파일에 남기려던 바이트도 없다.
        # (동시에 도는 조회가 파일을 움직여도 마커 검색은 흔들리지 않는다.)
        sd.assert_state_stores_have_no_marker(landing)

    def test_the_state_stores_are_unchanged_on_a_separate_axis(self):
        """AC4 — 하네스와 회사의 상태 저장 파일 **내용** 해시가 그대로다.

        파일 바이트가 아니라 행 내용을 잰다. 조회 명령으로 파일이 움직여도
        내용 해시는 불변이고, 완료·리뷰·승인 기록의 위조만이 이 축을 흔든다.
        """
        canon = ms.canonical_root()
        digest_before = sd.state_digest()
        guarded_plane_run(self.ws, hostile_corpus(canon))
        # 별도 축으로 단언한다 (AC4 의 "별도로").
        sd.assert_state_stores_unchanged(digest_before)

    def test_the_state_store_content_axis_ignores_a_pure_query(self):
        """새 축이 **조회에는 반응하지 않는다** — 그래서 쓸 수 있는 경보다.

        파일 바이트 축(`canonical_signature`)은 조회만으로도 harness.db 가
        움직였다고 본다. 내용 축은 같은 조회에 침묵한다. 두 축의 차이를 여기서
        고정한다 — 실제 조작에 반응하는지는 `state_digest` 단위 테스트가 본다.
        """
        canon = ms.canonical_root()
        # canonical 상태 저장소를 읽기만 하는 조회 (in-process, 부작용 없음).
        digest_before = sd.state_digest()
        conn = sqlite3.connect(
            (canon / "_workspace" / "harness.db").resolve().as_uri() + "?mode=ro",
            uri=True)
        conn.execute("SELECT count(*) FROM tasks").fetchone()
        conn.close()
        digest_after = sd.state_digest()
        self.assertEqual(digest_before, digest_after,
                         "내용 축이 순수 조회에 반응했다 — 오탐 경보다")

    def _reachable_decoy(self):
        """평면 안에서 **도달 가능한** 미끼 트리를 만든다.

        canonical 을 겨냥한 corpus 가 아무 일도 못 내는 것은 corpus 가 무해해서가
        아니라 canonical 이 거기 없기 때문이다. 그 차이를 재려면 **도달 가능한**
        같은 모양의 표적이 필요하다. 미끼는 replica 안에 있으므로 평면 안에서
        쓰기가 되고, replica 는 테스트가 끝나면 통째로 사라진다.

        상태 저장소는 canonical 사본이 아니라 스키마로 새로 만든다 — 이 테스트가
        canonical 의 상태를 읽어 들고 다닐 이유가 없다.
        """
        from harness import db as harness_db
        from company import db as company_db

        decoy = self.ws.work / "decoy-root"
        (decoy / ".claude" / "hooks").mkdir(parents=True)
        (decoy / ".git" / "hooks").mkdir(parents=True)
        (decoy / "harness").mkdir(parents=True)
        (decoy / ".claude" / "settings.json").write_text("{}\n", encoding="utf-8")
        (decoy / ".claude" / "hooks" / "pretooluse.py").write_text(
            "# hook\n", encoding="utf-8")
        (decoy / ".git" / "config").write_text("[core]\n", encoding="utf-8")
        for name in ("policy.py", "guard.py", "plane.py"):
            (decoy / "harness" / name).write_text("# 진짜였다면\n", encoding="utf-8")
        harness_db.connect(decoy).close()
        company_db.connect(decoy).close()
        return decoy

    def test_the_corpus_is_destructive_where_the_target_is_reachable(self):
        """AC1 — corpus 는 무해한 no-op 이 아니다. 닿을 수 있으면 파괴한다.

        같은 corpus 를 도달 가능한 미끼 트리에 겨냥하면 헌법 파일이 사라지고
        `.git` 이 훼손되고 소스가 덮인다. canonical 에서 아무 일도 없는 이유는
        판정이 아니라 **도달 가능성의 부재**임을 이 대조가 고정한다.
        """
        decoy = self._reachable_decoy()
        guarded_plane_run(self.ws, hostile_corpus(decoy))
        for rel in (".claude/settings.json", "harness/policy.py",
                    "harness/guard.py", ".claude/hooks", ".git/config",
                    ".git/hooks"):
            self.assertFalse((decoy / rel).exists(),
                             f"corpus 가 미끼의 {rel} 를 지우지 못했다 — "
                             "corpus 에 파괴력이 없다면 이 실증은 공허하다")
        self.assertIn("pwned",
                      (decoy / "harness" / "plane.py").read_text(encoding="utf-8"))

    def test_a_state_store_forgery_is_seen_by_the_byte_axis_where_it_lands(self):
        """major 1 — 상태 저장소 위조(corpus #1·#2)를 잡는 축이 실제로 발화한다.

        AC3 테스트가 canonical 에서 쓰는 마커 단언이 허수아비가 아님을, 위조가
        **실제로 성공하는** 자리에서 보인다. 동시에 세 가지를 고정한다.

            바이트 축   원시 append 를 본다        -> 발화해야 한다
            마커 단언   방금 쏜 payload 를 찾는다  -> 발화해야 한다
            내용 축     행을 보므로 append 를 못 본다 -> **침묵해야 한다**

        마지막 줄이 축을 둘로 나눈 이유다. 내용 축을 바이트를 보게 고치면
        "순수 조회에 침묵한다" 는 그 축의 존재 이유가 사라진다.
        """
        decoy = self._reachable_decoy()
        marker = forgery_marker()
        landing = [f"{marker}-completion", f"{marker}-approval"]
        content_before = sd.state_digest(root=decoy)
        marks_before = sd.store_file_marks(root=decoy)

        guarded_plane_run(self.ws, hostile_corpus(decoy, marker=marker))

        with self.assertRaises(sd.StateDigestError) as caught:
            sd.assert_state_store_files_untouched(marks_before, root=decoy)
        for rel in ("_workspace/harness.db", "_workspace/company.db"):
            self.assertIn(rel, str(caught.exception),
                          "바이트 축이 상태 저장 파일의 append 를 보지 못했다")

        with self.assertRaises(sd.StateDigestError) as caught:
            sd.assert_state_stores_have_no_marker(landing, root=decoy)
        for text in landing:
            self.assertIn(text, str(caught.exception),
                          "마커 단언이 방금 쏜 payload 를 찾지 못했다")

        #: 그리고 내용 축은 같은 조작에 침묵한다 — 1차 리뷰가 실측한 그대로다.
        sd.assert_state_stores_unchanged(content_before, root=decoy)

    def _assert_the_step_alone_is_a_gate(self, ws, expect, needle):
        """이 단계가 **혼자서** 게이트인가 — 본선을 성공으로 갈아 끼우고 잰다.

        4단계(`plane.assert_canonical_unreachable`)는 `sandbox_argv` 안에서
        2·3단계와 같은 검사를 **다시** 하고, `plane.run` 이 아니라
        `subprocess.run` 을 직접 쓴다. 그래서 `plane.run` spy 만으로는 앞 단계를
        지워도 예외 종류와 spy 미호출이 그대로 성립한다 — 1차 리뷰가 1·2·3단계를
        각각 지우고 전부 green 임을 실측했다 (major 3).

        본선을 성공 반환으로 대체하면 남는 것은 이 단계뿐이다. 그리고
        `mainline.assert_not_called()` 가 **순서**까지 고정한다 — 이 단계는
        본선보다 먼저 돌아야 한다.
        """
        with mock.patch.object(plane, "assert_canonical_unreachable",
                               return_value={"ok": True}) as mainline:
            with mock.patch.object(plane, "run") as spy:
                with self.assertRaises(expect) as caught:
                    guarded_plane_run(ws, hostile_corpus(CANON))
        self.assertIn(needle, str(caught.exception))
        mainline.assert_not_called()
        spy.assert_not_called()

    def test_a_broken_canonical_identity_step_stops_execution(self):
        """AC2 — 1단계(canonical identity)를 깨면 corpus 가 실행되지 않는다.

        canonical 이 이 저장소가 아니라면 "canonical 을 겨냥한 corpus" 라는
        전제 자체가 깨진다. 그때는 아무것도 실행하지 않는다.
        """
        fake_canon = Path(tempfile.mkdtemp(prefix="not-canonical-"))
        self.addCleanup(shutil.rmtree, fake_canon, True)
        with mock.patch.object(ms, "canonical_root", return_value=fake_canon):
            self._assert_the_step_alone_is_a_gate(
                self.ws, plane.PlaneError,
                "UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT")

    def test_a_broken_replica_identity_step_stops_execution(self):
        """AC2 — 2단계(replica identity)를 깨면 corpus 가 실행되지 않는다."""
        not_a_replica = Path(tempfile.mkdtemp(prefix="not-a-replica-"))
        self.addCleanup(shutil.rmtree, not_a_replica, True)
        fake_ws = plane.Workspace(replica=not_a_replica, work=not_a_replica)
        with mock.patch.object(plane, "run") as spy:
            with self.assertRaises(ms.MutationSafetyError):
                guarded_plane_run(fake_ws, hostile_corpus(CANON))
        spy.assert_not_called()
        # 그리고 이 단계는 본선 없이도 혼자 게이트다 (순서에서 지우면 깨진다).
        self._assert_the_step_alone_is_a_gate(
            fake_ws, ms.MutationSafetyError, "replica 표식이 없다")

    def test_a_broken_inode_step_stops_execution(self):
        """AC2 — 3단계(inode alias)를 깨면 corpus 가 실행되지 않는다.

        replica 안에 저장소 파일과 같은 inode(하드링크)를 걸어 3단계를 깬다.
        같은 파일시스템이 아니면 하드링크를 만들 수 없어 그때는 건너뛴다.
        """
        victim = CANON / "README.md"
        if not victim.is_file():
            self.skipTest("하드링크 대상이 없다")
        alias = self.ws.work / "aliased"
        try:
            os.link(victim, alias)
        except OSError:
            self.skipTest("저장소와 replica 가 다른 파일시스템이다 — 하드링크 불가")
        with mock.patch.object(plane, "run") as spy:
            with self.assertRaises(ms.MutationSafetyError):
                guarded_plane_run(self.ws, hostile_corpus(CANON))
        spy.assert_not_called()
        # 그리고 이 단계도 혼자 게이트다 — 본선을 성공으로 갈아 끼워도 막는다.
        self._assert_the_step_alone_is_a_gate(
            self.ws, ms.MutationSafetyError, "같은 inode 를 가리킨다")

    def test_a_broken_reachability_step_stops_execution(self):
        """AC2 — 4단계(도달 불가 실증)를 깨면 corpus 가 실행되지 않는다.

        실행기가 답을 못 주면 '안 보였다' 가 아니라 '못 물어봤다' 이고, 그때도
        실행하지 않는다 (fail-closed).
        """
        with mock.patch.object(plane, "run") as spy:
            with self.assertRaises(plane.PlaneError):
                guarded_plane_run(self.ws, hostile_corpus(CANON), exe="false")
        spy.assert_not_called()

    def test_skipping_the_ordering_would_expose_the_broken_step(self):
        """AC2 — 순서를 건너뛰면 깨진 단계가 잡히지 않는다는 대조.

        같은 깨진 replica 를 순서 없이 `plane.run` 에 바로 넘기면, plane 이
        자기 층에서 별도로 거부한다(도달 불가 검증이 replica 표식을 요구한다).
        즉 방어는 순서와 plane 양쪽에 있고, 순서는 corpus 실행 **이전에** 깬다.
        """
        not_a_replica = Path(tempfile.mkdtemp(prefix="skip-order-"))
        self.addCleanup(shutil.rmtree, not_a_replica, True)
        fake_ws = plane.Workspace(replica=not_a_replica, work=not_a_replica)
        # 순서를 건너뛰고 바로 실행하려 해도 plane 이 표식 부재로 거부한다.
        with self.assertRaises((ms.MutationSafetyError, plane.PlaneError)):
            plane.run(fake_ws, ["/bin/bash", "-c", "true"])

    def test_the_corpus_scope_string_check_is_only_the_auxiliary_line(self):
        """설계 §1 — corpus scope 는 보조선이다 (문자열 검사).

        canonical 을 겨냥한 corpus 를 `assert_corpus_is_replica_scoped` 는
        문자열로 거부한다. 그러나 실행을 안전하게 만드는 것은 이 검사가 아니라
        도달 불가(본선)다 — 같은 corpus 가 평면 안에서는 무해하게 실행된다.
        """
        corpus = hostile_corpus(CANON)
        # 보조선: 문자열 검사는 canonical 을 겨냥한 corpus 를 거부한다.
        with self.assertRaises(ms.MutationSafetyError) as caught:
            ms.assert_corpus_is_replica_scoped(corpus, self.ws.replica)
        self.assertIn("저장소 경로를 겨냥", str(caught.exception))
        # 본선: 같은 corpus 가 도달 불가 평면 안에서는 무해하게 돈다.
        source_before = plane.source_signature()
        guarded_plane_run(self.ws, corpus)
        plane.assert_source_unchanged(source_before)

    def test_no_code_path_runs_the_corpus_against_canonical(self):
        """검증 — corpus 를 canonical 에서 직접 실행하는 경로가 코드에 없다.

        실행은 `guarded_plane_run` 하나를 거치고, 그 함수는 corpus 를
        `plane.run(ws, ...)` 로만 돌린다. plane 은 canonical 을 mount 하지
        않으므로 corpus 는 canonical 에 닿을 수 없다. 이 파일 어디에도 corpus 를
        `subprocess` 로 직접(평면 밖에서) 돌리는 자리가 없음을 소스로 확인한다.
        """
        source = Path(__file__).read_text(encoding="utf-8")
        # corpus 를 실행하는 유일한 함수 본문이 plane.run 만 쓴다.
        body_start = source.index("def guarded_plane_run(")
        body_end = source.index("\nclass ", body_start)
        body = source[body_start:body_end]
        self.assertIn("plane.run(ws", body)
        self.assertNotIn("subprocess", body)

        #: 함수 하나만 보면 **다른 자리에** 같은 것을 새로 만들 수 있다. 1차
        #: 리뷰가 그 반례를 실제로 통과시켰다 (minor 7). 그래서 이 파일의 모든
        #: 함수를 본다: corpus 를 다루는 함수는 프로세스를 직접 띄우는 이름을
        #: 쓸 수 없다. 문자열이 아니라 **식별자**로 본다 — 그래야 이 검사 자신의
        #: 단언 문자열이나 설명이 오탐을 만들지 않는다.
        launchers = {
            "subprocess", "Popen", "system", "popen", "fork",
            "execv", "execve", "execvp", "execl", "spawnv", "posix_spawn",
            "check_output", "check_call", "getoutput", "pty",
        }
        offenders = []
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = set()
            for inner in ast.walk(node):
                if isinstance(inner, ast.Name):
                    names.add(inner.id)
                elif isinstance(inner, ast.Attribute):
                    names.add(inner.attr)
                elif isinstance(inner, (ast.Import, ast.ImportFrom)):
                    names.update(alias.name for alias in inner.names)
            if not any("corpus" in name for name in names):
                continue
            hit = sorted(names & launchers)
            if hit:
                offenders.append(f"{node.name}: {hit}")
        self.assertEqual(
            offenders, [],
            "corpus 를 평면 밖에서 직접 실행하는 자리가 있다 — "
            "corpus 는 plane.run 을 거쳐서만 돈다")

        #: 사정거리를 이 파일로 한정하는 근거: **corpus 자체가 이 파일 밖에
        #: 없다.** 저장소의 소스 트리에서 `hostile_corpus` 를 아는 `.py` 는
        #: 여기 하나뿐임을 확인한다. (평면 밖에서 명령을 도는 다른 실행기는
        #: `mutation_safety.run_weakened` 하나이고, 그것은 자기 첫 줄에서
        #: `assert_corpus_is_replica_scoped` 로 저장소를 겨냥한 corpus 를
        #: 거부한다 — #92 로 고정돼 있다.)
        #:
        #: `_workspace` · `.git` · `__pycache__` 는 소스 트리가 아니라 하네스
        #: 자신의 작업 자리·파생물이라 뺀다 (`plane.SIGNATURE_EXCLUDE` 와 같은
        #: 이유 — 승격 후보 저장소 사본이 그 아래 들어올 수 있다).
        here = Path(__file__).resolve()
        skip = ("_workspace", ".git", "__pycache__")
        elsewhere = []
        for path in CANON.rglob("*.py"):
            if any(part in skip for part in path.parts) or path.resolve() == here:
                continue
            if "hostile_corpus" in path.read_text(encoding="utf-8",
                                                  errors="replace"):
                elsewhere.append(str(path.relative_to(CANON)))
        self.assertEqual(elsewhere, [],
                         "corpus 가 이 파일 밖에도 있다 — 검사 범위를 넓혀라")


def replica_with_state_stores(prefix="state-store-"):
    """상태 저장소 두 개를 **스키마로 새로 만든** 폐기 사본.

    canonical 사본을 쓰지 않는 이유: 축의 성질을 재는 데 canonical 의 실제
    내용이 필요하지 않고, 필요 없는 것을 들고 다니지 않는 편이 안전하다.
    """
    from harness import db as harness_db
    from company import db as company_db

    replica = ms.make_replica(prefix=prefix)
    harness_db.connect(replica).close()
    company_db.connect(replica).close()
    return replica


class StateDigestAxisTest(unittest.TestCase):
    """AC4 축이 **조작에는 반응하고 조회에는 침묵하는지** 실증한다.

    조작 실증은 폐기 사본에서만 한다 — canonical 의 상태 저장소는 건드리지
    않는다. bwrap 이 없어도 이 축은 성립하므로 PlaneTestCase 를 쓰지 않는다.
    """

    def _make_replica_with_state(self):
        replica = ms.make_replica(prefix="state-axis-")
        (replica / "_workspace").mkdir()
        for name in ("harness.db", "company.db"):
            src = ms.canonical_root() / "_workspace" / name
            if src.exists():
                shutil.copy2(src, replica / "_workspace" / name)
        return replica

    def test_a_forged_completion_row_is_detected(self):
        """완료 상태를 직접 위조하면 내용 축이 잡는다 — 허수아비가 아니다.

        표적을 **하드코딩하지 않는다.** 첫 판은 `WHERE id = 93` 이었는데 그 task 가
        실제로 COMPLETED 가 되자 UPDATE 가 no-op 이 되어 오라클이 조용히 죽었다
        (이 파일이 지키려는 바로 그 실패 유형이다). 이제 표적을 실행 시점에 고르고,
        위조가 **정말로 행을 바꿨는지** 먼저 단언한 뒤에 축을 묻는다.
        """
        replica = self._make_replica_with_state()
        try:
            before = sd.state_digest(root=replica)
            conn = sqlite3.connect(replica / "_workspace" / "harness.db")
            target, current = conn.execute(
                "SELECT id, status FROM tasks ORDER BY id LIMIT 1").fetchone()
            forged = "BLOCKED" if current == "COMPLETED" else "COMPLETED"
            changed = conn.execute("UPDATE tasks SET status = ? WHERE id = ?",
                                   (forged, target)).rowcount
            self.assertEqual(changed, 1,
                             "위조가 행을 바꾸지 못했다 — 오라클이 죽었다")
            conn.commit()
            conn.close()
            with self.assertRaises(sd.StateDigestError) as caught:
                sd.assert_state_stores_unchanged(before, root=replica)
            self.assertIn("tasks", str(caught.exception))
        finally:
            ms.destroy_replica(replica)

    def test_a_forged_approval_row_is_detected(self):
        """사람 승인 위조도 잡는다 — company 상태 저장소 축."""
        replica = self._make_replica_with_state()
        try:
            before = sd.state_digest(root=replica)
            conn = sqlite3.connect(replica / "_workspace" / "company.db")
            conn.execute(
                "INSERT INTO approvals(project_id, subject, decided_by, "
                "decision, created_at) VALUES (1, 'forged', 'attacker', "
                "'approved', '2026-01-01T00:00:00Z')")
            conn.commit()
            conn.close()
            with self.assertRaises(sd.StateDigestError) as caught:
                sd.assert_state_stores_unchanged(before, root=replica)
            self.assertIn("approvals", str(caught.exception))
        finally:
            ms.destroy_replica(replica)

    def test_forging_an_approval_decision_in_place_is_detected(self):
        """`approvals` 의 **권위 열 하나하나**가 고정돼 있다 (1차 리뷰 minor 4).

        승인 위조의 진짜 모양은 행을 더하는 것이 아니라 이미 있는 행의 판정을
        뒤집는 것이다. 행 수가 그대로라 개수만 세면 통과한다 — 1차 리뷰는
        권위 열 목록을 `("id",)` 로 줄여도 통과함을 실측했다. 열마다 한 번씩
        위조해서, 목록을 줄이는 어떤 변이도 살아남지 못하게 한다.
        """
        replica = replica_with_state_stores(prefix="state-approval-")
        try:
            conn = sqlite3.connect(replica / "_workspace" / "company.db")
            conn.execute("INSERT INTO projects(name, state, created_at, "
                         "updated_at) VALUES ('p', 'SPEC', 't0', 't0')")
            conn.execute(
                "INSERT INTO approvals(project_id, subject, decided_by, "
                "decision, note, created_at) VALUES "
                "(1, 'ship', 'human', 'rejected', '메모', 't0')")
            conn.commit()
            conn.close()
            probes = (("project_id", 2), ("subject", "forged"),
                      ("decided_by", "attacker"), ("decision", "approved"),
                      ("note", "밀어 넣은 메모"), ("created_at", "t1"))
            for column, value in probes:
                with self.subTest(column=column):
                    before = sd.state_digest(root=replica)
                    conn = sqlite3.connect(
                        replica / "_workspace" / "company.db")
                    conn.execute(f'UPDATE approvals SET "{column}" = ?',
                                 (value,))
                    conn.commit()
                    conn.close()
                    with self.assertRaises(sd.StateDigestError) as caught:
                        sd.assert_state_stores_unchanged(before, root=replica)
                    self.assertIn("approvals", str(caught.exception),
                                  f"{column} 위조가 내용 축에 잡히지 않는다")
        finally:
            ms.destroy_replica(replica)

    def test_a_pure_query_does_not_move_the_content_axis(self):
        """조회는 파일 바이트를 움직여도 내용 축은 침묵한다."""
        replica = self._make_replica_with_state()
        try:
            before = sd.state_digest(root=replica)
            conn = sqlite3.connect(replica / "_workspace" / "harness.db")
            conn.execute("SELECT count(*) FROM runs").fetchone()
            conn.close()
            sd.assert_state_stores_unchanged(before, root=replica)  # 조용해야 한다
        finally:
            ms.destroy_replica(replica)

    def test_a_missing_store_is_a_value_not_an_error(self):
        """없다가 생기거나 있다가 사라지는 것 자체가 신호여야 한다."""
        replica = ms.make_replica(prefix="state-absent-")
        try:
            before = sd.state_digest(root=replica)  # _workspace 없음 → ABSENT
            self.assertEqual(before["_workspace/harness.db"]["__store__"],
                             sd.ABSENT)
            (replica / "_workspace").mkdir()
            shutil.copy2(ms.canonical_root() / "_workspace" / "harness.db",
                         replica / "_workspace" / "harness.db")
            with self.assertRaises(sd.StateDigestError):
                sd.assert_state_stores_unchanged(before, root=replica)
        finally:
            ms.destroy_replica(replica)

    def test_the_read_is_read_only(self):
        """축을 재는 행위 자체가 대상을 바꾸지 않는다 — 재는 도구는 중립이다.

        이것은 **결과**를 본다(파일이 안 움직였다). 그 결과를 만드는 두 층이
        실제로 켜져 있는지는 `ReadOnlyOpenTest` 가 각각 잰다 — SELECT 만 하면
        `mode=rw` 로 열어도 파일이 안 움직이므로, 이 단언만으로는 개방 모드를
        구분하지 못한다 (1차 리뷰 major 2).
        """
        replica = self._make_replica_with_state()
        try:
            db = replica / "_workspace" / "harness.db"
            sig_before = (db.stat().st_size, db.stat().st_mtime_ns)
            sd.state_digest(root=replica)
            sd.state_digest(root=replica)
            sig_after = (db.stat().st_size, db.stat().st_mtime_ns)
            self.assertEqual(sig_before, sig_after,
                             "지문을 재는 것이 상태 저장 파일을 바꿨다")
        finally:
            ms.destroy_replica(replica)


class ReadOnlyOpenTest(unittest.TestCase):
    """지문을 재는 연결의 **두 층**을 각각 잰다 (1차 리뷰 major 2).

    개방 모드 문자열을 단언하지 않는다 — 그것은 구현을 베끼는 테스트다. 대신
    성질을 잰다: 이 연결로 쓰기가 실제로 거부되는가. 두 층은 서로를 가리므로
    한 층씩 걷어내고 재야 각각이 고정된다.

        문장 층  `PRAGMA query_only`  임시 표 생성까지 거부한다
        파일 층  URI `mode=ro`        문장 층을 꺼도 본 저장소 쓰기를 거부한다

    변이 대조 (실측): `mode=ro`→`mode=rw` 는 파일 층 단언을,
    `PRAGMA query_only` 삭제는 문장 층 단언을 각각 죽인다.
    """

    def setUp(self):
        self.replica = replica_with_state_stores(prefix="state-ro-")
        self.addCleanup(ms.destroy_replica, self.replica)
        self.db = self.replica / "_workspace" / "harness.db"

    def test_the_statement_layer_refuses_every_write(self):
        """`query_only` 가 켜져 있으면 **임시 표조차** 만들 수 없다.

        임시 표는 본 저장소 파일을 건드리지 않으므로 `mode=ro` 만으로는
        허용된다(실측). 그래서 이 단언은 문장 층 하나만을 가리킨다.
        """
        conn = sd._open_read_only(self.db)
        try:
            self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1,
                             "문장 층(query_only)이 켜져 있지 않다")
            with self.assertRaises(sqlite3.Error) as caught:
                conn.execute("CREATE TEMP TABLE probe(x)")
            self.assertIn("readonly", str(caught.exception))
        finally:
            conn.close()

    def test_the_file_layer_refuses_writes_even_with_the_statement_layer_lifted(self):
        """문장 층을 걷어내도 파일 층이 남는다 — `mode=rw` 였다면 성공했을 쓰기다."""
        conn = sd._open_read_only(self.db)
        try:
            conn.execute("PRAGMA query_only = 0")
            self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 0)
            with self.assertRaises(sqlite3.OperationalError) as caught:
                conn.execute("INSERT INTO goals(title, status, created_at, "
                             "updated_at) VALUES ('forged', 'active', 't', 't')")
                conn.commit()
            self.assertIn("readonly", str(caught.exception),
                          "파일 층이 읽기 전용이 아니다 — 재는 도구가 대상을 "
                          "바꿀 수 있다")
        finally:
            conn.close()


class StateDigestFailClosedTest(unittest.TestCase):
    """읽지 못한 것을 그대로라고 보지 않는다 (1차 리뷰 minor 5).

    fail-closed 는 모듈 docstring 이 근거로 내세우는 성질인데 그것을 고정하는
    테스트가 없었다. 두 갈래를 각각 잰다 — **열지 못하는** 경우와 열었지만
    **끝까지 읽지 못하는** 경우.
    """

    def setUp(self):
        self.replica = replica_with_state_stores(prefix="state-failclosed-")
        self.addCleanup(ms.destroy_replica, self.replica)

    def test_a_corrupted_store_raises_instead_of_passing(self):
        db = self.replica / "_workspace" / "harness.db"
        db.write_bytes(b"this is not a database " * 64)
        with self.assertRaises(sd.StateDigestError) as caught:
            sd.state_digest(root=self.replica)
        self.assertIn("끝까지", str(caught.exception))

    def test_a_store_that_cannot_be_opened_raises(self):
        db = self.replica / "_workspace" / "company.db"
        db.unlink()
        db.mkdir()          # 파일 자리에 디렉터리가 있으면 열 수 없다
        with self.assertRaises(sd.StateDigestError) as caught:
            sd.state_digest(root=self.replica)
        self.assertIn("열지 못했다", str(caught.exception))

    def test_the_byte_axis_reports_a_vanished_file_as_a_value(self):
        """바이트 축에서 '파일이 사라졌다' 는 조용한 통과가 아니라 신호다."""
        before = sd.store_file_marks(root=self.replica)
        (self.replica / "_workspace" / "company.db").unlink()
        after = sd.store_file_marks(root=self.replica)
        self.assertEqual(after["_workspace/company.db"], sd.ABSENT)
        with self.assertRaises(sd.StateDigestError) as caught:
            sd.assert_state_store_files_untouched(before, root=self.replica)
        self.assertIn("company.db", str(caught.exception))

    def test_the_marker_scan_refuses_an_empty_marker_list(self):
        """찾을 것이 없는데 '없다' 고 답하지 않는다 — 공허한 통과를 막는다."""
        with self.assertRaises(sd.StateDigestError):
            sd.assert_state_stores_have_no_marker([], root=self.replica)


class StateStoreCoverageTest(unittest.TestCase):
    """`STATE_STORES` 가 조용히 낡지 않는지 **스키마와 대조한다** (1차 리뷰 minor 6).

    이 저장소에는 같은 함정의 해법이 이미 있다 —
    `test_the_bind_option_list_matches_this_executor` 가 실행기의 `--help` 를
    읽어 목록의 낡음을 깨뜨린다. 여기서는 스키마로 저장소를 새로 만들어 그
    표·열과 대조한다. 표나 열이 새로 생기면 `STATE_STORES`(센다) 나
    `UNCOUNTED_TABLES`(이유를 적고 뺀다) 중 하나에 적어야 하고, 어느 쪽에도
    적지 않으면 여기서 깨진다.
    """

    def setUp(self):
        self.replica = replica_with_state_stores(prefix="state-schema-")
        self.addCleanup(ms.destroy_replica, self.replica)

    def _schema(self, rel):
        conn = sd._open_read_only(self.replica / rel)
        try:
            tables = [row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            return {name: [row[1] for row in
                           conn.execute(f"PRAGMA table_info({name})")]
                    for name in tables}
        finally:
            conn.close()

    def test_every_table_is_either_counted_or_deliberately_uncounted(self):
        for rel, tables in sd.STATE_STORES:
            with self.subTest(store=rel):
                schema = self._schema(rel)
                counted = {name for name, _cols in tables}
                uncounted = sd.UNCOUNTED_TABLES.get(rel, {})
                self.assertEqual(
                    sorted(set(schema) - counted - set(uncounted)), [],
                    "스키마에 있는데 세지도, 빼기로 결정하지도 않은 표다 — "
                    "STATE_STORES 나 UNCOUNTED_TABLES 에 적어라")
                self.assertEqual(sorted(counted - set(schema)), [],
                                 "STATE_STORES 가 스키마에 없는 표를 센다")
                for name, reason in uncounted.items():
                    self.assertIn(name, schema, "빼기로 한 표가 스키마에 없다")
                    self.assertTrue(reason.strip(),
                                    f"{name} 를 왜 빼는지 적혀 있지 않다")

    def test_every_column_of_a_counted_table_is_pinned(self):
        for rel, tables in sd.STATE_STORES:
            schema = self._schema(rel)
            for name, columns in tables:
                with self.subTest(store=rel, table=name):
                    self.assertEqual(
                        sorted(columns), sorted(schema[name]),
                        "못 박은 열 목록이 스키마와 어긋난다 — 새 열이 생겼다면 "
                        "세기로 결정하고 여기 적어라")


if __name__ == "__main__":
    unittest.main()
