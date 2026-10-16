"""Narrow adapters to existing canonical mutation services.

No lifecycle table or transition is defined here.  Each adapter invokes the
existing owning subsystem after authentication, scope, concurrency and
idempotency checks have succeeded.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from harness import db as harness_db
from harness import execution_authority
from harness import tasks
from harness import trust_root_adoption
from company import approvals, db as company_db, gates, lifecycle
from company import clarifications

from .command_plane import request_digest
from .operator_auth import OperatorAuthStore, OperatorSession
from .read_only import connect_read_only
from .work_request import structure_request


class CommandRejected(RuntimeError):
    pass


class TrustRootAdoptionAdapter:
    """Approve one exact already-reviewed candidate; never record baseline."""

    command_name = trust_root_adoption.COMMAND
    target_type = "trust_root_candidate"
    required_scope = trust_root_adoption.SCOPE

    def __init__(self, root: Path | str, *, company_session_id: str) -> None:
        self.root = Path(root).resolve()
        self.company_session_id = company_session_id

    def context(self, candidate_id: str) -> dict:
        try:
            candidate = trust_root_adoption.load_candidate(self.root, candidate_id)
            trust_root_adoption.require_current(self.root, candidate)
            if candidate["manifest"]["company_session_id"] != self.company_session_id:
                raise trust_root_adoption.AdoptionRejected("Company Session differs")
            review = trust_root_adoption.require_governed_review(self.root, candidate)
        except trust_root_adoption.AdoptionRejected as exc:
            raise CommandRejected(str(exc)) from exc
        return {
            "command": self.command_name,
            "candidate_id": candidate_id,
            "manifest_hash": candidate["manifest_hash"],
            "expected_revision": candidate["manifest_hash"],
            "source": candidate["manifest"]["source"],
            "targets": candidate["manifest"]["targets"],
            "security_repair": candidate["manifest"]["security_repair"],
            "focused_test_evidence": candidate["manifest"]["focused_test_evidence"],
            "review": review,
            "worker_isolation": "DEFERRED HARDENING",
            "baseline_advancement": "PENDING_AUTHENTICATED_APPROVAL",
        }

    def execute(self, *, candidate_id: str, expected_revision: str,
                principal_id: str) -> dict:
        context = self.context(candidate_id)
        if expected_revision != context["manifest_hash"]:
            raise CommandRejected("candidate revision changed")
        return {"ok": True, "command": self.command_name,
                "candidate_id": candidate_id,
                "manifest_hash": context["manifest_hash"],
                "source": context["source"], "review": context["review"],
                "targets": context["targets"],
                "principal_id": principal_id,
                "baseline_advancement": "PENDING"}


# Web intake is an execution entry point, not a reason to run the repository's
# milestone T4 suite as Supervisor's pre-execution smoke.  The focused command
# proves the intake/claim/dispatcher/outcome boundary quickly.  The canonical
# completion gate retains the full regression command, so this split improves
# liveness without weakening completion evidence.
WEB_WORK_TEST_COMMAND = (
    "python -m unittest "
    "tests.test_web_operator_auth "
    "tests.test_execution_authority "
    "tests.test_dispatcher "
    "tests.test_supervisor -q"
)
WEB_WORK_VALIDATION_PROFILE = "ai-company-web-work-v1"
WEB_READ_ONLY_PROFILE = "ai-company-web-read-only-report-v1"


def _execution_mode_for_instruction(instruction: str) -> str:
    """Conservatively bind an explicit immutable mode at intake.

    Only an unambiguous no-change request enters the report contract.  Any
    positive mutation verb wins and keeps the normal implementation contract.
    This is deterministic provenance, not an LLM scheduler decision.
    """
    text = " ".join(str(instruction or "").lower().split())
    mutation = (
        "수정", "변경해", "바꿔", "고쳐", "구현", "추가", "삭제", "제거",
        "만들어", "개선", "fix", "change", "modify", "implement", "add",
        "remove", "delete",
    )
    explicit_no_change = (
        "변경 없이", "수정 없이", "변경하지 말", "수정하지 말", "읽기 전용",
        "조회만", "요약만",
        "without changes", "read-only", "read only", "do not change",
    )
    no_change = [word for word in explicit_no_change if word in text]
    mutation_text = text
    for phrase in no_change:
        mutation_text = mutation_text.replace(phrase, "")
    if no_change and not any(word in mutation_text for word in mutation):
        return tasks.EXECUTION_MODE_READ_ONLY_REPORT
    if any(word in text for word in mutation):
        return tasks.EXECUTION_MODE_IMPLEMENTATION
    return tasks.EXECUTION_MODE_IMPLEMENTATION


def _goal_revision(goal, task_id, transition_id) -> str:
    value = {
        "goal_id": int(goal["id"]), "status": goal["status"],
        "updated_at": goal["updated_at"], "latest_task_id": task_id,
        "latest_transition_id": transition_id,
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


class TaskCreateAdapter:
    """Create a canonical Harness Task through the existing planning service.

    The submitted instruction is stored verbatim as ``tasks.objective``.  This
    adapter owns no lifecycle state and never starts a Provider runtime.
    """

    command_name = "harness.task.create"
    required_scope = "harness.task.create"
    target_type = "goal"
    MAX_INSTRUCTION_CHARS = 3000

    def __init__(self, root: Path | str, *, goal_id: int | None,
                 project_id: int | None = None,
                 company_session_id: str | None = None) -> None:
        self.root = Path(root)
        self.goal_id = goal_id
        self.project_id = project_id
        self.company_session_id = company_session_id
        self.database = self.root / "_workspace" / "harness.db"

    def _read(self, conn):
        if self.goal_id is None:
            raise CommandRejected("Web work intake requires an explicitly configured Goal")
        goal = conn.execute(
            "SELECT id,status,updated_at FROM goals WHERE id=?", (self.goal_id,)
        ).fetchone()
        if goal is None:
            raise CommandRejected("configured canonical Goal not found")
        task_id = conn.execute(
            "SELECT MAX(id) value FROM tasks WHERE goal_id=?", (self.goal_id,)
        ).fetchone()["value"]
        transition_id = conn.execute(
            "SELECT MAX(tr.id) value FROM transitions tr "
            "JOIN tasks t ON t.id=tr.task_id WHERE t.goal_id=?", (self.goal_id,)
        ).fetchone()["value"]
        return goal, task_id, transition_id

    def context(self) -> dict:
        with connect_read_only(self.database, "harness") as conn:
            goal, task_id, transition_id = self._read(conn)
            return {
                "command": self.command_name,
                "goal_id": int(goal["id"]),
                "goal_status": goal["status"],
                "expected_revision": _goal_revision(goal, task_id, transition_id),
                "allowed": goal["status"] == "active",
                "instruction_limit": self.MAX_INSTRUCTION_CHARS,
            }

    def execute(self, *, instruction: str, expected_revision: str,
                canonical_actor: str, acceptance_criteria: object = None) -> dict:
        if not isinstance(instruction, str):
            raise CommandRejected("instruction must be text")
        original = instruction
        if not original.strip() or len(original) > self.MAX_INSTRUCTION_CHARS:
            raise CommandRejected("instruction is empty or too long")
        criteria, structure = structure_request(
            original, acceptance_criteria=acceptance_criteria)
        conn = harness_db.connect(self.root)
        try:
            goal, task_id, transition_id = self._read(conn)
            if _goal_revision(goal, task_id, transition_id) != expected_revision:
                raise CommandRejected("canonical Goal revision changed")
            if goal["status"] != "active":
                raise CommandRejected("canonical Goal is not active")
            policy_ref = (f"web-project-{self.project_id}-automated-v1"
                          if self.project_id is not None else
                          f"web-goal-{self.goal_id}-automated-v1")
            policy = execution_authority.define_policy(
                conn, policy_ref=policy_ref, policy_version=1,
                project_id=self.project_id, automated_allowed=True,
                source=("authenticated Web work intake; explicit Goal/Project "
                        "scope bound at Task creation"))
            execution_mode = _execution_mode_for_instruction(original)
            created = tasks.create_task(
                conn, goal_id=int(goal["id"]), objective=original,
                acceptance_criteria=criteria,
                validation={
                    "work_request": structure,
                    "profile_ref": (WEB_READ_ONLY_PROFILE
                                    if execution_mode == tasks.EXECUTION_MODE_READ_ONLY_REPORT
                                    else WEB_WORK_VALIDATION_PROFILE),
                    "execution_mode": execution_mode,
                    "company_session_id": self.company_session_id,
                    "project_id": self.project_id,
                    "goal_id": self.goal_id,
                    "test_command": WEB_WORK_TEST_COMMAND,
                    "regression_command": harness_db.DEFAULT_REGRESSION_COMMAND,
                    "checks": [
                        "work-intake",
                        "execution-authority",
                        "dispatcher",
                        "supervisor",
                    ],
                },
                execution_policy=policy,
                policy_bound_by=canonical_actor,
                policy_provenance="authenticated harness.task.create receipt",
            )
            tasks.refresh_ready(conn, int(goal["id"]))
            row = conn.execute(
                "SELECT status,created_at FROM tasks WHERE id=?", (created,)
            ).fetchone()
            return {
                "ok": True, "command": self.command_name,
                "task_id": int(created), "goal_id": int(goal["id"]),
                "canonical_state": row["status"],
                "created_at": row["created_at"],
                "submitted_by": canonical_actor,
                "acceptance_source": structure["acceptance_source"],
            }
        finally:
            conn.close()


def _task_revision(row, transition_id) -> str:
    value = {
        "task_id": int(row["id"]), "goal_id": int(row["goal_id"]),
        "status": row["status"], "attempts": int(row["attempts"]),
        "max_attempts": int(row["max_attempts"]),
        "blocked_reason": row["blocked_reason"], "updated_at": row["updated_at"],
        "transition_id": transition_id,
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


class TaskUnblockAdapter:
    """Invoke the existing Harness human-only unblock service."""

    command_name = "harness.task.unblock"
    required_scope = "harness.task.unblock"
    target_type = "task"

    def __init__(self, root: Path | str, *, goal_id: int | None) -> None:
        self.root = Path(root)
        self.goal_id = goal_id
        self.database = self.root / "_workspace" / "harness.db"

    @staticmethod
    def _read(conn, task_id: int):
        row = conn.execute(
            "SELECT id,goal_id,status,attempts,max_attempts,blocked_reason,updated_at "
            "FROM tasks WHERE id=?", (task_id,)).fetchone()
        if row is None:
            raise CommandRejected("canonical Task not found")
        transition = conn.execute(
            "SELECT MAX(id) value FROM transitions WHERE task_id=?", (task_id,)).fetchone()
        return row, transition["value"]

    def context(self, task_id: int) -> dict:
        with connect_read_only(self.database, "harness") as conn:
            row, transition_id = self._read(conn, task_id)
            if self.goal_id is not None and int(row["goal_id"]) != self.goal_id:
                raise CommandRejected("Task is outside configured Goal scope")
            return {"task_id": int(row["id"]), "canonical_state": row["status"],
                    "expected_revision": _task_revision(row, transition_id),
                    "command": self.command_name,
                    "allowed": row["status"] == "BLOCKED"}

    def execute(self, *, task_id: int, expected_revision: str,
                canonical_actor: str, note: str | None) -> dict:
        conn = harness_db.connect(self.root)
        try:
            conn.execute("BEGIN IMMEDIATE")
            row, transition_id = self._read(conn, task_id)
            if self.goal_id is not None and int(row["goal_id"]) != self.goal_id:
                raise CommandRejected("Task is outside configured Goal scope")
            if _task_revision(row, transition_id) != expected_revision:
                raise CommandRejected("canonical Task revision changed")
            if row["status"] != "BLOCKED":
                raise CommandRejected("canonical Task is not BLOCKED")
            clean_note = str(note or "").strip()
            if len(clean_note) > 1000:
                raise CommandRejected("note is too long")
            audit_note = f"{canonical_actor}: {clean_note or 'human operator unblock'}"
            updated = tasks.unblock(conn, task_id, audit_note)
            return {"ok": True, "command": self.command_name,
                    "task_id": int(updated["id"]),
                    "canonical_state": updated["status"]}
        finally:
            conn.close()


def _project_revision(project, gate_id, approval_id) -> str:
    value = {"project_id": int(project["id"]), "state": project["state"],
             "updated_at": project["updated_at"], "gate_result_id": gate_id,
             "approval_id": approval_id}
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


class CompanyApprovalAdapter:
    """Record a pending canonical Gate approval through company.lifecycle."""

    command_name = "company.project.approval"
    target_type = "project"
    approve_scope = "company.project.approve"
    reject_scope = "company.project.reject"

    def __init__(self, root: Path | str, *, project_id: int | None) -> None:
        self.root = Path(root)
        self.project_id = project_id
        self.database = self.root / "_workspace" / "company.db"

    @staticmethod
    def _read(conn, project_id: int):
        project = conn.execute(
            "SELECT id,name,state,updated_at FROM projects WHERE id=?",
            (project_id,)).fetchone()
        if project is None:
            raise CommandRejected("canonical Project not found")
        gate_id = conn.execute(
            "SELECT MAX(id) value FROM gate_results WHERE project_id=?",
            (project_id,)).fetchone()["value"]
        approval_id = conn.execute(
            "SELECT MAX(id) value FROM approvals WHERE project_id=?",
            (project_id,)).fetchone()["value"]
        return project, gate_id, approval_id

    @staticmethod
    def _pending(conn, project_id: int, state: str) -> list[dict]:
        rows = conn.execute("""
            SELECT id,from_state,to_state,reasons,created_at
            FROM gate_results WHERE project_id=? AND ok=0
            ORDER BY id DESC
        """, (project_id,)).fetchall()
        seen = set(); pending = []
        for row in rows:
            edge = (row["from_state"], row["to_state"])
            if edge in seen:
                continue
            seen.add(edge)
            subject = gates.approval_subject(*edge)
            if subject is None or row["from_state"] != state:
                continue
            if approvals.is_approved(conn, project_id, subject):
                continue
            try:
                reasons = json.loads(row["reasons"] or "[]")
            except (TypeError, ValueError):
                reasons = []
            pending.append({"gate_result_id": int(row["id"]),
                            "from_state": row["from_state"],
                            "to_state": row["to_state"], "subject": subject,
                            "reasons": [str(value)[:500] for value in reasons[:10]],
                            "created_at": row["created_at"]})
        return sorted(pending, key=lambda item: (item["subject"], item["gate_result_id"]))

    def context(self, project_id: int) -> dict:
        with connect_read_only(self.database, "company") as conn:
            project, gate_id, approval_id = self._read(conn, project_id)
            if self.project_id is None or int(project["id"]) != self.project_id:
                raise CommandRejected("Project is outside configured scope")
            return {"project_id": int(project["id"]), "project_state": project["state"],
                    "expected_revision": _project_revision(project, gate_id, approval_id),
                    "pending_items": self._pending(conn, project_id, project["state"]),
                    "decisions": list(approvals.DECISIONS),
                    "command": self.command_name}

    def execute(self, *, project_id: int, subject: str, decision: str,
                expected_revision: str, canonical_actor: str,
                note: str | None) -> dict:
        conn = company_db.connect(self.root)
        try:
            conn.execute("BEGIN IMMEDIATE")
            project, gate_id, approval_id = self._read(conn, project_id)
            if self.project_id is None or int(project["id"]) != self.project_id:
                raise CommandRejected("Project is outside configured scope")
            if _project_revision(project, gate_id, approval_id) != expected_revision:
                raise CommandRejected("canonical Project/Gate revision changed")
            pending = self._pending(conn, project_id, project["state"])
            if subject not in {item["subject"] for item in pending}:
                raise CommandRejected("no persisted pending Gate requires this approval")
            if decision not in approvals.DECISIONS:
                raise CommandRejected("unsupported canonical approval decision")
            clean_note = str(note or "").strip()
            if len(clean_note) > 1000:
                raise CommandRejected("note is too long")
            approval_id = lifecycle.approve(
                conn, project_id, subject, canonical_actor, decision,
                clean_note or None)
            return {"ok": True, "command": self.command_name,
                    "project_id": project_id, "approval_id": approval_id,
                    "subject": subject, "decision": decision}
        finally:
            conn.close()


class ProjectClarificationAdapter:
    """Authenticated human answer to one exact ProductSpec question version."""

    command_name = "project.clarification.answer"
    target_type = "project_clarification"
    required_scope = "project.clarification.answer"

    def __init__(self, root: Path | str, *, project_id: int | None) -> None:
        self.root = Path(root)
        self.project_id = project_id
        self.database = self.root / "_workspace" / "company.db"

    @staticmethod
    def target_id(project_id: int, clarification_id: str) -> int:
        return int(hashlib.sha256(
            f"{project_id}:{clarification_id}".encode()).hexdigest()[:15], 16)

    @staticmethod
    def _revision(project_id: int, plan_id: str, clarification_id: str,
                  digest: str) -> str:
        value = {"project_id": project_id, "plan_id": plan_id,
                 "clarification_id": clarification_id, "question_sha256": digest}
        return hashlib.sha256(json.dumps(value, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()

    def _context(self, conn, project_id: int, clarification_id: str) -> dict:
        if self.project_id is None or project_id != self.project_id:
            raise CommandRejected("Project is outside configured scope")
        try:
            plan, question = clarifications.current_question(
                conn, project_id, clarification_id)
            digest = clarifications.question_hash(question)
        except (clarifications.ClarificationError, ValueError) as exc:
            raise CommandRejected("current clarification unavailable") from exc
        if question.get("severity") != "BLOCKING" or question.get("status") != "OPEN":
            raise CommandRejected("clarification is not blocking and open")
        if conn.execute(
                "SELECT 1 FROM project_clarification_answers WHERE project_id=?"
                " AND clarification_id=? AND question_version=?"
                " AND question_sha256=?",
                (project_id, clarification_id, question["version"], digest),
        ).fetchone() is not None:
            raise CommandRejected("clarification already answered")
        return {"project_id": project_id, "clarification_id": clarification_id,
                "question_version": question["version"],
                "question": question["question"], "question_sha256": digest,
                "plan_artifact_id": plan["artifact_id"],
                "expected_revision": self._revision(
                    project_id, plan["artifact_id"], clarification_id, digest),
                "command": self.command_name}

    def context(self, project_id: int, clarification_id: str) -> dict:
        with connect_read_only(self.database, "company") as conn:
            return self._context(conn, project_id, clarification_id)

    def execute(self, *, project_id: int, clarification_id: str,
                expected_revision: str, answer: str, idempotency_key: str,
                session: OperatorSession, auth_store: OperatorAuthStore,
                web_receipt_id: str) -> dict:
        auth_store.authorize(session, scope=self.required_scope,
                             company_session_id=session.company_session_id,
                             project_id=project_id)
        receipt = auth_store.command_receipt(web_receipt_id, session)
        payload = {"idempotency_key": idempotency_key,
                   "expected_revision": expected_revision, "answer": answer}
        if (receipt is None or receipt["status"] != "PENDING" or
                receipt["command_name"] != self.command_name or
                receipt["target_type"] != self.target_type or
                receipt["target_id"] != self.target_id(project_id, clarification_id) or
                receipt["expected_revision"] != expected_revision or
                receipt["request_hash"] != request_digest(self.command_name, payload)):
            raise CommandRejected("authenticated clarification receipt mismatch")
        conn = company_db.connect(self.root)
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = self._context(conn, project_id, clarification_id)
            if expected_revision != current["expected_revision"]:
                raise CommandRejected("clarification version changed")
            try:
                result = clarifications.record_answer(
                    conn, project_id=project_id,
                    clarification_id=clarification_id,
                    expected_plan_id=current["plan_artifact_id"],
                    expected_question_sha256=current["question_sha256"],
                    answer=answer, principal_id=session.principal.canonical_actor,
                    web_receipt_id=web_receipt_id)
            except clarifications.ClarificationError as exc:
                raise CommandRejected(str(exc)) from exc
            conn.commit()
            return {"ok": True, "command": self.command_name, **result,
                    "planning_gate": "REQUIRES_UPDATED_PLAN_AND_FRESH_REVIEW"}
        finally:
            if conn.in_transaction:
                conn.rollback()
            conn.close()
