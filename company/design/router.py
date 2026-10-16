"""Reference Router — 무엇을 만드는지 먼저 정하고, 필요한 곳만 본다.

## 왜 라우터가 필요한가

Design Lead 가 매번 모든 참고처를 뒤지면 두 가지가 나빠진다. 비용이 늘고,
**대시보드를 만들면서 랜딩 페이지를 참고하게 된다.** 어울리지 않는 것을
섞으면 화면마다 언어가 달라진다.

그래서 작업 종류를 먼저 분류하고 그에 맞는 곳만 연다.

    PRODUCT_UI          -> SaaSUI      + 내부 규칙   (웹 / SaaS 제품)
    PRODUCT_UI_MOBILE   -> UIguana     + 내부 규칙   (모바일 앱)
    LANDING_PAGE        -> Lapa Ninja  + 내부 규칙
    MARKETING_PAGE      -> Lapa Ninja  + 내부 규칙
    CREATIVE_LANDING    -> Lapa Ninja  + 내부 규칙   (필요할 때만 Codrops)
    MOTION              -> Codrops     + Anime.js   (모션 예산 별도)
    DESIGN_SYSTEM       -> 우리 시스템 + shadcn + 내부 규칙   (외부 참고 없음)

금지: 제품 화면에 Lapa Ninja 나 Codrops 를 자동으로 붙이지 않는다. 랜딩의
언어와 제품의 언어는 다르고, 섞으면 화면마다 인상이 달라진다.

`DESIGN_SYSTEM` 에 외부 참고처가 없는 것은 의도다. 시스템을 정하는 일은
남의 사례를 보는 일이 아니라 이미 가진 것을 정리하는 일이다.

## 예산은 외부에만 건다

    MAX_REFERENCE_SOURCES_PER_TASK = 2
    MAX_REFERENCES_PER_TASK        = 3

내부 규칙(WCAG, 우리 디자인 시스템)은 "골라 온 사례" 가 아니라 항상 적용되는
기준이므로 예산에 넣지 않는다. 예산이 막는 것은 **밖에서 20개를 긁어 오는
일**이다.

부족하면 더 찾자고 제안할 수는 있다. 자동으로 늘리지는 않는다.

## 원본은 여기서 끝난다

`route()` 가 돌려주는 것은 `ReferenceDigest` 뿐이다. 원문(`RawReference.body`)
은 압축 후 버려진다 — 다음 단계 Context 로 넘어가지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..contracts import reference as reference_contract
from . import motion, sources

# ------------------------------------------------------------ Task Type

#: 웹 / SaaS 제품 화면. 이 저장소의 기본값이다.
PRODUCT_UI = "PRODUCT_UI"
#: 모바일 앱 화면. 참고처가 다르다.
PRODUCT_UI_MOBILE = "PRODUCT_UI_MOBILE"
LANDING_PAGE = "LANDING_PAGE"
MARKETING_PAGE = "MARKETING_PAGE"
CREATIVE_LANDING = "CREATIVE_LANDING"
MOTION = "MOTION"
DESIGN_SYSTEM = "DESIGN_SYSTEM"

TASK_TYPES = (PRODUCT_UI, PRODUCT_UI_MOBILE, LANDING_PAGE, MARKETING_PAGE,
              CREATIVE_LANDING, MOTION, DESIGN_SYSTEM)

#: 한 작업에서 열 수 있는 **외부** 참고처 수.
MAX_REFERENCE_SOURCES_PER_TASK = 2
#: 한 작업에서 가져올 수 있는 레퍼런스 수.
MAX_REFERENCES_PER_TASK = 3
#: 모션은 더 좁게 본다. 참고가 많을수록 장식이 늘기 때문이다.
MAX_MOTION_REFERENCES_PER_TASK = 2

#: 작업 종류 -> (외부 참고처, 내부 기준)
ROUTES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    PRODUCT_UI: ((sources.SAASUI,), (sources.LOCAL_RULES,)),
    PRODUCT_UI_MOBILE: ((sources.UIGUANA,), (sources.LOCAL_RULES,)),
    LANDING_PAGE: ((sources.LAPA_NINJA,), (sources.LOCAL_RULES,)),
    MARKETING_PAGE: ((sources.LAPA_NINJA,), (sources.LOCAL_RULES,)),
    CREATIVE_LANDING: ((sources.LAPA_NINJA,), (sources.LOCAL_RULES,)),
    MOTION: ((sources.CODROPS,), (sources.ANIMEJS, sources.LOCAL_RULES)),
    DESIGN_SYSTEM: ((), (sources.COMPANY_SYSTEM, sources.SHADCN,
                         sources.LOCAL_RULES)),
}

#: 필요할 때만 덧붙일 수 있는 곳. 자동으로 붙지 않는다.
#: 제품 화면(PRODUCT_UI / PRODUCT_UI_MOBILE)에는 아무것도 덧붙일 수 없다.
OPTIONAL: dict[str, tuple[str, ...]] = {
    CREATIVE_LANDING: (sources.CODROPS,),
}

#: 작업 종류 -> digest 에 적히는 reference_type
REFERENCE_TYPE = {
    PRODUCT_UI: reference_contract.PRODUCT_UI,
    PRODUCT_UI_MOBILE: reference_contract.PRODUCT_UI,
    LANDING_PAGE: reference_contract.LANDING,
    MARKETING_PAGE: reference_contract.MARKETING,
    CREATIVE_LANDING: reference_contract.LANDING,
    MOTION: reference_contract.MOTION,
    DESIGN_SYSTEM: reference_contract.DESIGN_SYSTEM,
}


def budget_for(task_type: str) -> int:
    """이 작업에서 가져올 수 있는 레퍼런스 수."""
    return (MAX_MOTION_REFERENCES_PER_TASK if task_type == MOTION
            else MAX_REFERENCES_PER_TASK)


class RoutingError(RuntimeError):
    """참고처를 정할 수 없거나 예산을 넘었다."""


@dataclass
class Routing:
    """한 작업의 참고 계획과 그 결과.

    `digests` 만 다음 단계로 넘어간다. 원본은 여기 없다.
    """

    task_type: str
    external: tuple[str, ...] = ()
    internal: tuple[str, ...] = ()
    digests: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: 참고처 -> 그때의 상태 (AVAILABLE / NO_RESULTS / UNAVAILABLE / PAID_ONLY)
    states: dict = field(default_factory=dict)

    @property
    def provenance(self) -> list[str]:
        """어디서 왔는지만. 원문은 남기지 않는다."""
        return [f"{d['source']}:{d['reference_id']}" for d in self.digests]

    def report(self) -> str:
        lines = [f"[router] {self.task_type}"]
        lines.append(f"  외부: {list(self.external) or '없음'}")
        lines.append(f"  내부: {list(self.internal)}")
        lines.append(f"  가져온 레퍼런스: {len(self.digests)}건 {self.provenance}")
        lines.extend(f"  - 건너뜀: {why}" for why in self.skipped)
        lines.extend(f"  · {note}" for note in self.notes)
        return "\n".join(lines)


def plan(task_type: str, extra_sources: tuple[str, ...] = ()) -> Routing:
    """어디를 볼지 정한다. 아직 아무것도 가져오지 않는다."""
    if task_type not in TASK_TYPES:
        raise RoutingError(
            f"알 수 없는 작업 종류: {task_type!r}. 가능: {list(TASK_TYPES)}")

    external, internal = ROUTES[task_type]
    for name in extra_sources:
        if name not in OPTIONAL.get(task_type, ()):
            raise RoutingError(
                f"{task_type} 에서 {name!r} 은 선택지가 아니다. "
                f"가능: {list(OPTIONAL.get(task_type, ()))}"
            )
        if name not in external:
            external = external + (name,)

    if len(external) > MAX_REFERENCE_SOURCES_PER_TASK:
        raise RoutingError(
            f"외부 참고처가 {len(external)}곳이다. 한 작업에 "
            f"{MAX_REFERENCE_SOURCES_PER_TASK}곳까지만 연다: {list(external)}"
        )
    return Routing(task_type=task_type, external=external, internal=internal)


def route(task_type: str, query: str, providers: dict,
          limit: int = MAX_REFERENCE_SOURCES_PER_TASK * MAX_REFERENCES_PER_TASK,
          extra_sources: tuple[str, ...] = ()) -> Routing:
    """계획대로 가져와서 **digest 로 압축한 것만** 돌려준다.

    연결되지 않은 참고처는 조용히 넘기지 않고 `skipped` 에 이유를 남긴다 -
    "레퍼런스가 없었다" 와 "연결이 없었다" 는 다르다.
    """
    cap = budget_for(task_type)
    if limit > cap:
        limit = cap

    routing = plan(task_type, extra_sources)
    for name in routing.external:
        provider = providers.get(name)
        if provider is None:
            routing.skipped.append(f"{name}: Provider 가 없다")
            continue
        routing.states[name] = provider.state()
        if not provider.available():
            routing.skipped.append(f"{name}: {provider.state()}")
            continue

        remaining = cap - len(routing.digests)
        if remaining <= 0:
            routing.notes.append(
                f"{name} 은 예산이 남지 않아 열지 않았다 (최대 {cap}건)")
            break
        try:
            raw = provider.search(query, min(remaining, limit))
        except sources.SourceUnavailable as exc:
            routing.skipped.append(str(exc))
            continue

        for item in raw[:remaining]:
            routing.digests.append(compress(item, task_type))
        routing.states[name] = provider.state()

    if len(routing.digests) < cap and routing.external:
        # 부족하면 제안만 한다. 자동으로 늘리지 않는다.
        routing.notes.append(
            f"레퍼런스 {len(routing.digests)}건. 더 필요하면 사람이 "
            f"추가 검색을 지시할 수 있다 (자동 확장하지 않는다)")
    return routing


def compress(raw: sources.RawReference, task_type: str) -> dict:
    """원본을 digest 로 압축한다. **원문(`body`)은 담지 않는다.**

    무엇을 가져올지(`adopt`)와 무엇을 베끼지 않을지(`avoid`)를 나눠 적는다.
    나누지 않으면 나중에 리뷰가 복제 여부를 확인할 수 없다.
    """
    return reference_contract.digest(
        reference_id=raw.reference_id,
        source=raw.source,
        task_type=task_type,
        reference_type=raw.reference_type or REFERENCE_TYPE[task_type],
        observed_pattern=raw.observed_pattern or raw.title,
        why_relevant=raw.title,
        adopt_principles=list(raw.adopt),
        avoid_copying=list(raw.avoid) or list(DEFAULT_AVOID),
        risks=list(raw.risks),
        related_screen_or_flow="",
        principles=dict(raw.principles),
        url=raw.url,
        motion_intent=raw.motion_intent,
        motion_pattern=raw.motion_pattern,
        implementation_hint=(
            motion.hint_for(raw.motion_pattern) if raw.motion_pattern else ""),
    )


def relate(digests: list[dict], flows: list[dict]) -> list[dict]:
    """가져온 참고를 실제 흐름에 잇는다.

    라우터는 무엇을 가져올지만 안다. 그것이 **우리 제품의 어디에** 해당하는지는
    화면이 만들어진 뒤에야 정해진다. 그래서 이 단계가 따로 있다.

    어디에도 이어지지 않은 참고는 참고가 아니라 장식이다. 리뷰가 그것을 잡고,
    여기서 잇지 못하면 잡히게 둔다 - 억지로 아무 흐름에나 붙이지 않는다.
    """
    if not flows:
        return list(digests)
    related = []
    for index, entry in enumerate(digests):
        item = dict(entry)
        if not item.get("related_screen_or_flow"):
            item["related_screen_or_flow"] = flows[index % len(flows)]["name"]
        related.append(item)
    return related


#: 무엇을 베끼지 않을지 적지 않은 digest 는 "다 가져와도 된다" 는 말과 같다.
#: 비워 두면 이 목록이 대신 들어간다.
DEFAULT_AVOID = (
    "브랜드와 로고",
    "색상 체계",
    "정확한 레이아웃",
    "카피 문구",
    "아이콘과 일러스트",
)
