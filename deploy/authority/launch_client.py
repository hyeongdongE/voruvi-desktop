"""Trusted-side client for the fixed Worker launcher (not a generic command API).

The only public input is an opaque launch ID. The launcher, request policy and
Worker UID are separately validated by the root-installed entry point. This
client bounds wall time and output, and terminates its process group on error.
An actual cross-UID child-lifetime proof still requires the installed account
and a cgroup/scope test; process groups alone cannot contain `setsid` children.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import pwd
import selectors
import signal
import stat
import subprocess
import time
from typing import Callable

if __package__:
    from .worker_launcher_entry import LAUNCH_ID_RE, METADATA_ROOT
else:  # Standalone, read-only Worker probe reuses the same file-chain check.
    from worker_launcher_entry import LAUNCH_ID_RE, METADATA_ROOT


SUDO = Path("/usr/bin/sudo")
LAUNCHER = Path("/usr/local/libexec/aicompany-worker-launch")
MAX_OUTPUT_BYTES = 1024 * 1024
MAX_TIMEOUT_SECONDS = 3600


class LaunchError(RuntimeError):
    pass


@dataclass(frozen=True)
class LaunchOutcome:
    launch_id: str
    launcher_pid: int
    returncode: int
    output: str
    output_sha256: str
    timed_out: bool
    output_limit_exceeded: bool
    duration_ms: int
    start_ack: dict | None = None
    terminal_receipt: dict | None = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out \
            and not self.output_limit_exceeded and self.start_ack is not None \
            and self.terminal_receipt is not None


def _receipt(launch_id: str, suffix: str) -> dict | None:
    path = METADATA_ROOT / "launches" / (launch_id + suffix)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                or info.st_size > 4096):
            raise LaunchError("invalid root launcher receipt")
        value = json.load(handle)
    if (not isinstance(value, dict) or value.get("schema_version") != 1
            or value.get("launch_id") != launch_id):
        raise LaunchError("launcher receipt identity mismatch")
    return value


def _root_owned_executable(path: Path) -> None:
    if path.is_symlink():
        raise LaunchError("launcher executable may not be a symlink")
    info = path.stat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
            or not stat.S_IMODE(info.st_mode) & 0o111
            or stat.S_IMODE(info.st_mode) & 0o022):
        raise LaunchError("launcher executable is not root-owned and immutable")
    parent = path.parent
    while True:
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0
                or stat.S_IMODE(info.st_mode) & 0o022):
            raise LaunchError("launcher parent is mutable")
        if parent == parent.parent:
            break
        parent = parent.parent


def _stop_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            raise LaunchError("launcher process survived SIGKILL")


def _execute(argv: tuple[str, ...], launch_id: str, timeout: int, *,
             on_start: Callable[[dict], None] | None = None) -> LaunchOutcome:
    """Fixed caller's bounded process runner; `argv` is internal, never API input."""
    started = time.monotonic()
    proc = subprocess.Popen(
        argv, cwd="/", env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    data = bytearray()
    timed_out = exceeded = False
    start_ack = None
    selector = selectors.DefaultSelector()
    try:
        assert proc.stdout is not None
        selector.register(proc.stdout, selectors.EVENT_READ)
        while selector.get_map():
            if start_ack is None:
                start_ack = _receipt(launch_id, ".start.json")
                if start_ack is not None and on_start is not None:
                    try:
                        on_start(start_ack)
                    except BaseException:
                        _stop_group(proc)
                        raise
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                timed_out = True
                _stop_group(proc)
                break
            for key, _ in selector.select(timeout=min(remaining, 0.1)):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                if len(data) + len(chunk) > MAX_OUTPUT_BYTES:
                    data.extend(chunk[:max(0, MAX_OUTPUT_BYTES - len(data))])
                    exceeded = True
                    _stop_group(proc)
                    break
                data.extend(chunk)
            if exceeded:
                break
        if not timed_out and not exceeded:
            remaining = timeout - (time.monotonic() - started)
            try:
                proc.wait(timeout=max(0.001, remaining))
            except subprocess.TimeoutExpired:
                timed_out = True
                _stop_group(proc)
        if start_ack is None:
            start_ack = _receipt(launch_id, ".start.json")
            if start_ack is not None and on_start is not None:
                on_start(start_ack)
    finally:
        selector.close()
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.poll() is None:
            _stop_group(proc)
    raw = bytes(data)
    terminal_receipt = _receipt(launch_id, ".terminal.json")
    if terminal_receipt is not None and terminal_receipt.get("returncode") != proc.returncode:
        raise LaunchError("launcher terminal receipt disagrees with process exit")
    return LaunchOutcome(
        launch_id=launch_id, launcher_pid=proc.pid,
        returncode=proc.returncode if proc.returncode is not None else 124,
        output=raw.decode("utf-8", "replace"),
        output_sha256=hashlib.sha256(raw).hexdigest(),
        timed_out=timed_out, output_limit_exceeded=exceeded,
        duration_ms=int((time.monotonic() - started) * 1000),
        start_ack=start_ack, terminal_receipt=terminal_receipt)


def run(launch_id: str, *, timeout: int,
        on_start: Callable[[dict], None] | None = None) -> LaunchOutcome:
    """Run one trusted prepared request; never accept cwd, argv, env or UID."""
    if not isinstance(launch_id, str) or not LAUNCH_ID_RE.fullmatch(launch_id):
        raise LaunchError("invalid launch ID")
    if not isinstance(timeout, int) or not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
        raise LaunchError("invalid execution timeout")
    if os.geteuid() != pwd.getpwnam("aicompany").pw_uid:
        raise LaunchError("only the trusted control account may launch")
    _root_owned_executable(SUDO)
    _root_owned_executable(LAUNCHER)
    return _execute((str(SUDO), "-n", "--", str(LAUNCHER), launch_id),
                    launch_id, timeout, on_start=on_start)
