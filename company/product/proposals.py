"""사람 승인이 필요한 일 — 제안까지만 만든다.

## 무엇이 여기 오나

실제 고객에게 연락하거나, 밖에 무언가를 올리거나, 돈을 쓰는 일이다. 이런
것은 되돌릴 수 없고 회사 밖에 영향을 남긴다. **자동으로 실행하지 않는다.**

Lead 는 "이렇게 하자" 는 제안을 만들어 놓기만 하고, 실행 여부는 사람이
`approvals` 에 남긴다. 승인 없이 실행되는 경로는 이 모듈에 없다 — 실행
함수 자체가 없다.

## 어디에 남나

`department_runs` 에 `status="proposal"` 로 남는다. 부서가 만들어 낸 것이지만
실행되지는 않은 기록이다. 별도 표를 만들지 않은 것은, 제안이 실행 기록과
같은 줄에 시간순으로 남아 있어야 무엇이 제안이고 무엇이 실행인지 한눈에
보이기 때문이다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

#: 사람 승인 없이는 실행되지 않는 종류.
OUTREACH = "outreach"      # 실제 고객에게 연락
PUBLISH = "publish"        # 밖에 게시
SPEND = "spend"            # 돈을 쓴다
RELEASE = "release"        # 실제 출시
SCALE = "scale"            # 스케일 투자
PIVOT = "pivot"            # 대규모 방향 전환
KILL = "kill"              # 사업 중단
#: 사람이 정해 줘야 진행되는 것. Run A 감사에서 "무엇을 만들지" 를 물을 자리가
#: 없어 인터뷰 제안(outreach)으로 대신 표현됐다. 묻는 것과 연락하는 것은 다르다.
INFORMATION = "information"

KINDS = (OUTREACH, PUBLISH, SPEND, RELEASE, SCALE, PIVOT, KILL, INFORMATION)

STATUS = "proposal"


@dataclass(frozen=True)
class Proposal:
    """제안 하나. 실행하는 메서드는 일부러 없다."""

    kind: str
    summary: str
    detail: dict

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"알 수 없는 제안 종류: {self.kind!r}. 가능: {list(KINDS)}")

    def as_note(self) -> str:
        return json.dumps(
            {"kind": self.kind, "summary": self.summary, "detail": self.detail},
            ensure_ascii=True,
            sort_keys=True,
        )


def interview(segment: str, count: int) -> Proposal:
    return Proposal(
        OUTREACH,
        f"{segment} {count}명 인터뷰 요청",
        {"segment": segment, "count": count, "channel": "미정"},
    )


def launch_post(channel: str, message: str) -> Proposal:
    return Proposal(
        PUBLISH,
        f"{channel} 게시 초안",
        {"channel": channel, "message": message},
    )


def acquisition_budget(channel: str, amount: str) -> Proposal:
    return Proposal(
        SPEND,
        f"{channel} 획득 예산 {amount}",
        {"channel": channel, "amount": amount},
    )


def turning_point(kind: str, subject: str, rationale: str) -> Proposal:
    """되돌리기 어려운 결정. 게이트가 요구하는 승인 사안 이름을 그대로 담는다.

    `subject` 가 `gates.APPROVAL_REQUIRED` 의 이름과 같아야 사람이 승인했을 때
    그 전이가 열린다. 제안과 승인이 다른 이름을 쓰면 이어지지 않는다.
    """
    return Proposal(kind, f"{subject} 승인 요청", {
        "subject": subject,
        "rationale": rationale,
    })


def parse(note: str) -> dict:
    """`department_runs.note` 에 남은 제안을 되읽는다."""
    return json.loads(note)


def information(topic: str, question: str,
                missing: list[str] | None = None) -> Proposal:
    """사람에게 무엇이 필요한지 남긴다. 부서는 여기서 멈춘다."""
    return Proposal(
        INFORMATION,
        f"{topic}: {question}",
        {"topic": topic, "question": question, "missing": list(missing or ())},
    )
