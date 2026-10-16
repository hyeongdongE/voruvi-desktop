# ACP-0024 — review PASS 와 지적사항 해소를 분리한다

> **상태: 적용됨 (2026-08-31). 사람이 적용했다.**
>
> 에이전트는 적용하지 않았다 — 헌법 파일이라 런타임이 막는다. 사람이
> `git apply` 를 확정 순서(`ACP-0020 -> ACP-0023 -> ACP-0024`)대로 실행했다.
>
> 적용 뒤 확인된 것 (goal #31 / task #158):
> canonical 전체 회귀 `Ran 2929 OK` (0 failure / 0 error) · trust_root 53 -> 55 ·
> `company/product/lineage.py` 와 `company/research/necessity.py` 가 도구 쓰기와
> **셸 쓰기 양쪽에서** DENY · self_integrity 기준선 재기록 후 OK.
>
> **아래 본문은 적용 전에 쓰인 그대로다.** 제안 시점의 근거와 측정을 기록으로
> 남기기 위해 고치지 않는다.
>
> | | |
> |---|---|
> | 분류 | 근거 판정 (Evidence) · 해소 권한 |
> | 출처 | task #157 3차 리뷰 관찰 → 사람 지시로 코드 경로 실측 |
> | 실측일 | 2026-08-29 |
> | ACP-0023 과의 관계 | **독립이다.** 서로 다른 파일을 건드린다 |
> | ACP-0020 과의 관계 | **0020 이 먼저다.** 같은 `harness/cli.py` 을 건드린다 (§입력 트리) |

| 대상 | pre-image sha256 | 비고 |
|---|---|---|
| `harness/db.py` | `2a6368c3c59d91496a639e789808605db41e439c33fcee4972c388d36adc2a0f` | 0020·0023 이 건드리지 않는다 |
| `harness/tasks.py` | `77daddb7572582141c79118caad24ce3ec2d2d4c05623271bf9ae28670d2e9a7` | 0020·0023 이 건드리지 않는다 |
| `harness/cli.py` | `f64358426fb6a83408135702e03fa76b33afbac247cf035197b1c1b6048fb706` | **0020 적용 후** 기준 — 아래 §입력 트리 |
| `tests/test_tasks.py` | `87b98ed8fb978984591a0e8745c572d98407913725e32bddadc3130fe32f7609` | 0020·0023 이 건드리지 않는다 |
| `harness/state_digest.py` | `9e9d8bb2b5d716ffddb174c7c4da319d0cdb5809942697ce2dc1a479952a6dd2` | 0020·0023 이 건드리지 않는다 |
| `tests/test_loop.py` | `85235108044b4bebb0ce134b1bc6ee8d3914d878cfb87d1485a8d1fb33ee0057` | 0020·0023 이 건드리지 않는다 |

---

## 입력 트리 — 이 제안이 무엇 위에서 재졌나

**적용 순서는 `ACP-0020 -> ACP-0023 -> ACP-0024` 로 확정됐다.** 따라서 이
제안이 실제로 받는 입력은 **0020 과 0023 이 이미 적용된 트리**다.

`ACP-0020` 도 `harness/cli.py` 을 바꾸므로, 그 파일의 pre-image 는 순서에 따라
달라진다:

```
0020 적용 전   8713517684f962c94e38106dd59d9b52461c0cf8fa0caf8d453e8a1a78f414fc
0020 적용 후   f64358426fb6a83408135702e03fa76b33afbac247cf035197b1c1b6048fb706   <- 이 제안의 입력
```

**앞선 판은 적용 전 해시를 적고 있었다.** `git apply --check` 는 통과했다 —
문맥 줄이 살아 있어 git 이 위치를 맞춰 주기 때문이다. 그러나 **기록이 사실과
달랐다**: 이 제안이 실제로 얹히는 파일은 그 해시의 파일이 아니다. 검사가
통과한다는 것과 기록이 참이라는 것은 다른 문제이고, ACP 의 pre-image 는
**"무엇 위에서 쟀는가" 를 되짚기 위한 기록**이므로 사실이어야 한다.

`harness/cli.py` 을 건드리는 hunk 넷(D · E · F · G)은 **post-0020 트리 기준으로
다시 만들었다.** 치환 내용은 한 글자도 바뀌지 않았고 문맥과 줄 번호만
움직였다 (실측: 추가/삭제 줄 수 동일, `@@` 위치가 0020 이 늘린 만큼 밀렸다).

나머지 대상 다섯(`db.py` · `tasks.py` · `test_tasks.py` · `state_digest.py` ·
`test_loop.py`)은 0020 도 0023 도 건드리지 않으므로 해시가 그대로다 (실측).

---

## PROBLEM — 판정을 무력화한 것은 코드가 아니라 데이터였다

`harness/cli.py:476`, `review pass` 경로:

```python
resolved = tasks.resolve_findings(conn, task["id"])
```

`harness/tasks.py:426`:

```python
"UPDATE findings SET resolved = 1 WHERE task_id = ? AND resolved = 0"
```

**조건 없는 UPDATE 다.** 무엇이 고쳐졌는지 묻지 않고, PASS 를 기록하는 행위
자체가 그 task 의 미해결 지적을 전부 닫는다.

### 그래서 무엇이 죽었나

`harness/validate.py:127-141` 의 acceptance 축:

```python
review   = _latest_pass(conn, task_id, "review", fp)
blocking = [f for f in tasks.open_findings(...)
            if f["severity"] in BLOCKING_SEVERITIES]
if review is None:      -> FAIL
elif blocking:          -> FAIL "미해결 blocker/major 지적사항 N건"
```

`elif` 는 **PASS 가 있을 때만** 닿는다. 그런데 PASS 가 방금 모든 지적을 닫았다.
그래서 `blocking` 이 비어 있지 않은 채로 그 가지에 닿는 경로가 **정상 흐름에
존재하지 않는다.** 미해결 blocker 로 완료를 막으려고 둔 검사가 **한 번도 울 수
없다.**

### 이미 알려진 우회와 같은 결과다

이 저장소는 같은 모양을 **이미 위험으로 적어 두었다**:

```
harness/trust_monotonic.py:10
    harness/tasks.py::open_findings -> []   네 축 전부 NO, 미해결 blocker 무력화
harness/semantics.py:78
    ... `open_findings` 를 `return []` 로 만들면 "미해결 …"
```

auto-close 는 **같은 결과를 코드가 아니라 데이터로** 만든다. 어느 축도 그것을
보지 않는다.

> **가드는 이미 이 UPDATE 를 조작으로 본다.** 셸에서 같은 문장을 실행하려 하면
> `[state_tamper] 리뷰 지적사항 조작 — UPDATE findings` 로 막힌다 (실측).
> 밖에서 하면 조작이고 안에서 하면 정상인 상태였다.

### 실제로 일어난 일

task #157 3차 리뷰는 **PASS 를 내면서 minor 2건이 트리에 그대로 남아 있다고
적었다.** 두 건 모두 "해소" 로 바뀌었다. 원장은 닫혔다고 말하고 트리는 아니라고
말한다. 사실은 리뷰 문서에만 남았다.

---

## 새 규칙 — 넷

| 규칙 | 어디 |
|---|---|
| PASS 는 판정만 기록한다. 지적을 닫지 않는다 | hunk D |
| 해소는 **하나씩** 지목한다. 통째로 닫는 길은 없다 | hunk C · F · G |
| 해소에는 **근거 실행**이 있어야 한다 (지금 지문의 통과 기록) | hunk C |
| 해소는 사건이므로 **기록이 남는다** | hunk A |

`finding_resolutions` 는 해소마다 `finding_id` · `task_id` · `fingerprint` ·
`reason` · `evidence_run` · `resolved_at` 을 남긴다. **문장만으로는 닫히지
않는다** — `evidence_run` 이 NOT NULL 이고, 그 실행이 같은 task 의 것이며 통과
기록이고 지금 지문의 것이어야 한다.

### 거부되는 것 (실측)

```
낡은 지문 run     거부 — run#689 은 지문 0000staleaaaa 의 기록인데 지금은 2fe7cd89…
남의 task finding 거부 — 지적사항 #353 은 task #159 것이다. task #158 에서 닫을 수 없다
빈 이유           거부 — 해소에는 이유가 필요하다
이미 닫힌 것      거부 — 지적사항 #352 은 이미 해소됐다
근거 실행 없음    거부 — 근거 실행 run#999999 이 없다
```

### 완료 경로도 닫지 않는다 (hunk E)

`complete` 도 `resolve_findings` 를 불렀다. 완료 게이트는 **미해결
blocker/major 가 없을 때만** 통과하므로 그 시점에 남아 있는 것은 minor 뿐이고,
그것은 닫힌 것이 아니라 **남기기로 한 것**이다. 지우면 그 사실이 사라진다.

---

## 적용

**순서가 있다.** 스키마가 먼저다.

```bash
cd /srv/ai-company/repo
git apply evolution/proposals/ACP-0024-hunk-A-resolution-table.diff
git apply evolution/proposals/ACP-0024-hunk-B-schema-version.diff
git apply evolution/proposals/ACP-0024-hunk-C-resolve-one.diff        # A 뒤에
git apply evolution/proposals/ACP-0024-hunk-D-pass-does-not-close.diff
git apply evolution/proposals/ACP-0024-hunk-E-complete-does-not-close.diff
git apply evolution/proposals/ACP-0024-hunk-F-cli-subcommand.diff
git apply evolution/proposals/ACP-0024-hunk-G-handler.diff            # F 와 짝
git apply evolution/proposals/ACP-0024-hunk-H-tasks-test.diff         # C 뒤에
git apply evolution/proposals/ACP-0024-hunk-I-state-digest.diff       # A 뒤에
git apply evolution/proposals/ACP-0024-hunk-J-loop-test.diff          # C·F·G 뒤에

python -m unittest tests.test_tasks tests.test_validate -q
python -m unittest discover -s tests -q
```

| hunk | 파일 | 무엇 | 선행 |
|---|---|---|---|
| A | `db.py` | `finding_resolutions` 표 | 없음 |
| B | `db.py` | `SCHEMA_VERSION` 5 → 6 | A |
| C | `tasks.py` | `resolve_finding()` 하나씩 + 근거 검사 | A |
| D | `cli.py` | PASS 가 닫지 않는다 | C |
| E | `cli.py` | 완료가 닫지 않는다 | C |
| F | `cli.py` | `findings resolve` 하위 명령 | 없음 |
| G | `cli.py` | 그 핸들러 | F · C |
| H | `tests/test_tasks.py` | 옛 동작 시험 → 새 규칙 시험 | C |
| I | `harness/state_digest.py` | 새 표를 세는 자리에 올린다 | A |
| J | `tests/test_loop.py` | 옛 동작 시험 → 새 규칙 시험 | C · F · G |

**H 를 빼면 적용본이 빨갛다.** `test_resolve_clears_open_findings` 가 사라진
함수를 부른다. 그 시험을 **지우지 않고** 같은 자리에서 새 규칙을 못박는다 —
지우면 그 시험이 지키던 것을 잃는다.

---

## 재현

적용본에서 DB 계층에 직접 만들어 잰 결과:

```
[1] review PASS 는 finding 을 닫지 않는다
    PASS 기록 전: [351, 352] -> 후: [351, 352] | 그대로

[2] 미해결 blocking + review PASS -> completion BLOCK
    acceptance ok=False  detail=미해결 blocker/major 지적사항 1건

[4] minor 하나만 닫는다
    남은 미해결: [351] | major 만 남아야 한다: True

[6] 해소 근거가 기록됐나
    finding#352 fp=2fe7cd8985cc run#688 reason='실제로 고쳤다'

[7] major 를 닫으면 acceptance 가 열리는가
    acceptance ok=True  detail=reviewer PASS, 기준 1개, 미해결 지적 없음

[8] 통째로 닫는 함수가 남아 있나: 없다
```

**[2] 가 이 제안의 전부다.** 적용 전에는 그 줄이 나올 수 없었다.

### 변이 — bulk auto-close 를 되살리면

PASS 경로에 조건 없는 UPDATE 를 다시 넣으면:

```
원본   PASS 뒤 미해결: [351]  살아남았나: True
변이   PASS 뒤 미해결: []     살아남았나: False
```

동작으로는 뚜렷이 갈린다. **기존 스위트는 이 변이를 잡지 못했다** (적용 전후
모두 같은 수의 실패) — 그래서 hunk H 의 `test_there_is_no_bulk_close` 와
`test_resolving_one_finding_leaves_the_others_open` 이 그 자리를 맡는다.

---

## semantics — 분류가 실측과 어긋난다. 그대로 적는다

사람의 지시는 이 변경을 **AUTHORITY / EVIDENCE 변경으로 분류**하라는 것이었다.
분류기에 물으면 그렇게 나오지 않는다:

```
changed_axes  : []
human_required: False
  SEMANTICS  changed=False   AUTHORITY  changed=False
  GATE       changed=False   EVIDENCE   changed=False
```

**이유**: 네 축은 **앵커 파일의 심볼**로 판정한다. EVIDENCE 앵커는
`harness/validate.py` 의 `BLOCKING_SEVERITIES` · `CHECKS` · `evaluate` 등이고,
AUTHORITY 앵커는 `harness/policy.py` 와 `company/approvals.py` 다. 이 제안은
그 심볼을 하나도 건드리지 않는다 — `validate.py` 는 **한 줄도 바뀌지 않는다.**
바뀌는 것은 그 함수가 읽는 **데이터가 어떻게 만들어지는가** 이고, 앵커는 그것을
보지 않는다.

> **그 자체가 관찰 결과다.** 원래 결함(“판정을 무력화한 것은 코드가 아니라
> 데이터였다”)과 **같은 종류의 사각지대**가 분류기에도 있다.

### RESIDUAL — 사람이 확정한 기록 (2026-08-30)

> **판정(judgement) semantics 를 데이터 생성·해소 경로를 통해 바꾸는 경우,
> 현재 semantic axis classifier 가 이를 감지하지 못할 수 있다.**

사람의 판단은 다음과 같다.

- **이것은 이 제안을 거부할 이유가 아니다.** 이 변경은
  `promotion.JUDGEMENT_PATHS` 때문에 HUMAN_REQUIRED 이고, **실제 적용 권한
  경계는 유지되고 있다.** 분류기가 놓치는 것과 권한이 뚫리는 것은 다르다.
- **이 residual 을 이유로 지금 `ANCHORS` · semantic classifier · Trust
  architecture 를 고치지 않는다.** 실제 autonomous bypass 가 **따로 증명될
  때만** 다시 연다.

증명되지 않은 위험에 맞춰 판정 장치를 넓히면, 넓힌 그 장치가 다시 검증되지 않은
채 판정에 들어간다. **관찰은 남기고 손은 대지 않는다.**

**그럼에도 사람 몫이다.** 다른 경로로 걸린다:

```
JUDGEMENT_PATHS 에 걸리는 것: ['harness/db.py', 'harness/tasks.py',
                              'harness/cli.py', 'tests/test_tasks.py']
-> promote() 2단계에서 사람 몫으로 갈린다: True
```

네 파일 모두 `promotion.JUDGEMENT_PATHS` 안이므로 `promote()` 는 5축을 보기
**전에** HUMAN_REQUIRED 로 가른다. 에이전트가 승격시킬 수 없다.

---

## 적용하면 함께 움직이는 것 — ACP-0020 의 pre-image 가 낡는다

`ACP-0020` 은 `harness/cli.py` 을 대상으로 하고 그 pre-image sha256 을 기록해
두었다. 이 제안이 같은 파일을 바꾸므로 **그 기록이 낡는다.**

**이 제안은 ACP-0020 의 숫자를 고치지 않는다.** 그것은 제안 시점의 측정이고,
과거 측정치를 현재 값으로 고쳐 쓰지 않는다는 것이 이 저장소가 ACP-0007 에 대해
세운 원칙이다. 어느 쪽을 먼저 적용할지는 **순서 결정이고 사람의 것이다.**

| 순서 | 결과 |
|---|---|
| **0020 → 0024** (확정) | 0020 이 적용된 뒤 0024 가 그 위에 얹힌다. 이 제안의 pre-image 는 그 트리 기준이다 |
| 0024 → 0020 | 0020 의 pre-image 가 어긋난다. **이 순서로 쓰지 않는다** |

`tests/test_acp_ghost_unit.py::test_pre_image_hashes_match_this_tree` 가 이
사실을 실측으로 드러낸다 — 적용본에서 그 시험이 운다. **그것이 이 절이 있는
이유다.**

## 이 제안이 하지 **않는** 것

- `harness/validate.py` 를 고치지 않는다. `elif blocking` 가지는 이미 옳다 —
  닿을 수 없었을 뿐이고, 이 제안은 **닿게 만든다.**
- 네 축 앵커를 넓히지 않는다 (위 §semantics).
- `BLOCKING_SEVERITIES` 를 바꾸지 않는다. 무엇이 완료를 막는지는 그대로다.
- 이미 저장된 지적의 `resolved` 값을 소급해 되돌리지 않는다. 지난 auto-close 로
  닫힌 것들은 닫힌 채 남는다 — 되돌리면 그것이야말로 근거 없는 상태 변경이다.
  **무엇이 그렇게 닫혔는지는 각 리뷰 문서에 남아 있다.**
- 통째로 닫는 길을 다른 이름으로 남기지 않는다.
- **ACP-0020 의 기록된 해시를 고치지 않는다** (위 §적용하면 함께 움직이는 것).
