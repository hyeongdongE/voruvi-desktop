"""Authenticated Web clarification is not a Company Authority approval."""
from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from company import contracts, db
from company.clarifications import answer_for
from company.delivery_spine import create_project, project_request
from company.orchestrator import Orchestrator
from company.planning_quality import planning_conditions
from tests.test_planning_quality import request, spec
from tests.test_web_operator_auth import AuthFixture
from tests.test_web_read_model import Fixture, SID
from harness import db as harness_db
from web_control_plane.command_plane import request_digest
from web_control_plane.sanctioned_commands import (CommandRejected,
                                                   ProjectClarificationAdapter)
from web_control_plane.server import serve


class ProjectClarificationHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "canonical").mkdir()
        self.fixture = Fixture(self.root / "canonical")
        self.auth = AuthFixture(self.root / "auth")
        self.auth.bootstrap()
        self.auth.registry_path.write_text(json.dumps({
            "schema_version": 1, "company_id": "company-test", "principals": [{
                "principal_id": "human_founder", "display_name": "Founder",
                "enabled": True,
                "allowed_scopes": ["auth.read", "project.clarification.answer"],
            }],
        }), encoding="utf-8")
        self.company = db.connect(self.fixture.root)
        self.addCleanup(self.company.close)
        self.project_id = create_project(self.company, "TaskBoard", request())
        self.request_id = project_request(self.company, self.project_id)["request_id"]
        self._save_question("Who can access private tasks?", 1)
        self.adapter = ProjectClarificationAdapter(self.fixture.root,
                                                   project_id=self.project_id)
        self.server = serve(builder=self.fixture.builder(), auth_store=self.auth.store,
                            command_adapters={self.adapter.command_name: self.adapter},
                            port=0, poll_interval=.05, heartbeat_interval=.1)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def _save_question(self, text, version, *, status="OPEN", answer_id=None):
        body = spec(self.request_id)
        question = {"id": "Q1", "version": version, "question": text,
                    "severity": "BLOCKING", "status": status}
        if answer_id is not None:
            question["answer_id"] = answer_id
        body["planning"]["questions"] = [question]
        self.plan = Orchestrator(self.company).save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **body)
        return question

    def _request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body=json.dumps(body) if body is not None else None,
                     headers=headers or {})
        response = conn.getresponse()
        status, headers, payload = response.status, response.headers, response.read()
        conn.close()
        return status, headers, json.loads(payload)

    def _login(self, *, project_ids, scopes=None):
        grant = self.auth.issue(scopes=scopes or ["project.clarification.answer"],
                                project_ids=project_ids)
        host = f"127.0.0.1:{self.server.server_port}"
        status, headers, body = self._request(
            "POST", "/api/auth/exchange", {"exchange_code": grant["exchange_code"]},
            {"Host": host, "Origin": f"http://{host}",
             "Content-Type": "application/json"})
        self.assertEqual(status, 200, body)
        return headers["Set-Cookie"].split(";", 1)[0], body["csrf_token"]

    def _path(self, action):
        return (f"/api/commands/company/projects/{self.project_id}"
                f"/clarifications/Q1/{action}")

    def _answer(self, cookie, csrf, revision, *, key="clarification_retry_123456", answer="Team members only"):
        host = f"127.0.0.1:{self.server.server_port}"
        return self._request("POST", self._path("answer"), {
            "idempotency_key": key, "expected_revision": revision,
            "answer": answer}, {"Host": host, "Origin": f"http://{host}",
                         "Cookie": cookie, "X-CSRF-Token": csrf,
                         "Content-Type": "application/json"})

    def test_authenticated_exact_answer_is_audited_and_idempotent(self):
        self.assertEqual(401, self._request("GET", self._path("answer-context"))[0])
        self.assertEqual(401, self._answer("", "", "a" * 64)[0])
        wrong_cookie, _ = self._login(project_ids=[99])
        self.assertEqual(403, self._request("GET", self._path("answer-context"),
                                            headers={"Cookie": wrong_cookie})[0])
        cookie, csrf = self._login(project_ids=[self.project_id])
        status, _, context = self._request("GET", self._path("answer-context"),
                                           headers={"Cookie": cookie})
        self.assertEqual(status, 200, context)
        self.assertEqual(context["question_version"], 1)
        self.assertEqual(context["plan_artifact_id"], self.plan["artifact_id"])
        self.assertEqual(401, self._answer(cookie, "bad", context["expected_revision"])[0])
        status, _, result = self._answer(cookie, csrf, context["expected_revision"])
        self.assertEqual(status, 200, result)
        self.assertEqual(result["planning_gate"],
                         "REQUIRES_UPDATED_PLAN_AND_FRESH_REVIEW")
        self.assertEqual(self._answer(cookie, csrf, context["expected_revision"])[2],
                         result)
        row = self.company.execute(
            "SELECT * FROM project_clarification_answers WHERE answer_id=?",
            (result["answer_id"],)).fetchone()
        self.assertEqual(row["principal_id"], "human-principal:human_founder")
        self.assertEqual(row["web_receipt_id"], result["receipt_id"])
        self.assertEqual(row["answer"], "Team members only")
        self.assertIsNone(answer_for(self.company, self.project_id + 1,
                                     self.plan["planning"]["questions"][0],
                                     result["answer_id"]))
        self.assertEqual(409, self._request("GET", self._path("answer-context"),
                                            headers={"Cookie": cookie})[0])
        question = self._save_question("Who can access private tasks?", 1,
                                       status="RESOLVED", answer_id=result["answer_id"])
        self.assertIsNotNone(answer_for(self.company, self.project_id,
                                        question, result["answer_id"]))
        with harness_db.connect(self.fixture.root) as harness:
            reasons = planning_conditions(self.company, harness,
                                          self.fixture.root, self.project_id)
        self.assertNotIn("BLOCKING_CLARIFICATION_UNVERIFIED", reasons)
        self.assertIn("CURRENT_PRODUCT_PLAN_UNLINKED", reasons)

    def test_question_change_rejects_old_revision_and_old_answer(self):
        cookie, csrf = self._login(project_ids=[self.project_id])
        context = self._request("GET", self._path("answer-context"),
                                headers={"Cookie": cookie})[2]
        self._save_question("May mentors access private tasks?", 1)
        self.assertEqual(409, self._answer(cookie, csrf, context["expected_revision"])[0])
        self._save_question("Can external guests access private tasks?", 2)
        self.assertEqual(409, self._answer(cookie, csrf, context["expected_revision"])[0])
        self.assertEqual(0, self.company.execute(
            "SELECT COUNT(*) FROM project_clarification_answers").fetchone()[0])
        fresh = self._request("GET", self._path("answer-context"),
                              headers={"Cookie": cookie})[2]
        status, _, result = self._answer(cookie, csrf, fresh["expected_revision"],
                                          key="clarification_retry_654321")
        self.assertEqual(200, status, result)
        resolved = self._save_question("Can external guests access private tasks?", 3,
                                       status="RESOLVED", answer_id=result["answer_id"])
        self.assertIsNone(answer_for(self.company, self.project_id,
                                     resolved, result["answer_id"]))

    def test_internal_adapter_rejects_forged_receipt_and_answer_substitution(self):
        cookie, _ = self._login(project_ids=[self.project_id])
        token = cookie.split("=", 1)[1]
        session = self.auth.store.authenticate(token)
        context = self.adapter.context(self.project_id, "Q1")
        values = dict(project_id=self.project_id, clarification_id="Q1",
                      expected_revision=context["expected_revision"],
                      answer="Team members only",
                      idempotency_key="clarification_replay_12345",
                      session=session, auth_store=self.auth.store)
        with self.assertRaises(CommandRejected):
            self.adapter.execute(**values, web_receipt_id="wcr_forged")
        payload = {"idempotency_key": values["idempotency_key"],
                   "expected_revision": values["expected_revision"],
                   "answer": values["answer"]}
        receipt = self.auth.store.reserve_command(
            session, command_name=self.adapter.command_name,
            target_type=self.adapter.target_type,
            target_id=self.adapter.target_id(self.project_id, "Q1"),
            idempotency_key=values["idempotency_key"],
            request_hash=request_digest(self.adapter.command_name, payload),
            expected_revision=values["expected_revision"])
        with self.assertRaises(CommandRejected):
            self.adapter.execute(**{**values, "answer": "External guests too"},
                                 web_receipt_id=receipt["receipt_id"])
        self.assertEqual(0, self.company.execute(
            "SELECT COUNT(*) FROM project_clarification_answers").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
