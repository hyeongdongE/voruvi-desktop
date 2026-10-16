"""사람이 정한 것을 파일에서 읽는다 — 실행 입력의 유일한 형식.

## 왜 파일인가

Run A 의 입력(관측 records, founder goal)은 `_workspace/` 안의 파이썬 모듈에
있었고, `_workspace/*` 는 git 이 무시한다. 결과는 스냅샷에 남았지만 **무엇을
넣어서 그 결과가 나왔는지는 남지 않았다.** 다른 PC 에서 같은 실행을 다시 돌릴
방법이 없었다.

그래서 입력을 JSON 두 개로 고정한다. 둘 다 추적되는 자리에 둔다.

    projects/<slug>/sources.json   밖에서 관측된 것 (출처·URL 포함)
    projects/<slug>/inputs.json    사람이 정한 것 (goal / features / 기준)

## 무엇을 검사하나

모양만 본다. 내용의 옳고 그름은 부서와 게이트가 본다
(`company/product/synthesis.py`). 다만 **비어 있는 칸은 여기서 막는다** -
빈 칸으로 들어간 결정은 나중에 누가 정한 것인지 알 수 없다.

오류 메시지에는 어느 파일 어느 자리가 무엇을 기대했는지 적는다. 'invalid' 만
돌려주면 고칠 수 없다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from ..contracts.criterion import CRITERION

#: inputs.json 의 필수 칸.
#: **Founder 는 WHAT 과 WHY 만 말한다.**
#:
#: 앞선 판은 `features` 를 필수로 요구했다 — Founder 가 무엇을 만들지까지
#: 정해야 시작할 수 있었다. 그것은 HOW 이고, 조사와 기획을 거쳐 나와야 하는
#: 것이다. Founder 에게 HOW 를 요구하면 조사가 하는 일이 없다.
#:
#: 넷은 조사로 대신할 수 없는 것들이다 — 누구의 문제인지(`target_user`),
#: 지금 무엇이 불편한지(`problem`), 무엇을 왜 만드는지(`founder_goal`).
#: 이것을 시스템이 정하면 그 뒤의 검증은 시스템이 자기 상상을 검증하는 일이
#: 된다.
REQUIRED = ("project", "founder_goal", "target_user", "problem")

#: Feature 하나가 반드시 담아야 하는 칸. 계약(`contracts/feature.py`)과 같다.
FEATURE_FIELDS = ("feature_id", "name", "user_task", "insight_ref", "acceptance")

#: 제품이 **밝힐 수 있는** 칸. 없어도 되지만, 밝히면 그대로 실려야 한다.
#:
#: `_records()` 는 기록을 다시 지으므로 여기 없는 이름은 조용히 버려진다.
#: 실측: `ui` 가 그렇게 버려지고 있었고, `journey_stage` 도 같은 자리에서
#: 사라졌다 — 제품이 단계를 말해도 설계가 못 듣는 상태였다 (F-05 의 뒤쪽).
FEATURE_OPTIONAL = ("ui", "journey_stage", "ui_components", "primary")

#: Insight 하나가 담아야 하는 칸.
INSIGHT_FIELDS = ("insight_id", "statement", "evidence_refs")

#: Founder 필수조건 하나가 담아야 하는 칸.
#:
#: G0 파일럿에서 Founder 는 "4~6화면 · 반응형 · empty/error/completed 상태 ·
#: 특정 제품 복제 금지" 를 요구했다. 그것이 **어느 계약에도 담기지 않아**
#: `inputs.json` 의 `notes` 에만 남았고, 아무도 판정하지 않았다 (F-03 부속).
#: 판정하려면 판정할 것이 하나씩 있어야 한다.
CONSTRAINT_FIELDS = ("constraint_id", "statement")


class InputError(ValueError):
    """입력 파일을 쓸 수 없다. 어디가 왜 잘못됐는지 메시지에 담는다."""


@dataclass
class ProjectInputs:
    """한 프로젝트의 사람 입력."""

    path: Path
    project: str
    founder_goal: str
    #: **누구의 문제인가.** 조사로 대신할 수 없다 — 대상을 시스템이 고르면
    #: 그 뒤의 관측은 고른 대상을 확인하는 일이 된다.
    target_user: str = ""
    #: **지금 무엇이 불편한가.** 검증할 가설의 출발점이다.
    problem: str = ""
    #: Founder 가 못박은 "반드시 있어야 하는 것". 선택.
    must_have: list[str] = field(default_factory=list)
    features: list[dict] = field(default_factory=list)
    insights: list[dict] = field(default_factory=list)
    success_criteria: list[dict] = field(default_factory=list)
    non_goals: list[str] = field(default_factory=list)
    #: Founder 가 못박은 조건. 선택이지만, 적으면 명세에 그대로 실린다.
    constraints: list[dict] = field(default_factory=list)
    #: **이 제품이 무엇을 주는가.** 선택이고, 적으면 명세에 그대로 실린다.
    #: 적지 않으면 빈 문자열로 남고 `specify()` 는 그 칸을 만들지 않는다 —
    #: `problem` 이나 feature 문장에서 지어내지 않는다 (지적 #365).
    #:
    #: 실측(#410): 이 칸이 없어서 CLI 로 만든 모든 ProductSpec 에 가치 제안이
    #: 없었고, 두 제품의 `visual_direction` 이 바이트 단위로 같아졌다.
    value_proposition: str = ""

    def summary(self) -> str:
        return (f"{self.project}: features={len(self.features)} "
                f"insights={len(self.insights)} "
                f"success_criteria={len(self.success_criteria)} "
                f"constraints={len(self.constraints)}"
                + (" value_proposition=있음" if self.value_proposition else ""))


def load(path: str | Path) -> ProjectInputs:
    """inputs.json 을 읽어 검사한다. 통과하지 못하면 InputError."""
    target = Path(path)
    raw = _read(target)

    #: **공백만 적은 것은 적지 않은 것이다.** `not raw.get(key)` 로 보면
    #: `target_user="   "` 가 통과하고, 그 뒤 `lead.specify` 는 그 값을
    #: 거짓으로 보아 **관측 한 줄과 가설로 조용히 되돌아간다** — Founder 가
    #: 말했다고 믿는 자리에 예전 값이 앉는다 (리뷰 지적). 이 파일이 이미
    #: 정의해 둔 `_filled()` 를 쓴다.
    missing = [key for key in REQUIRED if not _filled(raw.get(key))]
    if missing:
        raise InputError(
            f"{target}: 빠진 칸 {missing}. inputs.json 은 최소 "
            f"{list(REQUIRED)} 를 담아야 한다"
        )

    #: **features 는 더 이상 Founder 의 몫이 아니다.** 적었으면 그대로 싣고,
    #: 없으면 빈 목록이다 — 없다고 해서 관측 문장에서 만들어 내지 않는다
    #: (Run A 회귀 금지). 채우는 것은 조사 근거를 가진 쪽의 일이다.
    features = _records(target, raw.get("features") or [], "features",
                        FEATURE_FIELDS, optional=FEATURE_OPTIONAL)
    for index, entry in enumerate(features):
        if not entry.get("acceptance"):
            raise InputError(
                f"{target}: features[{index}].acceptance 가 비어 있다. "
                f"무엇이 되면 됐다고 부를지 없으면 완료 판정이 없다"
            )

    insights = _records(
        target, raw.get("insights") or [], "insights", INSIGHT_FIELDS)
    success = _criteria(target, raw.get("success_criteria") or [])
    constraints = _records(
        target, raw.get("constraints") or [], "constraints",
        CONSTRAINT_FIELDS)

    #: Founder 가 못박은 "이건 반드시 있어야 한다". 선택이고, 적으면
    #: 기획이 그것을 근거로 삼는다. HOW 를 지정하는 것이 아니라 결과를
    #: 못박는 자리다.
    must_have = [str(line).strip() for line in (raw.get("must_have") or [])
                 if str(line).strip()]

    #: 적지 않았으면 빈 문자열. 공백만 적은 것도 적지 않은 것으로 본다 —
    #: 빈 값을 실어 보내면 "말했는데 내용이 없다" 와 "말하지 않았다" 를
    #: 구분할 수 없다.
    value_proposition = str(raw.get("value_proposition") or "").strip()

    return ProjectInputs(
        path=target,
        project=str(raw["project"]),
        founder_goal=str(raw["founder_goal"]),
        target_user=str(raw["target_user"]).strip(),
        problem=str(raw["problem"]).strip(),
        must_have=must_have,
        value_proposition=value_proposition,
        features=features,
        insights=insights,
        success_criteria=success,
        non_goals=[str(line) for line in (raw.get("non_goals") or [])],
        constraints=constraints,
    )


def _read(target: Path) -> dict:
    if not target.is_file():
        raise InputError(f"{target}: 입력 파일이 없다")
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"{target}: 읽을 수 없다 ({exc})") from exc
    if not isinstance(raw, dict):
        raise InputError(
            f"{target}: 최상위가 object 여야 한다 (지금 {type(raw).__name__})")
    return raw


def _filled(value) -> bool:
    """이 값이 실제로 채워져 있는가. 공백만 있는 문자열은 빈 것이다."""
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def _records(target: Path, raw, label: str, fields: tuple[str, ...],
             optional: tuple[str, ...] = ()) -> list[dict]:
    if not isinstance(raw, list):
        raise InputError(
            f"{target}: {label} 은 배열이어야 한다 (지금 {type(raw).__name__})")
    found: list[dict] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise InputError(
                f"{target}: {label}[{index}] 이 object 가 아니다 "
                f"(지금 {type(entry).__name__})")
        # 공백만 있는 값은 빈 것이다. `"   "` 는 참이라 그냥 두면 통과하고,
        # 그 뒤에는 빈 칸으로 들어간 결정이 누가 정한 것인지 알 수 없게 된다.
        empty = [key for key in fields if not _filled(entry.get(key))]
        if empty:
            raise InputError(
                f"{target}: {label}[{index}] 의 빈 칸 {empty}. "
                f"필요한 칸: {list(fields)}")
        record = {key: entry[key] for key in fields}
        #: 밝힌 선택 칸은 **옮긴다.** 없으면 만들지 않는다 — 없는 것과
        #: 비어 있는 것은 다르고, 지어낸 기본값은 제품이 한 말이 아니다.
        for key in optional:
            if key in entry and _filled(entry.get(key)):
                record[key] = entry[key]
        found.append(record)
    return found


def _criteria(target: Path, raw) -> list[dict]:
    """SuccessCriterion 은 계약이 이미 모양을 정해 뒀다. 그것으로 본다."""
    if not isinstance(raw, list):
        raise InputError(
            f"{target}: success_criteria 는 배열이어야 한다 "
            f"(지금 {type(raw).__name__})")
    found: list[dict] = []
    for index, entry in enumerate(raw):
        problems = CRITERION.problems(entry)
        if problems:
            raise InputError(
                f"{target}: success_criteria[{index}] — {problems[0]}")
        found.append(dict(entry))
    return found
