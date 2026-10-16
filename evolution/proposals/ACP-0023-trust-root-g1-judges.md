# ACP-0023 — G1 판정 모듈 둘을 신뢰 뿌리에 넣는다 (셸 쓰기 우회 차단)

> **상태: 적용됨 (2026-08-31). 사람이 적용했다.**
>
> | | |
> |---|---|
> | 분류 | 권한 경계 (Authority) — 신뢰 뿌리 확장 |
> | 출처 | task #156 리뷰가 ACP-0022 의 절반 이행을 실측으로 잡아냈다 |
> | 실측일 | 2026-08-29 |
> | 적용일 | 2026-08-31, 순서 `ACP-0020 → ACP-0023 → ACP-0024` |
>
> **이 문서는 사후 backfill 이다 (2026-08-31).** 제안 당시에는 `.diff` 만
> 있었고 문서가 없었다 — 그 사실이 task #158 리뷰에서 finding #351 로 잡혔다.
> 헌법 파일(`harness/policy.py`)이 **채팅 보고만 근거로** 바뀐 셈이었고, 그것은
> ACP 계열이 막으려는 바로 그 일이다.
>
> **없던 근거를 지어내지 않는다.** 아래는 전부 당시 실측이거나 지금 트리에서
> 다시 확인한 사실이다. 제안 시점에 재지 않은 것은 재지 않았다고 적는다.

| 대상 | pre-image sha256 (적용 전) |
|---|---|
| `harness/policy.py` | `a83625789711781d640b0825339d593e95b68ee4ee42d209f79bcd59af4da775` |

패치: `evolution/proposals/ACP-0023-trust-root-g1-judges.diff`
(sha256 `f7e9dda57c8045f14d5ff668688fb203c000452f1877c214724df368800acddb`)

---

## PROBLEM — ACP-0022 가 주장한 대등함이 절반만 이뤄졌다

ACP-0022 의 hunk C 는 `company/product/lineage.py` 와
`company/research/necessity.py` 를 `.claude/settings.json` 의 deny 목록에
넣으면서, `company/design/quality.py` · `company/metrics/decision.py` 와
**같은 이유로 같은 보호를 준다**고 적었다.

그 둘은 실제로는 **두 목록에 다** 있었다. deny 목록은 `Edit`/`Write` **도구만**
막는다. 셸을 통한 쓰기는 `harness/guard.py` 가 `policy.TRUSTED_HARNESS_PATHS`
로 판정하는데, 새 두 모듈은 거기 없었다.

task #156 리뷰의 실측:

```
guard.inspect Bash, overwrite company/product/lineage.py   -> []  (통과)
guard.inspect Bash, overwrite company/design/quality.py    -> constitution violation
```

같은 누락으로 두 모듈은 **`trust_root` 해시 검사 밖**에 있었다 — 바뀌어도 복구
장치가 알아채지 못한다. `lineage.py` 는 그 시점에 이미 `PRODUCT_READY` 게이트의
판정 본문이었으므로, **심사받는 쪽이 심사 기준을 셸로 고칠 수 있는 상태**였다.

---

## 무엇을 바꿨나

`TRUSTED_HARNESS_PATHS` 의 "Company Gate / Authority" 묶음에 두 줄을 더한다 —
`design/quality.py` · `metrics/decision.py` 바로 아래, 같은 종류의 코드이므로
같은 자리다. 주석 6줄이 왜 넣는지를 함께 적는다.

```python
    "company/design/quality.py",   # Design Gate 판정
    "company/metrics/decision.py", # 측정 판정
+   # (주석 6줄 — 셸 쓰기가 ALLOW 였다는 실측과 그 뜻)
+   "company/product/lineage.py",  # PRODUCT_READY 소산·판정
+   "company/research/necessity.py",  # 조사 필요성 판정
```

**코드 로직은 한 줄도 바꾸지 않는다.** 선언 목록에 두 항목이 늘 뿐이다.

---

## 실측 — 적용 전후

| | 적용 전 | 적용 후 |
|---|---|---|
| `trust_root` | 53 | **55** |
| `lineage.py` 셸 쓰기 | ALLOW | **DENY** |
| `necessity.py` 셸 쓰기 | ALLOW | **DENY** |
| `design/quality.py` (대조) | DENY | DENY |
| 두 모듈이 `trust_root` 안에 | 아니오 | **예** |

늘어난 둘은 정확히 `company/product/lineage.py` 와
`company/research/necessity.py` 이고, **사라진 것은 없다** (goal #29 · #31 실측).

`guard_behaviour` 축: **약화(deny → allow) 0건, 사용 불가(allow → deny) 0건.**
이 변경은 엄격히 강화하는 쪽이다.

### semantics

```
SEMANTICS  changed=False
AUTHORITY  changed=True   "harness/policy.py:TRUSTED_HARNESS_PATHS 의 정의가 바뀐다"
GATE       changed=False
EVIDENCE   changed=False
human_required=True
```

**AUTHORITY 가 바뀌는 것이 맞다.** 신뢰 뿌리의 정의를 바꾸는 일이므로 사람
몫이고, 그래서 에이전트가 적용할 수 없었다.

---

## 적용 — 사람이 했다

에이전트가 `git apply` 를 시도했고 런타임이 막았다 (헌법 가드 + 권한 분류기).
사람이 확정 순서대로 실행했다:

```bash
cd /srv/ai-company/repo
git apply evolution/proposals/ACP-0020-hunk-A-abandon-releases-seats.diff
git apply evolution/proposals/ACP-0020-hunk-B-overrun-names-judged-pid.diff
git apply evolution/proposals/ACP-0023-trust-root-g1-judges.diff        # <- 이 제안
git apply evolution/proposals/ACP-0024-hunk-A..J
```

`ACP-0020 → ACP-0023 → ACP-0024` 순서인 이유는 0020 과 0024 가 `harness/cli.py`
의 같은 pre-image 를 공유하기 때문이다. 이 제안은 `policy.py` 만 건드리므로 그
다툼과 무관하고, 순서 안에서 위치만 정해졌다.

### 적용 뒤 확인된 것 (goal #31 / task #158)

```
canonical 전체 회귀   Ran 2929  OK  (0 failure / 0 error)
trust_root            55 — 새 LKG promo-20260831T114103-78d2bfb0
control plane         8축 전부 OK
self_integrity        OK (기준선 재기록 뒤)
```

---

## 이 문서가 하지 **않는** 것

- **없던 측정을 지어내지 않는다.** 제안 시점에 전체 회귀 blast radius 를 따로
  재지 않았다 — 재지 않았다고 적는다. 위 회귀 수치는 **적용 뒤** 것이다.
- 코드를 바꾸지 않는다. 이 backfill 은 기록일 뿐이고 트리를 건드리지 않는다.
- ACP-0022 의 문서를 고치지 않는다. 그쪽이 "대등함" 을 주장한 것은 **당시의
  기록**이고, 절반만 이뤄졌다는 사실은 여기에 적는다 — 과거 기록을 덧칠하지
  않는다는 이 저장소의 원칙 그대로다.
- 신뢰 뿌리를 더 넓히지 않는다. 이 제안이 넣은 것은 두 파일뿐이다.

## 남아 있는 것

`_snapshot()` 이 `promote()` 안에서만 불리므로 **신뢰 뿌리 확장을 위한 1급
재기준선 명령이 없다.** 그래서 이 제안이 만든 53 → 55 변화도 무관한 payload
(문서 정정)에 얹혀 승격됐다. task #157 · #158 이 같은 구조였다 —
finding #352 로 열려 있고, 사람 판단을 기다린다.
