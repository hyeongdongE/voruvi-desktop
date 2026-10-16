# ACP-0029 — 그림이 표를 따라잡는다

상태: 적용됨
분류: 헌법 변경 1 hunk (`company/state.py`) +
      일반 변경 1 hunk (`tests/test_company_state_diagram.py`)
선행: ACP-0026 (적용됨)

## 왜

ACP-0026 이 `VALIDATION -> DISCOVERY` 간선을 `ALLOWED` 에 더했다. 그런데
같은 파일 위쪽의 docstring 그림은 그대로였다. 그림은 사람이 읽고 표는
코드가 읽는데, **둘이 어긋난 채로 아무도 울지 않았다.**

`company/ARCHITECTURE.md` 도 같은 상태였다 — 그림에 그 간선이 없었고, 판정
표에는 `MORE_RESEARCH` 가 "전이 없음. `VALIDATION` 에 머문다" 라고 적혀
있었다. **적용 뒤에는 사실이 아니다.** 그쪽은 헌법 파일이 아니라 이 제안서
없이 이미 고쳤다.

남은 것이 `company/state.py` 다.

## 무엇을 바꾸나

- 그림에 되돌아가는 길을 그린다. 화살표는 `VALIDATION` 위에서 나와
  `DISCOVERY` 로 내려간다.
- 아래 "명세에 없어 이 파일이 정한 것" 목록에 그 간선의 줄을 더한다 —
  **문을 여는 것은 판정**이고 판정 없이 돌아가는 길은 검증을 건너뛰는
  문이라는 것까지 적는다.
- `tests/test_company_state_diagram.py` 의 `KNOWN_GAPS` 를 비운다. 그 목록은
  "표에는 있는데 그림에 아직 없는 간선" 이고, 이 제안서가 마지막 한 줄을
  지운다.

### hunk

| hunk | 파일 | 헌법 | 내용 |
|---|---|---|---|
| A | `company/state.py` | **예** | docstring 그림 + 간선 설명 한 줄 |
| B | `tests/test_company_state_diagram.py` | 아니오 | `KNOWN_GAPS` 를 빈 dict 로 |

두 hunk 는 **함께** 적용해야 한다. A 만 적용하면 `KNOWN_GAPS` 에 이미 그려진
간선이 남아 `test_the_declared_lists_do_not_rot` 가 운다 (그 시험이 존재하는
이유다). B 만 적용하면 `test_every_allowed_edge_is_drawn_or_declared` 가
운다.

## pre-image sha256

실측 2026-09-05, 적용 전 트리.

```
2824b5fe3d0a0a4fc086a41fe666bbb8e1e197ce7d49a109094e9e2f44e3fe35  company/state.py
498f5f28ba77f9fd3efe399d6fef29e81a5e575aa2eb07620948b5bd70e76805  tests/test_company_state_diagram.py
```

## 적용

**사람만 적용한다.** 저장소 뿌리에서.

```bash
cd /srv/ai-company/repo
git apply --check evolution/proposals/ACP-0029-hunk-A-state-diagram.diff
git apply         evolution/proposals/ACP-0029-hunk-A-state-diagram.diff
git apply --check evolution/proposals/ACP-0029-hunk-B-close-the-gap.diff
git apply         evolution/proposals/ACP-0029-hunk-B-close-the-gap.diff
```

적용한 뒤 이 문서의 `상태:` 줄을 `적용됨` 으로 바꾼다.

## 재현

```bash
python -m unittest tests.test_company_state_diagram -v
python -m unittest discover -s tests -q
```

적용 전에도 후에도 초록이다. 다른 것은 `KNOWN_GAPS` 의 크기뿐이다 —
적용 전 1개, 적용 후 0개.

## 실측

`tests/test_company_state_diagram.py` 는 이 작업이 새로 만든 파수꾼이다.
그림과 표가 어긋나면 우는지 변이로 확인했다.

| 변이 | 결과 |
|---|---|
| 대조군 — 변이 없음 | **산다** (실험 유효) |
| 표에만 새 간선을 더한다 (`PIVOT -> VALIDATION`) | 죽는다 |
| 표에서 간선을 지운다 (그림에는 남는다) | 죽는다 |
| 그림에 없는 길을 그린다 (`KILLED -> IDEA`) | 죽는다 |
| 이미 그려진 간선을 목록에 남긴다 | 죽는다 |
| 갈래 이음줄에 없는 길을 매단다 (`├─▶ PIVOT ─▶ VALIDATION`) | 죽는다 |
| 갈래 이음줄에 없는 길을 매단다 (`└─▶ KILLED ─▶ IDEA`) | 죽는다 |
| 해석기가 아무것도 못 읽게 한다 | 죽는다 |
| 해석기가 표를 그대로 돌려준다 | 죽는다 |
| **그림 상자(`┌┐`/`▼`)만 지운다** | **산다** (아래 참고) |
| 산문 불릿만 지운다 | 죽는다 |

마지막 둘은 처음에 **살아남았다** (독립 리뷰 실측). 해석기가 갈래 이음줄에서
첫 이름만 담고 `continue` 로 줄의 나머지를 버렸기 때문이다 — 그 뒤에 없는
길을 매달면 조용히 통과했다. 가정이 아니라 실제로 쓰이는 모양이다:
`company/ARCHITECTURE.md` 가 이미 `├─▶ PIVOT ─▶ DISCOVERY` 로 쓴다. 그
`continue` 를 지워 갈래 줄도 사슬로 읽게 했다. 그 수정 **자체는 무해했다** —
당시(적용 전) `state.py` 에서 읽어 내는 간선 집합이 16개로 그대로였다.
**적용 뒤에는 17개**다 (이 제안서가 재진입 간선을 그리므로).


## 남는 것

- **세로줄로 잇는 간선 셋은 읽지 않는다** (`DESIGN_READY -> BUILDING`,
  `BUILDING -> BUILD_READY`, `LAUNCHED -> MEASURING`).
  `NOT_READ_VERTICALLY` 에 이유와 함께 적혀 있다. 아스키 아트를 끝까지
  해석하는 시험은 그림보다 먼저 낡는다 — 그래서 읽지 않는 것을 **적어 두는**
  쪽을 골랐다. 그 셋이 표에서 사라지면 `test_the_declared_lists_do_not_rot`
  가 운다.
- 해석 범위는 docstring **전체**다. 그림 아래 산문의 화살표
  (`PIVOT ─▶ DISCOVERY`, `SCALE ─▶ MEASURING`)도 "적혀 있다" 로 친다.
  사람에게 보이는 것이 목적이지 그림틀 안에 있는 것이 목적이 아니다.
- **그래서 `VALIDATION ─▶ DISCOVERY` 를 지키는 것은 그림 상자가 아니라
  산문 불릿 한 줄이다** (적용 후 실측):

  | 지운 것 | 파수꾼 |
  |---|---|
  | 그림 상자(`┌───┐` / `▼`)만 | **산다** |
  | 산문 불릿만 | 죽는다 |
  | 둘 다 | 죽는다 |

  위 두 선언("세로줄은 안 읽는다" + "docstring 전체를 읽는다")의 논리적
  귀결이고 고칠 것은 없다 — 상자가 사라져도 간선은 여전히 **적혀** 있다.
  적어 두는 이유는, 변이표의 "그림에 없는 길을 그린다 → 죽는다" 를
  "그림이 통째로 지켜진다" 로 읽지 않게 하기 위해서다. 상자가 조용히
  사라지는 것을 막고 싶으면 상자를 읽는 시험을 따로 두어야 한다.
- **`NOT_READ_VERTICALLY` 는 탈출구가 될 수 있다** (적용 후 독립 검증 실측).
  `ALLOWED` 에 없던 간선(예: `KILLED -> IDEA`)을 더하면서 그것을 이 목록에
  거짓 이유로 선언하면 파수꾼이 울지 않는다 —
  `test_the_declared_lists_do_not_rot` 는 "표에 있고 그림에 없다" 만 보고,
  `test_every_allowed_edge_is_drawn_or_declared` 는 선언된 것을 면제하기
  때문이다. 즉 **이 목록에 줄을 더하는 것은 그림에서 간선을 숨기는 일**이다.
  지금 3줄은 전부 진짜 세로줄이고 이유가 적혀 있다(검증됨). 여기 적는 이유는
  "표에만 있는 3개가 안전하게 선언돼 있다" 를 "선언 목록 자체가 안전하다" 로
  읽지 않게 하기 위해서다.
