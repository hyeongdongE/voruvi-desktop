"""Explicit, non-discovered loopback smoke against the current canonical data."""
from __future__ import annotations

from http.client import HTTPConnection
import hashlib
from pathlib import Path
import threading
import unittest

from web_control_plane import OfficeBuilder, OrganizationBuilder, SnapshotBuilder, SnapshotScope
from web_control_plane.server import serve


ROOT = Path(__file__).parents[1]
SESSION_ID = "cs_1ee926f7be5b444f88a0bc8ab9e35f35"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ProductionLoopbackSmoke(unittest.TestCase):
    def test_current_data_health_snapshot_sse_and_static_are_read_only(self):
        harness = ROOT / "_workspace" / "harness.db"
        company = ROOT / "_workspace" / "company.db"
        before = (digest(harness), digest(company))
        builder = SnapshotBuilder(ROOT, SnapshotScope(SESSION_ID))
        organization = OrganizationBuilder(builder)
        office = OfficeBuilder(builder, organization)
        expected_version = builder.build()["company"]["session"]["state_version"]
        server = serve(builder=builder, organization_builder=organization,
                       office_builder=office,
                       port=0, poll_interval=.05,
                       heartbeat_interval=.1)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            for path in ("/api/health", "/api/snapshot", "/api/organization", "/api/office",
                         "/api/events?once=1", "/", "/static/office_renderer.js",
                         "/static/vendor/three.module.js", "/static/vendor/three.core.js",
                         "/static/vendor/THREE-LICENSE.txt"):
                conn.request("GET", path)
                response = conn.getresponse(); body = response.read()
                self.assertEqual(200, response.status, path)
                self.assertTrue(body, path)
            conn.close()
            snapshot = builder.build()
            self.assertEqual(1, snapshot["schema_version"])
            self.assertEqual(expected_version,
                             snapshot["company"]["session"]["state_version"])
            self.assertIn((173, "BLOCKED"),
                          [(task["task_id"], task["state"])
                           for task in snapshot["tasks"]["items"]])
            self.assertEqual(0, snapshot["agents"]["active_assignments"]["total"])
            roster = organization.build()
            self.assertEqual(15, roster["counts"]["roster_count"])
            self.assertEqual(0, roster["counts"]["active_assignment_count"])
            projected = office.build()
            self.assertEqual(1, projected["schema_version"])
            self.assertEqual(0, projected["counts"]["active_employee_count"])
            blocked = next(item for item in projected["tasks"]["items"]
                           if item["task_id"] == 173)
            self.assertEqual("BLOCKED_RECOVERY", blocked["zone_id"])
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=5)
        self.assertEqual(before, (digest(harness), digest(company)))


if __name__ == "__main__":
    unittest.main()
