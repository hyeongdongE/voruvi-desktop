"""Agent 끼리 책임이 겹치는가 — **기계로 센다.**

Agent 가 늘어나면 「비슷한 것이 둘」이 조용히 생긴다. 사람이 목록을 눈으로
훑어 찾는 대신 다섯 축을 겹쳐 보고 후보를 **기록**한다.

    primary capability · input artifact · output artifact · permission · 판정자

**자동으로 합치거나 나누지 않는다.** 벤치마크와 coverage 결과까지 보고 정한다 —
겹쳐 보인다는 것과 쓸모가 없다는 것은 다른 말이다.
"""
from __future__ import annotations

from dataclasses import dataclass

#: 이 축들이 이만큼 같으면 후보로 올린다. 수치는 문턱이지 판결이 아니다.
MERGE_AT = 0.80
SPLIT_AXES = 3


@dataclass
class Overlap:
    kind: str            # MERGE_CANDIDATE | SPLIT_CANDIDATE
    subjects: tuple
    score: float
    why: str

    def render(self) -> str:
        who = " ↔ ".join(self.subjects)
        return f"[{self.kind}] {who} ({self.score:.0%}) — {self.why}"


def _axes(agent) -> dict:
    return {
        "capability": set(agent.capabilities) - {"code.read"},
        "input": set(agent.input_contract or []),
        "output": {agent.output_contract} if agent.output_contract else set(),
        "permission": set(agent.permissions),
    }


def _same(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))


def merge_candidates(agents: list) -> list[Overlap]:
    """둘이 **대부분 같은가.** 같으면 둘을 둘 이유를 대야 한다."""
    out = []
    for i, first in enumerate(agents):
        for second in agents[i + 1:]:
            one, two = _axes(first), _axes(second)
            scores = {k: _same(one[k], two[k]) for k in one}
            overall = sum(scores.values()) / len(scores)
            if overall >= MERGE_AT:
                same = [k for k, v in scores.items() if v >= 0.9]
                out.append(Overlap(
                    "MERGE_CANDIDATE", (first.agent_id, second.agent_id),
                    overall, f"{', '.join(same)} 이(가) 거의 같다"))
    return out


def split_candidates(agents: list) -> list[Overlap]:
    """하나 안에 **너무 다른 것들이 섞였는가.**

    산출물이 여럿이거나, 읽기와 쓰기를 겸하면서 검토까지 하거나, 위험도가
    다른 일을 함께 맡으면 나눌 후보다.
    """
    from .models import PRODUCES
    out = []
    for agent in agents:
        reasons = []
        caps = set(agent.capabilities) - {"code.read"}
        makes = {PRODUCES[c] for c in caps if c in PRODUCES}
        if len(makes) > 1:
            reasons.append(f"산출물이 {len(makes)}종 ({', '.join(sorted(makes))})")
        reviews = caps & {"security.review", "quality.review", "a11y.review",
                          "test.mutate", "supply.review"}
        writes = caps & {"code.modify", "backend.implement", "frontend.implement",
                         "db.migrate", "perf.optimize", "test.write",
                         "docs.write", "release.prepare"}
        if reviews and writes:
            reasons.append("검토와 수정을 함께 한다")
        if len(caps) >= 6:
            reasons.append(f"capability 가 {len(caps)}개로 많다")
        if len(reasons) >= SPLIT_AXES - 1 and reasons:
            out.append(Overlap("SPLIT_CANDIDATE", (agent.agent_id,),
                               min(1.0, len(reasons) / 3), " · ".join(reasons)))
    return out


def report(agents: list) -> list[Overlap]:
    return merge_candidates(agents) + split_candidates(agents)
