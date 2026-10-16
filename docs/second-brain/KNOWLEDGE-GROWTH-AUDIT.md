# Knowledge Growth Audit — Phase 0 baseline (2026-09-26)

질문: **회사가 일할수록 지식이 실제로 쌓이는가?** 답: **아니다.**

재현: `python -m company knowledge growth` (읽기 전용, `knowledge/growth.py`).
원자료: `docs/evidence/knowledge-growth-audit-2026-09-26.json`.

## 측정값

| | 값 |
|---|---|
| Wiki note | 29 (canonical 28 · superseded 1) |
| Raw source | 2 |
| Candidate | 72 (PROMOTED 40 · CANDIDATE 32 · VALIDATED 0 · REJECTED 0) |
| Revision | 47 — **전부 2026-09-22**, 마지막 13:24 UTC |
| Task | 186 (COMPLETED 102 · BLOCKED 19 · READY 52 · PLANNED 12 · REVIEWING 1) |
| Evidence 를 낸 Task | 108 (58%) |
| Knowledge 를 쓴 Task | **0** |
| Knowledge 승격을 낸 Task | **0** |
| Harness Long-Term Memory | 9 (최근 30일 신규 0) |

| 창 | Task 완료 | Task BLOCKED | Evidence | Checkpoint | Knowledge revision |
|---|---|---|---|---|---|
| 7일 | 1 | 4 | 59 | 92 | 47 (전부 09-22) |
| 30일 | 30 | 15 | 70 | 113 | 47 |

Knowledge revision 47건 작성자: claude 38 · codex 7 · harness 2.
최근 20건을 포함해 `task_id` 는 **전부 null**, revision 의 `evidence_refs_json` 도 전부 비어 있다
(provenance 는 note frontmatter `sources:` 에만 있다 — `evidence:` `repo:`
`checkpoint:`). 쓰기는 모두 Knowledge Layer 구축 세션의 seed·ingest·검증이었다.

## 왜 쌓이지 않는가

1. **Task → Knowledge 경로가 없다.** 완료·BLOCKED·Recovery 어느 것도 Knowledge
   Gateway 를 부르지 않는다. 쓰기는 사람이/Agent 가 `propose` 를 직접 칠 때뿐이다.
   최근 7일 Evidence 59건·Checkpoint 92건이 쌓였지만 09-22 13:24 이후 지식 쓰기는 0건.
2. **읽는 경로도 production 에 연결되지 않았다.** `ContextPlanner.plan(knowledge=…)`
   와 `knowledge/context.py::plan_knowledge` 는 존재하지만 호출자는 테스트뿐이다.
   `python -m context_efficiency plan` 과 `company session bootstrap` 은 Vault 를
   조회하지 않는다. 쌓여도 재사용되지 않으므로 쌓을 유인도 없다.
3. **고아 Candidate 32건.** 09-22 02:29–02:30 seed 첫 시도가 남긴 `new` 후보이고,
   같은 note 가 이후 다른 후보로 전부 승격됐다. 거부도 대체도 되지 않아 영구 대기
   상태다 — 후보 수가 "검토 대기 지식" 을 과장한다.
4. **Harness Long-Term Memory 와 이중 경로.** `memory/<kind>/*.md` 도 경험을
   저장하지만(episodic/semantic/procedural) Second Brain 과 연결되지 않았고
   최근 30일 신규가 없다.

## 계측되지 않은 것

`harvest_attempts` `harvest_failures` `knowledge_reuse_events` 는 장치가 없어
`NOT_INSTRUMENTED` 로 보고한다 — 0 이 아니다.
