"""Read-only OS preparation evidence, not service management or a Gate.

Long-lived services keep exact identity. Only the existing Harvest timer may
explain a successful oneshot cycle, with unchanged configuration and bounded
manager-journal evidence. A legacy baseline lacking these fields is incomplete.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import time

UNITS = ("ai-company-web.service", "ai-company-watchdog.service",
         "ai-company-dispatcher.service", "ai-company-knowledge-harvest.service")
HARVEST = UNITS[-1]
TIMER = "ai-company-knowledge-harvest.timer"
PROPERTIES = ("Id", "LoadState", "Type", "ActiveState", "SubState", "Result",
              "MainPID", "InvocationID", "NRestarts", "ExecMainCode", "ExecMainStatus",
              "ExecMainStartTimestampMonotonic", "ExecMainExitTimestampMonotonic",
              "FragmentPath", "DropInPaths", "TriggeredBy", "Unit", "LastTriggerUSecMonotonic")


def _run(*arguments):
    uid = os.getuid()
    done = subprocess.run(arguments, capture_output=True, text=True, check=True, timeout=10,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": f"/run/user/{uid}",
             "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{uid}/bus"})
    if len(done.stdout.encode()) > 65536:
        raise ValueError("Service evidence exceeds bound")
    return done.stdout


def _configuration(value):
    paths = [value.get("FragmentPath", ""), *value.get("DropInPaths", "").split()]
    result = {}
    for raw in filter(None, paths):
        path = Path(raw)
        link_info = path.lstat()
        target = path.resolve(strict=True)
        link = os.readlink(path) if path.is_symlink() else None
        with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            before = os.fstat(f.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > 65536:
                raise ValueError("Invalid bounded service definition")
            body = f.read(65537)
            after = os.fstat(f.fileno())
        if (before.st_ino, before.st_mtime_ns, before.st_ctime_ns, before.st_size) != (
                after.st_ino, after.st_mtime_ns, after.st_ctime_ns, after.st_size):
            raise ValueError("Service definition changed during observation")
        latest = path.lstat()
        if ((latest.st_ino, latest.st_mtime_ns, latest.st_ctime_ns) !=
                (link_info.st_ino, link_info.st_mtime_ns, link_info.st_ctime_ns)
                or path.resolve(strict=True) != target):
            raise ValueError("Service definition link changed during observation")
        result[raw] = {"sha256": hashlib.sha256(body).hexdigest(), "uid": before.st_uid,
                       "gid": before.st_gid, "mode": stat.S_IMODE(before.st_mode),
                       "resolved_path": str(target), "symlink_target": link}
    if not result:
        raise ValueError("Missing service definition")
    return result


def _unit(name):
    text = _run("/usr/bin/systemctl", "--user", "show", name,
                *[f"--property={key}" for key in PROPERTIES])
    value = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    if value.get("Id") != name or value.get("LoadState") != "loaded":
        raise ValueError("Unexpected/missing service identity")
    value["configuration"] = _configuration(value)
    if name == TIMER:
        # systemctl formats this uint64 as a human duration, unlike ExecMain*
        # timestamps. Read the actual D-Bus integer; never parse a guessed span.
        object_name = TIMER.replace("-", "_2d").replace(".", "_2e")
        raw = _run("/usr/bin/busctl", "--user", "get-property", "org.freedesktop.systemd1",
            "/org/freedesktop/systemd1/unit/" + object_name,
            "org.freedesktop.systemd1.Timer", "LastTriggerUSecMonotonic").split()
        if len(raw) != 2 or raw[0] != "t" or not raw[1].isdigit():
            raise ValueError("Invalid timer monotonic timestamp")
        value["LastTriggerUSecMonotonic"] = raw[1]
    return value


def capture(*, since_us=None):
    value = {"schema_version": 1, "host": socket.gethostname(), "uid": os.getuid(),
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "captured_us": time.time_ns() // 1000, "monotonic_us": time.monotonic_ns() // 1000,
        "units": {name: _unit(name) for name in UNITS}, "timer": _unit(TIMER),
        "journal_status": "NOT_REQUESTED", "manager_failures": []}
    if since_us is not None:
        if type(since_us) is not int or since_us > value["captured_us"]:
            raise ValueError("Invalid observation interval")
        for name in UNITS:
            text = _run("/usr/bin/journalctl", "--user", "--no-pager", "--output=json", "-n", "128",
                        f"USER_UNIT={name}", "SYSLOG_IDENTIFIER=systemd", f"--since=@{since_us / 1000000:.6f}")
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
            if len(rows) >= 128:
                raise ValueError("Manager journal interval incomplete")
            for row in rows:
                if int(row.get("PRIORITY", "7")) <= 3:
                    value["manager_failures"].append({"unit": name,
                        "timestamp": row.get("__REALTIME_TIMESTAMP"), "message_id": row.get("MESSAGE_ID")})
        value["journal_status"] = "CHECKED"
    value["monotonic_end_us"] = time.monotonic_ns() // 1000
    return value


def compare(before, after):
    """New evidence only. Never edits before.json or upgrades the old C result."""
    issues = []; observations = []
    try:
        if (before["schema_version"] != 1 or after["schema_version"] != 1
                or any(before[k] != after[k] for k in ("host", "uid", "boot_id"))
                or before["captured_us"] > after["captured_us"]):
            raise ValueError("Baseline identity/interval mismatch")
        if after.get("journal_status") != "CHECKED":
            raise ValueError("Fresh manager journal evidence required")
        if after.get("manager_failures"):
            issues.append("SERVICE_FAILURE_DURING_INTERVAL")
        for name in UNITS:
            old, new = before["units"][name], after["units"][name]
            if not old.get("configuration") or old["configuration"] != new["configuration"]:
                issues.append(name + ":CONFIGURATION_CHANGED_OR_UNKNOWN")
            if old.get("Type") != new.get("Type") or new.get("LoadState") != "loaded":
                issues.append(name + ":TYPE_OR_LOAD_CHANGED")
            identity = ("ActiveState", "SubState", "Result", "MainPID", "InvocationID", "NRestarts")
            changed = any(old.get(k) != new.get(k) for k in identity)
            if name != HARVEST or new.get("Type") != "oneshot":
                if changed:
                    issues.append(name + ":LONG_RUNNING_IDENTITY_CHANGED")
                observations.append({"unit": name, "classification": "EXISTING_FAILURE_UNCHANGED"
                    if not changed and new.get("ActiveState") == "failed" else "EXACT_IDENTITY_CHECKED"})
                continue
            timer_old, timer = before["timer"], after["timer"]
            if new.get("ActiveState") == "failed" or new.get("Result") not in ("success", ""):
                issues.append(name + ":ONESHOT_FAILURE")
            if (timer_old.get("configuration") != timer.get("configuration")
                    or not timer_old.get("configuration") or timer.get("Unit") != HARVEST
                    or timer.get("ActiveState") != "active" or TIMER not in new.get("TriggeredBy", "").split()):
                issues.append(name + ":TIMER_BINDING_OR_CONFIGURATION_CHANGED")
            if not changed:
                observations.append({"unit": name, "classification": "UNCHANGED"})
                continue
            start = int(new["ExecMainStartTimestampMonotonic"])
            end = int(new["ExecMainExitTimestampMonotonic"])
            trigger = int(timer["LastTriggerUSecMonotonic"])
            if (new.get("ActiveState") != "inactive" or new.get("SubState") != "dead"
                    or new.get("Result") != "success" or new.get("ExecMainCode") != "1"
                    or new.get("ExecMainStatus") != "0" or new.get("MainPID") != "0"
                    or old.get("NRestarts") != new.get("NRestarts")
                    or not before["monotonic_us"] <= trigger <= start <= end <= after["monotonic_end_us"]
                    or start - trigger > 30000000):
                issues.append(name + ":UNPROVEN_OR_FAILED_ONESHOT_CYCLE")
            else:
                observations.append({"unit": name, "classification": "EXPECTED_TIMER_ONESHOT_CYCLE"})
    except (KeyError, TypeError, ValueError) as exc:
        issues.append("INCOMPLETE_BASELINE_OR_OBSERVATION:" + type(exc).__name__)
    return {"status": "PRESERVATION_CHECK_PASS" if not issues else "DENY_OR_INCOMPLETE",
            "issues": issues, "observations": observations,
            "health": "NOT_A_SERVICE_HEALTH_OR_GATE_APPROVAL", "old_c_result": "UNCHANGED"}
