"""Bind actual provider invocations to an explicit Harness ExecutionUnit.

This module is orchestration glue, not a second store.  Harness owns the
durable task lease and its per-invocation runtime-assignment sidecars.  When
no task id is explicitly supplied, no assignment is invented.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harness import durable

from .provider_policy import role_for_capabilities


# Only statuses whose existing runtime contract unambiguously identifies a
# provider condition.  NOT_RUN is intentionally absent: it can also mean a
# local permission or execution-policy refusal.
PROVIDER_FAILURE_STATUSES = frozenset({"TIMEOUT", "USAGE_LIMIT"})


@dataclass(frozen=True)
class AssignmentContext:
    root: Path
    task_id: int
    run_id: str | None = None
    workspace_id: str | None = None
    source_fingerprint: str | None = None
    project_source_root: Path | None = None


class ObservedRuntime:
    """ProviderRuntime wrapper with canonical start/end bookkeeping."""

    def __init__(self, runtime, context: AssignmentContext, *,
                 provider: str | None = None, role: str | None = None) -> None:
        self.runtime = runtime
        self.context = context
        self.name = getattr(runtime, "name", "unknown")
        self.provider = provider
        self.role = role

    def available(self) -> bool:
        return self.runtime.available()

    def unavailable_reason(self) -> str:
        return self.runtime.unavailable_reason()

    def run(self, *, agent, repo: Path, prompt: str, timeout: int,
            image_paths: tuple[Path, ...] = ()):
        from harness.verification_contract import begin_provider_call, end_provider_call
        billing_call = begin_provider_call(self.context.root, self.context.task_id, self.runtime)
        role = self.role
        if role is None:
            role = role_for_capabilities(
                getattr(agent, "capabilities", ()) or ()).value
        details = {"agent_manifest_id": getattr(agent, "agent_id", ""),
                   "root": self.context.root, "run_id": self.context.run_id,
                   "provider": self.provider or self.name, "role": role,
                   "project_source_root": self.context.project_source_root}
        record = None
        isolated = bool(getattr(self.runtime, "isolated_start_ack", False))
        if not isolated:
            record = durable.begin_runtime_assignment(self.context.task_id, **details)

        def started(ack: dict) -> None:
            nonlocal record
            if record is not None:
                raise RuntimeError("duplicate isolated Provider start acknowledgement")
            if (ack.get("workspace_id") != self.context.workspace_id
                    or ack.get("provider") != (self.provider or self.name)
                    or ack.get("task_id") != self.context.task_id
                    or ack.get("source_fingerprint") != self.context.source_fingerprint
                    or not self.context.source_fingerprint):
                raise RuntimeError("isolated Provider start binding mismatch")
            unit = durable.unit_for_task(self.context.task_id, root=self.context.root)
            if unit is None or ack.get("execution_unit_id") != unit["id"]:
                raise RuntimeError("isolated Provider ExecutionUnit binding mismatch")
            record = durable.begin_runtime_assignment(
                self.context.task_id, **details, pid=ack.get("pid"),
                worker_uid=ack.get("worker_uid"),
                process_start_key=ack.get("process_start_key"),
                workspace_id=ack["workspace_id"],
                source_fingerprint=self.context.source_fingerprint,
                launcher_execution_id=ack.get("launch_id"))
        try:
            kwargs = {"agent": agent, "repo": repo, "prompt": prompt,
                      "timeout": timeout}
            if image_paths:
                kwargs["image_paths"] = image_paths
            if isolated:
                kwargs["on_started"] = started
            outcome = self.runtime.run(**kwargs)
        except BaseException:
            end_provider_call(self.context.root, billing_call)
            if record is not None:
                durable.end_runtime_assignment(
                    record["execution_unit_id"], record["assignment_id"],
                    root=self.context.root,
                    terminal_status="INTERRUPTED", provider_failure=False)
            raise
        end_provider_call(self.context.root, billing_call, outcome)
        if isolated and record is None:
            if outcome.ok:
                raise RuntimeError("Provider returned success without isolated start proof")
            return outcome
        terminal_status = str(getattr(outcome, "status", "") or
                              ("COMPLETED" if outcome.ok else "FAILED"))
        durable.end_runtime_assignment(
            record["execution_unit_id"], record["assignment_id"],
            root=self.context.root,
            terminal_status=terminal_status,
            provider_failure=terminal_status in PROVIDER_FAILURE_STATUSES,
            provider_session_ref=(getattr(outcome, "provider_session_ref", None)
                                  or None),
        )
        outcome.raw = {**outcome.raw, "runtime_assignment": {
            "assignment_id": record["assignment_id"],
            "runtime_instance_id": record["runtime_instance_id"],
            "execution_unit_id": record["execution_unit_id"],
            "task_id": record["task_id"],
            "attempt_number": record["attempt_number"],
            "run_id": record.get("run_id"),
            "agent_manifest_id": record["agent_manifest_id"],
            "provider": record.get("provider"),
            "role": record.get("role"),
            "provider_session_ref": getattr(outcome, "provider_session_ref", None),
        }}
        return outcome


def observe(runtime, context: AssignmentContext | None, *,
            provider: str | None = None, role: str | None = None):
    """Wrap only explicitly task-bound executions."""
    if context is None:
        return runtime
    return ObservedRuntime(runtime, context, provider=provider, role=role)
