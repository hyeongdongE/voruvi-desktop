"""Deterministic governed-review fixture for Company/Harness integration tests.

This uses the same RuntimeAssignment and Supervisor outcome promotion path as
Stage C. It never inserts review_provenance directly or treats a manual CLI
PASS as completion evidence.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path
from typing import Callable
from types import SimpleNamespace

from harness import db, durable, execution_authority, fingerprint, promotion, read_only_results, source_root, states, tasks, validate
from supervisor.adapters.base import Outcome
from supervisor.runtime_assignment import AssignmentContext, ObservedRuntime
from supervisor.workspace import open_workspace


class _FixtureProvider:
    name = "codex"

    def __init__(self, session: str, on_run=None):
        self.session = session
        self.on_run = on_run

    def run(self, **_kwargs):
        if self.on_run is not None:
            self.on_run()
        return Outcome(ok=True, status="COMPLETED",
                       provider_session_ref=self.session)


def promote_governed_review(root: Path, task_id: int, *,
                            on_producer: Callable[[dict], None] | None = None,
                            producer_agent_id: str = "fixture-producer",
                            artifact_review_target: dict | None = None,
                            artifact_review_verdict: str = "PASS",
                            artifact_review_findings: list[str] | None = None,
                            artifact_outputs: list[dict] | None = None,
                            existing_source_proof: dict | None = None) -> dict:
    """Claim a READY fixture Task and promote a separate, unchanged review."""
    root = Path(root)
    conn = db.connect(root)
    try:
        task = tasks.resolve_task(conn, task_id)
        if (tasks.execution_mode(task) == tasks.EXECUTION_MODE_READ_ONLY_REPORT
                and artifact_review_target is not None):
            return _promote_product_review(root, conn, task_id,
                                           artifact_review_target,
                                           artifact_review_verdict,
                                           artifact_review_findings or [])
        claim = execution_authority.claim_task(
            conn, task_id, owner_id="company-integration-fixture",
            mode=execution_authority.MANUAL,
            project_id=tasks.validation(task).get("project_id"))
        unit = execution_authority.materialize_execution_unit(
            conn, claim["claim_id"], root=root)
        run_id = "company-fixture-" + uuid.uuid4().hex
        source = source_root.for_task(conn, root, task_id)
        context = AssignmentContext(
            root, task_id, run_id,
            project_source_root=(source if source != root.resolve() else None))
        produced_items = []

        def binding(item: dict) -> dict:
            return {key: item.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}

        def observed(agent_id: str, role: str, when_active=None) -> dict:
            session = f"{run_id}-{role.lower()}"
            def active_callback():
                current = [item for item in durable.list_runtime_assignments(root=root)
                           if item["task_id"] == task_id and item["run_id"] == run_id
                           and item["role"] == role and item["lifecycle"] == "ACTIVE"]
                if len(current) != 1:
                    raise AssertionError("fixture Producer RuntimeAssignment is not active")
                if role == "WORKER" and artifact_outputs:
                    for spec in artifact_outputs:
                        # The provider session is known before the fixture run
                        # finishes. Use the terminal identity from the start:
                        # callers may link the output while the assignment is
                        # still active, and changing its bytes afterward would
                        # correctly make that link stale.
                        producer_binding = binding(current[0])
                        producer_binding["provider_session_ref"] = session
                        produced_items.append({
                            "kind": spec["kind"], "producer": agent_id,
                            "artifact_id": "output-" + uuid.uuid4().hex,
                            "body": {**spec["body"], "_execution": {
                                "runtime_assignment": producer_binding}},
                        })
                    provisional = open_workspace(source).runs_dir
                    provisional.mkdir(parents=True, exist_ok=True)
                    (provisional / f"fixture-{run_id}-handoff.json").write_text(
                        json.dumps({"artifacts": produced_items, "findings": []},
                                   sort_keys=True), encoding="utf-8")
                if when_active:
                    when_active(current[0])

            runtime = ObservedRuntime(
                _FixtureProvider(session, active_callback if when_active or
                                 (role == "WORKER" and artifact_outputs) else None), context,
                                      provider="codex", role=role)
            outcome = runtime.run(agent=SimpleNamespace(agent_id=agent_id),
                                  repo=source, prompt="integration fixture", timeout=1)
            assignment_id = outcome.raw["runtime_assignment"]["assignment_id"]
            return next(item for item in durable.list_runtime_assignments(root=root)
                        if item["assignment_id"] == assignment_id)

        producer = observed(producer_agent_id, "WORKER", on_producer)
        # Verify the provisional handoff already bound the terminal identity;
        # never rewrite bytes after another fixture has linked the Artifact.
        for item in produced_items:
            if item["body"]["_execution"]["runtime_assignment"] != binding(producer):
                raise AssertionError("fixture producer binding changed after linkage")
        before = fingerprint.worktree_fingerprint(
            source, project_source=source != root.resolve())
        reviewer = observed("fixture-reviewer", "INTERNAL_REVIEWER")
        after = fingerprint.worktree_fingerprint(
            source, project_source=source != root.resolve())
        if before != after:
            raise AssertionError("fixture reviewer modified its target")

        task = tasks.resolve_task(conn, task_id)
        handoff = {
            "artifacts": produced_items + [
                {"kind": "Implementation", "producer": producer_agent_id,
                 "artifact_id": f"implementation-{run_id}", "body": {
                     "_execution": {"runtime_assignment": binding(producer)}}},
                {"kind": "TestEvidence", "producer": "fixture-tester",
                 "artifact_id": f"test-{run_id}", "body": {
                     "command": tasks.test_command(task), "passed": True,
                     "output": "fixture validation", "failures": []}},
                {"kind": "CodeReview", "producer": "fixture-reviewer",
                 "artifact_id": f"review-{run_id}", "body": {
                     "checked": ["fixture target"],
                     "requirement_coverage": {"AC-1": "ok"}, "findings": [],
                     "_execution": {
                         "runtime_assignment": binding(reviewer),
                         "review_target": {"before_fingerprint": before,
                                           "after_fingerprint": after},
                         "route": {"provider": "codex", "review_type": "internal"}}}},
            ],
            "findings": [],
        }
        if existing_source_proof is not None:
            implementation = next(item for item in handoff["artifacts"] if item["kind"] == "Implementation")
            implementation["body"].update(changed_files=[], adopt_existing_source=True,
                                          existing_source_provenance=existing_source_proof)
        if len(produced_items) == 1 and produced_items[0]["kind"] in {
                "UXSpec", "DesignSpec", "ArchitectureSpec"}:
            reviewed = produced_items[0]
            exact = json.dumps(reviewed, sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False).encode("utf-8")
            review_body = next(item["body"] for item in handoff["artifacts"]
                               if item["kind"] == "CodeReview")
            review_body["reviewed_artifact_id"] = reviewed["artifact_id"]
            review_body["reviewed_artifact_sha256"] = hashlib.sha256(exact).hexdigest()
        if artifact_review_target is not None:
            next(item for item in handoff["artifacts"]
                 if item["kind"] == "CodeReview")["body"].update({
                "verdict": artifact_review_verdict,
                "target_link_id": artifact_review_target["link_id"],
                "target_artifact_sha256": artifact_review_target["artifact_sha256"],
                "findings": list(artifact_review_findings or []),
            })
        # Artifact-review Gate later reloads the same promoted handoff by its
        # canonical Supervisor run id; this test path must follow that contract.
        output_dir = (open_workspace(source).runs_dir if
                      artifact_review_target is not None or artifact_outputs
                      else root / "_workspace" / "supervisor-fixture")
        output_dir.mkdir(parents=True, exist_ok=True)
        stem = (f"fixture-{run_id}" if artifact_review_target is not None or
                artifact_outputs else run_id)
        handoff_path = output_dir / f"{stem}-handoff.json"
        telemetry_path = output_dir / f"{stem}.json"
        handoff_path.write_text(json.dumps(handoff, sort_keys=True),
                                encoding="utf-8")
        telemetry_path.write_text(json.dumps({
            "run_id": run_id, "task_id": task_id,
            "claim_id": claim["claim_id"], "execution_unit_id": unit["id"],
            "repository_fingerprint": after,
            **({"project_source_root": str(source)} if source != root.resolve()
               else {}),
            "handoff_sha256": hashlib.sha256(handoff_path.read_bytes()).hexdigest(),
            "final_result": "complete",
        }, sort_keys=True), encoding="utf-8")
        return execution_authority.promote_supervisor_outcome(
            conn, root=root, claim_id=claim["claim_id"],
            execution_unit_id=unit["id"], run_id=run_id,
            telemetry_path=telemetry_path, handoff_path=handoff_path)
    finally:
        conn.close()


def _promote_product_review(root, conn, task_id, target, verdict, findings):
    """Test-owned independent ResultReview of the exact canonical Plan fact."""
    claim = execution_authority.claim_task(
        conn, task_id, owner_id="product-review-fixture",
        mode=execution_authority.MANUAL,
        project_id=tasks.validation(tasks.resolve_task(conn, task_id))["project_id"])
    unit = execution_authority.materialize_execution_unit(
        conn, claim["claim_id"], root=root)
    run_id = "product-fixture-" + uuid.uuid4().hex
    context = AssignmentContext(root, task_id, run_id)

    def observed(agent_id, role):
        runtime = ObservedRuntime(_FixtureProvider(f"{run_id}-{role}"), context,
                                  provider="codex", role=role)
        outcome = runtime.run(agent=SimpleNamespace(agent_id=agent_id),
                              repo=root, prompt="product review fixture", timeout=1)
        return outcome.raw["runtime_assignment"]

    producer = observed("repo-analyst", "root")
    before = fingerprint.worktree_fingerprint(root)
    reviewer = observed("code-reviewer", "internal_reviewer")
    after = fingerprint.worktree_fingerprint(root)
    package = read_only_results.build_fact_package(conn, root=root, task_id=task_id)
    if before != after or package["facts"]["product_review"]["binding"] != {
            "kind": "PRODUCT_SPEC", "project_id": tasks.validation(
                tasks.resolve_task(conn, task_id))["project_id"],
            "target_link_id": target["link_id"],
            "target_artifact_sha256": target["artifact_sha256"]}:
        raise AssertionError("fixture Product Review target changed")
    identity_keys = ("assignment_id", "runtime_instance_id", "task_id",
                     "attempt_number", "execution_unit_id", "run_id",
                     "agent_manifest_id", "provider", "role", "provider_session_ref")
    identity = lambda item: {key: item.get(key) for key in identity_keys}
    result = {"summary": "Exact ProductSpec fact inspected",
              "sections": [{"title": "ProductSpec", "content": "fixture Plan",
                            "fact_refs": ["product_review"]}],
              "fact_refs": ["product_review"],
              "_execution": {"runtime_assignment": identity(producer)}}
    review = {"checked": ["ProductSpec", "original request"],
              "fact_coverage": {"product_review": "supported"},
              "unsupported_claims": [], "verdict": "PASS",
              "target_link_id": target["link_id"],
              "target_artifact_sha256": target["artifact_sha256"],
              "product_verdict": verdict, "product_findings": findings,
              "_execution": {"runtime_assignment": identity(reviewer),
                             "review_target": {"before_fingerprint": before,
                                               "after_fingerprint": after}}}
    handoff = {"artifacts": [
        {"kind": "CanonicalFactPackage", "producer": "harness.read_only_results",
         "artifact_id": "facts", "stands_on": [], "body": package},
        {"kind": "TaskResult", "producer": "repo-analyst",
         "artifact_id": "result", "stands_on": ["facts"], "body": result},
        {"kind": "ResultReview", "producer": "code-reviewer",
         "artifact_id": "review", "stands_on": ["facts", "result"],
         "body": review}], "findings": []}
    output_dir = root / "_workspace" / "supervisor-fixture"
    output_dir.mkdir(parents=True, exist_ok=True)
    handoff_path = output_dir / f"{run_id}-handoff.json"
    telemetry_path = output_dir / f"{run_id}.json"
    handoff_path.write_text(json.dumps(handoff, sort_keys=True), encoding="utf-8")
    telemetry_path.write_text(json.dumps({
        "run_id": run_id, "task_id": task_id, "claim_id": claim["claim_id"],
        "execution_unit_id": unit["id"], "repository_fingerprint": after,
        "handoff_sha256": hashlib.sha256(handoff_path.read_bytes()).hexdigest(),
        "final_result": "complete"}, sort_keys=True), encoding="utf-8")
    return read_only_results.promote(
        conn, root=root, claim_id=claim["claim_id"],
        execution_unit_id=unit["id"], run_id=run_id,
        telemetry_path=telemetry_path, handoff_path=handoff_path)


def promote_governed_candidate_review(root: Path, candidate_id: str) -> dict:
    """Produce a current exact-candidate Stage C report/review in a test workspace."""
    root = Path(root)
    binding = promotion.bind_governed_review(candidate_id, root=root)
    task_id = binding["task_id"]
    conn = db.connect(root)
    try:
        claim = execution_authority.claim_task(
            conn, task_id, owner_id="candidate-review-fixture",
            mode=execution_authority.MANUAL)
        unit = execution_authority.materialize_execution_unit(
            conn, claim["claim_id"], root=root)
        run_id = "candidate-fixture-" + uuid.uuid4().hex
        context = AssignmentContext(root, task_id, run_id)

        def observed(agent_id: str, role: str) -> dict:
            runtime = ObservedRuntime(_FixtureProvider(f"{run_id}-{role}"), context,
                                      provider="codex", role=role)
            outcome = runtime.run(agent=SimpleNamespace(agent_id=agent_id),
                                  repo=root, prompt="exact candidate fixture", timeout=1)
            assignment_id = outcome.raw["runtime_assignment"]["assignment_id"]
            return next(item for item in durable.list_runtime_assignments(root=root)
                        if item["assignment_id"] == assignment_id)

        producer = observed("repo-analyst", "root")
        before = fingerprint.worktree_fingerprint(root)
        reviewer = observed("code-reviewer", "internal_reviewer")
        after = fingerprint.worktree_fingerprint(root)
        if before != after:
            raise AssertionError("candidate Reviewer changed source")
        package = read_only_results.build_fact_package(
            conn, root=root, task_id=task_id)
        candidate = package["facts"]["promotion_candidate"]

        def identity(item: dict) -> dict:
            return {key: item.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}

        result = {"summary": "Exact promotion candidate inspected",
                  "sections": [{"title": "Candidate", "content": candidate_id,
                                "fact_refs": ["promotion_candidate"]}],
                  "fact_refs": ["promotion_candidate"],
                  "_execution": {"runtime_assignment": identity(producer)}}
        review = {"checked": ["candidate bytes", "source", "critical bypass"],
                  "fact_coverage": {"promotion_candidate": "supported"},
                  "unsupported_claims": [], "verdict": "PASS",
                  "candidate_id": candidate_id,
                  "content_sha256": candidate["content_sha256"],
                  "source_sha256": candidate["source_sha256"],
                  "candidate_checks": {"exact_content": True,
                                       "source_current": True,
                                       "critical_bypass_absent": True},
                  "blocking_reasons": [],
                  "_execution": {"runtime_assignment": identity(reviewer),
                                 "review_target": {"before_fingerprint": before,
                                                   "after_fingerprint": after}}}
        handoff = {"artifacts": [
            {"kind": "CanonicalFactPackage", "producer": "harness.read_only_results",
             "artifact_id": "facts", "stands_on": [], "body": package},
            {"kind": "TaskResult", "producer": "repo-analyst",
             "artifact_id": "result", "stands_on": ["facts"], "body": result},
            {"kind": "ResultReview", "producer": "code-reviewer",
             "artifact_id": "review", "stands_on": ["facts", "result"],
             "body": review}], "findings": []}
        output_dir = root / "_workspace" / "supervisor-fixture"
        output_dir.mkdir(parents=True, exist_ok=True)
        handoff_path = output_dir / f"{run_id}-handoff.json"
        telemetry_path = output_dir / f"{run_id}.json"
        handoff_path.write_text(json.dumps(handoff, sort_keys=True), encoding="utf-8")
        telemetry_path.write_text(json.dumps({
            "run_id": run_id, "task_id": task_id,
            "claim_id": claim["claim_id"], "execution_unit_id": unit["id"],
            "repository_fingerprint": after,
            "handoff_sha256": hashlib.sha256(handoff_path.read_bytes()).hexdigest(),
            "final_result": "complete"}, sort_keys=True), encoding="utf-8")
        stored = read_only_results.promote(
            conn, root=root, claim_id=claim["claim_id"],
            execution_unit_id=unit["id"], run_id=run_id,
            telemetry_path=telemetry_path, handoff_path=handoff_path)
        gate = validate.evaluate(conn, task_id, root)
        if not gate.ok:
            raise AssertionError(gate.render())
        tasks.transition(conn, task_id, states.COMPLETED, "gate", "fixture Gate PASS")
        return {"task_id": task_id, "result_id": stored["result_id"],
                "run_id": run_id, "reviewer_assignment_id": reviewer["assignment_id"]}
    finally:
        conn.close()
