"""DESIGN_READY 이전 독립 비평 — **만든 쪽이 아닌 눈으로 본다.**

## 무엇이 통과했었나 (G0 파일럿 실측 F-07)

```
$ python -m company advance --project 4 --to DESIGN_READY
DESIGNING -> DESIGN_READY
```

F-05(여섯 기능이 전부 한 단계로 몰려 집중 세션 화면이 없음)와 F-06(제품과
무관한 상수 설계)이 **둘 다 있는 채로** 통과했다. 게이트가 게을러서가 아니다.
게이트는 **셀 수 있는 것**을 본다 (§6-1 이 의도적으로 그렇게 정했다):

| 게이트가 센 것 | 그때 상태 | 통과 |
|---|---|---|
| 모든 feature 가 흐름에 연결됐는가 | 흐름 6개 존재 (전부 같은 경로) | 예 |
| Happy Path 가 있는가 | 6개 다 happy_path=True | 예 |
| 흐름이 가리키는 화면이 실재하는가 | 둘 다 실재 | 예 |
| loading/empty/error 커버 | 세 화면에 나눠서 존재 | 예 |

**세어서 맞는 것과 말이 되는 것은 다르다.** 6개 흐름이 전부 같은 경로여도
"모든 feature 가 흐름에 연결됐다" 는 참이다.

## 그래서 무엇을 보나 — 세지 않는다

새 임계값을 만들지 않는다. G0 이 증명하지 않은 규칙도 넣지 않는다. 보는 것은
**구조적 모순**뿐이다 — 두 사실이 같은 설계 안에서 서로를 부정하는 자리.

| 규칙 | 종류 | 무엇이 모순인가 | G0 실측 |
|---|---|---|---|
| `JOURNEY_RULE` | 정합성 | 흐름이 여럿인데 경로가 하나 | 6개 흐름, 경로 1종 |
| `UNIFORM_RULE` | 판별력 | 화면이 여럿인데 어느 기능이 어느 화면인지 구분되지 않는다 | 세 화면이 **똑같이** 여섯 기능 전부에 연결 |
| `ANONYMOUS_RULE` | 판별력 | 이 설계가 **어느 제품의 것인지** 말하지 않는다 | 문구가 전부 단계 상수 |

`UNIFORM_RULE` 이 판별력인 이유: 화면마다 붙은 기능 집합이 전부 같으면 그
연결은 어느 기능이 어디에 사는지 **아무것도 말하지 않는다.** 여섯 기능이 한
단계로 몰렸다는 F-05 가 산출물에 남긴 자국이 정확히 이 모양이다.

`ANONYMOUS_RULE` 이 판별력인 이유: 설계가 상수 문구만 담고 있으면 그것은 다른
제품의 설계와 **구분되지 않는다.** 근거가 아무것도 배제하지 못하면 근거가
아니다 — 두 제품이 같은 설계를 받았다는 F-06 이 이 모양이었다.

## 이 모듈이 하지 않는 것

**게이트에 자기를 배선하지 않는다.** `company/design/quality.py` 는 헌법
파일이고 그 배선은 ACP 로 사람에게 올린다 (task #170).

**만든 쪽의 판단을 근거로 쓰지 않는다.** `review.ReviewResult` 도
`quality.Verdict` 도 읽지 않는다 — `DesignLead.design()` 이 그것들을 이미
돌리므로, 그 결과를 근거로 삼으면 만든 쪽이 자기를 통과시킨 것을 다시 세는
셈이다. 산출물만 본다.

**제품 지식을 담지 않는다.** 어느 제품인지 알지 못하고, 설계가 스스로와
어긋나는지만 본다.

## 이 비평이 지나치게 되돌리는 것 — 알면서 남긴다

**모든 feature 가 같은 화면에서 관측되는 제품은 걸린다.** `journey.py` 는
entry·overview 화면에 모든 feature 를 구조적으로 붙이므로(`or stage in
ALWAYS_STAGES`), 기능들이 전부 한 화면에 살면 화면마다 붙은 기능 집합이
같아지고 `UNIFORM_RULE` 이 걸린다. 흐름까지 같은 경로가 되면 `JOURNEY_RULE`
도 걸린다. 실측:

    work 2개              -> ['journey', 'uniform']   (되돌린다)
    work 1개              -> ['uniform']              (흐름이 하나라 journey 는 안 걸림)
    미선언 2개             -> ['journey', 'uniform']
    work 1 + 미선언 1      -> []                       (사는 화면이 갈린다)
    work 1 + intake 1     -> []

**"단계가 하나뿐이면 반드시 걸린다" 가 아니다.** 앞선 판은 그렇게 적었는데
반례가 있다 — `work 1 + 미선언 1` 은 단계가 하나뿐이지만 두 기능이 다른
화면에서 관측되므로 걸리지 않는다. 조건은 단계의 수가 아니라 **관측되는
화면이 갈리는가**다. (독립 리뷰 R-3 이 이 부정확을 잡았다.)

**이것은 설계가 게을러서가 아니라 구조가 강제한 것이다.** 그런데 G0(여섯
기능이 한 단계로 몰린 것)도 산출물에서는 **똑같은 모양**으로 보인다.
DesignSpec 만 보고 둘을 구분할 방법이 지금은 없다 — 구분하려면 제품이 단계를
선언했는지를 봐야 하는데, G0 의 과거 feature 들은 `journey_stage` 를 선언하지
않았으므로 그 조건을 걸면 정작 G0 이 지나가 버린다.

그래서 **좁히지 않고 한계로 남긴다.** 되돌려지는 경계를 시험
(`test_a_single_stage_product_is_sent_back_too`)으로 고정해 두었으니, 누군가
이 동작을 바꾸면 그 시험이 깨져서 여기 적힌 판단을 다시 보게 된다. 배선을
올릴 때(#170 ACP) 이 과잉 발화를 명시한다 — **모르고 배선하는 것과 알고
배선하는 것은 다르다.**

## 이 비평이 조용히 죽을 수 있는 자리

`ANONYMOUS_RULE` 의 판별은 `journey._SCREEN_SHAPES` 문구와의 **정확한 문자열
일치**다. 만든 쪽이 상수 문구를 한 글자만 고치거나 `journey` 아닌 다른 경로가
설계를 만들면 이 규칙은 아무 소리 없이 아무것도 걸지 않는다. 얼어붙은 G0
fixture 는 그래도 통과하므로 시험이 그 죽음을 알아채지 못한다 (리뷰 F-4).
`test_the_frozen_fixture_still_matches_the_live_constants` 가 그 자리를
지킨다 — 상수가 움직이면 시험이 먼저 깨진다.

## 지운 규칙 — G0 이 증명하지 않았다

앞선 판에는 `ORPHAN_RULE`("완료 조건도 관련 기능도 없는 화면") 이 있었고,
근거 칸에 "jr-entry·jr-overview 가 verifies 0건" 이라고 적혀 있었다.
**진짜 G0 산출물(`DesignSpec-1f1bde5d768f`)을 읽어 보니 그 규칙은 걸리지
않는다** — verifies 는 0건이 맞지만 세 화면 모두 `related_features` 에 여섯
기능이 다 들어 있다. 규칙이 보는 것은 둘 중 **하나라도** 있는가이므로 지난다.

내가 손으로 지은 fixture 만 그 규칙을 걸었다. 그 fixture 는 `related_features`
를 `[]` 로 적었는데 진짜 기록은 그렇지 않다. 증거가 아니라 규칙에 맞춘 예시를
지어낸 것이다 (task #168 에서 리뷰가 같은 것을 지적했다).

그래서 지웠다. 대신 그 자리에서 **진짜로 측정되는** 것을 규칙으로 삼았다 —
세 화면의 기능 집합이 전부 같다는 사실, `UNIFORM_RULE` 이다.
"""

from __future__ import annotations

from .journey import _SCREEN_SHAPES

#: 규칙 이름. **판정은 표식으로 고른다 — 사람이 읽는 문장으로 고르지 않는다.**
#: 문장으로 고르면 문구를 고치는 것이 정책을 고치는 것이 된다 (goal #28).
JOURNEY_RULE = "journey"
UNIFORM_RULE = "uniform"
ANONYMOUS_RULE = "anonymous"


def _flows(design_spec: dict) -> list[dict]:
    raw = design_spec.get("user_flows") if isinstance(design_spec, dict) else None
    return [item for item in (raw or []) if isinstance(item, dict)]


def _screens(design_spec: dict) -> list[dict]:
    raw = design_spec.get("screen_specs") if isinstance(design_spec, dict) else None
    return [item for item in (raw or []) if isinstance(item, dict)]


def _neutral_wording() -> set[str]:
    """단계 상수가 주는 문구들. 제품이 말한 것이 아니다."""
    words: set[str] = set()
    for shape in _SCREEN_SHAPES.values():
        words.add(str(shape.get("purpose") or ""))
        words.add(str(shape.get("primary_action") or ""))
    return {word for word in words if word}


def findings(design_spec: dict) -> list[tuple[str, str]]:
    """`(규칙 표식, 사람이 읽는 이유)` 쌍. 빈 목록이면 되돌릴 이유가 없다."""
    found: list[tuple[str, str]] = []
    flows = _flows(design_spec)
    screens = _screens(design_spec)

    #: **경로를 적은 흐름만 센다.** `steps` 가 비면 그것은 "모두 같은 길을
    #: 간다" 가 아니라 "길을 적지 않았다" 다. 계약도 게이트도 빈 steps 를
    #: 막지 않으므로 여기까지 온다 (리뷰 F-2). `UNIFORM_RULE` 은 같은 가드를
    #: 처음부터 갖고 있었는데 이 규칙에만 없었다.
    walked = [flow for flow in flows if flow.get("steps")]
    paths = {tuple(str(step) for step in flow["steps"]) for flow in walked}
    if len(walked) > 1 and len(paths) == 1:
        found.append((
            JOURNEY_RULE,
            f"흐름이 {len(walked)}개인데 경로는 하나뿐이다: {sorted(paths)[0]}. "
            f"기능마다 여정을 그렸다고 하지만 전부 같은 길을 간다 — 여정이 "
            f"아니라 같은 문장을 여러 번 적은 것이다"))

    related = [tuple(sorted(str(ref) for ref in (screen.get("related_features") or [])))
               for screen in screens]
    distinct = set(related)
    if len(screens) > 1 and len(distinct) == 1 and next(iter(distinct)):
        found.append((
            UNIFORM_RULE,
            f"화면이 {len(screens)}개인데 어느 화면이든 붙은 기능이 똑같다: "
            f"{list(next(iter(distinct)))}. 이 연결은 어느 기능이 어느 화면에 "
            f"사는지 아무것도 말하지 않는다"))

    neutral = _neutral_wording()
    spoken = [
        screen for screen in screens
        if str(screen.get("purpose") or "") not in neutral
        or str(screen.get("primary_action") or "") not in neutral
    ]
    if screens and not spoken:
        found.append((
            ANONYMOUS_RULE,
            "이 설계가 어느 제품의 것인지 말하지 않는다. 모든 화면의 목적과 "
            "주 행동이 단계 상수 그대로여서, 전혀 다른 제품의 설계와 구분되지 "
            "않는다"))
    return found


def problems(design_spec: dict) -> list[str]:
    """되돌릴 이유들. 빈 목록이면 이 비평은 막지 않는다."""
    return [why for _rule, why in findings(design_spec)]


def sends_back(design_spec: dict) -> bool:
    """DESIGN_READY 로 보내기 전에 되돌리는가."""
    return bool(findings(design_spec))
