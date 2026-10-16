"""조사 — **Agent 가 아니라 Supervisor 의 절차다.**

## 왜 research Agent 를 두지 않았나

조사에는 기계적 판정 기준이 없다. 「좋은 조사인가」를 실행된 상태나 집합
일치로 확인할 수 없다. 그래서 taxonomy 의 지배 규칙에 따라 Agent 를 두지
않았다. **그렇다고 조사를 없앤 것이 아니다.** 조사는 남되, 판정할 수 있는
것만 판정하는 절차로 남는다 —

    출처가 붙어 있는가          claim 마다 source id 가 있는가 (집합 검사)
    출처의 급이 무엇인가        official > 표준/논문 > 공개 벤치마크 > 블로그
    충돌을 기록했는가           같은 질문에 다른 답이 나온 것을 적었는가
    라이선스를 확인했는가       UNKNOWN 이면 **재사용 경로를 막는다**

이 넷은 전부 결정론적 파이썬이 판정한다. 모델의 자기 신고를 읽지 않는다.

## 출처 우선순위가 필요한 이유

같은 질문에 공식 문서와 블로그가 다르게 답하면 **둘 다 적어 놓고 끝내면
안 된다.** 우선순위가 없으면 나중에 그 조사를 쓰는 쪽이 아무거나 고른다.
급이 다르면 높은 쪽을 택하고 그 사실을 적는다. 급이 같으면 **고르지 않고
미해결로 남긴다** — 임의로 고른 것을 결론처럼 보이게 하지 않는다.

## 라이선스가 여기 있는 이유

조사 산출물이 코드 재사용의 입구다. 출처의 라이선스를 모르는 채로 "이렇게
하면 된다" 가 내려가면, 그 아래 단계에서 복사가 일어난다. 그래서 라이선스가
불분명한 출처는 **관찰(OBSERVED)로만** 인용할 수 있고 REUSED/ADAPTED 경로가
코드 수준에서 막힌다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .artifacts import Artifact, RESEARCH_ARTIFACT

#: 출처의 급. **작을수록 높다.** 순서가 곧 우선순위다.
TIERS: dict[str, int] = {
    #: 만든 곳이 직접 쓴 것. 사양과 동작에 대해서는 이것이 가장 높다.
    "official_docs": 1,
    "official_repo": 1,
    #: 표준 문서와 심사를 거친 논문.
    "standard": 2,
    "peer_reviewed": 2,
    #: 누구나 다시 돌려 볼 수 있는 공개 벤치마크·데이터셋.
    "public_benchmark": 3,
    #: 만든 곳이 쓴 글이지만 사양은 아닌 것 (블로그·발표).
    "vendor_blog": 4,
    #: 제3자의 글. 사실 확인의 **단독 근거로는 쓰지 않는다.**
    "third_party": 5,
    #: 출처를 댈 수 없는 것. 근거가 아니다.
    "unattributed": 6,
}

#: 이 급만으로 받친 claim 은 확인된 것이 아니다.
WEAK_TIER = 5

#: 라이선스를 알 수 없을 때 쓰는 표기. **모르는 것을 permissive 로 세지 않는다.**
UNCLEAR_LICENSE = frozenset(
    {"", "UNKNOWN", "UNLICENSED", "NONE", "SEE LICENSE", "PROPRIETARY",
     "CUSTOM", "ALL RIGHTS RESERVED"})

#: 출처를 어떻게 쓰는가. 앞의 둘은 **코드가 넘어오는** 경로다.
REUSE_METHODS = ("REUSED", "ADAPTED")
CITE_METHODS = ("INSPIRED", "OBSERVED")
USAGE_METHODS = REUSE_METHODS + CITE_METHODS + ("UNKNOWN",)


class ResearchError(ValueError):
    """조사 절차가 거부한 것. **경고가 아니라 거부다.**"""


@dataclass
class Source:
    """조사가 딛고 선 것 하나. Source Ledger 의 한 줄이 된다."""

    id: str
    title: str
    url: str
    tier: str
    #: 실제로 가져온 LICENSE 에 적힌 것. 못 봤으면 UNKNOWN 이다.
    license: str = "UNKNOWN"
    retrieved_at: str = ""
    #: REUSED · ADAPTED · INSPIRED · OBSERVED · UNKNOWN
    usage_method: str = "OBSERVED"
    note: str = ""

    def rank(self) -> int:
        return TIERS.get(self.tier, TIERS["unattributed"])

    def license_is_clear(self) -> bool:
        return self.license.strip().upper() not in UNCLEAR_LICENSE

    def problems(self) -> list[str]:
        out = []
        if self.tier not in TIERS:
            out.append(f"{self.id}: 모르는 출처 급 {self.tier!r}")
        if self.usage_method not in USAGE_METHODS:
            out.append(f"{self.id}: 모르는 사용 방법 {self.usage_method!r}")
        if not self.url.strip():
            out.append(f"{self.id}: 주소가 없다 — 다시 확인할 수 없는 출처다")
        #: **여기가 법적 안전의 잠금 장치다.**
        if self.usage_method in REUSE_METHODS and not self.license_is_clear():
            out.append(
                f"{self.id}: 라이선스가 {self.license!r} 인데 "
                f"{self.usage_method} 로 쓰려 한다 — 확인되지 않은 라이선스의 "
                f"코드·프롬프트는 재사용하지 않는다")
        return out


@dataclass
class Claim:
    """조사가 내놓는 문장 하나. **출처 없이는 존재할 수 없다.**"""

    id: str
    statement: str
    #: 이 문장을 받치는 Source.id 들.
    supported_by: list[str] = field(default_factory=list)
    #: 같은 질문에 다르게 답하는 다른 claim 의 id.
    contradicts: list[str] = field(default_factory=list)


@dataclass
class Conflict:
    """같은 질문에 다른 답이 나온 것. **지우지 않고 적는다.**"""

    between: tuple[str, str]
    #: by_tier | unresolved
    resolution: str
    winner: str = ""
    why: str = ""


def _rank_of(claim: Claim, sources: dict[str, Source]) -> int:
    """claim 을 받치는 **가장 높은** 출처의 급."""
    ranks = [sources[s].rank() for s in claim.supported_by if s in sources]
    return min(ranks) if ranks else TIERS["unattributed"]


def resolve(claims: list[Claim], sources: dict[str, Source]) -> list[Conflict]:
    """충돌을 급으로 가린다. **급이 같으면 고르지 않는다.**"""
    out: list[Conflict] = []
    seen = set()
    for claim in claims:
        for other_id in claim.contradicts:
            pair = tuple(sorted((claim.id, other_id)))
            if pair in seen:
                continue
            seen.add(pair)
            other = next((c for c in claims if c.id == other_id), None)
            if other is None:
                out.append(Conflict(between=pair, resolution="unresolved",
                                    why=f"{other_id} 라는 claim 이 없다"))
                continue
            mine, theirs = _rank_of(claim, sources), _rank_of(other, sources)
            if mine == theirs:
                out.append(Conflict(
                    between=pair, resolution="unresolved",
                    why=f"양쪽 다 {mine}급 출처다 — 급으로는 가릴 수 없다"))
            else:
                winner = claim if mine < theirs else other
                out.append(Conflict(
                    between=pair, resolution="by_tier", winner=winner.id,
                    why=f"{winner.id} 쪽 출처가 더 높다 ({min(mine, theirs)}급 "
                        f"대 {max(mine, theirs)}급)"))
    return out


def conduct(question: str, sources: list[Source], claims: list[Claim],
            producer: str = "supervisor.research") -> Artifact:
    """조사 절차를 돌려 ResearchArtifact 를 만든다.

    **판정할 수 있는 것만 판정한다.** 내용이 옳은지는 여기서 말하지 않는다.
    출처가 붙어 있는지, 급이 무엇인지, 충돌을 적었는지, 라이선스가 재사용을
    허락하는지 — 이 넷만 본다. 어기면 산출물을 만들지 않고 거부한다.
    """
    if not question.strip():
        raise ResearchError("무엇을 조사하는지 적지 않았다")
    if not sources:
        raise ResearchError("출처가 없다 — 이것은 조사가 아니라 인상이다")

    problems: list[str] = []
    by_id: dict[str, Source] = {}
    for source in sources:
        if source.id in by_id:
            problems.append(f"출처 id 가 겹친다: {source.id}")
        by_id[source.id] = source
        problems.extend(source.problems())

    for claim in claims:
        if not claim.supported_by:
            problems.append(f"{claim.id}: 받치는 출처가 없다")
        unknown = [s for s in claim.supported_by if s not in by_id]
        if unknown:
            problems.append(f"{claim.id}: 목록에 없는 출처를 든다 {unknown}")
    if problems:
        raise ResearchError("; ".join(problems))

    conflicts = resolve(claims, by_id)
    #: **약한 근거는 약하다고 적는다.** 숨기면 아래 단계가 사실로 읽는다.
    unresolved = {c.between for c in conflicts if c.resolution == "unresolved"}
    rows = []
    for claim in claims:
        rank = _rank_of(claim, by_id)
        in_conflict = any(claim.id in pair for pair in unresolved)
        if in_conflict:
            status = "CONTESTED"
        elif rank >= WEAK_TIER:
            status = "UNVERIFIED"
        else:
            status = "SUPPORTED"
        rows.append({"id": claim.id, "statement": claim.statement,
                     "supported_by": list(claim.supported_by),
                     "tier": rank, "status": status})

    return Artifact(
        kind=RESEARCH_ARTIFACT,
        producer=producer,
        body={
            "question": question,
            "claims": rows,
            "sources": [{"id": s.id, "title": s.title, "url": s.url,
                         "tier": s.tier, "license": s.license,
                         "usage_method": s.usage_method,
                         "retrieved_at": s.retrieved_at, "note": s.note}
                        for s in sources],
            "conflicts": [{"between": list(c.between),
                           "resolution": c.resolution, "winner": c.winner,
                           "why": c.why} for c in conflicts],
            #: 조사가 **답하지 못한 것**. 비워 두면 아래 단계가 다 답한 줄 안다.
            "open_questions": [
                f"{c.between[0]} vs {c.between[1]}: {c.why}"
                for c in conflicts if c.resolution == "unresolved"],
        },
    )


def reusable(artifact: Artifact) -> list[str]:
    """이 조사에서 **코드를 가져와도 되는** 출처. 나머지는 읽기만 한다."""
    return [s["id"] for s in artifact.body.get("sources", [])
            if s.get("usage_method") in REUSE_METHODS
            and s.get("license", "").strip().upper() not in UNCLEAR_LICENSE]


def ledger_rows(artifact: Artifact) -> list[str]:
    """Source Ledger 에 붙일 줄. **조사와 장부가 갈라지지 않게** 여기서 만든다."""
    rows = []
    for s in artifact.body.get("sources", []):
        rows.append(f"| {s['id']} | {s['title']} | {s['url']} | "
                    f"{s['tier']} | {s['license']} | {s['usage_method']} |")
    return rows
