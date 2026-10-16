from __future__ import annotations

import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest

from web_control_plane.server import (
    InvalidationMonitor, MAX_SSE_EVENT_BYTES, _json_bytes, serve,
)
from tests.test_web_read_model import Fixture, SID, digest


class SequenceBuilder:
    def __init__(self, observations, snapshot=None):
        self.observations = list(observations)
        self.index = 0
        self.snapshot = snapshot or {"schema_version": 1}

    def watermark_observation(self):
        value = self.observations[min(self.index, len(self.observations) - 1)]
        self.index += 1
        return value

    def build(self):
        return self.snapshot


def observation(**values):
    return {"watermark": values,
            "source_health": [{"source": key, "ok": value is not None,
                               "error_summary": None if value is not None else "unavailable"}
                              for key, value in sorted(values.items())]}


class InvalidationContractTests(unittest.TestCase):
    def test_s05_watermark_change_produces_invalidation(self):
        monitor = InvalidationMonitor(SequenceBuilder([
            observation(harness={"value": 1}), observation(harness={"value": 2})]))
        monitor._observation = monitor.builder.watermark_observation()
        event = monitor.observe_once()
        self.assertEqual("snapshot_invalidated", event["type"])
        self.assertEqual(["harness"], event["changed_sources"])

    def test_s06_unchanged_watermark_has_no_false_invalidation(self):
        same = observation(harness={"value": 1})
        monitor = InvalidationMonitor(SequenceBuilder([same, same]))
        monitor._observation = monitor.builder.watermark_observation()
        self.assertIsNone(monitor.observe_once())
        self.assertEqual(0, monitor.generation)

    def test_s07_changed_sources_are_exact_and_sorted(self):
        monitor = InvalidationMonitor(SequenceBuilder([
            observation(session=1, harness=1, knowledge=1),
            observation(session=2, harness=1, knowledge=None)]))
        monitor._observation = monitor.builder.watermark_observation()
        self.assertEqual(["knowledge", "session"], monitor.observe_once()["changed_sources"])

    def test_s08_sse_payload_is_bounded_and_contains_no_snapshot_body(self):
        before = observation(**{f"source{i}": 1 for i in range(40)})
        after = observation(**{f"source{i}": 2 for i in range(40)})
        monitor = InvalidationMonitor(SequenceBuilder([before, after]))
        monitor._observation = monitor.builder.watermark_observation()
        payload = _json_bytes(monitor.observe_once())
        self.assertLessEqual(len(payload), MAX_SSE_EVENT_BYTES)
        self.assertNotIn(b"tasks", payload)
        self.assertNotIn(b"projects", payload)

    def test_source_health_change_also_invalidates(self):
        before = observation(knowledge=1)
        after = {"watermark": {"knowledge": 1},
                 "source_health": [{"source": "knowledge", "ok": False,
                                    "error_summary": "unavailable"}]}
        monitor = InvalidationMonitor(SequenceBuilder([before, after]))
        monitor._observation = monitor.builder.watermark_observation()
        self.assertEqual(["knowledge"], monitor.observe_once()["changed_sources"])


class LiveMonitorHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = Fixture(Path(self.temp.name))
        self.builder = self.fixture.builder()
        self.server = serve(builder=self.builder, port=0, poll_interval=.03,
                            heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
        self.temp.cleanup()

    def request(self, method, path, body=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body=body)
        response = conn.getresponse(); data = response.read(); headers = response.headers
        status = response.status; conn.close()
        return status, headers, data

    def test_s01_s02_snapshot_and_health(self):
        status, _, body = self.request("GET", "/api/snapshot")
        self.assertEqual(200, status); self.assertEqual(1, json.loads(body)["schema_version"])
        status, _, body = self.request("GET", "/api/health")
        self.assertEqual(200, status); self.assertEqual("snapshot-invalidation",
                                                       json.loads(body)["realtime"])

    def test_s03_s04_sse_is_event_stream_with_minimal_connected_signal(self):
        status, headers, body = self.request("GET", "/api/events?once=1")
        self.assertEqual(200, status)
        self.assertTrue(headers["Content-Type"].startswith("text/event-stream"))
        text = body.decode(); self.assertIn("event: connected", text)
        self.assertIn('"resync_required":true', text); self.assertNotIn("\nid:", text)

    def test_s05_http_stream_observes_real_fixture_source_change(self):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request("GET", "/api/events")
        response = conn.getresponse()
        connected = b"".join(response.fp.readline() for _ in range(3))
        self.assertIn(b"event: connected", connected)
        with sqlite3.connect(self.fixture.harness) as db:
            db.execute("UPDATE goals SET updated_at='t3' WHERE id=1")
            db.execute("INSERT INTO transitions VALUES(2,2,'BLOCKED','BLOCKED','human','observe','t3')")
        lines = []
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            line = response.fp.readline()
            lines.append(line)
            if line == b"\n" and b"snapshot_invalidated" in b"".join(lines):
                break
        payload = b"".join(lines)
        self.assertIn(b"event: snapshot_invalidated", payload)
        self.assertIn(b'"changed_sources":["harness"]', payload)
        conn.close()

    def test_s09_mutation_verbs_remain_405(self):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                self.assertEqual(405, self.request(method, "/api/snapshot", b"{}")[0])

    def test_s10_query_cannot_change_scope(self):
        body = self.request("GET", "/api/snapshot?session_id=other&goal=999&project=999")[2]
        self.assertEqual(SID, json.loads(body)["scope"]["company_session_id"])

    def test_s11_s12_startup_snapshot_and_sse_observation_are_read_only(self):
        before = (digest(self.fixture.harness), digest(self.fixture.company))
        self.request("GET", "/api/snapshot")
        self.request("GET", "/api/events?once=1")
        self.server.invalidation.observe_once()
        self.assertEqual(before, (digest(self.fixture.harness), digest(self.fixture.company)))

    def test_s13_s14_canonical_parity_and_no_fake_state(self):
        snap = json.loads(self.request("GET", "/api/snapshot")[2])
        self.assertEqual([(1, "COMPLETED"), (2, "BLOCKED")],
                         [(x["task_id"], x["state"]) for x in snap["tasks"]["items"]])
        self.assertEqual(0, snap["agents"]["active_assignments"]["total"])
        self.assertNotIn("IMPLEMENTING", json.dumps(snap))

    def test_s15_sse_has_security_headers_and_no_sensitive_values(self):
        _, headers, body = self.request("GET", "/api/events?once=1")
        self.assertEqual("DENY", headers["X-Frame-Options"])
        self.assertEqual("no-store", headers["Cache-Control"])
        text = body.decode()
        self.assertNotIn(str(self.fixture.root), text)
        self.assertNotIn("provider_session_ref", text)

    def test_static_shell_loads_lazy_office_renderer_without_command_or_eager_canvas(self):
        status, _, body = self.request("GET", "/")
        self.assertEqual(200, status); text = body.decode()
        self.assertIn("AI Company", text); self.assertIn("connection-status", text)
        self.assertNotIn("Company Command", text); self.assertIn("오피스 투영", text)
        self.assertIn('data-shell-panel="office"', text)
        self.assertIn('id="office-renderer-panel"', text)
        self.assertIn('id="office-detail-drawer"', text)
        self.assertIn('id="office-detail-close"', text)
        self.assertIn("이 상세 화면 자체는 배정이나 상태를 변경하지 않습니다", text)
        self.assertNotIn("Open visual office", text)
        self.assertNotIn("<canvas", text); self.assertNotIn("three.module.js", text)
        self.assertEqual(200, self.request("GET", "/static/app.js")[0])
        self.assertEqual(200, self.request("GET", "/static/office_2d_renderer.js")[0])
        for module in ("localization", "visual_theme", "asset_registry", "layout_config",
                       "flat_layout_config", "scene_model", "animation_planner",
                       "renderer_contract", "interaction_adapter", "shape_registry",
                       "flat_renderer"):
            self.assertEqual(200, self.request("GET", f"/static/office-2d/{module}.js")[0])
        for removed in ("office_renderer.js", "office_2_5d_review.html",
                        "vendor/three.module.js", "office-2_5d/canvas_renderer.js",
                        "assets/humans/rowan-realistic-v1.glb"):
            self.assertEqual(404, self.request("GET", f"/static/{removed}")[0])
        for illustration in ("engineering-background-v1.png",
                             "rowan-seated-idle-v1.png",
                             "dae-seated-work-v1.png",
                             "iris-seated-idle-v1.png",
                             "rowan-standing-idle-v1.png",
                             "rowan-walk-a-v1.png",
                             "rowan-walk-b-v1.png",
                             "rowan-seated-work-v1.png",
                             "dae-seated-idle-v1.png",
                             "task-folder-v1.png"):
            status, headers, asset = self.request(
                "GET", f"/static/assets/office-2d/{illustration}")
            self.assertEqual(200, status)
            self.assertEqual("image/png", headers["Content-Type"])
            self.assertTrue(asset.startswith(b"\x89PNG\r\n\x1a\n"))
        for illustration in ("engineering-background-v1.webp",
                             "engineering-actors-atlas-v1.webp"):
            status, headers, asset = self.request(
                "GET", f"/static/assets/office-2d/{illustration}")
            self.assertEqual(200, status)
            self.assertEqual("image/webp", headers["Content-Type"])
            self.assertTrue(asset.startswith(b"RIFF"))
        self.assertEqual(404, self.request("GET", "/static/assets/humans/missing.glb")[0])
        self.assertEqual(404, self.request("GET", "/static/assets/materials/missing.jpg")[0])
        self.assertEqual(404, self.request("GET", "/static/../server.py")[0])

    def test_short_reconnect_soak_does_not_leave_request_threads(self):
        baseline = len(threading.enumerate())
        for _ in range(12):
            self.request("GET", "/api/events?once=1")
        time.sleep(.1)
        self.assertLessEqual(len(threading.enumerate()), baseline + 2)


if __name__ == "__main__":
    unittest.main()
