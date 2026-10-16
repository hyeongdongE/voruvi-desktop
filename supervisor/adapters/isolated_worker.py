"""Provider adapter for one prepared Worker clone; never runs Provider as trusted UID."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from deploy.authority import launch_client, worker_workspace
from deploy.authority.source_snapshot import source_identity
from registry.models import HUMAN_ONLY_PERMISSIONS

from .base import Outcome
from .claude_code import ClaudeCodeAdapter
from .codex import permission_policy


class IsolatedWorkerAdapter:
    isolated_start_ack = True

    def __init__(self, provider: str, *, canonical_root: Path,
                 metadata_root: Path, workspace_id: str) -> None:
        if provider not in {"codex", "claude"}:
            raise ValueError("provider not allowlisted")
        self.name = provider
        self.canonical_root = canonical_root.resolve(strict=True)
        self.metadata_root = metadata_root
        self.workspace_id = workspace_id

    def available(self) -> bool:
        # Availability is established by the fixed launcher, not by a trusted
        # process resolving a binary in its own PATH.
        return launch_client.LAUNCHER.is_file()

    def unavailable_reason(self) -> str:
        return "" if self.available() else "isolated Worker launcher not installed"

    def run(self, *, agent, repo: Path, prompt: str, timeout: int,
            on_started=None) -> Outcome:
        if not self.available():
            return Outcome(ok=False, status="NOT_RUN",
                           error=self.unavailable_reason())
        record = worker_workspace._read_record(self.metadata_root, self.workspace_id)
        if (Path(repo).resolve(strict=True) != Path(record["source"])
                or record["canonical_root"] != str(self.canonical_root)):
            return Outcome(ok=False, status="NOT_RUN",
                           error="isolated Provider workspace binding mismatch")
        identity = source_identity(self.canonical_root)
        if (identity["head"] != record["head"] or
                identity["source_sha256"] != record["source_fingerprint"]):
            return Outcome(ok=False, status="NOT_RUN",
                           error="STALE_SOURCE: canonical source changed")
        if set(getattr(agent, "human_only", ()) or ()) & set(HUMAN_ONLY_PERMISSIONS):
            return Outcome(ok=False, status="HUMAN_REQUIRED",
                           error="Human-only permission cannot be given to Worker")
        permissions = set(getattr(agent, "permissions", ()) or ())
        if not permissions:
            return Outcome(ok=False, status="UNSUPPORTED",
                           error="agent has no canonical permissions")
        policy = permission_policy(permissions) if self.name == "codex" else None
        if policy is not None and not policy["supported"]:
            return Outcome(ok=False, status="UNSUPPORTED", error=policy["reason"])
        if self.name == "claude" and not permissions <= {
                "Read", "Glob", "Grep", "Bash", "Edit", "Write"}:
            return Outcome(ok=False, status="UNSUPPORTED",
                           error="Claude Worker permission mapping unavailable")
        instruction = (f"{agent.instructions}\n\nTASK\n{prompt}"
                       if getattr(agent, "instructions", "") else prompt)
        request = worker_workspace.create_launch_request(
            metadata_root=self.metadata_root, workspace_id=self.workspace_id,
            provider=self.name, prompt=instruction, timeout=timeout,
            sandbox=(policy["sandbox"] if policy else None),
            web_search=(policy["web_search"] if policy else None),
            allowed_tools=sorted(permissions) if self.name == "claude" else None)
        def started(receipt):
            _validate_start(receipt, request["launch_id"], self.workspace_id,
                            record, self.name)
            if on_started is not None:
                on_started(receipt)
        try:
            result = launch_client.run(request["launch_id"], timeout=timeout,
                                       on_start=started)
        except (launch_client.LaunchError, OSError, ValueError) as exc:
            return Outcome(ok=False, status="NOT_RUN",
                           error=f"isolated Provider launch refused: {exc}")
        if result.start_ack is None or (result.terminal_receipt is None
                                         and not result.timed_out):
            return Outcome(ok=False, status="INVALID_RUNTIME_RESULT",
                           error="missing root-owned start/terminal receipt",
                           raw={"launch_id": result.launch_id})
        try:
            if result.launch_id != request["launch_id"]:
                raise launch_client.LaunchError("wrong launch result")
            _validate_start(result.start_ack, result.launch_id, self.workspace_id,
                            record, self.name)
            if result.terminal_receipt is not None:
                terminal = result.terminal_receipt
                if (terminal.get("schema_version") != 1
                        or terminal.get("launch_id") != result.launch_id
                        or type(terminal.get("returncode")) is not int
                        or terminal["returncode"] != result.returncode):
                    raise launch_client.LaunchError("terminal receipt mismatch")
        except (launch_client.LaunchError, AttributeError) as exc:
            return Outcome(ok=False, status="INVALID_RUNTIME_RESULT",
                           error=str(exc), raw={"launch_id": request["launch_id"]})
        if result.timed_out:
            status = "TIMEOUT"
        elif result.output_limit_exceeded:
            status = "INVALID_RUNTIME_RESULT"
        elif result.returncode == 0:
            status = "COMPLETED"
        else:
            status = "PROVIDER_EXCEPTION"
        parsed = _provider_output(self.name, result.output, result.returncode)
        if status == "COMPLETED":
            status = parsed.status
        return Outcome(ok=status == "COMPLETED", status=status,
                       text=parsed.text if status == "COMPLETED" else "", exit_code=result.returncode,
                       duration_ms=result.duration_ms,
                       provider_session_ref=parsed.provider_session_ref,
                       cost_usd=parsed.cost_usd,
                       error="" if status == "COMPLETED" else
                             f"isolated Provider result rejected: {status}",
                       raw={"launch_id": result.launch_id,
                            "workspace_id": self.workspace_id,
                            "source_fingerprint": record["source_fingerprint"],
                            "output_sha256": result.output_sha256,
                            "cost_status": parsed.raw.get("cost_status", "NOT_AVAILABLE"),
                            "independent_review": "NOT_ESTABLISHED",
                            "teardown": "CROSS_UID_CONTAINMENT_NOT_PROVEN"})


def _validate_start(receipt, launch_id, workspace_id, record, provider):
    """The client checks root ownership; this adapter checks semantic binding.

    A root receipt is not a current Claim/Contract/Knowledge lease. Those
    unimplemented launch admission checks remain separate cutover blockers.
    """
    expected = {"schema_version": 1, "launch_id": launch_id,
                "workspace_id": workspace_id, "task_id": record.get("task_id"),
                "execution_unit_id": record.get("execution_unit_id"),
                "source_fingerprint": record.get("source_fingerprint"),
                "worker_uid": record.get("worker_uid"), "provider": provider}
    if (not isinstance(receipt, dict)
            or any(v is None or type(receipt.get(k)) is not type(v)
                   or receipt[k] != v for k, v in expected.items())
            or type(receipt.get("pid")) is not int or receipt["pid"] <= 0
            or not re.fullmatch(r"starttime:\d+", str(receipt.get("process_start_key", "")))):
        raise launch_client.LaunchError("Worker start receipt binding mismatch")


def _provider_output(provider: str, output: str, returncode: int) -> Outcome:
    """Parse bounded untrusted output as data, never import Worker code."""
    if provider == "claude":
        try:
            body = json.loads(output)
        except json.JSONDecodeError:
            body = None
        if (not isinstance(body, dict) or body.get("type") != "result"
                or body.get("is_error") is not False
                or not isinstance(body.get("result"), str) or not body["result"].strip()):
            return Outcome(ok=False, status="INVALID_RUNTIME_RESULT")
        parsed = ClaudeCodeAdapter()._parse(subprocess.CompletedProcess(
            (), returncode, output, ""))
        if parsed.ok and not parsed.text.strip():
            return Outcome(ok=False, status="INVALID_RUNTIME_RESULT")
        return parsed
    text = ""
    reference = ""
    completed = failed = False
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            failed = True
            continue
        if not isinstance(event, dict):
            failed = True
            continue
        if event.get("type") in {"error", "turn.failed"}:
            failed = True
        if event.get("type") == "turn.completed":
            if completed:
                failed = True
            completed = bool(text.strip())
        if event.get("type") == "turn.started" and completed:
            failed = True
        if event.get("type") in {"thread.started", "thread_created"}:
            reference = str(event.get("thread_id") or "")[:160]
        item = event.get("item")
        if (event.get("type") == "item.completed" and isinstance(item, dict)
                and item.get("type") == "agent_message"):
            if completed:  # A new message after the terminal event is ambiguous.
                failed = True
            text = item.get("text") if isinstance(item.get("text"), str) else ""
    ok = returncode == 0 and completed and not failed and bool(text.strip()) and bool(reference)
    return Outcome(ok=ok, status="COMPLETED" if ok else "INVALID_RUNTIME_RESULT",
                   text=text[:20000] if ok else "", provider_session_ref=reference)
