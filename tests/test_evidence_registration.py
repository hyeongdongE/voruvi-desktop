"""Evidence registration — the sanctioned CLI surface for provenance.

Producing an Evidence artifact and registering it used to be reachable by
different means. The artifact is an ordinary file write; `Store.add_evidence`
was callable only from Python. An operator who would not bypass the
state-tamper guard could therefore finish half the job, and the artifact stayed
invisible to every official Evidence query.

These tests bind the sanctioned path end to end, through the real CLI in a real
subprocess — a method call alone would not prove that an operator can do this
without arbitrary Python.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from company_session.store import (
    EvidenceConflict, MissingEvidence, SessionStore, StaleState,
)

REPO = Path(__file__).resolve().parents[1]


class EvidenceRegistrationTest(unittest.TestCase):
    """Isolated repository, isolated state DB. The real Vault is never used."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="evidence-register-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "README.md").write_text("baseline\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "base"],
                       cwd=self.root, check=True)
        self.store = SessionStore(self.root)
        created = self.store.create("register evidence", provider="codex")
        self.sid = created["session"]["company_session_id"]

    # ------------------------------------------------------------- 편의

    def version(self) -> int:
        return self.store.bootstrap(self.sid)["session"]["state_version"]

    def artifact(self, name: str = "_workspace/context/ev.json",
                 **payload) -> str:
        body = {"subject": "observed thing", "producer": "claude", **payload}
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        return name

    def digest(self, relative: str) -> str:
        return hashlib.sha256(
            (self.root / relative).read_bytes()).hexdigest()

    def cli(self, *args: str) -> tuple[int, dict]:
        """Run the real operator command in a real subprocess."""
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        done = subprocess.run(
            [sys.executable, "-m", "company", "session", *args],
            cwd=REPO, env=env, capture_output=True, text=True, timeout=120)
        stream = done.stdout.strip() or done.stderr.strip()
        try:
            return done.returncode, json.loads(stream)
        except ValueError:
            return done.returncode, {"raw": stream}

    def register(self, relative: str, **over) -> tuple[int, dict]:
        args = {"--session": self.sid, "--root": str(self.root),
                "--artifact": relative, "--provider": "claude",
                "--status": "VERIFIED", "--version": str(self.version())}
        args.update(over)
        flat: list[str] = []
        root = args.pop("--root")
        for key, value in args.items():
            flat += [key, str(value)]
        return self.cli("--root", root, "evidence-register", *flat)

    def rows(self, relative: str) -> list[dict]:
        return self.store.evidence_for_artifact(relative)

    # ------------------------------------------------------------------ E1

    def test_e1_valid_artifact_is_registered(self):
        relative = self.artifact()
        code, out = self.register(relative)
        self.assertEqual(code, 0, out)
        self.assertFalse(out["already_registered"])
        self.assertTrue(out["evidence_id"].startswith("ev_"))
        self.assertEqual(len(self.rows(relative)), 1)

    # ------------------------------------------------------------------ E2

    def test_e2_official_query_reads_it_back(self):
        """등록 성공을 INSERT 성공만으로 판단하지 않는다."""
        relative = self.artifact()
        _code, out = self.register(relative)
        row, = self.rows(relative)
        self.assertEqual(row["evidence_id"], out["evidence_id"])
        self.assertEqual(row["company_session_id"], self.sid)
        self.assertEqual(row["path"], relative)
        self.assertEqual(row["artifact_hash"], self.digest(relative))
        self.assertEqual(row["status"], "VERIFIED")
        self.assertEqual(row["provider"], "claude")

    # ------------------------------------------------------------------ E3

    def test_e3_missing_artifact_is_refused(self):
        code, out = self.register("_workspace/context/nope.json")
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "MISSING_EVIDENCE")
        self.assertEqual(self.rows("_workspace/context/nope.json"), [])

    def test_e3_directory_is_not_an_artifact(self):
        (self.root / "_workspace/context").mkdir(parents=True)
        code, out = self.register("_workspace/context")
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "MISSING_EVIDENCE")

    def test_e3_artifact_outside_the_repository_is_refused(self):
        outside = Path(self.tmp.name).parent / "outside-evidence.json"
        outside.write_text("{}\n", encoding="utf-8")
        self.addCleanup(outside.unlink)
        code, out = self.register(str(outside))
        self.assertEqual(code, 1)
        self.assertIn("outside repository", out["detail"])

    # ------------------------------------------------------------------ E4

    def test_e4_malformed_artifact_is_refused_when_it_names_another_session(self):
        """자기를 설명하는 artifact 가 다른 session 을 주장하면 거부한다."""
        relative = self.artifact(company_session_id="cs_someone_else")
        code, out = self.register(relative)
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "EVIDENCE_CONFLICT")
        self.assertEqual(self.rows(relative), [])

    def test_e4_non_json_artifact_is_still_allowed(self):
        """기존 semantics 는 JSON 을 요구하지 않는다 — .txt 도 Evidence 다."""
        path = self.root / "evidence.txt"
        path.write_text("observed\n", encoding="utf-8")
        code, out = self.register("evidence.txt")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.rows("evidence.txt")), 1)

    # ------------------------------------------------------------------ E5

    def test_e5_same_registration_twice_makes_one_row(self):
        relative = self.artifact()
        first_code, first = self.register(relative)
        second_code, second = self.register(relative)
        self.assertEqual((first_code, second_code), (0, 0), second)
        self.assertFalse(first["already_registered"])
        self.assertTrue(second["already_registered"])
        self.assertEqual(second["evidence_id"], first["evidence_id"])
        self.assertEqual(len(self.rows(relative)), 1)

    def test_e5_idempotent_replay_does_not_bump_state_version(self):
        relative = self.artifact()
        self.register(relative)
        settled = self.version()
        self.register(relative)
        self.assertEqual(self.version(), settled)

    # ------------------------------------------------------------------ E6

    def test_e6_conflicting_provenance_is_refused(self):
        relative = self.artifact()
        _code, first = self.register(relative)
        code, out = self.register(relative, **{"--status": "REWORK_REQUIRED"})
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "EVIDENCE_CONFLICT")
        self.assertIn("status", out["detail"])
        row, = self.rows(relative)
        self.assertEqual(row["evidence_id"], first["evidence_id"])
        self.assertEqual(row["status"], "VERIFIED")

    def test_e6_changed_artifact_bytes_are_a_conflict(self):
        """같은 경로인데 내용이 달라졌으면 조용히 덮어쓰지 않는다."""
        relative = self.artifact()
        _code, first = self.register(relative)
        (self.root / relative).write_text('{"subject": "rewritten"}\n',
                                          encoding="utf-8")
        code, out = self.register(relative)
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "EVIDENCE_CONFLICT")
        self.assertIn("artifact_hash", out["detail"])
        self.assertEqual(len(self.rows(relative)), 1)
        self.assertEqual(self.rows(relative)[0]["evidence_id"],
                         first["evidence_id"])

    def test_e6_conflicting_provider_is_refused(self):
        relative = self.artifact()
        self.register(relative)
        code, out = self.register(relative, **{"--provider": "codex"})
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "EVIDENCE_CONFLICT")
        self.assertEqual(len(self.rows(relative)), 1)

    # ------------------------------------------------------------------ E7

    def test_e7_session_mismatch_is_refused(self):
        relative = self.artifact(company_session_id=self.sid)
        code, out = self.register(relative, **{"--session": "cs_not_here"})
        self.assertEqual(code, 1)
        self.assertEqual(self.rows(relative), [])

    def test_e7_matching_declared_session_is_accepted(self):
        relative = self.artifact(company_session_id=self.sid)
        code, out = self.register(relative)
        self.assertEqual(code, 0, out)

    def test_e7_stale_version_is_refused(self):
        """낙관적 동시성은 Evidence 등록에도 그대로 걸린다."""
        relative = self.artifact()
        code, out = self.register(relative, **{"--version": self.version() - 1})
        self.assertEqual(code, 1)
        self.assertEqual(out["error"], "STALE_STATE")
        self.assertEqual(self.rows(relative), [])

    # ------------------------------------------------------------------ E8

    def test_e8_cli_never_writes_to_the_provenance_table(self):
        """CLI 가 provenance 표를 직접 고치지 않는다 — 소스로 단언한다."""
        source = (REPO / "company_session/cli.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value.upper()
                for verb in ("INSERT INTO", "UPDATE ", "DELETE FROM",
                             "SELECT "):
                    self.assertNotIn(verb, text, f"SQL in CLI: {node.value!r}")
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, ("execute", "executescript",
                                             "executemany"),
                                 "CLI reaches the DB directly")
        self.assertNotIn("sqlite3", source)

    # ------------------------------------------------------------------ E9

    def test_e9_registration_delegates_to_add_evidence(self):
        """CLI path 가 기존 Store method 를 실제로 호출한다."""
        seen: list[dict] = []
        original = SessionStore.add_evidence

        def spy(self, sid, **kwargs):
            seen.append({"sid": sid, **kwargs})
            return original(self, sid, **kwargs)

        SessionStore.add_evidence = spy
        self.addCleanup(setattr, SessionStore, "add_evidence", original)
        relative = self.artifact()
        self.store.register_evidence(
            self.sid, artifact_path=relative, provider="claude",
            producer="claude", status="VERIFIED",
            expected_version=self.version())
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["artifact_path"], relative)
        self.assertEqual(seen[0]["status"], "VERIFIED")

    def test_e9_store_does_not_duplicate_registration_sql(self):
        """register_evidence 는 provenance 에 직접 INSERT 하지 않는다."""
        source = (REPO / "company_session/store.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        target = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef)
                      and n.name == "register_evidence")
        body = ast.get_source_segment(source, target) or ""
        self.assertNotIn("INSERT", body.upper())
        self.assertIn("self.add_evidence(", body)

    # ----------------------------------------------------------------- E10

    def test_e10_artifact_is_byte_identical_after_registration(self):
        relative = self.artifact()
        before = (self.root / relative).read_bytes()
        self.register(relative)
        self.assertEqual((self.root / relative).read_bytes(), before)

    def test_e10_refused_registration_also_leaves_the_artifact_alone(self):
        relative = self.artifact(company_session_id="cs_someone_else")
        before = (self.root / relative).read_bytes()
        self.register(relative)
        self.assertEqual((self.root / relative).read_bytes(), before)

    # ----------------------------------------------------------------- E11

    def test_e11_registration_does_not_rewrite_checkpoint_history(self):
        relative = self.artifact()
        cp = self.store.checkpoint(
            self.sid, provider="codex", phase="before",
            summary={"completed": [], "current": "x", "next": [],
                     "decisions": [], "changed_files": [],
                     "tests": {"result": "pass"}, "failures": [],
                     "blockers": [], "company_session_state": "ACTIVE",
                     "provider_state": "COMPLETED"},
            expected_version=self.version())
        self.register(relative)
        after = self.store.bootstrap(self.sid)["latest_checkpoint"]
        self.assertEqual(after["checkpoint_id"], cp["checkpoint_id"])
        self.assertEqual(after["phase"], "before")
        self.assertEqual(after["state_version"], cp["state_version"])

    # ----------------------------------------------------------------- E12

    def test_e12_command_runs_as_an_ordinary_operator_command(self):
        """arbitrary Python 도, raw DB 접근도 없이 끝난다."""
        relative = self.artifact()
        code, out = self.register(relative)
        self.assertEqual(code, 0, out)
        self.assertIn("evidence_id", out)

    # ----------------------------------------------------------------- E13

    def test_e13_both_providers_register_identically(self):
        shapes = {}
        for provider in ("codex", "claude"):
            relative = self.artifact(f"_workspace/context/ev-{provider}.json",
                                     producer=provider)
            code, out = self.register(relative, **{"--provider": provider})
            self.assertEqual(code, 0, out)
            row, = self.rows(relative)
            shapes[provider] = {k: v for k, v in row.items()
                                if k not in ("evidence_id", "created_at",
                                             "provider", "producer",
                                             "artifact_hash", "path")}
        self.assertEqual(shapes["codex"], shapes["claude"])

    def test_e13_no_provider_branch_in_the_registration_path(self):
        source = (REPO / "company_session/store.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        target = next(n for n in ast.walk(tree)
                      if isinstance(n, ast.FunctionDef)
                      and n.name == "register_evidence")
        body = (ast.get_source_segment(source, target) or "").lower()
        self.assertNotIn('"codex"', body)
        self.assertNotIn('"claude"', body)

    # ----------------------------------------------------------------- E14

    def test_e14_existing_evidence_query_is_unaffected(self):
        """add_evidence 로 직접 넣은 기존 행도 그대로 보인다."""
        path = self.root / "legacy.txt"
        path.write_text("legacy\n", encoding="utf-8")
        legacy_id, _ = self.store.add_evidence(
            self.sid, task_id=None, run_id=None, provider="codex",
            producer="codex", artifact_path="legacy.txt", validator=None,
            status="PRODUCED", expected_version=self.version())
        relative = self.artifact()
        self.register(relative)
        self.assertEqual([r["evidence_id"] for r in self.rows("legacy.txt")],
                         [legacy_id])
        self.assertEqual(self.rows("legacy.txt")[0]["status"], "PRODUCED")

    def test_e14_a_second_artifact_gets_its_own_row(self):
        first = self.artifact("_workspace/context/one.json", subject="one")
        second = self.artifact("_workspace/context/two.json", subject="two")
        self.register(first)
        self.register(second)
        self.assertEqual(len(self.rows(first)), 1)
        self.assertEqual(len(self.rows(second)), 1)
        self.assertNotEqual(self.rows(first)[0]["evidence_id"],
                            self.rows(second)[0]["evidence_id"])

    # --------------------------------------------------- store-level errors

    def test_store_raises_typed_errors(self):
        with self.assertRaises(MissingEvidence):
            self.store.register_evidence(
                self.sid, artifact_path="gone.json", provider="codex",
                producer="codex", status="PASS",
                expected_version=self.version())
        relative = self.artifact()
        self.store.register_evidence(
            self.sid, artifact_path=relative, provider="codex",
            producer="codex", status="PASS", expected_version=self.version())
        with self.assertRaises(EvidenceConflict):
            self.store.register_evidence(
                self.sid, artifact_path=relative, provider="codex",
                producer="codex", status="NOT_RUN",
                expected_version=self.version())
        with self.assertRaises(StaleState):
            self.store.register_evidence(
                self.artifact("_workspace/context/other.json") and self.sid,
                artifact_path="_workspace/context/other.json",
                provider="codex", producer="codex", status="PASS",
                expected_version=self.version() - 1)
