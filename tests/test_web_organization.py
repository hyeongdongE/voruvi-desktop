from __future__ import annotations

import copy
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from tests.test_web_read_model import Fixture, digest
from web_control_plane.organization import (
    DEFAULT_PROFILE_PATH, OrganizationBuilder, OrganizationConfigError,
    ProfileRegistry,
)
from web_control_plane.server import serve


ROOT = Path(__file__).parents[1]
MANIFESTS = ROOT / "registry" / "seed"


class StaticSnapshotBuilder:
    def __init__(self, value):
        self.value = value
        self.sources = {}

    def build(self):
        return copy.deepcopy(self.value)


def active(snapshot, *, assignment_id="as_1", agent_id="backend-implementer",
           task_id=2, provider="codex", enabled=True, confidence="DIRECT"):
    item = {"assignment_id": assignment_id, "agent_id": agent_id,
            "task_id": task_id, "run_ref": "supervisor-run:run_1",
            "role": "WORKER", "provider_provenance": {"provider": provider},
            "started_at": "t1", "source": "supervisor.active_assignment",
            "confidence": confidence, "active": enabled}
    snapshot["agents"]["active_assignments"] = {
        "items": [item], "total": 1, "returned": 1, "truncated": False}
    return snapshot


class OrganizationFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = Fixture(Path(self.temp.name))
        self.snapshot = self.fixture.builder().build()

    def tearDown(self):
        self.temp.cleanup()

    def builder(self, snapshot=None, **kwargs):
        return OrganizationBuilder(StaticSnapshotBuilder(snapshot or self.snapshot),
                                   manifest_directory=MANIFESTS, **kwargs)

    def config_variant(self, mutate):
        value = json.loads(DEFAULT_PROFILE_PATH.read_text(encoding="utf-8"))
        mutate(value)
        path = Path(self.temp.name) / "organization.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path


class ProfileRegistryTests(OrganizationFixture):
    def test_p01_schema_and_complete_production_roster_validate(self):
        data = ProfileRegistry(DEFAULT_PROFILE_PATH, MANIFESTS).load()
        self.assertEqual(1, data["schema_version"])
        self.assertEqual(15, len(data["employees"]))

    def test_p02_p03_employee_id_and_name_are_unique(self):
        for key in ("employee_id", "display_name"):
            path = self.config_variant(lambda value, k=key:
                value["employees"][1].__setitem__(k, value["employees"][0][k]))
            with self.subTest(key=key), self.assertRaisesRegex(
                    OrganizationConfigError, f"duplicate {key}"):
                ProfileRegistry(path, MANIFESTS).load()

    def test_p04_unknown_department_is_rejected(self):
        path = self.config_variant(lambda value:
            value["employees"][0].__setitem__("department_id", "fiction"))
        with self.assertRaisesRegex(OrganizationConfigError, "unknown department"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_p05_every_enabled_employee_maps_to_every_production_manifest(self):
        data = ProfileRegistry(DEFAULT_PROFILE_PATH, MANIFESTS).load()
        self.assertEqual(set(data["manifests"]),
                         {item["agent_manifest_id"] for item in data["employees"]})

    def test_p06_fixture_manifest_is_rejected(self):
        path = self.config_variant(lambda value:
            value["employees"][0].__setitem__("agent_manifest_id", "overreaching-reviewer"))
        with self.assertRaisesRegex(OrganizationConfigError, "fixture manifest"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_p07_unknown_manifest_is_rejected(self):
        path = self.config_variant(lambda value:
            value["employees"][0].__setitem__("agent_manifest_id", "imaginary-agent"))
        with self.assertRaisesRegex(OrganizationConfigError, "unknown production manifest"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_p08_provider_is_not_identity(self):
        def mutate(value):
            value["employees"][0]["provider"] = "codex"
        path = self.config_variant(mutate)
        with self.assertRaisesRegex(OrganizationConfigError, "provider"):
            ProfileRegistry(path, MANIFESTS).load()
        named = self.config_variant(lambda value:
            value["employees"][0].__setitem__("display_name", "Codex Worker"))
        with self.assertRaisesRegex(OrganizationConfigError, "provider"):
            ProfileRegistry(named, MANIFESTS).load()

    def test_p09_reload_has_identical_stable_identity(self):
        registry = ProfileRegistry(DEFAULT_PROFILE_PATH, MANIFESTS)
        first, second = registry.load(), registry.load()
        keys = ("employee_id", "display_name", "department_id", "job_title",
                "agent_manifest_id", "avatar_key")
        self.assertEqual([[item[k] for k in keys] for item in first["employees"]],
                         [[item[k] for k in keys] for item in second["employees"]])
        self.assertEqual(first["revision"], second["revision"])

    def test_p10_invalid_profile_fails_without_fallback(self):
        path = self.config_variant(lambda value:
            value["employees"][0].__setitem__("display_name", ""))
        with self.assertRaisesRegex(OrganizationConfigError, "non-empty"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_p11_p12_load_does_not_write_or_create_manifest(self):
        before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in MANIFESTS.glob("*.json")}
        ProfileRegistry(DEFAULT_PROFILE_PATH, MANIFESTS).load()
        after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in MANIFESTS.glob("*.json")}
        self.assertEqual(before, after)


class DepartmentTests(OrganizationFixture):
    def test_d01_d02_every_employee_has_a_stable_department(self):
        first, second = self.builder().build(), self.builder().build()
        ids = [item["department_id"] for item in first["departments"]["items"]]
        self.assertEqual(["product-analysis", "design", "engineering",
                          "quality-security", "operations-documentation",
                          "human-governance"], ids)
        self.assertEqual(ids, [item["department_id"]
                              for item in second["departments"]["items"]])
        self.assertTrue(all(item["department_id"] in ids
                            for item in first["employees"]["items"]))

    def test_d03_mapping_is_backed_by_manifest_category_or_capability(self):
        data = ProfileRegistry(DEFAULT_PROFILE_PATH, MANIFESTS).load()
        departments = {item["department_id"]: item for item in data["departments"]}
        for employee in data["employees"]:
            manifest = data["manifests"][employee["agent_manifest_id"]]
            department = departments[employee["department_id"]]
            backed = (manifest["category"] in department["mapped_categories"] or
                      bool(set(manifest["capabilities"]) &
                           set(department["mapped_capabilities"])))
            self.assertTrue(backed, employee["employee_id"])

    def test_d04_human_governance_has_zero_ai_employees(self):
        value = self.builder().build()
        human = next(item for item in value["departments"]["items"]
                     if item["department_id"] == "human-governance")
        self.assertTrue(human["human_only"]); self.assertEqual(0, human["employee_count"])

    def test_d05_no_decorative_department_and_d06_unknown_mapping_rejected(self):
        def mutate(value):
            value["departments"].append({
                "department_id": "lounge", "display_name": "Lounge",
                "description": "Decoration", "mapped_categories": [],
                "mapped_capabilities": [], "human_only": False,
                "sort_order": 70, "mapping_rationale": "None"})
            value["employees"][0]["department_id"] = "lounge"
        path = self.config_variant(mutate)
        with self.assertRaisesRegex(OrganizationConfigError, "no audited department mapping"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_d05_empty_nonhuman_decorative_department_is_rejected(self):
        def mutate(value):
            value["departments"].append({
                "department_id": "lounge", "display_name": "Lounge",
                "description": "Decoration", "mapped_categories": [],
                "mapped_capabilities": [], "human_only": False,
                "sort_order": 70, "mapping_rationale": "None"})
        path = self.config_variant(mutate)
        with self.assertRaisesRegex(OrganizationConfigError, "decorative"):
            ProfileRegistry(path, MANIFESTS).load()

    def test_d07_department_config_is_deterministic(self):
        first, second = self.builder().build(), self.builder().build()
        for value in (first, second): value["meta"].pop("generated_at")
        self.assertEqual(first, second)


class RuntimeAssignmentTests(OrganizationFixture):
    def test_a01_explicit_agent_identifier_joins_employee(self):
        value = self.builder(active(copy.deepcopy(self.snapshot))).build()
        item = value["active_assignments"]["items"][0]
        self.assertEqual("emp_backend_implementer", item["employee_id"])
        self.assertEqual("BLOCKED", item["canonical_task_state"])
        self.assertEqual("JOINED", item["runtime_confidence"])

    def test_a02_a03_a04_no_assignment_is_not_invented(self):
        value = self.builder().build()
        self.assertEqual(15, value["counts"]["roster_count"])
        self.assertEqual(0, value["counts"]["active_assignment_count"])
        self.assertTrue(all(item["assignment_status"] == "NO_ACTIVE_ASSIGNMENT"
                            for item in value["employees"]["items"]))

    def test_a05_role_string_without_agent_id_does_not_join(self):
        snap = active(copy.deepcopy(self.snapshot), agent_id=None)
        value = self.builder(snap).build()
        self.assertEqual(0, value["counts"]["active_assignment_count"])
        self.assertEqual(1, value["counts"]["unassigned_runtime_count"])

    def test_a06_unknown_identifier_remains_unassigned_unknown(self):
        value = self.builder(active(copy.deepcopy(self.snapshot),
                                    agent_id="unknown-agent")).build()
        item = value["unassigned_runtime"]["items"][0]
        self.assertIsNone(item["employee_id"])
        self.assertEqual("UNKNOWN", item["join_confidence"])

    def test_a07_completed_or_inactive_history_is_not_active(self):
        value = self.builder(active(copy.deepcopy(self.snapshot), enabled=False)).build()
        self.assertEqual(0, value["counts"]["active_assignment_count"])

    def test_a08_a09_canonical_task_state_is_preserved_without_activity_inference(self):
        value = self.builder(active(copy.deepcopy(self.snapshot))).build()
        body = json.dumps(value)
        self.assertEqual("BLOCKED", value["active_assignments"]["items"][0]["canonical_task_state"])
        self.assertNotIn("IMPLEMENTING", body)

    def test_a10_provider_change_does_not_change_identity(self):
        codex = self.builder(active(copy.deepcopy(self.snapshot), provider="codex")).build()
        claude = self.builder(active(copy.deepcopy(self.snapshot), provider="claude")).build()
        keys = ("employee_id", "display_name", "department_id", "avatar_key")
        one, two = codex["employees"]["items"], claude["employees"]["items"]
        self.assertEqual([[item[k] for k in keys] for item in one],
                         [[item[k] for k in keys] for item in two])
        self.assertNotEqual(codex["active_assignments"]["items"][0]["provider_provenance"],
                            claude["active_assignments"]["items"][0]["provider_provenance"])

    def test_a11_assignment_id_cannot_duplicate(self):
        snap = active(copy.deepcopy(self.snapshot))
        snap["agents"]["active_assignments"]["items"].append(
            copy.deepcopy(snap["agents"]["active_assignments"]["items"][0]))
        with self.assertRaisesRegex(OrganizationConfigError, "duplicate active assignment"):
            self.builder(snap).build()

    def test_a12_active_count_is_joined_assignments_only(self):
        snap = active(copy.deepcopy(self.snapshot))
        snap["agents"]["active_assignments"]["items"].append({
            "assignment_id": "as_2", "agent_id": "unknown", "active": True,
            "role": "WORKER", "source": "fixture", "confidence": "DIRECT"})
        value = self.builder(snap).build()
        self.assertEqual(1, value["counts"]["active_assignment_count"])
        self.assertEqual(1, value["counts"]["unassigned_runtime_count"])


class ContractAndHTTPTests(OrganizationFixture):
    def test_c01_c02_snapshot_v1_is_unchanged_and_organization_has_own_v1(self):
        snapshot = self.fixture.builder().build()
        organization = self.builder(snapshot).build()
        self.assertEqual(1, snapshot["schema_version"])
        self.assertNotIn("organization", snapshot)
        self.assertEqual(1, organization["schema_version"])

    def test_c03_c04_collections_are_bounded_with_metadata(self):
        value = self.builder(max_employees=3).build()
        self.assertEqual({"total": 15, "returned": 3, "truncated": True},
                         {key: value["employees"][key]
                          for key in ("total", "returned", "truncated")})

    def test_c05_c06_sources_distinguish_profile_and_runtime(self):
        value = self.builder(active(copy.deepcopy(self.snapshot))).build()
        employee = value["employees"]["items"][0]
        assignment = value["active_assignments"]["items"][0]
        self.assertEqual("presentation_registry", employee["profile_source"])
        self.assertEqual("registry.seed", employee["manifest_source"])
        self.assertEqual("supervisor.active_assignment", assignment["runtime_source"])

    def test_c07_http_organization_and_security_are_read_only(self):
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        organization = self.builder()
        server = serve(builder=self.fixture.builder(), organization_builder=organization,
                       port=0, poll_interval=.05)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/api/organization?session=attacker")
            response = conn.getresponse(); body = json.loads(response.read())
            self.assertEqual(200, response.status); self.assertEqual(15, body["counts"]["roster_count"])
            self.assertEqual("DENY", response.headers["X-Frame-Options"])
            conn.request("POST", "/api/organization", body=b"{}")
            denied = conn.getresponse(); denied.read(); self.assertEqual(405, denied.status)
            conn.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))

    def test_c08_unknown_organization_schema_fails_clearly(self):
        path = self.config_variant(lambda value: value.__setitem__("schema_version", 2))
        with self.assertRaisesRegex(OrganizationConfigError, "unsupported"):
            self.builder(profile_path=path).build()

    def test_security_invalid_registry_returns_safe_error_without_path(self):
        invalid = OrganizationBuilder(StaticSnapshotBuilder(self.snapshot),
                                      profile_path=Path(self.temp.name) / "secret" / "missing.json",
                                      manifest_directory=MANIFESTS)
        server = serve(builder=self.fixture.builder(), organization_builder=invalid,
                       port=0, poll_interval=.05)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/api/organization")
            response = conn.getresponse(); body = response.read().decode()
            self.assertEqual(500, response.status)
            self.assertNotIn(str(self.temp.name), body)
            self.assertNotIn("Traceback", body)
            conn.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)

    def test_b11_b12_focus_and_reduced_motion_survive_lazy_renderer_addition(self):
        css = (ROOT / "web_control_plane" / "static" / "styles.css").read_text()
        html = (ROOT / "web_control_plane" / "static" / "index.html").read_text()
        script = (ROOT / "web_control_plane" / "static" / "app.js").read_text()
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertNotIn("three.module.js", html)
        self.assertIn("loadOffice2DRendererScript", script)
        self.assertNotIn("loadOfficeRendererScript", script)
        self.assertNotIn("animation state", html + script)


if __name__ == "__main__":
    unittest.main()
