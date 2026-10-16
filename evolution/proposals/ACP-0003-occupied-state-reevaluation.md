# ACP-0003 — 점유 상태 무재평가: 게이트는 전이에만 돌고 강등 경로가 없다

> **상태: 해결됨 (2026-08-21). 사람 승인은 필요하지 않았다.**
>
> 이 문서가 처음 작성될 때의 분류("lifecycle/state 의미 변경 — 자동 수정 금지")는
> **틀렸다.** Architecture Owner 의 지시로 Evidence 기반 재판정을 한 결과,
> M1b 는 lifecycle semantic 결함이 아니라 **observability 누락**이었다.
>
> **근거** — 세 가지가 이미 일관됐다: (1) 진입 차단 —
> `gates.FRESHNESS[(BUILD_READY, RELEASE_READY)]` 가 stale 진입을 막는다,
> (2) 회복 경로 — 재적재+재수집으로 lineage 가 갱신되며 **상태 변경이 필요 없다**,
> (3) 개정 경로 — `ITERATING → PRODUCT_READY` 루프백이 이미 있다.
> 상태 라벨은 "전이 시점의 사실" 을 정확히 기록하며 그 기록은 거짓이 아니다.
> 빠진 것은 **"지금도 그 조건을 만족하는가" 를 묻는 경로** 하나뿐이었고,
> `gates.evaluate()` 는 이미 부작용 없는 순수 조회였는데 아무도 점유 상태에
> 대해 그것을 부르지 않았다.
>
> **적용된 해결** — task #83: `gates.revalidate(conn, project_id)`.
> `evaluate()` 와 판정 본문(`_judge`)을 **공유**하고 전이 허용 검사만 건너뛴다.
> 상태 기계·게이트·간선·authority 전부 무변경, 강등 경로 없음, 부작용 없음.
> task #84 가 노출을 모든 읽기 표면으로 넓히고 모순되는 안내를 바로잡는다.
>
> 아래 §제안 의 (A)~(D) 는 **채택되지 않았다** — 기록으로만 남긴다.
> 그중 (C) 의 읽기 전용 변형이 실제로 채택된 것과 가장 가깝지만, 실제 해결은
> 표시 층이 아니라 **판정 층의 재사용**이었다.

**원래 분류(폐기): Company lifecycle/state 의미 변경 — 자동 수정 금지 영역.**

독립 architecture audit (2026-08-21, `_workspace/reviews/architecture-audit-v1.md`) 의
**M1b (major)** 를 사람 결정 사안으로 올리는 문서다.

## 실측된 문제

`company/gates.py` 의 게이트는 **전이 시점에만** 돈다. 한 번 들어간 상태를
다시 심사하는 경로도, 강등(demotion) 간선도 없다 (`company/state.py` 의
ALLOWED 는 전부 전진 간선이다).

그 결과, 지금 이 순간 운영 DB 에서:

```
project 3  state = RELEASE_READY
  근거였던 EngineeringResult-720de596cf2a 는 옛 명세(지문 338987fc3e2c)의 산물
  현재 명세 지문은 58142d68347f — freshness 게이트가 이미 stale 로 판정한다
```

즉 **"RELEASE_READY" 라는 라벨이 지금은 거짓이다.** 출시 자체는 막혀 있다 —
`RELEASE_READY → LAUNCHED` 게이트가 freshness + 사람 승인에서 실측으로
BLOCKED 다 (감사가 재확인). 위험은 "출시됨"이 아니라 **상태 표시가 사실과
어긋나는 것**이고, 사람이 그 라벨을 믿고 다른 결정을 내릴 수 있다는 점이다.

## 왜 에이전트가 고치지 않았나

가능한 해법이 전부 **state machine 의 의미**를 건드린다:

| 해법 | 바뀌는 의미 |
|---|---|
| (A) 강등 간선 추가 (`RELEASE_READY → BUILDING` 등) | 상태 그래프 자체. "전진만 있는 lifecycle" 이라는 현 설계의 핵심 |
| (B) 점유 상태 재평가 훅 (stale 감지 시 자동 강등/플래그) | 게이트의 실행 시점 의미 ("전이 시에만") |
| (C) 상태에 `valid/stale` 부가 라벨 (전이는 그대로, 표시만) | 상태의 단일성. "상태 = 한 값" 계약 |
| (D) 사람의 `correct` 기록으로 사실만 남긴다 (현 도구로 가능) | 의미 변경 없음. 라벨은 그대로 거짓 |

(A)~(C) 는 §3-1 (Company lifecycle/state 의미) 이므로 사람 결정이다.
(D) 는 지금도 가능하지만 라벨 문제를 풀지 못한다.

## 제안 (사람이 고를 것)

**단기 (지금)**: (D) — `python -m company` 의 correction 기록으로
"RELEASE_READY 는 옛 명세 기준" 을 남기고, **production release 를 승인하지
않는다** (게이트가 어차피 막는다). Phase B 재적재·재수집이 완료되면 새
EngineeringResult 가 라벨을 다시 참으로 만든다.

**중기 (Phase B 이전 결정 권장)**: (C) 의 읽기 전용 변형 —
`company status`/`run_report` 가 상태를 보여줄 때 **현재 게이트 기준
재평가 결과를 함께 표시** (상태는 바꾸지 않고 "RELEASE_READY (stale)" 로
읽기만). 상태 기계 무변경, 게이트 의미 무변경, 표시 층만. 이것이라면
"판정 로직 재사용 + 읽기 전용" 이라 가장 작다. 단 이것도 상태 **표시**의
의미가 바뀌므로 사람 승인 후 진행한다.

## 이 문서가 없으면

다음 세션이 `project 3: RELEASE_READY` 를 보고 출시 가능 상태로 오독할 수
있다. `PROJECT_HANDOFF.md` 의 "승인하지 마라" 경고와 freshness 게이트가
이중으로 막고 있지만, 라벨 자체의 결함은 기록으로 남긴다.
