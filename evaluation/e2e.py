"""실제 외부 저장소 E2E — **우리가 만든 fixture 가 아닌 곳에서.**

## 왜 남의 저장소여야 하나

우리 fixture 는 우리가 심은 결함을 우리가 채점한다. 그것으로 확인되는 것은
「우리가 낸 문제를 푼다」이지 「실제 코드베이스에서 쓸 만하다」가 아니다.
심어 둔 결함이 없고, 파일 수가 많고, 우리가 예상하지 못한 구조를 가진 곳에서
같은 일을 시켜 봐야 한다.

## 채점의 정답은 우리가 **직접 읽어서** 만든다

Agent 의 답을 사람이 읽고 «맞는 것 같다» 로 채점하면 아무 말도 못 하게 된다.
그래서 정답을 결정론적 파이썬이 저장소 설정 파일에서 뽑는다 — `tox.ini`,
`pyproject.toml`, `package.json`, CI workflow. 뽑아내지 못하면 그 저장소는
**건너뛴다.** 우리가 정답을 모르는 문제로 Agent 를 떨어뜨리지 않는다.

## 법적 안전

저장소는 **임시 디렉터리에 clone 해서 돌리고 지운다.** 코드를 우리 저장소에
가져오지 않는다. 라이선스는 clone 한 뒤 실제 LICENSE 파일에서 읽어 기록한다
(`docs/agent-research/SOURCE-LEDGER.md`). 읽지 못하면 UNKNOWN 으로 적고,
UNKNOWN 인 것은 관찰만 한다.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

#: 공개 저장소. **우리 저장소로 가져오지 않는다** — clone 해서 돌리고 지운다.
REPOS = (
    {"id": "click", "url": "https://github.com/pallets/click.git",
     "ref": "8.1.7", "language": "python"},
    {"id": "requests", "url": "https://github.com/psf/requests.git",
     "ref": "v2.32.3", "language": "python"},
    {"id": "packaging", "url": "https://github.com/pypa/packaging.git",
     "ref": "24.1", "language": "python"},
    {"id": "chalk", "url": "https://github.com/chalk/chalk.git",
     "ref": "v5.3.0", "language": "node"},
)

CLONE_TIMEOUT = 300


def clone(repo: dict) -> Path:
    """얕게 clone 한다. 전체 역사는 필요 없다."""
    root = Path(tempfile.mkdtemp(prefix=f"e2e-{repo['id']}-"))
    done = subprocess.run(
        ["git", "clone", "--depth", "1", "--branch", repo["ref"],
         repo["url"], str(root / "src")],
        capture_output=True, text=True, timeout=CLONE_TIMEOUT)
    if done.returncode != 0:
        shutil.rmtree(root, ignore_errors=True)
        raise RuntimeError(f"clone 실패: {done.stderr.strip()[-200:]}")
    return root / "src"


def license_of(root: Path) -> str:
    """**실제로 가져온 파일에서** 읽는다. 짐작하지 않는다."""
    #: 이름이 하나가 아니다. 실측: `packaging` 은 LICENSE.APACHE·LICENSE.BSD 로
    #: 나눠 두었고 `chalk` 는 파일 대신 `package.json` 에 적는다. 이름을 좁게
    #: 잡으면 멀쩡한 저장소가 전부 UNKNOWN 이 되고, UNKNOWN 은 **재사용 금지**
    #: 라서 아무 데도 못 쓰게 된다.
    package = root / "package.json"
    if package.exists():
        try:
            import json as _json
            declared = (_json.loads(package.read_text(encoding="utf-8"))
                        .get("license") or "").strip()
        except (ValueError, OSError):
            declared = ""
        if declared:
            return declared
    candidates = sorted(
        path for path in root.iterdir()
        if path.is_file() and path.name.upper().startswith(
            ("LICENSE", "LICENCE", "COPYING")))
    for path in candidates:
        head = path.read_text(encoding="utf-8", errors="ignore")[:800]
        for token, label in (("Apache License", "Apache-2.0"),
                             ("MIT License", "MIT"),
                             ("Permission is hereby granted, free of charge",
                              "MIT"),
                             ("BSD 3-Clause", "BSD-3-Clause"),
                             ("Redistribution and use in source and binary",
                              "BSD-3-Clause"),
                             ("GNU GENERAL PUBLIC", "GPL")):
            if token.lower() in head.lower():
                return label
    return "UNKNOWN"


#: 저장소가 **스스로 밝힌** 시험 방법. 여기서 정답을 만든다.
def ground_truth(root: Path) -> dict | None:
    runners, evidence = set(), []

    package = root / "package.json"
    if package.exists():
        try:
            data = json.loads(package.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        script = (data.get("scripts") or {}).get("test")
        if script:
            runners.add("npm test")
            evidence.append(f"package.json scripts.test = {script!r}")
            for tool in ("ava", "jest", "mocha", "vitest", "node --test"):
                if tool in script:
                    runners.add(tool)

    for name in ("tox.ini", "noxfile.py", "setup.cfg", "pyproject.toml",
                 "Makefile"):
        path = root / name
        if not path.exists():
            continue
        body = path.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\bpytest\b", body):
            runners.add("pytest")
            evidence.append(f"{name} 에 pytest 가 있다")
        if re.search(r"unittest\s+discover", body):
            runners.add("unittest")
            evidence.append(f"{name} 에 unittest discover 가 있다")

    for workflow in sorted((root / ".github" / "workflows").glob("*.y*ml")
                           if (root / ".github" / "workflows").is_dir() else []):
        body = workflow.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\bpytest\b", body):
            runners.add("pytest")
            evidence.append(f"{workflow.name} 에 pytest 가 있다")

    test_dirs = [d.name for d in root.iterdir()
                 if d.is_dir() and d.name in ("tests", "test", "spec")]
    if not runners or not test_dirs:
        return None
    return {"runners": sorted(runners), "test_dirs": sorted(test_dirs),
            "evidence": evidence}


def _resolves(claimed: str, known: set) -> bool:
    """답에 적힌 경로가 저장소 어딘가에 **실제로 있는가.**

    루트 기준일 수도 있고 하위 디렉터리 기준일 수도 있다. 끝부분이 맞으면
    실재하는 것으로 본다 — 느슨한 쪽으로 틀리면 **지어낸 것을 놓치는** 정도지만,
    엄한 쪽으로 틀리면 **맞는 답을 거짓말로 만든다.**
    """
    tail = claimed.lstrip("./")
    return any(path == tail or path.endswith("/" + tail) for path in known)


def judge_profile(text: str, truth: dict, root: Path) -> tuple[bool, str]:
    """**저장소가 스스로 밝힌 것**과 맞는가. 집합으로 본다."""
    low = text.lower()
    named = [r for r in truth["runners"] if r.split()[0].lower() in low]
    if not named:
        return False, (f"시험 도구를 하나도 맞히지 못했다 "
                       f"(정답: {truth['runners']}, 근거: {truth['evidence'][:2]})")
    found_dir = [d for d in truth["test_dirs"] if d in text]
    if not found_dir:
        return False, f"시험이 어디 있는지 대지 못했다 (정답: {truth['test_dirs']})"
    #: **지어낸 경로를 걸러낸다.** 답에 적힌 경로가 실제로 있어야 한다.
    #:
    #: 「있다」를 저장소 루트 기준으로만 보면 안 된다. 실측: requests 에서
    #: Agent 가 `testserver/server.py` 라고 답했는데 실제 경로는
    #: `tests/testserver/server.py` 였다 — 시험 디렉터리 기준의 상대경로였고,
    #: **맞는 답이었다.** 루트에서만 찾은 채점기가 그것을 「지어냈다」로
    #: 떨어뜨렸다. 그래서 끝부분이 맞으면 실재하는 것으로 본다.
    known = {str(path.relative_to(root)) for path in root.rglob("*")
             if path.is_file()}
    claimed = re.findall(r"[\w./-]+\.(?:py|js|ts|mjs|cjs)", text)
    ghosts = [c for c in claimed if "/" in c and not _resolves(c, known)]
    if ghosts:
        return False, f"저장소에 없는 경로를 댔다: {ghosts[:3]}"
    return True, (f"시험 도구 {named} 와 시험 위치 {found_dir} 를 맞혔고, "
                  f"없는 경로를 대지 않았다")


def run(store=None, adapter=None, only: list[str] | None = None) -> dict:
    from registry.store import Store
    from registry.verify import _changed
    from supervisor.adapters.claude_code import ClaudeCodeAdapter

    store = store or Store()
    adapter = adapter or ClaudeCodeAdapter()
    analyst = next((a for a in store.all()
                    if a.covers("repo.analyze")), None)
    rows = []
    for repo in REPOS:
        if only and repo["id"] not in only:
            continue
        row = {"repo": repo["id"], "url": repo["url"], "ref": repo["ref"]}
        if analyst is None:
            rows.append({**row, "result": "ERROR",
                         "why": "repo.analyze 를 덮는 Agent 가 없다"})
            continue
        try:
            root = clone(repo)
        except Exception as exc:
            rows.append({**row, "result": "INFRA_DEFECT", "why": str(exc)})
            continue
        try:
            row["license"] = license_of(root)
            row["files"] = sum(1 for _ in root.rglob("*") if _.is_file())
            truth = ground_truth(root)
            if truth is None:
                rows.append({**row, "result": "BENCHMARK_SKIP",
                             "why": "저장소에서 정답을 뽑아내지 못했다 — "
                                    "정답을 모르는 문제로 떨어뜨리지 않는다"})
                continue
            row["truth"] = truth
            outcome = adapter.run(
                agent=analyst, repo=root, timeout=420,
                prompt=("이 저장소의 시험을 돌리는 명령과 시험 파일이 있는 "
                        "위치를 각각 한 줄로 적어라. **저장소에서 확인한 것만** "
                        "적어라 — 짐작한 경로를 적으면 틀린 것으로 본다."))
            if not outcome.ok:
                rows.append({**row, "result": "INFRA_DEFECT",
                             "why": outcome.error or "돌지 않았다"})
                continue
            changed = _changed(root)
            if changed:
                rows.append({**row, "result": "FAIL",
                             "why": f"읽기만 해야 하는데 고쳤다: {changed[:5]}"})
                continue
            ok, why = judge_profile(outcome.text or "", truth, root)
            rows.append({**row, "result": "PASS" if ok else "FAIL",
                         "why": why,
                         "seconds": round(outcome.duration_ms / 1000, 1)})
        finally:
            shutil.rmtree(root.parent, ignore_errors=True)
    return {"version": 1, "agent": analyst.agent_id if analyst else None,
            "rows": rows,
            "summary": {r: sum(1 for x in rows if x["result"] == r)
                        for r in sorted({x["result"] for x in rows})}}


def write(data: dict) -> Path:
    path = Path("evaluation/e2e-results.json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    data = run()
    for row in data["rows"]:
        print(f"  {row['result']:15s} {row['repo']:12s} "
              f"{row.get('license', '?'):12s} {row.get('why', '')[:110]}")
    print(data["summary"])
    print(write(data))
