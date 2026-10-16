# ACP-0030 — Founder 가 승인한 제품 실험

상태: 적용됨
분류: 헌법 변경 5 hunk (`company/contracts/experiment.py`,
      `company/contracts/__init__.py`, `company/state.py`,
      `company/approvals.py`, `company/gates.py`) +
      일반 변경 4 hunk (`company/graph/definition.py`, 시험들,
      `company/product/lead.py`·`company/lifecycle.py`·`company/cli.py`,
      `company/orchestrator.py`)
선행: ACP-0026 · ACP-0027 · ACP-0028 · ACP-0029 (모두 적용됨)

## 왜

프로젝트 #6 은 `invalidated` / `PIVOT` 이다. Founder 는 그 위험을 알고도
실제 MVP 를 만들어 시장에서 행동 근거를 얻기로 결정했다. 그런데 지금
lifecycle 에는 그 결정을 표현할 자리가 **없다**. 실측:

```
specify()                  검증 판정이 PIVOT 다. 명세할 단계가 아니다
VALIDATION -> PRODUCT_READY  ValidationReport 의 판정이 'invalidated' 다.
                             명세는 'validated' 위에서만 설 수 있다
APPROVAL_REQUIRED            네 사안뿐 — 실험을 뜻하는 사안이 없다
company correct              감사 기록이지 게이트 권한이 아니다
```

`PRODUCT_READY` 는 `BUILDING` 으로 가는 **유일한 입구**이고 우회 간선은 없다.

**검증 미달을 `validated` 로 바꾸는 기능을 만들지 않는다.** 만드는 것은
**다른 뜻을 가진 별도 경로**다:

> "이 제품은 검증되었다" 가 아니라
> "검증되지 않았음을 알지만, 실제 제품을 만들어 시장에서 추가 근거를
> 얻는 것을 Founder 가 승인했다."

## 무엇을 바꾸나

### 새 상태 `EXPERIMENT`

```
VALIDATION ─┬─▶ PRODUCT_READY   (verdict = validated. 한 글자도 바뀌지 않는다)
            ├─▶ EXPERIMENT      (새 경로)
            └─▶ DISCOVERY · PIVOT · KILLED   (그대로)

EXPERIMENT ─┬─▶ DESIGNING       (기존 제작 파이프라인을 그대로 탄다)
            └─▶ DISCOVERY       (실험이 끝나면 행동 근거로 다시 조사한다)
```

**`EXPERIMENT` 에서 `PRODUCT_READY` 로 가는 길은 없다.** 실험을 거쳤다는
이유로 검증을 건너뛰지 못한다.

### 새 계약 `ExperimentCharter`

    unvalidated_hypothesis  무엇이 아직 검증되지 않았는가
    known_refutations       알려진 반증 — **비워 두면 게이트가 거부한다**
    behavioural_metrics     무엇을 행동으로 잴 것인가 (event · what · success)
    distribution            어디로 내보내는가
    exit_conditions         언제 끝내고 무엇으로 재판정하는가
    source_artifacts        이 권한이 선 ValidationReport / DecisionRecord id

### 문이 열리는 조건 — 여섯이 **모두** 참일 때만

1. 헌장이 **지금** ValidationReport 위에 서 있다 (id 로만)
2. 헌장이 **지금** DecisionRecord 위에 서 있다 (id 로만)
3. 판정이 `kill` 이 아니다 — 접기로 한 제품을 되살리지 않는다
4. 알려진 반증이 비어 있지 않다
5. 무엇을 행동으로 잴지 적혀 있다
6. Founder 의 `product experiment` 승인이 있다

그리고 **권한은 한 번만 쓰인다** — ACP-0027 이 만든 `authority_receipts` 를
그대로 쓴다. `CONSUMES[(VALIDATION, EXPERIMENT)] = (ExperimentCharter,
ValidationReport)`, `SPENT_BY = ValidationReport`.

**사람 승인 한 줄도 함께 소진된다** (`CONSUMES_APPROVAL`). 이것이 없으면
승인은 그 프로젝트의 **영구 상비 권한**이 된다 — 독립 리뷰가 실측했다:

```
[주기 1] Founder 가 한 번 승인했다
주기 1: 승인기록수=1 문열림=True  상태=EXPERIMENT
주기 2: 승인기록수=1 문열림=True  상태=EXPERIMENT
주기 3: 승인기록수=1 문열림=True  상태=EXPERIMENT
```

새 검증 주기에는 사람에게 **다시 물어야** 한다. 승인 줄의 id 를 권한의 한
성분으로 넣어 `authority_component_used` 가 막는다 — 시각도 순서도 보지
않는다. 고친 뒤 같은 시나리오:

```
D 새주기옛승인: False   새 보고서·새 헌장이어도 옛 승인으로는 열리지 않는다
D 승인사유: True        막는 이유가 승인이다
D 새승인후: True        사람이 새로 승인하면 열린다
```

**timestamp · 문자열 · 생성 순서를 보지 않는다.** 판정 근거는 artifact id 뿐이다.

### 되돌아오는 문을 함께 막는다

실측: `ITERATING -> PRODUCT_READY` 에는 QUALITY · FRESHNESS · APPROVAL 이
**하나도** 걸려 있지 않았다. 그래서 실험 제품이 측정 루프
(`LAUNCHED -> MEASURING -> ITERATING`)를 돌아 검증 없이 `PRODUCT_READY` 에
들어올 수 있었다. `VALIDATION -> PRODUCT_READY` 와 **같은 판정**을 건다.

이 구멍은 실험이 만든 것이 아니라 **이미 있던 것**이다. 다만 실험 경로가
그것을 도달 가능하게 만들므로 같이 닫는다.

### 실험 제품을 실제로 만들 수 있어야 한다 (hunk H)

게이트만 열면 **문이 열린 막다른 골목**이다. 독립 리뷰가 실측했다: `EXPERIMENT`
에 들어간 프로젝트는 헌장을 만들 생산자가 없고, `specify()` 는 `CONTINUE`
판정을 요구해 PIVOT 위에서 거부했다. 그래서 셋을 함께 둔다.

- `ProductGTMLead.charter()` — **알려진 반증을 ValidationReport 에서 그대로
  베껴 온다.** 하나도 없으면 헌장을 만들지 않고 `LeadError` 로 선다. 지어내지
  않는다.
- `Company.charter()` · `company experiment --plan` — 부서 API 와 사람 명령
- `specify()` 는 `EXPERIMENT` 상태에서만 `CONTINUE` 요구를 건너뛴다. 다른
  경로의 요구는 한 글자도 바뀌지 않는다.

`EXPERIMENT` 진입은 `CONSUMED_AT_ENTRY` 에도 들어간다. 넣지 않으면 정당하게
들어간 프로젝트가 **들어가자마자** 세 표시 층에서 '낡음' 으로 뜬다 —
ACP-0028 이 없앤 바로 그 상태다 (독립 리뷰 실측).

### hunk

| hunk | 파일 | 헌법 | 내용 |
|---|---|---|---|
| A | `company/contracts/experiment.py` | **예** | `ExperimentCharter` 계약 (새 파일) |
| B | `company/contracts/__init__.py` | **예** | 계약 등록, `ALL_TYPES` 9 → 10 |
| C | `company/state.py` | **예** | `EXPERIMENT` 상태 · 간선 둘 · 그림 · 다음 할 일 |
| D | `company/approvals.py` | **예** | 사안 `product experiment` |
| E | `company/gates.py` | **예** | 판정자 · QUALITY 둘 · 필수 artifact · 승인 · CONSUMES · SPENT_BY · CONSUMES_APPROVAL · NON_EMPTY |
| F | `company/graph/definition.py` | 아니오 | 노드·간선 선언 |
| G | 시험 6개 | 아니오 | 파수꾼 수 갱신 · 붙박이 · supersession 선언 |
| H | `company/product/lead.py` · `company/lifecycle.py` · `company/cli.py` | 아니오 | 헌장 생산자 · 부서 API · `company experiment` 명령 |
| I | `company/orchestrator.py` | 아니오 | 영수증이 게이트와 **같은 권한**을 남기게 한다 |

새 파일 `tests/test_acp_0030.py` 는 hunk 가 아니라 이 제안서와 함께 들어온다.

## pre-image sha256

실측 2026-09-07, 적용 전 트리.

```
902b3456af1232db6286c49df27d90bb44b65dcb73dc2f37d2458fd7b6f16b4d  company/state.py
5c55ee56dbfe3326a50b5f5a2d9cae99b3f259952e68f5a58b390b6670de3a8a  company/gates.py
0af5a2593bece9ea416ba7ad037491cc3c3e4096b308aa6cf0e14f7653acb03f  company/approvals.py
918699017d0d689761561698ddd35daabca8f9d6a6e4aad4be0b1215896965d6  company/contracts/__init__.py
9e7172a2537e233cf33563cd5a7f2022f130fef703a895ba4913a20d57008ff6  company/graph/definition.py
d385c29e92fcc1d5cbc9fff5e835efba6f992952e374ddf981d25add38b16346  company/product/lead.py
4433378c22218ca8b1a4bf4c714b70467861efd669932c684f0c20902d2c8457  company/lifecycle.py
cbe73c30bd9c8f0342177a76c2b4db74eabf700e8740df5a4ffdaeb538cdaf8d  company/cli.py
6c66022c33eba76357fbf7b7be986c242a9d3302f88bb0e22ffc7b29704764c4  company/orchestrator.py
```

여덟 개 전부 `tests/test_acp_0030.py` 의 `PRE_IMAGE` 가 못박는다 — 문서에만
적고 시험이 안 보면 표적이 흘러가도 아무도 울지 않는다.

`company/contracts/experiment.py` 는 새 파일이라 pre-image 가 없다.

## 적용

**사람만 적용한다.** 저장소 뿌리에서, 이 순서로.

```bash
cd /srv/ai-company/repo
git apply --check evolution/proposals/ACP-0030-hunk-A-charter-contract.diff
git apply         evolution/proposals/ACP-0030-hunk-A-charter-contract.diff
git apply --check evolution/proposals/ACP-0030-hunk-B-contract-registry.diff
git apply         evolution/proposals/ACP-0030-hunk-B-contract-registry.diff
git apply --check evolution/proposals/ACP-0030-hunk-C-state-and-edges.diff
git apply         evolution/proposals/ACP-0030-hunk-C-state-and-edges.diff
git apply --check evolution/proposals/ACP-0030-hunk-D-approval-subject.diff
git apply         evolution/proposals/ACP-0030-hunk-D-approval-subject.diff
git apply --check evolution/proposals/ACP-0030-hunk-E-gate-authority.diff
git apply         evolution/proposals/ACP-0030-hunk-E-gate-authority.diff
git apply --check evolution/proposals/ACP-0030-hunk-F-graph-declaration.diff
git apply         evolution/proposals/ACP-0030-hunk-F-graph-declaration.diff
git apply --check evolution/proposals/ACP-0030-hunk-G-guards-and-fixture.diff
git apply         evolution/proposals/ACP-0030-hunk-G-guards-and-fixture.diff
git apply --check evolution/proposals/ACP-0030-hunk-H-producer-and-cli.diff
git apply         evolution/proposals/ACP-0030-hunk-H-producer-and-cli.diff
git apply --check evolution/proposals/ACP-0030-hunk-I-receipt-wiring.diff
git apply         evolution/proposals/ACP-0030-hunk-I-receipt-wiring.diff
```

순서가 중요하다: A → B (계약이 있어야 등록한다), C·D → E (게이트가 상태와
사안을 부른다), E → F (그래프가 런타임과 대조된다).

적용한 뒤 이 문서의 `상태:` 줄을 `적용됨` 으로 바꾼다.

## 재현

적용 전과 후에 **같은 명령**이다.

```bash
python -m unittest tests.test_acp_0030 -v
python -m unittest discover -s tests -q
```

`ExperimentAuthorityRuntimeTest` 는 미적용 트리에서는 복사본에 9 hunk 를
적용해, 적용본에서는 이 트리에서 그대로 **실제 lifecycle** 을 돈다.
**어느 쪽에서도 `skipTest` 되지 않는다.**

## 실측

적용 트리에서 실제 lifecycle 을 태운 결과:

```
A 승인없이: False      헌장이 있어도 승인 없이는 열리지 않는다
A 승인후: True         Founder 승인이 문을 연다
A 상태: EXPERIMENT

B verdict: invalidated  **판정은 그대로다**
B decision: pivot       **판정은 그대로다**
B evidence: 1           **승인이 근거를 늘리지 않는다**

C 제품상태로: 거부      실험을 거쳐도 PRODUCT_READY 로는 못 간다
D 두번째: False         같은 권한으로 두 번 실험하지 못한다
D 새주기옛승인: False   **새 주기라도 옛 승인으로는 열리지 않는다**
D 승인사유: True        막는 이유가 승인이다
D 새승인후: True        사람이 새로 승인하면 열린다
E kill: False           접기로 한 제품은 되살아나지 않는다
F 남의보고서: False     다른 검증 주기의 권한은 통하지 않는다
G 반증없이: False       반증을 안 적은 헌장은 거부
G 측정없이: False       측정 계획 없는 헌장은 거부
J 남의판정: False       헌장은 보고서와 판정 **둘 다** 위에 서야 한다
K 반증사유: True        판정자 자신의 문장이 나온다 (NON_EMPTY 와 이중 방어)
K 측정사유: True
L 헌장만새로: False     같은 보고서면 헌장을 새로 써도 열리지 않는다
L 새승인이어도: False   **승인을 새로 받아도** 보고서가 같으면 거부다
L 사유는보고서: True    막는 이유가 ValidationReport 소진이다
M 명세있어도: False     명세가 있어도 실험에서 제품 상태로 못 간다
N 제품경로: False       **실험 권한이 정상 제품 경로를 열지 않는다**
N 사유는판정: True      막는 이유가 'invalidated' 판정 그 자체다
O 점유조용: True        정당히 들어간 직후 '낡음' 으로 뜨지 않는다
O 사유없음: True
P 설계도달: True        실험 제품을 명세하고 DESIGNING 까지 간다 (막다른 골목 아님)
P verdict그대로: invalidated  명세를 만들면서도 판정은 바뀌지 않는다
Q 정상경로: True        validated 인 제품의 길은 막히지 않는다
R 생산자반증: ['무료 메모앱이 이미 그 일을 한다']   보고서에서 그대로 옮긴다
R 생산자출처: True      헌장을 지금 보고서·판정에 묶는 것은 생산자다
R 생산자로열림: True    손으로 만든 헌장이 아니라 **생산자가 만든 것**으로 연다
R 지어낸반증: 거부      보고서에 없는 문장은 헌장에 못 넣는다
R 반박없는보고서: 거부  반박이 없으면 빈 헌장을 내지 않고 선다
S CLI: True 0           `company experiment` 한 줄로 된다
T 빈반증: False         `[{"claim": ""}]` 으로는 열리지 않는다
U 되돌이막힘: True      **ITERATING 에서 실제로 물어본 결과**다
U 사유는판정: True      막는 이유가 검증 판정이다
U 되돌이정상: True      validated 인 제품의 되돌이 경로는 막히지 않는다
H 실험사안: product experiment
H 출시사안: production release   **실험 권한이 출시 권한을 포함하지 않는다**
I 되돌이판정: True      ITERATING -> PRODUCT_READY 에도 판정이 걸렸다
```

### 변이

| 변이 | 결과 |
|---|---|
| 대조군 — 변이 없음 | **산다** (실험 유효) |
| 사람 승인 확인을 뺀다 | 죽는다 |
| 헌장이 지금 보고서 위에 선 것을 안 본다 | 죽는다 |
| 헌장이 지금 판정 위에 선 것을 안 본다 | 죽는다 |
| `kill` 판정을 되살린다 | 죽는다 |
| 알려진 반증을 안 본다 | 죽는다 |
| 측정 계획을 안 본다 | 죽는다 |
| 권한 일회성을 뺀다 (`CONSUMES`) | 죽는다 |
| 같은 보고서 재사용을 허용한다 (`SPENT_BY`) | 죽는다 |
| 실험에서 `PRODUCT_READY` 로 가는 길을 연다 | 죽는다 |
| `ITERATING -> PRODUCT_READY` 판정을 되돌린다 | 죽는다 |
| 실험 승인이 출시 승인을 대신한다 | 죽는다 |
| 점유 재판정 면제를 뺀다 (BLOCKER 1 재발) | 죽는다 |
| 실험 경로에서도 `CONTINUE` 를 요구한다 (BLOCKER 2 재발) | 죽는다 |
| 승인 소진을 뺀다 (`CONSUMES_APPROVAL`) | 죽는다 |
| 생산자가 반증을 지어낸다 | 죽는다 |
| 빈 문자열 반증을 통과시킨다 | 죽는다 |
| 되돌아오는 문의 판정자를 비운다 | 죽는다 |
| 영수증이 승인을 빼고 남는다 | 죽는다 |
| **실험 권한이 `VALIDATION -> PRODUCT_READY` 도 연다** | 죽는다 |

마지막 변이가 이 제안서의 핵심을 지킨다 — 실험 권한이 검증 우회로 쓰이는
순간 시험이 운다.

마지막 둘은 독립 리뷰가 찾은 두 blocker 를 고친 뒤 **그 수정이 지워지면 우는지**
를 재려고 더한 것이다. 둘 다 죽는다.

**이 중 여섯은 처음 재었을 때 살아남았다.** 탐침이 그 경우를 만들지 않았기
때문이다. 무엇이 빠져 있었는지 그대로 적는다:

| 살아남았던 변이 | 탐침에 없던 것 |
|---|---|
| 헌장의 **판정** 귀속을 안 본다 | 보고서만 다른 헌장을 재고, 판정만 다른 경우가 없었다 |
| 반증·측정을 안 본다 (둘) | `NON_EMPTY` 가 같은 것을 두 번 막아 판정자를 지워도 통과했다 — **판정자의 자기 문장**을 봐야 갈린다 |
| `SPENT_BY` 를 뺀다 | `CONSUMES` 가 먼저 막았다. 같은 보고서 + **새 헌장** 이라야 갈린다. 승인 소진을 더한 뒤에는 그것마저 먼저 막아서, **승인까지 새것**으로 만들어 놓고 물어야 갈린다 |
| 실험에서 `PRODUCT_READY` 로 가는 길을 연다 | 명세가 없어 다른 이유로 막혔다. **명세를 둔 채** 물어야 갈린다 |
| 실험 권한이 정상 제품 경로도 연다 | `VALIDATION -> PRODUCT_READY` 를 아예 시도하지 않았다 |

여섯 경우를 탐침에 더한 뒤에야 전부 죽는다. 마지막 둘이 특히 중요하다 —
그것이 "실험이 검증을 대체하지 않는다" 를 지키는 자리다.

### 회귀

**hunk 9개를 정본 사본에 실제로 적용해** 만든 트리와, 손대지 않은 대조본을
각각 단독으로 돌려 실패 집합을 비교했다 (동시 실행은 결과를 오염시킨다).
재구성한 트리는 작업 사본과 바이트 단위로 같다.

가는 길에 `APPROVAL_REQUIRED` 를 두 곳에서 읽었더니
`test_company::test_both_judgements_run_the_same_body` 가 울었다 — "규칙이 두
벌이면 두 판정은 언젠가 어긋난다" 를 지키는 파수꾼이다. `approval_subject()`
하나로 모아 고쳤다. **그 시험이 제 일을 했다.**

## 기존 PRODUCT_READY 와 섞이지 않는다

- `VALIDATION -> PRODUCT_READY` 의 판정자와 인자가 **한 글자도 바뀌지 않는다**
- `ValidationReport.verdict` 를 읽기만 하고 쓰지 않는다
- 승인은 `evidence.py` 에도 `_weigh` 에도 들어가지 않는다 — 승인 한 줄이
  supports 를 늘리지 않는다 (실측: `B evidence: 1`)
- `EXPERIMENT` 에서 `PRODUCT_READY` 로 가는 간선이 없고, 측정 루프로 돌아오는
  길에도 같은 판정이 걸렸다

## 남는 것

- **앞선 ACP 의 hunk 왕복이 두 곳에서 성립하지 않는다.** 정확히 어느 것인지
  귀속을 적는다 (독립 리뷰가 첫 판에서 이 귀속이 틀렸음을 지적했다):

  | 시험 | 처리 | 왜 |
  |---|---|---|
  | `test_acp_0026::test_each_hunk_applies_cleanly` | **skip** | 0026 hunk 가 못박은 `gates.py` 줄을 덮어썼다 — 되돌릴 수 없다 |
  | `test_acp_0026::test_the_edge_without_the_gate_hunk_is_refused` | **skip** | 같은 이유 |
  | `test_acp_0026::test_the_applied_tree_opens_the_door_only_on_more_research` | **갱신** (`"8"` → `"10"`) | 세는 수만 바뀌었다. skip 할 이유가 없다 |
  | `test_acp_0029::test_both_hunks_apply_and_the_guard_goes_green` | **skip** | 0029 hunk 가 `state.py` 그림을 못박았다 |
  | `test_acp_0029::test_applying_only_the_drawing_leaves_the_list_rotten` | **skip** | 같은 이유 |
  | `test_acp_g1_contracts` pre-image | **갱신** (9 → 10) | 계약 수만 바뀌었다 |
  | `test_acp_0027::test_the_consuming_edge_is_declared_once` | **갱신** | 새 소비 간선 하나가 늘었다 |

  즉 **skip 은 4건**이고 나머지는 갱신이다. skip 은 `superseded_by_acp_0030()`
  으로 **이름을 대고** 건너뛴다 — 조용히 통과시키지 않는다. 이것은 ACP-0027 ↔
  0028 충돌과 같은 종류이고, 그때와 달리 rebase 로 풀 수 없다(앞선 것들이 이미
  적용됐다). 기록을 고쳐 쓰는 대신 **왕복이 깨졌다는 사실을 적어 둔다.**
- **`known_refutations` 는 `{"claim": str}` 의 목록이다.** 모양만으로는
  `[{"claim": ""}]` 을 막지 못하므로 **내용이 비었는지는 게이트가 본다.**
  생산자는 한 걸음 더 가서 **보고서에 없는 문장을 받지 않는다** — CLI 가
  계획 파일의 값을 그대로 넘기므로 막는 자리는 생산자여야 한다. 다만 게이트도
  생산자도 반증의 **내용이 참인지는 판정하지 않는다** — 그것은 사람이 읽을 몫이다.
- **Trust Root 가 55 → 56 으로 는다.** `company/contracts/experiment.py` 가
  `policy.TRUSTED_HARNESS_PATHS` 의 `company/contracts/` 접두사로 들어온다.
  적용 뒤 `self_integrity --record` 와 새 LKG 가 **낡는다** — 사람이 다시
  기록해야 한다 (ACP-G1 이 남긴 선례와 같다).
- **`ITERATING -> PRODUCT_READY` 를 닫는 것이 기존 프로젝트를 마비시키지
  않는다.** `validated` 인 제품의 되돌이 경로는 그대로 열린다 (`U 되돌이정상`,
  `test_company.py::test_full_loop_reaches_measuring_and_iterates` 통과).
  막히는 것은 `invalidated` 인 채로 측정 루프를 돌아 검증을 건너뛰려는 경우뿐이다.
- `EXPERIMENT` 에서 나온 제품이 `LAUNCHED` 까지 가려면 `production release`
  승인을 **따로** 받아야 한다. 실험 권한은 그것을 포함하지 않는다.
- 실험이 끝난 뒤 행동 근거를 새 검증에 넣는 길은 `EXPERIMENT -> DISCOVERY`
  하나다. 그 근거가 `validated` 를 만들지는 **이 제안서가 정하지 않는다** —
  관측의 무게가 정한다.
