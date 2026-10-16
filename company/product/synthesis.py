"""Evidence -> Insight -> Decision -> Feature. 누가 어느 칸을 채우는지 정한다.

## Run A 에서 무슨 일이 있었나

`specify()` 가 관측 문장을 그대로 MVP 범위로 옮겼다.

    scope[0] = "MVP: 고객이 실제로 무엇을 말하고 했는가: 지인 추천만큼 온라인
                리뷰를 신뢰한다는 응답이 5년 만에 79%에서 42%로 떨어졌다"

관측은 기능이 아니다. 문제는 모델이 잘못 합성한 것이 아니라 **합성하는 단계가
없었다**는 것이다. 이 파일이 그 빈칸이다.

## 네 칸과 주인

| 칸 | 무엇 | 누가 |
|---|---|---|
| Evidence | 밖에서 관측된 것 | `SourceProvider` (회사 밖) |
| Insight | 그 관측들이 무엇에 대한 것인가 | **부서** — 이 파일의 `insights_from()` |
| Decision | 그래서 무엇을 만들 것인가 | **사람** — 코드에 없다 |
| Feature | 그 결정을 적은 명세 | 사람이 준 것을 `Feature` 로 적는다 |

`insights_from()` 이 하는 일은 **묶고 세는 것**뿐이다. 해석 문장을 지어내지
않는다 - 지어내면 그것이 곧 결정이 되고, 결정의 주인이 다시 흐려진다. 사람이
자기 해석을 적어 넣으면(`inputs.json` 의 `insights`) 그것이 우선한다.

## 이 파일이 막는 것

`problems()` 는 **관측을 그대로 옮긴 Feature 를 거부한다.** 문장이 완전히 같으면
길이와 무관하게 막고, 일부만 겹치는 경우는 `MIN_OVERLAP` 이상일 때 본다.
이름(`name`)과 과업(`user_task`)뿐 아니라 완료 조건(`acceptance`)까지 같은 규칙으로 본다 -
완료 조건은 `ProductSpec.acceptance_criteria` 를 거쳐 Engineering task 의
완료 조건이 되므로, 여기서 새면 관측 문장이 구현 기준이 된다.
Run A 의 scope 를 그대로 넣으면 여기서 막힌다. 게이트를 새로 만들지 않고 부서에서 막는 이유는,
게이트를 늘리는 것이 G0 그래프를 바꾸는 일이기 때문이다.
"""

from __future__ import annotations

import re

from .. import contracts, evidence

#: **부분 겹침**을 볼 때 이 길이 미만은 비교하지 않는다.
#: 짧은 조각은 우연히 겹친다 ("친구", "지도").
#:
#: 완전히 같은 문장에는 이 임계값을 적용하지 않는다 - 짧다고 해서 관측이
#: 기능이 되지는 않는다. 길이는 부분 복사를 판단할 때만 쓴다.
MIN_OVERLAP = 12

_NOISE = re.compile(r"[\s\.,·:;!?\"'()\[\]{}<>/\\|~`^\-_=+*%…]+")


def normalize(text: str) -> str:
    """비교용으로 다듬는다. 공백과 문장부호는 차이로 치지 않는다."""
    return _NOISE.sub("", str(text or "")).lower()


def evidence_texts(report: dict) -> list[str]:
    """ValidationReport 안에서 **관측으로 볼 수 있는 문장** 전부."""
    found: list[str] = []
    for record in (report or {}).get("evidence") or []:
        if not isinstance(record, dict):
            continue
        claim = str(record.get("claim") or "")
        if claim:
            found.append(claim)
        found.extend(evidence.observations(record))
    return found


def insights_from(report: dict) -> list[dict]:
    """뒷받침되는 관측을 주제별로 묶는다. **해석하지 않는다.**

    묶는 기준은 Claim 문장 앞의 질문이다 (`skills.ResearchSkill` 이
    "질문: 관측" 형태로 만든다). 질문이 없으면 통째로 한 묶음이다.

    돌려주는 statement 는 "무엇에 대한 관측이 몇 건 있다" 까지다. 그 관측이
    무엇을 뜻하는지는 사람이 적는다.
    """
    grouped: dict[str, list[str]] = {}
    for record in (report or {}).get("evidence") or []:
        if not isinstance(record, dict) or not evidence.is_supported(record):
            continue
        claim = str(record.get("claim") or "")
        topic, _, _ = claim.partition(":")
        topic = topic.strip() or "관측"
        grouped.setdefault(topic, []).extend(
            f"{item} ({record.get('source')})" for item in evidence.observations(record)
        )

    return [
        contracts.insight(
            f"i{index}",
            f"{topic} — 뒷받침되는 관측 {len(items)}건",
            items,
        )
        for index, (topic, items) in enumerate(sorted(grouped.items()), start=1)
    ]


def merge_insights(derived: list[dict], authored: list[dict] | None) -> list[dict]:
    """사람이 적은 해석이 있으면 그것을 함께 둔다. 같은 id 면 사람 것이 이긴다.

    부서가 만든 묶음을 지우지 않는 이유: 사람 해석이 어떤 관측 위에 서 있는지
    되짚을 수 있어야 한다.
    """
    authored = list(authored or [])
    authored_ids = {entry.get("insight_id") for entry in authored}
    return [e for e in derived if e.get("insight_id") not in authored_ids] + authored


def problems(features: list, insights: list, report: dict) -> list[str]:
    """사람이 준 Feature 가 결정인지 관측인지 본다. 빈 목록이면 통과다."""
    if not features:
        return [
            "features 가 없다. 무엇을 만들지는 사람이 정한다 — 관측만으로는 "
            "MVP 범위를 세울 수 없다 (company/contracts/feature.py)"
        ]

    found: list[str] = []
    known = {entry.get("insight_id") for entry in (insights or [])}
    seen: set[str] = set()
    observations = [normalize(text) for text in evidence_texts(report)]

    for index, item in enumerate(features):
        if not isinstance(item, dict):
            found.append(f"features[{index}]: Feature 기록이 아니다")
            continue

        label = str(item.get("feature_id") or index)
        for field in ("feature_id", "name", "user_task"):
            if not str(item.get(field) or "").strip():
                found.append(f"features[{label}].{field} 이 비어 있다")
        if not item.get("acceptance"):
            found.append(
                f"features[{label}].acceptance 가 비어 있다. 무엇이 되면 됐다고 "
                f"할지 없으면 완료 판정이 없다"
            )

        feature_id = str(item.get("feature_id") or "")
        if feature_id in seen:
            found.append(f"features[{label}]: feature_id 가 중복이다")
        seen.add(feature_id)

        insight_ref = str(item.get("insight_ref") or "")
        if insight_ref not in known:
            found.append(
                f"features[{label}].insight_ref={insight_ref!r} 가 insights 에 "
                f"없다. 어느 해석 위에서 정한 것인지 없으면 되짚을 수 없다"
            )

        found.extend(_copy_problems(label, item, observations))

    return found


def _texts_of(item: dict) -> list[tuple[str, str]]:
    """검사해야 할 (자리 이름, 문장) 전부.

    `acceptance` 가 여기 들어 있는 이유: 이 값은 `ProductSpec.acceptance_criteria`
    로 그대로 옮겨지고, 거기서 다시 Engineering task 의 완료 조건이 된다
    (`company/adapters/engineering.py`). 이름만 검사하고 완료 조건을 놓치면
    관측 문장이 구현 완료 조건이 되어 내려간다 - 막으려던 것이 그대로 통과한다.
    """
    found = [
        ("name", str(item.get("name") or "")),
        ("user_task", str(item.get("user_task") or "")),
    ]
    for index, line in enumerate(item.get("acceptance") or ()):
        found.append((f"acceptance[{index}]", str(line)))
    return found


def _copy_problems(label: str, item: dict, observations: list[str]) -> list[str]:
    """관측 문장을 그대로 옮긴 Feature 를 잡는다. Run A 의 결함이 이것이다.

    이름·과업·완료 조건에 **같은 규칙**을 적용한다. 자리에 따라 규칙이 다르면,
    막혔다고 믿는 자리 옆의 열린 자리로 같은 것이 들어온다.

    ## 두 가지를 다르게 본다

        완전히 같다   길이와 무관하게 거부한다. "재방문율이 낮다" 는 짧지만
                      관측이고, 짧다는 이유로 기능이 되지는 않는다
        부분만 겹친다  `MIN_OVERLAP` 이상일 때만 본다. 짧은 조각은 우연히
                      겹치기 때문이다 ("친구", "지도")

    의미가 편집된 문장은 여기서 잡지 않는다. 글자를 견주는 검사이고, 뜻을
    견주는 검사로 넓히지 않는다 - 넓히는 순간 무엇을 막는 검사인지 말할 수
    없게 되고, 통과와 거부의 경계를 사람이 예측할 수 없게 된다.
    """
    found: list[str] = []
    for field, raw in _texts_of(item):
        text = normalize(raw)
        if not text:
            continue
        why = _match(text, observations)
        if why:
            found.append(
                f"features[{label}].{field} 이 관측 문장을 {why}. "
                f"관측은 기능이 아니다 — 그것으로 무엇을 만들지가 결정이다"
            )
    return found


def _match(text: str, observations: list[str]) -> str:
    """이 문장이 관측을 옮긴 것인가. 옮긴 것이면 어떻게 옮겼는지 돌려준다."""
    for observed in observations:
        if not observed:
            continue
        if text == observed:
            return "그대로 옮긴 것이다"
    for observed in observations:
        if len(observed) < MIN_OVERLAP or len(text) < MIN_OVERLAP:
            continue
        if observed in text or text in observed:
            return "그대로 옮긴 것이다 (일부)"
    return ""
