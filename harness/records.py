"""Evolution 기록 읽기 — 판정하지 않고 해석만 한다.

## 왜 evolve.py 가 아니라 여기인가

`harness/evolve.py` 는 Trusted Harness Core 다. 무엇을 승격할지 **결정하는** 코드라
경계 안에 있고, 에이전트가 고칠 수 없다.

이 파일은 이미 내려진 판정을 **읽어서 보여주는** 일만 한다. 게이트를 갖지 않으므로
경계 밖에 있어도 안전하다. 승격 여부를 바꿀 수 있는 코드는 여기에 두지 마라 —
두는 순간 이 파일도 경계 안으로 들어가야 한다.

## 상태 해석

`evolution/promoted/` 안에 "게이트는 통과했지만 아직 활성 영역에 적용되지 않은 것"과
"실제로 적용된 것"이 함께 있다. 파일 위치로는 구분되지 않고 `applied` 필드로 갈린다.
`status` 필드는 나중에 추가돼서 예전 기록에는 없다 — 그래서 유도가 필요하다.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import evolve


def status_of(payload: dict) -> str:
    """기록의 상태. 예전 기록에는 `status` 가 없으므로 기존 필드에서 유도한다.

    파일을 다시 쓰지 않고도 예전 기록을 읽을 수 있어야 한다 — 기록을 손대는 것은
    이력을 바꾸는 것이고, 읽는 쪽에서 해석하면 될 일이다.
    """
    if payload.get("status") in evolve.PROMOTION_STATES:
        return payload["status"]
    if payload.get("rolled_back"):
        return evolve.ROLLED_BACK
    if payload.get("applied"):
        return evolve.APPLIED
    if payload.get("verdict") == "promote":
        # 게이트는 통과했으나 활성 영역에 적용되지 않았다
        return evolve.APPROVED
    if payload.get("verdict") == "reject":
        return evolve.REJECTED
    return evolve.EVALUATED


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def decisions(root: Path) -> list[tuple[str, dict]]:
    """판정 기록 전부. (상태, 내용) 쌍으로 돌려준다."""
    found = []
    for stage in ("promoted", "rejected"):
        directory = evolve.evolution_dir(root) / stage
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            payload = load(path)
            found.append((status_of(payload), payload))
    return found


def applied(root: Path) -> list[dict]:
    """실제로 활성 영역에 적용된 것만."""
    return [p for status, p in decisions(root) if status == evolve.APPLIED]
