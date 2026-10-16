"""ResearchPlan 적재 — 무엇을 알아보기로 했는지 **파일에 남는다.**

`company/product/inputs.py` 와 같은 이유로 파일이다. G0 파일럿에서 조사 필요성
판정은 `projects/focus-pilot/RESEARCH-DECISION.md` 라는 **사람이 읽는 문서**로만
남았고, 코드는 그것을 한 글자도 보지 않았다. 그래서 게이트가 SKIP 을 몰랐고
불필요한 조사를 강제했다 (F-01).

    projects/<slug>/research-plan.json     무엇을 왜 알아보기로 했는가

## 판정은 파일이 적는 것이 아니다

파일이 `decision` 을 직접 적으면 그것은 선언이 아니라 **결론**이고, 그때
`necessity.decide()` 는 장식이 된다. 조사를 건너뛰고 싶은 사람은 판정을 그냥
`SKIP` 이라고 쓰면 된다. 그래서 파일에는 **판정의 입력**만 적고, 판정은 계산된다.
`decision` 칸이 있으면 거부한다.

## 오류 메시지

어느 파일 어느 자리가 무엇을 기대했는지 적는다. `invalid` 만 돌려주면 고칠 수 없다
(`company/product/inputs.py` 와 같은 형식).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import necessity

#: 불확실성 하나가 반드시 담아야 하는 칸.
PLAN_FIELDS = ("topic", "impact", "internal_evidence", "rationale")

#: 파일이 적어서는 안 되는 칸. 적혀 있으면 거부한다.
COMPUTED_FIELDS = ("decision",)


class ResearchPlanError(ValueError):
    """계획 파일을 쓸 수 없다. 어디가 왜 잘못됐는지 메시지에 담는다."""


@dataclass(frozen=True)
class Uncertainty:
    """알아볼지 말지를 정해야 하는 물음 하나."""

    topic: str
    impact: str
    internal_evidence: str
    rationale: str

    @property
    def decision(self) -> str:
        """**계산된다.** 파일이 적은 값을 그대로 돌려주지 않는다."""
        return necessity.decide(self.impact, self.internal_evidence)


@dataclass(frozen=True)
class ResearchPlan:
    """한 프로젝트의 조사 계획."""

    path: Path
    project: str
    uncertainties: tuple

    def by_topic(self) -> dict:
        return {item.topic: item for item in self.uncertainties}

    def decision_for(self, topic: str) -> str:
        """이 topic 을 어떻게 하기로 했는가.

        계획에 없으면 `necessity.DEFAULT` 다 — 선언을 빠뜨리는 것이 조사를
        건너뛰는 방법이 되면 안 된다.
        """
        found = self.by_topic().get(topic)
        return found.decision if found is not None else necessity.DEFAULT

    def skipped_topics(self) -> tuple:
        return tuple(item.topic for item in self.uncertainties
                     if necessity.skipped(item.decision))

    def summary(self) -> str:
        counts: dict = {}
        for item in self.uncertainties:
            counts[item.decision] = counts.get(item.decision, 0) + 1
        parts = [f"{name}={counts[name]}"
                 for name in necessity.DECISIONS if name in counts]
        return f"{self.project}: " + " ".join(parts)


def load_plan(path: str | Path) -> ResearchPlan:
    """추적되는 JSON 하나에서 계획을 읽는다."""
    target = Path(path)
    if not target.is_file():
        raise ResearchPlanError(f"{target}: 조사 계획 파일이 없다")
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchPlanError(f"{target}: 읽을 수 없다 ({exc})") from exc

    if not isinstance(raw, dict):
        raise ResearchPlanError(
            f"{target}: 최상위가 객체여야 한다 (지금 {type(raw).__name__})")

    project = str(raw.get("project") or "").strip()
    if not project:
        raise ResearchPlanError(f"{target}: project 가 비어 있다")

    entries = raw.get("uncertainties")
    if not isinstance(entries, list):
        raise ResearchPlanError(
            f"{target}: uncertainties 는 배열이어야 한다 "
            f"(지금 {type(entries).__name__})")

    seen: list = []
    items: list = []
    for index, entry in enumerate(entries):
        item = _uncertainty_from(target, index, entry)
        if item.topic in seen:
            raise ResearchPlanError(
                f"{target}: uncertainties[{index}].topic={item.topic!r} 가 "
                f"중복이다. 같은 물음에 두 판정이 있으면 어느 것이 우리 결정인지 "
                f"알 수 없다")
        seen.append(item.topic)
        items.append(item)

    return ResearchPlan(path=target, project=project,
                        uncertainties=tuple(items))


def _uncertainty_from(target: Path, index: int, entry) -> Uncertainty:
    where = f"{target}: uncertainties[{index}]"
    if not isinstance(entry, dict):
        raise ResearchPlanError(
            f"{where} 는 객체여야 한다 (지금 {type(entry).__name__})")

    for field in COMPUTED_FIELDS:
        if field in entry:
            raise ResearchPlanError(
                f"{where}.{field} 가 적혀 있다. 판정은 파일이 적는 것이 아니라 "
                f"impact 와 internal_evidence 에서 **계산된다** — 파일이 판정을 "
                f"적을 수 있으면 조사를 건너뛰고 싶은 쪽이 그냥 그렇게 쓰면 된다")

    values = {}
    for field in PLAN_FIELDS:
        value = str(entry.get(field) or "").strip()
        if not value:
            raise ResearchPlanError(
                f"{where}.{field} 가 비어 있다. 빈 칸으로 들어간 결정은 나중에 "
                f"누가 왜 정한 것인지 알 수 없다")
        values[field] = value

    if values["impact"] not in necessity.IMPACTS:
        raise ResearchPlanError(
            f"{where}.impact={values['impact']!r} 는 알 수 없다. "
            f"가능: {list(necessity.IMPACTS)}")
    if values["internal_evidence"] not in necessity.EVIDENCE_LEVELS:
        raise ResearchPlanError(
            f"{where}.internal_evidence={values['internal_evidence']!r} 는 "
            f"알 수 없다. 가능: {list(necessity.EVIDENCE_LEVELS)}")

    return Uncertainty(**values)
