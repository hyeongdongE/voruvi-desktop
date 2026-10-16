"""Codex CLI provider runtime.

Codex and Claude keep separate native sessions.  This adapter exposes the same
observed outcome contract and leaves logical continuity to ``company_session``.
"""
from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from registry.models import HUMAN_ONLY_PERMISSIONS, PERMISSIONS

from .base import Outcome, customer_connection_options, prepare_customer_local, bounded_native_process
from .claude_code import child_env


def permission_policy(permissions) -> dict:
    """Map canonical permissions to the narrowest enforceable Codex policy.

    Codex exposes an OS sandbox, not Claude-style per-tool allow/deny lists.
    Read/Glob/Grep therefore share the read-only command sandbox.  Bash allows
    commands but does not widen filesystem or network access.  Edit/Write opens
    only the workspace; Codex keeps .git/.agents/.codex protected read-only.

    WebSearch maps to Codex's live search tool while command network remains
    disabled.  WebFetch has no URL-scoped equivalent in this runtime, so it is
    rejected instead of silently granting unrestricted command networking.
    """
    granted = set(permissions or ())
    unknown = sorted(granted - set(PERMISSIONS))
    if unknown:
        return {"supported": False,
                "reason": f"unknown canonical permissions: {unknown}"}
    if "WebFetch" in granted:
        return {"supported": False,
                "reason": "Codex has no safe canonical WebFetch mapping"}
    write = bool({"Edit", "Write"} & granted)
    return {
        "supported": True,
        "sandbox": "workspace-write" if write else "read-only",
        "filesystem_read": bool({"Read", "Glob", "Grep"} & granted),
        "filesystem_write": write,
        "command_execution": "Bash" in granted,
        "git_read": bool({"Read", "Glob", "Grep", "Bash"} & granted),
        "git_write": False,
        "command_network": False,
        "web_search": "live" if "WebSearch" in granted else "disabled",
        "approval_policy": "never",
        "working_directory": "repository",
        "destructive_operation": "canonical-human-only",
    }


class CodexAdapter:
    name = "codex"

    def connection_options(self) -> list[dict]:
        return customer_connection_options(self.name)

    def prepare_customer_local(self, *, binary=None, package=None) -> dict:
        return prepare_customer_local('codex',binary=binary,package=package)

    def __init__(self, binary: str | None = None, model: str | None = None,
                 reasoning: str | None = None, keep_env: tuple = (),
                 result_schema: dict | None = None, streaming: bool = False) -> None:
        self.binary = binary or os.environ.get("CODEX_BIN") or "codex"
        self.model = model
        self.reasoning = reasoning
        self.keep_env = tuple(keep_env)
        self.result_schema = result_schema
        self.streaming = streaming  # Transport opt-in, never customer launch authority.
        # Opt-in only for the admission Producer, never ordinary Tasks or a
        # Reviewer. Continuations stay inside one observed canonical run.
        self.report_continuations = 0

    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def unavailable_reason(self) -> str:
        return "" if self.available() else f"`{self.binary}` was not found in PATH"

    def run(self, *, agent, repo: Path, prompt: str, timeout: int,
            image_paths: tuple[Path, ...] = (), cancelled=None, validate=None,
            on_progress=None) -> Outcome:
        callbacks=any(x is not None for x in (cancelled,validate,on_progress))
        if (callbacks and not self.streaming) or (self.report_continuations and (callbacks or self.streaming)):
            return Outcome(ok=False,status='UNSUPPORTED',error='Bounded streaming callbacks cannot use legacy transport or report retries')
        budget = self.report_continuations
        if budget == 0:
            return self._run_once(agent=agent, repo=repo, prompt=prompt,
                                  timeout=timeout, image_paths=image_paths,
                                  cancelled=cancelled,validate=validate,on_progress=on_progress)
        if (not isinstance(budget, int) or isinstance(budget, bool)
                or not 1 <= budget <= 5 or image_paths
                or self.result_schema is None
                or not getattr(agent, "permissions", ())
                or set(agent.permissions) - {"Read", "Glob", "Grep", "Bash"}):
            return Outcome(ok=False, status="UNSUPPORTED",
                           error="continuation requires a bounded read-only report")
        from harness.fingerprint import worktree_fingerprint
        source = worktree_fingerprint(Path(repo))
        started = time.monotonic()
        session = ""
        previous = None
        history = []
        for turn in range(budget + 1):
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                out = Outcome(ok=False, status="TIMEOUT", exit_code=124,
                              error="read-only report total deadline exhausted")
                break
            if worktree_fingerprint(Path(repo)) != source:
                out = Outcome(ok=False, status="FAILED",
                              error="report source changed before continuation")
                break
            followup = (prompt if not session else
                "Continue this SAME read-only report from your actual last "
                "verified reading position. Preserve factual coverage and "
                "already observed evidence; do not restart the source audit. "
                "Read the remaining original source in bounded non-truncated "
                "outputs. The original canonical Task and exact source remain "
                "unchanged. Do not claim full coverage until it is complete; "
                "do not claim independent Review PASS. If genuinely blocked, "
                "report the specific blocker honestly. Return the same JSON schema.")
            out = self._run_once(agent=agent, repo=repo, prompt=followup,
                                 timeout=max(1, int(remaining)),
                                 _resume_session=session)
            history.append({"status": out.status,
                            "provider_session_ref": out.provider_session_ref,
                            "duration_ms": out.duration_ms})
            if worktree_fingerprint(Path(repo)) != source:
                out.ok = False
                out.status = "FAILED"
                out.error = "report source changed during execution"
                break
            if session and out.provider_session_ref != session:
                out.ok = False
                out.status = "FAILED"
                out.error = "report continuation returned a different session"
                break
            if out.ok or out.status != "INTERRUPTED" or out.exit_code != 0:
                break
            if (not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",
                                out.provider_session_ref or "")
                    or not out.text or out.text == previous):
                out.error = "report continuation lacks exact session or progress"
                break
            try:
                if not isinstance(json.loads(out.text), dict):
                    break
            except ValueError:
                break
            session = out.provider_session_ref
            previous = out.text
        out.raw = {**out.raw, "report_continuations": history,
                   "report_source_fingerprint": source}
        out.duration_ms = int((time.monotonic() - started) * 1000)
        return out

    def _run_once(self, *, agent, repo: Path, prompt: str, timeout: int,
                  image_paths: tuple[Path, ...] = (),
                  _resume_session: str = "", cancelled=None, validate=None,
                  on_progress=None) -> Outcome:
        if not self.available():
            return Outcome(ok=False, error=self.unavailable_reason(), status="NOT_RUN")
        if not agent.permissions:
            return Outcome(ok=False, error="agent has no canonical permissions",
                           status="UNSUPPORTED")

        human_only = sorted(set(getattr(agent, "human_only", ()) or ())
                            & set(HUMAN_ONLY_PERMISSIONS))
        if human_only:
            return Outcome(ok=False,
                           error=f"human approval required: {human_only}",
                           status="HUMAN_REQUIRED")

        policy = permission_policy(agent.permissions)
        if not policy["supported"]:
            return Outcome(ok=False, error=str(policy["reason"]),
                           raw={"permission_policy": policy},
                           status="UNSUPPORTED")

        sandbox = str(policy["sandbox"])
        attached = []
        if len(image_paths) > 12:
            return Outcome(ok=False, status="UNSUPPORTED",
                           error="too many image attachments")
        repository_root = Path(repo).resolve()
        # Governed BrowserQA screenshots live in the AI Company evidence
        # store even when the reviewed customer source is a separate root.
        # This is an attachment read path, never an execution/source fallback.
        control_root = Path(__file__).resolve().parents[2]
        browser_evidence_root = (control_root / "_workspace" /
                                 "browser-qa" / "runs").resolve()
        for supplied in image_paths:
            path = Path(supplied)
            resolved = path.resolve()
            attachment_root = (repository_root if resolved.is_relative_to(repository_root)
                               else browser_evidence_root if
                               resolved.is_relative_to(browser_evidence_root) else None)
            if (path.is_symlink() or attachment_root is None or
                    not resolved.is_file() or
                    resolved.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}
                    or resolved.stat().st_size > 25_000_000):
                return Outcome(ok=False, status="UNSUPPORTED",
                               error="invalid governed image attachment")
            attached.append({"path": str(resolved),
                             "repo_path": str(resolved.relative_to(
                                 repository_root if attachment_root == repository_root
                                 else control_root)),
                             "sha256": hashlib.sha256(resolved.read_bytes()).hexdigest()})
        instruction = prompt
        if agent.instructions:
            instruction = f"{agent.instructions}\n\nTASK\n{prompt}"
        if policy["filesystem_read"]:
            instruction += (
                "\n\n[Codex canonical read-tool mapping]\n"
                "Read, Glob and Grep are canonical permission names, not literal "
                "Codex tool names. For read-only repository inspection, use "
                "functions.exec with tools.exec_command and only read-only "
                "commands such as rg, sed, and git status. The OS sandbox is "
                "read-only when no Edit/Write permission is granted. Do not "
                "modify files, databases, or repository state for a read-only task."
            )

        schema = {
            "type": "object", "additionalProperties": False,
            "required": ["result", "status", "summary"],
            "properties": {
                "result": self.result_schema or {"type": "string"},
                "status": {"type": "string", "enum": ["COMPLETED", "FAILED",
                    "INTERRUPTED", "USAGE_LIMIT", "TIMEOUT", "CANCELLED",
                    "HUMAN_REQUIRED", "NOT_RUN", "UNSUPPORTED"]},
                "summary": {"type": "string"}
            }
        }
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="ai-company-codex-") as temporary:
            temp = Path(temporary)
            schema_path, output_path = temp / "schema.json", temp / "last.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            argv = [self.binary, "exec", "-C", str(repo),
                    "--json", "--color", "never",
                    "--output-schema", str(schema_path),
                    "--output-last-message", str(output_path),
                    "--ignore-user-config",
                    "--sandbox", sandbox,
                    "-c", 'approval_policy="never"',
                    "-c", "allow_login_shell=false",
                    "-c", "sandbox_workspace_write.network_access=false",
                    "-c", f'web_search="{policy["web_search"]}"',
                    "-c", "shell_environment_policy.ignore_default_excludes=false"]
            if self.model:
                argv += ["--model", self.model]
            if self.reasoning:
                argv += ["-c", f'model_reasoning_effort="{self.reasoning}"']
            for item in attached:
                argv += ["--image", item["path"]]
            if _resume_session:
                # Never --last or a caller-selected historical session. The
                # wrapper supplies only this active run's observed UUID.
                argv += ["resume", _resume_session]
            # --image accepts one or more paths and otherwise greedily eats the
            # positional prompt. Terminate option parsing before the prompt.
            # Linux limits individual argv strings. Codex's existing '-'
            # prompt contract preserves COMPLETE large contexts through stdin.
            # Transport selection is not a context/assurance budget.
            prompt_via_stdin = self.streaming or len(instruction.encode("utf-8")) > 64000
            argv += ["--", "-" if prompt_via_stdin else instruction]
            env, withheld = child_env(keep=self.keep_env,
                                      needed_prefix=("OPENAI_", "CODEX_"))
            self.last_withheld = withheld
            transport_status='COMPLETED';observed_events=0;input_written=0
            try:
                if self.streaming:
                    def progress(line):
                        nonlocal observed_events
                        try:event=json.loads(line)
                        except ValueError:return
                        if not isinstance(event,dict) or event.get('type') not in {'thread.started','turn.started',
                                'item.started','item.updated','item.completed','turn.completed','turn.failed','error'}:return
                        observed_events+=1
                        if on_progress:on_progress({'event':event['type'],'sequence':observed_events})
                    proc,transport_status=bounded_native_process(argv,cwd=repo,env=env,
                        input_bytes=instruction.encode('utf-8'),timeout=timeout,
                        cancelled=cancelled,validate=validate,on_line=progress)
                    stdout,stderr=proc.stdout,proc.stderr
                    input_written=getattr(proc,'native_input_bytes_written',0)
                else:
                    proc = subprocess.Popen(argv, cwd=repo,
                        stdin=subprocess.PIPE if prompt_via_stdin else subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        env=env, start_new_session=True)
                    stdout, stderr = proc.communicate(
                        timeout=timeout, **({"input": instruction} if prompt_via_stdin else {}))
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGTERM)
                try: stdout, stderr = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    stdout, stderr = proc.communicate()
                return Outcome(ok=False, exit_code=124, error=f"timed out after {timeout}s",
                    duration_ms=int((time.monotonic() - started) * 1000), status="TIMEOUT")
            except ValueError:
                return Outcome(ok=False,status='BLOCKED',error='Invalid bounded native input')
            except OSError as exc:
                return Outcome(ok=False, error=f"could not execute Codex: {exc}",
                               status="NOT_RUN")

            events = []
            thread_id = ""
            for line in stdout.splitlines():
                try: event = json.loads(line)
                except json.JSONDecodeError: continue
                if not isinstance(event,dict):continue
                events.append(event)
                if event.get("type") in ("thread.started", "thread_created"):
                    thread_id = str(event.get("thread_id") or event.get("thread", {}).get("id") or "")
            event_errors = []
            for event in events:
                if event.get("type") in ("error", "turn.failed"):
                    detail = event.get("message") or event.get("error") or event
                    event_errors.append(str(detail))
            try:
                if self.streaming:
                    with os.fdopen(os.open(output_path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as stream:
                        import stat
                        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):raise ValueError('Invalid result file')
                        result_bytes=stream.read(1_000_001)
                        if len(result_bytes)>1_000_000:raise ValueError('Result file exceeds bound')
                    final=json.loads(result_bytes)
                else:final = json.loads(output_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                final = {} if self.streaming else {"result": output_path.read_text(encoding="utf-8") if output_path.exists() else ""}
            except ValueError:
                final={};transport_status='BLOCKED'
            if not isinstance(final,dict):final={}
            status = _status(proc.returncode, final,
                             stderr + "\n" + "; ".join(event_errors))
            if self.streaming:
                if transport_status!='COMPLETED':status=transport_status
                elif status=='COMPLETED' and (final.get('status')!='COMPLETED' or event_errors
                        or not any(e.get('type')=='turn.completed' for e in events)):
                    status='FAILED'  # Missing file/terminal event is not success.
            value = final.get("result") or final.get("summary") or ""
            if isinstance(value, dict):
                value = json.dumps(value, ensure_ascii=False, sort_keys=True)
            # Structured artifacts must remain parseable end to end.  Truncating
            # here made a valid ArchitectureSpec look like an empty/malformed
            # response once its API and DDL exceeded 20 KB.
            if len(str(value).encode("utf-8")) > 1_000_000:
                return Outcome(ok=False, exit_code=proc.returncode,
                    error="Codex result exceeds the 1 MB artifact limit",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    provider_session_ref=thread_id, status="FAILED")
            images_current = all(
                Path(item["path"]).is_file() and
                hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest() == item["sha256"]
                for item in attached)
            if not images_current:
                status = "IMAGE_EVIDENCE_CHANGED_DURING_REVIEW"
            return Outcome(ok=proc.returncode == 0 and status == "COMPLETED",
                text=str(value),
                exit_code=proc.returncode,
                duration_ms=int((time.monotonic() - started) * 1000),
                error="image evidence changed during review" if not images_current else
                      (f"Codex declared {status}" if proc.returncode == 0 and
                       status != "COMPLETED" else
                       "" if proc.returncode == 0 else
                       ("; ".join(event_errors) + "\n" + stderr)[-1600:]),
                raw={"events": len(events), "sandbox": sandbox,
                     "permission_policy": policy,
                     "event_types": [e.get("type") for e in events[-8:]],
                     "declared_status": final.get("status"),
                     "attached_images": [{k: v for k, v in item.items() if k != "path"}
                                         for item in attached],
                     **({'input_transport':'STDIN','input_sha256':hashlib.sha256(instruction.encode()).hexdigest(),
                         'input_bytes_written':input_written,'observed_events':observed_events,
                         'input_delivery':'PIPE_OBSERVATION_NOT_PROVIDER_ACKNOWLEDGEMENT_OR_UTILIZATION',
                         'reauthentication_required':status!='COMPLETED' and any(x in (stderr+' '.join(event_errors)).lower()
                             for x in ('authentication_error','not logged in','oauth token expired','oauth token has expired','invalid authentication credentials')),
                         'usage_status':'NOT_AVAILABLE','teardown':'PROCESS_GROUP_ONLY_NOT_OS_ISOLATION'} if self.streaming else {})},
                provider_session_ref=thread_id, status=status)


def _status(returncode: int, final: dict, stderr: str) -> str:
    # Artifact prose is NOT transport/provider diagnostics. A security report
    # may legitimately discuss quota, cancellation or compatibility handling.
    # Honor an actual successful structured terminal status, without scanning
    # the report into a fabricated 429/cancellation.
    declared = final.get("status")
    valid = {"COMPLETED", "FAILED", "INTERRUPTED", "USAGE_LIMIT", "TIMEOUT",
             "CANCELLED", "HUMAN_REQUIRED", "NOT_RUN", "UNSUPPORTED"}
    if returncode == 0 and declared in valid:
        return declared
    text = stderr.lower()
    if "usage limit" in text or "rate limit" in text or "quota" in text:
        return "USAGE_LIMIT"
    if "requires a newer version of codex" in text:
        # This is a deterministic local/provider compatibility refusal.  No
        # work ran, so it must not masquerade as an implementation failure and
        # consume every canonical Task attempt in a tight retry loop.
        return "UNSUPPORTED"
    if "cancel" in text or returncode in (130, -2, -15): return "CANCELLED"
    if returncode != 0: return "FAILED"
    return "COMPLETED"
