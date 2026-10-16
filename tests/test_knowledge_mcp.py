"""Knowledge MCP 서버 — 어느 AI 든 같은 브레인, 같은 규칙, 후보까지만."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest

from knowledge import mcp
from knowledge.gateway import Gateway

from tests.knowledge_fixtures import REPO
from tests.test_knowledge_harvest import HarvestCase, lesson


class McpCase(HarvestCase):
    def setUp(self):
        super().setUp()
        self.task(1)
        self.server = mcp.BrainServer(lambda: Gateway(
            REPO, vault=self.vault_path, db_path=self.db_path,
            company_session_id="cs_test"), db_path=self.db_path)
        self.init("Cursor")

    def init(self, client: str) -> dict:
        return self.request("initialize", {"protocolVersion": "2025-06-18",
                                           "clientInfo": {"name": client}})

    def request(self, method: str, params: dict | None = None) -> dict:
        reply = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": method,
                                    "params": params or {}})
        return reply.get("result", reply.get("error"))

    def call(self, name: str, **arguments) -> dict:
        return self.request("tools/call", {"name": name, "arguments": arguments})


class ProtocolTest(McpCase):
    def test_initialize_negotiates_version_and_identifies_client(self):
        result = self.init("claude-code")
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertEqual(result["serverInfo"]["name"], mcp.SERVER_NAME)
        self.assertIn("candidate", result["instructions"])
        self.assertEqual(self.server.provider, "claude")
        self.init("codex-mcp-client")
        self.assertEqual(self.server.provider, "codex")
        self.init("Cursor")
        self.assertEqual((self.server.provider, self.server.writer),
                         ("external", "mcp:Cursor"))

    def test_unknown_protocol_version_falls_back_to_supported(self):
        result = self.request("initialize", {"protocolVersion": "1999-01-01"})
        self.assertIn(result["protocolVersion"], mcp.SUPPORTED_PROTOCOLS)

    def test_notifications_get_no_reply(self):
        self.assertIsNone(self.server.handle({"jsonrpc": "2.0",
                                              "method": "notifications/initialized"}))

    def test_unknown_method_is_a_protocol_error(self):
        self.assertEqual(self.request("sampling/createMessage")["code"], -32601)

    def test_no_tool_can_change_lifecycle(self):
        names = [t["name"] for t in self.request("tools/list")["tools"]]
        for name in names:
            for word in mcp.FORBIDDEN_TOOL_WORDS:
                self.assertNotIn(word, name)
        self.assertEqual(self.call("brain_promote", candidate_id="x")["code"], -32602)

    def test_stdio_loop_keeps_stdout_pure_json(self):
        stdin = io.StringIO("not json\n" + json.dumps(
            {"jsonrpc": "2.0", "id": 7, "method": "ping"}) + "\n\n")
        stdout = io.StringIO()
        mcp.serve(self.server, stdin, stdout)
        lines = stdout.getvalue().splitlines()
        self.assertEqual(json.loads(lines[0])["error"]["code"], -32700)
        self.assertEqual(json.loads(lines[1]), {"jsonrpc": "2.0", "id": 7, "result": {}})

    def test_cli_entry_speaks_mcp_over_stdio(self):
        done = subprocess.run(
            [sys.executable, "-m", "company", "knowledge", "--vault",
             str(self.vault_path), "--db", str(self.db_path), "mcp"],
            input=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                              "params": {"clientInfo": {"name": "t"}}}) + "\n",
            cwd=REPO, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        reply = json.loads(done.stdout.splitlines()[0])
        self.assertEqual(reply["result"]["serverInfo"]["name"], mcp.SERVER_NAME)


class ToolTest(McpCase):
    def test_propose_worthy_lesson_becomes_validated_candidate_only(self):
        result = self.call("brain_propose_lesson", **lesson())
        self.assertFalse(result["isError"], result)
        payload = result["structuredContent"]
        self.assertEqual(payload["status"], "CANDIDATE_CREATED")
        [candidate] = self.candidates()
        self.assertEqual((candidate["status"], candidate["writer"],
                          candidate["provider"]),
                         ("VALIDATED", "mcp:Cursor", "external"))
        self.assertEqual([e for e in self.gateway.index()["entries"]
                          if e["type"] == "experience"], [])

    def test_generic_lesson_is_rejected_by_the_same_gate(self):
        payload = self.call("brain_propose_lesson", **lesson(
            lesson="Testing is important always and everywhere ok"))["structuredContent"]
        self.assertEqual(payload["decisions"][0]["verdict"], "NOISE")
        self.assertEqual(self.candidates(), [])

    def test_resubmission_is_idempotent(self):
        self.call("brain_propose_lesson", **lesson())
        again = self.call("brain_propose_lesson", **lesson())["structuredContent"]
        self.assertEqual(again["status"], "ALREADY_PROCESSED")
        self.assertEqual(len(self.candidates()), 1)

    def test_same_lesson_from_another_ai_is_a_duplicate(self):
        self.call("brain_propose_lesson", **lesson())
        self.init("codex")
        other = self.call("brain_propose_lesson", **lesson(
            title="Proxy identity needs provenance"))["structuredContent"]
        self.assertEqual(other["decisions"][0]["relation"], "DUPLICATE")
        self.assertEqual(len(self.candidates()), 1)

    def test_propose_note_cannot_supersede(self):
        result = self.call("brain_propose_note", content="---\nid: x\n---\n# x\n",
                           reason="r", kind="supersede")
        self.assertTrue(result["isError"])

    def test_propose_note_goes_through_validation(self):
        from tests.knowledge_fixtures import note_text
        payload = self.call("brain_propose_note", content=note_text("mcp-note"),
                            reason="from another AI", kind="new")["structuredContent"]
        self.assertTrue(payload["validated"], payload)
        self.assertEqual(payload["approval"], "human only")

    def test_secret_is_refused(self):
        result = self.call("brain_propose_lesson", **lesson(
            observed_facts=["password: hunter2hunter2 appeared in logs"]))
        self.assertNotIn("hunter2", json.dumps(result))
        self.assertEqual(self.candidates(), [])

    def test_oversized_proposal_is_refused(self):
        result = self.call("brain_propose_lesson",
                           **lesson(problem="x" * (mcp.MAX_CONTENT_BYTES + 1)))
        self.assertTrue(result["isError"])

    def test_working_set_and_reuse_record_the_client(self):
        self.call("brain_propose_lesson", **lesson())
        ws = self.call("brain_working_set",
                       task="same-host reverse proxy authentication identity",
                       task_id=5)["structuredContent"]
        [exp] = [i for i in ws["items"] if i["kind"] == "knowledge_experience"]
        self.assertEqual(exp["value"]["lifecycle"], "validated-candidate")
        mark = self.call("brain_mark_reuse", stage="REFERENCED",
                         candidate_id=exp["value"]["candidate_id"], task_id=5,
                         reason="followed the ingress rule")["structuredContent"]
        self.assertEqual(mark["recorded"], 1)
        consumers = {r[0] for r in self.rows("SELECT consumer FROM knowledge_reuse")}
        self.assertEqual(consumers, {"mcp:Cursor"})

    def test_read_only_tools(self):
        self.canonical("provider-note")
        self.assertEqual(self.call("brain_read", note_id="provider-note")
                         ["structuredContent"]["note_id"], "provider-note")
        self.assertFalse(self.call("brain_search", query="provider note")["isError"])
        self.assertIn("pending", self.call("brain_candidates")["structuredContent"])
        self.assertTrue(self.call("brain_learned", days=7)["structuredContent"]
                        ["available"])
        self.assertTrue(self.call("brain_status")["structuredContent"]["brain"]
                        ["available"])

    def test_missing_argument_is_a_tool_error_not_a_crash(self):
        self.assertTrue(self.call("brain_search")["isError"])


if __name__ == "__main__":
    unittest.main()
