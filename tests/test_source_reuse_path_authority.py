"""Observed residual path mutations must not change proof authority."""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from argparse import Namespace
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from company.delivery_spine import (
    _canonical_runs_dir, _handoff_provenance, DeliverySpineError, link_artifact,
)
from company.project_source import bind_source
from company.project_source_reuse import promoted_source_proof
from harness import durable, tasks
from harness import execution_authority, self_integrity
from types import SimpleNamespace
from harness.cli import cmd_complete
from supervisor.workspace import open_workspace
from tests.governed_review_fixture import promote_governed_review
from tests import test_project_source


class SourceReusePathAuthorityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="source-reuse-paths-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        env = patch.dict(os.environ, {"SUPERVISOR_HOME": str(self.base / "supervisor")})
        env.start()
        self.addCleanup(env.stop)
        fixture = test_project_source.ProjectSourceTest("test_exact_claim_assignment_artifact_review_and_source_staleness")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        self.root, self.source = fixture.control, fixture.customer
        bind_source(fixture.company, self.root, fixture.project, self.source)
        (self.source / ".gitignore").write_text("__pycache__/\n")
        (self.source / "tests").mkdir()
        (self.source / "tests/test_app.py").write_text(
            "import unittest\nfrom pathlib import Path\n"
            "class AppTest(unittest.TestCase):\n"
            " def test_app(self):\n"
            "  self.assertIn('version = 1', Path('app.py').read_text())\n")
        commands = {"test_command": "python -m unittest discover -s tests -q",
                    "build_command": "python -m py_compile app.py",
                    "regression_command": "python -m unittest discover -s tests -q"}
        self.producer = fixture.make_task("Produce disposable application", commands)
        tasks.refresh_ready(fixture.harness, fixture.goal)
        promoted = promote_governed_review(self.root, self.producer,
            on_producer=lambda _: (self.source / "app.py").write_text("version = 1\n"),
            artifact_outputs=[{"kind": "IMPLEMENTATION", "body": {"entrypoint": "app.py"}}])
        self.run = promoted["supervisor_run_id"]
        self.workspace = open_workspace(self.source)
        self.handoff = self.workspace.runs_dir / f"fixture-{self.run}-handoff.json"
        self.output = next(a for a in json.loads(self.handoff.read_text())["artifacts"]
                           if a["kind"] == "IMPLEMENTATION")
        self.assignment = next(a for a in durable.list_runtime_assignments(root=self.root)
                               if a["task_id"] == self.producer and a["role"] == "WORKER")
        self.link = link_artifact(fixture.company, fixture.harness, self.root,
            project_id=fixture.project, logical_kind="IMPLEMENTATION", origin="SUPERVISOR_HANDOFF",
            artifact_id=self.output["artifact_id"], producer_task_id=self.producer,
            handoff_path=str(self.handoff), producer_assignment_id=self.assignment["assignment_id"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cmd_complete(Namespace(root=self.root, task=self.producer)), 0)
        self.assurance = fixture.make_task("Inspect existing disposable source", commands)
        self.baseline = promoted_source_proof(self.root, self.assurance)
        self.assertIsNotNone(self.baseline)

    def test_db_path_mutation_cannot_admit_noncanonical_link(self):
        clone = self.base / "redirected-company.db"
        with sqlite3.connect(clone) as cloned:
            self.fixture.company.backup(cloned)
            cloned.execute("UPDATE project_artifact_links SET link_id=? WHERE link_id=?",
                           ("noncanonical-link", self.link["link_id"]))
        self.assertIsNone(self.fixture.company.execute(
            "SELECT 1 FROM project_artifact_links WHERE link_id='noncanonical-link'").fetchone())
        with patch("company.db.db_path", return_value=clone) as redirected:
            self.assertIsNone(promoted_source_proof(self.root, self.assurance,
                                                   link_id="noncanonical-link"))
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)
            redirected.assert_not_called()
        with patch("company.db.db_path", side_effect=RuntimeError("mutated path adapter")):
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)

    def test_workspace_mutation_cannot_admit_relocated_records(self):
        redirected = replace(self.workspace, state_root=self.base / "redirected-state").ensure()
        for path in self.workspace.runs_dir.glob(f"*-{self.run}*.json"):
            shutil.copy2(path, redirected.runs_dir / path.name)
        relocated = redirected.runs_dir / self.handoff.name
        with patch("supervisor.workspace.open_workspace", return_value=redirected) as adapter:
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)
            with self.assertRaisesRegex(DeliverySpineError, "does not belong"):
                _handoff_provenance(self.root, self.fixture.harness,
                    task_id=self.producer, assignment_id=self.assignment["assignment_id"],
                    handoff_path=str(relocated), artifact_id=self.output["artifact_id"],
                    run_root=self.source)
            adapter.assert_not_called()
        with patch("supervisor.workspace.open_workspace", side_effect=RuntimeError("mutated workspace")):
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)

    def test_harness_db_selectors_cannot_redirect_source_proof(self):
        with patch("harness.db.db_path", return_value=self.base / "wrong-harness.db") as selector:
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)
            selector.assert_not_called()
        with patch("harness.db.connect_readonly", side_effect=RuntimeError("mutated Harness adapter")):
            self.assertEqual(promoted_source_proof(self.root, self.assurance), self.baseline)


class CanonicalRunsLayoutTest(unittest.TestCase):
    def test_mutated_project_root_cannot_skip_live_integrity(self):
        live = Path(execution_authority.__file__).resolve().parents[1]
        with patch("harness.db.project_root", return_value=Path("/unrelated-root")) as selector, \
             patch.object(self_integrity, "verify", return_value=SimpleNamespace(ok=False)) as verify:
            with self.assertRaisesRegex(execution_authority.OutcomeRejected, "integrity"):
                execution_authority.require_source_reuse_integrity(live)
            verify.assert_called_once_with(live)
            selector.assert_not_called()

    def test_existing_layout_matches_for_default_and_configured_home(self):
        with tempfile.TemporaryDirectory(prefix="canonical-runs-layout-") as temp:
            root = Path(temp) / "repo"
            root.mkdir()
            (root / ".git").mkdir()
            with patch.dict(os.environ):
                os.environ.pop("SUPERVISOR_HOME", None)
                self.assertEqual(_canonical_runs_dir(root), open_workspace(root).runs_dir.resolve())
            with patch.dict(os.environ, {"SUPERVISOR_HOME": str(Path(temp) / "states")}):
                self.assertEqual(_canonical_runs_dir(root), open_workspace(root).runs_dir.resolve())


if __name__ == "__main__":
    unittest.main()
