"""Git 기반 Candidate 격리 — 활성 하네스를 덮어쓰지 않고 실험한다.

스킬 문서는 텍스트 대조로 비교할 수 있지만, 하네스 코드(agent instructions,
routing, context selection, retry strategy, validation workflow)는 **돌려 봐야**
안다. 그런데 활성 코드를 고쳐 가며 돌리면 실험 중에 하네스가 자기 자신을 망가뜨린다.

그래서 후보는 별도 git worktree 에서 돌린다. baseline 과 candidate 를 같은 명령으로
각각 돌리고 결과를 비교한다. 실패해도 활성 저장소는 그대로다.

## 워크트리를 저장소 밖에 두는 이유

저장소 안에 두면 `git ls-files` 가 잡아서 코드 지문이 흔들리고, 실험을 돌릴 때마다
진행 중인 task 의 검증 근거가 STALE 이 된다. 그래서 시스템 임시 디렉터리에 만든다.

## 전제

git 커밋이 최소 하나 있어야 한다. 커밋이 없으면 worktree 를 만들 수 없다 —
그때는 격리 없이 진행하지 말고 그 사실을 알린다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

BRANCH_PREFIX = "evolution/"

#: 테스트 결과에서 뽑는 숫자. unittest 의 표준 출력 형식을 그대로 읽는다.
RAN = re.compile(r"^Ran (\d+) tests? in", re.MULTILINE)
FAILURES = re.compile(r"failures=(\d+)")
ERRORS = re.compile(r"errors=(\d+)")
SKIPPED = re.compile(r"skipped=(\d+)")


class IsolationError(RuntimeError):
    """격리를 만들 수 없다."""


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=str(root), capture_output=True, text=True, check=check
    )


def head_commit(root: Path) -> str | None:
    proc = _git(root, "rev-parse", "HEAD", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else None


def worktree_root() -> Path:
    return Path(tempfile.gettempdir()) / "harness-worktrees"


def worktree_path(root: Path, ref: str) -> Path:
    return worktree_root() / f"{root.name}-{ref}"


@dataclass
class Isolation:
    ref: str
    branch: str
    path: Path
    base_commit: str


def create(root: Path, ref: str) -> Isolation:
    """후보용 브랜치와 워크트리를 만든다."""
    commit = head_commit(root)
    if commit is None:
        raise IsolationError(
            "git 커밋이 없어 worktree 를 만들 수 없다.\n"
            "  최초 커밋을 만든 뒤 다시 시도하라 — 격리 없이 하네스 코드를 실험하면\n"
            "  실험 도중 활성 하네스가 망가진다."
        )

    branch = f"{BRANCH_PREFIX}{ref}"
    path = worktree_path(root, ref)
    remove(root, ref)

    path.parent.mkdir(parents=True, exist_ok=True)
    _git(root, "branch", "-f", branch, commit)
    _git(root, "worktree", "add", "--force", str(path), branch)
    return Isolation(ref=ref, branch=branch, path=path, base_commit=commit)


def remove(root: Path, ref: str) -> None:
    """워크트리를 정리한다. 없으면 조용히 넘어간다."""
    path = worktree_path(root, ref)
    _git(root, "worktree", "remove", "--force", str(path), check=False)
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
    _git(root, "worktree", "prune", check=False)


@dataclass
class SuiteResult:
    ran: int
    failures: int
    errors: int
    skipped: int
    exit_code: int
    tail: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    @property
    def passed(self) -> int:
        return self.ran - self.failures - self.errors - self.skipped

    def as_dict(self) -> dict:
        return {
            "ran": self.ran, "passed": self.passed, "failures": self.failures,
            "errors": self.errors, "skipped": self.skipped,
            "exit_code": self.exit_code,
        }


def _number(pattern: re.Pattern, text: str) -> int:
    match = pattern.search(text)
    return int(match.group(1)) if match else 0


def run_suite(directory: Path, command: str) -> SuiteResult:
    proc = subprocess.run(
        command, shell=True, cwd=str(directory), capture_output=True, text=True
    )
    output = proc.stdout + proc.stderr
    return SuiteResult(
        ran=_number(RAN, output),
        failures=_number(FAILURES, output),
        errors=_number(ERRORS, output),
        skipped=_number(SKIPPED, output),
        exit_code=proc.returncode,
        tail="\n".join(output.strip().splitlines()[-4:]),
    )


def compare(
    root: Path, isolation: Isolation, command: str, apply_candidate
) -> dict:
    """baseline 과 candidate 를 **같은 명령으로** 각각 돌리고 비교한다.

    `apply_candidate(worktree_path)` 가 후보 변경을 워크트리에 적용한다.
    활성 저장소는 건드리지 않는다.
    """
    baseline = run_suite(root, command)
    apply_candidate(isolation.path)
    candidate = run_suite(isolation.path, command)

    regressions = []
    if baseline.ok and not candidate.ok:
        regressions.append("baseline 은 통과하는데 candidate 는 실패한다")
    if candidate.failures > baseline.failures:
        regressions.append(
            f"실패 증가: {baseline.failures} → {candidate.failures}"
        )
    if candidate.errors > baseline.errors:
        regressions.append(f"오류 증가: {baseline.errors} → {candidate.errors}")
    if candidate.passed < baseline.passed:
        regressions.append(
            f"통과 감소: {baseline.passed} → {candidate.passed}"
        )

    return {
        "command": command,
        "base_commit": isolation.base_commit,
        "branch": isolation.branch,
        "worktree": str(isolation.path),
        "baseline": baseline.as_dict(),
        "candidate": candidate.as_dict(),
        "regressions": regressions,
        "improved": candidate.passed > baseline.passed and not regressions,
        "candidate_tail": candidate.tail,
    }
