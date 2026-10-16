"""Long-Term Memory 테스트.

가장 중요한 것은 **근거 없는 것이 저장되지 않는다**는 것이다. 추측이 기억이 되면
그 뒤의 모든 판단이 그 위에 쌓인다.
"""

import unittest
from datetime import datetime, timedelta, timezone

from harness import db, memory, states, tasks
from harness.memory import MemoryError

from tests.support import TempRepo


class MemoryTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("app.py", "TIMEOUT = 30\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "목표")
        self.task_id = self.make_task("작업")

    def make_task(self, objective="작업"):
        return tasks.create_task(
            self.conn, self.goal_id, objective, acceptance_criteria=["기준"]
        )

    def complete_task(self, task_id):
        tasks.refresh_ready(self.conn, self.goal_id)
        for target in (states.RUNNING, states.VERIFYING, states.REVIEWING,
                       states.COMPLETED):
            tasks.transition(self.conn, task_id, target, "orchestrator")

    def passing_run(self, kind="test"):
        return tasks.record_run(
            self.conn, self.task_id, kind, "pass", self.repo.root, "cmd", "exit=0"
        )

    def failing_run(self, kind="test"):
        return tasks.record_run(
            self.conn, self.task_id, kind, "fail", self.repo.root, "cmd", "exit=1"
        )

    def remember(self, **kw):
        params = dict(
            kind="semantic", slug="a-fact", claim="사실 하나",
            evidence_type="repo_fact", evidence_ref="file:app.py",
        )
        params.update(kw)
        return memory.remember(self.conn, self.repo.root, **params)


# ============================================ 2. 검증되지 않은 추론은 저장 불가

class EvidenceGateTest(MemoryTestBase):
    def test_no_reference_is_rejected(self):
        """근거 참조가 없으면 그것은 추측이다."""
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_ref="아마 그럴 것이다")
        self.assertIn("확인 가능한 참조가 없다", str(ctx.exception))

    def test_nonexistent_run_is_rejected(self):
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_type="test", evidence_ref="run:9999")
        self.assertIn("그런 실행 기록이 없다", str(ctx.exception))

    def test_failing_run_is_not_evidence(self):
        """실패한 실행은 무언가를 증명하지 않는다."""
        run_id = self.failing_run()
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_type="test", evidence_ref=f"run:{run_id}")
        self.assertIn("통과가 아니라", str(ctx.exception))

    def test_nonexistent_file_is_rejected(self):
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_ref="file:없는파일.py")
        self.assertIn("그런 파일이 없다", str(ctx.exception))

    def test_file_content_claim_is_actually_checked(self):
        """파일이 있다고 그 안에 그 내용이 있는 것은 아니다."""
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_ref="file:app.py#RETRY_LIMIT")
        self.assertIn("그 내용이 파일에 없다", str(ctx.exception))

        record = self.remember(evidence_ref="file:app.py#TIMEOUT")
        self.assertEqual(record.slug, "a-fact")

    def test_incomplete_task_is_not_evidence(self):
        other = self.make_task("미완료 작업")
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_type="user_feedback", evidence_ref=f"task:{other}")
        self.assertIn("COMPLETED 가 아니라", str(ctx.exception))

    def test_evidence_type_must_match_reference_kind(self):
        """'test' 라고 적고 파일 경로를 근거로 내밀 수는 없다."""
        with self.assertRaises(MemoryError) as ctx:
            self.remember(evidence_type="test", evidence_ref="file:app.py")
        self.assertIn("참조가 필요하다", str(ctx.exception))

    def test_unknown_evidence_type_is_rejected(self):
        with self.assertRaises(MemoryError):
            self.remember(evidence_type="직감")

    def test_verified_evidence_is_accepted(self):
        run_id = self.passing_run()
        record = self.remember(
            kind="episodic", slug="fixed-it", claim="고쳤고 테스트가 통과했다",
            evidence_type="test", evidence_ref=f"run:{run_id}",
        )
        self.assertEqual(len(record.verified_refs), 1)


class ProceduralGateTest(MemoryTestBase):
    """procedural = 반복적으로 검증된 방법. 한 번 통한 것은 방법이 아니다."""

    def test_single_success_cannot_become_procedural(self):
        run_id = self.passing_run()
        with self.assertRaises(MemoryError) as ctx:
            self.remember(
                kind="procedural", slug="a-method", claim="이렇게 하면 된다",
                evidence_type="test", evidence_ref=f"run:{run_id}",
            )
        self.assertIn("반복적으로 검증된", str(ctx.exception))

    def test_repo_fact_cannot_become_procedural(self):
        with self.assertRaises(MemoryError):
            self.remember(kind="procedural", slug="a-method", claim="방법",
                          evidence_type="repo_fact", evidence_ref="file:app.py")

    def test_user_feedback_alone_cannot_become_procedural(self):
        self.complete_task(self.task_id)
        with self.assertRaises(MemoryError):
            self.remember(kind="procedural", slug="a-method", claim="방법",
                          evidence_type="user_feedback",
                          evidence_ref=f"task:{self.task_id}")

    def test_one_occurrence_is_not_a_pattern(self):
        run_id = self.passing_run()
        with self.assertRaises(MemoryError) as ctx:
            self.remember(kind="procedural", slug="a-method", claim="방법",
                          evidence_type="repeated_pattern",
                          evidence_ref=f"run:{run_id}")
        self.assertIn("패턴이 아니다", str(ctx.exception))

    def test_two_verified_occurrences_make_a_pattern(self):
        refs = f"run:{self.passing_run()} run:{self.passing_run()}"
        record = self.remember(
            kind="procedural", slug="a-method", claim="방법",
            evidence_type="repeated_pattern", evidence_ref=refs,
        )
        self.assertEqual(record.kind, "procedural")
        self.assertEqual(len(record.verified_refs), 2)

    def test_a_fake_second_occurrence_is_caught(self):
        """근거를 하나만 갖고 있으면서 두 개인 척할 수 없다."""
        refs = f"run:{self.passing_run()} run:9999"
        with self.assertRaises(MemoryError) as ctx:
            self.remember(kind="procedural", slug="a-method", claim="방법",
                          evidence_type="repeated_pattern", evidence_ref=refs)
        self.assertIn("run:9999", str(ctx.exception))


class ConfidenceTest(MemoryTestBase):
    """confidence 는 주장하는 값이 아니라 근거에서 계산되는 값이다."""

    def test_confidence_is_derived_not_supplied(self):
        record = self.remember()
        self.assertEqual(record.confidence, 0.95)  # repo_fact

    def test_repeated_pattern_confidence_grows_with_occurrences(self):
        two = f"run:{self.passing_run()} run:{self.passing_run()}"
        three = two + f" run:{self.passing_run()}"
        low = self.remember(kind="procedural", slug="m-two", claim="방법",
                            evidence_type="repeated_pattern", evidence_ref=two)
        high = self.remember(kind="procedural", slug="m-three", claim="방법",
                             evidence_type="repeated_pattern", evidence_ref=three)
        self.assertLess(low.confidence, high.confidence)

    def test_confidence_never_reaches_certainty(self):
        refs = " ".join(f"run:{self.passing_run()}" for _ in range(20))
        record = self.remember(kind="procedural", slug="m-many", claim="방법",
                               evidence_type="repeated_pattern", evidence_ref=refs)
        self.assertLessEqual(record.confidence, 0.95)


class StorageTest(MemoryTestBase):
    def test_file_is_the_source_of_truth(self):
        record = self.remember()
        path = record.path(self.repo.root)
        self.assertTrue(path.is_file())
        self.assertIn("claim: 사실 하나", path.read_text(encoding="utf-8"))

    def test_files_live_under_the_three_kind_directories(self):
        self.remember(kind="semantic", slug="s-one")
        self.remember(kind="episodic", slug="e-one", evidence_type="test",
                      evidence_ref=f"run:{self.passing_run()}")
        refs = f"run:{self.passing_run()} run:{self.passing_run()}"
        self.remember(kind="procedural", slug="p-one",
                      evidence_type="repeated_pattern", evidence_ref=refs)
        for kind, slug in (("semantic", "s-one"), ("episodic", "e-one"),
                           ("procedural", "p-one")):
            with self.subTest(kind=kind):
                self.assertTrue(
                    (memory.memory_dir(self.repo.root) / kind / f"{slug}.md").is_file()
                )

    def test_round_trip_through_the_file(self):
        original = self.remember(scope="app.py", source_task=self.task_id)
        parsed = memory.parse(
            original.path(self.repo.root).read_text(encoding="utf-8")
        )
        for attr in ("kind", "slug", "claim", "evidence_type", "evidence_ref",
                     "scope", "confidence", "source_task", "status"):
            with self.subTest(attr=attr):
                self.assertEqual(getattr(parsed, attr), getattr(original, attr))

    def test_index_is_rebuildable_from_files(self):
        """DB 를 잃어도 기억은 남아야 한다."""
        self.remember(slug="s-one")
        self.remember(slug="s-two")
        self.conn.execute("DELETE FROM memories")
        self.conn.commit()
        self.assertEqual(memory.active(self.conn), [])

        count = memory.reindex(self.conn, self.repo.root)
        self.assertEqual(count, 2)
        self.assertEqual(len(memory.active(self.conn)), 2)

    def test_updating_keeps_original_creation_time(self):
        first = self.remember()
        second = self.remember(claim="더 정확한 사실")
        self.assertEqual(first.created_at, second.created_at)
        self.assertEqual(second.claim, "더 정확한 사실")

    def test_multiline_claim_is_rejected(self):
        with self.assertRaises(MemoryError):
            self.remember(claim="첫 줄\n둘째 줄")

    def test_bad_slug_is_rejected(self):
        for slug in ["Bad Slug", "슬러그", "x", "a" * 80, "UPPER"]:
            with self.subTest(slug=slug):
                with self.assertRaises(MemoryError):
                    self.remember(slug=slug)

    def test_retire_removes_from_active(self):
        self.remember(slug="s-one")
        memory.retire(self.conn, self.repo.root, "s-one")
        self.assertEqual(memory.active(self.conn), [])

    def test_memory_files_do_not_change_the_code_fingerprint(self):
        """기억을 남긴다고 방금 통과한 검증이 무효가 되면 안 된다."""
        from harness import fingerprint

        before = fingerprint.worktree_fingerprint(self.repo.root)
        self.remember(slug="s-one")
        self.remember(kind="episodic", slug="e-one", evidence_type="test",
                      evidence_ref=f"run:{self.passing_run()}")
        self.assertEqual(before, fingerprint.worktree_fingerprint(self.repo.root))


# =========================================== 4. 오래돼도 무한히 커지지 않는다

class RetentionTest(MemoryTestBase):
    def add_episodic(self, index: int, created: str | None = None):
        record = self.remember(
            kind="episodic", slug=f"e-{index:03d}", claim=f"사건 {index}",
            evidence_type="test", evidence_ref=f"run:{self.passing_run()}",
        )
        if created:
            record.created_at = created
            memory.write_file(record, self.repo.root)
            # index() 는 created_at 을 갱신하지 않는다 (생성 시각 보존이 의도).
            # 파일이 원본이므로 재색인으로 맞춘다.
            memory.reindex(self.conn, self.repo.root)
        return record

    def test_episodic_is_capped(self):
        for i in range(memory.EPISODIC_CAP + 15):
            self.add_episodic(i)
        self.assertEqual(len(memory.active(self.conn, "episodic")),
                         memory.EPISODIC_CAP + 15)

        memory.consolidate(self.conn, self.repo.root)
        self.assertEqual(len(memory.active(self.conn, "episodic")),
                         memory.EPISODIC_CAP)

    def test_old_episodic_is_retired_regardless_of_confidence(self):
        """근거가 튼튼했다는 것과 지금도 유효하다는 것은 다른 문제다."""
        old = (datetime.now(timezone.utc)
               - timedelta(days=memory.EPISODIC_MAX_AGE_DAYS + 10)).isoformat()
        record = self.add_episodic(1, created=old)
        self.assertGreaterEqual(record.confidence, 0.9)  # 신뢰도가 높아도
        memory.consolidate(self.conn, self.repo.root)
        self.assertEqual(memory.active(self.conn, "episodic"), [])

    def test_recent_episodic_survives(self):
        self.add_episodic(1)
        memory.consolidate(self.conn, self.repo.root)
        self.assertEqual(len(memory.active(self.conn, "episodic")), 1)

    def test_semantic_and_procedural_are_not_pruned(self):
        """사실과 방법은 오래됐다는 이유로 지우지 않는다."""
        old = (datetime.now(timezone.utc) - timedelta(days=999)).isoformat()
        record = self.remember(slug="s-old")
        record.created_at = old
        memory.write_file(record, self.repo.root)
        memory.reindex(self.conn, self.repo.root)

        memory.consolidate(self.conn, self.repo.root)
        self.assertEqual(len(memory.active(self.conn, "semantic")), 1)

    def test_consolidate_reports_what_it_retired(self):
        for i in range(memory.EPISODIC_CAP + 3):
            self.add_episodic(i)
        result = memory.consolidate(self.conn, self.repo.root)
        self.assertEqual(len(result["retired"]), 3)
        self.assertIn("상한", result["retired"][0])


if __name__ == "__main__":
    unittest.main()
