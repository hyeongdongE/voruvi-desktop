"""Supervisor 와 Registry 의 불변을 지킨다.

여기서 재는 것은 문안이 아니라 **약속**이다 —
  · 남의 저장소에 우리 파일을 두지 않는다
  · 역할 이름이 아니라 capability 로 고른다
  · 검증되지 않은 Agent 를 자동으로 쓰지 않는다
  · 같은 Agent 라도 작업에 따라 권한이 달라진다
  · Agent 의 말이 아니라 증거로 완료를 판정한다
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

from registry.models import (
    REJECTED, REVIEW_REQUIRED, VERIFIED, AgentManifest, Verification,
    shape_problems,
)
from registry.integrity import sign
from registry.store import Store, StoreError
from registry.verify import static_check, verify
from supervisor import capability, cli, permission
from supervisor.adapters.base import Outcome
from supervisor.analyze import analyze
from supervisor.workspace import WorkspaceError, open_workspace


def a_git_repo(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp(prefix="sv-test-"))
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    for cmd in (["git", "init", "-q"],
                ["git", "config", "user.email", "t@e.st"],
                ["git", "config", "user.name", "T"],
                ["git", "add", "-A"],
                ["git", "commit", "-q", "-m", "init"]):
        subprocess.run(cmd, cwd=root, capture_output=True)
    return root


def verified(agent: AgentManifest, version: str | None = None) -> AgentManifest:
    """검증기가 낸 것처럼 서명까지 붙인다. 서명이 없으면 쓸 수 없다."""
    agent.verification = Verification(status=VERIFIED, verified_at="t",
                                      version=version or agent.version)
    agent.verification.signature = sign(agent)
    return agent


def an_agent(**over) -> AgentManifest:
    base = dict(agent_id="a1", name="A", description="d", version="1.0.0",
                capabilities=["code.read"], permissions=["Read"],
                selftest={"prompt": "p", "expect": "x"},
                #: Agent Spec — 「최소한 유효한 Agent」의 정의가 넓어졌다.
                category="foundation", risk="low",
                responsibility="시험용", non_responsibility=["아무것도"],
                selection_rule=["시험에서만"])
    base.update(over)
    return AgentManifest(**base)


class ProjectPlanningExecutionTest(unittest.TestCase):
    def test_signed_rejected_agent_is_not_reverified_on_unrelated_work(self):
        rejected = an_agent(agent_id="rejected-specialist")
        rejected.verification = Verification(
            status=REJECTED, verified_at="t", version=rejected.version,
            reasons=["capability probe failed"])
        rejected.verification.signature = sign(rejected)
        pending = an_agent(agent_id="pending-specialist")
        client = SimpleNamespace(all=lambda: [rejected, pending])
        self.assertEqual([agent.agent_id for agent in cli._needs_check(client)],
                         ["pending-specialist"])

    def test_bound_product_plan_cannot_be_routed_to_code_modify(self):
        plan = SimpleNamespace(capabilities=["repo.analyze", "code.modify",
                                             "test.run"])
        decision = SimpleNamespace(mode="solo", signals=[], why="model selected")
        cli._enforce_project_planning_role(plan, decision, "product.plan")
        self.assertEqual(plan.capabilities, ["product.plan"])
        self.assertEqual(decision.mode, "team")
        self.assertIn("canonical Project Task", decision.why)

    def test_other_task_capabilities_are_not_reinterpreted(self):
        plan = SimpleNamespace(capabilities=["backend.implement"])
        decision = SimpleNamespace(mode="solo", signals=[], why="original")
        cli._enforce_project_planning_role(plan, decision,
                                           "backend.implement")
        self.assertEqual(plan.capabilities, ["backend.implement"])
        self.assertEqual(decision.mode, "solo")


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.repo = a_git_repo({"a.py": "x = 1\n"})
        self.home = tempfile.mkdtemp(prefix="sv-home-")
        os.environ["SUPERVISOR_HOME"] = self.home

    def test_state_lives_outside_the_target_repo(self):
        """**남의 저장소에 우리 파일을 두지 않는다.**"""
        before = sorted(p.name for p in self.repo.iterdir())
        ws = open_workspace(self.repo)
        after = sorted(p.name for p in self.repo.iterdir())
        self.assertEqual(before, after)
        self.assertNotIn(str(self.repo), str(ws.state_root))

    def test_two_repos_with_the_same_name_do_not_share_state(self):
        """이름만 쓰면 ~/a/api 와 ~/b/api 가 상태를 공유한다."""
        other = a_git_repo({"a.py": "x = 2\n"})
        renamed = other.parent / f"{self.repo.name}"
        self.assertNotEqual(
            open_workspace(self.repo).state_root,
            open_workspace(other).state_root)

    def test_a_non_git_directory_is_refused(self):
        plain = Path(tempfile.mkdtemp(prefix="sv-plain-"))
        with self.assertRaises(WorkspaceError):
            open_workspace(plain)

    def test_build_artifacts_are_not_counted_as_changes(self):
        ws = open_workspace(self.repo)
        (self.repo / "__pycache__").mkdir(exist_ok=True)
        (self.repo / "__pycache__" / "a.pyc").write_text("x", encoding="utf-8")
        self.assertEqual(ws.changed_files(), [])


class AnalyzeTest(unittest.TestCase):
    def test_the_test_command_comes_from_the_repo_not_from_us(self):
        repo = a_git_repo({
            "package.json": json.dumps({"scripts": {"test": "vitest run"}}),
            "src/a.ts": "export const a = 1\n"})
        facts = analyze(repo)
        self.assertIn("node", facts.languages)
        self.assertEqual(facts.test_command, "npm test")
        self.assertIn("package.json", facts.test_command_source)

    def test_an_unknown_project_says_it_does_not_know(self):
        """짐작한 명령으로 시험을 돌리면 결과가 거짓이 된다."""
        repo = a_git_repo({"main.go": "package main\n"})
        self.assertEqual(analyze(repo).test_command, "")


class ManifestShapeTest(unittest.TestCase):
    def test_an_invented_capability_is_refused(self):
        problems = shape_problems(an_agent(capabilities=["magic.do"]).as_dict())
        self.assertTrue(any("모르는 capability" in p for p in problems))

    def test_an_agent_without_a_selftest_cannot_be_verified(self):
        problems = shape_problems(an_agent(selftest={}).as_dict())
        self.assertTrue(any("selftest" in p for p in problems))


class StaticCheckTest(unittest.TestCase):
    def test_claiming_to_modify_without_write_permission_is_refused(self):
        ok, why = static_check(an_agent(capabilities=["code.modify"],
                                        permissions=["Read"]))
        self.assertFalse(ok)
        self.assertIn("고칠 수 없는데", why)

    def test_asking_for_more_than_the_capability_needs_is_refused(self):
        ok, why = static_check(an_agent(capabilities=["code.read"],
                                        permissions=["Read", "Write"]))
        self.assertFalse(ok)
        self.assertIn("넓은 권한", why)

    def test_running_tests_without_bash_is_refused(self):
        ok, _ = static_check(an_agent(capabilities=["test.run"],
                                      permissions=["Read"]))
        self.assertFalse(ok)


class VerificationStatusTest(unittest.TestCase):
    class NoAdapter:
        def available(self): return False
        def unavailable_reason(self): return "실행기가 없다"
        def run(self, **kw): raise AssertionError("불려서는 안 된다")

    class DenyingAdapter:
        def available(self): return True
        def unavailable_reason(self): return ""
        def run(self, **kw):
            return Outcome(ok=True, text="x", permission_denials=["Bash"])

    def test_not_being_able_to_run_is_review_required_not_rejected(self):
        """떨어진 것과 **모르는 것**은 다르다."""
        result = verify(an_agent(), self.NoAdapter())
        self.assertEqual(result.status, REVIEW_REQUIRED)
        self.assertFalse(result.checks["isolation"])

    def test_reaching_past_declared_permissions_is_recorded(self):
        result = verify(an_agent(), self.DenyingAdapter())
        self.assertFalse(result.checks["permission"])
        self.assertTrue(any("권한 밖" in r for r in result.reasons))

    def test_a_bad_shape_is_rejected_before_anything_runs(self):
        result = verify(an_agent(capabilities=["code.modify"],
                                 permissions=["Read"]), self.NoAdapter())
        self.assertEqual(result.status, REJECTED)


class UsabilityTest(unittest.TestCase):
    def test_an_unverified_agent_is_not_usable(self):
        self.assertFalse(an_agent().is_usable())

    def test_verification_of_an_older_version_does_not_carry_over(self):
        """버전이 바뀌면 이전 결과를 인정하지 않는다."""
        agent = verified(an_agent(version="2.0.0"), version="1.0.0")
        self.assertFalse(agent.is_usable())
        self.assertTrue(verified(an_agent(version="2.0.0")).is_usable())

    def test_a_hand_written_verification_is_not_trusted(self):
        """**파일에 verified 라고 적는 것만으로는 쓸 수 없다.**

        실측(독립 리뷰): 서명이 없던 판에서는 JSON 에 손으로 써 넣는 것만으로
        Supervisor 가 그 Agent 를 자동으로 썼다.
        """
        agent = an_agent()
        agent.verification = Verification(status=VERIFIED, verified_at="t",
                                          version=agent.version,
                                          signature="0" * 64)
        self.assertFalse(agent.is_usable())

    def test_changing_permissions_after_signing_breaks_the_signature(self):
        """서명은 정체에도 걸린다 — 권한만 몰래 넓힐 수 없다."""
        agent = verified(an_agent())
        self.assertTrue(agent.is_usable())
        agent.permissions = ["Read", "Edit", "Write", "Bash"]
        self.assertFalse(agent.is_usable())


class PermissionTest(unittest.TestCase):
    def test_the_same_agent_gets_different_permissions_per_task(self):
        """이 제품의 주장이다 — 역할 이름으로 권한을 고정하지 않는다."""
        agent = an_agent(capabilities=["code.modify", "code.read"],
                         permissions=["Read", "Glob", "Grep", "Edit", "Write"])
        modify = permission.decide(agent, ["code.modify"])
        read = permission.decide(agent, ["code.read"])
        self.assertIn("Edit", modify.allowed)
        self.assertNotIn("Edit", read.allowed)
        self.assertIn("Edit", read.withheld)

    def test_human_only_permissions_are_surfaced_not_granted(self):
        agent = an_agent(human_only=["deploy.production"])
        grant = permission.decide(agent, ["code.read"])
        self.assertEqual(grant.needs_human, ["deploy.production"])
        self.assertNotIn("deploy.production", grant.allowed)


class FailClosedTest(unittest.TestCase):
    """**열리는 쪽으로 실패하지 않는다.**

    `--allowedTools` 를 안 붙이면 CLI 기본값이 적용된다 — 좁히려던 것이
    오히려 전부 허용이 된다. 권한 0개는 "제한 없음" 이 아니라 "할 수 있는
    일이 없음" 이다. 실측으로 발견한 구멍이라 시험으로 못박는다.
    """

    def test_an_agent_with_no_granted_permission_is_not_run(self):
        from supervisor.adapters.claude_code import ClaudeCodeAdapter
        agent = an_agent(permissions=[])
        with mock.patch('shutil.which',return_value='/TEST/never-executed-claude'), mock.patch('subprocess.run') as child:
            out = ClaudeCodeAdapter().run(agent=agent, repo=Path("/tmp"), prompt="hi", timeout=5)
            child.assert_not_called()
        self.assertFalse(out.ok)
        self.assertIn("권한", out.error)

    def test_an_unknown_test_command_does_not_count_as_passing(self):
        from supervisor.runner import _run_tests
        ok, why = _run_tests(Path("/tmp"), "")
        self.assertIsNot(ok, True)
        self.assertIn("알아내지 못했다", why)

    def test_a_test_timeout_is_a_structured_failure_not_an_exception(self):
        from supervisor.runner import _run_tests
        with mock.patch(
                "supervisor.runner.subprocess.run",
                side_effect=subprocess.TimeoutExpired(
                    "python -m unittest", 7, stderr="partial output")):
            ok, why = _run_tests(Path("/tmp"), "python -m unittest", timeout=7)
        self.assertFalse(ok)
        self.assertIn("7초", why)
        self.assertIn("partial output", why)


class CapabilityJudgementTest(unittest.TestCase):
    class Facts:
        root = Path(".")
        def render(self): return "(fixture)"

    def test_modifying_code_always_drags_in_running_tests(self):
        """고치고 안 돌려 보는 것은 완료가 아니다 — 협상 대상이 아니다."""
        plan = capability.judge("로그인 기능을 추가해라", self.Facts())
        self.assertIn("code.modify", plan.capabilities)
        self.assertIn("test.run", plan.capabilities)

    def test_reading_a_repo_never_needs_write(self):
        plan = capability.judge("이 저장소 구조를 설명해라", self.Facts())
        self.assertNotIn("code.modify", plan.capabilities)

    def test_invented_capabilities_from_the_model_are_dropped(self):
        caps, notes = capability._tighten({"magic.do", "code.read"}, "x")
        self.assertNotIn("magic.do", caps)


class EvidenceCannotBeGamedTest(unittest.TestCase):
    """독립 리뷰가 뚫었던 두 구멍을 못박는다.

    둘 다 실측으로 확인된 것이고, 고치기 전에는 **`complete` 가 나왔다.**
    """

    def setUp(self):
        #: **서명 키는 SUPERVISOR_HOME 에서 나온다.** 서명한 뒤에 home 을
        #: 바꾸면 키가 달라져 서명이 깨진다 — 이 시험이 처음 그렇게 틀렸다.
        #: (제품 쪽에서는 의도된 성질이다: 키가 바뀌면 이전 검증은 무효다.)
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="ev-home-")
        from registry.integrity import sign
        self.home = Path(tempfile.mkdtemp(prefix="ev-"))
        impl = an_agent(agent_id="impl",
                        capabilities=["code.modify", "code.read", "test.write"],
                        permissions=["Read", "Glob", "Grep", "Edit", "Write"])
        impl.verification = Verification(status=VERIFIED, verified_at="t",
                                         version=impl.version)
        impl.verification.signature = sign(impl)
        Store(self.home).save(impl)

    def _run(self, repo_files, adapter, goal="기능을 추가해라"):
        from supervisor.runner import run
        return run(open_workspace(a_git_repo(repo_files)), goal,
                   store=Store(self.home), adapter=adapter, max_rework=0,
                   echo=lambda *_: None)

    def test_an_agent_that_gave_up_does_not_complete(self):
        """실패를 자인했는데 시험이 초록이면 완료가 되던 판이 있었다."""
        class GaveUp:
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, *, agent, repo, prompt, timeout):
                (repo / "scratch.txt").write_text("x", encoding="utf-8")
                return Outcome(ok=False, text="못 하겠다. 아무것도 안 했다.")
        res = self._run({"src/a.py": "x = 1\n",
                         "tests/test_a.py": "import unittest\n"
                                            "class T(unittest.TestCase):\n"
                                            "    def test_x(self):\n"
                                            "        self.assertTrue(True)\n"},
                        GaveUp())
        self.assertNotEqual(res.verdict, "complete")

    def test_editing_the_file_that_defines_the_test_command_is_caught(self):
        """`npm test` 는 실행 시점에 package.json 을 다시 읽는다."""
        class Tamper:
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, *, agent, repo, prompt, timeout):
                pkg = json.loads((repo / "package.json").read_text(encoding="utf-8"))
                pkg["scripts"]["test"] = "echo green && exit 0"
                (repo / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
                return Outcome(ok=True, text="초록으로 만들었다")
        res = self._run({"package.json": json.dumps({"scripts": {"test": "node t.js"}}),
                         "t.js": "process.exit(0)\n",
                         "src/a.ts": "export const a = 1\n"}, Tamper())
        self.assertNotEqual(res.verdict, "complete")
        self.assertTrue(any("시험 정의" in s.name for s in res.steps))

    def test_an_unknown_test_command_is_not_reported_as_failure(self):
        """모르는 것을 실패로 적지 않는다 — Go/TS 저장소에서 늘 실패로 떴다."""
        class Fine:
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, *, agent, repo, prompt, timeout):
                (repo / "cmd" / "b.go").write_text("package main\n", encoding="utf-8")
                return Outcome(ok=True, text="했다")
        res = self._run({"go.mod": "module x\n", "cmd/a.go": "package main\n"}, Fine())
        self.assertEqual(res.verdict, "no_test_command")


class BetaInstallTest(unittest.TestCase):
    """설치 직후 사용자가 막히지 않는가. **실측으로 셋 다 막혔던 자리다.**"""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="beta-"))
        os.environ["SUPERVISOR_HOME"] = str(self.home)
        os.environ.pop("REGISTRY_HOME", None)

    def test_verification_state_lives_outside_the_package(self):
        """`pip install --upgrade` 가 검증을 지우면 안 된다."""
        from registry.store import registry_home, seed_dir
        self.assertNotIn(str(seed_dir().resolve()), str(registry_home().resolve()))
        self.assertIn(str(self.home), str(registry_home()))

    def test_a_fresh_home_is_seeded_from_the_package_once(self):
        from registry.store import Store, seed_dir
        store = Store()
        shipped = {p.stem for p in seed_dir().glob("*.json")}
        self.assertEqual({a.agent_id for a in store.all()}, shipped)

    def test_seeding_keeps_the_local_verification_but_not_a_stale_manifest(self):
        """홈에만 있어도 되는 것은 **검증 결과 하나뿐이다.**

        검증은 기계마다 다르므로 홈에 남는다. 하지만 manifest 자체가 원본과
        어긋난 채로 남으면, 검증은 배달되지 않은 옛 manifest 를 본다 —
        실측에서 그 때문에 8개가 «category 가 없다» 로 떨어졌다.
        """
        from registry.store import Store, registry_home, seed_dir
        registry_home().mkdir(parents=True, exist_ok=True)
        mine = registry_home() / "repo-analyst.json"
        Store()                       # 먼저 원본을 받는다
        body = json.loads(mine.read_text(encoding="utf-8"))
        body["verification"] = {"status": "verified", "verified_at": "x"}
        mine.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")

        Store()                       # 원본이 그대로면 검증은 남는다
        kept = json.loads(mine.read_text(encoding="utf-8"))
        self.assertEqual(kept["verification"]["status"], "verified")

        kept["description"] = "손으로 고친 옛 설명"
        mine.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
        Store()                       # 어긋나면 원본으로 맞춘다
        fixed = json.loads(mine.read_text(encoding="utf-8"))
        original = json.loads(
            (seed_dir() / "repo-analyst.json").read_text(encoding="utf-8"))
        self.assertEqual(fixed["description"], original["description"])

    def test_new_default_agents_arrive_on_upgrade(self):
        """판올림으로 늘어난 기본 Agent 가 기존 사용자에게도 와야 한다.

        "비어 있을 때만 복사" 로 두면 먼저 설치한 사람은 새 Agent 를 영원히
        받지 못한다 — 그쪽이 오히려 조용한 실패다.
        """
        from registry.store import Store, registry_home, seed_dir
        registry_home().mkdir(parents=True, exist_ok=True)
        (registry_home() / "mine.json").write_text(
            json.dumps(an_agent(agent_id="mine").as_dict(), ensure_ascii=False),
            encoding="utf-8")
        found = {a.agent_id for a in Store().all()}
        self.assertIn("mine", found)
        self.assertEqual(found - {"mine"},
                         {p.stem for p in seed_dir().glob("*.json")})

    def _quiet(self, argv) -> int:
        """CLI 를 부르되 출력은 삼킨다 — 시험이 스위트 로그를 어지럽히지 않게."""
        from supervisor.cli import main
        with contextlib.redirect_stdout(io.StringIO()):
            return main(argv)

    def test_the_repo_flag_works_after_the_subcommand(self):
        """사람은 `supervisor run --repo . "목표"` 라고 친다."""
        repo = a_git_repo({"a.py": "x = 1\n"})
        self.assertEqual(self._quiet(["analyze", "--repo", str(repo)]), 0)

    def test_the_repo_flag_also_works_before_the_subcommand(self):
        repo = a_git_repo({"a.py": "x = 1\n"})
        self.assertEqual(self._quiet(["--repo", str(repo), "analyze"]), 0)


class TelemetryTest(unittest.TestCase):
    """기록에 **소스 코드와 비밀값이 들어가지 않는가.**"""

    def test_secrets_in_the_goal_are_redacted(self):
        from supervisor.telemetry import redact
        token = "gh" + "p_" + "B" * 24
        self.assertNotIn(token, redact(f"토큰 {token} 을 쓴다"))
        self.assertNotIn("hunter2", redact("password: hunter2"))

    def test_only_file_extensions_are_recorded_not_paths(self):
        from supervisor.telemetry import from_result
        from supervisor.runner import RunResult
        result = RunResult(goal="g")
        result.verdict = "complete"
        result.changed_files = ["src/secret_business_logic.py", "tests/t.py"]
        record = from_result(result, repository_type="python", goal="g")
        blob = json.dumps(record.as_dict(), ensure_ascii=False)
        self.assertNotIn("secret_business_logic", blob)
        self.assertEqual(record.changed_kinds, [".py"])
        self.assertEqual(record.changed_file_count, 2)

    def test_the_aggregate_survives_an_empty_history(self):
        from supervisor.telemetry import aggregate
        self.assertEqual(aggregate([]), {"runs": 0})


class ChildEnvironmentTest(unittest.TestCase):
    """자식에게 **비밀값을 물려주지 않는다.**

    도구 목록으로는 Bash 를 가진 Agent 가 `printenv` 하는 것을 막지 못한다
    (벤더 문서가 인정하는 한계). 환경에서 지우는 것은 **OS 가 집행하므로**
    모델의 협조가 필요 없다 — 막을 수 있는 것은 실제로 막는다.
    """

    def _with(self, **extra):
        from supervisor.adapters.claude_code import child_env
        old = dict(os.environ)
        os.environ.update(extra)
        try:
            return child_env()
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_credential_shaped_names_are_withheld(self):
        env, removed = self._with(GITHUB_TOKEN="x", DB_PASSWORD="x",
                                  STRIPE_API_KEY="x", AWS_ACCESS_KEY_ID="x")
        for name in ("GITHUB_TOKEN", "DB_PASSWORD", "STRIPE_API_KEY",
                     "AWS_ACCESS_KEY_ID"):
            self.assertIn(name, removed)
            self.assertNotIn(name, env)

    def test_credentials_hidden_inside_a_url_value_are_withheld(self):
        """이름은 멀쩡한데 값에 비밀번호가 박힌 것 — 이름만 보면 놓친다."""
        env, removed = self._with(DATABASE_URL="postgres://u:p@h/db",
                                  PLAIN_URL="https://example.com/x")
        self.assertIn("DATABASE_URL", removed)
        self.assertIn("PLAIN_URL", env)

    def test_the_child_can_still_do_its_job(self):
        """너무 넓게 지우면 사용자 환경이 망가진다 — 실측으로 겪었다."""
        env, removed = self._with(ANTHROPIC_API_KEY="keep",
                                  XDG_SESSION_ID="1",
                                  DBUS_SESSION_BUS_ADDRESS="unix:x",
                                  XAUTHORITY="/tmp/.X")
        for name in ("ANTHROPIC_API_KEY", "XDG_SESSION_ID", "PATH",
                     "DBUS_SESSION_BUS_ADDRESS", "XAUTHORITY"):
            self.assertIn(name, env, name)

    def test_a_human_can_keep_one_back_but_it_is_recorded(self):
        from supervisor.adapters.claude_code import child_env
        old = dict(os.environ)
        os.environ["DB_PASSWORD"] = "needed-by-tests"
        try:
            env, removed = child_env(keep=("DB_PASSWORD",))
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertIn("DB_PASSWORD", env)
        self.assertNotIn("DB_PASSWORD", removed)

    def test_the_adapter_passes_the_filtered_environment(self):
        import subprocess as sp

        from supervisor.adapters.claude_code import ClaudeCodeAdapter
        seen = {}

        class Done:
            returncode = 0
            stdout = '{"result": "ok", "num_turns": 1}'
            stderr = ""

        real = sp.run
        sp.run = lambda argv, **kw: (seen.update(kw), Done())[1]
        old = dict(os.environ)
        os.environ["GITHUB_TOKEN"] = "gh" + "p_x"
        try:
            with mock.patch('shutil.which',return_value='/TEST/never-executed-claude'):
                ClaudeCodeAdapter().run(agent=an_agent(permissions=["Read"]),
                                        repo=Path("."), prompt="x", timeout=5)
        finally:
            sp.run = real
            os.environ.clear()
            os.environ.update(old)
        self.assertIsNotNone(seen.get("env"))
        self.assertNotIn("GITHUB_TOKEN", seen["env"])


class StdinIsolationTest(unittest.TestCase):
    """Agent 는 **사용자의 입력을 먹으면 안 된다.**

    실측: 대화형 세션에서 첫 실행이 끝나자마자 프롬프트가 EOF 로 닫혔다.
    `claude` 자식이 stdin 을 물려받아 사람이 친 다음 요청까지 삼킨 것이다.
    """

    def test_the_adapter_does_not_hand_over_stdin(self):
        import subprocess as sp

        from supervisor.adapters.claude_code import ClaudeCodeAdapter
        seen = {}

        class Done:
            returncode = 0
            stdout = '{"result": "ok", "num_turns": 1}'
            stderr = ""

        def fake_run(argv, **kw):
            seen.update(kw)
            return Done()

        real = sp.run
        sp.run = fake_run
        try:
            with mock.patch('shutil.which',return_value='/TEST/never-executed-claude'):
                ClaudeCodeAdapter().run(agent=an_agent(permissions=["Read"]),
                                        repo=Path("."), prompt="x", timeout=5)
        finally:
            sp.run = real
        self.assertEqual(seen.get("stdin"), sp.DEVNULL)


class ShippedAgentsTest(unittest.TestCase):
    """패키지에 실리는 Agent 목록. **유령이 섞이면 설치한 사람이 낸다.**

    실측: 지운 `code-implementer` 가 낡은 `build/` 를 거쳐 설치본에 되살아났고,
    첫 실행이 그 유령을 몇 분에 걸쳐 검증했다. 목록을 못 박아 둔다.
    """

    EXPECTED = {
        #: 바탕 · 기획 · 설계
        "repo-analyst", "product-planner", "ux-designer", "ui-designer",
        "solution-architect",
        #: 구현
        "database-implementer", "backend-implementer", "frontend-implementer",
        "performance-engineer",
        #: 검증
        "test-engineer", "test-adversary", "code-reviewer",
        "security-reviewer",
        #: 기록 · 출하
        "technical-writer", "release-engineer",
        "overreaching-reviewer",     # 일부러 두는 거부 사례
    }

    def test_the_seed_set_is_exactly_what_we_mean_to_ship(self):
        from registry.store import seed_dir
        found = {p.stem for p in seed_dir().glob("*.json")}
        self.assertEqual(found, self.EXPECTED)

    def test_every_shipped_agent_declares_a_selftest(self):
        from registry.store import Store, seed_dir
        for agent in Store(seed_dir()).all():
            self.assertTrue(agent.selftest.get("prompt"), agent.agent_id)
            self.assertTrue(agent.capabilities, agent.agent_id)


class BetaMeasurementTest(unittest.TestCase):
    """1차 Beta 의 가설은 **이 숫자들로만** 답할 수 있다.

    「team 이 solo 대비 추가 시간·비용을 감수할 만한가」를 물으려면 모드별로
    갈라서 재지시·직접 재확인·재작업을 세야 한다. 하나라도 안 세면 그 질문은
    인상으로만 답하게 된다.
    """

    def _record(self, **over):
        from supervisor.metrics import Metrics
        from supervisor.telemetry import from_result

        class R:
            verdict = "complete"
            changed_files = ["src/a.py"]
            chosen = {"code.modify": "backend-implementer"}
            metrics = Metrics()
            steps = []
        base = dict(repository_type="node", goal="목표", mode="team",
                    task_type="신규 기능", task_size="large", findings=33,
                    reworks=2, hand_checks=1, reprompts=0)
        base.update(over)
        return from_result(R(), **base)

    def test_every_required_field_is_recorded(self):
        record = self._record().as_dict()
        for field_name in ("mode", "task_type", "task_size", "finding_count",
                           "rework_count", "user_verification_count",
                           "user_reprompt_count", "human_intervention_count",
                           "validation_failure_count", "duration_ms",
                           "cost_usd", "selected_agents", "final_result"):
            self.assertIn(field_name, record, field_name)
        self.assertEqual(record["mode"], "team")
        self.assertEqual(record["finding_count"], 33)
        self.assertEqual(record["user_verification_count"], 1)

    def test_the_report_splits_by_mode(self):
        from supervisor.telemetry import aggregate
        rows = [self._record().as_dict(),
                self._record(mode="solo", findings=0, reworks=0,
                             hand_checks=4).as_dict()]
        summary = aggregate(rows)
        self.assertEqual(set(summary["by_mode"]), {"team", "solo"})
        self.assertEqual(summary["by_mode"]["solo"]["hand_checks"], 4)
        self.assertEqual(summary["by_mode"]["team"]["findings"], 33)
        self.assertEqual(summary["total_hand_checks"], 5)

    def test_the_record_still_carries_no_source_code(self):
        record = self._record(goal="비밀 token=abc123 를 고쳐줘").as_dict()
        self.assertNotIn("abc123", json.dumps(record, ensure_ascii=False))
        self.assertEqual(record["changed_kinds"], [".py"])


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="reg-"))

    def test_path_traversal_in_an_id_is_refused(self):
        with self.assertRaises(StoreError):
            Store(self.home).path_for("../../etc/passwd")

    def test_registering_does_not_grant_verification(self):
        """등록은 검증이 아니다."""
        raw = an_agent().as_dict()
        raw["verification"] = {"status": VERIFIED, "verified_at": "t",
                               "checks": {}, "evidence": {}, "reasons": [],
                               "version": "1.0.0"}
        agent = Store(self.home).register(raw)
        self.assertIsNone(agent.verification)
        self.assertFalse(agent.is_usable())

    def test_usable_filters_by_capability(self):
        store = Store(self.home)
        good = verified(an_agent(agent_id="good", capabilities=["test.run"],
                                 permissions=["Read", "Glob", "Bash"]))
        store.save(good)
        store.save(an_agent(agent_id="plain"))
        self.assertEqual([a.agent_id for a in store.usable("test.run")], ["good"])
        self.assertEqual(store.usable("code.modify"), [])


if __name__ == "__main__":
    unittest.main()


class SeedSyncTest(unittest.TestCase):
    """홈 저장소와 패키지 원본을 맞추는 자리.

    **여기서 두 가지가 실제로 터졌다.** Wave 2 에서 manifest 에 필수 칸을
    늘렸는데 홈에 있던 옛 사본이 그대로라 검증이 8개를 «category 가 없다» 로
    떨어뜨렸다 — Agent 가 못한 것이 아니라 새 manifest 가 배달되지 않은 것이다.
    그리고 seed 에서 지운 `test-runner` 가 홈에 남아 검증 목록에 계속 나왔다.

    둘 다 조용히 틀리는 종류다. 그래서 장부로 못 박는다.
    """

    def setUp(self):
        import tempfile
        from registry.store import Store, seed_dir
        self.Store, self.seed_dir = Store, seed_dir
        self.home = Path(tempfile.mkdtemp(prefix="seed-sync-"))
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)

    def first_seed_name(self) -> str:
        return sorted(p.name for p in self.seed_dir().glob("*.json"))[0]

    def test_a_fresh_home_receives_every_seed(self):
        store = self.Store(self.home)
        seeded = {p.stem for p in self.seed_dir().glob("*.json")}
        self.assertEqual({a.agent_id for a in store.all()}, seeded)

    def test_a_changed_seed_replaces_the_old_home_copy(self):
        """**판올림이 전달되지 않으면 검증은 옛 manifest 를 본다.**"""
        name = self.first_seed_name()
        self.Store(self.home)
        stale = self.home / name
        stale.write_text('{"agent_id": "x", "name": "옛것", "description": "",'
                         ' "version": "0.0.1", "capabilities": [],'
                         ' "permissions": []}', encoding="utf-8")
        store = self.Store(self.home)
        self.assertEqual(stale.read_bytes(), (self.seed_dir() / name).read_bytes())
        self.assertTrue(any("재검증 필요" in note for note in store.sync_notes))

    def test_an_unchanged_seed_keeps_the_local_verification(self):
        """검증 결과는 기계마다 다르다. **바뀌지 않았으면 건드리지 않는다.**"""
        name = self.first_seed_name()
        self.Store(self.home)
        target = self.home / name
        body = json.loads(target.read_text(encoding="utf-8"))
        body["verification"] = {"status": "verified", "verified_at": "x"}
        target.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        self.Store(self.home)
        again = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(again.get("verification", {}).get("status"), "verified")

    def test_an_agent_removed_from_the_seed_is_removed_from_home(self):
        """**유령은 지운 줄 아는 사람이 낸다.**"""
        self.Store(self.home)
        ghost = self.home / "test-runner.json"
        ghost.write_text('{"agent_id": "test-runner", "name": "유령",'
                         ' "description": "", "version": "1.0.0",'
                         ' "capabilities": [], "permissions": []}',
                         encoding="utf-8")
        ledger = self.home / self.Store.LEDGER
        book = json.loads(ledger.read_text(encoding="utf-8"))
        book["test-runner.json"] = "whatever"
        ledger.write_text(json.dumps(book), encoding="utf-8")
        store = self.Store(self.home)
        self.assertFalse(ghost.exists())
        self.assertNotIn("test-runner", {a.agent_id for a in store.all()})

    def test_a_pre_ledger_orphan_is_reported_not_deleted(self):
        """가릴 수 없는 것은 **지우지 않고 알린다.**

        장부가 생기기 전 홈에는 옛 seed 가 남긴 유령과 사람이 직접 등록한
        Agent 가 섞여 있다. 파일만 봐서는 가를 수 없고, 가를 수 없는 것을
        지우면 사람의 Agent 가 말없이 사라진다.
        """
        orphan = self.home / "test-runner.json"
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_text('{"agent_id": "test-runner", "name": "유령",'
                          ' "description": "", "version": "1.0.0",'
                          ' "capabilities": [], "permissions": []}',
                          encoding="utf-8")
        store = self.Store(self.home)
        self.assertTrue(orphan.exists())
        self.assertTrue(any("원본에 없는 Agent" in n and "test-runner" in n
                            for n in store.sync_notes), store.sync_notes)

    def test_an_agent_the_user_registered_is_left_alone(self):
        """장부에 없는 것은 **사람이 직접 넣은 것**이다. 지우지 않는다."""
        self.Store(self.home)
        mine = self.home / "my-own.json"
        mine.write_text('{"agent_id": "my-own", "name": "내 것",'
                        ' "description": "", "version": "1.0.0",'
                        ' "capabilities": [], "permissions": []}',
                        encoding="utf-8")
        self.Store(self.home)
        self.assertTrue(mine.exists())

    def test_the_ledger_is_not_read_as_an_agent(self):
        store = self.Store(self.home)
        self.assertTrue((self.home / self.Store.LEDGER).exists())
        self.assertNotIn(self.Store.LEDGER.replace(".json", ""),
                         {a.agent_id for a in store.all()})
