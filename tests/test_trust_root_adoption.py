"""Exact-byte trust-root adoption reuses governed Task and Web receipts."""
from __future__ import annotations

import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sqlite3
import subprocess
import shutil
import tempfile
import threading
import unittest
import uuid
from unittest.mock import patch

from harness import (db, durable, execution_authority, promotion,
                     read_only_results, recovery, self_integrity, states, tasks)
from harness import trust_root_adoption as adoption
from company_session.store import SessionStore
from supervisor.read_only_report import _review_prompt, adoption_review_output_schema
from tests.test_read_only_results import ReadOnlyResultFixture
from web_control_plane.command_plane import request_digest
from web_control_plane.operator_auth import OperatorAuthStore, PrincipalRegistry, IdempotencyConflict
from web_control_plane.sanctioned_commands import TrustRootAdoptionAdapter
from web_control_plane.server import serve
from tests.test_web_read_model import Fixture, SID


def _candidate(source=None):
    source = source or {"head": "f" * 40, "source_sha256": "a" * 64,
                        "file_count": 10, "worktree_fingerprint": "b" * 64}
    targets = [{"path": path, "decision": "ACCEPT_CURRENT",
                "baseline_sha256": "1" * 64, "current_sha256": "2" * 64,
                "founder_accepted_sha256": adoption.FOUNDER_ACCEPTED_HASHES[path],
                "semantic_change": adoption.SEMANTIC_CHANGES[path],
                "historical_provenance": adoption.HISTORY[path],
                "accepted_tradeoff": adoption.TRADEOFFS[path]}
               for path in adoption.TARGETS]
    manifest = {"schema_version": 1, "company_session_id": "cs_fixture",
                "source": source, "targets": targets,
                "founder_decision_context": {
                    "source": "Founder conversation disposition; not an Authority receipt",
                    "meaning": "current ACCEPT_CURRENT adoption intent for all five targets",
                    "historical_authorization": "not certified; provenance gaps remain",
                    "authenticated_human_approval": "required only after independent technical Review PASS",
                },
                "security_repair": adoption.SECURITY_REPAIR,
                "legacy_boundary": adoption.LEGACY_BOUNDARY,
                "review_question": "Is this current adoption technically safe?",
                "focused_test_evidence": {"result": "PASS", "count": 74},
                "threat_model": "PRIVATE FOUNDER-OPERATED LEGACY HUMAN-OVERSIGHT",
                "worker_isolation": "DEFERRED HARDENING"}
    digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
    return {"candidate_id": "tra_" + digest[:24],
            "manifest_hash": digest, "manifest": manifest}


def _stage_d_candidate():
    candidate = _candidate()
    manifest = candidate["manifest"]
    manifest["schema_version"] = 2
    manifest["targets"][1]["current_sha256"] = (
        adoption.PROMOTION_STAGE_D_REPAIR_SHA256)
    manifest["targets"].append({
        "path": adoption.STAGE_D_REPAIR_TARGET,
        "decision": "SECURITY_REPAIR_TO_ACCEPTED_BEHAVIOR",
        "baseline_sha256": adoption.TRUST_MONOTONIC_BASELINE_SHA256,
        "current_sha256": adoption.TRUST_MONOTONIC_STAGE_D_REPAIR_SHA256,
        "semantic_change": adoption.STAGE_D_REPAIR["trust_monotonic_change"],
        "historical_provenance": "CURRENT TRUSTED BASELINE; NEW STAGE D REPAIR",
        "accepted_tradeoff": "No intentional trust reduction",
    })
    manifest["stage_d_repair"] = adoption.STAGE_D_REPAIR
    digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
    candidate["candidate_id"] = "tra_" + digest[:24]
    candidate["manifest_hash"] = digest
    return candidate


def _phase1_candidate():
    candidate = _candidate()
    manifest = candidate["manifest"]
    manifest["schema_version"] = 3
    manifest["targets"] = [{
        "path": path, "decision": "PHASE1_DELIVERY_GATE_REPAIR",
        "baseline_sha256": None if path == "company/delivery_spine.py" else "1" * 64,
        "current_sha256": "2" * 64,
        "semantic_change": adoption.PHASE1_SEMANTICS[path],
        "historical_provenance": "CURRENT TRUSTED BASELINE; NEW PHASE 1 CHANGE",
        "accepted_tradeoff": "No intentional trust reduction",
    } for path in adoption.PHASE1_TARGETS]
    manifest["phase1_change"] = adoption.PHASE1_SEMANTICS
    digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
    candidate["candidate_id"] = "tra_" + digest[:24]
    candidate["manifest_hash"] = digest
    return candidate


def _technical_review(candidate, verdict="PASS"):
    return {
        "verdict": verdict, "candidate_id": candidate["candidate_id"],
        "manifest_hash": candidate["manifest_hash"],
        "source_fingerprint": candidate["manifest"]["source"]["source_sha256"],
        "criteria": {name: "PASS" for name in adoption.REVIEW_CRITERIA},
        "blocking_reasons": [],
    }


class ReviewContractTests(unittest.TestCase):
    def setUp(self):
        self.candidate = _candidate()
        self.fact = {"candidate_id": self.candidate["candidate_id"],
                     "manifest_hash": self.candidate["manifest_hash"],
                     "source": self.candidate["manifest"]["source"]}

    def test_pass_and_structured_fail_parse(self):
        adoption.validate_review_contract(self.fact, _technical_review(self.candidate))
        failed = _technical_review(self.candidate, "FAIL")
        failed["criteria"]["critical_trust_bypass"] = "FAIL"
        failed["blocking_reasons"] = ["internal snapshot bypass"]
        adoption.validate_review_contract(self.fact, failed)

    def test_malformed_or_wrong_target_fails_closed(self):
        for key, value in (("candidate_id", "tra_wrong"),
                           ("manifest_hash", "0" * 64),
                           ("source_fingerprint", "0" * 64)):
            altered = _technical_review(self.candidate)
            altered[key] = value
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.validate_review_contract(self.fact, altered)
        for altered in ({"verdict": "PASS"},
                        {**_technical_review(self.candidate), "criteria": {}},
                        {**_technical_review(self.candidate), "blocking_reasons": ["defect"]}):
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.validate_review_contract(self.fact, altered)


class FocusedEvidenceContractTests(unittest.TestCase):
    def test_sanctioned_evidence_reference_is_resolvable_and_hash_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / "README.md").write_text("fixture\n", encoding="utf-8")
            subprocess.run(["git", "add", "README.md"], cwd=root, check=True)
            subprocess.run(["git", "-c", "user.name=Test",
                            "-c", "user.email=test@example.invalid",
                            "commit", "-qm", "fixture"], cwd=root, check=True)
            store = SessionStore(root)
            session_id = store.create("focused test Evidence", provider="codex",
                                      provider_session_ref="fixture")['session']['company_session_id']
            source = _candidate()["manifest"]["source"]
            artifact = root / "_workspace/trust-root-adoptions/test-runs/run.json"
            artifact.parent.mkdir(parents=True)
            artifact.write_text(json.dumps({"company_session_id": session_id,
                "result": "PASS", "returncode": 0, "source": source,
                "source_sha256": source["source_sha256"],
                "modules": list(adoption.FOCUSED_MODULES),
                "commands": ["python -m unittest focused -q"],
                "pass_count": 1, "fail_count": 0, "output": "Ran 1 test\n\nOK\n"}),
                encoding="utf-8")
            receipt = store.register_evidence(session_id,
                artifact_path=artifact.relative_to(root).as_posix(), provider="codex",
                producer="trust-root-focused-test-runner", status="PASS",
                expected_version=store.state_version(session_id))
            with patch.object(adoption, "_source", return_value=source), \
                 patch.object(adoption, "_company_session_id", return_value=session_id):
                result = adoption._registered_focused_evidence(root, receipt["evidence_id"])
                self.assertEqual(artifact.relative_to(root).as_posix(),
                                 result["artifact_path"])
                artifact.write_text(artifact.read_text() + "tamper", encoding="utf-8")
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption._registered_focused_evidence(root, receipt["evidence_id"])
class CandidateContractTests(unittest.TestCase):
    def test_governed_role_selection_signature_dependency_is_protected(self):
        from registry.models import AgentManifest, Verification
        from registry import integrity, verify
        from supervisor import read_only_report
        from supervisor.registry_client import RegistryClient
        from harness import policy
        root = Path(__file__).resolve().parents[1]
        for module in (integrity, verify):
            rel = Path(module.__file__).resolve().relative_to(root).as_posix()
            self.assertIn(rel, adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES)
            self.assertTrue(policy.is_constitution(rel))
            self.assertIn(rel, self_integrity.subjects())
        agent = AgentManifest(agent_id='code-reviewer', name='fixture',
            description='test-owned active signature check', version='1',
            capabilities=['quality.review'], permissions=['Read'],
            verification=Verification(status='verified', verified_at='fixture', version='1'))
        with patch.object(integrity, 'load_key', return_value=b'test-owned-key'), \
                patch.object(RegistryClient, 'all', return_value=[agent]):
            agent.verification.signature = integrity.sign(agent)
            self.assertEqual([agent], RegistryClient().usable('quality.review'))
            self.assertIs(agent, read_only_report._usable([agent], 'code-reviewer'))
            agent.permissions.append('Write')
            self.assertEqual([], RegistryClient().usable('quality.review'))
            with self.assertRaisesRegex(RuntimeError, 'verified code-reviewer'):
                read_only_report._usable([agent], 'code-reviewer')
            # Exercise the actual lazy re-verification branch without a live
            # Provider or canonical Registry writes. A manifest with excessive
            # read-only-role permissions is signed REJECTED, not auto-trusted.
            from supervisor import cli as supervisor_cli
            from types import SimpleNamespace
            client = SimpleNamespace(all=lambda: [agent], save=lambda a: None)
            adapter = SimpleNamespace(available=lambda: False,
                                      unavailable_reason=lambda: 'fixture unavailable')
            args = SimpleNamespace(provider='codex', registry_url=None, registry=None,
                                   execution_mode='READ_ONLY_REPORT')
            with patch.object(supervisor_cli, '_preflight', return_value=[]), \
                    patch.object(supervisor_cli, 'RegistryClient', return_value=client), \
                    patch.object(supervisor_cli, 'provider_runtime', return_value=adapter), \
                    patch.object(verify, 'verify', wraps=verify.verify) as invoked:
                self.assertIs(client, supervisor_cli._ready(args, echo=lambda *a: None))
                invoked.assert_called_once_with(agent, adapter)
            self.assertEqual('rejected', agent.verification.status)
            self.assertTrue(integrity.is_trusted(agent))
            self.assertFalse(agent.is_usable())

    def test_provider_execution_declared_paths_and_cache_writes_are_protected(self):
        from harness import policy, guard
        for rel in adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES:
            self.assertTrue(policy.is_constitution(rel), rel)
            self.assertIn(rel, self_integrity.subjects())
            self.assertTrue(guard.inspect('Write', {'file_path': rel},
                                          Path(__file__).resolve().parents[1]), rel)
        for rel in adoption.PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS:
            self.assertTrue(policy.is_constitution(rel + 'tampered.pyc'), rel)
            self.assertTrue(guard.inspect('Write', {'file_path': rel + 'tampered.pyc'},
                                          Path(__file__).resolve().parents[1]), rel)

    def test_provider_top_level_local_import_load_slice_is_protected(self):
        import ast
        import importlib.util
        from harness import policy
        root = Path(__file__).resolve().parents[1]
        queue = ['supervisor.cli', 'supervisor.providers', 'supervisor.read_only_report',
                 # These roots are invoked lazily from protected Dispatcher /
                 # delivery predicates, not from the original CLI import slice.
                 'context_efficiency.execution', 'context_efficiency.assurance',
                 'company.browser_quality', 'company.project_source',
                 'company.db', 'engineering_quality.delivery',
                 'engineering_quality.source', 'supervisor.research',
                 'engineering_quality.policy', 'engineering_quality.perspectives',
                 'company.design.critic', 'company.orchestrator',
                 'company.planning_completion', 'company.planning',
                 'company.lifecycle', 'registry.cli',
                 'supervisor.browser_quality_bridge',
                 'supervisor.product_review_bridge',
                 'web_control_plane.read_only', 'web_control_plane.work_request']
        seen = set()
        def local(name):
            base = root.joinpath(*name.split('.'))
            if base.with_suffix('.py').is_file():
                return base.with_suffix('.py')
            return base / '__init__.py' if (base / '__init__.py').is_file() else None
        while queue:
            name = queue.pop()
            path = local(name)
            if path is None or name in seen:
                continue
            seen.add(name)
            self.assertTrue(policy.is_constitution(path.relative_to(root).as_posix()), name)
            parts = name.split('.')
            queue.extend('.'.join(parts[:i]) for i in range(1, len(parts)))
            package = name if path.name == '__init__.py' else name.rsplit('.', 1)[0]
            for node in ast.parse(path.read_text()).body:
                # Existing Web package exports are read-only projections, not
                # this approved decision slice. Explicitly disclose their
                # eager imports rather than claim universal startup closure.
                if name == 'web_control_plane':
                    continue
                if isinstance(node, ast.Import):
                    queue.extend(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom):
                    base = (importlib.util.resolve_name('.' * node.level + (node.module or ''), package)
                            if node.level else node.module or '')
                    queue.append(base)
                    queue.extend(base + '.' + a.name for a in node.names if a.name != '*')
        self.assertIn('supervisor.providers', seen)
        self.assertTrue({'context_efficiency.execution', 'context_efficiency.assurance',
                         'company.browser_quality', 'engineering_quality.delivery',
                         'engineering_quality.source', 'engineering_quality.metrics',
                         'company.project_source', 'company.db', 'company'} <= seen)
        # This checks literal top-level imports, not conditional/dynamic runtime completeness.

    def test_current_function_import_frontier_is_explicitly_classified(self):
        """Catch a new decision dependency before paying for another Review.

        This is a bounded static inventory, not Python import isolation.
        Advisory Knowledge and display/startup code remain outside the
        approved policy scope and must be disclosed to the real Reviewer.
        """
        import ast
        import importlib.util
        from harness import policy
        root = Path(__file__).resolve().parents[1]
        allowed = {
            'harness/context.py': 'legacy advisory context CLI',
            'harness/memory.py': 'legacy memory/evolution CLI, not outcome admission',
            'harness/isolate.py': 'legacy isolated candidate experiment CLI',
            'knowledge/context.py': 'advisory fail-soft Knowledge projection',
            'knowledge/gateway.py': 'advisory fail-soft Knowledge access',
            'registry/server.py': 'optional Registry server CLI',
            'supervisor/shell.py': 'optional interactive shell CLI',
            'web_control_plane/office_projection.py': 'read-only UI export, eager import disclosed',
            'web_control_plane/organization.py': 'read-only UI export, eager import disclosed',
            'web_control_plane/snapshot.py': 'read-only UI export, eager import disclosed',
            'web_control_plane/task_detail.py': 'read-only UI task-detail projection',
            'web_control_plane/knowledge.py': 'scoped Gateway projection and explicit RAW source import; no execution/promotion/Authority writes',
            'knowledge/errors.py': 'Knowledge exception definitions, no admission decisions',
            # Founder-only public_provider_readiness() projection; pairing and
            # execution still require the existing protected authorization.
            'deploy/authority/preflight.py': 'operator-only readiness metadata; no execution or outcome admission',
        }
        frontier = set()
        def local(name):
            base = root.joinpath(*name.split('.'))
            if base.with_suffix('.py').is_file():
                return base.with_suffix('.py')
            return base / '__init__.py' if (base / '__init__.py').is_file() else None
        for rel in policy.TRUSTED_HARNESS_PATHS:
            path = root / rel
            if not path.is_file() or path.suffix != '.py':
                continue
            name = rel[:-3].replace('/', '.')
            package = name[:-9] if name.endswith('.__init__') else name.rsplit('.', 1)[0]
            for node in ast.walk(ast.parse(path.read_text())):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    base = (importlib.util.resolve_name('.' * node.level + (node.module or ''), package)
                            if node.level else node.module or '')
                    names = [base] + [base + '.' + a.name for a in node.names if a.name != '*']
                for imported in names:
                    target = local(imported)
                    if target and not policy.is_constitution(target.relative_to(root).as_posix()):
                        frontier.add(target.relative_to(root).as_posix())
        self.assertEqual(frontier, set(allowed))
        for critical in ('supervisor/research.py', 'engineering_quality/policy.py',
                         'engineering_quality/perspectives.py', 'company/planning_completion.py',
                         'company/orchestrator.py'):
            self.assertIn(critical, adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES)
            self.assertNotIn(critical, frontier)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.candidate = _candidate()
        path = adoption.candidate_path(self.root, self.candidate["candidate_id"])
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(self.candidate), encoding="utf-8")

    def test_outcome_rework_candidate_is_two_file_scoped_and_rejects_semantic_drift(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 18
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_OUTCOME_REWORK_ADOPTION",
            "baseline_sha256": "1" * 64, "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_OUTCOME_REWORK_SEMANTICS[path],
            "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT ARTIFACT AND MEASURED TEST REWORK",
            "accepted_tradeoff": "No intentional trust reduction"}
            for path in adoption.PHASE6_OUTCOME_REWORK_TARGETS]
        manifest["phase6_outcome_rework_change"] = adoption.PHASE6_OUTCOME_REWORK_SEMANTICS
        def save():
            digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
            candidate = {"candidate_id": "tra_" + digest[:24],
                         "manifest_hash": digest, "manifest": manifest}
            adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(json.dumps(candidate))
            return candidate["candidate_id"]
        loaded = adoption.load_candidate(self.root, save())
        self.assertEqual(len(loaded["manifest"]["targets"]), 2)
        # The previous approved contract remains readable without relaxing
        # its exact semantics, source hashes or target scope.
        manifest["phase6_outcome_rework_change"] = adoption.PHASE6_OUTCOME_REWORK_LEGACY_SEMANTICS
        for target in manifest["targets"]:
            target["semantic_change"] = adoption.PHASE6_OUTCOME_REWORK_LEGACY_SEMANTICS[target["path"]]
            target["historical_provenance"] = "CURRENT TRUSTED BASELINE; EXACT SAME-SOURCE ARTIFACT REWORK"
        self.assertEqual(len(adoption.load_candidate(self.root, save())["manifest"]["targets"]), 2)
        manifest["targets"][0]["semantic_change"] = "ignore old Findings"
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())

    def test_outcome_rework_delta_cannot_change_protection_scope_or_unrelated_file(self):
        targets = adoption.PHASE6_OUTCOME_REWORK_TARGETS
        for rel in targets:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("current exact delta\n")
        previous = dict.fromkeys(targets, "1" * 64)
        with patch.object(adoption, "_lkg_hashes", return_value=previous), \
             patch.object(promotion, "trust_root_files", return_value=list(targets)), \
             patch.object(adoption, "_self_baseline_hashes",
                          return_value=dict.fromkeys(self_integrity.subjects(), "2" * 64)):
            self.assertEqual(adoption._source_reuse_adoption_version(self.root), 18)
            self.assertEqual(set(adoption._phase6_source_reuse_protection_current_hashes(
                self.root, version=18)), set(targets))
            with patch.object(self_integrity, "subjects", return_value=("unrelated.py",)):
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption._phase6_source_reuse_protection_current_hashes(self.root, version=18)
            extra = self.root / "harness/policy.py"
            extra.write_text("unrelated change\n")
            with patch.object(promotion, "trust_root_files", return_value=[*targets, "harness/policy.py"]):
                self.assertEqual(adoption._source_reuse_adoption_version(self.root), 17)
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption._phase6_source_reuse_protection_current_hashes(self.root, version=18)

    def test_phase6_cross_root_candidate_requires_exact_protected_delta(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 8
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_CROSS_ROOT_ADOPTION",
            "baseline_sha256": "1" * 64,
            "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_CROSS_ROOT_SEMANTICS[path],
            "historical_provenance":
                "CURRENT TRUSTED BASELINE; CROSS-ROOT CONTRACT AND PENDING PROTECTED DELTAS",
            "accepted_tradeoff": (adoption.PHASE6_TAILNET_TRADEOFF
                                  if path == "harness/trust_root_adoption.py"
                                  else "No intentional trust reduction"),
        } for path in adoption.PHASE6_CROSS_ROOT_TARGETS]
        manifest["phase6_cross_root_change"] = adoption.PHASE6_CROSS_ROOT_SEMANTICS
        digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
        candidate = {"candidate_id": "tra_" + digest[:24],
                     "manifest_hash": digest, "manifest": manifest}
        path = adoption.candidate_path(self.root, candidate["candidate_id"])
        path.write_text(json.dumps(candidate), encoding="utf-8")
        loaded = adoption.load_candidate(self.root, candidate["candidate_id"])
        self.assertEqual(adoption.PHASE6_CROSS_ROOT_TARGETS,
                         tuple(item["path"] for item in loaded["manifest"]["targets"]))
        candidate["manifest"]["targets"][0]["semantic_change"] = "weaken boundary"
        digest = hashlib.sha256(adoption._canonical(candidate["manifest"])).hexdigest()
        candidate["candidate_id"] = "tra_" + digest[:24]
        candidate["manifest_hash"] = digest
        adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(
            json.dumps(candidate), encoding="utf-8")
        with self.assertRaisesRegex(adoption.AdoptionRejected,
                                    "Phase 6 cross-root adoption target"):
            adoption.load_candidate(self.root, candidate["candidate_id"])

    def test_phase6_design_rework_candidate_requires_exact_protected_delta(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 9
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_DESIGN_REWORK_ADOPTION",
            "baseline_sha256": "1" * 64,
            "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_DESIGN_REWORK_SEMANTICS[path],
            "historical_provenance":
                "CURRENT TRUSTED BASELINE; DESIGN REWORK CONTRACT",
            "accepted_tradeoff": "No intentional trust reduction",
        } for path in adoption.PHASE6_DESIGN_REWORK_TARGETS]
        manifest["phase6_design_rework_change"] = (
            adoption.PHASE6_DESIGN_REWORK_SEMANTICS)
        digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
        candidate = {"candidate_id": "tra_" + digest[:24],
                     "manifest_hash": digest, "manifest": manifest}
        adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(
            json.dumps(candidate), encoding="utf-8")
        adoption.load_candidate(self.root, candidate["candidate_id"])
        candidate["manifest"]["targets"][0]["semantic_change"] = "weaken gate"
        digest = hashlib.sha256(adoption._canonical(candidate["manifest"])).hexdigest()
        candidate["candidate_id"] = "tra_" + digest[:24]
        candidate["manifest_hash"] = digest
        adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(
            json.dumps(candidate), encoding="utf-8")
        with self.assertRaisesRegex(adoption.AdoptionRejected,
                                    "Design Rework adoption target"):
            adoption.load_candidate(self.root, candidate["candidate_id"])

    def test_phase6_review_freshness_candidate_has_exact_two_target_scope(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 12
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_REVIEW_FRESHNESS_ADOPTION",
            "baseline_sha256": "1" * 64, "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_REVIEW_FRESHNESS_SEMANTICS[path],
            "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT ARTIFACT REVIEW FRESHNESS",
            "accepted_tradeoff": "No intentional trust reduction"}
            for path in adoption.PHASE6_REVIEW_FRESHNESS_TARGETS]
        manifest["phase6_review_freshness_change"] = adoption.PHASE6_REVIEW_FRESHNESS_SEMANTICS
        def save():
            digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
            candidate = {"candidate_id": "tra_" + digest[:24],
                         "manifest_hash": digest, "manifest": manifest}
            adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(json.dumps(candidate))
            return candidate["candidate_id"]
        adoption.load_candidate(self.root, save())
        manifest["targets"][0]["semantic_change"] = "ignore source changes"
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())
        manifest["targets"][0]["semantic_change"] = adoption.PHASE6_REVIEW_FRESHNESS_SEMANTICS[
            manifest["targets"][0]["path"]]
        manifest["targets"].append(dict(manifest["targets"][0], path="harness/gate.py"))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())

    def test_phase6_source_reuse_candidate_has_exact_two_target_scope(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 13
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_PROJECT_SOURCE_REUSE_ADOPTION",
            "baseline_sha256": "1" * 64, "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS[path],
            "historical_provenance": "CURRENT TRUSTED BASELINE; PROMOTED PROJECT SOURCE REUSE",
            "accepted_tradeoff": "No intentional trust reduction"}
            for path in adoption.PHASE6_PROJECT_SOURCE_REUSE_TARGETS]
        manifest["phase6_project_source_reuse_change"] = adoption.PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS
        def save():
            digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
            candidate = {"candidate_id": "tra_" + digest[:24], "manifest_hash": digest, "manifest": manifest}
            adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(json.dumps(candidate))
            return candidate["candidate_id"]
        adoption.load_candidate(self.root, save())
        manifest["targets"][0]["semantic_change"] = "accept unproven source"
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())
        manifest["targets"][0]["semantic_change"] = adoption.PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS[manifest["targets"][0]["path"]]
        manifest["targets"].append(dict(manifest["targets"][0], path="harness/gate.py"))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())

    def test_phase6_source_reuse_protection_candidate_exact_scope_and_legacy_preserved(self):
        self.assertEqual(len(adoption.PHASE6_SOURCE_REUSE_FOCUSED_MODULES), 27)
        self.assertIn("tests.test_promotion_producer_binding.ProducerBindingTest.test_blocked_actual_producer_stays_blocked_after_candidate_review", adoption.PHASE6_SOURCE_REUSE_FOCUSED_MODULES)
        self.assertIn("tests.test_trust_monotonic.KnownBypassTest.test_open_findings_returning_nothing_is_weakening", adoption.PHASE6_SOURCE_REUSE_FOCUSED_MODULES)
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 17
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_SOURCE_REUSE_PROTECTION_ADOPTION",
            "baseline_sha256": None if path in {"company/project_source_reuse.py", "harness/execution_authority.py"} else "1" * 64,
            "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS[path],
            "historical_provenance": "CURRENT TRUSTED BASELINE; FOUNDER-APPROVED SOURCE REUSE DEPENDENCY PROTECTION",
            "accepted_tradeoff": "No intentional trust reduction"}
            for path in adoption.PHASE6_SOURCE_REUSE_PROTECTION_TARGETS]
        manifest["phase6_source_reuse_protection_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS
        def save():
            digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
            candidate = {"candidate_id": "tra_" + digest[:24], "manifest_hash": digest, "manifest": manifest}
            adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(json.dumps(candidate))
            return candidate["candidate_id"]
        loaded = adoption.load_candidate(self.root, save())
        self.assertEqual(len(loaded["manifest"]["targets"]), 9)
        # Keep the failed path-repair schema16 candidate readable as history.
        older = json.loads(json.dumps(manifest))
        older["schema_version"] = 16
        for item in older["targets"]:
            item["semantic_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V16_SEMANTICS[item["path"]]
        older["phase6_source_reuse_protection_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V16_SEMANTICS
        digest = hashlib.sha256(adoption._canonical(older)).hexdigest()
        historical16 = {"candidate_id": "tra_" + digest[:24], "manifest_hash": digest, "manifest": older}
        adoption.candidate_path(self.root, historical16["candidate_id"]).write_text(json.dumps(historical16))
        self.assertEqual(adoption.load_candidate(self.root, historical16["candidate_id"])["manifest"], older)
        # A rejected schema-15 candidate retains its original exact scope.
        previous = json.loads(json.dumps(manifest))
        previous["schema_version"] = 15
        previous["targets"] = [item for item in previous["targets"]
                               if item["path"] in adoption.PHASE6_SOURCE_REUSE_PROTECTION_V15_TARGETS]
        for item in previous["targets"]:
            item["semantic_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V15_SEMANTICS[item["path"]]
        previous["phase6_source_reuse_protection_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V15_SEMANTICS
        digest = hashlib.sha256(adoption._canonical(previous)).hexdigest()
        old_candidate = {"candidate_id": "tra_" + digest[:24], "manifest_hash": digest, "manifest": previous}
        adoption.candidate_path(self.root, old_candidate["candidate_id"]).write_text(json.dumps(old_candidate))
        self.assertEqual(len(adoption.load_candidate(self.root, old_candidate["candidate_id"])["manifest"]["targets"]), 8)
        # Keep the rejected schema-14 candidate readable without retargeting
        # its original six-file scope or semantics to the new eight-file scope.
        historical = json.loads(json.dumps(manifest))
        historical["schema_version"] = 14
        historical["targets"] = [item for item in historical["targets"]
                                 if item["path"] in adoption.PHASE6_SOURCE_REUSE_PROTECTION_V14_TARGETS]
        for item in historical["targets"]:
            item["semantic_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V14_SEMANTICS[item["path"]]
        historical["phase6_source_reuse_protection_change"] = adoption.PHASE6_SOURCE_REUSE_PROTECTION_V14_SEMANTICS
        digest = hashlib.sha256(adoption._canonical(historical)).hexdigest()
        old_id = "tra_" + digest[:24]
        adoption.candidate_path(self.root, old_id).write_text(json.dumps({
            "candidate_id": old_id, "manifest_hash": digest, "manifest": historical}))
        self.assertEqual(len(adoption.load_candidate(self.root, old_id)["manifest"]["targets"]), 6)
        manifest["targets"].pop()
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, save())

    def test_source_reuse_dependencies_are_guarded_and_mutation_is_detected(self):
        from harness import guard, policy
        required = {"company/project_source_reuse.py", "harness/execution_authority.py",
                    "company/adapters/engineering.py", "harness/source_root.py"}
        self.assertTrue(required <= set(self_integrity.subjects()))
        for path in self_integrity.subjects():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# disposable integrity fixture\n")
        self_integrity.record(self.root, note="test-owned protection baseline")
        self.assertTrue(self_integrity.verify(self.root).ok)
        for path in required:
            self.assertTrue(policy.is_constitution(path))
            self.assertTrue(guard.inspect("Write", {"file_path": str(self.root / path), "content": "bad"}, self.root))
            self.assertIn(path, promotion.trust_root_files(self.root))
            target = self.root / path
            original = target.read_bytes()
            target.write_bytes(original + b"# changed validator\n")
            check = self_integrity.verify(self.root)
            self.assertFalse(check.ok)
            self.assertTrue(any(path in finding for finding in check.mismatched))
            with patch.object(execution_authority, "__file__", str(self.root / "harness/execution_authority.py")):
                with self.assertRaisesRegex(execution_authority.OutcomeRejected, "integrity"):
                    execution_authority.require_source_reuse_integrity(self.root)
            target.write_bytes(original)
        with patch.object(execution_authority, "__file__", str(self.root / "harness/execution_authority.py")):
            execution_authority.require_source_reuse_integrity(self.root)
        original_scope = self_integrity.bootstrap_subjects()
        with patch.object(self_integrity, "bootstrap_subjects", return_value=tuple(
                path for path in original_scope if path != "company/project_source_reuse.py")):
            self.assertFalse(self_integrity.verify(self.root).ok)

    def test_source_reuse_protection_rejects_unrelated_policy_or_scope_changes(self):
        targets = adoption.PHASE6_SOURCE_REUSE_PROTECTION_TARGETS
        old_policy = b"# previous policy\n"
        additions = (
            b'    "company/project_source_reuse.py",  # exact promoted source eligibility; Founder-approved dependency protection\n'
            b'    "harness/execution_authority.py",  # claims and current-source outcome admission\n'
            b'    "company/adapters/engineering.py",  # source reuse Harness binding; Founder-approved dependency protection\n'
            b'    "harness/source_root.py",  # canonical Project source selection; Founder-approved dependency protection\n')
        for path in targets:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(old_policy + additions if path == "harness/policy.py" else b"current\n")
        required = {"company/project_source_reuse.py", "harness/execution_authority.py",
                    "company/adapters/engineering.py", "harness/source_root.py"}
        previous = set(self_integrity.subjects()) - required
        live = set(targets) - {self_integrity.BOOTSTRAP}
        old = {path: "1" * 64 for path in live - required}
        old["harness/policy.py"] = hashlib.sha256(old_policy).hexdigest()
        with patch.object(adoption, "_lkg_hashes", return_value=old), \
             patch.object(adoption, "_self_baseline_hashes", return_value=dict.fromkeys(previous, "1" * 64)), \
             patch.object(promotion, "trust_root_files", return_value=list(live)):
            self.assertEqual(set(adoption._phase6_source_reuse_protection_current_hashes(self.root)), set(targets))
            with patch.object(self_integrity, "subjects", return_value=tuple(previous)):
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption._phase6_source_reuse_protection_current_hashes(self.root)
            with patch.object(self_integrity, "subjects", return_value=tuple(previous | required | {"unrelated.py"})):
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption._phase6_source_reuse_protection_current_hashes(self.root)
            (self.root / "harness/policy.py").write_bytes(old_policy + additions + b"# unrelated weakening\n")
            with self.assertRaisesRegex(adoption.AdoptionRejected, "unrelated protection policy"):
                adoption._phase6_source_reuse_protection_current_hashes(self.root)

    def test_phase6_evidence_reconciliation_candidate_requires_exact_delta(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 10
        manifest["targets"] = [{
            "path": path, "decision": "PHASE6_EVIDENCE_RECONCILIATION_ADOPTION",
            "baseline_sha256": "1" * 64,
            "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS[path],
            "historical_provenance":
                "CURRENT TRUSTED BASELINE; EXACT EVIDENCE RECONCILIATION",
            "accepted_tradeoff": "No intentional trust reduction",
        } for path in adoption.PHASE6_EVIDENCE_RECONCILIATION_TARGETS]
        manifest["phase6_evidence_reconciliation_change"] = (
            adoption.PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS)
        digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
        candidate = {"candidate_id": "tra_" + digest[:24],
                     "manifest_hash": digest, "manifest": manifest}
        adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(
            json.dumps(candidate), encoding="utf-8")
        adoption.load_candidate(self.root, candidate["candidate_id"])
        candidate["manifest"]["targets"][0]["semantic_change"] = "weaken gate"
        digest = hashlib.sha256(adoption._canonical(candidate["manifest"])).hexdigest()
        candidate["candidate_id"] = "tra_" + digest[:24]
        candidate["manifest_hash"] = digest
        adoption.candidate_path(self.root, candidate["candidate_id"]).write_text(
            json.dumps(candidate), encoding="utf-8")
        with self.assertRaisesRegex(adoption.AdoptionRejected,
                                    "evidence reconciliation target"):
            adoption.load_candidate(self.root, candidate["candidate_id"])

    def test_final_unittest_count_ignores_nested_test_output(self):
        output = ("Ran 1 test in 0.1s\n\nOK\n"
                  "Ran 7 tests in 0.2s\n\nOK\n"
                  "----------------------------------------------------------------------\n"
                  "Ran 22 tests in 1.0s\n\nOK (skipped=1)\n")
        self.assertEqual(adoption._final_unittest_counts(output), (22, 1))

    def test_phase5_product_review_candidate_has_exact_delta_contract(self):
        manifest = dict(self.candidate["manifest"])
        manifest["schema_version"] = 7
        manifest["targets"] = [{
            "path": path, "decision": "PHASE5_PRODUCT_REVIEW_ADOPTION",
            "baseline_sha256": None if path == "company/product_review_bridge.py"
            else "1" * 64,
            "current_sha256": "2" * 64,
            "semantic_change": adoption.PHASE5_REVIEW_SEMANTICS[path],
            "historical_provenance":
                "CURRENT TRUSTED BASELINE; NEW PHASE 5 REVIEW INTEGRATION",
            "accepted_tradeoff": "No intentional trust reduction",
        } for path in adoption.PHASE5_REVIEW_TARGETS]
        manifest["phase5_review_change"] = adoption.PHASE5_REVIEW_SEMANTICS
        digest = hashlib.sha256(adoption._canonical(manifest)).hexdigest()
        candidate = {"candidate_id": "tra_" + digest[:24],
                     "manifest_hash": digest, "manifest": manifest}
        path = adoption.candidate_path(self.root, candidate["candidate_id"])
        path.write_text(json.dumps(candidate), encoding="utf-8")
        self.assertEqual(adoption.PHASE5_REVIEW_TARGETS,
                         tuple(item["path"] for item in adoption.load_candidate(
                             self.root, candidate["candidate_id"])["manifest"]["targets"]))
        candidate["manifest"]["targets"][0]["semantic_change"] = "weaken gate"
        digest = hashlib.sha256(adoption._canonical(candidate["manifest"])).hexdigest()
        candidate["candidate_id"] = "tra_" + digest[:24]
        candidate["manifest_hash"] = digest
        path = adoption.candidate_path(self.root, candidate["candidate_id"])
        path.write_text(json.dumps(candidate), encoding="utf-8")
        with self.assertRaisesRegex(adoption.AdoptionRejected,
                                    "Product Review adoption target"):
            adoption.load_candidate(self.root, candidate["candidate_id"])

    def test_manifest_is_content_addressed_and_exactly_five_decisions(self):
        loaded = adoption.load_candidate(self.root, self.candidate["candidate_id"])
        self.assertEqual(adoption.TARGETS,
                         tuple(item["path"] for item in loaded["manifest"]["targets"]))
        self.assertIn("UNEXPLAINED HISTORICALLY",
                      loaded["manifest"]["targets"][0]["historical_provenance"])
        loaded["manifest"]["targets"][0]["decision"] = "REVERT_TO_TRUSTED"
        adoption.candidate_path(self.root, self.candidate["candidate_id"]).write_text(
            json.dumps(loaded), encoding="utf-8")
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.load_candidate(self.root, self.candidate["candidate_id"])

    def test_rehashed_candidate_cannot_erase_historical_gap_or_tradeoff(self):
        for field in ("historical_provenance", "accepted_tradeoff"):
            altered = json.loads(json.dumps(_candidate()))
            altered["manifest"]["targets"][0][field] = "safe; no limitation"
            digest = hashlib.sha256(adoption._canonical(altered["manifest"])).hexdigest()
            altered["manifest_hash"] = digest
            altered["candidate_id"] = "tra_" + digest[:24]
            path = adoption.candidate_path(self.root, altered["candidate_id"])
            path.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.load_candidate(self.root, altered["candidate_id"])

    def test_stage_d_repair_target_cannot_be_omitted_or_substituted(self):
        candidate = _stage_d_candidate()
        path = adoption.candidate_path(self.root, candidate["candidate_id"])
        path.write_text(json.dumps(candidate), encoding="utf-8")
        adoption.load_candidate(self.root, candidate["candidate_id"])
        for change in (lambda body: body["targets"].pop(),
                       lambda body: body["targets"][-1].update(
                           {"current_sha256": "0" * 64}),
                       lambda body: body["targets"][-1].update(
                           {"decision": "ACCEPT_CURRENT"})):
            altered = json.loads(json.dumps(candidate["manifest"]))
            change(altered)
            digest = hashlib.sha256(adoption._canonical(altered)).hexdigest()
            forged = {"candidate_id": "tra_" + digest[:24],
                      "manifest_hash": digest, "manifest": altered}
            adoption.candidate_path(self.root, forged["candidate_id"]).write_text(
                json.dumps(forged), encoding="utf-8")
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.load_candidate(self.root, forged["candidate_id"])

    def test_phase1_gate_candidate_requires_exact_four_scoped_targets(self):
        candidate = _phase1_candidate()
        path = adoption.candidate_path(self.root, candidate["candidate_id"])
        path.write_text(json.dumps(candidate), encoding="utf-8")
        self.assertEqual(3, adoption.load_candidate(
            self.root, candidate["candidate_id"])["manifest"]["schema_version"])
        for mutate in (lambda data: data["targets"].pop(),
                       lambda data: data["targets"][0].update(
                           {"decision": "ACCEPT_CURRENT"}),
                       lambda data: data["phase1_change"].update(
                           {"company/gates.py": "weaken gate"})):
            altered = json.loads(json.dumps(candidate["manifest"]))
            mutate(altered)
            digest = hashlib.sha256(adoption._canonical(altered)).hexdigest()
            forged = {"candidate_id": "tra_" + digest[:24],
                      "manifest_hash": digest, "manifest": altered}
            adoption.candidate_path(self.root, forged["candidate_id"]).write_text(
                json.dumps(forged), encoding="utf-8")
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.load_candidate(self.root, forged["candidate_id"])

    def test_phase1_review_receives_real_lkg_baseline_and_new_file_marker(self):
        lkg = self.root / "old-lkg"
        self_home = self.root / "old-self"
        gate = lkg / "files/company/gates.py"
        gate.parent.mkdir(parents=True)
        gate.write_bytes(b"previous Company Gate\n")
        adapter = self_home / "files/harness/trust_root_adoption.py"
        adapter.parent.mkdir(parents=True)
        adapter.write_bytes(b"previous adoption adapter\n")
        targets = [
            {"path": "company/delivery_spine.py", "baseline_sha256": None},
            {"path": "company/gates.py",
             "baseline_sha256": hashlib.sha256(gate.read_bytes()).hexdigest()},
            {"path": "harness/trust_root_adoption.py",
             "baseline_sha256": hashlib.sha256(adapter.read_bytes()).hexdigest()},
        ]
        with patch.object(self_integrity, "subjects",
                          return_value=("harness/trust_root_adoption.py",)), \
             patch.object(self_integrity, "baseline_path", return_value=self_home), \
             patch.object(recovery, "latest_lkg", return_value=lkg):
            paths = read_only_results._adoption_baseline_paths(self.root, targets)
            self.assertIsNone(paths["company/delivery_spine.py"])
            self.assertEqual(str(gate), paths["company/gates.py"])
            self.assertEqual(str(adapter), paths["harness/trust_root_adoption.py"])
            gate.write_bytes(b"changed\n")
            with self.assertRaisesRegex(read_only_results.ResultRejected,
                                        "baseline bytes for company/gates.py changed"):
                read_only_results._adoption_baseline_paths(self.root, targets)

    def test_public_snapshot_cannot_advance_damaged_live_lkg(self):
        with patch.object(promotion.db, "project_root", return_value=self.root), \
             patch.object(self_integrity, "verify", return_value=type("Check", (), {"ok": False})()):
            with self.assertRaisesRegex(promotion.PromotionError, "unadopted protected source"):
                promotion.snapshot(self.root, "p-unreviewed", {})
        self.assertFalse((self.root / promotion.LKG_DIR / "p-unreviewed").exists())

    def test_internal_snapshot_cannot_bypass_damaged_lkg(self):
        healthy_self = type("Check", (), {"ok": True})()
        damaged_lkg = type("Check", (), {"ok": False})()
        with patch.object(promotion.db, "project_root", return_value=self.root), \
             patch.object(self_integrity, "verify", return_value=healthy_self), \
             patch("harness.recovery.latest_lkg", return_value=self.root / "old-lkg"), \
             patch("harness.recovery._check_trust_root", return_value=damaged_lkg):
            with self.assertRaisesRegex(promotion.PromotionError, "unadopted protected source"):
                promotion._snapshot(self.root, "p-internal-bypass", {})
        self.assertFalse((self.root / promotion.LKG_DIR / "p-internal-bypass").exists())

    def test_direct_provenance_append_cannot_bypass_damaged_lkg(self):
        healthy_self = type("Check", (), {"ok": True})()
        damaged_lkg = type("Check", (), {"ok": False})()
        with patch.object(promotion.db, "project_root", return_value=self.root), \
             patch.object(self_integrity, "verify", return_value=healthy_self), \
             patch("harness.recovery.latest_lkg", return_value=self.root / "old-lkg"), \
             patch("harness.recovery._check_trust_root", return_value=damaged_lkg):
            with self.assertRaisesRegex(promotion.PromotionError, "unadopted protected source"):
                promotion._record_provenance(self.root, "p-direct", b"{}", [])
        self.assertFalse((self.root / promotion.PROVENANCE_PATH).exists())

    def test_changed_source_or_accepted_byte_makes_candidate_stale(self):
        for item in self.candidate["manifest"]["targets"]:
            path = self.root / item["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"approved")
            item["current_sha256"] = hashlib.sha256(b"approved").hexdigest()
        with patch.object(adoption, "_company_session_id", return_value="cs_fixture"), \
             patch.object(adoption, "_baseline_hashes", return_value={
                 path: "1" * 64 for path in adoption.TARGETS}), \
             patch.object(adoption, "_source", return_value=self.candidate["manifest"]["source"]):
            adoption.require_current(self.root, self.candidate)
            (self.root / adoption.TARGETS[0]).write_bytes(b"changed")
            with self.assertRaisesRegex(adoption.AdoptionRejected, "accepted target changed"):
                adoption.require_current(self.root, self.candidate)
        with patch.object(adoption, "_company_session_id", return_value="cs_fixture"), \
             patch.object(adoption, "_source", return_value={"source_sha256": "changed"}):
            with self.assertRaisesRegex(adoption.AdoptionRejected, "source fingerprint"):
                adoption.require_current(self.root, self.candidate)

    def test_generic_record_cannot_rebaseline_a_tampered_canonical_root(self):
        baseline = self_integrity.baseline_path(self.root) / "manifest.json"
        with patch.object(self_integrity.db, "project_root", return_value=self.root), \
             patch.object(self_integrity, "verify", return_value=type("Check", (), {"ok": False})()):
            with self.assertRaisesRegex(ValueError, "requires governed adoption"):
                self_integrity.record(self.root, note="--by founder")
        self.assertFalse(baseline.exists())

    def test_governed_pass_without_authenticated_receipt_cannot_record(self):
        baseline = self_integrity.baseline_path(self.root) / "manifest.json"
        with patch.object(self_integrity.db, "project_root", return_value=self.root), \
             patch.object(self_integrity, "verify", return_value=type("Check", (), {"ok": False})()), \
             patch.object(adoption, "load_candidate", return_value=self.candidate), \
             patch.object(adoption, "require_current"), \
             patch.object(adoption, "require_governed_review", return_value={"result_id": "tr_ok"}):
            with self.assertRaises(adoption.AdoptionRejected):
                self_integrity.record(self.root, adoption=(self.candidate["candidate_id"],
                                                       "--by founder"))
        self.assertFalse(baseline.exists())

    def test_prepare_creates_one_existing_read_only_task_for_exact_manifest(self):
        for rel in adoption.INFRASTRUCTURE:
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# fixture\n", encoding="utf-8")
        conn = db.connect(self.root)
        try:
            goal_id = tasks.create_goal(conn, "trust root adoption review")
        finally:
            conn.close()
        source = self.candidate["manifest"]["source"]
        evidence = {"result": "PASS", "source_sha256": source["source_sha256"],
                    "commands": ["python -m unittest tests.test_trust_root_adoption -q"],
                    "pass_count": 10, "fail_count": 0}
        old = {path: "1" * 64 for path in adoption.STAGE_D_TARGETS}
        current = {path: "2" * 64 for path in adoption.STAGE_D_TARGETS}
        current[adoption.TARGETS[1]] = adoption.PROMOTION_STAGE_D_REPAIR_SHA256
        current[adoption.STAGE_D_REPAIR_TARGET] = (
            adoption.TRUST_MONOTONIC_STAGE_D_REPAIR_SHA256)
        with patch.object(adoption, "_source", return_value=source), \
             patch.object(adoption, "_company_session_id", return_value="cs_fixture"), \
             patch.object(adoption, "_baseline_hashes", return_value=old), \
             patch.object(adoption, "_accepted_target_hashes", return_value=current):
            first = adoption.prepare(self.root, focused_test_evidence=evidence)
            second = adoption.prepare(self.root, focused_test_evidence=evidence)
        self.assertEqual(first["candidate_id"], second["candidate_id"])
        self.assertEqual(first["review_task_id"], second["review_task_id"])
        self.assertEqual(6, len(first["manifest"]["targets"]))
        self.assertEqual("SECURITY_REPAIR_TO_ACCEPTED_BEHAVIOR",
                         first["manifest"]["targets"][-1]["decision"])
        conn = db.connect(self.root)
        try:
            task = tasks.resolve_task(conn, first["review_task_id"])
            self.assertIn("complete current source of EVERY manifest target", task["objective"])
            self.assertIn("not an optional reference", task["objective"])
            self.assertIn("external JSONL file remains mutable", task["objective"])
            self.assertNotIn("completed immutable Producer", task["objective"])
            self.assertNotEqual(goal_id, task["goal_id"])
            self.assertIn("trust-root adoption", db.get_goal(
                conn, task["goal_id"])["title"])
            self.assertEqual(states.READY, task["status"])
            self.assertEqual(tasks.EXECUTION_MODE_READ_ONLY_REPORT,
                             tasks.execution_mode(task))
            self.assertEqual(first["candidate_id"],
                             tasks.validation(task)["trust_root_candidate_id"])
        finally:
            conn.close()


class AuthenticatedReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        home = self.root / "_workspace"
        home.mkdir()
        registry = home / "principals.json"
        registry.write_text(json.dumps({"schema_version": 1,
            "company_id": "company-test", "principals": [{
                "principal_id": "human_founder", "display_name": "Founder",
                "tailscale_login": "founder@example.com",
                "enabled": True, "allowed_scopes": ["auth.read", adoption.SCOPE]}]}),
            encoding="utf-8")
        self.store = OperatorAuthStore(home / "web_operator_auth.db",
                                       principals=PrincipalRegistry(registry))
        self.store.bootstrap()
        from tests.test_web_operator_auth import auth_witness_fixture
        auth_witness_fixture(self.root, "cs_fixture", registry)
        from tests.test_web_operator_auth import fixture_tailnet_session
        _, self.session = fixture_tailnet_session(self.store, company_session_id="cs_fixture")
        self.candidate = _candidate()

    def approve(self, candidate=None, *, principal_id="human_founder"):
        candidate = candidate or self.candidate
        payload = {"idempotency_key": "trust_0123456789abcdef",
                   "expected_revision": candidate["manifest_hash"]}
        receipt = self.store.reserve_command(
            self.session, command_name=adoption.COMMAND,
            target_type="trust_root_candidate", target_id=adoption.target_id(candidate),
            idempotency_key=payload["idempotency_key"],
            request_hash=request_digest(adoption.COMMAND, payload),
            expected_revision=payload["expected_revision"])
        self.store.finish_command(receipt["receipt_id"], status="SUCCEEDED",
                                  http_status=200, result={
            "candidate_id": candidate["candidate_id"],
            "manifest_hash": candidate["manifest_hash"],
            "source": candidate["manifest"]["source"],
            "targets": candidate["manifest"]["targets"], "review": {"task_id": 7},
            "principal_id": principal_id})
        return receipt["receipt_id"]

    def test_missing_or_manual_label_is_not_authority(self):
        for value in ("", "founder", "--by founder"):
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.require_authority(self.root, self.candidate, value)

    def test_receipt_is_bound_to_candidate_source_and_principal(self):
        receipt = self.approve()
        self.assertEqual("human_founder", adoption.require_authority(
            self.root, self.candidate, receipt)["principal_id"])
        other = _candidate({**self.candidate["manifest"]["source"],
                            "source_sha256": "c" * 64})
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, other, receipt)
        self.candidate["manifest"]["source"]["source_sha256"] = "changed"
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_receipt_modified_after_approval_is_denied(self):
        receipt = self.approve()
        with sqlite3.connect(self.store.path) as conn:
            conn.execute("UPDATE command_audit_receipts SET created_at=? WHERE receipt_id=?",
                         ("2026-01-01T00:00:00+00:00", receipt))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_receipt_and_independent_auth_witness_are_required(self):
        receipt = self.approve()
        (self.root / "_workspace/web-auth-evidence" / (self.session.session_id + ".json")).unlink()
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_witness_substitution_is_not_receipt_integrity(self):
        receipt = self.approve()
        path = self.root / "_workspace/web-auth-evidence" / (receipt + ".json")
        value = json.loads(path.read_text())
        value["receipt"]["target_id"] += 1
        path.write_text(json.dumps(value))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_missing_receipt_is_denied_even_with_authentication(self):
        receipt = self.approve()
        with sqlite3.connect(self.store.path) as conn:
            conn.execute("DELETE FROM command_audit_receipts WHERE receipt_id=?", (receipt,))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_caller_constructed_founder_session_is_not_authentication(self):
        from dataclasses import replace
        with self.assertRaises(PermissionError):
            self.store.authorize(replace(self.session, _credential=None),
                scope=adoption.SCOPE, company_session_id="cs_fixture")

    def test_non_founder_with_adoption_scope_is_not_founder(self):
        from dataclasses import replace
        other = replace(self.session.principal, principal_id="human_operator")
        with self.assertRaises(PermissionError):
            self.store.authorize(replace(self.session, principal=other),
                scope=adoption.SCOPE, company_session_id="cs_fixture")

    def test_mutated_session_cannot_authorize_a_receipt(self):
        receipt = self.approve()
        with sqlite3.connect(self.store.path) as conn:
            conn.execute("UPDATE operator_sessions SET scopes_json=? WHERE session_id=?",
                         ('["trust_root.adopt","other"]', self.session.session_id))
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_exact_retry_is_safe_but_target_expansion_is_denied(self):
        receipt = self.approve()
        values = dict(command_name=adoption.COMMAND, target_type="trust_root_candidate",
            target_id=adoption.target_id(self.candidate), idempotency_key="trust_0123456789abcdef",
            request_hash=request_digest(adoption.COMMAND, {"idempotency_key": "trust_0123456789abcdef",
                "expected_revision": self.candidate["manifest_hash"]}),
            expected_revision=self.candidate["manifest_hash"])
        self.assertEqual(receipt, self.store.reserve_command(self.session, **values)["receipt_id"])
        with self.assertRaises(IdempotencyConflict):
            self.store.reserve_command(self.session, **{**values, "target_id": values["target_id"] + 1})

    def test_manifest_identity_change_cannot_reuse_receipt(self):
        receipt = self.approve()
        self.candidate["manifest_hash"] = "0" * 64
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.require_authority(self.root, self.candidate, receipt)

    def test_local_exchange_code_is_not_authenticated_tailnet_founder_adoption(self):
        issued = self.store.issue_exchange(principal_id="human_founder",
            company_session_id="cs_fixture", scopes=[adoption.SCOPE])
        _, local = self.store.exchange(issued["exchange_code"])
        with self.assertRaises(PermissionError):
            self.store.authorize(local, scope=adoption.SCOPE, company_session_id="cs_fixture")

    def test_changed_pending_reservation_cannot_be_sealed(self):
        self.approve()
        values = dict(command_name=adoption.COMMAND, target_type="trust_root_candidate",
            target_id=adoption.target_id(self.candidate), idempotency_key="another_exact_key_123456",
            request_hash="b" * 64, expected_revision=self.candidate["manifest_hash"])
        receipt = self.store.reserve_command(self.session, **values)["receipt_id"]
        with sqlite3.connect(self.store.path) as conn:
            conn.execute("UPDATE command_audit_receipts SET target_id=123 WHERE receipt_id=?", (receipt,))
        with self.assertRaises(PermissionError):
            self.store.finish_command(receipt, status="SUCCEEDED", http_status=200, result={"ok": True})

    def test_intact_approval_does_not_substitute_for_current_review_binding(self):
        receipt = self.approve()
        with patch.object(adoption, "_source", return_value=self.candidate["manifest"]["source"]), \
             patch.object(adoption, "require_governed_review", return_value={"task_id": 8}):
            with self.assertRaisesRegex(adoption.AdoptionRejected, "current governed Review"):
                adoption._apply_locked(self.root, self.candidate, receipt)

    def test_stale_review_blocks_even_intact_authenticated_approval(self):
        receipt = self.approve()
        with patch.object(adoption, "_source", return_value=self.candidate["manifest"]["source"]), \
             patch.object(adoption, "require_governed_review", side_effect=adoption.AdoptionRejected("stale governed Review")):
            with self.assertRaisesRegex(adoption.AdoptionRejected, "stale governed Review"):
                adoption._apply_locked(self.root, self.candidate, receipt)


class GovernedAdoptionReviewTests(ReadOnlyResultFixture):
    def write_outcome(self, **kwargs):
        if not hasattr(self, "trace_root"):
            self.trace_root = self.root / "_workspace" / "test-codex-sessions"
            self.trace_root.mkdir(parents=True)
            patcher = patch.object(read_only_results, "_producer_sessions_root",
                                   return_value=self.trace_root)
            patcher.start()
            self.addCleanup(patcher.stop)
        assignment = json.loads(durable.runtime_assignment_path(
            self.reporter_assignment, root=self.root).read_text(encoding="utf-8"))
        session = assignment["provider_session_ref"]
        trace_path = self.trace_root / f"rollout-{session}.jsonl"
        if not trace_path.exists():
            trace_path.write_text(json.dumps({"event": "producer execution",
                                               "session": session}) + "\n",
                                  encoding="utf-8")
        result = dict(kwargs.pop("result", None) or self.result)
        result["_execution"] = {"producer_trace": {
            "provider_session_ref": session, "path": str(trace_path),
            "sha256": hashlib.sha256(trace_path.read_bytes()).hexdigest()}}
        super().write_outcome(result=result, **kwargs)

    def _bind_adoption_payload(self):
        candidate = _candidate()
        row = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(row)
        validation["trust_root_candidate_id"] = candidate["candidate_id"]
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        with patch.object(adoption, "load_candidate", return_value=candidate), \
             patch.object(adoption, "require_current"), \
             patch.object(adoption.recovery, "latest_lkg", return_value=self.root / "lkg"), \
             patch.object(read_only_results, "_adoption_baseline_paths",
                          return_value={item["path"]: "fixture-prior-bytes"
                                        for item in candidate["manifest"]["targets"]}):
            self.package = read_only_results.build_fact_package(
                self.conn, root=self.root, task_id=self.task_id)
        self.result["fact_refs"].append("trust_root_adoption")
        self.result["sections"][0]["fact_refs"].append("trust_root_adoption")
        self.review["fact_coverage"]["trust_root_adoption"] = "supported"
        self.review.update(_technical_review(candidate))
        self.review["adoption_checks"] = {
            key: True for key in adoption.ADOPTION_CHECKS}
        self.write_outcome()
        return candidate

    def test_producer_record_modified_after_review_cannot_be_accepted(self):
        self._bind_adoption_payload()
        trace = next(self.trace_root.glob("*.jsonl"))
        trace.write_text(trace.read_text(encoding="utf-8") + "tampered\n",
                         encoding="utf-8")
        with patch.object(read_only_results, "build_fact_package",
                          return_value=self.package):
            with self.assertRaisesRegex(read_only_results.ResultRejected,
                                        "PRODUCER_TRACE_MISSING_OR_CHANGED"):
                self.promote()
        self.assertIsNone(self.conn.execute(
            "SELECT result_id FROM task_results WHERE task_id=?", (self.task_id,)
        ).fetchone())

    def test_producer_record_deleted_after_review_cannot_be_accepted(self):
        self._bind_adoption_payload()
        next(self.trace_root.glob("*.jsonl")).unlink()
        with patch.object(read_only_results, "build_fact_package",
                          return_value=self.package):
            with self.assertRaisesRegex(read_only_results.ResultRejected,
                                        "PRODUCER_TRACE_MISSING_OR_CHANGED"):
                self.promote()
        self.assertIsNone(self.conn.execute(
            "SELECT result_id FROM task_results WHERE task_id=?", (self.task_id,)
        ).fetchone())

    def test_stored_result_loses_eligibility_when_producer_record_changes(self):
        self._bind_adoption_payload()
        with patch.object(read_only_results, "build_fact_package",
                          return_value=self.package):
            self.promote()
        checks = read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id)
        self.assertTrue(all(check["ok"] for check in checks), checks)
        trace = next(self.trace_root.glob("*.jsonl"))
        trace.write_text(trace.read_text(encoding="utf-8") + "tampered\n",
                         encoding="utf-8")
        checks = read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id)
        self.assertFalse(next(check["ok"] for check in checks
                              if check["name"] == "provenance"))
        with self.assertRaisesRegex(read_only_results.ResultRejected,
                                    "PRODUCER_TRACE_MISSING_OR_CHANGED"):
            read_only_results.resume_stored_result(
                self.conn, root=self.root, claim_id=self.claim["claim_id"])

    def test_stored_result_loses_eligibility_when_producer_record_is_deleted(self):
        self._bind_adoption_payload()
        with patch.object(read_only_results, "build_fact_package",
                          return_value=self.package):
            self.promote()
        next(self.trace_root.glob("*.jsonl")).unlink()
        checks = read_only_results.evaluate_result(
            self.conn, root=self.root, task_id=self.task_id)
        self.assertFalse(next(check["ok"] for check in checks
                              if check["name"] == "provenance"))

    def test_exact_review_and_authenticated_receipt_advance_test_baselines(self):
        self._exercise_exact_adoption()

    def test_source_reuse_normal_adoption_protects_all_four_dependencies(self):
        self._exercise_exact_adoption(source_reuse=True)
        required = {"company/project_source_reuse.py", "harness/execution_authority.py",
                    "company/adapters/engineering.py", "harness/source_root.py"}
        for path in required:
            target = self.root / path
            before = target.read_bytes()
            target.write_bytes(before + b"\n# test-owned post-adoption mutation\n")
            self.assertFalse(self_integrity.verify(self.root).ok)
            self.assertFalse(recovery._check_trust_root(self.root, recovery.latest_lkg(self.root)).ok)
            with patch.object(execution_authority, "__file__", str(self.root / "harness/execution_authority.py")):
                with self.assertRaisesRegex(execution_authority.OutcomeRejected, "integrity"):
                    execution_authority.require_source_reuse_integrity(self.root)
            target.write_bytes(before)
            self.assertTrue(self_integrity.verify(self.root).ok)
        with patch.object(self_integrity, "bootstrap_subjects", return_value=tuple(
                path for path in self_integrity.bootstrap_subjects()
                if path != "company/adapters/engineering.py")):
            self.assertFalse(self_integrity.verify(self.root).ok)

    def test_outcome_rework_normal_adoption_preserves_existing_protection_scope(self):
        before = tuple(self_integrity.subjects())
        self._exercise_exact_adoption(outcome_rework=True)
        self.assertEqual(tuple(self_integrity.subjects()), before)
        target = self.root / "harness/execution_authority.py"
        target.write_bytes(target.read_bytes() + b"\n# test-owned later mutation\n")
        self.assertFalse(self_integrity.verify(self.root).ok)
        self.assertFalse(recovery._check_trust_root(
            self.root, recovery.latest_lkg(self.root)).ok)

    def test_delivery_recovery_exact_five_file_adoption_preserves_authority_and_scope(self):
        before = tuple(self_integrity.subjects())
        self._exercise_exact_adoption(delivery_recovery=True)
        self.assertEqual(tuple(self_integrity.subjects()), before)
        candidate = self.adopted_candidate
        self.assertEqual(candidate['manifest']['schema_version'], 21)
        self.assertEqual(tuple(x['path'] for x in candidate['manifest']['targets']),
                         adoption.PHASE6_DELIVERY_RECOVERY_TARGETS)
        path = self.root / 'harness/execution_authority.py'
        path.write_bytes(path.read_bytes() + b'\n# fixture changed after exact approval\n')
        self.assertFalse(self_integrity.verify(self.root).ok)
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.apply(self.root, candidate['candidate_id'], self.adopted_receipt)

    def test_serial_rework_normal_adoption_preserves_existing_protection_scope(self):
        before = tuple(self_integrity.subjects())
        self._exercise_exact_adoption(serial_rework=True)
        self.assertEqual(tuple(self_integrity.subjects()), before)
        target = self.root / "company/delivery_spine.py"
        target.write_bytes(target.read_bytes() + b"\n# test-owned later mutation\n")
        self.assertFalse(recovery._check_trust_root(
            self.root, recovery.latest_lkg(self.root)).ok)

    def test_web_auth_normal_adoption_and_post_adoption_tamper_rejection(self):
        self._exercise_exact_adoption(web_auth=True)
        for rel in adoption.PHASE6_WEB_AUTH_DEPENDENCIES:
            path = self.root / rel
            before = path.read_bytes()
            path.write_bytes(before + b"\n# test-owned mutation\n")
            self.assertFalse(self_integrity.verify(self.root).ok, rel)
            self.assertFalse(recovery._check_trust_root(self.root, recovery.latest_lkg(self.root)).ok, rel)
            path.write_bytes(before)
        self.assertTrue(self_integrity.verify(self.root).ok)
        path = self.root / "harness/execution_authority.py"
        path.write_bytes(path.read_bytes() + b"\n# source changed after approval\n")
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.apply(self.root, self.adopted_candidate["candidate_id"], self.adopted_receipt)

    def test_provider_integrity_normal_adoption_detects_each_dependency_mutation(self):
        self._exercise_exact_adoption(provider_integrity=True)
        candidate = self.adopted_candidate
        self.assertEqual(candidate['manifest']['schema_version'], 22)
        for rel in adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES:
            path = self.root / rel
            original = path.read_bytes()
            path.write_bytes(original + b'\n# test-owned post-adoption mutation\n')
            self.assertFalse(self_integrity.verify(self.root).ok, rel)
            self.assertFalse(recovery._check_trust_root(self.root, recovery.latest_lkg(self.root)).ok, rel)
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.apply(self.root, candidate['candidate_id'], self.adopted_receipt)
            path.write_bytes(original)
        self.assertTrue(self_integrity.verify(self.root).ok)
        # The observed lazy signature gate must also fail closed if removed,
        # not merely when a declared top-level adapter changes.
        for rel in ('registry/integrity.py', 'registry/verify.py',
                    'context_efficiency/execution.py', 'context_efficiency/assurance.py',
                    'company/browser_quality.py', 'engineering_quality/delivery.py',
                    'company/project_source.py', 'engineering_quality/source.py',
                    'supervisor/research.py', 'engineering_quality/policy.py',
                    'engineering_quality/perspectives.py', 'company/planning_completion.py',
                    'company/orchestrator.py'):
            signature_gate = self.root / rel
            original = signature_gate.read_bytes()
            signature_gate.unlink()
            self.assertFalse(self_integrity.verify(self.root).ok)
            self.assertFalse(recovery._check_trust_root(self.root, recovery.latest_lkg(self.root)).ok)
            with self.assertRaises(adoption.AdoptionRejected):
                adoption.apply(self.root, candidate['candidate_id'], self.adopted_receipt)
            signature_gate.write_bytes(original)
        for removed in ('supervisor/providers.py', 'context_efficiency/execution.py',
                        'context_efficiency/assurance.py', 'company/browser_quality.py',
                        'engineering_quality/delivery.py', 'supervisor/research.py',
                        'engineering_quality/policy.py', 'engineering_quality/perspectives.py',
                        'company/planning_completion.py', 'company/orchestrator.py'):
            with patch.object(self_integrity, 'bootstrap_subjects', return_value=tuple(
                    p for p in self_integrity.subjects() if p != removed)):
                self.assertFalse(self_integrity.verify(self.root).ok, removed)
                with self.assertRaises(adoption.AdoptionRejected):
                    adoption.apply(self.root, candidate['candidate_id'], self.adopted_receipt)

    def test_provider_integrity_missing_adapter_and_unrelated_policy_fail_closed(self):
        self._exercise_exact_adoption(provider_integrity=True)
        path = self.root / 'supervisor/adapters/codex.py'
        original = path.read_bytes()
        path.unlink()
        self.assertFalse(self_integrity.verify(self.root).ok)
        with self.assertRaises(adoption.AdoptionRejected):
            adoption.apply(self.root, self.adopted_candidate['candidate_id'], self.adopted_receipt)
        path.write_bytes(original)
        policy = self.root / 'harness/policy.py'
        policy.write_bytes(policy.read_bytes() + b'\n# unrelated policy mutation\n')
        with self.assertRaises(adoption.AdoptionRejected):
            adoption._phase6_source_reuse_protection_current_hashes(self.root, version=22)

    def _exercise_exact_adoption(self, *, source_reuse=False, outcome_rework=False,
                                serial_rework=False, web_auth=False, delivery_recovery=False,
                                provider_integrity=False):
        source_root = Path(__file__).resolve().parents[1]
        subprocess.run(["git", "add", ".gitignore"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test",
                        "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "fixture"], cwd=self.root, check=True)
        shutil.copytree(source_root / "harness", self.root / "harness",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if not source_reuse and not outcome_rework and not serial_rework and not web_auth and not delivery_recovery and not provider_integrity:
            # This historical Stage D fixture predates both Project-source
            # fingerprinting and exact Finding-to-Rework resolution. Reconstruct
            # those two later accepted deltas only inside the disposable fixture;
            # the pinned Stage D hash below still checks every reconstructed byte.
            tasks_path = self.root / "harness/tasks.py"
            current_tasks = tasks_path.read_bytes()
            # Reconstruct only the later MVP start guard in this historical
            # disposable fixture. Keep the accepted Stage D hash unchanged.
            mvp_guard = (b'    from . import verification_contract as verification\n'
                         b'    if verification.contract(conn, task_id) or validation(task).get("verification_required"):\n'
                         b'        raise TaskError("versioned verification requires the canonical claim/budget path")\n')
            self.assertEqual(current_tasks.count(mvp_guard), 1)
            current_tasks = current_tasks.replace(mvp_guard, b'', 1)
            new_span = (b'fingerprint.worktree_fingerprint(\n'
                        b'                root, project_source=bool(validation(task).get("project_source_bound")))')
            if current_tasks.count(new_span) != 1:
                raise AssertionError("historical tasks.py fixture span changed")
            historical = current_tasks.replace(
                new_span, b'fingerprint.worktree_fingerprint(root)', 1)
            newer_signature = (b'                    *, reason: str, evidence_run: int, fingerprint: str,\n'
                               b'                    rework_task_id: int | None = None) -> None:')
            old_signature = (b'                    *, reason: str, evidence_run: int, fingerprint: str) -> None:')
            if historical.count(newer_signature) != 1:
                raise AssertionError("historical rework fixture signature changed")
            historical = historical.replace(newer_signature, old_signature, 1)
            start = historical.index(b'    evidence_task_id = task_id if rework_task_id is None')
            end = historical.index(b'    if run["result"] != "pass":', start)
            old_block = '''    if run["task_id"] != task_id:
        raise TaskError(
            f"run#{evidence_run} 은 task #{run['task_id']} 것이다 — "
            f"다른 task 의 실행을 근거로 쓸 수 없다"
        )
'''.encode("utf-8")
            historical = historical[:start] + old_block + historical[end:]
            tasks_path.write_bytes(historical)
            self.assertEqual(hashlib.sha256(tasks_path.read_bytes()).hexdigest(),
                             adoption.FOUNDER_ACCEPTED_HASHES["harness/tasks.py"])
            # The historical Stage D fixture precedes Phase 1 protection of the
            # delivery predicate. Keep its exact policy target at that contract.
            policy_path = self.root / "harness/policy.py"
            policy_path.write_bytes(policy_path.read_bytes().replace(
                b'    "company/project_source_reuse.py",  # exact promoted source eligibility; Founder-approved dependency protection\n',
                b"").replace(
                b'    "harness/execution_authority.py",  # claims and current-source outcome admission\n',
                b"").replace(
                b'    "company/adapters/engineering.py",  # source reuse Harness binding; Founder-approved dependency protection\n',
                b"").replace(
                b'    "harness/source_root.py",  # canonical Project source selection; Founder-approved dependency protection\n',
                b"").replace(
                b'    "company/delivery_spine.py",  # SI Project delivery predicates called by Gate\n',
                b"").replace(
                b'    "company/planning_quality.py",  # SI planning predicates called by Gate\n',
                b"").replace(
                b'    "company/product_review_bridge.py",  # exact ProductSpec/Project Request Review input\n',
                b"").replace(
                b'    "company/clarifications.py",  # exact authenticated clarification evidence used by Gate\n',
                b"").replace(
                b'    "harness/read_only_results.py",  # governed Product Review evidence admission\n',
                b"").replace(
                b'    "harness/dispatcher.py",  # automatic canonical Product FAIL Finding projection\n',
                b""))
        for rel in (*adoption.INFRASTRUCTURE, *self_integrity.subjects(),
                    *adoption.PHASE6_SOURCE_REUSE_PROTECTION_TARGETS):
            destination = self.root / rel
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_root / rel, destination)
        provider_block = ("    # Founder-approved Phase6 Provider execution integrity dependencies.\n" +
                          "".join(f'    "{p}",\n' for p in adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES +
                                  adoption.PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS)).encode()
        if not provider_integrity:
            policy_path = self.root / 'harness/policy.py'
            policy_path.write_bytes(policy_path.read_bytes().replace(provider_block, b'', 1))
        else:
            native = self.root / '.claude/settings.json'
            native.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_root / '.claude/settings.json', native)
        registry = self.root / "principals.json"
        registry.write_text(json.dumps({"schema_version": 1,
            "company_id": "company-test", "principals": [{
                "principal_id": "human_founder", "display_name": "Founder",
                "tailscale_login": "founder@example.com",
                "enabled": True, "allowed_scopes": ["auth.read", adoption.SCOPE]}]}), encoding="utf-8")
        (self.root / "web_control_plane/human_principals.json").write_bytes(registry.read_bytes())
        if not source_reuse and not outcome_rework and not serial_rework and not web_auth and not delivery_recovery and not provider_integrity:
            block = ("    # Founder-approved Phase6 Web authentication/receipt decision dependencies.\n" +
                     "".join(f'    "{path}",\n' for path in adoption.PHASE6_WEB_AUTH_DEPENDENCIES)).encode()
            path = self.root / "harness/policy.py"
            path.write_bytes(path.read_bytes().replace(block, b"", 1))
        targets = (adoption.PHASE6_PROVIDER_INTEGRITY_TARGETS if provider_integrity else
                   adoption.PHASE6_DELIVERY_RECOVERY_TARGETS if delivery_recovery else
                   adoption.PHASE6_WEB_AUTH_TARGETS if web_auth else
                   adoption.PHASE6_SERIAL_REWORK_TARGETS if serial_rework else
                   adoption.PHASE6_OUTCOME_REWORK_TARGETS if outcome_rework else
                   adoption.PHASE6_SOURCE_REUSE_PROTECTION_TARGETS if source_reuse else
                   adoption.STAGE_D_TARGETS)
        current = {rel: (self.root / rel).read_bytes() for rel in targets}
        for rel, body in current.items():
            if rel != '.claude/settings.json':
                (self.root / rel).write_bytes(body + b"\n# fixture trusted A\n")
        if source_reuse or web_auth or provider_integrity:
            required = (set(adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES) if provider_integrity else
                        set(adoption.PHASE6_WEB_AUTH_DEPENDENCIES) if web_auth else
                        {"company/project_source_reuse.py", "harness/execution_authority.py",
                         "company/adapters/engineering.py", "harness/source_root.py"})
            policy_before = current["harness/policy.py"]
            lines = (provider_block,) if provider_integrity else (("    # Founder-approved Phase6 Web authentication/receipt decision dependencies.\n" +
                     "".join(f'    "{path}",\n' for path in adoption.PHASE6_WEB_AUTH_DEPENDENCIES)).encode(),) if web_auth else (
                    b'    "company/project_source_reuse.py",  # exact promoted source eligibility; Founder-approved dependency protection\n',
                    b'    "harness/execution_authority.py",  # claims and current-source outcome admission\n',
                    b'    "company/adapters/engineering.py",  # source reuse Harness binding; Founder-approved dependency protection\n',
                    b'    "harness/source_root.py",  # canonical Project source selection; Founder-approved dependency protection\n')
            for line in lines:
                self.assertEqual(policy_before.count(line), 1)
                policy_before = policy_before.replace(line, b"", 1)
            (self.root / "harness/policy.py").write_bytes(policy_before)
            if provider_integrity:
                native_before = json.loads(current['.claude/settings.json'])
                added_pairs = set()
                for rel in adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES + adoption.PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS:
                    pattern = rel + '**' if rel.endswith('/') else rel
                    added_pairs.update(f'{tool}(./{pattern})' for tool in ('Edit', 'Write'))
                native_before['permissions']['deny'] = [
                    entry for entry in native_before['permissions']['deny'] if entry not in added_pairs]
                (self.root / '.claude/settings.json').write_text(json.dumps(native_before))
            previous_subjects = tuple(p for p in self_integrity.subjects() if p not in required)
            previous_trusted = [p for p in promotion.trust_root_files(self.root) if p not in required]
            # Seed only the PRE-existing baseline; the candidate's accepted
            # baseline below is advanced solely by the real adoption API.
            with patch.object(self_integrity, "bootstrap_subjects", return_value=previous_subjects), \
                 patch.object(promotion, "trust_root_files", return_value=previous_trusted):
                self_integrity.record(self.root, note="test-owned prior baseline")
                promotion.snapshot(self.root, "p-trusted-a", {})
        else:
            self_integrity.record(self.root, note="fixture baseline A")
            promotion.snapshot(self.root, "p-trusted-a", {})
        for rel, body in current.items():
            (self.root / rel).write_bytes(body)
        self.assertFalse(self_integrity.verify(self.root).ok)
        self.assertFalse(recovery._check_trust_root(
            self.root, recovery.latest_lkg(self.root)).ok)

        store = SessionStore(self.root)
        sid = store.create("adopt fixture source", provider="codex",
                           provider_session_ref="fixture-provider")['session']['company_session_id']
        from tests.test_web_operator_auth import auth_witness_fixture
        auth_witness_fixture(self.root, sid, registry)
        source = adoption._source(self.root)
        artifact = self.root / "_workspace/trust-root-adoptions/test-runs/pass.json"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        modules = (adoption.PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES if provider_integrity else
                   adoption.PHASE6_WEB_AUTH_FOCUSED_MODULES if web_auth else
                   adoption.PHASE6_SOURCE_REUSE_FOCUSED_MODULES if source_reuse or outcome_rework or serial_rework or delivery_recovery or provider_integrity else adoption.STAGE_D_FOCUSED_MODULES)
        artifact.write_text(json.dumps({"schema_version": 22 if provider_integrity else 21 if delivery_recovery else 20 if web_auth else 19 if serial_rework else 18 if outcome_rework else 17 if source_reuse else 2,
            "company_session_id": sid,
            "result": "PASS", "returncode": 0, "source": source,
            "test_source": source,
            "test_workspace": str(self.root.parent / (self.root.name + "-tests")),
            "source_sha256": source["source_sha256"],
            "modules": list(modules),
            "commands": ["python -m unittest focused -q"],
            "pass_count": 1, "fail_count": 0, "output": "Ran 1 test\n\nOK\n"}),
            encoding="utf-8")
        evidence = store.register_evidence(sid,
            artifact_path=artifact.relative_to(self.root).as_posix(),
            provider="codex", producer="trust-root-focused-test-runner",
            status="PASS", expected_version=store.state_version(sid))
        candidate = adoption.prepare(self.root,
            focused_evidence_id=evidence["evidence_id"], phase6_project_source_reuse=source_reuse or outcome_rework or serial_rework or web_auth or delivery_recovery or provider_integrity)
        if web_auth:
            objective = tasks.resolve_task(self.conn, candidate["review_task_id"])["objective"]
            self.assertIn("docs/web-control-plane/ORIGINAL_AUTH_REVIEW_FAILURES.md", objective)
            self.assertIn("Read and hash-verify both original ResultReview bodies yourself", objective)
            self.assertIn("do not delegate this Producer obligation", objective)
            self.assertIn("The separate Reviewer must independently inspect", objective)
        if serial_rework:
            self.assertEqual(candidate["manifest"]["schema_version"], 19)
            self.assertEqual(len(candidate["manifest"]["targets"]), 2)
        if outcome_rework:
            self.assertEqual(candidate["manifest"]["schema_version"], 18)
            self.assertEqual(len(candidate["manifest"]["targets"]), 2)
            objective = tasks.resolve_task(self.conn, candidate["review_task_id"])["objective"]
            self.assertIn("repairs #194, #195, #197 and #198", objective)
            self.assertIn("No Founder policy change or forced PASS is authorized", objective)
            self.assertIn("not continuous SELF_INTEGRITY protection",
                          candidate["manifest"]["review_question"])
            self.assertIn("Do not automatically pass existing risks",
                          candidate["manifest"]["review_question"])
            self.assertIn("stored-result retry and adoption eligibility", objective)
            self.assertNotIn("newly protected", objective)
        self.task_id = candidate["review_task_id"]
        self.claim = execution_authority.claim_task(
            self.conn, self.task_id, owner_id="adoption-review-fixture")
        self.unit = execution_authority.materialize_execution_unit(
            self.conn, self.claim["claim_id"], root=self.root)
        self.run_id = "adoption-fixture-run"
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
        self.package = read_only_results.build_fact_package(
            self.conn, root=self.root, task_id=self.task_id)
        self.result = {"summary": "Exact adoption fixture PASS",
                       "sections": [{"title": "Technical report", "content": "verified",
                                     "fact_refs": ["trust_root_adoption"]}],
                       "fact_refs": ["trust_root_adoption"],
                       "limitations": [], "next_actions": []}
        self.review = {"checked": ["summary", "sections", "fact_refs"],
                       "fact_coverage": {"trust_root_adoption": "supported"},
                       "unsupported_claims": [],
                       **_technical_review(candidate),
                       "adoption_checks": {key: True for key in adoption.ADOPTION_CHECKS}}
        self.write_outcome()
        self.promote()
        self.assertEqual(0, self.completion()(type("Args", (), {"task": self.task_id})()))

        auth_store = OperatorAuthStore(self.root / "_workspace/web_operator_auth.db",
                                       principals=PrincipalRegistry(registry))
        auth_store.bootstrap()
        from tests.test_web_operator_auth import fixture_tailnet_session
        _, session = fixture_tailnet_session(auth_store, company_session_id=sid)
        payload = {"idempotency_key": "trust_0123456789abcdef",
                   "expected_revision": candidate["manifest_hash"]}
        receipt = auth_store.reserve_command(session, command_name=adoption.COMMAND,
            target_type="trust_root_candidate", target_id=adoption.target_id(candidate),
            idempotency_key=payload["idempotency_key"],
            request_hash=request_digest(adoption.COMMAND, payload),
            expected_revision=payload["expected_revision"])
        auth_store.finish_command(receipt["receipt_id"], status="SUCCEEDED",
            http_status=200, result={"candidate_id": candidate["candidate_id"],
                "manifest_hash": candidate["manifest_hash"],
                "source": candidate["manifest"]["source"],
                "targets": candidate["manifest"]["targets"],
                "review": adoption.require_governed_review(self.root, candidate),
                "principal_id": "human_founder"})
        with patch.object(db, "project_root", return_value=self.root):
            adopted = adoption.apply(self.root, candidate["candidate_id"],
                                     receipt["receipt_id"])
            retried = adoption.apply(self.root, candidate["candidate_id"], receipt["receipt_id"])
            self.assertTrue(retried["already_adopted"])
        self.assertEqual("PASS", adopted["self_integrity"])
        self.adopted_candidate = candidate
        self.adopted_receipt = receipt["receipt_id"]
        self.assertTrue(self_integrity.verify(self.root).ok)
        self.assertTrue(recovery._check_trust_root(
            self.root, recovery.latest_lkg(self.root)).ok)

    def test_separate_reporter_and_reviewer_bind_exact_candidate(self):
        candidate = _candidate()
        row = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(row)
        validation["trust_root_candidate_id"] = candidate["candidate_id"]
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        with patch.object(adoption, "load_candidate", return_value=candidate), \
             patch.object(adoption, "require_current"), \
             patch.object(adoption.recovery, "latest_lkg", return_value=self.root / "lkg"), \
             patch.object(read_only_results, "_adoption_baseline_paths",
                          return_value={item["path"]: "fixture-prior-bytes"
                                        for item in candidate["manifest"]["targets"]}):
            self.package = read_only_results.build_fact_package(
                self.conn, root=self.root, task_id=self.task_id)
            fact = self.package["facts"]["trust_root_adoption"]
            self.assertEqual(candidate["manifest"]["founder_decision_context"],
                             fact["founder_decision_context"])
            self.assertEqual(adoption.SECURITY_REPAIR, fact["security_repair"])
            self.assertEqual(adoption.LEGACY_BOUNDARY, fact["legacy_boundary"])
            prompt = _review_prompt(self.package, self.result)
            self.assertIn("blocking_reasons", prompt)
            self.assertIn("historical", prompt.lower())
            self.assertIn("LEGACY_UNVERIFIED", prompt)
            schema = adoption_review_output_schema(self.package)
            self.assertEqual([candidate["candidate_id"]],
                             schema["properties"]["candidate_id"]["enum"])
            self.assertEqual(set(adoption.REVIEW_CRITERIA),
                             set(schema["properties"]["criteria"]["required"]))
            self.assertEqual(["supported", "unsupported", "not_applicable"],
                             schema["properties"]["fact_coverage"]["properties"]
                                   ["trust_root_adoption"]["enum"])
            self.assertIn("not_applicable", prompt)
            self.result["fact_refs"].append("trust_root_adoption")
            self.result["sections"][0]["fact_refs"].append("trust_root_adoption")
            self.review["fact_coverage"]["trust_root_adoption"] = "supported"
            self.review.update(_technical_review(candidate))
            self.review["adoption_checks"] = {key: True for key in adoption.ADOPTION_CHECKS}
            self.write_outcome()
            self.promote()
            self.assertEqual(0, self.completion()(type("Args", (), {"task": self.task_id})()))
        self.assertEqual(states.COMPLETED, tasks.resolve_task(self.conn, self.task_id)["status"])
        result = adoption.require_governed_review(self.root, candidate)
        self.assertEqual(self.task_id, result["task_id"])
        self.assertEqual(self.reviewer_assignment, result["reviewer_assignment_id"])

    def test_manual_pass_without_governed_result_is_denied(self):
        candidate = _candidate()
        row = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(row)
        validation["trust_root_candidate_id"] = candidate["candidate_id"]
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        with self.assertRaisesRegex(adoption.AdoptionRejected, "not complete"):
            adoption.require_governed_review(self.root, candidate)

    def test_fail_review_checks_cannot_be_promoted(self):
        candidate = _candidate()
        self.package["facts"]["trust_root_adoption"] = {
            "candidate_id": candidate["candidate_id"],
            "manifest_hash": candidate["manifest_hash"],
            "source": candidate["manifest"]["source"]}
        self.package["fact_ids"].append("trust_root_adoption")
        self.package["fact_ids"].sort()
        self.package["package_hash"] = read_only_results.digest(
            {key: value for key, value in self.package.items() if key != "package_hash"})
        self.result["fact_refs"].append("trust_root_adoption")
        self.result["sections"][0]["fact_refs"].append("trust_root_adoption")
        self.review["fact_coverage"]["trust_root_adoption"] = "supported"
        self.review.update(_technical_review(candidate))
        self.review["adoption_checks"] = {key: True for key in adoption.ADOPTION_CHECKS}
        self.review["adoption_checks"]["critical_bypass"] = False
        self.write_outcome()
        with patch.object(read_only_results, "build_fact_package", return_value=self.package):
            with self.assertRaisesRegex(read_only_results.ResultRejected,
                                        "adoption checks"):
                self.promote()


class TrustRootWebCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "canonical"
        self.root.mkdir()
        self.fixture = Fixture(self.root)
        registry = self.root / "principals.json"
        registry.write_text(json.dumps({"schema_version": 1,
            "company_id": "company-test", "principals": [{
                "principal_id": "human_founder", "display_name": "Founder",
                "tailscale_login": "founder@example.com",
                "enabled": True, "allowed_scopes": ["auth.read", adoption.SCOPE]}]}),
            encoding="utf-8")
        self.store = OperatorAuthStore(self.root / "_workspace/web_operator_auth.db",
                                       principals=PrincipalRegistry(registry))
        self.store.bootstrap()
        self.candidate = _candidate()
        from tests.test_web_operator_auth import auth_witness_fixture
        auth_witness_fixture(self.root, SID, registry)
        self.adapter = TrustRootAdoptionAdapter(self.root, company_session_id=SID)
        self.context = {"command": adoption.COMMAND,
                        "candidate_id": self.candidate["candidate_id"],
                        "manifest_hash": self.candidate["manifest_hash"],
                        "expected_revision": self.candidate["manifest_hash"],
                        "source": self.candidate["manifest"]["source"],
                        "targets": self.candidate["manifest"]["targets"],
                        "review": {"task_id": 7, "result_id": "tr_valid",
                                   "reviewer_assignment_id": "ra_valid"},
                        "worker_isolation": "DEFERRED HARDENING"}
        self.server = serve(builder=self.fixture.builder(), auth_store=self.store,
                            command_adapters={adoption.COMMAND: self.adapter},
                            port=0, poll_interval=100)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._close)

    def _close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def request(self, method, path, body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        result = response.status, dict(response.headers), response.read()
        conn.close()
        return result

    def login(self):
        from tests.test_web_operator_auth import fixture_tailnet_session
        token, session = fixture_tailnet_session(self.store, company_session_id=SID)
        return "aicp_operator=" + token, session.csrf_token

    def test_authenticated_exact_candidate_command_and_retry(self):
        path = f"/api/commands/trust-root/candidates/{self.candidate['candidate_id']}"
        payload = {"idempotency_key": "trust_0123456789abcdef",
                   "expected_revision": self.candidate["manifest_hash"]}
        host = f"127.0.0.1:{self.server.server_port}"
        with patch.object(self.adapter, "context", return_value=self.context), \
             patch.object(adoption, "load_candidate", return_value=self.candidate):
            self.assertEqual(401, self.request("GET", path + "/adoption-context")[0])
            cookie, csrf = self.login()
            self.assertEqual(200, self.request("GET", path + "/adoption-context",
                                               headers={"Cookie": cookie})[0])
            headers = {"Content-Type": "application/json", "Host": host,
                       "Origin": f"http://{host}", "Cookie": cookie,
                       "X-CSRF-Token": csrf}
            self.assertEqual(401, self.request("POST", path + "/adopt",
                                               json.dumps(payload),
                                               {**headers, "X-CSRF-Token": "fake"})[0])
            first = self.request("POST", path + "/adopt", json.dumps(payload), headers)
            self.assertEqual(200, first[0])
            receipt_id = json.loads(first[2])["receipt_id"]
            self.assertEqual(receipt_id, json.loads(self.request(
                "POST", path + "/adopt", json.dumps(payload), headers)[2])["receipt_id"])
            self.assertEqual("human_founder", adoption.require_authority(
                self.root, self.candidate, receipt_id)["principal_id"])
            payload["expected_revision"] = "0" * 64
            self.assertEqual(409, self.request("POST", path + "/adopt",
                                               json.dumps(payload), headers)[0])
