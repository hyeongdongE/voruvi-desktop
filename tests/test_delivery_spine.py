"""Phase 1 project request and cross-store relationship tests."""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from company import db as company_db
from company import contracts, gates, state
from company.orchestrator import GateError, Orchestrator
from company.delivery_spine import (
    DeliverySpineError, bind_goal, create_goal, create_project,
    project_request, request_work, link_artifact, artifact_link,
    consume_artifact,
    plan_project, delivery_readiness,
    create_rework, attach_revised_artifact,
    record_artifact_review, resolve_rework_finding,
)
from harness import db as harness_db
from harness import durable, fingerprint as harness_fingerprint, tasks as harness_tasks
from harness import states as harness_states, validate as harness_validate
from supervisor.artifacts import Artifact, Handoff
from supervisor.workspace import open_workspace
from tests.test_company import CompanyTestBase
from tests.governed_review_fixture import promote_governed_review


def request(original: str = "Build a small task app.\n") -> dict:
    return {
        "original_request": original,
        "business_goal": "Help a team manage tasks",
        "target_users": ["small teams"],
        "scope": ["create and complete tasks"],
        "constraints": ["private pilot"],
        "references": [],
        "quality_expectations": ["responsive layout"],
        "delivery_expectations": ["working source and test report"],
        "project_acceptance_criteria": ["user can create a task"],
        "required_artifacts": ["PRODUCT_SPEC", "DESIGN_SPEC", "DELIVERABLE"],
    }


class DeliverySpineCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.supervisor_home = self.root / "supervisor-home"
        env = patch.dict(os.environ, {
            "SUPERVISOR_HOME": str(self.supervisor_home),
            "REGISTRY_HOME": str(self.root / "registry-home"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.company = company_db.connect(self.root)
        self.harness = harness_db.connect(self.root)
        self.addCleanup(self.company.close)
        self.addCleanup(self.harness.close)

    def test_equivalent_review_request_reuse_preserves_exact_contract_and_history(self):
        from company.delivery_spine import _compatible_current_artifact_review
        project = create_project(self.company, "Equivalent exact review", request())
        goal = create_goal(self.company, self.harness, project, "Review")
        producer = request_work(self.company, self.harness, self.root,
            project_id=project, goal_id=goal, objective="Plan", acceptance_criteria=["Intent"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC")
        self.company.execute("INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
            "schema_version,payload,created_at) VALUES(?, 'equivalent', 'ProductSpec',1,'{}',?)",
            (project, company_db.now()))
        self.company.commit()
        link = link_artifact(self.company, self.harness, self.root, project_id=project,
            logical_kind="PRODUCT_SPEC", origin="COMPANY", artifact_id="equivalent",
            producer_task_id=producer)
        ids = [request_work(self.company, self.harness, self.root,
            project_id=project, goal_id=goal, objective=f"Exact review {n}",
            acceptance_criteria=["Explicit required clause"], required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT", artifact_refs=[link["link_id"]],
            review_perspective="CODE", read_only_artifact_review=True) for n in (1, 2)]
        original = harness_tasks.resolve_task(self.harness, ids[0])
        replacement = harness_tasks.resolve_task(self.harness, ids[1])
        # Fixture association; actual eligibility is separately governed by _review_current.
        self.company.execute("INSERT INTO project_artifact_reviews(link_id,review_task_id,project_id,created_at) "
                             "VALUES(?,?,?,?)", (link["link_id"], ids[1], project, company_db.now()))
        def check(eligible=True):
            with patch("company.delivery_spine._review_current", return_value=eligible):
                return _compatible_current_artifact_review(self.company, self.harness,
                    self.root, original, link["link_id"])
        self.assertTrue(check())
        self.assertFalse(check(False))
        self.assertEqual(harness_tasks.resolve_task(self.harness, ids[0])["status"], "PLANNED")
        validation = harness_tasks.validation(replacement)
        for key, wrong in (("project_id", project + 1),
                           ("artifact_review_target", {"link_id": "other", "artifact_sha256": "other"}),
                           ("engineering_review_perspective", {"name": "SECURITY", "version": 1}),
                           ("quality_review_target", {"dimension": "VISUAL"})):
            altered = {**validation, key: wrong}
            self.harness.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                                 (json.dumps(altered), ids[1]))
            self.assertFalse(check(), key)
        self.harness.execute("UPDATE tasks SET validation_requirements=?,acceptance_criteria=? WHERE id=?",
            (json.dumps(validation), json.dumps(["Broad PASS"]), ids[1]))
        self.assertFalse(check())

    def test_required_type_projection_preserves_current_rows_and_exact_priority(self):
        from company.delivery_spine import _required_artifact_candidates, _material_kind
        project = create_project(self.company, "Type projection", request())
        other = create_project(self.company, "Unrelated", request())
        for pid, kind, version, origin in (
                (project, "FRONTEND_IMPLEMENTATION", 1, "SUPERVISOR_HANDOFF"),
                (project, "FRONTEND_IMPLEMENTATION", 2, "SUPERVISOR_HANDOFF"),
                (project, "BACKEND_IMPLEMENTATION", 1, "SUPERVISOR_HANDOFF"),
                (project, "BrowserQAReport", 1, "COMPANY"),
                (other, "IMPLEMENTATION", 1, "COMPANY")):
            identity = f"{pid}-{kind}-{version}"
            self.company.execute(
                "INSERT INTO project_artifact_links(link_id,project_id,logical_kind,version,"
                "origin,artifact_id,artifact_sha256,producer_task_id,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)", (identity, pid, kind, version, origin,
                identity, "a" * 64, 1, company_db.now()))
        self.company.commit()
        rows = _required_artifact_candidates(self.company, project, "IMPLEMENTATION")
        self.assertEqual({(x["logical_kind"], x["version"]) for x in rows},
                         {("FRONTEND_IMPLEMENTATION", 2), ("BACKEND_IMPLEMENTATION", 1)})
        qa = _required_artifact_candidates(self.company, project, "QA_REPORT")
        self.assertEqual([x["logical_kind"] for x in qa], ["BrowserQAReport"])
        self.assertEqual(_required_artifact_candidates(self.company, project, "DELIVERABLE"), [])
        self.assertEqual(_required_artifact_candidates(self.company, project, "TEST_RESULT"), [])
        self.assertEqual(_material_kind("TEST_RESULT", "SUPERVISOR_HANDOFF"), "TestEvidence")
        self.assertEqual(_material_kind("DELIVERABLE", "SUPERVISOR_HANDOFF"), "ReleaseEvidence")
        self.company.execute(
            "INSERT INTO project_artifact_links(link_id,project_id,logical_kind,version,"
            "origin,artifact_id,artifact_sha256,producer_task_id,created_at)"
            " VALUES('direct',?,'IMPLEMENTATION',1,'SUPERVISOR_HANDOFF','direct',?,1,?)",
            (project, "a" * 64, company_db.now()))
        self.company.commit()
        self.assertEqual([x["link_id"] for x in _required_artifact_candidates(
            self.company, project, "IMPLEMENTATION")], ["direct"])

    def test_secondary_test_result_requires_real_completed_qa_and_exact_material(self):
        project = create_project(self.company, "QA secondary", request())
        goal = create_goal(self.company, self.harness, project, "QA")
        qa = request_work(self.company, self.harness, self.root, project_id=project,
            goal_id=goal, objective="Actual integration QA", acceptance_criteria=["Real tests"],
            required_capability="test.run", expected_artifact_kind="EngineeringResult")
        with self.assertRaisesRegex(DeliverySpineError, "eligible completed QA"):
            link_artifact(self.company, self.harness, self.root, project_id=project,
                logical_kind="TEST_RESULT", origin="SUPERVISOR_HANDOFF", artifact_id="manual",
                producer_task_id=qa, handoff_path="manual.json", producer_assignment_id="fake")
        implementation = request_work(self.company, self.harness, self.root,
            project_id=project, goal_id=goal, objective="Frontend", acceptance_criteria=["Frontend"],
            required_capability="frontend.implement", expected_artifact_kind="FRONTEND_IMPLEMENTATION")
        with self.assertRaisesRegex(DeliverySpineError, "producer work contract"):
            link_artifact(self.company, self.harness, self.root, project_id=project,
                logical_kind="TEST_RESULT", origin="SUPERVISOR_HANDOFF", artifact_id="manual",
                producer_task_id=implementation, handoff_path="manual.json", producer_assignment_id="fake")

    def test_serial_resolved_rework_succession_preserves_history_and_final_review(self):
        from company.delivery_spine import _resolved_rework_successor, delivery_conditions

        project = create_project(self.company, "Serial planning corrections", request())
        goal = create_goal(self.company, self.harness, project, "Planning")
        producers, links, findings = [], [], []
        for version in range(3):
            task = request_work(
                self.company, self.harness, self.root, project_id=project,
                goal_id=goal, objective=f"Planning correction {version}",
                acceptance_criteria=["Preserve planning intent"],
                required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC")
            aid = f"serial-plan-{version}"
            self.company.execute(
                "INSERT INTO artifacts(project_id,artifact_id,artifact_type,schema_version,payload,created_at)"
                " VALUES(?,?,?,?,?,?)", (project, aid, "ProductSpec", 1,
                json.dumps({"version": version}), company_db.now()))
            self.company.commit()
            links.append(link_artifact(self.company, self.harness, self.root,
                project_id=project, logical_kind="PRODUCT_SPEC", origin="COMPANY",
                artifact_id=aid, producer_task_id=task))
            producers.append(task)
        for index in range(2):
            fid = harness_tasks.add_finding(self.harness, producers[index],
                "acceptance", "major", f"Planning correction {index}", evidence="test-owned graph")
            findings.append(fid)
            self.harness.execute("UPDATE findings SET resolved=1 WHERE id=?", (fid,))
            self.company.execute(
                "INSERT INTO project_rework VALUES(?,?,?,?,?,?,?)", (fid, project,
                producers[index], links[index]["link_id"], producers[index + 1],
                links[index + 1]["link_id"], company_db.now()))
        for task, status in zip(producers, ("REVIEWING", "BLOCKED", "COMPLETED")):
            self.harness.execute("UPDATE tasks SET status=? WHERE id=?", (status, task))
        reviewer = request_work(self.company, self.harness, self.root,
            project_id=project, goal_id=goal, objective="Review current planning",
            acceptance_criteria=["Current exact Plan"], required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT", artifact_refs=[links[-1]["link_id"]])
        self.company.execute("INSERT INTO project_artifact_reviews VALUES(?,?,?,?)",
            (links[-1]["link_id"], reviewer, project, company_db.now()))
        self.company.commit(); self.harness.commit()
        foreign = create_project(self.company, "Other Project", request())
        args = (self.company, self.harness, self.root, project, producers[0], "PRODUCT_SPEC")
        def assert_rejected():
            self.assertIsNone(_resolved_rework_successor(*args))
            reasons = delivery_conditions(self.company, self.harness, self.root, project)
            self.assertIn(f"Task #{producers[0]} current Rework lineage is ineligible", reasons)
        # This unit test supplies only the final independent-review predicate;
        # real governed-review/adoption paths remain covered by existing tests.
        with patch("company.delivery_spine._review_current", return_value=True):
            result = _resolved_rework_successor(*args)
            self.assertEqual(result["link_id"], links[-1]["link_id"])
            # Failed intermediate attempts need not have fulfilled the whole
            # original contract. The independently reviewed final correction
            # must retain every historical acceptance clause instead.
            restored = ["Preserve planning intent", "Preserve original recovery behavior"]
            for producer in (producers[0], producers[-1]):
                self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                     (json.dumps(restored), producer))
            self.assertEqual(_resolved_rework_successor(*args)["link_id"], links[-1]["link_id"])
            self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                 (json.dumps(["Preserve planning intent"]), producers[-1]))
            assert_rejected()
            # A broad Artifact PASS cannot substitute for omitted clauses.
            # One current exact independent Review must explicitly check all
            # historical obligations in its canonical acceptance contract.
            self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                 (json.dumps(restored), reviewer))
            self.assertEqual(_resolved_rework_successor(*args)["link_id"],
                             links[-1]["link_id"])
            with patch("company.delivery_spine._review_current", return_value=False):
                assert_rejected()
            self.company.execute("DELETE FROM project_artifact_reviews WHERE link_id=?",
                                 (links[-1]["link_id"],))
            assert_rejected()
            self.company.execute("INSERT INTO project_artifact_reviews VALUES(?,?,?,?)",
                                 (links[-1]["link_id"], reviewer, project, company_db.now()))
            self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                 (json.dumps(["Current exact Plan"]), reviewer))
            assert_rejected()
            self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                 (json.dumps(["Preserve planning intent"]), producers[0]))
            # An ordinary current-source assurance may consume the exact last
            # corrected version, without inventing another Rework Finding.
            self.company.execute("DELETE FROM project_rework WHERE finding_id=?", (findings[1],))
            self.company.execute("UPDATE project_work_requests SET artifact_refs_json=? WHERE task_id=?",
                                 (json.dumps([links[1]["link_id"]]), producers[-1]))
            self.assertEqual(_resolved_rework_successor(*args)["link_id"], links[-1]["link_id"])
            self.company.execute("UPDATE project_work_requests SET artifact_refs_json='[]' WHERE task_id=?",
                                 (producers[-1],))
            assert_rejected()
            self.company.execute("INSERT INTO project_rework VALUES(?,?,?,?,?,?,?)",
                                 (findings[1], project, producers[1], links[1]["link_id"],
                                  producers[-1], links[-1]["link_id"], company_db.now()))
            reasons = delivery_conditions(self.company, self.harness, self.root, project)
            self.assertFalse(any(f"Task #{producers[0]} is" in r or
                                 f"Task #{producers[1]} is" in r for r in reasons))
            self.assertEqual(harness_tasks.resolve_task(self.harness, producers[0])["status"], "REVIEWING")
            self.assertEqual(harness_tasks.resolve_task(self.harness, producers[1])["status"], "BLOCKED")
            for successor in producers[1:]:
                self.harness.execute("UPDATE tasks SET acceptance_criteria='[]' WHERE id=?",
                                     (successor,))
                assert_rejected()
                self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                                     (json.dumps(["Preserve planning intent"]), successor))
            self.harness.execute("UPDATE findings SET resolved=0 WHERE id=?", (findings[1],))
            assert_rejected()
            self.harness.execute("UPDATE findings SET resolved=1 WHERE id=?", (findings[1],))
            self.harness.execute("UPDATE tasks SET status='READY' WHERE id=?", (producers[-1],))
            assert_rejected()
            self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?", (producers[-1],))
            self.company.execute("UPDATE project_rework SET rework_task_id=? WHERE finding_id=?",
                                 (producers[0], findings[1]))
            assert_rejected()
            self.company.execute("UPDATE project_rework SET rework_task_id=? WHERE finding_id=?",
                                 (producers[-1], findings[1]))
            self.company.execute("UPDATE project_rework SET revised_link_id=? WHERE finding_id=?",
                                 (links[0]["link_id"], findings[1]))
            assert_rejected()
            self.company.execute("UPDATE project_rework SET revised_link_id=? WHERE finding_id=?",
                                 (links[-1]["link_id"], findings[1]))
            self.company.execute("UPDATE project_work_requests SET required_for_delivery=0 WHERE task_id=?",
                                 (producers[-1],))
            assert_rejected()
            self.company.execute("UPDATE project_work_requests SET required_for_delivery=1 WHERE task_id=?",
                                 (producers[-1],))
            self.company.execute("UPDATE project_rework SET project_id=? WHERE finding_id=?",
                                 (foreign, findings[1]))
            assert_rejected()
            self.company.execute("UPDATE project_rework SET project_id=? WHERE finding_id=?",
                                 (project, findings[1]))
            self.company.execute("UPDATE artifacts SET payload=? WHERE artifact_id=?",
                                 (json.dumps({"changed": True}), "serial-plan-2"))
            assert_rejected()
            self.company.execute("UPDATE artifacts SET payload=? WHERE artifact_id=?",
                                 (json.dumps({"version": 2}), "serial-plan-2"))
            branch = harness_tasks.add_finding(self.harness, producers[0],
                "acceptance", "major", "Ambiguous branch", evidence="test-owned graph")
            self.company.execute("INSERT INTO project_rework VALUES(?,?,?,?,?,?,?)",
                (branch, project, producers[0], links[0]["link_id"], producers[-1],
                 links[-1]["link_id"], company_db.now()))
            assert_rejected()
            self.company.execute("DELETE FROM project_rework WHERE finding_id=?", (branch,))
        with patch("company.delivery_spine._review_current", return_value=False):
            assert_rejected()

    def test_integration_result_qa_task_uses_bound_customer_source(self):
        from company.project_source import bind_source
        from harness.source_root import for_task

        project_id = create_project(self.company, "Integration QA", request())
        goal = create_goal(self.company, self.harness, project_id, "Integration")
        customer_temp = tempfile.TemporaryDirectory()
        self.addCleanup(customer_temp.cleanup)
        customer = Path(customer_temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(customer)], check=True)
        bind_source(self.company, self.root, project_id, customer)

        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Verify the integrated customer app",
            acceptance_criteria=["Run real integrated tests"],
            required_capability="test.run",
            expected_artifact_kind=contracts.ENGINEERING_RESULT,
            validation_commands={"test_command": "python -m unittest discover -s tests -q"},
        )
        task = harness_tasks.resolve_task(self.harness, task_id)
        self.assertTrue(harness_tasks.validation(task)["project_source_bound"])
        self.assertEqual(for_task(self.harness, self.root, task_id), customer)

    def test_exact_read_only_artifact_review_uses_existing_task_lifecycle(self):
        project_id = create_project(self.company, "Review design", request())
        goal = create_goal(self.company, self.harness, project_id, "Design")
        producer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Design", acceptance_criteria=["Design screen"],
            required_capability="ui.design", expected_artifact_kind="DESIGN_SPEC")
        self.company.execute(
            "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
            "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
            (project_id, "design-v1", "DesignSpec", 1,
             json.dumps({"screen": "login"}), company_db.now()))
        self.company.commit()
        link = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="DESIGN_SPEC", origin="COMPANY",
            artifact_id="design-v1", producer_task_id=producer)
        reviewer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Review exact Design", acceptance_criteria=[
                "Find material Design defects"], required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            read_only_artifact_review=True)
        row = self.harness.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?", (reviewer,)
        ).fetchone()
        validation = json.loads(row[0])
        self.assertEqual(validation["execution_mode"], "READ_ONLY_REPORT")
        self.assertEqual(validation["artifact_review_target"], {
            "link_id": link["link_id"],
            "artifact_sha256": link["artifact_sha256"]})
        from harness import read_only_results
        package = read_only_results.build_fact_package(
            self.harness, root=self.root, task_id=reviewer)
        binding = package["facts"]["artifact_review"]["binding"]
        self.assertEqual(binding["target_link_id"], link["link_id"])
        self.assertEqual(binding["target_artifact_sha256"],
                         link["artifact_sha256"])

    def test_delivery_reuses_exact_read_only_review_without_report_artifact(self):
        from company.delivery_spine import delivery_conditions

        project_id = create_project(self.company, "Review design", request())
        goal = create_goal(self.company, self.harness, project_id, "Design")
        producer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Design", acceptance_criteria=["Design screen"],
            required_capability="ui.design", expected_artifact_kind="DESIGN_SPEC")
        for version in (1, 2):
            artifact_id = f"design-v{version}"
            self.company.execute(
                "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
                "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
                (project_id, artifact_id, "DesignSpec", 1,
                 json.dumps({"screen": artifact_id}), company_db.now()))
            self.company.commit()
            link = link_artifact(
                self.company, self.harness, self.root, project_id=project_id,
                logical_kind="DESIGN_SPEC", origin="COMPANY",
                artifact_id=artifact_id, producer_task_id=producer)
            reviewer = request_work(
                self.company, self.harness, self.root, project_id=project_id,
                goal_id=goal, objective=f"Review exact {artifact_id}",
                acceptance_criteria=["Find material Design defects"],
                required_capability="quality.review",
                expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
                artifact_refs=[link["link_id"]], read_only_artifact_review=True)
            self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                                 (reviewer,))
            self.harness.commit()
            if version == 1:
                historical_reviewer = reviewer
            else:
                current_reviewer = reviewer
        with patch("company.delivery_spine._review_current", return_value=True):
            reasons = delivery_conditions(self.company, self.harness, self.root,
                                          project_id)
        self.assertFalse(any(f"Task #{current_reviewer} lacks required" in item
                             for item in reasons), reasons)
        self.assertFalse(any(f"Task #{historical_reviewer}" in item
                             for item in reasons), reasons)
        with patch("company.delivery_spine._review_current", return_value=False):
            denied = delivery_conditions(self.company, self.harness, self.root,
                                         project_id)
        self.assertIn(f"Task #{current_reviewer} current Artifact Review is ineligible",
                      denied)

    def test_newer_same_capability_artifact_supersedes_old_required_work_only(self):
        from company.delivery_spine import delivery_conditions

        project_id = create_project(self.company, "Versioned plan", request())
        goal = create_goal(self.company, self.harness, project_id, "Product")
        old = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Product plan v1",
            acceptance_criteria=["Plan supports task creation"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
            covers_project_criteria=["user can create a task"])
        wrong_capability = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Unrelated plan producer",
            acceptance_criteria=["Plan supports task creation"],
            required_capability="ux.design", expected_artifact_kind="PRODUCT_SPEC",
            covers_project_criteria=["user can create a task"])
        current = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Product plan v2",
            acceptance_criteria=["Plan supports task creation"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
            covers_project_criteria=["user can create a task"])
        for task_id in (old, wrong_capability, current):
            artifact_id = f"plan-{task_id}"
            self.company.execute(
                "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
                "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
                (project_id, artifact_id, "ProductSpec", 1,
                 json.dumps({"task_id": task_id}), company_db.now()))
            self.company.commit()
            link_artifact(self.company, self.harness, self.root,
                          project_id=project_id, logical_kind="PRODUCT_SPEC",
                          origin="COMPANY", artifact_id=artifact_id,
                          producer_task_id=task_id)
        self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                             (current,))
        self.harness.commit()
        reasons = delivery_conditions(self.company, self.harness, self.root,
                                      project_id)
        self.assertFalse(any(f"Task #{old} is " in item for item in reasons), reasons)
        self.assertTrue(any(f"Task #{wrong_capability} is " in item
                            for item in reasons), reasons)
        self.assertTrue(any("has no governed Review" in item
                            for item in reasons), reasons)
        self.company.execute(
            "UPDATE project_work_requests SET covers_json=? WHERE task_id=?",
            ("[]", current))
        self.company.commit()
        uncovered = delivery_conditions(self.company, self.harness, self.root,
                                        project_id)
        self.assertTrue(any(f"Task #{old} is " in item for item in uncovered),
                        uncovered)
        self.company.execute(
            "UPDATE project_work_requests SET covers_json=? WHERE task_id=?",
            (json.dumps(["user can create a task"]), current))
        self.company.commit()
        self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                             (json.dumps(["Different criterion"]), current))
        self.harness.commit()
        missing_acceptance = delivery_conditions(self.company, self.harness,
                                                 self.root, project_id)
        self.assertTrue(any(f"Task #{old} is " in item
                            for item in missing_acceptance), missing_acceptance)

    def test_backend_logical_artifact_accepts_supervisor_implementation_material(self):
        from company import delivery_spine
        project_id = create_project(self.company, "Backend", request())
        goal = create_goal(self.company, self.harness, project_id, "Backend")
        producer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Build backend",
            acceptance_criteria=["API works"],
            required_capability="backend.implement",
            expected_artifact_kind="BACKEND_IMPLEMENTATION")
        with (patch.object(delivery_spine, "_artifact_material",
                           return_value=("Implementation", "fixture", "a" * 64)),
              patch.object(delivery_spine, "_handoff_provenance")):
            linked = link_artifact(
                self.company, self.harness, self.root,
                project_id=project_id, logical_kind="BACKEND_IMPLEMENTATION",
                origin="SUPERVISOR_HANDOFF", artifact_id="impl-v1",
                producer_task_id=producer, handoff_path="fixture",
                producer_assignment_id="fixture")
        self.assertEqual("BACKEND_IMPLEMENTATION", linked["logical_kind"])
        with (patch.object(delivery_spine, "_artifact_material",
                           return_value=("Implementation", "fixture", "a" * 64)),
              patch.object(delivery_spine, "_handoff_provenance")):
            self.assertEqual(linked["link_id"], delivery_spine.artifact_link(
                self.company, self.root, linked["link_id"])["link_id"])

    def test_explicit_unprofiled_frontend_does_not_invent_react_stack(self):
        project_id = create_project(self.company, "Vanilla frontend", request())
        goal = create_goal(self.company, self.harness, project_id, "Frontend")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Build approved vanilla JS frontend",
            acceptance_criteria=["UI works"],
            required_capability="frontend.implement",
            expected_artifact_kind="FRONTEND_IMPLEMENTATION",
            quality_level="STANDARD", stack_profile="none")
        from harness import tasks as harness_tasks
        contract = harness_tasks.validation(
            harness_tasks.resolve_task(self.harness, task_id))[
                "engineering_quality"]
        self.assertIsNone(contract["stack_profile"])
        self.assertEqual([], contract["required_security_tools"])

    def test_ended_supervisor_reviewer_can_request_only_exact_design_rework(self):
        project_id = create_project(self.company, "Design correction", request())
        goal = create_goal(self.company, self.harness, project_id, "Design")
        design_task = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Design the application",
            acceptance_criteria=["show user flows"],
            required_capability="ui.design", expected_artifact_kind="DESIGN_SPEC")
        body = {"artifact_id": "design-v1", "artifact_type": "DesignSpec",
                "project_id": project_id, "schema_version": 1}
        self.company.execute(
            "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
            "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
            (project_id, "design-v1", "DesignSpec", 1,
             json.dumps(body), company_db.now()))
        self.company.commit()
        link = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="DESIGN_SPEC", origin="COMPANY",
            artifact_id="design-v1", producer_task_id=design_task)
        architecture_task = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Review exact Design input while planning API",
            acceptance_criteria=["review design input"],
            required_capability="arch.design",
            expected_artifact_kind="ArchitectureSpec",
            artifact_refs=[link["link_id"]])
        produced = {"kind": "ArchitectureSpec", "artifact_id": "arch-v1",
                    "producer": "solution-architect", "body": {"api_contract": {}}}
        produced_hash = hashlib.sha256(json.dumps(
            produced, ensure_ascii=False, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()
        review = {"kind": "CodeReview", "artifact_id": "review-v1",
                  "producer": "code-reviewer", "body": {
                      "reviewed_artifact_id": "arch-v1",
                      "reviewed_artifact_sha256": produced_hash,
                      "findings": [{"summary": "Login flow missing",
                                    "detail": "No account entry screen",
                                    "against": "DesignSpec", "severity": "major"}],
                      "_execution": {"runtime_assignment": {
                          "assignment_id": "ra-review", "task_id": architecture_task,
                          "run_id": "run-review"}}}}
        handoff_path = self.root / "run-review-handoff.json"
        handoff_path.write_text(json.dumps({"artifacts": [produced, review]}))
        handoff_hash = hashlib.sha256(handoff_path.read_bytes()).hexdigest()
        telemetry_path = self.root / "run-review.json"
        telemetry_path.write_text(json.dumps({
            "run_id": "run-review", "task_id": architecture_task,
            "claim_id": "claim-review", "execution_unit_id": "unit-review",
            "handoff_sha256": handoff_hash}))
        self.harness.execute(
            "INSERT INTO execution_claims(claim_id,task_id,attempt_number,"
            "claimed_at,expires_at,claim_owner_id,owner_pid,owner_pid_key,"
            "execution_unit_id) VALUES (?,?,1,?,?,?,?,?,?)",
            ("claim-review", architecture_task, company_db.now(),
             company_db.now(), "fixture-owner", 123, "fixture-pid", "unit-review"))
        self.harness.commit()
        evidence = {"kind": "SUPERVISOR_REVIEW_FAIL", "run_id": "run-review",
                    "handoff_path": str(handoff_path),
                    "handoff_sha256": handoff_hash,
                    "review_artifact_id": "review-v1",
                    "review_assignment_id": "ra-review",
                    "affected_link_id": link["link_id"],
                    "summary": "Login flow missing"}
        finding = harness_tasks.add_finding(
            self.harness, design_task, "architecture", "major",
            "Login flow missing: No account entry screen",
            evidence=json.dumps(evidence))
        assignment = {"assignment_id": "ra-review", "task_id": architecture_task,
                      "run_id": "run-review", "lifecycle": durable.RUNTIME_ENDED,
                      "terminal_status": "COMPLETED", "role": "INTERNAL_REVIEWER",
                      "provider_failure": False,
                      "agent_manifest_id": "code-reviewer"}
        manifest = SimpleNamespace(covers=lambda capability:
                                   capability == "quality.review")
        with patch("company.delivery_spine.durable.list_runtime_assignments",
                   return_value=[assignment]), patch(
                       "registry.store.Store.get", return_value=manifest):
            rework = create_rework(
                self.company, self.harness, self.root, project_id=project_id,
                finding_id=finding, affected_link_id=link["link_id"],
                requester_task_id=architecture_task,
                requester_assignment_id="ra-review",
                required_capability="ui.design",
                correction="Add exact account entry and error flows",
                acceptance_criteria=["login and registration flows exist"])
            self.assertEqual(finding, self.company.execute(
                "SELECT finding_id FROM project_rework WHERE rework_task_id=?",
                (rework,)).fetchone()[0])
            handoff_path.write_text(handoff_path.read_text() + " ")
            with self.assertRaisesRegex(DeliverySpineError, "differs"):
                from company.delivery_spine import _completed_supervisor_rework_requester
                _completed_supervisor_rework_requester(
                    self.company, self.harness, self.root,
                    project_id=project_id, requester_task_id=architecture_task,
                    assignment_id="ra-review", finding_id=finding,
                    affected_link_id=link["link_id"])

    def test_unadopted_failed_architecture_requires_exact_corrected_design(self):
        project_id = create_project(self.company, "Architecture correction", request())
        goal = create_goal(self.company, self.harness, project_id, "Design")
        product_task = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Product plan", acceptance_criteria=["scope"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC")
        self.company.execute(
            "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
            "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
            (project_id, "ProductSpec-test", "ProductSpec", 1,
             json.dumps({"artifact_id": "ProductSpec-test", "project_id": project_id}),
             company_db.now()))
        self.company.commit()
        product = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id="ProductSpec-test", producer_task_id=product_task)
        design_task = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Design", acceptance_criteria=["flow"],
            required_capability="ui.design", expected_artifact_kind="DESIGN_SPEC")
        links = []
        for version in (1, 2):
            artifact_id = f"DesignSpec-v{version}"
            self.company.execute(
                "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
                "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
                (project_id, artifact_id, "DesignSpec", 1,
                 json.dumps({"artifact_id": artifact_id, "project_id": project_id}),
                 company_db.now()))
            self.company.commit()
            links.append(link_artifact(
                self.company, self.harness, self.root, project_id=project_id,
                logical_kind="DESIGN_SPEC", origin="COMPANY",
                artifact_id=artifact_id, producer_task_id=design_task))
        architecture_criteria = [
            "Bind ProductSpec-test and DesignSpec-v1",
            "Provide executable SQLite-compatible data model and API contracts "
            "for projects, members, invitations, schedules and tasks",
            "Choose explicit minimal frontend/backend stack and explain alternatives",
            "Define member/nonmember authorization and invalid invitation failure",
            "Define build/test/run commands and project workspace-only source policy",
        ]
        old = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Initial architecture",
            acceptance_criteria=architecture_criteria,
            required_capability="arch.design",
            expected_artifact_kind="ArchitectureSpec",
            artifact_refs=[product["link_id"], links[0]["link_id"]])
        self.harness.execute("UPDATE tasks SET status='BLOCKED' WHERE id=?", (old,))
        self.harness.commit()
        finding = harness_tasks.add_finding(
            self.harness, old, "architecture", "major", "invalid request body")
        design_reviewer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Review corrected Design",
            acceptance_criteria=["design approved"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[links[1]["link_id"]], required_for_delivery=False)
        self.company.execute(
            "INSERT INTO project_artifact_reviews(link_id,review_task_id,"
            "project_id,created_at) VALUES(?,?,?,?)",
            (links[1]["link_id"], design_reviewer, project_id, company_db.now()))
        self.company.commit()
        kwargs = dict(project_id=project_id, goal_id=goal,
                      objective="Correct API against approved Design v2",
                      acceptance_criteria=architecture_criteria[1:] + [
                          "valid request body",
                          f"Bind {product['artifact_id']} and "
                          f"{links[1]['link_id']}"],
                      required_capability="arch.design",
                      expected_artifact_kind="ArchitectureSpec",
                      validation_commands={
                          "test_command": harness_db.DEFAULT_TEST_COMMAND},
                      rework_finding_id=finding, supersedes_task_id=old)
        with self.assertRaises(DeliverySpineError):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[product["link_id"], links[0]["link_id"]],
                         **kwargs)
        self.company.execute(
            "INSERT INTO artifacts(project_id,artifact_id,artifact_type,"
            "schema_version,payload,created_at) VALUES(?,?,?,?,?,?)",
            (project_id, "product-v5", "ProductSpec", 1,
             json.dumps({"artifact_id": "product-v5", "project_id": project_id}),
             company_db.now()))
        self.company.commit()
        newer_product = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id="product-v5", producer_task_id=product_task)
        with self.assertRaisesRegex(DeliverySpineError,
                                    "must update DesignSpec"):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[newer_product["link_id"],
                                        links[0]["link_id"]], **kwargs)
        weakened = dict(kwargs, acceptance_criteria=["valid request body"])
        with self.assertRaisesRegex(DeliverySpineError,
                                    "original acceptance criteria"):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[product["link_id"], links[1]["link_id"]],
                         **weakened)
        with self.assertRaisesRegex(DeliverySpineError,
                                    "original verification"):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[product["link_id"], links[1]["link_id"]],
                         **dict(kwargs, validation_commands=None))
        with self.assertRaisesRegex(DeliverySpineError,
                                    "failed unadopted Project Task"):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[product["link_id"], links[1]["link_id"]],
                         **dict(kwargs, required_capability="ui.design"))
        with self.assertRaises(DeliverySpineError):
            request_work(self.company, self.harness, self.root,
                         artifact_refs=[product["link_id"], links[1]["link_id"]],
                         required_for_delivery=False, **kwargs)
        with patch("company.delivery_spine._review_current", return_value=True):
            replacement = request_work(self.company, self.harness, self.root,
                                       artifact_refs=[product["link_id"],
                                                      links[1]["link_id"]], **kwargs)
        replacement_task = harness_tasks.resolve_task(self.harness, replacement)
        self.assertEqual(harness_tasks.validation(replacement_task)[
            "supersedes_task_id"], old)
        self.assertEqual(harness_tasks.validation(replacement_task)[
            "rework_finding_id"], finding)
        from company.delivery_spine import delivery_conditions
        before = delivery_conditions(self.company, self.harness, self.root,
                                     project_id)
        self.assertTrue(any(f"Task #{old} is BLOCKED" in reason
                            for reason in before), before)
        self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                             (replacement,))
        self.harness.execute("UPDATE findings SET resolved=1 WHERE id=?", (finding,))
        self.harness.commit()
        after = delivery_conditions(self.company, self.harness, self.root,
                                    project_id)
        self.assertFalse(any(f"Task #{old} is BLOCKED" in reason
                             for reason in after), after)
        self.assertTrue(any(f"Task #{replacement} lacks required" in reason
                            for reason in after), after)
        self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                             (json.dumps(["valid request body"]), replacement))
        self.harness.commit()
        weakened = delivery_conditions(self.company, self.harness, self.root,
                                       project_id)
        self.assertTrue(any(f"Task #{old} is BLOCKED" in reason
                            for reason in weakened), weakened)
        self.harness.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                             (json.dumps(kwargs["acceptance_criteria"]), replacement))
        self.harness.commit()
        self.company.execute(
            "UPDATE project_work_requests SET required_capability=? WHERE task_id=?",
            ("ui.design", replacement))
        self.company.commit()
        wrong_capability = delivery_conditions(self.company, self.harness,
                                               self.root, project_id)
        self.assertTrue(any(f"Task #{old} is BLOCKED" in reason
                            for reason in wrong_capability), wrong_capability)

    def test_project_request_is_exact_and_has_its_own_identity(self):
        original = "  Build a small task app.\nKeep this exact.\n"
        project_id = create_project(self.company, "Task app", request(original))
        saved = project_request(self.company, project_id)
        self.assertEqual(saved["contract"]["original_request"], original)
        self.assertTrue(saved["request_id"].startswith("pwr_"))
        self.assertEqual(self.company.execute("SELECT state FROM projects WHERE id=?",
                                              (project_id,)).fetchone()[0], "IDEA")
        self.assertEqual(self.company.execute(
            "SELECT COUNT(*) FROM project_transitions WHERE project_id=?",
            (project_id,)).fetchone()[0], 1)

    def test_invalid_intake_rolls_back_project_and_initial_transition(self):
        broken = request()
        broken["project_acceptance_criteria"] = []
        with self.assertRaises(DeliverySpineError):
            create_project(self.company, "Bad", broken)
        self.assertEqual(self.company.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 0)
        self.assertEqual(self.company.execute(
            "SELECT COUNT(*) FROM project_transitions").fetchone()[0], 0)

    def test_goal_and_task_have_explicit_project_links_and_frozen_metadata(self):
        project_id = create_project(self.company, "Task app", request())
        goal_id = create_goal(self.company, self.harness, project_id, "Build Task app")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal_id, objective="Specify task app",
            acceptance_criteria=["product requirements cover creating tasks"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
        )
        row = self.company.execute(
            "SELECT * FROM project_work_requests WHERE task_id=?", (task_id,)
        ).fetchone()
        self.assertEqual((row["project_id"], row["goal_id"]), (project_id, goal_id))
        task = self.harness.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        metadata = json.loads(task["validation_requirements"])
        self.assertEqual(metadata["project_id"], project_id)
        self.assertEqual(metadata["project_request_id"], project_request(
            self.company, project_id)["request_id"])

    def test_engineering_quality_contract_is_task_metadata_not_new_lifecycle(self):
        project_id = create_project(self.company, "Task app", request())
        goal_id = create_goal(self.company, self.harness, project_id, "Implement")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal_id, objective="Implement authentication API",
            acceptance_criteria=["login is authorized"],
            required_capability="backend.implement", expected_artifact_kind="IMPLEMENTATION",
            quality_level="AUTO", quality_paths=("src/auth/login.java",),
            stack_profile="spring-java")
        task = self.harness.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        quality = json.loads(task["validation_requirements"])["engineering_quality"]
        self.assertEqual(quality["quality_level"], "STRICT")
        self.assertIn("SECURITY", quality["required_perspectives"])
        self.assertEqual(quality["required_security_tools"], ["gradle-audit"])
        self.assertEqual(task["status"], "PLANNED")
        inferred = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal_id, objective="Change authorization",
            acceptance_criteria=["authorization correct"],
            required_capability="backend.implement",
            expected_artifact_kind="IMPLEMENTATION")
        inferred_validation = json.loads(self.harness.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?",
            (inferred,)).fetchone()[0])
        self.assertEqual(inferred_validation["engineering_quality"]["stack_profile"],
                         "spring-java")
        self.assertEqual(inferred_validation["engineering_quality"]["quality_level"],
                         "STRICT")

    def test_cross_project_goal_and_task_request_are_rejected(self):
        a = create_project(self.company, "A", request("Build A"))
        b = create_project(self.company, "B", request("Build B"))
        goal_a = create_goal(self.company, self.harness, a, "A goal")
        goal_b = create_goal(self.company, self.harness, b, "B goal")
        with self.assertRaisesRegex(DeliverySpineError, "cross-project"):
            bind_goal(self.company, self.harness, b, goal_a)
        task_a = request_work(
            self.company, self.harness, self.root, project_id=a, goal_id=goal_a,
            objective="Plan A", acceptance_criteria=["A planned"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
        )
        with self.assertRaisesRegex(DeliverySpineError, "another Project"):
            request_work(
                self.company, self.harness, self.root, project_id=b, goal_id=goal_b,
                objective="Design B", acceptance_criteria=["B designed"],
                required_capability="ux.design", expected_artifact_kind="DESIGN_SPEC",
                parent_task_id=task_a, requester_assignment_id="ra_fake",
            )

    def test_unknown_capability_and_unproven_agent_request_are_rejected(self):
        project_id = create_project(self.company, "Task app", request())
        goal = create_goal(self.company, self.harness, project_id, "Goal")
        with self.assertRaisesRegex(DeliverySpineError, "unknown required capability"):
            request_work(self.company, self.harness, self.root,
                         project_id=project_id, goal_id=goal,
                         objective="Do it", acceptance_criteria=["done"],
                         required_capability="imaginary.role",
                         expected_artifact_kind="PRODUCT_SPEC")
        parent = request_work(self.company, self.harness, self.root,
                              project_id=project_id, goal_id=goal,
                              objective="Plan", acceptance_criteria=["planned"],
                              required_capability="product.plan",
                              expected_artifact_kind="PRODUCT_SPEC")
        with self.assertRaisesRegex(DeliverySpineError, "RuntimeAssignment"):
            request_work(self.company, self.harness, self.root,
                         project_id=project_id, goal_id=goal,
                         objective="Design", acceptance_criteria=["designed"],
                         required_capability="ux.design",
                         expected_artifact_kind="DESIGN_SPEC",
                         parent_task_id=parent)

    def test_actual_runtime_request_creates_one_downstream_task(self):
        project_id = create_project(self.company, "Task app", request())
        goal = create_goal(self.company, self.harness, project_id, "Goal")
        parent = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Plan", acceptance_criteria=["planned"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
        )
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, parent)
        durable.acquire(self.harness, parent, root=self.root)
        runtime = durable.begin_runtime_assignment(
            parent, agent_manifest_id="product-planner", root=self.root,
            run_id="plan-run", provider="codex", role="WORKER",
        )
        values = dict(project_id=project_id, goal_id=goal,
                      objective="Design task flows",
                      acceptance_criteria=["all flows documented"],
                      required_capability="ux.design",
                      expected_artifact_kind="DESIGN_SPEC",
                      parent_task_id=parent,
                      requester_assignment_id=runtime["assignment_id"])
        downstream = request_work(self.company, self.harness, self.root, **values)
        self.assertEqual(request_work(self.company, self.harness, self.root,
                                      **values), downstream)
        linked = self.company.execute(
            "SELECT parent_task_id,requester_assignment_id FROM "
            "project_work_requests WHERE task_id=?", (downstream,),
        ).fetchone()
        self.assertEqual((linked["parent_task_id"], linked["requester_assignment_id"]),
                         (parent, runtime["assignment_id"]))
        with self.assertRaisesRegex(DeliverySpineError, "cycle"):
            request_work(self.company, self.harness, self.root,
                         **{**values, "objective": "Plan again",
                            "required_capability": "product.plan"})

    def test_exact_handoff_versions_and_project_isolation(self):
        a = create_project(self.company, "A", request("Build A"))
        b = create_project(self.company, "B", request("Build B"))
        ga = create_goal(self.company, self.harness, a, "A goal")
        gb = create_goal(self.company, self.harness, b, "B goal")
        producer = request_work(
            self.company, self.harness, self.root, project_id=a, goal_id=ga,
            objective="Implement A", acceptance_criteria=["A works"],
            required_capability="frontend.implement",
            expected_artifact_kind="IMPLEMENTATION",
        )
        harness_tasks.refresh_ready(self.harness, ga)
        harness_tasks.start(self.harness, producer)
        durable.acquire(self.harness, producer, root=self.root)
        assignment = durable.begin_runtime_assignment(
            producer, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="version-run", provider="codex", role="WORKER")
        runs = open_workspace(self.root).runs_dir
        runs.mkdir(parents=True, exist_ok=True)
        handoff = Handoff()
        first = handoff.put(Artifact(kind="Implementation", producer="frontend",
                                      body={"summary": "v1", "_execution": {
                                          "runtime_assignment": assignment}}))
        first_path = handoff.save(runs / "first-version-run-handoff.json")
        v1 = link_artifact(self.company, self.harness, self.root,
                           project_id=a, logical_kind="IMPLEMENTATION",
                           origin="SUPERVISOR_HANDOFF", artifact_id=first.artifact_id,
                           producer_task_id=producer, handoff_path=str(first_path),
                           producer_assignment_id=assignment["assignment_id"])
        consumer = request_work(
            self.company, self.harness, self.root, project_id=a, goal_id=ga,
            objective="Test implementation v1", acceptance_criteria=["v1 tested"],
            required_capability="test.run", expected_artifact_kind="TEST_RESULT",
            artifact_refs=[v1["link_id"]],
        )
        consume_artifact(self.company, consumer, v1["link_id"])
        second = handoff.put(Artifact(kind="Implementation", producer="frontend",
                                       body={"summary": "v2", "_execution": {
                                           "runtime_assignment": assignment}}))
        second_path = handoff.save(runs / "second-version-run-handoff.json")
        v2 = link_artifact(self.company, self.harness, self.root,
                           project_id=a, logical_kind="IMPLEMENTATION",
                           origin="SUPERVISOR_HANDOFF", artifact_id=second.artifact_id,
                           producer_task_id=producer, handoff_path=str(second_path),
                           producer_assignment_id=assignment["assignment_id"])
        self.assertEqual((v1["version"], v2["version"]), (1, 2))
        self.assertNotEqual(v1["artifact_sha256"], v2["artifact_sha256"])
        self.assertEqual(self.company.execute(
            "SELECT link_id FROM project_artifact_consumptions WHERE task_id=?",
            (consumer,)).fetchone()[0], v1["link_id"])
        with self.assertRaisesRegex(DeliverySpineError, "did not declare"):
            record_artifact_review(
                self.company, self.harness, self.root,
                link_id=v2["link_id"], review_task_id=consumer,
            )
        with self.assertRaisesRegex(DeliverySpineError, "cross-project"):
            request_work(
                self.company, self.harness, self.root, project_id=b, goal_id=gb,
                objective="Test B", acceptance_criteria=["B tested"],
                required_capability="test.run", expected_artifact_kind="TEST_RESULT",
                artifact_refs=[v1["link_id"]],
            )
        with self.assertRaisesRegex(DeliverySpineError, "another Project"):
            link_artifact(self.company, self.harness, self.root,
                          project_id=b, logical_kind="TEST_RESULT",
                          origin="SUPERVISOR_HANDOFF", artifact_id=first.artifact_id,
                          producer_task_id=producer, handoff_path=str(first_path))
        impostor = request_work(
            self.company, self.harness, self.root, project_id=b, goal_id=gb,
            objective="Claim A's bytes as B's output", acceptance_criteria=["B works"],
            required_capability="frontend.implement",
            expected_artifact_kind="IMPLEMENTATION")
        harness_tasks.refresh_ready(self.harness, gb)
        harness_tasks.start(self.harness, impostor)
        durable.acquire(self.harness, impostor, root=self.root)
        b_assignment = durable.begin_runtime_assignment(
            impostor, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="b-run", provider="codex", role="WORKER")
        with self.assertRaisesRegex(DeliverySpineError,
                                    "does not belong to Producer run"):
            link_artifact(
                self.company, self.harness, self.root, project_id=b,
                logical_kind="IMPLEMENTATION", origin="SUPERVISOR_HANDOFF",
                artifact_id=first.artifact_id, producer_task_id=impostor,
                handoff_path=str(first_path),
                producer_assignment_id=b_assignment["assignment_id"])

    def test_changed_handoff_invalidates_exact_artifact_link(self):
        project_id = create_project(self.company, "Task app", request())
        goal_id = create_goal(self.company, self.harness, project_id, "Goal")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal_id, objective="Implement",
            acceptance_criteria=["works"],
            required_capability="frontend.implement",
            expected_artifact_kind="IMPLEMENTATION",
        )
        harness_tasks.refresh_ready(self.harness, goal_id)
        harness_tasks.start(self.harness, task_id)
        durable.acquire(self.harness, task_id, root=self.root)
        assignment = durable.begin_runtime_assignment(
            task_id, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="changed-run", provider="codex", role="WORKER")
        runs = open_workspace(self.root).runs_dir
        runs.mkdir(parents=True, exist_ok=True)
        handoff = Handoff()
        item = handoff.put(Artifact(kind="Implementation", producer="frontend",
                                    body={"summary": "original", "_execution": {
                                        "runtime_assignment": assignment}}))
        path = handoff.save(runs / "one-changed-run-handoff.json")
        link = link_artifact(self.company, self.harness, self.root,
                             project_id=project_id, logical_kind="IMPLEMENTATION",
                             origin="SUPERVISOR_HANDOFF", artifact_id=item.artifact_id,
                             producer_task_id=task_id, handoff_path=str(path),
                             producer_assignment_id=assignment["assignment_id"])
        self.assertEqual(artifact_link(self.company, self.root, link["link_id"])["version"], 1)
        handoff.latest("Implementation").body["summary"] = "changed"
        handoff.save(path)
        with self.assertRaisesRegex(DeliverySpineError, "stale or changed"):
            artifact_link(self.company, self.root, link["link_id"])

    def test_pm_plan_covers_acceptance_and_preserves_dependencies(self):
        project_id = create_project(self.company, "Task app", request())
        steps = [
            {"ref": "product", "objective": "Specify task app",
             "required_capability": "product.plan",
             "expected_artifact_kind": "PRODUCT_SPEC",
             "acceptance_criteria": ["requirements approved"],
             "depends_on": [],
             "covers_project_criteria": []},
            {"ref": "frontend", "objective": "Implement task creation",
             "required_capability": "frontend.implement",
             "expected_artifact_kind": "DELIVERABLE",
             "acceptance_criteria": ["user can create a task"],
             "depends_on": ["product"],
             "covers_project_criteria": ["user can create a task"]},
        ]
        result = plan_project(self.company, self.harness, self.root,
                              project_id, steps)
        self.assertEqual(len(result["tasks"]), 2)
        planned = self.harness.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?",
            (result["tasks"]["frontend"],)).fetchone()
        quality = json.loads(planned[0])["engineering_quality"]
        self.assertEqual(quality["quality_level"], "STANDARD")
        self.assertEqual(quality["stack_profile"], "react-ts")
        self.assertIn("conventions", quality["required_checks"])
        self.assertIn("CODE", quality["required_perspectives"])
        dependency = self.harness.execute(
            "SELECT depends_on FROM task_deps WHERE task_id=?",
            (result["tasks"]["frontend"],),
        ).fetchone()
        self.assertEqual(dependency[0], result["tasks"]["product"])
        with self.assertRaisesRegex(DeliverySpineError, "already has planned work"):
            plan_project(self.company, self.harness, self.root, project_id, steps)

    def test_pm_plan_rejects_missing_coverage_before_creating_work(self):
        project_id = create_project(self.company, "Task app", request())
        steps = [{"ref": "only", "objective": "Plan",
                  "required_capability": "product.plan",
                  "expected_artifact_kind": "PRODUCT_SPEC",
                  "acceptance_criteria": ["planned"], "depends_on": [],
                  "covers_project_criteria": []}]
        with self.assertRaisesRegex(DeliverySpineError, "uncovered"):
            plan_project(self.company, self.harness, self.root, project_id, steps)
        self.assertEqual(self.harness.execute(
            "SELECT COUNT(*) FROM goals").fetchone()[0], 0)

    def test_delivery_projection_fails_closed_for_missing_work_and_artifacts(self):
        project_id = create_project(self.company, "Task app", request())
        initial = delivery_readiness(self.company, self.harness, self.root,
                                     project_id)
        self.assertFalse(initial["ready"])
        self.assertTrue(any("no traceable" in reason for reason in initial["reasons"]))
        goal = create_goal(self.company, self.harness, project_id, "Build")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Implement", acceptance_criteria=["works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
        )
        result = delivery_readiness(self.company, self.harness, self.root,
                                    project_id)
        self.assertFalse(result["ready"])
        self.assertTrue(any(f"Task #{task_id}" in reason for reason in result["reasons"]))
        self.assertTrue(any("required Project Artifact" in reason
                            for reason in result["reasons"]))

    def test_finding_rework_tracks_exact_old_and_new_artifact_versions(self):
        self._assert_finding_rework_profile("react-ts")

    def test_native_finding_rework_preserves_explicit_profile_opt_out(self):
        self._assert_finding_rework_profile("none")

    def _assert_finding_rework_profile(self, profile):
        project_id = create_project(self.company, "Task app", request())
        goal = create_goal(self.company, self.harness, project_id, "Build")
        producer = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Implement task page",
            acceptance_criteria=["page works"],
            required_capability="frontend.implement",
            expected_artifact_kind="IMPLEMENTATION",
            quality_level="STANDARD", stack_profile=profile,
        )
        qa = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="QA task page",
            acceptance_criteria=["errors found"],
            required_capability="test.run",
            expected_artifact_kind="QA_REPORT",
        )
        runs = open_workspace(self.root).runs_dir
        runs.mkdir(parents=True, exist_ok=True)
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, producer)
        durable.acquire(self.harness, producer, root=self.root)
        producer_assignment = durable.begin_runtime_assignment(
            producer, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="before-run", provider="codex", role="WORKER")
        handoff = Handoff()
        first = handoff.put(Artifact(kind="Implementation", producer="frontend",
                                      body={"summary": "broken", "_execution": {
                                          "runtime_assignment": producer_assignment}}))
        first_path = handoff.save(runs / "fixture-before-run-handoff.json")
        v1 = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="IMPLEMENTATION", origin="SUPERVISOR_HANDOFF",
            artifact_id=first.artifact_id, producer_task_id=producer,
            handoff_path=str(first_path),
            producer_assignment_id=producer_assignment["assignment_id"],
        )
        finding = harness_tasks.add_finding(self.harness, producer,
                                             "correctness", "major", "button broken")
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, qa)
        durable.acquire(self.harness, qa, root=self.root)
        runtime = durable.begin_runtime_assignment(
            qa, agent_manifest_id="test-engineer", root=self.root,
            run_id="qa-run", provider="codex", role="WORKER",
        )
        values = dict(project_id=project_id, finding_id=finding,
                      affected_link_id=v1["link_id"], requester_task_id=qa,
                      requester_assignment_id=runtime["assignment_id"],
                      required_capability="frontend.implement",
                      correction="Repair task button",
                      acceptance_criteria=["button works"])
        rework = create_rework(self.company, self.harness, self.root, **values)
        inherited = json.loads(self.harness.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?",
            (rework,)).fetchone()[0])["engineering_quality"]
        self.assertEqual(inherited["quality_level"], "STANDARD")
        self.assertEqual(inherited["stack_profile"],
                         None if profile == "none" else profile)
        self.assertIn("CODE", inherited["required_perspectives"])
        self.assertEqual(create_rework(self.company, self.harness, self.root,
                                       **values), rework)
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, rework)
        durable.acquire(self.harness, rework, root=self.root)
        rework_assignment = durable.begin_runtime_assignment(
            rework, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="after-run", provider="codex", role="WORKER")
        second_handoff = Handoff()
        second = second_handoff.put(Artifact(
            kind="Implementation", producer="frontend", body={
                "summary": "fixed", "_execution": {
                    "runtime_assignment": rework_assignment}}))
        second_path = second_handoff.save(runs / "fixture-after-run-handoff.json")
        v2 = link_artifact(
            self.company, self.harness, self.root, project_id=project_id,
            logical_kind="IMPLEMENTATION", origin="SUPERVISOR_HANDOFF",
            artifact_id=second.artifact_id, producer_task_id=rework,
            handoff_path=str(second_path),
            producer_assignment_id=rework_assignment["assignment_id"],
        )
        attach_revised_artifact(self.company, self.root, finding, v2["link_id"])
        row = self.company.execute(
            "SELECT original_task_id,affected_link_id,rework_task_id,revised_link_id"
            " FROM project_rework WHERE finding_id=?", (finding,),
        ).fetchone()
        self.assertEqual(tuple(row), (producer, v1["link_id"], rework, v2["link_id"]))
        self.assertEqual(harness_tasks.open_findings(self.harness, producer)[0]["id"],
                         finding)
        self.assertFalse(delivery_readiness(self.company, self.harness, self.root,
                                            project_id)["ready"])

    def test_manual_review_pass_cannot_make_project_work_deliverable(self):
        project_id = create_project(self.company, "Task app", request())
        goal = create_goal(self.company, self.harness, project_id, "Build")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Implement", acceptance_criteria=["works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
        )
        harness_tasks.record_run(self.harness, task_id, "test", "pass", self.root)
        harness_tasks.record_run(self.harness, task_id, "review", "pass", self.root)
        # Deliberately corrupt only test-owned lifecycle state: the delivery
        # projection must still ask the canonical Harness Gate for evidence.
        self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                             (task_id,))
        self.harness.commit()
        result = delivery_readiness(self.company, self.harness, self.root,
                                    project_id)
        self.assertFalse(result["ready"])
        self.assertTrue(any("manual or legacy-unverified" in reason
                            for reason in result["reasons"]))

    def test_unresolved_high_finding_blocks_even_completed_task(self):
        project_id = create_project(self.company, "Task app", request())
        goal = create_goal(self.company, self.harness, project_id, "Build")
        task_id = request_work(
            self.company, self.harness, self.root, project_id=project_id,
            goal_id=goal, objective="Implement", acceptance_criteria=["works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
        )
        finding = harness_tasks.add_finding(
            self.harness, task_id, "correctness", "blocker", "data lost")
        self.harness.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                             (task_id,))
        self.harness.commit()
        result = delivery_readiness(self.company, self.harness, self.root,
                                    project_id)
        self.assertFalse(result["ready"])
        self.assertTrue(any(f"Finding #{finding}" in reason
                            for reason in result["reasons"]))


class AuthoritativeDeliveryGateCase(CompanyTestBase):
    def setUp(self):
        super().setUp()
        self.root = self.repo.root
        env = patch.dict(os.environ, {
            "SUPERVISOR_HOME": str(self.root / "supervisor-home"),
            "REGISTRY_HOME": str(self.root / "registry-home"),
        })
        env.start()
        self.addCleanup(env.stop)
        self.repo.write(".gitignore", (
            "_workspace/\n__pycache__/\nsupervisor-home/\nregistry-home/\n"))
        self.repo.write("task_app.py", (
            "class TaskBoard:\n"
            "    def __init__(self):\n"
            "        self.tasks = []\n"
            "    def add(self, title):\n"
            "        if not title.strip():\n"
            "            raise ValueError('title required')\n"
            "        self.tasks.append({'title': title, 'done': False})\n"
            "    def complete(self, index):\n"
            "        self.tasks[index]['done'] = True\n"))
        self.repo.write("tests/test_task_app.py", (
            "import unittest\n"
            "from task_app import TaskBoard\n"
            "class TaskBoardTest(unittest.TestCase):\n"
            "    def test_create_and_complete(self):\n"
            "        board = TaskBoard()\n"
            "        board.add('Ship')\n"
            "        board.complete(0)\n"
            "        self.assertEqual(board.tasks, [{'title': 'Ship', 'done': True}])\n"
            "    def test_empty_title_rejected(self):\n"
            "        with self.assertRaises(ValueError):\n"
            "            TaskBoard().add('  ')\n"))
        self.validation_commands = {
            "build_command": "python -m compileall -q task_app.py tests",
            "test_command": "python -m unittest discover -s tests -q",
            "regression_command": "python -m unittest discover -s tests -q",
        }
        self.harness = harness_db.connect(self.root)
        self.addCleanup(self.harness.close)
        self.project_id = self.company.create_project(
            "Task app", project_request=request())

    def enter_build_ready(self):
        # These pre-Phase-5 fixtures cover the historical SI delivery contract.
        # Fresh intake remains version 2 and must pass Planning Quality.
        self.conn.execute("UPDATE project_requests SET planning_contract_version=1"
                          " WHERE project_id=?", (self.project_id,))
        self.conn.commit()
        for target in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                       state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            self.advance(self.project_id, target)
        self.save(self.project_id, contracts.ENGINEERING_RESULT)
        self.company.transition(self.project_id, state.BUILD_READY)

    def test_build_ready_uses_current_governed_project_design_lineage(self):
        self.conn.execute("UPDATE project_requests SET planning_contract_version=1"
                          " WHERE project_id=?", (self.project_id,))
        self.conn.commit()
        for target in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                       state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            self.advance(self.project_id, target)
        old_design = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        product = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        goal = create_goal(self.conn, self.harness, self.project_id,
                           "Review the current Project design")
        producer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Produce current Project Design",
            acceptance_criteria=["task screen has a clear flow"],
            required_capability="ui.design", expected_artifact_kind="DESIGN_SPEC",
            validation_commands=self.validation_commands)
        design_body = {"screens": ["task board"], "states": ["empty", "error"]}
        self.complete_governed(
            producer, artifact_output=("DesignSpec", design_body))
        link = self.handoff_artifact(producer, "DesignSpec", design_body,
                                     logical_kind="DESIGN_SPEC")
        self.review_artifact(goal, link)
        self.assertNotEqual(old_design["artifact_id"], link["artifact_id"])
        self.save(self.project_id, contracts.ENGINEERING_RESULT,
                  source_artifacts=[product["artifact_id"], link["artifact_id"]])
        current = gates.evaluate(self.conn, self.project_id, state.BUILD_READY)
        self.assertTrue(current.ok, current.reasons)
        self.conn.execute("DELETE FROM project_artifact_reviews WHERE link_id=?",
                          (link["link_id"],))
        self.conn.commit()
        stale = gates.evaluate(self.conn, self.project_id, state.BUILD_READY)
        self.assertFalse(stale.ok)
        self.assertTrue(any("DesignSpec" in reason for reason in stale.reasons))

    def complete_governed(self, task_id: int, *, on_producer=None,
                          producer_agent_id: str = "fixture-producer",
                          artifact_review_target: dict | None = None,
                          artifact_review_verdict: str = "PASS",
                          artifact_output: tuple[str, dict] | None = None) -> None:
        goal_id = self.harness.execute("SELECT goal_id FROM tasks WHERE id=?",
                                       (task_id,)).fetchone()[0]
        harness_tasks.refresh_ready(self.harness, goal_id)
        promote_governed_review(
            self.root, task_id, on_producer=on_producer,
            producer_agent_id=producer_agent_id,
            artifact_review_target=artifact_review_target,
            artifact_review_verdict=artifact_review_verdict,
            artifact_outputs=([{"kind": artifact_output[0],
                                "body": artifact_output[1]}]
                              if artifact_output else None))
        self.harness.commit()
        report = harness_validate.evaluate(self.harness, task_id, self.root)
        if not report.ok:
            harness_validate.collect(self.harness, task_id, self.root)
            report = harness_validate.evaluate(self.harness, task_id, self.root)
        self.assertTrue(report.ok, report.render())
        harness_tasks.transition(self.harness, task_id, harness_states.COMPLETED,
                                 "gate", "governed fixture Gate PASS")
        harness_tasks.refresh_ready(self.harness, goal_id)

    def handoff_artifact(self, task_id: int, kind: str, body: dict,
                         producer_assignment_id: str | None = None,
                         logical_kind: str | None = None) -> dict:
        assignments = [item for item in durable.list_runtime_assignments(root=self.root)
                       if item["task_id"] == task_id and item["role"] == "WORKER"
                       and (producer_assignment_id is None or
                            item["assignment_id"] == producer_assignment_id)]
        self.assertEqual(len(assignments), 1)
        assignment = assignments[0]
        path = (open_workspace(self.root).runs_dir /
                f"fixture-{assignment['run_id']}-handoff.json")
        handoff = json.loads(path.read_text(encoding="utf-8"))
        items = [item for item in handoff["artifacts"]
                 if item["kind"] == kind and
                 {key: value for key, value in item["body"].items()
                  if key != "_execution"} == body]
        self.assertEqual(len(items), 1)
        item = items[0]
        return link_artifact(self.conn, self.harness, self.root,
                             project_id=self.project_id,
                             logical_kind=logical_kind or kind,
                             origin="SUPERVISOR_HANDOFF", artifact_id=item["artifact_id"],
                             producer_task_id=task_id, handoff_path=str(path),
                             producer_assignment_id=assignment["assignment_id"])

    def review_artifact(self, goal_id: int, link: dict) -> int:
        reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal_id, objective=f"Review {link['logical_kind']} v{link['version']}",
            acceptance_criteria=["exact artifact version is reviewed"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]],
            required_for_delivery=False,
            validation_commands=self.validation_commands,
        )
        self.complete_governed(reviewer, artifact_review_target=link)
        record_artifact_review(self.conn, self.harness, self.root,
                               link_id=link["link_id"], review_task_id=reviewer)
        return reviewer

    def test_si_delivery_is_an_authoritative_company_gate_conjunct(self):
        self.enter_build_ready()
        goal = create_goal(self.conn, self.harness, self.project_id, "Build task app")
        task_id = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Implement task creation",
            acceptance_criteria=["user can create a task"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
        )
        before = self.company.project(self.project_id)["state_version"]
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any(f"Task #{task_id}" in reason for reason in result.reasons))
        self.assertTrue(any("DELIVERY_NOT_READY" in reason for reason in result.reasons))
        with self.assertRaises(GateError):
            self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(self.company.project(self.project_id)["state_version"], before)
        self.assertEqual(self.company.project(self.project_id)["state"], state.BUILD_READY)

    def test_engineering_quality_checks_and_code_perspective_gate_delivery(self):
        from engineering_quality.profiles import scaffold_plan, generate
        from engineering_quality.runner import run_conventions_for_task

        eqk_request = request("Build a Task API using company engineering standards")
        eqk_request["required_artifacts"] = ["DELIVERABLE"]
        self.project_id = self.company.create_project(
            "EQK Task API", project_request=eqk_request)
        self.enter_build_ready()
        goal = create_goal(self.conn, self.harness, self.project_id, "Implement")
        task_id = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Implement Task API",
            acceptance_criteria=["user can create a task"],
            required_capability="backend.implement", expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
            quality_level="STANDARD", stack_profile="spring-java",
            validation_commands=self.validation_commands)
        project_source = self.root / "products/backend"
        generate(project_source, scaffold_plan(project_source, profile="spring-java",
                                               project_id=self.project_id, task_id=task_id))
        self.complete_governed(task_id, artifact_output=(
            "DELIVERABLE", {"entrypoint": "products/backend"}))
        link = self.handoff_artifact(task_id, "DELIVERABLE",
                                     {"entrypoint": "products/backend"})
        before = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(before.ok)
        self.assertTrue(any("CONVENTION_CHECK_MISSING_OR_FAILED" in reason
                            for reason in before.reasons), before.report())
        receipt = run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=task_id, artifact_link_id=link["link_id"],
            project_root=project_source, profile="spring-java")
        self.assertEqual(receipt["check"]["status"], "PASS")
        pending = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertTrue(any("REVIEW_PERSPECTIVE_MISSING" in reason
                            for reason in pending.reasons), pending.report())
        reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Review Task API CODE perspective",
            acceptance_criteria=["exact Artifact version reviewed"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            review_perspective="CODE", validation_commands=self.validation_commands)
        self.complete_governed(reviewer, artifact_review_target=link)
        record_artifact_review(self.conn, self.harness, self.root,
                               link_id=link["link_id"], review_task_id=reviewer)
        ready = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertTrue(ready.ok, ready.report())
        api_source = project_source / "src/main/java/com/example/app/TaskService.java"
        original = api_source.read_text(encoding="utf-8")
        api_source.write_text(original + "// changed after check\n", encoding="utf-8")
        stale = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(stale.ok)
        self.assertTrue(any("CONVENTION_CHECK_MISSING_OR_FAILED" in reason
                            for reason in stale.reasons), stale.report())
        api_source.write_text(original, encoding="utf-8")
        final_gate = gates.evaluate(self.conn, self.project_id,
                                    state.RELEASE_READY)
        self.assertTrue(final_gate.ok, final_gate.report())
        self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(self.company.project(self.project_id)["state"],
                         state.RELEASE_READY)

    @unittest.skipUnless(os.environ.get("RUN_EQK_DOGFOOD") == "1",
                         "live npm advisory dogfood runs only when requested")
    def test_phase3_real_security_convention_rework_dogfood(self):
        """Disposable real npm audit + convention defect through existing spine."""
        from engineering_quality.classification import classify
        from engineering_quality.conventions import check_conventions
        from engineering_quality.metrics import project_metrics
        from engineering_quality.profiles import generate, scaffold_plan
        from engineering_quality.projection import (expected_projection,
                                                    install_projection,
                                                    preview_projection)
        from engineering_quality.runner import (run_conventions_for_task,
                                                run_security_for_task)
        from engineering_quality.security import run_check
        from engineering_quality.policy import decide_quality

        contract = request("Build a private responsive TaskBoard with auth-ready frontend")
        contract["required_artifacts"] = ["DELIVERABLE"]
        self.project_id = self.company.create_project(
            "Phase 3 TaskBoard", project_request=contract)
        self.enter_build_ready()
        goal = create_goal(self.conn, self.harness, self.project_id, "Build")
        producer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Implement auth-ready TaskBoard frontend",
            acceptance_criteria=["user can create a task"],
            required_capability="frontend.implement", expected_artifact_kind="DELIVERABLE",
            covers_project_criteria=["user can create a task"],
            quality_level="AUTO", quality_paths=("src/auth/login.tsx",),
            stack_profile="react-ts", validation_commands=self.validation_commands)
        project_source = self.root / "products/react"
        generated = generate(project_source, scaffold_plan(
            project_source, profile="react-ts", project_id=self.project_id,
            task_id=producer))
        self.assertEqual(generated["qa_status"], "NOT_RUN")
        component = project_source / "src/features/tasks/TaskPage.tsx"
        healthy_component = component.read_text(encoding="utf-8")
        component.write_text(healthy_component + "\nfetch('/api/tasks');\n", encoding="utf-8")
        package = project_source / "package.json"
        package.write_text(json.dumps({"name": "eqk-dogfood", "version": "1.0.0",
                                       "private": True,
                                       "dependencies": {"lodash": "4.17.20"}}),
                           encoding="utf-8")
        subprocess.run(["npm", "install", "--package-lock-only", "--ignore-scripts",
                        "--no-audit", "--no-fund"], cwd=project_source, check=True,
                       capture_output=True, text=True, timeout=120)
        self.complete_governed(producer, artifact_output=(
            "DELIVERABLE", {"entrypoint": "products/react"}))
        v1 = self.handoff_artifact(producer, "DELIVERABLE",
                                   {"entrypoint": "products/react"})
        convention = run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=producer, artifact_link_id=v1["link_id"],
            project_root=project_source, profile="react-ts")
        security = run_security_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=producer, artifact_link_id=v1["link_id"],
            project_root=project_source, stack="react-ts", tool="npm-audit",
            required=True)
        self.assertEqual(convention["check"]["status"], "FAIL")
        self.assertEqual(security["check"]["status"], "FAIL")
        self.assertGreater(security["check"]["findings_count"], 0)
        self.assertFalse(gates.evaluate(self.conn, self.project_id,
                                        state.RELEASE_READY).ok)
        findings = convention["canonical"]["finding_ids"] + \
            security["canonical"]["finding_ids"]
        self.assertEqual(len(findings), 2)
        self.assertEqual(classify(source_status="FAIL", kind="security audit")
                         .source_status, "FAIL")
        qa = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Request frontend correction",
            acceptance_criteria=["defects identified"],
            required_capability="test.run", expected_artifact_kind="QA_REPORT",
            required_for_delivery=False)
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, qa)
        durable.acquire(self.harness, qa, root=self.root)
        requester = durable.begin_runtime_assignment(
            qa, agent_manifest_id="test-engineer", root=self.root,
            run_id="phase3-qa-request", provider="codex", role="WORKER")
        rework = create_rework(
            self.conn, self.harness, self.root, project_id=self.project_id,
            finding_id=findings[0], affected_link_id=v1["link_id"],
            requester_task_id=qa, requester_assignment_id=requester["assignment_id"],
            required_capability="frontend.implement",
            correction="Remove direct API access and unsafe dependency",
            acceptance_criteria=["convention and dependency audit pass"],
            validation_commands=self.validation_commands)
        rework_quality = json.loads(self.harness.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?",
            (rework,)).fetchone()[0])["engineering_quality"]
        self.assertEqual(rework_quality["quality_level"], "STRICT")
        component.write_text(healthy_component, encoding="utf-8")
        package.write_text(json.dumps({"name": "eqk-dogfood", "version": "1.0.0",
                                       "private": True, "dependencies": {}}),
                           encoding="utf-8")
        subprocess.run(["npm", "install", "--package-lock-only", "--ignore-scripts",
                        "--no-audit", "--no-fund"], cwd=project_source, check=True,
                       capture_output=True, text=True, timeout=120)
        self.complete_governed(rework, artifact_output=(
            "DELIVERABLE", {"entrypoint": "products/react", "revision": 2}))
        v2 = self.handoff_artifact(rework, "DELIVERABLE",
                                   {"entrypoint": "products/react", "revision": 2})
        attach_revised_artifact(self.conn, self.root, findings[0], v2["link_id"])
        unrelated = self.root / "_workspace/unrelated-source"
        unrelated.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError,
                                    "CHECK_TARGET_DIFFERS_FROM_ARTIFACT_SOURCE"):
            run_conventions_for_task(
                self.conn, self.harness, self.root, project_id=self.project_id,
                task_id=rework, artifact_link_id=v2["link_id"],
                project_root=unrelated, profile="react-ts")
        with self.assertRaisesRegex(ValueError, "CHECK_PROFILE_DIFFERS_FROM_TASK"):
            run_conventions_for_task(
                self.conn, self.harness, self.root, project_id=self.project_id,
                task_id=rework, artifact_link_id=v2["link_id"],
                project_root=project_source, profile="spring-java")
        convention_v2 = run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=rework, artifact_link_id=v2["link_id"],
            project_root=project_source, profile="react-ts")
        security_v2 = run_security_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=rework, artifact_link_id=v2["link_id"],
            project_root=project_source, stack="react-ts", tool="npm-audit",
            required=True)
        self.assertEqual(convention_v2["check"]["status"], "PASS")
        self.assertEqual(security_v2["check"]["status"], "PASS")
        reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Review corrected CODE perspective",
            acceptance_criteria=["exact v2 reviewed"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[v2["link_id"]], required_for_delivery=False,
            review_perspective="CODE", validation_commands=self.validation_commands)
        self.complete_governed(reviewer, artifact_review_target=v2)
        record_artifact_review(self.conn, self.harness, self.root,
                               link_id=v2["link_id"], review_task_id=reviewer)
        security_reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Review corrected SECURITY perspective",
            acceptance_criteria=["exact v2 security review"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[v2["link_id"]], required_for_delivery=False,
            review_perspective="SECURITY", validation_commands=self.validation_commands)
        self.complete_governed(security_reviewer, artifact_review_target=v2)
        record_artifact_review(self.conn, self.harness, self.root,
                               link_id=v2["link_id"], review_task_id=security_reviewer)
        self.assertEqual(check_conventions(project_source, profile="react-ts")["status"],
                         "PASS")
        self.assertEqual(run_check("npm-audit", target=project_source,
                                   stack="react-ts", required=True).status, "PASS")
        current = harness_fingerprint.worktree_fingerprint(self.root)
        resolution_run = harness_tasks.record_run(
            self.harness, producer, "test", "pass", self.root,
            "npm audit and engineering_quality conventions",
            "actual post-rework project checks PASS")
        resolve_rework_finding(self.conn, self.harness, self.root, findings[0],
                               reason="v2 removes direct fetch and checks pass",
                               evidence_run=resolution_run, fingerprint=current)
        harness_tasks.resolve_finding(
            self.harness, producer, findings[1],
            reason="v2 removed unsafe dependency and npm audit passes",
            evidence_run=resolution_run, fingerprint=current)
        decision = decide_quality(objective="auth-ready frontend",
                                  paths=("src/auth/login.tsx",),
                                  capability="frontend.implement")
        projection_root = self.root / "_workspace/projection"
        projection_root.mkdir()
        projected = expected_projection(profile="react-ts", decision=decision,
                                        verification_commands=("npm test",))
        install_projection(projection_root, projected)
        self.assertFalse(preview_projection(projection_root, projected)["drift_detected"])
        metrics = project_metrics(self.root, self.project_id)
        self.assertEqual(metrics["engineering_quality"]["quality_level_distribution"]
                         ["STRICT"], 2)
        self.assertEqual(metrics["quality"]["finding_count"], 2)
        self.assertEqual(metrics["rework"]["count"], 1)
        from engineering_quality.evidence import record_check
        from engineering_quality.source import project_tree_sha256
        record_check(self.harness, self.root, task_id=rework,
                     check_name="conventions", artifact_sha256=v2["artifact_sha256"],
                     result={"status": "PASS", "convention_version": 1,
                             "target_relative_path": "_workspace/unrelated-source",
                             "target_source_sha256": project_tree_sha256(unrelated)})
        substituted_gate = gates.evaluate(self.conn, self.project_id,
                                           state.RELEASE_READY)
        self.assertFalse(substituted_gate.ok)
        self.assertTrue(any("CONVENTION_CHECK_MISSING_OR_FAILED" in reason
                            for reason in substituted_gate.reasons))
        self.assertEqual(run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=rework, artifact_link_id=v2["link_id"],
            project_root=project_source, profile="react-ts")["check"]["status"], "PASS")
        record_check(self.harness, self.root, task_id=rework,
                     check_name="conventions", artifact_sha256=v2["artifact_sha256"],
                     result={"status": "PASS", "convention_version": 1,
                             "profile": "spring-java",
                             "target_relative_path": "products/react",
                             "target_source_sha256": project_tree_sha256(project_source)})
        self.assertTrue(any("CONVENTION_CHECK_MISSING_OR_FAILED" in reason
                            for reason in gates.evaluate(
                                self.conn, self.project_id,
                                state.RELEASE_READY).reasons))
        self.assertEqual(run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=rework, artifact_link_id=v2["link_id"],
            project_root=project_source, profile="react-ts")["check"]["status"], "PASS")
        final_gate = gates.evaluate(self.conn, self.project_id,
                                    state.RELEASE_READY)
        self.assertTrue(final_gate.ok, final_gate.report())
        self.company.transition(self.project_id, state.RELEASE_READY)

    def test_phase2_quality_requirement_is_checked_by_authoritative_gate(self):
        row = self.conn.execute(
            "SELECT contract_json FROM project_requests WHERE project_id=?",
            (self.project_id,),
        ).fetchone()
        contract = json.loads(row["contract_json"])
        contract["required_quality_dimensions"] = ["FUNCTIONAL", "VISUAL", "UX",
                                                   "RESPONSIVE", "ACCESSIBILITY"]
        self.conn.execute("UPDATE project_requests SET contract_json=? WHERE project_id=?",
                          (json.dumps(contract), self.project_id))
        self.conn.commit()
        self.enter_build_ready()
        before = self.company.project(self.project_id)["state_version"]
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("BROWSER_QA_REPORT_MISSING" in reason
                            for reason in result.reasons), result.report())
        with self.assertRaises(GateError):
            self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(self.company.project(self.project_id)["state_version"], before)

    def test_legacy_company_project_keeps_existing_release_gate(self):
        self.enter_build_ready()
        self.assertTrue(gates.si_delivery_required(
            self.conn, self.project_id, state.RELEASE_READY))
        legacy = self.company.create_project("legacy")
        self.assertFalse(gates.si_delivery_required(
            self.conn, legacy, state.RELEASE_READY))

    def test_missing_si_request_cannot_turn_project_into_legacy(self):
        self.enter_build_ready()
        self.conn.execute("DELETE FROM project_requests WHERE project_id=?",
                          (self.project_id,))
        self.conn.commit()
        with company_db.connect(self.root) as reopened:
            self.assertEqual(reopened.execute(
                "SELECT si_delivery FROM projects WHERE id=?",
                (self.project_id,)).fetchone()[0], 1)
        self.assertTrue(gates.si_delivery_required(
            self.conn, self.project_id, state.RELEASE_READY))
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("has no SI request" in reason for reason in result.reasons),
                        result.report())
        with self.assertRaises(GateError):
            self.company.transition(self.project_id, state.RELEASE_READY)

    def test_governed_review_task_with_fail_report_does_not_approve_artifact(self):
        goal = create_goal(self.conn, self.harness, self.project_id, "Build task app")
        producer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Produce task UI", acceptance_criteria=["UI works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            validation_commands=self.validation_commands)
        self.complete_governed(producer, artifact_output=(
            "DELIVERABLE", {"entrypoint": "task_app.py"}))
        link = self.handoff_artifact(producer, "DELIVERABLE", {"entrypoint": "task_app.py"})
        reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Review task UI", acceptance_criteria=["exact UI checked"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            validation_commands=self.validation_commands)
        self.complete_governed(reviewer, artifact_review_target=link,
                               artifact_review_verdict="FAIL")
        assignment = next(item for item in durable.list_runtime_assignments(
            root=self.root) if item["task_id"] == reviewer and item["role"] == "WORKER")
        forged = Handoff()
        item = forged.put(Artifact(
            kind="ARTIFACT_REVIEW_REPORT", producer="forged",
            body={"verdict": "PASS", "target_link_id": link["link_id"],
                  "target_artifact_sha256": link["artifact_sha256"],
                  "_execution": {"runtime_assignment": assignment}}))
        forged_path = forged.save(open_workspace(self.root).runs_dir /
                                  f"forged-{assignment['run_id']}-handoff.json")
        with self.assertRaisesRegex(DeliverySpineError, "promoted outcome"):
            link_artifact(
                self.conn, self.harness, self.root, project_id=self.project_id,
                logical_kind="ARTIFACT_REVIEW_REPORT",
                origin="SUPERVISOR_HANDOFF", artifact_id=item.artifact_id,
                producer_task_id=reviewer, handoff_path=str(forged_path),
                producer_assignment_id=assignment["assignment_id"])
        with self.assertRaisesRegex(DeliverySpineError, "exact governed PASS"):
            record_artifact_review(
                self.conn, self.harness, self.root, link_id=link["link_id"],
                review_task_id=reviewer)
        self.enter_build_ready()
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("DELIVERY_NOT_READY" in reason for reason in result.reasons),
                        result.report())

    def test_transition_holds_harness_writer_through_si_gate(self):
        self.enter_build_ready()
        path = self.root / "_workspace" / "harness.db"

        class LockProbe(Orchestrator):
            def _fault(self, point):
                if point == "after_precondition":
                    with sqlite3.connect(path, timeout=0) as rival:
                        with self_test.assertRaisesRegex(sqlite3.OperationalError,
                                                          "locked"):
                            rival.execute("BEGIN IMMEDIATE")

        self_test = self
        with self.assertRaises(GateError):
            LockProbe(self.conn).transition(self.project_id, state.RELEASE_READY)
        with sqlite3.connect(path, timeout=0) as rival:
            rival.execute("BEGIN IMMEDIATE")
            rival.rollback()

    def test_completed_consumer_cannot_impersonate_independent_artifact_review(self):
        goal = create_goal(self.conn, self.harness, self.project_id, "Build task app")
        producer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Produce task UI", acceptance_criteria=["UI works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE",
            validation_commands=self.validation_commands)
        self.complete_governed(producer, artifact_output=(
            "DELIVERABLE", {"entrypoint": "task_app.py"}))
        link = self.handoff_artifact(producer, "DELIVERABLE", {"entrypoint": "task_app.py"})
        consumer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Consume task UI", acceptance_criteria=["uses UI"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE", artifact_refs=[link["link_id"]],
            validation_commands=self.validation_commands)
        self.complete_governed(consumer)
        with self.assertRaisesRegex(DeliverySpineError,
                                    "requires independent review work"):
            record_artifact_review(self.conn, self.harness, self.root,
                                   link_id=link["link_id"], review_task_id=consumer)

    def test_optional_unfinished_producer_cannot_supply_required_artifact(self):
        goal = create_goal(self.conn, self.harness, self.project_id, "Build task app")
        producer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Unfinished deliverable", acceptance_criteria=["works"],
            required_capability="frontend.implement",
            expected_artifact_kind="DELIVERABLE", required_for_delivery=False,
            validation_commands=self.validation_commands)
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, producer)
        durable.acquire(self.harness, producer, root=self.root)
        assignment = durable.begin_runtime_assignment(
            producer, agent_manifest_id="frontend-implementer", root=self.root,
            run_id="unfinished-producer", provider="codex", role="WORKER")
        handoff = Handoff()
        item = handoff.put(Artifact(
            kind="DELIVERABLE", producer="frontend-implementer",
            body={"entrypoint": "task_app.py", "_execution": {
                "runtime_assignment": assignment}}))
        path = handoff.save(open_workspace(self.root).runs_dir /
                            "fixture-unfinished-producer-handoff.json")
        link = link_artifact(
            self.conn, self.harness, self.root, project_id=self.project_id,
            logical_kind="DELIVERABLE", origin="SUPERVISOR_HANDOFF",
            artifact_id=item.artifact_id, producer_task_id=producer,
            handoff_path=str(path), producer_assignment_id=assignment["assignment_id"])
        self.review_artifact(goal, link)
        self.enter_build_ready()
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any(f"producer Task #{producer} is incomplete" in reason
                            for reason in result.reasons), result.report())

    def test_complete_project_work_transitions_through_authoritative_gate(self):
        steps = [
            {"ref": "product", "objective": "Specify responsive task management",
             "required_capability": "product.plan", "expected_artifact_kind": "PRODUCT_SPEC",
             "acceptance_criteria": ["task workflow specified"], "depends_on": [],
             "covers_project_criteria": [],
             "validation_commands": self.validation_commands},
            {"ref": "design", "objective": "Design task creation flow",
             "required_capability": "ux.design", "expected_artifact_kind": "DESIGN_SPEC",
             "acceptance_criteria": ["responsive flow specified"],
             "depends_on": ["product"], "covers_project_criteria": [],
             "validation_commands": self.validation_commands},
            {"ref": "frontend", "objective": "Build task creation interface",
             "required_capability": "frontend.implement",
             "expected_artifact_kind": "DELIVERABLE",
             "acceptance_criteria": ["user can create a task"],
             "depends_on": ["design"],
             "covers_project_criteria": ["user can create a task"],
             "validation_commands": self.validation_commands},
        ]
        plan = plan_project(self.conn, self.harness, self.root,
                            self.project_id, steps)
        from engineering_quality.profiles import generate, scaffold_plan
        from engineering_quality.runner import run_conventions_for_task
        project_source = self.root / "products/react"
        generate(project_source, scaffold_plan(
            project_source, profile="react-ts", project_id=self.project_id,
            task_id=plan["tasks"]["frontend"]))
        for ref, kind in (("product", "PRODUCT_SPEC"),
                          ("design", "DESIGN_SPEC"),
                          ("frontend", "DELIVERABLE")):
            task_id = plan["tasks"][ref]
            body = ({"entrypoint": "products/react"} if ref == "frontend" else
                    {"summary": f"{ref} artifact", "project_id": self.project_id})
            self.complete_governed(task_id, artifact_output=(kind, body))
            link = self.handoff_artifact(task_id, kind, body)
            self.review_artifact(plan["goal_id"], link)
            if ref == "frontend":
                self.assertEqual(run_conventions_for_task(
                    self.conn, self.harness, self.root, project_id=self.project_id,
                    task_id=task_id, artifact_link_id=link["link_id"],
                    project_root=project_source, profile="react-ts")["check"]["status"],
                    "PASS")
                reviewer = request_work(
                    self.conn, self.harness, self.root, project_id=self.project_id,
                    goal_id=plan["goal_id"], objective="Review frontend CODE perspective",
                    acceptance_criteria=["exact Artifact version reviewed"],
                    required_capability="quality.review",
                    expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
                    artifact_refs=[link["link_id"]], required_for_delivery=False,
                    review_perspective="CODE",
                    validation_commands=self.validation_commands)
                self.complete_governed(reviewer, artifact_review_target=link)
                record_artifact_review(self.conn, self.harness, self.root,
                                       link_id=link["link_id"], review_task_id=reviewer)
        self.enter_build_ready()
        result = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertTrue(result.ok, result.report())
        self.assertTrue(delivery_readiness(self.conn, self.harness, self.root,
                                           self.project_id)["ready"])
        finding = harness_tasks.add_finding(
            self.harness, plan["tasks"]["frontend"], "correctness", "major",
            "late QA finding after readiness inspection")
        refreshed = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(refreshed.ok)
        self.assertTrue(any(f"Finding #{finding}" in reason
                            for reason in refreshed.reasons))
        with self.assertRaises(GateError):
            self.company.transition(self.project_id, state.RELEASE_READY)
        tested = subprocess.run(
            ["python", "-m", "unittest", "discover", "-s", "tests", "-q"],
            cwd=self.root, check=True, capture_output=True, text=True)
        self.assertIn("Ran 2 tests", tested.stderr)
        current = harness_fingerprint.worktree_fingerprint(self.root)
        run_id = harness_tasks.record_run(
            self.harness, plan["tasks"]["frontend"], "test", "pass", self.root,
            self.validation_commands["test_command"], "late QA regression PASS")
        harness_tasks.resolve_finding(
            self.harness, plan["tasks"]["frontend"], finding,
            reason="regression evidence verifies the observed behavior",
            evidence_run=run_id, fingerprint=current)
        self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(self.company.project(self.project_id)["state"],
                         state.RELEASE_READY)

    def test_phase1_mini_dogfood_finding_rework_and_delivery(self):
        from engineering_quality.profiles import generate, scaffold_plan
        from engineering_quality.runner import run_conventions_for_task
        original = project_request(self.conn, self.project_id)["contract"]["original_request"]
        plan = plan_project(self.conn, self.harness, self.root, self.project_id, [
            {"ref": "product", "objective": "Plan a responsive task app",
             "required_capability": "product.plan", "expected_artifact_kind": "PRODUCT_SPEC",
             "acceptance_criteria": ["task workflow specified"], "depends_on": [],
             "covers_project_criteria": ["user can create a task"],
             "validation_commands": self.validation_commands},
        ])
        graph = {"product": plan["tasks"]["product"]}
        links = {}
        project_source = self.root / "products/react"
        generate(project_source, scaffold_plan(
            project_source, profile="react-ts", project_id=self.project_id,
            task_id=graph["product"]))

        def product_requests_design(assignment):
            graph["design"] = request_work(
                self.conn, self.harness, self.root, project_id=self.project_id,
                goal_id=plan["goal_id"], objective="Design responsive task flow",
                acceptance_criteria=["task flow has empty and error states"],
                required_capability="ux.design", expected_artifact_kind="DESIGN_SPEC",
                parent_task_id=graph["product"],
                requester_assignment_id=assignment["assignment_id"],
                depends_on=[graph["product"]],
                validation_commands=self.validation_commands)

        self.complete_governed(
            graph["product"], on_producer=product_requests_design,
            producer_agent_id="product-planner", artifact_output=(
                "PRODUCT_SPEC", {"features": ["create task", "complete task"],
                                 "acceptance": "user can create a task"}))
        links["product"] = self.handoff_artifact(
            graph["product"], "PRODUCT_SPEC",
            {"features": ["create task", "complete task"],
             "acceptance": "user can create a task"})
        self.review_artifact(plan["goal_id"], links["product"])

        def design_requests_frontend(assignment):
            links["design"] = self.handoff_artifact(
                graph["design"], "DESIGN_SPEC",
                {"screens": ["task list"], "states": ["empty", "error", "loading"],
                 "responsive": ["mobile", "desktop"]},
                assignment["assignment_id"])
            graph["frontend"] = request_work(
                self.conn, self.harness, self.root, project_id=self.project_id,
                goal_id=plan["goal_id"], objective="Implement task UI",
                acceptance_criteria=["user can create a task"],
                required_capability="frontend.implement",
                expected_artifact_kind="DELIVERABLE",
                parent_task_id=graph["design"],
                requester_assignment_id=assignment["assignment_id"],
                depends_on=[graph["design"]],
                artifact_refs=[links["design"]["link_id"]],
                validation_commands=self.validation_commands)
            consume_artifact(self.conn, graph["frontend"], links["design"]["link_id"])

        self.complete_governed(
            graph["design"], on_producer=design_requests_frontend,
            producer_agent_id="ux-designer", artifact_output=(
                "DESIGN_SPEC", {"screens": ["task list"],
                                "states": ["empty", "error", "loading"],
                                "responsive": ["mobile", "desktop"]}))
        self.review_artifact(plan["goal_id"], links["design"])

        def frontend_requests_qa(assignment):
            links["v1"] = self.handoff_artifact(
                graph["frontend"], "DELIVERABLE",
                {"entrypoint": "products/react", "empty_state": "missing"},
                assignment["assignment_id"])
            graph["qa"] = request_work(
                self.conn, self.harness, self.root, project_id=self.project_id,
                goal_id=plan["goal_id"], objective="QA task app v1",
                acceptance_criteria=["test functional and empty-state behavior"],
                required_capability="test.run", expected_artifact_kind="QA_REPORT",
                parent_task_id=graph["frontend"],
                requester_assignment_id=assignment["assignment_id"],
                depends_on=[graph["frontend"]],
                artifact_refs=[links["v1"]["link_id"]],
                validation_commands=self.validation_commands)
            consume_artifact(self.conn, graph["qa"], links["v1"]["link_id"])

        self.complete_governed(
            graph["frontend"], on_producer=frontend_requests_qa,
            producer_agent_id="frontend-implementer", artifact_output=(
                "DELIVERABLE", {"entrypoint": "products/react",
                                "empty_state": "missing"}))
        self.review_artifact(plan["goal_id"], links["v1"])

        def qa_requests_rework(assignment):
            graph["finding"] = harness_tasks.add_finding(
                self.harness, graph["frontend"], "correctness", "major",
                "v1 omits the required empty-state guidance")
            graph["rework"] = create_rework(
                self.conn, self.harness, self.root, project_id=self.project_id,
                finding_id=graph["finding"], affected_link_id=links["v1"]["link_id"],
                requester_task_id=graph["qa"],
                requester_assignment_id=assignment["assignment_id"],
                required_capability="frontend.implement",
                correction="Add task-list empty-state guidance",
                acceptance_criteria=["empty state is explicit"],
                validation_commands=self.validation_commands)

        self.complete_governed(
            graph["qa"], on_producer=qa_requests_rework,
            producer_agent_id="test-engineer", artifact_output=(
                "QA_REPORT", {"tests": "2 real task-app unit tests passed",
                              "finding": "see canonical Finding"}))
        links["qa"] = self.handoff_artifact(
            graph["qa"], "QA_REPORT",
            {"tests": "2 real task-app unit tests passed",
             "finding": "see canonical Finding"})
        self.review_artifact(plan["goal_id"], links["qa"])
        self.enter_build_ready()
        blocked = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(blocked.ok)
        self.assertTrue(any("Finding" in reason for reason in blocked.reasons))
        with self.assertRaises(GateError):
            self.company.transition(self.project_id, state.RELEASE_READY)

        def rework_produces_v2(assignment):
            links["v2"] = self.handoff_artifact(
                graph["rework"], "DELIVERABLE",
                {"entrypoint": "products/react",
                 "empty_state": "No tasks yet. Add your first task."},
                assignment["assignment_id"])
            attach_revised_artifact(self.conn, self.root, graph["finding"],
                                    links["v2"]["link_id"])

        self.complete_governed(
            graph["rework"], on_producer=rework_produces_v2,
            producer_agent_id="frontend-implementer", artifact_output=(
                "DELIVERABLE", {"entrypoint": "products/react",
                                "empty_state": "No tasks yet. Add your first task."}))
        self.assertEqual((links["v1"]["version"], links["v2"]["version"]), (1, 2))
        self.assertFalse(gates.evaluate(self.conn, self.project_id,
                                        state.RELEASE_READY).ok)
        tested = subprocess.run(
            ["python", "-m", "unittest", "discover", "-s", "tests", "-q"],
            cwd=self.root, check=True, capture_output=True, text=True)
        self.assertIn("Ran 2 tests", tested.stderr)
        current = harness_fingerprint.worktree_fingerprint(self.root)
        run_id = harness_tasks.record_run(
            self.harness, graph["frontend"], "test", "pass", self.root,
            self.validation_commands["test_command"], "post-rework real tests PASS")
        with self.assertRaisesRegex(DeliverySpineError,
                                    "lacks current independent Review"):
            resolve_rework_finding(
                self.conn, self.harness, self.root, graph["finding"],
                reason="v2 supplies empty-state guidance and regression passes",
                evidence_run=run_id, fingerprint=current)
        version_gate = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(version_gate.ok)
        self.assertTrue(any("v2 has no governed Review" in reason
                            for reason in version_gate.reasons), version_gate.report())
        self.review_artifact(plan["goal_id"], links["v2"])
        resolve_rework_finding(
            self.conn, self.harness, self.root, graph["finding"],
            reason="v2 supplies empty-state guidance and regression passes",
            evidence_run=run_id, fingerprint=current)
        self.assertEqual(run_conventions_for_task(
            self.conn, self.harness, self.root, project_id=self.project_id,
            task_id=graph["rework"], artifact_link_id=links["v2"]["link_id"],
            project_root=project_source, profile="react-ts")["check"]["status"], "PASS")
        code_reviewer = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=plan["goal_id"], objective="Review reworked frontend CODE perspective",
            acceptance_criteria=["exact v2 CODE review"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[links["v2"]["link_id"]], required_for_delivery=False,
            review_perspective="CODE", validation_commands=self.validation_commands)
        self.complete_governed(code_reviewer, artifact_review_target=links["v2"])
        record_artifact_review(self.conn, self.harness, self.root,
                               link_id=links["v2"]["link_id"],
                               review_task_id=code_reviewer)

        graph["final"] = request_work(
            self.conn, self.harness, self.root, project_id=self.project_id,
            goal_id=plan["goal_id"], objective="Independent final delivery review",
            acceptance_criteria=["current deliverable and QA evidence reviewed"],
            required_capability="quality.review", expected_artifact_kind="REVIEW_REPORT",
            depends_on=[graph["qa"], graph["rework"]],
            artifact_refs=[links["v2"]["link_id"], links["qa"]["link_id"]],
            validation_commands=self.validation_commands)
        self.complete_governed(
            graph["final"], producer_agent_id="code-reviewer", artifact_output=(
                "REVIEW_REPORT", {"verdict": "PASS",
                                  "reviewed_versions": [links["v2"]["link_id"],
                                                        links["qa"]["link_id"]]}))
        links["final"] = self.handoff_artifact(
            graph["final"], "REVIEW_REPORT",
            {"verdict": "PASS", "reviewed_versions": [links["v2"]["link_id"],
                                                    links["qa"]["link_id"]]})
        self.review_artifact(plan["goal_id"], links["final"])
        self.assertEqual(project_request(self.conn, self.project_id)
                         ["contract"]["original_request"], original)
        self.assertEqual(self.conn.execute(
            "SELECT link_id FROM project_artifact_consumptions WHERE task_id=?",
            (graph["qa"],)).fetchone()[0], links["v1"]["link_id"])
        self.assertEqual(self.conn.execute(
            "SELECT rework_task_id,revised_link_id FROM project_rework WHERE finding_id=?",
            (graph["finding"],)).fetchone()[:],
            (graph["rework"], links["v2"]["link_id"]))
        final_gate = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertTrue(final_gate.ok, final_gate.report())
        self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(self.company.project(self.project_id)["state"],
                         state.RELEASE_READY)


if __name__ == "__main__":
    unittest.main()
