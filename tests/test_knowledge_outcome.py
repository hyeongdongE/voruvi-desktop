"""Phase 4 outcome feedback stays in disposable Knowledge/Company state."""
from __future__ import annotations

import json
import hashlib
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from company import db as company_db
from engineering_quality.conventions import check_conventions
from engineering_quality.evidence import record_check
from harness import tasks
from knowledge.autonomy import Autonomy
from knowledge.context import compile_working_set, record_reuse_events
from knowledge.gateway import Gateway
from knowledge import growth, ledger, review
from knowledge.outcome import OutcomeRejected, record_application, record_check_outcome
from tests.test_knowledge_autonomy import AutonomyCase, FakeReviewer


class OutcomeCase(AutonomyCase):
    QUERY = "React feature component API client boundary avoids direct fetch"
    RULE = "API_CLIENT_BOUNDARY"
    ARTIFACT = "b" * 64

    def setUp(self):
        super().setUp()
        self.root = Path(self._temp.name) / "project-repo"
        self.root.mkdir()
        self.candidate = self.propose(
            type="TEST_PATTERN", title="React API client boundary",
            problem="Feature components called fetch directly.",
            observed_facts=["The React convention check found direct fetch in a feature component."],
            lesson="React feature components should use the API client boundary instead of direct fetch.",
            applies_when=["React feature components call backend APIs"],
            does_not_apply_when=["server-only Java code"],
            quality_check="conventions", quality_rule=self.RULE,
            role="frontend.development", stack_profile="react-ts")
        self.cycle(hours=self.created_plus(self.candidate, 25))
        self.assertEqual(self.gateway.read(self.candidate["note_id"])["status"], "canonical")
        self.gateway = Gateway(self.root, vault=self.vault_path, db_path=self.db_path,
                               company_session_id="cs_test")

    def project(self, project_id: int, task_id: int):
        if task_id != 1:
            self.task(task_id)
        self.sql("UPDATE tasks SET validation_requirements=? WHERE id=?",
                 (json.dumps({"project_id": project_id,
                              "required_capability": "frontend.development",
                              "engineering_quality": {"stack_profile": "react-ts"}}),
                  task_id))
        link_id = f"plink_{project_id}"
        with company_db.connect(self.root) as conn:
            conn.execute("INSERT INTO projects(id,name,state,created_at,updated_at) "
                         "VALUES(?,?, 'BUILDING','2026-09-20','2026-09-20')",
                         (project_id, f"Project {project_id}"))
            conn.execute("INSERT INTO project_artifact_links (link_id,project_id,logical_kind,version,origin,artifact_id,artifact_sha256,handoff_path,producer_task_id,producer_assignment_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (link_id, project_id, "DELIVERABLE", 1, "COMPANY",
                          f"artifact_{project_id}", self.ARTIFACT, None,
                          task_id, None, "2026-09-20"))
            conn.commit()
        working = compile_working_set(self.gateway, self.QUERY, consumer="codex",
                                      task_id=task_id, role="frontend.development",
                                      stack_profile="react-ts")
        self.assertTrue(working.available)
        self.assertTrue(any(i["kind"] == "knowledge_experience" for i in working.items))
        return link_id

    def test_role_and_stack_scope_excludes_other_tasks(self):
        other = compile_working_set(self.gateway, self.QUERY, record_reuse=False,
                                    role="backend.development",
                                    stack_profile="spring-java")
        self.assertFalse(any(i["kind"] == "knowledge_experience" for i in other.items))
        self.assertTrue(any(i["kind"] == "knowledge_experience" for i in
                            compile_working_set(self.gateway, self.QUERY,
                                                record_reuse=False,
                                                role="frontend.development",
                                                stack_profile="react-ts").items))
        with self.gateway.ledger.connect() as conn:
            path = conn.execute("SELECT path FROM knowledge_notes WHERE note_id=?",
                                (self.candidate["note_id"],)).fetchone()[0]
        prompt = review.build_prompt(self.gateway.vault.read_note(path), "test evidence")
        self.assertIn("quality-rule:API_CLIENT_BOUNDARY", prompt)
        self.assertIn("role:frontend.development", prompt)

    def test_role_or_stack_forged_application_is_rejected(self):
        self.project(1, 1)
        for capability, stack in (("backend.development", "react-ts"),
                                  ("frontend.development", "spring-java")):
            self.sql("UPDATE tasks SET validation_requirements=? WHERE id=1",
                     (json.dumps({"project_id": 1,
                                  "required_capability": capability,
                                  "engineering_quality": {"stack_profile": stack}}),))
            with self.assertRaisesRegex(OutcomeRejected, "NOT_APPLICABLE"):
                record_application(
                    self.gateway, note_id=self.candidate["note_id"], task_id=1,
                    artifact_link_id="plink_1", expected_check="conventions",
                    expected_rule=self.RULE, action="forged application")

    def application(self, project_id: int, task_id: int):
        link = self.project(project_id, task_id)
        return record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=task_id,
            artifact_link_id=link, expected_check="conventions",
            expected_rule=self.RULE, action="Used the React API client boundary")

    def check(self, task_id: int, *, status="PASS", rule=None,
              created_at: str | None = None):
        summary = json.dumps({"check": "conventions", "status": status,
                              "artifact_sha256": self.ARTIFACT}, sort_keys=True)
        self.sql("INSERT INTO runs(task_id,kind,result,command,summary,fingerprint,created_at) "
                 "VALUES(?,'test',?,'engineering-quality:conventions',?,'f',?)",
                 (task_id, status.lower(), summary, created_at or ledger.now()))
        run_id = self.rows("SELECT MAX(id) FROM runs")[0][0]
        if rule:
            self.sql("INSERT INTO findings(run_id,task_id,category,severity,detail,evidence,created_at) "
                     "VALUES(?,?,'architecture','major','convention failed',?,'2026-09-20')",
                     (run_id, task_id, json.dumps({"rule": rule})))
        return run_id

    def cycle_now(self):
        return Autonomy(self.gateway, max_reviews=0).run()

    def test_references_and_manual_contradictions_never_change_trust(self):
        for task in (11, 12, 13):
            record_reuse_events(self.gateway,
                                [("REFERENCED", self.candidate["note_id"], None)],
                                consumer="codex", task_id=task, query="mentioned")
        record_reuse_events(self.gateway,
                            [("CONTRADICTED", self.candidate["note_id"], None)],
                            consumer="codex", task_id=13, query="self report")
        self.cycle_now()
        with self.gateway.ledger.connect() as conn:
            self.assertEqual(conn.execute(
                "SELECT trust FROM knowledge_trust WHERE note_id=?",
                (self.candidate["note_id"],)).fetchone()[0], "provisional")

    def test_two_independent_projects_supported_establish_current_revision(self):
        for project_id in (1, 2):
            app = self.application(project_id, project_id)
            result = record_check_outcome(self.gateway,
                                          application_id=app["application_id"],
                                          test_run_id=self.check(project_id))
            self.assertEqual(result["stage"], "SUPPORTED_BY_OUTCOME")
        report = self.cycle_now()
        self.assertIn("ESTABLISHED", [x["kind"] for x in report.events])

    def test_exact_rule_failure_contests_but_unrelated_failure_is_inconclusive(self):
        app = self.application(1, 1)
        unrelated = record_check_outcome(
            self.gateway, application_id=app["application_id"],
            test_run_id=self.check(1, status="FAIL", rule="IMAGE_ALT_REQUIRED"))
        self.assertEqual(unrelated["stage"], "INCONCLUSIVE")
        self.assertNotIn("CONTESTED", [x["kind"] for x in self.cycle_now().events])
        contradicted = record_check_outcome(
            self.gateway, application_id=app["application_id"],
            test_run_id=self.check(1, status="FAIL", rule=self.RULE))
        self.assertEqual(contradicted["stage"], "CONTRADICTED_BY_OUTCOME")
        self.assertIn("CONTESTED", [x["kind"] for x in self.cycle_now().events])
        self.assertFalse(any(i["kind"] == "knowledge_experience" for i in
                             compile_working_set(self.gateway, self.QUERY,
                                                 record_reuse=False).items))

    def test_no_context_or_wrong_project_or_revision_is_denied(self):
        self.sql("UPDATE tasks SET validation_requirements=? WHERE id=1",
                 (json.dumps({"project_id": 1,
                              "required_capability": "frontend.development",
                              "engineering_quality": {"stack_profile": "react-ts"}}),))
        with self.assertRaisesRegex(OutcomeRejected, "EXACT_KNOWLEDGE_REVISION_NOT_INCLUDED"):
            record_application(self.gateway, note_id=self.candidate["note_id"],
                               task_id=1, artifact_link_id="none",
                               expected_check="conventions", expected_rule=self.RULE,
                               action="claim")
        self.project(2, 2)
        with self.assertRaisesRegex(OutcomeRejected, "APPLICATION_ARTIFACT_NOT_OWNED"):
            record_application(self.gateway, note_id=self.candidate["note_id"],
                               task_id=2, artifact_link_id="plink_1",
                               expected_check="conventions", expected_rule=self.RULE,
                               action="claim")

    def test_application_and_outcome_retry_are_idempotent(self):
        first = self.application(1, 1)
        second = record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=1,
            artifact_link_id="plink_1", expected_check="conventions",
            expected_rule=self.RULE, action="Used the React API client boundary")
        self.assertEqual(first["application_id"], second["application_id"])
        run_id = self.check(1)
        outcome = record_check_outcome(self.gateway,
                                       application_id=first["application_id"],
                                       test_run_id=run_id)
        retry = record_check_outcome(self.gateway,
                                     application_id=first["application_id"],
                                     test_run_id=run_id)
        self.assertEqual(outcome["outcome_id"], retry["outcome_id"])

    def test_direct_outcome_stage_forgery_is_not_public_reuse_api(self):
        with self.assertRaisesRegex(ValueError, "canonical path"):
            record_reuse_events(
                self.gateway,
                [("SUPPORTED_BY_OUTCOME", self.candidate["note_id"], None)],
                consumer="codex", task_id=1, query="claimed PASS")

    def test_one_supported_project_remains_provisional(self):
        app = self.application(1, 1)
        record_check_outcome(self.gateway, application_id=app["application_id"],
                             test_run_id=self.check(1))
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])

    def test_deleted_or_modified_outcome_run_cannot_establish(self):
        app1 = self.application(1, 1)
        run1 = self.check(1)
        record_check_outcome(self.gateway, application_id=app1["application_id"],
                             test_run_id=run1)
        app2 = self.application(2, 2)
        run2 = self.check(2)
        record_check_outcome(self.gateway, application_id=app2["application_id"],
                             test_run_id=run2)
        self.sql("DELETE FROM runs WHERE id=?", (run2,))
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])
        self.sql("UPDATE runs SET summary='{}' WHERE id=?", (run1,))
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])

    def test_removed_artifact_or_inclusion_cannot_establish(self):
        for project_id in (1, 2):
            app = self.application(project_id, project_id)
            record_check_outcome(self.gateway, application_id=app["application_id"],
                                 test_run_id=self.check(project_id))
        with company_db.connect(self.root) as company:
            company.execute("DELETE FROM project_artifact_links WHERE link_id='plink_2'")
            company.commit()
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])
        with company_db.connect(self.root) as company:
            company.execute("INSERT INTO project_artifact_links (link_id,project_id,logical_kind,version,origin,artifact_id,artifact_sha256,handoff_path,producer_task_id,producer_assignment_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            ("plink_2", 2, "DELIVERABLE", 1, "COMPANY", "artifact_2",
                             self.ARTIFACT, None, 2, None, "2026-09-20"))
            company.commit()
        self.sql("DELETE FROM knowledge_reuse WHERE stage='INCLUDED' AND task_id=2")
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])

    def test_outcome_acceptance_reloads_inclusion_and_project_scope(self):
        app = self.application(1, 1)
        run = self.check(1)
        self.sql("DELETE FROM knowledge_reuse WHERE stage='INCLUDED' AND task_id=1")
        with self.assertRaisesRegex(OutcomeRejected, "APPLICATION_INCLUSION_CHANGED"):
            record_check_outcome(self.gateway, application_id=app["application_id"],
                                 test_run_id=run)
        self.project(2, 2)
        second = record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=2,
            artifact_link_id="plink_2", expected_check="conventions",
            expected_rule=self.RULE, action="used API client")
        second_run = self.check(2)
        self.sql("UPDATE tasks SET validation_requirements=? WHERE id=2",
                 (json.dumps({"project_id": 2,
                              "required_capability": "backend.development",
                              "engineering_quality": {"stack_profile": "spring-java"}}),))
        with self.assertRaisesRegex(OutcomeRejected, "APPLICATION_TASK_SCOPE_CHANGED"):
            record_check_outcome(self.gateway, application_id=second["application_id"],
                                 test_run_id=second_run)

    def test_pre_application_pass_cannot_be_reused_as_outcome(self):
        self.project(1, 1)
        prior = self.check(1, created_at=(datetime.now(timezone.utc) -
                                         timedelta(minutes=1)).isoformat())
        app = record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=1,
            artifact_link_id="plink_1", expected_check="conventions",
            expected_rule=self.RULE, action="Used API client")
        with self.assertRaisesRegex(OutcomeRejected, "OUTCOME_PRECEDES_APPLICATION"):
            record_check_outcome(self.gateway, application_id=app["application_id"],
                                 test_run_id=prior)

    def test_unresolved_matching_finding_prevents_support(self):
        app = self.application(1, 1)
        self.check(1, status="FAIL", rule=self.RULE)
        result = record_check_outcome(self.gateway,
                                      application_id=app["application_id"],
                                      test_run_id=self.check(1))
        self.assertEqual(result["stage"], "INCONCLUSIVE")

    def test_external_vault_edit_invalidates_support_until_governed_revision(self):
        for project_id in (1, 2):
            app = self.application(project_id, project_id)
            record_check_outcome(self.gateway,
                                 application_id=app["application_id"],
                                 test_run_id=self.check(project_id))
        with self.gateway.ledger.connect() as conn:
            path = conn.execute("SELECT path FROM knowledge_notes WHERE note_id=?",
                                (self.candidate["note_id"],)).fetchone()[0]
        vault_file = self.gateway.vault.resolve(path)
        vault_file.write_text(vault_file.read_text(encoding="utf-8") +
                              "\nExternal unsanctioned edit.\n", encoding="utf-8")
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])
        with self.assertRaisesRegex(OutcomeRejected, "KNOWLEDGE_VAULT_CONTENT_DIFFERS"):
            record_application(
                self.gateway, note_id=self.candidate["note_id"], task_id=1,
                artifact_link_id="plink_1", expected_check="conventions",
                expected_rule=self.RULE, action="claimed reuse")

    def test_real_convention_failure_rework_and_cross_project_learning(self):
        app_root = self.root / "taskboard"
        source = app_root / "src" / "features" / "TaskList.tsx"
        source.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(app_root)], check=True,
                       capture_output=True)
        source.write_text("export function TaskList(){ fetch('/api/tasks'); return <div/> }\n",
                          encoding="utf-8")
        first_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        self.project(1, 1)
        with company_db.connect(self.root) as company:
            company.execute("UPDATE project_artifact_links SET artifact_sha256=? "
                            "WHERE link_id='plink_1'", (first_hash,))
            company.commit()
        broken = check_conventions(app_root, profile="react-ts")
        self.assertEqual(broken["status"], "FAIL")
        with self.gateway.ledger.connect() as conn:
            failed = record_check(conn, app_root, task_id=1,
                                  check_name="conventions", result=broken,
                                  artifact_sha256=first_hash)
        self.assertEqual(len(failed["finding_ids"]), 1)
        self.assertEqual(broken["findings"][0]["rule"], self.RULE)

        # Rework creates a new project artifact identity, not a mutation of v1.
        source.write_text("import { apiClient } from '../api/client';\n"
                          "export function TaskList(){ apiClient.tasks(); return <div/> }\n",
                          encoding="utf-8")
        second_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        with company_db.connect(self.root) as company:
            company.execute("INSERT INTO project_artifact_links (link_id,project_id,logical_kind,version,origin,artifact_id,artifact_sha256,handoff_path,producer_task_id,producer_assignment_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            ("plink_1_v2", 1, "DELIVERABLE", 2, "COMPANY",
                             "artifact_1_v2", second_hash, None, 1, None, "2026-09-21"))
            company.commit()
        applied = record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=1,
            artifact_link_id="plink_1_v2", expected_check="conventions",
            expected_rule=self.RULE, action="Moved TaskList API access to apiClient")
        corrected = check_conventions(app_root, profile="react-ts")
        self.assertEqual(corrected["status"], "PASS")
        with self.gateway.ledger.connect() as conn:
            passed = record_check(conn, app_root, task_id=1,
                                  check_name="conventions", result=corrected,
                                  artifact_sha256=second_hash)
            fingerprint = conn.execute("SELECT fingerprint FROM runs WHERE id=?",
                                       (passed["test_run_id"],)).fetchone()[0]
            tasks.resolve_finding(conn, 1, failed["finding_ids"][0],
                                  reason="API client boundary implemented in v2",
                                  evidence_run=passed["test_run_id"],
                                  fingerprint=fingerprint)
        self.assertEqual(record_check_outcome(
            self.gateway, application_id=applied["application_id"],
            test_run_id=passed["test_run_id"])["stage"], "SUPPORTED_BY_OUTCOME")
        self.assertNotIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])

        # Independent second project applies the exact revision and reruns the
        # real check. Two project outcomes, not two references, establish it.
        self.project(2, 2)
        with company_db.connect(self.root) as company:
            company.execute("UPDATE project_artifact_links SET artifact_sha256=? "
                            "WHERE link_id='plink_2'", (second_hash,))
            company.commit()
        second = record_application(
            self.gateway, note_id=self.candidate["note_id"], task_id=2,
            artifact_link_id="plink_2", expected_check="conventions",
            expected_rule=self.RULE, action="Used apiClient in TaskList")
        with self.gateway.ledger.connect() as conn:
            second_pass = record_check(conn, app_root, task_id=2,
                                       check_name="conventions", result=corrected,
                                       artifact_sha256=second_hash)
        record_check_outcome(self.gateway, application_id=second["application_id"],
                             test_run_id=second_pass["test_run_id"])
        self.assertIn("ESTABLISHED", [x["kind"] for x in self.cycle_now().events])
        metrics = growth.collect(self.root, db_path=self.db_path)["metrics"]
        self.assertEqual(metrics["knowledge_outcome_events"]["APPLIED"], 2)
        self.assertEqual(metrics["knowledge_outcome_events"]["SUPPORTED_BY_OUTCOME"], 2)
        self.assertEqual(metrics["knowledge_applied_projects"], 2)


class FullLoopDogfoodCase(AutonomyCase):
    """Failure → correction → Harvest → candidate Review → future reuse."""

    def test_taskboard_learning_loop_with_real_check_and_disposable_projects(self):
        from tests.test_knowledge_harvest import lesson

        root = Path(self._temp.name) / "learning-company"
        root.mkdir()
        self.gateway = Gateway(root, vault=self.vault_path, db_path=self.db_path,
                               company_session_id="cs_test")
        app_root = root / "taskboard"
        source = app_root / "src" / "features" / "TaskList.tsx"
        source.parent.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(app_root)], check=True,
                       capture_output=True)
        source.write_text("export function TaskList(){ fetch('/api/tasks'); return <div/> }\n",
                          encoding="utf-8")
        bad_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        bad_result = check_conventions(app_root, profile="react-ts")
        self.assertEqual(bad_result["status"], "FAIL")
        with self.gateway.ledger.connect() as conn:
            failed = record_check(conn, app_root, task_id=1, check_name="conventions",
                                  result=bad_result, artifact_sha256=bad_hash)

        source.write_text("import { apiClient } from '../api/client';\n"
                          "export function TaskList(){ apiClient.tasks(); return <div/> }\n",
                          encoding="utf-8")
        good_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        good_result = check_conventions(app_root, profile="react-ts")
        self.assertEqual(good_result["status"], "PASS")
        with self.gateway.ledger.connect() as conn:
            fixed = record_check(conn, app_root, task_id=1, check_name="conventions",
                                 result=good_result, artifact_sha256=good_hash)
            current_fingerprint = conn.execute(
                "SELECT fingerprint FROM runs WHERE id=?",
                (fixed["test_run_id"],)).fetchone()[0]
            tasks.resolve_finding(conn, 1, failed["finding_ids"][0],
                                  reason="TaskList moved to the API client boundary",
                                  evidence_run=fixed["test_run_id"],
                                  fingerprint=current_fingerprint)

        candidate = self.propose(**lesson(
            type="TEST_PATTERN", title="React feature API client boundary",
            problem="The TaskBoard feature component called fetch directly.",
            observed_facts=["The canonical React convention check failed for direct fetch.",
                            "After rework, the same check passed."],
            lesson="React feature components should call the API client boundary instead of fetch directly.",
            applies_when=["React feature components call backend APIs"],
            does_not_apply_when=["server-only Java code"],
            run_refs=[failed["test_run_id"], fixed["test_run_id"]],
            quality_check="conventions", quality_rule="API_CLIENT_BOUNDARY",
            role="frontend.development", stack_profile="react-ts"))
        self.assertEqual(candidate["status"], "VALIDATED")
        reviewer = FakeReviewer()
        reviewed = self.cycle(reviewer, hours=self.created_plus(candidate, 25))
        self.assertIn("PROMOTED", self.kinds(reviewed))
        self.assertEqual(reviewer.calls[0][0], "codex")
        self.assertEqual(self.gateway.read(candidate["note_id"])["status"], "canonical")

        for project_id in (2, 3):
            self.task(project_id)
            self.sql("UPDATE tasks SET validation_requirements=? WHERE id=?",
                     (json.dumps({"project_id": project_id,
                                  "required_capability": "frontend.development",
                                  "engineering_quality": {"stack_profile": "react-ts"}}),
                      project_id))
            with company_db.connect(root) as company:
                company.execute("INSERT INTO projects(id,name,state,created_at,updated_at) "
                                "VALUES(?,?, 'BUILDING','2026-09-20','2026-09-20')",
                                (project_id, f"TaskBoard {project_id}"))
                company.execute("INSERT INTO project_artifact_links (link_id,project_id,logical_kind,version,origin,artifact_id,artifact_sha256,handoff_path,producer_task_id,producer_assignment_id,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                                (f"future_{project_id}", project_id, "DELIVERABLE", 1,
                                 "COMPANY", f"artifact_{project_id}", good_hash,
                                 None, project_id, None, "2026-09-20"))
                company.commit()
            working = compile_working_set(
                self.gateway, "React feature component API client fetch boundary",
                task_id=project_id, role="frontend.development",
                stack_profile="react-ts")
            self.assertTrue(any(i["kind"] == "knowledge_experience"
                                for i in working.items))
            applied = record_application(
                self.gateway, note_id=candidate["note_id"], task_id=project_id,
                artifact_link_id=f"future_{project_id}", expected_check="conventions",
                expected_rule="API_CLIENT_BOUNDARY", action="Used apiClient in TaskList")
            with self.gateway.ledger.connect() as conn:
                checked = record_check(conn, app_root, task_id=project_id,
                                       check_name="conventions", result=good_result,
                                       artifact_sha256=good_hash)
            self.assertEqual(record_check_outcome(
                self.gateway, application_id=applied["application_id"],
                test_run_id=checked["test_run_id"])["stage"], "SUPPORTED_BY_OUTCOME")
            events = self.cycle().events
            self.assertEqual("ESTABLISHED" in [e["kind"] for e in events],
                             project_id == 3)
