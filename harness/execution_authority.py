"""Canonical execution authority contracts.

This module is the narrow Harness boundary between a READY Task and the
existing ExecutionUnit.  It owns only three additive contracts:

* immutable Task execution-policy bindings;
* a transactional, single-writer ExecutionClaim reservation;
* exact Supervisor-outcome evidence promotion (defined below).

It does not schedule work, invoke a provider, own Task completion, or replace
the existing lease/retry/recovery ledgers.  RuntimeAssignment still begins in
``supervisor.runtime_assignment`` immediately before a provider invocation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import hashlib
import os
from pathlib import Path
import sqlite3
import uuid

from . import db, durable, fingerprint, governor, recovery, states, tasks


DEFAULT_CLAIM_SECONDS = 60
AUTOMATED = "automated"
MANUAL = "manual"
MODES = frozenset({AUTOMATED, MANUAL})


class ExecutionAuthorityError(RuntimeError):
    """Fail-closed refusal at the canonical execution boundary."""


class ClaimRejected(ExecutionAuthorityError):
    pass


class PolicyRejected(ExecutionAuthorityError):
    pass


class OutcomeRejected(ExecutionAuthorityError):
    pass


# Keep the durable execution store behind this canonical authority boundary.
# Dispatcher/outcome adapters may inspect exact execution provenance, but they
# must not become additional direct governors of ExecutionUnit or
# RuntimeAssignment sidecars.
EXECUTION_UNIT_ACTIVE = durable.ACTIVE
RUNTIME_ASSIGNMENT_ACTIVE = durable.RUNTIME_ACTIVE
RUNTIME_ASSIGNMENT_ENDED = durable.RUNTIME_ENDED


def execution_unit(unit_id: str, *, root: Path) -> dict:
    return durable.load_unit(unit_id, root=root)


def runtime_assignments(*, root: Path, task_id: int | None = None,
                        execution_unit_id: str | None = None,
                        run_id: str | None = None) -> list[dict]:
    values = durable.list_runtime_assignments(root=root)
    if task_id is not None:
        values = [item for item in values
                  if item.get("task_id") == int(task_id)]
    if execution_unit_id is not None:
        values = [item for item in values
                  if item.get("execution_unit_id") == execution_unit_id]
    if run_id is not None:
        values = [item for item in values if item.get("run_id") == run_id]
    return values


def release_execution_unit(unit_id: str, *, root: Path, note: str) -> dict:
    return durable.release(unit_id, root=root, note=note)


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    policy_ref: str
    policy_version: int
    reason: str
    project_id: int | None
    approval_ref: str | None = None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def define_policy(
    conn: sqlite3.Connection, *, policy_ref: str, policy_version: int = 1,
    project_id: int | None = None, automated_allowed: bool,
    approval_subject: str | None = None, source: str,
) -> tuple[str, int]:
    """Insert an immutable policy, or verify an identical existing version."""
    ref = str(policy_ref or "").strip()
    if not ref or len(ref) > 120 or policy_version < 1 or not str(source).strip():
        raise PolicyRejected("invalid execution policy identity")
    if approval_subject is not None:
        approval_subject = str(approval_subject).strip()
        if not approval_subject or project_id is None:
            raise PolicyRejected("approval policy requires an explicit project")
        if len(approval_subject) > 120:
            raise PolicyRejected("approval subject is too long")
    existing = conn.execute(
        "SELECT * FROM execution_policies WHERE policy_ref=? AND policy_version=?",
        (ref, int(policy_version)),
    ).fetchone()
    values = (project_id, int(bool(automated_allowed)), approval_subject, str(source))
    if existing is not None:
        actual = (existing["project_id"], int(existing["automated_allowed"]),
                  existing["approval_subject"], existing["source"])
        if actual != values:
            raise PolicyRejected("immutable execution policy version differs")
        return ref, int(policy_version)
    conn.execute(
        "INSERT INTO execution_policies"
        "(policy_ref,policy_version,project_id,automated_allowed,approval_subject,"
        " source,created_at) VALUES (?,?,?,?,?,?,?)",
        (ref, int(policy_version), project_id, int(bool(automated_allowed)),
         approval_subject, str(source), db.now()),
    )
    conn.commit()
    return ref, int(policy_version)


def bind_policy(
    conn: sqlite3.Connection, task_id: int, *, policy_ref: str,
    policy_version: int = 1, bound_by: str, provenance: str,
) -> None:
    """Bind once; an existing Task is never silently reinterpreted."""
    tasks.resolve_task(conn, task_id)
    policy = conn.execute(
        "SELECT 1 FROM execution_policies WHERE policy_ref=? AND policy_version=?",
        (policy_ref, int(policy_version)),
    ).fetchone()
    if policy is None:
        raise PolicyRejected("execution policy does not exist")
    existing = conn.execute(
        "SELECT * FROM task_execution_policies WHERE task_id=?", (task_id,)
    ).fetchone()
    if existing is not None:
        if (existing["policy_ref"], int(existing["policy_version"])) == (
                policy_ref, int(policy_version)):
            return
        raise PolicyRejected("Task execution policy is immutable; amendment required")
    conn.execute(
        "INSERT INTO task_execution_policies"
        "(task_id,policy_ref,policy_version,bound_at,bound_by,provenance)"
        " VALUES (?,?,?,?,?,?)",
        (task_id, policy_ref, int(policy_version), db.now(),
         str(bound_by)[:120], str(provenance)[:500]),
    )
    conn.commit()


def approval_requirement(conn: sqlite3.Connection, task_id: int) -> dict:
    """Return the exact Company-owned approval identity required by policy."""
    binding = _policy_row(conn, task_id)
    subject, project_id = binding["approval_subject"], binding["project_id"]
    if not subject or project_id is None:
        raise PolicyRejected("Task policy has no approval prerequisite")
    return {"task_id": int(task_id), "project_id": int(project_id),
            "approval_subject": subject,
            "policy_ref": binding["policy_ref"],
            "policy_version": int(binding["policy_version"])}


def record_approval_proof(
    conn: sqlite3.Connection, task_id: int, *, project_id: int,
    approval_subject: str, approval_ref: str, approved_at: str, commit: bool = True,
) -> str:
    """Record an exact approval proven by the sole Company/Harness adapter.

    Harness deliberately never imports or reads Company.  The existing Company
    adapter owns that boundary, validates the Human Authority row, and passes
    only its immutable identity and timestamp here.  This method rechecks that
    the proof names the Task's bound policy requirement.
    """
    binding = _policy_row(conn, task_id)
    if binding["approval_subject"] != str(approval_subject) or \
            binding["project_id"] is None or \
            int(binding["project_id"]) != int(project_id):
        raise PolicyRejected("approval proof does not match Task policy")
    prefix, separator, number = str(approval_ref).partition(":")
    if prefix != "approval" or separator != ":" or not number.isdigit() \
            or not str(approved_at).strip():
        raise PolicyRejected("invalid canonical approval proof")
    existing = conn.execute(
        "SELECT approval_ref FROM execution_policy_approvals WHERE task_id=?",
        (task_id,),
    ).fetchone()
    if existing is not None:
        if existing["approval_ref"] != approval_ref:
            raise PolicyRejected("Task already carries a different approval proof")
        return approval_ref
    conn.execute(
        "INSERT INTO execution_policy_approvals"
        "(task_id,policy_ref,policy_version,approval_ref,approved_at,imported_at)"
        " VALUES (?,?,?,?,?,?)",
        (task_id, binding["policy_ref"], int(binding["policy_version"]),
         approval_ref, str(approved_at), db.now()),
    )
    if commit:
        conn.commit()
    return approval_ref


def _policy_row(conn: sqlite3.Connection, task_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT b.task_id,b.policy_ref,b.policy_version,b.bound_at,b.bound_by,"
        " b.provenance,p.project_id,p.automated_allowed,p.approval_subject,p.source"
        " FROM task_execution_policies b JOIN execution_policies p"
        " ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version"
        " WHERE b.task_id=?", (task_id,),
    ).fetchone()
    if row is None:
        raise PolicyRejected("Task has no explicit execution policy binding")
    return row


def evaluate_policy(
    conn: sqlite3.Connection, task_id: int, *, mode: str,
    project_id: int | None = None,
) -> PolicyDecision:
    if mode not in MODES:
        raise PolicyRejected("unknown execution mode")
    row = _policy_row(conn, task_id)
    from . import verification_contract as verification
    try:
        item = verification.require_current(conn, task_id)
        if item and tasks.validation(tasks.resolve_task(conn, task_id)).get("verification_profile"):
            from .verification_execution import require_profile
            require_profile(conn, verification.control_root(conn), task_id)
        if item and tasks.validation(tasks.resolve_task(conn,task_id)).get("verification_profile_available") is False:
            raise verification.ContractError("sanctioned Project verification profile NOT_AVAILABLE")
        if item and not conn.execute("SELECT 1 FROM events WHERE task_id=? AND source='verification' AND tool='execution.request' AND detail=?", (task_id, item["contract_hash"])).fetchone():
            raise verification.ContractError("verification execution has not been requested")
    except verification.ContractError as exc:
        return PolicyDecision(False, row["policy_ref"], int(row["policy_version"]),
                              str(exc), row["project_id"])
    ref, version = row["policy_ref"], int(row["policy_version"])
    bound_project = row["project_id"]
    if bound_project is not None and project_id != int(bound_project):
        return PolicyDecision(False, ref, version,
                              "explicit Project/policy binding mismatch",
                              int(bound_project))
    if mode == AUTOMATED and not bool(row["automated_allowed"]):
        return PolicyDecision(False, ref, version,
                              "policy forbids automated dispatch", bound_project)
    approval_ref = None
    if row["approval_subject"]:
        proof = conn.execute(
            "SELECT approval_ref FROM execution_policy_approvals"
            " WHERE task_id=? AND policy_ref=? AND policy_version=?",
            (task_id, ref, version),
        ).fetchone()
        if proof is None:
            return PolicyDecision(False, ref, version,
                                  "required Human Approval proof is absent",
                                  bound_project)
        approval_ref = proof["approval_ref"]
    return PolicyDecision(True, ref, version, "policy permits execution",
                          bound_project, approval_ref)


def claim_task(
    conn: sqlite3.Connection, task_id: int, *, owner_id: str,
    mode: str = AUTOMATED, project_id: int | None = None,
    lease_seconds: int = DEFAULT_CLAIM_SECONDS, pid: int | None = None,
    now: datetime | None = None,
) -> dict:
    """Atomically transition READY->RUNNING and insert one ExecutionClaim."""
    if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) \
            or lease_seconds < 1:
        raise ClaimRejected("claim lease must be a positive integer")
    owner = str(owner_id or "").strip()
    if not owner or len(owner) > 120:
        raise ClaimRejected("invalid claim owner")
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    if number != os.getpid():
        raise ClaimRejected("claim owner must be the current governed worker")
    identity = recovery.process_identity(number)
    if not identity:
        raise ClaimRejected("claim owner process identity unavailable")
    moment = now or _now()
    claim_id = "ec_" + uuid.uuid4().hex
    try:
        conn.execute("BEGIN IMMEDIATE")
        task = tasks.resolve_task(conn, task_id)
        goal = db.get_goal(conn, int(task["goal_id"]))
        if task["status"] != states.READY:
            raise ClaimRejected(f"Task is not READY ({task['status']})")
        if goal is None or goal["status"] != "active":
            raise ClaimRejected("Task Goal is not active")
        if tasks.unmet_dependencies(conn, task_id):
            raise ClaimRejected("Task dependencies are not complete")
        decision = evaluate_policy(
            conn, task_id, mode=mode, project_id=project_id)
        if not decision.allowed:
            raise PolicyRejected(decision.reason)
        from . import verification_contract as verification
        if verification.contract(conn, task_id):
            verification.require_current(conn, task_id, verification.control_root(conn))
            verification.reserve_for_claim(conn, task_id, claim_id)
        started = tasks.start_for_claim(conn, task_id, actor="orchestrator")
        conn.execute(
            "INSERT INTO execution_claims"
            "(claim_id,task_id,attempt_number,claimed_at,expires_at,claim_owner_id,"
            " owner_pid,owner_pid_key) VALUES (?,?,?,?,?,?,?,?)",
            (claim_id, task_id, int(started["attempts"]), _iso(moment),
             _iso(moment + timedelta(seconds=lease_seconds)), owner, number, identity),
        )
        conn.commit()
    except (sqlite3.IntegrityError, sqlite3.OperationalError) as exc:
        conn.execute("ROLLBACK")
        raise ClaimRejected("Task already has an active claim") from exc
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return claim(conn, claim_id)


def claim(conn: sqlite3.Connection, claim_id: str) -> dict:
    row = conn.execute(
        "SELECT * FROM execution_claims WHERE claim_id=?", (claim_id,)
    ).fetchone()
    if row is None:
        raise ClaimRejected("ExecutionClaim not found")
    return dict(row)


def active_claim_for_task(conn: sqlite3.Connection, task_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM execution_claims WHERE task_id=? AND released_at IS NULL",
        (task_id,),
    ).fetchone()
    return None if row is None else dict(row)


def materialize_execution_unit(
    conn: sqlite3.Connection, claim_id: str, *, root: Path,
    lease_seconds: int = durable.DEFAULT_LEASE_SECONDS,
) -> dict:
    """Create exactly one existing ExecutionUnit and link it explicitly."""
    token = uuid.uuid4().hex
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(
        "SELECT * FROM execution_claims WHERE claim_id=?", (claim_id,)
    ).fetchone()
    if row is None or row["released_at"] is not None:
        conn.execute("ROLLBACK"); raise ClaimRejected("ExecutionClaim is not active")
    if int(row["owner_pid"]) != os.getpid() or \
            recovery.process_identity(os.getpid()) != row["owner_pid_key"]:
        conn.execute("ROLLBACK"); raise ClaimRejected("ExecutionClaim owner identity mismatch")
    if row["execution_unit_id"]:
        conn.execute("ROLLBACK")
        return durable.load_unit(row["execution_unit_id"], root=root)
    if row["materialization_nonce"]:
        conn.execute("ROLLBACK"); raise ClaimRejected("ExecutionUnit materialization already reserved")
    conn.execute(
        "UPDATE execution_claims SET materialization_nonce=? WHERE claim_id=?",
        (token, claim_id),
    )
    conn.commit()
    try:
        unit = governor.governed_acquire(
            conn, int(row["task_id"]), root=root, pid=os.getpid(),
            owner=row["claim_owner_id"], claim_id=claim_id,
            lease_seconds=lease_seconds)
    except Exception:
        conn.execute(
            "UPDATE execution_claims SET materialization_nonce=NULL WHERE claim_id=?"
            " AND materialization_nonce=? AND execution_unit_id IS NULL",
            (claim_id, token),
        )
        conn.commit()
        raise
    conn.execute("BEGIN IMMEDIATE")
    updated = conn.execute(
        "UPDATE execution_claims SET execution_unit_id=?,materialization_nonce=NULL"
        " WHERE claim_id=? AND materialization_nonce=? AND execution_unit_id IS NULL",
        (unit["id"], claim_id, token),
    ).rowcount
    if updated != 1:
        conn.execute("ROLLBACK")
        raise ClaimRejected("ExecutionUnit linkage lost its claim reservation")
    conn.commit()
    return unit


def release_claim(conn: sqlite3.Connection, claim_id: str, *, reason: str) -> dict:
    row = claim(conn, claim_id)
    if row["released_at"] is not None:
        return row
    conn.execute(
        "UPDATE execution_claims SET released_at=?,release_reason=?"
        " WHERE claim_id=? AND released_at IS NULL",
        (db.now(), str(reason)[:500], claim_id),
    )
    conn.commit()
    from .verification_contract import finish_claim
    finish_claim(conn, claim_id)
    return claim(conn, claim_id)


def recover_pre_invocation_claim(
    conn: sqlite3.Connection, claim_id: str, *, root: Path,
    now: datetime | None = None,
) -> dict:
    """Recover only an expired, dead-owner claim before provider invocation.

    If a linked ExecutionUnit exists, its existing durable reclaim path is the
    only Task-state recovery path.  Claims with provider activity are never
    treated as pre-invocation work.
    """
    row = claim(conn, claim_id)
    moment = now or _now()
    if row["released_at"] is not None:
        return row
    assignments = [item for item in durable.list_runtime_assignments(root=root)
                   if item.get("task_id") == int(row["task_id"])
                   and (not row["execution_unit_id"]
                        or item.get("execution_unit_id") == row["execution_unit_id"])]
    if assignments:
        raise ClaimRejected(
            "Provider RuntimeAssignment exists; pre-invocation recovery forbidden")
    if _parse(row["expires_at"]) > moment:
        raise ClaimRejected("ExecutionClaim lease has not expired")
    current = recovery.process_identity(int(row["owner_pid"]))
    if current is None:
        raise ClaimRejected("claim owner liveness is UNKNOWN")
    if current == row["owner_pid_key"]:
        raise ClaimRejected("claim owner is still alive")
    unit_id = row["execution_unit_id"]
    if not unit_id and row["materialization_nonce"]:
        linked = [u for u in durable.list_units(root=root)
                  if u.get("claim_id") == claim_id]
        if len(linked) > 1:
            raise ClaimRejected("claim is linked to multiple ExecutionUnits")
        if linked:
            unit_id = linked[0]["id"]
            conn.execute(
                "UPDATE execution_claims SET execution_unit_id=?,materialization_nonce=NULL"
                " WHERE claim_id=?", (unit_id, claim_id))
            conn.commit()
    reason = "expired pre-provider claim owner is dead"
    if unit_id:
        unit = durable.load_unit(unit_id, root=root)
        verdict = durable.judge(unit, now=moment)
        if verdict.verdict != durable.DEAD:
            raise ClaimRejected(
                "linked ExecutionUnit is not yet provably dead "
                f"({verdict.verdict}): {verdict.reason}")
        result = durable.reclaim(conn, unit_id, root=root, now=moment, note=reason)
        task = result["task"]
    else:
        task = tasks.resolve_task(conn, int(row["task_id"]))
        if task["status"] != states.RUNNING or \
                int(task["attempts"]) != int(row["attempt_number"]):
            raise ClaimRejected("claim Task no longer matches its reserved attempt")
        tasks.transition(conn, int(row["task_id"]), states.FAILED,
                         "orchestrator", reason)
        task = tasks.transition(
            conn, int(row["task_id"]), states.READY, "orchestrator",
            f"{durable.RECLAIM_NOTE_PREFIX} {reason}",
            attempts=int(row["attempt_number"]) - 1)
    conn.execute(
        "UPDATE execution_claims SET released_at=?,release_reason=?,last_recovery_reason=?"
        " WHERE claim_id=? AND released_at IS NULL",
        (db.now(), "recovered", reason, claim_id),
    )
    conn.commit()
    return {"claim": claim(conn, claim_id), "task": dict(task)}


def recover_interrupted_execution(
    conn: sqlite3.Connection, claim_id: str, *, root: Path,
    now: datetime | None = None,
) -> dict:
    """Fail closed after provider invocation; never make the Task dispatchable.

    A provider child may have survived its parent and external effects may have
    happened.  Therefore dead-owner recovery closes dead assignment records,
    releases the lease, and uses the existing RUNNING->BLOCKED transition.
    It never refunds the attempt or returns the Task to READY.
    """
    row = claim(conn, claim_id)
    moment = now or _now()
    if row["released_at"] is not None:
        return {"claim": row, "task": dict(tasks.resolve_task(
            conn, int(row["task_id"])))}
    if _parse(row["expires_at"]) > moment:
        raise ClaimRejected("ExecutionClaim lease has not expired")
    current = recovery.process_identity(int(row["owner_pid"]))
    if current is None:
        raise ClaimRejected("claim owner liveness is UNKNOWN")
    if current == row["owner_pid_key"]:
        raise ClaimRejected("claim owner is still alive")
    unit_id = row["execution_unit_id"]
    if not unit_id:
        raise ClaimRejected("interrupted execution has no linked ExecutionUnit")
    assignments = [item for item in durable.list_runtime_assignments(root=root)
                   if item.get("execution_unit_id") == unit_id
                   and item.get("task_id") == int(row["task_id"])]
    if not assignments:
        raise ClaimRejected("no Provider RuntimeAssignment; use pre-invocation recovery")
    for item in assignments:
        if item.get("lifecycle") != durable.RUNTIME_ACTIVE:
            continue
        verdict = durable.runtime_assignment_liveness(item)
        if verdict.verdict != durable.DEAD:
            raise ClaimRejected(
                f"runtime assignment is not provably dead ({verdict.verdict})")
    for item in assignments:
        if item.get("lifecycle") == durable.RUNTIME_ACTIVE:
            durable.end_runtime_assignment(
                unit_id, item["assignment_id"], root=root,
                terminal_status="INTERRUPTED", provider_failure=False)
    reason = ("execution owner died after Provider invocation; external effect "
              "status is unknown — automatic re-execution denied")
    unit = durable.load_unit(unit_id, root=root)
    if unit.get("state") == durable.ACTIVE:
        durable.release(unit_id, root=root, note=reason)
    task = tasks.resolve_task(conn, int(row["task_id"]))
    if task["status"] == states.RUNNING:
        task = tasks.block(conn, int(row["task_id"]), reason,
                           actor="orchestrator")
    conn.execute(
        "UPDATE execution_claims SET released_at=?,release_reason=?,"
        " last_recovery_reason=? WHERE claim_id=? AND released_at IS NULL",
        (db.now(), "interrupted-provider-execution", reason, claim_id),
    )
    conn.commit()
    return {"claim": claim(conn, claim_id), "task": dict(task)}


def recover_expired_claim(
    conn: sqlite3.Connection, claim_id: str, *, root: Path,
    now: datetime | None = None,
) -> dict:
    """Select the existing safe recovery path from exact provider provenance."""
    row = claim(conn, claim_id)
    assignments = [
        item for item in durable.list_runtime_assignments(root=root)
        if item.get("task_id") == int(row["task_id"])
        and (not row.get("execution_unit_id")
             or item.get("execution_unit_id") == row["execution_unit_id"])
    ]
    if assignments:
        return recover_interrupted_execution(conn, claim_id, root=root, now=now)
    return recover_pre_invocation_claim(conn, claim_id, root=root, now=now)


def require_source_reuse_integrity(root: Path) -> None:
    """New cross-Task admission never reads an unhealthy live validator."""
    root = Path(root).resolve()
    from . import self_integrity
    # Anchor the installed control-plane code, not a mutable DB root selector.
    # Disposable fixtures have their own roots; live execution uses this
    # module's repository and must always verify its recorded baseline.
    if root == Path(__file__).resolve().parents[1] and not self_integrity.verify(root).ok:
        raise OutcomeRejected("source reuse validator integrity is not current")


def handle_supervisor_failure(
    conn: sqlite3.Connection, *, root: Path, claim_id: str,
    execution_unit_id: str, run_id: str,
    telemetry_path: Path | None = None,
) -> dict:
    """Route a non-PASS Supervisor outcome through existing Harness semantics.

    Only exact ended RuntimeAssignment provider signals receive the provider
    retry budget.  Free-form telemetry never classifies provider failure.
    Human-required and locally unsupported/not-run outcomes block without
    pretending implementation failed.  Other failures consume the existing
    Task attempt budget via FAILED -> retry.  This adapter releases the
    governed unit and claim before making work READY again.
    """
    claim_row = claim(conn, claim_id)
    task_id = int(claim_row["task_id"])
    if claim_row["execution_unit_id"] != execution_unit_id:
        raise OutcomeRejected("wrong ExecutionUnit for failed Supervisor outcome")
    record = {}
    if telemetry_path is not None and Path(telemetry_path).is_file():
        try:
            record = _load_json(Path(telemetry_path), "Supervisor telemetry")
        except OutcomeRejected:
            record = {}
    if record and (record.get("run_id") != run_id
                   or record.get("task_id") != task_id
                   or record.get("claim_id") != claim_id
                   or record.get("execution_unit_id") != execution_unit_id):
        raise OutcomeRejected("failed Supervisor telemetry identity mismatch")
    verdict = str(record.get("final_result") or "invalid-output")
    assignments = [
        item for item in durable.list_runtime_assignments(root=root)
        if item.get("task_id") == task_id
        and item.get("execution_unit_id") == execution_unit_id
        and item.get("run_id") == run_id
    ]
    if any(item.get("lifecycle") == durable.RUNTIME_ACTIVE
           for item in assignments):
        raise OutcomeRejected(
            "Supervisor returned while RuntimeAssignment remained ACTIVE")

    reason = f"Supervisor outcome {run_id}: {verdict}"
    unit = durable.load_unit(execution_unit_id, root=root)
    if unit.get("state") == durable.ACTIVE:
        durable.release(execution_unit_id, root=root, note=reason)
    release_claim(conn, claim_id, reason=reason)

    provider_statuses = {
        str(item.get("terminal_status") or "").upper()
        for item in assignments if item.get("provider_failure")
    }
    if provider_statuses:
        if provider_statuses == {"TIMEOUT"}:
            retry = durable.provider_retry(
                conn, task_id, error=TimeoutError,
                detail="Supervisor RuntimeAssignment TIMEOUT", root=root)
        elif provider_statuses == {"USAGE_LIMIT"}:
            retry = durable.provider_retry(
                conn, task_id, status=429,
                detail="Supervisor RuntimeAssignment USAGE_LIMIT", root=root)
        else:
            raise OutcomeRejected(
                f"ambiguous provider failure statuses: {sorted(provider_statuses)}")
        return {"outcome": retry["outcome"], "reason": retry["reason"],
                "verdict": verdict, "task": dict(retry["task"])}

    current = tasks.resolve_task(conn, task_id)
    if verdict == "needs_human":
        if current["status"] == states.RUNNING:
            current = tasks.block(
                conn, task_id,
                f"Supervisor requires Human Authority ({run_id})",
                actor="orchestrator")
        return {"outcome": "BLOCKED_HUMAN_REQUIRED", "reason": verdict,
                "verdict": verdict, "task": dict(current)}

    terminal_statuses = {
        str(item.get("terminal_status") or "").upper() for item in assignments
    }
    unavailable = terminal_statuses & {"NOT_RUN", "UNSUPPORTED"}
    if unavailable:
        reason = ("Provider invocation unavailable before governed work "
                  f"({','.join(sorted(unavailable))}; run {run_id})")
        if current["status"] == states.RUNNING:
            current = tasks.block(
                conn, task_id, reason, actor="orchestrator")
        return {"outcome": "BLOCKED_PROVIDER_UNAVAILABLE", "reason": reason,
                "verdict": verdict, "task": dict(current)}

    if current["status"] == states.RUNNING:
        current = tasks.transition(
            conn, task_id, states.FAILED, "implementer", reason)
    if current["status"] == states.FAILED:
        current = tasks.retry(conn, task_id)
    return {"outcome": ("RETRY_SCHEDULED"
                        if current["status"] == states.READY else "BLOCKED"),
            "reason": verdict, "verdict": verdict, "task": dict(current)}


def diagnostics(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT c.claim_id,c.task_id,c.attempt_number,c.claimed_at,c.expires_at,"
        " c.claim_owner_id,c.execution_unit_id,c.released_at,c.release_reason,"
        " c.last_recovery_reason,b.policy_ref,b.policy_version"
        " FROM execution_claims c JOIN task_execution_policies b ON b.task_id=c.task_id"
        " ORDER BY c.claimed_at,c.claim_id"
    ).fetchall()
    return [dict(row) for row in rows]


def _load_json(path: Path, label: str) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        raise OutcomeRejected(f"{label} is unreadable") from exc
    if not isinstance(value, dict):
        raise OutcomeRejected(f"{label} is not an object")
    return value


def _artifact(handoff: dict, kind: str) -> dict:
    found = [item for item in handoff.get("artifacts", [])
             if isinstance(item, dict) and item.get("kind") == kind]
    if not found:
        raise OutcomeRejected(f"Supervisor {kind} evidence is missing")
    item = found[-1]
    if not item.get("artifact_id") or not item.get("producer"):
        raise OutcomeRejected(f"Supervisor {kind} provenance is incomplete")
    if not isinstance(item.get("body"), dict):
        raise OutcomeRejected(f"Supervisor {kind} body is invalid")
    return item


def _artifact_assignment(artifact: dict, assignments: list[dict], *,
                         task_id: int, attempt: int, unit_id: str,
                         run_id: str) -> tuple[dict, dict]:
    execution = artifact["body"].get("_execution")
    binding = execution.get("runtime_assignment") if isinstance(execution, dict) else None
    if not isinstance(binding, dict) or not binding.get("assignment_id"):
        raise OutcomeRejected("artifact lacks governed RuntimeAssignment provenance")
    actual = next((item for item in assignments
                   if item.get("assignment_id") == binding["assignment_id"]), None)
    if actual is None or any((
        actual.get("task_id") != task_id,
        actual.get("attempt_number") != attempt,
        actual.get("execution_unit_id") != unit_id,
        actual.get("run_id") != run_id,
        actual.get("agent_manifest_id") != artifact.get("producer"),
        actual.get("lifecycle") != durable.RUNTIME_ENDED,
        actual.get("terminal_status") != "COMPLETED",
        not actual.get("provider_session_ref"),
    )):
        raise OutcomeRejected("artifact RuntimeAssignment does not match canonical execution")
    for key in ("assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref"):
        if binding.get(key) != actual.get(key):
            raise OutcomeRejected(f"artifact RuntimeAssignment {key} binding differs")
    return actual, execution


def promote_supervisor_outcome(
    conn: sqlite3.Connection, *, root: Path, claim_id: str,
    execution_unit_id: str, run_id: str, telemetry_path: Path,
    handoff_path: Path,
) -> dict:
    """Promote exact, fresh Supervisor evidence into existing Harness runs.

    Exit status is deliberately absent from this API.  Promotion requires the
    persisted run record, its hashed handoff, explicit claim/unit/run linkage,
    ended RuntimeAssignments, current fingerprint and semantically compatible
    TestEvidence plus CodeReview.  Completion remains the old Harness Gate.
    """
    existing = conn.execute(
        "SELECT * FROM supervisor_outcome_promotions WHERE task_id="
        "(SELECT task_id FROM execution_claims WHERE claim_id=?)"
        " AND claim_id=? AND execution_unit_id=? AND supervisor_run_id=?",
        (claim_id, claim_id, execution_unit_id, run_id),
    ).fetchone()
    if existing is not None:
        return dict(existing)
    claim_row = claim(conn, claim_id)
    task_id = int(claim_row["task_id"])
    if claim_row["released_at"] is not None:
        raise OutcomeRejected("ExecutionClaim is no longer active")
    if claim_row["execution_unit_id"] != execution_unit_id:
        raise OutcomeRejected("wrong ExecutionUnit for claim")
    unit = durable.load_unit(execution_unit_id, root=root)
    if unit.get("claim_id") != claim_id or int(unit.get("task_id", -1)) != task_id:
        raise OutcomeRejected("ExecutionUnit provenance does not match claim/Task")

    telemetry_path, handoff_path = Path(telemetry_path), Path(handoff_path)
    record = _load_json(telemetry_path, "Supervisor telemetry")
    if str(record.get("run_id") or "") != str(run_id):
        raise OutcomeRejected("wrong Supervisor run")
    if record.get("task_id") != task_id:
        raise OutcomeRejected("wrong Task in Supervisor telemetry")
    if record.get("claim_id") != claim_id or \
            record.get("execution_unit_id") != execution_unit_id:
        raise OutcomeRejected("Supervisor execution linkage mismatch")
    if record.get("final_result") != "complete":
        raise OutcomeRejected("Supervisor result is not complete")
    from .source_root import for_task
    source_path = for_task(conn, root, task_id)
    current_fp = fingerprint.worktree_fingerprint(
        source_path, project_source=source_path != Path(root).resolve())
    if record.get("repository_fingerprint") != current_fp:
        raise OutcomeRejected("Supervisor evidence fingerprint is stale")
    if source_path != Path(root).resolve():
        if record.get("project_source_root") != str(source_path):
            raise OutcomeRejected("Supervisor Project source root mismatch")
    raw_handoff = handoff_path.read_bytes() if handoff_path.is_file() else b""
    if not raw_handoff or hashlib.sha256(raw_handoff).hexdigest() != \
            record.get("handoff_sha256"):
        raise OutcomeRejected("Supervisor handoff integrity check failed")
    handoff = _load_json(handoff_path, "Supervisor handoff")

    assignments = [item for item in durable.list_runtime_assignments(root=root)
                   if item.get("task_id") == task_id
                   and item.get("execution_unit_id") == execution_unit_id
                   and item.get("run_id") == run_id]
    if not assignments:
        raise OutcomeRejected("no actual Provider RuntimeAssignment for outcome")
    if any(item.get("lifecycle") != durable.RUNTIME_ENDED for item in assignments):
        raise OutcomeRejected("Provider RuntimeAssignment is still active")
    if any(item.get("provider_failure") for item in assignments):
        raise OutcomeRejected("provider failure cannot promote PASS")
    forbidden = {"TIMEOUT", "USAGE_LIMIT", "INTERRUPTED", "NOT_RUN", "CANCELLED"}
    # Supervisor may retry a stage after a non-executed Provider attempt.
    # Such an attempt is audit history, not evidence. Reject any non-success
    # assignment that actually produced an artifact in the hashed handoff;
    # _artifact_assignment below separately requires the selected producer
    # and reviewer to be exact COMPLETED RuntimeAssignments.
    artifact_assignment_ids = set()
    for item in handoff.get("artifacts", []):
        body = item.get("body") if isinstance(item, dict) else None
        execution = body.get("_execution") if isinstance(body, dict) else None
        binding = (execution.get("runtime_assignment")
                   if isinstance(execution, dict) else None)
        if isinstance(binding, dict) and isinstance(binding.get("assignment_id"), str):
            artifact_assignment_ids.add(binding["assignment_id"])
    if any(str(item.get("terminal_status") or "").upper() in forbidden
           for item in assignments
           if item.get("assignment_id") in artifact_assignment_ids):
        raise OutcomeRejected("non-success Provider outcome cannot promote PASS")

    task = tasks.resolve_task(conn, task_id)
    validation = tasks.validation(task)
    design_kinds = {("ux.design", "UX_SPEC"): "UXSpec",
                    ("ui.design", "DESIGN_SPEC"): "DesignSpec",
                    ("arch.design", "ArchitectureSpec"): "ArchitectureSpec"}
    expected_kind = str(validation.get("expected_artifact_kind") or "")
    design_kind = design_kinds.get((validation.get("required_capability"),
                                    expected_kind))
    qa_only = (validation.get("required_capability") == "test.run" and
               expected_kind in {"EngineeringResult", "BrowserQAReport"})
    release_only = (validation.get("required_capability") == "release.prepare" and
                    expected_kind == "DELIVERABLE")
    test_artifact = None if design_kind else _artifact(handoff, "TestEvidence")
    producer_artifact = (test_artifact if qa_only else
                         _artifact(handoff, design_kind or
                                   ("ReleaseEvidence" if release_only else "Implementation")))
    review_artifact = _artifact(handoff, "CodeReview")
    reuse = producer_artifact["body"].get("existing_source_provenance")
    if reuse is not None:
        if (design_kind or release_only or not isinstance(reuse, dict)
                or producer_artifact["body"].get("adopt_existing_source") is not True
                or producer_artifact["body"].get("changed_files") not in ([], None)
                or reuse.get("source_fingerprint") != current_fp
                or reuse.get("project_source_root") != str(source_path)):
            raise OutcomeRejected("existing Project source reuse binding is invalid")
        prior = next((item for item in durable.list_runtime_assignments(root=root)
                      if item.get("assignment_id") == reuse.get("assignment_id")), None)
        if reuse.get("kind") == "PROMOTED_PROJECT_SOURCE":
            require_source_reuse_integrity(root)
            from importlib import import_module
            owner = import_module("company.project_source_reuse")
            checked = owner.promoted_source_proof(root, task_id, link_id=reuse.get("artifact_link_id"))
            if (validation.get("required_capability") not in {"backend.implement", "frontend.implement"}
                    or checked is None or checked != reuse):
                raise OutcomeRejected("prior promoted Project source provenance is not current")
        elif (prior is None or prior.get("task_id") != task_id
                or prior.get("role") != "WORKER"
                or prior.get("lifecycle") != durable.RUNTIME_ENDED
                or prior.get("terminal_status") != "COMPLETED"
                or prior.get("provider_failure")
                or prior.get("project_source_root") != str(source_path)
                or prior.get("project_source_start_fingerprint") == current_fp
                or prior.get("project_source_end_fingerprint") != current_fp
                or prior.get("run_id") == run_id
                or int(prior.get("attempt_number") or 0) >= int(task["attempts"])):
            raise OutcomeRejected("prior claimed Producer did not create current source")
    attempt = int(task["attempts"])
    producer, _ = _artifact_assignment(
        producer_artifact, assignments, task_id=task_id, attempt=attempt,
        unit_id=execution_unit_id, run_id=run_id)
    reviewer, review_execution = _artifact_assignment(
        review_artifact, assignments, task_id=task_id, attempt=attempt,
        unit_id=execution_unit_id, run_id=run_id)
    if source_path != Path(root).resolve() and any(
            item.get("project_source_root") != str(source_path) or
            item.get("project_source_end_fingerprint") != current_fp
            for item in (producer, reviewer)):
        raise OutcomeRejected("current Producer/Reviewer Project source mismatch")
    if (producer["assignment_id"] == reviewer["assignment_id"]
            or producer["runtime_instance_id"] == reviewer["runtime_instance_id"]
            or producer["agent_manifest_id"] == reviewer["agent_manifest_id"]
            or producer["provider_session_ref"] == reviewer["provider_session_ref"]):
        raise OutcomeRejected("producer and reviewer are the same execution")
    if reviewer.get("role") not in {"INTERNAL_REVIEWER", "INDEPENDENT_REVIEWER"}:
        raise OutcomeRejected("reviewer RuntimeAssignment has no reviewer role")
    route = review_execution.get("route")
    if not isinstance(route, dict) or route.get("provider") != reviewer["provider"]:
        raise OutcomeRejected("reviewer Provider Policy route is missing or mismatched")
    expected_review_type = ("independent" if reviewer["role"] == "INDEPENDENT_REVIEWER"
                            else "internal")
    if route.get("review_type") != expected_review_type:
        raise OutcomeRejected("reviewer Provider Policy type differs")
    if (tasks.validation(task).get("cross_provider_review_required")
            and (reviewer["provider"] == producer["provider"]
                 or expected_review_type != "independent")):
        raise OutcomeRejected("Task requires cross-provider independent review")
    review_target = review_execution.get("review_target")
    if not isinstance(review_target, dict):
        raise OutcomeRejected("review target fingerprint provenance is missing")
    if (review_target.get("before_fingerprint") != current_fp
            or review_target.get("after_fingerprint") != current_fp):
        raise OutcomeRejected("REVIEW_TARGET_MUTATED_DURING_REVIEW or stale target")
    test_body = test_artifact["body"] if test_artifact is not None else None
    if test_body is not None:
        if test_body.get("passed") is not True:
            raise OutcomeRejected("Supervisor TestEvidence did not pass")
        if str(test_body.get("command") or "").strip() != tasks.test_command(task).strip():
            raise OutcomeRejected("Supervisor test command differs from canonical Task")
        if qa_only or release_only:
            measured_source = test_body.get("supervisor_source_identity") or {}
            if (measured_source.get("source_root") != str(source_path) or
                    measured_source.get("before_fingerprint") != current_fp or
                    measured_source.get("after_fingerprint") != current_fp):
                raise OutcomeRejected("QA TestEvidence is not bound to current Project source")
    review_body = review_artifact["body"]
    if design_kind or release_only:
        exact_bytes = json.dumps(producer_artifact, sort_keys=True,
                                 separators=(",", ":"),
                                 ensure_ascii=False).encode("utf-8")
        if (review_body.get("reviewed_artifact_id") !=
                producer_artifact["artifact_id"] or
                review_body.get("reviewed_artifact_sha256") !=
                hashlib.sha256(exact_bytes).hexdigest()):
            raise OutcomeRejected("Artifact Review does not cover exact artifact bytes")
    if not (review_body.get("checked") or []):
        raise OutcomeRejected("Supervisor CodeReview checked nothing")
    coverage = review_body.get("requirement_coverage")
    if not isinstance(coverage, dict) or not coverage:
        raise OutcomeRejected("Supervisor CodeReview has no requirement coverage")
    accepted = {"ok", "pass", "passed", "covered", "satisfied"}
    def covered(value: object) -> bool:
        verdict = str(value).strip().lower()
        if verdict in accepted:
            return True
        # The reviewer may qualify an explicit PASS with the independent
        # test/build evidence it saw.  This is not a general free-text PASS:
        # both deterministic observations must actually be present and pass.
        return (verdict.startswith("ok (") and verdict.endswith(")")
                and "증거 기준" in verdict
                and test_body is not None and test_body.get("passed") is True
                and (test_body.get("supervisor_build_evidence") or {}).get("passed") is True)
    if any(not covered(value) for value in coverage.values()):
        raise OutcomeRejected("Supervisor CodeReview reports unmet requirements")
    blocking = [item for item in handoff.get("findings", [])
                if isinstance(item, dict)
                and str(item.get("severity") or "").lower() in {"blocker", "major"}]
    if design_kind:
        # The Supervisor handoff retains Review findings from earlier in-run
        # versions as audit history.  They are not current blockers after a
        # later exact-version independent Review passes.  Never discard or
        # silently ignore them: every historical blocker must be traceable to
        # an earlier reviewed version in this same hashed handoff.
        history = [item for item in handoff.get("artifacts", [])
                   if isinstance(item, dict) and item.get("kind") == design_kind]
        reviews = [item for item in handoff.get("artifacts", [])
                   if isinstance(item, dict) and item.get("kind") == "CodeReview"]
        prior_reviews = reviews[:-1]
        identities = {}
        for item in history:
            raw = json.dumps(item, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8")
            identities[item.get("artifact_id")] = hashlib.sha256(raw).hexdigest()
        if any(not isinstance(item, dict) or
               item.get("severity") in {"blocker", "major"}
               for item in (review_body.get("findings") or [])):
            raise OutcomeRejected("current Design Review has blocking findings")
        witnessed = []
        for prior in prior_reviews:
            body = prior.get("body") or {}
            prior_id = body.get("reviewed_artifact_id")
            if (prior_id == producer_artifact["artifact_id"] or
                    identities.get(prior_id) != body.get("reviewed_artifact_sha256")):
                raise OutcomeRejected("prior Design Review target is not exact")
            witnessed.extend(item for item in body.get("findings", [])
                             if isinstance(item, dict))
        if any(not any(item.get("summary") == finding.get("summary") and
                       item.get("severity") == finding.get("severity")
                       for item in witnessed) for finding in blocking):
            raise OutcomeRejected("Design Finding lacks earlier Review provenance")
    elif blocking:
        # A team run retains a prior CodeReview FAIL after in-run rework.
        # Accept history only when every old blocker is witnessed by a prior
        # source-bound Review and the corrected Implementation was reviewed
        # independently at the current exact source fingerprint above.
        artifacts = [item for item in handoff.get("artifacts", [])
                     if isinstance(item, dict)]
        implementations = [item for item in artifacts
                           if item.get("kind") == "Implementation"]
        reviews = [item for item in artifacts
                   if item.get("kind") == "CodeReview"]
        test_history = [item for item in artifacts
                        if item.get("kind") == "TestEvidence"]
        if len(implementations) < 2 or not reviews or any(
                isinstance(item, dict) and
                str(item.get("severity") or "").lower() in {"blocker", "major"}
                for item in (review_body.get("findings") or [])):
            raise OutcomeRejected("Supervisor handoff contains blocking review findings")
        witnessed = []
        for prior in reviews[:-1]:
            body = prior.get("body") or {}
            target = (body.get("_execution") or {}).get("review_target") or {}
            prior_fp = target.get("before_fingerprint")
            if (not isinstance(prior_fp, str) or not prior_fp
                    or prior_fp != target.get("after_fingerprint")):
                raise OutcomeRejected("prior implementation Review target is not exact")
            if prior_fp == current_fp:
                # Report-only rework can leave the customer source unchanged.
                # Reuse facts from the immutable, hashed handoff, not a caller
                # assertion that the old Review also approved the new report.
                targets = [item for item in implementations
                           if item.get("artifact_id") in (prior.get("stands_on") or [])]
                all_ids = [item.get("artifact_id") for item in artifacts]
                if (len(targets) != 1 or len(set(all_ids)) != len(all_ids)
                        or producer_artifact.get("artifact_id") not in
                        (review_artifact.get("stands_on") or [])):
                    raise OutcomeRejected("same-source Review lacks exact Artifact lineage")
                old = targets[0]
                if (not isinstance(old.get("version"), int)
                        or not isinstance(producer_artifact.get("version"), int)
                        or old["version"] >= producer_artifact["version"]
                        or not (artifacts.index(old) < artifacts.index(prior)
                                < artifacts.index(producer_artifact)
                                < artifacts.index(review_artifact))
                        or {k: v for k, v in old["body"].items() if k != "_execution"}
                        == {k: v for k, v in producer_artifact["body"].items()
                            if k != "_execution"}):
                    raise OutcomeRejected("same-source Review has no corrected Artifact version")
                old_producer, _ = _artifact_assignment(
                    old, assignments, task_id=task_id, attempt=attempt,
                    unit_id=execution_unit_id, run_id=run_id)
                old_reviewer, old_execution = _artifact_assignment(
                    prior, assignments, task_id=task_id, attempt=attempt,
                    unit_id=execution_unit_id, run_id=run_id)
                old_route = old_execution.get("route") or {}
                if (old_reviewer.get("role") not in
                        {"INTERNAL_REVIEWER", "INDEPENDENT_REVIEWER"}
                        or old_route.get("provider") != old_reviewer.get("provider")
                        or old_route.get("review_type") != (
                            "independent" if old_reviewer["role"] == "INDEPENDENT_REVIEWER"
                            else "internal")
                        or (tasks.validation(task).get("cross_provider_review_required")
                            and (old_reviewer.get("provider") == old_producer.get("provider")
                                 or old_reviewer.get("role") != "INDEPENDENT_REVIEWER"))
                        or any(old_producer.get(key) == old_reviewer.get(key)
                               for key in ("assignment_id", "runtime_instance_id",
                                           "agent_manifest_id", "provider_session_ref"))
                        or (source_path != Path(root).resolve() and any(
                            item.get("project_source_root") != str(source_path)
                            or item.get("project_source_end_fingerprint") != current_fp
                            for item in (old_producer, old_reviewer)))):
                    raise OutcomeRejected("same-source prior Review is not independently governed")
            witnessed.extend(item for item in body.get("findings", [])
                             if isinstance(item, dict))
        def witnessed_test_rework(finding: dict) -> bool:
            # TestEvidence findings are emitted by the pipeline into handoff
            # history, not copied into the TestEvidence artifact body.  Their
            # provenance is its exact in-run stage ordering: a tested old
            # implementation, corrected implementation, freshly tested result,
            # and current independent Review covering the same criterion.
            if (finding.get("detail") !=
                    "test-engineer 가 TestEvidence 를 만들며 지적했다"
                    or len(test_history) < 2
                    or finding.get("against") != "Implementation"
                    or not finding.get("requirement_id")
                    or not covered(coverage.get(finding["requirement_id"]))):
                return False
            attestations = review_body.get("resolved_prior_findings") or []
            if not (isinstance(attestations, list) and any(
                    isinstance(item, dict) and
                    item.get("summary") == finding.get("summary") and
                    isinstance(item.get("evidence"), str) and
                    item["evidence"].strip()
                    for item in attestations)):
                return False
            old_test = test_history[0]
            new_test = test_history[-1]
            old_impl = implementations[0]
            new_impl = implementations[-1]
            try:
                ordered = (artifacts.index(old_impl) < artifacts.index(old_test)
                           < artifacts.index(new_impl)
                           < artifacts.index(new_test)
                           < artifacts.index(reviews[-1]))
            except ValueError:
                return False
            return (ordered and new_test.get("body", {}).get("passed") is True
                    and (new_test.get("body", {}).get(
                        "supervisor_build_evidence") or {}).get("passed") is True)

        def witnessed_measured_test_failure(finding: dict) -> bool:
            # A deterministic test failure is not an AI Review finding. Match
            # the pipeline's exact measured FAIL in the immutable handoff;
            # never accept a free-form assertion that a failure was repaired.
            if (finding.get("severity") != "blocker"
                    or finding.get("against") != "Implementation"
                    or finding.get("detail") !=
                    "test-engineer 가 돌린 결과와 Supervisor 가 직접 돌린 결과가 "
                    "모두 실패다. 구현으로 돌려보낸다."):
                return False
            prefix = "SUPERVISOR_MEASURED_FAIL: canonical test command exit=nonzero; "
            suffix = (". Provider sandbox could not execute this command; its separate "
                      "sandbox_report is not a customer product test result.")
            for old_test in test_history[:-1]:
                body = old_test.get("body") or {}
                output = body.get("output")
                identity = body.get("supervisor_source_identity") or {}
                if (body.get("passed") is not False
                        or body.get("command") != test_body.get("command")
                        or not isinstance(output, str)
                        or not output.startswith(prefix) or not output.endswith(suffix)
                        or finding.get("summary") != "시험이 실패한다: " +
                        output[len(prefix):-len(suffix)]
                        or identity.get("source_root") != str(source_path)
                        or not identity.get("before_fingerprint")
                        or identity.get("before_fingerprint") != identity.get("after_fingerprint")
                        or identity.get("after_fingerprint") == current_fp):
                    continue
                tester, _ = _artifact_assignment(
                    old_test, assignments, task_id=task_id, attempt=attempt,
                    unit_id=execution_unit_id, run_id=run_id)
                if (tester.get("agent_manifest_id") != "test-engineer"
                        or tester.get("role") != "ROOT"
                        or (source_path != Path(root).resolve() and (
                            tester.get("project_source_root") != str(source_path)
                            or tester.get("project_source_end_fingerprint") !=
                            identity["after_fingerprint"]))):
                    continue
                try:
                    precedes = (datetime.fromisoformat(tester["ended_at"]) <=
                                datetime.fromisoformat(producer["started_at"]))
                except (KeyError, TypeError, ValueError):
                    precedes = False
                if not precedes:
                    continue
                earlier = [item for item in implementations
                           if artifacts.index(item) < artifacts.index(old_test)]
                if not earlier:
                    continue
                old_impl = earlier[-1]
                old_producer, _ = _artifact_assignment(
                    old_impl, assignments, task_id=task_id, attempt=attempt,
                    unit_id=execution_unit_id, run_id=run_id)
                try:
                    old_precedes = (datetime.fromisoformat(old_producer["ended_at"]) <=
                                    datetime.fromisoformat(tester["started_at"]))
                except (KeyError, TypeError, ValueError):
                    old_precedes = False
                if (not old_precedes or (source_path != Path(root).resolve() and (
                        old_producer.get("project_source_root") != str(source_path)
                        or old_producer.get("project_source_end_fingerprint") !=
                        identity["after_fingerprint"]))):
                    continue
                if (isinstance(old_impl.get("version"), int)
                        and isinstance(producer_artifact.get("version"), int)
                        and old_impl["version"] < producer_artifact["version"]
                        and artifacts.index(old_test) < artifacts.index(producer_artifact)
                        < artifacts.index(test_artifact) < artifacts.index(review_artifact)
                        and test_body.get("passed") is True
                        and (test_body.get("supervisor_build_evidence") or {}).get("passed") is True):
                    return True
            return False

        if any(not (any(item.get("summary") == finding.get("summary") and
                        item.get("severity") == finding.get("severity")
                        for item in witnessed) or
                    witnessed_test_rework(finding) or
                    witnessed_measured_test_failure(finding)) for finding in blocking):
            raise OutcomeRejected("historical implementation Finding lacks Review provenance")

    marker = f"supervisor:{run_id}"
    test_summary = (f"promoted {marker} TestEvidence:{test_artifact['artifact_id']}"
                    if test_artifact is not None else None)
    review_summary = f"promoted {marker} CodeReview:{review_artifact['artifact_id']}"
    if design_kind:
        review_summary += (" DesignArtifactSHA256:"
                           + review_body["reviewed_artifact_sha256"])
    # Freeze an optional promotion output manifest in the already-canonical
    # governed Review run.  A later candidate cannot claim arbitrary handoff
    # bytes merely by supplying this Task's id: the content digest was
    # persisted when the actual Producer outcome was accepted.
    candidate_entries = producer_artifact["body"].get("candidate_entries")
    if candidate_entries is not None:
        if (not isinstance(candidate_entries, list) or not candidate_entries
                or any(not isinstance(entry, dict)
                       or set(entry) != {"path", "action", "sha256"}
                       or not isinstance(entry["path"], str)
                       or entry["action"] not in {"write", "delete"}
                       or (entry["action"] == "write" and
                           (not isinstance(entry["sha256"], str)
                            or len(entry["sha256"]) != 64))
                       or (entry["action"] == "delete" and entry["sha256"] is not None)
                       for entry in candidate_entries)):
            raise OutcomeRejected("Producer candidate entries are invalid")
        output_hash = hashlib.sha256(json.dumps(
            candidate_entries, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")).hexdigest()
        review_summary += f" CandidateEntriesSHA256:{output_hash}"
    task = tasks.resolve_task(conn, task_id)
    if task["status"] == states.RUNNING:
        tasks.transition(conn, task_id, states.VERIFYING, "implementer",
                         f"Supervisor outcome {run_id} ready for evidence promotion")
        task = tasks.resolve_task(conn, task_id)
    if task["status"] not in (states.VERIFYING, states.REVIEWING):
        raise OutcomeRejected(f"Task state cannot accept outcome ({task['status']})")
    test_run_id = None
    if test_body is not None:
        test_run = conn.execute(
            "SELECT * FROM runs WHERE task_id=? AND kind='test' AND summary=?"
            " ORDER BY id DESC LIMIT 1", (task_id, test_summary),
        ).fetchone()
        if test_run is None:
            if task["status"] != states.VERIFYING:
                raise OutcomeRejected("Task passed VERIFYING without this test evidence")
            test_run_id = tasks.record_run(
                conn, task_id, "test", "pass", source_path,
                str(test_body["command"]), test_summary)
        else:
            test_run_id = int(test_run["id"])
    if tasks.resolve_task(conn, task_id)["status"] == states.VERIFYING:
        tasks.transition(conn, task_id, states.REVIEWING, "implementer",
                         f"promoted Supervisor evidence {run_id}")
    review_run = conn.execute(
        "SELECT * FROM runs WHERE task_id=? AND kind='review' AND summary=?"
        " ORDER BY id DESC LIMIT 1", (task_id, review_summary),
    ).fetchone()
    review_run_id = (tasks.record_run(
        conn, task_id, "review", "pass", source_path, None, review_summary)
        if review_run is None else int(review_run["id"]))

    provenance = conn.execute(
        "SELECT * FROM review_provenance WHERE review_run_id=?",
        (review_run_id,),
    ).fetchone()
    values = (task_id, attempt, "INDEPENDENT_AI_REVIEW", execution_unit_id,
              run_id, producer["assignment_id"], reviewer["assignment_id"],
              producer["agent_manifest_id"], reviewer["agent_manifest_id"],
              producer["provider"], reviewer["provider"],
              producer["provider_session_ref"], reviewer["provider_session_ref"],
              current_fp, review_target["before_fingerprint"],
              review_target["after_fingerprint"],
              "cross-provider-v1" if expected_review_type == "independent"
              else "codex-first-v1")
    if provenance is None:
        conn.execute(
            "INSERT INTO review_provenance"
            "(review_run_id,task_id,attempt_number,review_type,execution_unit_id,"
            " supervisor_run_id,producer_assignment_id,reviewer_assignment_id,"
            " producer_agent_id,reviewer_agent_id,producer_provider,reviewer_provider,"
            " producer_session_ref,reviewer_session_ref,target_fingerprint,"
            " before_fingerprint,after_fingerprint,review_policy,created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (review_run_id, *values, db.now()),
        )
    elif tuple(provenance[key] for key in (
            "task_id", "attempt_number", "review_type", "execution_unit_id",
            "supervisor_run_id", "producer_assignment_id", "reviewer_assignment_id",
            "producer_agent_id", "reviewer_agent_id", "producer_provider",
            "reviewer_provider", "producer_session_ref", "reviewer_session_ref",
            "target_fingerprint", "before_fingerprint", "after_fingerprint",
            "review_policy")) != values:
        raise OutcomeRejected("existing review provenance differs from this outcome")

    promotion_id = "sop_" + uuid.uuid4().hex
    try:
        conn.execute(
            "INSERT INTO supervisor_outcome_promotions"
            "(promotion_id,task_id,claim_id,execution_unit_id,supervisor_run_id,"
            " fingerprint,test_run_id,review_run_id,promoted_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (promotion_id, task_id, claim_id, execution_unit_id, run_id,
             current_fp, test_run_id, review_run_id, db.now()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        existing = conn.execute(
            "SELECT * FROM supervisor_outcome_promotions WHERE task_id=?"
            " AND claim_id=? AND execution_unit_id=? AND supervisor_run_id=?",
            (task_id, claim_id, execution_unit_id, run_id),
        ).fetchone()
        if existing is None:
            raise
        return dict(existing)
    # Execution work ends here; the existing Harness completion gate remains.
    if durable.load_unit(execution_unit_id, root=root).get("state") == durable.ACTIVE:
        durable.release(execution_unit_id, root=root,
                        note=f"Supervisor outcome {run_id} promoted")
    release_claim(conn, claim_id, reason=f"Supervisor outcome {run_id} promoted")
    return dict(conn.execute(
        "SELECT * FROM supervisor_outcome_promotions WHERE promotion_id=?",
        (promotion_id,),
    ).fetchone())
