"""Trusted preparation and collection for an untrusted Worker source clone.

This module deliberately does not start providers or apply source changes.  A
result reaches the canonical tree only through ``harness.promotion``.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import uuid

from .source_snapshot import (PRIVATE_NAMES, PRIVATE_SUFFIXES, SnapshotError,
                              source_identity, verify_snapshot)


class WorkspaceError(RuntimeError):
    pass


DISPOSITIONS = frozenset({"PREPARED", "RUNNING", "SUCCESS_CLEANABLE",
                          "FAILED_PRESERVE", "STALE_PRESERVE",
                          "RECOVERY_REQUIRED", "DEBUG_PRESERVE"})
RESERVED = frozenset({".git", "_workspace", ".codex", ".claude"})
WORKSPACE_ID_RE = re.compile(r"wrk_[0-9a-f]{32}\Z")
EXECUTION_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
MAX_RESULT_FILES = 30000
MAX_RESULT_ENTRIES = 40000
MAX_RESULT_FILE_BYTES = 32 * 1024 * 1024
MAX_RESULT_TOTAL_BYTES = 256 * 1024 * 1024


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".new")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                           0o600), "w", encoding="utf-8") as handle:
        json.dump(value, handle, sort_keys=True, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _ensure_outside(root: Path, path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if resolved == root or root in resolved.parents:
        raise WorkspaceError("Worker storage cannot be inside canonical source")
    info = resolved.stat()
    if (info.st_uid != os.geteuid() or not info.st_mode & stat.S_IWUSR
            or stat.S_IMODE(info.st_mode) & 0o022):
        raise WorkspaceError("workspace root must be trusted-owned and not group/world writable")
    return resolved


def _private_metadata(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    info = resolved.stat()
    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise WorkspaceError("trusted metadata directory must be owner-only")
    return resolved


def prepare(*, canonical_root: Path, snapshot: Path, workspace_root: Path,
            trusted_metadata_root: Path, task_id: int,
            execution_unit_id: str, worker_uid: int,
            workspace_id: str | None = None) -> dict:
    """Materialize a verified source clone and a trusted provenance sidecar.

    Ownership transfer is a separate privileged install/launcher step.  Until
    then the workspace is *not* admitted for cross-UID execution.
    """
    canonical_root = canonical_root.resolve(strict=True)
    workspace_root = _ensure_outside(canonical_root, workspace_root)
    trusted_metadata_root = _private_metadata(trusted_metadata_root)
    if trusted_metadata_root == workspace_root or workspace_root in trusted_metadata_root.parents:
        raise WorkspaceError("trusted metadata must be outside Worker storage")
    if (not isinstance(task_id, int) or task_id <= 0
            or not isinstance(execution_unit_id, str)
            or not EXECUTION_ID_RE.fullmatch(execution_unit_id)):
        raise WorkspaceError("Task and ExecutionUnit binding required")
    if not isinstance(worker_uid, int) or worker_uid < 0:
        raise WorkspaceError("invalid Worker UID")
    identity = source_identity(canonical_root)
    try:
        manifest = verify_snapshot(snapshot, expected=identity)
    except SnapshotError as exc:
        raise WorkspaceError(str(exc)) from exc
    wid = workspace_id or "wrk_" + uuid.uuid4().hex
    if not WORKSPACE_ID_RE.fullmatch(wid):
        raise WorkspaceError("invalid workspace id")
    home = workspace_root / wid
    record_path = trusted_metadata_root / (wid + ".json")
    if home.exists() or record_path.exists():
        raise WorkspaceError("workspace id already exists")
    home.mkdir(mode=0o700)
    try:
        source = home / "source"
        source.mkdir(mode=0o700)
        for item in manifest["files"]:
            target = source / item["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(snapshot / item["path"], target, follow_symlinks=False)
            target.chmod(item["mode"])
        # Supervisor requires a Git target.  This is a synthetic local
        # baseline of snapshot bytes, not the canonical repository history.
        git_env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
                   "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                   "GIT_OPTIONAL_LOCKS": "0"}
        for argv in (("/usr/bin/git", "init", "-q"),
                     ("/usr/bin/git", "-c", "core.fsmonitor=false",
                      "-c", "core.hooksPath=/dev/null", "add", "-A", "-f"),
                     ("/usr/bin/git", "-c", "core.fsmonitor=false",
                      "-c", "core.hooksPath=/dev/null",
                      "-c", "user.email=worker-snapshot@example.invalid",
                      "-c", "user.name=Worker Snapshot", "commit", "-qm", "snapshot")):
            subprocess.run(argv, cwd=source, env=git_env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        # The trusted snapshot is the baseline; Worker .git is never trusted.
        record = {
            "schema_version": 1, "workspace_id": wid,
            "task_id": task_id, "execution_unit_id": execution_unit_id,
            "worker_uid": worker_uid, "canonical_root": str(canonical_root),
            "workspace": str(home), "source": str(source),
            "snapshot": str(snapshot.resolve(strict=True)),
            "head": manifest["head"],
            "source_fingerprint": manifest["source_sha256"],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "disposition": "PREPARED", "candidate_id": None,
        }
        _atomic_json(record_path, record)
        return record
    except BaseException:
        shutil.rmtree(home)
        raise


def _read_record(metadata_root: Path, workspace_id: str) -> dict:
    if not WORKSPACE_ID_RE.fullmatch(workspace_id):
        raise WorkspaceError("invalid workspace id")
    path = _private_metadata(metadata_root) / (workspace_id + ".json")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("workspace_id") != workspace_id or record.get("schema_version") != 1:
        raise WorkspaceError("workspace record identity mismatch")
    return record


def set_disposition(metadata_root: Path, workspace_id: str, disposition: str) -> dict:
    if disposition not in DISPOSITIONS:
        raise WorkspaceError("unknown disposition")
    record = _read_record(metadata_root, workspace_id)
    record["disposition"] = disposition
    _atomic_json(metadata_root / (workspace_id + ".json"), record)
    return record


def mark_success_cleanable(metadata_root: Path, workspace_id: str, *,
                           evidence_ref: str) -> dict:
    """Trusted caller records retained proof before clone deletion is allowed."""
    if not evidence_ref:
        raise WorkspaceError("retained Evidence is required")
    record = _read_record(metadata_root, workspace_id)
    if record.get("promotion_status") != "PROMOTED" or not record.get("promotion_id"):
        raise WorkspaceError("successful promotion record required")
    record["evidence_ref"] = evidence_ref
    record["disposition"] = "SUCCESS_CLEANABLE"
    _atomic_json(metadata_root / (workspace_id + ".json"), record)
    return record


def cleanup(metadata_root: Path, workspace_root: Path, workspace_id: str) -> dict:
    """Remove only a fully-promoted clone; retain trusted provenance sidecar."""
    record = _read_record(metadata_root, workspace_id)
    if (record["disposition"] != "SUCCESS_CLEANABLE"
            or not record.get("promotion_id") or not record.get("evidence_ref")):
        raise WorkspaceError("workspace Evidence not safe to discard")
    root = workspace_root.resolve(strict=True)
    home = root / workspace_id
    if record["workspace"] != str(home) or home.is_symlink() or not home.is_dir():
        raise WorkspaceError("workspace cleanup target mismatch")
    shutil.rmtree(home)
    record["disposition"] = "CLEANED"
    record["cleaned_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(metadata_root / (workspace_id + ".json"), record)
    return record


def _scan(source: Path) -> dict[str, tuple[bytes, int]]:
    """Read actual bytes, never a Worker-authored Git diff or manifest."""
    found = {}
    total_bytes = 0
    entry_count = 0
    root_fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for current, directories, names, directory_fd in os.fwalk(
                ".", topdown=True, follow_symlinks=False, dir_fd=root_fd):
            if current == "." and ".git" in directories:
                info = os.stat(".git", dir_fd=directory_fd, follow_symlinks=False)
                if not stat.S_ISDIR(info.st_mode):
                    raise WorkspaceError("unsafe Worker Git metadata")
                directories.remove(".git")
            for name in [*directories, *names]:
                entry_count += 1
                if entry_count > MAX_RESULT_ENTRIES:
                    raise WorkspaceError("Worker result exceeds entry admission limit")
                rel = Path(current) / name
                if rel.parts[0] in RESERVED or any(part in {"..", ""} for part in rel.parts):
                    raise WorkspaceError(f"reserved Worker output path: {rel}")
                leaf = name.lower()
                if (name in PRIVATE_NAMES or leaf.startswith(".env.")
                        or any(word in leaf for word in ("credential", "secret", "token"))
                        or rel.suffix.lower() in PRIVATE_SUFFIXES):
                    raise WorkspaceError(f"private Worker output path: {rel}")
                info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    raise WorkspaceError(f"symlink in Worker output: {rel}")
                if stat.S_ISDIR(info.st_mode):
                    if stat.S_IMODE(info.st_mode) & 0o5000:
                        raise WorkspaceError(f"unsafe directory mode: {rel}")
                    continue
                if (not stat.S_ISREG(info.st_mode)
                        or info.st_nlink != 1
                        or stat.S_IMODE(info.st_mode) & 0o7000):
                    raise WorkspaceError(f"non-regular, hardlinked or privileged Worker output: {rel}")
                if (len(found) >= MAX_RESULT_FILES
                        or info.st_size > MAX_RESULT_FILE_BYTES
                        or total_bytes + info.st_size > MAX_RESULT_TOTAL_BYTES):
                    raise WorkspaceError("Worker result exceeds file/byte admission limit")
                with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW,
                                       dir_fd=directory_fd), "rb") as handle:
                    actual = os.fstat(handle.fileno())
                    if (actual.st_ino != info.st_ino or actual.st_dev != info.st_dev
                            or actual.st_nlink != 1 or not stat.S_ISREG(actual.st_mode)
                            or actual.st_size != info.st_size):
                        raise WorkspaceError(f"Worker output changed during read: {rel}")
                    body = handle.read(MAX_RESULT_FILE_BYTES + 1)
                    if len(body) != actual.st_size or len(body) > MAX_RESULT_FILE_BYTES:
                        raise WorkspaceError(f"Worker output changed or grew during read: {rel}")
                total_bytes += len(body)
                found[rel.as_posix()] = (body, stat.S_IMODE(actual.st_mode) & 0o777)
    finally:
        os.close(root_fd)
    return found


def collect(*, canonical_root: Path, metadata_root: Path,
            workspace_id: str) -> tuple[dict, dict]:
    """Return a trusted-side result manifest and promotion input, or fail closed."""
    record = _read_record(metadata_root, workspace_id)
    canonical_root = canonical_root.resolve(strict=True)
    if record["canonical_root"] != str(canonical_root):
        raise WorkspaceError("canonical root binding mismatch")
    current = source_identity(canonical_root)
    if (current["head"] != record["head"] or
            current["source_sha256"] != record["source_fingerprint"]):
        set_disposition(metadata_root, workspace_id, "STALE_PRESERVE")
        raise WorkspaceError("STALE_SOURCE: canonical source changed")
    snapshot = Path(record["snapshot"])
    baseline = verify_snapshot(snapshot, expected=current)
    source = Path(record["source"])
    if source.resolve(strict=True) != source or source.parent != Path(record["workspace"]):
        raise WorkspaceError("workspace source path escaped")
    observed = _scan(source)
    original = {item["path"]: item for item in baseline["files"]}
    changes = {}
    entries = []
    # Reuse promotion's exact target validator; do not create a weaker copy.
    from harness import promotion
    for rel in sorted(set(original) | set(observed)):
        before = original.get(rel)
        after = observed.get(rel)
        if after is None:
            promotion._assert_target(rel)
            changes[rel] = promotion.DELETED
            entries.append({"path": rel, "action": "delete"})
            continue
        body, mode = after
        if before is not None and mode != before["mode"]:
            raise WorkspaceError(f"unexpected mode change: {rel}")
        if before is None and mode not in (0o640, 0o644, 0o664):
            raise WorkspaceError(f"unexpected new file mode: {rel}")
        digest = hashlib.sha256(body).hexdigest()
        if before is None or digest != before["sha256"]:
            promotion._assert_target(rel)
            changes[rel] = body
            entries.append({"path": rel, "action": "write", "sha256": digest,
                            "mode": mode})
    # One final source check closes the common collect/read race.  Promotion
    # still needs its own freshness check at the actual apply boundary.
    final = source_identity(canonical_root)
    if final["head"] != current["head"] or final["source_sha256"] != current["source_sha256"]:
        set_disposition(metadata_root, workspace_id, "STALE_PRESERVE")
        raise WorkspaceError("STALE_SOURCE: canonical source changed during collection")
    result = {"workspace_id": workspace_id, "task_id": record["task_id"],
              "execution_unit_id": record["execution_unit_id"],
              "worker_uid": record["worker_uid"], "head": record["head"],
              "source_fingerprint": record["source_fingerprint"],
              "entries": entries,
              "result_fingerprint": hashlib.sha256(json.dumps(entries, sort_keys=True,
                  separators=(",", ":")).encode()).hexdigest()}
    return result, changes


def register_candidate(*, canonical_root: Path, metadata_root: Path,
                       workspace_id: str, review_task_id: int):
    """Register inspected bytes through the existing promotion API only."""
    result, changes = collect(canonical_root=canonical_root,
                              metadata_root=metadata_root,
                              workspace_id=workspace_id)
    if not changes:
        raise WorkspaceError("no Worker source changes to register")
    from harness import promotion
    candidate = promotion.register(changes, review_task_id=review_task_id,
                                   root=canonical_root,
                                   execution_provenance={
                                       "origin": "ISOLATED_WORKER",
                                       "workspace_id": workspace_id,
                                       "task_id": result["task_id"],
                                       "execution_unit_id": result["execution_unit_id"],
                                       "source_fingerprint": result["source_fingerprint"],
                                       "result_fingerprint": result["result_fingerprint"],
                                   })
    record = _read_record(metadata_root, workspace_id)
    record["candidate_id"] = candidate.candidate_id
    record["result_fingerprint"] = result["result_fingerprint"]
    record["disposition"] = "RECOVERY_REQUIRED"
    _atomic_json(metadata_root / (workspace_id + ".json"), record)
    return candidate


def create_launch_request(*, metadata_root: Path, workspace_id: str,
                          provider: str, prompt: str,
                          allowed_tools: list[str] | None = None,
                          timeout: int = 3600,
                          sandbox: str | None = None,
                          web_search: str | None = None) -> dict:
    """Trusted side writes a bounded request for the fixed installed launcher.

    ``metadata_root`` is the private ``workspaces/`` directory; its sibling
    ``launches/`` is readable only by the trusted account and root.
    """
    record = _read_record(metadata_root, workspace_id)
    if record["disposition"] not in {"PREPARED", "RUNNING"}:
        raise WorkspaceError("workspace disposition forbids provider launch")
    if provider not in {"codex", "claude"}:
        raise WorkspaceError("provider not allowlisted")
    if not isinstance(prompt, str) or not prompt or len(prompt.encode("utf-8")) > 200000:
        raise WorkspaceError("invalid provider prompt")
    if not isinstance(timeout, int) or not 1 <= timeout <= 3600:
        raise WorkspaceError("invalid Provider timeout")
    if provider == "codex" and (sandbox not in ("read-only", "workspace-write")
                                or web_search not in ("disabled", "live")):
        raise WorkspaceError("invalid Codex execution policy")
    if provider == "claude" and (sandbox is not None or web_search is not None):
        raise WorkspaceError("Codex policy cannot be given to Claude")
    tools = allowed_tools or []
    if provider == "claude" and (not tools or len(tools) != len(set(tools)) or
                                  not set(tools) <= {"Read", "Glob", "Grep", "Bash",
                                                     "Edit", "Write"}):
        raise WorkspaceError("invalid Claude tool policy")
    launch_id = "ln_" + uuid.uuid4().hex
    launches = _private_metadata(metadata_root.resolve(strict=True).parent / "launches")
    request = {"schema_version": 1, "launch_id": launch_id,
               "workspace_id": workspace_id, "task_id": record["task_id"],
               "execution_unit_id": record["execution_unit_id"],
               "source_fingerprint": record["source_fingerprint"],
               "execution_kind": "provider",
               "provider": provider, "prompt": prompt,
               "allowed_tools": tools,
               "invocation_mode": "noninteractive",
               "environment_profile": "worker-provider-v1",
               "timeout_seconds": timeout,
               "sandbox": sandbox if provider == "codex" else "workspace-write",
               "web_search": web_search if provider == "codex" else "disabled",
               "created_at": datetime.now(timezone.utc).isoformat()}
    _atomic_json(launches / (launch_id + ".json"), request)
    return {key: value for key, value in request.items() if key != "prompt"}


def create_project_execution_request(*, metadata_root: Path, workspace_id: str,
                                     execution_kind: str, command: str) -> dict:
    """Translate only reviewed canonical Task commands into fixed Worker presets.

    This is deliberately not a generic shell or argv API. Historical Task
    commands with different syntax require an explicit policy migration, not
    an opportunistic `shlex` parse that might change their meaning.
    """
    from .worker_launcher_entry import BUILD_COMMAND_ID, TEST_COMMAND_ID

    expected = {
        "test": ("python -m unittest discover -s tests -q", TEST_COMMAND_ID),
        "build": ("python -m compileall -q harness commitmsg tests", BUILD_COMMAND_ID),
    }.get(execution_kind)
    if expected is None or command != expected[0]:
        raise WorkspaceError("unsupported historical project command; reviewed migration required")
    record = _read_record(metadata_root, workspace_id)
    if record["disposition"] not in {"PREPARED", "RUNNING"}:
        raise WorkspaceError("workspace disposition forbids project execution")
    launch_id = "ln_" + uuid.uuid4().hex
    launches = _private_metadata(metadata_root.resolve(strict=True).parent / "launches")
    request = {"schema_version": 1, "launch_id": launch_id,
               "workspace_id": workspace_id, "task_id": record["task_id"],
               "execution_unit_id": record["execution_unit_id"],
               "source_fingerprint": record["source_fingerprint"],
               "execution_kind": execution_kind, "command_id": expected[1],
               "created_at": datetime.now(timezone.utc).isoformat()}
    _atomic_json(launches / (launch_id + ".json"), request)
    return request


class IsolatedProjectExecutor:
    """Supervisor adapter for one already-prepared Worker clone.

    It has no arbitrary argv/cwd API. The canonical Task command is matched
    to a fixed launch preset, and the root-installed launcher executes it as
    Worker. This class is not wired into the active Dispatcher route yet.
    """

    def __init__(self, *, canonical_root: Path, metadata_root: Path,
                 workspace_id: str) -> None:
        self.canonical_root = canonical_root.resolve(strict=True)
        self.metadata_root = _private_metadata(metadata_root)
        self.workspace_id = workspace_id

    def run_test(self, *, command: str, timeout: int, workspace):
        from . import launch_client

        record = _read_record(self.metadata_root, self.workspace_id)
        if workspace.target_root.resolve(strict=True) != Path(record["source"]):
            raise WorkspaceError("Supervisor workspace does not match Worker clone")
        if record["canonical_root"] != str(self.canonical_root):
            raise WorkspaceError("canonical source binding mismatch")
        current = source_identity(self.canonical_root)
        if (current["head"] != record["head"] or
                current["source_sha256"] != record["source_fingerprint"]):
            set_disposition(self.metadata_root, self.workspace_id, "STALE_PRESERVE")
            raise WorkspaceError("STALE_SOURCE: source changed before Worker test")
        request = create_project_execution_request(
            metadata_root=self.metadata_root, workspace_id=self.workspace_id,
            execution_kind="test", command=command)
        outcome = launch_client.run(request["launch_id"], timeout=timeout)
        receipts_ok = (getattr(outcome, "start_ack", None) is not None
                       and getattr(outcome, "terminal_receipt", None) is not None)
        return subprocess.CompletedProcess(
            args=(request["command_id"],),
            returncode=(124 if outcome.timed_out else 125
                        if outcome.output_limit_exceeded or not receipts_ok
                        else outcome.returncode),
            stdout=outcome.output,
            stderr=("TIMEOUT: Worker test exceeded limit" if outcome.timed_out else
                    "OUTPUT_LIMIT: Worker test exceeded limit"
                    if outcome.output_limit_exceeded else
                    "INVALID_RUNTIME_RESULT: Worker start/terminal receipt missing"
                    if not receipts_ok else ""))


def promote_registered(*, canonical_root: Path, metadata_root: Path,
                       workspace_id: str, test_module: str, **promotion_options):
    """Recheck the Worker baseline, then invoke existing promotion unchanged.

    This is a freshness admission check, not a new promotion implementation.
    A concurrent *trusted* canonical mutation after this check still requires
    the promotion pipeline's own serialization/CAS; cutover cannot claim the
    source-race gate until that is proved under its actual writer policy.
    """
    record = _read_record(metadata_root, workspace_id)
    if record["disposition"] != "RECOVERY_REQUIRED" or not record.get("candidate_id"):
        raise WorkspaceError("workspace has no registered promotion candidate")
    root = canonical_root.resolve(strict=True)
    current = source_identity(root)
    if (current["head"] != record["head"] or
            current["source_sha256"] != record["source_fingerprint"]):
        set_disposition(metadata_root, workspace_id, "STALE_PRESERVE")
        raise WorkspaceError("STALE_SOURCE: canonical source changed before promotion")
    from harness import promotion
    outcome = promotion.promote(record["candidate_id"], root=root,
                                test_module=test_module,
                                expected_source_fingerprint=record["source_fingerprint"],
                                **promotion_options)
    record = _read_record(metadata_root, workspace_id)
    record["promotion_id"] = outcome.promotion_id
    record["promotion_status"] = outcome.decision
    _atomic_json(metadata_root / (workspace_id + ".json"), record)
    return outcome
