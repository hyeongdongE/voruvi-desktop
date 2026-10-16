"""One fixed deterministic profile, not a Provider or a Task execution engine.

Only a disposable, read-only source snapshot enters Bubblewrap. A transient
user service owns the entire cgroup, including daemonized children. No Docker
socket, home, control-plane store, host /tmp, environment or network is exposed.
Unsupported isolation fails closed, never falls back to host execution.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time
import uuid
import hashlib

PROFILE_ID = "python-unittest-v1"
LIMITS = {"memory_bytes": 268435456, "tasks": 16, "wall_seconds": 30,
          "tmp_bytes": 33554432, "output_bytes": 65536, "cpu_percent": 50}
PROBE = """
import os, socket
assert not any(k in os.environ for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','DBUS_SESSION_BUS_ADDRESS'))
assert not any(os.path.exists(p) for p in ('/home','/srv','/run','/sys','/etc','/.git'))
assert os.readlink('/proc/self/ns/net') != os.environ['HOST_NET_NS']
try:
    socket.create_connection(('1.1.1.1',443),timeout=0.2)
except OSError: pass
else: raise AssertionError('network exposed')
try:
    open('/usr/bin/probe-write','w')
except OSError: pass
else: raise AssertionError('runtime writable')
assert os.getuid() != 0
print('ISOLATION_READY')
"""


class SandboxUnavailable(ValueError):
    pass


def profile_definition():
    files={name:hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
           for name in ('verification_test_runner.py','verification_sandbox.py')}
    value={'files':files,'limits':LIMITS}
    digest=hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'id':PROFILE_ID,'sha256':digest,'limits':dict(LIMITS),'provider_calls':0}


def environment():
    uid = os.getuid()
    return {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C.UTF-8",
            "XDG_RUNTIME_DIR": f"/run/user/{uid}",
            "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus"}


def worker(source: str, context_file=None, context_hash=None):
    """Trusted setup inside systemd, before any customer code is loaded."""
    import resource
    rel = Path("/proc/self/cgroup").read_text().strip().split("0::", 1)[1]
    group = Path("/sys/fs/cgroup") / rel.lstrip("/")
    assert int((group / "memory.max").read_text()) == LIMITS["memory_bytes"]
    assert int((group / "memory.swap.max").read_text()) == 0
    assert int((group / "pids.max").read_text()) == LIMITS["tasks"]
    quota, period = map(int, (group / "cpu.max").read_text().split())
    assert quota / period <= LIMITS["cpu_percent"] / 100
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMITS["tmp_bytes"], LIMITS["tmp_bytes"]))
    args = ["/usr/bin/bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--assert-userns-disabled",
            "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/tmp",
            "--setenv", "LANG", "C.UTF-8", "--setenv", "HOST_NET_NS",
            os.readlink("/proc/self/ns/net"), "--proc", "/proc", "--dev", "/dev",
            "--size", str(LIMITS["tmp_bytes"]), "--tmpfs", "/tmp"]
    # Expose system Python/stdlib/libs only, not /usr/local, site-packages,
    # /etc, shell tools, inherited sockets or production credential paths.
    for origin, target in (("/usr/bin/python3.12", "/usr/bin/python3"),
                           ("/usr/lib/python3.12", "/usr/lib/python3.12"),
                           ("/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu"),
                           ("/lib64/ld-linux-x86-64.so.2", "/lib64/ld-linux-x86-64.so.2")):
        args.extend(["--ro-bind", origin, target])
    args.extend(["--symlink", "usr/lib", "/lib"])
    if source == "--probe":
        args.extend(["--remount-ro", "/", "--", "/usr/bin/python3", "-I", "-c", PROBE])
    else:
        if context_file:
            args.extend(['--ro-bind', context_file, '/context.json',
                         '--setenv', 'CONTEXT_PACKAGE_SHA256', context_hash])
        args.extend(["--ro-bind", source, "/source", "--ro-bind",
                     str(Path(__file__).with_name("verification_test_runner.py")), "/runner.py",
                     "--chdir", "/source", "--remount-ro", "/", "--", "/usr/bin/python3", "-I", "-B", "/runner.py"])
    os.execve(args[0], args, environment())


def run(source: Path | None, *, cancelled=lambda: False, context_file=None,
        context_hash=None, validate_context=lambda: None, _service=None) -> dict:
    """Bounded stdout and exact-unit teardown even on cancellation/crash."""
    unit = "ai-verification-" + uuid.uuid4().hex + ".service"
    env = environment()
    command = ["/usr/bin/systemd-run", "--user", "--wait", "--pipe", "--quiet",
               "--service-type=exec", "--unit=" + unit]
    for prop in (f"MemoryMax={LIMITS['memory_bytes']}", "MemorySwapMax=0",
                 f"TasksMax={LIMITS['tasks']}", f"CPUQuota={LIMITS['cpu_percent']}%",
                 f"RuntimeMaxSec={LIMITS['wall_seconds']}", "TimeoutStopSec=2",
                 "KillMode=control-group", "NoNewPrivileges=yes", "UMask=0077"):
        command.append("--property=" + prop)
    command.extend(["/usr/bin/python3", "-I", str(Path(__file__).resolve()),
                    "--worker", str(source) if source else "--probe"])
    if context_file is not None:
        if (source is None or context_file.is_symlink() or not context_file.is_file()
                or context_file.stat().st_nlink != 1 or context_file.stat().st_size > 131072
                or not isinstance(context_hash,str) or len(context_hash)!=64):
            raise ValueError('Invalid bounded local Context file')
        command.extend([str(context_file), context_hash])
    # Internal fixed-profile transport only. No Web/API argument selects a
    # UID, argv, manager or credentials. Default user-service behavior remains.
    if _service is not None:
        command, env = _service.command(unit, command, env)
    started = time.monotonic()
    output = bytearray()
    status = "ERROR"
    proc = None
    counts = None
    context_receipt = None
    context_error = None
    try:
        validate_context()
        if cancelled():
            return {"status": "CANCELLED", "exit_code": None, "unit": None,
                    "duration_seconds": 0, "output": "", "limits": dict(LIMITS)}
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=env, close_fds=True)
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map():
                if _service is not None:
                    _service.observe(unit)
                validate_context()
                if cancelled():
                    status = "CANCELLED"; break
                if time.monotonic() - started > LIMITS["wall_seconds"]:
                    status = "TIMEOUT"; break
                for key, _ in selector.select(0.1):
                    chunk = os.read(key.fd, 4096)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        output.extend(chunk)
                        if len(output) > LIMITS["output_bytes"]:
                            status = "OUTPUT_LIMIT"; break
                if len(output) > LIMITS["output_bytes"]:
                    break
            else:
                code = proc.wait(timeout=3)
                status = "PASS" if code == 0 else "FAIL"
                if code:
                    reason = (_service.control("show", unit, "--property=Result", "--value")
                              if _service is not None else subprocess.run(["/usr/bin/systemctl", "--user", "show", unit,
                                              "--property=Result", "--value"], env=env,
                                             capture_output=True, timeout=3)).stdout.strip()
                    if reason == b"timeout":
                        status = "TIMEOUT"
                    elif reason == b"oom-kill":
                        status = "MEMORY_LIMIT"
                if status == "PASS" and source is not None:
                    try:
                        counts = json.loads(output.splitlines()[-1])
                        if (set(counts) != {"tests", "skipped", "failures", "errors"}
                                or any(type(v) is not int or v < 0 for v in counts.values())
                                or counts["tests"] <= counts["skipped"]
                                or counts["failures"] or counts["errors"]):
                            raise ValueError()
                    except (ValueError, IndexError, TypeError):
                        status = "FAIL"
    except ValueError as exc:
        status = 'BLOCKED'; context_error = str(exc)
    except (OSError, subprocess.SubprocessError):
        status = "ERROR"
    finally:
        def control(*args):
            try:
                if _service is not None:
                    return _service.control(*args)
                return subprocess.run(["/usr/bin/systemctl", "--user", *args],
                                      env=env, capture_output=True, timeout=5)
            except (OSError, subprocess.SubprocessError):
                return None
        # A cancel can race the systemd-run D-Bus start. Wait until its exact
        # unit is visible (or the client exits) before issuing the stop job.
        deadline = time.monotonic() + 2
        while proc is not None and proc.poll() is None and time.monotonic() < deadline:
            loaded = control("show", unit, "--property=LoadState", "--value")
            if loaded is not None and loaded.stdout.strip() == b"loaded":
                break
            time.sleep(0.02)
        # Kill the exact random unit, not process names or arbitrary PID input.
        if proc is not None:
            control("stop", unit)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=5); status = "UNKNOWN"
            if proc.stdout:
                proc.stdout.close()
        # The start client is now dead, so it cannot enqueue a later job.
        if proc is not None:
            control("stop", unit)
        active = control("is-active", unit) if proc is not None else None
        # Unknown teardown cannot be a successful or refundable execution.
        if proc is not None and (active is None or active.stdout.strip() not in {b"inactive", b"failed", b"unknown"}):
            status = "UNKNOWN"
        if proc is not None:
            control("reset-failed", unit)
        if _service is not None and proc is not None:
            cleanup = _service.finish(unit)
            if not cleanup.get('verified'):
                status = 'UNKNOWN'
    if context_file is not None:
        try:
            receipt = json.loads(output.splitlines()[0])
            if receipt.get('context_received') != context_hash:
                raise ValueError()
            context_receipt = receipt
        except (ValueError, IndexError, TypeError, AttributeError):
            if status == 'PASS': status = 'FAIL'
    result = {"status": status, "exit_code": proc.returncode if proc else None,
            "unit": unit, "duration_seconds": round(time.monotonic() - started, 3),
            "output": bytes(output[:LIMITS["output_bytes"]]).decode("utf-8", errors="replace"),
            "customer_test_counts": counts,
            "context_receipt": context_receipt, "context_error": context_error,
            "limits": dict(LIMITS)}
    if _service is not None and proc is not None:
        result['worker_cleanup'] = cleanup
    return result


def readiness() -> dict:
    try:
        result = run(None)
        ready = result["status"] == "PASS" and result["output"].strip() == "ISOLATION_READY"
    except (OSError, ValueError, subprocess.SubprocessError):
        ready = False
    return {"available": ready, "reason": "Isolated deterministic tests available; independent Review still required."
            if ready else "Isolation unavailable: Bubblewrap namespaces and delegated systemd memory/process limits are required."}


if __name__ == "__main__":
    if len(sys.argv) not in {3,5} or sys.argv[1] != "--worker":
        raise SystemExit(2)
    worker(*sys.argv[2:])
