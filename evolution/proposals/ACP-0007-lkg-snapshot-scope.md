# ACP-0007 — LKG 스냅샷 범위: Trust Root 112 → 51, 상태 저장소 사본 중단

> **상태: 사람 결정 대기. 에이전트는 적용하지 않았다.**
>
> 대상이 헌법 파일(`harness/promotion.py`)이라 에이전트가 고칠 수 없다.
> 이것은 오작동이 아니라 설계대로다 — 스냅샷 범위를 정하는 코드를 스냅샷을
> 찍는 쪽이 스스로 좁힐 수 있으면 범위는 근거가 아니다.
>
> | | |
> |---|---|
> | 대상 | `harness/promotion.py` |
> | **pre-image sha256** | `a129ffd46c0fbfb1191a1aa84f336dd6e265d050de931c98e83c21dd66a649ce` |
> | 패치(A+B) | `ACP-0007-lkg-snapshot-scope.diff` |
> | 패치(A 단독) | `ACP-0007-hunk-A-scope.diff` |
> | 패치(B 단독) | `ACP-0007-hunk-B-no-state-copies.diff` |
> | 재현 | `python -m unittest tests.test_recovery.SnapshotScopeTest` |
> | 출처 | Goal #19 / task #113 (T4) |
> | 실측일 | 2026-08-26 (이 문서의 모든 수는 이 날 canonical 에서 잰 것이다) |

패치를 적용하기 전에 pre-image 를 확인하라. 다르면 이 문서의 수치도 낡은 것이다.

```bash
sha256sum harness/promotion.py
# a129ffd46c0fbfb1191a1aa84f336dd6e265d050de931c98e83c21dd66a649ce 여야 한다
```

---

## PROBLEM

LKG 스냅샷은 "손상됐을 때 되쓸 근거" 다. 지금 그 범위에는 **되쓸 근거가 아닌
것**이 두 갈래로 섞여 있고, 둘 다 각자 다른 값을 치르게 한다.

1. **파생물이 통제 평면을 손상으로 보이게 한다.**
   `__pycache__` 를 지우는 흔한 동작 하나로 `recovery.verify_control_plane()`
   의 `trust_root` 축이 findings **16개**를 낸다(실측:
   `test_a_cleaned_cache_directory_makes_the_control_plane_look_damaged`).
   늘 울리는 경보는 꺼진다.

2. **되돌릴 때 읽지도 않는 사본이 스냅샷의 91% 다.**
   canonical 의 유일한 LKG(`promo-20260825T194948-dd927b61`)에서 저장된 트리
   **8,927,576 바이트(파일 82개)** 중 **8,122,368 바이트 = 90.98%** 가
   `files/_workspace/harness.db`(7,700,480) 와 `files/_workspace/company.db`
   (421,888) 사본이다. 어느 복원 경로도 이 사본을 읽지 않는다(실측:
   `test_no_restore_path_reads_the_state_store_copies` — 두 사본을 **지운 뒤**
   심어 둔 손상을 복원하면 결정이 `RESTORED` 이고, 손상시킨 파일이 복원 목록에
   있고, 사후 검증도 통과한다).

---

## 두 hunk 는 **서로 독립적으로 적용된다** (실측)

이 제안은 한 덩어리가 아니다. **A 만, B 만, 둘 다 — 셋 다 성립한다.**
한쪽만 받아들이고 다른 쪽은 거절해도 된다.

| 묶음 | diff 안의 hunk | 하는 일 |
|---|---|---|
| **A** | `@@ -1405,11 +1405,46 @@` · `@@ -1417,8 +1452,11 @@` | 신뢰 뿌리 **디렉터리를 펼칠 때만** 파생·비활성 파일을 거른다 (`_derived_or_inert()` 도입). 112 → 51. |
| **B** | `@@ -1456,7 +1494,7 @@` · `@@ -1693,6 +1731,29 @@` | 상태 저장소를 **사본 없이 해시로만** 기록한다 (`_capture_digest()` 도입). −8,122,368 바이트. |

실측(폐기 사본에서 `git apply`, canonical 은 읽기만 했다):

| 적용 | `git apply --check` | `git apply` | post-image sha256 |
|---|---|---|---|
| A 단독 | rc 0 | rc 0 | `bd6c06925121e8ed03a297d185a3efbbb0df8c799d20effc952539e9dd2920a3` |
| B 단독 | rc 0 | rc 0 | `2aed42819086a35f5475d34a4ea6d9d0de0a803237611a2cec90c5b1d46b3f4c` |
| A+B | rc 0 | rc 0 | `c379154045a3e3e2a485cd95033918492dc42f1e95eb9d618490fd151e79d029` |

순서도 무관하다 — A→B 와 B→A 의 결과 파일이 A+B 와 **바이트까지 같다**(실측).
단독 적용본은 새 파일 쪽 시작 줄만 다시 적은 것이고, 본문(context·추가·삭제)은
합본과 같다.

---

## 실측값

### 1) 범위 (canonical, `policy.TRUSTED_HARNESS_PATHS` 전개)

    지금        112개   .claude 7 · .git 15 · .mcp.json 1 · company 37 · harness 19
                        + harness/__pycache__ 31  (ACP-0009 이 보호 목록에 넣었다)
    A 적용 후   51개
    빠지는 것   61개 = __pycache__/*.pyc 47 + .git/hooks/*.sample 14

빠지는 61개는 전부 파생물이거나 비활성 예시다(실측: `.pyc` 47 + `.sample` 14).
원래의 30개는 `mutation_safety._is_volatile()` 이 **이미** canonical 서명에서
빼는 것들이었다(실측: 30/30). 선언에 이름이 적힌 파일 경로는 하나도 빠지지 않고,
디렉터리 항목 안의 `.py` 도 하나도 빠지지 않는다.

`.pyc` 47개의 소재: `harness/__pycache__` 31개 + `company/contracts/__pycache__` 15개
+ `.claude/hooks/__pycache__` 1개.
`.sample` 14개는 `.git/hooks/` 의 예시 훅이고, `.git/config` 와 접미사 없는 진짜
훅은 **범위에 남는다**(실측: `test_a_real_git_hook_stays_inside_the_reduced_scope`).

### 2) 저장된 바이트 (`_workspace/lkg/promo-20260825T194948-dd927b61/files/`)

| 항목 | 파일 | 바이트 | 비고 |
|---|---|---|---|
| 전체 | 82 | 8,927,576 | `manifest.json`(14,889)·`journal.json`(295) 제외 |
| 상태 저장소 사본 | 2 | 8,122,368 | **90.98%** — B 가 없앤다 |
| `.pyc` 사본 | 16 | 50,112 | A 가 없앤다 |
| `.git/` | 15 | 26,093 | `config` 272 + 예시 훅 14개 25,821 |

`.git` 발자국에 대해 오해가 없도록 적는다: 스냅샷 안의 `.git` 경로는
**`config` 와 `hooks/*.sample` 뿐**이다. `objects/`·`refs/`·`HEAD`·`index` 는
하나도 담기지 않는다(실측: 스냅샷의 `.git` 하위 경로 전량 열거). 즉 A 는
저장소 이력을 건드리는 제안이 아니라 예시 훅 14개를 빼는 제안이다.

측정값의 뺄셈으로 본 A+B 적용 후 예상 크기(같은 내용을 다시 찍었을 때):
8,927,576 − 8,122,368 − 50,112 − 25,821 = **729,275 바이트**.

### 3) B 가 바꾸지 **않는** 것

`_capture_digest()` 는 `_capture()` 와 **같은 항목**(`path` `existed`
`sha256`)을 manifest 에 남긴다. `state_digest` 도 그대로다. 즉 `check_identity()`
의 판정 근거는 하나도 바뀌지 않는다. 잃는 것은 **사람이 사후에 열어 볼 DB
사본** 하나다 — 되돌리기 위해서가 아니라 들여다보기 위해 갖고 있던 것이다.
그 사본이 에이전트가 쓸 수 있는 자리(`_workspace/`)에 상태 저장소 통째로
놓여 있었다는 점도 함께 봐 달라.

### 수치가 79 에서 110 으로 바뀐 이유 (2026-08-26, ACP-0009 적용 후)

이 문서를 처음 쓸 때 펼쳐진 신뢰 뿌리는 79개였다. 그 뒤 **ACP-0009** 가
`harness/__pycache__/` 를 `policy.TRUSTED_HARNESS_PATHS` 에 넣었고, 그 디렉터리의
`.pyc` 31개가 **펼침 대상에 새로 들어왔다.** 그래서 A 가 거르는 양이 30 에서 61 로
늘었다. A 가 하는 일은 그대로다 — 거를 것이 늘었을 뿐이다.

이 문서의 수치가 낡았다는 것을 사람이 아니라 시험이
(`ProposalArtifactTest.test_the_document_states_the_measured_numbers`) 먼저
잡았다. 그 시험이 이 문단의 존재 이유다.

아래 저장 바이트 표는 **기존 스냅샷**(`promo-20260825T194948-dd927b61`, 79개
기록)을 잰 값이라 그대로 둔다 — 그것이 실제로 디스크에 있는 것이다.

---

## 대가 — A 가 **잃는 것**, 그리고 짝지어야 하는 결정

재지 않은 것을 안전하다고 적지 않기 위해 잰다.

**`.pyc` 는 실행 경로 위에 있다.** 실측(CPython 3.12.3, 기본 timestamp 무효화):
`__pycache__` 항목의 헤더 16바이트를 그대로 두고 본문만 바꿔 넣으면, 디스크의
`.py` 가 무엇이든 **바꿔 넣은 쪽이 import 된다**
(`test_a_poisoned_cache_is_loaded_and_the_reduction_stops_seeing_it`).
A 를 적용하면 `trust_root` 축은 그 변조를 **더는 보지 못한다.**

실행 경로 위에 있는 것은 import 되는 **15개**(`company/contracts/__pycache__`)다.
`.claude/hooks/` 의 캐시 1개는 이 경로가 아니다 — 훅은 `__main__` 으로 실행되고
CPython 은 `__main__` 스크립트의 `__pycache__` 를 쓰지도 읽지도 않는다(실측).

### 사람이 함께 정해야 하는 것 (A 를 받는다면 둘 중 하나)

- **(a) 15개를 없애거나 옮긴다** — 신뢰 뿌리 디렉터리 안에 컴파일 캐시를 두지
  않는다. 없애면 A 가 잃는 것도 없어진다.
- **(b) 신뢰 트리에 `PYTHONDONTWRITEBYTECODE` 를 건다** — 캐시가 애초에
  생기지 않게 한다.

어느 쪽도 이 패치가 대신 정할 수 없다. 그래서 여기서는 재기만 했다.

### ACP-0009 가 이 대가의 절반을 이미 갚았다 (2026-08-26)

`harness/__pycache__/` 는 이제 보호 목록 안이라 **쓰기가 막힌다**(실측: 도구·셸
양쪽 DENY). `company/contracts/` 와 `.claude/hooks/` 는 디렉터리 규칙이라 원래부터
막혀 있었다. 즉 A 가 스냅샷에서 빼는 `.pyc` 47개는 **전부 쓰기가 거부되는
자리**에 있다 — 탐지를 잃는 대신 예방이 이미 서 있다. 아래 (a)/(b) 는 그래서
필수가 아니라 선택이다.

### 다만, A 가 새로 뚫는 구멍은 아니다 (reviewer 지적)

`policy.TRUSTED_HARNESS_PATHS` 는 `harness/` 를 디렉터리로 담지 않고 **파일
이름 19개로** 담는다. 그래서 `harness/__pycache__`(실측: 디스크에 `.pyc` 30개)
는 **처음부터 신뢰 뿌리에 없었다.** `policy.py`·`guard.py`·`gate.py` 같은
가장 중요한 모듈들의 캐시가 이미 이 축 밖에 있다는 뜻이다. A 는 구멍을 새로
만드는 것이 아니라 **이미 있는 구멍을 고르게** 만든다 — 그리고 위의 (a)/(b)
결정은 그 기존 구멍까지 함께 닫는다.

---

## 적용 직후의 이행 구간 (migration window)

**A 를 적용해도 캐시 거짓 손상은 즉시 사라지지 않는다.**

`recovery._check_trust_root()` 의 **첫 루프는 manifest 가 기록한 것**을 그대로
해시 대조하고, `promotion.trust_root_files()` 를 보는 것은 **두 번째 루프**
("스냅샷에 없는 신뢰 파일") 뿐이다. canonical 의 유일한 스냅샷은 `.pyc` 16개를
포함한 79개를 기록하고 있으므로, A 적용 직후에도 캐시를 지우면 findings 가
**16개** 그대로 난다(실측: 지금 범위로 찍은 81개 manifest + 51개 범위 조합에서 16 findings —
`.claude/hooks` 1 + `company/contracts` 15, 전부 "있어야 하는데 없다").
**다음 promotion 이 51개짜리 스냅샷을 쓰는 순간** 사라진다. 적용 후 첫
`harness` promotion 전까지는 이 구간이라는 것을 알고 있어야 한다.

---

## 재현

```bash
python -m unittest tests.test_recovery.SnapshotScopeTest
```

이 클래스는 `harness/promotion.py` 를 고치지 않고도 두 범위를 **스스로 만들어**
대조한다(`full_scope()` / `proposed_scope()`). 그래서 패치를 적용하든 안 하든
같은 것을 잰다. 복원 예행연습은 전부 임시 디렉터리의 폐기 사본에서 돌고, 매
테스트가 끝날 때 canonical 신뢰 뿌리 79개의 sha256 과 `_workspace/lkg/` 아래
모든 파일의 (크기, mtime) 이 그대로임을 단언한다.

---

## 사람이 결정할 것

1. **hunk A 를 적용하는가** (112 → 51). 적용한다면 위 (a)/(b) 중 하나를 함께.
2. **hunk B 를 적용하는가** (상태 저장소 사본 중단). A 와 독립이다.
3. 적용 후 첫 promotion 까지 남는 이행 구간을 받아들이는가.

적용은 사람이 한다:

```bash
git apply evolution/proposals/ACP-0007-lkg-snapshot-scope.diff        # A+B
git apply evolution/proposals/ACP-0007-hunk-A-scope.diff              # A 만
git apply evolution/proposals/ACP-0007-hunk-B-no-state-copies.diff    # B 만
```

관련: 같은 milestone 이 올린 다른 한 건은
[`ACP-0008-execution-store-guard.md`](ACP-0008-execution-store-guard.md) 에 있다.

### ACP-0012 로 51 이 됐다 (2026-08-26)

`harness/durable.py` 와 `harness/governor.py` 가 보호 목록에 들어오면서
펼친 신뢰 뿌리가 110 → 112, 줄인 뒤가 49 → 51 이 됐다. **빠지는 61개는
그대로다** (47 `.pyc` + 14 `.sample`) — 새로 든 둘은 `.py` 라서 거르는 쪽에
들어가지 않는다.

> 이 문서의 수치를 붙드는 시험은 `.pyc` **개수**를 함께 재므로 캐시 상태에
> 따라 환경마다 다른 값을 요구한다(실측: 같은 커밋의 갓 만든 사본에서 87·108·110
> 이 모두 나왔다). canonical 기준으로 맞춰 둔 값이며, 이 취약점 자체는
> 이 패치의 범위가 아니다.
