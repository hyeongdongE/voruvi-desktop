# Second Brain — Failure Modes

하나의 불변식이 이 문서 전부를 지배한다.

```
Second Brain Failure != Company Failure
```

Knowledge 층이 멈춰도 AI Company 가 하던 일은 계속 할 수 있다.

---

## 1. Fail-soft 경계

```
Vault 없음 / 손상 / ledger 불가 / retrieval timeout
        ↓
knowledge/context.py : plan_knowledge()
        ↓  except BaseException  (KeyboardInterrupt·SystemExit 제외)
        ↓
KnowledgeContext(available=False, reason="…", items=())
        ↓
ContextPlanner._attach_knowledge()  →  knowledge_telemetry 에 기록
        ↓
기존 AI Company context 만으로 실행 계속
```

광범위한 `except` 는 게으름이 아니라 계약이다. 이 함수가 예외를 내보내면
Knowledge 장애가 Company 장애가 된다. 여기서 잡을 수 없는 것이 있다면 그것은
bridge 의 버그이고, 그 대가가 task 실패여서는 안 된다.

`KeyboardInterrupt` 와 `SystemExit` 은 다시 올린다 — 모든 것을 삼키면 Ctrl-C 가
듣지 않는다.

**조용히 사라지지는 않는다.** 무엇이 왜 없었는지가
`package.knowledge_telemetry` 에 남는다.

---

## 2. 장애별 결과

| 장애 | Knowledge 쪽 | Company 쪽 |
|---|---|---|
| Vault 디렉터리 없음 | `status.reason = VAULT_NOT_INITIALIZED` | 영향 없음 |
| `AI_COMPANY_BRAIN_DISABLED=1` | `status.reason = AI_COMPANY_BRAIN_DISABLED` | 기존 실행 동작 그대로 |
| ledger 표를 열 수 없음 | `KNOWLEDGE_UNAVAILABLE` | 영향 없음 (별 연결, 별 트랜잭션) |
| Vault 파일 손상 / 읽기 실패 | 그 note 만 검색·context 에서 빠지고 lint 가 보고 | 영향 없음 |
| note write conflict | `WRITE_CONFLICT` 반환 + ledger 기록 | **Task 상태를 건드리지 않는다** |
| 의미 충돌 | `KNOWLEDGE_CONFLICT` 기록 | provider task 는 실패하지 않는다 |
| 외부 편집 | `EXTERNAL_EDIT_DETECTED`, 덮어쓰지 않음 | 영향 없음 |
| `log.md` 쓰기 실패 | 조용히 지나간다 | 이미 commit 된 note 를 되돌리지 않는다 |
| Syncthing 정지 / 실패 | 원격 동기화만 멈춘다. 로컬 Vault 는 그대로 | **영향 없음** — 실측으로 정지 상태에서 read·search·write·lint·198 tests 전부 통과 |
| Syncthing 재시작 | 멈춘 동안의 변경을 rescan 이 집어 간다 | 영향 없음 (실측: 오프라인 중 commit 한 note 가 자동 색인) |
| Syncthing 충돌 사본 | `lint --axis sync` 가 error 로 올린다. 지우지 않는다 | 영향 없음 |
| Windows 가 canonical page 를 고침 | `EXTERNAL_EDIT_DETECTED`, provider 쓰기 거부 | 영향 없음 — Syncthing 이 날랐다는 사실이 canonical 을 만들지 않는다 |
| `index.md` 손상 | lint 의 index 축이 error | `reindex` 로 재생성 |
| ledger 전체 유실 | `reindex --from-vault` 로 재구성 (version 1 부터) | 영향 없음 |
| Knowledge retrieval timeout | bridge 가 빈 결과 | 기존 context fallback |
| secret 이 든 source | `SECRET_DETECTED` — ingest 거부 | 영향 없음 |

### 예외 하나

사용자가 **명시적으로 Knowledge-only 작업**을 요청했다면 그 작업 자체는
실패할 수 있다 (§5 후단). `--strict` 나 Knowledge CLI 의 종료 코드 1 이 그것을
전달한다. 그러나 다른 Company capability 까지 실패시키지 않는다.

---

## 3. 숨은 의존성이 없다는 구조적 근거

§56 이 금지한 다섯 가지가 **코드에 존재하지 않는다**.

```
Evidence creation secretly requires Obsidian    ✗
Gate requires Wiki                              ✗
Provider routing requires Wiki                  ✗
Checkpoint requires Vault                       ✗
Recovery requires Knowledge Gateway             ✗
```

| 단언 | 테스트 |
|---|---|
| `harness`·`company`·`company_session`·`supervisor`·`registry`·`evaluation`·`commitmsg` 가 `knowledge` 를 import 하지 않는다 | `test_core_packages_never_import_knowledge` |
| CLI 진입점의 import 는 최상단이 아니다 | `test_cli_entry_imports_knowledge_lazily` |
| `import company` 가 `knowledge` 를 끌어오지 않는다 | `test_importing_company_does_not_import_knowledge` |
| `harness/*.py` 가 `AI_COMPANY_BRAIN`·`knowledge_notes`·`obsidian` 을 언급하지 않는다 | `test_harness_source_never_mentions_the_vault` |
| `company_session/store.py` 가 vault/brain/obsidian 을 모른다 | `test_checkpoint_and_handoff_do_not_require_the_vault` |
| `knowledge/*` 가 `harness` 를 import 하지 않는다 | `test_knowledge_never_imports_gate_or_promotion` |
| `context_efficiency/*` 가 `knowledge` 를 import 하지 않는다 | `test_context_efficiency_does_not_import_knowledge` |
| `knowledge/*` 가 stdlib 만 쓴다 | `test_knowledge_is_stdlib_only` |

유일한 접점은 `company/__main__.py` 의 `if __name__` 블록 안
`sys.argv[1] == "knowledge"` 분기다. `session` 을 붙인 방식과 같고, company
로직의 의존성이 아니다.

---

## 4. Task 완료와 Knowledge write 의 분리

만들지 않은 구조:

```
Task work complete → Knowledge write → 성공 → Task COMPLETE
```

만든 구조:

```
Task completion requirements satisfied
        ↓
기존 Gate / Authority (지문 + test + review)
        ↓
Task COMPLETE

        그리고 **그 다음에, 독립적으로**

Task / Evidence
        ↓
Knowledge extraction / update
```

`knowledge/` 는 `tasks`·`runs`·`gate_results`·`approvals`·
`project_transitions`·`company_evidence_provenance` 에 쓰지 않는다. 쓸 구문이
없으므로 Knowledge maintenance 실패가 Task 완료를 뒤집을 **경로 자체가 없다**.

---

## 5. 알려진 한계 — 정직하게

| 한계 | 대가 | 왜 받아들이는가 |
|---|---|---|
| `os.replace` 와 `COMMIT` 사이의 창 | 그때 죽으면 다음 읽기가 `EXTERNAL_EDIT_DETECTED`. 사람이 `reconcile` 한 번 | 없애려면 파일시스템과 SQLite 를 한 트랜잭션에 넣어야 한다. 이 규모에서 정당화되지 않고, 대가가 **지식을 잃는 쪽이 아니다** |
| 의미 모순을 전부 잡지 못한다 | 완곡한 표현·조건이 다른 주장·숫자만 다른 주장은 통과 | LLM 판정을 쓰면 모순을 만든 provider 가 자기 모순을 판정한다. lint 와 사람이 읽는 `## Contradictions` 가 안전망 |
| 한국어 stemming 이 형태소 분석이 아니다 | 활용이 심한 동사를 놓친다 | stdlib-only 제약. 모순 탐지가 겹침 하나에 의존하지 않도록 변별력 축을 함께 쓴다 |
| **언어를 넘는 관련성을 못 본다** | 한국어 page 와 영어 source 가 같은 주제여도 겹침이 0 에 가깝다. 실측: `docs/context-efficiency/BASELINE-AND-AB.md`(영어)를 ingest 했을 때 `[[context-efficiency]]`(한국어) page 가 임계값을 넘지 못해 갱신되지 않았다 | 어휘 겹침으로는 원리적으로 메울 수 없다. 이것이 embedding 도입을 정당화할 **측정된 첫 근거**다 (§45 가 요구한 순서대로). 그때까지는 provider 가 두 쪽을 읽고 candidate 로 연결을 제안하는 경로가 메운다 |
| secret detector 가 완전하지 않다 | 새로운 token 형태를 놓칠 수 있다 | 명백한 것은 반드시 막는다. 놓친 것은 사람이 Vault 를 읽을 때 보인다 |
| 검색이 매번 본문을 읽는다 | page 가 수천 장이 되면 느려진다 | 지금 규모에서 측정 불가. 측정된 뒤 qmd/BM25/vector 를 도입한다 (§45) |
| ledger 재구성이 이력을 복원하지 않는다 | `reindex --from-vault` 는 version 1 로 시작 | 이력을 복원한다고 **주장하지 않는다**. revision 이 `rebuild` 한 줄로 시작한다 |
| Windows 연결은 사람의 pairing 이 필요하다 | 서버↔Windows 전송이 미검증 | Device ID 교환은 두 장치 모두에서 승인해야 한다. `OPERATIONS.md` §12.5 |
| `.stignore` 는 동기화되지 않는다 | 두 장치의 규칙이 갈라질 수 있다 | 원본을 `docs/second-brain/syncthing/stignore` 에 두고 양쪽에 복사한다 |
| Syncthing 은 backup 이 아니다 | 양쪽에서 지우면 양쪽에서 사라진다 | `.stversions/` staggered versioning 이 1년치 사본을 남긴다. 그러나 그것도 backup 을 대체하지 않는다 |

---

## 5.5 전송 계층 — Syncthing

```
Codex ↔ Claude 충돌        → Knowledge Gateway (version · base_hash · revision)
서버 ↔ Windows 파일 충돌    → Syncthing 충돌 사본 + external edit reconcile
```

두 계층을 섞지 않는다. Syncthing 은 **transport only** 다 — Task·Evidence·
Gate·Authority·Checkpoint·Provider routing·Knowledge validation 중 어느 것에도
관여하지 않는다. `knowledge/` 어디에도 Syncthing 을 부르는 코드가 없고,
Syncthing 은 Vault 디렉터리만 안다.

그래서 **Syncthing 이 죽어도 AI Company 는 산다.** 그것을 구조로 믿지 않고
실제로 정지시켜 확인했다 (§7 N4).

### 전송 계층이 만든 사각 하나 — 그리고 그 대응

Syncthing 을 붙이자 lint 가 보지 못하는 지식이 생겼다. 두 장치가 같은 note 를
동시에 고치면 Syncthing 은 `<name>.sync-conflict-<date>-<time>-<device>.md` 를
남기는데, 그 파일은 ledger 에 없으므로 기존 아홉 축이 전부 지나쳤다 —
**사람이 쓴 내용이 Vault 에 있는데 `lint ok=True` 가 나왔다.**

`sync` 축을 더해 그것을 드러낸다. 보고만 하고 지우지 않는다 (§13).
`external` 축과 보는 것이 다르다:

```
external   ledger 에 **있는** note 의 디스크 내용이 달라졌다
sync       ledger 에 **없는** 파일이 Vault 에 있다
```

---

## 6. 비활성화

```bash
export AI_COMPANY_BRAIN_DISABLED=1
```

이때:

- `Gateway.status()` 는 `available=False`, `reason=AI_COMPANY_BRAIN_DISABLED`
- `vault.require()` 는 `KNOWLEDGE_UNAVAILABLE`
- context bridge 는 빈 결과
- `python -m company status` · `python -m company session bootstrap` 은
  그대로 동작한다 (`VaultUnavailableTest` 가 실제로 실행해 확인한다)

feature flag framework 를 새로 만들지 않았다. 환경변수 override 는
`supervisor/workspace.py:state_home()` 이 이미 쓰는 방식이다.

---

## 7. 검증 결과 (N1–N15)

`tests/test_knowledge_nonregression.py`, 39 tests.

| | 무엇 | 결과 | 근거 |
|---|---|---|---|
| N1 | Second Brain disabled 에서 기존 동작 | PASS | `test_company_status_works_with_the_layer_disabled`, 전체 회귀 |
| N2 | Gateway 불가 시 일반 Task | PASS | `test_gateway_reports_unavailable_without_raising_on_status` |
| N3 | Vault 불가 시 Task/Evidence/Gate/Authority | PASS | `test_session_bootstrap_works_with_the_layer_disabled` |
| N4 | 전송 계층(Syncthing) 실패 | PASS (실측) | `systemctl --user stop` 상태에서 session·gate·knowledge read/search/write/lint 와 198 tests 전부 통과 |
| N5 | Knowledge write conflict | PASS | `test_knowledge_conflict_does_not_fail_the_task` |
| N6 | retrieval timeout → 기존 context | PASS | `test_broken_gateway_is_swallowed`, `test_exploding_knowledge_provider_does_not_break_planning` |
| N7 | Codex-first 유지 | PASS | `test_codex_is_still_the_preferred_executor` (4 role × 3 risk) |
| N8 | HIGH != Claude 유지 | PASS | `test_high_risk_alone_does_not_select_claude` |
| N9 | Claude-scarce 유지 | PASS | `test_scarcity_ledger_still_deduplicates` |
| N10 | Codex → Claude → Codex workflow | PASS | 기존 `tests/test_company_e2e.py` 등 전체 회귀 무변경 |
| N11 | Provider handoff | PASS | `company_session/store.py` 무변경 + 전체 회귀 |
| N12 | Evidence/Gate/Authority | PASS | `test_gateway_never_writes_company_authority_tables` + 전체 회귀 |
| N13 | Checkpoint/Recovery | PASS | `test_checkpoint_and_handoff_do_not_require_the_vault` |
| N14 | Context Efficiency | PASS | `ContextEfficiencyPreservedTest` (5 tests) |
| N15 | Test Planner / Subagent·MCP ROI | PASS | `TestPlannerAndRoiPreservedTest` (4 tests) |
