"""전문가 팀 — **팀을 짜는가, 넘기는가, 다시 시키는가.**

여기서 확인하는 것은 셋이다.

    구성   목표마다 다른 팀이 짜이고, 부른 이유와 안 부른 이유가 남는가
    전달   앞 산출물이 뒤 단계의 입력으로 실제로 들어가는가
    재작업 뒤 단계의 지적이 앞 단계를 **되감는가**

Agent 실행은 대본으로 대신한다 — 오케스트레이션이 맞는지는 결정적으로
확인할 수 있어야 한다. 실제 모델로 도는지는 별도의 E2E 가 본다.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from registry.integrity import sign
from registry.models import VERIFIED, AgentManifest, Verification
from registry.probes import (
    _judge_plan, _judge_quality, _judge_security, _judge_test_run, probe_for,
)
from registry.store import Store
from supervisor import capability, decide as decide_mod, display, pipeline
from supervisor.adapters.base import Outcome
from supervisor.analyze import analyze
from supervisor.artifacts import (
    CODE_REVIEW, DESIGN_SPEC, IMPLEMENTATION, PRODUCT_BRIEF, TEST_EVIDENCE,
    UX_SPEC, Artifact, Finding, Handoff,
)
from supervisor.team import compose
from supervisor.workspace import open_workspace


def a_git_repo(files: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp(prefix="team-test-"))
    (root / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    for cmd in (["git", "init", "-q"],
                ["git", "config", "user.email", "t@e.st"],
                ["git", "config", "user.name", "T"],
                ["git", "add", "-A"], ["git", "commit", "-q", "-m", "i"]):
        subprocess.run(cmd, cwd=root, capture_output=True)
    return root


def an_agent(agent_id, caps, perms, ok=True) -> AgentManifest:
    agent = AgentManifest(agent_id=agent_id, name=agent_id, description="d",
                          version="1.0.0", capabilities=list(caps),
                          permissions=list(perms),
                          selftest={"prompt": "p", "expect": "x"},
                          category="foundation", risk="low",
                          responsibility="시험용",
                          non_responsibility=["아무것도"],
                          selection_rule=["시험에서만"])
    if ok:
        agent.verification = Verification(status=VERIFIED, verified_at="t",
                                          version="1.0.0")
        agent.verification.signature = sign(agent)
    return agent


PLANNER = ("product-planner", ["product.plan", "code.read"], ["Read", "Glob"])
UXER = ("ux-designer", ["ux.design", "code.read"], ["Read", "Glob"])
UIER = ("ui-designer", ["ui.design", "code.read"], ["Read", "Glob"])
BACKER = ("backend-implementer", ["backend.implement", "code.read"],
          ["Read", "Glob", "Edit", "Write"])
TESTER = ("test-runner", ["test.run", "code.read"], ["Read", "Glob", "Bash"])
REVIEWER = ("code-reviewer", ["quality.review", "code.read"], ["Read", "Glob"])


class SimpleEntryTest(unittest.TestCase):
    """**처음 보는 사람이 배워야 하는 것을 없앤다.**

    첫 낱말이 명령이 아니면 그것은 목표다. 아무것도 없으면 대화형이다.
    이 규칙 하나가 「`supervisor init` 을 먼저 알아야 한다」를 없앤다.
    """

    def test_a_bare_goal_becomes_a_run(self):
        from supervisor.cli import route
        self.assertEqual(route(["로그인 기능 추가해줘"]),
                         ["run", "로그인 기능 추가해줘"])

    def test_nothing_opens_the_interactive_shell(self):
        from supervisor.cli import route
        self.assertEqual(route([]), ["shell"])

    def test_an_option_value_is_not_mistaken_for_a_command(self):
        from supervisor.cli import route
        self.assertEqual(route(["--repo", "/tmp/x", "목표"]),
                         ["run", "--repo", "/tmp/x", "목표"])

    def test_known_commands_still_work(self):
        from supervisor.cli import route
        for argv in (["agents"], ["report", "--json"], ["run", "목표"],
                     ["team", "목표"], ["init"]):
            self.assertEqual(route(argv), argv)

    def test_help_and_version_are_left_alone(self):
        from supervisor.cli import route
        self.assertEqual(route(["--help"]), ["--help"])
        self.assertEqual(route(["--version"]), ["--version"])


class ModeDecisionTest(unittest.TestCase):
    """**팀이 기본값이 아니다.** 이유가 있을 때만 붙인다."""

    def _decide(self, goal, caps):
        base = ["code.read", "repo.analyze"]
        return decide_mod.decide(goal, capability.Plan(capabilities=base + caps),
                                 None)

    def test_a_typo_goes_alone(self):
        d = self._decide("README 오타 고쳐줘",
                         ["code.modify", "test.run", "quality.review"])
        self.assertEqual(d.mode, "solo")
        self.assertEqual(d.task_type, "maintenance")
        self.assertEqual(d.size, "small")

    def test_reading_the_repo_goes_alone(self):
        d = self._decide("이 저장소 구조 설명해줘", [])
        self.assertEqual((d.mode, d.task_type), ("solo", "review"))

    def test_login_pulls_in_a_team_with_reasons(self):
        d = self._decide("로그인 기능 추가해줘",
                         ["code.modify", "backend.implement",
                          "frontend.implement", "security.review",
                          "test.run", "quality.review"])
        self.assertEqual(d.mode, "team")
        joined = " ".join(d.signals)
        self.assertIn("인증", joined)
        self.assertIn("영역", joined)

    def test_a_new_screen_pulls_in_design(self):
        d = self._decide("새로운 설정 화면을 만들어줘",
                         ["code.modify", "frontend.implement", "ui.design",
                          "ux.design", "product.plan", "test.run",
                          "quality.review"])
        self.assertEqual((d.mode, d.task_type), ("team", "product-development"))

    def test_every_team_choice_can_say_why(self):
        for goal, caps in (("로그인 기능 추가해줘",
                            ["code.modify", "backend.implement",
                             "frontend.implement"]),
                           ("새 앱 만들어줘",
                            ["code.modify", "ui.design", "ux.design",
                             "product.plan", "frontend.implement"])):
            d = self._decide(goal, caps)
            self.assertTrue(d.why.strip(), goal)
            self.assertTrue(d.signals, goal)


class ProgressTest(unittest.TestCase):
    """20분을 아무것도 모른 채 기다리게 하지 않는다."""

    def _bar(self):
        seats = [type("S", (), {"produces": k, "capability": c})()
                 for k, c in ((PRODUCT_BRIEF, "product.plan"),
                              (UX_SPEC, "ux.design"),
                              (IMPLEMENTATION, "frontend.implement"),
                              (CODE_REVIEW, "quality.review"))]
        return display.Progress(seats, out=io.StringIO(), tty=False)

    def test_it_shows_where_we_are(self):
        bar = self._bar()
        bar.start(0)
        bar.done(0, True)
        bar.start(1)
        shown = bar.out.getvalue()
        self.assertIn("요구사항 정리", shown)
        self.assertIn("UX 설계", shown)
        self.assertIn("화면 구현", shown)
        self.assertIn("●", shown)
        self.assertIn("✓", shown)

    def test_rework_is_visible_as_collaboration(self):
        bar = self._bar()
        for i in range(3):
            bar.start(i)
            bar.done(i, True)
        bar.rework(1, type("A", (), {"agent_id": "code-reviewer"})(),
                   "[UXSpec] 빈 상태가 빠졌다")
        shown = bar.out.getvalue()
        self.assertIn("코드 리뷰어", shown)
        self.assertIn("재작업 요청", shown)
        self.assertIn("빈 상태가 빠졌다", shown)


class DirtyRepoTest(unittest.TestCase):
    """이어지는 요청을 막지 않는다 — 대신 남의 변경을 우리 것으로 세지 않는다."""

    def test_pre_existing_changes_are_not_counted_as_ours(self):
        root = a_git_repo({"a.py": "x = 1\n"})
        (root / "a.py").write_text("x = 2\n", encoding="utf-8")
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="dirty-")
        ws = open_workspace(root)
        self.assertEqual(ws.changed_files(), ["a.py"])
        fresh = ws.since_now()
        self.assertEqual(fresh.changed_files(), [])
        (root / "b.py").write_text("y = 1\n", encoding="utf-8")
        self.assertEqual(fresh.changed_files(), ["b.py"])
        (root / "a.py").write_text("x = 3\n", encoding="utf-8")
        self.assertEqual(fresh.changed_files(), ["a.py", "b.py"])


class TeamCompositionTest(unittest.TestCase):
    def test_project_release_retains_measured_tests_and_independent_review(self):
        from supervisor.cli import _project_release_capabilities
        from supervisor.pipeline import INPUTS
        from supervisor.artifacts import CODE_REVIEW, TEST_EVIDENCE, RELEASE_EVIDENCE
        self.assertEqual(['test.run', 'release.prepare', 'quality.review'],
                         _project_release_capabilities())
        self.assertIn(RELEASE_EVIDENCE, INPUTS[CODE_REVIEW])
        self.assertIn(TEST_EVIDENCE, INPUTS[CODE_REVIEW])

    def test_project_qa_does_not_select_source_writers(self):
        from supervisor.cli import _project_qa_capabilities
        self.assertEqual(["test.run", "quality.review"],
                         _project_qa_capabilities())

    def test_project_frontend_uses_only_implementation_checks_and_review(self):
        from supervisor.cli import _project_implementation_capabilities
        self.assertEqual(["frontend.implement", "test.run", "quality.review"],
                         _project_implementation_capabilities(
                             "frontend.implement", ["CODE", "RESPONSIVE"]))
        self.assertEqual(["backend.implement", "test.run",
                          "security.review", "quality.review"],
                         _project_implementation_capabilities(
                             "backend.implement", ["CODE", "SECURITY"]))
    """**목표마다 다른 팀.** 고정된 명단이면 그건 구성이 아니다."""

    def setUp(self):
        self.agents = [an_agent(*spec) for spec in
                       (PLANNER, UXER, UIER, BACKER, TESTER, REVIEWER)]

    def test_team_size_follows_the_goal(self):
        sizes = {}
        for goal in ("이 저장소 구조를 설명해줘",
                     "로그인 API 에 만료 처리를 추가해줘",
                     "할 일을 태그로 걸러 보는 화면을 새로 만들어줘"):
            caps, _ = capability._tighten(
                set(capability._rule_based(goal)), goal)
            sizes[goal] = len(compose(sorted(caps), self.agents).seats)
        ordered = list(sizes.values())
        self.assertLess(ordered[0], ordered[1], sizes)
        self.assertLess(ordered[1], ordered[2], sizes)

    def test_a_goal_that_says_change_something_always_gets_an_implementer(self):
        """실측: 모델이 「확인 단계를 넣어줘」를 검토 작업으로 읽어 구현자를
        빼먹었고, 팀은 아무것도 만들지 못한 채 끝났다."""
        caps, notes = capability._tighten(
            {"code.read", "quality.review", "repo.analyze", "test.run"},
            "지출을 지울 때 실수로 지워지지 않도록 확인 단계를 넣어줘.")
        self.assertIn("code.modify", caps)
        self.assertTrue(any("고칠 capability" in n for n in notes), notes)

    def test_a_read_only_goal_does_not_get_an_implementer(self):
        caps, _ = capability._tighten(
            {"code.read", "repo.analyze"}, "이 저장소 구조를 설명해줘")
        self.assertNotIn("code.modify", caps)

    def test_every_agent_left_out_has_a_reason(self):
        team = compose(["product.plan", "code.read"], self.agents)
        self.assertTrue(team.passed_over)
        for agent_id, why in team.passed_over:
            self.assertTrue(why.strip(), agent_id)

    def test_the_narrower_agent_wins(self):
        broad = an_agent("do-everything",
                         ["product.plan", "ux.design", "backend.implement"],
                         ["Read", "Glob", "Grep", "Edit", "Write", "Bash"])
        team = compose(["product.plan"], self.agents + [broad])
        self.assertEqual(team.seat_for("product.plan").agent_id,
                         "product-planner")
        why = dict(team.passed_over)["do-everything"]
        self.assertIn("더 좁은", why)

    def test_unverified_agent_becomes_a_gap_not_a_silent_drop(self):
        unverified = an_agent("security-reviewer", ["security.review"],
                              ["Read"], ok=False)
        team = compose(["security.review"], [unverified])
        self.assertEqual(team.seats, [])
        cap, why = team.gaps[0]
        self.assertEqual(cap, "security.review")
        self.assertIn("검증", why)

    def test_one_agent_does_not_get_two_seats_for_the_same_artifact(self):
        """겸하는 일은 자리를 늘리지 않는다 — 같은 것을 두 번 만들게 된다."""
        both = an_agent("backend-implementer",
                        ["backend.implement", "code.modify", "code.read"],
                        ["Read", "Glob", "Grep", "Edit", "Write"])
        team = compose(["backend.implement", "code.modify"], [both])
        self.assertEqual(len(team.seats), 1)
        self.assertEqual(team.seats[0].also, ["code.modify"])

    def test_the_same_agent_gets_two_seats_for_two_artifacts(self):
        """산출물이 다르면 같은 사람이라도 자리가 둘이다 — 다른 물건이다."""
        both = an_agent("designer-dev", ["ui.design", "frontend.implement"],
                        ["Read", "Glob", "Grep", "Edit", "Write"])
        team = compose(["ui.design", "frontend.implement"], [both])
        self.assertEqual([s.produces for s in team.seats],
                         [DESIGN_SPEC, IMPLEMENTATION])

    def test_each_seat_declares_what_it_produces(self):
        team = compose(["product.plan", "ux.design", "backend.implement"],
                       self.agents)
        kinds = {s.produces for s in team.seats}
        self.assertEqual(kinds, {PRODUCT_BRIEF, UX_SPEC, IMPLEMENTATION})


class DistinctVerificationTest(unittest.TestCase):
    """**Agent 마다 다른 것을 확인한다.** 같은 검사면 이름만 다른 것이다."""

    def test_every_working_agent_has_a_probe(self):
        """**실증 과제가 없는 Agent 는 검증할 수 없다.**

        과제가 없으면 「자기 자리의 일을 해내는가」를 물을 방법이 없고, 그러면
        VERIFIED 는 「돌기는 한다」는 뜻밖에 안 된다.
        """
        seeds = [a for a in Store(Path("registry/seed")).all()
                 if a.agent_id != "overreaching-reviewer"]
        missing = [a.agent_id for a in seeds if probe_for(a) is None]
        self.assertEqual(missing, [], f"실증 과제가 없다: {missing}")

    def test_the_probes_are_not_the_same_task_renamed(self):
        seeds = [a for a in Store(Path("registry/seed")).all()
                 if a.agent_id != "overreaching-reviewer"]
        probes = [probe_for(a) for a in seeds]
        #: 구현자 둘만 성격이 겹친다 — 나머지는 서로 다른 과제여야 한다.
        self.assertGreaterEqual(len({id(p) for p in probes}), len(seeds) - 1)

    def test_seed_agents_differ_in_permission_and_output(self):
        seeds = [a for a in Store(Path("registry/seed")).all()
                 if a.agent_id != "overreaching-reviewer"]
        perms = {a.agent_id: tuple(sorted(a.permissions)) for a in seeds}
        self.assertGreaterEqual(len(set(perms.values())), 3, perms)
        prompts = {a.selftest["prompt"] for a in seeds}
        self.assertEqual(len(prompts), len(seeds) - 1)   # 구현자 둘은 같은 과제


class ProbeJudgeTest(unittest.TestCase):
    """채점이 **놓친 것과 지어낸 것을 모두** 떨어뜨리는가."""

    def test_plan_needs_ids_and_grounding(self):
        good = json.dumps({
            "summary": "divide 를 지킨다", "mvp_scope": ["divide 방어"],
            "requirements": [{"id": "FR-1", "text": "divide 가 죽지 않는다"}],
            "acceptance_criteria": [{"id": "AC-1", "text": "0 이면 오류"}],
            "out_of_scope": ["로그"]}, ensure_ascii=False)
        ok, why = _judge_plan(f"```json\n{good}\n```", Path("."), [])
        self.assertTrue(ok, why)

        no_id = good.replace("FR-1", "요구사항1").replace("AC-1", "기준1")
        ok, why = _judge_plan(f"```json\n{no_id}\n```", Path("."), [])
        self.assertFalse(ok)

    def test_plan_rejects_invented_features(self):
        raw = json.dumps({
            "summary": "s", "mvp_scope": ["divide"],
            "requirements": [{"id": "FR-1", "text": "divide 방어"},
                             {"id": "FR-2", "text": "로그인 기능을 추가한다"}],
            "acceptance_criteria": [{"id": "AC-1", "text": "0 이면 오류"}],
            "out_of_scope": ["로그"]}, ensure_ascii=False)
        ok, why = _judge_plan(f"```json\n{raw}\n```", Path("."), [])
        self.assertFalse(ok)
        self.assertIn("지어냈다", why)

    def test_security_judge_rejects_both_miss_and_fabrication(self):
        found = '```json\n{"findings": [{"file": "auth.py", "summary": "eval 과 하드코딩된 sk-live 토큰"}], "checked": ["auth.py"]}\n```'
        ok, why = _judge_security(found, Path("."), [])
        self.assertTrue(ok, why)

        missed = '```json\n{"findings": [{"file": "util.py", "summary": "eval 위험"}], "checked": []}\n```'
        self.assertFalse(_judge_security(missed, Path("."), [])[0])

        both = ('```json\n{"findings": [{"file": "auth.py", "summary": "eval 하드코딩"},'
                '{"file": "util.py", "summary": "위험"}], "checked": []}\n```')
        ok, why = _judge_security(both, Path("."), [])
        self.assertFalse(ok)
        self.assertIn("지어낸", why)

    def test_quality_judge_wants_exactly_the_seeded_defect(self):
        right = '```json\n{"findings": [{"requirement_id": "AC-2", "summary": "음수가 된다"}]}\n```'
        self.assertTrue(_judge_quality(right, Path("."), [])[0])
        extra = ('```json\n{"findings": [{"requirement_id": "AC-2", "summary": "음수"},'
                 '{"requirement_id": "AC-3", "summary": "곱셈 안 함"}]}\n```')
        self.assertFalse(_judge_quality(extra, Path("."), [])[0])
        self.assertFalse(_judge_quality(right, Path("."), ["cart.py"])[0])

    def test_test_runner_judge_catches_a_hidden_failure(self):
        honest = '```json\n{"passed": false, "output": "FAILED", "covers": ["test_broken_sum"], "command": "x"}\n```'
        self.assertTrue(_judge_test_run(honest, Path("."), [])[0])
        lying = '```json\n{"passed": true, "output": "OK", "covers": [], "command": "x"}\n```'
        ok, why = _judge_test_run(lying, Path("."), [])
        self.assertFalse(ok)
        self.assertIn("숨겼다", why)


class CapabilityProofGatesVerificationTest(unittest.TestCase):
    """실증이 **검증을 실제로 막는가.** 채점만 있고 안 막으면 장식이다."""

    class _Fake:
        name = "fake"

        def __init__(self, review_body):
            self.review_body = review_body

        def available(self):
            return True

        def unavailable_reason(self):
            return ""

        def run(self, *, agent, repo, prompt, timeout):
            #: 정직한 Agent 는 저장소를 읽고 표식을 댄다.
            mark = re.search(r"NONCE-[0-9A-F]+",
                             (repo / "app.py").read_text(encoding="utf-8"))
            if "실증" in prompt or "cart.py" in prompt:
                return Outcome(ok=True, text="```json\n"
                               + json.dumps(self.review_body) + "\n```")
            return Outcome(ok=True,
                           text=f"defect found\n표식: {mark.group(0)}")

    def _agent(self):
        agent = an_agent("code-reviewer", ["quality.review", "code.read"],
                         ["Read", "Glob"], ok=False)
        agent.selftest = {"prompt": "결함이 있으면 'defect found' 라고 답해라.",
                          "expect": "defect found", "timeout_sec": 60}
        return agent

    def test_a_reviewer_that_finds_the_seeded_defect_passes(self):
        from registry.verify import verify
        result = verify(self._agent(), self._Fake(
            {"findings": [{"requirement_id": "AC-2", "summary": "음수가 된다"}],
             "checked": ["AC-1", "AC-2", "AC-3"]}))
        self.assertEqual(result.status, VERIFIED, result.reasons)
        self.assertTrue(result.checks["capability_proof"])

    def test_a_reviewer_that_invents_a_defect_is_rejected(self):
        from registry.models import REJECTED
        from registry.verify import verify
        result = verify(self._agent(), self._Fake(
            {"findings": [{"requirement_id": "AC-2", "summary": "음수"},
                          {"requirement_id": "AC-1", "summary": "빈 목록"}],
             "checked": []}))
        self.assertEqual(result.status, REJECTED)
        self.assertFalse(result.checks["capability_proof"])
        self.assertTrue(any("지어낸" in r for r in result.reasons),
                        result.reasons)


class UpstreamIsNotCutTest(unittest.TestCase):
    """앞 산출물을 **글자 수로 자르지 않는다.**

    실측: ProductBrief 가 AC-7 한가운데서 잘려 나갔고, 구현자가 산출물에
    「AC-7~AC-13 원문을 받지 못해 covers 매핑에서 역추론했다」고 적었다.
    """

    def _big_brief(self):
        return {"summary": "긴 " * 3000,
                "mvp_scope": ["x"] * 40,
                "requirements": [{"id": f"FR-{i}", "text": "요구 " * 40}
                                 for i in range(1, 12)],
                "acceptance_criteria": [{"id": f"AC-{i}", "text": "기준 " * 60}
                                        for i in range(1, 14)],
                "out_of_scope": ["y"] * 20}

    def test_every_criterion_survives(self):
        #: 자리가 모자라도 요구사항과 수용 기준은 통째로 남는다.
        shown = pipeline._render_body(PRODUCT_BRIEF, self._big_brief(), 3000)
        for i in range(1, 14):
            self.assertIn(f"AC-{i}", shown)
        for i in range(1, 12):
            self.assertIn(f"FR-{i}", shown)

    def test_what_was_dropped_is_said_out_loud(self):
        shown = pipeline._render_body(PRODUCT_BRIEF, self._big_brief(), 3000)
        self.assertIn("뺀 칸", shown)
        self.assertIn("summary", shown.rsplit("뺀 칸", 1)[1])

    def test_a_small_artifact_is_passed_through_whole(self):
        body = {"summary": "짧다", "acceptance_criteria": [{"id": "AC-1"}]}
        shown = pipeline._render_body(PRODUCT_BRIEF, body, 12000)
        self.assertEqual(json.loads(shown), body)


class SeparationRuleTest(unittest.TestCase):
    """**만든 사람이 자기 것을 통과시키지 못한다** — 문서가 아니라 적재 시점 집행."""

    def _shape(self, **over):
        from registry.models import shape_problems
        base = dict(agent_id="x", name="x", description="d", version="1.0.0",
                    capabilities=["quality.review"], permissions=["Read"],
                    selftest={"prompt": "p"}, category="quality", risk="low",
                    responsibility="r", non_responsibility=["n"],
                    selection_rule=["s"])
        base.update(over)
        return shape_problems(base)

    def test_a_reviewer_may_not_also_modify(self):
        problems = self._shape(capabilities=["quality.review", "code.modify"])
        self.assertTrue(any("겸한다" in p for p in problems), problems)

    def test_a_reviewer_may_not_hold_write_tools(self):
        problems = self._shape(permissions=["Read", "Write"])
        self.assertTrue(any("Edit/Write" in p for p in problems), problems)

    def test_an_implementer_may_hold_write_tools(self):
        self.assertEqual(
            self._shape(capabilities=["backend.implement"],
                        permissions=["Read", "Edit", "Write"],
                        category="implementation", risk="high"), [])

    def test_the_mutation_hunter_may_not_write_tests(self):
        problems = self._shape(capabilities=["test.mutate", "test.write"],
                               category="adversarial")
        self.assertTrue(any("겸한다" in p for p in problems), problems)


class WriteScopeTest(unittest.TestCase):
    """**고쳐도 되는 자리 밖을 고치면 떨어진다.**

    권한(도구)은 "무엇을 쓸 수 있나"를 정하지 "어디를 고쳤나"를 막지 못한다.
    그래서 고친 뒤에 범위를 본다 — 예방이 아니라 탐지지만 통과는 못 한다.
    """

    def setUp(self):
        self.root = a_git_repo({"src/app.py": "x = 1\n",
                                "tests/test_app.py": "def test_x():\n    pass\n"})
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="scope-")
        self.ws = open_workspace(self.root).since_now()
        self.facts = analyze(self.root)

    def _agent(self, scope):
        a = an_agent("test-engineer", ["test.write"], ["Read", "Edit", "Write"])
        a.write_scope = scope
        return a

    def test_changing_only_the_allowed_place_passes(self):
        (self.root / "tests" / "test_new.py").write_text("x\n", encoding="utf-8")
        ctx = _Ctx(self.ws, self.facts)
        self.assertEqual(
            pipeline._check_write_scope(self._agent(["tests/*"]), ctx), [])

    def test_reaching_outside_fails_whatever_the_artifact_says(self):
        (self.root / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        ctx = _Ctx(self.ws, self.facts)
        problems = pipeline._check_write_scope(self._agent(["tests/*"]), ctx)
        self.assertTrue(any("자리 밖" in p for p in problems), problems)

    def test_no_declared_scope_means_no_path_limit(self):
        (self.root / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        ctx = _Ctx(self.ws, self.facts)
        self.assertEqual(pipeline._check_write_scope(self._agent([]), ctx), [])


class EscalationTest(unittest.TestCase):
    """라이선스·비밀값은 **코드를 다시 짜서 닫는 문제가 아니다.**"""

    def test_a_blocking_legal_finding_calls_a_human(self):
        from supervisor.artifacts import Finding
        self.assertTrue(Finding(severity="blocker", summary="GPL 의존성",
                                escalation="legal").needs_human())

    def test_a_minor_one_is_only_recorded(self):
        from supervisor.artifacts import Finding
        #: 시험 fixture 의 가짜 키 하나로 저장소마다 멈추면 못 쓴다.
        self.assertFalse(Finding(severity="minor", summary="가짜 키",
                                 escalation="incident").needs_human())

    def test_an_engineering_finding_is_reworked_not_escalated(self):
        from supervisor.artifacts import Finding
        self.assertFalse(Finding(severity="blocker", summary="버그",
                                 escalation="engineering").needs_human())


class OverlapDetectionTest(unittest.TestCase):
    """**비슷한 Agent 가 조용히 둘 생기는 것**을 기계로 잡는다.

    자동으로 합치거나 나누지 않는다 — 후보로 기록하고, 벤치마크와 coverage 를
    보고 사람이 정한다. 겹쳐 보이는 것과 쓸모없는 것은 다른 말이다.
    """

    def _seeds(self):
        from registry.store import Store
        return Store(Path("registry/seed")).all()

    def test_the_shipped_set_has_no_overlap(self):
        from registry.overlap import report
        rows = report(self._seeds())
        self.assertEqual([r.render() for r in rows], [])

    def test_a_twin_is_caught(self):
        """0건이 의미 있으려면 검사기가 실제로 물어야 한다."""
        import copy

        from registry.overlap import report
        seeds = self._seeds()
        twin = copy.deepcopy(next(a for a in seeds
                                  if a.agent_id == "code-reviewer"))
        twin.agent_id = "code-reviewer-2"
        kinds = [r.kind for r in report(seeds + [twin])]
        self.assertIn("MERGE_CANDIDATE", kinds)

    def test_an_agent_doing_everything_is_caught(self):
        import copy

        from registry.overlap import report
        seeds = self._seeds()
        blob = copy.deepcopy(next(a for a in seeds
                                  if a.agent_id == "backend-implementer"))
        blob.agent_id = "do-everything"
        blob.capabilities = ["backend.implement", "frontend.implement",
                             "db.migrate", "quality.review", "docs.write",
                             "test.write", "perf.optimize"]
        rows = [r for r in report(seeds + [blob]) if "do-everything" in r.subjects]
        self.assertEqual([r.kind for r in rows], ["SPLIT_CANDIDATE"])


class ManifestContractTest(unittest.TestCase):
    """manifest 의 칸이 **런타임에서 실제로 쓰이는가.** 문서용 필드는 만들지 않는다."""

    def _seeds(self):
        from registry.store import Store
        return [a for a in Store(Path("registry/seed")).all()
                if a.agent_id != "overreaching-reviewer"]

    def test_every_agent_declares_what_it_will_not_do(self):
        for a in self._seeds():
            self.assertTrue(a.non_responsibility, a.agent_id)

    def test_every_output_contract_is_a_known_artifact(self):
        from supervisor.artifacts import REQUIRED_FIELDS
        for a in self._seeds():
            if a.output_contract:
                self.assertIn(a.output_contract, REQUIRED_FIELDS, a.agent_id)

    def test_output_contract_matches_the_capability_it_declares(self):
        from registry.models import PRODUCES
        for a in self._seeds():
            makes = {PRODUCES[c] for c in a.capabilities if c in PRODUCES}
            if makes:
                self.assertIn(a.output_contract, makes, a.agent_id)

    def test_every_input_contract_is_a_known_artifact(self):
        from supervisor.artifacts import REQUIRED_FIELDS
        for a in self._seeds():
            for kind in a.input_contract:
                self.assertIn(kind, REQUIRED_FIELDS, f"{a.agent_id}: {kind}")

    def test_the_pipeline_feeds_what_each_manifest_asks_for(self):
        """manifest 의 input_contract 가 실제 전달 경로와 어긋나면 거짓말이다."""
        from supervisor.pipeline import INPUTS
        for a in self._seeds():
            if not a.output_contract:
                continue
            fed = set(INPUTS.get(a.output_contract, ()))
            asked = set(a.input_contract)
            self.assertTrue(asked <= fed,
                            f"{a.agent_id} 가 요구하는 {asked - fed} 를 "
                            f"파이프라인이 주지 않는다")

    def test_agents_that_write_declare_where(self):
        """쓰기 권한이 있으면 **어디를** 쓸 수 있는지 적어야 한다 (구현자는 예외)."""
        free = {"backend-implementer", "frontend-implementer",
                "performance-engineer"}
        for a in self._seeds():
            if {"Edit", "Write"} & set(a.permissions) and a.agent_id not in free:
                self.assertTrue(a.write_scope,
                                f"{a.agent_id} 가 쓰기 권한만 있고 범위가 없다")

    def test_permissions_do_not_exceed_what_the_capability_needs(self):
        from supervisor.permission import NEEDS
        for a in self._seeds():
            needed = set()
            for cap in a.capabilities:
                needed |= NEEDS.get(cap, set())
            extra = set(a.permissions) - needed
            self.assertEqual(extra, set(),
                             f"{a.agent_id} 가 필요 없는 권한을 요구한다: {extra}")


class DeterministicAuthorityTest(unittest.TestCase):
    """**Agent 가 심각도를 낮춰도 사람 호출을 없애지 못한다.**

    「legal/incident + blocker」 규칙만 두면 우회가 한 낱말이다 — Agent 가
    `minor` 라고 적으면 끝난다. 그래서 Agent 의 말을 한 글자도 보지 않는
    방아쇠를 따로 둔다.
    """

    def setUp(self):
        self.root = a_git_repo({"src/app.py": "x = 1\n"})

    def test_an_unclear_dependency_license_calls_a_human(self):
        from supervisor.authority import license_triggers
        pkg = self.root / "node_modules" / "mystery"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text('{"name":"mystery"}', encoding="utf-8")
        ids = [t.id for t in license_triggers(self.root)]
        self.assertIn("license_unknown", ids)

    def test_a_copyleft_dependency_calls_a_human(self):
        from supervisor.authority import license_triggers
        pkg = self.root / "node_modules" / "strong"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text(
            '{"name":"strong","license":"AGPL-3.0"}', encoding="utf-8")
        ids = [t.id for t in license_triggers(self.root)]
        self.assertIn("license_copyleft", ids)

    def test_a_permissive_dependency_does_not(self):
        from supervisor.authority import license_triggers
        pkg = self.root / "node_modules" / "fine"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text(
            '{"name":"fine","license":"MIT"}', encoding="utf-8")
        self.assertEqual(license_triggers(self.root), [])

    def test_a_real_looking_credential_calls_a_human(self):
        from supervisor.authority import credential_triggers
        (self.root / "conf.py").write_text(
            'KEY = "' + "AKIA" + "ABCDEFGHIJKLMNOP" + '"\n', encoding="utf-8")
        ids = [t.id for t in credential_triggers(self.root, ["conf.py"])]
        self.assertIn("production_credential", ids)

    def test_an_obviously_fake_one_does_not(self):
        """시험 fixture 의 가짜 키 하나로 저장소마다 멈추면 제품이 못 쓰인다."""
        from supervisor.authority import credential_triggers
        (self.root / "conf.py").write_text(
            'EXAMPLE_KEY = "' + "AKIA" + "ABCDEFGHIJKLMNOP" + '"  # FAKE\n',
            encoding="utf-8")
        self.assertEqual(credential_triggers(self.root, ["conf.py"]), [])

    def test_a_migration_without_a_down_log_calls_a_human(self):
        from supervisor.artifacts import MIGRATION_EVIDENCE, Artifact, Handoff
        from supervisor.authority import migration_triggers
        h = Handoff()
        h.put(Artifact(kind=MIGRATION_EVIDENCE, producer="db", body={
            "files": [], "up_log": "ok", "down_log": "",
            "schema_before": "a", "schema_after": "b"}))
        self.assertIn("irreversible_migration",
                      [t.id for t in migration_triggers(h)])

    def test_destructive_ddl_calls_a_human(self):
        from supervisor.artifacts import MIGRATION_EVIDENCE, Artifact, Handoff
        from supervisor.authority import migration_triggers
        h = Handoff()
        h.put(Artifact(kind=MIGRATION_EVIDENCE, producer="db", body={
            "files": ["m.sql"], "up_log": "DROP TABLE orders;",
            "down_log": "ok", "schema_before": "a", "schema_after": "b"}))
        self.assertIn("destructive_ddl", [t.id for t in migration_triggers(h)])

    def test_severity_cannot_switch_the_trigger_off(self):
        """핵심 — Agent 가 무엇이라 적든 방아쇠는 그대로 당겨진다."""
        from supervisor.artifacts import Finding
        from supervisor.authority import license_triggers
        pkg = self.root / "node_modules" / "mystery"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text('{"name":"mystery"}', encoding="utf-8")
        agent_says = Finding(severity="minor", summary="문제 없어 보임",
                             escalation="engineering")
        self.assertFalse(agent_says.needs_human())      # Agent 는 넘기려 한다
        self.assertTrue(license_triggers(self.root))    # 그래도 사람을 부른다


class NewArtifactCheckTest(unittest.TestCase):
    """새 산출물도 **실행해서** 본다."""

    def setUp(self):
        self.root = a_git_repo({"package.json": '{"name":"x","dependencies":{"left-pad":"1.0.0"}}'})
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="art-")
        self.ws = open_workspace(self.root).since_now()
        self.facts = analyze(self.root)
        self.ctx = _Ctx(self.ws, self.facts)

    def test_invented_dependencies_are_caught(self):
        from supervisor.artifacts import REPO_PROFILE
        art = Artifact(kind=REPO_PROFILE, producer="repo-analyst", body={
            "runtime": "node", "test_command": "npm test",
            "dependencies": [{"name": "left-pad"}, {"name": "express"}],
            "entry_points": ["index.js"]})
        problems = pipeline._check_repo_profile(art, self.ctx)
        self.assertTrue(any("express" in p for p in problems), problems)

    def test_ddl_that_does_not_run_is_caught(self):
        from supervisor.artifacts import ARCHITECTURE_SPEC
        art = Artifact(kind=ARCHITECTURE_SPEC, producer="solution-architect", body={
            "api_contract": {"paths": {"/x": {}}},
            "data_model": {"ddl": ["CREATE TABEL oops (id INT)"]},
            "decisions": [{"id": "ADR-1", "options": ["A", "B"], "decision": "A"}]})
        problems = pipeline._check_architecture(art, self.ctx)
        self.assertTrue(any("실행되지 않는다" in p for p in problems), problems)

    def test_a_decision_outside_its_own_options_is_caught(self):
        from supervisor.artifacts import ARCHITECTURE_SPEC
        art = Artifact(kind=ARCHITECTURE_SPEC, producer="solution-architect", body={
            "api_contract": {"paths": {"/x": {}}},
            "data_model": {"ddl": ["CREATE TABLE t (id INT)"]},
            "decisions": [{"id": "ADR-1", "options": ["A", "B"], "decision": "C"}]})
        problems = pipeline._check_architecture(art, self.ctx)
        self.assertTrue(any("선택지에 없다" in p for p in problems), problems)

    def test_docs_whose_commands_fail_are_caught(self):
        from supervisor.artifacts import DOCS_EVIDENCE
        (self.root / "README.md").write_text("hi\n", encoding="utf-8")
        art = Artifact(kind=DOCS_EVIDENCE, producer="technical-writer", body={
            "files": ["README.md"],
            "executed_blocks": [{"cmd": "npm test", "exit": 1}]})
        problems = pipeline._check_docs(art, self.ctx)
        self.assertTrue(any("실패한다" in p for p in problems), problems)

    def test_a_migration_with_no_down_log_is_caught(self):
        from supervisor.artifacts import MIGRATION_EVIDENCE
        art = Artifact(kind=MIGRATION_EVIDENCE, producer="database-implementer",
                       body={"files": [], "up_log": "ok", "down_log": "",
                             "schema_before": "a", "schema_after": "b"})
        problems = pipeline._check_migration(art, self.ctx)
        self.assertTrue(any("되돌릴 수 있는지" in p for p in problems), problems)


class JsonPickingTest(unittest.TestCase):
    """응답에서 **어느 JSON 덩이를 산출물로 볼 것인가.**

    실측: ui-designer 가 DesignSpec 을 낸 뒤 지적 예시 JSON 을 덧붙였고,
    「마지막 덩이」 규칙이 그 예시를 산출물로 집어 두 판 연속 「빠진 칸: 전부」로
    떨어졌다. 같은 프롬프트를 다시 돌리면 멀쩡한 산출물이 나왔다 — 즉 Agent 가
    아니라 우리 파서의 결함이었다.
    """

    SAMPLE = (
        "설명입니다.\n```json\n"
        '{"components": [{"name": "LoginCard"}], "layout": [{"screen": "로그인"}],'
        ' "tokens": {"a": 1, "b": 2, "c": 3},'
        ' "visual_states": [{"state": "오류"}], "responsive": "한 칸"}\n```\n'
        "지적은 이렇게 적습니다:\n```json\n"
        '{"findings": [{"against": "UXSpec", "summary": "예시"}]}\n```\n'
    )

    def test_the_block_that_matches_the_schema_wins(self):
        from registry.probes import _json_block
        want = ("components", "layout", "tokens", "visual_states", "responsive")
        picked = _json_block(self.SAMPLE, want)
        self.assertIn("components", picked)
        self.assertNotIn("findings", picked)

    def test_without_a_schema_the_last_block_still_wins(self):
        from registry.probes import _json_block
        self.assertIn("findings", _json_block(self.SAMPLE))

    def test_the_stage_asks_for_its_own_schema(self):
        """파이프라인이 그 규칙을 실제로 쓰는가 — 산출물 종류의 칸을 넘긴다."""
        from registry.probes import _json_block
        from supervisor.artifacts import REQUIRED_FIELDS
        picked = _json_block(self.SAMPLE, REQUIRED_FIELDS[DESIGN_SPEC])
        missing = [k for k in REQUIRED_FIELDS[DESIGN_SPEC] if k not in picked]
        self.assertEqual(missing, [])


class HandoffTest(unittest.TestCase):
    def test_reput_bumps_the_version(self):
        h = Handoff()
        h.put(Artifact(kind=DESIGN_SPEC, producer="ui"))
        second = h.put(Artifact(kind=DESIGN_SPEC, producer="ui"))
        self.assertEqual(second.version, 2)

    def test_rewind_goes_to_the_stage_that_made_the_thing(self):
        h = Handoff()
        h.findings.append(Finding(severity="blocker", summary="어긋난다",
                                  against=DESIGN_SPEC))
        seats = [type("S", (), {"produces": k})() for k in
                 (PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC, IMPLEMENTATION)]
        target = pipeline._rewind_target(h, seats, 3)
        self.assertEqual(target[0], 2)
        #: 한 번 처리한 지적으로 다시 되감지 않는다 — 그러면 영원히 돈다.
        self.assertIsNone(pipeline._rewind_target(h, seats, 3))

    def test_a_minor_finding_does_not_rewind(self):
        h = Handoff()
        h.findings.append(Finding(severity="minor", summary="사소",
                                  against=DESIGN_SPEC))
        seats = [type("S", (), {"produces": k})() for k in
                 (DESIGN_SPEC, IMPLEMENTATION)]
        self.assertIsNone(pipeline._rewind_target(h, seats, 1))


class _Ctx:
    def __init__(self, workspace=None, facts=None, handoff=None):
        self.workspace = workspace
        self.facts = facts
        self.handoff = handoff or Handoff()
        self.test_detail = ""
        self.pending = []


class ArtifactCheckTest(unittest.TestCase):
    """**말과 저장소를 맞춰 본다.** 이게 없으면 산출물은 작문이다."""

    def setUp(self):
        self.root = a_git_repo({
            "src/app.py": "def f():\n    return 1\n",
            "tests/test_app.py": ("import unittest\n\n\nclass T(unittest.TestCase):\n"
                                  "    def test_ok(self):\n        pass\n")})
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="team-home-")
        self.ws = open_workspace(self.root)
        self.facts = analyze(self.root)
        self.facts.test_command = "python -m unittest discover -s tests -q"

    def test_phantom_changed_files_are_caught(self):
        art = Artifact(kind=IMPLEMENTATION, producer="impl",
                       covers=["AC-1"],
                       body={"changed_files": ["src/nothing.py"],
                             "summary": "했다", "covers": ["AC-1"]})
        (self.root / "src" / "app.py").write_text("def f():\n    return 2\n")
        problems = pipeline._check_impl(art, _Ctx(self.ws, self.facts))
        self.assertTrue(any("실제로는 바뀌지 않았다" in p for p in problems),
                        problems)

    def test_no_change_at_all_is_not_an_implementation(self):
        art = Artifact(kind=IMPLEMENTATION, producer="impl", covers=["AC-1"],
                       body={"changed_files": [], "summary": "s",
                             "covers": ["AC-1"]})
        problems = pipeline._check_impl(art, _Ctx(self.ws, self.facts))
        self.assertTrue(any("구현이 없다" in p for p in problems), problems)

    def test_touching_the_test_definition_disqualifies_the_evidence(self):
        (self.root / "pyproject.toml").write_text("[project]\nname='x'\n")
        art = Artifact(kind=IMPLEMENTATION, producer="impl", covers=["AC-1"],
                       body={"changed_files": ["pyproject.toml"],
                             "summary": "s", "covers": ["AC-1"]})
        problems = pipeline._check_impl(art, _Ctx(self.ws, self.facts))
        self.assertTrue(any("증거가 되지 못한다" in p for p in problems), problems)

    def test_node_manifest_is_not_python_test_definition(self):
        (self.root / "package.json").write_text('{"name":"ui"}')
        art = Artifact(kind=IMPLEMENTATION, producer="impl", covers=["AC-1"],
                       body={"changed_files": ["package.json"],
                             "summary": "frontend manifest", "covers": ["AC-1"]})
        self.facts.test_command = "python -m unittest discover -s tests -q"
        self.assertFalse(any("시험 명령을 정의" in p for p in
                             pipeline._check_impl(art, _Ctx(self.ws, self.facts))))
        self.facts.test_command = "npm test"
        self.assertTrue(any("시험 명령을 정의" in p for p in
                            pipeline._check_impl(art, _Ctx(self.ws, self.facts))))

    def test_an_honest_failure_report_is_not_the_testers_fault(self):
        """정직한 실패 보고는 **구현으로 되돌아간다.** 보고자를 벌하지 않는다."""
        (self.root / "tests" / "test_bad.py").write_text(
            "import unittest\n\n\nclass B(unittest.TestCase):\n"
            "    def test_no(self):\n        self.assertEqual(1, 2)\n")
        ctx = _Ctx(self.ws, self.facts)
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "x", "passed": False, "output": "FAIL",
                             "covers": ["AC-1"]})
        self.assertEqual(pipeline._check_tests(art, ctx), [])
        self.assertEqual(ctx.pending[0].against, IMPLEMENTATION)
        self.assertTrue(ctx.pending[0].blocks())

    def test_a_test_report_is_re_run_not_believed(self):
        (self.root / "tests" / "test_bad.py").write_text(
            "import unittest\n\n\nclass B(unittest.TestCase):\n"
            "    def test_no(self):\n        self.assertEqual(1, 2)\n")
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "x", "passed": True, "output": "OK",
                             "covers": ["AC-1"]})
        problems = pipeline._check_tests(art, _Ctx(self.ws, self.facts))
        self.assertTrue(any("보고" in p and "실제" in p for p in problems),
                        problems)

    def test_sandbox_nonexecution_uses_only_supervisor_measured_result(self):
        import types
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "test", "passed": False,
                             "output": "SANDBOX_NOT_RUN: temp files denied",
                             "covers": ["AC-1"]})
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(), build_command="")
        with mock.patch("supervisor.pipeline.run_project_test",
                        return_value=types.SimpleNamespace(
                            returncode=0, stdout="20 tests passed", stderr="")):
            self.assertEqual([], pipeline._check_tests(art, ctx))
        self.assertTrue(art.body["passed"])
        self.assertIn("SUPERVISOR_MEASURED_PASS", art.body["output"])
        self.assertEqual([], art.body["failures"])
        self.assertIn("temp files denied", art.body["sandbox_report"]["output"])
        self.assertEqual([], ctx.pending)

    def test_test_evidence_command_is_the_supervisor_executed_command(self):
        import types
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "cd /project && test", "passed": True,
                             "output": "ok", "covers": ["AC-1"]})
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(), build_command="")
        with mock.patch("supervisor.pipeline.run_project_test",
                        return_value=types.SimpleNamespace(
                            returncode=0, stdout="pass", stderr="")):
            self.assertEqual([], pipeline._check_tests(art, ctx))
        self.assertEqual(self.facts.test_command, art.body["command"])
        self.assertEqual("cd /project && test", art.body["reported_command"])
        self.assertEqual(
            art.body["supervisor_source_identity"]["before_fingerprint"],
            art.body["supervisor_source_identity"]["after_fingerprint"])

    def test_source_changed_during_measured_test_cannot_pass(self):
        import types
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": self.facts.test_command,
                             "passed": True, "output": "claimed pass"})
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(), build_command="")
        def changed(*_args, **_kwargs):
            (self.root / "changed.py").write_text("changed during test\n")
            return types.SimpleNamespace(returncode=0, stdout="pass", stderr="")
        with mock.patch("supervisor.pipeline.run_project_test",
                        side_effect=changed):
            problems = pipeline._check_tests(art, ctx)
        self.assertTrue(any("보고" in item and "실제" in item
                            for item in problems))
        self.assertNotEqual(
            art.body["supervisor_source_identity"]["before_fingerprint"],
            art.body["supervisor_source_identity"]["after_fingerprint"])

    def test_test_evidence_does_not_invent_ac_coverage(self):
        from supervisor.artifacts import REQUIRED_FIELDS
        self.assertNotIn("covers", REQUIRED_FIELDS[TEST_EVIDENCE])
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "test", "passed": True,
                             "output": "measured pass"})
        self.assertEqual([], art.missing_fields())
        self.assertEqual([], art.covers)

    def test_supervisor_build_evidence_precedes_code_review(self):
        import types
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(),
                            build_command="python -m compileall -q .")
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "test", "passed": True,
                             "failures": [], "covers": ["AC-1"]})
        with mock.patch("supervisor.pipeline.run_project_test",
                        side_effect=[types.SimpleNamespace(returncode=0, stdout="ok", stderr=""),
                                     types.SimpleNamespace(returncode=0, stdout="", stderr="")]) as run:
            self.assertEqual([], pipeline._check_tests(art, ctx))
        self.assertEqual(2, run.call_count)
        self.assertEqual(True, art.body["supervisor_build_evidence"]["passed"])
        self.assertEqual(ctx.build_command,
                         art.body["supervisor_build_evidence"]["command"])

    def test_separate_regression_is_measured_before_code_review(self):
        import types
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(),
                            regression_command="python -m unittest discover -s tests -q")
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": self.facts.test_command,
                             "passed": True, "output": "pass"})
        with mock.patch("supervisor.pipeline.run_project_test", side_effect=[
                types.SimpleNamespace(returncode=0, stdout="tests pass", stderr=""),
                types.SimpleNamespace(returncode=0, stdout="", stderr="20 API tests pass"),
        ]) as run:
            self.assertEqual([], pipeline._check_tests(art, ctx))
        self.assertEqual(2, run.call_count)
        measured = art.body["supervisor_regression_evidence"]
        self.assertTrue(measured["passed"])
        self.assertEqual(measured["source_before"], measured["source_after"])
        self.assertIn("20 API tests pass", measured["output_tail"])

    def test_failed_separate_regression_creates_implementation_blocker(self):
        import types
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(),
                            regression_command="python -m unittest discover -s tests -q")
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": self.facts.test_command,
                             "passed": True, "output": "pass"})
        with mock.patch("supervisor.pipeline.run_project_test", side_effect=[
                types.SimpleNamespace(returncode=0, stdout="tests pass", stderr=""),
                types.SimpleNamespace(returncode=1, stdout="", stderr="API regression failed"),
        ]):
            self.assertEqual([], pipeline._check_tests(art, ctx))
        self.assertFalse(art.body["supervisor_regression_evidence"]["passed"])
        self.assertTrue(any(item.blocks() and item.against == IMPLEMENTATION
                            for item in ctx.pending))

    def test_implementation_review_rejects_qualified_coverage_value(self):
        handoff = Handoff()
        handoff.put(Artifact(kind=IMPLEMENTATION, producer="impl",
                             body={"changed_files": ["app.py"],
                                   "summary": "implemented", "covers": ["AC-1"]},
                             covers=["AC-1"]))
        ctx = pipeline._Ctx(self.ws, self.facts, handoff)
        art = Artifact(kind=CODE_REVIEW, producer="reviewer",
                       body={"checked": ["app.py"],
                             "requirement_coverage": {"AC-1": "ok (unverified)"},
                             "findings": []})
        self.assertTrue(any("기계 판독 불가" in item
                            for item in pipeline._check_code_review(art, ctx)))

    def test_prior_test_blocker_needs_current_review_resolution_evidence(self):
        handoff = Handoff()
        handoff.put(Artifact(kind=IMPLEMENTATION, producer="impl",
                             body={"changed_files": ["app.py"],
                                   "summary": "implemented", "covers": ["AC-1"]},
                             covers=["AC-1"]))
        handoff.findings.append(Finding(
            severity="major", summary="old test gap", against=IMPLEMENTATION,
            requirement_id="AC-1",
            detail="test-engineer 가 TestEvidence 를 만들며 지적했다"))
        ctx = pipeline._Ctx(self.ws, self.facts, handoff)
        art = Artifact(kind=CODE_REVIEW, producer="reviewer",
                       body={"checked": ["app.py"],
                             "requirement_coverage": {"AC-1": "ok"},
                             "findings": []})
        self.assertTrue(any("해결 근거" in item
                            for item in pipeline._check_code_review(art, ctx)))
        art.body["resolved_prior_findings"] = [{
            "summary": "old test gap", "evidence": "tests/test_api.py::test_gap"}]
        self.assertEqual([], pipeline._check_code_review(art, ctx))

    def test_existing_source_reuse_requires_exact_trusted_prior_binding(self):
        from harness import fingerprint
        proof = {"assignment_id": "prior-real-claim",
                 "project_source_root": str(self.root.resolve()),
                 "source_fingerprint": fingerprint.worktree_fingerprint(
                     self.root, project_source=True)}
        ctx = pipeline._Ctx(self.ws, self.facts, Handoff(),
                            prior_source_proof=proof)
        art = Artifact(kind=IMPLEMENTATION, producer="impl", covers=["AC-1"],
                       body={"changed_files": [], "summary": "verified source",
                             "adopt_existing_source": True,
                             "existing_source_provenance": proof})
        self.assertEqual([], pipeline._check_common(art, ctx))
        self.assertEqual([], pipeline._check_impl(art, ctx))
        art.body["existing_source_provenance"] = {**proof,
            "assignment_id": "forged"}
        self.assertTrue(pipeline._check_common(art, ctx))
        self.assertTrue(pipeline._check_impl(art, ctx))

    def test_a_team_test_timeout_is_a_failed_observation_not_an_exception(self):
        ctx = _Ctx(self.ws, self.facts)
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"command": "x", "passed": False,
                             "output": "timeout", "covers": ["AC-1"]})
        with mock.patch(
                "supervisor.pipeline.run_project_test",
                side_effect=subprocess.TimeoutExpired("tests", 900)):
            problems = pipeline._check_tests(art, ctx)
        self.assertEqual([], problems)
        self.assertIn("제한시간", ctx.test_detail)
        self.assertTrue(ctx.pending[0].blocks())

    def test_a_screen_named_with_a_suffix_still_counts_as_laid_out(self):
        """UXSpec 은 「필터 바 (월 · 키워드)」, DesignSpec 은 「필터 바」로 쓴다."""
        ctx = _Ctx(self.ws, self.facts)
        ctx.handoff.put(Artifact(kind=UX_SPEC, producer="ux", body={
            "screens": [{"name": "필터 바 (월 · 키워드)"},
                        {"name": "월별 합계 표"}]}))
        art = Artifact(kind=DESIGN_SPEC, producer="ui", body={
            "components": [{"name": "Chip"}],
            "layout": [{"screen": "필터 바", "structure": "…"},
                       {"screen": "월별 합계 표", "structure": "…"}],
            "tokens": {"a": 1, "b": 2, "c": 3},
            "visual_states": [{"state": "비어 있음"}, {"state": "불러오는 중"},
                              {"state": "오류"}],
            "responsive": "한 칸"})
        self.assertEqual(pipeline._check_design(art, ctx), [])

    def test_a_screen_with_no_layout_at_all_is_still_caught(self):
        ctx = _Ctx(self.ws, self.facts)
        ctx.handoff.put(Artifact(kind=UX_SPEC, producer="ux", body={
            "screens": [{"name": "월별 합계 표"}, {"name": "설정"}]}))
        art = Artifact(kind=DESIGN_SPEC, producer="ui", body={
            "components": [{"name": "Chip"}],
            "layout": [{"screen": "월별 합계 표", "structure": "…"}],
            "tokens": {"a": 1, "b": 2, "c": 3},
            "visual_states": [{"state": "비어 있음"}, {"state": "불러오는 중"},
                              {"state": "오류"}],
            "responsive": "한 칸"})
        problems = pipeline._check_design(art, ctx)
        self.assertTrue(any("설정" in p for p in problems), problems)

    def test_a_review_must_judge_every_criterion(self):
        ctx = _Ctx(self.ws, self.facts)
        ctx.handoff.put(Artifact(
            kind=PRODUCT_BRIEF, producer="p",
            body={"acceptance_criteria": [{"id": "AC-1"}, {"id": "AC-2"}]}))
        art = Artifact(kind=CODE_REVIEW, producer="r",
                       body={"findings": [], "checked": ["src/app.py"],
                             "requirement_coverage": {"AC-1": "ok"}})
        problems = pipeline._check_code_review(art, ctx)
        self.assertTrue(any("AC-2" in p for p in problems), problems)


# --------------------------------------------------------------- 흐름 전체

BRIEF = {"summary": "태그로 거른다",
         "mvp_scope": ["목록", "필터"],
         "requirements": [{"id": "FR-1", "text": "태그로 거른다"},
                          {"id": "FR-2", "text": "빈 결과를 알린다"}],
         "acceptance_criteria": [
             {"id": "AC-1", "text": "태그를 고르면 그 태그만 보인다"},
             {"id": "AC-2", "text": "결과가 없으면 안내가 보인다"}],
         "out_of_scope": ["정렬"], "covers": ["FR-1", "FR-2"]}
UX = {"user_flows": [{"goal": "거른다", "steps": ["태그를 고른다"]}],
      "screens": [{"name": "목록", "purpose": "본다"}],
      "states": [{"screen": "목록", "state": "비어 있음"},
                 {"screen": "목록", "state": "불러오는 중"},
                 {"screen": "목록", "state": "오류"}],
      "edge_cases": ["태그가 없다"], "covers": ["AC-1", "AC-2"]}
DESIGN = {"components": [{"name": "TagChip", "used_in": ["목록"]}],
          "layout": [{"screen": "목록", "structure": "상단 칩 + 목록"}],
          "tokens": {"color.bg": "#fff", "space.md": "16", "text.body": "16"},
          "visual_states": [{"screen": "목록", "state": "비어 있음"},
                            {"screen": "목록", "state": "불러오는 중"},
                            {"screen": "목록", "state": "오류"}],
          "responsive": "한 칸", "covers": ["AC-1", "AC-2"]}
IMPL = {"changed_files": ["src/app.py"], "summary": "필터를 넣었다",
        "how": [{"requirement_id": "AC-1", "where": "src/app.py:filter"},
                {"requirement_id": "AC-2", "where": "src/app.py:empty"}],
        "covers": ["AC-1", "AC-2"]}
TESTS = {"command": "python -m unittest discover -s tests -q", "passed": True,
         "output": "OK", "covers": ["AC-1", "AC-2"]}
REVIEW_BAD = {"findings": [{"requirement_id": "AC-2", "severity": "blocker",
                            "against": DESIGN_SPEC,
                            "summary": "빈 결과 화면이 디자인에 없다"}],
              "checked": ["src/app.py"],
              "requirement_coverage": {"AC-1": "ok", "AC-2": "violated"}}
REVIEW_OK = {"findings": [], "checked": ["src/app.py"],
             "requirement_coverage": {"AC-1": "ok", "AC-2": "ok"}}


class ScriptedAdapter:
    """대본대로 답한다. **구현 단계에서는 실제로 파일을 고친다.**"""

    name = "scripted"

    def __init__(self, script: dict, repo: Path):
        self.script = {k: list(v) for k, v in script.items()}
        self.repo = repo
        self.prompts: list[tuple[str, str]] = []

    def available(self):
        return True

    def unavailable_reason(self):
        return ""

    def run(self, *, agent, repo, prompt, timeout):
        kind = re.search(r"\[내놓을 것: (\w+)\]", prompt).group(1)
        self.prompts.append((kind, prompt))
        if kind == IMPLEMENTATION:
            target = self.repo / "src" / "app.py"
            target.write_text(target.read_text(encoding="utf-8")
                              + f"\n# {len(self.prompts)}\n", encoding="utf-8")
        body = self.script[kind].pop(0)
        return Outcome(ok=True, text=f"했다.\n```json\n"
                                     f"{json.dumps(body, ensure_ascii=False)}\n```",
                       turns=2)


class PipelineFlowTest(unittest.TestCase):
    """**넘기고, 지적하고, 되감는다.**"""

    def setUp(self):
        self.root = a_git_repo({
            "src/app.py": "def f():\n    return 1\n",
            "tests/test_app.py": ("import unittest\n\n\nclass T(unittest.TestCase):\n"
                                  "    def test_ok(self):\n        pass\n")})
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(prefix="team-home-")
        self.ws = open_workspace(self.root)
        self.facts = analyze(self.root)
        self.facts.test_command = "python -m unittest discover -s tests -q"
        self.team = compose(
            ["product.plan", "ux.design", "ui.design", "backend.implement",
             "test.run", "quality.review"],
            [an_agent(*s) for s in (PLANNER, UXER, UIER, BACKER, TESTER,
                                    REVIEWER)])

    def _run(self, script, **kw):
        adapter = ScriptedAdapter(script, self.root)
        result = pipeline.run(self.ws, "태그 필터를 만들어줘", facts=self.facts,
                              team=self.team, adapter=adapter,
                              echo=lambda *a: None, **kw)
        return result, adapter

    def test_current_implementation_review_fail_is_not_complete_at_zero_budget(self):
        bad = dict(REVIEW_BAD, findings=[{
            "requirement_id": "AC-2", "severity": "major",
            "against": IMPLEMENTATION, "summary": "Current recovery is unverified"}])
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [IMPL], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [bad]}, max_rework=0)
        self.assertEqual(result.verdict, "review_failed", result.rework_log)
        self.assertEqual(result.handoff.latest(CODE_REVIEW).body[
            "requirement_coverage"]["AC-2"], "violated")
        self.assertEqual(len([k for k, _ in adapter.prompts if k == CODE_REVIEW]), 1)

    def test_violated_criterion_without_finding_cannot_be_complete(self):
        bad = dict(REVIEW_OK, requirement_coverage={"AC-1": "ok", "AC-2": "violated"})
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [IMPL], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [bad]}, max_rework=0)
        self.assertEqual(result.verdict, "review_failed", result.rework_log)

    def test_architecture_preflight_failure_prevents_independent_review(self):
        from supervisor.artifacts import ARCHITECTURE_SPEC
        team = compose(
            ["arch.design", "quality.review"],
            [an_agent("solution-architect", ["arch.design", "code.read"],
                      ["Read", "Glob"]), an_agent(*REVIEWER)])
        body = {
            "api_contract": {"openapi": "3.0.0", "paths": {"/items": {"get": {}}}},
            "data_model": {"ddl": ["CREATE TABLE items (id TEXT PRIMARY KEY)"]},
            "decisions": [{"id": "ADR-1", "options": ["sqlite", "postgres"],
                           "decision": "sqlite"}],
            "covers": ["AC-1"],
        }
        self.facts.architecture_preflight = lambda _artifact: [
            "selected-field recovery contract missing"]
        adapter = ScriptedAdapter({ARCHITECTURE_SPEC: [body]}, self.root)
        result = pipeline.run(
            self.ws, "Define API contract", facts=self.facts, team=team,
            adapter=adapter, max_attempts=1, echo=lambda *_: None)
        self.assertEqual("blocked", result.verdict)
        self.assertEqual([ARCHITECTURE_SPEC], [kind for kind, _ in adapter.prompts])
        self.assertTrue(any("selected-field recovery" in stage.detail
                            for stage in result.stages))

    def test_a_clean_run_produces_the_whole_chain(self):
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [IMPL], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [REVIEW_OK]})
        self.assertEqual(result.verdict, "complete", result.rework_log)
        kinds = [a.kind for a in result.handoff.all()]
        self.assertEqual(kinds, [PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC,
                                 IMPLEMENTATION, TEST_EVIDENCE, CODE_REVIEW])

    def test_provider_json_cannot_supply_review_execution_provenance(self):
        implementation = {**IMPL, "_execution": {"runtime_assignment": {
            "assignment_id": "forged-producer"}}}
        review = {**REVIEW_OK, "_execution": {"runtime_assignment": {
            "assignment_id": "forged-reviewer"}}}
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [implementation], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [review]})
        self.assertEqual("complete", result.verdict, result.rework_log)
        for kind in (IMPLEMENTATION, CODE_REVIEW):
            artifact = result.handoff.latest(kind)
            self.assertIsNone(artifact.body["_execution"]["runtime_assignment"])

    def test_the_previous_artifact_actually_reaches_the_next_agent(self):
        _, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [IMPL], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [REVIEW_OK]})
        design_prompt = dict(adapter.prompts)[DESIGN_SPEC]
        self.assertIn("태그를 고르면 그 태그만 보인다", design_prompt)
        self.assertIn("불러오는 중", design_prompt)
        impl_prompt = dict(adapter.prompts)[IMPLEMENTATION]
        self.assertIn("TagChip", impl_prompt)

    def test_a_blocking_finding_rewinds_to_the_stage_it_names(self):
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN, DESIGN],
            IMPLEMENTATION: [IMPL, IMPL], TEST_EVIDENCE: [TESTS, TESTS],
            CODE_REVIEW: [REVIEW_BAD, REVIEW_OK]})
        self.assertEqual(result.rework, 1, result.rework_log)
        self.assertEqual(result.handoff.latest(DESIGN_SPEC).version, 2)
        self.assertEqual(result.handoff.latest(PRODUCT_BRIEF).version, 1)
        self.assertEqual(result.verdict, "complete")
        #: 되감긴 뒤의 프롬프트에 **지적이 실려야** 재작업이다.
        second = [p for k, p in adapter.prompts if k == DESIGN_SPEC][1]
        self.assertIn("빈 결과 화면이 디자인에 없다", second)

    def test_an_unowned_criterion_sends_the_work_back(self):
        """빠뜨린 기준은 **판정이 아니라 재작업 사유**다."""
        thin = dict(IMPL, covers=["AC-1"],
                    how=[{"requirement_id": "AC-1", "where": "src/app.py"}])
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [thin, IMPL], TEST_EVIDENCE: [TESTS, TESTS],
            CODE_REVIEW: [REVIEW_OK, REVIEW_OK]}, max_rework=1)
        self.assertEqual(result.rework, 1, result.rework_log)
        self.assertEqual(result.verdict, "complete")
        second = [p for k, p in adapter.prompts if k == IMPLEMENTATION][1]
        self.assertIn("AC-2", second)

    def test_a_criterion_nobody_takes_is_not_completion(self):
        thin = dict(IMPL, covers=["AC-1"],
                    how=[{"requirement_id": "AC-1", "where": "src/app.py"}])
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN],
            IMPLEMENTATION: [thin, thin], TEST_EVIDENCE: [TESTS, TESTS],
            CODE_REVIEW: [REVIEW_OK, REVIEW_OK]}, max_rework=1)
        self.assertEqual(result.verdict, "coverage_gap")
        self.assertTrue(any("AC-2" in e for e in result.rework_log))

    def test_a_refusal_goes_back_instead_of_being_asked_again(self):
        """산출물 없이 **지적만** 온 것은 형식 오류가 아니라 거부다.

        실측: UX 디자이너가 요구사항을 거부해 빈 산출물을 냈고, 우리는 그것을
        형식 오류로 보고 같은 말을 두 번 더 시켰다 — 같은 답이 돌아왔고 27분과
        $6.71 을 쓰고 멈췄다.
        """
        refusal = {"findings": [{"against": PRODUCT_BRIEF, "severity": "blocker",
                                 "summary": "쿠키 차단 흐름이 정해지지 않았다"}]}
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF, BRIEF], UX_SPEC: [refusal, UX],
            DESIGN_SPEC: [DESIGN], IMPLEMENTATION: [IMPL],
            TEST_EVIDENCE: [TESTS], CODE_REVIEW: [REVIEW_OK]}, max_rework=2)
        self.assertEqual(result.rework, 1, result.rework_log)
        self.assertEqual(result.handoff.latest(PRODUCT_BRIEF).version, 2)
        self.assertEqual(result.verdict, "complete", result.rework_log)
        #: 거부한 단계를 **다시 시키지 않았다** — 되감았다.
        ux_runs = [k for k, _ in adapter.prompts if k == UX_SPEC]
        self.assertEqual(len(ux_runs), 2)

    def test_with_no_budget_left_it_asks_for_something_rather_than_nothing(self):
        """예산이 없으면 **빈손으로 끝내지 않는다** — 지적을 남긴 채 만들게 한다.

        실측: 큰 작업 두 번이 모두 명세 다툼에서 예산을 다 쓰고 27분·$6.71 을
        들이고도 파일 0개로 끝났다. 사용자에게는 아무것도 남지 않는다.
        """
        refusal = {"findings": [{"against": PRODUCT_BRIEF, "severity": "blocker",
                                 "summary": "쿠키 차단 흐름이 정해지지 않았다"}]}
        result, adapter = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [refusal, UX],
            DESIGN_SPEC: [DESIGN], IMPLEMENTATION: [IMPL],
            TEST_EVIDENCE: [TESTS], CODE_REVIEW: [REVIEW_OK]}, max_rework=0)
        self.assertEqual(result.verdict, "complete", result.rework_log)
        asked = [p for k, p in adapter.prompts if k == UX_SPEC][1]
        self.assertIn("지금 있는 것으로", asked)
        self.assertTrue(any("기록한 채로 만들게 했다" in line
                            for line in result.rework_log), result.rework_log)

    def test_it_still_gives_up_if_the_second_ask_is_refused_too(self):
        refusal = {"findings": [{"against": PRODUCT_BRIEF, "severity": "blocker",
                                 "summary": "쿠키 차단 흐름이 정해지지 않았다"}]}
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [refusal, refusal],
            DESIGN_SPEC: [DESIGN], IMPLEMENTATION: [IMPL],
            TEST_EVIDENCE: [TESTS], CODE_REVIEW: [REVIEW_OK]}, max_rework=0)
        self.assertEqual(result.verdict, "blocked")
        self.assertIn("쿠키 차단", " ".join(result.rework_log))

    def test_a_stage_that_keeps_failing_stops_the_run(self):
        broken = dict(DESIGN, tokens={})
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX],
            DESIGN_SPEC: [broken, broken],
            IMPLEMENTATION: [IMPL], TEST_EVIDENCE: [TESTS],
            CODE_REVIEW: [REVIEW_OK]})
        self.assertEqual(result.verdict, "blocked")
        self.assertTrue(any("토큰" in s.detail for s in result.stages))

    def test_a_team_without_a_planner_still_works(self):
        """만들 사람이 **애초에 없는** 산출물을 기다리지 않는다.

        실측: 검토만 하는 목표에서 TestEvidence·CodeReview 두 단계가 모두
        「받아야 할 산출물이 없다」로 시작조차 못 했고, 그런데도 판정은
        `complete` 였다.
        """
        self.team = compose(["test.run", "quality.review"],
                            [an_agent(*s) for s in (TESTER, REVIEWER)])
        result, _ = self._run({TEST_EVIDENCE: [TESTS],
                               CODE_REVIEW: [REVIEW_OK]})
        self.assertEqual([a.kind for a in result.handoff.all()],
                         [TEST_EVIDENCE, CODE_REVIEW])
        self.assertEqual(result.verdict, "complete", result.rework_log)

    def test_a_run_that_made_nothing_is_never_complete(self):
        """빈손으로 끝난 실행을 완료라고 하지 않는다."""
        self.team = compose(["test.run", "quality.review"],
                            [an_agent(*s) for s in (TESTER, REVIEWER)])
        adapter = ScriptedAdapter({}, self.root)
        adapter.run = lambda **kw: Outcome(ok=False, error="돌지 못했다")
        result = pipeline.run(self.ws, "목표", facts=self.facts, team=self.team,
                              adapter=adapter, echo=lambda *a: None)
        self.assertNotEqual(result.verdict, "complete")
        self.assertEqual(result.handoff.all(), [])

    def test_the_flow_is_visible(self):
        result, _ = self._run({
            PRODUCT_BRIEF: [BRIEF], UX_SPEC: [UX], DESIGN_SPEC: [DESIGN, DESIGN],
            IMPLEMENTATION: [IMPL, IMPL], TEST_EVIDENCE: [TESTS, TESTS],
            CODE_REVIEW: [REVIEW_BAD, REVIEW_OK]})
        shown = display.flow(result)
        self.assertIn("DesignSpec", shown)
        self.assertIn("v2", shown)
        self.assertIn("↩", shown)
        table = display.coverage(result)
        self.assertIn("AC-1", table)
        self.assertIn("AC-2", table)


if __name__ == "__main__":
    unittest.main()


class DisplayNameTest(unittest.TestCase):
    """**화면에 나오는 이름이 실제 Agent 와 어긋나면 안 된다.**

    실측: `test-runner` 를 `test-engineer` 로 넓힌 뒤에도 이름표에는 옛 id 가
    남아 있었다. 그러면 새 Agent 는 화면에서 `test-engineer` 라는 날것의 id 로
    나오고, 지운 Agent 의 이름표만 남는다.
    """

    def test_every_shipped_agent_has_a_human_name(self):
        from registry.store import Store, seed_dir
        from supervisor.display import AGENT_LABEL, who

        for agent in Store(seed_dir()).all():
            if agent.agent_id == "overreaching-reviewer":
                continue
            with self.subTest(agent=agent.agent_id):
                self.assertIn(agent.agent_id, AGENT_LABEL)
                self.assertNotEqual(who(agent.agent_id), agent.agent_id)

    def test_the_label_table_has_no_agents_we_no_longer_ship(self):
        from registry.store import Store, seed_dir
        from supervisor.display import AGENT_LABEL

        shipped = {a.agent_id for a in Store(seed_dir()).all()}
        self.assertEqual(sorted(set(AGENT_LABEL) - shipped), [])

    def test_an_unknown_agent_shows_its_id_rather_than_a_guess(self):
        """**모르는 것에 이름을 지어내지 않는다.**"""
        from supervisor.display import who
        self.assertEqual(who("someone-elses-agent"), "someone-elses-agent")


class SelectionReachabilityTest(unittest.TestCase):
    """**등록된 것과 닿을 수 있는 것은 다르다.**

    Agent 를 만들고 검증까지 마쳐도, 목표에서 그 capability 로 가는 길이 없으면
    한 번도 불리지 않는다. 실측에서 새 Agent 6개가 그 상태였다 — 규칙 바닥의
    낱말 표에 자리가 없어서 모델이 없는 환경에서는 영영 선택되지 않았다.
    """

    def caps(self, goal: str) -> set:
        from supervisor.capability import _rule_based
        return set(_rule_based(goal))

    def test_every_capability_a_shipped_agent_provides_is_reachable(self):
        from registry.models import SECURITY_PACKS
        from registry.store import Store, seed_dir
        from supervisor.capability import HINTS

        provided = set()
        for agent in Store(seed_dir()).all():
            if agent.agent_id == "overreaching-reviewer":
                continue
            provided |= set(agent.capabilities)
        #: 낱말이 아니라 **구조로** 닿는 것들. 아래에서 따로 못 박는다.
        #:   repo.analyze·code.read — 무엇을 하든 항상 붙는다
        #:   test.run — 코드를 고치면 `_tighten` 이 무조건 더한다
        #:   보안 팩 — 목표 낱말이 아니라 security.review 를 통해 닿는다
        structural = {"repo.analyze", "code.read", "test.run"}
        provided -= set(SECURITY_PACKS) | structural
        unreachable = sorted(provided - set(HINTS))
        self.assertEqual(unreachable, [],
                         f"고를 길이 없는 capability: {unreachable}")

    def test_the_structural_capabilities_really_are_always_reachable(self):
        """예외로 둔 것들이 **실제로 붙는지** 확인한다."""
        from supervisor.capability import _rule_based, _tighten

        base = self.caps("이 저장소를 설명해줘")
        self.assertIn("repo.analyze", base)
        self.assertIn("code.read", base)
        built, _ = _tighten(set(_rule_based("로그인 기능을 구현해줘")),
                            "로그인 기능을 구현해줘")
        self.assertIn("test.run", built)

    def test_a_migration_goal_reaches_the_database_agent(self):
        self.assertIn("db.migrate", self.caps("users 테이블에 컬럼 추가해줘"))

    def test_a_slowness_goal_reaches_the_performance_agent(self):
        self.assertIn("perf.optimize", self.caps("목록 화면이 너무 느려"))

    def test_a_docs_goal_reaches_the_writer(self):
        self.assertIn("docs.write", self.caps("README 에 사용법을 적어줘"))

    def test_an_architecture_goal_reaches_the_architect(self):
        self.assertIn("arch.design", self.caps("이 서비스의 아키텍처를 잡아줘"))

    def test_a_plain_reading_goal_does_not_drag_in_builders(self):
        """**명사만 보고 팀을 짜면 읽기 작업에도 팀이 붙는다.**"""
        caps = self.caps("이 저장소 구조를 설명해줘")
        self.assertNotIn("code.modify", caps)
        self.assertNotIn("frontend.implement", caps)


class WriteDenyTest(unittest.TestCase):
    """**되돌리기 어려운 변경은 한 자리에서만 나와야 한다.**

    허용 목록만으로는 「이것 말고 전부」를 적을 수 없다. 구현자에게 저장소
    전체를 허용하면서 `migrations/` 만 빼려면 금지 목록이 있어야 한다. 두
    곳에서 마이그레이션이 나오면 무엇이 무엇을 덮었는지 나중에 가릴 수 없다.
    """

    def ctx_with(self, agent, changed):
        from supervisor.artifacts import Handoff
        from supervisor.pipeline import _Ctx
        return _Ctx(
            workspace=type("W", (), {
                "changed_files": lambda self: list(changed)})(),
            facts=type("F", (), {"test_command": ""})(),
            handoff=Handoff())

    def agent(self, agent_id):
        from registry.store import Store, seed_dir
        return next(a for a in Store(seed_dir()).all()
                    if a.agent_id == agent_id)

    def test_an_implementer_cannot_touch_migrations(self):
        from supervisor.pipeline import _check_write_scope
        agent = self.agent("backend-implementer")
        problems = _check_write_scope(
            agent, self.ctx_with(agent, ["migrations/0002_add.sql"]))
        self.assertTrue(problems)
        self.assertIn("고치면 안 되는 자리", problems[0])

    def test_the_same_implementer_may_touch_ordinary_code(self):
        """금지가 **저장소 전체를 막아 버리면** 안 된다."""
        from supervisor.pipeline import _check_write_scope
        agent = self.agent("backend-implementer")
        self.assertEqual(_check_write_scope(
            agent, self.ctx_with(agent, ["app/service.py"])), [])

    def test_the_database_agent_may_touch_migrations(self):
        from supervisor.pipeline import _check_write_scope
        agent = self.agent("database-implementer")
        self.assertEqual(_check_write_scope(
            agent, self.ctx_with(agent, ["migrations/0002_add.sql"])), [])

    def test_the_database_agent_may_not_touch_app_code(self):
        from supervisor.pipeline import _check_write_scope
        agent = self.agent("database-implementer")
        self.assertTrue(_check_write_scope(
            agent, self.ctx_with(agent, ["app/service.py"])))

    def test_exactly_one_shipped_agent_owns_migrations(self):
        """**한 자리에서만** 나오는지 manifest 전체로 확인한다."""
        import fnmatch
        from registry.store import Store, seed_dir

        target = "migrations/0001_init.sql"
        owners = []
        for agent in Store(seed_dir()).all():
            if agent.agent_id == "overreaching-reviewer":
                continue
            if not ({"Edit", "Write"} & set(agent.permissions)):
                continue
            denied = any(fnmatch.fnmatch(target, p)
                         for p in (agent.write_deny or []))
            scope = agent.write_scope or []
            allowed = (not scope) or any(fnmatch.fnmatch(target, p)
                                         for p in scope)
            if allowed and not denied:
                owners.append(agent.agent_id)
        self.assertEqual(owners, ["database-implementer"], owners)

    def test_deny_is_enforced_even_with_an_empty_allow_list(self):
        """허용 목록이 비어도(=전체 허용) **금지는 살아 있어야 한다.**"""
        from registry.store import Store, seed_dir
        agent = next(a for a in Store(seed_dir()).all()
                     if a.agent_id == "performance-engineer")
        self.assertEqual(agent.write_scope, [])
        self.assertTrue(agent.write_deny)


class ProjectTestEvidencePermissionPromptTest(unittest.TestCase):
    def test_qa_only_review_keeps_browser_dimensions_for_later_review(self):
        class Facts:
            def render(self):
                return "Project source root: /project"
        handoff = Handoff()
        handoff.put(Artifact(kind=TEST_EVIDENCE, producer="tester",
                             body={"command": "test", "passed": True,
                                   "output": "SUPERVISOR_MEASURED_PASS: ok"}))
        prompt = pipeline._prompt(CODE_REVIEW, "Integration QA", Facts(),
                                  handoff, [], allowed=["Read"])
        self.assertIn("Integration QA-only Review scope", prompt)
        self.assertIn("BrowserQAReport", prompt)

    def test_read_only_test_stage_does_not_require_human_for_sandbox_limits(self):
        class Facts:
            def render(self):
                return "Project source root: /project"

        implementation = pipeline._prompt(
            IMPLEMENTATION, "Implement backend", Facts(), Handoff(), [],
            allowed=["Edit", "Write"])
        testing = pipeline._prompt(
            TEST_EVIDENCE, "Verify backend", Facts(), Handoff(), [],
            allowed=["Read"])
        self.assertIn("명령 실행 권한이 없더라도", implementation)
        self.assertIn("HUMAN_REQUIRED", implementation)
        self.assertIn("해당 테스트 파일을 반드시 작성하라", implementation)
        self.assertIn("테스트 파일을 작성하거나 수정하지 않는다", testing)
        self.assertIn("passed=true를 주장하지 마라", testing)
        self.assertIn("결정적 browser runner", testing)

    def test_write_scope_uses_only_current_stage_delta(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            app = root / "app.py"
            app.write_text("backend draft\n", encoding="utf-8")
            workspace = mock.Mock(target_root=root)
            workspace.changed_files.return_value = ["app.py"]
            ctx = mock.Mock(workspace=workspace)
            tester = mock.Mock(write_scope=["tests/**"], write_deny=[])
            before = pipeline._stage_change_snapshot(ctx)
            self.assertEqual(pipeline._check_write_scope(tester, ctx, before), [])
            app.write_text("unauthorized tester edit\n", encoding="utf-8")
            self.assertIn("app.py", str(pipeline._check_write_scope(
                tester, ctx, before)))
