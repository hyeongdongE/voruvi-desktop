# ACP-0026 — "더 알아본다" 판정 뒤 다시 조사하러 돌아간다

상태: 적용됨
분류: GATE semantics 변경 (전이 간선 하나 + 그 간선의 판정자).
출처: task #175 (goal #37), 프로젝트 #5 Lumina 실측.

---

## 왜

`decide()` 가 `MORE_RESEARCH` 를 내면 상태는 **VALIDATION 에 그대로 머문다**
(`NEXT_STATE[MORE_RESEARCH] = None`). 그런데 `discover` 는 DISCOVERY 에서만
돌고, VALIDATION 에서 갈 수 있는 곳은 `PRODUCT_READY · PIVOT · KILLED` 뿐이다.

**그래서 "더 알아보라" 는 판정을 받고 실제로 더 알아봐도 그 조사를
OpportunityBrief 에 반영할 길이 없다.**

프로젝트 #5(Lumina) 실측: 판정을 받고 웹 조사로 관측 17건을 모았지만,
저장된 brief 는 조사 전 가설(관측 없음 6건) 그대로였다. 조사를 요구하는
판정이 조사 결과를 받지 못한다.

## 무엇을 바꾸나

`VALIDATION -> DISCOVERY` 간선 하나를 열고, **그 문에 판정을 세운다.**

```
QUALITY[(state.VALIDATION, state.DISCOVERY)] = (
    (contracts.DECISION_RECORD, contracts.VALIDATION_REPORT,
     contracts.OPPORTUNITY_BRIEF),
    _more_research_reentry_problems,
)
```

판정자는 **셋**을 본다:

1. DecisionRecord 의 판정이 `"iterate"`(`_DECISION_OF[MORE_RESEARCH]`)인가
2. **그 판정이 지금 보고서에서 나왔는가** — 판정의 `source_artifacts` 안에
   현재 ValidationReport 의 `artifact_id` 가 있는가 (**stale authority**)
3. **그 권한이 아직 쓰이지 않았는가** — 보고서의 `source_artifacts` 안에
   현재 OpportunityBrief 의 `artifact_id` 가 있는가 (**authority replay**)

## stale authority — 왜 둘째 조건이 필요한가

판정만 보면 **한 번 받은 `MORE_RESEARCH` 가 이후의 새 검증 주기에서도 문을
계속 열어 둔다.** 앞선 판이 그랬고, 실측으로 확인됐다: 재진입해서 다시
조사하고 `verdict=validated` / `decide=CONTINUE` 가 된 뒤에도 최신 기록이
아직 `iterate` 라 `evaluate(...).ok == True` 였다.

그것을 구조로 막으려면 "이 판정이 어느 보고서의 것인가" 를 물을 수 있어야
하는데, **기존 schema 로는 물을 수 없다.** `record_decision()` 은 가설
*문장*과 evidence 만 옮기고 보고서 id 를 남기지 않는다. 남은 방법은 문장
비교·시각 비교·순서 추측뿐이고 셋 다 판정 근거가 될 수 없다.

그래서 **최소 lineage 칸 하나**를 더한다 — `DecisionRecord.source_artifacts`.
`ProductSpec.source_artifacts` 와 같은 이름, 같은 자리, 같은 이유다
(ACP-0022 가 "이 명세가 어느 보고서에서 나왔는가" 에 쓴 것).

**schema_version 은 올리지 않는다.** 선택 칸이고, 올리면 계약 검사가 판번호
다른 예전 기록을 전부 거부한다 — `contracts/product.py` 가 같은 이유로 같은
선택을 했고 그 사실을 자기 문서에 적어 두었다.

## 셋째 조건이 필요한 이유 — replay 는 실제로 도달했다

앞선 판(조건 둘)에서 **같은 보고서·같은 판정으로 두 번 되돌아갔다.** 이론상
틈이 아니라 canonical 경로에서 실제로 전이가 성공했다:

```
1회차 재진입: DISCOVERY
복귀 후 보고서: ValidationReport-2cd8ca100fbd | 같은 보고서인가: True
2회차 재진입 허용: True
실제 2회차 전이: DISCOVERY   <- 같은 권한을 다시 썼다
```

`DISCOVERY -> VALIDATION` 은 OpportunityBrief 만 요구하고 `validate()` 는 별도
호출이라, **재검증 없이 돌아오면 보고서가 그대로**이기 때문이다.

### 소진을 어떻게 정의했나 — 새 상태를 저장하지 않는다

재진입의 **효과**는 새 조사(새 OpportunityBrief)다. 그래서 "이미 썼는가" 를
`이 보고서가 지금 조사 위에 서 있는가` 로 묻는다. 한 번 되돌아가 다시
조사하면 새 brief 가 생기고, 그러면 보고서는 지금 조사 위에 선 것이 아니다.

전이 기록을 읽지도, 판정을 사후에 고치지도 않는다. **id 하나를 더 볼 뿐이다.**

실측:

```
1회차 재진입:                 허용
2회차 (같은 권한):            거부  <- "이 판정으로는 이미 다시 조사했다"
재검증만 하고 옛 판정:         거부
새 decide() 뒤:              허용
무관한 판정(PIVOT):           거부
```

**간선만 여는 것은 위험하다.** 판정 없이 되돌아갈 수 있으면 그것은 검증을
건너뛰는 문이 된다. `PIVOT`·`KILLED` 가 DecisionRecord 를 요구하는 것과 같은
자리에 같은 이유로 판정을 둔다.

게이트 수는 **7 -> 8** 로 늘고, 그 수를 세는 시험을 함께 올린다.

## 범위 — 넓히지 않았다

- 새 `EdgeKind` 를 만들지 않았다. 이미 있는 `ITERATE` 를 쓴다.
- `NEXT_STATE[MORE_RESEARCH]` 는 `None` 그대로다. 전이는 사람이 명시적으로
  일으킨다 — 판정이 자동으로 상태를 옮기지 않는다.
- 다른 간선·다른 상태는 건드리지 않는다. graph 재설계가 아니다.

## 입력 트리

pre-image sha256 (이 제안서를 적용하기 직전의 트리):

| 파일 | sha256 | 헌법 |
|---|---|---|
| `company/contracts/decision.py` | `a501149db9fb826ed471267f5af59926191aa742e7ebe2272f36edaebdc156b4` | **예** |
| `company/contracts/validation.py` | `3a3c096a6ada2bcdf396ae90e9ba9fa0c0a832ee4c053b3d4c8a90dc28dd5200` | **예** |
| `company/product/lead.py` | `d88a50b8926134e3b0a39fe257801988cb80514f8551f68af6b2a3f8913172ff` | 아니오 |
| `company/state.py` | `9bc6b2a5bd33ad8646093aca93f21e5c0858c9ffa2d15b689dce1481f7805e5c` | **예** |
| `company/gates.py` | `ab7884ab3c24e376c5111ef02f4386b48d639611695d1205ea11625c7f92e5f8` | **예** |
| `company/graph/definition.py` | `4e591d1c7f9590c7f17a2dc7fcb44a17473235b5ae702de475c445d039aba67e` | 아니오 |
| `tests/test_company_stabilization.py` | `c264717becc3b09f62095dd909a2aa339730b715b7554c3e851e82aa935980b7` | 아니오 |
| `tests/test_company_contracts.py` | `fb56497188efed5e2904f39579f472e2012c710e82ea159a179e12c502b3803d` | 아니오 |

여덟 파일이 서로 다르므로 hunk 사이에 순서 의존은 없다.

**동작에 반드시 필요한 것은 C~H 여섯이다.** 간선만 열면 그래프 자기검사가
울고, 판정자만 더하면 그 판정이 닿을 간선이 없다.

**A·B 는 선언이지 동작 조건이 아니다.** 계약이 선언하지 않은 칸도 payload 에
실리므로(`hypothesis_ref` 선례), 두 hunk 를 빼도 문은 그대로 열리고
stale·replay 도 그대로 막힌다 — 독립 리뷰가 minusA·minusB 로 실측했고 ACP
자체의 해시 시험 말고는 아무것도 울지 않았다. 앞선 판은 여기에 "계약 칸 없이
판정자만 두면 문이 영영 닫힌다" 고 적었는데 **거짓이었다.**

그런데도 헌법 파일 둘을 여는 이유는 **기록의 정합성**이다. 이 두 칸은 게이트가
권한을 판정하는 근거이고, 계약이 그것을 선언하지 않으면 **아무 문서도 설명하지
않는 칸 위에서 권한 판정이 이뤄진다.** `ProductSpec.source_artifacts` 를
선언한 것과 같은 이유다 — 근거가 되는 칸은 계약에 있어야 한다.

**A·B 를 빼고 적용할지는 사람이 정할 수 있다.** 기능은 같고, 달라지는 것은
그 칸이 계약에 적혀 있는가뿐이다.

## Hunk

| # | 파일 | sha256 (diff) | 무엇 |
|---|---|---|---|
| A | `company/contracts/decision.py` | `6b19c50bb2c2187c3832cd6571bbc3eb85f6ef747869b30daae12ae52dccc490` | 판정 -> 보고서 소산 칸 |
| B | `company/contracts/validation.py` | `2666809a04be7a249038d8392ce78d7076a9c9fa6a05ce7bffb05af5e8aa2455` | 보고서 -> 조사 소산 칸 |
| C | `company/product/lead.py` | `5bc004b6b6f1bca33ab37a4a4b00f93562b275fdd7adaec2cd407474847024b6` | 두 자리에 id 를 남긴다 |
| D | `company/state.py` | `1e3158a6e51fed0e8a446d0161e08c5649a3e4e3bd514fb41c72f4518eda51ab` | 간선 |
| E | `company/gates.py` | `dacebc009b789938999bd63e996cb9f1d91bd1010f670156c43bc63f3181b311` | 판정자(인자 셋) + QUALITY |
| F | `company/graph/definition.py` | `e873879616535d4abd6d80529f90f0ade0ea7741045d3e18b4750f4a59baa2e4` | 그래프 선언 |
| G | `tests/test_company_stabilization.py` | `165aeed41c56fbde215776bfc96d97bcf017adeacd1150768faed9db880fd57a` | 게이트 수 7 -> 8 |
| H | `tests/test_company_contracts.py` | `91c091eae242ceecb8e4901bd48a07c413ce2bf53756a546b308edd2370566ed` | 갈라지는 자리 선언 |

**G·H 는 시험을 느슨하게 만드는 것이 아니다.** 둘 다 "아무도 모르게 늘지
않았다" 를 지키는 tripwire 이고 이 제안서가 바로 그 수를 바꾼다. 그래서
**선언하고 함께 올린다** — ACP-0022 hunk E, ACP-0025 hunk C 와 같은 방식이다.
줄이지 않고 올렸다.

## 조건부 시험

`tests/test_acp_0026.py` 가 이 제안서를 지킨다. **적용 전·후 양쪽에서 초록**
이도록 `wired()` 로 갈라진다:

| 시험 | 미적용 트리 | 적용본 |
|---|---|---|
| pre-image 해시가 트리와 같은가 | 같아야 한다 | 달라야 한다 |
| 문서의 상태 문구 | `사람 결정 대기` | `적용됨` |
| `MORE_RESEARCH` 가 상태를 옮기는가 | 아니다 (blocker 의 절반) | 아니다 |
| 재진입 간선이 있는가 | **없다** | **있다** |
| `iterate` 만 문을 여는가 | skip (판정자 없음) | 확인한다 |
| **지금 보고서의 판정만 여는가** | skip | **확인한다** |
| **낡은 판정(다른 보고서)이 막히는가** | skip | **확인한다** |
| 출처를 밝히지 않은 판정이 막히는가 | skip | 확인한다 |
| 판정 낱말이 `_DECISION_OF` 와 같은가 | skip | 확인한다 |
| hunk 8개가 깨끗이 적용되나 | 확인한다 | skip |
| **복사본에 적용해 실제로 열리는가** | **확인한다** | skip |
| **판정 → 전이 → 재조사 → brief 갱신까지 도는가** | **확인한다** | skip |
| 미적용에서 재진입이 막히는가 | 확인한다 | skip |
| 간선만 열고 판정을 빼면 | 자기검사가 운다 | skip |

`test_the_applied_tree_lets_research_reach_the_brief` 가 마지막 한 줄을 잰다 —
복사본에 적용한 뒤 실제 lifecycle 을 돌려 `MORE_RESEARCH` 판정 → DISCOVERY
전이 → `discover` 재실행 → **OpportunityBrief 가 갱신되는 것**까지 확인한다.
간선 유무와 판정자 반환값만 보면 이 제안서가 고치려는 바로 그 문제를 재지
못한다 (독립 리뷰 지적).

## 적용

```bash
git apply evolution/proposals/ACP-0026-hunk-A-decision-lineage.diff
git apply evolution/proposals/ACP-0026-hunk-B-validation-lineage.diff
git apply evolution/proposals/ACP-0026-hunk-C-lead.diff
git apply evolution/proposals/ACP-0026-hunk-D-state-edge.diff
git apply evolution/proposals/ACP-0026-hunk-E-gate-rule.diff
git apply evolution/proposals/ACP-0026-hunk-F-graph.diff
git apply evolution/proposals/ACP-0026-hunk-G-gate-count.diff
git apply evolution/proposals/ACP-0026-hunk-H-branching.diff
```

**마지막으로 이 문서 머리의 `상태:` 줄을 고친다** — 「사람 결정 대기」 를
「적용됨」 으로. 빠뜨리면 `tests/test_acp_0026.py` 가 운다. (바꿀 문자열을
여기 그대로 적지 않는 이유: 적어 두면 미적용 트리에서도 문서 안에 그 문자열이
있게 되어 같은 시험의 `assertNotIn` 이 곧바로 깨진다.)

그리고:

```bash
python -m unittest discover -s tests -q
```

## 재현

적용 전:

```
$ git apply --check evolution/proposals/ACP-0026-hunk-*.diff   # 8/8 OK
$ python -m unittest discover -s tests -q
Ran 3069 tests in 1209.982s
OK (skipped=17)
```

복사본에 여덟 hunk 를 적용하고 **실제 lifecycle 로** 다섯 경우를 잰 값:

```
소산 기록: ['ValidationReport-2d1bdf68641b']

1) 현재 report 의 MORE_RESEARCH        -> 허용
2) 새 ValidationReport 뒤 옛 판정       -> 거부   <- stale authority 가 닫힌다
3) 새 decide() 뒤                      -> 허용
4) 무관한 판정(PIVOT)                  -> 거부
5) forward lifecycle 회귀              -> 없음 (아래 전체 회귀)
```

판정자에 직접 물어본 값:

```
게이트 수: 8
재진입 간선: True
필요 artifact: ('DecisionRecord', 'ValidationReport', 'OpportunityBrief')
지금 보고서의 iterate  -> []
다른 보고서의 iterate  -> 그 판정은 지금 보고서에서 나온 것이 아니다 ...
출처를 밝히지 않음     -> 그 판정은 지금 보고서에서 나온 것이 아니다 ...
pivot/kill/proceed/scale, 판정 없음 -> 전부 거부
```

적용 후 (여덟 hunk + 문서 `상태:` 줄, 실제 커밋이 있는 복사본):

```
$ python -m unittest discover -s tests -q
Ran 3069 tests in 1265.520s
OK (skipped=20)
```

**적용 전과 후가 모두 초록이다.** 두 수는 **같은 트리에서** 잰 것이고, 양쪽
모두 이 제안서의 조건부 시험(`tests/test_acp_0026.py`)이 들어 있는 상태다.
skip 이 17 -> 20 으로 느는 것은 `wired()` 로 갈라지는 시험 셋이 적용본에서
건너뛰기 때문이다.

### 앞선 판의 수치는 재현되지 않았다

이 절에는 한때 적용 전 `3057 / skipped=15`, 적용 후 `3057` 이라고 적혀 있었다.
둘 다 틀렸다 — 적용 전 실측은 `3069 / skipped=17` 이고, 적용 후 `3057` 은
**조건부 시험이 아직 없던 복사본**에서 잰 값이었다. 즉 "적용 후 초록" 을
**이 제안서의 시험이 든 트리에서 잰 적이 없었다** (독립 리뷰 지적).
트리가 바뀐 뒤 다시 재지 않고 옛 수를 그대로 둔 것이다.

### 중간에 한 번 깨졌던 것

hunk 중 갈라지는 자리 선언을 빼고 돌렸을 때 `test_branching_states_offer_exactly_the_required_choices`
가 깨졌다. VALIDATION 의 갈라지는 자리를 정확히 못박는 시험이고, 이 제안서가
바로 그것을 바꾼다. 기대값을 조용히 고치지 않고 **hunk G 로 선언했다.**

## 사람이 알고 승인해야 할 것

1. 이 배선 뒤로는 **VALIDATION 에서 DISCOVERY 로 돌아갈 수 있다.** 되돌림
   간선이 하나 늘어난다.
2. 그 문은 **DecisionRecord 의 판정이 `iterate` 일 때만** 열린다. 판정 없이는
   열리지 않는다 (실측으로 확인).
3. `MORE_RESEARCH` 가 상태를 **자동으로** 옮기지는 않는다. 문이 열릴 뿐이고
   전이는 사람이 일으킨다.
4. `gates.MORE_RESEARCH_DECISION` 과 `product/lead.py` 의
   `_DECISION_OF[MORE_RESEARCH]` 가 어긋나면 이 문이 조용히 닫히거나 조용히
   열린다. 조건부 시험이 두 값을 못박는다.
5. **문은 한 번 쓰면 닫힌다.** 되돌아가 다시 조사하면 새 OpportunityBrief 가
   생기고, 그러면 보고서가 지금 조사 위에 선 것이 아니게 되어 같은 판정으로
   또 돌아갈 수 없다. 다시 열려면 **새로 검증하고 새로 판정**해야 한다.

   이 문서의 앞선 판은 여기에 정반대를 적었다 — "문은 최신 DecisionRecord
   하나만 본다 … 열린 채로 남는다" 고. 그때는 참이었고 그것이 바로 사람이
   반려한 이유(authority replay)다. 설계를 고친 뒤 이 절을 함께 고치지
   않아 **문서가 없는 위험을 경고하고 실제 규칙은 설명하지 않는** 상태로
   남아 있었다 (독립 리뷰 지적).

6. 밝히지 않은 예전 기록(`source_artifacts` 없는 판정·보고서)은 문을 **열지
   못한다.** 모르는 것은 닫는 쪽으로 판정한다.
