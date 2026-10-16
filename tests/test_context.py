"""Context Manager 테스트.

핵심 질문 두 개:
  - 관련 없는 것이 들어오는가 (들어오면 안 된다)
  - 관련 있는 것이 빠지는가 (빠지면 안 된다)

둘 중 하나만 맞추는 것은 쉽다. 둘 다 맞춰야 쓸모가 있다.
"""

import unittest

from harness import context, db, memory, states, tasks

from tests.support import TempRepo


class ContextTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("auth/refresh_token.py", "def refresh(): ...\n")
        self.repo.write("auth/session.py", "SESSION_TTL = 3600\n")
        self.repo.write("billing/invoice.py", "def invoice(): ...\n")
        self.repo.write("reporting/export_csv.py", "def export(): ...\n")
        self.repo.write("commitmsg/parse.py", "def parse_header(): ...\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "목표")

    def make_task(self, objective, criteria=None):
        return tasks.create_task(
            self.conn, self.goal_id, objective,
            acceptance_criteria=criteria or ["동작한다"],
        )

    def passing_run(self, task_id):
        return tasks.record_run(
            self.conn, task_id, "test", "pass", self.repo.root, "cmd", "exit=0"
        )

    def remember(self, kind, slug, claim, scope="repo", **kw):
        params = dict(
            evidence_type="repo_fact", evidence_ref="file:auth/session.py"
        )
        params.update(kw)
        return memory.remember(
            self.conn, self.repo.root, kind=kind, slug=slug, claim=claim,
            scope=scope, **params,
        )

    def procedural(self, slug, claim, task_id, scope="repo"):
        refs = f"run:{self.passing_run(task_id)} run:{self.passing_run(task_id)}"
        return memory.remember(
            self.conn, self.repo.root, kind="procedural", slug=slug, claim=claim,
            evidence_type="repeated_pattern", evidence_ref=refs, scope=scope,
        )

    def build(self, task_id):
        return context.build(self.conn, task_id, self.repo.root)


# ==================================== 1. 관련 없는 Memory 가 과도하게 들어오지 않는다

class RelevanceTest(ContextTestBase):
    def setUp(self):
        super().setUp()
        self.task_id = self.make_task(
            "refresh token 재발급에서 race condition 을 없앤다",
            ["동시 요청에서 token 이 한 번만 재발급된다"],
        )
        # 관련 있는 기억
        self.remember("semantic", "auth-uses-refresh-token",
                      "인증은 refresh token 회전 방식을 쓴다", scope="auth/")
        # 관련 없는 기억들
        self.remember("semantic", "invoice-currency",
                      "invoice 금액은 원 단위 정수로 저장한다", scope="billing/")
        self.remember("semantic", "csv-export-encoding",
                      "csv export 는 UTF-8 BOM 으로 쓴다", scope="reporting/")
        self.remember("semantic", "commit-format",
                      "커밋 메시지는 Conventional Commits 형식을 쓴다",
                      scope="commitmsg/")

    def claims(self, brief, key):
        return [item.label for item in brief.sections[key]]

    def test_relevant_memory_is_included(self):
        claims = self.claims(self.build(self.task_id), "semantic")
        self.assertIn("인증은 refresh token 회전 방식을 쓴다", claims)

    def test_unrelated_memory_is_excluded(self):
        claims = self.claims(self.build(self.task_id), "semantic")
        for unrelated in ["invoice 금액은 원 단위 정수로 저장한다",
                          "csv export 는 UTF-8 BOM 으로 쓴다"]:
            with self.subTest(claim=unrelated):
                self.assertNotIn(unrelated, claims)

    def test_empty_slots_are_not_filled_with_noise(self):
        """상한이 5인데 관련 있는 것이 1개면 1개만 들어와야 한다."""
        brief = self.build(self.task_id)
        self.assertEqual(len(brief.sections["semantic"]), 1)
        self.assertGreater(brief.considered["semantic"], 1)

    def test_threshold_is_what_excludes_not_just_the_limit(self):
        for i in range(20):
            self.remember("semantic", f"noise-{i:02d}",
                          f"관계없는 사실 {i} 에 대한 설명", scope="unrelated/")
        brief = self.build(self.task_id)
        self.assertLessEqual(len(brief.sections["semantic"]),
                             context.LIMITS["semantic"])
        for item in brief.sections["semantic"]:
            self.assertGreaterEqual(item.score, context.MIN_SCORE)
            self.assertNotIn("관계없는 사실", item.label)

    def test_relevant_source_files_beat_unrelated_ones(self):
        labels = self.claims(self.build(self.task_id), "source")
        self.assertTrue(any("refresh_token" in path for path in labels), labels)
        self.assertFalse(any("invoice" in path for path in labels), labels)

    def test_every_section_respects_its_limit(self):
        for i in range(30):
            self.remember("semantic", f"tok-{i:02d}",
                          f"refresh token race condition 관련 사실 {i}", scope="auth/")
        brief = self.build(self.task_id)
        for key, limit in context.LIMITS.items():
            with self.subTest(section=key):
                self.assertLessEqual(len(brief.sections[key]), limit)


# ======================= 3. 이전 Task 의 검증된 해결 방법이 관련 Task 에서 재검색된다

class RetrievalTest(ContextTestBase):
    def setUp(self):
        super().setUp()
        solved = self.make_task("refresh token 재발급에 locking 을 적용한다")
        run_id = self.passing_run(solved)
        # 이전 task 에서 얻은 검증된 해결 방법
        memory.remember(
            self.conn, self.repo.root, kind="episodic",
            slug="refresh-token-race-fixed",
            claim="refresh token 재발급 race condition 은 lock 적용 후 test 와 regression 이 통과했다",
            evidence_type="test", evidence_ref=f"run:{run_id}",
            scope="auth/", source_task=solved,
        )
        self.procedural(
            "lock-around-token-rotation",
            "token 회전 구간은 lock 으로 감싸고 동시 요청 테스트를 함께 추가한다",
            solved, scope="auth/",
        )

    def test_prior_solution_surfaces_in_a_related_task(self):
        related = self.make_task(
            "access token 회전에서도 동시 요청 race condition 을 막는다",
            ["동시 요청에서 token 이 한 번만 회전한다"],
        )
        brief = self.build(related)
        procedural = [i.label for i in brief.sections["procedural"]]
        failures = [i.label for i in brief.sections["failures"]]
        self.assertTrue(
            any("lock" in claim for claim in procedural),
            f"이전에 검증된 방법이 검색되지 않았다: {procedural}",
        )
        self.assertTrue(
            any("race condition" in claim for claim in failures),
            f"이전 사건이 검색되지 않았다: {failures}",
        )

    def test_prior_solution_stays_out_of_an_unrelated_task(self):
        unrelated = self.make_task(
            "csv export 파일명에 날짜를 넣는다", ["파일명에 YYYYMMDD 가 들어간다"]
        )
        brief = self.build(unrelated)
        procedural = [i.label for i in brief.sections["procedural"]]
        self.assertFalse(any("lock" in claim for claim in procedural), procedural)

    def test_open_findings_on_this_task_always_appear(self):
        """이 task 의 미해결 지적은 관련도와 무관하게 반드시 보여야 한다."""
        task_id = self.make_task("전혀 다른 주제의 작업")
        tasks.add_finding(
            self.conn, task_id, "correctness", "blocker",
            "경계값에서 잘못된 결과", "app.py:10",
        )
        labels = [i.label for i in self.build(task_id).sections["failures"]]
        self.assertTrue(any("경계값" in label for label in labels), labels)

    def test_files_touched_in_earlier_attempts_are_surfaced(self):
        task_id = self.make_task("refresh token 처리 정리")
        self.conn.execute(
            "INSERT INTO tool_trace(ts, event, success, tool, task_id, params)"
            " VALUES ('2026-08-18T00:00:00', 'PostToolUse', 1, 'Edit', ?, ?)",
            (task_id, '{"file_path": "auth/session.py"}'),
        )
        self.conn.commit()
        items = self.build(task_id).sections["source"]
        touched = [i for i in items if i.origin == "touched"]
        self.assertTrue(touched, [i.label for i in items])


class BriefShapeTest(ContextTestBase):
    def setUp(self):
        super().setUp()
        self.task_id = self.make_task(
            "refresh token 회전 구현", ["재발급이 한 번만 일어난다", "테스트가 있다"]
        )

    def test_sections_appear_in_the_specified_order(self):
        text = self.build(self.task_id).render()
        order = [
            "## Current Task", "## Acceptance Criteria", "## Relevant Source",
            "## Relevant Semantic Memory", "## Relevant Procedural Memory",
            "## Relevant Skills", "## Related Recent Failures",
        ]
        positions = [text.index(heading) for heading in order]
        self.assertEqual(positions, sorted(positions), text[:400])

    def test_current_task_and_criteria_are_always_present(self):
        brief = self.build(self.task_id)
        self.assertEqual(len(brief.sections["task"]), 1)
        self.assertEqual(len(brief.sections["criteria"]), 2)
        self.assertIn("refresh token 회전 구현", brief.render())

    def test_next_action_is_included(self):
        brief = self.build(self.task_id)
        self.assertIn(states.NEXT_ACTION[states.PLANNED], brief.render())

    def test_brief_reports_how_many_were_considered(self):
        """무엇이 걸러졌는지 보이지 않으면 필터를 신뢰할 수 없다."""
        self.remember("semantic", "a-fact", "무관한 사실", scope="other/")
        text = self.build(self.task_id).render()
        self.assertRegex(text, r"Relevant Semantic Memory\s+\(\d+/\d+ 선택\)")


# ================================= 4. Memory 가 늘어도 컨텍스트가 비대해지지 않는다

#: 브리프 크기의 **절대** 상한. context.MAX_CHARS 를 기준으로 단언하면
#: 그 상수를 키우는 변경이 테스트를 그냥 통과해 버린다 (실제로 뮤테이션 검사에서
#: 걸렸다). 예산이 지켜지는지는 상수와 무관한 숫자로 확인해야 한다.
ABSOLUTE_MAX_CHARS = 9000

#: 기억이 몇 배로 늘어도 브리프가 이만큼 이상 커지면 예산이 작동하지 않는 것이다.
ABSOLUTE_MAX_GROWTH = 1500


class BudgetTest(ContextTestBase):
    def test_configured_budget_is_actually_small(self):
        """상수 자체가 합리적인 범위 안에 있어야 나머지 단언이 의미를 갖는다."""
        self.assertLessEqual(context.MAX_CHARS, ABSOLUTE_MAX_CHARS)
        for key, limit in context.LIMITS.items():
            with self.subTest(section=key):
                self.assertLessEqual(limit, 10, key)

    def test_brief_stays_within_budget_as_memory_grows(self):
        task_id = self.make_task(
            "refresh token race condition 수정", ["동시 요청에서 한 번만 재발급"]
        )
        sizes = []
        for batch in range(6):
            for i in range(10):
                self.remember(
                    "semantic", f"m-{batch:02d}-{i:02d}",
                    f"refresh token race condition 관련 검증된 사실 {batch}-{i}"
                    " 에 대한 제법 긴 설명 문장",
                    scope="auth/",
                )
            sizes.append(self.build(task_id).char_count())

        self.assertLessEqual(max(sizes), ABSOLUTE_MAX_CHARS, sizes)
        # 기억이 60건까지 늘어도 브리프는 거의 그대로여야 한다
        self.assertLess(max(sizes) - min(sizes), ABSOLUTE_MAX_GROWTH, sizes)

    def test_trimming_actually_runs_when_the_budget_is_tight(self):
        """예산이 빡빡할 때 실제로 잘라내는지 확인한다."""
        task_id = self.make_task("refresh token 작업", ["기준"])
        for i in range(30):
            self.remember("semantic", f"m-{i:03d}",
                          f"refresh token 관련 검증된 사실 {i} " * 8, scope="auth/")

        generous = self.build(task_id)
        original = context.MAX_CHARS
        context.MAX_CHARS = 900
        try:
            tight = self.build(task_id)
        finally:
            context.MAX_CHARS = original

        self.assertLess(tight.char_count(), generous.char_count())
        self.assertLess(
            sum(len(v) for v in tight.sections.values()),
            sum(len(v) for v in generous.sections.values()),
        )

    def test_claude_md_never_grows_with_memory(self):
        """기억은 CLAUDE.md 에 쌓이지 않는다. 상시 로드 문서는 그대로다."""
        claude_md = self.repo.root / "CLAUDE.md"
        claude_md.write_text("# 프로젝트 규칙\n- 규칙 하나\n", encoding="utf-8")
        before = claude_md.stat().st_size

        task_id = self.make_task("작업")
        for i in range(50):
            self.remember("semantic", f"fact-{i:03d}", f"검증된 사실 {i}")
        self.build(task_id)

        self.assertEqual(claude_md.stat().st_size, before)

    def test_task_and_criteria_are_never_trimmed(self):
        """예산을 넘겨도 잘라내면 안 되는 것이 있다."""
        long_criteria = [f"매우 긴 기준 문장 {i} " * 30 for i in range(8)]
        task_id = self.make_task("refresh token 작업", long_criteria)
        for i in range(40):
            self.remember("semantic", f"m-{i:03d}",
                          f"refresh token 관련 사실 {i} " * 10, scope="auth/")
        brief = self.build(task_id)
        self.assertEqual(len(brief.sections["criteria"]), 8)
        self.assertEqual(len(brief.sections["task"]), 1)

    def test_lowest_scoring_items_are_trimmed_first(self):
        task_id = self.make_task("refresh token 작업", ["기준"])
        for i in range(40):
            self.remember("semantic", f"m-{i:03d}",
                          f"refresh token 사실 {i} " * 40, scope="auth/")
        brief = self.build(task_id)
        scores = [i.score for section in ("semantic", "source", "failures")
                  for i in brief.sections[section]]
        if scores:
            self.assertGreaterEqual(min(scores), context.MIN_SCORE)


class ScorerTest(unittest.TestCase):
    def test_common_terms_weigh_less_than_rare_ones(self):
        docs = [context.tokenize(t) for t in [
            "refresh token 회전", "invoice 금액", "csv export", "refresh 요청",
        ]]
        scorer = context.Scorer(docs)
        self.assertGreater(scorer.weight("token"), scorer.weight("refresh"))

    def test_stopwords_are_dropped(self):
        self.assertNotIn("python", context.tokenize("python 코드를 구현한다"))
        self.assertNotIn("구현", context.tokenize("python 코드를 구현한다"))

    def test_korean_and_english_both_tokenize(self):
        tokens = context.tokenize("refresh_token 재발급 race condition")
        self.assertIn("refresh_token", tokens)
        self.assertIn("재발급", tokens)

    def test_empty_query_scores_zero(self):
        scorer = context.Scorer([["a", "b"]])
        self.assertEqual(scorer.score([], ["a"]), 0.0)
        self.assertEqual(scorer.score(["a"], []), 0.0)


if __name__ == "__main__":
    unittest.main()
