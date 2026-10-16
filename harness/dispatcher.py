"""Thin, deterministic READY Task dispatcher.

The dispatcher owns no lifecycle decision.  It selects candidates in the
existing Harness order, asks :mod:`harness.execution_authority` to claim one,
materializes the existing ExecutionUnit, and invokes Supervisor in the same
governed process lifetime.  RuntimeAssignment remains created by Supervisor
immediately before each real provider invocation.

Multiple instances are safe because selection is advisory and correctness is
provided by the ExecutionClaim transaction and database uniqueness invariant.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import sys
import threading
import uuid

from . import db, execution_authority, read_only_results, states, tasks


DEFAULT_POLL_SECONDS = 5.0
DEFAULT_ERROR_BACKOFF_SECONDS = 10.0
STATUS_RELATIVE_PATH = Path("_workspace/dispatcher/status.json")


class DispatcherError(RuntimeError):
    """A governed dispatch could not safely continue."""


@dataclass(frozen=True)
class DispatchResult:
    outcome: str
    task_id: int | None = None
    claim_id: str = ""
    execution_unit_id: str = ""
    supervisor_run_id: str = ""
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "outcome": self.outcome,
            "task_id": self.task_id,
            "claim_id": self.claim_id,
            "execution_unit_id": self.execution_unit_id,
            "supervisor_run_id": self.supervisor_run_id,
            "detail": self.detail,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _eligible_rows(conn) -> list:
    """Advisory deterministic ordering; claim transaction rechecks truth."""
    return conn.execute(
        "SELECT t.*,p.project_id FROM tasks t"
        " JOIN goals g ON g.id=t.goal_id"
        " JOIN task_execution_policies b ON b.task_id=t.id"
        " JOIN execution_policies p ON p.policy_ref=b.policy_ref"
        "  AND p.policy_version=b.policy_version"
        " WHERE t.status=? AND g.status='active' AND p.automated_allowed=1"
        " ORDER BY t.priority,t.id",
        (states.READY,),
    ).fetchall()


def _supervisor_args(root: Path, task, run_id: str,
                     fact_package: dict | None = None,
                     source_root: Path | None = None) -> argparse.Namespace:
    """Build the existing Supervisor entry-point arguments, without a shell."""
    prior_source_proof = None
    if source_root is not None and Path(source_root).resolve() != root.resolve():
        from . import durable, fingerprint
        current_fp = fingerprint.worktree_fingerprint(
            source_root, project_source=True)
        candidates = [item for item in durable.list_runtime_assignments(root=root)
                      if item.get("task_id") == int(task["id"])
                      and item.get("role") == "WORKER"
                      and item.get("lifecycle") == durable.RUNTIME_ENDED
                      and item.get("terminal_status") == "COMPLETED"
                      and not item.get("provider_failure")
                      and item.get("project_source_root") == str(source_root)
                      and item.get("project_source_end_fingerprint") == current_fp
                      and item.get("project_source_start_fingerprint") != current_fp]
        if candidates:
            prior = max(candidates, key=lambda item: (
                int(item.get("attempt_number") or 0),
                str(item.get("assignment_id") or "")))
            prior_source_proof = {
                "assignment_id": prior["assignment_id"],
                "source_fingerprint": current_fp,
                "project_source_root": str(source_root),
            }
        elif tasks.validation(task).get("required_capability") in {
                "backend.implement", "frontend.implement"}:
            execution_authority.require_source_reuse_integrity(root)
            from importlib import import_module
            owner = import_module("company.project_source_reuse")
            prior_source_proof = owner.promoted_source_proof(root, int(task["id"]))
    return argparse.Namespace(
        provider="codex", repo=str(source_root or root),
        canonical_root=str(root), registry=None, registry_url=None,
        model=None, task_id=int(task["id"]), goal=task["objective"],
        solo=False, team=True, verbose=False, quiet=True, max_rework=1,
        max_cost=25.0, max_minutes=60,
        test_command=tasks.test_command(task), allow_dirty=True, reprompt=0,
        build_command=tasks.validation(task).get("build_command") or "",
        regression_command=tasks.validation(task).get("regression_command") or "",
        task_type=None, task_size=None, risk=None,
        independent_verification_reason="", evidence_fingerprint="",
        verified_by_hand=0,
        context="\n".join(tasks.criteria(task)), governed_run_id=run_id,
        execution_mode=tasks.execution_mode(task),
        # Deliberately unchanged until actual Worker UID/cross-UID proof and
        # explicit cutover.  Task execution_mode remains a separate semantic.
        provider_execution_mode="LEGACY",
        read_only_fact_package=fact_package,
        prior_source_proof=prior_source_proof,
        quality_required_perspectives=(tasks.validation(task).get(
            "engineering_quality") or {}).get("required_perspectives") or [],
    )


def _source_reuse_context(proof: dict) -> str:
    origin = (
        f"Current source was produced by Task #{proof['producer_task_id']} and "
        f"canonically promoted as Artifact {proof['artifact_link_id']} for this "
        "same Project, not by the current Task. "
        if proof.get("kind") == "PROMOTED_PROJECT_SOURCE" else
        "A prior claimed Provider execution for this SAME Task produced the "
        "current exact customer source fingerprint. "
    )
    return (
        "\n\n[Previously canonical-produced current Project source]\n" + origin +
        "If and only if no meaningful source edit is needed, the Implementation "
        "Agent may set adopt_existing_source=true and changed_files=[]. "
        "The Supervisor will bind this exact prior RuntimeAssignment; fresh "
        "TestEvidence, build, independent Review and Harness promotion still "
        "apply. Never use this for manually produced or different-root source.\n" +
        json.dumps(proof, sort_keys=True)
    )


def _invoke_supervisor(root: Path, task, run_id: str,
                       fact_package: dict | None = None,
                       source_root: Path | None = None) -> int:
    # Import lazily: dispatcher health/status remains available even when a
    # provider installation is incomplete.
    from context_efficiency.execution import compile_execution_context
    from supervisor.cli import cmd_go
    context = compile_execution_context(root, task, provider="codex")
    args = _supervisor_args(root, task, run_id, fact_package,
                            source_root=source_root)
    args.context = context.text
    args.context_provenance = context.provenance
    if args.prior_source_proof:
        args.context += _source_reuse_context(args.prior_source_proof)
    if tasks.validation(task).get("required_capability") == "frontend.implement":
        args.context += (
            "\n\n[Frontend source Review versus later Browser QA]\n"
            "This Task implements and code-reviews the approved frontend source. "
            "Its independent CodeReview must flag concrete source/contract/test "
            "defects, but must not claim that browser journeys, visual, UX, "
            "responsive or accessibility QA already passed. Those require "
            "separate actual-runtime Browser QA and governed Reviews before "
            "delivery. Absence of a browser QA run at this source Task stage "
            "is not by itself a frontend source defect. The final Gate still "
            "requires that evidence. Do not weaken implementation criteria.")
    correction = _task_correction_context(root, task, context.provenance,
                                          source_root=source_root)
    if correction:
        args.context += "\n\n[Exact Task correction contract]\n" + correction
    recovery = _architecture_recovery(root, task, context.provenance)
    if recovery is not None:
        contract, preflight = recovery
        args.architecture_preflight = preflight
        args.context += "\n\n[Targeted Architecture correction; rejected base is reference only]\n"
        args.context += json.dumps({
            "base_rejected_candidate": contract["base_rejected_candidate"],
            "ac6_behavioral_contract": contract["ac6_behavioral_contract"],
            "finding_corrections": contract["finding_corrections"],
            "targeted_patch_instructions": contract["targeted_patch_instructions"],
            "synthesis_instruction": contract["synthesis_instruction"],
        }, ensure_ascii=False, sort_keys=True)
    if tasks.validation(task).get("quality_review_target") is not None:
        from supervisor.browser_quality_bridge import governed_image_review_package
        package = governed_image_review_package(root, task)
        args.review_images = package["images"]
        args.review_binding = package["binding"]
        args.context += "\n\n" + package["context"]
    elif ((tasks.validation(task).get("engineering_review_perspective") or {})
          .get("name") == "PRODUCT" and
          tasks.validation(task).get("artifact_review_target") is not None):
        from supervisor.product_review_bridge import governed_product_review_package
        package = governed_product_review_package(root, task)
        args.review_binding = package["binding"]
        args.context += "\n\n" + package["context"]
    context.before_execution()
    result = int(cmd_go(args))
    if result == 0 and context.provenance.get("experience_bindings"):
        # Knowledge telemetry follows successful Provider execution. It is
        # never a prerequisite for the canonical Task outcome or Gate.
        try:
            context.record_inclusion(root, task_id=int(task["id"]),
                                     provider="codex", run_id=run_id)
        except Exception:
            pass  # Knowledge remains fail-soft; Supervisor result is authoritative.
    return result


def _task_correction_context(root: Path, task, provenance: dict,
                             *, source_root: Path | None) -> str | None:
    """Attach one checkpointed, source-bound correction to a canonical Task.

    This is context, not evidence or a PASS. The old failed handoff remains
    immutable audit; current source must still pass fresh checks and Review.
    """
    from company_session.store import SessionStore
    from context_efficiency.execution import ExecutionContextError
    from . import fingerprint
    import hashlib

    session = SessionStore(root).bootstrap(provenance["company_session_id"])
    if int(session["session"]["state_version"]) != int(
            provenance["company_session_version"]):
        raise ExecutionContextError("Task correction Session changed")
    blockers = ((session.get("latest_checkpoint") or {}).get("summary") or {}).get(
        "blockers") or []
    refs = [item for item in blockers if isinstance(item, dict)
            and item.get("task_id") == int(task["id"])
            and item.get("correction_path")]
    if not refs:
        return None
    if len(refs) != 1:
        raise ExecutionContextError("ambiguous Task correction contract")
    ref = refs[0]
    path = Path(ref["correction_path"]).resolve()
    if not (path.is_relative_to((root / "_workspace").resolve())
            and path.is_file()):
        raise ExecutionContextError("Task correction contract unavailable")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref.get("correction_sha256"):
        raise ExecutionContextError("Task correction contract changed")
    contract = json.loads(raw)
    bound_root = Path(source_root or root).resolve()
    if (contract.get("task_id") != int(task["id"])
            or contract.get("project_id") != tasks.validation(task).get("project_id")
            or contract.get("project_source_root") != str(bound_root)
            or contract.get("project_source_fingerprint") !=
            fingerprint.worktree_fingerprint(
                bound_root, project_source=bound_root != root.resolve())):
        raise ExecutionContextError("Task correction source binding is stale")
    handoff = Path(contract.get("failed_handoff_path") or "")
    if (not handoff.is_file() or
            hashlib.sha256(handoff.read_bytes()).hexdigest() !=
            ref.get("failed_handoff_sha256")):
        raise ExecutionContextError("Task correction failed handoff changed")
    old = json.loads(handoff.read_text(encoding="utf-8"))
    if not any(isinstance(item, dict) and
               str(item.get("severity") or "").lower() in {"major", "blocker"}
               for item in old.get("findings", [])):
        raise ExecutionContextError("Task correction has no witnessed old blocker")
    return str(contract["correction"])


def _architecture_recovery(root: Path, task, context_provenance: dict):
    """Opt-in, exact Task-bound preflight from the canonical Session checkpoint."""
    validation = tasks.validation(task)
    if validation.get("required_capability") != "arch.design":
        return None
    from context_efficiency.execution import ExecutionContextError
    from company_session.store import SessionStore
    import hashlib
    import subprocess
    import tempfile

    session = SessionStore(root).bootstrap(context_provenance["company_session_id"])
    if int(session["session"]["state_version"]) != int(
            context_provenance["company_session_version"]):
        raise ExecutionContextError("Architecture recovery Session changed")
    checkpoint = session.get("latest_checkpoint") or {}
    blockers = (checkpoint.get("summary") or {}).get("blockers") or []
    refs = [item for item in blockers if isinstance(item, dict)
            and item.get("task_id") == int(task["id"])
            and item.get("contract_path")]
    if not refs:
        return None
    if len(refs) != 1:
        raise ExecutionContextError("ambiguous Architecture correction contract")
    ref = refs[0]
    workspace = (root / "_workspace").resolve()
    contract_path = Path(ref["contract_path"]).resolve()
    script_path = Path(ref["preflight_path"]).resolve()
    if not (contract_path.is_relative_to(workspace) and
            script_path.is_relative_to(workspace) and
            contract_path.is_file() and script_path.is_file()):
        raise ExecutionContextError("Architecture preflight files unavailable")
    if hashlib.sha256(contract_path.read_bytes()).hexdigest() != ref["contract_sha256"]:
        raise ExecutionContextError("Architecture correction contract changed")
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    if hashlib.sha256(script_path.read_bytes()).hexdigest() != contract.get(
            "preflight_sha256"):
        raise ExecutionContextError("Architecture preflight changed")
    if (contract.get("task_id") != int(task["id"]) or
            contract.get("project_id") != validation.get("project_id") or
            set(validation.get("artifact_refs") or []) != {
                contract["approved_inputs"]["product_link_id"],
                contract["approved_inputs"]["design_link_id"]}):
        raise ExecutionContextError("Architecture correction target changed")

    def preflight(artifact) -> list[str]:
        if hashlib.sha256(contract_path.read_bytes()).hexdigest() != ref["contract_sha256"]:
            return ["Architecture correction contract changed during execution"]
        if hashlib.sha256(script_path.read_bytes()).hexdigest() != contract[
                "preflight_sha256"]:
            return ["Architecture preflight changed during execution"]
        with tempfile.TemporaryDirectory(prefix="arch-preflight-") as temp:
            handoff = Path(temp) / "candidate.json"
            handoff.write_text(json.dumps({"artifacts": [artifact.as_dict()]},
                                          ensure_ascii=False), encoding="utf-8")
            try:
                result = subprocess.run(
                    [sys.executable, str(script_path), str(handoff),
                     "--contract", str(contract_path)],
                    cwd=root, capture_output=True, text=True, timeout=30,
                    check=False)
                if not result.stdout.strip():
                    return ["Architecture preflight emitted no report: " +
                            result.stderr.strip()[:300]]
                report = json.loads(result.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                return [f"Architecture preflight unavailable: {exc}"]
        if result.returncode or report.get("result") != "PASS":
            return list(report.get("errors") or ["Architecture preflight failed"])
        return []

    return contract, preflight


def _run_paths(root: Path, run_id: str) -> tuple[Path, Path]:
    from supervisor.workspace import open_workspace
    runs = open_workspace(root).runs_dir
    telemetry = list(runs.glob(f"*-{run_id}.json"))
    handoffs = list(runs.glob(f"*-{run_id}-handoff.json"))
    if len(telemetry) != 1:
        raise DispatcherError(
            f"Supervisor run {run_id} has {len(telemetry)} telemetry records")
    if len(handoffs) != 1:
        raise DispatcherError(
            f"Supervisor run {run_id} has {len(handoffs)} handoffs")
    return telemetry[0], handoffs[0]


class ReadyTaskDispatcher:
    """One sequential execution worker; DB claims provide multi-instance safety."""

    def __init__(self, root: Path, *, owner_id: str | None = None,
                 poll_seconds: float = DEFAULT_POLL_SECONDS,
                 error_backoff_seconds: float = DEFAULT_ERROR_BACKOFF_SECONDS,
                 status_path: Path | None = None, local_context_delivery=None) -> None:
        self.root = Path(root).resolve()
        self.local_context_delivery = local_context_delivery
        self.owner_id = owner_id or f"dispatcher-{os.getpid()}-{uuid.uuid4().hex[:8]}"
        if poll_seconds <= 0 or error_backoff_seconds <= 0:
            raise ValueError("dispatcher delays must be positive")
        self.poll_seconds = float(poll_seconds)
        self.error_backoff_seconds = float(error_backoff_seconds)
        self.status_path = status_path or self.root / STATUS_RELATIVE_PATH
        self.stop_event = threading.Event()
        self.started_at = _now()
        self.scan_count = 0
        self.last_scan_at = ""
        self.last_dispatch: dict | None = None
        self.last_error = ""

    def _write_status(self, *, state: str, conn=None) -> None:
        owned = conn is None
        if owned:
            conn = db.connect(self.root)
        try:
            claims = execution_authority.diagnostics(conn)
            eligible = len(_eligible_rows(conn))
        finally:
            if owned:
                conn.close()
        _atomic_json(self.status_path, {
            "schema_version": 1,
            "state": state,
            "owner_id": self.owner_id,
            "pid": os.getpid(),
            "started_at": self.started_at,
            "last_scan_at": self.last_scan_at,
            "scan_count": self.scan_count,
            "eligible_work_count": eligible,
            "active_claims": [item for item in claims
                              if item.get("released_at") is None],
            "last_dispatch": self.last_dispatch,
            "last_error": self.last_error,
            "updated_at": _now(),
        })

    def recover_expired(self) -> list[dict]:
        """Recover only claims whose expiry and owner death are both proven.

        A read-only run has no repository side effect by contract.  If its
        exact Supervisor telemetry/handoff or durable TaskResult survived the
        owner, resume promotion/finalization instead of discarding known-good
        evidence and turning the Task into the generic unknown-effect block.
        """
        conn = db.connect(self.root)
        recovered: list[dict] = []
        try:
            from supervisor.product_review_bridge import reconcile_failed_product_reviews
            for problem in reconcile_failed_product_reviews(self.root, conn):
                recovered.append({"outcome": "PRODUCT_FINDING_RECONCILIATION_DEFERRED",
                                  "reason": problem})
            # A crash can occur after TaskResult COMMIT and before the existing
            # completion command.  Released claims are included because the
            # final crash window is after claim release but before completion.
            pending = conn.execute(
                "SELECT tr.claim_id,tr.task_id,ec.released_at,ec.expires_at,"
                "ec.owner_pid,ec.owner_pid_key,t.status FROM task_results tr "
                "JOIN execution_claims ec ON ec.claim_id=tr.claim_id "
                "JOIN tasks t ON t.id=tr.task_id WHERE t.status!=?",
                (states.COMPLETED,),
            ).fetchall()
            for item in pending:
                if item["released_at"] is None and not self._dead_expired(item):
                    continue
                stored = read_only_results.resume_stored_result(
                    conn, root=self.root, claim_id=item["claim_id"])
                if stored is not None:
                    recovered.append(self._complete_recovered_result(
                        conn, stored, detail="durable TaskResult finalization resumed"))

            for item in execution_authority.diagnostics(conn):
                if item.get("released_at") is not None:
                    continue
                full = execution_authority.claim(conn, item["claim_id"])
                if not self._dead_expired(full):
                    continue
                # The pending-result pass above may have released this claim.
                full = execution_authority.claim(conn, item["claim_id"])
                if full["released_at"] is not None:
                    continue
                task = tasks.resolve_task(conn, int(full["task_id"]))
                if tasks.execution_mode(task) == \
                        tasks.EXECUTION_MODE_READ_ONLY_REPORT:
                    promoted = self._recover_read_only_outcome(conn, full)
                    if promoted is not None:
                        recovered.append(promoted)
                        continue
                try:
                    result = execution_authority.recover_expired_claim(
                        conn, full["claim_id"], root=self.root)
                except execution_authority.ClaimRejected as exc:
                    # Claim expiry is shorter than the existing ExecutionUnit
                    # lease.  That mismatch is expected: fail closed until the
                    # durable owner is independently provably dead, then retry
                    # recovery on the next bounded scan.
                    recovered.append({
                        "outcome": "RECOVERY_DEFERRED",
                        "claim_id": full["claim_id"],
                        "task_id": int(full["task_id"]),
                        "reason": str(exc),
                    })
                    continue
                recovered.append(result)
        finally:
            conn.close()
        return recovered

    @staticmethod
    def _dead_expired(claim) -> bool:
        try:
            expiry = datetime.fromisoformat(claim["expires_at"])
        except (TypeError, ValueError):
            return False
        if expiry > datetime.now(timezone.utc):
            return False
        current = execution_authority.recovery.process_identity(
            int(claim["owner_pid"]))
        return current is not None and current != claim["owner_pid_key"]

    def _complete_recovered_result(self, conn, row: dict, *, detail: str) -> dict:
        """Use the existing completion command; recovery owns no new gate."""
        from .cli import cmd_complete
        task_id = int(row["task_id"])
        completion = int(cmd_complete(argparse.Namespace(task=task_id)))
        final = tasks.resolve_task(conn, task_id)
        if final["status"] != states.COMPLETED:
            raise DispatcherError(
                f"recovered TaskResult did not pass existing completion gate "
                f"(rc={completion}, state={final['status']})")
        from supervisor.product_review_bridge import record_failed_product_review
        record_failed_product_review(self.root, conn, task_id)
        return {
            "outcome": "COMPLETED_RESULT_RECOVERED",
            "task_id": task_id,
            "claim_id": row["claim_id"],
            "execution_unit_id": row["execution_unit_id"],
            "supervisor_run_id": row["supervisor_run_id"],
            "detail": detail,
        }

    def _recover_read_only_outcome(self, conn, claim: dict) -> dict | None:
        """Promote an exact completed report left by a dead Dispatcher owner."""
        unit_id = claim.get("execution_unit_id")
        if not unit_id:
            return None
        assignments = execution_authority.runtime_assignments(
            root=self.root, task_id=int(claim["task_id"]),
            execution_unit_id=unit_id)
        run_ids = {str(item.get("run_id") or "") for item in assignments
                   if item.get("run_id")}
        if len(run_ids) != 1 or any(
                item.get("lifecycle") !=
                execution_authority.RUNTIME_ASSIGNMENT_ENDED
                for item in assignments):
            return None
        run_id = run_ids.pop()
        try:
            from .source_root import for_task
            telemetry_path, handoff_path = _run_paths(
                for_task(conn, self.root, int(claim["task_id"])), run_id)
            row = read_only_results.promote(
                conn, root=self.root, claim_id=claim["claim_id"],
                execution_unit_id=unit_id, run_id=run_id,
                telemetry_path=telemetry_path, handoff_path=handoff_path)
        except (DispatcherError, read_only_results.ResultRejected):
            return None
        return self._complete_recovered_result(
            conn, row, detail="persisted Supervisor report outcome recovered")

    def dispatch_once(self, *, task_id: int | None = None) -> DispatchResult:
        conn = db.connect(self.root)
        try:
            self.scan_count += 1
            self.last_scan_at = _now()
            if task_id is None:
                candidates = _eligible_rows(conn)
                claim_mode = execution_authority.AUTOMATED
            else:
                # An explicit operator start still uses the same atomic claim,
                # ExecutionUnit, Supervisor and promotion path.  In particular
                # it does not reinterpret an immutable legacy-manual policy as
                # permission for unattended Dispatcher execution.
                candidates = conn.execute(
                    "SELECT t.*,p.project_id FROM tasks t"
                    " JOIN task_execution_policies b ON b.task_id=t.id"
                    " JOIN execution_policies p ON p.policy_ref=b.policy_ref"
                    " AND p.policy_version=b.policy_version WHERE t.id=?",
                    (int(task_id),),
                ).fetchall()
                claim_mode = execution_authority.MANUAL
            if not candidates:
                result = DispatchResult("IDLE")
                self.last_dispatch = result.as_dict()
                self._write_status(state="IDLE", conn=conn)
                return result

            # Customer verification is deterministic, never a reason to invoke
            # Supervisor/Provider. Keep the normal selection/claim/lease below.

            claim_row = None
            task = None
            source_path = None
            source_blocked = None
            for candidate in candidates:
                try:
                    delegated=conn.execute("SELECT detail FROM events WHERE task_id=? AND tool='execution.delegate' ORDER BY id DESC LIMIT 1",(candidate['id'],)).fetchone()
                    if delegated and getattr(self.local_context_delivery,'request_id',None)!=json.loads(delegated[0])['request_id']:
                        continue  # Only the exact authenticated delegate's canonical worker may claim.
                    if tasks.validation(candidate).get("verification_required") and not tasks.validation(candidate).get("verification_profile"):
                        raise execution_authority.PolicyRejected("sanctioned isolated verification profile required")
                    from .source_root import require_dispatch_source, SourceRootError
                    candidate_source = require_dispatch_source(
                        conn, self.root, int(candidate["id"]))
                    if tasks.validation(candidate).get("verification_profile"):
                        execution_authority.require_source_reuse_integrity(self.root)
                    claim_row = execution_authority.claim_task(
                        conn, int(candidate["id"]), owner_id=self.owner_id,
                        mode=claim_mode,
                        project_id=candidate["project_id"])
                    task = tasks.resolve_task(conn, int(candidate["id"]))
                    source_path = candidate_source
                    break
                except (execution_authority.ClaimRejected,
                        execution_authority.PolicyRejected):
                    continue
                except SourceRootError as exc:
                    reason = f"Project execution source unavailable: {exc}"
                    tasks.block(conn, int(candidate["id"]), reason,
                                actor="orchestrator")
                    source_blocked = (int(candidate["id"]), reason)
                    continue
            if claim_row is None or task is None:
                if source_blocked is not None:
                    result = DispatchResult(
                        "BLOCKED_CONTEXT", source_blocked[0],
                        detail=source_blocked[1])
                    self.last_dispatch = result.as_dict()
                    self._write_status(state="IDLE", conn=conn)
                    return result
                result = DispatchResult("RACE_LOST")
                self.last_dispatch = result.as_dict()
                self._write_status(state="IDLE", conn=conn)
                return result

            unit = execution_authority.materialize_execution_unit(
                conn, claim_row["claim_id"], root=self.root)
            run_id = uuid.uuid4().hex[:12]
            running = DispatchResult(
                "RUNNING", int(task["id"]), claim_row["claim_id"],
                unit["id"], run_id)
            self.last_dispatch = running.as_dict()
            self._write_status(state="RUNNING", conn=conn)

            if tasks.validation(task).get("verification_profile"):
                from .verification_execution import execute
                outcome = execute(conn, self.root, execution_authority.claim(conn, claim_row["claim_id"]), unit,
                                  context_delivery=self.local_context_delivery)
                result = DispatchResult("TEST_" + outcome["status"], int(task["id"]),
                    claim_row["claim_id"], unit["id"], detail=f"test run={outcome['run_id']}; independent Review required")
                self.last_dispatch = result.as_dict()
                self._write_status(state="IDLE", conn=conn)
                return result

            mode = tasks.execution_mode(task)
            fact_package = (read_only_results.build_fact_package(
                conn, root=self.root, task_id=int(task["id"]))
                if mode == tasks.EXECUTION_MODE_READ_ONLY_REPORT else None)
            try:
                source_kwargs = ({"source_root": source_path}
                                 if source_path != self.root else {})
                rc = (_invoke_supervisor(self.root, task, run_id, fact_package,
                                         **source_kwargs)
                      if fact_package is not None else
                      _invoke_supervisor(self.root, task, run_id,
                                         **source_kwargs))
            except Exception as exc:
                from context_efficiency.execution import ExecutionContextError
                from supervisor.browser_quality_bridge import BrowserQAError
                from supervisor.product_review_bridge import ProductReviewError
                if not isinstance(exc, (ExecutionContextError, BrowserQAError,
                                        ProductReviewError)):
                    raise
                from . import durable
                reason = f"mandatory execution context unavailable: {exc}"
                durable.release(unit["id"], root=self.root, note=reason)
                execution_authority.release_claim(
                    conn, claim_row["claim_id"], reason=reason)
                tasks.block(conn, int(task["id"]), reason, actor="orchestrator")
                result = DispatchResult(
                    "BLOCKED_CONTEXT", int(task["id"]), claim_row["claim_id"],
                    unit["id"], run_id, reason)
                self.last_dispatch = result.as_dict()
                self._write_status(state="IDLE", conn=conn)
                return result
            # Provider execution can last minutes while other canonical
            # writers advance WAL state. Outcome validation starts from a
            # fresh connection; no pending transaction may be discarded.
            if conn.in_transaction:
                raise DispatcherError("pending transaction after Provider execution")
            conn.close()
            conn = db.connect(self.root)
            telemetry_path = None
            handoff_path = None
            try:
                telemetry_path, handoff_path = _run_paths(source_path, run_id)
            except DispatcherError:
                if rc == 0:
                    raise
            if rc != 0:
                if (mode == tasks.EXECUTION_MODE_READ_ONLY_REPORT and
                        tasks.validation(task).get("quality_review_target") is not None and
                        telemetry_path is not None and handoff_path is not None):
                    from supervisor.browser_quality_bridge import (BrowserQAError,
                                                                   record_failed_browser_review)
                    try:
                        record_failed_browser_review(
                            conn, self.root, task_id=int(task["id"]),
                            telemetry_path=telemetry_path,
                            handoff_path=handoff_path)
                    except BrowserQAError as exc:
                        # A malformed or unproven FAIL must never become a
                        # canonical Finding. The Task still fails closed below.
                        self.last_error = str(exc)
                handled = execution_authority.handle_supervisor_failure(
                    conn, root=self.root, claim_id=claim_row["claim_id"],
                    execution_unit_id=unit["id"], run_id=run_id,
                    telemetry_path=telemetry_path)
                result = DispatchResult(
                    handled["outcome"], int(task["id"]), claim_row["claim_id"],
                    unit["id"], run_id, handled["reason"])
            else:
                if telemetry_path is None or handoff_path is None:
                    raise DispatcherError("successful Supervisor run has no exact evidence")
                if mode == tasks.EXECUTION_MODE_READ_ONLY_REPORT:
                    read_only_results.promote(
                        conn, root=self.root, claim_id=claim_row["claim_id"],
                        execution_unit_id=unit["id"], run_id=run_id,
                        telemetry_path=telemetry_path, handoff_path=handoff_path)
                else:
                    execution_authority.promote_supervisor_outcome(
                        conn, root=self.root, claim_id=claim_row["claim_id"],
                        execution_unit_id=unit["id"], run_id=run_id,
                        telemetry_path=telemetry_path, handoff_path=handoff_path)
                from .cli import cmd_complete
                completion = int(cmd_complete(argparse.Namespace(
                    task=int(task["id"]), root=self.root)))
                final = tasks.resolve_task(conn, int(task["id"]))
                if completion != 0 or final["status"] != states.COMPLETED:
                    raise DispatcherError("existing Harness completion gate denied outcome")
                if mode == tasks.EXECUTION_MODE_READ_ONLY_REPORT:
                    from supervisor.product_review_bridge import record_failed_product_review
                    record_failed_product_review(self.root, conn, int(task["id"]))
                result = DispatchResult(
                    "COMPLETED", int(task["id"]), claim_row["claim_id"],
                    unit["id"], run_id)
            self.last_dispatch = result.as_dict()
            self.last_error = ""
            self._write_status(state="IDLE", conn=conn)
            return result
        finally:
            conn.close()

    def request_stop(self, *_ignored) -> None:
        self.stop_event.set()

    def run_forever(self) -> int:
        signal.signal(signal.SIGTERM, self.request_stop)
        signal.signal(signal.SIGINT, self.request_stop)
        self._write_status(state="IDLE")
        while not self.stop_event.is_set():
            try:
                # Recovery is periodic, not startup-only.  A claim can expire
                # before its longer ExecutionUnit lease, so a safe deferral at
                # startup must be revisited after the durable lease expires.
                self.recover_expired()
                result = self.dispatch_once()
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"[:500]
                self._write_status(state="FAILED")
                # Exiting is essential: a caught error after claiming would
                # leave this live PID protecting an execution it no longer owns.
                raise
            delay = (self.poll_seconds if result.outcome in {"IDLE", "RACE_LOST"}
                     else 0.0)
            if delay:
                self.stop_event.wait(delay)
        self._write_status(state="STOPPED")
        return 0


def _status(root: Path) -> int:
    path = root / STATUS_RELATIVE_PATH
    if not path.is_file():
        print(json.dumps({"schema_version": 1, "state": "NOT_STARTED"}, indent=2))
        return 1
    print(path.read_text(encoding="utf-8"), end="")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m harness.dispatcher")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)
    once = sub.add_parser("once")
    once.add_argument("--owner-id")
    once.add_argument("--task", type=int,
                      help="explicitly start this Task through the canonical MANUAL claim")
    run = sub.add_parser("run")
    run.add_argument("--owner-id")
    run.add_argument("--poll-seconds", type=float, default=DEFAULT_POLL_SECONDS)
    sub.add_parser("status")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    if args.command == "status":
        return _status(root)
    dispatcher = ReadyTaskDispatcher(
        root, owner_id=args.owner_id,
        poll_seconds=getattr(args, "poll_seconds", DEFAULT_POLL_SECONDS))
    if args.command == "once":
        result = dispatcher.dispatch_once(task_id=args.task)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        return 0 if result.outcome not in {"BLOCKED", "BLOCKED_HUMAN_REQUIRED"} else 1
    return dispatcher.run_forever()


if __name__ == "__main__":
    sys.exit(main())
