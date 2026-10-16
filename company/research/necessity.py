"""조사 필요성 판정 — **제품 지식을 담지 않는다.**

`company/metrics/decision.py` 에 숫자가 하나도 없는 것과 같은 원칙이다. 여기에
topic 이름이 박히면 그것은 이 저장소의 모든 제품에 적용되는 보편적 진리가 된다.
그런 진리는 없다 — 결제가 핵심인 제품에게 가격 조사는 제품의 생사가 걸린 물음이고,
결제가 없는 제품에게는 결정에 들어가지 않는다. `tests/test_company_research.py` 가
구문 트리로 이 사실을 강제한다.

## 두 입력

    impact    이 불확실성이 틀리면 무엇이 무너지는가
    evidence  지금 가진 것으로 답할 수 있는가

무엇이 어느 `impact` 인지는 **제품이 선언한다** (`research-plan.json`). 이 모듈은
그 선언을 판정으로 옮길 뿐이다.

## 세 판정이 서로 다른 이유

    RESEARCH  밖에 나가서 관측한다
    ASSUME    관측할 수 없다. 무엇을 가정했는지 적고 넘어간다
    SKIP      이 물음은 판정에 들어가지 않는다. 아예 묻지 않는다

`ASSUME` 과 `SKIP` 을 한 낱말로 접으면 안 된다. `ASSUME` 은 여전히 Claim 을 남기고
(출처가 `assumption` 이라 게이트를 열지 못한다 — `company/evidence.py`), `SKIP` 은
그 자리를 아예 만들지 않는다. 앞의 것은 "모르는 채로 간다" 는 정직한 기록이고
뒤의 것은 "이 물음은 우리 것이 아니다" 라는 범위 선언이다.

G0 파일럿이 증명한 것은 `SKIP` 하나다 — 결제가 없는 제품에게 지불 의사를 묻고,
답이 없다는 이유로 게이트가 막았다 (F-01). `ASSUME` 은 예전 동작 그대로 둔다.
"""

from __future__ import annotations

# ------------------------------------------------------------------ impact
#
# 이 불확실성이 틀리면 무엇이 무너지는가. 값은 **제품이 고른다.**

#: 틀리면 제품이 성립하지 않는다.
IMPACT_KILL = "kill"
#: 틀리면 무엇을 만들지가 달라진다.
IMPACT_SCOPE = "scope"
#: 틀려도 어떤 결정도 바뀌지 않는다.
IMPACT_COSMETIC = "cosmetic"

IMPACTS = (IMPACT_KILL, IMPACT_SCOPE, IMPACT_COSMETIC)

# ---------------------------------------------------------------- evidence
#
# 지금 가진 것으로 답할 수 있는가.

#: 가진 것이 없다.
EVIDENCE_NONE = "none"
#: 일부는 답할 수 있으나 물음을 닫지는 못한다.
EVIDENCE_PARTIAL = "partial"
#: 이미 답이 있다. 밖에 나갈 이유가 없다.
EVIDENCE_SUFFICIENT = "sufficient"
#: 밖에서 관측할 수 있는 것이 아니다 (아직 없는 사용자의 행동 같은 것).
EVIDENCE_UNOBSERVABLE = "unobservable"

EVIDENCE_LEVELS = (EVIDENCE_NONE, EVIDENCE_PARTIAL,
                   EVIDENCE_SUFFICIENT, EVIDENCE_UNOBSERVABLE)

# ---------------------------------------------------------------- decision

RESEARCH = "RESEARCH"
ASSUME = "ASSUME"
SKIP = "SKIP"

DECISIONS = (RESEARCH, ASSUME, SKIP)

#: 계획에 없는 topic 은 **조사한다.** 판정하지 못한 것을 "필요 없다" 로 읽으면,
#: 선언을 빠뜨리는 것이 조사를 건너뛰는 가장 쉬운 방법이 된다.
DEFAULT = RESEARCH


class NecessityError(ValueError):
    """판정할 수 없는 입력. 무엇이 왜 잘못됐는지 메시지에 담는다."""


def decide(impact: str, evidence: str) -> str:
    """이 불확실성을 어떻게 할 것인가. 같은 입력이면 언제나 같은 답이다.

    순서가 있다. 앞의 규칙이 걸리면 뒤는 보지 않는다.

    1. 이미 답이 있으면 밖에 나가지 않는다              -> SKIP
    2. 틀려도 결정이 바뀌지 않으면 묻지 않는다           -> SKIP
    3. 관측할 수 없으면 가정을 적고 넘어간다             -> ASSUME
    4. 나머지는 조사한다                               -> RESEARCH

    2번이 3번보다 **앞에** 있는 이유: 판정에 들어가지 않는 물음이라면 관측
    가능한지 여부도 물을 필요가 없다. 순서를 뒤집으면 결정에 쓰이지 않는 가정이
    기록에 쌓이고, 그 기록은 읽는 사람의 시간을 쓴다.
    """
    if impact not in IMPACTS:
        raise NecessityError(
            f"impact={impact!r} 는 알 수 없다. 가능: {list(IMPACTS)}")
    if evidence not in EVIDENCE_LEVELS:
        raise NecessityError(
            f"evidence={evidence!r} 는 알 수 없다. 가능: {list(EVIDENCE_LEVELS)}")

    if evidence == EVIDENCE_SUFFICIENT:
        return SKIP
    if impact == IMPACT_COSMETIC:
        return SKIP
    if evidence == EVIDENCE_UNOBSERVABLE:
        return ASSUME
    return RESEARCH


def skipped(decision: str) -> bool:
    """물음 자체를 만들지 않는 판정인가.

    이 값이 참인 topic 은 Skill 을 돌리지 않는다. Claim 이 생기지 않으므로
    근거 충분성 검사도 그 자리를 보지 않는다 — 게이트에 규칙을 더하지 않고
    F-01 을 닫는 자리다.
    """
    return decision == SKIP
