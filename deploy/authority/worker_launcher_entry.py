#!/usr/bin/python3 -I
"""Fixed, root-installed entry point for one prepared Worker provider launch.

Install a reviewed copy in a root-owned non-writable directory.  Sudoers may
allow the trusted ``aicompany`` account to invoke *only that copy*.  This file
has no repository imports and accepts only an opaque launch ID, never a cwd,
executable, environment, or shell command from argv.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import pwd
import re
import stat
import sys
from datetime import datetime, timezone


TRUSTED_NAME = "aicompany"
WORKER_NAME = "aicompany-worker"
METADATA_ROOT = Path("/srv/ai-company/repo/_workspace/worker-isolation")
WORKSPACE_ROOT = Path("/srv/ai-company/worker-runs")
PROVIDER_BINARIES = {
    # Full, version-pinned native layouts, separate from operator PATH/npm.
    # Source preparation only; this launcher is not installed/activated.
    "codex": Path("/usr/local/lib/ai-supervisor/providers/codex/0.160.1/bin/codex"),
    "claude": Path("/usr/local/lib/ai-supervisor/providers/claude/2.1.284/claude"),
}
# These are trusted Task-validation presets, not commands accepted from a
# Worker result.  Historical free-form shell commands are deliberately not
# reinterpreted: an unsupported Task needs an explicit, reviewed migration.
PROJECT_COMMANDS = {
    "python_unittest_discover_tests":
        (Path("/usr/bin/python3.12"), ("-m", "unittest", "discover", "-s", "tests", "-q")),
    "python_compileall_core":
        (Path("/usr/bin/python3.12"), ("-m", "compileall", "-q", "harness", "commitmsg", "tests")),
}
TEST_COMMAND_ID = "python_unittest_discover_tests"
BUILD_COMMAND_ID = "python_compileall_core"
LAUNCH_ID_RE = re.compile(r"ln_[0-9a-f]{32}\Z")
WORKSPACE_ID_RE = re.compile(r"wrk_[0-9a-f]{32}\Z")
EXECUTION_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
ALLOWED_TOOLS = frozenset({"Read", "Glob", "Grep", "Bash", "Edit", "Write"})


class LauncherError(RuntimeError):
    pass


def _trusted_json(path: Path, trusted_uid: int) -> dict:
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != trusted_uid or stat.S_IMODE(info.st_mode) & 0o077):
        raise LauncherError("untrusted launch manifest")
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise LauncherError("invalid launch manifest")
    return value


def _no_symlink_chain(path: Path, stop: Path) -> None:
    current = path
    while True:
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise LauncherError("symlink in execution path")
        if current == stop:
            break
        if current == current.parent:
            raise LauncherError("execution path outside Worker root")
        current = current.parent


def build_exec(launch_id: str, *, metadata_root: Path = METADATA_ROOT,
               workspace_root: Path = WORKSPACE_ROOT,
               provider_binaries: dict | None = None,
               trusted_name: str = TRUSTED_NAME,
               worker_name: str = WORKER_NAME) -> tuple:
    """Validate one trusted request and return fixed argv/env/identity."""
    if not LAUNCH_ID_RE.fullmatch(launch_id):
        raise LauncherError("invalid launch ID")
    trusted_uid = pwd.getpwnam(trusted_name).pw_uid
    worker = pwd.getpwnam(worker_name)
    if worker.pw_uid == trusted_uid or worker.pw_uid == 0:
        raise LauncherError("Worker identity is not isolated")
    if metadata_root.is_symlink() or workspace_root.is_symlink():
        raise LauncherError("root path is symlink")
    for directory in (metadata_root, metadata_root / "launches",
                      metadata_root / "workspaces"):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != trusted_uid
                or stat.S_IMODE(info.st_mode) & 0o077):
            raise LauncherError("trusted launch storage is not private")
    workspace_root_info = workspace_root.lstat()
    if (not stat.S_ISDIR(workspace_root_info.st_mode)
            or workspace_root_info.st_uid != trusted_uid
            or stat.S_IMODE(workspace_root_info.st_mode) & 0o022):
        raise LauncherError("Worker root must be trusted-owned and not writable by Worker")
    request = _trusted_json(metadata_root / "launches" / (launch_id + ".json"),
                            trusted_uid)
    if request.get("schema_version") != 1 or request.get("launch_id") != launch_id:
        raise LauncherError("launch request identity mismatch")
    wid = request.get("workspace_id")
    if not isinstance(wid, str) or not WORKSPACE_ID_RE.fullmatch(wid):
        raise LauncherError("invalid workspace binding")
    record = _trusted_json(metadata_root / "workspaces" / (wid + ".json"),
                           trusted_uid)
    if (record.get("workspace_id") != wid
            or record.get("schema_version") != 1
            or not isinstance(record.get("task_id"), int)
            or record["task_id"] <= 0
            or request.get("task_id") != record.get("task_id")
            or request.get("execution_unit_id") != record.get("execution_unit_id")
            or not EXECUTION_ID_RE.fullmatch(str(record.get("execution_unit_id", "")))
            or request.get("source_fingerprint") != record.get("source_fingerprint")
            or not SHA256_RE.fullmatch(str(record.get("source_fingerprint", "")))
            or record.get("worker_uid") != worker.pw_uid
            or record.get("disposition") not in ("PREPARED", "RUNNING")):
        raise LauncherError("Task/ExecutionUnit/source binding mismatch")
    workspace = workspace_root / wid
    source = workspace / "source"
    if record.get("workspace") != str(workspace) or record.get("source") != str(source):
        raise LauncherError("workspace path binding mismatch")
    _no_symlink_chain(source, workspace_root)
    if (workspace.stat().st_uid not in (trusted_uid, worker.pw_uid)
            or source.stat().st_uid not in (trusted_uid, worker.pw_uid)):
        raise LauncherError("workspace owned by unexpected identity")
    if not source.is_dir() or not os.access(source, os.X_OK):
        raise LauncherError("Worker source is not a directory")
    kind = request.get("execution_kind", "provider")
    if kind == "provider":
        provider = request.get("provider")
        binaries = provider_binaries or PROVIDER_BINARIES
        if provider not in binaries:
            raise LauncherError("provider not allowlisted")
        if (request.get("invocation_mode") != "noninteractive"
                or request.get("environment_profile") != "worker-provider-v1"
                or not isinstance(request.get("timeout_seconds"), int)
                or not 1 <= request["timeout_seconds"] <= 3600):
            raise LauncherError("invalid bounded Provider execution spec")
        binary = Path(binaries[provider])
    elif kind in ("test", "build"):
        expected = TEST_COMMAND_ID if kind == "test" else BUILD_COMMAND_ID
        if (request.get("command_id") != expected
                or request.get("provider") is not None
                or request.get("prompt") is not None
                or request.get("allowed_tools") not in (None, [])):
            raise LauncherError("project execution is not a fixed trusted preset")
        binary = PROJECT_COMMANDS[expected][0]
    else:
        raise LauncherError("execution kind not allowlisted")
    if binary.is_symlink():
        raise LauncherError("provider binary symlink not allowed")
    parent = binary.parent
    while True:
        parent_info = parent.lstat()
        if (parent_info.st_uid != 0 or not stat.S_ISDIR(parent_info.st_mode)
                or stat.S_IMODE(parent_info.st_mode) & 0o022):
            raise LauncherError("provider binary parent is mutable")
        if parent == parent.parent:
            break
        parent = parent.parent
    binary_info = binary.stat()
    if (binary_info.st_uid != 0 or not stat.S_ISREG(binary_info.st_mode)
            or stat.S_IMODE(binary_info.st_mode) & 0o022):
        raise LauncherError("provider binary is not root-owned/read-only")
    if kind != "provider":
        argv = [str(binary), *PROJECT_COMMANDS[request["command_id"]][1]]
    else:
        prompt = request.get("prompt")
        if not isinstance(prompt, str) or not prompt or len(prompt.encode("utf-8")) > 200000:
            raise LauncherError("invalid prompt")
        if provider == "codex":
            sandbox = request.get("sandbox")
            search = request.get("web_search")
            if sandbox not in ("read-only", "workspace-write") or search not in ("disabled", "live"):
                raise LauncherError("invalid Codex policy")
            argv = [str(binary), "exec", "-C", str(source), "--json", "--color", "never",
                    "--ignore-user-config", "--sandbox", sandbox,
                    "-c", 'approval_policy="never"', "-c", "allow_login_shell=false",
                    "-c", "sandbox_workspace_write.network_access=false",
                    "-c", f'web_search="{search}"', prompt]
        else:
            if request.get("sandbox") != "workspace-write" or request.get("web_search") != "disabled":
                raise LauncherError("invalid Claude policy")
            tools = request.get("allowed_tools")
            if (not isinstance(tools, list) or not tools
                    or len(tools) != len(set(tools))
                    or not set(tools) <= ALLOWED_TOOLS):
                raise LauncherError("invalid Claude tool policy")
            argv = [str(binary), "-p", prompt, "--output-format", "json",
                    "--allowedTools", *tools, "--disallowedTools",
                    *sorted(ALLOWED_TOOLS - set(tools))]
    # Never inherit trusted credentials. This private HOME does NOT separate
    # same-UID customer code from Provider auth. Keep it credential-free until
    # that additional boundary is proven; this staged route is not activated.
    env = {"HOME": worker.pw_dir, "USER": worker_name,
           "LOGNAME": worker_name, "PATH": "/usr/local/bin:/usr/bin:/bin",
           "XDG_CONFIG_HOME": worker.pw_dir + "/.config",
           "XDG_CACHE_HOME": worker.pw_dir + "/.cache",
           "XDG_DATA_HOME": worker.pw_dir + "/.local/share",
           "TMPDIR": worker.pw_dir + "/tmp"}
    return str(binary), argv, env, source, worker.pw_uid, worker.pw_gid, request


def _assign_workspace(source: Path, *, trusted_uid: int,
                      worker_uid: int, trusted_gid: int) -> None:
    """Transfer only a validated prepared tree; never follow Worker links."""
    home = source.parent
    if home.lstat().st_uid == worker_uid:
        # Subsequent provider calls share this ExecutionUnit clone.  It is
        # already untrusted and must never be recursively chowned again.
        return
    if home.lstat().st_uid != trusted_uid or stat.S_IMODE(home.lstat().st_mode) != 0o700:
        raise LauncherError("prepared workspace must be private and trusted-owned")
    for current, directories, files in os.walk(home, followlinks=False):
        for name in [*directories, *files]:
            path = Path(current) / name
            info = path.lstat()
            if (stat.S_ISLNK(info.st_mode)
                    or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1)
                    or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
                    or info.st_uid not in (trusted_uid, worker_uid)):
                raise LauncherError("unsafe workspace ownership transfer")
    for current, directories, files in os.walk(home, topdown=False, followlinks=False):
        for name in files:
            path = Path(current) / name
            os.chown(path, worker_uid, trusted_gid, follow_symlinks=False)
        for name in directories:
            path = Path(current) / name
            os.chown(path, worker_uid, trusted_gid, follow_symlinks=False)
            path.chmod(0o2750)
    os.chown(home, worker_uid, trusted_gid, follow_symlinks=False)
    home.chmod(0o2750)


def _root_receipt(path: Path, payload: dict) -> None:
    """Publish an immutable launcher-owned observation in trusted storage."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())


def _process_start_key(pid: int) -> str:
    # Linux /proc stat field 22 is the kernel start tick.  The comm field may
    # contain spaces and parentheses, so split only after its final ')'.
    body = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    fields = body.rsplit(")", 1)[1].strip().split()
    return f"starttime:{fields[19]}"


def _wait_status(pid: int) -> int:
    _, status = os.waitpid(pid, 0)
    return os.waitstatus_to_exitcode(status)


def main() -> int:
    if os.geteuid() != 0 or len(sys.argv) != 2:
        raise LauncherError("root-owned fixed launcher requires one launch ID")
    binary, argv, env, source, uid, gid, request = build_exec(sys.argv[1])
    trusted = pwd.getpwnam(TRUSTED_NAME)
    _assign_workspace(source, trusted_uid=trusted.pw_uid,
                      worker_uid=uid, trusted_gid=trusted.pw_gid)
    claimed = METADATA_ROOT / "launches" / (sys.argv[1] + ".claimed")
    descriptor = os.open(claimed, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    # The root-installed launcher, not Worker stdout, attests successful exec.
    # CLOEXEC makes EOF mean the Worker child reached execve successfully.
    error_read, error_write = os.pipe2(os.O_CLOEXEC)
    child = os.fork()
    if child == 0:
        os.close(error_read)
        try:
            os.setgroups([])
            os.setgid(gid)
            os.setuid(uid)
            os.umask(0o027)
            os.chdir(source)
            os.execve(binary, argv, env)
        except OSError as exc:
            os.write(error_write, str(exc).encode("utf-8", "replace")[:1024])
        os._exit(126)
    os.close(error_write)
    failure = os.read(error_read, 1024)
    os.close(error_read)
    if failure:
        _wait_status(child)
        raise LauncherError("Worker provider exec failed: " +
                            failure.decode("utf-8", "replace"))
    launch_id = sys.argv[1]
    receipt = {"schema_version": 1, "launch_id": launch_id,
               "workspace_id": source.parent.name,
               "task_id": request["task_id"],
               "execution_unit_id": request["execution_unit_id"],
               "source_fingerprint": request["source_fingerprint"],
               "provider": request.get("provider"),
               "worker_uid": uid, "pid": child,
               "process_start_key": _process_start_key(child),
               "started_at": datetime.now(timezone.utc).isoformat()}
    _root_receipt(METADATA_ROOT / "launches" / (launch_id + ".start.json"), receipt)
    result = _wait_status(child)
    _root_receipt(METADATA_ROOT / "launches" / (launch_id + ".terminal.json"),
                  {"schema_version": 1, "launch_id": launch_id,
                   "returncode": result,
                   "ended_at": datetime.now(timezone.utc).isoformat()})
    return result


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (LauncherError, OSError, KeyError, ValueError, json.JSONDecodeError) as exc:
        print(f"worker launcher refused: {exc}", file=sys.stderr)
        raise SystemExit(126)
