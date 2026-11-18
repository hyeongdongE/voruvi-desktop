from __future__ import annotations

from datetime import datetime, timedelta
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import sqlite3
import struct
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from tests.test_web_read_model import Fixture, SID
from web_control_plane.operator_auth import (
    AuthenticationError, AuthorizationError, IdempotencyConflict, OperatorAuthStore,
    PrincipalRegistry,
)
from web_control_plane.server import serve
from web_control_plane.sanctioned_commands import (
    CompanyApprovalAdapter, TaskCreateAdapter, TaskUnblockAdapter,
    WEB_READ_ONLY_PROFILE, WEB_WORK_TEST_COMMAND, WEB_WORK_VALIDATION_PROFILE,
)
from web_control_plane.snapshot import SnapshotBuilder, SnapshotScope
from web_control_plane.task_detail import TaskDetailBuilder


def auth_witness_fixture(root: Path, sid: str, registry: Path):
    """Test-owned canonical ledger and configured registry, never production state."""
    from company_session.store import SCHEMA
    if not (root / ".git").exists():
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "-c", "user.name=fixture",
                        "-c", "user.email=fixture@example.invalid", "commit", "--allow-empty",
                        "-qm", "auth fixture"], check=True)
    (root / "_workspace").mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / "_workspace/harness.db")) as conn, conn:
        conn.executescript(SCHEMA)
        conn.execute("INSERT OR IGNORE INTO company_sessions VALUES(?,?,?,?,?,?,?)",
                     (sid, None, "auth test", "ACTIVE", 1, "t0", "t0"))
    destination = root / "web_control_plane/human_principals.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination != registry:
        destination.write_bytes(registry.read_bytes())


def fixture_tailnet_session(store, *, company_session_id=SID):
    # Only tests may substitute the kernel authenticated peer. Production
    # issuance derives credentials from a live AF_UNIX socket, not this dict.
    with patch("web_control_plane.operator_auth.verified_tailscale_peer", return_value={
            "peer_pid": 1, "peer_uid": 0, "peer_process": "tailscaled"}):
        return store.issue_tailscale_adoption_session(login="founder@example.com",
            expected_login="founder@example.com", company_session_id=company_session_id)


class AuthFixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.registry_path = root / "principals.json"
        self.registry_path.write_text(json.dumps({
            "schema_version": 1,
            "company_id": "company-test",
            "principals": [{
                "principal_id": "human_founder",
                "display_name": "Founder",
                "tailscale_login": "founder@example.com",
                "enabled": True,
                "allowed_scopes": ["auth.read", "company.project.approve",
                                   "company.project.reject", "harness.task.unblock",
                                   "harness.task.create", "trust_root.adopt"],
            }],
        }), encoding="utf-8")
        self.path = root / "operator-auth.db"
        self.store = OperatorAuthStore(
            self.path, principals=PrincipalRegistry(self.registry_path), canonical_root=root)

    def bootstrap(self) -> None:
        self.store.bootstrap()
        auth_witness_fixture(self.store.company_root, SID, self.registry_path)

    def issue(self, **overrides) -> dict:
        values = dict(principal_id="human_founder", company_session_id=SID,
                      scopes=["auth.read"], project_ids=[9], task_ids=[173])
        values.update(overrides)
        return self.store.issue_exchange(**values)


class OperatorAuthStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = AuthFixture(Path(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def test_bootstrap_is_explicit_and_store_permissions_are_private(self):
        with self.assertRaisesRegex(Exception, "not bootstrapped"):
            self.fixture.issue()
        self.assertFalse(self.fixture.path.exists())
        self.fixture.bootstrap()
        self.assertEqual(0, self.fixture.path.stat().st_mode & 0o077)

    def test_only_preprovisioned_enabled_principal_can_receive_grant(self):
        self.fixture.bootstrap()
        with self.assertRaises(AuthorizationError):
            self.fixture.issue(principal_id="client_supplied_actor")
        with self.assertRaises(AuthorizationError):
            self.fixture.issue(scopes=["company.project.request_rework"])

    def test_issue_stores_hashes_only_and_exchange_is_one_time(self):
        self.fixture.bootstrap()
        issued = self.fixture.issue()
        token, session = self.fixture.store.exchange(issued["exchange_code"])
        self.assertEqual("human_founder", session.principal.principal_id)
        self.assertEqual(SID, session.company_session_id)
        self.assertTrue(token.startswith(session.session_id + "."))
        raw = self.fixture.path.read_bytes()
        self.assertNotIn(issued["exchange_code"].encode(), raw)
        self.assertNotIn(token.encode(), raw)
        self.assertNotIn(session.csrf_token.encode(), raw)
        with self.assertRaises(AuthenticationError):
            self.fixture.store.exchange(issued["exchange_code"])

    def test_tailnet_adoption_session_is_exact_login_and_single_scope(self):
        self.fixture.bootstrap()
        with self.assertRaises(AuthenticationError):
            self.fixture.store.issue_tailscale_adoption_session(
                login="other@example.com", expected_login="founder@example.com",
                company_session_id=SID)
        token, session = fixture_tailnet_session(self.fixture.store)
        self.assertEqual({"trust_root.adopt"}, set(session.scopes))
        self.assertEqual("human_founder", self.fixture.store.authenticate(token).principal.principal_id)
        self.fixture.store.authorize(session, scope="trust_root.adopt",
                                     company_session_id=SID)
        with self.assertRaises(AuthorizationError):
            self.fixture.store.authorize(session, scope="company.project.approve",
                                         company_session_id=SID)

    def test_correct_login_without_kernel_transport_is_not_authentication(self):
        self.fixture.bootstrap()
        for transport in (None, {"peer_pid": 1, "peer_uid": 1000, "peer_process": "tailscaled"},
                          {"peer_pid": 1, "peer_uid": 0, "peer_process": "python"}):
            with self.assertRaises(AuthenticationError):
                self.fixture.store.issue_tailscale_adoption_session(
                    login="founder@example.com", expected_login="founder@example.com",
                    company_session_id=SID, transport=transport)

    def test_server_login_override_cannot_change_founder_mapping(self):
        self.fixture.bootstrap()
        with patch("web_control_plane.operator_auth.verified_tailscale_peer", return_value={
                "peer_pid": 1, "peer_uid": 0, "peer_process": "tailscaled"}), self.assertRaises(AuthenticationError):
            self.fixture.store.issue_tailscale_adoption_session(
                login="other@example.com", expected_login="other@example.com",
                company_session_id=SID,
                transport={"peer_pid": 1, "peer_uid": 0, "peer_process": "tailscaled"})

    def test_consumed_grant_cannot_be_replayed_by_resetting_auth_db(self):
        self.fixture.bootstrap()
        issued = self.fixture.issue(scopes=["trust_root.adopt"])
        self.fixture.store.exchange(issued["exchange_code"])
        with sqlite3.connect(self.fixture.path) as conn:
            conn.execute("UPDATE exchange_grants SET used_at=NULL WHERE grant_id=?", (issued["grant_id"],))
        with self.assertRaises(AuthenticationError):
            self.fixture.store.exchange(issued["exchange_code"])

    def test_revoked_trust_session_cannot_be_resurrected_by_auth_db_edit(self):
        self.fixture.bootstrap()
        token, session = self.fixture.store.exchange(self.fixture.issue(scopes=["trust_root.adopt"])["exchange_code"])
        self.fixture.store.revoke_session(session.session_id)
        with sqlite3.connect(self.fixture.path) as conn:
            conn.execute("UPDATE operator_sessions SET revoked_at=NULL WHERE session_id=?", (session.session_id,))
        with self.assertRaises(AuthenticationError):
            self.fixture.store.authenticate(token)

    def test_real_authenticated_non_founder_cannot_adopt(self):
        self.fixture.bootstrap()
        data = json.loads(self.fixture.registry_path.read_text())
        data["principals"].append({"principal_id": "human_operator", "display_name": "Operator",
            "enabled": True, "allowed_scopes": ["trust_root.adopt"]})
        self.fixture.registry_path.write_text(json.dumps(data))
        issued = self.fixture.issue(principal_id="human_operator", scopes=["trust_root.adopt"])
        token, session = self.fixture.store.exchange(issued["exchange_code"])
        self.assertEqual("human_operator", self.fixture.store.authenticate(token).principal.principal_id)
        with self.assertRaises(AuthorizationError):
            self.fixture.store.authorize(session, scope="trust_root.adopt", company_session_id=SID)

    def test_auth_witnesses_never_contain_raw_credentials_or_csrf(self):
        self.fixture.bootstrap()
        issued = self.fixture.issue(scopes=["trust_root.adopt"])
        token, session = self.fixture.store.exchange(issued["exchange_code"])
        for path in (self.fixture.root / "_workspace/web-auth-evidence").glob("*.json"):
            raw = path.read_text()
            for secret in (issued["exchange_code"], token, session.csrf_token):
                self.assertNotIn(secret, raw)

    def test_random_credentials_are_distinct_and_session_is_revocable(self):
        self.fixture.bootstrap()
        first = self.fixture.issue(); second = self.fixture.issue()
        self.assertNotEqual(first["exchange_code"], second["exchange_code"])
        token, session = self.fixture.store.exchange(first["exchange_code"])
        self.assertEqual(session.session_id,
                         self.fixture.store.authenticate(token).session_id)
        self.assertTrue(self.fixture.store.revoke_session(session.session_id))
        with self.assertRaises(AuthenticationError):
            self.fixture.store.authenticate(token)

    def test_exchange_and_operator_session_expiry_fail_closed(self):
        self.fixture.bootstrap()
        issued = self.fixture.issue(ttl_seconds=1)
        after_grant = datetime.fromisoformat(issued["expires_at"]) + timedelta(seconds=1)
        with patch("web_control_plane.operator_auth._utcnow", return_value=after_grant):
            with self.assertRaises(AuthenticationError):
                self.fixture.store.exchange(issued["exchange_code"])

        issued = self.fixture.issue(ttl_seconds=60)
        token, session = self.fixture.store.exchange(
            issued["exchange_code"], session_ttl_seconds=1)
        after_session = datetime.fromisoformat(session.expires_at) + timedelta(seconds=1)
        with patch("web_control_plane.operator_auth._utcnow", return_value=after_session):
            with self.assertRaises(AuthenticationError):
                self.fixture.store.authenticate(token)

    def test_grant_revocation_prevents_exchange(self):
        self.fixture.bootstrap(); issued = self.fixture.issue()
        self.assertTrue(self.fixture.store.revoke_grant(issued["grant_id"]))
        with self.assertRaises(AuthenticationError):
            self.fixture.store.exchange(issued["exchange_code"])

    def test_scope_company_session_and_target_bindings_are_all_enforced(self):
        self.fixture.bootstrap(); issued = self.fixture.issue(
            scopes=["company.project.approve"])
        _, session = self.fixture.store.exchange(issued["exchange_code"])
        self.fixture.store.authorize(
            session, scope="company.project.approve", company_session_id=SID,
            project_id=9)
        for kwargs in (
            {"scope": "harness.task.unblock", "company_session_id": SID,
             "task_id": 173},
            {"scope": "company.project.approve", "company_session_id": "other",
             "project_id": 9},
            {"scope": "company.project.approve", "company_session_id": SID,
             "project_id": 10},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(AuthorizationError):
                self.fixture.store.authorize(session, **kwargs)

    def test_csrf_token_is_hash_verified(self):
        self.fixture.bootstrap(); issued = self.fixture.issue()
        _, session = self.fixture.store.exchange(issued["exchange_code"])
        self.fixture.store.verify_csrf(session.session_id, session.csrf_token)
        with self.assertRaises(AuthenticationError):
            self.fixture.store.verify_csrf(session.session_id, "wrong")

    def test_audit_receipts_contain_no_raw_credentials(self):
        self.fixture.bootstrap(); issued = self.fixture.issue()
        token, session = self.fixture.store.exchange(issued["exchange_code"])
        self.fixture.store.revoke_session(session.session_id)
        with sqlite3.connect(self.fixture.path) as conn:
            receipts = json.dumps(conn.execute(
                "SELECT * FROM auth_audit_receipts").fetchall())
        self.assertNotIn(issued["exchange_code"], receipts)
        self.assertNotIn(token, receipts)
        self.assertNotIn(session.csrf_token, receipts)

    def test_command_receipt_is_at_most_once_and_request_bound(self):
        self.fixture.bootstrap(); issued = self.fixture.issue(
            scopes=["company.project.approve"])
        _, session = self.fixture.store.exchange(issued["exchange_code"])
        values = dict(command_name="company.project.approval",
                      target_type="project", target_id=9,
                      idempotency_key="idem_1234567890123456",
                      request_hash="a" * 64, expected_revision="b" * 64)
        first = self.fixture.store.reserve_command(session, **values)
        self.assertTrue(first["created"]); self.assertEqual("PENDING", first["status"])
        replay = self.fixture.store.reserve_command(session, **values)
        self.assertFalse(replay["created"]); self.assertEqual("PENDING", replay["status"])
        with self.assertRaises(IdempotencyConflict):
            self.fixture.store.reserve_command(
                session, **{**values, "request_hash": "c" * 64})
        self.fixture.store.finish_command(
            first["receipt_id"], status="SUCCEEDED", http_status=200,
            result={"ok": True, "approval_id": 4})
        completed = self.fixture.store.reserve_command(session, **values)
        self.assertEqual(200, completed["http_status"])
        self.assertEqual(4, completed["result"]["approval_id"])

    def test_command_receipt_never_stores_raw_idempotency_key(self):
        self.fixture.bootstrap(); issued = self.fixture.issue()
        _, session = self.fixture.store.exchange(issued["exchange_code"])
        key = "private_retry_key_1234567890"
        self.fixture.store.reserve_command(
            session, command_name="test.command", target_type="task", target_id=173,
            idempotency_key=key, request_hash="d" * 64,
            expected_revision="e" * 64)
        self.assertNotIn(key.encode(), self.fixture.path.read_bytes())

    def test_result_envelope_extension_is_adoption_only_and_still_bounded(self):
        self.fixture.bootstrap()
        _, session = fixture_tailnet_session(self.fixture.store, company_session_id=SID)
        for index, (command, size, accepted) in enumerate((
                ('trust_root.adopt', 9000, True),
                ('trust_root.adopt', 60000, True),
                ('trust_root.adopt', 66000, False),
                ('test.command', 9000, False))):
            receipt = self.fixture.store.reserve_command(
                session, command_name=command, target_type='trust_root_candidate',
                target_id=12, idempotency_key=f'result_envelope_test_{index}',
                request_hash='a' * 64, expected_revision='b' * 64)
            if accepted:
                self.fixture.store.finish_command(receipt['receipt_id'], status='SUCCEEDED',
                    http_status=200, result={'test_owned_payload': 'x' * size})
                row = self.fixture.store.verified_command_receipt(receipt['receipt_id'])
                self.assertEqual('SUCCEEDED', row['status'])
            else:
                with self.assertRaisesRegex(ValueError, 'command result too large'):
                    self.fixture.store.finish_command(receipt['receipt_id'], status='SUCCEEDED',
                        http_status=200, result={'test_owned_payload': 'x' * size})

    def test_command_receipt_readback_is_bound_to_issuing_operator_session(self):
        self.fixture.bootstrap()
        _, first = self.fixture.store.exchange(self.fixture.issue()["exchange_code"])
        _, second = self.fixture.store.exchange(self.fixture.issue()["exchange_code"])
        receipt = self.fixture.store.reserve_command(
            first, command_name="test.command", target_type="task", target_id=173,
            idempotency_key="receipt_private_123456", request_hash="d" * 64,
            expected_revision="e" * 64)
        self.assertIsNotNone(self.fixture.store.command_receipt(receipt["receipt_id"], first))
        self.assertIsNone(self.fixture.store.command_receipt(receipt["receipt_id"], second))


class OperatorAuthHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        canonical = root / "canonical"; canonical.mkdir()
        self.web_fixture = Fixture(canonical)
        self.auth_fixture = AuthFixture(root / "auth")

    def _start(self, *, trusted_origins=()):
        self.auth_fixture.bootstrap()
        self.server = serve(builder=self.web_fixture.builder(), auth_store=self.auth_fixture.store,
                            trusted_origins=trusted_origins,
                            port=0, poll_interval=.05, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        if hasattr(self, "server"):
            self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse(); data = response.read(); result = (
            response.status, response.headers, data)
        conn.close(); return result

    def test_spoofed_tailnet_headers_on_loopback_cannot_authenticate(self):
        self._start(trusted_origins=["https://founder.example"])
        self.server.trust_root_tailnet_login = "founder@example.com"
        self.server.command_adapters["trust_root.adopt"] = object()
        status, _, _ = self.request("POST", "/api/auth/tailnet-adoption", headers={
            "Host": "founder.example", "Origin": "https://founder.example",
            "Tailscale-User-Login": "founder@example.com", "Content-Length": "0"})
        self.assertEqual(403, status)
        with sqlite3.connect(self.auth_fixture.path) as conn:
            self.assertEqual(0, conn.execute("SELECT count(*) FROM operator_sessions").fetchone()[0])

    def exchange(self, code, *, host=None, origin=None):
        host = host or f"127.0.0.1:{self.server.server_port}"
        origin = origin or f"http://{host}"
        return self.request("POST", "/api/auth/exchange",
                            json.dumps({"exchange_code": code}),
                            {"Content-Type": "application/json", "Host": host,
                             "Origin": origin})

    def test_exchange_sets_strict_httponly_cookie_and_readback_is_authenticated(self):
        self._start(); issued = self.auth_fixture.issue()
        status, headers, body = self.exchange(issued["exchange_code"])
        self.assertEqual(200, status)
        payload = json.loads(body); self.assertIn("csrf_token", payload)
        cookie = headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie); self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Path=/api", cookie)
        self.assertNotIn(issued["exchange_code"], cookie + body.decode())
        session_cookie = cookie.split(";", 1)[0]
        status, _, readback = self.request(
            "GET", "/api/auth/session", headers={"Cookie": session_cookie})
        self.assertEqual(200, status)
        self.assertEqual("human_founder",
                         json.loads(readback)["operator_session"]["principal"]["principal_id"])

    def test_exact_https_proxy_origin_is_allowed_and_gets_secure_cookie(self):
        origin = "https://aiworker.tailf39937.ts.net"
        self._start(trusted_origins=[origin]); issued = self.auth_fixture.issue()
        status, headers, _ = self.exchange(
            issued["exchange_code"], host="aiworker.tailf39937.ts.net", origin=origin)
        self.assertEqual(200, status)
        self.assertIn("Secure", headers["Set-Cookie"])
        self.assertEqual(403, self.request(
            "GET", "/api/health", headers={"Host": "other.tailf39937.ts.net"})[0])

    def test_trusted_proxy_origin_rejects_wildcards_http_and_paths(self):
        self.auth_fixture.bootstrap()
        for origin in ("https://*.ts.net", "http://aiworker.tailf39937.ts.net",
                       "https://aiworker.tailf39937.ts.net/path"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                serve(builder=self.web_fixture.builder(), auth_store=self.auth_fixture.store,
                      trusted_origins=[origin], port=0)

    def test_exchange_rejects_untrusted_host_and_origin_without_consuming_code(self):
        self._start(); issued = self.auth_fixture.issue()
        self.assertEqual(403, self.exchange(
            issued["exchange_code"], host="evil.example", origin="http://evil.example")[0])
        self.assertEqual(403, self.exchange(
            issued["exchange_code"], origin="http://evil.example")[0])
        self.assertEqual(200, self.exchange(issued["exchange_code"])[0])

    def test_exchange_is_company_session_bound_and_safe_error_hides_credential(self):
        self._start(); issued = self.auth_fixture.issue(company_session_id="other-session")
        status, _, body = self.exchange(issued["exchange_code"])
        self.assertEqual(401, status)
        self.assertNotIn(issued["exchange_code"], body.decode())
        self.assertNotIn(str(self.auth_fixture.path), body.decode())

    def test_replay_and_malformed_requests_fail_closed(self):
        self._start(); issued = self.auth_fixture.issue()
        self.assertEqual(200, self.exchange(issued["exchange_code"])[0])
        self.assertEqual(401, self.exchange(issued["exchange_code"])[0])
        host = f"127.0.0.1:{self.server.server_port}"
        self.assertEqual(415, self.request(
            "POST", "/api/auth/exchange", b"x",
            {"Host": host, "Origin": f"http://{host}",
             "Content-Type": "text/plain"})[0])

    def test_csrf_refresh_requires_cookie_and_same_origin_and_rotates_token(self):
        self._start(); issued = self.auth_fixture.issue()
        status, headers, body = self.exchange(issued["exchange_code"])
        self.assertEqual(200, status); old = json.loads(body)["csrf_token"]
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        host = f"127.0.0.1:{self.server.server_port}"
        self.assertEqual(403, self.request(
            "POST", "/api/auth/csrf", headers={"Cookie": cookie, "Host": host,
                                                "Origin": "http://evil.example"})[0])
        status, _, body = self.request(
            "POST", "/api/auth/csrf", headers={"Cookie": cookie, "Host": host,
                                                "Origin": f"http://{host}"})
        self.assertEqual(200, status); fresh = json.loads(body)["csrf_token"]
        self.assertNotEqual(old, fresh)

    def test_non_auth_mutation_routes_remain_405(self):
        self._start()
        for path in ("/api/snapshot", "/api/organization", "/api/office",
                     "/api/commands"):
            with self.subTest(path=path):
                self.assertEqual(405, self.request("POST", path, b"{}")[0])

    def test_server_without_auth_store_does_not_create_auth_database(self):
        path = self.auth_fixture.path
        server = serve(builder=self.web_fixture.builder(), port=0)
        try:
            self.assertFalse(path.exists())
        finally:
            server.server_close()


class SanctionedCommandHTTPTests(OperatorAuthHTTPTests):
    """Adversarial command tests use only isolated canonical fixture databases."""

    def _start(self, *, trusted_origins=()):
        self.auth_fixture.bootstrap()
        adapter = TaskUnblockAdapter(self.web_fixture.root, goal_id=1)
        self.server = serve(
            builder=self.web_fixture.builder(), auth_store=self.auth_fixture.store,
            command_adapters={adapter.command_name: adapter},
            trusted_origins=trusted_origins, port=0,
            poll_interval=100, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def login(self, *, scopes=None, task_ids=None):
        issued = self.auth_fixture.issue(
            scopes=scopes or ["harness.task.unblock"],
            task_ids=task_ids if task_ids is not None else [2])
        status, headers, body = self.exchange(issued["exchange_code"])
        self.assertEqual(200, status)
        return headers["Set-Cookie"].split(";", 1)[0], json.loads(body)["csrf_token"]

    def context(self, cookie, task_id=2):
        return self.request("GET", f"/api/commands/harness/tasks/{task_id}/unblock-context",
                            headers={"Cookie": cookie})

    def command(self, cookie, csrf, body, *, task_id=2, origin=None):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.request(
            "POST", f"/api/commands/harness/tasks/{task_id}/unblock",
            json.dumps(body), {"Content-Type": "application/json", "Host": host,
                               "Origin": origin or f"http://{host}",
                               "Cookie": cookie, "X-CSRF-Token": csrf})

    def test_authenticated_scoped_command_uses_existing_harness_transition(self):
        self._start(); cookie, csrf = self.login()
        status, _, body = self.context(cookie); self.assertEqual(200, status)
        context = json.loads(body); self.assertTrue(context["allowed"])
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": context["expected_revision"],
                   "note": "operator reviewed blocker"}
        status, _, body = self.command(cookie, csrf, payload)
        self.assertEqual(200, status); result = json.loads(body)
        self.assertEqual("READY", result["canonical_state"])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            conn.row_factory = sqlite3.Row
            task = conn.execute("SELECT status FROM tasks WHERE id=2").fetchone()
            transition = conn.execute(
                "SELECT actor,note FROM transitions WHERE task_id=2 ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual("READY", task["status"])
        self.assertEqual("human", transition["actor"])
        self.assertIn("human-principal:human_founder", transition["note"])
        self.assertNotIn("decided_by", json.dumps(result))

    def test_auth_origin_csrf_scope_and_target_all_fail_closed(self):
        self._start(); cookie, csrf = self.login()
        revision = json.loads(self.context(cookie)[2])["expected_revision"]
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": revision, "note": None}
        self.assertEqual(401, self.command("", csrf, payload)[0])
        self.assertEqual(401, self.command(cookie, "wrong", payload)[0])
        self.assertEqual(403, self.command(cookie, csrf, payload,
                                           origin="http://evil.example")[0])
        self.assertEqual(403, self.command(cookie, csrf, payload, task_id=1)[0])

    def test_client_supplied_actor_is_rejected(self):
        self._start(); cookie, csrf = self.login()
        revision = json.loads(self.context(cookie)[2])["expected_revision"]
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": revision, "note": None,
                   "actor": "attacker"}
        self.assertEqual(400, self.command(cookie, csrf, payload)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            self.assertEqual("BLOCKED", conn.execute(
                "SELECT status FROM tasks WHERE id=2").fetchone()[0])

    def test_stale_revision_rejected_and_receipted_without_mutation(self):
        self._start(); cookie, csrf = self.login()
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": "0" * 64, "note": None}
        status, _, body = self.command(cookie, csrf, payload)
        self.assertEqual(409, status); result = json.loads(body)
        self.assertEqual("CANONICAL_CONFLICT", result["error"])
        receipt = self.request("GET", f"/api/commands/receipts/{result['receipt_id']}",
                               headers={"Cookie": cookie})
        self.assertEqual(200, receipt[0]); self.assertEqual(
            "REJECTED", json.loads(receipt[2])["receipt"]["status"])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            self.assertEqual("BLOCKED", conn.execute(
                "SELECT status FROM tasks WHERE id=2").fetchone()[0])

    def test_successful_retry_is_idempotent_and_does_not_duplicate_transition(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": context["expected_revision"], "note": None}
        first = self.command(cookie, csrf, payload); second = self.command(cookie, csrf, payload)
        self.assertEqual(200, first[0]); self.assertEqual(first[2], second[2])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM transitions WHERE task_id=2 AND to_status='READY'").fetchone()[0]
        self.assertEqual(1, count)

    def test_idempotency_key_reuse_with_changed_request_is_conflict(self):
        self._start(); cookie, csrf = self.login()
        revision = json.loads(self.context(cookie)[2])["expected_revision"]
        base = {"idempotency_key": "unblock_1234567890123456",
                "expected_revision": revision, "note": None}
        self.assertEqual(200, self.command(cookie, csrf, base)[0])
        self.assertEqual(409, self.command(cookie, csrf, {**base, "note": "different"})[0])

    def test_command_changes_existing_harness_watermark_for_sse_invalidation(self):
        self._start(); cookie, csrf = self.login()
        self.server.invalidation._observation = self.server.builder.watermark_observation()
        revision = json.loads(self.context(cookie)[2])["expected_revision"]
        payload = {"idempotency_key": "unblock_1234567890123456",
                   "expected_revision": revision, "note": None}
        self.assertEqual(200, self.command(cookie, csrf, payload)[0])
        event = self.server.invalidation.observe_once()
        self.assertIsNotNone(event); self.assertIn("harness", event["changed_sources"])


class WorkIntakeHTTPTests(OperatorAuthHTTPTests):
    """Work intake creates only canonical Harness Tasks in an isolated fixture."""

    def _start(self, *, trusted_origins=()):
        self.auth_fixture.bootstrap()
        adapter = TaskCreateAdapter(
            self.web_fixture.root, goal_id=1, project_id=1,
            company_session_id=SID)
        builder = SnapshotBuilder(
            self.web_fixture.root, SnapshotScope(SID, 1, 1),
            harness_database=self.web_fixture.harness,
            company_database=self.web_fixture.company,
            registry_directory=self.web_fixture.root / "registry" / "seed",
            supervisor_runs_directory=self.web_fixture.runs)
        detail = TaskDetailBuilder(self.web_fixture.root,
                                   company_session_id=SID, goal_id=1)
        self.server = serve(
            builder=builder, task_detail_builder=detail,
            auth_store=self.auth_fixture.store,
            command_adapters={adapter.command_name: adapter},
            trusted_origins=trusted_origins, port=0,
            poll_interval=100, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def login(self, *, scopes=None, project_ids=None):
        issued = self.auth_fixture.issue(
            scopes=scopes or ["harness.task.create"],
            project_ids=[1] if project_ids is None else project_ids,
            task_ids=[])
        status, headers, body = self.exchange(issued["exchange_code"])
        self.assertEqual(200, status)
        return headers["Set-Cookie"].split(";", 1)[0], json.loads(body)["csrf_token"]

    def context(self, cookie):
        return self.request("GET", "/api/commands/harness/goals/1/work-context",
                            headers={"Cookie": cookie})

    def submit(self, cookie, csrf, payload, *, origin=None):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.request(
            "POST", "/api/commands/harness/goals/1/work", json.dumps(payload),
            {"Content-Type": "application/json", "Host": host,
             "Origin": origin or f"http://{host}", "Cookie": cookie,
             "X-CSRF-Token": csrf})

    def payload(self, context, **extra):
        return {"idempotency_key": "work_1234567890123456",
                "expected_revision": context["expected_revision"],
                "instruction": "테스트용 업무 요청", **extra}

    def test_authenticated_work_request_creates_exactly_one_canonical_task(self):
        self._start(); cookie, csrf = self.login()
        status, _, body = self.context(cookie); self.assertEqual(200, status)
        context = json.loads(body); self.assertTrue(context["allowed"])
        payload = self.payload(context)
        first = self.submit(cookie, csrf, payload)
        second = self.submit(cookie, csrf, payload)
        self.assertEqual(201, first[0]); self.assertEqual(first[2], second[2])
        result = json.loads(first[2]); self.assertEqual("READY", result["canonical_state"])
        self.assertEqual(result["receipt_id"], result["work_request_id"])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            rows = conn.execute(
                "SELECT objective,status,acceptance_criteria,validation_requirements "
                "FROM tasks "
                "WHERE objective='테스트용 업무 요청'").fetchall()
            binding = conn.execute(
                "SELECT b.policy_ref,b.policy_version,p.project_id,"
                "p.automated_allowed,b.bound_by,b.provenance "
                "FROM task_execution_policies b JOIN execution_policies p "
                "ON p.policy_ref=b.policy_ref AND "
                "p.policy_version=b.policy_version "
                "WHERE b.task_id=?", (result["task_id"],)).fetchone()
        self.assertEqual(1, len(rows)); self.assertEqual("READY", rows[0][1])
        self.assertIn("검증 가능한 근거", rows[0][2])
        validation = json.loads(rows[0][3])
        self.assertEqual(WEB_WORK_VALIDATION_PROFILE,
                         validation["profile_ref"])
        self.assertEqual("IMPLEMENTATION", validation["execution_mode"])
        self.assertEqual(SID, validation["company_session_id"])
        self.assertEqual(WEB_WORK_TEST_COMMAND,
                         validation["test_command"])
        self.assertEqual(
            "python -m unittest discover -s tests -q",
            validation["regression_command"])
        self.assertEqual("web-project-1-automated-v1", binding[0])
        self.assertEqual((1, 1), (binding[1], binding[2]))
        self.assertEqual(1, binding[3])
        self.assertTrue(binding[4].startswith("human-principal:"))
        self.assertEqual(
            "authenticated harness.task.create receipt", binding[5])

    def test_explicit_no_change_request_binds_read_only_report_contract(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = self.payload(context)
        payload["idempotency_key"] = "work_read_only_123456789"
        payload["instruction"] = "현재 상태를 점검하고 변경 없이 요약해줘."
        status, _, body = self.submit(cookie, csrf, payload)
        self.assertEqual(201, status)
        task_id = json.loads(body)["task_id"]
        with sqlite3.connect(self.web_fixture.harness) as conn:
            raw = conn.execute(
                "SELECT validation_requirements FROM tasks WHERE id=?", (task_id,)
            ).fetchone()[0]
        validation = json.loads(raw)
        self.assertEqual("READ_ONLY_REPORT", validation["execution_mode"])
        self.assertEqual(WEB_READ_ONLY_PROFILE, validation["profile_ref"])

    def test_positive_mutation_verb_does_not_enter_read_only_contract(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = self.payload(context)
        payload["idempotency_key"] = "work_mutating_1234567890"
        payload["instruction"] = "상태를 요약하고 문서를 수정해줘."
        self.assertEqual(201, self.submit(cookie, csrf, payload)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            raw = conn.execute(
                "SELECT validation_requirements FROM tasks ORDER BY id DESC LIMIT 1"
            ).fetchone()[0]
        self.assertEqual("IMPLEMENTATION", json.loads(raw)["execution_mode"])

    def test_original_work_request_text_is_not_silently_trimmed(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = self.payload(context)
        payload["idempotency_key"] = "work_preserve_123456789"
        payload["instruction"] = "  줄바꿈을 포함한 원문\n그대로 보존  "
        self.assertEqual(201, self.submit(cookie, csrf, payload)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            objective = conn.execute(
                "SELECT objective FROM tasks ORDER BY id DESC LIMIT 1"
            ).fetchone()[0]
        self.assertEqual(payload["instruction"], objective)

    def test_structured_work_request_freezes_operator_criteria_with_original(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = self.payload(context)
        payload["idempotency_key"] = "work_structured_123456789"
        payload["instruction"] = "Implement the importer and preserve source assets."
        payload["acceptance_criteria"] = [
            "Imported asset appears in Scene 2", "Source asset remains unchanged"]
        self.assertEqual(201, self.submit(cookie, csrf, payload)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            objective, raw_criteria, raw_validation = conn.execute(
                "SELECT objective,acceptance_criteria,validation_requirements "
                "FROM tasks ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(payload["instruction"], objective)
        self.assertEqual(payload["acceptance_criteria"], json.loads(raw_criteria))
        self.assertEqual("OPERATOR_SUPPLIED",
                         json.loads(raw_validation)["work_request"]["acceptance_source"])

    def test_complex_work_without_criteria_rejected_before_task_creation(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2])
        payload = self.payload(context)
        payload["idempotency_key"] = "work_complex_123456789"
        payload["instruction"] = "Implement the system correctly. " * 15
        self.assertEqual(400, self.submit(cookie, csrf, payload)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            self.assertEqual(0, conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE objective=?",
                (payload["instruction"],)).fetchone()[0])

    def test_work_request_security_boundaries_fail_closed(self):
        self._start(); cookie, csrf = self.login()
        context = json.loads(self.context(cookie)[2]); payload = self.payload(context)
        self.assertEqual(401, self.submit("", csrf, payload)[0])
        self.assertEqual(401, self.submit(cookie, "wrong", payload)[0])
        self.assertEqual(403, self.submit(cookie, csrf, payload,
                                          origin="http://evil.example")[0])
        other_cookie, other_csrf = self.login(project_ids=[9])
        self.assertEqual(403, self.submit(other_cookie, other_csrf, payload)[0])
        bad = {**payload, "principal_id": "attacker"}
        self.assertEqual(400, self.submit(cookie, csrf, bad)[0])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            self.assertEqual(0, conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE objective='테스트용 업무 요청'").fetchone()[0])

    def test_stale_goal_revision_is_receipted_without_task_creation(self):
        self._start(); cookie, csrf = self.login()
        payload = {"idempotency_key": "work_stale_123456789",
                   "expected_revision": "0" * 64,
                   "instruction": "stale work"}
        status, _, body = self.submit(cookie, csrf, payload)
        self.assertEqual(409, status); result = json.loads(body)
        self.assertEqual("CANONICAL_CONFLICT", result["error"])
        with sqlite3.connect(self.web_fixture.harness) as conn:
            self.assertEqual(0, conn.execute(
                "SELECT COUNT(*) FROM tasks WHERE objective='stale work'").fetchone()[0])

    def test_task_detail_preserves_original_request_and_evidence_backed_result(self):
        self._start()
        status, _, body = self.request("GET", "/api/tasks/1")
        self.assertEqual(200, status); detail = json.loads(body)
        self.assertEqual("short task", detail["task"]["original_request"])
        self.assertTrue(detail["result"]["available"])
        self.assertIsNone(detail["result"]["summary"])
        self.assertFalse(detail["result"]["evidence_backed"])
        self.assertNotIn("command", json.dumps(detail))

    def test_task_creation_changes_existing_harness_watermark(self):
        self._start(); cookie, csrf = self.login()
        self.server.invalidation._observation = self.server.builder.watermark_observation()
        context = json.loads(self.context(cookie)[2])
        self.assertEqual(201, self.submit(cookie, csrf, self.payload(context))[0])
        event = self.server.invalidation.observe_once()
        self.assertIsNotNone(event); self.assertIn("harness", event["changed_sources"])


class TailnetPeerTests(unittest.TestCase):
    def test_serve_unix_forwarded_host_requires_verified_transport(self):
        from web_control_plane.server import MonitorHandler
        handler = object.__new__(MonitorHandler)
        handler.server = Mock()
        handler.server.secure_cookie_hosts = frozenset({"founder.tail.ts.net"})
        handler.server.allowed_hosts = handler.server.secure_cookie_hosts
        handler.server.allowed_origins = frozenset({"https://founder.tail.ts.net"})
        handler.connection = Mock(spec=socket.socket)
        handler.headers = {"Host": "localhost", "X-Forwarded-Host": "founder.tail.ts.net",
                           "X-Forwarded-Proto": "https", "Origin": "https://founder.tail.ts.net"}
        with patch("web_control_plane.server.verified_tailscale_peer",
                   side_effect=AuthenticationError("not Serve")):
            self.assertFalse(handler._request_host_origin_valid(require_origin=True))
        with patch("web_control_plane.server.verified_tailscale_peer", return_value={"peer_uid": 0}):
            self.assertTrue(handler._request_host_origin_valid(require_origin=True))
            handler.headers["X-Forwarded-Host"] = "attacker.example"
            self.assertFalse(handler._request_host_origin_valid(require_origin=True))
            handler.headers["X-Forwarded-Host"] = "founder.tail.ts.net"
            handler.headers["X-Forwarded-Proto"] = "http"
            self.assertFalse(handler._request_host_origin_valid(require_origin=True))

    def test_kernel_peer_identity_is_required(self):
        from web_control_plane.server import MonitorHandler
        handler = object.__new__(MonitorHandler)
        handler.connection = Mock(spec=socket.socket, family=socket.AF_UNIX)
        handler.connection.getsockopt.return_value = struct.pack("3i", 99, 0, 0)
        with patch.object(Path, "read_text", return_value="tailscaled\n"):
            self.assertEqual(0, handler._tailscale_transport()["peer_uid"])
            handler.connection.getsockopt.return_value = struct.pack("3i", 99, 1000, 1000)
            with self.assertRaises(AuthenticationError):
                handler._tailscale_transport()
        handler.connection.getsockopt.return_value = struct.pack("3i", 99, 0, 0)
        with patch.object(Path, "read_text", return_value="python\n"):
            with self.assertRaises(AuthenticationError):
                handler._tailscale_transport()
        handler.connection.family = socket.AF_INET
        with self.assertRaises(AuthenticationError):
            handler._tailscale_transport()

    def test_real_unix_socket_rejects_non_daemon_local_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            canonical = root / "canonical"; canonical.mkdir()
            fixture = Fixture(canonical)
            auth = AuthFixture(root / "auth"); auth.bootstrap()
            path = root / "web.sock"
            server = serve(builder=fixture.builder(), auth_store=auth.store,
                command_adapters={"trust_root.adopt": object()}, unix_socket=path,
                trusted_origins=["https://founder.tail.ts.net"],
                trust_root_tailnet_login="founder@example.com", poll_interval=100)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                self.assertEqual(0o600, path.stat().st_mode & 0o777)
                conn = HTTPConnection("localhost", timeout=3)
                conn.sock = socket.socket(socket.AF_UNIX); conn.sock.connect(str(path))
                conn.request("POST", "/api/auth/tailnet-adoption", headers={
                    "Host": "founder.tail.ts.net", "Origin": "https://founder.tail.ts.net",
                    "Tailscale-User-Login": "founder@example.com"})
                response = conn.getresponse(); response.read()
                self.assertEqual(403, response.status)
                conn.close()
            finally:
                server.shutdown(); server.server_close(); thread.join(timeout=3)
            self.assertFalse(path.exists())


class TailnetAdoptionHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        canonical = root / "canonical"
        canonical.mkdir()
        self.fixture = Fixture(canonical)
        self.auth = AuthFixture(root / "auth")
        self.auth.bootstrap()
        self.server = serve(
            builder=self.fixture.builder(), auth_store=self.auth.store,
            command_adapters={"trust_root.adopt": object()},
            trusted_origins=["https://founder.tail.ts.net"],
            trust_root_tailnet_login="founder@example.com",
            port=0, poll_interval=100, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
        self.temp.cleanup()

    def login(self, *, login="founder@example.com", host="founder.tail.ts.net",
              origin="https://founder.tail.ts.net"):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request("POST", "/api/auth/tailnet-adoption", headers={
            "Host": host, "Origin": origin, "Tailscale-User-Login": login})
        response = conn.getresponse()
        value = (response.status, response.headers, response.read())
        conn.close()
        return value

    def test_identity_headers_without_authenticated_transport_are_denied(self):
        status, headers, body = self.login()
        self.assertEqual(403, status)
        self.assertIsNone(headers.get("Set-Cookie"))

    def test_verified_serve_transport_uses_existing_single_scope_login(self):
        from web_control_plane.server import MonitorHandler
        # Fixture-only authenticated transport. Separate tests exercise the
        # kernel peer check and actual local non-root socket rejection.
        with patch("web_control_plane.operator_auth.verified_tailscale_peer", return_value={
                "peer_pid": 1, "peer_uid": 0, "peer_process": "tailscaled"}):
            status, headers, body = self.login()
        self.assertEqual(200, status)
        self.assertIn("Secure", headers["Set-Cookie"])
        self.assertEqual(["trust_root.adopt"], json.loads(body)["operator_session"]["scopes"])

    def test_verified_serve_rewritten_host_preserves_secure_cookie(self):
        proof = {"peer_pid": 1, "peer_uid": 0, "peer_process": "tailscaled"}
        with patch("web_control_plane.server.verified_tailscale_peer", return_value=proof), \
             patch("web_control_plane.operator_auth.verified_tailscale_peer", return_value=proof):
            conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
            conn.request("POST", "/api/auth/tailnet-adoption", headers={
                "Host": "localhost", "X-Forwarded-Host": "founder.tail.ts.net",
                "X-Forwarded-Proto": "https", "Origin": "https://founder.tail.ts.net",
                "Tailscale-User-Login": "founder@example.com"})
            response = conn.getresponse(); body = response.read()
            self.assertEqual(200, response.status)
            self.assertIn("Secure", response.headers["Set-Cookie"])
            self.assertEqual(["trust_root.adopt"], json.loads(body)["operator_session"]["scopes"])
            conn.close()

    def test_missing_or_wrong_identity_and_direct_loopback_host_denied(self):
        self.assertEqual(403, self.login(login="")[0])
        self.assertEqual(403, self.login(login="other@example.com")[0])
        self.assertEqual(403, self.login(host=f"127.0.0.1:{self.server.server_port}",
                                         origin=f"http://127.0.0.1:{self.server.server_port}")[0])
        self.assertEqual(403, self.login(origin="https://evil.example")[0])


class HumanGateHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); root = Path(self.temp.name)
        canonical = root / "canonical"; canonical.mkdir()
        self.web_fixture = Fixture(canonical)
        with sqlite3.connect(self.web_fixture.company) as conn:
            conn.execute("""
                INSERT INTO gate_results
                (id,project_id,from_state,to_state,ok,reasons,created_at)
                VALUES(2,1,'VALIDATION','EXPERIMENT',0,?, 't3')
            """, (json.dumps(["사람 승인이 필요하다: 'product experiment'. 승인 없이 넘어가지 않는다"]),))
        self.auth_fixture = AuthFixture(root / "auth"); self.auth_fixture.bootstrap()
        task = TaskUnblockAdapter(canonical, goal_id=1)
        approval = CompanyApprovalAdapter(canonical, project_id=1)
        self.server = serve(
            builder=self.web_fixture.builder(), auth_store=self.auth_fixture.store,
            command_adapters={task.command_name: task, approval.command_name: approval},
            port=0, poll_interval=100, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse(); value = (response.status, response.headers,
                                                 response.read())
        conn.close(); return value

    def login(self, scopes):
        issued = self.auth_fixture.issue(scopes=scopes, project_ids=[1], task_ids=[])
        host = f"127.0.0.1:{self.server.server_port}"
        status, headers, body = self.request(
            "POST", "/api/auth/exchange",
            json.dumps({"exchange_code": issued["exchange_code"]}),
            {"Content-Type": "application/json", "Host": host,
             "Origin": f"http://{host}"})
        self.assertEqual(200, status)
        return headers["Set-Cookie"].split(";", 1)[0], json.loads(body)["csrf_token"]

    def context(self, cookie):
        return self.request(
            "GET", "/api/commands/company/projects/1/approval-context",
            headers={"Cookie": cookie})

    def decide(self, cookie, csrf, body):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.request(
            "POST", "/api/commands/company/projects/1/approval",
            json.dumps(body), {"Content-Type": "application/json", "Host": host,
                               "Origin": f"http://{host}", "Cookie": cookie,
                               "X-CSRF-Token": csrf})

    def payload(self, context, decision="approved", **extra):
        return {"idempotency_key": "approval_1234567890123456",
                "expected_revision": context["expected_revision"],
                "subject": "product experiment", "decision": decision,
                "note": "reviewed canonical Gate evidence", **extra}

    def test_context_requires_actual_persisted_pending_gate(self):
        cookie, _ = self.login(["company.project.approve"])
        status, _, body = self.context(cookie); self.assertEqual(200, status)
        context = json.loads(body)
        self.assertEqual(["product experiment"],
                         [item["subject"] for item in context["pending_items"]])
        self.assertEqual("VALIDATION", context["project_state"])

    def test_approve_derives_decided_by_from_authenticated_principal(self):
        cookie, csrf = self.login(["company.project.approve"])
        context = json.loads(self.context(cookie)[2])
        status, _, body = self.decide(cookie, csrf, self.payload(context))
        self.assertEqual(200, status); self.assertEqual("approved", json.loads(body)["decision"])
        with sqlite3.connect(self.web_fixture.company) as conn:
            row = conn.execute(
                "SELECT subject,decided_by,decision FROM approvals ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(("product experiment", "human-principal:human_founder", "approved"), row)

    def test_reject_uses_distinct_explicit_scope(self):
        approve_cookie, approve_csrf = self.login(["company.project.approve"])
        context = json.loads(self.context(approve_cookie)[2])
        self.assertEqual(403, self.decide(
            approve_cookie, approve_csrf, self.payload(context, "rejected"))[0])
        reject_cookie, reject_csrf = self.login(["company.project.reject"])
        context = json.loads(self.context(reject_cookie)[2])
        self.assertEqual(200, self.decide(
            reject_cookie, reject_csrf, self.payload(context, "rejected"))[0])

    def test_client_decided_by_and_unsupported_rework_are_rejected(self):
        cookie, csrf = self.login(["company.project.approve"])
        context = json.loads(self.context(cookie)[2])
        bad = self.payload(context); bad["decided_by"] = "attacker"
        self.assertEqual(400, self.decide(cookie, csrf, bad)[0])
        rework = self.payload(context); rework["decision"] = "request_rework"
        self.assertEqual(400, self.decide(cookie, csrf, rework)[0])
        with sqlite3.connect(self.web_fixture.company) as conn:
            self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0])

    def test_no_persisted_pending_gate_means_no_approval(self):
        with sqlite3.connect(self.web_fixture.company) as conn:
            conn.execute("DELETE FROM gate_results WHERE id=2")
        cookie, csrf = self.login(["company.project.approve"])
        context = json.loads(self.context(cookie)[2]); self.assertEqual([], context["pending_items"])
        self.assertEqual(409, self.decide(cookie, csrf, self.payload(context))[0])

    def test_approval_is_idempotent_and_invalidates_company_projection(self):
        cookie, csrf = self.login(["company.project.approve"])
        self.server.invalidation._observation = self.server.builder.watermark_observation()
        context = json.loads(self.context(cookie)[2]); payload = self.payload(context)
        first = self.decide(cookie, csrf, payload); second = self.decide(cookie, csrf, payload)
        self.assertEqual(200, first[0]); self.assertEqual(first[2], second[2])
        event = self.server.invalidation.observe_once()
        self.assertIsNotNone(event); self.assertIn("company", event["changed_sources"])
        with sqlite3.connect(self.web_fixture.company) as conn:
            self.assertEqual(1, conn.execute("SELECT COUNT(*) FROM approvals").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
