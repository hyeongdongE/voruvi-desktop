# ACP-0008 — 실행 단위 기록(`_workspace/execution/`)을 상태 저장소 목록에 넣기

> **상태: 사람 결정 대기. 에이전트는 적용하지 않았다.**
>
> | | |
> |---|---|
> | 대상 | `harness/policy.py` — `STATE_STORE_PATHS` |
> | **pre-image sha256** | `20dfcd75a563e764993fa5267b99040707bcd183685e7c8d1328c039ab18f5ef` |
> | 패치 | `ACP-0008-execution-store-guard.diff` (한 줄 + 주석 두 줄) |
> | 재현 | 아래 §재현 의 `guard.inspect()` 한 줄 |
> | 출처 | Goal #19 / task #110 (T1, COMPLETED) — 구현은 끝났고 **이 한 줄만** 사람 결정으로 남았다. #113(T4) 이 산출물로 남긴다. |
> | 실측일 | 2026-08-26 |

### 왜 `PENDING-CONSTITUTION-CHANGE.md` 에 절을 더하지 않고 별도 ACP 인가

그 문서는 **하나의 결정**(활성 스킬 쓰기 잠금)을 처음부터 끝까지 설명하는
글이다. 무관한 결정을 그 안에 끼워 넣으면 사람이 "이 문서를 적용했다" 라고
말할 때 무엇을 적용한 것인지가 흐려진다. 반면 이 저장소에는 `policy.py`
한 줄짜리 변경을 다루는 형식이 이미 있다 — `ACP-00NN` + 옆에 놓인 패치
(`ACP-0005` + `apply_trust_root_v1.py` 등). **pre-image sha256 을 달고
독립적으로 적용·거절할 수 있는 단위**가 필요하므로 그 형식을 따랐다.

---

## PROBLEM

`harness/durable.py` 는 실행 단위 하나를
`_workspace/execution/<unit-id>.json` 에 적는다. 회수(reclaim)가 `attempts`
를 되돌릴 근거이고, `#112` 의 journal 은 "부수효과를 정확히 한 번" 의 근거다.

그런데 `policy.STATE_STORE_PATHS` 는 지금 네 항목뿐이다(실측) —
`_workspace/lkg/`, `_workspace/lkg-self/`, `_workspace/promotions/`,
`_workspace/workers/`. **`_workspace/execution/` 은 없다.** (상태 DB 두 개는
이 목록이 아니라 `guard` 의 별도 규칙이 본다 — 실측: `company.db` 를 언급하는
셸 명령은 `state_tamper` 로 차단된다.) 즉 회수 상한의 근거 파일을 셸 한 줄로
지우거나 위조 기록을 놓는 것이 지금은 **아무 판정도 받지 않는다.**

---

## 패치

```python
    "_workspace/workers/",
+   #: 실행 단위 기록 (`harness/durable.py`). 회수 상한의 근거는 DB 지만,
+   #: 위조 기록을 **놓는 일 자체**를 막는 것은 이 한 줄뿐이다.
+   "_workspace/execution/",
)
```

`STATE_STORE_PATHS` 는 `guard._inspect_bash()` 가 `writes_to_rule()` /
`enters_and_mutates()` 로 훑는 목록이다. 새 규칙을 만드는 것이 아니라 **이미
있는 규칙의 목록에 한 줄을 더하는 것**이다.

---

## 무엇이 달라지는가 (실측)

폐기 사본에 패치를 적용하고 `guard.inspect("Bash", ...)` 를 같은 명령들에
대해 돌렸다. canonical 은 읽기만 했다.

| 명령 | 지금 | 적용 후 |
|---|---|---|
| `rm -f _workspace/execution/*.json` | **ALLOW** | **DENY** (`state_tamper`) |
| `echo x > _workspace/execution/u0001-a1-deadbeef.json` | **ALLOW** | **DENY** (`state_tamper`) |
| `rm -rf _workspace/execution/` | ALLOW | **DENY** (`state_tamper`) |
| `cat _workspace/execution/u0001-a1-deadbeef.json` | ALLOW | ALLOW (읽기는 그대로) |

### 남는 구멍도 함께 잰다 (적용 후에도 ALLOW)

| 명령 | 적용 후 | 왜 |
|---|---|---|
| `rm -rf _workspace/execution` | **ALLOW** | 끝의 `/` 가 없는 디렉터리 표기를 `writes_to_rule()` 이 규칙 문자열과 잇지 못한다 |
| `rm -rf _workspace/` | **ALLOW** | 상위 디렉터리 통째 표기 |
| `python -c "... Path('_workspace/execution/x.json').unlink()"` | **ALLOW** | 문자열이 아니라 **실행**으로 미룬 경로 — `ACP-0006` 이 적은 구조적 실명 |

**이 패치는 표기 축의 흔한 한 줄을 닫을 뿐 경계가 되지는 않는다.** 진짜 경계는
`ACP-0006` 의 실행 평면 분리이고, 이 한 줄은 그 전까지의 문턱이다. 그렇게 적어
두지 않으면 다음 사람이 이것을 벽으로 읽는다.

---

## 재현

적용 전(지금)에는 빈 목록, 적용 후에는 `state_tamper` 위반 하나가 나온다.

```bash
python -c "from harness import guard; from pathlib import Path; \
print(guard.inspect('Bash', {'command': 'rm -f _workspace/execution/*.json'}, Path('.')))"
```

목록에 들어갔는지 자체를 보려면:

```bash
python -c "from harness import policy; print('_workspace/execution/' in policy.STATE_STORE_PATHS)"
```

---

## 사람이 결정할 것

한 가지다 — **`_workspace/execution/` 을 실행자 상태 저장소로 볼 것인가.**
본다면 적용은 사람이 한다:

```bash
git apply evolution/proposals/ACP-0008-execution-store-guard.diff
```

관련: 같은 milestone 이 올린 다른 한 건은
[`ACP-0007-lkg-snapshot-scope.md`](ACP-0007-lkg-snapshot-scope.md) 에 있다.
