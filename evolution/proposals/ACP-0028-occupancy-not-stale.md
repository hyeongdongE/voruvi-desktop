# ACP-0028 — 시킨 일을 한 프로젝트가 "낡음" 으로 뜨지 않는다

상태: 적용됨
분류: 헌법 변경 1 hunk (`company/gates.py`) +
      일반 변경 1 hunk (`company/db.py`)
선행: ACP-0026 (적용됨), ACP-0027 (적용됨)

## 왜

ACP-0026 이 `MORE_RESEARCH` 판정 뒤 다시 조사하러 돌아가는 문을 열었다.
그 문의 진입 조건 하나는 "이 판정으로는 아직 다시 조사하지 않았다" 이다 —
보고서가 **지금** 조사 위에 서 있어야 지날 수 있다.

그런데 그 조건은 들어온 **뒤에 일부러 거짓이 된다.** 돌아가서 실제로 다시
조사하면 새 `OpportunityBrief` 가 생기고, 보고서가 선 조사는 옛것이 된다.
점유 재판정(`gates.revalidate`)은 그 조건을 다시 묻는다. 그래서

> **시킨 일을 한 것이 낡음의 원인이 된다.**

**ACP-0027 이 적용된 뒤 이유가 하나 더 늘었다.** 0027 은 소진 판정(5c)을
`_judge` 안에 두었고 `revalidate` 도 그 함수를 쓴다. 정당하게 들어온
프로젝트에는 영수증이 **반드시** 있으므로, 점유 재판정에서 그것을 다시 물으면
"제대로 들어왔다" 가 곧 "낡았다" 가 된다. 즉 지금 정당한 loop 는 **두 가지**
이유로 낡음이다 (rebase 중 실측):

```
! 이 판정으로는 이미 다시 조사했다 — 보고서가 선 조사는 [옛 brief] …
! 이 권한은 이미 썼다 — [DecisionRecord, ValidationReport] 로 이 간선을 …
```

실측(고치기 전), 정당하게 재진입해 재조사한 프로젝트:

```
CLI status : #1 재조사 [DISCOVERY] (낡음) 라벨은 DISCOVERY 이지만 지금은
             그 조건을 만족하지 않는다: 이 판정으로는 이미 다시 조사했다 …
revalidate : ok = False
run_report : label_check.ok = False
```

세 층 모두 `gates.revalidate` 를 부른다 (`company/cli.py` ·
`company/lifecycle.py` · `company/run_report.py`). 그래서 한 곳이 틀리면
세 곳이 함께 틀린다.

늘 울리는 경보는 아무도 읽지 않는다. `revalidate` 가 존재하는 이유가
"라벨을 읽는 사람이 알 방법이 없었다" 였는데, 정상 동작에 대고 울면 그
장치 자체가 무력해진다.

## 무엇을 바꾸나

**표시만 고친다. 문은 넓히지 않는다.**

- `gates.CONSUMED_AT_ENTRY` — 들어올 때 한 번 판정하고 마는 간선을 한 곳에
  선언한다. 지금은 `(VALIDATION, DISCOVERY)` 하나다.
- `gates.revalidate` 는 `_judge(..., occupying=True)` 로 부른다. 그 간선에서
  **점유 재판정에서만** 묻지 않는 것이 둘이다 — 5단계 품질 판정과 5c 소진
  판정. 조건은 하나(`spent_at_entry`)로 계산해 두 곳이 갈라지지 않게 한다.
- **빼 주는 것은 그 문을 실제로 통과한 기록이 있을 때뿐이다** —
  `db.entry_was_authorized` 가 `gate_results` 에서 그 간선의 **통과한** 줄을
  찾는다. 없으면(기록이 없던 시절의 것, 판정을 거치지 않은 것, 통과 기록이
  지워진 것) 예전처럼 낡음으로 뜬다.
- `evaluate()` 는 **손대지 않는다.** 문을 지나려면 여전히 그 조건을 만족해야
  하고, ACP-0027 의 일회성 판정도 그대로 걸린다. `_judge` 의 기본값이
  `occupying=False` 라서 전이 경로의 동작이 글자 하나도 바뀌지 않는다 —
  5c 를 전이에서까지 빼는 변이는 `tests/test_acp_0027` 이 잡는다(실측).

### hunk

| hunk | 파일 | 헌법 | 내용 |
|---|---|---|---|
| A | `company/db.py` | 아니오 | `entry_was_authorized` — 그 간선을 통과한 기록이 있는가 |
| B | `company/gates.py` | **예** | `CONSUMED_AT_ENTRY` 선언 + `_judge(occupying=)` + `revalidate` 가 그것을 켠다 |

## pre-image sha256

실측 2026-09-06, **ACP-0027 이 적용된 트리** 기준으로 다시 떴다.

```
0abbe67d1d27667235c6c2f30b09339cce7372163118c1ec0a63400e063169fc  company/db.py
f0524b88e0b4dbf1f2305875119ced22d2331c3dbac7e82c262b70a3294881ad  company/gates.py
```

## 적용

**사람만 적용한다.** 저장소 뿌리에서, 이 순서로 (B 가 A 의 함수를 부른다).

```bash
cd /srv/ai-company/repo
git apply --check evolution/proposals/ACP-0028-hunk-A-authorized-entry.diff
git apply         evolution/proposals/ACP-0028-hunk-A-authorized-entry.diff
git apply --check evolution/proposals/ACP-0028-hunk-B-occupancy-judgement.diff
git apply         evolution/proposals/ACP-0028-hunk-B-occupancy-judgement.diff
```

적용한 뒤 이 문서의 `상태:` 줄을 `적용됨` 으로 바꾼다.
`tests/test_acp_0028.py::ProposalArtifactsTest` 가 그것을 확인한다.

ACP-0027 이 이미 적용돼 있으므로 그때 깨졌던 `tests/test_acp_0027` 5건 문제는
**생기지 않는다** — 이 제안서는 0027 적용본 위에서 뜬 것이다.

## 재현

적용 전과 후에 **같은 명령**이다.

```bash
python -m unittest tests.test_acp_0028 -v
python -m unittest discover -s tests -q
```

`OccupancyRuntimeTest` 는 미적용 트리에서는 복사본에 두 hunk 를 적용해,
적용본에서는 이 트리에서 그대로 **실제 lifecycle** 을 돈다. **어느 쪽에서도
`skipTest` 되지 않는다** — ACP-0026 의 시험이 적용본에서 핵심 검사를 전부
건너뛴 것을 되풀이하지 않기 위해서다.

## 실측

같은 탐침을 고치기 전/후에 돌렸다. 바뀐 것은 **정당한 프로젝트 네 줄뿐**
이다 (loop 세 층 + 두 프로젝트 중 정당한 A).

| | 고치기 전 | 고친 뒤 |
|---|---|---|
| 정당한 loop — `revalidate` | 낡음 | **조용함** |
| 정당한 loop — CLI status | 낡음 | **조용함** |
| 정당한 loop — run_report | 낡음 | **조용함** |
| legacy (판정 기록 없음) | 낡음 | 낡음 |
| 위조 (통과 기록 없음) | 낡음 | 낡음 |
| 거부만 당한 시도 (실패 줄만 있음) | 낡음 | 낡음 |
| 다른 간선 (`PRODUCT_READY`, 새 보고서) | 낡음 | 낡음 |
| 두 프로젝트 — 정당한 A | 낡음 | **조용함** |
| 두 프로젝트 — 거부만 당한 B | 낡음 | 낡음 |
| 사람 승인을 지운 `LAUNCHED` | 낡음 | 낡음 |
| 전이 판정 replay | 거부 | 거부 |

### 변이

| 변이 | 결과 |
|---|---|
| 대조군 — 변이 없음 | **산다** (실험 유효) |
| `entry_was_authorized` 를 항상 참으로 | 죽는다 |
| `entry_was_authorized` 에서 `ok = 1` 조건을 뺀다 | 죽는다 |
| `CONSUMED_AT_ENTRY` 를 비운다 | 죽는다 |
| `occupying` 갈래를 `evaluate` 에도 켠다 | 죽는다 |
| 간선 짝을 무시하고 전부 빼 준다 | 죽는다 |
| 조회에서 `project_id` 를 뺀다 (통과 기록이 샌다) | 죽는다 |
| 점유 재판정에서 사람 승인 검사를 끈다 | 죽는다 |
| 면제에서 **통과 기록 확인**을 뺀다 | 죽는다 |
| **5c 면제를 되돌린다** (점유에서도 다시 묻는다) | 죽는다 |
| 5c 를 **전이에서까지** 뺀다 | 0028 에서는 산다 / **`test_acp_0027` 이 죽인다** |

**이 중 넷은 처음 재었을 때 살아남았다** (둘은 재측정이, 둘은 독립 리뷰가
찾았다). 넷 다 원인이 같다 — 탐침이 그 경우를 아예 만들지 않았다.

| 살아남았던 변이 | 탐침에 없던 것 |
|---|---|
| `ok = 1` 을 안 본다 | 통과 줄을 **지우는** 위조만 있었다. 거부 줄만 남은 경우가 없었다 |
| 간선 짝을 무시한다 | 다른 간선의 점유 재판정을 하나도 재지 않았다 |
| `project_id` 를 뺀다 | 모든 경우가 **프로젝트 하나짜리** 저장소였다 (`project_id` 가 늘 1) |
| 사람 승인 검사를 끈다 | 승인이 필요한 상태를 점유한 프로젝트가 없었다 |

특히 "간선 짝 무시" 는 **정당하게 들어온 모든 상태의 낡음 판정을 조용히
없애는** 변이다 — 잡히지 않으면 이 제안서가 고치려던 것보다 큰 것을 부순다.

## 남는 것

- **전이 기록까지 지운 위조는 이 판정에 걸리지 않는다.** `_entered_from` 이
  `None` 이 되어 (출발, 목표) 로 키잉된 검사가 애초에 걸리지 않기 때문이다.
  **고치기 전에도 그랬다**(실측) — 이 제안서가 만든 구멍이 아니고, 여기서
  고치지도 않는다. 적어 두는 것은, 위 표의 "위조 → 낡음" 을 "모든 위조가
  잡힌다" 로 읽지 않게 하기 위해서다.
- 소비되는 간선은 하나뿐이다. 늘면 `CONSUMED_AT_ENTRY` 에 더한다.
- **탐침이 아직 못 지키는 자리 둘** (적용 후 독립 검증 실측). 지금 코드의
  결함은 아니지만, 다음 변경 때 이 자리를 지키는 시험이 없다:
  - `entry_was_authorized` 의 조회에서 **`to_state` 만** 뺀 변이가 살아남는다.
    그러면 `VALIDATION` 에서 나가는 아무 통과 기록(예:
    `VALIDATION -> PRODUCT_READY`)으로도 면제가 나간다. 대칭인 `from_state`
    를 뺀 변이는 죽는다 — 탐침의 위조 사례가 `(VALIDATION, DISCOVERY)` 행만
    지우기 때문이다.
  - 면제를 **2·3단계(요구 Artifact 존재·계약)까지** 넓힌 변이가 살아남는다.
    그 간선의 필수 artifact 를 지우거나 깨뜨리는 탐침 줄이 없다.
  - (`5b` freshness 까지 끄는 변이도 살지만 `FRESHNESS` 에 그 간선 키가 없어
    **관측적 동치**다 — 구멍이 아니다.)
- **면제가 그 간선의 판정자를 통째로 끈다.**
  `_more_research_reentry_problems` 의 세 검사 중 들어온 뒤 스스로 거짓이
  되는 것은 셋째(보고서가 선 조사)뿐인데, 첫째('더 알아본다' 판정인가)와
  둘째(그 판정이 지금 보고서에서 나왔는가)까지 점유 재판정에서 침묵한다
  (독립 리뷰 실측). 부서 API 로는 그 상태에 도달하지 않는다 —
  `ValidationReport` 는 `VALIDATION` 에서만 만들어지고, 그 밖에서 부르면
  `LeadError` 로 거부된다. **좁히지 않고 이대로 두었다.** 셋째만 빼려면
  판정자가 "무엇이 소비되는 검사인지" 를 스스로 말해야 하는데, 그것은 이
  제안서가 고치려는 것보다 큰 변경이다. 여기 적어 두는 것은, 이 면제를
  "셋째 검사만 꺼진다" 로 읽지 않게 하기 위해서다. 같은 이유로 **그 아래
  "필요 Artifact 를 못 읽으면 낡음" 블록도 함께 꺼진다** — `judge` 를
  `None` 으로 두면 그 간선에 대해 그 블록이 통째로 건너뛰어진다 (독립 리뷰
  지적).
- **ACP-0027 과의 충돌은 해소됐다.** 예전 판은 둘 다 `company/gates.py` 의 같은
  자리(`from . import ...` 줄)를 건드려 어느 순서로도 `patch does not apply`
  였다. **ACP-0027 이 먼저 적용됐고, 이 제안서는 그 트리에서 다시 떴다** —
  0027 이 이미 `db` 를 import 하고 `CONSUMES`·`SPENT_BY`·5c 단계를 갖고 있으므로
  이 hunk 들은 그 위에 겹치지 않게 얹힌다. `git apply --check` 두 개 모두 통과
  (실측 2026-09-06).
- **두 규칙은 서로 다른 층이다.** 0027 은 **전이**(문)를, 이것은 **표시**(라벨)를
  다룬다. `_judge` 의 `occupying` 기본값이 `False` 이고 `evaluate` 는 그 인자를
  넘기지 않으므로 **전이 경로는 글자 하나도 바뀌지 않는다** — 0027 이 더한 5c
  소진 판정도 문에서는 그대로 돈다. 면제가 걸리는 것은 **점유 재판정에서만**,
  그 간선의 `QUALITY` 판정과 **5c 소진 판정 둘 다**이다.
