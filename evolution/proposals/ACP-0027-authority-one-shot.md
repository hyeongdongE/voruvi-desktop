# ACP-0027 — 한 번 쓴 권한은 다시 쓰지 못한다

상태: 적용됨
분류: 헌법 변경 2 hunk (`company/gates.py`, `harness/state_digest.py`) +
      일반 변경 4 hunk (`company/db.py`, `company/orchestrator.py`,
      `company/snapshot.py`, `tests/test_company_cli.py`)
선행: ACP-0026 (적용됨)

## 왜

ACP-0026 은 `MORE_RESEARCH` 판정 뒤 `VALIDATION -> DISCOVERY` 로 돌아가는 문을
열었다. 그 문의 "한 번만" 은 **결과**로 정의돼 있었다 — 판정이 지금 보고서의
것이고, 보고서가 지금 brief 위에 서 있는가. 즉 *다시 조사했는가* 를 본다.

그런데 재조사는 되돌아간 **뒤에** 일어난다. 그래서 돌아간 다음 아무것도 하지
않고 `VALIDATION` 으로 되짚어 오면, 판정도 보고서도 brief 도 그대로다 — 조건이
셋 다 다시 참이다. 적용본에서 실측한 결과 같은
`DecisionRecord-f04ed2d27f07` / `ValidationReport-1504302f4194` 로 **6회**
왕복했다. 검증을 건너뛰는 문이 사실상 열려 있다.

소진을 **효과**(새 조사가 생겼는가)로 정의한 것이 원인이다. 소진은
**사용**으로 정의해야 한다.

### 기존 기록으로는 증명할 수 없다 (실측)

`project_transitions` 와 `gate_results` 두 표의 열을 전부 봤다.

| 표 | 열 | 권한 id 가 있나 |
|---|---|---|
| `project_transitions` | id, project_id, from_state, to_state, actor, note, created_at | 없다 |
| `gate_results` | id, project_id, from_state, to_state, ok, reasons, created_at | 없다 |

둘 다 **어떤 artifact 가 그 전이를 허가했는지 남기지 않는다.** 그래서 journal
만으로는 "이 권한이 이미 쓰였다" 를 구조로 증명할 수 없다. 전이 횟수를 세는
것은 대용물이지 증명이 아니다 — 다른 권한으로 지나간 전이와 구별하지 못한다.

따라서 **최소한의 durable consumption record** 를 만든다.

## 무엇을 바꾸나

새 표 `authority_receipts` 하나. 통과한 전이가 **무슨 권한으로** 지나갔는지
id 로 적는다. 게이트는 그 영수증을 보고 같은 권한의 두 번째 사용을 막는다.

- **판정 근거는 구조화된 id 뿐이다.** 시각도, 문장도, artifact 생성 순서도
  보지 않는다 (`db.authority_used` 는 id 목록의 정확한 일치만 본다).
- **쌍 전체만 보면 부족하다.** 판정 한 장을 다시 찍으면 쌍이 달라져 새 권한이
  된다 — 제약받는 당사자가 `company decide` 한 번으로 문을 다시 연다. 실측:
  재검증 없이 `decide` 만 다시 불러 **8/8 통과**했고 보고서는 그대로였다.
  그래서 `gates.SPENT_BY` 가 그 권한에서 **한 번 쓰면 끝인** artifact 를
  따로 정한다 — 이 간선에서는 `ValidationReport` 다. 같은 보고서로는 판정을
  몇 장 찍어도 다시 못 간다. 이로써 게이트가 뱉는 "다시 가려면 새로 검증하고
  새로 판정해야 한다" 가 **참인 문장**이 된다.
- **막힌 시도는 쓴 것이 아니다.** 영수증은 `transition()` 이 성공한 뒤에만
  남는다.
- **durable 하다.** SQLite 표이므로 프로세스를 다시 띄워도 남는다.
- 소진 간선은 `gates.CONSUMES` 한 곳에 선언한다. 지금은
  `(VALIDATION, DISCOVERY)` 하나뿐이고, 시험이 그 목록을 센다.
- 게이트 수(`len(gates.QUALITY)`)는 **8 그대로다.** 새 게이트가 아니라 기존
  전이 판정에 붙는 단계(5c)다.

### hunk

| hunk | 파일 | 헌법 | 내용 |
|---|---|---|---|
| A | `company/db.py` | 아니오 | `authority_receipts` 표 + `latest_artifact_id` · `authority_pair` · `record_authority` · `authority_used` · `authority_component_used`, 그리고 `rows()` 허용 목록 |
| B | `harness/state_digest.py` | **예** | 새 표를 **세는 표**로 선언 |
| C | `company/gates.py` | **예** | `CONSUMES` · `SPENT_BY` 선언 + `evaluate()` 5c 단계 (5b 뒤) |
| D | `company/orchestrator.py` | 아니오 | 통과한 전이에 영수증을 남긴다 |
| E | `company/snapshot.py` | 아니오 | 영수증을 스냅샷에 담는다 (`FORMAT_VERSION` 1 → 2) |
| F | `tests/test_company_cli.py` | 아니오 | 왕복 붙박이에 영수증 한 줄을 심는다 |

hunk E 가 없으면 **`export` → 빈 DB 에 `restore` 가 소진을 지운다** — artifact
와 전이는 복원되는데 영수증만 사라져서 같은 권한 쌍이
`VALIDATION -> DISCOVERY` 를 다시 연다 (독립 리뷰 실측). 기존 스냅샷 시험은
표 목록을 자기 자신과 비교하므로(`tests/test_company_cli.py`) 이 누락을 잡지
못한다. `FORMAT_VERSION` 은 "담는 표가 바뀌면 올린다" 는 그 파일의 규칙에
따라 올린다.

hunk B 는 `StateStoreCoverageTest` 가 요구한다 — 선언하지 않으면 그 시험이
깨진다(실측). 영수증을 **세는 쪽**에 넣은 이유는 `finding_resolutions` 와
같다: 사용은 사건이고, 세지 않으면 상태 요약이 그 사건을 못 본다. 통과한
전이에만 쌓이므로 "늘 울리는 경보" 가 되지 않는다.

## pre-image sha256

실측 2026-09-05, 적용 전 트리.

```
944100e6663b333d8416a4e677ccaf8ba37e839049ddd40744474bcc22574050  company/db.py
8e649c34f42f8bd5f1eb2b683603535cd2429c48f82cc1347393512c90793af2  harness/state_digest.py
cebce9c25f9d8905b3ce61e74810ba121c2e16d7f90b3ef1975e7317077127bb  company/gates.py
6d86940bc010eb365e421cd857c90714553fb31f0dce0c95d35bf32e8b6b59ac  company/orchestrator.py
6572d3742ad62e861b93f335e24c7e39dd9baac2d82de7c946ce9d7804540085  company/snapshot.py
09007b8c92ffa264588f964d1b618cac08aac8de035fca03f113ba8f4e7e486e  tests/test_company_cli.py
```

## 적용

**사람만 적용한다.** 저장소 뿌리에서, 이 순서로.

```bash
cd /srv/ai-company/repo
git apply --check evolution/proposals/ACP-0027-hunk-A-receipt-store.diff
git apply         evolution/proposals/ACP-0027-hunk-A-receipt-store.diff
git apply --check evolution/proposals/ACP-0027-hunk-B-digest-coverage.diff
git apply         evolution/proposals/ACP-0027-hunk-B-digest-coverage.diff
git apply --check evolution/proposals/ACP-0027-hunk-C-gate-rule.diff
git apply         evolution/proposals/ACP-0027-hunk-C-gate-rule.diff
git apply --check evolution/proposals/ACP-0027-hunk-D-record-on-transition.diff
git apply         evolution/proposals/ACP-0027-hunk-D-record-on-transition.diff
git apply --check evolution/proposals/ACP-0027-hunk-E-snapshot-coverage.diff
git apply         evolution/proposals/ACP-0027-hunk-E-snapshot-coverage.diff
git apply --check evolution/proposals/ACP-0027-hunk-F-roundtrip-fixture.diff
git apply         evolution/proposals/ACP-0027-hunk-F-roundtrip-fixture.diff
```

적용한 뒤 이 문서의 `상태:` 줄을 `적용됨` 으로 바꾼다.
`tests/test_acp_0027.py::ProposalArtifactsTest` 가 그것을 확인한다.

순서가 중요한 곳은 A → C · D 뿐이다 (C 와 D 가 A 의 함수를 부른다). B · E · F
는 독립이지만 A 뒤에 두어야 표가 있는 상태에서 세는 시험이 돈다.

hunk F 가 필요한 이유: `RoundTripTest` 는 `snapshot.TABLES` 의 **모든** 표가
복원 뒤 비어 있지 않기를 요구한다. 그 붙박이는 `VALIDATION` 까지만 가고
판정도 `proceed` 라 소진 간선을 타지 않으므로 영수증이 없다.

검토한 대안 셋:

1. 붙박이의 판정을 `iterate` 로 바꿔 진짜 소진 전이를 태운다 — 그 붙박이를
   쓰는 **다른 시험들의 전제**가 흔들린다.
2. 그 표만 비어 있음 검사에서 뺀다 — 파수꾼을 깎는다.
3. **붙박이의 `setUp` 에만 영수증 한 줄을 심는다** — 파수꾼을 그대로 두고
   그 붙박이 밖으로 영향이 나가지 않는다. `record_department_run` ·
   `record_approval` 을 직접 부르는 그 붙박이의 방식과 같다.

3번을 골랐다 (독립 리뷰가 짚은 더 싼 대안이다). **진짜 영수증이 왕복하는지는**
`tests/test_acp_0027.py` 가 실제 lifecycle 로 잰다 (`F 담겼나` · `F 복원후` ·
`F 복원본`).

## 재현

적용 전:

```bash
python -m unittest tests.test_acp_0027 -v
```

`OneShotRuntimeTest` 가 복사본에 6 hunk 를 적용해 실제 lifecycle 을 돌린다.
`TheHoleIsRealTest` 는 이 트리에서 같은 권한이 두 번 지나가는 것을 보인다.

적용 후: **같은 명령**이다. `OneShotRuntimeTest` 는 이제 이 트리에서 그대로
돌고, `TheHoleIsRealTest` 의 기대가 "거부" 로 뒤집힌다. **어느 쪽에서도
runtime 시험이 `skipTest` 되지 않는다** — ACP-0026 의 시험이 적용본에서 핵심
검사를 전부 건너뛴 것을 되풀이하지 않기 위해서다.

전체:

```bash
python -m unittest discover -s tests -q
```

## 실측

적용 트리 복사본, 실제 lifecycle:

**프로세스를 실제로 나눈다.** 1번이 권한을 한 번 쓰고 죽고, 2번이 그 파일만
가지고 판정한다. 1번의 **마지막 쓰기가 그 전이**다 — 뒤에 다른 전이를 두면
그 전이의 `commit` 이 영수증을 대신 흘려보내서, 영수증이 스스로 커밋하지
않아도 남아 있는 것처럼 보인다 (변이 실측).

```
1번:  권한-id: True      (DecisionRecord-… / ValidationReport-… 두 id)
      A 첫사용: True     그리고 죽는다

2번:  D 재개후: True     새 프로세스가 파일에서 영수증을 읽는다
      B 두번째: 거부 True ("이 권한은 이미 썼다")
      E 뒷자리다름: False 쌍의 뒷자리가 다르면 다른 권한이다
      E 다른간선: False   다른 간선의 영수증은 이 간선의 것이 아니다
      E 다른프로젝트: False        남의 영수증은 이 프로젝트의 것이 아니다
      E 다른프로젝트-구성요소: False
      F 담겼나: True     스냅샷이 영수증을 담는다
      F 복원후: True     복원한 저장소에도 소진이 남는다
      F 복원본: 거부      복원본에서도 같은 권한은 열리지 않는다
      G 판정만-새권한: True  판정을 다시 찍으면 쌍은 달라진다
      G 보고서-그대로: True  하지만 재검증은 하지 않았다
      G 판정만: 거부      **그래서 문이 열리지 않는다**
      H 판정-옛것: 거부   보고서만 새것이면 아직 막힌다
      H 영수증-그대로: True  **막힌 시도는 권한을 태우지 않는다**
      C 새권한: True     새 보고서 + 새 판정
      C 재허용: True
```

### 변이 (`OneShotRuntimeTest`, 적용 트리 복사본)

| 변이 | 결과 |
|---|---|
| 대조군 — 변이 없음 | **산다** (실험 유효) |
| 게이트 5c 를 없앤다 | 죽는다 |
| 영수증을 남기지 않는다 | 죽는다 |
| 영수증을 `commit` 하지 않는다 | 죽는다 |
| 권한을 id 가 아니라 **개수**로 본다 | 죽는다 |
| 쌍이 아니라 **첫 id 만** 본다 | 죽는다 |
| **간선을 무시**한다 | 죽는다 |
| **프로젝트를 무시**한다 (쌍 조회) | 죽는다 |
| **프로젝트를 무시**한다 (구성요소 조회) | 죽는다 |
| 영수증을 **메모리에만** 둔다 (표에 0줄) | 죽는다 |
| 영수증에 소진 artifact **하나만** 적는다 | 죽는다 |
| `latest_artifact_id` 가 **가장 오래된** 것을 고른다 | 죽는다 |
| 영수증의 **간선을 뒤집어** 기록한다 | 죽는다 |
| 게이트가 **남의 프로젝트** 영수증을 본다 | 죽는다 |
| **스냅샷이** 영수증을 빠뜨린다 | 죽는다 |
| **`SPENT_BY` 규칙을 없앤다** (판정만 다시 찍으면 통과) | 죽는다 |
| **막힌 시도에서도** 영수증을 태운다 | 죽는다 |
| `rows()` 허용 목록에서 뺀다 | **산다** (아래 참고) |

이 중 여덟은 앞선 판에서 **살아남았던** 것들이다 (독립 리뷰가 여섯, 재측정이
둘을 찾았다). 시험이 실제 두 프로세스로 갈라지고, 영수증 가게에 값을 직접
묻고, `export -> restore` 를 한 바퀴 돌리고, 판정만 다시 찍어 본 뒤에야
죽는다.

마지막 줄은 `OneShotRuntimeTest` 가 그 경로를 지나지 않아서 산다. 그 자리를
지키는 것은 **다른 파수꾼**이다 — 같은 변이를 `RoundTripTest` 에 대고 재면
죽는다(실측: 대조군 산다 / 변이 죽는다). 여기 적는 이유는, 한 시험이 초록인
것이 "모든 줄이 그 시험에 걸려 있다" 는 뜻은 아니기 때문이다.

전체 스위트가 새 표를 세 번 붙잡았다. `StateStoreCoverageTest` 는 세는 표
목록에(hunk B), `RoundTripTest.test_every_table_survives_the_move` 는 먼저
붙박이에 영수증이 없다고(hunk F), 이어서 `db.rows()` 허용 목록에 없다고
(hunk A) 울었다. 셋 다 고친 뒤 적용 트리에 남은 실패는 복사본이라서 생기는
git 관련 3건
(`test_the_project_inputs_are_tracked_by_git`, `test_head_commit_is_a_real_hash`,
`test_isolation_is_available`)뿐이다.

## 남는 것

- 소진 간선은 `(VALIDATION, DISCOVERY)` 하나다. 다른 간선도 한 번만 지나가야
  한다면 `CONSUMES` 에 더한다 — 시험이 그 목록의 크기를 센다.
- `latest_artifact_id` 는 **가장 최근** artifact 를 권한으로 본다. 게이트가
  판정에 쓰는 payload 와 같은 선택 규칙이다. 이 규칙이 바뀌면 두 곳을 함께
  고쳐야 한다.
- **아직 시험이 잡지 못하는 변이들** (적용 후 독립 검증 실측, 전부 minor).
  **고치지 않았다.** 여기 적는 이유는, 시험이 초록이라는 사실이 "이 줄들도
  잡힌다" 는 뜻은 아니기 때문이다.
  - *구성요소 조회에서 `json.loads` 만 뺀다* (`artifact_id in row["authority"]`
    — 파싱된 배열의 원소가 아니라 **JSON 문자열 조각**으로 본다). 탐침이
    구성요소 조회를 언제나 **완전한 id** 로만 부르기 때문에 살아남는다.
    한 id 가 다른 id 의 부분문자열일 때만 어긋나고 그때도 **과차단** 쪽이라
    문을 여는 방향은 아니다. 더 거친 조각 변이(형 접두사만 비교)는 죽는다.
  - *두 조회에서 `from_state` 만 뺀다* — 탐침의 `E 다른간선` 이 `to_state` 만
    다르게 재기 때문에 살아남는다. 지금은 `CONSUMES` 간선이 하나뿐이라
    무해하지만, **두 번째 간선을 더하는 순간 이 자리를 지키는 시험이 없다.**
    `CONSUMES` 를 늘리기 전에 `from_state` 를 구별하는 탐침 줄을 먼저 넣어라.
  - *구성요소 조회가 가장 최근 영수증 한 줄만 본다* / *`authority_pair` 가
    `all()` 대신 `any()`* / *영수증의 id 목록을 정렬해서 넣는다* — 현 설정에서
    관측적으로 동치다(불완전한 짝은 앞 단계에서 이미 막히고, 최신 영수증에
    최신 보고서가 들어 있다).
