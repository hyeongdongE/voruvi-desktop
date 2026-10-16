"""Knowledge Growth Report — 읽기 전용 측정이 정직한가."""

from __future__ import annotations

import ast
import hashlib
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from harness import db as harness_db
from knowledge import growth
from knowledge.ledger import SCHEMA as KNOWLEDGE_SCHEMA

REPO = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)


def _seed(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(harness_db.SCHEMA)
    conn.executescript(KNOWLEDGE_SCHEMA)
    conn.execute("INSERT INTO goals VALUES(1,'g','active','2026-09-01','2026-09-01')")
    tasks = [(1, "COMPLETED"), (2, "COMPLETED"), (3, "BLOCKED"), (4, "READY")]
    for task_id, status in tasks:
        conn.execute(
            "INSERT INTO tasks(id,goal_id,objective,status,acceptance_criteria,"
            "validation_requirements,created_at,updated_at) "
            "VALUES(?,1,'o',?,'[]','{}','2026-09-01','2026-09-01')",
            (task_id, status))
    conn.executemany(
        "INSERT INTO transitions(task_id,from_status,to_status,actor,created_at) "
        "VALUES(?,?,?,?,?)",
        [(1, "REVIEWING", "COMPLETED", "orchestrator", "2026-09-25T00:00:00+00:00"),
         (2, "REVIEWING", "COMPLETED", "orchestrator", "2026-09-01T00:00:00+00:00"),
         (3, "RUNNING", "BLOCKED", "orchestrator", "2026-09-24T00:00:00+00:00")])
    conn.execute("INSERT INTO runs(task_id,kind,result,fingerprint,created_at) "
                 "VALUES(1,'test','pass','f','2026-09-25')")
    conn.execute("INSERT INTO runs(task_id,kind,result,fingerprint,created_at) "
                 "VALUES(3,'test','fail','f','2026-09-24')")
    conn.execute(
        "INSERT INTO knowledge_candidates VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("kcand_a", "n1", "new", "concept", "PROMOTED", "claude", "claude", None,
         1, 0, "", "---\nid: n1\nsources:\n  - task:1\n  - evidence:ev_x\n---\n",
         "r", "[]", "promoted", "2026-09-25T01:00:00+00:00",
         "2026-09-25T01:00:00+00:00", "2026-09-25T01:00:00+00:00"))
    conn.execute(
        "INSERT INTO knowledge_candidates VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("kcand_b", "n2", "new", "concept", "REJECTED", "codex", "codex", None,
         None, 0, "", "not frontmatter", "r", "[]", "rejected",
         "2026-09-02T00:00:00+00:00", "2026-09-02T00:00:00+00:00",
         "2026-09-02T00:00:00+00:00"))
    conn.execute(
        "INSERT INTO knowledge_notes VALUES('n1','wiki/concepts/n1.md','concept',"
        "'canonical','N1','s',1,'h',1,'2026-09-25','2026-09-25')")
    conn.execute(
        "INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("krev_1", "n1", 1, 0, "", "h", "new", "claude", "claude", "{}", None,
         1, None, "kcand_a", "[]", "seed", "2026-09-25T01:00:00+00:00"))
    conn.commit()
    conn.close()


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GrowthReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "state.db"
        _seed(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def report(self):
        return growth.collect(self.root, db_path=self.db, now=NOW)

    def test_counts_tasks_evidence_and_knowledge(self):
        r = self.report()
        self.assertTrue(r["available"])
        self.assertEqual(r["metrics"]["task_count"], 4)
        self.assertEqual(r["company"]["tasks_completed"], 2)
        self.assertEqual(r["company"]["tasks_blocked"], 1)
        # 실패한 run 은 Evidence 가 아니다
        self.assertEqual(r["metrics"]["evidence_producing_tasks"], 1)
        self.assertEqual(r["metrics"]["tasks_with_knowledge_write"], 1)
        self.assertEqual(r["metrics"]["tasks_with_knowledge_promotion"], 1)
        self.assertEqual(r["knowledge"]["candidates_by_status"],
                         {"PROMOTED": 1, "REJECTED": 1})
        self.assertEqual(r["derived"]["candidate_to_promoted_rate"], 0.5)

    def test_windows_respect_time(self):
        r = self.report()
        self.assertEqual(r["windows"]["7d"]["tasks_completed"], 1)
        self.assertEqual(r["windows"]["30d"]["tasks_completed"], 2)
        self.assertEqual(r["windows"]["7d"]["candidates_rejected"], 0)
        self.assertEqual(r["windows"]["30d"]["candidates_rejected"], 1)
        self.assertEqual(r["windows"]["7d"]["notes_created"], 1)

    def test_uninstrumented_metrics_are_not_zero(self):
        bare = self.root / "bare-uninstrumented.db"
        conn = sqlite3.connect(bare)
        conn.executescript(harness_db.SCHEMA)
        conn.close()
        r = growth.collect(self.root, db_path=bare, now=NOW)
        for name in growth.NOT_INSTRUMENTED:
            self.assertEqual(r["metrics"][name],
                             {"value": None, "status": "NOT_INSTRUMENTED"})
        self.assertIsNone(r["derived"]["knowledge_reuse_rate"])

    def test_instrumented_metrics_report_real_counts(self):
        r = self.report()
        for name in growth.NOT_INSTRUMENTED:
            self.assertEqual(r["metrics"][name], 0)
        self.assertEqual(r["derived"]["knowledge_reuse_rate"], 0.0)

    def test_recent_writes_expose_provenance_types(self):
        write = self.report()["recent_knowledge_writes"][0]
        self.assertEqual(write["source_types"], ["evidence", "task"])
        self.assertEqual(write["task_id"], 1)

    def test_report_does_not_modify_the_state_db(self):
        before = _digest(self.db)
        self.report()
        self.assertEqual(_digest(self.db), before)

    def test_missing_db_is_reported_not_raised(self):
        r = growth.collect(self.root, db_path=self.root / "absent.db", now=NOW)
        self.assertEqual((r["available"], r["reason"]), (False, "STATE_DB_MISSING"))

    def test_missing_knowledge_tables_mean_zero_records(self):
        bare = self.root / "bare.db"
        conn = sqlite3.connect(bare)
        conn.executescript(harness_db.SCHEMA)
        conn.close()
        r = growth.collect(self.root, db_path=bare, now=NOW)
        self.assertTrue(r["available"])
        self.assertEqual(r["knowledge"]["notes_total"], 0)
        self.assertIsNone(r["derived"]["task_to_evidence_rate"])

    def test_source_has_no_write_statements(self):
        source = (REPO / "knowledge" / "growth.py").read_text(encoding="utf-8")
        verb = re.compile(r"^\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|"
                          r"ALTER|REPLACE|PRAGMA)\b", re.IGNORECASE)
        strings = [node.value.upper() for node in ast.walk(ast.parse(source))
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and verb.match(node.value)]
        self.assertTrue(strings)
        for sql in strings:
            self.assertTrue(sql.lstrip().startswith("SELECT"), sql)


if __name__ == "__main__":
    unittest.main()
