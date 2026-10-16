"""Capture a dirty canonical source tree without changing it.

This is a deployment preparation primitive, not a promotion path.  Only Git's
tracked and non-ignored untracked source files are copied.  Canonical state,
provider credentials, and Git internals are never copied to a Worker snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from datetime import datetime, timezone


class SnapshotError(RuntimeError):
    pass


PRIVATE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3", ".pem", ".key", ".p12"})
PRIVATE_NAMES = frozenset({".env", "credentials.json", "tokens.json"})
CLAUDE_SOURCE_AREAS = frozenset({"agents", "hooks", "skills", "settings.json"})


def _git(root: Path, *args: str) -> bytes:
    # Source identity is data collection by the trusted side. Inherited Git
    # config/PATH must not make a repository-local fsmonitor or hook executable.
    env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_OPTIONAL_LOCKS": "0"}
    done = subprocess.run(("/usr/bin/git", "-c", "core.fsmonitor=false",
                           "-c", "core.hooksPath=/dev/null", *args),
                          cwd=root, env=env, check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return done.stdout


def _paths(root: Path) -> list[str]:
    names = _git(root, "ls-files", "-c", "-o", "--exclude-standard", "-z")
    paths = sorted(os.fsdecode(name) for name in names.split(b"\0")
                   if name and not name.startswith(b"_workspace/"))
    for rel in paths:
        parts = Path(rel).parts
        if (not parts or Path(rel).is_absolute() or ".." in parts
                or parts[0] in {".git", "_workspace"}
                or parts[0] == ".codex"
                or (parts[0] == ".claude" and
                    (len(parts) < 2 or parts[1] not in CLAUDE_SOURCE_AREAS))
                or Path(rel).name in PRIVATE_NAMES
                or Path(rel).name.startswith(".env.")
                or any(word in Path(rel).name.lower()
                       for word in ("credential", "secret", "token"))
                or Path(rel).suffix.lower() in PRIVATE_SUFFIXES):
            raise SnapshotError(f"unsafe source path in snapshot: {rel}")
        if rel == "source-snapshot-manifest.json":
            raise SnapshotError("source contains reserved snapshot manifest name")
        current = root
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise SnapshotError(f"symlink in snapshot source: {rel}")
        if not current.is_file():
            raise SnapshotError(f"non-regular snapshot source: {rel}")
        info = current.stat()
        if info.st_nlink != 1:
            raise SnapshotError(f"hard-linked source cannot enter snapshot: {rel}")
        if stat.S_IMODE(info.st_mode) & 0o7000:
            raise SnapshotError(f"special permission bits in source: {rel}")
    return paths


def _digest(root: Path, paths: list[str]) -> tuple[str, list[dict]]:
    overall = hashlib.sha256()
    records = []
    for rel in paths:
        path = root / rel
        try:
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise SnapshotError(f"source changed type during capture: {rel}")
                data = handle.read()
        except OSError as exc:
            raise SnapshotError(f"source unreadable during capture: {rel}") from exc
        digest = hashlib.sha256(data).hexdigest()
        mode = stat.S_IMODE(info.st_mode) & 0o777
        record = {"path": rel, "sha256": digest, "mode": mode, "size": len(data)}
        records.append(record)
        overall.update(json.dumps(record, sort_keys=True,
                                  separators=(",", ":")).encode("utf-8"))
        overall.update(b"\n")
    return overall.hexdigest(), records


def source_identity(root: Path) -> dict:
    """Return exact source identity or fail if files change while inspected."""
    root = root.resolve(strict=True)
    head_before = _git(root, "rev-parse", "HEAD").decode().strip()
    paths = _paths(root)
    digest, records = _digest(root, paths)
    if (_git(root, "rev-parse", "HEAD").decode().strip() != head_before
            or _paths(root) != paths or _digest(root, paths)[0] != digest):
        raise SnapshotError("source changed during identity inspection")
    return {"head": head_before, "source_sha256": digest,
            "file_count": len(records), "files": records}


def capture(root: Path, destination: Path) -> dict:
    """Create a private, exact snapshot; never mutate ``root``.

    ``destination`` must not exist and must be outside the canonical tree.
    A failed/inconsistent capture removes only the fresh destination it made.
    """
    root = root.resolve(strict=True)
    parent = destination.absolute().parent.resolve(strict=True)
    destination = parent / destination.name
    if destination == root or root in destination.parents:
        raise SnapshotError("snapshot destination must be outside canonical root")
    identity = source_identity(root)
    destination.mkdir(mode=0o700)
    try:
        for item in identity["files"]:
            source = root / item["path"]
            target = destination / item["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target, follow_symlinks=False)
            target.chmod(item["mode"])
        copied_digest, copied = _digest(destination, [x["path"] for x in identity["files"]])
        if (copied_digest != identity["source_sha256"]
                or copied != identity["files"]):
            raise SnapshotError("snapshot bytes or modes differ from canonical source")
        after = source_identity(root)
        if after != identity:
            raise SnapshotError("canonical source changed during snapshot capture")
        manifest = {"schema_version": 1,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    **identity}
        (destination / "source-snapshot-manifest.json").write_text(
            json.dumps(manifest, sort_keys=True, indent=2), encoding="utf-8")
        return manifest
    except BaseException:
        shutil.rmtree(destination)
        raise


def verify_snapshot(directory: Path, *, expected: dict | None = None) -> dict:
    """Check manifest, file set, bytes, and modes before a Worker clone is made."""
    directory = directory.resolve(strict=True)
    manifest_path = directory / "source-snapshot-manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest["files"]
        paths = [item["path"] for item in files]
        if manifest["schema_version"] != 1 or len(paths) != len(set(paths)):
            raise SnapshotError("invalid snapshot manifest schema or duplicate paths")
        for rel in paths:
            if Path(rel).is_absolute() or ".." in Path(rel).parts:
                raise SnapshotError("unsafe path in snapshot manifest")
        observed = []
        for current, directories, names in os.walk(directory, followlinks=False):
            for name in [*directories, *names]:
                path = Path(current) / name
                if path.is_symlink():
                    raise SnapshotError("symlink in snapshot")
            observed.extend(str((Path(current) / name).relative_to(directory))
                            for name in names)
        if sorted(observed) != sorted([*paths, "source-snapshot-manifest.json"]):
            raise SnapshotError("snapshot contains missing or extra files")
        digest, records = _digest(directory, paths)
        if digest != manifest["source_sha256"] or records != files:
            raise SnapshotError("snapshot content differs from manifest")
        if expected is not None and any(manifest[key] != expected[key] for key in
                                        ("head", "source_sha256", "file_count", "files")):
            raise SnapshotError("snapshot differs from current canonical source")
        return manifest
    except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"snapshot verification failed: {exc}") from exc
