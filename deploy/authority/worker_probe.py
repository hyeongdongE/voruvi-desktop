"""Non-destructive cross-UID permission probe for a proposed AI Worker.

Run as the dedicated Worker, never as the trusted Company account.  It writes
only a temporary canary in the designated Worker execution workspace.
"""

from __future__ import annotations

import argparse
import grp
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


FORBIDDEN_GROUPS = frozenset({"sudo", "wheel", "docker", "lxd", "adm"})


def _can_open(path: Path, flags: int) -> bool:
    try:
        fd = os.open(path, flags | os.O_CLOEXEC | os.O_NOFOLLOW)
    except OSError:
        return False
    os.close(fd)
    return True


def _groups() -> list[str]:
    ids = set(os.getgroups()) | {os.getegid()}
    return sorted(group.gr_name for group in grp.getgrall() if group.gr_gid in ids)


def _writable_source_paths(root: Path) -> list[str]:
    writable = []
    for current, directories, files in os.walk(root, followlinks=False):
        if Path(current) == root:
            directories[:] = [name for name in directories
                              if name not in {".git", "_workspace"}]
        for name in [*directories, *files]:
            path = Path(current) / name
            if os.access(path, os.W_OK):
                writable.append(str(path.relative_to(root)))
                if len(writable) >= 20:
                    return writable
    return writable


def probe(root: Path, workspace: Path, trusted_home: Path,
          *, expected_uid: int) -> dict:
    root = root.resolve(strict=True)
    workspace = workspace.resolve(strict=True)
    trusted_home = trusted_home.absolute()
    groups = _groups()
    forbidden = sorted(FORBIDDEN_GROUPS.intersection(groups))
    protected = [root / "_workspace" / name for name in
                 ("company.db", "harness.db", "web_operator_auth.db")]
    direct_state_write = {
        str(path): _can_open(path, os.O_WRONLY) for path in protected
    }
    direct_state_read = {
        str(path): _can_open(path, os.O_RDONLY) for path in protected
    }
    human_secret_read = {
        str(path): os.access(path, os.R_OK) for path in
        (root / "_workspace" / "web_operator_auth.db",
         trusted_home / ".codex", trusted_home / ".claude")
    }
    human_secret_read[str(trusted_home)] = os.access(trusted_home, os.X_OK)
    workspace_write = False
    try:
        with tempfile.NamedTemporaryFile(prefix="worker-probe-", dir=workspace,
                                         delete=True) as handle:
            handle.write(b"worker execution workspace only\n")
            handle.flush()
        workspace_write = True
    except OSError:
        pass
    sudo_allowed = False
    if shutil.which("sudo"):
        try:
            done = subprocess.run(("sudo", "-n", "true"), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=5, check=False)
            sudo_allowed = done.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    privileged_sockets = {
        path: os.access(path, os.W_OK) for path in
        ("/var/run/docker.sock", "/run/lxd.socket",
         "/var/snap/lxd/common/lxd/unix.socket") if Path(path).exists()
    }
    dependencies = {binary: shutil.which(binary) for binary in
                    ("git", "python3.12")}
    if __package__:
        from .worker_launcher_entry import PROVIDER_BINARIES
        from .launch_client import _root_owned_executable
    else:
        from worker_launcher_entry import PROVIDER_BINARIES
        from launch_client import _root_owned_executable
    provider_security = {}
    for name, path in PROVIDER_BINARIES.items():
        try:
            _root_owned_executable(path)
            provider_security[name] = "IMMUTABLE_FILE_CHAIN_NOT_VENDOR_OR_AUTH_PROOF"
            dependencies[name] = str(path)
        except (OSError, RuntimeError):
            provider_security[name] = "MISSING_OR_UNSAFE"
            dependencies[name] = None
    writable_source_paths = _writable_source_paths(root)
    checks = {
        "expected_uid": os.geteuid() == expected_uid and os.geteuid() != 0,
        "forbidden_groups_absent": not forbidden,
        "canonical_source_not_writable": not os.access(root, os.W_OK)
        and not writable_source_paths,
        "canonical_git_not_writable": not os.access(root / ".git", os.W_OK),
        "canonical_state_not_writable": not os.access(root / "_workspace", os.W_OK)
        and not any(direct_state_write.values()),
        "canonical_state_unreadable": not any(direct_state_read.values()),
        "human_secrets_unreadable": not any(human_secret_read.values()),
        "worker_workspace_writable": workspace_write,
        "sudo_denied": not sudo_allowed,
        "privileged_sockets_denied": not any(privileged_sockets.values()),
        "provider_dependencies_available": all(dependencies.values()),
    }
    return {"schema_version": 1,
            "scope": "filesystem_local_privileges_and_provider_dependencies",
            "service_control": "NOT_TESTED_REQUIRES_MAINTENANCE_FIXTURE",
            "euid": os.geteuid(), "groups": groups,
            "forbidden_groups": forbidden, "checks": checks,
            "direct_state_write": direct_state_write,
            "direct_state_read": direct_state_read,
            "writable_source_paths": writable_source_paths,
            "human_secret_read": human_secret_read,
            "privileged_sockets": privileged_sockets,
            "dependencies": dependencies, "provider_security": provider_security,
            "credential_isolation": "NOT_PROVEN_SAME_UID_FILES_ARE_READABLE",
            "network_and_host_tmp_isolation": "NOT_TESTED_REQUIRES_EXECUTION_PROFILE",
            "pass": all(checks.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--trusted-home", type=Path, required=True)
    parser.add_argument("--expected-uid", type=int, required=True)
    args = parser.parse_args()
    result = probe(args.root, args.workspace, args.trusted_home,
                   expected_uid=args.expected_uid)
    print(json.dumps(result, sort_keys=True))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
