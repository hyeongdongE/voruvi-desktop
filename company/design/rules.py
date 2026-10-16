"""Local Design Rules — 매번 찾아보지 않는 기본 지침.

WCAG 나 플랫폼 UX 규칙은 바뀌는 것이 아니다. 디자인할 때마다 웹을 뒤지면
느리고, 그때그때 다른 문장이 들어와 리뷰 기준이 흔들린다. 여기 둔다.

**길게 옮겨 적지 않는다.** 규격 전문이 아니라 리뷰에서 실제로 확인하는
문장만 남긴다. 길어지면 아무도 읽지 않고, 읽지 않는 규칙은 규칙이 아니다.

`.claude/skills/` 가 아니라 여기 있는 이유: 그쪽은 Claude Code 에이전트의
스킬이고 승격 엔진만 바꿀 수 있는 보호 영역이다. 이것은 Company Design 의
내부 기준이므로 부서 코드 옆에 둔다.
"""

from __future__ import annotations

#: 접근성에서 반드시 다뤄야 하는 관점. 리뷰가 이 목록으로 확인한다.
ACCESSIBILITY_TOPICS = (
    "키보드", "포커스", "대비", "터치 영역",
    "폼 레이블", "오류 안내", "보조 기술",
)

#: 관점 -> 그 관점에서 확인하는 문장.
ACCESSIBILITY: dict[str, str] = {
    "키보드": "모든 조작 요소는 키보드로 도달하고 실행할 수 있다",
    "포커스": "포커스 표시를 지우지 않는다. 순서는 화면 흐름을 따른다",
    "대비": "본문 대비 4.5:1 이상, 큰 글자 3:1 이상",
    "터치 영역": "터치 대상은 44x44 이상, 인접 대상과 겹치지 않는다",
    "폼 레이블": "모든 입력에 보이는 레이블. placeholder 로 대신하지 않는다",
    "오류 안내": "오류는 무엇이 왜 틀렸고 어떻게 고치는지 함께 말한다",
    "보조 기술": "이미지와 아이콘 버튼에 대체 텍스트. 색만으로 상태를 구분하지 않는다",
}

#: 플랫폼 공통 규칙. 화면 크기와 입력 방식에 대한 최소한.
PLATFORM = (
    "compact(<600) / medium(600-1023) / wide(>=1024) 세 구간",
    "compact 에서 주 행동은 화면 하단에 고정",
    "wide 에서 최대 본문 너비를 두어 줄 길이를 제한",
    "동작 축소 설정을 존중한다 (prefers-reduced-motion)",
)


def accessibility_rules() -> list[str]:
    """리뷰가 확인하는 접근성 문장들.

    **관점 이름을 앞에 붙인다.** 붙이지 않으면 "이 규칙이 터치 영역을
    다루는가" 를 문장에서 짐작해야 하고, 짐작은 리뷰 기준이 될 수 없다.
    """
    return [f"{topic}: {ACCESSIBILITY[topic]}" for topic in ACCESSIBILITY_TOPICS]


def covered_topics(rules: list[str]) -> list[str]:
    """주어진 규칙이 어떤 관점을 다루는가. 빠진 것을 찾기 위한 것."""
    text = " ".join(rules or [])
    return [topic for topic in ACCESSIBILITY_TOPICS if topic in text]


def missing_topics(rules: list[str]) -> list[str]:
    covered = set(covered_topics(rules))
    return [topic for topic in ACCESSIBILITY_TOPICS if topic not in covered]
