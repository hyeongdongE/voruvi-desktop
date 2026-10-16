from __future__ import annotations

import copy
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest

from company import db as company_db
from company_session.store import SCHEMA as SESSION_SCHEMA
from harness import db as harness_db
from knowledge.ledger import SCHEMA as KNOWLEDGE_SCHEMA

from web_control_plane import SnapshotBuilder, SnapshotLimits, SnapshotScope
from web_control_plane.read_only import SourceReadError
from web_control_plane.server import serve
from web_control_plane.snapshot import serialized_size_report


SID = "cs_fixture"


class Fixture:
    def __init__(self, root: Path):
        self.root = root
        (root / "_workspace").mkdir()
        (root / "registry" / "seed").mkdir(parents=True)
        self.harness = root / "_workspace" / "harness.db"
        self.company = root / "_workspace" / "company.db"
        self.runs = root / "runs"
        self.runs.mkdir()
        with sqlite3.connect(self.harness) as conn:
            conn.executescript(harness_db.SCHEMA)
            conn.executescript(SESSION_SCHEMA)
            conn.executescript(KNOWLEDGE_SCHEMA)
            conn.execute("INSERT INTO goals VALUES(1,'Goal','active','t0','t0')")
            conn.execute(
                "INSERT INTO tasks VALUES(1,1,?,1,'COMPLETED',1,3,'[]','{}',NULL,'t0','t1')",
                ("short task",))
            conn.execute(
                "INSERT INTO tasks VALUES(2,1,?,2,'BLOCKED',3,3,'[]','{}','needs human','t0','t2')",
                ("x" * 1000,))
            conn.execute(
                "INSERT INTO transitions VALUES(1,2,'RUNNING','BLOCKED','human','reason','t2')")
            conn.execute(
                "INSERT INTO runs VALUES(1,1,1,'test','pass','tests','ok','fp','head','t1')")
            conn.execute(
                "INSERT INTO company_sessions VALUES(?,?,?,?,?,?,?)",
                (SID, None, "session goal", "ACTIVE", 7, "t0", "t2"))
            conn.execute(
                "INSERT INTO company_session_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("event_1", SID, "t1", "human", None, "SESSION_CREATED",
                 "session", SID, "created", 1, "{}"))
            conn.execute(
                "INSERT INTO company_artifacts VALUES(?,?,?,?,?,?,?,?)",
                ("artifact_1", SID, 2, "private/path.md", "a" * 64,
                 "audit", "codex", "t1"))
            conn.execute(
                "INSERT INTO company_evidence_provenance VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("ev_1", SID, 2, "run_1", "codex", "model", "codex",
                 "artifact_1", "a" * 64, "head", "t1", "validator", "VERIFIED"))
            conn.execute(
                "INSERT INTO company_provider_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                ("provider_1", SID, "claude", None, "model", "TIMEOUT",
                 "t1", "t2", "timeout", "{}",))
            conn.execute(
                "INSERT INTO company_checkpoints VALUES(?,?,?,?,?,?,?,?)",
                ("cp_1", SID, "codex", "fixture", "{}", "{}", 6, "t1"))
            conn.execute(
                "INSERT INTO company_provider_verification VALUES(?,?,?,?,?,?)",
                (SID, "boundary", "codex", "VERIFIED", '["ev_1"]', "t2"))
            conn.execute(
                "INSERT INTO knowledge_notes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("note-1", "note.md", "decision", "canonical", "Title", "Summary",
                 1, "b" * 64, 1, "t0", "t1"))
            conn.execute(
                "INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("kr_1", "note-1", 1, 0, "", "b" * 64, "create", "human", None,
                 "{}", SID, None, None, None, "[]", "created", "t1"))
        with sqlite3.connect(self.company) as conn:
            conn.executescript(company_db.SCHEMA)
            conn.execute(
                "INSERT INTO projects(id, name, state, created_at, updated_at) "
                "VALUES(1,'Product','VALIDATION','t0','t2')")
            conn.execute(
                "INSERT INTO gate_results"
                "(id, project_id, from_state, to_state, ok, reasons, created_at) "
                "VALUES(1,1,'DISCOVERY','VALIDATION',0,'[\"missing\"]','t2')")
        manifest = {
            "agent_id": "backend-implementer", "capabilities": ["backend.implement"],
            "category": "implementation", "name": "Backend", "description": "",
            "version": "1", "permissions": [],
        }
        (root / "registry" / "seed" / "backend-implementer.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        fixture = dict(manifest, agent_id="overreaching-reviewer")
        (root / "registry" / "seed" / "overreaching-reviewer.json").write_text(
            json.dumps(fixture), encoding="utf-8")

    def builder(self, limits=None, sources=None):
        return SnapshotBuilder(
            self.root, SnapshotScope(SID), limits=limits,
            harness_database=self.harness, company_database=self.company,
            registry_directory=self.root / "registry" / "seed",
            supervisor_runs_directory=self.runs, sources=sources)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class WebReadModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = Fixture(Path(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def snapshot(self, **kwargs):
        return self.fixture.builder(**kwargs).build()

    def test_r01_snapshot_build_is_read_only(self):
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        self.snapshot()
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))

    def test_r02_new_path_has_no_parallel_plane_import_or_query(self):
        root = Path(__file__).parents[1] / "web_control_plane"
        text = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
        self.assertNotIn("ControlPlaneStore", text)
        self.assertNotIn("company_control_", text)

    def test_r03_harness_task_parity(self):
        snap = self.snapshot()
        self.assertEqual([(1, "COMPLETED"), (2, "BLOCKED")],
                         [(t["task_id"], t["state"]) for t in snap["tasks"]["items"]])

    def test_r04_blocked_task_survives_null_session_goal(self):
        snap = self.snapshot()
        blocked = next(t for t in snap["tasks"]["items"] if t["task_id"] == 2)
        self.assertEqual("BLOCKED", blocked["state"])
        self.assertEqual("UNKNOWN", snap["scope"]["session_harness_join_confidence"])

    def test_r05_company_project_parity(self):
        snap = self.snapshot()
        self.assertEqual((1, "VALIDATION"),
                         (snap["company"]["selected_project"]["id"],
                          snap["company"]["selected_project"]["state"]))

    def test_si_project_work_has_explicit_web_join(self):
        with sqlite3.connect(self.fixture.company) as conn:
            conn.execute(
                "INSERT INTO project_requests"
                "(project_id,request_id,original_request,request_sha256,"
                "contract_json,created_at) VALUES(?,?,?,?,?,?)",
                (1, "pwr_fixture", "Build a task app", "a" * 64,
                 json.dumps({"original_request": "Build a task app"}), "t0"),
            )
            conn.execute("INSERT INTO project_goals VALUES(1,1,'t0')")
            conn.execute(
                "INSERT INTO project_work_requests VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                ("awr_fixture", 1, 1, 1, None, None, "frontend.implement",
                 "IMPLEMENTATION", "[]", "[]", 1, "t0"),
            )
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        snap = self.snapshot()
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))
        self.assertEqual(snap["company"]["delivery_spine"]["request_id"],
                         "pwr_fixture")
        task = next(item for item in snap["tasks"]["items"]
                    if item["task_id"] == 1)
        self.assertEqual(task["project_id"], 1)
        self.assertEqual(task["required_capability"], "frontend.implement")

    def test_r06_shared_session_version_parity(self):
        snap = self.snapshot()
        self.assertEqual(7, snap["company"]["session"]["state_version"])
        self.assertEqual(7, snap["watermark"]["session"]["value"])

    def test_r07_checkpoint_and_evidence_reference_parity(self):
        snap = self.snapshot()
        self.assertEqual("cp_1", snap["latest_checkpoint"]["checkpoint_id"])
        self.assertEqual("ev_1", snap["evidence_refs"]["items"][0]["evidence_id"])
        self.assertNotIn("private/path.md", json.dumps(snap))

    def test_r08_source_and_confidence_are_disclosed(self):
        task = self.snapshot()["tasks"]["items"][0]
        self.assertEqual(("harness.task", "DIRECT"),
                         (task["state_source"], task["state_confidence"]))

    def test_r09_unknown_join_stays_unknown(self):
        task = self.snapshot()["tasks"]["items"][0]
        self.assertIsNone(task["session_join"])
        self.assertEqual("UNKNOWN", task["presentation_activity_confidence"])

    def test_r10_provider_failure_does_not_become_task_failure(self):
        snap = self.snapshot()
        self.assertEqual("COMPLETED", snap["tasks"]["items"][0]["state"])
        self.assertIn("PROVIDER_CONDITION", [x["type"] for x in snap["attention"]["items"]])

    def test_r11_task_event_instruction_and_evidence_bounds(self):
        limits = SnapshotLimits(max_tasks=1, max_recent_events=1,
                                max_evidence_refs_per_task=1, max_instruction_chars=10)
        snap = self.snapshot(limits=limits)
        self.assertEqual(1, snap["tasks"]["returned"])
        self.assertLessEqual(len(snap["tasks"]["items"][0]["instruction_preview"]), 10)
        self.assertLessEqual(snap["recent_events"]["session"]["returned"], 1)

    def test_r12_truncation_metadata_is_explicit_and_consistent(self):
        snap = self.snapshot(limits=SnapshotLimits(max_tasks=1))
        self.assertEqual({"total": 2, "returned": 1, "truncated": True},
                         {k: snap["tasks"][k] for k in ("total", "returned", "truncated")})

    def test_r13_watermark_uses_native_source_cursors(self):
        watermark = self.snapshot()["watermark"]
        self.assertEqual("state_version", watermark["session"]["kind"])
        self.assertEqual(1, watermark["harness"]["value"]["transition_id"])
        self.assertEqual(1, watermark["company"]["value"]["gate_result_id"])

    def test_r14_source_change_marks_snapshot_inconsistent(self):
        class Changing:
            def __init__(self): self.n = 0
            def watermark(self):
                self.n += 1
                return {"kind": "native", "value": self.n}
            def read(self, limits): return {}
        snap = self.fixture.builder(sources={"harness": Changing()}).build()
        self.assertFalse(snap["meta"]["consistent"])
        self.assertEqual(["harness"], snap["meta"]["changed_sources"])

    def test_r15_partial_source_failure_preserves_other_data(self):
        sources = self.fixture.builder().sources
        class Broken:
            def watermark(self): raise SourceReadError("knowledge", "/secret/db")
            def read(self, limits): raise SourceReadError("knowledge", "/secret/db")
        sources["knowledge"] = Broken()
        snap = self.fixture.builder(sources=sources).build()
        self.assertTrue(snap["meta"]["partial"])
        self.assertEqual(2, snap["tasks"]["total"])
        self.assertNotIn("/secret/db", json.dumps(snap))

    def test_r16_catalog_does_not_create_active_agents(self):
        snap = self.snapshot()
        self.assertEqual([], snap["agents"]["active_assignments"]["items"])
        ids = [a["agent_id"] for a in snap["agents"]["catalog"]["items"]]
        self.assertEqual(["backend-implementer"], ids)

    def test_r17_secrets_and_raw_tracebacks_are_not_exposed(self):
        with sqlite3.connect(self.fixture.harness) as conn:
            conn.execute("UPDATE company_session_events SET summary='api_key=super-secret-value'")
        body = json.dumps(self.snapshot())
        self.assertNotIn("super-secret-value", body)
        self.assertNotIn("Traceback", body)

    def test_r18_ordering_is_deterministic(self):
        one, two = self.snapshot(), self.snapshot()
        for value in (one, two):
            value["meta"].pop("generated_at")
            value["meta"].pop("build_ms")
        self.assertEqual(one, two)

    def test_r19_get_snapshot_has_no_mutation_and_mutation_verbs_are_closed(self):
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        server = serve(builder=self.fixture.builder(), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/api/snapshot?session_id=attacker")
            response = conn.getresponse()
            payload = json.loads(response.read())
            self.assertEqual(200, response.status)
            self.assertEqual(SID, payload["scope"]["company_session_id"])
            conn.request("POST", "/api/snapshot", body=b"{}")
            denied = conn.getresponse()
            denied.read()
            self.assertEqual(405, denied.status)
            conn.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))

    def test_r20_monitor_startup_has_no_ddl_or_state_mutation(self):
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        server = serve(builder=self.fixture.builder(), port=0)
        server.server_close()
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))

    def test_payload_measurement_is_bounded_and_reports_largest_section(self):
        report = serialized_size_report(self.snapshot())
        self.assertGreater(report["total_bytes"], 0)
        self.assertIn(report["largest_section"], report["section_bytes"])

    def test_provider_provenance_is_evidence_join_not_task_identity(self):
        task = next(t for t in self.snapshot()["tasks"]["items"] if t["task_id"] == 2)
        self.assertEqual("JOINED", task["provider_provenance"][0]["confidence"])
        self.assertNotIn("provider", task)

    def test_security_headers_and_no_config_token_route(self):
        server = serve(builder=self.fixture.builder(), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/api/config")
            response = conn.getresponse(); response.read()
            self.assertEqual(404, response.status)
            self.assertEqual("DENY", response.getheader("X-Frame-Options"))
            self.assertEqual("no-store", response.getheader("Cache-Control"))
            csp = response.getheader("Content-Security-Policy")
            self.assertIn("object-src 'none'", csp)
            self.assertIn("base-uri 'none'", csp)
            self.assertIn("form-action 'self'", csp)
            self.assertEqual("camera=(), microphone=(), geolocation=()",
                             response.getheader("Permissions-Policy"))
            conn.close()
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
