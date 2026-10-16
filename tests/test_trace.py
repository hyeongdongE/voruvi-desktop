"""도구 실행 추적 테스트.

기록되지 않는 감사 로그는 없는 것과 같고, 실패를 기록하지 않는 감사 로그는
거짓말이다. PostToolUse 는 **성공했을 때만** 발화하므로 PostToolUseFailure 도
함께 처리하는지 확인한다.
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from harness import db, states, tasks, trace

from tests.support import TempRepo

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "post_tool_use.py"
SETTINGS = Path(__file__).resolve().parents[1] / ".claude" / "settings.json"


def payload(**overrides) -> dict:
    base = {
        "session_id": "sess-1",
        "hook_event_name": "PostToolUse",
        "tool_name": "Bash",
        "tool_use_id": "toolu_01",
        "permission_mode": "default",
        "cwd": "C:/my-first-harness",
        "tool_input": {"command": "python -m unittest discover -s tests -q"},
    }
    base.update(overrides)
    return base


class TraceRecordTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)

    def record(self, **overrides):
        return trace.record_tool_use(payload(**overrides), self.repo.root)

    def rows(self):
        return self.conn.execute("SELECT * FROM tool_trace ORDER BY id").fetchall()

    # ---------------------------------------------------------- 필수 필드

    def test_records_every_required_field(self):
        record = self.record()
        for field in ("ts", "task_id", "agent", "tool", "success", "session_id",
                      "tool_use_id", "permission_mode", "cwd", "event", "params"):
            self.assertIn(field, record, field)
        self.assertRegex(record["ts"], r"^\d{4}-\d{2}-\d{2}T")

    def test_writes_to_both_jsonl_and_sqlite(self):
        self.record()
        rows = self.rows()
        self.assertEqual(len(rows), 1)

        files = list(trace.trace_dir(self.repo.root).glob("*.jsonl"))
        self.assertEqual(len(files), 1)
        line = json.loads(files[0].read_text(encoding="utf-8").strip())
        self.assertEqual(line["tool"], "Bash")
        self.assertEqual(line["tool_use_id"], "toolu_01")

    def test_jsonl_is_one_object_per_line(self):
        for _ in range(3):
            self.record()
        text = list(trace.trace_dir(self.repo.root).glob("*.jsonl"))[0].read_text("utf-8")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        self.assertEqual(len(lines), 3)
        for line in lines:
            json.loads(line)  # 파싱 실패하면 machine-readable 이 아니다

    # ------------------------------------------------------ 성공 / 실패 구분

    def test_post_tool_use_is_recorded_as_success(self):
        self.assertTrue(self.record()["success"])
        self.assertEqual(self.rows()[0]["success"], 1)

    def test_post_tool_use_failure_is_recorded_as_failure(self):
        record = self.record(
            hook_event_name="PostToolUseFailure",
            tool_response={"error": "command not found: nope"},
        )
        self.assertFalse(record["success"])
        self.assertIn("command not found", record["error"])
        self.assertEqual(self.rows()[0]["success"], 0)

    def test_failure_error_text_is_redacted(self):
        record = self.record(
            hook_event_name="PostToolUseFailure",
            tool_response="auth failed for ghp_abcdefghijklmnopqrstuvwxyz1234567890",
        )
        self.assertNotIn("ghp_abcdefghijklmnop", record["error"])

    # ---------------------------------------------------------- agent 귀속

    def test_main_conversation_is_labeled_main(self):
        self.assertEqual(self.record()["agent"], "main")

    def test_subagent_type_is_recorded(self):
        record = self.record(agent_type="implementer", agent_id="agent-7")
        self.assertEqual(record["agent"], "implementer")
        self.assertEqual(record["agent_id"], "agent-7")

    # ------------------------------------------------------------ task 맥락

    def test_task_context_is_attached(self):
        goal_id = tasks.create_goal(self.conn, "목표")
        task_id = tasks.create_task(
            self.conn, goal_id, "작업", acceptance_criteria=["a"]
        )
        tasks.refresh_ready(self.conn, goal_id)
        tasks.start(self.conn, task_id)

        record = self.record()
        self.assertEqual(record["goal_id"], goal_id)
        self.assertEqual(record["task_id"], task_id)
        self.assertEqual(record["task_status"], states.RUNNING)
        self.assertEqual(record["attempt"], 1)

    def test_no_active_goal_is_not_an_error(self):
        record = self.record()
        self.assertIsNone(record["task_id"])

    # ------------------------------------------------------------- redaction

    def test_secrets_in_command_are_not_stored(self):
        secret = "ghp_abcdefghijklmnopqrstuvwxyz1234567890"
        self.record(tool_input={"command": f"git push https://{secret}@github.com/a/b"})
        stored = self.rows()[0]["params"]
        self.assertNotIn(secret, stored)
        self.assertIn("REDACTED", stored)

        raw = list(trace.trace_dir(self.repo.root).glob("*.jsonl"))[0].read_text("utf-8")
        self.assertNotIn(secret, raw)

    def test_file_content_is_not_stored_only_its_size(self):
        """Write 의 content 를 통째로 남기면 로그가 소스 사본이 된다."""
        self.record(
            tool_name="Write",
            tool_input={"file_path": "a.py", "content": "SECRET_LOOKING_BODY" * 50},
        )
        stored = self.rows()[0]["params"]
        self.assertNotIn("SECRET_LOOKING_BODY", stored)
        self.assertIn("content_bytes", stored)

    # ---------------------------------------------------------- 잡음 제거

    def test_untracked_tools_are_skipped(self):
        for tool in ["Read", "Grep", "Glob", "TodoWrite"]:
            with self.subTest(tool=tool):
                self.assertIsNone(self.record(tool_name=tool))
        self.assertEqual(self.rows(), [])

    def test_subagent_task_tool_is_tracked(self):
        record = self.record(
            tool_name="Task", tool_input={"subagent_type": "reviewer", "prompt": "x"}
        )
        self.assertEqual(record["params"]["subagent_type"], "reviewer")
        self.assertNotIn("prompt", record["params"])

    # ------------------------------------------------------------- 견고성

    def test_never_raises_on_garbage_payload(self):
        for bad in [{}, {"tool_name": "Bash"}, {"tool_name": "Bash", "tool_input": None}]:
            with self.subTest(payload=bad):
                trace.record_tool_use(bad, self.repo.root)  # 예외가 없으면 통과


class TraceHookScriptTest(unittest.TestCase):
    """실제 훅 스크립트가 어떤 입력에도 exit 0 인지 확인한다."""

    def run_hook(self, text: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(HOOK)], input=text, text=True, capture_output=True
        )

    def test_exits_zero_on_valid_payload(self):
        self.assertEqual(self.run_hook(json.dumps(payload())).returncode, 0)

    def test_exits_zero_on_malformed_input(self):
        self.assertEqual(self.run_hook("not json").returncode, 0)

    def test_exits_zero_on_empty_input(self):
        self.assertEqual(self.run_hook("").returncode, 0)

    def test_never_writes_to_stdout(self):
        """PostToolUse 훅의 stdout 은 판정으로 해석될 수 있다. 조용해야 한다."""
        self.assertEqual(self.run_hook(json.dumps(payload())).stdout.strip(), "")


class SettingsWiringTest(unittest.TestCase):
    """설정이 실제로 두 이벤트를 모두 걸고 있는지 확인한다.

    PostToolUse 만 걸면 성공만 기록된다 — 이 테스트가 그 회귀를 잡는다.
    """

    def setUp(self):
        self.settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
        self.hooks = self.settings["hooks"]

    def test_both_post_tool_events_are_registered(self):
        for event in ("PostToolUse", "PostToolUseFailure"):
            self.assertIn(event, self.hooks, f"{event} 가 등록돼 있지 않다")

    def test_both_point_at_the_same_script(self):
        def script(event):
            return self.hooks[event][0]["hooks"][0]["args"][0]

        self.assertEqual(script("PostToolUse"), script("PostToolUseFailure"))
        self.assertTrue(script("PostToolUse").endswith("post_tool_use.py"))

    def test_pre_tool_use_and_stop_are_registered(self):
        self.assertIn("PreToolUse", self.hooks)
        self.assertIn("Stop", self.hooks)

    def test_hooks_use_project_dir_placeholder(self):
        """상대 경로는 cwd 가 바뀌면 깨진다. Claude Code 가 치환하는 자리표시자를 쓴다."""
        for event, entries in self.hooks.items():
            for entry in entries:
                for hook in entry["hooks"]:
                    with self.subTest(event=event):
                        self.assertTrue(
                            hook["args"][0].startswith("${CLAUDE_PROJECT_DIR}"),
                            f"{event}: {hook['args'][0]}",
                        )

    def test_constitution_files_are_denied_in_permissions(self):
        """Hard Constraint 는 Permissions 와 Hook 두 층에 모두 있어야 한다."""
        deny = " ".join(self.settings["permissions"]["deny"])
        for path in ("harness/policy.py", "harness/guard.py", "harness/gate.py",
                     "harness/validate.py", "harness/fingerprint.py",
                     ".claude/hooks/", ".claude/settings.json"):
            with self.subTest(path=path):
                self.assertIn(path, deny)


if __name__ == "__main__":
    unittest.main()
