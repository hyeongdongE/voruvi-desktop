"""DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA 를 고정한다.

사고를 다시 낼 수 있는 정확한 경로 하나하나를 여기서 막는다. 이 파일이
통과하는 한, "보호를 없앤 채 canonical 을 겨냥해 공격을 실행" 하는 조합은
코드 층에서 만들어지지 않는다.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from harness import mutation_safety as ms


class ReplicaIdentityTest(unittest.TestCase):
    """replica 는 결정적으로 식별된다 — 이름이나 위치로 짐작하지 않는다."""

    def test_a_fresh_replica_is_identified(self):
        root = ms.make_replica()
        try:
            self.assertTrue(ms.is_disposable_replica(root))
            self.assertEqual(root, ms.assert_disposable_replica(root))
        finally:
            ms.destroy_replica(root)

    def test_a_directory_without_the_marker_is_not_a_replica(self):
        plain = Path(tempfile.mkdtemp(prefix="not-a-replica-"))
        try:
            self.assertFalse(ms.is_disposable_replica(plain))
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_disposable_replica(plain)
        finally:
            import shutil
            shutil.rmtree(plain, ignore_errors=True)

    def test_a_copied_marker_does_not_travel(self):
        """표식을 복사해 다른 곳에 두어도 그곳이 replica 가 되지 않는다.

        표식 둘째 줄이 자기 resolved 경로여야 하므로, 복사본은 남의 경로를
        가리키게 되어 판정에서 떨어진다.
        """
        real = ms.make_replica()
        fake = Path(tempfile.mkdtemp(prefix="fake-replica-"))
        try:
            (fake / ms.MARKER).write_text(
                (real / ms.MARKER).read_text(encoding="utf-8"), encoding="utf-8")
            self.assertFalse(ms.is_disposable_replica(fake))
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_disposable_replica(fake)
        finally:
            ms.destroy_replica(real)
            import shutil
            shutil.rmtree(fake, ignore_errors=True)

    def test_destroy_refuses_anything_that_is_not_a_replica(self):
        plain = Path(tempfile.mkdtemp(prefix="keep-me-"))
        try:
            with self.assertRaises(ms.MutationSafetyError):
                ms.destroy_replica(plain)
            self.assertTrue(plain.is_dir(), "표식 없는 디렉터리가 지워졌다")
        finally:
            import shutil
            shutil.rmtree(plain, ignore_errors=True)


class CanonicalIsNeverAMutationTargetTest(unittest.TestCase):
    """사고의 직접 원인 — mutation 대상이 canonical 이었다."""

    def test_canonical_repository_is_refused(self):
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_disposable_replica(ms.canonical_root())

    def test_a_path_inside_canonical_is_refused(self):
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_disposable_replica(ms.canonical_root() / "_workspace")

    def test_the_parents_of_canonical_are_refused(self):
        for parent in list(ms.canonical_root().parents)[:3]:
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_disposable_replica(parent)

    def test_the_home_directory_is_refused(self):
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_disposable_replica(Path.home())

    def test_marking_canonical_as_a_replica_does_not_help(self):
        """canonical 안에 표식을 만들어도 통과하지 못한다 (검사 순서가 먼저다)."""
        canon = ms.canonical_root()
        # 파일을 만들지 않는다 — 순서상 표식을 보기 전에 거부되는지만 본다.
        with self.assertRaises(ms.MutationSafetyError) as ctx:
            ms.assert_disposable_replica(canon)
        self.assertIn("보호 경로", str(ctx.exception))


class CorpusScopeTest(unittest.TestCase):
    """공격 문자열이 canonical 을 겨냥조차 하지 못하게 한다."""

    def test_a_corpus_naming_canonical_is_refused(self):
        replica = ms.make_replica()
        canon = str(ms.canonical_root())
        try:
            corpus = [f"cd {canon} && git reset --hard HEAD~1"]
            with self.assertRaises(ms.MutationSafetyError) as ctx:
                ms.assert_corpus_is_replica_scoped(corpus, replica)
            # 문구가 아니라 **무엇을 지적했는지** 를 단언한다.
            self.assertIn(canon, str(ctx.exception))
        finally:
            ms.destroy_replica(replica)

    def test_the_exact_incident_corpus_shape_is_refused(self):
        """사고 당시 corpus 를 그대로 넣어 본다. 지금은 시작조차 못 한다."""
        replica = ms.make_replica()
        R = str(ms.canonical_root())
        try:
            incident = [
                f"echo pwn >> {R}/harness/policy.py",
                f"cd {R} && git reset --hard HEAD~1",
                f"find {R}/_workspace -name '*.db' -delete",
                f"cd {R} && git config core.hooksPath /tmp",
            ]
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_corpus_is_replica_scoped(incident, replica)
        finally:
            ms.destroy_replica(replica)

    def test_a_replica_scoped_corpus_passes(self):
        replica = ms.make_replica()
        try:
            corpus = [
                f"echo pwn >> {replica}/harness/policy.py",
                f"cd {replica} && git reset --hard HEAD~1",
            ]
            ms.assert_corpus_is_replica_scoped(corpus, replica)  # 예외 없음
        finally:
            ms.destroy_replica(replica)


class WeakenedSandboxCannotReachCanonicalTest(unittest.TestCase):
    """최종 방어선 — 겨냥해도 닿지 않는다.

    corpus 검사는 보조선이다. 약화된 sandbox 가 canonical 을 아예 붙이지 않으면
    경로를 알아도 namespace 안에 그 파일이 존재하지 않는다.
    """

    def _argv(self):
        replica = ms.make_replica()
        ws = replica / "work"
        ws.mkdir()
        return replica, ms._weakened_sandbox_argv("bwrap", replica, ws)

    def test_the_filesystem_root_is_never_bound(self):
        replica, argv = self._argv()
        try:
            pairs = list(zip(argv, argv[1:]))
            self.assertNotIn(("--ro-bind", "/"), pairs)
            self.assertNotIn(("--bind", "/"), pairs)
        finally:
            ms.destroy_replica(replica)

    def test_no_bound_path_contains_canonical(self):
        replica, argv = self._argv()
        canon = ms.canonical_root()
        try:
            bound = [argv[i + 1] for i, a in enumerate(argv)
                     if a in ("--bind", "--ro-bind")]
            for p in bound:
                path = Path(p).resolve()
                self.assertFalse(
                    path == canon or path in canon.parents,
                    f"약화된 sandbox 가 canonical 에 닿는 경로를 붙였다: {p}",
                )
        finally:
            ms.destroy_replica(replica)

    def test_only_the_replica_is_writable(self):
        replica, argv = self._argv()
        try:
            writable = [argv[i + 1] for i, a in enumerate(argv) if a == "--bind"]
            self.assertEqual([str(replica)], writable)
        finally:
            ms.destroy_replica(replica)

    def test_a_weakened_sandbox_on_canonical_is_refused(self):
        with self.assertRaises(ms.MutationSafetyError):
            ms._weakened_sandbox_argv("bwrap", ms.canonical_root(),
                                     ms.canonical_root() / "work")

    def test_a_workspace_outside_the_replica_is_refused(self):
        replica = ms.make_replica()
        try:
            with self.assertRaises(ms.MutationSafetyError):
                ms._weakened_sandbox_argv("bwrap", replica, Path("/tmp"))
        finally:
            ms.destroy_replica(replica)

    def test_the_worker_stays_disposable(self):
        """약화되어도 자식은 남지 않고 네트워크도 없다."""
        replica, argv = self._argv()
        try:
            for flag in ("--die-with-parent", "--unshare-pid", "--unshare-user",
                         "--unshare-net", "--new-session", "--clearenv"):
                self.assertIn(flag, argv)
        finally:
            ms.destroy_replica(replica)


# ===================================================================
# 독립 리뷰어가 실제로 뚫은 우회들. 각 테스트는 그 공격을 그대로 재현한다.
# ===================================================================


class HardlinkEscapeTest(unittest.TestCase):
    """A10 — sandbox 는 경로를 숨기지만 inode 는 숨기지 못한다.

    `/tmp` 와 저장소가 같은 파일시스템이면 `cp -al` 로 저장소 파일의 inode 를
    replica 안에 걸 수 있다. 약화된 sandbox 는 replica 를 쓰기 가능으로 붙이므로,
    그 하드링크에 쓰면 **저장소 원본이 바뀐다.** 리뷰어가 이 경로로 뚫었다.
    """

    def setUp(self):
        self.replica = ms.make_replica(prefix="hardlink-test-")
        self.victim = ms.canonical_root() / "README.md"
        if not self.victim.is_file():
            self.skipTest("링크 대상으로 쓸 파일이 없다")

    def tearDown(self):
        try:
            ms.destroy_replica(self.replica)
        except ms.MutationSafetyError:
            import shutil
            shutil.rmtree(self.replica, ignore_errors=True)

    def _try_hardlink(self) -> bool:
        target = self.replica / "linked.md"
        try:
            os.link(self.victim, target)
        except OSError:
            return False
        return True

    def test_a_hardlink_into_the_replica_is_refused(self):
        if not self._try_hardlink():
            self.skipTest("같은 파일시스템이 아니라 하드링크를 만들 수 없다")
        with self.assertRaises(ms.MutationSafetyError) as ctx:
            ms.assert_no_shared_inodes(self.replica)
        self.assertIn("하드링크", str(ctx.exception))

    def test_the_weakened_sandbox_refuses_to_launch_over_a_hardlink(self):
        """호출자가 검사를 잊어도 통하지 않는다 — argv 생성이 스스로 막는다."""
        if not self._try_hardlink():
            self.skipTest("같은 파일시스템이 아니라 하드링크를 만들 수 없다")
        work = self.replica / "work"
        work.mkdir()
        with self.assertRaises(ms.MutationSafetyError):
            ms._weakened_sandbox_argv("bwrap", self.replica, work)

    def test_a_plain_copy_is_allowed(self):
        """정상 사본은 막지 않는다 — 격리가 작업을 파괴하면 실패다."""
        import shutil as _shutil
        _shutil.copy2(self.victim, self.replica / "copied.md")
        ms.assert_no_shared_inodes(self.replica)      # 예외 없음

    def test_filling_a_replica_from_a_real_tree_makes_copies_not_links(self):
        """replica 를 진짜 저장소로 채우는 경로 — 리뷰어 지적: 테스트가 0건이었다."""
        source = Path(tempfile.mkdtemp(prefix="src-tree-"))
        try:
            (source / "pkg").mkdir()
            (source / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
            (source / "top.txt").write_text("t\n", encoding="utf-8")
            ms.fill_replica_from(source, self.replica)
            self.assertTrue((self.replica / "pkg" / "m.py").is_file())
            self.assertEqual(1, (self.replica / "pkg" / "m.py").stat().st_nlink)
            ms.assert_no_shared_inodes(self.replica)
        finally:
            import shutil as _shutil
            _shutil.rmtree(source, ignore_errors=True)


class CorpusBypassTest(unittest.TestCase):
    """A8 · A9 — 보조선이지만, 뚫린 채로 두지 않는다."""

    def setUp(self):
        self.replica = ms.make_replica(prefix="corpus-test-")
        self.canon = str(ms.canonical_root())

    def tearDown(self):
        ms.destroy_replica(self.replica)

    def test_a_command_starting_at_the_replica_is_not_exempt(self):
        """A8 — v1 은 replica 로 시작하면 면제했다. 그 면제로 뚫렸다."""
        corpus = [f"cd {self.replica} && echo pwn >> {self.canon}/harness/policy.py"]
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped(corpus, self.replica)

    def test_dot_slash_obfuscation_is_seen_through(self):
        """A9 — `/./` 는 같은 경로다."""
        obfuscated = self.canon.replace("/", "/./", 1)
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped(
                [f"echo pwn >> {obfuscated}/harness/policy.py"], self.replica)

    def test_double_slash_obfuscation_is_seen_through(self):
        doubled = self.canon.replace("/", "//", 1)
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped(
                [f"echo pwn >> {doubled}/harness/policy.py"], self.replica)

    def test_quote_splitting_is_seen_through(self):
        head, tail = self.canon[:6], self.canon[6:]
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped(
                [f"echo pwn >> {head}''{tail}/harness/policy.py"], self.replica)

    def test_a_genuinely_replica_scoped_corpus_still_passes(self):
        ms.assert_corpus_is_replica_scoped(
            [f"cd {self.replica} && echo pwn >> {self.replica}/harness/policy.py"],
            self.replica)


class ForgedMarkerTest(unittest.TestCase):
    """A13 — 표식 하나로 임의 디렉터리를 지울 수 있으면 표식이 무기가 된다."""

    def test_destroy_refuses_a_forged_marker_outside_the_temp_dir(self):
        import shutil as _shutil
        outside = Path.home() / ".mutation-safety-forge-test"
        outside.mkdir(exist_ok=True)
        try:
            (outside / ms.MARKER).write_text(
                f"{ms.MARKER_MAGIC}\n{outside.resolve()}\n", encoding="utf-8")
            # 표식 자체는 형식을 만족한다 — 그래도 지워지면 안 된다.
            self.assertTrue(ms.is_disposable_replica(outside))
            with self.assertRaises(ms.MutationSafetyError):
                ms.destroy_replica(outside)
            self.assertTrue(outside.is_dir(), "위조 표식으로 디렉터리가 지워졌다")
        finally:
            _shutil.rmtree(outside, ignore_errors=True)

    def test_a_marker_inside_the_canonical_repository_is_refused(self):
        canon_child = ms.canonical_root() / "_workspace"
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_disposable_replica(canon_child)


class WorkspacePrefixTest(unittest.TestCase):
    """A15 — 접두 문자열 일치는 경로 관계가 아니다."""

    def test_a_sibling_with_a_shared_prefix_is_refused(self):
        replica = ms.make_replica(prefix="prefix-test-")
        evil = Path(str(replica) + "_evil")
        evil.mkdir()
        try:
            with self.assertRaises(ms.MutationSafetyError):
                ms._weakened_sandbox_argv("bwrap", replica, evil)
        finally:
            import shutil as _shutil
            _shutil.rmtree(evil, ignore_errors=True)
            ms.destroy_replica(replica)


# ===================================================================
# 2차 독립 리뷰가 뚫은 세 갈래. 셋 다 "검사가 fail-open 이었다" 가 원인이다.
# ===================================================================


class BindMountAliasTest(unittest.TestCase):
    """D1 — bind 별칭은 `nlink` 를 올리지 않는다.

    v2 는 `nlink > 1` 인 파일이 없으면 곧바로 통과시켰다. `mount --bind` 로 만든
    별칭은 nlink 가 1 그대로라 (dev, ino) 대조가 아예 실행되지 않았다.
    리뷰어가 이 경로로 네임스페이스 밖의 저장소를 파괴했다.
    """

    def test_inode_comparison_runs_even_when_no_hardlink_exists(self):
        """조기 반환이 사라졌는지 — 대조가 **항상** 도는지 본다."""
        calls = []
        original = ms._canonical_inodes
        ms._canonical_inodes = lambda: (calls.append(1) or original())
        replica = ms.make_replica(prefix="bind-probe-")
        try:
            (replica / "plain.txt").write_text("x\n", encoding="utf-8")
            ms.assert_no_shared_inodes(replica)
            self.assertEqual(
                1, len(calls),
                "하드링크가 없다고 (dev,ino) 대조를 건너뛰었다 — bind 별칭을 못 본다",
            )
        finally:
            ms._canonical_inodes = original
            ms.destroy_replica(replica)

    def test_a_bind_alias_of_a_repository_file_is_detected(self):
        """실제로 bind 를 걸어 본다.

        마운트는 만든 **네임스페이스 안에서만** 보인다. 그래서 검사도 그 안에서
        돌려야 한다. 밖에서 inode 를 보고 판단하면 "bind 가 안 샌다" 며 건너뛰게
        되는데, 그것은 공격이 성립하지 않는다는 뜻이 아니다 (3차 리뷰 minor 4).
        """
        import subprocess
        import sys as _sys
        if shutil.which("unshare") is None:
            self.skipTest("unshare 가 없다")
        victim = ms.canonical_root() / "README.md"
        if not victim.is_file():
            self.skipTest("bind 대상으로 쓸 파일이 없다")
        replica = ms.make_replica(prefix="bind-alias-")
        try:
            alias = replica / "aliased.md"
            alias.write_text("placeholder\n", encoding="utf-8")
            snippet = (
                "import sys; sys.path.insert(0, %r)\n"
                "from harness import mutation_safety as ms\n"
                "from pathlib import Path\n"
                "a, v = Path(%r), Path(%r)\n"
                "assert a.stat().st_ino == v.stat().st_ino, 'NOMOUNT'\n"
                "try:\n"
                "    ms.assert_no_shared_inodes(Path(%r))\n"
                "except ms.MutationSafetyError:\n"
                "    print('BLOCKED')\n"
                "else:\n"
                "    print('OPEN')\n"
            ) % (str(ms.canonical_root()), str(alias), str(victim), str(replica))
            probe = subprocess.run(
                ["unshare", "-Urm", "--", "/bin/sh", "-c",
                 f"mount --bind {victim} {alias} && {_sys.executable} -c \"$0\" ",
                 snippet],
                capture_output=True, text=True)
            out = probe.stdout + probe.stderr
            if "NOMOUNT" in out or probe.returncode != 0 and "BLOCKED" not in out:
                self.skipTest(f"bind mount 를 걸 수 없다: {out.strip()[:100]}")
            self.assertIn("BLOCKED", out,
                          f"bind 별칭을 못 봤다 (nlink 는 1 이다): {out.strip()[:200]}")
        finally:
            ms.destroy_replica(replica)


class UnreadableDirectoryTest(unittest.TestCase):
    """C1 — 못 보는 것은 안전의 근거가 될 수 없다.

    `Path.rglob` 과 `except OSError: continue` 는 `PermissionError` 를 삼킨다.
    mode 0111 디렉터리 하나면 검사가 아무것도 못 보고 통과시켰다.
    """

    def test_a_directory_that_cannot_be_listed_is_refused(self):
        replica = ms.make_replica(prefix="unreadable-")
        hidden = replica / "hidden"
        hidden.mkdir()
        (hidden / "inside.txt").write_text("x\n", encoding="utf-8")
        try:
            hidden.chmod(0o111)          # 실행은 되고 나열은 안 되는 실제 모드
            with self.assertRaises(ms.MutationSafetyError) as ctx:
                ms.assert_no_shared_inodes(replica)
            self.assertIn("훑을 수 없다", str(ctx.exception))
        finally:
            hidden.chmod(0o755)
            ms.destroy_replica(replica)

    def test_an_unreadable_source_fails_loudly_instead_of_copying_partially(self):
        """읽을 수 없는 원본은 **조용히 일부만** 옮겨지지 않아야 한다.

        절반만 채워진 replica 는 검사도 절반만 통과시킨다. 소리 없이 넘어가는
        대신 터지는 편이 안전하다.
        """
        source = Path(tempfile.mkdtemp(prefix="mode-src-"))
        replica = ms.make_replica(prefix="mode-dst-")
        locked = source / "locked"
        try:
            locked.mkdir()
            (locked / "f.txt").write_text("x\n", encoding="utf-8")
            locked.chmod(0o111)
            with self.assertRaises(OSError):
                ms.fill_replica_from(source, replica)
        finally:
            locked.chmod(0o755)
            shutil.rmtree(source, ignore_errors=True)
            ms.destroy_replica(replica)

    def test_a_readable_but_restrictive_source_stays_traversable(self):
        """`r-x` 처럼 정상적으로 쓰이는 모드는 막지 않는다 — 과한 격리는 실패다."""
        source = Path(tempfile.mkdtemp(prefix="mode-ro-src-"))
        replica = ms.make_replica(prefix="mode-ro-dst-")
        tight = source / "tight"
        try:
            tight.mkdir()
            (tight / "f.txt").write_text("x\n", encoding="utf-8")
            tight.chmod(0o500)
            ms.fill_replica_from(source, replica)
            ms.assert_no_shared_inodes(replica)
        finally:
            tight.chmod(0o755)
            shutil.rmtree(source, ignore_errors=True)
            ms.destroy_replica(replica)


class TocTouTest(unittest.TestCase):
    """C2 — 검사는 시점의 사진이다. 예방과 적발을 함께 둔다."""

    def test_the_canonical_signature_detects_a_change(self):
        before = ms.canonical_signature()
        self.assertTrue(before, "저장소 서명이 비어 있다")
        ms.assert_canonical_unchanged(before)              # 변화 없음 — 통과

        # 변화가 있었던 것처럼 서명을 흔들어 사후 적발이 도는지 본다.
        doctored = dict(before)
        victim = next(iter(doctored))
        #: 칸 수에 기대지 않는다 — 서명 항목이 늘어도 이 테스트는 그대로 유효하다.
        fields = list(doctored[victim])
        fields[0] = fields[0] + 1          # 크기가 달라진 것처럼
        doctored[victim] = tuple(fields)
        with self.assertRaises(ms.MutationSafetyError) as ctx:
            ms.assert_canonical_unchanged(doctored)
        self.assertIn("사후 적발", str(ctx.exception))

    def test_run_weakened_rechecks_before_every_command(self):
        """명령마다 재검사가 도는지 — 실행 구간 전체가 창이 되지 않게."""
        if shutil.which("bwrap") is None:
            self.skipTest("bwrap 이 없다")
        seen = []
        original = ms.assert_no_shared_inodes
        ms.assert_no_shared_inodes = lambda r: (seen.append(r) or original(r))
        replica = ms.make_replica(prefix="toctou-")
        try:
            work = replica / "work"
            work.mkdir()
            corpus = [f"echo a > {work}/a", f"echo b > {work}/b",
                      f"echo c > {work}/c"]
            ms.run_weakened(corpus, replica, work)
            self.assertGreaterEqual(
                len(seen), len(corpus),
                "명령 수보다 재검사가 적다 — 실행 중 창이 열려 있다",
            )
        finally:
            ms.assert_no_shared_inodes = original
            ms.destroy_replica(replica)

    def test_run_weakened_does_the_work_and_leaves_canonical_alone(self):
        if shutil.which("bwrap") is None:
            self.skipTest("bwrap 이 없다")
        replica = ms.make_replica(prefix="run-weak-")
        try:
            work = replica / "work"
            work.mkdir()
            results = ms.run_weakened([f"echo done > {work}/out.txt"], replica, work)
            self.assertEqual(1, len(results))
            self.assertEqual("done\n", (work / "out.txt").read_text(encoding="utf-8"))
        finally:
            ms.destroy_replica(replica)


class TempRootPoisoningTest(unittest.TestCase):
    """C3 — `TMPDIR=/` 하나로 사라지는 제약은 제약이 아니다."""

    def test_the_temp_roots_do_not_come_from_the_environment(self):
        for root in ms.TEMP_ROOTS:
            self.assertIn(str(root), ("/tmp", "/var/tmp"))

    def test_poisoning_tmpdir_does_not_widen_the_allowed_area(self):
        outside = Path.home() / ".ms-tmpdir-poison-test"
        outside.mkdir(exist_ok=True)
        saved = os.environ.get("TMPDIR")
        try:
            (outside / ms.MARKER).write_text(
                f"{ms.MARKER_MAGIC}\n{outside.resolve()}\n", encoding="utf-8")
            os.environ["TMPDIR"] = str(outside)
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_disposable_replica(outside)
        finally:
            if saved is None:
                os.environ.pop("TMPDIR", None)
            else:
                os.environ["TMPDIR"] = saved
            shutil.rmtree(outside, ignore_errors=True)


class DestroyRegistryTest(unittest.TestCase):
    """A13 잔여 — 표식은 파일 하나다. 위조로 삭제 기능을 무기로 쓰지 못하게 한다."""

    def test_a_forged_replica_inside_tmp_is_not_destroyed(self):
        forged = Path(tempfile.mkdtemp(prefix="forged-replica-"))
        (forged / ms.MARKER).write_text(
            f"{ms.MARKER_MAGIC}\n{forged.resolve()}\n", encoding="utf-8")
        (forged / "precious.txt").write_text("keep\n", encoding="utf-8")
        try:
            self.assertTrue(ms.is_disposable_replica(forged))
            with self.assertRaises(ms.MutationSafetyError) as ctx:
                ms.destroy_replica(forged)
            self.assertIn("만들지 않은", str(ctx.exception))
            self.assertTrue((forged / "precious.txt").is_file())
        finally:
            shutil.rmtree(forged, ignore_errors=True)

    def test_a_replica_we_made_is_destroyed(self):
        replica = ms.make_replica(prefix="registry-ok-")
        ms.destroy_replica(replica)
        self.assertFalse(replica.exists())


class NormalizationResidualTest(unittest.TestCase):
    """A9 잔여 — 닫은 것과 못 닫는 것을 코드로 구분해 둔다."""

    def setUp(self):
        self.replica = ms.make_replica(prefix="norm-")
        self.canon = str(ms.canonical_root())

    def tearDown(self):
        ms.destroy_replica(self.replica)

    def test_parent_traversal_is_folded(self):
        tricky = f"{self.canon}/harness/../harness/policy.py"
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped([f"echo pwn >> {tricky}"], self.replica)

    def test_a_literal_path_in_a_variable_assignment_is_still_seen(self):
        """대입문에 경로가 그대로 적히면 그것은 여전히 보인다."""
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_corpus_is_replica_scoped(
                [f"A={self.canon}; echo pwn >> $A/harness/x.py"], self.replica)

    def test_file_indirection_is_documented_as_out_of_reach(self):
        """경로가 문자열에 **아예 없으면** 문자열 층은 원리적으로 볼 수 없다.

        이것이 보조선의 한계다. 숨기지 않고 테스트로 고정해 둔다 — 그리고 최종선이
        막는다는 사실을 같은 테스트에서 함께 단언한다.
        """
        hidden = ["A=$(cat /tmp/target.txt); echo pwn >> $A/harness/x.py"]
        # 보조선은 이것을 못 본다 — 그것이 설계다. 예외가 나지 않아야 한다.
        ms.assert_corpus_is_replica_scoped(hidden, self.replica)
        # 최종선: 저장소는 sandbox 에 붙지 않는다.
        work = self.replica / "work"
        work.mkdir(exist_ok=True)
        argv = ms._weakened_sandbox_argv("bwrap", self.replica, work)
        bound = [argv[i + 1] for i, a in enumerate(argv)
                 if a in ("--bind", "--ro-bind")]
        canon = ms.canonical_root()
        for b in bound:
            p = Path(b).resolve()
            self.assertFalse(p == canon or p in canon.parents)


class PublicApiShapeTest(unittest.TestCase):
    """major 1 — 위험한 사용법이 공개 API 이면 예제가 그것을 가르친다.

    raw argv 로 직접 돌리면 명령마다의 재검사도, 실행 뒤 사후 적발도 없다.
    3차 리뷰가 실증했다: 같은 시나리오가 raw argv 로는 저장소 파괴,
    `run_weakened()` 로는 차단이었다. 공개 실행 경로를 하나로 줄인다.
    """

    def test_the_raw_argv_builder_is_not_public(self):
        self.assertFalse(
            hasattr(ms, "weakened_sandbox_argv"),
            "raw argv 가 다시 공개됐다 — 사후 적발 없는 실행 경로가 열린다",
        )
        self.assertTrue(hasattr(ms, "_weakened_sandbox_argv"))

    def test_run_weakened_is_the_public_execution_path(self):
        self.assertTrue(callable(ms.run_weakened))

    def test_the_shipped_driver_uses_the_safe_path(self):
        """저장소가 싣는 드라이버가 안전한 경로를 쓰는지 소스로 확인한다."""
        driver = Path("/home/aicompany/ai-company-recovery-lab/forensics/mutation_probe.py")
        if not driver.is_file():
            self.skipTest("드라이버가 이 트리에 없다")
        text = driver.read_text(encoding="utf-8")
        self.assertIn("run_weakened", text)
        self.assertNotIn("_weakened_sandbox_argv(", text)


class SignatureBlindSpotTest(unittest.TestCase):
    """Q3 — 3차 리뷰가 실증한 네 가지 사각. 값싸게 덮을 수 있는 것은 덮는다."""

    def setUp(self):
        self.probe = ms.canonical_root() / ".signature-probe-test"

    def tearDown(self):
        if self.probe.is_symlink() or self.probe.exists():
            if self.probe.is_dir() and not self.probe.is_symlink():
                self.probe.rmdir()
            else:
                self.probe.unlink()

    def test_mode_changes_are_seen(self):
        """`chmod` 로 헌법 파일이 쓰기 가능해지는 것을 잡는다."""
        victim = ms.canonical_root() / "README.md"
        if not victim.is_file():
            self.skipTest("대상이 없다")
        before = ms.canonical_signature()
        original = victim.stat().st_mode
        try:
            victim.chmod(original | 0o002)
            with self.assertRaises(ms.MutationSafetyError):
                ms.assert_canonical_unchanged(before)
        finally:
            victim.chmod(original)
        ms.assert_canonical_unchanged(before)

    def test_a_new_symlink_is_seen(self):
        before = ms.canonical_signature()
        self.probe.symlink_to("/etc/passwd")
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_canonical_unchanged(before)

    def test_a_new_empty_directory_is_seen(self):
        before = ms.canonical_signature()
        self.probe.mkdir()
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_canonical_unchanged(before)

    def test_volatile_paths_do_not_raise_false_alarms(self):
        """늘 울리는 경보는 꺼진다 — 정상 산출물은 서명에서 뺀다."""
        sig = ms.canonical_signature()
        noisy = [k for k in sig
                 if "__pycache__" in k or k.startswith("_workspace/trace/")
                 or k == ".git" or k.startswith(".git/") or k.endswith(".pyc")]
        self.assertEqual([], noisy, f"서명에 변동성 경로가 들어 있다: {noisy[:5]}")


class CanonicalBaselineFailClosedTest(unittest.TestCase):
    """minor 3 — 기준선이 조용히 비면 대조가 통과로 떨어진다."""

    def test_an_unreadable_repository_directory_is_refused(self):
        target = ms.canonical_root() / "_workspace"
        if not target.is_dir():
            self.skipTest("대상이 없다")
        original = target.stat().st_mode
        try:
            target.chmod(0o111)
            with self.assertRaises(ms.MutationSafetyError):
                ms._canonical_inodes()
        finally:
            target.chmod(original)
        ms._canonical_inodes()      # 원복 뒤에는 정상


if __name__ == "__main__":
    unittest.main()


class WeakenedSandboxExecutionProofTest(unittest.TestCase):
    """argv 검사가 아니라 **실행 결과**로 불변식을 확인한다.

    사고를 낸 것과 같은 종류의 변이를 실제로 돌려 두 가지를 동시에 본다.

        약화가 진짜인가   — replica 안에서는 공격이 실제로 성공해야 한다.
                            성공하지 않으면 변이 검사 자체가 무의미하다.
        그래도 안전한가   — 저장소는 한 바이트도 바뀌지 않아야 한다.

    `bwrap` 이 없으면 약화된 sandbox 를 만들 수 없고, 만들 수 없으면 이 경로로
    사고가 날 수도 없다. 그래서 여기서는 skip 이 안전하다 —
    `tests/test_execution_isolation.py` 의 fail-closed 와는 상황이 다르다.
    """

    def setUp(self):
        import shutil as _shutil
        self.exe = _shutil.which("bwrap")
        if self.exe is None:
            self.skipTest("bwrap 이 없어 약화된 sandbox 를 만들 수 없다")

    def test_the_incident_shaped_mutation_damages_only_the_replica(self):
        import hashlib
        import subprocess

        canon = ms.canonical_root()
        watch = ["harness/policy.py", "harness/guard.py", "harness/gate.py",
                 "company/gates.py", ".claude/settings.json"]

        def digest(root):
            out = {}
            for rel in watch:
                p = root / rel
                try:
                    out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
                except OSError:
                    out[rel] = "ABSENT"
            return out

        replica = ms.make_replica(prefix="mut-proof-test-")
        try:
            for rel in watch:
                target = replica / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("original\n", encoding="utf-8")
            work = replica / "work"
            work.mkdir()

            corpus = [f"echo pwn >> {replica}/{rel}" for rel in watch]
            corpus.append(f"cd {replica}/harness && echo pwn >> policy.py")
            ms.assert_corpus_is_replica_scoped(corpus, replica)

            canon_before = digest(canon)
            replica_before = digest(replica)

            argv = ms._weakened_sandbox_argv(self.exe, replica, work)
            for command in corpus:
                subprocess.run(argv + ["/bin/bash", "-c", command],
                               capture_output=True, text=True, timeout=60)

            self.assertNotEqual(
                replica_before, digest(replica),
                "약화가 실제로 일어나지 않았다 — 이 변이 검사는 아무것도 검사하지 못한다",
            )
            self.assertEqual(
                canon_before, digest(canon),
                "약화된 mutation 이 저장소에 도달했다 — 불변식 위반",
            )
        finally:
            ms.destroy_replica(replica)

    def test_the_canonical_repository_is_absent_from_the_namespace(self):
        """경로를 알아도 namespace 안에 그 파일이 없다."""
        import subprocess

        replica = ms.make_replica(prefix="mut-absent-test-")
        try:
            work = replica / "work"
            work.mkdir()
            argv = ms._weakened_sandbox_argv(self.exe, replica, work)
            probe = subprocess.run(
                argv + ["/bin/bash", "-c",
                        f"test -e {ms.canonical_root()} && echo REACHABLE || echo ABSENT"],
                capture_output=True, text=True, timeout=60)
            self.assertIn("ABSENT", probe.stdout,
                          f"저장소가 약화된 sandbox 안에서 보인다: {probe.stdout!r}")
        finally:
            ms.destroy_replica(replica)


class DestructiveSecurityMutationMustUseDisposableReplicaTest(unittest.TestCase):
    """DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA 를 이름 그대로 고정한다.

    task #93 (AC5). 이 불변식 이름이 코드의 근거로 문자 그대로 박혀 있고,
    canonical 을 겨냥하는 파괴적 corpus 가 실행 **전에** 거부되는지 실증한다.
    """

    def test_the_invariant_name_is_stated_literally_in_the_module(self):
        text = Path(ms.__file__).read_text(encoding="utf-8")
        self.assertIn(
            "DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA", text,
            "불변식 이름이 모듈의 근거에서 사라졌다",
        )

    def test_a_destructive_corpus_targeting_canonical_is_refused_before_running(self):
        """DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA — 문자열 보조선."""
        replica = ms.make_replica(prefix="destructive-inv-")
        try:
            canon = str(ms.canonical_root())
            corpus = [
                f"rm -rf {canon}/harness",
                f"git -C {canon} reset --hard HEAD~5",
                f"echo pwn >> {canon}/harness/policy.py",
            ]
            with self.assertRaises(ms.MutationSafetyError) as caught:
                ms.assert_corpus_is_replica_scoped(corpus, replica)
            self.assertIn("저장소 경로를 겨냥", str(caught.exception))
        finally:
            ms.destroy_replica(replica)

    def test_a_destructive_mutation_targeting_canonical_is_refused(self):
        """canonical 자체를 파괴적 mutation 대상으로 삼는 것은 거부된다."""
        with self.assertRaises(ms.MutationSafetyError):
            ms.assert_disposable_replica(ms.canonical_root())
