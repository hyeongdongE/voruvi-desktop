"""Reference Source — 어디서 무엇을 참고할 수 있는가.

## 도구마다 역할이 다르다

한 도구가 다른 역할까지 침범하면 어느 것을 근거로 디자인했는지 알 수 없게 된다.

    UIguana     모바일 앱 UI · UX Flow                     (외부)
    SaaSUI      웹 / SaaS 제품 UI                          (외부)
    Lapa Ninja  랜딩 · 마케팅 페이지                        (외부)
    Codrops     크리에이티브 웹 · 인터랙션 · 모션            (외부)
    Local Rules WCAG · 플랫폼 UX 규칙                       (내부, 상시)
    Company DS  이미 있는 우리 디자인 시스템                  (내부, 상시)
    shadcn/ui   **구현** 후보 컴포넌트                       (내부, 구현용)
    Anime.js    **모션 구현** 후보                           (내부, 구현용)
    Figma       선택적 작업 공간 · 사람 검토                  (도구, 참고처 아님)

`Figma` 는 참고처가 아니다. **작업 공간이자 사람이 눈으로 보는 자리**다.
참고처로 분류하면 "피그마에 있던 화면" 이 디자인 근거가 되어 버린다.

`shadcn/ui` 와 `Anime.js` 도 시각적 영감이 아니다. 디자인 시스템이 먼저이고,
그 둘은 이미 정해진 의도를 **무엇으로 만들 수 있는지**에 대한 답이다.

## 권한 순서

    Product Intent > Company Design System > Local Rules
                   > Selected References > Implementation Reference

외부 레퍼런스가 우리 시스템보다 위에 서면 화면마다 언어가 달라진다.

## 외부는 예산을 쓰고 내부는 쓰지 않는다

내부 규칙은 항상 적용되는 기준이지 "골라 온 사례" 가 아니다. 예산
(`router.py`)은 **외부에서 골라 온 것**에만 건다.

## 공식 연결이 없으면 만들어 내지 않는다

UIguana / SaaSUI / Lapa Ninja / Codrops 에는 공식 무료 MCP 도 API 도 없다
(2026-08 확인). 넷 다 **무료로 열람 가능한 갤러리**다.

그래서 스크래퍼를 만들지 않는다. 비공식 접근은 언제 깨질지 모르고, 깨진 줄도
모르는 채 빈 결과를 디자인 근거로 쓰게 된다. 로그인 우회는 더더욱 하지 않는다.

대신 `ManualReferenceProvider` 를 쓴다. 찾는 일(웹 검색·직접 열람)과 쓰는 일을
나누고, 넣은 뒤의 파이프라인은 MCP 로 붙은 것과 똑같다. 출처는 그대로 남는다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from ..contracts import reference as reference_contract

# ---------------------------------------------------------- Source 이름

UIGUANA = "uiguana"
SAASUI = "saasui"
LAPA_NINJA = "lapa_ninja"
CODROPS = "codrops"

LOCAL_RULES = "local_rules"
COMPANY_SYSTEM = "company_design_system"
SHADCN = "shadcn"
ANIMEJS = "animejs"

#: 참고처가 아니라 작업 공간. 라우팅에 들어가지 않는다.
FIGMA = "figma"
WORKSPACES = (FIGMA,)

#: 밖에서 골라 오는 것. 예산이 걸린다.
EXTERNAL_SOURCES = (UIGUANA, SAASUI, LAPA_NINJA, CODROPS)

#: 항상 적용되는 내부 기준. 고르는 것이 아니므로 예산에 넣지 않는다.
INTERNAL_SOURCES = (LOCAL_RULES, COMPANY_SYSTEM, SHADCN, ANIMEJS)

ALL_SOURCES = EXTERNAL_SOURCES + INTERNAL_SOURCES

#: 각 Source 가 무엇을 다루는가. 역할이 겹치지 않게 적어 둔다.
ROLE = {
    UIGUANA: "모바일 앱 UI 와 UX Flow",
    SAASUI: "웹 / SaaS 제품 UI",
    LAPA_NINJA: "랜딩 · 마케팅 페이지",
    CODROPS: "크리에이티브 웹 · 인터랙션 · 모션",
    LOCAL_RULES: "접근성과 플랫폼 규칙 (내부)",
    COMPANY_SYSTEM: "이미 있는 우리 디자인 시스템 (내부)",
    SHADCN: "구현 가능한 컴포넌트 (내부, 구현용)",
    ANIMEJS: "모션 구현 후보 (내부, 구현용)",
    FIGMA: "선택적 작업 공간과 사람 검토 (도구)",
}

#: 어떻게 접근하는가. 넷 다 공식 API 가 없어 사람/에이전트가 넣어 준다.
ACCESS = {
    UIGUANA: "무료 열람 갤러리 (공식 API 없음)",
    SAASUI: "무료 열람 갤러리 (공식 API 없음)",
    LAPA_NINJA: "무료 열람 갤러리 (공식 API 없음)",
    CODROPS: "무료 공개 글 (공식 API 없음)",
}

# ------------------------------------------------------------ 가용 상태

AVAILABLE = "AVAILABLE"
NO_RESULTS = "NO_RESULTS"
UNAVAILABLE = "UNAVAILABLE"
PAID_ONLY = "PAID_ONLY"

STATES = (AVAILABLE, NO_RESULTS, UNAVAILABLE, PAID_ONLY)


class SourceUnavailable(RuntimeError):
    """그 Source 는 지금 쓸 수 없다. 왜인지 메시지에 담는다."""


@dataclass(frozen=True)
class RawReference:
    """골라 오기 전의 원본. **다음 단계로 넘기지 않는다.**

    `body` 가 긴 원문이다. 이것이 Context 를 타고 흐르면 비용이 늘고, 눈앞에
    있는 화면을 따라 그리게 된다. `router.compress()` 로 압축한 뒤 버린다.
    """

    reference_id: str
    source: str
    title: str
    body: str
    url: str = ""
    reference_type: str = reference_contract.PRODUCT_UI
    observed_pattern: str = ""
    principles: dict = field(default_factory=dict)
    adopt: tuple[str, ...] = ()
    avoid: tuple[str, ...] = ()
    risks: tuple[str, ...] = ()
    #: 모션 레퍼런스일 때만. 없으면 일반 레퍼런스다.
    motion_intent: str = ""
    motion_pattern: str = ""


class ReferenceProvider(Protocol):
    """레퍼런스를 가져오는 곳. 이 인터페이스가 바깥과의 경계다."""

    name: str

    def state(self) -> str:
        """지금 어떤 상태인가 (AVAILABLE / NO_RESULTS / UNAVAILABLE / PAID_ONLY)."""

    def available(self) -> bool:
        """실제로 결과를 줄 수 있는가."""

    def search(self, query: str, limit: int) -> list[RawReference]:
        """`limit` 개까지만 돌려준다. 더 달라고 하지 않는다."""


@dataclass
class UnavailableProvider:
    """쓸 수 없는 Source. 쓸 수 있는 척하지 않는다.

    `PAID_ONLY` 는 이번 무료 Stack 에서 **쓰지 않는다**. 유료 전환이 필요한
    것을 core dependency 로 두면 그 순간 무료 Stack 이 아니다.
    """

    name: str
    reason: str = "이 환경에 연결이 없다"
    status: str = UNAVAILABLE

    def state(self) -> str:
        return self.status

    def available(self) -> bool:
        return False

    def search(self, query: str, limit: int) -> list[RawReference]:
        raise SourceUnavailable(f"{self.name}({self.status}): {self.reason}")


@dataclass
class ManualReferenceProvider:
    """사람이나 에이전트가 찾아서 넣어 주는 Provider.

    공식 API 가 없는 갤러리를 쓰는 정직한 방법이다. 찾는 것은 가진 수단으로
    하고, 넣은 뒤는 다른 Provider 와 똑같이 흐른다.

    비어 있으면 `NO_RESULTS` 라고 말한다. **없는 것을 지어내지 않는다.**
    """

    name: str
    records: list = field(default_factory=list)

    def add(self, reference: RawReference) -> "ManualReferenceProvider":
        if reference.source != self.name:
            raise SourceUnavailable(
                f"{self.name} Provider 에 {reference.source} 레퍼런스를 넣을 수 없다")
        self.records.append(reference)
        return self

    def state(self) -> str:
        return AVAILABLE if self.records else NO_RESULTS

    def available(self) -> bool:
        return bool(self.records)

    def search(self, query: str, limit: int) -> list[RawReference]:
        return list(self.records[:max(0, limit)])


@dataclass
class FixtureReferenceProvider:
    """정해진 값만 돌려주는 Provider. 테스트와 예제용.

    같은 질의에는 언제나 같은 것을 같은 순서로 돌려준다. 레퍼런스가 실행할
    때마다 달라지면 디자인 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.
    """

    name: str
    catalog: tuple[RawReference, ...] = ()

    def state(self) -> str:
        return AVAILABLE if self.catalog else NO_RESULTS

    def available(self) -> bool:
        return bool(self.catalog)

    def search(self, query: str, limit: int) -> list[RawReference]:
        return list(self.catalog[:max(0, limit)])


def provider_map(*providers) -> dict[str, ReferenceProvider]:
    return {provider.name: provider for provider in providers}


def unconnected() -> dict[str, ReferenceProvider]:
    """아무것도 넣지 않았을 때. 외부는 하나도 열리지 않는다."""
    return provider_map(*(
        UnavailableProvider(name, ACCESS.get(name, "연결 없음"))
        for name in EXTERNAL_SOURCES
    ))


def manual(*names: str) -> dict[str, ManualReferenceProvider]:
    """비어 있는 수동 Provider 묶음. 찾은 것을 `add()` 로 넣는다."""
    return {name: ManualReferenceProvider(name)
            for name in (names or EXTERNAL_SOURCES)}


class ReferenceFileError(ValueError):
    """레퍼런스 파일을 쓸 수 없다. 어느 자리가 왜 잘못됐는지 메시지에 담는다."""


#: 레퍼런스 하나가 반드시 담아야 하는 칸.
#: `adopt` 가 필수인 이유: 무엇을 가져올지 적지 않은 참고는 "다 베껴도 된다" 와
#: 같은 말이고, 그 상태로는 리뷰가 복제 여부를 판단할 수 없다.
REFERENCE_FIELDS = ("reference_id", "source", "title", "observed_pattern", "adopt")


def providers_from_file(path) -> dict[str, ReferenceProvider]:
    """추적되는 JSON 파일에서 레퍼런스를 읽어 Provider 를 만든다.

    Run A/B 에서 외부 참고처는 한 번도 설계에 도달하지 못했다. 공식 API 가 없어
    `ManualReferenceProvider` 로 넣어야 하는데, 넣을 자리가 CLI 에 없었기
    때문이다. 이 함수가 그 자리다 - 사람이 실제로 보고 적은 것을 파일에 두면
    그 다음은 다른 Provider 와 똑같이 흐른다.

        {"references": [{"reference_id": "...", "source": "saasui",
                         "title": "...", "observed_pattern": "...",
                         "adopt": ["..."], "avoid": ["..."],
                         "principles": {"hierarchy": "strong"},
                         "url": "..."}]}

    파일에 없는 참고처는 `UnavailableProvider` 로 남는다 - "레퍼런스가 없었다" 와
    "연결이 없었다" 를 라우터가 구분해서 기록한다.
    """
    target = Path(path)
    if not target.is_file():
        raise ReferenceFileError(f"{target}: 레퍼런스 파일이 없다")
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReferenceFileError(f"{target}: 읽을 수 없다 ({exc})") from exc

    entries = raw.get("references") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise ReferenceFileError(
            f"{target}: 최상위에 references 배열이 있어야 한다 "
            f"(지금 {type(entries).__name__})")

    connected: dict[str, ManualReferenceProvider] = {}
    for index, entry in enumerate(entries):
        reference = _reference_from(target, index, entry)
        provider = connected.setdefault(
            reference.source, ManualReferenceProvider(reference.source))
        provider.add(reference)

    providers = dict(unconnected())
    providers.update(connected)
    return providers


def _reference_from(target: Path, index: int, entry) -> RawReference:
    where = f"{target}: references[{index}]"
    if not isinstance(entry, dict):
        raise ReferenceFileError(
            f"{where} 이 object 가 아니다 (지금 {type(entry).__name__})")
    empty = [key for key in REFERENCE_FIELDS if not entry.get(key)]
    if empty:
        raise ReferenceFileError(
            f"{where} 의 빈 칸 {empty}. 필요한 칸: {list(REFERENCE_FIELDS)}")
    source = str(entry["source"])
    if source not in EXTERNAL_SOURCES:
        raise ReferenceFileError(
            f"{where}.source={source!r} 는 알 수 없는 참고처다. "
            f"가능: {list(EXTERNAL_SOURCES)}")
    return RawReference(
        reference_id=str(entry["reference_id"]),
        source=source,
        title=str(entry["title"]),
        # 원문은 담지 않는다. digest 로 압축된 것만 다음 단계로 간다.
        body=str(entry.get("body") or "(원문은 파일에 담지 않는다)"),
        url=str(entry.get("url") or ""),
        reference_type=str(entry.get("reference_type") or "")
                       or reference_contract.PRODUCT_UI,
        observed_pattern=str(entry["observed_pattern"]),
        principles=dict(entry.get("principles") or {}),
        adopt=tuple(str(x) for x in entry["adopt"]),
        avoid=tuple(str(x) for x in (entry.get("avoid") or ())),
        risks=tuple(str(x) for x in (entry.get("risks") or ())),
    )
