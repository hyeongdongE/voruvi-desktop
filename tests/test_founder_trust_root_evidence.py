"""Disposable evidence for the Founder review of two protected-source changes.

These tests characterize the .git signature exemption and exercise the
existing LEGACY promotion path. They do not advance the integrity baseline.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from deploy.authority.source_snapshot import source_identity
from harness import mutation_safety, plane, promotion, recovery, self_integrity, states, tasks
from tests.governed_review_fixture import promote_governed_candidate_review
from tests.test_promotion import Repo, candidate_breaks_the_suite, candidate_neutral


class GitDirectorySignatureEvidence(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="git-signature-evidence-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "source"
        self.root.mkdir()
        subprocess.run(("git", "init", "-q"), cwd=self.root, check=True)
        (self.root / "source.py").write_text("VALUE = 1\n", encoding="utf-8")
        root_patch = patch.object(mutation_safety, "canonical_root",
                                  return_value=self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def _old_signature(self):
        current = mutation_safety._is_volatile
        with patch.object(mutation_safety, "_is_volatile",
                          side_effect=lambda rel: rel != ".git" and current(rel)):
            return mutation_safety.canonical_signature()

    def _assert_exemption_effect(self, change):
        current_before = mutation_safety.canonical_signature()
        old_before = self._old_signature()
        self.assertNotIn(".git", current_before)
        self.assertIn(".git", old_before)
        change()
        current_after = mutation_safety.canonical_signature()
        old_after = self._old_signature()
        self.assertEqual(current_before, current_after)
        self.assertNotEqual(old_before[".git"], old_after[".git"])
        self.assertEqual(old_before["source.py"], old_after["source.py"])

    def test_real_git_config_write_would_raise_old_false_positive(self):
        self._assert_exemption_effect(lambda: subprocess.run(
            ("git", "config", "--local", "evidence.probe", "true"),
            cwd=self.root, check=True))

    def test_git_directory_replacement_is_now_invisible_to_this_signature(self):
        def replace():
            (self.root / ".git").rename(Path(self.temporary.name) / "old-git")
            (self.root / ".git").mkdir()
        self._assert_exemption_effect(replace)

    def test_git_directory_mode_change_is_now_invisible_to_this_signature(self):
        git_dir = self.root / ".git"
        original = git_dir.stat().st_mode & 0o777
        self.addCleanup(git_dir.chmod, original)
        self._assert_exemption_effect(lambda: git_dir.chmod(0o700 if original != 0o700 else 0o755))

    def test_git_directory_metadata_change_is_now_invisible_to_this_signature(self):
        git_dir = self.root / ".git"
        original = git_dir.stat()
        self._assert_exemption_effect(lambda: os.utime(
            git_dir, ns=(original.st_atime_ns, original.st_mtime_ns + 1_000_000_000)))


class LegacyPromotionEvidence(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.addCleanup(self.repo.cleanup)
        # The fixture's canonical source is its disposable repository.  Apply
        # the production signature implementation to that source, not the
        # live 65k-file repository, without changing replica safety policy.
        real_source_signature = plane.source_signature

        def fixture_source_signature():
            with patch.object(mutation_safety, "canonical_root",
                              return_value=self.repo.root):
                return real_source_signature()

        signature_patch = patch.object(plane, "source_signature",
                                       side_effect=fixture_source_signature)
        signature_patch.start()
        self.addCleanup(signature_patch.stop)

    def test_governed_review_allows_legacy_happy_path_and_releases_lock(self):
        before = self.repo.sources()
        tasks.transition(self.repo.conn, self.repo.task_id, states.READY)
        candidate = self.repo.register(candidate_neutral(), "founder-legacy-happy")
        governed = promote_governed_candidate_review(
            self.repo.root, candidate.candidate_id)
        self.assertIn("result_id", governed)

        record = promotion.promote(candidate.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.PROMOTED, record.reasons)
        self.assertEqual((self.repo.root / "harness/_neutral_note.py").read_text(),
                         "VALUE = 1\n")
        self.assertEqual(set(self.repo.sources()) - set(before),
                         {"harness/_neutral_note.py"})
        self.assertEqual(len(promotion.audit_trail(self.repo.root)), 1)
        lock = self.repo.root / "_workspace/promotions/source-cas.lock"
        with lock.open("r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle, fcntl.LOCK_UN)

    def test_unadopted_policy_cannot_be_laundered_by_ordinary_promotion(self):
        # First establish trusted LKG A, then model the dangerous ordering:
        # policy B is not adopted, while the self-integrity axis was separately
        # recorded and is healthy.  Candidate review does not authorize B.
        promotion.snapshot(self.repo.root, "p-trusted-a", {})
        policy = self.repo.root / "harness/policy.py"
        policy.write_bytes(policy.read_bytes() + b"\n# unadopted policy B\n")
        self_integrity.record(self.repo.root, note="fixture models self axis only")
        self.assertTrue(self_integrity.verify(self.repo.root).ok)
        self.assertFalse(recovery._check_trust_root(
            self.repo.root, recovery.latest_lkg(self.repo.root)).ok)
        before = self.repo.sources()
        previous_lkg = recovery.latest_lkg(self.repo.root)
        tasks.transition(self.repo.conn, self.repo.task_id, states.READY)
        candidate = self.repo.register(candidate_neutral(), "unadopted-policy-b")
        promote_governed_candidate_review(self.repo.root, candidate.candidate_id)
        with patch.object(promotion.db, "project_root", return_value=self.repo.root):
            record = promotion.promote(candidate.candidate_id,
                root=self.repo.root, conn=self.repo.conn,
                test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertIn("unadopted protected source", " ".join(record.reasons))
        self.assertEqual(before, self.repo.sources())
        self.assertEqual(previous_lkg, recovery.latest_lkg(self.repo.root))

    def test_manual_review_does_not_authorize_legacy_promotion(self):
        before = self.repo.sources()
        candidate = self.repo.register(candidate_neutral(), "founder-manual-only")
        promotion.bind_governed_review(candidate.candidate_id, root=self.repo.root)
        self.repo.record_review_pass()
        record = promotion.promote(candidate.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)

    def test_failing_candidate_validation_leaves_legacy_source_unchanged(self):
        before = self.repo.sources()
        candidate = self.repo.register(candidate_breaks_the_suite(),
                                       "founder-failing-suite")
        promotion.bind_governed_review(candidate.candidate_id, root=self.repo.root)
        record = promotion.promote(candidate.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(record.decision, promotion.REJECTED, record.reasons)
        self.assertEqual(record.applied, [])
        self.assertEqual(self.repo.sources(), before)
        self.assertFalse(record.verification["ok"])

    def test_review_of_source_a_cannot_promote_changed_source_b(self):
        tasks.transition(self.repo.conn, self.repo.task_id, states.READY)
        candidate = self.repo.register(candidate_neutral(), "review-stale-source")
        promote_governed_candidate_review(self.repo.root, candidate.candidate_id)
        (self.repo.root / "harness/_unreviewed_source.py").write_text("VALUE = 2\n")
        before = self.repo.sources()
        record = promotion.promote(candidate.candidate_id, root=self.repo.root,
                                   test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertEqual(before, self.repo.sources())
        self.assertEqual([], record.applied)
        self.assertFalse(record.lkg)

    def test_one_candidate_review_cannot_authorize_another_on_different_producer_tasks(self):
        first = self.repo.register({"harness/_first_note.py": "VALUE = 1\n"},
                                   "reviewed-a")
        second = self.repo.register({"harness/_second_note.py": "VALUE = 2\n"},
                                    "unreviewed-b")
        # Each normal LEGACY candidate now has its own canonical Producer
        # outcome; Review reuse must still fail across candidate identities.
        self.assertNotEqual(first.review_task_id, second.review_task_id)
        promote_governed_candidate_review(self.repo.root, first.candidate_id)
        # Even a forged pointer to A's governed Task cannot turn its PASS into
        # candidate B's Review; the canonical Task contract names A and its hash.
        second_manifest = second.path / promotion.MANIFEST_NAME
        body = json.loads(second_manifest.read_text(encoding="utf-8"))
        body["governed_review"] = promotion.load_candidate(
            first.candidate_id, root=self.repo.root).governed_review
        second_manifest.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
        before = self.repo.sources()
        record = promotion.promote(second.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertEqual([], record.applied)
        self.assertFalse(record.lkg)
        self.assertEqual(before, self.repo.sources())

    def test_one_candidate_review_cannot_authorize_another_on_same_producer_task(self):
        # Two candidate IDs for the SAME exact frozen Producer output. Calling
        # Repo.register twice would create a second Producer and miss this case.
        entries = {"harness/_same_producer_note.py": "VALUE = 1\n"}
        first = self.repo.register(entries, "same-producer-reviewed-a")
        binding = first.producer_binding
        second = promotion.register(
            entries, root=self.repo.root, candidate_id="same-producer-unreviewed-b",
            review_task_id=binding["producer_task_id"],
            producer_outcome_id=binding["outcome_promotion_id"])
        self.assertNotEqual(first.candidate_id, second.candidate_id)
        self.assertEqual(first.review_task_id, second.review_task_id)
        for key in ("producer_task_id", "outcome_promotion_id", "claim_id",
                    "execution_unit_id", "producer_assignment_id", "output_sha256"):
            self.assertEqual(first.producer_binding[key], second.producer_binding[key], key)
        promote_governed_candidate_review(self.repo.root, first.candidate_id)
        first = promotion.load_candidate(first.candidate_id, root=self.repo.root)
        manifest_path = second.path / promotion.MANIFEST_NAME
        body = json.loads(manifest_path.read_text(encoding="utf-8"))
        body["governed_review"] = first.governed_review
        manifest_path.write_text(json.dumps(body, sort_keys=True), encoding="utf-8")
        before = self.repo.sources()
        lkg_before = recovery.latest_lkg(self.repo.root)
        record = promotion.promote(second.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertEqual([], record.applied)
        self.assertFalse(record.lkg)
        self.assertEqual(before, self.repo.sources())
        self.assertEqual(lkg_before, recovery.latest_lkg(self.repo.root))

    def test_same_candidate_id_with_changed_content_cannot_use_old_review(self):
        candidate = self.repo.register(candidate_neutral(), "reviewed-content-a")
        promote_governed_candidate_review(self.repo.root, candidate.candidate_id)
        target = candidate.path / promotion.FILES_NAME / "harness/_neutral_note.py"
        target.write_text("VALUE = 2\n", encoding="utf-8")
        manifest_path = candidate.path / promotion.MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["entries"][0]["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        before = self.repo.sources()
        record = promotion.promote(candidate.candidate_id, root=self.repo.root,
                                   conn=self.repo.conn, test_module="tests.test_ok")
        self.assertEqual(promotion.REJECTED, record.decision, record.reasons)
        self.assertIn("PRODUCER_BYTES_MISMATCH", " ".join(record.reasons))
        self.assertEqual([], record.applied)
        self.assertFalse(record.lkg)
        self.assertEqual(before, self.repo.sources())

    def test_competing_legacy_promotions_reject_stale_validated_source(self):
        tasks.transition(self.repo.conn, self.repo.task_id, states.READY)
        first = self.repo.register({"harness/_first_note.py": "VALUE = 1\n"},
                                   "race-first")
        promote_governed_candidate_review(self.repo.root, first.candidate_id)
        second = self.repo.register(candidate_neutral(), "race-second")
        promote_governed_candidate_review(self.repo.root, second.candidate_id)
        source_a = source_identity(self.repo.root)["source_sha256"]
        reached_lock = threading.Event()
        release_first = threading.Event()
        first_done = threading.Event()
        original_acquire = promotion._acquire_source_cas
        first_result = []

        def controlled_acquire(root, expected):
            if threading.current_thread().name == "first-promotion":
                self.assertEqual(source_a, expected)
                reached_lock.set()
                self.assertTrue(release_first.wait(240))
            return original_acquire(root, expected)

        def run_first():
            try:
                first_result.append(promotion.promote(
                    first.candidate_id, root=self.repo.root,
                    test_module="tests.test_ok"))
            finally:
                first_done.set()

        with patch.object(promotion, "_acquire_source_cas",
                          side_effect=controlled_acquire):
            worker = threading.Thread(target=run_first, name="first-promotion")
            worker.start()
            try:
                for _ in range(1800):
                    if reached_lock.wait(0.1) or first_done.is_set():
                        break
                self.assertTrue(reached_lock.is_set(),
                                f"P1 did not reach source lock: {first_result}")
                second_result = promotion.promote(
                    second.candidate_id, root=self.repo.root,
                    test_module="tests.test_ok")
            finally:
                release_first.set()
                worker.join(180)
        self.assertFalse(worker.is_alive())
        self.assertEqual(promotion.PROMOTED, second_result.decision,
                         second_result.reasons)
        self.assertEqual(1, len(first_result))
        self.assertEqual(promotion.REJECTED, first_result[0].decision,
                         first_result[0].reasons)
        self.assertIn("SOURCE_CHANGED_SINCE_VALIDATION",
                      " ".join(first_result[0].reasons))
        self.assertEqual([], first_result[0].applied)
        self.assertFalse(first_result[0].lkg)
        self.assertFalse((self.repo.root / "harness/_first_note.py").exists())
        self.assertTrue((self.repo.root / "harness/_neutral_note.py").exists())
        self.assertEqual(1, len(promotion.snapshot_provenance(self.repo.root)))
        self.assertEqual([], promotion.unfinished_promotions(self.repo.root))


if __name__ == "__main__":
    unittest.main()
