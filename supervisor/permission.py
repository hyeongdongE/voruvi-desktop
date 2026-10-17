"""권한 결정 — **역할 이름이 아니라 이번 작업에 맞춰 준다.**

## 규칙

    1. Agent 가 요구한 것 ∩ 이 작업에 필요한 것   → 준다
    2. 그 밖의 것                                  → 주지 않는다
    3. human_only 로 표시된 것                      → 사람이 승인해야 한다

2번이 핵심이다. Registry 에 Edit 권한이 적혀 있어도, **이번 작업이 읽기만
필요하면 Edit 를 주지 않는다.** 같은 Agent 라도 맡기는 일에 따라 권한이
달라져야 한다는 것이 이 제품의 주장이다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from registry.models import HUMAN_ONLY_PERMISSIONS

#: capability 가 실제로 필요로 하는 도구.
NEEDS = {
    "repo.analyze": {"Read", "Glob", "Grep"},
    "code.read": {"Read", "Glob", "Grep"},
    "code.modify": {"Read", "Glob", "Grep", "Edit", "Write"},
    "test.write": {"Read", "Glob", "Edit", "Write"},
    "test.run": {"Read", "Glob", "Bash"},
    "security.review": {"Read", "Glob", "Grep"},
    "quality.review": {"Read", "Glob", "Grep"},
    "deploy.prepare": {"Read", "Glob", "Bash"},
    #: 기획·설계는 **읽고 정할 뿐** 고치지 않는다. 산출물은 대화로 돌아온다.
    "product.plan": {"Read", "Glob", "Grep"},
    "ux.design": {"Read", "Glob", "Grep"},
    "ui.design": {"Read", "Glob", "Grep"},
    "frontend.implement": {"Read", "Glob", "Grep", "Edit", "Write"},
    "backend.implement": {"Read", "Glob", "Grep", "Edit", "Write"},
    # ---- 범용 확장 ----
    #: 구조를 **정하는** 일이지 고치는 일이 아니다.
    "arch.design": {"Read", "Glob", "Grep"},
    #: 마이그레이션만 쓴다. 어디를 쓸 수 있는지는 write_scope 가 좁힌다.
    #: Bash 가 필요한 이유 — up/down 을 **실제로 돌려 봐야** schema_before/after
    #: 와 down_log 가 나온다. 돌려 보지 않은 마이그레이션은 증거가 아니다.
    "db.migrate": {"Read", "Glob", "Grep", "Edit", "Write", "Bash"},
    #: 사각을 **보고**한다. 시험을 고치지 않는다 — 고치면 자기 채점이 된다.
    "test.mutate": {"Read", "Glob", "Grep"},
    "supply.review": {"Read", "Glob", "Grep"},
    "a11y.review": {"Read", "Glob", "Grep"},
    #: 재려면 돌려 봐야 한다.
    "perf.optimize": {"Read", "Glob", "Grep", "Edit", "Write", "Bash"},
    #: 문서의 명령이 실제로 도는지 확인하려면 돌려 봐야 한다.
    "research.market": {"Read", "WebSearch", "WebFetch"},
    "presentation.create": {"Read", "Write"},
    "docs.write": {"Read", "Glob", "Grep", "Edit", "Write", "Bash"},
    #: 빌드·패키징을 실제로 해 봐야 준비됐다고 말할 수 있다.
    "release.prepare": {"Read", "Glob", "Grep", "Edit", "Write", "Bash"},
}


@dataclass
class Grant:
    """이번 실행에 실제로 주는 권한."""

    allowed: list[str]
    withheld: list[str] = field(default_factory=list)
    needs_human: list[str] = field(default_factory=list)
    why: str = ""

    def render(self) -> str:
        out = f"허용: {', '.join(self.allowed) or '(없음)'}"
        if self.withheld:
            out += f" / 주지 않음: {', '.join(self.withheld)}"
        if self.needs_human:
            out += f" / 사람 승인 필요: {', '.join(self.needs_human)}"
        return out


def decide(agent, capabilities: list[str]) -> Grant:
    """이번 작업에서 이 Agent 에게 줄 권한."""
    needed: set[str] = set()
    for cap in capabilities:
        if agent.covers(cap):
            needed |= NEEDS.get(cap, set())

    requested = set(agent.permissions)
    allowed = sorted(requested & needed)
    withheld = sorted(requested - needed)
    human = [p for p in agent.human_only if p in HUMAN_ONLY_PERMISSIONS]

    why = ("이번 작업에 필요한 것만 준다"
           if not withheld
           else f"요구한 것 중 이번 작업에 쓰이지 않는 {len(withheld)}개는 뺐다")
    return Grant(allowed=allowed, withheld=withheld, needs_human=human, why=why)
