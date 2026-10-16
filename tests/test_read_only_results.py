from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid
from unittest import mock

from harness import (db, dispatcher, durable, execution_authority, fingerprint,
                     gate, read_only_results, states, tasks, validate)
from supervisor.adapters.base import Outcome
from supervisor import cli as supervisor_cli, read_only_report
from supervisor.provider_policy import Risk, Role
from supervisor.workspace import open_workspace


class ExactArtifactReviewPayloadTests(unittest.TestCase):
    def setUp(self):
        self.binding = {"project_id": 10, "target_link_id": "pah_exact",
                        "target_artifact_sha256": "a" * 64,
                        "artifact_id": "design-v2", "logical_kind": "DESIGN_SPEC",
                        "version": 2}
        self.package = {"fact_ids": ["artifact_review"],
                        "facts": {"artifact_review": {
                            "binding": self.binding, "content": {"layout": []}}}}
        self.package["package_hash"] = read_only_results.digest(self.package)
        self.result = {"summary": "Reviewed Design", "sections": [{
            "title": "Design", "fact_refs": ["artifact_review"]}],
            "fact_refs": ["artifact_review"]}
        self.review = {"checked": ["DesignSpec"],
                       "fact_coverage": {"artifact_review": "supported"},
                       "unsupported_claims": [], "verdict": "PASS",
                       "target_link_id": "pah_exact",
                       "target_artifact_sha256": "a" * 64,
                       "artifact_verdict": "FAIL",
                       "artifact_findings": ["Input recovery is missing"]}

    def test_independent_artifact_fail_is_valid_review_not_product_pass(self):
        read_only_results.validate_payloads(self.package, self.result, self.review)
        schema = read_only_report.artifact_review_output_schema(self.package)
        self.assertIn("artifact_verdict", schema["required"])
        self.assertIn("artifact_review", read_only_report._review_prompt(
            self.package, self.result))
        self.assertIn("correct role separation", read_only_report._review_prompt(
            self.package, self.result))

    def test_cross_target_or_false_pass_rejected(self):
        for changed in ({"target_link_id": "pah_other"},
                        {"target_artifact_sha256": "b" * 64},
                        {"artifact_verdict": "PASS"}):
            with self.subTest(changed=changed), self.assertRaises(
                    read_only_results.ResultRejected):
                read_only_results.validate_payloads(
                    self.package, self.result, {**self.review, **changed})


class ArtifactReviewFactFreshnessTest(unittest.TestCase):
    def test_recapture_requires_actual_files_exact_review_and_current_gate(self):
        import hashlib
        import sqlite3
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve(); (root/'_workspace').mkdir()
            folder=root/'_workspace/browser-qa/runs/run'; folder.mkdir(parents=True)
            png=folder/'capture.png'; png.write_bytes(b'fixture-png-bytes')
            png_sha=hashlib.sha256(png.read_bytes()).hexdigest()
            viewport={'name':'MOBILE','width':390,'height':844}
            result=folder/'browser-result.json'
            result.write_text(json.dumps({'captures':[{'screen':'Join','state':'VALIDATION_ERROR',
                'viewport':viewport,'screenshot':'capture.png','screenshot_sha256':png_sha,
                'errors':[],'functional_pass':True}]}))
            header={'project_id':10,'qa_task_id':2,'producer_assignment_id':'qa-ra',
                'app_source_root':str(root),'app_source_fingerprint':'source','run_id':'run',
                'implementation_link_id':'implementation','result_sha256':hashlib.sha256(result.read_bytes()).hexdigest()}
            evidence=folder/'evidence.json'; evidence.write_text(json.dumps(header))
            evidence_sha=hashlib.sha256(evidence.read_bytes()).hexdigest()
            body={'evidence_path':str(evidence),'evidence_sha256':evidence_sha,
                  'implementation_link_id':'implementation'}
            body_text=json.dumps(body); body_sha=hashlib.sha256(body_text.encode()).hexdigest()
            with sqlite3.connect(root/'_workspace/company.db') as c:
                c.executescript('CREATE TABLE project_artifact_links(link_id TEXT,project_id INTEGER,'
                    'logical_kind TEXT,version INTEGER,origin TEXT,artifact_id TEXT,artifact_sha256 TEXT,'
                    'handoff_path TEXT,producer_task_id INTEGER,producer_assignment_id TEXT,project_source_fingerprint TEXT);'
                    'CREATE TABLE artifacts(project_id INTEGER,artifact_id TEXT,payload TEXT,artifact_type TEXT);')
                c.execute('INSERT INTO project_artifact_links VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    ('current',10,'BrowserQAReport',2,'COMPANY','bqa',body_sha,None,2,'qa-ra','source'))
                c.execute('INSERT INTO artifacts VALUES(?,?,?,?)',(10,'bqa',body_text,'BrowserQAReport'))
            h=sqlite3.connect(':memory:');h.row_factory=sqlite3.Row;self.addCleanup(h.close)
            h.execute('CREATE TABLE tasks(id INTEGER,status TEXT,validation_requirements TEXT)')
            h.execute('INSERT INTO tasks VALUES(2,?,?)',('COMPLETED',json.dumps({'project_id':10})))
            validation={'project_id':10,'artifact_refs':['current'],
                'artifact_review_target':{'link_id':'current','artifact_sha256':body_sha},
                'engineering_review_perspective':{'name':'CODE'}}
            h.execute('INSERT INTO tasks VALUES(3,?,?)',('COMPLETED',json.dumps(validation)))
            proof={'current_report':'current','independent_review_task_id':3,'dimension':'FUNCTIONAL',
                'current_evidence_sha256':evidence_sha,'corrected_screenshot_sha256':png_sha}
            original={'screen':'Join','state':'VALIDATION_ERROR','viewport':viewport,
                      'implementation_link_id':'implementation'}
            def verify():
                with patch('harness.source_root.for_task',return_value=root), \
                        patch('harness.fingerprint.worktree_fingerprint',return_value='source'), \
                        patch('harness.gate.evaluate',return_value=SimpleNamespace(ok=True)):
                    return read_only_results._verified_recapture_proof(h,root,{'fingerprint':'source'},proof,original)
            self.assertTrue(verify())
            proof['independent_review_task_id']=999
            self.assertFalse(verify())
            proof['independent_review_task_id']=3; proof['current_evidence_sha256']='a'*64
            self.assertFalse(verify())
            proof['current_evidence_sha256']=evidence_sha
            h.execute("UPDATE tasks SET status='BLOCKED' WHERE id=3")
            self.assertFalse(verify())
            h.execute("UPDATE tasks SET status='COMPLETED' WHERE id=3")
            png.write_bytes(b'changed screenshot')
            self.assertFalse(verify())
            png.write_bytes(b'fixture-png-bytes')
            with patch('harness.source_root.for_task',return_value=root), \
                    patch('harness.fingerprint.worktree_fingerprint',return_value='source'), \
                    patch('harness.gate.evaluate',return_value=SimpleNamespace(ok=False)):
                self.assertFalse(read_only_results._verified_recapture_proof(
                    h,root,{'fingerprint':'source'},proof,original))

    def test_protected_context_verifier_checks_sealed_bytes_claim_and_source_root(self):
        import copy
        import hashlib
        import sqlite3
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            home = root / 'supervisor-home'
            identity = hashlib.sha256(str(root).encode()).hexdigest()[:12]
            runs = home / 'projects' / f'{root.name}-{identity}' / 'runs'
            runs.mkdir(parents=True)
            assignment = dict(assignment_id='ra', task_id=1, attempt_number=1,
                execution_unit_id='unit', run_id='run', agent_manifest_id='test-engineer',
                runtime_instance_id='runtime', provider='codex', role='root',
                provider_session_ref='actual-session', lifecycle='ENDED', terminal_status='COMPLETED')
            artifact = dict(kind='TestEvidence', artifact_id='te', producer='test-engineer',
                body={'_execution': {'runtime_assignment': dict(assignment)}})
            handoff = runs / 'timestamp-run-handoff.json'
            handoff.write_text(json.dumps({'artifacts': [artifact]}))
            telemetry = dict(task_id=1, run_id='run', claim_id='claim', execution_unit_id='unit',
                handoff_sha256=hashlib.sha256(handoff.read_bytes()).hexdigest())
            (runs / 'timestamp-run.json').write_text(json.dumps(telemetry))
            c = sqlite3.connect(':memory:'); c.row_factory = sqlite3.Row
            h = sqlite3.connect(':memory:'); h.row_factory = sqlite3.Row
            self.addCleanup(c.close); self.addCleanup(h.close)
            c.execute('CREATE TABLE project_artifact_links(link_id TEXT, project_id INTEGER, producer_task_id INTEGER,'
                'artifact_id TEXT, artifact_sha256 TEXT, origin TEXT, handoff_path TEXT, project_source_fingerprint TEXT,'
                'producer_assignment_id TEXT, logical_kind TEXT)')
            c.execute('INSERT INTO project_artifact_links VALUES(?,?,?,?,?,?,?,?,?,?)',
                ('link', 10, 1, 'te', read_only_results.digest(artifact), 'SUPERVISOR_HANDOFF',
                 str(handoff), None, 'ra', 'TEST_RESULT'))
            h.executescript('CREATE TABLE tasks(id INTEGER, validation_requirements TEXT);'
                'CREATE TABLE supervisor_outcome_promotions(task_id INTEGER, supervisor_run_id TEXT,'
                'claim_id TEXT, execution_unit_id TEXT); CREATE TABLE execution_claims(claim_id TEXT,task_id INTEGER,'
                'execution_unit_id TEXT);')
            h.execute('INSERT INTO tasks VALUES(1,?)', (json.dumps({'project_id': 10}),))
            h.execute("INSERT INTO supervisor_outcome_promotions VALUES(1,'run','claim','unit')")
            h.execute("INSERT INTO execution_claims VALUES('claim',1,'unit')")
            def verify():
                with patch.dict('os.environ', {'SUPERVISOR_HOME': str(home)}), \
                        patch('harness.source_root.for_task', return_value=root), \
                        patch('harness.execution_authority.runtime_assignments', return_value=[assignment]), \
                        patch('harness.durable.load_unit', return_value={'claim_id':'claim','task_id':1}):
                    return read_only_results._sealed_context_link(h,c,root,'link')
            self.assertEqual(verify()['artifact_id'], 'te')
            h.execute("UPDATE execution_claims SET task_id=2")
            with self.assertRaises(read_only_results.ResultRejected): verify()
            h.execute("UPDATE execution_claims SET task_id=1")
            c.execute("UPDATE project_artifact_links SET project_id=11")
            with self.assertRaises(read_only_results.ResultRejected): verify()
            c.execute("UPDATE project_artifact_links SET project_id=10")
            mutated = copy.deepcopy(artifact); mutated['body']['changed'] = True
            handoff.write_text(json.dumps({'artifacts':[mutated]}))
            with self.assertRaises(read_only_results.ResultRejected): verify()
            handoff.write_text(json.dumps({'artifacts':[artifact]}))
            h.execute('DELETE FROM supervisor_outcome_promotions')
            with self.assertRaises(read_only_results.ResultRejected): verify()

    def test_only_canonically_resolved_unobserved_recapture_telemetry_is_excluded(self):
        import sqlite3
        c = sqlite3.connect(':memory:'); c.row_factory = sqlite3.Row
        self.addCleanup(c.close)
        c.executescript('CREATE TABLE findings(id INTEGER,task_id INTEGER,resolved INTEGER,evidence TEXT);'
            'CREATE TABLE finding_resolutions(finding_id INTEGER,task_id INTEGER,evidence_run INTEGER,fingerprint TEXT);')
        original = dict(kind='BROWSER_DETERMINISTIC_QA_FAIL', dimension='FUNCTIONAL',
            report_link_id='old-report', observed=[], screenshot_sha256=None)
        c.execute('INSERT INTO findings VALUES(1,10,1,?)',(json.dumps(original),))
        c.execute("INSERT INTO finding_resolutions VALUES(1,10,5,'source')")
        proof = dict(finding_id=1, dimension='FUNCTIONAL', original_report='old-report',
            current_report='new-report', current_evidence_sha256='a'*64,
            corrected_screenshot_sha256='b'*64, independent_review_task_id=20)
        row = dict(id=5,task_id=10,kind='browser_finding_resolution',
            command='verify-exact-same-source-recapture',summary=json.dumps(proof),fingerprint='source')
        # Structurally plausible metadata is insufficient without actual
        # report/PNG bytes and a current eligible independent Review.
        self.assertFalse(read_only_results._recapture_resolution_telemetry(c,row))
        row['kind']='provenance'
        self.assertFalse(read_only_results._recapture_resolution_telemetry(c,row))
        row['kind']='browser_finding_resolution'; row['command']='real-product-check'
        self.assertFalse(read_only_results._recapture_resolution_telemetry(c,row))
        row['command']='verify-exact-same-source-recapture'
        c.execute('UPDATE findings SET resolved=0')
        self.assertFalse(read_only_results._recapture_resolution_telemetry(c,row))
        c.execute('UPDATE findings SET resolved=1')
        original['observed']=['actual product defect']
        c.execute('UPDATE findings SET evidence=?',(json.dumps(original),))
        self.assertFalse(read_only_results._recapture_resolution_telemetry(c,row))

    def test_secondary_test_result_context_is_exact_bounded_and_provenance_backed(self):
        import sqlite3
        from types import SimpleNamespace
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "_workspace").mkdir()
            source = "a" * 64
            handoff = root / "handoff.json"
            native = {"kind": "CodeReview", "artifact_id": "cr", "stands_on": ["te"],
                "body": {"checked": ["Actual producer criterion"], "_execution": {
                    "runtime_assignment": {"assignment_id": "reviewer", "task_id": 1,
                        "run_id": "run", "execution_unit_id": "unit"}}}}
            handoff.write_text(json.dumps({"artifacts": [native]}), encoding="utf-8")
            link = dict(project_id=10, producer_task_id=1, artifact_id="te", artifact_sha256="sha",
                        origin="SUPERVISOR_HANDOFF", handoff_path=str(handoff),
                        project_source_fingerprint=source)
            upstream = dict(project_id=10, link_id="upstream", artifact_id="design", logical_kind="DESIGN_SPEC",
                            version=3, artifact_sha256="design-sha", project_source_fingerprint=None)
            with sqlite3.connect(root / "_workspace/company.db") as company:
                company.executescript("CREATE TABLE project_work_requests(project_id INTEGER,task_id INTEGER,"
                    "artifact_refs_json TEXT); CREATE TABLE project_artifact_links(project_id INTEGER,"
                    "logical_kind TEXT,link_id TEXT,version INTEGER);")
                company.execute("INSERT INTO project_work_requests VALUES(10,1,'[\"upstream\"]')")
                company.execute("INSERT INTO project_artifact_links VALUES(10,'DESIGN_SPEC','upstream',3)")
            conn = sqlite3.connect(":memory:")
            conn.row_factory = sqlite3.Row
            self.addCleanup(conn.close)
            conn.executescript("CREATE TABLE tasks(id INTEGER,status TEXT,objective TEXT,acceptance_criteria TEXT,"
                "validation_requirements TEXT); CREATE TABLE runs(id INTEGER,result TEXT,fingerprint TEXT,summary TEXT);"
                "CREATE TABLE review_provenance(review_run_id INTEGER,task_id INTEGER,target_fingerprint TEXT,"
                "before_fingerprint TEXT,after_fingerprint TEXT,review_type TEXT,reviewer_assignment_id TEXT,"
                "producer_assignment_id TEXT,supervisor_run_id TEXT,execution_unit_id TEXT);")
            conn.execute("INSERT INTO tasks VALUES(1,'COMPLETED','Integration',?,?)",
                (json.dumps(["Actual producer criterion"]), json.dumps({"project_id": 10,
                    "required_capability": "test.run", "artifact_refs": ["upstream"]})))
            conn.execute("INSERT INTO runs VALUES(5,'pass',?,'promoted CodeReview:cr')", (source,))
            conn.execute("INSERT INTO review_provenance VALUES(5,1,?,?,?,'INDEPENDENT_AI_REVIEW',"
                         "'reviewer','producer','run','unit')", (source, source, source))
            item = dict(link_id="test-link", project_id=10, artifact_id="te", sha256="sha")
            def build():
                with patch("harness.read_only_results._sealed_context_link", side_effect=lambda h, c, r, ref, **kw:
                           link if ref == "test-link" else upstream), patch("harness.gate.evaluate",
                           return_value=SimpleNamespace(ok=True)):
                    return read_only_results._test_result_producer_context(conn, root, item)
            actual = build()
            self.assertEqual(actual["acceptance_criteria"], ["Actual producer criterion"])
            self.assertEqual(actual["independent_reviews"][0]["review_run_id"], 5)
            self.assertTrue(actual["declared_inputs"][0]["is_current_version"])
            item["sha256"] = "substituted"
            with self.assertRaises(read_only_results.ResultRejected): build()
            item["sha256"] = "sha"
            upstream["project_id"] = 11
            with self.assertRaises(read_only_results.ResultRejected): build()
            upstream["project_id"] = 10
            conn.execute("UPDATE review_provenance SET producer_assignment_id='reviewer'")
            with self.assertRaises(read_only_results.ResultRejected): build()
            conn.execute("UPDATE review_provenance SET producer_assignment_id='producer',after_fingerprint='old'")
            with self.assertRaises(read_only_results.ResultRejected): build()
            conn.execute("UPDATE review_provenance SET after_fingerprint=?", (source,))
            native["stands_on"] = ["another-result"]
            handoff.write_text(json.dumps({"artifacts": [native]}), encoding="utf-8")
            with self.assertRaises(read_only_results.ResultRejected): build()
            native["stands_on"] = ["te"]
            handoff.write_text(json.dumps({"artifacts": [native]}), encoding="utf-8")
            conn.execute("UPDATE tasks SET acceptance_criteria=?", (json.dumps(["x" * 25000]),))
            with self.assertRaisesRegex(read_only_results.ResultRejected, "bounded"):
                build()

    def test_exact_review_package_scopes_actual_producers_before_execution(self):
        import copy
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "_workspace").mkdir()
            with sqlite3.connect(root / "_workspace/company.db") as company:
                company.execute("CREATE TABLE project_artifact_links(link_id TEXT,"
                                "project_id INTEGER,logical_kind TEXT,version INTEGER,"
                                "producer_task_id INTEGER)")
                company.executemany("INSERT INTO project_artifact_links VALUES(?,?,?,?,?)",
                    [("old", 10, "PRODUCT_SPEC", 1, 225),
                     ("current", 10, "PRODUCT_SPEC", 2, 231),
                     ("other", 11, "PRODUCT_SPEC", 1, 341),
                     ("unrelated", 10, "EngineeringResult", 1, 341)])
            facts = {"product_review": {"exact": "current"},
                     "scope": {"project_id": 10},
                     "tasks": {"items": [{"task_id": 225, "state": "BLOCKED"},
                                          {"task_id": 231, "state": "COMPLETED"},
                                          {"task_id": 341, "state": "RUNNING"}]},
                     "runtime": {"active_assignment_count": 4}}
            original = copy.deepcopy(facts)
            read_only_results._scope_exact_review_telemetry(root, facts,
                                                           {"link_id": "current"})
            self.assertEqual([item["task_id"] for item in facts["tasks"]["items"]],
                             [225, 231])
            self.assertEqual(facts["tasks"]["total"], 2)
            self.assertNotIn("runtime", facts)
            concurrent = copy.deepcopy(original)
            concurrent["tasks"]["items"][-1]["state"] = "COMPLETED"
            read_only_results._scope_exact_review_telemetry(root, concurrent,
                                                           {"link_id": "current"})
            self.assertEqual(facts, concurrent)
            # Relevant historical producer changes remain observable/stale.
            relevant = copy.deepcopy(original)
            relevant["tasks"]["items"][0]["state"] = "COMPLETED"
            read_only_results._scope_exact_review_telemetry(root, relevant,
                                                           {"link_id": "current"})
            self.assertNotEqual(facts, relevant)
            with self.assertRaises(read_only_results.ResultRejected):
                read_only_results._scope_exact_review_telemetry(root,
                    copy.deepcopy(original), {"link_id": "other"})
            missing = copy.deepcopy(original)
            missing["tasks"]["items"] = missing["tasks"]["items"][1:]
            with self.assertRaises(read_only_results.ResultRejected):
                read_only_results._scope_exact_review_telemetry(root, missing,
                                                               {"link_id": "current"})
            # Producers can be canonical in another Goal; the current
            # Review's goal-scoped task list is not their ownership boundary.
            with sqlite3.connect(":memory:") as harness:
                harness.row_factory = sqlite3.Row
                harness.execute("CREATE TABLE tasks(id INTEGER,status TEXT,attempts INTEGER,"
                                "max_attempts INTEGER,blocked_reason TEXT,created_at TEXT,updated_at TEXT)")
                harness.executemany("INSERT INTO tasks VALUES(?,?,0,3,NULL,'created','updated')",
                                    [(225, "BLOCKED"), (231, "COMPLETED")])
                read_only_results._scope_exact_review_telemetry(root, missing,
                    {"link_id": "current"}, harness_conn=harness)
                self.assertEqual([item["task_id"] for item in missing["tasks"]["items"]],
                                 [225, 231])
            for authority in ("trust_root_adoption", "promotion_candidate"):
                unchanged = {**copy.deepcopy(original), authority: {"target": "exact"}}
                expected = copy.deepcopy(unchanged)
                read_only_results._scope_exact_review_telemetry(root, unchanged,
                                                               {"link_id": "current"})
                self.assertEqual(unchanged, expected)

    def test_unused_ambient_telemetry_is_not_review_target(self):
        import copy
        package = {"task_id": 1, "fact_ids": ["artifact_review", "tasks", "runtime", "scope"],
                   "facts": {"artifact_review": {"binding": {"project_id": 10,
                       "target_link_id": "exact-v3", "target_artifact_sha256": "a" * 64}},
                       "tasks": {"counts": {"READY": 2}},
                       "runtime": {"active_assignment_count": 2},
                       "scope": {"project_id": 10, "policy_version": 1}}}
        package["package_hash"] = read_only_results.digest(package)
        current = copy.deepcopy(package)
        current["facts"]["tasks"] = {"counts": {"RUNNING": 2}}
        current["facts"]["runtime"] = {"active_assignment_count": 0}
        current["package_hash"] = read_only_results.digest(
            {k: v for k, v in current.items() if k != "package_hash"})
        result = {"fact_refs": ["artifact_review"],
                  "sections": [{"fact_refs": ["artifact_review"]}]}
        review = {"fact_coverage": {"artifact_review": "supported",
                  "tasks": "not_applicable", "runtime": "not_applicable"}}
        match = read_only_results.fact_package_is_current
        self.assertTrue(match(package, current, result, review))
        for changed in ("target_link_id", "target_artifact_sha256", "project_id"):
            wrong = copy.deepcopy(current)
            wrong["facts"]["artifact_review"]["binding"][changed] = "other"
            self.assertFalse(match(package, wrong, result, review))
        wrong = copy.deepcopy(current)
        wrong["facts"]["scope"]["policy_version"] = 2
        self.assertFalse(match(package, wrong, result, review))
        self.assertFalse(match(package, current, {**result, "fact_refs": ["artifact_review", "tasks"]}, review))
        self.assertFalse(match(package, current, {**result, "sections": [{"fact_refs": ["runtime"]}]}, review))
        self.assertFalse(match(package, current, result, {"fact_coverage": {"tasks": "supported"}}))
        generic = copy.deepcopy(package)
        generic["facts"].pop("artifact_review")
        self.assertFalse(match(generic, current, result, review))
        authority = copy.deepcopy(package)
        authority["facts"]["trust_root_adoption"] = {"candidate_id": "exact"}
        self.assertFalse(match(authority, current, result, review))

    def test_browser_capture_mutation_remains_stale(self):
        package = {"package_hash": "old", "facts": {
            "browser_quality": {"target": {"evidence_sha256": "old-image"}},
            "tasks": {"counts": 1}}}
        current = {"package_hash": "new", "facts": {
            "browser_quality": {"target": {"evidence_sha256": "new-image"}},
            "tasks": {"counts": 2}}}
        self.assertFalse(read_only_results.fact_package_is_current(
            package, current, {"fact_refs": ["browser_quality"], "sections": []},
            {"fact_coverage": {"tasks": "not_applicable"}}))


class ReadOnlyResultFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="read-only-result-")
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        (self.root / ".gitignore").write_text("_workspace/\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.conn = db.connect(self.root)
        self.goal = tasks.create_goal(self.conn, "company status")
        self.policy = execution_authority.define_policy(
            self.conn, policy_ref="project-9-report-v1", policy_version=1,
            project_id=9, automated_allowed=True, source="test")
        self.task_id = tasks.create_task(
            self.conn, self.goal, "변경 없이 상태를 요약해줘", ["근거 기반 결과"],
            validation={
                "execution_mode": tasks.EXECUTION_MODE_READ_ONLY_REPORT,
                "profile_ref": "fixture-read-only-v1",
                "company_session_id": "cs_fixture", "goal_id": self.goal,
                "project_id": 9,
            }, execution_policy=self.policy)
        tasks.refresh_ready(self.conn, self.goal)
        self.claim = execution_authority.claim_task(
            self.conn, self.task_id, owner_id="report-worker", project_id=9)
        self.unit = execution_authority.materialize_execution_unit(
            self.conn, self.claim["claim_id"], root=self.root)
        self.run_id = "report-run-1"
        self.package = read_only_results.build_fact_package(
            self.conn, root=self.root, task_id=self.task_id)
        for agent, role in (("repo-analyst", "root"),
                            ("code-reviewer", "internal_reviewer")):
            assignment = durable.begin_runtime_assignment(
                self.task_id, agent_manifest_id=agent, root=self.root,
                run_id=self.run_id, provider="codex", role=role)
            durable.end_runtime_assignment(
                self.unit["id"], assignment["assignment_id"], root=self.root,
                terminal_status="COMPLETED",
                provider_session_ref=str(uuid.uuid5(uuid.NAMESPACE_DNS, agent)))
            if role == "root":
                self.reporter_assignment = assignment["assignment_id"]
            else:
                self.reviewer_assignment = assignment["assignment_id"]
        self.result = {
            "summary": "Goal과 업무 상태를 변경 없이 확인했습니다.",
            "sections": [{"title": "현재 상태", "content": "상태 요약",
                          "fact_refs": ["goal", "tasks", "runtime"]}],
            "fact_refs": ["goal", "tasks", "runtime"],
            "limitations": [], "next_actions": [],
        }
        self.review = {
            "checked": ["summary", "sections", "fact_refs"],
            "fact_coverage": {key: "supported" for key in self.result["fact_refs"]},
            "unsupported_claims": [], "verdict": "PASS",
        }
        self.home = self.root / "_workspace" / "report-fixture"
        self.home.mkdir(parents=True)
        self.handoff_path = self.home / "handoff.json"
        self.telemetry_path = self.home / "telemetry.json"
        self.write_outcome()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def write_outcome(self, *, package=None, result=None, review=None,
                      terminal_result="complete", fingerprint_value=None,
                      review_after_fingerprint=None):
        package = package or self.package
        result = dict(result or self.result)
        review = dict(review or self.review)
        def binding(assignment_id):
            path = durable.runtime_assignment_path(assignment_id, root=self.root)
            item = json.loads(path.read_text(encoding="utf-8"))
            return {key: item.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}
        target = fingerprint.worktree_fingerprint(self.root)
        result["_execution"] = {
            "runtime_assignment": binding(self.reporter_assignment),
            **({"producer_trace": result.get("_execution", {}).get("producer_trace")}
               if result.get("_execution", {}).get("producer_trace") else {})}
        review["_execution"] = {
            "runtime_assignment": binding(self.reviewer_assignment),
            "review_target": {"before_fingerprint": target,
                              "after_fingerprint": review_after_fingerprint or target}}
        handoff = {"artifacts": [
            {"kind": "CanonicalFactPackage", "producer": "harness.read_only_results",
             "artifact_id": "facts", "stands_on": [], "body": package},
            {"kind": "TaskResult", "producer": "repo-analyst",
             "artifact_id": "result", "stands_on": ["facts"], "body": result},
            {"kind": "ResultReview", "producer": "code-reviewer",
             "artifact_id": "review", "stands_on": ["facts", "result"],
             "body": review},
        ], "findings": []}
        self.handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
        telemetry = {
            "run_id": self.run_id, "task_id": self.task_id,
            "claim_id": self.claim["claim_id"],
            "execution_unit_id": self.unit["id"],
            "repository_fingerprint": fingerprint_value or
                fingerprint.worktree_fingerprint(self.root),
            "handoff_sha256": hashlib.sha256(
                self.handoff_path.read_bytes()).hexdigest(),
            "final_result": terminal_result,
        }
        self.telemetry_path.write_text(json.dumps(telemetry), encoding="utf-8")

    def promote(self):
        return read_only_results.promote(
            self.conn, root=self.root, claim_id=self.claim["claim_id"],
            execution_unit_id=self.unit["id"], run_id=self.run_id,
            telemetry_path=self.telemetry_path, handoff_path=self.handoff_path)

    def expire_owner(self):
        self.conn.execute(
            "UPDATE execution_claims SET expires_at=?,owner_pid_key=? "
            "WHERE claim_id=?",
            ("2000-01-01T00:00:00+00:00", "stale-owner",
             self.claim["claim_id"]),
        )
        self.conn.commit()

    def completion(self):
        def finish(args):
            report = validate.evaluate(self.conn, args.task, self.root)
            if not report.ok:
                return 1
            row = tasks.resolve_task(self.conn, args.task)
            if row["status"] == states.COMPLETED:
                return 0
            tasks.transition(
                self.conn, args.task, states.COMPLETED, "gate",
                "fixture canonical read-only gate passed")
            return 0
        return finish


class ReadOnlyResultContractTests(ReadOnlyResultFixture):
    def test_semantic_history_preserves_exact_review_but_never_source_bound(self):
        self.promote()
        self.assertTrue(all(item["ok"] for item in read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id)))
        (self.root / "later-control-source.py").write_text("changed\n", encoding="utf-8")
        self.assertFalse(all(item["ok"] for item in read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id)))
        self.assertTrue(all(item["ok"] for item in read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id,
            historical_semantic_target=True)))
        task = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(task)
        validation["project_source_bound"] = True
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        self.assertFalse(any(item["ok"] for item in read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id,
            historical_semantic_target=True)))

    def test_product_review_binds_exact_plan_and_preserves_negative_judgment(self):
        package = json.loads(json.dumps(self.package))
        target = {"kind": "PRODUCT_SPEC", "project_id": 9,
                  "target_link_id": "al_plan_v1",
                  "target_artifact_sha256": "a" * 64}
        package["facts"]["product_review"] = {"binding": target,
                                               "content": {"product_spec": {}}}
        package["fact_ids"].append("product_review")
        package["package_hash"] = read_only_results.digest(
            {key: value for key, value in package.items() if key != "package_hash"})
        result = json.loads(json.dumps(self.result))
        result["fact_refs"].append("product_review")
        result["sections"][0]["fact_refs"].append("product_review")
        review = json.loads(json.dumps(self.review))
        review["fact_coverage"]["product_review"] = "supported"
        review.update(target_link_id="al_plan_v1",
                      target_artifact_sha256="a" * 64,
                      product_verdict="FAIL",
                      product_findings=["Chat lacks client basis"])
        read_only_results.validate_payloads(package, result, review)
        schema = read_only_report.product_review_output_schema(package)
        self.assertEqual(["al_plan_v1"], schema["properties"]["target_link_id"]["enum"])
        for field, wrong in (("target_link_id", "al_other"),
                             ("target_artifact_sha256", "b" * 64),
                             ("product_findings", [])):
            with self.subTest(field=field), self.assertRaisesRegex(
                    read_only_results.ResultRejected, "Product Review"):
                read_only_results.validate_payloads(package, result,
                                                    {**review, field: wrong})

    def test_promotion_review_payload_is_bound_to_exact_candidate_content_and_source(self):
        package = json.loads(json.dumps(self.package))
        candidate = {"candidate_id": "cand-a", "content_sha256": "a" * 64,
                     "source_sha256": "b" * 64}
        package["facts"]["promotion_candidate"] = candidate
        package["fact_ids"].append("promotion_candidate")
        package["package_hash"] = read_only_results.digest(
            {key: value for key, value in package.items() if key != "package_hash"})
        result = json.loads(json.dumps(self.result))
        result["fact_refs"].append("promotion_candidate")
        result["sections"][0]["fact_refs"].append("promotion_candidate")
        review = json.loads(json.dumps(self.review))
        review.update(candidate)
        review["fact_coverage"]["promotion_candidate"] = "supported"
        review["candidate_checks"] = {
            "exact_content": True, "source_current": True,
            "critical_bypass_absent": True}
        read_only_results.validate_payloads(package, result, review)
        schema = read_only_report.promotion_review_output_schema(package)
        self.assertEqual(["cand-a"], schema["properties"]["candidate_id"]["enum"])
        for field, wrong in (("candidate_id", "cand-b"),
                             ("content_sha256", "c" * 64),
                             ("source_sha256", "d" * 64)):
            changed = {**review, field: wrong}
            with self.subTest(field=field), self.assertRaisesRegex(
                    read_only_results.ResultRejected, "exact promotion candidate"):
                read_only_results.validate_payloads(package, result, changed)
        malformed = {**review, "candidate_checks": {"exact_content": True}}
        with self.assertRaisesRegex(read_only_results.ResultRejected,
                                    "exact promotion candidate"):
            read_only_results.validate_payloads(package, result, malformed)

    def test_exact_report_and_review_promote_without_fake_test_evidence(self):
        promoted = self.promote()
        self.assertTrue(promoted["result_id"].startswith("tr_"))
        self.assertEqual(states.REVIEWING,
                         tasks.resolve_task(self.conn, self.task_id)["status"])
        kinds = [row["kind"] for row in self.conn.execute(
            "SELECT kind FROM runs WHERE task_id=? ORDER BY id", (self.task_id,))]
        self.assertEqual(["report", "report_review"], kinds)
        self.assertTrue(gate.evaluate(self.conn, self.task_id, self.root).ok)
        self.assertTrue(validate.evaluate(self.conn, self.task_id, self.root).ok)

    def test_promotion_is_idempotent(self):
        first = self.promote()
        second = self.promote()
        self.assertEqual(first["result_id"], second["result_id"])
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) n FROM task_results WHERE task_id=?", (self.task_id,)
        ).fetchone()["n"])

    def test_stale_or_tampered_fact_package_is_rejected(self):
        stale = dict(self.package)
        stale["facts"] = {**stale["facts"], "goal": {"state": "invented"}}
        self.write_outcome(package=stale)
        with self.assertRaisesRegex(read_only_results.ResultRejected, "integrity"):
            self.promote()
        self.write_outcome(fingerprint_value="stale")
        with self.assertRaisesRegex(read_only_results.ResultRejected, "stale"):
            self.promote()

    def test_missing_review_or_unsupported_claim_is_rejected(self):
        bad = dict(self.review)
        bad["unsupported_claims"] = ["근거 없는 주장"]
        bad["verdict"] = "FAIL"
        self.write_outcome(review=bad)
        with self.assertRaisesRegex(read_only_results.ResultRejected, "did not pass"):
            self.promote()

    def test_report_reviewer_self_execution_and_mutation_are_rejected(self):
        self.write_outcome(review_after_fingerprint="changed")
        with self.assertRaisesRegex(read_only_results.ResultRejected,
                                    "REVIEW_TARGET_MUTATED_DURING_REVIEW"):
            self.promote()
        self.write_outcome()
        handoff = json.loads(self.handoff_path.read_text(encoding="utf-8"))
        handoff["artifacts"][2]["body"]["_execution"]["runtime_assignment"] = \
            handoff["artifacts"][1]["body"]["_execution"]["runtime_assignment"]
        self.handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
        telemetry = json.loads(self.telemetry_path.read_text(encoding="utf-8"))
        telemetry["handoff_sha256"] = hashlib.sha256(
            self.handoff_path.read_bytes()).hexdigest()
        self.telemetry_path.write_text(json.dumps(telemetry), encoding="utf-8")
        with self.assertRaises(read_only_results.ResultRejected):
            self.promote()

    def test_legacy_read_only_review_without_lineage_is_preserved_but_ineligible(self):
        self.promote()
        row = self.conn.execute("SELECT * FROM task_results WHERE task_id=?",
                                (self.task_id,)).fetchone()
        package = json.loads(row["fact_package_json"])
        result = json.loads(row["result_payload_json"])
        review = json.loads(row["review_payload_json"])
        result.pop("_execution", None)
        review.pop("_execution", None)
        self.conn.execute(
            "UPDATE task_results SET result_payload_json=?,review_payload_json=?,"
            "artifact_hash=? WHERE task_id=?",
            (json.dumps(result, sort_keys=True), json.dumps(review, sort_keys=True),
             read_only_results.digest({"package": package, "result": result,
                                       "review": review}), self.task_id))
        self.conn.commit()
        self.assertIsNotNone(self.conn.execute(
            "SELECT result_id FROM task_results WHERE task_id=?",
            (self.task_id,)).fetchone())
        self.assertFalse(gate.evaluate(self.conn, self.task_id, self.root).ok)
        self.assertFalse(validate.evaluate(self.conn, self.task_id, self.root).ok)

    def test_read_only_gate_detects_stored_result_tamper(self):
        self.promote()
        self.conn.execute(
            "UPDATE task_results SET result_payload_json='{}' WHERE task_id=?",
            (self.task_id,))
        self.conn.commit()
        self.assertFalse(validate.evaluate(self.conn, self.task_id, self.root).ok)

    def test_implementation_task_cannot_use_report_contract(self):
        other = tasks.create_task(
            self.conn, self.goal, "implement", ["done"],
            execution_policy=self.policy)
        self.assertEqual(tasks.EXECUTION_MODE_IMPLEMENTATION,
                         tasks.execution_mode(tasks.resolve_task(self.conn, other)))

    def test_restart_finishes_durable_result_without_provider_reexecution(self):
        with mock.patch("harness.read_only_results._finalize",
                        side_effect=RuntimeError("crash after durable insert")):
            with self.assertRaisesRegex(RuntimeError, "crash after durable"):
                self.promote()
        self.assertEqual(states.RUNNING,
                         tasks.resolve_task(self.conn, self.task_id)["status"])
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) n FROM task_results WHERE task_id=?", (self.task_id,)
        ).fetchone()["n"])
        self.expire_owner()
        with mock.patch("harness.cli.cmd_complete", self.completion()), \
                mock.patch("harness.dispatcher._invoke_supervisor") as invoke:
            recovered = dispatcher.ReadyTaskDispatcher(self.root).recover_expired()
        invoke.assert_not_called()
        self.assertEqual("COMPLETED_RESULT_RECOVERED", recovered[0]["outcome"])
        self.assertEqual(states.COMPLETED,
                         tasks.resolve_task(self.conn, self.task_id)["status"])
        self.assertIsNotNone(execution_authority.claim(
            self.conn, self.claim["claim_id"])["released_at"])

    def test_restart_promotes_persisted_supervisor_outcome_once(self):
        runs = open_workspace(self.root).runs_dir
        telemetry = runs / f"fixture-{self.run_id}.json"
        handoff = runs / f"fixture-{self.run_id}-handoff.json"
        telemetry.write_bytes(self.telemetry_path.read_bytes())
        handoff.write_bytes(self.handoff_path.read_bytes())
        self.expire_owner()
        with mock.patch("harness.cli.cmd_complete", self.completion()), \
                mock.patch("harness.dispatcher._invoke_supervisor") as invoke:
            recovered = dispatcher.ReadyTaskDispatcher(self.root).recover_expired()
        invoke.assert_not_called()
        self.assertEqual("COMPLETED_RESULT_RECOVERED", recovered[0]["outcome"])
        self.assertEqual(states.COMPLETED,
                         tasks.resolve_task(self.conn, self.task_id)["status"])
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) n FROM task_results WHERE task_id=?", (self.task_id,)
        ).fetchone()["n"])


class _Agent:
    def __init__(self, agent_id):
        self.agent_id = agent_id
        self.permissions = ["Read", "Glob", "Grep"]
        self.capabilities = ["repo.analyze"] if agent_id == "repo-analyst" else [
            "quality.review"]

    def is_usable(self):
        return True


class _Runtime:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def run(self, **_kwargs):
        self.calls += 1
        return Outcome(ok=True, status="COMPLETED",
                       text=json.dumps(self.payload), turns=1, cost_usd=0.01)


class SupervisorReadOnlyReportTests(unittest.TestCase):
    def test_security_admission_producer_uses_task_local_high_not_global_default(self):
        from types import SimpleNamespace
        for mode in ('normal', 'adoption', 'promotion'):
            security = mode != 'normal'
            facts = ({('trust_root_adoption' if mode == 'adoption' else 'promotion_candidate'): {
                'candidate_id': 'tra_' + 'a' * 24, 'manifest_hash': 'a' * 64,
                'content_sha256': 'a' * 64, 'source_sha256': 'b' * 64,
                'source': {'source_sha256': 'b' * 64}}} if security else {'goal': {}})
            args = SimpleNamespace(provider='codex', goal='fixture selection',
                read_only_fact_package={'facts': facts, 'fact_ids': list(facts)})
            with mock.patch.object(supervisor_cli, 'runtime_for_route',
                                   side_effect=[SimpleNamespace(), SimpleNamespace()]) as selected, \
                    mock.patch.object(supervisor_cli, 'observe', side_effect=lambda r, *a, **k: r), \
                    mock.patch.object(read_only_report, 'run',
                                      side_effect=RuntimeError('selection-only fixture')) as execution:
                with self.assertRaisesRegex(RuntimeError, 'selection-only fixture'):
                    supervisor_cli._run_governed_read_only(args, ws=None, known=[],
                        supervisor_run_id='fixture', assignment_context=None)
                self.assertEqual(selected.call_count, 2)
                self.assertEqual(execution.call_args.kwargs['timeout'],
                                 3600 if mode == 'adoption' else 900)
                reporter = execution.call_args.kwargs['reporter_adapter']
                reviewer = execution.call_args.kwargs['reviewer_adapter']
                self.assertEqual(getattr(reporter, 'report_continuations', 0),
                                 5 if mode == 'adoption' else 0)
                self.assertEqual(getattr(reviewer, 'report_continuations', 0), 0)
                for call in selected.call_args_list:
                    self.assertEqual(call.kwargs['reasoning_override'],
                                     'high' if security else None)
                    self.assertEqual(bool(call.kwargs['escalation_reason']), security)

    def test_governed_runtime_assignment_db_write_is_not_source_mutation(self):
        with tempfile.TemporaryDirectory(prefix="report-canonical-db-") as temporary:
            root = Path(temporary)
            (root / ".claude").mkdir()
            (root / "_workspace").mkdir()
            state = root / "_workspace" / "harness.db"
            state.write_bytes(b"unattributed")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "_workspace/harness.db"],
                           cwd=root, check=True)
            package = {"fact_ids": ["goal"],
                       "facts": {"goal": {"state": "active"}}}
            package["package_hash"] = read_only_results.digest(package)
            report = {"summary": "active", "sections": [{"title": "state",
                      "fact_refs": ["goal"]}], "fact_refs": ["goal"]}
            review = {"checked": ["summary"],
                      "fact_coverage": {"goal": "supported"},
                      "unsupported_claims": [], "verdict": "PASS"}

            class AssignedRuntime(_Runtime):
                def run(self, **kwargs):
                    outcome = super().run(**kwargs)
                    state.write_bytes(state.read_bytes() + b"-assignment")
                    outcome.raw = {"runtime_assignment": {"assignment_id":
                                                          str(self.calls)}}
                    return outcome

            workspace = replace(open_workspace(root).since_now(),
                                canonical_root=root)
            execution = read_only_report.run(
                workspace=workspace, goal="status", fact_package=package,
                agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                reporter_adapter=AssignedRuntime(report),
                reviewer_adapter=AssignedRuntime(review))
            self.assertEqual("complete", execution.verdict)
            self.assertEqual([], execution.changed_files)

            state.write_bytes(b"before")
            execution = read_only_report.run(
                workspace=workspace, goal="status", fact_package=package,
                agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                reporter_adapter=_Runtime(report), reviewer_adapter=_Runtime(review))
            self.assertEqual("blocked", execution.verdict)
            self.assertIn("_workspace/harness.db", execution.changed_files)

    def test_phase6_evidence_reconciliation_uses_exact_decision_not_phase3_path(self):
        package = {"fact_ids": ["trust_root_adoption"],
                   "facts": {"trust_root_adoption": {
                       "candidate_id": "tra_evidence_reconciliation",
                       "manifest_hash": "a" * 64,
                       "source": {"source_sha256": "b" * 64},
                       "targets": [{"path": "company/delivery_spine.py",
                                    "decision": "PHASE6_EVIDENCE_RECONCILIATION_ADOPTION"}]}}}
        for prompt in (read_only_report._result_prompt("evidence", package),
                       read_only_report._review_prompt(package, {})):
            self.assertIn("Phase 6 Evidence Reconciliation", prompt)
            self.assertNotIn("이것은 Phase 3 Engineering Quality", prompt)

    def test_phase6_design_rework_prompts_override_old_phase3_path_match(self):
        package = {"fact_ids": ["trust_root_adoption"],
                   "facts": {"trust_root_adoption": {
                       "candidate_id": "tra_design_rework",
                       "manifest_hash": "a" * 64,
                       "source": {"source_sha256": "b" * 64},
                       "targets": [{"path": "company/delivery_spine.py",
                                    "decision": "PHASE6_DESIGN_REWORK_ADOPTION"}]}}}
        producer = read_only_report._result_prompt("design rework", package)
        reviewer = read_only_report._review_prompt(package, {})
        for prompt in (producer, reviewer):
            self.assertIn("Phase 6 Design Rework", prompt)
            self.assertNotIn("이것은 Phase 3 Engineering Quality", prompt)

    def test_phase6_adoption_prompts_override_older_phase_path_matches(self):
        package = {"fact_ids": ["trust_root_adoption"],
                   "facts": {"trust_root_adoption": {
                       "candidate_id": "tra_cross_root",
                       "manifest_hash": "a" * 64,
                       "source": {"source_sha256": "b" * 64},
                       "targets": [
                           {"path": "company/planning_quality.py",
                            "decision": "PHASE6_CROSS_ROOT_ADOPTION"},
                           {"path": "harness/dispatcher.py",
                            "decision": "PHASE6_CROSS_ROOT_ADOPTION"}]}}}
        producer = read_only_report._result_prompt("cross-root", package)
        reviewer = read_only_report._review_prompt(package, {})
        for prompt in (producer, reviewer):
            self.assertIn("Phase 6", prompt)
            self.assertTrue("source root" in prompt or "source-root" in prompt)
            self.assertNotIn("이것은 Phase 5 Planning Quality", prompt)

    def test_phase5_adoption_prompts_select_planning_scope_over_phase3(self):
        package = {"fact_ids": ["trust_root_adoption"],
                   "facts": {"trust_root_adoption": {
                       "candidate_id": "tra_test",
                       "manifest_hash": "a" * 64,
                       "source": {"source_sha256": "b" * 64},
                       "targets": [{"path": "company/delivery_spine.py"},
                                   {"path": "company/planning_quality.py"}]}}}
        producer = read_only_report._result_prompt("Phase 5", package)
        reviewer = read_only_report._review_prompt(package, {})
        self.assertIn("Phase 5 Planning Quality", producer)
        self.assertIn("Phase 5 Planning Quality", reviewer)
        self.assertIn("Project clarification", reviewer)
        self.assertNotIn("Phase 3 Engineering Quality 변경의 정확한", producer)
        self.assertNotIn("Phase 3 Engineering Quality의 독립", reviewer)

    def test_security_reporter_has_strict_task_result_json_schema(self):
        schema = read_only_report.report_output_schema(
            {"fact_ids": ["goal", "trust_root_adoption"]})
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            {"summary", "sections", "fact_refs", "limitations", "next_actions"},
            set(schema["required"]))
        self.assertEqual(["goal", "trust_root_adoption"],
                         schema["properties"]["fact_refs"]["items"]["enum"])
        section = schema["properties"]["sections"]["items"]
        self.assertEqual({"title", "content", "fact_refs"},
                         set(section["required"]))

    def test_adoption_reporter_must_recompute_manifest_and_scoped_source_identity(self):
        package = {"fact_ids": ["trust_root_adoption"],
                   "facts": {"trust_root_adoption": {
                       "candidate_id": "tra_prompt_fixture",
                       "candidate_path": "/tmp/candidate.json",
                       "manifest_hash": "a" * 64,
                       "source": {"source_sha256": "b" * 64}}}}
        prompt = read_only_report._result_prompt("Review exact candidate", package)
        self.assertIn("candidate_path", prompt)
        self.assertIn("manifest_hash", prompt)
        self.assertIn("source_identity", prompt)
        self.assertIn("저장소 전체가 아니라 Git 추적 파일", prompt)
        self.assertIn("_workspace, Git 내부", prompt)
        self.assertIn("검사했다고 주장하지 마라", prompt)
        self.assertIn("두 계산을 생략했다면 전체 PASS를 주장하지 마라", prompt)
        self.assertIn("아직 실행되지 않은 독립 Reviewer의", prompt)
        self.assertIn("PASS나 완료된 독립 Review를 자신의 결론으로 주장하지 마라", prompt)
        self.assertIn("기준선과 바이트가", prompt)
        self.assertIn("현재 동작 분석을 생략하지 마라", prompt)
        self.assertIn("보조 순회는 -1", prompt)
        self.assertIn("실제 크기를 기록한다고 일반화하지 마라", prompt)
        for actual in (prompt, read_only_report._review_prompt(package, {})):
            self.assertIn("adoption_infrastructure의 해시 결속과 SELF_INTEGRITY 보호는 구분하라", actual)
            self.assertIn("비보호 의존", actual)
            self.assertIn("promotion.trust_root_files", actual)
            self.assertNotIn("null인 신규 보호 파일", actual)

    def test_adoption_reviewer_receives_real_producer_trace_reference(self):
        with tempfile.TemporaryDirectory(prefix="producer-trace-") as temporary:
            sessions = Path(temporary)
            session_ref = "12345678-1234-1234-1234-123456789abc"
            trace = sessions / f"rollout-{session_ref}.jsonl"
            trace.write_text('{"type":"CommandExecution","command":"source_identity"}\n',
                             encoding="utf-8")
            reference = read_only_report._producer_trace_reference(
                session_ref, sessions_root=sessions)
            self.assertEqual(str(trace), reference["path"])
            self.assertEqual(hashlib.sha256(trace.read_bytes()).hexdigest(),
                             reference["sha256"])
            package = {"fact_ids": ["trust_root_adoption"],
                       "facts": {"trust_root_adoption": {
                           "candidate_id": "tra_example", "manifest_hash": "a" * 64,
                           "source": {"source_sha256": "b" * 64}}}}
            prompt = read_only_report._review_prompt(
                package, {"summary": "verified"}, producer_trace=reference)
            self.assertIn(str(trace), prompt)
            self.assertIn(reference["sha256"], prompt)
            self.assertEqual({}, read_only_report._producer_trace_reference(
                "../untrusted", sessions_root=sessions))

    def test_adoption_review_never_starts_without_producer_execution_trace(self):
        with tempfile.TemporaryDirectory(prefix="adoption-trace-gate-") as temporary:
            root = Path(temporary)
            (root / ".claude").mkdir()
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            package = {"fact_ids": ["trust_root_adoption"],
                       "facts": {"trust_root_adoption": {
                           "candidate_id": "tra_example", "manifest_hash": "a" * 64,
                           "source": {"source_sha256": "b" * 64}}}}
            package["package_hash"] = read_only_results.digest(package)
            reporter = _Runtime({
                "summary": "candidate report",
                "sections": [{"title": "identity", "content": "candidate",
                              "fact_refs": ["trust_root_adoption"]}],
                "fact_refs": ["trust_root_adoption"],
                "limitations": [], "next_actions": []})
            reviewer = _Runtime({"verdict": "PASS"})
            execution = read_only_report.run(
                workspace=open_workspace(root).since_now(), goal="adoption",
                fact_package=package,
                agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                reporter_adapter=reporter, reviewer_adapter=reviewer)
            self.assertEqual("blocked", execution.verdict)
            self.assertIn("PRODUCER_TRACE_MISSING_OR_AMBIGUOUS",
                          execution.steps[-1].detail)
            self.assertEqual(0, reviewer.calls)

    def test_adoption_review_rejects_producer_trace_changed_during_review(self):
        with (tempfile.TemporaryDirectory(prefix="adoption-review-target-") as target,
              tempfile.TemporaryDirectory(prefix="adoption-producer-trace-") as traces):
            root, sessions = Path(target), Path(traces)
            (root / ".claude").mkdir()
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            session_ref = "12345678-1234-1234-1234-123456789abc"
            trace = sessions / f"rollout-{session_ref}.jsonl"
            trace.write_text('{"command":"source_identity"}\n', encoding="utf-8")
            package = {"fact_ids": ["trust_root_adoption"],
                       "facts": {"trust_root_adoption": {
                           "candidate_id": "tra_example", "manifest_hash": "a" * 64,
                           "source": {"source_sha256": "b" * 64}}}}
            package["package_hash"] = read_only_results.digest(package)

            class Producer(_Runtime):
                def run(self, **kwargs):
                    self.calls += 1
                    return Outcome(ok=True, status="COMPLETED",
                                   text=json.dumps(self.payload), turns=1,
                                   cost_usd=0.01,
                                   provider_session_ref=session_ref)

            class MutatingReview(_Runtime):
                def run(self, **kwargs):
                    trace.write_text('{"command":"tampered"}\n', encoding="utf-8")
                    return super().run(**kwargs)

            reporter = Producer({
                "summary": "candidate report",
                "sections": [{"title": "identity", "content": "candidate",
                              "fact_refs": ["trust_root_adoption"]}],
                "fact_refs": ["trust_root_adoption"],
                "limitations": [], "next_actions": []})
            reviewer = MutatingReview({"verdict": "PASS"})
            original = read_only_report._producer_trace_reference
            with mock.patch.object(
                    read_only_report, "_producer_trace_reference",
                    side_effect=lambda ref: original(ref, sessions_root=sessions)):
                execution = read_only_report.run(
                    workspace=open_workspace(root).since_now(), goal="adoption",
                    fact_package=package,
                    agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                    reporter_adapter=reporter, reviewer_adapter=reviewer)
            self.assertEqual("blocked", execution.verdict)
            self.assertIn("PRODUCER_TRACE_CHANGED_DURING_REVIEW",
                          execution.steps[-1].detail)
            self.assertEqual((1, 1), (reporter.calls, reviewer.calls))

    def test_provider_policy_route_is_not_shadowed_by_cli_argv_router(self):
        selected = supervisor_cli.provider_route(Role.ROOT, Risk.NORMAL)
        self.assertEqual(Role.ROOT, selected.role)
        self.assertEqual(["run", "status report"],
                         supervisor_cli.route(["status report"]))

    def test_reporter_and_reviewer_create_linked_artifacts_without_writes(self):
        with tempfile.TemporaryDirectory(prefix="report-supervisor-") as temporary:
            root = Path(temporary)
            (root / ".claude").mkdir()
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            package = {
                "schema_version": 1, "task_id": 1, "request": "status",
                "fact_ids": ["goal"], "facts": {"goal": {"state": "active"}},
                "sources": {"goal": "harness.db:goals"},
            }
            package["package_hash"] = read_only_results.digest(package)
            result_payload = {
                "summary": "Goal은 active입니다.",
                "sections": [{"title": "상태", "content": "active",
                              "fact_refs": ["goal"]}],
                "fact_refs": ["goal"], "limitations": [], "next_actions": [],
            }
            review_payload = {
                "checked": ["summary"], "fact_coverage": {"goal": "supported"},
                "unsupported_claims": [], "verdict": "PASS",
            }
            reporter, reviewer = _Runtime(result_payload), _Runtime(review_payload)
            execution = read_only_report.run(
                workspace=open_workspace(root).since_now(), goal="status",
                fact_package=package,
                agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                reporter_adapter=reporter, reviewer_adapter=reviewer)
            self.assertEqual("complete", execution.verdict)
            self.assertEqual([], execution.changed_files)
            self.assertEqual(["CanonicalFactPackage", "TaskResult", "ResultReview"],
                             [artifact.kind for artifact in execution.handoff.all()])
            self.assertEqual((1, 1), (reporter.calls, reviewer.calls))

    def test_read_only_reviewer_mutating_target_is_blocked(self):
        with tempfile.TemporaryDirectory(prefix="report-review-mutation-") as temporary:
            root = Path(temporary)
            (root / ".claude").mkdir()
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            package = {"fact_ids": ["goal"], "facts": {"goal": {"state": "active"}}}
            package["package_hash"] = read_only_results.digest(package)
            reporter = _Runtime({
                "summary": "active", "sections": [{"title": "state",
                "fact_refs": ["goal"]}], "fact_refs": ["goal"]})
            class MutatingReview(_Runtime):
                def run(self, **kwargs):
                    (root / "changed_by_reviewer.py").write_text(
                        "VALUE = 2\n", encoding="utf-8")
                    return super().run(**kwargs)
            reviewer = MutatingReview({
                "checked": ["summary"], "fact_coverage": {"goal": "supported"},
                "unsupported_claims": [], "verdict": "PASS"})
            execution = read_only_report.run(
                workspace=open_workspace(root).since_now(), goal="status",
                fact_package=package,
                agents=[_Agent("repo-analyst"), _Agent("code-reviewer")],
                reporter_adapter=reporter, reviewer_adapter=reviewer)
            self.assertEqual("blocked", execution.verdict)
            self.assertIn("REVIEW_TARGET_MUTATED_DURING_REVIEW",
                          execution.steps[-1].detail)


class ReadOnlyDispatcherIntegrationTests(unittest.TestCase):
    def test_dispatcher_uses_report_contract_and_existing_completion_transition(self):
        with tempfile.TemporaryDirectory(prefix="report-dispatcher-") as temporary:
            root = Path(temporary)
            (root / ".claude").mkdir()
            (root / ".gitignore").write_text("_workspace/\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            conn = db.connect(root)
            goal = tasks.create_goal(conn, "status")
            policy = execution_authority.define_policy(
                conn, policy_ref="report-policy", project_id=None,
                automated_allowed=True, source="test")
            task_id = tasks.create_task(
                conn, goal, "변경 없이 상태를 요약해줘", ["근거"],
                validation={"execution_mode": "READ_ONLY_REPORT",
                            "goal_id": goal}, execution_policy=policy)
            tasks.refresh_ready(conn, goal)

            def fake_supervisor(root_value, task, run_id, package):
                claim = execution_authority.active_claim_for_task(conn, task_id)
                bindings = {}
                for agent, role in (("repo-analyst", "root"),
                                    ("code-reviewer", "internal_reviewer")):
                    assignment = durable.begin_runtime_assignment(
                        task_id, agent_manifest_id=agent, root=root,
                        run_id=run_id, provider="codex", role=role)
                    durable.end_runtime_assignment(
                        claim["execution_unit_id"], assignment["assignment_id"],
                        root=root, terminal_status="COMPLETED",
                        provider_session_ref=f"session-{agent}")
                    item = json.loads(durable.runtime_assignment_path(
                        assignment["assignment_id"], root=root).read_text(
                            encoding="utf-8"))
                    bindings[agent] = {key: item.get(key) for key in (
                        "assignment_id", "runtime_instance_id", "task_id",
                        "attempt_number", "execution_unit_id", "run_id",
                        "agent_manifest_id", "provider", "role",
                        "provider_session_ref")}
                result_payload = {
                    "summary": "현재 상태를 확인했습니다.",
                    "sections": [{"title": "상태", "content": "요약",
                                  "fact_refs": ["goal", "tasks"]}],
                    "fact_refs": ["goal", "tasks"],
                    "limitations": [], "next_actions": [],
                }
                review_payload = {
                    "checked": ["summary"],
                    "fact_coverage": {"goal": "supported", "tasks": "supported"},
                    "unsupported_claims": [], "verdict": "PASS",
                }
                current = fingerprint.worktree_fingerprint(root)
                result_payload["_execution"] = {
                    "runtime_assignment": bindings["repo-analyst"]}
                review_payload["_execution"] = {
                    "runtime_assignment": bindings["code-reviewer"],
                    "review_target": {"before_fingerprint": current,
                                      "after_fingerprint": current}}
                handoff = {"artifacts": [
                    {"kind": "CanonicalFactPackage", "producer": "harness",
                     "artifact_id": "facts", "stands_on": [], "body": package},
                    {"kind": "TaskResult", "producer": "repo-analyst",
                     "artifact_id": "result", "stands_on": ["facts"],
                     "body": result_payload},
                    {"kind": "ResultReview", "producer": "code-reviewer",
                     "artifact_id": "review", "stands_on": ["facts", "result"],
                     "body": review_payload}], "findings": []}
                runs = open_workspace(root).runs_dir
                handoff_path = runs / f"fixture-{run_id}-handoff.json"
                handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
                telemetry = {
                    "run_id": run_id, "task_id": task_id,
                    "claim_id": claim["claim_id"],
                    "execution_unit_id": claim["execution_unit_id"],
                    "repository_fingerprint": fingerprint.worktree_fingerprint(root),
                    "handoff_sha256": hashlib.sha256(
                        handoff_path.read_bytes()).hexdigest(),
                    "final_result": "complete",
                }
                (runs / f"fixture-{run_id}.json").write_text(
                    json.dumps(telemetry), encoding="utf-8")
                return 0

            def complete(args):
                self.assertTrue(validate.evaluate(conn, args.task, root).ok)
                tasks.transition(conn, args.task, states.COMPLETED, "gate",
                                 "fixture canonical gate passed")
                return 0

            with mock.patch("harness.dispatcher._invoke_supervisor", fake_supervisor), \
                    mock.patch("harness.cli.cmd_complete", complete):
                outcome = dispatcher.ReadyTaskDispatcher(
                    root, owner_id="report-dispatcher").dispatch_once()
            self.assertEqual("COMPLETED", outcome.outcome)
            self.assertEqual(states.COMPLETED,
                             tasks.resolve_task(conn, task_id)["status"])
            self.assertEqual(1, conn.execute(
                "SELECT COUNT(*) n FROM task_results WHERE task_id=?", (task_id,)
            ).fetchone()["n"])
            conn.close()


if __name__ == "__main__":
    unittest.main()
