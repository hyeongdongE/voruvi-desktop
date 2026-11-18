"""Continuous Organizational Learning — Harvest · Typed Experience · Working Set."""

from __future__ import annotations

import ast
import json
import sqlite3
import threading
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path

from company_session.store import SCHEMA as SESSION_SCHEMA
from context_efficiency.models import ContextRequest, ContextTier
from context_efficiency.planner import ContextPlanner
from harness import db as harness_db
from knowledge import experience, growth, harvest, schema
from knowledge.semantic_extraction import TaskSemanticExtractor
from knowledge.context import compile_working_set, record_reuse_events
from knowledge.errors import SchemaViolation
from knowledge.gateway import Gateway

from tests.knowledge_fixtures import REPO, KnowledgeCase, note_text

SID = "cs_test"


def lesson(**overrides) -> dict:
    base = {
        "type": "SECURITY_BOUNDARY",
        "title": "Reverse proxy identity needs ingress provenance",
        "problem": "Web operator authentication trusted a proxy identity header.",
        "observed_facts": [
            "A process on the same host could send the identity header directly "
            "to the backend port."],
        "lesson": "Reverse proxy identity assertions must be combined with proof "
                  "that the request arrived through the trusted ingress socket.",
        "applies_when": ["authentication is delegated to a same-host reverse proxy"],
        "does_not_apply_when": [
            "identity is a cryptographically signed end-to-end assertion"],
        "task_refs": [1],
    }
    base.update(overrides)
    return base


class HarvestCase(KnowledgeCase):
    """Vault + ledger + (같은 DB 파일에) Harness·Company 표."""

    def setUp(self):
        super().setUp()
        conn = sqlite3.connect(self.db_path)
        conn.executescript(harness_db.SCHEMA)
        conn.executescript(SESSION_SCHEMA)
        conn.execute("INSERT INTO goals VALUES(1,'g','active','2026-09-01','2026-09-01')")
        conn.execute("INSERT INTO company_sessions VALUES(?,?,?,?,?,?,?)",
                     (SID, 1, "goal", "ACTIVE", 1, "2026-09-01", "2026-09-01"))
        conn.commit()
        conn.close()
        self.clock_now = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)
        self._checkpoints = 0

    def sql(self, statement: str, params=()) -> None:
        conn = sqlite3.connect(self.db_path)
        conn.execute(statement, params)
        conn.commit()
        conn.close()

    def rows(self, statement: str, params=()) -> list[tuple]:
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(statement, params).fetchall()
        finally:
            conn.close()

    def task(self, task_id: int, status: str = "COMPLETED", *,
             blocked_reason: str | None = None) -> None:
        self.sql("INSERT INTO tasks(id,goal_id,objective,status,acceptance_criteria,"
                 "validation_requirements,blocked_reason,created_at,updated_at) "
                 "VALUES(?,1,'objective',?,'[]','{}',?,'2026-09-20','2026-09-20')",
                 (task_id, status, blocked_reason))
        self.sql("INSERT INTO transitions(task_id,from_status,to_status,actor,"
                 "created_at) VALUES(?,?,?,?,?)",
                 (task_id, "REVIEWING", status, "orchestrator",
                  "2026-09-20T00:00:00+00:00"))

    def run_row(self, task_id: int, result: str, kind: str = "test") -> None:
        self.sql("INSERT INTO runs(task_id,kind,result,fingerprint,created_at) "
                 "VALUES(?,?,?,?,?)", (task_id, kind, result, "f",
                                       "2026-09-20T00:00:00+00:00"))

    def checkpoint(self, *, lessons=None, failures=(), decisions=()) -> str:
        self._checkpoints += 1
        cid = f"cp_{self._checkpoints:04d}"
        summary = {"completed": [], "current": "c", "next": [],
                   "decisions": list(decisions), "changed_files": [],
                   "tests": {}, "failures": list(failures), "blockers": [],
                   "company_session_state": "ACTIVE", "provider_state": "COMPLETED"}
        if lessons is not None:
            summary["lessons"] = lessons
        self.sql("INSERT INTO company_checkpoints VALUES(?,?,?,?,?,?,?,?)",
                 (cid, SID, "claude", "phase", json.dumps(summary),
                  json.dumps({"head": "a" * 40}), 1,
                  f"2026-09-21T00:00:{self._checkpoints:02d}+00:00"))
        return cid

    def harvester(self, **kwargs) -> harvest.Harvester:
        return harvest.Harvester(self.gateway, clock=lambda: self.clock_now, **kwargs)

    def candidates(self) -> list[dict]:
        return [c for c in self.gateway.candidates() if c["type"] == "experience"]


# ====================================================================== Harvest

class HarvestTest(HarvestCase):
    def test_bounded_semantic_extractor_uses_canonical_refs_and_rejects_bad_output(self):
        source = harvest.SourceRecord(
            "task", "1", "f", {"task_id": 1, "objective": "Fix React API boundary",
                               "status": "COMPLETED", "blocked_reason": "",
                               "required_capability": "frontend.development",
                               "stack_profile": "react-ts",
                               "runs": [{"id": 7, "kind": "test", "result": "fail",
                                         "command": "engineering-quality:conventions"}],
                               "findings": [{"id": 3, "run_id": 7,
                                             "evidence": json.dumps({
                                                 "check_name": "conventions",
                                                 "rule": "API_CLIENT_BOUNDARY"})}],
                               "resolutions": []})
        calls = []
        def runner(prompt, timeout):
            calls.append((prompt, timeout))
            raw = lesson(
                type="TEST_PATTERN", title="Use the React API client boundary",
                problem="A feature component called fetch directly.",
                observed_facts=["The convention check rejected direct fetch."],
                lesson="React feature components should call the API client rather than fetch directly.",
                applies_when=["React feature components call backend APIs"],
                does_not_apply_when=["server-only Java code"])
            return json.dumps({"lessons": [{key: raw[key] for key in (
                "type", "title", "problem", "observed_facts", "lesson",
                "applies_when", "does_not_apply_when")}]})
        [proposed] = TaskSemanticExtractor(runner)(source)
        self.assertEqual(proposed["task_refs"], [1])
        self.assertEqual(proposed["run_refs"], [7])
        self.assertEqual(proposed["quality_rule"], "API_CLIENT_BOUNDARY")
        self.assertEqual(proposed["role"], "frontend.development")
        self.assertEqual(proposed["stack_profile"], "react-ts")
        self.assertIn("TASK RECORD", calls[0][0])
        self.assertEqual(TaskSemanticExtractor(lambda *_: '{"lessons": []}')(source), [])
        with self.assertRaisesRegex(ValueError, "not JSON"):
            TaskSemanticExtractor(lambda *_: "not json")(source)
        with self.assertRaisesRegex(ValueError, "unsupported fields"):
            TaskSemanticExtractor(lambda *_: json.dumps({
                "lessons": [{"task_refs": [999]}]}))(source)

    def test_semantic_backlog_reopens_only_with_explicit_extractor(self):
        self.task(1, "BLOCKED", blocked_reason="API client convention failed")
        first = self.harvester().run(kinds=("task",))
        self.assertEqual(first.processed[0]["status"], "NEEDS_SEMANTIC_EXTRACTION")
        self.assertEqual(self.harvester().run(kinds=("task",)).already_processed, 1)
        extracted = self.harvester(extractors={
            "task": lambda source: [lesson(
                type="TEST_PATTERN", title="Use the React API client boundary",
                problem="A feature component called fetch directly.",
                observed_facts=["The canonical convention check rejected direct fetch."],
                lesson="React feature components should call the API client rather than fetch directly.",
                applies_when=["React feature components call backend APIs"],
                does_not_apply_when=["server-only Java code"],
                task_refs=[int(source.ref)])]
        }).run(kinds=("task",))
        self.assertEqual(extracted.processed[0]["status"], "CANDIDATE_CREATED")
        self.assertEqual(len(self.candidates()), 1)
        self.assertEqual(self.harvester().run(kinds=("task",)).already_processed, 1)

    def test_empty_semantic_extraction_does_not_retry_forever(self):
        self.task(1, "BLOCKED", blocked_reason="review found no reusable fix")
        self.harvester().run(kinds=("task",))
        calls = []
        def no_lesson(source):
            calls.append(source.ref)
            return []
        worker = self.harvester(extractors={"task": no_lesson})
        result = worker.run(kinds=("task",))
        self.assertEqual(result.processed[0]["status"], "NO_REUSABLE_KNOWLEDGE")
        self.assertEqual(worker.run(kinds=("task",)).already_processed, 1)
        self.assertEqual(calls, ["1"])

    def test_eligible_lesson_becomes_validated_candidate_not_canonical(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        report = self.harvester().run()
        self.assertEqual(report.to_dict()["processed_by_status"],
                         {"CANDIDATE_CREATED": 1, "NO_REUSABLE_KNOWLEDGE": 1})
        [candidate] = self.candidates()
        self.assertEqual(candidate["status"], "VALIDATED")
        self.assertEqual(candidate["writer"], harvest.WRITER)
        self.assertEqual(candidate["task_id"], 1)
        # 거둔 쪽은 승격하지 않는다
        self.assertEqual(self.gateway.index()["entries"],
                         [e for e in self.gateway.index()["entries"]
                          if e["type"] != "experience"])

    def test_trivial_work_produces_no_knowledge(self):
        self.task(1)
        self.run_row(1, "pass")
        self.checkpoint()
        result = self.harvester().run().to_dict()
        self.assertEqual(result["processed_by_status"], {"NO_REUSABLE_KNOWLEDGE": 2})
        self.assertEqual(self.candidates(), [])

    def test_evidence_less_lesson_is_noise(self):
        self.checkpoint(lessons=[lesson(task_refs=[])])
        [entry] = self.harvester().run().processed
        [decision] = entry["decisions"]
        self.assertEqual(decision["verdict"], "NOISE")
        self.assertIn("EVIDENCE_BACKED", decision["failed"])
        self.assertEqual(self.candidates(), [])

    def test_unresolvable_reference_is_not_evidence(self):
        self.checkpoint(lessons=[lesson(task_refs=[999], evidence_refs=["ev_nope"])])
        [entry] = self.harvester().run().processed
        self.assertIn("EVIDENCE_BACKED", entry["decisions"][0]["failed"])

    def test_rerun_is_idempotent(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        self.harvester().run()
        again = self.harvester().run()
        self.assertEqual(again.processed, [])
        self.assertEqual(again.already_processed, 2)
        self.assertEqual(len(self.candidates()), 1)

    def test_changed_task_evidence_is_a_new_harvest_revision(self):
        self.task(1)
        self.harvester().run(kinds=("task",))
        self.run_row(1, "pass")
        second = self.harvester().run(kinds=("task",))
        self.assertEqual(len(second.processed), 1)
        refs = self.rows("SELECT source_ref FROM knowledge_harvests "
                         "WHERE source_kind='task'")
        self.assertEqual(refs, [("1",), ("1",)])

    def test_duplicate_lesson_from_another_source_is_detected(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        self.checkpoint(lessons=[lesson(title="Same lesson, other words in title")])
        report = self.harvester().run(kinds=("checkpoint",))
        second = report.processed[1]["decisions"][0]
        self.assertEqual(second["relation"], "DUPLICATE")
        self.assertEqual(second["verdict"], "NOISE")
        self.assertEqual(len(self.candidates()), 1)

    def test_near_duplicate_of_canonical_is_kept_as_explicit_relation(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        self.harvester().run(kinds=("checkpoint",))
        [first] = self.candidates()
        self.gateway.promote(first["candidate_id"])
        near = lesson(lesson=lesson()["lesson"] + " This also covers health checks.")
        self.checkpoint(lessons=[near])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        decision = entry["decisions"][0]
        self.assertEqual(decision["relation"], "DUPLICATE_CANDIDATE_OF")
        self.assertFalse(decision["validated"])
        # 합치지 않는다 — 두 번째는 후보로 남고 충돌이 기록된다
        self.assertTrue(any(c["kind"] == "DUPLICATE_PAGE"
                            for c in self.gateway.conflicts()))

    def test_contradiction_is_preserved_not_overwritten(self):
        self.task(1)
        # 모순 탐지기(conflict.py)가 실제로 잡는 것으로 검증된 문장 쌍
        self.canonical("review-routing", claims=[
            "HIGH risk 자체는 Claude 호출 조건이 아니다.",
            "Gate 결정이 독립 검증을 요구할 때만 Claude 가 불린다."])
        contra = lesson(
            type="PROVIDER_LIMITATION",
            lesson="HIGH 작업은 항상 Claude 독립 검증이 필요하다. "
                   "모든 HIGH risk task 는 반드시 Claude 를 호출한다.")
        self.checkpoint(lessons=[contra])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        decision = entry["decisions"][0]
        self.assertEqual(decision["relation"], "CONTRADICTS_EXISTING")
        self.assertFalse(decision["validated"])
        self.assertEqual(self.gateway.read("review-routing")["status"], "canonical")
        self.assertTrue(any(c["kind"] == "KNOWLEDGE_CONFLICT"
                            for c in self.gateway.conflicts()))

    def test_supersede_is_proposed_not_applied(self):
        self.task(1)
        self.canonical("old-proxy-rule")
        self.checkpoint(lessons=[lesson(supersedes=["old-proxy-rule"])])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        self.assertEqual(entry["decisions"][0]["relation"], "SUPERSEDES_EXISTING")
        self.assertEqual(self.gateway.read("old-proxy-rule")["status"], "canonical")

    def test_vault_unavailable_is_fail_soft(self):
        gateway = Gateway(REPO, vault=Path(self._temp.name) / "missing",
                          db_path=self.db_path)
        report = harvest.Harvester(gateway).run()
        self.assertFalse(report.available)
        self.assertIn("VAULT", report.reason.upper())

    def test_disabled_brain_is_fail_soft(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"AI_COMPANY_BRAIN_DISABLED": "1"}):
            report = self.harvester().run()
        self.assertFalse(report.available)

    def test_crash_after_submit_before_marker_does_not_duplicate(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        crashing = self.harvester(owner="first")
        original = crashing._finish

        def crash(source, outcome):
            if source.kind == "checkpoint":
                raise sqlite3.OperationalError("simulated crash")
            original(source, outcome)
        crashing._finish = crash
        report = crashing.run(kinds=("checkpoint",))
        self.assertEqual(report.processed[0]["status"], "FAILED")
        self.assertEqual(len(self.candidates()), 1)
        self.clock_now += timedelta(seconds=harvest.LEASE_SECONDS + 1)
        retry = self.harvester(owner="second").run(kinds=("checkpoint",))
        self.assertEqual(retry.processed[0]["status"], "CANDIDATE_CREATED")
        self.assertEqual(len(self.candidates()), 1)

    def test_crash_then_promotion_is_not_misreported_as_duplicate(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        crashing = self.harvester()
        crashing._finish = lambda source, outcome: (_ for _ in ()).throw(
            sqlite3.OperationalError("crash")) if source.kind == "checkpoint" \
            else harvest.Harvester._finish(crashing, source, outcome)
        crashing.run(kinds=("checkpoint",))
        [candidate] = self.candidates()
        self.gateway.promote(candidate["candidate_id"])
        self.clock_now += timedelta(seconds=harvest.LEASE_SECONDS + 1)
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        self.assertEqual(entry["decisions"][0]["relation"], "NEW")
        self.assertEqual(entry["decisions"][0]["verdict"], "WORTHY")
        self.assertEqual(len(self.candidates()), 1)
        self.assertEqual(entry["status"], "CANDIDATE_CREATED")
        self.assertEqual(entry["candidate_ids"], [candidate["candidate_id"]])

    def test_crash_during_gateway_write_is_retried(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        broken = self.harvester()
        real = self.gateway.submit_candidate
        calls = []

        def boom(*args, **kwargs):
            calls.append(1)
            raise sqlite3.OperationalError("disk I/O error")
        self.gateway.submit_candidate = boom
        self.assertEqual(broken.run(kinds=("checkpoint",)).processed[0]["status"],
                         "FAILED")
        self.gateway.submit_candidate = real
        retry = self.harvester().run(kinds=("checkpoint",))
        self.assertEqual(retry.processed[0]["status"], "CANDIDATE_CREATED")
        self.assertEqual(len(self.candidates()), 1)

    def test_live_lease_blocks_second_worker(self):
        self.task(1)
        conn=sqlite3.connect(self.db_path, factory=_RowConn)
        try:
            source = harvest._task_sources(  # noqa: SLF001
                conn, {"tasks", "transitions", "runs"}, "")[0]
        finally:
            conn.close()
        self.assertTrue(self.harvester(owner="a")._claim(source))  # noqa: SLF001
        report = self.harvester(owner="b").run(kinds=("task",))
        self.assertEqual(report.skipped_leased, 1)

    def test_concurrent_harvest_creates_one_candidate(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        errors = []

        def worker(name):
            try:
                gateway = Gateway(REPO, vault=self.vault_path, db_path=self.db_path,
                                  company_session_id=SID)
                harvest.Harvester(gateway, owner=name).run(kinds=("checkpoint",))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.candidates()), 1)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM knowledge_harvests "
                                   "WHERE source_kind='checkpoint'"), [(1,)])

    def test_secret_in_lesson_is_never_stored(self):
        self.task(1)
        secret = lesson(observed_facts=["password: hunter2hunter2 leaked in logs"])
        self.checkpoint(lessons=[secret])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        self.assertEqual(entry["status"], "FAILED")
        self.assertNotIn("hunter2", json.dumps(entry))
        self.assertEqual(self.candidates(), [])
        stored = self.rows("SELECT error FROM knowledge_harvests")
        self.assertNotIn("hunter2", json.dumps(stored))

    def test_blocked_task_with_reason_needs_semantic_extraction(self):
        self.task(1, "BLOCKED", blocked_reason="provider timed out twice")
        [entry] = self.harvester().run(kinds=("task",)).processed
        self.assertEqual(entry["status"], "NEEDS_SEMANTIC_EXTRACTION")
        self.assertIn("blocked_with_reason", entry["signals"])

    def test_checkpoint_failures_without_lesson_are_queued_honestly(self):
        self.checkpoint(failures=["first T4 exposed a name collision"])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        self.assertEqual(entry["status"], "NEEDS_SEMANTIC_EXTRACTION")

    def test_malformed_lesson_is_rejected_not_guessed(self):
        self.task(1)
        self.checkpoint(lessons=[{"type": "SECURITY_BOUNDARY", "lesson": "x"}])
        [entry] = self.harvester().run(kinds=("checkpoint",)).processed
        self.assertEqual(entry["decisions"][0]["verdict"], "REJECTED_MALFORMED")

    def test_harvest_failure_never_changes_task_state(self):
        self.task(1)
        before = self.rows("SELECT id,status,updated_at FROM tasks")
        self.checkpoint(lessons=[lesson(observed_facts=["api_key=abcdefghijk123"])])
        self.harvester().run()
        self.assertEqual(self.rows("SELECT id,status,updated_at FROM tasks"), before)
        self.assertEqual(self.rows("SELECT COUNT(*) FROM transitions"), [(1,)])

    def test_dry_run_writes_nothing(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        report = self.harvester().run(dry_run=True)
        self.assertEqual(report.processed[1]["decisions"][0]["verdict"], "WORTHY")
        self.assertEqual(report.processed[1]["status"], "WOULD_CREATE_CANDIDATE")
        self.assertEqual(self.candidates(), [])
        self.assertEqual(self.rows("SELECT COUNT(*) FROM knowledge_harvests"), [(0,)])


class _RowConn(sqlite3.Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.row_factory = sqlite3.Row


class HarvestAuthorityTest(unittest.TestCase):
    """Harvest 는 Harness 를 읽기만 하고, 승격하지 않는다."""

    SOURCE = (REPO / "knowledge" / "harvest.py").read_text(encoding="utf-8")
    HARNESS_TABLES = ("tasks", "transitions", "runs", "findings",
                      "finding_resolutions", "company_checkpoints", "goals")

    def sql_strings(self):
        return [node.value for node in ast.walk(ast.parse(self.SOURCE))
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]

    def test_never_writes_harness_or_company_tables(self):
        for text in self.sql_strings():
            upper = text.upper()
            if not upper.lstrip().startswith(("INSERT", "UPDATE", "DELETE")):
                continue
            for table in self.HARNESS_TABLES:
                self.assertNotRegex(upper, rf"\b{table.upper()}\b", text)

    def test_never_promotes(self):
        calls = [node.func.attr for node in ast.walk(ast.parse(self.SOURCE))
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)]
        self.assertNotIn("promote", calls)
        self.assertNotIn("supersede", calls)

    def test_harness_does_not_know_the_harvester(self):
        for path in sorted((REPO / "harness").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("knowledge_harvests", text, path.name)
            self.assertNotIn("knowledge.harvest", text, path.name)


# =================================================================== Experience

class ExperienceSchemaTest(KnowledgeCase):
    def note(self, **meta_overrides) -> schema.Note:
        text = experience.render(experience.parse_lesson(lesson()),
                                 harvest_id="kh_x", sources=["task:1"])
        note = schema.parse(text)
        note.meta.update(meta_overrides)
        return note

    def test_rendered_experience_is_schema_valid(self):
        self.assertEqual(schema.validate(self.note()), [])
        self.assertEqual(schema.path_for(self.note()),
                         f"wiki/experiences/{self.note().note_id}.md")

    def test_unknown_type_is_rejected(self):
        problems = schema.validate(self.note(experience_type="VIBES"))
        self.assertTrue(any("experience_type" in p for p in problems))

    def test_confidence_is_not_allowed(self):
        problems = schema.validate(self.note(confidence="high"))
        self.assertTrue(any("confidence" in p for p in problems))

    def test_requires_real_work_provenance(self):
        problems = schema.validate(self.note(sources=["repo:README.md"]))
        self.assertTrue(any("실제 일" in p for p in problems))

    def test_missing_section_is_rejected(self):
        note = self.note()
        note.body = note.body.replace("## Does Not Apply When", "## Elsewhere")
        self.assertTrue(any("Does Not Apply When" in p
                            for p in schema.validate(note)))

    def test_experience_fields_only_on_experience_pages(self):
        text = note_text("plain", experience_type="FAILURE_PATTERN")
        self.assertTrue(any("experience page 에만" in p
                            for p in schema.validate(schema.parse(text))))

    def test_task_and_run_provenance_are_checked(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript(harness_db.SCHEMA)
        conn.execute("INSERT INTO goals VALUES(1,'g','active','x','x')")
        conn.execute("INSERT INTO tasks(id,goal_id,objective,acceptance_criteria,"
                     "validation_requirements,created_at,updated_at) "
                     "VALUES(1,1,'o','[]','{}','x','x')")
        conn.commit()
        conn.close()
        with self.gateway.ledger.connect() as conn:
            problems = self.gateway._check_provenance(  # noqa: SLF001
                conn, schema.parse(note_text("n", sources=("task:1", "task:2",
                                                           "run:7"))))
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("Harness" in p for p in problems))


class WorthinessTest(unittest.TestCase):
    def judge(self, **overrides):
        return experience.judge(experience.parse_lesson(lesson(**overrides)),
                                resolvable_refs=["task:1"])

    def test_specific_lesson_passes_four_axes(self):
        verdict = self.judge()
        verdict.set("NOVEL", True, "test")
        self.assertTrue(verdict.worthy, verdict.to_dict())

    def test_generic_advice_is_noise(self):
        self.assertIn("SPECIFIC", self.judge(lesson="Testing is important for "
                                             "every change we make here").failed())

    def test_task_number_in_lesson_is_not_durable(self):
        self.assertIn("DURABLE", self.judge(
            lesson="Task #182 showed that proxy identity headers must be "
                   "checked against ingress provenance").failed())

    def test_missing_non_applicability_is_not_reusable(self):
        self.assertIn("REUSABLE", self.judge(does_not_apply_when=[]).failed())

    def test_copying_the_fact_is_not_a_lesson(self):
        fact = lesson()["observed_facts"][0]
        self.assertIn("SPECIFIC", self.judge(lesson=fact).failed())

    def test_no_confidence_number_anywhere(self):
        result = self.judge().to_dict()
        self.assertNotIn("confidence", json.dumps(result))
        self.assertEqual({type(a["ok"]) for a in result["axes"].values()}, {bool})

    def test_note_id_is_content_derived(self):
        a = experience.parse_lesson(lesson())
        b = experience.parse_lesson(lesson(title="different title"))
        c = experience.parse_lesson(lesson(lesson=lesson()["lesson"] + " Also X."))
        self.assertEqual(a.note_id, b.note_id)
        self.assertNotEqual(a.note_id, c.note_id)
        self.assertRegex(a.note_id, schema.SLUG)


# ================================================================== Working Set

class WorkingSetTest(HarvestCase):
    def experience_candidate(self, **overrides) -> dict:
        self.checkpoint(lessons=[lesson(**overrides)])
        self.harvester().run(kinds=("checkpoint",))
        return self.candidates()[-1]

    def test_structurally_similar_task_retrieves_experience(self):
        self.task(1)
        self.experience_candidate()
        result = compile_working_set(
            self.gateway, "add same-host reverse proxy authentication for web "
            "operator identity", consumer="codex", task_id=2)
        experiences = [i for i in result.items if i["kind"] == "knowledge_experience"]
        self.assertEqual(len(experiences), 1)
        value = experiences[0]["value"]
        self.assertEqual(value["lifecycle"], "validated-candidate")
        self.assertEqual(experiences[0]["tier"], "WARM")
        self.assertIn("ingress", value["lesson"])

    def test_irrelevant_task_gets_no_experience(self):
        self.task(1)
        self.experience_candidate()
        result = compile_working_set(self.gateway, "render quarterly revenue chart "
                                     "colors in dashboard", record_reuse=False)
        self.assertFalse(any(i["kind"] == "knowledge_experience" for i in result.items))

    def test_does_not_apply_when_excludes(self):
        self.task(1)
        self.experience_candidate()
        result = compile_working_set(
            self.gateway, "cryptographically signed end-to-end identity assertion",
            record_reuse=False)
        self.assertFalse(any(i["kind"] == "knowledge_experience" for i in result.items))

    def test_canonical_is_prioritized_and_hot(self):
        self.task(1)
        first = self.experience_candidate()
        self.gateway.promote(first["candidate_id"])
        self.experience_candidate(
            lesson="Same-host reverse proxy authentication must also bind the "
                   "backend listener to a unix socket owned by the proxy user.")
        result = compile_working_set(self.gateway, "same-host reverse proxy "
                                     "authentication identity", record_reuse=False)
        experiences = [i for i in result.items if i["kind"] == "knowledge_experience"]
        self.assertEqual(experiences[0]["value"]["lifecycle"], "canonical")
        self.assertEqual(experiences[0]["tier"], "HOT")
        self.assertTrue(all(i["value"]["lifecycle"] == "validated-candidate"
                            for i in experiences[1:]))

    def test_superseded_experience_is_not_current_truth(self):
        self.task(1)
        first = self.experience_candidate()
        promoted = self.gateway.promote(first["candidate_id"])
        self.canonical("proxy-auth-v2")
        self.gateway.supersede(promoted["note_id"], by="proxy-auth-v2",
                               writer="human", provider="human",
                               reason="replaced")
        result = compile_working_set(self.gateway, "same-host reverse proxy "
                                     "authentication identity", record_reuse=False)
        self.assertFalse(any(i["kind"] == "knowledge_experience"
                             and i["value"]["note_id"] == promoted["note_id"]
                             for i in result.items))

    def test_unvalidated_candidate_is_excluded(self):
        self.checkpoint(lessons=[lesson(task_refs=[])])  # NOISE: no candidate
        self.task(1)
        result = compile_working_set(self.gateway, "reverse proxy identity",
                                     record_reuse=False)
        self.assertEqual(result.experiences_considered, 0)

    def test_brain_unavailable_is_explicit_degraded_state(self):
        gateway = Gateway(REPO, vault=Path(self._temp.name) / "gone",
                          db_path=self.db_path)
        result = compile_working_set(gateway, "anything")
        self.assertFalse(result.available)
        self.assertEqual(result.reason, "VAULT_NOT_INITIALIZED")

    def test_reuse_is_recorded_as_use_not_correctness(self):
        self.task(1)
        candidate = self.experience_candidate()
        compile_working_set(self.gateway, "same-host reverse proxy authentication",
                            consumer="codex", task_id=7)
        stages = self.rows("SELECT stage,candidate_id,task_id FROM knowledge_reuse "
                           "WHERE candidate_id=? ORDER BY stage",
                           (candidate["candidate_id"],))
        self.assertEqual([s[0] for s in stages], ["INCLUDED", "RETRIEVED"])
        self.assertEqual({s[2] for s in stages}, {7})
        record_reuse_events(self.gateway, [("REFERENCED", None,
                                            candidate["candidate_id"])],
                            consumer="codex", task_id=7, query="used it")
        with self.assertRaises(ValueError):
            record_reuse_events(self.gateway, [("CORRECT", "x", None)],
                                consumer="codex", task_id=7, query="q")
        # 재사용 기록은 lifecycle 을 바꾸지 않는다
        self.assertEqual(self.candidates()[0]["status"], "VALIDATED")


class AssuranceTest(HarvestCase):
    class Source:
        def load(self):
            return {
                "session": {"company_session_id": SID, "goal": "g", "state_version": 3},
                "git": {"head": "a" * 40, "branch": "b", "changed_files": []},
                "requirements": [{"requirement_id": "R1", "status": "ACTIVE",
                                  "authority": "human"}],
                "decisions": [], "contracts": [], "active_tasks": [], "blockers": [],
                "active_findings": [{"id": 9, "category": "security",
                                     "detail": "d"}],
                "evidence": [], "provider_verification": [],
                "latest_checkpoint": None,
            }

    def test_knowledge_budget_never_drops_assurance_items(self):
        self.task(1)
        self.checkpoint(lessons=[lesson()])
        self.harvester().run()
        package = ContextPlanner(self.Source(), REPO).plan(
            ContextRequest(provider="codex"),
            knowledge=lambda q: compile_working_set(
                self.gateway, "same-host reverse proxy authentication",
                budget_bytes=200, record_reuse=False))
        kinds = {item.kind: item.tier for item in package.items}
        self.assertEqual(kinds["active_security_finding"], ContextTier.HOT)
        self.assertEqual(kinds["authority"], ContextTier.HOT)
        self.assertEqual(kinds["goal"], ContextTier.HOT)

    def test_knowledge_failure_does_not_fail_planning(self):
        def broken(_query):
            raise RuntimeError("vault exploded")
        package = ContextPlanner(self.Source(), REPO).plan(
            ContextRequest(provider="codex"), knowledge=broken)
        self.assertEqual(package.knowledge_telemetry["knowledge_available"], 0)


# ================================================================ Observability

class GrowthInstrumentationTest(HarvestCase):
    def test_harvest_and_reuse_metrics_are_instrumented(self):
        self.task(1)
        self.checkpoint(lessons=[lesson(), lesson(lesson="Testing is important "
                                                   "always and everywhere ok")])
        self.harvester().run()
        compile_working_set(self.gateway, "same-host reverse proxy authentication",
                            consumer="codex", task_id=1)
        report = growth.collect(REPO, db_path=self.db_path)
        metrics = report["metrics"]
        self.assertEqual(metrics["experience_candidates_created"], 1)
        self.assertEqual(metrics["lessons_rejected_as_noise"], 1)
        self.assertGreater(metrics["knowledge_reuse_events"], 0)
        self.assertEqual(metrics["harvest_failures"], 0)
        self.assertEqual(report["reuse"]["tasks_with_prior_knowledge"], 1)
        weekly = growth.learned(REPO, db_path=self.db_path, days=36500)
        self.assertEqual(len(weekly["new_experiences"]), 1)
        self.assertEqual(len(weekly["rejected_as_noise"]), 1)
        self.assertEqual(weekly["reused_by_later_tasks"][0][1], 1)


class DashboardTest(HarvestCase):
    """Obsidian 대시보드 — 생성 파일, 바뀔 때만, 승인 권한 없음."""

    def setUp(self):
        super().setUp()
        from knowledge import dashboard
        self.dashboard = dashboard
        # The harvest fixture clock is fixed; weekly reports must use the same
        # date rather than silently dropping all noise records as time passes.
        original_learned = dashboard.growth.learned
        clock = patch.object(dashboard.growth, "learned", side_effect=lambda *a, **kw:
                             original_learned(*a, **dict(kw, now=self.clock_now)))
        clock.start()
        self.addCleanup(clock.stop)
        self.task(1)
        self.checkpoint(lessons=[lesson(), lesson(lesson="Testing is important "
                                                   "always and everywhere ok")])
        self.harvester().run()

    def test_pages_show_candidate_lesson_verdicts_and_noise(self):
        result = self.dashboard.write(self.gateway, db_path=self.db_path)
        self.assertEqual(sorted(result["written"]),
                         sorted([self.dashboard.LEARNING, self.dashboard.CANDIDATES]))
        candidates = (self.vault_path / self.dashboard.CANDIDATES).read_text(encoding='utf-8')
        self.assertIn("Reverse proxy identity needs ingress provenance", candidates)
        self.assertIn("✅ EVIDENCE_BACKED", candidates)
        self.assertIn("promote kcand_", candidates)
        learning = (self.vault_path / self.dashboard.LEARNING).read_text(encoding='utf-8')
        self.assertIn("버린 교훈과 이유", learning)
        self.assertIn("SPECIFIC", learning)
        self.assertIn("generated: true", learning)

    def test_unchanged_records_do_not_rewrite(self):
        self.dashboard.write(self.gateway, db_path=self.db_path)
        again = self.dashboard.write(self.gateway, db_path=self.db_path)
        self.assertEqual(again["written"], [])

    def test_pages_are_not_knowledge_notes(self):
        self.dashboard.write(self.gateway, db_path=self.db_path)
        self.assertFalse(any("reports" in p for p in self.gateway.vault.note_paths()))
        self.assertEqual(self.gateway.search("Reverse proxy ingress provenance"), [])

    def test_editing_a_page_grants_nothing(self):
        self.dashboard.write(self.gateway, db_path=self.db_path)
        page = self.vault_path / self.dashboard.CANDIDATES
        page.write_text(page.read_text(encoding='utf-8').replace("generated: true",
                                                 "generated: true\nstatus: canonical"),encoding='utf-8')
        self.dashboard.write(self.gateway, db_path=self.db_path)
        self.assertNotIn("status: canonical", page.read_text(encoding='utf-8'))
        self.assertTrue(all(c["status"] == "VALIDATED" for c in self.candidates()))

    def test_unavailable_vault_writes_nothing(self):
        gateway = Gateway(REPO, vault=Path(self._temp.name) / "none",
                          db_path=self.db_path)
        result = self.dashboard.write(gateway, db_path=self.db_path)
        self.assertEqual((result["available"], result["written"]), (False, []))


class BootstrapEntryTest(HarvestCase):
    """`python -m company bootstrap` — 새 provider 세션이 지식을 스스로 찾는다."""

    def setUp(self):
        super().setUp()
        import subprocess
        self.root = Path(self._temp.name) / "repo"
        (self.root / "_workspace").mkdir(parents=True)
        # WAL 이라 파일 복사로는 최근 쓰기가 빠진다 — backup API 로 옮긴다.
        source = sqlite3.connect(self.db_path)
        target = sqlite3.connect(self.root / "_workspace" / self.db_path.name)
        source.backup(target)
        source.close()
        target.close()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.email=t@t",
                        "-c", "user.name=t", "commit", "-q", "--allow-empty",
                        "-m", "init"], check=True)
        self.env_base = {"AI_COMPANY_BRAIN": str(self.vault_path)}

    def bootstrap(self, *args, env=None):
        import os
        import subprocess
        import sys
        done = subprocess.run(
            [sys.executable, "-m", "company", "bootstrap",
             "--root", str(self.root), *args],
            cwd=REPO, capture_output=True, text=True, timeout=120,
            env={**os.environ, **self.env_base, **(env or {})})
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_bootstrap_includes_session_and_working_set(self):
        out = self.bootstrap("--query", "reverse proxy authentication", "--no-record")
        self.assertEqual(out["session"]["company_session_id"], SID)
        self.assertEqual(out["working_set"]["assurance"], "PASS")
        self.assertTrue(out["working_set"]["available"])

    def test_default_query_bootstrap_accepts_supported_providers(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                out = self.bootstrap("--provider", provider, "--no-record",
                                     env={"AI_COMPANY_BRAIN_DISABLED": "1"})
                self.assertEqual(out["session"]["company_session_id"], SID)
                self.assertIn("working_set", out)
                self.assertFalse(out["working_set"]["available"])

    def test_unsupported_bootstrap_provider_is_rejected_without_state_change(self):
        import os
        import subprocess
        import sys
        before = (self.root / "_workspace" / self.db_path.name).read_bytes()
        done = subprocess.run(
            [sys.executable, "-m", "company", "bootstrap", "--root",
             str(self.root), "--provider", "unsupported"],
            cwd=REPO, capture_output=True, text=True, timeout=120,
            env={**os.environ, **self.env_base})
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("invalid choice", done.stderr)
        self.assertEqual(before, (self.root / "_workspace" / self.db_path.name).read_bytes())

    def test_disabled_brain_degrades_explicitly(self):
        out = self.bootstrap("--query", "anything",
                             env={"AI_COMPANY_BRAIN_DISABLED": "1"})
        self.assertEqual(out["session"]["company_session_id"], SID)
        self.assertFalse(out["working_set"]["available"])
        self.assertEqual(out["working_set"]["reason"], "AI_COMPANY_BRAIN_DISABLED")


if __name__ == "__main__":
    unittest.main()
