# 설계에서 무엇이 제품마다 달라지고 무엇이 같아도 되는가

goal #33 (G2) / task #167 · G0 실측 F-06 에서 나왔다.

## 무엇이 문제였나

1인 CRM 과 집중 타이머가 **사실상 같은 DesignSpec** 을 받았다.

```
accessibility_rules   동일
responsive_rules      동일
states                동일
design_tokens         동일
constraints           동일
visual_direction      brand_tone 한 칸만 다름
```

그리고 그 한 칸이 다른 이유도 좋은 이유가 아니었다 — 각자 **첫 feature 의
user_task 를 그대로 옮긴 것**이라, 목록을 재배열하면 제품의 정체성이 바뀌었다.

화면 쪽 증상이 더 뚜렷했다. 집중 타이머의 세션 화면이

```
primary_action = '변경 저장'
purpose        = '넣어 둔 것을 고치고 처리한다'
components     = [nav-primary, input-text, card-summary, button-primary]
```

집중도 타이머도 세션도 없다. 부품 카탈로그는 열 개 고정이라 **이 제품에
필요한 부품이 하나도 없었다.**

---

## 가르는 기준

**"이 문장이 다른 제품에서도 참인가?"**

참이면 상수여도 된다. 거짓이면 제품에서 와야 한다. 접근성 규칙은 어느
제품에서도 참이다 — 그것을 제품마다 다르게 만드는 것은 개선이 아니라
일관성을 잃는 것이다. 반대로 "저장" 이라는 주 행동은 집중 타이머에서 참이
아니다.

---

## 같아도 되는 것 (상수)

| 무엇 | 어디 | 왜 |
|---|---|---|
| 접근성 규칙 | `skills.accessibility_rules()` | 대비·초점·대체텍스트는 제품과 무관하게 지켜야 한다. 제품마다 다르면 그것은 규칙이 아니다 |
| 반응형 규칙 | `skills.responsive_rules()` | 화면 폭에 대한 약속이지 제품에 대한 약속이 아니다 |
| 상태 목록 | `skills.state_catalog()` | 로딩·빈 상태·오류를 화면마다 다르게 그리면 시스템이 아니다 |
| 디자인 토큰의 **축** | `skills.design_system()` | 색·타이포·간격·라운드·고도라는 **축**은 공통이다. 그 축의 **값**은 레퍼런스 해석에서 나온다 |
| 화면의 레이아웃 골격 | `journey._SCREEN_SHAPES` | `single-column`/`form`/`master-detail`/`dashboard` 는 여정 단계의 성질이다 |
| 시스템 부품 | `skills.design_system()` | 버튼·입력·카드·내비게이션은 **디자인 시스템**이다. 제품마다 새로 만들면 시스템이 없는 것이다 |

## 제품에서 와야 하는 것

| 무엇 | 어디서 오나 | G0 에서는 |
|---|---|---|
| 화면의 목적 | 그 화면에 실린 feature 의 `user_task` | 단계별 상수 문구 |
| 화면의 주 행동 | feature 의 `name` (제품이 `primary` 로 지목하거나, 없으면 `feature_id` 순) | `저장` · `변경 저장` · `새로고침` |
| 제품 고유 부품 | feature 의 `ui_components` | 없었다 — 카탈로그 열 개 고정 |
| 여정 단계 | feature 의 `journey_stage` | 어휘 표로 맞혔다 (F-05) |
| 가치 제안 | 검증된 가설 (`report["hypothesis"]`) | `features[0]["user_task"]` |

---

## 지키는 규칙 셋

**1. 판정 모듈은 제품 어휘를 알지 못한다.**

`journey.py` 는 `session-timer` 가 무엇인지 모른다. 제품이 준 이름을 **옮길
뿐**이다. 부품 이름을 판정 코드가 지어내기 시작하면 그것은 F-05 의 어휘
표와 같은 것이 된다 — 다음 제품에서 무너진다.
`tests/test_company_design.py::test_it_declares_no_constant_beyond_the_allowed_set`
가 이 규칙을 지킨다.

**2. 말하지 않은 것을 지어내지 않는다.**

`ui_components` 를 말하지 않으면 시스템 부품만 남는다. `primary` 를 말하지
않으면 `feature_id` 순으로 **결정적으로** 고른다. feature 가 없는 화면은
상수 문구를 그대로 쓴다. 없는 말을 만들어 내는 것보다 비어 있는 편이 낫다.

**3. 순서가 정체성을 정하지 않는다.**

`value_proposition` 이 `features[0]` 이었을 때, 목록을 뒤집으면 제품이 다른
제품이 됐다. 화면 문구를 처음 고쳤을 때도 같은 병이 생겼다 — 입력 순서의
첫 feature 를 집었다 (리뷰 실측: 파일럿을 뒤집자 `jr-work` 의 주 행동이
'집중 세션 실행' → '완료와 회고'). 지금은 제품이 붙인 `feature_id` 로
정렬한다. `test_screen_wording_does_not_depend_on_input_order` 가 지킨다.

---

## 아직 상수인 것 — 닫혔다고 적지 않는다

| 남은 것 | 왜 아직인가 |
|---|---|
| `visual_direction` 의 `mood` · `color_strategy` · `typography` | 레퍼런스 해석(`references.Interpretation`)에서 나오지만 그 해석이 비어 있으면 기본값이 그대로 나온다. Design Research 가 DesignSpec 에 닿는 것은 **task #168** 의 몫이다 |
| `design_tokens` 의 값 | 위와 같다 — 밀도·장식 원칙이 비면 기본 눈금이 나온다 |
| `_SCREEN_SHAPES` 의 상태 목록 | 화면마다 다른 상태가 필요한 제품이 있을 수 있다. G0 이 그것을 증명하지 않았으므로 지금 바꾸지 않는다 |

## `value_proposition` — 닫혔다 (2026-09-02)

한동안 이 값은 검증된 가설이었고 `problem` 과 같은 문자열이었다. 그 값이
`skills.visual_direction` 을 거쳐 `brand_tone` 으로, `proposals.launch_post`
로 흘러 **아픔을 적은 문장이 제품의 인상이자 출시 문구**가 됐다 (지적 #365).

이제 `specify()` 는 **지어내지 않는다.** 사람이 말하면 그대로 적고, 말하지
않으면 비운다. 비면 `brand_tone` 은 중립 상수로, 출시 문구는 `(미정)` 로
떨어진다 — 모르는 것을 아는 척하는 대신 모른다고 말한다.

**앞선 판의 이 문단은 두 가지를 틀리게 적었다.** 첫째, "계약 변경이 필요하다"
고 했는데 `value_proposition` 은 이미 `contracts/product.py` 의 선택 칸이었다
— 필요한 것은 `specify()` 가 그 값을 받는 것뿐이었고 ACP 는 필요 없었다.
둘째, 주인을 **task #170** 이라고 적었는데 #170 은 문서·제안서 과제라 코드를
고치지 않고 COMPLETED 됐다. 없는 주인을 가리키는 기록은 그 일이 예정돼
있다는 인상만 남긴다 (지적: AC4 문서가 존재하지 않는 주인을 가리킨다).

**문자열이 같은지로 판정하지는 않는다.** 두 칸이 우연히 같을 수도 있고 서로
다른 말로 같은 것을 되풀이할 수도 있어서, 표현의 동일성은 물어야 할 것의
대리물일 뿐이다. 그래서 동일성 검사를 넣는 대신 **지어내는 자리 자체를
없앴다** (사람 결정, 2026-09-02).
