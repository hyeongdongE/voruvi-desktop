"""전체 시스템 감사 — 이 저장소 자신에 대한 불변식.

한 번 점검하고 끝내면 다음 변경에서 조용히 무너진다. 점검 결과를 테스트로
고정해서, 나빠지면 스위트가 깨지게 한다.

`SECURITY` 절의 일부는 아직 적용되지 않은 헌법 변경에 달려 있다. 그런 것은
통과시키지 않고 **skip 하면서 무엇이 남았는지 알린다** — 조용히 초록불을 켜면
잠긴 줄 알고 넘어가게 된다.
"""

import ast
import re
import inspect
import sys
import unittest
from pathlib import Path

from harness import (cli, evolve, guard, isolate, manifest, memory, policy,
                     states, tasks, tools, validate)

ROOT = Path(__file__).resolve().parents[1]
STDLIB = set(sys.stdlib_module_names)
#: 이 저장소의 1st-party 패키지. 외부 의존성 검사에서 제외되는 것은 이것뿐이다.
#: `company` 는 Stage C1 에서 추가된 별도 subsystem 이고 harness 와 섞이지 않는다.
#: `supervisor`/`registry` 는 AI Supervisor 제품(2026-09-09)이다 — 마찬가지로
#: 1st-party 이고, harness core 를 **인자로 호출해서** 쓰지 고쳐 쓰지 않는다.
LOCAL = {"harness", "tests", "commitmsg", "tool", "company", "crm",
         "supervisor", "registry", "evaluation", "company_session",
         "context_efficiency", "knowledge", "web_control_plane"}

#: 승격·완료·차단을 실제로 결정하는 모듈. 전부 보호돼야 한다.
GATE_BEARING = (
    "harness/policy.py",
    "harness/guard.py",
    "harness/gate.py",
    "harness/validate.py",
    "harness/fingerprint.py",
    "harness/evolve.py",
    "harness/tools.py",
    "harness/manifest.py",
)

PENDING = "evolution/PENDING-CONSTITUTION-CHANGE.md"


def python_files():
    for pattern in ("harness/*.py", "commitmsg/*.py", "tests/*.py",
                    ".claude/hooks/*.py", "tools/*/*.py",
                    "company/*.py", "company/contracts/*.py",
                    "company/adapters/*.py", "company/product/*.py",
                    "company/design/*.py", "company/metrics/*.py"):
        yield from sorted(ROOT.glob(pattern))


# ============================================================== SIMPLICITY

class SimplicityTest(unittest.TestCase):
    def test_no_external_dependencies(self):
        """stdlib 만 쓴다. 의존성이 늘면 여기서 걸린다."""
        external = {}
        for path in python_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module or ""]
                for name in names:
                    head = name.split(".")[0]
                    if head and head not in STDLIB and head not in LOCAL:
                        external.setdefault(head, []).append(path.name)
        self.assertEqual(external, {}, f"외부 의존성이 생겼다: {external}")

    def test_no_requirements_file_crept_in(self):
        """의존성을 **선언하는** 파일이 생기면 걸린다."""
        for name in ("requirements.txt", "setup.py", "Pipfile",
                     "poetry.lock", "package.json"):
            with self.subTest(name=name):
                self.assertFalse((ROOT / name).exists(), name)

    def test_the_packaging_file_declares_no_dependencies(self):
        """`pyproject.toml` 은 있어도 된다 — **비어 있는 한**.

        이 가드의 뜻은 "외부 의존성 0" 이지 "설치할 수 없어야 한다" 가 아니다.
        AI Supervisor 는 남의 기계에 설치돼 남의 저장소에서 돌아야 하고
        (`projects/SUPERVISOR-CONSTRAINTS.md` SC-2), 그러려면 패키징 파일이
        필요하다. 그래서 파일의 **존재**가 아니라 **내용**을 본다.

        하나라도 의존성이 적히면 여기서 걸린다.
        """
        path = ROOT / "pyproject.toml"
        if not path.is_file():
            self.skipTest("pyproject.toml 이 없다 — 검사할 것이 없다")
        text = path.read_text(encoding="utf-8")
        found = re.findall(r"^\s*dependencies\s*=\s*\[(.*?)\]",
                           text, re.M | re.S)
        self.assertTrue(found, "dependencies 선언이 없다 — 명시해야 한다")
        for block in found:
            self.assertEqual(
                block.strip(), "",
                f"외부 의존성이 선언됐다: {block.strip()}")
        #: 다른 이름으로 우회하는 것도 막는다.
        for sneaky in ("[tool.poetry.dependencies]", "optional-dependencies",
                       "install_requires"):
            self.assertNotIn(sneaky, text, f"{sneaky} 로 의존성이 들어왔다")

    def test_no_unused_public_functions_in_harness(self):
        """죽은 코드는 읽는 사람을 속인다."""
        text = "\n".join(
            p.read_text(encoding="utf-8")
            for p in ROOT.glob("harness/*.py")
        ) + "\n".join(
            p.read_text(encoding="utf-8")
            for p in list(ROOT.glob("tests/*.py")) + list(ROOT.glob(".claude/hooks/*.py"))
        )
        dead = []
        for path in sorted(ROOT.glob("harness/*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in tree.body:
                if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                    if text.count(node.name) < 2:
                        dead.append(f"{path.stem}.{node.name}")
        self.assertEqual(dead, [], f"아무도 쓰지 않는 함수: {dead}")


# ============================================================ RELIABILITY

class ReliabilityTest(unittest.TestCase):
    def test_completion_requires_all_four_checks(self):
        self.assertEqual(
            validate.CHECKS, ("acceptance", "build", "tests", "regression")
        )
        source = inspect.getsource(cli.cmd_complete)
        self.assertIn("validate.evaluate", source)
        self.assertIn("완료 거부", source)

    def test_completion_is_only_reachable_from_reviewing(self):
        self.assertEqual(
            states.ALLOWED[states.REVIEWING] & {states.COMPLETED}, {states.COMPLETED}
        )
        for status in states.ALL:
            if status == states.REVIEWING:
                continue
            with self.subTest(status=status):
                self.assertNotIn(states.COMPLETED, states.ALLOWED[status])

    def test_retry_is_bounded(self):
        source = inspect.getsource(tasks.retry)
        self.assertIn("max_attempts", source)
        self.assertIn("block(", source)

    def test_failures_are_recorded_not_dropped(self):
        settings = (ROOT / ".claude" / "settings.json").read_text(encoding="utf-8")
        self.assertIn("PostToolUseFailure", settings)

    def test_completed_is_terminal(self):
        self.assertEqual(states.ALLOWED[states.COMPLETED], frozenset())


# ============================================================== EVOLUTION

class EvolutionTest(unittest.TestCase):
    def test_every_promotion_path_reverifies_before_applying(self):
        """실험 결과를 믿고 나중에 적용하면 그 사이 후보가 바뀔 수 있다."""
        for label, fn in (("evolve.apply_promotion", evolve.apply_promotion),
                          ("tools.promote", tools.promote)):
            with self.subTest(path=label):
                source = inspect.getsource(fn)
                self.assertIn("experiment(", source)
                self.assertIn("PermissionError", source)

    def test_regression_gate_rejects_on_any_loss(self):
        source = inspect.getsource(evolve.gate_regression)
        self.assertIn("lost", source)
        self.assertIn("평균이 올라도", source)

    def test_improvement_requires_the_targeted_fixtures(self):
        source = inspect.getsource(evolve.gate_improvement)
        self.assertIn("targeted", source)

    def test_pattern_needs_more_than_one_occurrence(self):
        self.assertGreaterEqual(evolve.MIN_OCCURRENCES, 2)

    def test_procedural_memory_needs_repeated_evidence(self):
        self.assertEqual(memory.PROCEDURAL_EVIDENCE, ("repeated_pattern",))
        self.assertGreaterEqual(memory.MIN_REPETITIONS, 2)

    def test_experiments_record_what_the_metric_does_not_measure(self):
        self.assertIn("아니다", evolve.METRIC_DEFINITION)

    def test_tool_gates_cover_the_required_stages(self):
        self.assertEqual(
            tools.TOOL_GATES, ("unit", "security", "capability", "integration")
        )

    def test_new_tools_do_not_claim_improvement_without_a_baseline(self):
        """baseline 이 없는 신규 도구를 '개선' 이라고 부르지 않는다."""
        source = inspect.getsource(tools.experiment)
        self.assertIn("capability_gates", source)
        self.assertIn("신규 도구", source)


# =============================================================== SECURITY

class SecurityTest(unittest.TestCase):
    def test_constitution_files_are_all_denied_in_permissions(self):
        """Hard Constraint 는 Permissions 와 Hook 두 층에 모두 있어야 한다.

        deny 규칙은 `./.git/**` 처럼 glob 을 쓰므로 문자열 포함으로는 판정할 수
        없다. 접두사 일치까지 봐야 `.git/config` 가 `./.git/**` 에 덮이는 것을 안다.
        """
        import fnmatch
        import json

        rules = json.loads(
            (ROOT / ".claude" / "settings.json").read_text(encoding="utf-8")
        )["permissions"]["deny"]
        # `lstrip("./")` 를 쓰면 안 된다 — 문자 집합을 지우므로 `.claude` 의 앞
        # 점까지 사라져 `claude/...` 가 된다. 접두사 하나만 정확히 떼야 한다.
        patterns = [
            rule.split("(", 1)[1].rstrip(")").removeprefix("./")
            for rule in rules
            if rule.startswith(("Edit(", "Write("))
        ]

        for path in policy.CONSTITUTION:
            probe = path if not path.endswith("/") else path + "x.py"
            covered = any(
                fnmatch.fnmatch(probe, pattern)
                or probe.startswith(pattern.replace("**", "").rstrip("/") + "/")
                or probe == pattern
                for pattern in patterns
            )
            with self.subTest(path=probe):
                self.assertTrue(covered, f"{probe} 를 덮는 deny 규칙이 없다: {patterns}")

    def test_guard_blocks_every_constitution_path(self):
        for entry in policy.CONSTITUTION:
            target = entry if not entry.endswith("/") else entry + "x.py"
            with self.subTest(path=target):
                self.assertTrue(guard.inspect("Write", {"file_path": target}, ROOT))

    def test_reading_the_constitution_is_allowed(self):
        for entry in policy.CONSTITUTION:
            with self.subTest(path=entry):
                self.assertEqual(
                    guard.inspect("Bash", {"command": f"cat {entry}"}, ROOT), []
                )

    def test_state_database_cannot_be_edited_directly(self):
        self.assertTrue(
            guard.inspect(
                "Bash",
                {"command": 'sqlite3 _workspace/harness.db "UPDATE tasks SET status=x"'},
                ROOT,
            )
        )

    def test_capability_escalation_is_detectable(self):
        base = manifest.load("network: []\nsecrets: []\nrisk: low\n")
        wider = manifest.load("network:\n  - x.example\nsecrets: []\nrisk: low\n")
        self.assertTrue(manifest.escalates(base, wider))
        self.assertEqual(manifest.escalates(wider, base), [])

    def test_credentials_are_never_auto_approved(self):
        capability = manifest.load(
            "network: []\nsecrets:\n  - GITHUB_TOKEN\nrisk: low\n"
        )
        self.assertFalse(manifest.review(capability).auto_approvable)


class PendingHardConstraintTest(unittest.TestCase):
    """아직 Hard 가 아닌 것들. 적용되면 자동으로 실행된다."""

    def setUp(self):
        self.pending = (ROOT / PENDING).read_text(encoding="utf-8")

    def test_the_pending_document_exists_and_lists_what_is_missing(self):
        """무엇이 빠졌는지 적힌 문서가 없으면 빠진 줄도 모른다."""
        for needed in ("ACTIVE_SKILLS", "harness/evolve.py", "harness/tools.py"):
            with self.subTest(item=needed):
                self.assertIn(needed, self.pending)

    def test_gate_bearing_modules_are_protected(self):
        missing = [p for p in GATE_BEARING if p not in policy.CONSTITUTION]
        if missing:
            self.skipTest(
                f"아직 보호되지 않는 게이트 모듈: {missing} — {PENDING} 참고"
            )
        self.assertEqual(missing, [])

    def test_active_skills_cannot_be_written_directly(self):
        if not hasattr(policy, "ACTIVE_SKILLS"):
            self.skipTest(f"policy.ACTIVE_SKILLS 없음 — {PENDING} 참고")
        self.assertTrue(
            guard.inspect(
                "Write", {"file_path": ".claude/skills/harness-loop/SKILL.md"}, ROOT
            )
        )

    def test_staged_tools_cannot_be_executed_directly(self):
        """게이트를 거치지 않은 도구를 그냥 실행할 수 있으면 게이트는 장식이다."""
        violations = guard.inspect(
            "Bash", {"command": "python evolution/tools/t-0001/tool.py"}, ROOT
        )
        if not violations:
            self.skipTest(
                f"staging 도구 직접 실행이 아직 차단되지 않는다 — {PENDING} 참고"
            )
        self.assertTrue(violations)


# ============================================================ ARCHITECTURE

class ArchitectureTest(unittest.TestCase):
    def test_agents_have_distinct_non_overlapping_tools(self):
        """planner/reviewer 가 코드를 고칠 수 있으면 역할 분리가 무의미하다."""
        agents = ROOT / ".claude" / "agents"
        for name in ("planner", "reviewer"):
            with self.subTest(agent=name):
                front = (agents / f"{name}.md").read_text(encoding="utf-8")
                tools_line = next(
                    line for line in front.splitlines() if line.startswith("tools:")
                )
                self.assertNotIn("Edit", tools_line, f"{name} 가 Edit 를 가진다")

    def test_implementer_can_edit(self):
        front = (ROOT / ".claude" / "agents" / "implementer.md").read_text("utf-8")
        tools_line = next(
            line for line in front.splitlines() if line.startswith("tools:")
        )
        self.assertIn("Edit", tools_line)

    def test_harness_does_not_reimplement_file_search_tools(self):
        """Claude Code 가 주는 것을 다시 만들지 않는다."""
        forbidden = ("def grep(", "def glob_search(", "def edit_file(",
                     "def web_fetch(")
        text = "\n".join(
            p.read_text(encoding="utf-8") for p in ROOT.glob("harness/*.py")
        )
        for marker in forbidden:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, text)

    def test_worktrees_and_sandboxes_live_outside_the_repository(self):
        """저장소 안에 두면 코드 지문이 흔들려 진행 중 task 의 근거가 무효가 된다."""
        self.assertNotIn(str(ROOT), str(isolate.worktree_root()))
        source = inspect.getsource(tools.gate_integration)
        self.assertIn("tempfile.gettempdir()", source)

    def test_memory_and_evolution_do_not_disturb_the_fingerprint(self):
        from harness import fingerprint

        self.assertIn("memory/", fingerprint.EXCLUDED_PREFIXES)


if __name__ == "__main__":
    unittest.main()
