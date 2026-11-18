"""EQK contracts use disposable state and cannot alter Project/Task authority."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from contextlib import closing

from engineering_quality.classification import classify
from engineering_quality.context import quality_context
from engineering_quality.conventions import check_conventions
from engineering_quality.delivery import engineering_quality_reasons
from engineering_quality.delivery import _current_required_test
from engineering_quality.delivery import _rendered_frontend_review_current
from engineering_quality.evidence import record_check
from engineering_quality.metrics import project_metrics
from engineering_quality.perspectives import perspective, review_contract
from engineering_quality.policy import decide_quality
from engineering_quality.profiles import generate, scaffold_plan
from engineering_quality.projection import (expected_projection, install_projection,
                                            preview_projection)
from engineering_quality.security import configured_tools, run_check
from engineering_quality.source import project_tree_sha256


class EngineeringQualityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_rendered_review_reuse_requires_exact_current_frontend_lineage(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        c, h = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
        c.row_factory = h.row_factory = sqlite3.Row
        self.addCleanup(c.close)
        self.addCleanup(h.close)
        c.executescript(
            "CREATE TABLE project_artifact_links(project_id INTEGER,logical_kind TEXT,"
            "link_id TEXT,version INTEGER);"
            "CREATE TABLE artifacts(project_id INTEGER,artifact_id TEXT,payload TEXT);"
            "CREATE TABLE project_work_requests(task_id INTEGER,artifact_refs_json TEXT);")
        h.executescript("CREATE TABLE tasks(id INTEGER,status TEXT);")
        for kind, link in (("FRONTEND_IMPLEMENTATION", "f"),
                           ("EngineeringResult", "e"), ("BrowserQAReport", "b")):
            c.execute("INSERT INTO project_artifact_links VALUES(1,?,?,1)", (kind, link))
        c.execute("INSERT INTO artifacts VALUES(1,'eid',?)",
                  (json.dumps({"source_artifacts": ["fid"]}),))
        c.execute("INSERT INTO project_work_requests VALUES(2,'[\"f\"]')")
        for n in (1, 2, 3):
            h.execute("INSERT INTO tasks VALUES(?,'COMPLETED')", (n,))
        frontend = dict(project_id=1, logical_kind="FRONTEND_IMPLEMENTATION",
                        link_id="f", artifact_id="fid", producer_task_id=1,
                        project_source_fingerprint="source")
        engineering = dict(project_id=1, logical_kind="EngineeringResult",
                           link_id="e", artifact_id="eid", producer_task_id=2,
                           project_source_fingerprint="source")
        report = {"link": dict(project_id=1, producer_task_id=3),
                  "plan": {"required_dimensions": ["VISUAL", "UX", "RESPONSIVE",
                                                     "ACCESSIBILITY"]},
                  "payload": {"implementation_link_id": "e"},
                  "evidence": {"app_source_fingerprint": "source"}}
        def evaluate(name="VISUAL", blockers=(), gate_ok=True):
            with patch("company.delivery_spine.artifact_link",
                       side_effect=lambda conn, root, link, **kw:
                           frontend if link == "f" else engineering), patch(
                    "company.browser_quality.browser_report", return_value=report), patch(
                    "company.browser_quality.quality_delivery_reasons",
                    return_value=list(blockers)):
                gate = SimpleNamespace(evaluate=lambda *args: SimpleNamespace(ok=gate_ok))
                return _rendered_frontend_review_current(c, h, self.root, frontend,
                                                        name, gate)
        for dimension in report["plan"]["required_dimensions"]:
            self.assertTrue(evaluate(dimension))
        self.assertFalse(evaluate("CODE"))
        self.assertFalse(evaluate("SECURITY"))
        self.assertFalse(evaluate(blockers=["VISUAL_REVIEW_MISSING_OR_STALE"]))
        self.assertFalse(evaluate(blockers=["BROWSER_QA_STATE_NOT_RENDERED"]))
        self.assertFalse(evaluate(gate_ok=False))
        engineering["project_id"] = 2
        self.assertFalse(evaluate())
        engineering["project_id"] = 1
        engineering["project_source_fingerprint"] = "old-source"
        self.assertFalse(evaluate())
        engineering["project_source_fingerprint"] = "source"
        report["evidence"]["app_source_fingerprint"] = "old-source"
        self.assertFalse(evaluate())
        report["evidence"]["app_source_fingerprint"] = "source"
        c.execute("UPDATE project_work_requests SET artifact_refs_json='[\"old-frontend\"]'")
        self.assertFalse(evaluate())
        c.execute("UPDATE project_work_requests SET artifact_refs_json='[\"f\"]'")
        c.execute("UPDATE artifacts SET payload='{\"source_artifacts\":[\"old-fid\"]}'")
        self.assertFalse(evaluate())
        c.execute("UPDATE artifacts SET payload='{\"source_artifacts\":[\"fid\"]}'")
        h.execute("UPDATE tasks SET status='RUNNING' WHERE id=3")
        self.assertFalse(evaluate())
        h.execute("UPDATE tasks SET status='COMPLETED' WHERE id=3")
        c.execute("INSERT INTO project_artifact_links VALUES(1,'FRONTEND_IMPLEMENTATION','f2',2)")
        self.assertFalse(evaluate())

    def test_rendered_review_reuse_fails_closed_on_tampered_browser_evidence(self):
        from unittest.mock import patch
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        self.addCleanup(c.close)
        c.executescript("CREATE TABLE project_artifact_links(project_id INTEGER,"
                        "logical_kind TEXT,link_id TEXT,version INTEGER);"
                        "INSERT INTO project_artifact_links VALUES(1,'FRONTEND_IMPLEMENTATION','f',1);"
                        "INSERT INTO project_artifact_links VALUES(1,'BrowserQAReport','b',1);")
        frontend = dict(project_id=1, logical_kind="FRONTEND_IMPLEMENTATION", link_id="f",
                        project_source_fingerprint="source")
        with patch("company.delivery_spine.artifact_link", return_value=frontend), patch(
                "company.browser_quality.browser_report", side_effect=ValueError("PNG changed")):
            self.assertFalse(_rendered_frontend_review_current(
                c, c, self.root, frontend, "VISUAL", None))

    def test_wrong_stack_cannot_pass_an_empty_convention_scan(self):
        (self.root / "app.py").write_text("print('Python, not Java or React')\n")
        for profile in ("spring-java", "react-ts"):
            result = check_conventions(self.root, profile=profile)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["checked_files"], [])
            self.assertEqual(result["findings"][0]["rule"], "PROFILE_SOURCE_NOT_FOUND")

    def test_explicit_native_profile_opt_out_still_checks_real_source(self):
        source = self.root / "app.py"
        source.write_text("import json\nvalue = json.loads('{}')\n")
        result = check_conventions(self.root, profile=None)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["checked_files"], ["app.py"])
        self.assertIsNone(result["profile"])
        source.write_text("from os import *\ntry:\n    eval('1')\nexcept:\n    pass\n")
        result = check_conventions(self.root, profile=None)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual({f["rule"] for f in result["findings"]},
                         {"EXPLICIT_IMPORTS_REQUIRED", "TYPED_EXCEPTION_REQUIRED", "STATIC_CODE_REQUIRED"})

    def test_native_profile_cannot_pass_without_source(self):
        self.assertEqual(check_conventions(self.root, profile=None)["status"], "FAIL")

    def test_quality_levels_are_explainable_and_strict_wins(self):
        lite = decide_quality(objective="Update docs", paths=("README.md",))
        self.assertEqual(lite.level, "LITE")
        self.assertEqual(lite.required_perspectives, ())
        standard = decide_quality(objective="Build API", paths=("src/api.py",))
        self.assertEqual(standard.level, "STANDARD")
        strict = decide_quality(objective="Update login", paths=("src/auth/login.py",))
        self.assertEqual(strict.level, "STRICT")
        self.assertIn("SECURITY", strict.required_perspectives)
        self.assertIn("security", strict.required_checks)
        self.assertEqual(decide_quality(objective="docs", paths=("README.md",),
                                        project_level="STRICT").level, "STRICT")
        with self.assertRaisesRegex(ValueError, "UNKNOWN_QUALITY_LEVEL"):
            decide_quality(objective="work", project_level="ULTRA")

    def test_perspective_requires_actual_inputs(self):
        self.assertIn("spacing", perspective("VISUAL").criteria)
        with self.assertRaisesRegex(ValueError, "REVIEW_INPUT_MISSING"):
            review_contract(("VISUAL",), supplied_inputs={"DesignSpec", "viewport",
                                                           "artifact version"})
        package = review_contract(("VISUAL",), supplied_inputs={
            "actual image", "DesignSpec", "viewport", "artifact version"})
        self.assertEqual(package["perspectives"][0]["name"], "VISUAL")
        self.assertEqual(quality_context(decide_quality(objective="visual UI",
            capability="frontend.implement"))["quality"]["quality_level"], "STANDARD")

    def test_security_missing_tool_does_not_pass(self):
        self.assertIn("npm-audit", configured_tools("react-ts"))
        # Unknown local wrapper is not eligible; a required known tool without
        # its binary cannot silently become PASS on the CI host.
        with self.assertRaisesRegex(ValueError, "TOOL_NOT_CONFIGURED"):
            run_check("unknown", target=self.root, stack="react-ts", required=True)
        import shutil
        if not shutil.which("gitleaks"):
            required = run_check("gitleaks", target=self.root, stack="react-ts",
                                 required=True)
            optional = run_check("gitleaks", target=self.root, stack="react-ts",
                                 required=False)
            self.assertEqual(required.status, "FAIL")
            self.assertEqual(optional.status, "NOT_AVAILABLE")

    def test_scaffold_and_conventions_do_not_overwrite(self):
        for profile in ("spring-java", "react-ts"):
            sub = self.root / profile
            sub.mkdir()
            plan = scaffold_plan(sub, profile=profile, project_id=1, task_id=2)
            result = generate(sub, plan)
            self.assertEqual(result["qa_status"], "NOT_RUN")
            self.assertEqual(check_conventions(sub, profile=profile)["status"], "PASS")
            with self.assertRaisesRegex(ValueError, "SCAFFOLD_PLAN_STALE_OR_CONFLICT"):
                generate(sub, plan)
        target = self.root / "react-ts/src/features/tasks/TaskPage.tsx"
        target.write_text("export function TaskPage(){ return <img src='x'/>; }", encoding="utf-8")
        self.assertEqual(check_conventions(self.root / "react-ts", profile="react-ts")
                         ["status"], "FAIL")
        target.write_text("export function TaskPage(){ return <><input /><div onClick={() => {}}>Go</div></>; }",
                          encoding="utf-8")
        rules = {item["rule"] for item in check_conventions(
            self.root / "react-ts", profile="react-ts")["findings"]}
        self.assertIn("INPUT_LABEL_REQUIRED", rules)
        self.assertIn("SEMANTIC_CLICK_TARGET_REQUIRED", rules)
        target.write_text("export function TaskPage(){ return <><label htmlFor='title'>Title</label><input id='title' /><button>Go</button></>; }",
                          encoding="utf-8")
        self.assertEqual(check_conventions(self.root / "react-ts", profile="react-ts")
                         ["status"], "PASS")
        target.write_text("export function TaskPage(){ return <input aria-label='' />; }",
                          encoding="utf-8")
        self.assertIn("INPUT_LABEL_REQUIRED", {item["rule"] for item in
            check_conventions(self.root / "react-ts", profile="react-ts")["findings"]})

    def test_classifier_preserves_failure_and_unknown(self):
        self.assertEqual(classify(source_status="FAIL", detail="security scan failed")
                         .category, "SECURITY")
        unknown = classify(source_status="ERROR", detail="undetermined")
        self.assertEqual((unknown.category, unknown.source_status), ("UNKNOWN", "ERROR"))

    def test_check_failure_becomes_existing_test_and_finding(self):
        from harness import db as harness_db, tasks as harness_tasks
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        with closing(harness_db.connect(self.root)) as conn, conn:
            goal = harness_tasks.create_goal(conn, "Quality dogfood")
            task_id = harness_tasks.create_task(conn, goal, "Check implementation",
                                                ["conventions pass"])
            result = record_check(conn, self.root, task_id=task_id,
                                  check_name="conventions",
                                  result={"status": "FAIL", "convention_version": 1,
                                          "findings": [{"rule": "API_CLIENT_BOUNDARY",
                                                        "detail": "Feature used fetch directly"}]},
                                  artifact_sha256="a" * 64)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(len(result["finding_ids"]), 1)
            run = conn.execute("SELECT kind,result FROM runs WHERE id=?",
                               (result["test_run_id"],)).fetchone()
            self.assertEqual((run["kind"], run["result"]), ("test", "fail"))
            finding = conn.execute("SELECT resolved FROM findings WHERE id=?",
                                   (result["finding_ids"][0],)).fetchone()
            self.assertEqual(finding["resolved"], 0)
            with self.assertRaisesRegex(ValueError, "NON_FINAL_CHECK"):
                record_check(conn, self.root, task_id=task_id, check_name="security:gitleaks",
                             result={"status": "NOT_AVAILABLE"}, artifact_sha256="a" * 64)

    def test_projection_detects_drift_without_overwrite(self):
        decision = decide_quality(objective="Build API", paths=("src/api.ts",))
        expected = expected_projection(profile="react-ts", decision=decision,
                                       verification_commands=("npm test",))
        self.assertEqual(install_projection(self.root, expected)["drift_detected"], False)
        agents = self.root / "AGENTS.md"
        agents.write_text("human edit\n", encoding="utf-8")
        self.assertTrue(preview_projection(self.root, expected)["drift_detected"])
        with self.assertRaisesRegex(ValueError, "PROJECTION_DRIFT"):
            install_projection(self.root, expected)
        self.assertEqual(agents.read_text(), "human edit\n")
        strict = decide_quality(objective="Implement auth", paths=("src/auth/login.ts",))
        projected = expected_projection(profile="react-ts", decision=strict,
                                        verification_commands=("npm test",))
        self.assertIn("--tool npm-audit --required",
                      projected[".github/workflows/ai-company-quality.yml"])
        self.assertIn("conventions --root . --profile react-ts",
                      projected[".github/workflows/ai-company-quality.yml"])

    def test_metrics_missing_source_is_unavailable(self):
        work = self.root / "_workspace"
        work.mkdir()
        with closing(sqlite3.connect(work / "company.db")) as c, c:
            c.executescript("CREATE TABLE projects(id INTEGER,name TEXT,state TEXT,created_at TEXT);"
                            "CREATE TABLE project_work_requests(project_id INTEGER,task_id INTEGER,required_capability TEXT);"
                            "CREATE TABLE project_rework(project_id INTEGER,original_task_id INTEGER,rework_task_id INTEGER);"
                            "CREATE TABLE project_transitions(project_id INTEGER,to_state TEXT,created_at TEXT,id INTEGER);")
            c.execute("INSERT INTO projects VALUES(1,'Example','START','2026-01-01T00:00:00+00:00')")
        with closing(sqlite3.connect(work / "harness.db")) as c, c:
            c.executescript("CREATE TABLE tasks(id INTEGER,status TEXT);"
                            "CREATE TABLE findings(task_id INTEGER,severity TEXT,resolved INTEGER,evidence TEXT);"
                            "CREATE TABLE runs(id INTEGER,task_id INTEGER,result TEXT,created_at TEXT);"
                            "CREATE TABLE review_provenance(review_run_id INTEGER,review_type TEXT);")
        result = project_metrics(self.root, 1)
        self.assertIsNone(result["project"]["lead_time_seconds"])
        self.assertIsNone(result["quality"]["first_pass_governed_review_rate"])
        self.assertEqual(result["baseline"], "BASELINE_NOT_AVAILABLE")
        self.assertIsNone(result["execution"]["cost"])

    def test_required_checks_and_perspectives_are_conjunctive(self):
        from unittest.mock import patch
        company = sqlite3.connect(":memory:")
        harness = sqlite3.connect(":memory:")
        company.row_factory = harness.row_factory = sqlite3.Row
        self.addCleanup(company.close)
        self.addCleanup(harness.close)
        company.executescript(
            "CREATE TABLE project_work_requests(project_id INTEGER,task_id INTEGER);"
            "CREATE TABLE project_artifact_links(project_id INTEGER,producer_task_id INTEGER,"
            "logical_kind TEXT,link_id TEXT,version INTEGER,created_at TEXT,artifact_sha256 TEXT);"
            "CREATE TABLE project_artifact_reviews(link_id TEXT,review_task_id INTEGER);")
        harness.executescript(
            "CREATE TABLE tasks(id INTEGER,validation_requirements TEXT);"
            "CREATE TABLE runs(id INTEGER PRIMARY KEY,task_id INTEGER,kind TEXT,result TEXT,"
            "command TEXT,fingerprint TEXT,summary TEXT);")
        contract = {"engineering_quality": {
            "quality_level": "STRICT", "required_checks": ["tests", "conventions", "security"],
            "stack_profile": "react-ts",
            "required_security_tools": ["npm-audit"],
            "required_perspectives": ["CODE"],},
            "test_command": "python -m unittest"}
        company.execute("INSERT INTO project_work_requests VALUES(1,1)")
        company.execute("INSERT INTO project_artifact_links VALUES(1,1,'IMPLEMENTATION','a1',1,'now',?)",
                        ("a" * 64,))
        harness.execute("INSERT INTO tasks VALUES(1,?)", (json.dumps(contract),))
        def evaluate():
            with patch("engineering_quality.delivery.fingerprint.worktree_fingerprint",
                       return_value="fp"), patch(
                           "engineering_quality.delivery.artifact_source_target",
                           return_value=self.root):
                return engineering_quality_reasons(
                    company, harness, self.root, 1, harness_gate=None,
                    review_current=lambda *args: True)
        blocked = evaluate()
        self.assertTrue(any("CONVENTION" in item for item in blocked))
        self.assertTrue(any("SECURITY" in item for item in blocked))
        self.assertTrue(any("REVIEW_PERSPECTIVE" in item for item in blocked))
        for index, name in enumerate(("conventions", "security:npm-audit"), 1):
            harness.execute("INSERT INTO runs VALUES(?,?, 'test','pass',?,'fp',?)",
                            (index, 1, f"engineering-quality:{name}", json.dumps({
                                "check": name, "status": "PASS", "artifact_sha256": "a" * 64,
                                "profile": "react-ts",
                                "target_relative_path": ".",
                                "target_source_sha256": project_tree_sha256(self.root)})))
        harness.execute("INSERT INTO runs VALUES(3,1,'test','pass','python -m unittest','fp','unit pass')")
        harness.execute("INSERT INTO tasks VALUES(2,?)", (json.dumps({
            "engineering_review_perspective": {"name": "CODE", "version": 1}}),))
        company.execute("INSERT INTO project_artifact_reviews VALUES('a1',2)")
        self.assertEqual(evaluate(), [])
        harness.execute("INSERT INTO runs VALUES(4,1,'test','fail','python -m unittest','fp','unit fail')")
        harness.execute("INSERT INTO runs VALUES(5,1,'test','pass',?,'fp',?)",
                        ("engineering-quality:conventions", json.dumps({
                            "check": "conventions", "status": "PASS",
                            "artifact_sha256": "a" * 64, "profile": "react-ts",
                            "target_relative_path": ".",
                            "target_source_sha256": project_tree_sha256(self.root)})))
        self.assertTrue(any("REQUIRED_TEST_MISSING_OR_FAILED" in item
                            for item in evaluate()))
        harness.execute("INSERT INTO runs VALUES(6,1,'test','pass','python -m unittest','fp','unit pass')")
        wrong = self.root / "unrelated"
        wrong.mkdir()
        with patch("engineering_quality.delivery.fingerprint.worktree_fingerprint",
                   return_value="fp"), patch(
                       "engineering_quality.delivery.artifact_source_target",
                       return_value=wrong):
            substituted = engineering_quality_reasons(
                company, harness, self.root, 1, harness_gate=None,
                review_current=lambda *args: True)
        self.assertTrue(any("CONVENTION" in item for item in substituted))
        (self.root / "source.ts").write_text("changed", encoding="utf-8")
        self.assertTrue(any("CONVENTION" in item for item in evaluate()))
        (self.root / "source.ts").unlink()
        harness.execute("INSERT INTO runs VALUES(7,1,'test','fail',?,'fp',?)",
                        ("engineering-quality:conventions", json.dumps({
                            "check": "conventions", "status": "FAIL",
                            "artifact_sha256": "a" * 64})))
        self.assertTrue(any("CONVENTION" in item for item in evaluate()))
        company.execute("INSERT INTO project_work_requests VALUES(1,3)")
        company.execute("INSERT INTO project_artifact_links VALUES(1,3,'IMPLEMENTATION','a2',2,'later',?)",
                        ("b" * 64,))
        harness.execute("INSERT INTO tasks VALUES(3,'{}')")
        self.assertTrue(any("ENGINEERING_QUALITY_NOT_INHERITED" in item
                            for item in evaluate()))

    def test_project_test_evidence_uses_customer_root_not_control_root(self):
        from harness import fingerprint
        from unittest.mock import patch

        customer_temp = tempfile.TemporaryDirectory()
        self.addCleanup(customer_temp.cleanup)
        customer = Path(customer_temp.name)
        subprocess.run(["git", "init", "-q", str(customer)], check=True)
        (customer / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        source_fp = fingerprint.worktree_fingerprint(customer, project_source=True)
        harness = sqlite3.connect(":memory:")
        self.addCleanup(harness.close)
        harness.row_factory = sqlite3.Row
        harness.execute("CREATE TABLE runs(task_id INTEGER,kind TEXT,result TEXT,"
                        "command TEXT,fingerprint TEXT,id INTEGER PRIMARY KEY)")
        harness.execute("INSERT INTO runs(task_id,kind,result,command,fingerprint)"
                        " VALUES(7,'test','pass','python -m unittest',?)",
                        (source_fp,))
        with patch("engineering_quality.delivery.task_source_root",
                   return_value=customer):
            self.assertTrue(_current_required_test(
                harness, self.root, 7, "python -m unittest"))
            (customer / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
            self.assertFalse(_current_required_test(
                harness, self.root, 7, "python -m unittest"))


if __name__ == "__main__":
    unittest.main()
