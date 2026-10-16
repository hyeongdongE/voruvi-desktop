"""Expected-source CAS at the existing promotion mutation boundary."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from deploy.authority.source_snapshot import source_identity
from harness import promotion


class PromotionSourceCASTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        subprocess.run(("git", "init", "-q"), cwd=self.root, check=True)
        (self.root / "app.py").write_text("A\n")
        subprocess.run(("git", "add", "app.py"), cwd=self.root, check=True)
        subprocess.run(("git", "-c", "user.email=test@example.invalid", "-c",
                        "user.name=Test", "commit", "-qm", "A"),
                       cwd=self.root, check=True)

    def test_source_a_cannot_promote_over_concurrent_b(self):
        expected = source_identity(self.root)["source_sha256"]
        locked = threading.Event()
        release = threading.Event()
        attempt = threading.Event()
        errors = []

        def trusted_writer():
            try:
                descriptor = promotion._acquire_source_cas(self.root, expected)
                locked.set()
                self.assertTrue(release.wait(5))
                (self.root / "app.py").write_text("B\n")
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)
            except BaseException as exc:
                errors.append(exc)
                locked.set()

        def stale_promoter():
            attempt.set()
            try:
                descriptor = promotion._acquire_source_cas(self.root, expected)
            except promotion.PromotionError as exc:
                errors.append(str(exc))
            else:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)
                errors.append("stale candidate was admitted")

        writer = threading.Thread(target=trusted_writer)
        writer.start()
        self.assertTrue(locked.wait(5))
        promoter = threading.Thread(target=stale_promoter)
        promoter.start()
        self.assertTrue(attempt.wait(5))
        release.set()
        writer.join(5)
        promoter.join(5)
        self.assertFalse(writer.is_alive() or promoter.is_alive())
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("STALE_SOURCE", str(errors[0]))
        self.assertEqual((self.root / "app.py").read_text(), "B\n")

    def test_exact_source_admitted_and_lock_is_reusable(self):
        expected = source_identity(self.root)["source_sha256"]
        for _ in range(2):
            descriptor = promotion._acquire_source_cas(self.root, expected)
            fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)

    def test_lock_wait_with_unchanged_source_succeeds(self):
        expected = source_identity(self.root)["source_sha256"]
        held = threading.Event()
        release = threading.Event()
        outcome = []

        def holder():
            descriptor = promotion._acquire_source_cas(self.root, expected)
            held.set()
            try:
                self.assertTrue(release.wait(5))
            finally:
                fcntl.flock(descriptor, fcntl.LOCK_UN)
                os.close(descriptor)

        worker = threading.Thread(target=holder)
        worker.start()
        self.assertTrue(held.wait(5))
        contender = threading.Thread(target=lambda: outcome.append(
            promotion._acquire_source_cas(self.root, expected)))
        contender.start()
        release.set()
        worker.join(5)
        contender.join(5)
        self.assertFalse(worker.is_alive() or contender.is_alive())
        self.assertEqual(1, len(outcome))
        fcntl.flock(outcome[0], fcntl.LOCK_UN)
        os.close(outcome[0])

    def test_missing_expected_source_is_not_a_cas_bypass(self):
        with self.assertRaisesRegex(promotion.PromotionError,
                                    "expected source fingerprint is required"):
            promotion._acquire_source_cas(self.root, None)

    def test_identity_failure_after_lock_fails_closed(self):
        expected = source_identity(self.root)["source_sha256"]
        with patch("deploy.authority.source_snapshot.source_identity",
                   side_effect=OSError("source changed during scan")):
            with self.assertRaisesRegex(promotion.PromotionError,
                                        "SOURCE_IDENTITY_UNAVAILABLE"):
                promotion._acquire_source_cas(self.root, expected)

    def test_isolated_candidate_cannot_enter_trusted_uid_validator(self):
        with (patch.object(promotion, "_self_integrity_findings", return_value=[]),
              patch.object(promotion, "unfinished_promotions", return_value=[]),
              patch.object(promotion, "load_candidate", return_value=
                    SimpleNamespace(items={"app.py": b"Worker output"},
                        execution_origin="ISOLATED_WORKER",
                        execution_provenance={"source_fingerprint":
                            source_identity(self.root)["source_sha256"]})),
              patch.object(promotion, "judge_axes") as axes,
              patch.object(promotion, "verify_tree") as verify):
            result = promotion.promote("cand_fixture", root=self.root,
                test_module="tests.test_fixture",
                expected_source_fingerprint=source_identity(self.root)["source_sha256"])
        self.assertEqual(result.decision, promotion.REJECTED)
        self.assertIn("ISOLATED_VALIDATION_NOT_READY", " ".join(result.reasons))
        axes.assert_not_called()
        verify.assert_not_called()

    def test_isolated_origin_is_persisted_and_cannot_be_downgraded_by_cli(self):
        fingerprint = source_identity(self.root)["source_sha256"]
        candidate = promotion.register({"app.py": b"B\n"}, root=self.root,
            review_task_id=7, execution_provenance={
                "origin": "ISOLATED_WORKER", "workspace_id": "wrk_" + "a" * 32,
                "task_id": 7, "execution_unit_id": "eu_fixture",
                "source_fingerprint": fingerprint,
                "result_fingerprint": "b" * 64})
        loaded = promotion.load_candidate(candidate.candidate_id, root=self.root)
        self.assertEqual(loaded.execution_origin, "ISOLATED_WORKER")
        with (patch.object(promotion, "_self_integrity_findings", return_value=[]),
              patch.object(promotion, "unfinished_promotions", return_value=[]),
              patch.object(promotion, "judge_axes") as axes,
              patch.object(promotion, "verify_tree") as verify):
            result = promotion.promote(candidate.candidate_id, root=self.root,
                                      test_module="tests.test_fixture")
        self.assertEqual(result.decision, promotion.REJECTED)
        self.assertIn("ISOLATED_CANDIDATE_PROVENANCE_REQUIRED", " ".join(result.reasons))
        axes.assert_not_called()
        verify.assert_not_called()

    def test_isolated_manifest_rejects_forged_provenance(self):
        with self.assertRaisesRegex(promotion.PromotionError,
                                    "invalid isolated execution provenance"):
            promotion.register({"app.py": b"B\n"}, root=self.root,
                review_task_id=7, execution_provenance={
                    "origin": "ISOLATED_WORKER",
                    "workspace_id": "../../canonical",
                    "task_id": 7,
                    "execution_unit_id": "eu_fixture",
                    "source_fingerprint": "a" * 64,
                    "result_fingerprint": "b" * 64})


if __name__ == "__main__":
    unittest.main()
