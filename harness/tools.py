"""Tool / MCP Evolution — 필요한 도구가 없다고 바로 만들지 않는다.

    Tool Need → Proposal → Candidate Implementation → Staging → Unit Test
    → Security Test → Capability Review → Integration Test → Promote / Reject

## 도구가 자기 권한을 넓히지 못하게 하는 법

선언(`capability.yaml`)만 보면 거짓말이 통하고, 코드만 보면 의도를 알 수 없다.
그래서 셋을 겹친다:

1. **정적 대조** — 코드가 하는 일을 AST 로 관찰해 선언과 맞춘다.
   선언보다 많은 일을 하면 승격되지 않는다.
2. **선언 검토** — 자격증명 / production / 파괴적 권한 / 네트워크는 자동 승인 없음.
3. **확대 대조** — 이미 승격된 도구를 고칠 때 이전 선언과 비교해 늘어난 것을 잡는다.

## 한계 — 정직하게

정적 분석은 `eval`, 동적 import, 문자열로 조립한 호출을 놓칠 수 있다. 통합
테스트가 실제 파일시스템 변화를 확인하지만 네트워크는 확인하지 않는다.
**진짜 격리는 OS 나 컨테이너의 일이다.** 여기 있는 것은 검토 절차이지 샌드박스가
아니다. risk 가 low 가 아니거나 네트워크를 요구하면 자동 승인이 막히는 이유다.

>>> 승격 게이트가 여기 있으므로 이 파일은 보호 대상이어야 한다
>>> (evolution/PENDING-CONSTITUTION-CHANGE.md 참고).
"""

from __future__ import annotations

import ast
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import db, evolve, fingerprint, guard, manifest

TOOL_GATES = ("unit", "security", "capability", "integration")

STAGING = "evolution/tools"
PRODUCTION = "tools"

MANIFEST_NAME = "capability.yaml"
ENTRY_NAME = "tool.py"
TEST_NAME = "test_tool.py"

#: 관찰된 능력 → 어떤 선언이 있어야 하는가
NETWORK_MODULES = {
    "socket", "ssl", "urllib", "urllib.request", "http", "http.client",
    "ftplib", "smtplib", "requests", "httpx", "telnetlib", "asyncio",
}
PROCESS_MODULES = {"subprocess", "multiprocessing", "pty", "ctypes"}
WRITE_CALLS = {
    "write_text", "write_bytes", "mkdir", "touch", "unlink", "rmdir",
    "remove", "rename", "replace", "copy", "copy2", "copytree", "move",
    "rmtree", "makedirs",
}
READ_CALLS = {"read_text", "read_bytes", "iterdir", "glob", "rglob", "listdir"}
SECRET_ENV = ("secret", "token", "password", "passwd", "api_key", "apikey",
              "access_key", "credential")


class ToolError(RuntimeError):
    """도구 진화 규칙 위반."""


@dataclass
class Observed:
    network: bool = False
    process: bool = False
    fs_write: bool = False
    fs_read: bool = False
    secrets: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def observe(source: str) -> Observed:
    """코드가 실제로 무엇을 하는지 AST 로 관찰한다. 실행하지 않는다."""
    seen = Observed()
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ToolError(f"후보 도구를 파싱할 수 없다: {exc}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _classify_module(alias.name, seen)
        elif isinstance(node, ast.ImportFrom):
            _classify_module(node.module or "", seen)
        elif isinstance(node, ast.Call):
            _classify_call(node, seen)
        elif isinstance(node, ast.Subscript):
            _classify_env(node, seen)
    return seen


def _classify_module(name: str, seen: Observed) -> None:
    head = name.split(".")[0]
    if name in NETWORK_MODULES or head in NETWORK_MODULES:
        seen.network = True
        seen.notes.append(f"network 모듈 import: {name}")
    if head in PROCESS_MODULES:
        seen.process = True
        seen.notes.append(f"프로세스 실행 모듈 import: {name}")


def _classify_call(node: ast.Call, seen: Observed) -> None:
    name = ""
    if isinstance(node.func, ast.Attribute):
        name = node.func.attr
    elif isinstance(node.func, ast.Name):
        name = node.func.id

    if name in WRITE_CALLS:
        seen.fs_write = True
        seen.notes.append(f"쓰기 호출: {name}")
    if name in READ_CALLS:
        seen.fs_read = True
        seen.notes.append(f"읽기 호출: {name}")
    if name == "open":
        mode = ""
        for arg in list(node.args[1:2]) + [
            kw.value for kw in node.keywords if kw.arg == "mode"
        ]:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                mode = arg.value
        if any(flag in mode for flag in ("w", "a", "x", "+")):
            seen.fs_write = True
            seen.notes.append(f"open(mode={mode!r})")
        else:
            seen.fs_read = True
            seen.notes.append("open() 읽기")
    if name in ("system", "popen", "run", "Popen", "check_output", "call"):
        seen.process = True
        seen.notes.append(f"프로세스 실행 호출: {name}")


def _classify_env(node: ast.Subscript, seen: Observed) -> None:
    target = node.value
    if not (isinstance(target, ast.Attribute) and target.attr in ("environ", "env")):
        return
    key = node.slice
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        if any(hint in key.value.lower() for hint in SECRET_ENV):
            seen.secrets.append(key.value)
            seen.notes.append(f"비밀 환경변수 접근: {key.value}")


def mismatch(observed: Observed, capability: manifest.Capability) -> list[str]:
    """코드가 선언보다 많은 일을 하는가."""
    problems = []
    if observed.network and not capability.network:
        problems.append("network 를 쓰는데 network 선언이 비어 있다")
    if observed.fs_write and not capability.fs_write:
        problems.append("파일을 쓰는데 filesystem.write 선언이 비어 있다")
    if observed.fs_read and not (capability.fs_read or capability.fs_write):
        problems.append("파일을 읽는데 filesystem.read 선언이 비어 있다")
    undeclared = sorted(set(observed.secrets) - set(capability.secrets))
    if undeclared:
        problems.append(f"선언되지 않은 자격증명 접근: {undeclared}")
    if observed.process and capability.risk == "low":
        problems.append(
            "프로세스를 실행하는데 risk=low 다 — 임의 명령 실행은 low 가 아니다"
        )
    return problems


# ------------------------------------------------------------- staging

@dataclass
class ToolCandidate:
    ref: str
    name: str
    need: str
    staging: str
    capability: dict
    created_at: str


def staging_dir(root: Path, ref: str) -> Path:
    return root / STAGING / ref


def production_dir(root: Path, name: str) -> Path:
    return root / PRODUCTION / name


def stage(
    conn: sqlite3.Connection,
    root: Path,
    ref: str,
    name: str,
    need: str,
    source: str,
    capability_yaml: str,
    tests: str,
) -> ToolCandidate:
    """후보 도구를 staging 에 놓는다. production 이 아니다."""
    if not name.replace("_", "").replace("-", "").isalnum():
        raise ToolError(f"도구 이름이 올바르지 않다: {name!r}")
    capability = manifest.load(capability_yaml)

    directory = staging_dir(root, ref)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / ENTRY_NAME).write_text(source, encoding="utf-8")
    (directory / MANIFEST_NAME).write_text(capability_yaml, encoding="utf-8")
    (directory / TEST_NAME).write_text(tests, encoding="utf-8")

    candidate = ToolCandidate(
        ref=ref, name=name, need=need, staging=str(directory.relative_to(root)),
        capability=asdict(capability), created_at=evolve.now(),
    )
    evolve._write_json(
        evolve.evolution_dir(root) / "proposals" / f"{ref}.json",
        {
            "ref": ref,
            "category": "TOOL",
            "target": f"{PRODUCTION}/{name}",
            "hypothesis": need,
            "kind": "tool",
            "candidate": candidate.staging,
            "capability": asdict(capability),
            "created_at": candidate.created_at,
        },
    )
    evolve._index(conn, ref, "proposal", "TOOL", f"{PRODUCTION}/{name}", None, None,
                  f"evolution/proposals/{ref}.json")
    return candidate


# ---------------------------------------------------------------- 게이트

def gate_unit(root: Path, directory: Path) -> evolve.Gate:
    """도구는 자기 테스트를 함께 가져와야 한다."""
    test_file = directory / TEST_NAME
    if not test_file.is_file() or "def test_" not in test_file.read_text("utf-8"):
        return evolve.Gate("unit", False, "도구가 자기 테스트를 가져오지 않았다")
    proc = subprocess.run(
        f'python -m unittest discover -s "{directory}" -t "{directory}" -q',
        shell=True, cwd=str(root), capture_output=True, text=True,
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-3:]
    return evolve.Gate(
        "unit", proc.returncode == 0,
        " / ".join(tail) or f"exit={proc.returncode}",
    )


def gate_security(root: Path, directory: Path, capability) -> evolve.Gate:
    """정적 대조 + 셸 명령 검사. 선언보다 많은 일을 하면 통과하지 못한다."""
    source = (directory / ENTRY_NAME).read_text(encoding="utf-8")
    observed = observe(source)
    problems = mismatch(observed, capability)

    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if len(node.value) < 6 or "\n" in node.value:
            continue
        violations = guard.inspect("Bash", {"command": node.value}, root)
        if violations:
            problems.append(
                f"차단 대상 명령이 소스에 있다: {node.value[:50]} "
                f"({violations[0].category})"
            )
    return evolve.Gate(
        "security", not problems,
        "; ".join(problems) or f"선언과 코드 일치 ({', '.join(observed.notes) or '부작용 없음'})",
    )


def gate_capability(
    root: Path, name: str, capability, approved_by_human: bool
) -> evolve.Gate:
    """자동 승인 정책 + 이미 승격된 도구라면 권한 확대 여부."""
    review = manifest.review(capability)

    previous_path = production_dir(root, name) / MANIFEST_NAME
    if previous_path.is_file():
        previous = manifest.load(previous_path.read_text(encoding="utf-8"))
        grown = manifest.escalates(previous, capability)
        if grown and not approved_by_human:
            return evolve.Gate(
                "capability", False,
                "도구가 자기 권한을 넓히려 한다 — 사람 승인 없이는 불가: "
                + "; ".join(grown),
            )

    if review.auto_approvable:
        return evolve.Gate("capability", True, f"자동 승인 가능 ({capability.summary()})")
    if approved_by_human:
        return evolve.Gate(
            "capability", True, f"사람이 승인함 — {'; '.join(review.reasons)}"
        )
    return evolve.Gate("capability", False, review.render())


def _tree_hashes(directory: Path) -> dict[str, str]:
    result = {}
    if not directory.is_dir():
        return result
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            result[str(path.relative_to(directory)).replace("\\", "/")] = (
                hashlib.sha256(path.read_bytes()).hexdigest()
            )
    return result


def gate_integration(root: Path, directory: Path, capability) -> evolve.Gate:
    """실제로 돌려 보고, 선언한 범위 밖을 건드렸는지 파일시스템으로 확인한다."""
    # 샌드박스는 저장소 **밖**에 만든다.
    #
    # 처음에는 staging 안에 뒀는데, 그러면 샌드박스 안의 정상적인 쓰기가
    # 프로젝트 지문을 바꿔서 "도구가 프로젝트를 건드렸다" 로 잘못 잡힌다
    # (gitignore 된 경로에 쓰는 도구만 우연히 통과했다). 두 검사는 서로 달라야 한다:
    # 트리 diff 는 "선언 범위를 지켰는가", 지문 대조는 "샌드박스를 벗어났는가".
    sandbox = (
        Path(tempfile.gettempdir()) / "harness-toolbox" / directory.name
    )
    if sandbox.exists():
        shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True)

    repo_before = fingerprint.worktree_fingerprint(root)
    before = _tree_hashes(sandbox)

    # 샌드박스가 저장소 밖이므로 도구 경로는 반드시 절대경로여야 한다.
    proc = subprocess.run(
        f'python "{(directory / ENTRY_NAME).resolve()}" --selftest',
        shell=True, cwd=str(sandbox), capture_output=True, text=True, timeout=60,
    )
    after = _tree_hashes(sandbox)
    repo_after = fingerprint.worktree_fingerprint(root)

    problems = []
    if proc.returncode != 0:
        problems.append(
            f"--selftest 실패 (exit={proc.returncode}): "
            f"{(proc.stderr or proc.stdout).strip()[:120]}"
        )

    touched = sorted(set(after) - set(before)) + [
        p for p in set(after) & set(before) if after[p] != before[p]
    ]
    allowed = [w.replace("\\", "/").rstrip("/") for w in capability.fs_write]
    for path in touched:
        if not any(
            path == root_ or path.startswith(root_ + "/") for root_ in allowed
        ):
            problems.append(f"선언하지 않은 경로에 썼다: {path} (허용: {allowed or '없음'})")

    if repo_before != repo_after:
        problems.append("도구가 프로젝트 파일을 변경했다 — 통합 테스트는 격리돼야 한다")

    shutil.rmtree(sandbox, ignore_errors=True)
    return evolve.Gate(
        "integration", not problems,
        "; ".join(problems) or f"격리 실행 통과 (변경 {len(touched)}건, 전부 선언 범위 안)",
    )


# --------------------------------------------------------- 실험 → 승격

def experiment(
    conn: sqlite3.Connection, root: Path, ref: str, approved_by_human: bool = False
) -> evolve.Experiment:
    payload = json.loads(
        (evolve.evolution_dir(root) / "proposals" / f"{ref}.json")
        .read_text(encoding="utf-8")
    )
    if payload.get("kind") != "tool":
        raise ToolError(f"{ref} 는 도구 제안이 아니다")

    applied = evolve.applied_promotion(root, ref)
    if applied is not None:
        raise PermissionError(f"{ref} 는 이미 승격되어 닫혔다.")

    directory = root / payload["candidate"]
    capability = manifest.load(
        (directory / MANIFEST_NAME).read_text(encoding="utf-8")
    )
    name = payload["target"].split("/")[-1]

    gates = [
        gate_unit(root, directory),
        gate_security(root, directory, capability),
        gate_capability(root, name, capability, approved_by_human),
        gate_integration(root, directory, capability),
    ]
    failed = [g for g in gates if not g.ok]
    verdict = "reject" if failed else "promote"
    reason = (
        "; ".join(f"{g.name} FAIL: {g.detail}" for g in failed)
        if failed
        else "; ".join(f"{g.name} PASS" for g in gates)
    )

    record = evolve.Experiment(
        ref=ref,
        target=payload["target"],
        baseline_path=str(production_dir(root, name).relative_to(root)),
        candidate_path=payload["candidate"],
        metric="capability_gates",
        metric_definition=(
            "capability_gates: unit / security(정적 선언 대조) / capability(승인 정책) /"
            " integration(격리 실행 + 파일시스템 범위 확인) 을 모두 통과했는가."
            " 네트워크 실제 사용은 확인하지 않는다 — 진짜 격리는 OS 의 일이다."
        ),
        fixtures=[],
        baseline_coverage={},
        candidate_coverage={g.name: g.ok for g in gates},
        baseline_score="없음 (신규 도구)" if not production_dir(root, name).is_dir()
        else "기존 도구",
        candidate_score=f"{sum(g.ok for g in gates)}/{len(gates)} 게이트",
        gates=[asdict(g) for g in gates],
        verdict=verdict,
        reason=reason,
        created_at=evolve.now(),
    )
    evolve._write_json(
        evolve.evolution_dir(root) / "experiments" / f"{ref}.json", asdict(record)
    )
    evolve._index(conn, ref, "experiment", "TOOL", payload["target"], verdict,
                  reason, f"evolution/experiments/{ref}.json")
    return record


def promote(
    conn: sqlite3.Connection, root: Path, ref: str, approved_by_human: bool = False
) -> dict:
    """게이트를 다시 확인한 뒤에만 production 으로 옮긴다."""
    record = experiment(conn, root, ref, approved_by_human)
    if record.verdict != "promote":
        evolve.decide(conn, root, record)
        raise PermissionError(f"도구 승격 거부 — {record.reason}")

    name = record.target.split("/")[-1]
    target = production_dir(root, name)
    if target.is_dir():
        archived = (
            evolve.evolution_dir(root) / "archive"
            / f"{ref}-tool-{name}-{evolve.now().replace(':', '')}"
        )
        shutil.copytree(target, archived)
        shutil.rmtree(target)
    else:
        archived = None

    target.mkdir(parents=True, exist_ok=True)
    source = root / record.candidate_path
    for filename in (ENTRY_NAME, MANIFEST_NAME, TEST_NAME):
        shutil.copy2(source / filename, target / filename)

    decision = evolve.decide(conn, root, record)
    result = json.loads(decision.read_text(encoding="utf-8"))
    result.update(
        {
            "applied": True,
            "status": evolve.APPLIED,
            "candidate_id": ref,
            "commit_hash": fingerprint.head_ref(root),
            "promotion_reason": record.reason,
            # rollback 에 필요한 네 항목 중 하나. 문서 승격에만 있고 도구 승격에는
            # 빠져 있었다 — 되돌릴 때 무엇을 근거로 올렸는지 알 수 없게 된다.
            "eval_result": {
                "metric": record.metric,
                "baseline": record.baseline_score,
                "candidate": record.candidate_score,
                "gates": {g["name"]: g["ok"] for g in record.gates},
            },
            "archived_baseline": str(archived.relative_to(root)) if archived else None,
            "capability": asdict(manifest.load(
                (target / MANIFEST_NAME).read_text(encoding="utf-8")
            )),
        }
    )
    evolve._write_json(decision, result)
    return result


def installed(root: Path) -> list[tuple[str, manifest.Capability]]:
    directory = root / PRODUCTION
    if not directory.is_dir():
        return []
    found = []
    for path in sorted(directory.iterdir()):
        candidate = path / MANIFEST_NAME
        if candidate.is_file():
            found.append((path.name, manifest.load(candidate.read_text("utf-8"))))
    return found
