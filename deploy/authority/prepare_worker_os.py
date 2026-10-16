"""Finite, administrator-invoked OS preparation; never a Worker launcher.

Dry-run by default. No sudoers/services/authentication/AI/Company DB writes.
Only the pinned public distributions below are accepted. An administrator must
review/freeze this file before running --apply; it is not an adoption receipt.
"""
from __future__ import annotations

import argparse
import grp
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import stat
import subprocess
import tarfile

WORKER = "aicompany-worker"
HOME_PATH = Path("/home/aicompany-worker")
PROVIDERS = Path("/usr/local/lib/ai-supervisor/providers")
CLAUDE_SHA256 = "5cd90aabd83f8a15136c35aa37bb1d92b348993573316643dc3fe4e04afbf88f"
CODEX_ARCHIVE_SHA256 = "340801565906a7028f6baaa9ab6853addaef221f0016a1417a7c1ffdd96c21f0"
CLAUDE_VERSION = "2.1.284"
CODEX_VERSION = "0.160.1"
MAX_BYTES = 536870912


class PreparationError(ValueError):
    pass


def checked_file(path: Path, expected: str) -> bytes:
    """No-follow, bounded, content-pinned public data; no archive execution."""
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        before = os.fstat(f.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                or not 0 < before.st_size <= MAX_BYTES):
            raise PreparationError("Invalid bounded distribution file")
        body = f.read(MAX_BYTES + 1)
        after = os.fstat(f.fileno())
    if ((before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
            != (after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
            or len(body) != before.st_size or hashlib.sha256(body).hexdigest() != expected):
        raise PreparationError("Distribution hash/identity mismatch")
    return body


def codex_members(body: bytes) -> dict[str, tuple[bytes, int]]:
    import io
    entries = {}; total = 0; seen = set()
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as archive:
        members = archive.getmembers()
        if len(members) > 128:
            raise PreparationError("Too many package members")
        for member in members:
            name = member.name.removeprefix("./").rstrip("/")
            path = PurePosixPath(name)
            if (not name or path.is_absolute() or ".." in path.parts
                    or str(path) != name or name in seen
                    or not (member.isdir() or member.isfile())
                    or member.mode & 0o7000):
                raise PreparationError("Unsafe archive member")
            seen.add(name)
            if member.isdir():
                continue
            total += member.size
            if member.size < 0 or total > MAX_BYTES:
                raise PreparationError("Package exceeds size bound")
            stream = archive.extractfile(member)
            if stream is None:
                raise PreparationError("Missing package member")
            with stream:
                data = stream.read(member.size + 1)
            if len(data) != member.size:
                raise PreparationError("Package member size mismatch")
            entries[name] = (data, 0o555 if member.mode & 0o111 else 0o444)
    if not {"bin/codex", "bin/codex-code-mode-host", "codex-package.json",
            "codex-path/rg", "codex-resources/bwrap"} <= entries.keys():
        raise PreparationError("Incomplete native Codex package")
    metadata = json.loads(entries["codex-package.json"][0])
    if metadata.get("version") != CODEX_VERSION:
        raise PreparationError("Wrong Codex package version")
    if not entries["bin/codex"][0].startswith(b"\x7fELF"):
        raise PreparationError("Codex entry must be native ELF, not JS or a wrapper")
    return entries


def _root_chain(path: Path) -> None:
    for item in (path, *path.parents):
        if not item.exists() and not item.is_symlink():
            continue
        info = item.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022):
            raise PreparationError("Mutable/non-root installation ancestor")


def _existing_version(target: Path, entries: dict) -> bool:
    if not os.path.lexists(target):
        return False
    _root_chain(target)
    observed = set()
    for current, dirs, files in os.walk(target, followlinks=False):
        _root_chain(Path(current))
        for name in dirs:
            _root_chain(Path(current) / name)
        for name in files:
            leaf = Path(current) / name; rel = leaf.relative_to(target).as_posix()
            info = leaf.lstat()
            if rel not in entries or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != entries[rel][1]:
                raise PreparationError("Existing installation conflicts; no overwrite")
            checked_file(leaf, hashlib.sha256(entries[rel][0]).hexdigest())
            observed.add(rel)
    if observed != entries.keys():
        raise PreparationError("Existing installation incomplete; no overwrite")
    return True


def _account():
    try:
        value = pwd.getpwnam(WORKER)
    except KeyError:
        try:
            grp.getgrnam(WORKER)
        except KeyError:
            return None
        raise PreparationError("Worker group exists without expected account")
    groups = set(os.getgrouplist(WORKER, value.pw_gid))
    if (value.pw_uid in {0, pwd.getpwnam("aicompany").pw_uid}
            or groups != {value.pw_gid} or grp.getgrgid(value.pw_gid).gr_name != WORKER
            or value.pw_dir != str(HOME_PATH) or value.pw_shell != "/usr/sbin/nologin"):
        raise PreparationError("Existing Worker identity conflicts; no account changes")
    return value


def _private_home(account):
    _root_chain(HOME_PATH.parent)
    if not os.path.lexists(HOME_PATH):
        return
    info = HOME_PATH.lstat()
    if (account is None or not stat.S_ISDIR(info.st_mode) or info.st_uid != account.pw_uid
            or info.st_gid != account.pw_gid or stat.S_IMODE(info.st_mode) != 0o700):
        raise PreparationError("Existing Worker home conflicts; no chmod/chown")


def _make_root_dirs(path):
    for item in reversed((path, *path.parents)):
        if os.path.lexists(item):
            _root_chain(item)
        else:
            item.mkdir(mode=0o700)
            os.chown(item, 0, 0)
            item.chmod(0o755)


def _install(target, entries):
    if _existing_version(target, entries):
        return "ALREADY_PRESENT_EXACT_BYTES_AND_MODES"
    _root_chain(target.parent)
    _make_root_dirs(target.parent)
    _root_chain(target.parent)
    target.mkdir(mode=0o700)  # Private until every file is pinned and complete.
    os.chown(target, 0, 0)
    for name, (body, mode) in entries.items():
        leaf = target / name
        leaf.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as f:
            f.write(body); f.flush(); os.fsync(f.fileno()); os.fchown(f.fileno(),0,0); os.fchmod(f.fileno(), mode)
    for current, dirs, files in os.walk(target, topdown=False):
        for name in dirs:
            os.chown(Path(current) / name, 0, 0)
            (Path(current) / name).chmod(0o755)
    target.chmod(0o755)
    _existing_version(target, entries)
    return "INSTALLED_PINNED_ROOT_OWNED"


def prepare(bundle: Path, *, apply=False, probe=False) -> dict:
    if apply and os.geteuid() != 0:
        raise PreparationError("Administrator execution required; no sudo/login attempted")
    bundle = bundle.resolve(strict=True)
    claude = checked_file(bundle / "claude-2.1.284-linux-x64", CLAUDE_SHA256)
    if not claude.startswith(b"\x7fELF"):
        raise PreparationError("Claude must be native ELF")
    package = codex_members(checked_file(bundle / "codex-package-x86_64-unknown-linux-musl.tar.gz", CODEX_ARCHIVE_SHA256))
    installs = [(PROVIDERS / "claude" / CLAUDE_VERSION, {"claude": (claude, 0o555)}),
                (PROVIDERS / "codex" / CODEX_VERSION, package)]
    account = _account(); _private_home(account)
    for target, entries in installs:
        _root_chain(target.parent); _existing_version(target, entries)
    result = {"status": "PLAN_ONLY", "worker": "PRESENT_UNVERIFIED" if account else "MISSING",
        "home": str(HOME_PATH), "installations": [str(target) for target, _ in installs],
        "no_launcher_service_sudoers_or_auth_changes": True, "actual_ai_calls": 0,
        "network_and_write_scope": "REQUIRES_EXECUTION_SANDBOX_NOT_AN_OS_UID_GUARANTEE",
        "credential_isolation": "NOT_PROVEN_DO_NOT_PROVISION_CUSTOMER_AUTH",
        "worker_uid_tests": "NOT_RUN", "live": "BLOCKED", "gate": "NOT_EVALUATED"}
    if not apply:
        return result
    if account is None:
        subprocess.run(["/usr/sbin/useradd", "--system", "--user-group", "--no-create-home",
            "--home-dir", str(HOME_PATH), "--shell", "/usr/sbin/nologin", WORKER],
            check=True, timeout=15, env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8"})
        account = _account()
        if account is None:
            raise PreparationError("New Worker identity is not visible; stop for reconciliation")
    if not HOME_PATH.exists():
        HOME_PATH.mkdir(mode=0o700)
        # Only while this NEW home is still root-private. Never recursively
        # chown an existing Worker-controlled tree or copy a user's skeleton.
        for relative in ("tmp", ".cache", ".config", ".local", ".local/share"):
            child = HOME_PATH / relative
            child.mkdir(mode=0o700)
            os.chown(child, account.pw_uid, account.pw_gid)
        os.chown(HOME_PATH, account.pw_uid, account.pw_gid)
    _private_home(account)
    result["installed"] = {str(target): _install(target, entries) for target, entries in installs}
    result.update(status="OS_FILES_PREPARED_NOT_EXECUTION_APPROVED", worker="PRESENT_UNVERIFIED",
                  uid=account.pw_uid, gid=account.pw_gid)
    if probe:
        # No vendor executable, auth or services: existing read-only access
        # probe under the REAL Worker UID. HOME is the positive-write canary
        # scope; this is NOT a Task/Claim/Context execution or isolation proof.
        done = subprocess.run(["/usr/sbin/runuser", "-u", WORKER, "--", "/usr/bin/python3", "-s", "-E",
            "/srv/ai-company/repo/deploy/authority/worker_probe.py", "--root", "/srv/ai-company/repo",
            "--workspace", str(HOME_PATH), "--trusted-home", "/home/aicompany",
            "--expected-uid", str(account.pw_uid)], capture_output=True, text=True,
            check=False, timeout=30, cwd="/", env={"PATH":"/usr/bin:/bin","HOME":"/nonexistent","LANG":"C.UTF-8"})
        if len(done.stdout) > 65536:
            raise PreparationError("Access probe output exceeds bound; keep execution blocked")
        result["access_probe"] = json.loads(done.stdout)
        if (not isinstance(result["access_probe"],dict)
                or result["access_probe"].get("schema_version") != 1
                or type(result["access_probe"].get("euid")) is not int
                or type(result["access_probe"].get("pass")) is not bool):
            raise PreparationError("Malformed access probe; OS files may exist, execution remains blocked")
        result["worker_uid_tests"] = "FILESYSTEM_PASS_ONLY" if (done.returncode == 0
            and result["access_probe"].get("pass") is True
            and result["access_probe"].get("euid") == account.pw_uid) else "FAIL"
        if result["worker_uid_tests"] == "FAIL":
            result["status"] = "OS_PREPARATION_PARTIAL_ACCESS_PROBE_FAILED"
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--probe", action="store_true", help="with --apply, run existing access-only probe as actual Worker; no AI")
    args = p.parse_args()
    try:
        result = prepare(args.bundle, apply=args.apply, probe=args.probe)
        print(json.dumps(result, indent=2))
        if result.get("worker_uid_tests") == "FAIL":
            return 1
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, tarfile.TarError) as exc:
        print(json.dumps({"status":"BLOCKED","reason":str(exc),"live":"BLOCKED"}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
