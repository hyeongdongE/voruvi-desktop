"""Provider 동시성 — P1..P5.

    P1  concurrent read            둘 다 성공
    P2  different-note write       둘 다 성공
    P3  same-note write            하나만 commit, 다른 하나는 WRITE_CONFLICT
    P4  conflict retry             최신 읽고 의도 반영 후 commit 가능
    P5  semantic conflict          KNOWLEDGE_CONFLICT 로 surface

**Silent overwrite 0** 이 이 파일의 목적이다. 마지막 저장이 이기는 경로가
코드에 존재하지 않는다는 것을 소스 검사로도 함께 단언한다 — 동작 테스트만
있으면 나중에 우회 경로가 추가될 수 있다.
"""

import ast
import concurrent.futures
import unittest
from pathlib import Path

from knowledge import gateway as gateway_mod
from knowledge.errors import ExternalEdit, WriteConflict
from tests.knowledge_fixtures import KnowledgeCase, note_text

ROOT = Path(__file__).resolve().parents[1]


class ConcurrentReadTest(KnowledgeCase):
    """P1 — 읽기는 lock 을 잡지 않는다."""

    def test_two_providers_read_the_same_note(self):
        self.canonical("shared-note")
        codex, claude = self._gateway(), self._gateway()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(codex.read, "shared-note")
            right = pool.submit(claude.read, "shared-note")
            first, second = left.result(timeout=30), right.result(timeout=30)
        self.assertEqual(first["version"], second["version"])
        self.assertEqual(first["content_hash"], second["content_hash"])

    def test_many_concurrent_reads_all_succeed(self):
        self.canonical("shared-note")
        readers = [self._gateway() for _ in range(6)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(g.read, "shared-note") for g in readers]
            results = [f.result(timeout=30) for f in futures]
        self.assertEqual({r["version"] for r in results}, {1})


class DifferentNoteWriteTest(KnowledgeCase):
    """P2 — 서로 다른 note 에 대한 쓰기는 둘 다 성공한다."""

    def test_codex_and_claude_write_different_notes(self):
        codex, claude = self._gateway(), self._gateway()

        def write(gateway, note_id, provider):
            submitted = gateway.submit_candidate(
                note_text(note_id), writer=provider, provider=provider,
                kind="new", reason=f"{provider} 작성", base_version=0,
                base_hash="")
            return gateway.promote(submitted["candidate_id"])

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(write, codex, "note-alpha", "codex")
            right = pool.submit(write, claude, "note-beta", "claude")
            first, second = left.result(timeout=60), right.result(timeout=60)
        self.assertEqual(first["version"], 1)
        self.assertEqual(second["version"], 1)
        self.assertEqual(self.gateway.read("note-alpha")["version"], 1)
        self.assertEqual(self.gateway.read("note-beta")["version"], 1)

    def test_no_vault_wide_lock(self):
        """Vault 전체 lock 이 없다는 것을 소스로 확인한다 (§10, §12)."""
        source = (ROOT / "knowledge").rglob("*.py")
        for path in source:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("flock", text, f"{path.name} 이 파일 lock 을 쓴다")
            self.assertNotIn("filelock", text)


class SameNoteConflictTest(KnowledgeCase):
    """P3 — 같은 version 에서 동시 수정. 하나만 commit."""

    def test_second_promote_is_write_conflict(self):
        self.canonical("contested")
        record = self.gateway.read("contested")
        codex, claude = self._gateway(), self._gateway()
        first = codex.submit_candidate(
            note_text("contested", claims=["Codex 가 본 결론이다."]),
            writer="codex", provider="codex", kind="update",
            reason="codex", base_version=record["version"],
            base_hash=record["content_hash"])
        second = claude.submit_candidate(
            note_text("contested", claims=["Claude 가 본 결론이다."]),
            writer="claude", provider="claude", kind="update",
            reason="claude", base_version=record["version"],
            base_hash=record["content_hash"])

        codex.promote(first["candidate_id"])
        with self.assertRaises(WriteConflict):
            claude.promote(second["candidate_id"])

        self.assertEqual(self.gateway.read("contested")["version"], 2)
        self.assertIn("Codex 가 본 결론", self.gateway.read("contested")["content"])
        self.assertNotIn("Claude 가 본 결론",
                         self.gateway.read("contested")["content"])

    def test_conflict_is_recorded_not_swallowed(self):
        self.canonical("contested")
        record = self.gateway.read("contested")
        first = self.gateway.submit_candidate(
            note_text("contested", claims=["첫 결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        second = self.gateway.submit_candidate(
            note_text("contested", claims=["둘째 결론이다."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(first["candidate_id"])
        with self.assertRaises(WriteConflict):
            self.gateway.promote(second["candidate_id"])
        kinds = [c["kind"] for c in self.gateway.conflicts()]
        self.assertIn("WRITE_CONFLICT", kinds)

    def test_true_parallel_commit_has_exactly_one_winner(self):
        self.canonical("contested")
        record = self.gateway.read("contested")

        def commit(provider, claim):
            return self._gateway().commit(
                note_text("contested", claims=[claim]),
                base_version=record["version"],
                base_hash=record["content_hash"], writer=provider,
                provider=provider, operation="update", summary=provider)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(commit, "codex", "코덱스 쪽 결론이다."),
                       pool.submit(commit, "claude", "클로드 쪽 결론이다.")]
            outcomes = []
            for future in futures:
                try:
                    outcomes.append(("ok", future.result(timeout=60)))
                except (WriteConflict, ExternalEdit) as exc:
                    outcomes.append(("conflict", exc.code))
        wins = [o for o in outcomes if o[0] == "ok"]
        self.assertEqual(len(wins), 1, outcomes)
        self.assertEqual(self.gateway.read("contested")["version"], 2)

    def test_stale_hash_alone_is_a_conflict(self):
        """version 이 맞아도 hash 가 다르면 쓰지 않는다."""
        self.canonical("contested")
        record = self.gateway.read("contested")
        with self.assertRaises(WriteConflict):
            self.gateway.commit(
                note_text("contested", claims=["다른 결론이다."]),
                base_version=record["version"], base_hash="0" * 64,
                writer="codex", provider="codex", operation="update")

    def test_new_note_with_nonzero_base_is_a_conflict(self):
        with self.assertRaises(WriteConflict):
            self.gateway.commit(note_text("brand-new"), base_version=3,
                                base_hash="", writer="codex", provider="codex",
                                operation="new")


class RetryTest(KnowledgeCase):
    """P4 — 충돌한 provider 가 최신을 읽고 다시 쓸 수 있다."""

    def test_retry_after_conflict_succeeds(self):
        self.canonical("contested")
        record = self.gateway.read("contested")
        winner = self.gateway.submit_candidate(
            note_text("contested", claims=["Codex 결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        loser = self.gateway.submit_candidate(
            note_text("contested", claims=["Claude 결론이다."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(winner["candidate_id"])
        with self.assertRaises(WriteConflict):
            self.gateway.promote(loser["candidate_id"])

        # 최신을 읽고 의도를 다시 반영한다.
        latest = self.gateway.read("contested")
        self.gateway.update_candidate(
            loser["candidate_id"],
            content=note_text("contested",
                              claims=["Codex 결론이다.", "Claude 가 덧붙인 결론이다."]),
            base_version=latest["version"], base_hash=latest["content_hash"])
        result = self.gateway.promote(loser["candidate_id"])
        self.assertEqual(result["version"], 3)
        content = self.gateway.read("contested")["content"]
        self.assertIn("Codex 결론", content)
        self.assertIn("Claude 가 덧붙인 결론", content)

    def test_promoted_candidate_cannot_be_edited(self):
        self.canonical("contested")
        record = self.gateway.read("contested")
        submitted = self.gateway.submit_candidate(
            note_text("contested", claims=["결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(submitted["candidate_id"])
        from knowledge.errors import CandidateRejected
        with self.assertRaises(CandidateRejected):
            self.gateway.update_candidate(submitted["candidate_id"],
                                          reason="바꿔 보기")


class CandidateIsolationTest(KnowledgeCase):
    """§59 — candidate 는 unique identity 를 갖고 서로 덮어쓰지 않는다."""

    def test_two_providers_candidates_coexist(self):
        self.canonical("contested")
        record = self.gateway.read("contested")
        codex = self.gateway.submit_candidate(
            note_text("contested", claims=["Codex 안."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        claude = self.gateway.submit_candidate(
            note_text("contested", claims=["Claude 안."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        self.assertNotEqual(codex["candidate_id"], claude["candidate_id"])
        pending = {c["candidate_id"]: c for c in
                   self.gateway.candidates(status="CANDIDATE")}
        self.assertIn(codex["candidate_id"], pending)
        self.assertIn(claude["candidate_id"], pending)
        self.assertEqual(pending[codex["candidate_id"]]["provider"], "codex")
        self.assertEqual(pending[claude["candidate_id"]]["provider"], "claude")


class SemanticConflictTest(KnowledgeCase):
    """P5 — 모순 candidate 는 KNOWLEDGE_CONFLICT 로 올라온다."""

    def test_contradictory_candidates_surface(self):
        self.canonical("review-routing", claims=[
            "HIGH risk 자체는 Claude 호출 조건이 아니다.",
            "Gate 결정이 독립 검증을 요구할 때만 Claude 가 불린다.",
        ])
        submitted = self.gateway.submit_candidate(
            note_text("routing-revision", claims=[
                "HIGH 작업은 항상 Claude 독립 검증이 필요하다.",
                "모든 HIGH risk task 는 반드시 Claude 를 호출한다.",
            ]), writer="claude", provider="claude", kind="new",
            reason="독립 검증에서 발견", base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertFalse(report["ok"])
        self.assertTrue(report["conflict"]["contradictions"])
        self.assertIn("KNOWLEDGE_CONFLICT",
                      [c["kind"] for c in self.gateway.conflicts()])

    def test_contradictory_candidate_is_not_promoted_silently(self):
        self.canonical("review-routing", claims=[
            "HIGH risk 자체는 Claude 호출 조건이 아니다."])
        submitted = self.gateway.submit_candidate(
            note_text("routing-revision",
                      claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."]),
            writer="claude", provider="claude", kind="new", reason="x",
            base_version=0, base_hash="")
        from knowledge.errors import CandidateRejected
        with self.assertRaises(CandidateRejected):
            self.gateway.promote(submitted["candidate_id"])
        self.assertFalse(
            (self.vault_path / "wiki/concepts/routing-revision.md").exists())

    def test_documented_contradiction_can_be_promoted(self):
        """§18 — 모순을 명시적으로 관리하면 통과한다. 조용히 남기는 것만 막는다."""
        self.canonical("review-routing", claims=[
            "HIGH risk 자체는 Claude 호출 조건이 아니다."])
        content = note_text(
            "routing-revision",
            claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."],
            extra_body="## Contradictions\n\n"
                       "- [[review-routing]] 은 HIGH 자체가 조건이 아니라고 본다.\n"
                       "- 두 주장은 Gate 결정 유무에서 갈린다.\n")
        submitted = self.gateway.submit_candidate(
            content, writer="claude", provider="claude", kind="new",
            reason="모순을 명시한다", base_version=0, base_hash="")
        result = self.gateway.promote(submitted["candidate_id"],
                                      accept_conflict=True)
        self.assertEqual(result["version"], 1)
        # 통과했어도 conflict 기록은 남는다 — 모순을 지우지 않는다.
        self.assertIn("KNOWLEDGE_CONFLICT",
                      [c["kind"] for c in self.gateway.conflicts()])

    def test_accept_conflict_requires_documentation(self):
        self.canonical("review-routing", claims=[
            "HIGH risk 자체는 Claude 호출 조건이 아니다."])
        submitted = self.gateway.submit_candidate(
            note_text("routing-revision",
                      claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."]),
            writer="claude", provider="claude", kind="new", reason="x",
            base_version=0, base_hash="")
        from knowledge.errors import CandidateRejected
        with self.assertRaises(CandidateRejected):
            self.gateway.promote(submitted["candidate_id"],
                                 accept_conflict=True)

    def test_supersede_declaration_is_not_a_contradiction(self):
        """대체한다고 선언한 page 와의 모순은 정상이다."""
        self.canonical("old-routing",
                       claims=["HIGH risk 자체는 Claude 호출 조건이 아니다."])
        submitted = self.gateway.submit_candidate(
            note_text("new-routing",
                      claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."],
                      supersedes=["old-routing"]),
            writer="claude", provider="claude", kind="new",
            reason="근거가 바뀌었다", base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertEqual(report["conflict"]["contradictions"], [])


class NoLastWriterWinsTest(unittest.TestCase):
    """마지막 저장이 이기는 경로가 **코드에 없다**.

    동작 테스트만 두면 나중에 우회 경로가 추가될 수 있다. 그래서 소스를 읽는다.
    """

    def test_commit_compares_base_version_and_hash(self):
        source = (ROOT / "knowledge" / "gateway.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        commit = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.FunctionDef)
                      and node.name == "commit")
        body = ast.dump(commit)
        self.assertIn("base_version", body)
        self.assertIn("base_hash", body)
        self.assertIn("WriteConflict", body)
        self.assertIn("ExternalEdit", body)

    def test_vault_rename_is_only_reached_from_guarded_paths(self):
        """`commit_staged` 를 부르는 곳은 version 대조를 거친 자리뿐이다."""
        source = (ROOT / "knowledge" / "gateway.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        callers = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for inner in ast.walk(node):
                if (isinstance(inner, ast.Call)
                        and isinstance(inner.func, ast.Attribute)
                        and inner.func.attr == "commit_staged"):
                    callers.add(node.name)
        self.assertEqual(callers, {"commit"})

    def test_gateway_never_writes_company_authority_tables(self):
        """Wiki 는 derived layer 다. Evidence·승인·게이트에 쓰지 않는다 (§6)."""
        source = (ROOT / "knowledge").rglob("*.py")
        forbidden = ("INSERT INTO company_", "UPDATE company_",
                     "DELETE FROM company_", "INSERT INTO approvals",
                     "UPDATE approvals", "INSERT INTO gate_results",
                     "UPDATE tasks", "INSERT INTO runs")
        for path in source:
            text = path.read_text(encoding="utf-8")
            for needle in forbidden:
                self.assertNotIn(needle, text,
                                 f"{path.name} 이 canonical authority 를 쓴다")

    def test_providers_are_symmetric(self):
        """Claude 를 read-only 로 제한하지 않는다 (§8)."""
        self.assertIn("claude", gateway_mod.PROVIDERS)
        self.assertIn("codex", gateway_mod.PROVIDERS)
        source = (ROOT / "knowledge" / "gateway.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Compare):
                dumped = ast.dump(node)
                if "'claude'" in dumped and "provider" in dumped:
                    self.fail("provider 이름으로 쓰기 권한을 가르는 분기가 있다")


if __name__ == "__main__":
    unittest.main()
