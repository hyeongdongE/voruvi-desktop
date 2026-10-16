from __future__ import annotations

import copy
from http.client import HTTPConnection
import json
import threading
import unittest

from web_control_plane.office_projection import (
    ATTENTION,
    BLOCKED_RECOVERY,
    ENGINEERING_FLOOR,
    GENERIC_WORK,
    HUMAN_APPROVAL,
    NONE,
    REVIEW,
    REVIEW_ROOM,
    TEST_LAB,
    VERIFY,
    WAIT_BLOCKED,
    WORK_QUEUE,
    OfficeBuilder,
    OfficeLimits,
    behavior_for_state,
    project_office,
)
from web_control_plane.server import serve


WATERMARK = {"session": {"kind": "state_version", "value": 7}}


def snapshot(*tasks, watermark=None, partial=False, consistent=True, approvals=None,
             attention=None):
    return {
        "schema_version": 1,
        "meta": {"partial": partial, "consistent": consistent},
        "watermark": copy.deepcopy(WATERMARK if watermark is None else watermark),
        "tasks": {"items": list(tasks)},
        "approvals": {"items": list(approvals or [])},
        "attention": {"items": list(attention or [])},
    }


def task(task_id, state):
    return {"task_id": task_id, "state": state,
            "state_source": "harness.task", "state_confidence": "DIRECT"}


def assignment(assignment_id="ra_1", *, employee_id="emp_backend",
               task_id=1, state="RUNNING", provider="codex",
               runtime_instance_id="ri_1"):
    return {
        "assignment_id": assignment_id,
        "runtime_instance_id": runtime_instance_id,
        "employee_id": employee_id,
        "task_ref": f"harness-task:{task_id}" if task_id is not None else None,
        "canonical_task_state": state,
        "provider_provenance": {"provider": provider},
        "runtime_source": "harness.runtime_assignment",
        "runtime_confidence": "JOINED",
    }


def organization(*assignments, watermark=None, partial=False, consistent=True,
                 include_employee=True, department_id="engineering"):
    employees = []
    if include_employee:
        employees.append({"employee_id": "emp_backend", "department_id": department_id,
                          "profile_source": "presentation_registry"})
    return {
        "schema_version": 1,
        "meta": {"partial": partial, "consistent": consistent},
        "canonical_watermark": copy.deepcopy(
            WATERMARK if watermark is None else watermark),
        "departments": {"items": [
            {"department_id": "engineering", "human_only": False,
             "employee_count": 1 if include_employee and department_id == "engineering" else 0},
            {"department_id": "human-governance", "human_only": True,
             "employee_count": 0},
        ]},
        "employees": {"items": employees},
        "active_assignments": {"items": list(assignments)},
        "unassigned_runtime": {"items": []},
    }


def projected(state, *, assigned=False):
    item = assignment(state=state) if assigned else None
    return project_office(snapshot(task(1, state)), organization(
        *([item] if item else [])), generated_at="fixed")


class ZoneAndBehaviorTests(unittest.TestCase):
    def test_z01_z02_planned_and_ready_use_work_queue(self):
        for state in ("PLANNED", "READY"):
            with self.subTest(state=state):
                self.assertEqual(WORK_QUEUE, projected(state)["tasks"]["items"][0]["zone_id"])

    def test_z03_running_explicit_assignment_uses_department_zone(self):
        value = projected("RUNNING", assigned=True)
        self.assertEqual(ENGINEERING_FLOOR, value["tasks"]["items"][0]["zone_id"])
        self.assertEqual(ENGINEERING_FLOOR, value["employees"]["items"][0]["zone_id"])

    def test_z04_running_without_assignment_has_no_employee(self):
        value = projected("RUNNING")
        self.assertEqual(WORK_QUEUE, value["tasks"]["items"][0]["zone_id"])
        self.assertEqual(0, value["employees"]["total"])

    def test_z05_z06_verifying_and_reviewing_use_workflow_zones(self):
        self.assertEqual(TEST_LAB, projected("VERIFYING")["tasks"]["items"][0]["zone_id"])
        self.assertEqual(REVIEW_ROOM, projected("REVIEWING")["tasks"]["items"][0]["zone_id"])

    def test_z07_blocked_and_failed_use_recovery(self):
        for state in ("BLOCKED", "FAILED"):
            self.assertEqual(BLOCKED_RECOVERY,
                             projected(state)["tasks"]["items"][0]["zone_id"])

    def test_z08_completed_is_absent_from_active_floor(self):
        self.assertEqual(0, projected("COMPLETED")["tasks"]["total"])

    def test_z09_z10_latest_persisted_rejection_is_human_only_marker(self):
        approvals = [{"approval_id": 1, "project_id": 9, "subject": "release",
                      "decision": "rejected", "created_at": "t1",
                      "source": "company.approval", "confidence": "DIRECT"}]
        value = project_office(snapshot(task(1, "BLOCKED"), approvals=approvals),
                               organization(), generated_at="fixed")
        self.assertEqual(HUMAN_APPROVAL, value["human_approval"]["items"][0]["zone_id"])
        self.assertEqual(0, value["counts"]["human_governance_ai_employee_count"])

    def test_z12_unknown_state_surfaces_anomaly_without_marker(self):
        value = projected("IMAGINING")
        self.assertEqual(0, value["tasks"]["total"])
        self.assertIn("UNKNOWN_TASK_STATE", [x["type"] for x in value["anomalies"]["items"]])

    def test_b01_to_b05_behavior_is_coarse_and_assignment_backed(self):
        self.assertEqual(NONE, behavior_for_state("RUNNING", active=False))
        expected = {"RUNNING": GENERIC_WORK, "VERIFYING": VERIFY,
                    "REVIEWING": REVIEW, "BLOCKED": WAIT_BLOCKED,
                    "FAILED": ATTENTION}
        for state, behavior in expected.items():
            self.assertEqual(behavior, projected(state, assigned=True)["employees"]["items"][0]["behavior"])

    def test_b06_provider_does_not_determine_behavior_or_identity(self):
        one = project_office(snapshot(task(1, "RUNNING")),
                             organization(assignment(provider="codex")), generated_at="fixed")
        two = project_office(snapshot(task(1, "RUNNING")),
                             organization(assignment(provider="claude")), generated_at="fixed")
        for key in ("employee_id", "zone_id", "behavior"):
            self.assertEqual(one["employees"]["items"][0][key],
                             two["employees"]["items"][0][key])

    def test_b07_b08_b10_no_fine_grained_or_telemetry_behavior(self):
        body = json.dumps(projected("RUNNING", assigned=True))
        for invented in ("CODING", "THINKING", "DEBUGGING", "historical_telemetry"):
            self.assertNotIn(invented, body)


class AssignmentAndAnomalyTests(unittest.TestCase):
    def test_a01_a02_a03_employee_requires_explicit_joined_assignment(self):
        value = projected("RUNNING")
        self.assertEqual(0, value["counts"]["active_employee_count"])

    def test_a04_unknown_employee_creates_anomaly_not_fake_employee(self):
        value = project_office(snapshot(task(1, "RUNNING")),
                               organization(assignment(employee_id="missing")),
                               generated_at="fixed")
        self.assertEqual(0, value["employees"]["total"])
        self.assertIn("UNKNOWN_EMPLOYEE", [x["type"] for x in value["anomalies"]["items"]])

    def test_a05_c02_missing_explicit_task_join_is_anomaly(self):
        value = project_office(snapshot(), organization(assignment(task_id=None)),
                               generated_at="fixed")
        self.assertIn("ASSIGNMENT_WITHOUT_TASK",
                      [x["type"] for x in value["anomalies"]["items"]])

    def test_a06_a07_multiple_instances_preserved_without_profile_clone(self):
        value = project_office(
            snapshot(task(1, "RUNNING"), task(2, "RUNNING")),
            organization(assignment("ra_1", task_id=1, runtime_instance_id="ri_1"),
                         assignment("ra_2", task_id=2, runtime_instance_id="ri_2")),
            generated_at="fixed")
        self.assertEqual(1, value["employees"]["total"])
        item = value["employees"]["items"][0]
        self.assertEqual(["ra_1", "ra_2"], item["assignment_ids"])
        self.assertEqual(["ri_1", "ri_2"],
                         [x["runtime_instance_id"] for x in item["active_assignments"]])

    def test_c01_completed_with_active_assignment_is_anomaly(self):
        value = projected("COMPLETED", assigned=True)
        self.assertIn("COMPLETED_TASK_HAS_ACTIVE_ASSIGNMENT",
                      [x["type"] for x in value["anomalies"]["items"]])

    def test_c03_unassigned_runtime_is_anomaly_without_employee(self):
        org = organization()
        org["unassigned_runtime"]["items"] = [{"assignment_id": "ra_x", "task_id": 1}]
        value = project_office(snapshot(task(1, "RUNNING")), org, generated_at="fixed")
        self.assertEqual(0, value["employees"]["total"])
        self.assertIn("UNASSIGNED_RUNTIME", [x["type"] for x in value["anomalies"]["items"]])

    def test_c04_watermark_mismatch_never_yields_consistent_projection(self):
        value = project_office(snapshot(task(1, "READY")),
                               organization(watermark={"session": {"value": 8}}),
                               generated_at="fixed")
        self.assertFalse(value["meta"]["consistent"])
        self.assertIsNone(value["canonical_watermark"])

    def test_c05_partial_input_stays_partial_without_fabrication(self):
        value = project_office(snapshot(task(1, "READY"), partial=True), organization(),
                               generated_at="fixed")
        self.assertTrue(value["meta"]["partial"])

    def test_c06_invalid_department_fails_safe(self):
        value = project_office(snapshot(task(1, "RUNNING")),
                               organization(assignment(), department_id="fiction"),
                               generated_at="fixed")
        self.assertEqual(0, value["employees"]["total"])
        self.assertIn("INVALID_EMPLOYEE_DEPARTMENT",
                      [x["type"] for x in value["anomalies"]["items"]])

    def test_projection_is_pure_and_bounded(self):
        snap = snapshot(task(1, "READY"), task(2, "BLOCKED"))
        org = organization()
        before = copy.deepcopy((snap, org))
        value = project_office(snap, org, limits=OfficeLimits(max_tasks=1),
                               generated_at="fixed")
        self.assertEqual(before, (snap, org))
        self.assertEqual({"total": 2, "returned": 1, "truncated": True},
                         {key: value["tasks"][key]
                          for key in ("total", "returned", "truncated")})

    def test_office_payload_does_not_expose_runtime_secrets(self):
        value = project_office(snapshot(task(1, "RUNNING")),
                               organization(assignment()), generated_at="fixed")
        body = json.dumps(value)
        for forbidden in ("provider_session", "api_key", "raw_command", "pid"):
            self.assertNotIn(forbidden, body.lower())


class FixedBuilder:
    def __init__(self, value):
        self.value = value

    def build(self):
        return copy.deepcopy(self.value)

    def watermark_observation(self):
        return {"watermark": copy.deepcopy(self.value.get("watermark", WATERMARK)),
                "source_health": []}


class OfficeHTTPTests(unittest.TestCase):
    def setUp(self):
        self.snap = snapshot(task(1, "BLOCKED"))
        self.org = organization()
        self.snapshot_builder = FixedBuilder(self.snap)
        self.organization_builder = FixedBuilder(self.org)
        self.office_builder = OfficeBuilder(self.snapshot_builder,
                                            self.organization_builder)
        self.server = serve(builder=self.snapshot_builder,
                            organization_builder=self.organization_builder,
                            office_builder=self.office_builder, port=0,
                            poll_interval=.05, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, method, path):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        connection.request(method, path)
        response = connection.getresponse()
        body = response.read()
        result = response.status, response.headers, body
        connection.close()
        return result

    def test_h01_h02_office_endpoint_is_schema_one(self):
        status, _, body = self.request("GET", "/api/office")
        self.assertEqual(200, status)
        self.assertEqual(1, json.loads(body)["schema_version"])

    def test_h03_mutation_verbs_stay_405(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(405, self.request(method, "/api/office")[0])

    def test_h04_query_cannot_override_scope_or_inputs(self):
        body = json.loads(self.request("GET", "/api/office?goal=999&session=other")[2])
        self.assertEqual(WATERMARK, body["canonical_watermark"])

    def test_h05_errors_are_safe(self):
        self.server.office_builder = FixedBuilder({"bad": object()})
        status, _, body = self.request("GET", "/api/office")
        self.assertEqual(500, status)
        self.assertEqual({"ok": False, "error": "INTERNAL_ERROR",
                          "detail": "monitor unavailable"}, json.loads(body))

    def test_h06_h07_existing_contract_versions_are_unchanged(self):
        self.assertEqual(1, json.loads(self.request("GET", "/api/snapshot")[2])["schema_version"])
        self.assertEqual(1, json.loads(self.request("GET", "/api/organization")[2])["schema_version"])

    def test_h10_no_assignment_means_zero_active_office_employees(self):
        value = json.loads(self.request("GET", "/api/office")[2])
        self.assertEqual(0, value["counts"]["active_employee_count"])


if __name__ == "__main__":
    unittest.main()
