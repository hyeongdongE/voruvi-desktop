"""명세가 **어느 판정 위에 서 있는가** — 소산(lineage) 판정.

## 무엇이 통과했었나 (G0 파일럿 실측 F-03)

```
validate -> ValidationReport  verdict = invalidated
decide   -> PIVOT             (DecisionRecord decision = pivot)
specify  -> 거부됨            "검증 판정이 PIVOT 다. 명세할 단계가 아니다"
advance --to PRODUCT_READY    ->  통과했다
```

부서는 올바르게 거부했는데 게이트는 통과시켰다. 이유는 둘이다.

1. **게이트가 `verdict` 값을 보지 않는다.** `REQUIRED` 는 Artifact 가 **있는지**만
   보고, `SUFFICIENCY` 는 근거가 하나 이상인지만 본다.
2. **명세에 소산이 없었다.** 통과한 `ProductSpec` 은 1차(validated) 보고서로 쓴
   것인데, 어느 보고서에서 나왔는지 적을 칸이 아예 없었다. §6-2 의 신선도 검사는
   `EngineeringResult` 에만 걸려 있고 **명세가 태어나는 자리에는 없었다.**

`company/freshness.py` 가 "낡음이 태어나는 자리에 규칙이 없으면 그 자리가 스스로를
건강하다고 보고한다" 고 적어 둔 것과 같은 병이고, 그 문장은 `BUILD_READY` 에 대해
쓰였는데 `PRODUCT_READY` 에도 그대로 해당한다는 것이 이번에 실증됐다.

## 이 모듈이 하는 것과 하지 않는 것

**하는 것**: 두 Artifact 를 받아 어긋난 이유를 돌려준다. 부작용이 없다.

**하지 않는 것**: 게이트에 자기를 배선하지 않는다. `company/gates.py` 는 헌법
파일이고, 그 배선은 ACP 로 사람에게 올렸다 (`evolution/proposals/ACP-0022-*`).
**그 제안은 사람이 적용했다** — 지금 `gate_problems()` 는
`QUALITY[(VALIDATION, PRODUCT_READY)]` 로 실제로 불린다. 이 모듈이 여전히
하지 않는 것은 **자기를 배선하는 일**이고, 그것은 앞으로도 사람 몫이다.

## 제품 지식을 담지 않는다

`company/metrics/decision.py` 에 숫자가 없는 것과 같은 원칙이다. 여기에 제품 이름이나
임계값이 박히면 그것은 모든 제품에 적용되는 진리가 된다. 보는 것은 두 기록의
**관계**뿐이다.
"""

from __future__ import annotations

from .. import contracts

#: 명세가 설 수 있는 유일한 판정. 다른 값이면 명세할 단계가 아니다.
#: 첨자 대신 풀어 받는다 — 판정 코드에 숫자가 들어가면 그 숫자가 규칙이 된다.
VALIDATED, _INVALIDATED, _INCONCLUSIVE = contracts.validation.VERDICTS

#: 이 명세가 어느 Artifact 에서 나왔는지 적는 칸. 계약이 아직 선언하지 않은
#: 선택 칸이라 이름을 한 곳에서만 쓴다 — 두 곳에 적으면 언젠가 오타로 갈라지고,
#: 그때 판정은 조용히 "소산을 못 찾았다" 로 바뀐다.
SOURCE_ARTIFACTS = "source_artifacts"

#: 규칙 이름. **판정은 이 표식으로 고른다 — 사람이 읽는 문장으로 고르지 않는다.**
#:
#: 문장으로 고르면 문구를 고치는 것이 곧 정책을 고치는 것이 된다. 실측: 판정
#: 메시지에서 판정값을 빼자 게이트가 verdict 규칙을 통째로 잃고 `inconclusive`
#: 명세를 통과시켰는데, 두 스위트가 모두 초록이었다. 표식은 번역해도, 문장을
#: 다시 써도 그대로다.
VERDICT_RULE = "verdict"
LINEAGE_RULE = "lineage"


def sources_of(product_spec: dict) -> list[str]:
    """이 명세가 밝힌 출처 Artifact id 들. 밝히지 않았으면 빈 목록."""
    if not isinstance(product_spec, dict):
        return []
    raw = product_spec.get(SOURCE_ARTIFACTS)
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item).strip()]


def problems(product_spec: dict, validation_report: dict) -> list[str]:
    """이 명세가 이 보고서 위에 서 있는가. 빈 목록이면 서 있다.

    두 가지를 본다. 순서가 있고, 둘 다 어긋나면 이유도 둘이다 — 하나로 접으면
    "판정이 나빠서" 와 "다른 보고서를 봤어서" 를 구분할 수 없다.

    1. **판정** — `verdict` 가 `validated` 인가
    2. **소산** — 명세가 밝힌 출처가 이 보고서를 가리키는가
    """
    return [why for _rule, why in findings(product_spec, validation_report)]


def findings(product_spec: dict, validation_report: dict) -> list[tuple[str, str]]:
    """`(규칙 표식, 사람이 읽는 이유)` 쌍. `problems()` 와 같은 순서다.

    **표식을 함께 돌려주는 것이 이 함수가 있는 이유다.** 고르는 쪽이 문장을
    뒤지지 않아도 되게 한다.
    """
    found: list[tuple[str, str]] = []
    report = validation_report if isinstance(validation_report, dict) else {}
    spec = product_spec if isinstance(product_spec, dict) else {}

    verdict = str(report.get("verdict") or "")
    if verdict != VALIDATED:
        found.append((
            VERDICT_RULE,
            f"ValidationReport 의 판정이 {verdict!r} 다. 명세는 {VALIDATED!r} "
            f"위에서만 설 수 있다 — 부서는 이 상태에서 명세를 거부한다"))

    stated = sources_of(spec)
    report_id = str(report.get("artifact_id") or "").strip()
    if not report_id:
        # 식별할 수 없는 보고서 위에는 소산을 세울 수 없다. 건너뛰면 명세가
        # 엉뚱한 보고서를 가리켜도 통과한다 — 조용한 통과는 판정이 아니다.
        found.append((
            LINEAGE_RULE,
            "ValidationReport 에 artifact_id 가 없다. 무엇 위에 선 명세인지 "
            "확인할 수 없으므로 통과시키지 않는다"))
    elif report_id not in stated:
        found.append((
            LINEAGE_RULE,
            f"ProductSpec 이 이 보고서에서 나왔다고 말하지 않는다: "
            f"명세의 출처는 {stated or '(밝히지 않음)'} 인데 지금 보고서는 "
            f"{report_id} 다. 개정 전 보고서로 쓴 명세가 그대로 남아 있을 수 있다"))

    return found


def gate_problems(product_spec: dict, validation_report: dict) -> list[str]:
    """게이트가 보는 것. **소산을 밝히지 않은 명세는 막지 않는다.**

    ## 왜 쓰는 쪽과 다른가

    `problems()` 는 **쓰는 시점**의 검사다. `specify()` 가 방금 만든 명세는
    출처를 알고 있으므로 밝히지 않았다면 그것은 결함이다.

    게이트는 **이미 저장된 것**을 본다. `source_artifacts` 는 G1 에서 생긴
    칸이고, 그 전에 저장된 모든 `ProductSpec` 에는 없다. 없다는 이유로 막으면
    이 규칙은 **예전 기록 전부를 소급해 무효로 만든다.** 실측: 이 규칙을
    게이트에 그대로 걸면 전체 회귀에서 수백 건이 한꺼번에 깨지고, 그 대부분은
    G1 이전 fixture 가 소산 없이 PRODUCT_READY 에 가기 때문이다. 그것은 규칙이
    아니라 마비다. 잰 수는 `evolution/proposals/ACP-0022-g1-gates.md` §영향
    범위에 있다 — **판정 모듈은 제품 지식도 실측치도 들고 있지 않는다.**

    ## 무엇이 실측으로 증명됐나

    G0 파일럿 F-03 이 증명한 것은 둘이다.

        verdict 가 invalidated 인데 통과했다        <- 여기서 막는다
        명세가 개정 전 보고서에서 나왔다              <- 밝혔다면 여기서 막는다

    "밝히지 않았다" 는 **G0 이 증명한 것이 아니다.** 그때는 밝힐 칸 자체가
    없었다. 증명되지 않은 규칙을 게이트에 넣지 않는다.

    ## 그래서 남는 구멍

    소산을 밝히지 않은 명세는 이 검사를 지난다. 그 구멍은 **모든 명세가 칸을
    채우게 된 뒤에** 별도 판단으로 닫는다 — 그때는 "밝히지 않았다" 가 예전
    기록이 아니라 결함을 뜻하기 때문이다. 지금 닫으면 규칙이 아니라 마비다.
    """
    found = findings(product_spec, validation_report)
    if not sources_of(product_spec):
        #: **표식으로 고른다.** 앞선 판은 `if VALIDATED in why` 로 문장을
        #: 뒤졌고, 그래서 판정 문구에서 판정값을 빼는 것만으로 이 규칙이
        #: 게이트에서 사라졌다 (실측: `inconclusive` 가 통과했는데 두 스위트가
        #: 초록이었다). 문장은 사람 것이고 판정은 표식 것이다.
        return [why for rule, why in found if rule == VERDICT_RULE]
    return [why for _rule, why in found]


def satisfied(product_spec: dict, validation_report: dict) -> bool:
    return not problems(product_spec, validation_report)
