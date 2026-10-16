"""설계가 **어느 조사 위에 서 있는가** — Design Research 소산 판정.

## 무엇이 통과했었나 (G0 파일럿 실측 F-04)

파일럿의 `projects/focus-pilot/design-research.md` 는 R1~R5 를 냈다. WCAG
2.2.1 의 적용 범위, 카운트다운 표시 방식, 세션 기록의 되돌아보기 — 전부
원문을 확인하고 출처를 남긴 조사다. 그 문서는 스스로 이렇게 적었다:

    이 문서는 DesignSpec 에 도달하지 못했다.

그리고 도달하지 못했다는 사실을 **아무도 판정하지 않았다.** DesignSpec 은
`reference_digests` 를 빈 채로 두고 Design Gate 를 통과했다. 조사를 하든
하지 않든 설계는 같은 판정을 받았다 — 그러면 조사할 이유가 없다.

`company/product/lineage.py` 가 `ProductSpec ← ValidationReport` 에 대해 하는
일을 여기서는 `DesignSpec ← Design Research` 에 대해 한다.

## 무엇을 보는가

**닿음**(`REACHED_RULE`): 조사가 있는데 설계가 **아무것도** 인용하지 않았는가.
**소산**(`LINEAGE_RULE`): 설계가 밝힌 조사 출처가 실제로 그 설계 안에 나타나는가.
**정합성**(`CONSISTENCY_RULE`): 인용한 digest 가 밝힌 출처 밖에서 오지 않았는가.

## 이 규칙들이 잡지 못하는 것 — 닫혔다고 적지 않는다

`REACHED_RULE` 은 `if available and not cited` 다. **인용이 하나라도 있으면
지난다.** 그 인용이 그 조사와 아무 상관이 없어도 지난다. 실측:

    아무것도 밝히지 않고 아무것도 인용하지 않음 + 조사 있음  ->  막힌다
    아무것도 밝히지 않고 갤러리 하나 인용        + 조사 있음  ->  지난다

교집합을 요구하는 규칙(인용한 출처가 조사의 출처 안에 있는가)은 지금 넣을
수 없다. `company/design/lead.py` 는 `routing.digests` 에서 출처를 얻고 그
digest 들은 `company/design/sources.py` 의 `EXTERNAL_SOURCES` 네 갤러리에서
온다. 조사 문서가 드는 출처(W3C, 디자인 시스템 문서)는 그 목록에 들어갈
자리가 없다 — `design-research.md` 가 F-04 의 원인으로 지목한 것이 정확히
그 닫힘이다. **두 어휘가 구조적으로 겹치지 않으므로 교집합 규칙은 전부를
막는다.**

그래서 지금 이 모듈이 잡는 것은 **G0 에 기록된 그 사례**(digest 0건)다.
갤러리 digest 가 하나라도 생기는 순간, 같은 조사를 무시한 설계는 지난다.
그 구멍을 닫으려면 두 기록이 **같은 출처 식별자**를 쓰게 해야 하고, 그것은
Design Research 를 정식 Artifact 로 만드는 일이라 ACP 로 올린다 (task #170).

**F-04 는 좁아졌을 뿐 닫히지 않았다.**

세지 않는다. "digest 가 몇 개 있어야 한다" 는 규칙은 G0 이 증명한 것이
아니고, 개수는 조사의 질과 무관하다.

## 판정은 표식으로 고른다

이유 문자열의 부분문자열로 규칙을 고르지 않는다. 그렇게 하면 문구를 고치는
것이 정책을 고치는 것이 된다 — goal #28 이 `company/product/lineage.py` 에서
같은 병을 고쳤고, 여기서는 처음부터 표식으로 짓는다.

## 이 모듈이 하지 않는 것

게이트에 자기를 배선하지 않는다. `company/design/quality.py` 는 헌법 파일이고
그 배선은 ACP 로 사람에게 올린다. 제품 지식도 담지 않는다 — 어느 제품의
조사인지 알지 못하고, 두 기록의 **관계**만 본다.
"""

from __future__ import annotations

#: 설계가 어느 조사 위에 섰는지 밝히는 칸. 계약(`company/contracts/design.py`)은
#: 아직 이 칸을 선언하지 않지만 계약은 선언되지 않은 키를 거부하지 않으므로
#: 지금도 실을 수 있다. 정식 선언은 헌법 변경이라 ACP 로 올린다.
RESEARCH_SOURCES = "research_sources"

#: 규칙 이름. **판정은 이 표식으로 고른다 — 사람이 읽는 문장으로 고르지 않는다.**
#: **설계가 무엇이든 인용했는가.** 설계가 무엇을 밝혔든 걸린다 — 제품 쪽의
#: `VERDICT_RULE` 이 ValidationReport 를 읽고 명세의 선언과 무관하게 거는
#: 것과 같은 자리다.
#:
#: **이름을 정확히 읽어라: "조사를 인용했는가" 가 아니라 "무엇이든 인용
#: 했는가" 다.** 아래 §이 규칙이 잡지 못하는 것 을 보라.
REACHED_RULE = "reached"
LINEAGE_RULE = "lineage"
CONSISTENCY_RULE = "consistency"


def sources_of(design_spec: dict) -> list[str]:
    """이 설계가 밝힌 조사 출처. 밝히지 않았으면 빈 목록."""
    if not isinstance(design_spec, dict):
        return []
    raw = design_spec.get(RESEARCH_SOURCES)
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]


def cited_sources(design_spec: dict) -> list[str]:
    """설계가 실제로 인용한 digest 들의 출처."""
    if not isinstance(design_spec, dict):
        return []
    digests = design_spec.get("reference_digests")
    if not isinstance(digests, list):
        return []
    found: list[str] = []
    for entry in digests:
        if isinstance(entry, dict):
            source = str(entry.get("source") or "").strip()
            if source and source not in found:
                found.append(source)
    return found


def research_sources(research) -> list[str]:
    """조사 산출물이 실제로 든 출처들.

    `{"sources": [...]}` 도 받고 `[...]` 도 받는다 — 조사 기록의 모양은
    이 모듈이 정하는 것이 아니다.
    """
    if isinstance(research, dict):
        raw = research.get("sources")
    else:
        raw = research
    if not isinstance(raw, (list, tuple)):
        return []
    found: list[str] = []
    for item in raw:
        name = str(item.get("source") if isinstance(item, dict) else item).strip()
        if name and name not in found:
            found.append(name)
    return found


def findings(design_spec: dict, research=None) -> list[tuple[str, str]]:
    """`(규칙 표식, 사람이 읽는 이유)` 쌍. 빈 목록이면 어긋난 것이 없다.

    `research` 는 **다른 기록**이다. 이것을 받지 않으면 이 함수는 설계가
    스스로 밝힌 것과 스스로 인용한 것을 맞대는 자기모순 검사일 뿐이고, 조사를
    아예 하지 않은 설계에는 아무 말도 하지 못한다 (리뷰 실측).
    """
    found: list[tuple[str, str]] = []
    stated = sources_of(design_spec)
    cited = cited_sources(design_spec)
    available = research_sources(research)

    #: **조사가 있는데 설계가 닿지 않았다.** 설계가 무엇을 밝혔든 걸린다.
    if available and not cited:
        found.append((
            REACHED_RULE,
            f"조사는 있는데 설계가 그것을 하나도 인용하지 않는다. 조사가 든 "
            f"출처는 {available} 인데 설계의 reference_digests 가 비어 있다 — "
            f"G0 에서 design-research.md 가 R1~R5 를 내고도 DesignSpec 에 "
            f"닿지 못한 것이 정확히 이 모양이다"))

    if stated and not cited:
        found.append((
            LINEAGE_RULE,
            f"설계가 조사 위에 섰다고 말하지만({stated}) 인용한 조사가 하나도 "
            f"없다. G0 에서 design-research.md 가 R1~R5 를 내고도 DesignSpec 에 "
            f"닿지 못한 것이 이 모양이다"))

    #: **지금 이 규칙은 lead 가 만든 설계에서는 걸릴 수 없다.** `router.relate()`
    #: 가 `routing.digests` 의 부분집합을 돌려주고 `research_sources` 도 같은
    #: 곳에서 나오므로 `cited ⊆ stated` 가 구조적으로 보장된다. 손으로 쓴
    #: 설계나 앞으로 다른 경로가 생길 때를 위한 자리다 (2차 리뷰 지적).
    unknown = [source for source in cited if stated and source not in stated]
    if unknown:
        found.append((
            CONSISTENCY_RULE,
            f"밝힌 출처 밖에서 온 인용이 있다: {unknown}. 설계가 선 자리는 "
            f"{stated} 인데 그 밖의 것을 근거로 쓰고 있다"))
    return found


def problems(design_spec: dict, research=None) -> list[str]:
    """**쓰는 시점**의 검사. 방금 만든 설계는 자기 조사를 알고 있다."""
    return [why for _rule, why in findings(design_spec, research)]


def gate_problems(design_spec: dict, research=None) -> list[str]:
    """게이트가 보는 것. **조사를 밝히지 않은 설계는 막지 않는다.**

    `research_sources` 는 G2 에서 생긴 칸이고 그 전에 저장된 모든 DesignSpec
    에는 없다. 없다는 이유로 막으면 예전 기록 전부를 소급해 무효로 만든다 —
    `company/product/lineage.py::gate_problems` 가 같은 이유로 같게 한다.

    ## 그래서 남는 구멍

    조사를 밝히지 않은 설계는 이 검사를 지난다. 그 구멍은 **모든 설계가 칸을
    채우게 된 뒤에** 별도 판단으로 닫는다 — 그때는 "밝히지 않았다" 가 예전
    기록이 아니라 결함을 뜻하기 때문이다. 지금 닫으면 규칙이 아니라 마비다.

    ## 관대함이 무엇을 통과시키고 무엇을 통과시키지 않는가

    아무것도 밝히지 않은 예전 기록은 지난다 — 그러나 **조사가 있는데 아무것도
    인용하지 않은 것**은 지나지 못한다 (`REACHED_RULE`). "닿지 않았다" 가
    아니라 "아무것도 인용하지 않았다" 이다 (§이 규칙들이 잡지 못하는 것). 제품 쪽에서
    `VERDICT_RULE` 이 관대함 필터를 통과하는 것과 같다. 밝히지 않았다는 것이
    조사를 무시해도 된다는 뜻은 아니다.
    """
    found = findings(design_spec, research)
    if not sources_of(design_spec):
        return [why for rule, why in found if rule == REACHED_RULE]
    return [why for _rule, why in found]


def satisfied(design_spec: dict, research=None) -> bool:
    return not problems(design_spec, research)
