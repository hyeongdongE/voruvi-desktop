"""Supervisor 가 어디에서 도는가 — **대상 저장소와 상태 저장소를 분리한다.**

## 왜 분리하나

하네스 core 는 이미 재사용 가능하다. `gate.evaluate(conn, task_id, root)`,
`validate.collect(conn, task_id, root)`, `fingerprint.worktree_fingerprint(root)`
는 전부 `root` 를 인자로 받는다. 문제는 **상태가 어디 사는가** 하나뿐이었다 —
`db.connect(root)` 이 `<root>/_workspace/` 아래에 DB 를 만들기 때문에, 그대로
쓰면 남의 저장소 안에 우리 디렉터리를 만들게 된다.

그래서 둘을 갈랐다:

    target_root   사용자의 git 저장소. **읽고 고치는 곳.** 우리 파일을 두지 않는다
    state_root    ~/.supervisor/projects/<id>/ . 우리 DB 와 기록이 사는 곳

이 분리 하나로 **헌법 파일을 한 줄도 고치지 않고** core 를 재사용한다.
`harness/db.py` 의 루트 탐색이 `.claude` 를 찾는 것도 우회한다 — 우리는 언제나
명시적으로 root 를 넘긴다.

DB 파일 이름과 자리는 **하네스가 정한다.** 여기서 다시 적지 않는다 — 두 곳이
같은 규약을 각자 들고 있으면 언젠가 갈라진다.

## 대상 저장소를 어떻게 찾나

`.claude` 가 아니라 **`.git`** 을 찾는다. 사용자의 저장소에 Claude Code 설정이
있으리라 가정하지 않는다.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class WorkspaceError(RuntimeError):
    """대상 저장소를 정할 수 없다. 무엇이 왜 안 되는지 메시지에 담는다."""


def find_repo_root(start: Path | str | None = None) -> Path:
    """위로 올라가며 `.git` 을 찾는다. 없으면 선다 — 짐작하지 않는다."""
    here = Path(start or os.getcwd()).resolve()
    for candidate in [here, *here.parents]:
        if (candidate / ".git").exists():
            return candidate
    raise WorkspaceError(
        f"git 저장소를 찾지 못했다: {here}. Supervisor 는 git 저장소 위에서 "
        f"돈다 — `git init` 하거나 --repo 로 경로를 주어라")


def _project_id(repo: Path) -> str:
    """저장소를 가리키는 안정된 이름.

    경로 해시를 함께 쓴다. 이름만 쓰면 `~/a/api` 와 `~/b/api` 가 상태를
    공유한다 (`harness/isolate.py` 가 worktree 이름에서 겪은 것과 같은 함정).
    """
    digest = hashlib.sha256(str(repo).encode("utf-8")).hexdigest()[:12]
    return f"{repo.name}-{digest}"


@dataclass(frozen=True)
class Workspace:
    """대상 저장소 하나에 대한 Supervisor 의 작업 공간."""

    target_root: Path
    state_root: Path
    #: 이번 실행 **전에 이미** 바뀐 파일. 여기 있는 것은 Agent 가 한 일이 아니다.
    #:
    #: 이게 없으면 「커밋되지 않은 변경이 있으면 시작하지 않는다」로 막을 수밖에
    #: 없고, 그러면 한 자리에서 두 번째 요청을 할 수가 없다 — 첫 요청이 저장소를
    #: 더럽혀 두었기 때문이다.
    baseline: tuple = ()
    # Phase 1 staging only. The active Dispatcher still constructs LEGACY
    # workspaces. An isolated route must supply a Worker-UID project executor;
    # absence is a hard error, never an implicit trusted-UID fallback.
    execution_mode: str = "LEGACY"
    project_executor: Any = None
    isolated_metadata_root: Path | None = None
    isolated_workspace_id: str | None = None
    canonical_root: Path | None = None

    @property
    def project_id(self) -> str:
        return self.state_root.name

    @property
    def runs_dir(self) -> Path:
        return self.state_root / "runs"

    def ensure(self) -> "Workspace":
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.state_root.mkdir(parents=True, exist_ok=True)
        return self

    def is_dirty(self) -> bool:
        """대상 저장소에 커밋되지 않은 변경이 있는가."""
        if self.execution_mode == "ISOLATED_WORKER":
            return bool(self.changed_files())
        done = subprocess.run(
            ["git", "status", "--porcelain"], cwd=self.target_root,
            capture_output=True, text=True)
        return bool(done.stdout.strip())

    def head(self) -> str:
        if self.execution_mode == "ISOLATED_WORKER":
            return self._isolated_record()["head"][:12]
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=self.target_root,
            capture_output=True, text=True)
        return done.stdout.strip() or "(no-commit)"

    #: 사람이 쓰지 않은 것. 이걸 "바뀐 파일" 로 세면 아무것도 안 고쳐도
    #: 시험을 한 번 돌린 것만으로 변경이 있는 것처럼 보인다.
    NOISE = ("__pycache__/", ".pytest_cache/", "node_modules/")

    def _file_identity(self, rel: str) -> str:
        """Content identity for a dirty path, without following outside links."""
        path = self.target_root / rel
        if path.is_symlink():
            return "link:" + hashlib.sha256(os.readlink(path).encode()).hexdigest()
        if not path.is_file() or not path.resolve().is_relative_to(
                self.target_root.resolve()):
            return "missing-or-nonfile"
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(65536), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def changed_files(self) -> list[str]:
        if self.execution_mode == "ISOLATED_WORKER":
            from deploy.authority.worker_workspace import collect
            if self.canonical_root is None or self.isolated_metadata_root is None \
                    or self.isolated_workspace_id is None:
                raise WorkspaceError("isolated Worker source binding missing")
            _result, changes = collect(canonical_root=self.canonical_root,
                metadata_root=self.isolated_metadata_root,
                workspace_id=self.isolated_workspace_id)
            return sorted(changes)
        #: `-uall` 이 없으면 새로 만든 디렉터리가 `public/` 한 줄로 뭉쳐 나온다.
        #: 그러면 "public/index.html 을 만들었다" 는 말과 맞춰 볼 수가 없다.
        done = subprocess.run(
            ["git", "status", "--porcelain", "-uall"], cwd=self.target_root,
            capture_output=True, text=True)
        out = []
        baseline = {item[0]: item[1] for item in self.baseline
                    if isinstance(item, tuple) and len(item) == 2}
        legacy_baseline = {item for item in self.baseline if isinstance(item, str)}
        for line in done.stdout.splitlines():
            if not line.strip():
                continue
            path = line[3:].strip()
            if any(n in path for n in self.NOISE) or path.endswith(".pyc"):
                continue
            if path in legacy_baseline or (
                    path in baseline and self._file_identity(path) == baseline[path]):
                continue
            out.append(path)
        return out

    def _isolated_record(self) -> dict:
        from deploy.authority.worker_workspace import _read_record
        if self.isolated_metadata_root is None or self.isolated_workspace_id is None:
            raise WorkspaceError("isolated Worker workspace binding missing")
        record = _read_record(self.isolated_metadata_root, self.isolated_workspace_id)
        if record["source"] != str(self.target_root):
            raise WorkspaceError("isolated Worker source mismatch")
        return record

    def source_files(self) -> dict[str, bytes]:
        """Bounded, no-follow bytes for trusted interpretation of Worker output."""
        if self.execution_mode != "ISOLATED_WORKER":
            raise WorkspaceError("source_files is only for isolated Worker inspection")
        from deploy.authority.worker_workspace import _scan
        record = self._isolated_record()
        return {name: body for name, (body, _mode) in
                _scan(Path(record["source"])).items()}

    def isolated_source_fingerprint(self) -> str:
        """Current bounded file/mode identity without running Worker Git.

        Reuses the existing no-follow collection scanner. A matching digest
        does not attest execution, stop races or replace promotion/Review.
        """
        if self.execution_mode != "ISOLATED_WORKER":
            raise WorkspaceError("isolated source identity requires Worker mode")
        from deploy.authority.worker_workspace import _scan
        record = self._isolated_record()
        digest = hashlib.sha256()
        for name, (body, mode) in sorted(_scan(Path(record["source"])).items()):
            digest.update(name.encode() + b"\0" + str(mode).encode() + b"\0")
            digest.update(hashlib.sha256(body).digest())
        return digest.hexdigest()

    def analyze(self):
        from .analyze import analyze
        if self.execution_mode != "ISOLATED_WORKER":
            return analyze(self.target_root)
        from deploy.authority.source_snapshot import verify_snapshot
        record = self._isolated_record()
        manifest = verify_snapshot(Path(record["snapshot"]))
        facts = analyze(Path(record["snapshot"]),
                        trusted_files=[item["path"] for item in manifest["files"]],
                        trusted_head=record["head"][:12])
        facts.root = self.target_root
        return facts

    def since_now(self) -> "Workspace":
        """지금 상태를 기준선으로 삼은 사본. **원본을 바꾸지 않는다.**"""
        import dataclasses
        return dataclasses.replace(self, baseline=tuple(
            (path, self._file_identity(path)) for path in self.changed_files()))


def state_home() -> Path:
    """상태가 사는 곳. 환경변수로 바꿀 수 있다 — 시험이 격리되어야 한다."""
    override = os.environ.get("SUPERVISOR_HOME")
    return Path(override) if override else Path.home() / ".supervisor"


def open_workspace(repo: Path | str | None = None) -> Workspace:
    """대상 저장소를 정하고 그 상태 자리를 연다."""
    target = find_repo_root(repo) if repo is None else Path(repo).resolve()
    if not (target / ".git").exists():
        raise WorkspaceError(f"git 저장소가 아니다: {target}")
    state = state_home() / "projects" / _project_id(target)
    return Workspace(target_root=target, state_root=state).ensure()
