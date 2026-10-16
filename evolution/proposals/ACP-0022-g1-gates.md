# ACP-0022 — 명세가 선 판정을 게이트가 보게 하기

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
> | 분류 | 게이트 배선 (정합성 · 소산) |
> | 출처 | Goal #27 (G1) / task #154. G0 파일럿 실측 F-03 |
> | 실측일 | 2026-08-28 |
> | ACP-0021 과의 관계 | **독립이다.** 아래 §의존 참고 |

| 대상 | pre-image sha256 |
|---|---|
| `company/gates.py` | `a6381c4b3573957fcdb339912c00a5bc248d395eb5f8d46e75e4c0ae9c108075` |
| `.claude/settings.json` | `468158508f30977665af6ba129a130c83ee1fa8a4a04806eb12a0ecfc163c90a` |
| `company/graph/definition.py` | `352bcee2ccffda9486da22f43720b9b7890c1d8d35d7993eca5e85fb9b2006f4` |
| `tests/test_company_stabilization.py` | `82554285213542d83df709bfc1b6c88081ec8454fce4bd14338bfcbd5e757c79` |

---

## PROBLEM — F-03

```
validate -> ValidationReport  verdict = invalidated
decide   -> PIVOT             (DecisionRecord decision = pivot)
specify  -> 거부됨            "검증 판정이 PIVOT 다. 명세할 단계가 아니다"
advance --to PRODUCT_READY    ->  통과했다
```

**부서는 올바르게 거부했는데 게이트는 통과시켰다.** `REQUIRED` 는 Artifact 가
**있는지**만 보고, `SUFFICIENCY` 는 근거가 하나 이상인지만 본다. `verdict` 값을
보는 규칙이 어디에도 없다.

`company/freshness.py` 가 적어 둔 문장이 그대로 해당한다 —
**"낡음이 태어나는 자리에 규칙이 없으면 그 자리가 스스로를 건강하다고 보고한다."**
그 문장은 `BUILD_READY` 에 대해 쓰였는데, **명세가 태어나는 자리는 `PRODUCT_READY`** 다.

---

## 새 규칙 — 둘, 종류와 근거

사람이 확정한 제약을 지킨다: **G0 실측으로 증명되지 않은 규칙을 넣지 않는다.
count/coverage 만으로 판정하지 않는다.**

| 규칙 | 종류 | 근거 |
|---|---|---|
| `ValidationReport.verdict` 가 `validated` 여야 한다 | **정합성** | F-03 (직접 실측) |
| 명세가 밝힌 출처가 지금 보고서를 가리켜야 한다 | **소산** | F-03 (같은 사실 패턴) |

**새 count/coverage 임계값은 0개다.** 판정을 나르는 hunk(A · B · C · D1 · D2)의
`+` 줄에는 숫자 상수가 하나도 없다.

숫자가 나오는 곳은 hunk E 하나뿐이고, 그것은 **판정이 아니라 세어 둔 자리**다
(`len(QUALITY)` 를 6 에서 7 로). 시험이 그 구분을 지킨다 — 판정 hunk 에 숫자가
0개인 것, 면제받은 hunk 가 **`tests/` 밖으로 나가지 않는 것**, 그 hunk 가 바꾸는
수가 **그 하나뿐인 것**을 따로따로 확인한다. 면제를 두되 면제가 자라지 못하게
한다.

### 넣지 않은 규칙 — "소산을 밝히지 않았다"

`gate_problems()` 는 `source_artifacts` 가 **비어 있으면 막지 않는다.** 이유는 둘이다.

**(1) G0 이 증명한 것이 아니다.** F-03 당시에는 그 칸이 **존재하지 않았다.**
"밝히지 않았다" 가 결함이라는 관측이 없다.

**(2) 예전 기록 전부를 소급해 무효로 만든다.** 실측 — 밝히지 않은 명세도 막는
판으로 전체 회귀를 돌리면:

```
대조군 (미적용)              Ran 2916   실패 3건
"밝히지 않으면 막음"          Ran 2916   실패 226건   (대조군 대비 +223)
```

**223건이 이 한 규칙 때문에 늘었다.** 전부 G1 이전 fixture 가 소산 없이
`PRODUCT_READY` 로 가기 때문이다 (`test_company` 계열이 대부분). 그것은 규칙이
아니라 마비다.

> **남는 구멍**: 소산을 밝히지 않은 명세는 이 검사를 지난다. 그 구멍은 **모든
> 명세가 칸을 채우게 된 뒤에** 별도 판단으로 닫는다 — 그때는 "밝히지 않았다" 가
> 예전 기록이 아니라 결함을 뜻하기 때문이다. 지금 닫으면 마비다.

### 왜 `SUFFICIENCY` 를 고치지 않나

이 task 의 완료 조건은 "SUFFICIENCY 경로가 SKIP 을 존중" 을 요구한다.
**그 변경은 불필요해졌다** — G1 의 #150 이 F-01 을 **게이트를 건드리지 않고**
닫았기 때문이다. `SKIP` 인 topic 은 Skill 을 아예 돌리지 않으므로
`source="assumption"` Claim 이 **생기지 않고**, `SUFFICIENCY` 가 셀 것도 없다.

실측 (`tests/test_company_research_skip.py`):

```
계획 없음   evidence=6  assumption=2  게이트: '근거가 비어 있다' 2건
SKIP 계획   evidence=4  assumption=0  게이트: 그 이유 0건
```

없는 문제를 고치는 규칙을 게이트에 넣지 않는다. **완료 조건의 문구를 따르면
아무 일도 하지 않는 코드가 들어간다.**

---

## 패치

### hunk A · B — 게이트 배선

```python
QUALITY[(state.VALIDATION, state.PRODUCT_READY)] = (
    (contracts.PRODUCT_SPEC, contracts.VALIDATION_REPORT),
    product_lineage.gate_problems,
)
```

판정 본문은 `company/product/lineage.py` 에 있다 — `design/quality.py` 와
`metrics/decision.py` 가 쓰는 방식 그대로다. **게이트가 부서마다의 기준을 다 알고
있으면 부서가 늘 때마다 게이트가 커진다.**

### hunk D1 · D2 — 그래프에도 같은 사실을 적는다

**배선만 하고 그래프를 두면 저장소가 스스로 운다.**

```
[gate.quality] VALIDATION -> PRODUCT_READY: runtime 은 품질 게이트를 돌리는데
                                            그래프에 없다
```

`company/graph/definition.py` 는 상태 기계를 **선언으로** 들고 있고, 시험이 그 선언과
게이트 표를 대조한다. `Edge("VALIDATION", "PRODUCT_READY", …)` 는 이미 있고
`gate=` · `gate_inputs=` 두 줄만 없다.

```python
Edge("VALIDATION", "PRODUCT_READY", EdgeKind.ADVANCE,
     gate=LINEAGE_QUALITY,
     gate_inputs=("ProductSpec", "ValidationReport"),
     note="뒷받침되는 근거 위에서만 제품화한다. 그 근거는 지금 보고서여야 한다"),
```

`DESIGNING -> DESIGN_READY` 가 이미 같은 모양이다 (`gate=DESIGN_QUALITY`,
`gate_inputs=("DesignSpec", "ProductSpec")`) — 그 관례를 따른다.

**이 hunk 를 빠뜨린 판을 실제로 적용해 재 봤다** — 대조군 대비 늘어난 것들이고,
그 중 셋이 그래프-runtime 대조다:

```
+ test_company_graph.test_gates_match_runtime
+ test_company_graph.test_current_graph_validates
+ test_company_stabilization.test_the_graph_still_matches_the_runtime
+ test_company_stabilization.test_no_new_gate_was_wired          (hunk E 가 닫는다)
+ test_acp_g1_gates.test_the_pre_image_hashes_match_this_tree    (반쪽 적용 표식)
```

전부 적용하면 이 다섯이 사라지고 차집합이 빈다 (위 §영향 범위).

```
```

그래프-runtime 대조는 이 저장소가 스스로에게 거는 검사이고, **한쪽만 고치는
것은 배선이 아니라 배선처럼 보이는 것**이다.

### hunk C — 판정 모듈 쓰기 잠금

`company/product/lineage.py` 와 `company/research/necessity.py` 를 deny 목록에 넣는다.

**심사받는 쪽이 심사 기준을 고칠 수 있으면 심사가 아니다.** 지금 이 두 모듈은
에이전트가 자유롭게 쓸 수 있고, 배선된 뒤에는 그것이 곧 게이트 우회 경로다.
`design/quality.py` · `metrics/decision.py` 가 이미 같은 이유로 목록에 있다.

---

## 의존 — ACP-0021 과 독립이다

**0022 만 적용해도 된다.** `gate_problems()` 는 `source_artifacts` 와
`verdict` 를 **payload 에서 읽을 뿐** 계약 선언을 요구하지 않는다 (계약은 선언되지
않은 키를 거부하지 않는다 — ACP-0021 §왜 지금 적용하지 않아도 동작하는가).

| 순서 | 결과 |
|---|---|
| 0022 만 | 게이트가 F-03 을 막는다. 칸은 선언되지 않은 채 |
| 0021 만 | 칸이 선언된다. 게이트 판정은 그대로 |
| 0021 → 0022 | 둘 다 |
| 0022 → 0021 | 둘 다 (순서를 어겨도 깨지지 않는다) |

**순서를 어겨서 깨지는 것은 없다.** 다만 0021 없이 0022 만 적용하면 오타 난 칸
이름(`source_artifact` 등)이 계약에 걸리지 않아 소산이 조용히 비어 보이고,
그때 게이트는 **막지 않는다**(위 §넣지 않은 규칙). 둘 다 적용하는 편이 낫다.

## 적용

```bash
cd /srv/ai-company/repo
git apply evolution/proposals/ACP-0022-hunk-A-gates-import.diff
git apply evolution/proposals/ACP-0022-hunk-B-gates-quality.diff   # A 뒤에
git apply evolution/proposals/ACP-0022-hunk-C-protect-judgement.diff
git apply evolution/proposals/ACP-0022-hunk-D1-graph-constant.diff
git apply evolution/proposals/ACP-0022-hunk-D2-graph-edge.diff   # D1 뒤에
git apply evolution/proposals/ACP-0022-hunk-E-stabilization-count.diff

python -m unittest tests.test_acp_g1_gates tests.test_company_lineage -q
python -m unittest discover -s tests -q          # 전체 회귀
```

| hunk | 파일 | 선행 |
|---|---|---|
| A | 게이트 모듈 import | 없음 |
| B | 게이트 `QUALITY` 배선 | **A** (B 가 A 의 import 를 쓴다) |
| C | `.claude/settings.json` | 없음 |
| D1 | 그래프 상수 | 없음 |
| D2 | 그래프 간선 | **D1** (D2 가 D1 의 상수를 쓴다) |
| E | 배선 수를 세는 시험 | **B** (B 가 수를 6 -> 7 로 만든다) |

**B 와 D2 는 서로를 요구한다 — 둘 중 하나만 적용하면 안 된다.** 배선만 하면
"그래프에 없다", 그래프만 고치면 "그래프에 있는데 runtime 이 안 돌린다" 로
같은 검사가 반대편에서 운다. C 만 독립이다.

---

## 재현

`tests/test_acp_g1_gates.py` 가 임시 저장소에서 F-03 을 실제로 만든다 —
`projects/focus-pilot` 의 **추적된 파일**로 1차(validated) 명세를 쓰고 2차
(invalidated)로 보고서를 개정한다. fixture 를 손으로 적지 않는다.

```
미적용   gates.evaluate(..., PRODUCT_READY).ok = True    (F-03 그대로)
         lineage.problems(spec, report)         = 2건    (판정 함수는 안다)

적용     gates.evaluate(..., PRODUCT_READY).ok = False
         reasons = ["ValidationReport 의 판정이 'invalidated' 다 …",
                    "ProductSpec 이 이 보고서에서 나왔다고 말하지 않는다:
                     명세의 출처는 ['ValidationReport-6e3a…'] 인데
                     지금 보고서는 ValidationReport-179d… 다 …"]
```

**두 이유가 따로 나온다.** 하나로 접으면 "판정이 나빠서" 와 "다른 보고서를
봤어서" 를 구분할 수 없다.

## 영향 범위 (실측)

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


전체 회귀를 대조군과 나란히 돌렸다.

| 변종 | Ran | 실패 | **대조군 대비** |
|---|---|---|---|
| 대조군 (미적용) | 2916 | 3 | — |
| **A~E 전부 적용** | 2916 | 3 | **+0 / -0 — 차집합이 비어 있다** |
| 엄격판 (밝히지 않아도 막음) | 2916 | 226 | **+223** |

> **절대 숫자는 낡는다. 차집합은 낡지 않는다.** `Ran` 은 시험을 더할 때마다
> 움직이므로(이 제안을 고치는 동안에도 2911 → 2916 이 됐다) 판단의 근거로 삼을
> 것은 **대조군과의 차집합**이다. 위 표를 읽을 때 마지막 칸만 보면 된다.

대조군의 3건은 적용과 무관하다 — 사본이 진짜 git 저장소가 아니고 격리도 없어서
나는 것이다:

```
test_hardening.test_head_commit_is_a_real_hash
test_hardening.test_isolation_is_available
test_company_stabilization.test_the_project_inputs_are_tracked_by_git
```

### 적용본에서 늘어난 것: 없다

**hunk E 까지 적용하면 차집합이 비어 있다.** 앞선 판의 이 표는 hunk E 가 생기기
**전** 트리에서 잰 것이라 `test_no_new_gate_was_wired` 를 "늘어난 1건" 으로
적었는데, 그것은 **hunk E 가 닫는 바로 그 시험**이었다 — 같은 문서의 두 절이
서로를 반박하고 있었다 (task #154 2차 리뷰 지적). 하나로 맞춘다: **E 를 포함해
재면 늘어나는 것이 없다.**

hunk E 를 빼고 재면 그 한 건이 다시 뜬다. 그것이 E 가 필요한 이유이고,
`tests/test_acp_g1_gates.py` 가 그 두 갈래를 모두 돌려 확인한다.

### `test_no_new_gate_was_wired` — 세는 자리는 함께 움직여야 한다 (hunk E)

```python
self.assertEqual(len(gates.QUALITY), 6)      # 배선하면 7 이 된다
```

이 시험의 이름은 *"아무도 모르게 게이트가 늘지 않았다"* 이고, **그것이 정확히
이 제안이 하는 일이다.** 그러니 이 시험은 깨지는 것이 맞다 — 깨지지 않았다면
그 시험이 아무것도 지키지 않는다는 뜻이다.

hunk E 는 그 수를 **6 에서 7 로 올린다.** 세는 것을 그만두게(`assertGreater`
따위로) 만들지 않는다 — 그러면 다음 배선은 아무도 모르게 늘어난다. 늘어난 수를
**손으로 다시 못박는 것**이 이 시험이 원래 하던 일이다.

> ACP-0021 의 신뢰 뿌리 문제와는 다르다. 그쪽은 미결 제안(ACP-0007)이 같은
> 숫자를 들고 있어 순서 다툼이 생기므로 이 제안이 고르지 않았다. 이쪽은
> 다투는 상대가 없다 — 그래서 hunk 로 넣는다.

## 이 제안이 하지 **않는** 것

- 계약 칸을 선언하지 않는다 (ACP-0021).
- `SUFFICIENCY` 를 고치지 않는다 (위 근거).
- 소산을 **밝히지 않은** 명세를 막지 않는다 (위 근거).
- `DESIGN_READY` 등 다른 전이에 규칙을 더하지 않는다 — 이 goal 의 범위가 아니다.
- 새 상태·새 표·새 임계값을 만들지 않는다.
- 세는 시험을 **세지 않게** 바꾸지 않는다 (hunk E — 수를 올릴 뿐이다).
