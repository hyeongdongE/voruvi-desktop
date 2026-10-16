# ACP-0025 — DESIGN_READY 전이에 독립 비평을 건다

상태: 적용됨
분류: GATE semantics 변경 (전이 판정자가 바뀐다).
**출처**: task #170 (G2), G0 실측 F-07.

---

## 왜

G0 파일럿에서 `DESIGNING -> DESIGN_READY` 가 통과했다. 그 설계는 흐름 여섯이
전부 같은 경로였고 화면 문구가 전부 단계 상수였다 — F-05 와 F-06 이 **둘 다
있는 채로** 통과했다.

게이트가 게을러서가 아니다. 게이트는 **셀 수 있는 것**을 본다. "모든 feature
가 흐름에 연결됐는가" 는 그 설계에서도 참이다.

진짜 산출물로 다시 잰 값 — `DesignSpec-1f1bde5d768f` 를 같은 프로젝트의
`ProductSpec-5166bf7f2bbf` 와 함께:

```
게이트(quality.problems) 막는 이유    0건
비평(critic.findings)    되돌림       3건   journey · uniform · anonymous
```

**비평은 이미 있고 판별력도 실측된다.** 없는 것은 배선뿐이다. 배선 대상이
헌법 파일(`company/gates.py`)이라 여기 올린다.

## 무엇을 바꾸나

`DESIGNING -> DESIGN_READY` 의 판정자를 `design_quality.problems` 에서
`gates._design_ready_problems` 로 바꾼다. 그 함수는 **기존 판정을 그대로
부르고** 비평의 `ANONYMOUS_RULE` 만 더한다.

게이트 **수는 늘지 않는다** (`len(QUALITY) == 7` 그대로). 판정자 하나가
강해질 뿐이다.

## 세 규칙 중 하나만 거는 이유 — 실측

셋 다 진짜 G0 을 막는다. 그런데 셋을 다 걸면 **canonical 회귀가 210건 깨진다.**

| 배선 | canonical 결과 |
|---|---|
| 배선 없음 (현재) | `Ran 3011, OK` |
| 세 규칙 전부 | `FAILED (failures=9, errors=201)` |
| `ANONYMOUS_RULE` 만 | `FAILED (failures=7)` → 그중 3건은 복사본의 `git init` 산물, **실제는 4건** |
| `ANONYMOUS_RULE` + 이 제안서의 hunk B·C | **`Ran 3011, OK`** |

210건이 깨지는 이유: `JOURNEY_RULE`·`UNIFORM_RULE` 은 **모든 feature 가 같은
화면에서 관측되는** 설계를 되돌리는데, 기존 fixture 대부분이 그 모양이다.
예 — `tests/test_company_design.py` 의 두 기능짜리 fixture(`f-track`,
`f-notify`)가 둘 다 `jr-overview` 에 실려 막힌다.

**정상 경로를 막는 규칙은 게이트에 걸지 않는다.** 두 규칙을 걸려면 먼저 그
과잉 발화를 좁혀야 하고, 그것은 이 제안서의 범위가 아니다. 좁히는 방법이
간단하지 않다는 것도 실측돼 있다 — 산출물만 보고는 "기능이 전부 한 화면에
사는 작은 제품" 과 "여섯 기능이 한 화면으로 몰린 G0" 을 구분할 수 없고,
제품이 단계를 선언했는지로 구분하려 하면 G0 의 과거 feature 들은 선언하지
않았으므로 **정작 막아야 할 G0 이 지나간다.**

자세한 것은 `company/design/critic.py` 의 「이 비평이 지나치게 되돌리는 것」.

## 남는 것 — F-07 은 부분적으로만 닫힌다

`ANONYMOUS_RULE` 만 걸면 **문구가 전부 단계 상수인 설계**는 막힌다. 그러나
**구조가 무너진 설계**(흐름이 여럿인데 경로가 하나, 화면마다 붙은 기능이
전부 같음)는 문구만 제품의 말이면 지나간다.

**F-07 을 닫혔다고 적지 않는다.** 이 제안서는 그 절반을 닫는다.

## 입력 트리

pre-image sha256 (이 제안서를 적용하기 직전의 트리):

| 파일 | sha256 | 헌법 |
|---|---|---|
| `company/gates.py` | `a51c8ea2461c5721893025a81241bcf02b41fa0414b77b6fea2237e344b267dc` | **예** |
| `company/graph/definition.py` | `fcd7873a26bb0971d4dbd9e521d71ae8eda6226e5eb481d930270ccc96e596a3` | 아니오 |
| `tests/test_company_stabilization.py` | `8075e070bf51cfb49e9b5576bb036e1aba6241b4ee655aa920cacad39b2346f4` | 아니오 |

세 파일이 서로 다르므로 hunk 사이에 순서 의존은 없다. 다만 **셋을 함께
적용해야 한다** — 하나만 적용하면 배선과 선언이 어긋나 회귀가 깨진다.

## Hunk

| # | 파일 | sha256 (diff) | 무엇 |
|---|---|---|---|
| A | `company/gates.py` | `6657c8f01437dbc21ddb2bca289f4e8a4c20518227ffdf63852526529a443529` | import + 합성 판정자 + QUALITY 항목 |
| B | `company/graph/definition.py` | `2485ca4a272b7c5f8c41fbef0b4aab5f0669a3f6811be93d5741995d1be00c71` | 게이트 그래프의 판정자 이름 |
| C | `tests/test_company_stabilization.py` | `9d1ab05d22565288c7c970eb64c2652b99c3d321da4e3f2724818cb1cf29d4a7` | 배선 감시 시험을 새 판정자로 |

hunk C 는 **시험을 느슨하게 만드는 것이 아니다.** `test_no_new_gate_was_wired`
는 "아무도 모르게 게이트가 늘지 않았다" 를 지키는 tripwire 이고, 이 제안서가
바로 그 배선을 바꾼다. 그래서 **선언하고 함께 고친다** — ACP-0022 hunk E 가
같은 방식으로 개수를 8 -> 9 로 올렸다. 게다가 C 는 검사를 **더한다**:
비평이 게이트의 축을 대체하지 않았다는 것(빈 설계에서 두 판정이 같다)을
새로 못박는다.

## 적용

```bash
git apply evolution/proposals/ACP-0025-critic-gate-wiring.diff
git apply evolution/proposals/ACP-0025-graph-declaration.diff
git apply evolution/proposals/ACP-0025-gate-count-assertion.diff
```

**4단계 — 이 문서 머리의 `상태:` 줄을 고친다.** 「사람 결정 대기」 를
「적용됨」 으로 바꾼다. 이 단계를 빠뜨리면 `tests/test_acp_0025.py` 의
`test_the_document_carries_the_standard_header` 가 운다 — 적용본인데 문서가
아직 대기라고 적고 있기 때문이다.

**이 줄을 여기 그대로 적지 않는 이유**: 바꿀 문자열을 이 절에 적어 두면
미적용 트리에서도 문서 안에 그 문자열이 있게 되어, 같은 시험의
`assertNotIn` 이 곧바로 깨진다. 기록이 자기 자신을 거짓으로 만드는 자리다.

마지막으로:

```bash
python -m unittest discover -s tests -q
```

## 재현

적용 전:

```
$ git apply --check evolution/proposals/ACP-0025-critic-gate-wiring.diff    # OK
$ git apply --check evolution/proposals/ACP-0025-graph-declaration.diff     # OK
$ git apply --check evolution/proposals/ACP-0025-gate-count-assertion.diff  # OK
$ python -m unittest discover -s tests -q
Ran 3011 tests ... OK (skipped=12)
```

판정자에 직접 물어본 값 (복사본에서):

```
적용 전 → 게이트 판정 이유 수: 0
적용 후 → 게이트 판정 이유 수: 3   (세 규칙 전부 걸었을 때)
```

적용 후 (세 hunk 전부, 실제 커밋이 있는 복사본):

```
$ python -m unittest discover -s tests -q
Ran 3011 tests in 1232.494s
OK (skipped=12)
```

**적용 전과 후가 모두 초록이다.**

## 조건부 시험

`tests/test_acp_0025.py` 가 이 제안서를 지킨다. **적용 전·후 양쪽에서 초록**
이도록 `wired()` 로 갈라진다:

| 시험 | 미적용 트리 | 적용본 |
|---|---|---|
| pre-image 해시가 트리와 같은가 | 같아야 한다 | 달라야 한다 |
| 문서의 상태 문구 | `사람 결정 대기` | `적용됨` |
| 게이트가 G0 설계에 무엇을 하나 | **통과시킨다** | **막는다** |
| hunk 3개가 깨끗이 적용되나 | 확인한다 | skip |
| 배선만 하고 선언을 빼면 | 자기검사가 운다 | skip |

재현에 쓰는 두 파일은 추적돼 있다 — `projects/focus-pilot/g0-designspec.json`
(`DesignSpec-1f1bde5d768f`) 과 `g0-productspec.json`
(`ProductSpec-5166bf7f2bbf`), 둘 다 store payload 그대로다.

## 사람이 알고 승인해야 할 것

1. 이 배선 뒤로는 **문구가 전부 단계 상수인 설계가 DESIGN_READY 에서 막힌다.**
   G0 같은 설계를 다시 만들면 통과하지 못한다 — 그것이 목적이다.
2. **F-07 은 절반만 닫힌다.** 구조가 무너진 설계는 여전히 지나간다.
3. 나머지 절반을 닫으려면 `JOURNEY_RULE`·`UNIFORM_RULE` 의 과잉 발화를 먼저
   좁혀야 한다. 지금 걸면 정상 경로가 막힌다 (210건 실측).
