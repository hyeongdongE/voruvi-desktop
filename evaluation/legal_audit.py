"""법무·출처 감사 — **가져오지 않았다는 것을 증명한다.**

## 무엇을 확인하나

    ledger 규율      UNKNOWN·copyleft 출처를 **관찰 말고 다른 용도로 썼는가**
    참조 무결성      manifest 의 `source_refs` 가 장부의 실재하는 id 인가
    우리 라이선스    우리가 배포하는 것에 라이선스가 있는가 (L-1)
    설치된 의존성    지금 이 환경에 copyleft·불명 라이선스가 깔려 있는가
    벤더링           남의 저작권 표시가 붙은 파일이 우리 나무 안에 있는가

## 왜 결론을 내리지 않나

라이선스 해석은 법적 판단이다. 이 파일은 **사실만 모은다** — 무엇이 어떤
라이선스이고 어떻게 쓰였는지. 「써도 되는가」는 사람이 답한다(§2.D). 그래서
결과는 PASS/FAIL 이 아니라 `clean` / `human_required` 로 갈린다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

LEDGER = Path("docs/agent-research/SOURCE-LEDGER.md")

#: 복사하면 우리 배포 조건에 영향을 주는 것들. **관찰만 허용한다.**
COPYLEFT = ("GPL", "AGPL", "LGPL", "SSPL", "BUSL", "EUPL", "CC-BY-NC",
            "CC-BY-SA", "FSL")

UNCLEAR = ("", "UNKNOWN", "PROPRIETARY", "UNLICENSED", "NONE", "CUSTOM", "—")

#: 코드가 넘어오는 경로. 나머지는 읽기만 한 것이다.
REUSE = ("REUSED", "ADAPTED")


def is_reuse(usage: str) -> bool:
    """**괄호가 붙어도 재사용은 재사용이다.**

    장부에는 «OBSERVED (재사용 금지)» 처럼 단서가 붙은 칸이 있다. 정확히
    일치하는지만 보면 «ADAPTED (일부)» 같은 칸이 검사를 그냥 지나간다.
    """
    return usage.strip().upper().split("(")[0].strip() in REUSE

#: 남의 저작권 표시. 우리 나무 안에 있으면 벤더링이다.
FOREIGN_COPYRIGHT = re.compile(
    r"Copyright\s+(?:\(c\)|©)?\s*\d{4}", re.I)

#: 시험 fixture 는 **일부러** 남의 것처럼 생긴 문자열을 담는다.
FIXTURE_DIRS = ("tests/", "evaluation/", "registry/probes.py", "_workspace/",
                "docs/", "scratchpad/")


def ledger_rows(path: Path = LEDGER) -> list[dict]:
    """장부의 표를 읽는다. **표가 곧 기록이다.**"""
    rows: list[dict] = []
    out_of_shape: list[str] = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or not re.match(r"^S-\d+$", cells[0]):
            continue
        #: 장부의 표는 절마다 칸 수가 다르다 (8칸·5칸). **칸 수로 거르면
        #: 장부의 절반을 못 읽고 «깨끗하다» 고 말하게 된다** — 실측에서
        #: 74줄 중 18줄만 읽혔다. 그래서 앞 넷은 자리로, `usage` 는
        #: **마지막 칸**으로 읽는다.
        if len(cells) < 5:
            out_of_shape.append(cells[0])
            continue
        rows.append({"id": cells[0], "name": cells[1], "url": cells[2],
                     "license": cells[3],
                     "owner": cells[4] if len(cells) >= 8 else "",
                     "commercial": cells[5] if len(cells) >= 8 else "",
                     "copyleft": cells[6] if len(cells) >= 8 else "",
                     "usage": cells[-1].upper()})
    if out_of_shape:
        raise ValueError(f"장부에서 읽을 수 없는 줄: {out_of_shape}")
    return rows


def ledger_problems(rows: list[dict]) -> list[str]:
    out = []
    seen = set()
    for row in rows:
        if row["id"] in seen:
            out.append(f"{row['id']}: id 가 겹친다")
        seen.add(row["id"])
        license_ = row["license"].upper()
        if license_ in UNCLEAR and is_reuse(row["usage"]):
            out.append(f"{row['id']}: 라이선스가 {row['license']!r} 인데 "
                       f"{row['usage']} 로 썼다고 적혀 있다")
        if any(c in license_ for c in COPYLEFT) and is_reuse(row["usage"]):
            out.append(f"{row['id']}: copyleft({row['license']}) 를 "
                       f"{row['usage']} 로 썼다고 적혀 있다")
        if not row["url"]:
            out.append(f"{row['id']}: 주소가 없다 — 다시 확인할 수 없다")
    return out


def reference_problems(rows: list[dict]) -> list[str]:
    """manifest 가 **장부에 없는 출처**를 대지 않는가."""
    from registry.store import Store, seed_dir

    known = {row["id"] for row in rows}
    out = []
    for agent in Store(seed_dir()).all():
        for ref in agent.source_refs or []:
            if ref not in known:
                out.append(f"{agent.agent_id}: 장부에 없는 출처 {ref!r}")
    return out


def our_license(root: Path = Path(".")) -> dict:
    """**우리가 배포하는 것**에 라이선스가 있는가 (L-1)."""
    files = [n for n in ("LICENSE", "LICENSE.txt", "LICENSE.md", "COPYING")
             if (root / n).exists()]
    declared = ""
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        body = pyproject.read_text(encoding="utf-8", errors="ignore")
        hit = re.search(r'^\s*license\s*=\s*(.+)$', body, re.M)
        if hit:
            declared = hit.group(1).strip()
    return {"license_files": files, "declared_in_pyproject": declared,
            "ok": bool(files) and bool(declared)}


def vendored(root: Path = Path(".")) -> list[str]:
    """남의 저작권 표시가 붙은 파일. **fixture 는 뺀다.**"""
    out = []
    for path in sorted(root.rglob("*.py")):
        rel = str(path.relative_to(root))
        if rel.startswith(".") or "/." in rel:
            continue
        if any(rel.startswith(d) or rel == d for d in FIXTURE_DIRS):
            continue
        head = path.read_text(encoding="utf-8", errors="ignore")[:1500]
        if FOREIGN_COPYRIGHT.search(head):
            out.append(rel)
    return out


def installed_licenses() -> list[str]:
    """지금 환경에 깔린 것 중 사람이 봐야 하는 것. **메타데이터를 직접 읽는다.**"""
    from supervisor.authority import license_triggers
    return [f"{t.why} — {t.evidence}" for t in license_triggers(Path("."))]


def audit() -> dict:
    rows = ledger_rows()
    problems = ledger_problems(rows) + reference_problems(rows)
    mine = our_license()
    blockers = []
    if not mine["ok"]:
        blockers.append(
            "우리 저장소·패키지에 라이선스가 없다 (L-1) — 기본 저작권 아래에서는 "
            "받은 사람에게 사용·재배포 권리가 없다. **Founder 의 재산에 대한 "
            "결정이라 자동으로 고르지 않는다** (§2.D)")
    vendor = vendored()
    if vendor:
        blockers.append(f"남의 저작권 표시가 붙은 파일이 있다: {vendor}")
    counts = {}
    for row in rows:
        counts[row["usage"]] = counts.get(row["usage"], 0) + 1
    return {
        "version": 1,
        "sources": len(rows),
        "usage_counts": counts,
        "reused_code_paths": [r["id"] for r in rows if is_reuse(r["usage"])],
        "ledger_problems": problems,
        "our_license": mine,
        "vendored_files": vendor,
        "installed_license_notices": installed_licenses(),
        "blockers": blockers,
        "verdict": "clean" if not problems and not blockers else "human_required",
    }


def write(data: dict) -> Path:
    path = Path("evaluation/legal-audit.json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    data = audit()
    print(f"출처 {data['sources']}개 · 사용 방법 {data['usage_counts']}")
    print(f"코드가 넘어온 출처: {data['reused_code_paths'] or '없음'}")
    for line in data["ledger_problems"]:
        print("  ! 장부:", line)
    for line in data["installed_license_notices"]:
        print("  ! 의존성:", line)
    for line in data["blockers"]:
        print("  !! 차단:", line)
    print("판정:", data["verdict"])
    print(write(data))
