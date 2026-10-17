"""팀 구성 — **목표를 보고 누구를 부를지 정한다.**

## 왜 고정된 팀이 아닌가

「오타 하나 고쳐라」에 기획자와 디자이너를 부르는 것은 낭비고, 「앱을 새로
만들어라」에 구현자만 부르는 것은 부실이다. 그래서 팀은 목표마다 다시 짠다.

## 부른 이유만큼 **안 부른 이유**도 남긴다

사용자가 보게 되는 것은 결국 "왜 이 사람들인가" 다. 뽑힌 쪽만 보이면 그건
결과지 판단이 아니다. 안 뽑힌 Agent 마다 이유를 남긴다 —

    이번 목표에 필요 없는 일만 한다   /   같은 일을 더 좁은 Agent 가 맡았다
    검증에서 떨어졌다                /   이 기계에서 아직 확인하지 않았다

## 여럿이 같은 capability 를 가지면

**더 좁은 쪽**을 고른다. 권한이 적고, 하는 일이 적은 쪽이다. 무엇이든 할 수
있는 Agent 를 부르는 것은 편하지만, 그 순간 권한 모델이 의미를 잃는다.
"""
from __future__ import annotations

import re
from itertools import combinations

from dataclasses import dataclass, field

from registry.models import PRODUCES

#: 누구나 하는 일. **자리를 따로 만들지 않는다** — 읽기 하나로 사람을 부르면
#: 팀 명단에 같은 사람이 두 번 오른다.
IMPLICIT = ("code.read",)

#: 일의 순서. artifact 가 앞에서 뒤로 넘어가는 차례다.
#: 구현자가 둘이면 **데이터·서버가 먼저다.** 화면은 붙일 것이 있어야 붙는다.
ORDER = (
    # 바탕 → 무엇을 만들지 → 어떻게 보일지 → 구조
    "repo.analyze", "product.plan", "ux.design", "ui.design", "arch.design",
    # 만든다 — 데이터가 먼저, 그다음 서버, 그다음 화면
    "db.migrate", "backend.implement", "code.modify", "frontend.implement",
    "perf.optimize",
    # 확인한다 — 만든 사람이 아닌 사람이
    "test.write", "test.run", "test.mutate",
    "security.review", "supply.review", "quality.review", "a11y.review",
    # 남긴다
    "docs.write", "release.prepare", "deploy.prepare",
)


@dataclass
class Seat:
    """팀의 한 자리. **누가 무엇을 맡고 무엇을 내놓는가.**"""

    capability: str
    agent: object
    produces: str = ""
    why: str = ""
    #: 같은 사람이 같은 산출물로 겸하는 다른 capability. **자리를 또 만들지 않는다.**
    also: list[str] = field(default_factory=list)

    @property
    def agent_id(self) -> str:
        return getattr(self.agent, "agent_id", "?")


@dataclass
class Team:
    seats: list[Seat] = field(default_factory=list)
    #: (agent_id, 왜 안 불렀는가)
    passed_over: list[tuple[str, str]] = field(default_factory=list)
    #: 필요한데 맡을 사람이 없는 일.
    gaps: list[tuple[str, str]] = field(default_factory=list)
    #: 짜는 동안 내린 판단 중 **사람이 알아야 하는 것**.
    #: 지금은 `non_selection_rule` 로 제외한 자리를 적는다 — 조용히 빼면
    #: 왜 그 Agent 가 안 왔는지 아무도 모른다.
    notes: list[str] = field(default_factory=list)

    def members(self) -> list[object]:
        seen, out = set(), []
        for seat in self.seats:
            if seat.agent_id not in seen:
                seen.add(seat.agent_id)
                out.append(seat.agent)
        return out

    def seat_for(self, capability: str) -> Seat | None:
        return next((s for s in self.seats if s.capability == capability), None)

    def has(self, capability: str) -> bool:
        return self.seat_for(capability) is not None


def _rank(agent) -> tuple:
    """좁은 쪽이 앞선다 — 권한 수, capability 수, 이름 순."""
    return (len(agent.permissions), len(agent.capabilities), agent.agent_id)


def excluded_by_rule(agent, context: str) -> str:
    """이 일에 **부르면 안 되는** Agent 인가. manifest 의 금지 규칙을 본다.

    `non_selection_rule` 은 「이럴 때는 나를 부르지 마라」다. 적어 두기만 하고
    선택이 읽지 않으면 그건 문서지 규칙이 아니다. 여기서 읽는다.

    맞추기는 **낱말 단위**다. 규칙에 적힌 낱말이 상황 설명에 그대로 나오면
    해당한다고 본다. 느슨하지만, 느슨한 쪽으로 틀리면 **Agent 를 안 고르고
    gap 으로 남는다** — 잘못 골라 일을 시키는 쪽보다 낫다.
    """
    if not context:
        return ""
    low = context.lower()
    for rule in agent.non_selection_rule or []:
        words = [w for w in re.split(r"[\s,·/()]+", str(rule).lower())
                 if len(w) >= 3]
        if words and all(w in low for w in words[:3]):
            return str(rule)
    return ""


def compose(capabilities: list[str], agents: list, context: str = "", *, key_file=None, key_material=None, minimize_agents=False) -> Team:
    """필요한 capability 목록과 Registry 의 Agent 들로 팀을 짠다.

    `context` 는 이번 목표를 설명하는 말이다. 주면 각 Agent 의
    `non_selection_rule` 을 실제로 적용한다.
    """
    team = Team()
    wanted = [c for c in capabilities if c not in IMPLICIT]
    needed = [c for c in ORDER if c in wanted]
    needed += [c for c in wanted if c not in ORDER]

    if minimize_agents:
        pool = sorted(agents, key=_rank)
        # Exact bounded set-cover: never exponential over an unbounded catalog.
        # Catalog admission limits Desktop to 20 candidates and 32 capabilities.
        if len(pool) > 20:
            raise ValueError('Registry candidate limit exceeded')
        # Cache trust once per pair. Search integer masks, never repeated HMAC
        # inside set-cover combinations or materialized lists of all teams.
        masks=[]
        for a in pool:
            masks.append(sum(1 << index for index,cap in enumerate(needed)
                if a.covers(cap) and a.is_usable(cap,key_file=key_file,key_material=key_material)
                and not excluded_by_rule(a,context)))
        target=0
        for mask in masks:target |= mask
        mandatory=set()
        for index in range(len(needed)):
            holders=[i for i,mask in enumerate(masks) if mask & (1 << index)]
            if len(holders)==1:mandatory.add(holders[0])
        fixed=0
        for i in mandatory:fixed |= masks[i]
        rest=[i for i in range(len(pool)) if i not in mandatory and masks[i] & ~fixed]
        chosen=None
        for count in range(len(rest)+1):
            best=None;best_rank=None
            for group in combinations(rest,count):
                coverage=fixed
                for i in group:coverage |= masks[i]
                if coverage!=target:continue
                indices=sorted(mandatory|set(group))
                rank=(sum(len(pool[i].permissions) for i in indices),
                      sum(pool[i].runtime.get('cost',{}).get('max_micros',0) or 0 for i in indices),
                      tuple(pool[i].agent_id for i in indices))
                if best_rank is None or rank<best_rank:best,best_rank=indices,rank
            if best is not None:
                chosen=set(best);break
        agents=[a for i,a in enumerate(pool) if i in (chosen or set()) or masks[i]==0]

    taken: dict[str, str] = {}     # agent_id -> 이미 맡은 capability
    for cap in needed:
        candidates = [a for a in agents if a.covers(cap)]
        if not candidates:
            team.gaps.append((cap, "이 일을 한다고 선언한 Agent 가 Registry 에 없다"))
            continue
        #: Agent 전체가 통과했다고 모든 팩이 통과한 것은 아니다 —
        #: auth 일을 맡기려면 auth 팩을 본다.
        #: **부르지 말라고 적힌 자리에서는 부르지 않는다.**
        #:
        #: 검증 여부보다 먼저 본다. 「이럴 때는 나를 부르지 마라」는 맞는
        #: 자리인가에 대한 말이지 통과했는가에 대한 말이 아니다. 뒤에 두면
        #: 미검증 Agent 가 «검증이 없다» 로 걸러져, 제외한 진짜 이유가
        #: 기록에서 사라진다.
        blocked = [(a, excluded_by_rule(a, context)) for a in candidates]
        for agent, rule in blocked:
            if rule:
                team.notes.append(
                    f"{cap}: {agent.agent_id} 를 제외했다 — 자기 manifest 가 "
                    f"«{rule}» 일 때는 부르지 말라고 한다")
        candidates = [a for a, rule in blocked if not rule]
        if not candidates:
            team.gaps.append(
                (cap, "후보가 모두 «이럴 때는 부르지 마라» 에 걸렸다"))
            continue
        #: **그 capability 로** 쓸 수 있는지 묻는다.
        usable = [a for a in candidates if a.is_usable(cap, key_file=key_file,key_material=key_material)]
        if not usable:
            why = "; ".join(f"{a.agent_id}: {a.unusable_reason(cap)}"
                            for a in candidates)
            team.gaps.append((cap, f"쓸 수 있는 검증된 Agent 가 없다 ({why})"))
            continue
        pick = sorted(usable, key=_rank)[0]
        #: 이미 앉은 사람이 **같은 산출물로** 이 일도 한다면 자리를 또 만들지
        #: 않는다. 만들면 같은 사람이 같은 것을 두 번 만들게 된다(실측).
        #: 산출물이 다르면 같은 사람이라도 자리를 따로 준다 — 다른 물건이다.
        makes = PRODUCES.get(cap, "")
        held = next((seat for seat in team.seats
                     if seat.agent.covers(cap)
                     and seat.agent.is_usable(cap,key_file=key_file,key_material=key_material)
                     and not excluded_by_rule(seat.agent,context)
                     and (makes == "" or seat.produces == makes)), None)
        if held is not None:
            held.also.append(cap)
            continue
        others = [a.agent_id for a in usable if a.agent_id != pick.agent_id]
        why = (f"이 목표에 {cap} 가 필요하다. 검증을 통과한 후보 "
               f"{len(usable)}명 중 권한이 가장 좁다 "
               f"(권한 {len(pick.permissions)}개: {', '.join(pick.permissions)})")
        if others:
            why += f" — {', '.join(others)} 보다 좁다"
        team.seats.append(Seat(capability=cap, agent=pick,
                               produces=PRODUCES.get(cap, ""), why=why))
        taken.setdefault(pick.agent_id, cap)

    chosen_ids = {s.agent_id for s in team.seats}
    for agent in sorted(agents, key=lambda a: a.agent_id):
        if agent.agent_id in chosen_ids:
            continue
        overlap = sorted(set(agent.capabilities) & set(needed))
        if not agent.is_usable(key_file=key_file,key_material=key_material):
            reason = agent.unusable_reason()
        elif not overlap:
            reason = (f"이번 목표에 필요 없는 일만 한다 "
                      f"({', '.join(agent.capabilities)})")
        else:
            holders = {c: team.seat_for(c).agent_id for c in overlap
                       if team.seat_for(c)}
            reason = (f"같은 일({', '.join(overlap)})을 더 좁은 Agent 가 맡았다"
                      + (f" — {', '.join(sorted(set(holders.values())))}"
                         if holders else ""))
        team.passed_over.append((agent.agent_id, reason))
    return team
