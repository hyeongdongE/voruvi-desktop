"""Reference 해석 — 베끼지 않고 원칙만 가져온다.

"토스처럼 깔끔하게", "Linear 처럼 밀도 높게", "Airbnb 처럼 이미지 중심으로".
사람이 레퍼런스를 말할 때 원하는 것은 **그 제품의 화면**이 아니라 그 화면이
주는 인상이다.

    Reference
        │  어떤 원칙이 그 인상을 만드는가
        ▼
    Visual Principle  (밀도 / 위계 / 장식 / 이미지 비중 / 모션)
        │  우리 Product Intent 에 맞게 다시 정한다
        ▼
    우리 Design System

## 베끼지 않는다는 것을 어떻게 보장하나

해석 결과에 **레퍼런스 이름을 남기지 않는다.** 이름이 남으면 나중에 그
이름을 보고 화면을 따라 그리게 된다. 남는 것은 원칙뿐이다.

출처는 `cited` 로 따로 돌려준다 — 어디서 힌트를 얻었는지는 기록해야 하지만,
디자인 결정 안에 섞이지는 않는다.

## 모르는 레퍼런스

지어내지 않는다. 알려진 원칙이 없으면 중립 기본값을 쓰고, 그 사실을
`unresolved` 로 알린다. 모르는 것을 아는 척한 해석보다 낫다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: 아무 레퍼런스도 없을 때의 기본. 특징 없는 것이 아니라 **절제된** 쪽이다.
NEUTRAL = {
    "density": "balanced",
    "hierarchy": "moderate",
    "decoration": "restrained",
    "imagery": "supporting",
    "motion": "functional",
}

#: 레퍼런스가 아니라 **원칙 어휘**다. 특정 제품의 화면이 아니라,
#: 그 인상을 만드는 성질을 적어 둔 것이다.
#: 키는 사람이 말하는 표현이고, 값은 우리가 쓰는 원칙이다.
PRINCIPLES: dict[str, dict[str, str]] = {
    "clean": {
        "density": "comfortable", "hierarchy": "strong",
        "decoration": "minimal", "imagery": "supporting",
        "motion": "functional",
    },
    "dense": {
        "density": "compact", "hierarchy": "fine-grained",
        "decoration": "minimal", "imagery": "minimal",
        "motion": "instant",
    },
    "image-led": {
        "density": "comfortable", "hierarchy": "moderate",
        "decoration": "moderate", "imagery": "leading",
        "motion": "gentle",
    },
    "playful": {
        "density": "comfortable", "hierarchy": "expressive",
        "decoration": "generous", "imagery": "leading",
        "motion": "expressive",
    },
    "editorial": {
        "density": "spacious", "hierarchy": "strong",
        "decoration": "restrained", "imagery": "leading",
        "motion": "gentle",
    },
}

#: 사람이 쓰는 말 -> 원칙 어휘. 제품 이름은 여기서 원칙으로 **번역되고
#: 사라진다.** 결과물에는 남지 않는다.
VOCABULARY: dict[str, str] = {
    "깔끔": "clean", "clean": "clean", "minimal": "clean", "심플": "clean",
    "밀도": "dense", "dense": "dense", "compact": "dense", "촘촘": "dense",
    "이미지": "image-led", "image": "image-led", "photo": "image-led",
    "사진": "image-led",
    "경쾌": "playful", "playful": "playful", "friendly": "playful",
    "읽기": "editorial", "editorial": "editorial", "매거진": "editorial",
}


@dataclass(frozen=True)
class Interpretation:
    """해석 결과. 원칙만 담고 레퍼런스 이름은 담지 않는다."""

    principles: dict[str, str]
    cited: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()
    keywords: tuple[str, ...] = field(default=())

    def mentions(self, text: str) -> bool:
        """해석된 원칙 안에 그 말이 남아 있는가. 남아 있으면 베낀 것이다."""
        lowered = text.lower()
        return any(lowered in str(value).lower() for value in self.principles.values())


def interpret(references: list[str] | None) -> Interpretation:
    """레퍼런스 표현을 우리 원칙으로 옮긴다.

    같은 입력이면 같은 결과가 나온다. 해석이 실행할 때마다 달라지면 디자인
    시스템의 기준이 될 수 없다.
    """
    references = list(references or [])
    if not references:
        return Interpretation(dict(NEUTRAL))

    principles = dict(NEUTRAL)
    matched: list[str] = []
    unresolved: list[str] = []

    for reference in references:
        lowered = str(reference).lower()
        hits = sorted({
            principle
            for word, principle in VOCABULARY.items()
            if word.lower() in lowered
        })
        if not hits:
            unresolved.append(str(reference))
            continue
        matched.extend(hits)
        for principle in hits:
            principles.update(PRINCIPLES[principle])

    return Interpretation(
        principles=principles,
        cited=tuple(references),
        unresolved=tuple(unresolved),
        keywords=tuple(sorted(set(matched))),
    )
