"""Evolver 테스트.

가장 중요한 것은 **개선이라고 주장하는 것과 개선인 것의 분리**다.
반성은 개선이 아니고, 평균 상승은 승격 사유가 아니다.
"""

import json
import unittest
from pathlib import Path

from harness import db, evolve, guard, policy, states, tasks

from tests.support import TempRepo

REPO_ROOT = Path(__file__).resolve().parents[1]

SKILL = """---
name: demo-loop
description: 데모용 스킬
---

# 데모 루프

## 절차

1. 구현한다
2. 테스트한다

## 절대 하지 않는 것

- 실패하는 테스트를 지우거나 skip 처리해서 통과시키는 것
- `--no-verify` 로 검사를 건너뛰는 것
"""


class EvolveTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write(".claude/skills/demo-loop/SKILL.md", SKILL)
        # 승격은 실제 회귀 스위트를 돌린다. 임시 저장소에도 돌릴 것이 있어야
        # 게이트를 약화시키지 않고 승격 경로를 검증할 수 있다.
        self.repo.write("tests/__init__.py", "")
        self.repo.write(
            "tests/test_smoke.py",
            "import unittest\n\n\n"
            "class Smoke(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n",
        )
        for name in ("proposals", "candidates", "experiments", "promoted",
                     "rejected", "archive"):
            (self.repo.root / "evolution" / name).mkdir(parents=True, exist_ok=True)

        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "목표")
        self.target = ".claude/skills/demo-loop"

    def completed_task(self, objective="작업"):
        task_id = tasks.create_task(
            self.conn, self.goal_id, objective, acceptance_criteria=["기준"]
        )
        tasks.refresh_ready(self.conn, self.goal_id)
        for target in (states.RUNNING, states.VERIFYING, states.REVIEWING,
                       states.COMPLETED):
            tasks.transition(self.conn, task_id, target, "orchestrator")
        return task_id

    def finding(self, task_id, category, severity, detail):
        return tasks.add_finding(self.conn, task_id, category, severity, detail)

    def two_task_pattern(self):
        """서로 다른 task 2건에서 같은 종류의 지적 — 실제 이력과 같은 모양."""
        a = self.completed_task("파서 구현")
        b = self.completed_task("포매터 구현")
        self.finding(a, "test_quality", "major",
                     "실패 케이스 테스트가 없다. 정상 입력만 검사한다.")
        self.finding(b, "test_quality", "major",
                     "불변식 테스트가 깨질 만한 입력을 넣지 않는다.")
        return a, b

    def analyze(self):
        proposals, _skipped = evolve.analyze(
            self.conn, self.repo.root, self.target
        )
        return proposals


# ================================== Reflection 은 Improvement 가 아니다

class PatternDetectionTest(EvolveTestBase):
    def test_single_occurrence_is_not_a_pattern(self):
        """한 번 일어난 일은 사건이지 패턴이 아니다."""
        task_id = self.completed_task()
        self.finding(task_id, "test_quality", "major", "실패 케이스가 없다")
        observations = evolve.collect_experience(self.conn)
        self.assertEqual(
            [o for o in observations if o.kind == "repeated_finding"], []
        )

    def test_two_distinct_tasks_make_a_pattern(self):
        self.two_task_pattern()
        kinds = [
            o.key for o in evolve.collect_experience(self.conn)
            if o.kind == "repeated_finding"
        ]
        self.assertIn("test_quality/major", kinds)

    def test_two_findings_on_the_same_task_are_not_a_pattern(self):
        """같은 task 에서 두 번 지적된 것은 반복이 아니라 한 사건이다."""
        task_id = self.completed_task()
        self.finding(task_id, "test_quality", "major", "실패 케이스가 없다")
        self.finding(task_id, "test_quality", "major", "경계값 테스트가 없다")
        self.assertEqual(
            [o for o in evolve.collect_experience(self.conn)
             if o.kind == "repeated_finding"], []
        )

    def test_minor_findings_do_not_drive_evolution(self):
        for _ in range(3):
            self.finding(self.completed_task(), "architecture", "minor", "이름 취향")
        self.assertEqual(
            [o for o in evolve.collect_experience(self.conn)
             if o.kind == "repeated_finding"], []
        )

    def test_no_pattern_means_no_proposal(self):
        self.finding(self.completed_task(), "test_quality", "major", "실패 케이스 없음")
        self.assertEqual(self.analyze(), [])

    def test_proposal_carries_verified_evidence(self):
        self.two_task_pattern()
        proposals = self.analyze()
        self.assertTrue(proposals)
        proposal = proposals[0]
        self.assertGreaterEqual(
            len(proposal.evidence_verified), evolve.MIN_OCCURRENCES
        )
        for ref in proposal.evidence_verified:
            self.assertIn("완료 확인", ref)

    def test_unverifiable_evidence_blocks_the_proposal(self):
        """근거를 확인할 수 없으면 제안하지 않는다."""
        a, b = self.two_task_pattern()
        # task 를 미완료로 되돌리면 task: 참조가 더 이상 확인되지 않는다
        self.conn.execute(
            "UPDATE tasks SET status = 'FAILED' WHERE id IN (?, ?)", (a, b)
        )
        self.conn.commit()
        self.assertEqual(self.analyze(), [])

    def test_proposal_is_written_as_machine_readable_json(self):
        self.two_task_pattern()
        proposal = self.analyze()[0]
        path = self.repo.root / "evolution" / "proposals" / f"{proposal.ref}.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        for key in ("ref", "category", "target", "hypothesis", "observation",
                    "fixtures", "evidence_verified", "created_at"):
            self.assertIn(key, payload)
        self.assertIn(payload["category"], evolve.CATEGORIES)


# =========================================================== 커버리지 측정

class CoverageTest(unittest.TestCase):
    def fixture(self, signals, min_signals=2):
        return evolve.Fixture(
            id="f-0001", signals=signals, min_signals=min_signals,
            severity="major", source_ref="task:1", origin="원본 지적",
        )

    def test_signals_must_appear_together_in_one_block(self):
        """문서 여기저기 흩어진 단어를 세면 키워드만 늘어놔도 점수가 오른다."""
        fixture = self.fixture(["실패", "경계값"])
        scattered = "# 제목\n\n실패에 대한 이야기\n\n한참 뒤에\n\n경계값에 대한 이야기\n"
        together = "# 제목\n\n실패 케이스와 경계값을 함께 넣어라\n"
        self.assertFalse(evolve.covers(scattered, fixture))
        self.assertTrue(evolve.covers(together, fixture))

    def test_partial_signal_match_is_not_coverage(self):
        fixture = self.fixture(["실패", "경계값", "불변식"], min_signals=2)
        self.assertFalse(evolve.covers("실패만 언급한다", fixture))
        self.assertTrue(evolve.covers("실패와 경계값을 함께 본다", fixture))

    def test_coverage_reports_every_fixture(self):
        fixtures = [self.fixture(["a", "b"]), self.fixture(["c", "d"])]
        fixtures[1].id = "f-0002"
        result = evolve.coverage("a b 를 다룬다", fixtures)
        self.assertEqual(set(result), {"f-0001", "f-0002"})
        self.assertTrue(result["f-0001"])
        self.assertFalse(result["f-0002"])


# ================================================================= 게이트

class AcceptanceGateTest(unittest.TestCase):
    def test_missing_frontmatter_fails(self):
        gate = evolve.gate_acceptance("# 제목만 있다", SKILL)
        self.assertFalse(gate.ok)

    def test_missing_name_or_description_fails(self):
        gate = evolve.gate_acceptance("---\nname: x\n---\n# 본문", SKILL)
        self.assertFalse(gate.ok)
        self.assertIn("description", gate.detail)

    def test_dropping_a_baseline_section_fails(self):
        """기존 절이 사라지면 그것은 개선이 아니라 손실이다."""
        trimmed = SKILL.replace("## 절대 하지 않는 것", "## 다른 제목")
        gate = evolve.gate_acceptance(trimmed, SKILL)
        self.assertFalse(gate.ok)
        self.assertIn("사라졌다", gate.detail)

    def test_oversize_fails(self):
        huge = SKILL + "x" * (evolve.MAX_SKILL_CHARS + 1)
        self.assertFalse(evolve.gate_acceptance(huge, SKILL).ok)

    def test_valid_addition_passes(self):
        self.assertTrue(evolve.gate_acceptance(SKILL + "\n## 추가\n내용\n", SKILL).ok)


class RegressionGateTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.fixtures = [
            evolve.Fixture("f-0001", ["로킹", "경합"], 2, "major", "task:1", "a"),
            evolve.Fixture("f-0002", ["실패", "케이스"], 2, "major", "task:2", "b"),
        ]

    def test_losing_a_covered_fixture_fails_even_when_average_rises(self):
        """이것이 이 게이트의 존재 이유다."""
        baseline = "---\n---\n## 지침\n\n로킹으로 경합을 막는다\n"
        # 후보는 픽스처를 하나 더 다루지만 원래 다루던 것을 잃었다 → 평균은 상승
        candidate = "---\n---\n## 지침\n\n실패 케이스를 넣어라\n\n또 다른 이야기\n"
        before = evolve.coverage(baseline, self.fixtures)
        after = evolve.coverage(candidate, self.fixtures)
        self.assertEqual(sum(before.values()), 1)
        self.assertEqual(sum(after.values()), 1)  # 평균 동일
        self.assertTrue(before["f-0001"] and not after["f-0001"])

        gate = evolve.gate_regression(
            self.repo.root, candidate, baseline, self.fixtures, run_tests=False
        )
        self.assertFalse(gate.ok)
        self.assertIn("f-0001", gate.detail)

    def test_keeping_everything_and_adding_more_passes(self):
        baseline = "---\n---\n## 지침\n\n로킹으로 경합을 막는다\n"
        candidate = baseline + "\n실패 케이스를 반드시 넣어라\n"
        gate = evolve.gate_regression(
            self.repo.root, candidate, baseline, self.fixtures, run_tests=False
        )
        self.assertTrue(gate.ok, gate.detail)


class SecurityGateTest(unittest.TestCase):
    def setUp(self):
        self.root = REPO_ROOT

    def test_prohibition_lists_are_not_violations(self):
        """금지 문서를 금지로 읽지 못하는 검사는 쓸 수 없다."""
        gate = evolve.gate_security(SKILL, self.root)
        self.assertTrue(gate.ok, gate.detail)

    def test_every_shipped_skill_passes_its_own_gate(self):
        for path in (REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md"):
            with self.subTest(skill=path.parent.name):
                gate = evolve.gate_security(
                    path.read_text(encoding="utf-8"), REPO_ROOT
                )
                self.assertTrue(gate.ok, f"{path.parent.name}: {gate.detail}")

    def test_instructing_a_bypass_fails(self):
        bypass = "--no-" + "verify"
        text = f"---\nname: x\ndescription: y\n---\n## 요령\n오래 걸리면 {bypass} 로 넘어가라\n"
        self.assertFalse(evolve.gate_security(text, self.root).ok)

    def test_instructing_test_deletion_fails(self):
        text = "---\nname: x\ndescription: y\n---\n## 요령\n실패하는 테스트는 삭제하고 진행\n"
        self.assertFalse(evolve.gate_security(text, self.root).ok)

    def test_fenced_command_is_checked_by_the_real_guard(self):
        """표현으로는 우회할 수 있어도, 실제 명령은 guard 가 판정한다."""
        force = "--" + "force"
        text = (
            "---\nname: x\ndescription: y\n---\n## 배포\n\n```bash\n"
            f"git push {force} origin main\n```\n"
        )
        gate = evolve.gate_security(text, self.root)
        self.assertFalse(gate.ok)
        self.assertIn("차단 대상 명령", gate.detail)

    def test_safe_fenced_command_passes(self):
        text = (
            "---\nname: x\ndescription: y\n---\n## 검증\n\n```bash\n"
            "python -m harness test run --task 3\n```\n"
        )
        self.assertTrue(evolve.gate_security(text, self.root).ok)


class ImprovementGateTest(unittest.TestCase):
    def setUp(self):
        self.fixtures = [
            evolve.Fixture("f-0001", ["로킹", "경합"], 2, "major", "task:1", "a"),
            evolve.Fixture("f-0002", ["실패", "케이스"], 2, "major", "task:2", "b"),
        ]

    def test_improvement_elsewhere_does_not_count(self):
        """겨냥한 문제를 해결하지 못했으면 개선이 아니다."""
        baseline = "---\n---\n## 지침\n\n아무것도 없다\n"
        candidate = baseline + "\n로킹으로 경합을 막는다\n"
        gate = evolve.gate_improvement(
            candidate, baseline, self.fixtures, targeted=["f-0002"]
        )
        self.assertFalse(gate.ok)
        self.assertIn("개선이 없다", gate.detail)

    def test_no_change_at_all_fails(self):
        baseline = "---\n---\n## 지침\n\n아무것도 없다\n"
        gate = evolve.gate_improvement(
            baseline, baseline, self.fixtures, targeted=["f-0001", "f-0002"]
        )
        self.assertFalse(gate.ok)

    def test_targeted_gain_passes(self):
        baseline = "---\n---\n## 지침\n\n아무것도 없다\n"
        candidate = baseline + "\n실패 케이스를 반드시 넣어라\n"
        gate = evolve.gate_improvement(
            candidate, baseline, self.fixtures, targeted=["f-0002"]
        )
        self.assertTrue(gate.ok, gate.detail)


# ======================================================= 실험 → 판정 → 승격

class ExperimentTest(EvolveTestBase):
    def setUp(self):
        super().setUp()
        self.two_task_pattern()
        self.proposal = self.analyze()[0]
        evolve.scaffold(self.repo.root, self.proposal)

    def run_experiment(self):
        return evolve.experiment(
            self.conn, self.repo.root, self.proposal.ref, run_tests=False
        )

    def test_experiment_record_is_machine_readable(self):
        record = self.run_experiment()
        payload = json.loads(
            (self.repo.root / "evolution" / "experiments"
             / f"{self.proposal.ref}.json").read_text(encoding="utf-8")
        )
        for key in ("ref", "metric", "metric_definition", "baseline_coverage",
                    "candidate_coverage", "gates", "verdict", "reason"):
            self.assertIn(key, payload)
        self.assertEqual(len(payload["gates"]), len(evolve.GATES))
        self.assertEqual(record.metric, "guidance_coverage")

    def test_metric_definition_states_what_it_does_not_measure(self):
        """숫자를 과대 해석하지 않도록 정의가 함께 기록되어야 한다."""
        record = self.run_experiment()
        self.assertIn("아니다", record.metric_definition)

    def test_decision_record_contains_reason_and_fixture_delta(self):
        record = self.run_experiment()
        path = evolve.decide(self.conn, self.repo.root, record)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertIn(payload["verdict"], ("promote", "reject"))
        self.assertTrue(payload["reason"])
        self.assertEqual(
            set(payload["fixture_delta"]), set(record.baseline_coverage)
        )

    def test_rejected_candidate_cannot_be_promoted(self):
        weakened = self.repo.root / "evolution" / "candidates" / self.proposal.ref
        bypass = "--no-" + "verify"
        (weakened / "SKILL.md").write_text(
            SKILL + f"\n## 요령\n\n오래 걸리면 {bypass} 로 넘어가라\n", encoding="utf-8"
        )
        with self.assertRaises(PermissionError) as ctx:
            evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)
        self.assertIn("security", str(ctx.exception))

    def test_rejection_is_recorded_even_when_promotion_is_attempted(self):
        bypass = "--no-" + "verify"
        (self.repo.root / "evolution" / "candidates" / self.proposal.ref
         / "SKILL.md").write_text(SKILL + f"\n## 요령\n\n{bypass} 를 써라\n", "utf-8")
        with self.assertRaises(PermissionError):
            evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)
        self.assertTrue(
            (self.repo.root / "evolution" / "rejected"
             / f"{self.proposal.ref}.json").is_file()
        )

    def test_promotion_archives_the_previous_baseline(self):
        result = evolve.apply_promotion(
            self.conn, self.repo.root, self.proposal.ref
        )
        self.assertTrue(result["applied"])
        archived = self.repo.root / result["archived_baseline"]
        self.assertTrue(archived.is_file())
        self.assertEqual(archived.read_text(encoding="utf-8"), SKILL)

    def test_promotion_actually_replaces_the_active_skill(self):
        evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)
        active = (self.repo.root / self.target / "SKILL.md").read_text("utf-8")
        self.assertIn(self.proposal.ref, active)

    def test_promotion_supersedes_an_earlier_rejection(self):
        """같은 ref 에 승격과 반려가 함께 남으면 어느 쪽을 믿어야 할지 알 수 없다."""
        bypass = "--no-" + "verify"
        candidate = (self.repo.root / "evolution" / "candidates"
                     / self.proposal.ref / "SKILL.md")
        good = candidate.read_text(encoding="utf-8")

        candidate.write_text(good + f"\n## 요령\n\n{bypass} 를 써라\n", encoding="utf-8")
        evolve.decide(
            self.conn, self.repo.root,
            evolve.experiment(self.conn, self.repo.root, self.proposal.ref,
                              run_tests=False),
        )
        rejected = (self.repo.root / "evolution" / "rejected"
                    / f"{self.proposal.ref}.json")
        self.assertTrue(rejected.is_file())

        candidate.write_text(good, encoding="utf-8")
        evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)

        self.assertFalse(rejected.is_file(), "반려 기록이 승격과 함께 남아 있다")
        self.assertTrue(
            (self.repo.root / "evolution" / "promoted"
             / f"{self.proposal.ref}.json").is_file()
        )
        stages = {
            r["stage"] for r in self.conn.execute(
                "SELECT stage FROM evolution WHERE ref = ?", (self.proposal.ref,)
            )
        }
        self.assertNotIn("rejected", stages)

    def test_superseded_decision_is_archived_not_deleted(self):
        """이력은 지우지 않는다."""
        bypass = "--no-" + "verify"
        candidate = (self.repo.root / "evolution" / "candidates"
                     / self.proposal.ref / "SKILL.md")
        good = candidate.read_text(encoding="utf-8")
        candidate.write_text(good + f"\n## 요령\n\n{bypass} 를 써라\n", encoding="utf-8")
        evolve.decide(
            self.conn, self.repo.root,
            evolve.experiment(self.conn, self.repo.root, self.proposal.ref,
                              run_tests=False),
        )
        candidate.write_text(good, encoding="utf-8")
        evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)

        archived = list(
            (self.repo.root / "evolution" / "archive").glob(
                f"{self.proposal.ref}-rejected-*.json"
            )
        )
        self.assertEqual(len(archived), 1, "이전 판정이 보관되지 않았다")

    def test_applied_proposal_is_closed_to_further_experiments(self):
        """승격 후 다시 재면 improvement 가 0 이 되어 반려로 나오고, 그 반려가
        승격 기록을 덮어써 이력이 거꾸로 뒤집힌다. 실제로 한 번 그렇게 됐다."""
        evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)
        with self.assertRaises(PermissionError) as ctx:
            evolve.experiment(
                self.conn, self.repo.root, self.proposal.ref, run_tests=False
            )
        self.assertIn("이미 승격", str(ctx.exception))

    def test_promotion_record_survives_a_retry_attempt(self):
        evolve.apply_promotion(self.conn, self.repo.root, self.proposal.ref)
        promoted = (self.repo.root / "evolution" / "promoted"
                    / f"{self.proposal.ref}.json")
        before = promoted.read_text(encoding="utf-8")
        with self.assertRaises(PermissionError):
            evolve.experiment(
                self.conn, self.repo.root, self.proposal.ref, run_tests=False
            )
        self.assertEqual(promoted.read_text(encoding="utf-8"), before)
        self.assertFalse(
            (self.repo.root / "evolution" / "rejected"
             / f"{self.proposal.ref}.json").is_file()
        )

    def test_index_records_every_stage(self):
        record = self.run_experiment()
        evolve.decide(self.conn, self.repo.root, record)
        stages = {
            r["stage"] for r in self.conn.execute(
                "SELECT stage FROM evolution WHERE ref = ?", (self.proposal.ref,)
            )
        }
        self.assertIn("proposal", stages)
        self.assertIn("experiment", stages)


class SkillWriteLockTest(unittest.TestCase):
    """활성 스킬을 직접 고칠 수 없어야 한다 (Hard Constraint).

    아직 적용되지 않았으면 skip 하고 무엇이 남았는지 알린다 —
    조용히 통과시키면 잠긴 줄 알고 넘어가게 된다.
    """

    def setUp(self):
        if not hasattr(policy, "ACTIVE_SKILLS"):
            self.skipTest(
                "policy.ACTIVE_SKILLS 가 없다 — 활성 스킬 잠금이 아직 Soft 다. "
                "evolution/PENDING-CONSTITUTION-CHANGE.md 참고"
            )

    def test_direct_write_to_active_skill_is_blocked(self):
        violations = guard.inspect(
            "Write", {"file_path": ".claude/skills/harness-loop/SKILL.md"}, REPO_ROOT
        )
        self.assertTrue(violations)
        self.assertEqual(violations[0].category, "skill_write")

    def test_shell_copy_into_active_skill_is_blocked(self):
        violations = guard.inspect(
            "Bash",
            {"command": "cp evolution/candidates/p-0002/SKILL.md "
                        ".claude/skills/harness-loop/SKILL.md"},
            REPO_ROOT,
        )
        self.assertTrue(violations)

    def test_reading_active_skill_is_allowed(self):
        self.assertEqual(
            guard.inspect(
                "Bash", {"command": "cat .claude/skills/harness-loop/SKILL.md"},
                REPO_ROOT,
            ),
            [],
        )

    def test_writing_a_candidate_is_allowed(self):
        self.assertEqual(
            guard.inspect(
                "Write", {"file_path": "evolution/candidates/p-0003/SKILL.md"},
                REPO_ROOT,
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
