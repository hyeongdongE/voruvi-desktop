# ACP-0021 — G1 이 선택 칸으로 실은 것을 계약에 등록하기

> **상태: 적용됨 (2026-08-29). 사람이 적용했다.**
>
> 에이전트는 적용하지 않았다 — 시도했고 런타임이 막았다 (헌법 가드 + 권한
> 분류기). 사람이 `git apply` 를 문서에 적힌 순서대로 17 hunk 에 대해 실행했다.
>
> 적용 뒤 확인된 것 (goal #29 / task #156, goal #30 / task #157):
> canonical 전체 회귀 `Ran 2923 OK` (0 failure / 0 error) · trust_root 51 -> 53
> (늘어난 둘은 `company/contracts/constraint.py` · `research_plan.py`) ·
> control plane 8축 HEALTHY · 새 LKG `promo-20260829T121353-79123656`.
>
> **아래 본문은 적용 전에 쓰인 그대로다.** 제안 시점의 근거와 측정을 기록으로
> 남기기 위해 고치지 않는다 — 과거 측정치를 현재 값으로 고쳐 쓰지 않는다는
> 것이 이 두 제안이 ACP-0007 에 대해 세운 원칙이고, 자기 문서에도 같게 적용한다.
>
> | | |
> |---|---|
> | 분류 | 계약 확장 (선택 칸 정식 등록) |
> | 출처 | Goal #27 (G1) / task #153. G0 파일럿 실측 F-01 · F-02 · F-03 |
> | 실측일 | 2026-08-28 |
> | hunk 관계 | **순서가 있다.** 아래 §적용 참고 |

| 대상 | pre-image sha256 |
|---|---|
| `company/contracts/claim.py` | `b43ec02c761d1017fcf642053d15cff16be7cb0ef03e5926ac6757a01cbfe5d3` |
| `company/contracts/product.py` | `ba950600b888e021ac7e23db942a6918e975990efb88f2098600cedfe096f1b5` |
| `company/contracts/__init__.py` | `af02515ae9f67f21ea60b9bb95412740bf5839a89a4e997723c220c3f263d084` |
| `company/contracts/constraint.py` | (새 파일) |
| `company/contracts/research_plan.py` | (새 파일) |
| `tests/test_company_contracts.py` | `87cb7874976a473dfb05ad287718d460064e6536d10b1f7c0ec8da2a51116b0c` |

---

## 제안 범위 — 넷, 각각 어느 실측에서 나왔나

| # | 무엇 | 어디 | 실측 |
|---|---|---|---|
| 1 | `Claim.hypothesis_ref` | hunk A | **F-02** |
| 2 | `ProductSpec.source_artifacts` | hunk C | **F-03** |
| 3 | `ProductSpec.constraints` + `Constraint` 부품 | hunk B · C1 · C | **F-03 부속** |
| 4 | `ResearchPlan` 계약 등록 | hunk D · E1~E5 | **F-01** |

### 1. `Claim.hypothesis_ref` — F-02

`pricing` 에 정직한 관측 3건(전부 반박)을 넣자 판정이 뒤집혔다.

```
1차 (pricing 없음)  verdict=validated    evidence=6
2차 (pricing 3건)   verdict=invalidated  evidence=10
```

그 관측들은 **지불 의사**에 대한 것이고 판정 중인 가설은 "집중 세션 웹앱을
만든다" 였다. `_weigh()` 가 모든 topic 의 Claim 을 한 통에 넣고 세었다.
**성실하게 조사할수록(반박 관측을 정직하게 남길수록) 판정이 나빠지는 역인센티브였다.**

### 2. `ProductSpec.source_artifacts` — F-03

```
validate -> verdict = invalidated
decide   -> PIVOT
specify  -> 거부됨
advance --to PRODUCT_READY  ->  통과했다
```

통과한 명세는 개정 **전**(validated) 보고서로 쓴 것인데 어느 보고서에서 나왔는지
적을 칸이 없었다. §6-2 의 신선도 검사는 `EngineeringResult` 에만 걸려 있고
**명세가 태어나는 자리에는 없었다.**

### 3. `ProductSpec.constraints` — F-03 부속

Founder 는 "4~6화면 · 반응형 · empty/error/completed 상태 · 복제 금지" 를
요구했다. 어느 계약에도 담기지 않아 `inputs.json` 의 `notes` 에만 남았고
**아무도 판정하지 않았다.** 설계는 화면 3개를 냈고 게이트는 통과시켰다.

### 4. `ResearchPlan` 계약 등록 — F-01

```
[company-gate:BLOCKED] VALIDATION -> PRODUCT_READY
  ! ValidationReport.evidence[4] '얼마를 낼 의사가 있는가: 아직 관측된 것이 없다': 근거가 비어 있다
```

게이트는 **"조사 안 함(게으름)" 과 "조사 불필요(판단)" 를 구분하지 못했다.**
빠진 것은 게이트의 규칙이 아니라 **판단이 남을 자리**였다.

---

## 왜 지금 적용하지 않아도 동작하는가

**계약은 선언되지 않은 키를 거부하지 않는다.** `Spec.problems()` 와
`RecordSpec.problems()` 는 선언된 필드만 돌고, `save_artifact(**body)` 는 받은
것을 그대로 payload 에 넣는다. 재현:

```python
from company import contracts
from company.contracts.claim import CLAIM

record = contracts.claim("무엇", evidence=["관측"], source="출처", confidence=0.5)
record["hypothesis_ref"] = "어느 가설"
CLAIM.problems(record)            # -> []   (지금 트리에서)
```

그래서 G1 은 **헌법 밖에서** 세 실측을 전부 닫았고 (`company/product/skills.py`
`lead.py` `lineage.py`, `company/research/`), 지금 이 저장소는 그 칸들을 실제로
싣고 판정에 쓴다.

### 그러면 적용하면 무엇이 추가로 막히나

**선언되지 않은 오타 칸.** 지금은 `hypothesis_ref` 를 `hypotheses_ref` 로 적어도
계약이 조용히 통과시키고, 그 Claim 은 어느 가설과도 맞지 않아 **집계에서 소리 없이
빠진다.** 어긋난 ref 는 언제나 근거를 버리는 쪽이고, 반박 관측이 버려지면 판정은
좋아진다 — 조용히 좋아지는 실패다.

적용본에서 실제로 잡히는 것 (실측):

```
Claim(hypothesis_ref=123)            -> ['hypothesis_ref: str 가 아니다 (int)']
ProductSpec(constraints 에 id 없음)   -> ['constraints[0].필수 필드 없음: constraint_id']
ResearchPlan(impact='치명적')         -> ["uncertainties[0].impact: '치명적' 은 허용되지
                                          않는다. 가능: ['kill', 'scope', 'cosmetic']"]
```

---

## schema_version 을 올리지 않는다

`ProductSpec` 은 `schema_version=3` 그대로, `Claim` 은 `RecordSpec` 이라 판번호가
없다. `ResearchPlan` 만 새 타입이라 `1` 로 시작한다.

**근거는 `company/contracts/product.py` 가 이미 적어 둔 것과 같다.** 계약 검사는
판번호가 다르면 거부하므로(`base.py`), 올리면 이미 저장된 예전 `ProductSpec` 이
그 순간 계약 위반이 되고 게이트가 지난 기록을 읽지 못한다. 이번 변경은 칸이
**넓어지기만** 한다 — 세 칸 모두 `required=False` 이고, 예전 기록은 그 칸이 없는
채로 그대로 유효하다. **칸의 뜻이 바뀌는 변경이라면 그때는 올려야 한다.**

**재현 가능한 형태로 다시 적는다** (3차 리뷰 지적 — 앞선 판은 상태 저장소를
직접 열어 본 것처럼 적었는데, 그 조회는 `state_tamper` 로 막혀 있어 읽는 사람이
확인할 수 없었다):

```bash
python -m company project list                    # 프로젝트 4건
python -m company project show --project 3        # ProductSpec-a1c31ded207e
```

네 프로젝트 모두 G1 **이전**에 만든 `ProductSpec` 을 들고 있다 — 그 칸이 생기기
전이므로 어느 것에도 `source_artifacts` 가 없다.

**보장은 상태 저장소가 아니라 계약에서 나온다.** 세 칸 모두 `required=False` 이고,
`Spec.problems()` 는 선언된 칸이 **없으면 넘어간다**. 그래서 칸이 없는 예전 기록은
적용 뒤에도 위반이 아니다. 그것을 시험이 확인한다 (`tests/test_acp_g1_contracts.py`
의 `TheFieldsWorkDeclaredOrNotTest`) — **상태 저장소를 읽지 않고도 재는 자리다.**

---

## 적용

**순서가 있다.** 새 파일이 먼저이고, 그것을 참조하는 쪽이 나중이다.

```bash
cd /srv/ai-company/repo
git apply evolution/proposals/ACP-0021-hunk-A-claim-hypothesis-ref.diff
git apply evolution/proposals/ACP-0021-hunk-B-constraint-record.diff        # 새 파일
git apply evolution/proposals/ACP-0021-hunk-C1-productspec-import.diff      # B 뒤에
git apply evolution/proposals/ACP-0021-hunk-C-productspec-lineage.diff      # C1 뒤에
git apply evolution/proposals/ACP-0021-hunk-D-researchplan-contract.diff    # 새 파일
git apply evolution/proposals/ACP-0021-hunk-E1-registry-import.diff         # B·D 뒤에
git apply evolution/proposals/ACP-0021-hunk-E2-registry-name.diff
git apply evolution/proposals/ACP-0021-hunk-E3-registry-all-types.diff
git apply evolution/proposals/ACP-0021-hunk-E4-registry-exports.diff
git apply evolution/proposals/ACP-0021-hunk-E5-registry-constraint-export.diff
git apply evolution/proposals/ACP-0021-hunk-F-contract-count.diff        # D · E3 뒤에

python -m unittest tests.test_acp_g1_contracts tests.test_company_contracts -q

# 전체 회귀 — **초록이 되지 않는다. 그것을 알고 돌려라.**
python -m unittest discover -s tests -q
```

> **적용 직후 회귀는 초록이어야 한다.** 신뢰 뿌리는 51 -> 53 이 되지만
> (아래 §적용하면 함께 움직이는 것), `tests/test_recovery.py` 는 이제 개수를
> 세지 않고 구성 불변식을 보므로 그 변화에 깨지지 않는다. **무엇이든 깨지면
> 그것은 이 제안이 예측하지 못한 영향이고, 그때는 적용을 되돌려야 한다.**
>
> 앞선 판은 여기서 "반드시 깨진다 — 7건" 이라고 안내했다. 그 안내는 goal #28
> 이전 트리 기준이었고 지금은 맞지 않는다 (아래 §영향 범위).

| hunk | 무엇 | 선행 |
|---|---|---|
| A | `Claim.hypothesis_ref` | 없음 (독립) |
| B | `constraint.py` 새 파일 | 없음 |
| C1 | `product.py` 가 `CONSTRAINT` 를 import | **B** |
| C | `ProductSpec` 에 두 칸 | **C1** |
| D | `research_plan.py` 새 파일 | 없음 |
| E1 | 레지스트리 import | **B · D** |
| E2~E4 | 이름 · `ALL_TYPES` · `__all__` | **E1** |
| E5 | `Constraint` export | **B · E4** |
| F | 타입 수를 세는 시험 | **D · E3** |

**A 만 따로 적용해도 된다** (F-02 만 닫는다). 나머지는 위 순서를 지켜야 한다.

**E4 에서 멈추면 안 된다.** E5 없이 E4 만 적용하면
`from company.contracts import *` 가
`AttributeError: module 'company.contracts' has no attribute 'CONSTRAINT'` 로
죽는다 (실측). 지금 이 저장소에서 `contracts` 를 별표로 들여오는 곳은 없어서
실제 위험은 낮지만, **표만 보고 멈출 수 있는 자리라서 적어 둔다.**

### `ALL_TYPES` 를 함께 고치는 이유

`company/contracts/__init__.py` 가 스스로 적어 두었다 — *"새 타입이 늘면 여기에도
올라와야 한다."* import 만 하면 등록은 되는데 목록에는 없는 상태가 되고, **그
목록을 도는 검사가 새 타입을 보지 못한다.** 실측: E3 없이 적용하면
`len(ALL_TYPES)` 가 8 그대로다.

---

## 재현

### 적용 전 (지금)

```python
from company import contracts
from company.contracts.claim import CLAIM
record = contracts.claim("무엇", evidence=["관측"], source="출처", confidence=0.5)
record["hypotheses_ref"] = "오타 난 칸"      # 선언되지 않은 이름
CLAIM.problems(record)                        # -> []   오타가 조용히 통과한다
```

### 적용 후

같은 코드에서 `hypotheses_ref` 는 여전히 통과한다 — 계약은 **선언된 칸의 모양**만
본다. 잡히는 것은 **선언된 칸에 틀린 값**이 들어갔을 때다(위 §추가로 막히는 것).
선언되지 않은 키 자체를 거부하려면 `Spec` 에 "알 수 없는 칸 금지" 규칙이 필요하고,
그것은 **이 제안의 범위 밖**이다 — 모든 Artifact 의 뜻이 바뀌는 변경이라 별도
판단이 필요하다.

---

## 타입이 늘면 타입 수를 세는 시험도 함께 움직인다 (hunk F)

`tests/test_company_contracts.py` 가 두 가지를 한다:

```python
self.assertEqual(len(contracts.ALL_TYPES), 8)   # 적용하면 9 가 된다
for artifact_type in contracts.ALL_TYPES:       # 표본이 없는 타입에서 KeyError
```

**적용하면 둘 다 깨진다.** 실측 — F 없이 A~E5 만 적용하면:

```
F 없이   rc=1  FAILED (failures=1, errors=1)   KeyError: 'ResearchPlan' / 9 != 8
F 포함   rc=0  OK
```

hunk F 는 표본 하나를 더하고 수를 **8 에서 9 로 올린다.** `assertGreaterEqual`
따위로 **세지 않게 만들지 않는다** — 그러면 다음 타입은 아무도 모르게 늘어난다.
ACP-0022 의 hunk E 가 게이트 배선 수에 대해 하는 것과 같은 처리다.

> **이 절은 2차 리뷰가 잡아낸 것을 고친 결과다.** 앞선 판에서는 이 적응이
> **제안 밖에서 저장소에 이미 들어가 있었다** — 시험을 `assertGreaterEqual`
> 로 느슨하게 만들고 `hasattr(contracts, "RESEARCH_PLAN")` 조건부 표본을
> 넣어 둔 상태였다. 그래서 "적용해도 다른 파일은 늘지 않는다" 가 참처럼
> 보였지만, 그것은 **트리를 미리 적응시켜 둔 덕분**이었다. 되돌리고 hunk 로
> 선언한다. **제안이 하는 일을 제안 밖에서 미리 해 두면 영향 범위가 거짓이 된다.**

## 적용하면 함께 움직이는 것 — Trust Root 가 51 → 53 이 된다

`company/contracts/` 는 `harness/policy.py::TRUSTED_HARNESS_PATHS` 안에 있다.
이 제안이 만드는 **새 파일 둘**(`constraint.py` · `research_plan.py`)이 그 안에
들어가므로 trust root 파일 수가 늘어난다.

그 수를 못박은 자리가 둘 있다 (실측):

```
tests/test_recovery.py:3466   unfiltered  81개 = 파생 캐시 16 + 예시 훅 14 + 51
tests/test_recovery.py:3479   reduced     51개 / 빠지는 30개
evolution/proposals/ACP-0007-lkg-snapshot-scope.md   같은 51/30 을 기록한다
```

**적용하면 이 셋이 함께 낡는다.** `81 -> 83`, `51 -> 53` 이고, 빠지는 30개는
그대로다(새 파일은 캐시도 훅 예시도 아니다).

### 어떻게 다룰 것인가 — 사람이 정한다

| 안 | 무엇 | 대가 |
|---|---|---|
| (가) 이 제안에 시험 hunk 를 함께 넣는다 | `test_recovery.py` 의 두 숫자를 53/83 으로 | ACP-0007 의 기록은 여전히 낡는다 |
| (나) ACP-0007 을 먼저 처리한다 | 그쪽이 범위를 줄이면 숫자 자체가 달라진다 | 0021 이 그때까지 대기한다 |
| (다) 새 파일을 만들지 않는다 | `Constraint` 와 `ResearchPlan` 을 기존 파일에 넣는다 | `feature.py` `insight.py` `criterion.py` 가 각자 파일인 관례가 깨진다 |

**이 제안은 (가)를 고르지 않았다.** 시험 숫자를 고치는 것은 쉽지만, ACP-0007 이
같은 숫자를 다른 근거로 들고 있어 **두 제안이 서로의 pre-image 를 낡게 만든다.**
어느 쪽을 먼저 적용할지는 순서 결정이고, 순서 결정은 사람의 것이다.

`tests/test_acp_g1_contracts.py` 는 이 사실을 시험으로 남긴다 — 적용 뒤 trust root
수가 늘어난다는 것과, 그때 무엇이 낡는지.

## 영향 범위 (실측)

| 변종 | Ran | 실패 | **대조군 대비** |
|---|---|---|---|
| 대조군 (미적용) | 2923 | 5 | — |
| **hunk A~F 전부 적용** | 2923 | 3 | **+0 / -2** |

**늘어나는 것이 없다.** `-2` 는 `test_tools` 가 전체 discover 안에서만 흔들리는
잡음으로, 두 회귀를 동시에 돌린 탓이다 (여러 회차에 걸쳐 서로 다른 이름이
번갈아 떴다). 적용 때문에 고쳐진 것이 아니다.

대조군의 3건은 적용과 무관하다 — 사본이 진짜 git 저장소가 아니고 격리도 없어서
난다:

```
test_hardening.test_head_commit_is_a_real_hash
test_hardening.test_isolation_is_available
test_company_stabilization.test_the_project_inputs_are_tracked_by_git
```

### 앞선 판은 `+7` 이었다 — 무엇이 달라졌나

이 절의 이전 판은 `tests/test_recovery.py` 7건이 깨진다고 적었고, **그 측정은
그때의 트리에서 옳았다.** 그 7건은 전부 신뢰 뿌리 개수를 literal 로 세던
자리였고, 이 제안이 `company/contracts/` 에 파일 둘을 더해 51 → 53 으로 만들기
때문에 깨졌다.

**그 사이에 `tests/test_recovery.py` 쪽이 바뀌었다** (goal #28 / task #155,
"post-G1 운영 검증" 의 B). 그 작업은 개수 literal 을 **집합·구성 불변식**으로
바꿨다 — `dropped == {파생·비활성}`, `reduced == found - dropped`, 선언된
non-volatile 은 하나도 빠지지 않음. 파일이 늘어도 이 항등식은 그대로 참이므로,
**신뢰 뿌리가 53 이 되어도 깨지는 것이 없다.**

> **숫자를 오늘 값으로 고쳐 쓴 것이 아니다.** 고친 것은 시험이 무엇을 재는가
> 였다. ACP-0007 문서의 `112 → 51` 은 그대로 있고, 이제 아무도 그것을 현재
> 값과 대조하지 않는다 — 그 문서 검사는 **문서 내부의 산술 정합성**만 본다.

### 그래서 §적용하면 함께 움직이는 것 은 어떻게 되나

**신뢰 뿌리는 여전히 51 → 53 이 된다.** 그 사실은 달라지지 않았고, 위 §절이
적은 그대로다. 달라진 것은 **그 변화가 더 이상 시험을 깨뜨리지 않는다**는
것뿐이다.

`ACP-0007` 과의 순서 다툼도 사라졌다 — 그쪽 문서의 숫자를 요구하던 시험이
없어졌으므로, 두 제안은 이제 서로의 pre-image 를 낡게 만들지 않는다. §어떻게
다룰 것인가 의 (가)/(나)/(다) 는 **더 이상 고를 필요가 없는 선택지**다.

### 어떻게 쟀나 — 방법을 적지 않으면 숫자는 재현되지 않는다

```python
shutil.copytree(REPO, copy, symlinks=True, ignore=shutil.ignore_patterns(
    ".git", "node_modules", "__pycache__", "*.pyc",
    "*-journal", "*-wal", "*-shm"))        # sqlite 임시 파일은 복사 중에 사라진다
subprocess.run(["git", "init", "-q"], cwd=copy)   # 훅 없는 빈 저장소. git apply 만 쓴다
subprocess.run(["python", "-m", "unittest", "discover", "-s", "tests", "-q"], cwd=copy)
```

**`_workspace` 를 함께 복사한다.** 뺀 판으로 재면 대조군에서만 실패가 133건 나오고
그것은 상태 저장소를 읽는 시험이 못 도는 잡음이다 — 제안과 무관한 숫자로 표를
채우면 표가 거짓말을 한다.

**`git clone` 을 쓰면 안 된다.** clone 은 마지막 커밋만 가져오므로 이 저장소의
미커밋 작업 트리가 빠지고 사본이 뒤섞인 상태가 된다 (실측: 대조군 `Ran 27`,
신뢰 뿌리 15). 앞선 판의 숫자가 재현되지 않은 원인이 이것이다.

의미가 있는 것은 **대조군과의 차집합**뿐이다. 대조군 자체의 실패는 격리(bwrap)
· 실제 git 저장소 · 훅을 전제하는 시험이 사본에서 못 도는 것이고, 적용과 무관하다.

## 이 제안이 하지 **않는** 것

- **게이트를 배선하지 않는다.** `company/gates.py` 변경은 ACP-0022 다.
  0021 만 적용하면 칸이 선언될 뿐 판정은 달라지지 않는다.
- `schema_version` 을 올리지 않는다 (위 근거).
- 선언되지 않은 키를 거부하게 만들지 않는다 (위 §재현).
- `company/product/` 의 동작을 바꾸지 않는다. 그쪽은 이미 이 칸들을 쓴다.
- **`tests/test_recovery.py` 의 trust root 숫자를 고치지 않는다** (위 §적용하면
  함께 움직이는 것). 고치면 ACP-0007 과 순서 다툼이 생긴다.
- **세는 시험을 세지 않게 바꾸지 않는다** (hunk F — 수를 올릴 뿐이다).
- 이 저장소를 제안에 맞춰 미리 적응시키지 않는다. 적응이 필요하면 **hunk 로
  선언한다.**

## 사람이 정할 것 — 소비처를 함께 선언할 것인가

**task #152 리뷰가 남긴 물음이다.** `hypothesis_ref` 를 계약 칸으로 선언할 때,
**그 칸을 소비하는 두 자리**가 off-hypothesis 관측을 세지 않도록 하는 규칙을
함께 선언할 것인가:

| 자리 | 지금 | 문제 |
|---|---|---|
| `company/product/synthesis.py::insights_from()` | `evidence.is_supported` 만 본다 | 집계에서 뺀 관측이 ProductSpec Insight 근거로 **다시 올라온다** |
| `company/gates.py::SUFFICIENCY[PRODUCT_READY]` | `evidence` 건수만 센다 | 판정에서 뺀 관측이 **게이트에서 다시 살아난다** |

**지금은 실제 모순이 만들어지지 않는다** — `specify()` 가 더 엄격해서 그 상태에
도달하기 전에 막는다. 그러나 `specify()` 는 부서이고 게이트는 게이트다. G0 이
증명한 것이 바로 **부서가 막아도 게이트는 통과시킨다**는 것이었다 (F-03).

이 제안은 **선언만 한다.** 소비처 규칙은 판정 변경이므로 ACP-0022 쪽이 자연스럽고,
`synthesis.py` 는 헌법 파일이 아니라 별도 task 로도 된다. **어느 쪽으로 갈지는
사람이 정해야 한다** — 정하지 않으면 이 물음은 G1 종료와 함께 미아가 된다.
