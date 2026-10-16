# Second Brain — Architecture Audit (Phase 1)

이 문서는 **코드를 고치기 전에** 현재 AI Company 를 읽어서 기록한 것이다.
추측한 architecture 가 아니라 실제 파일과 줄을 근거로 한다.

Knowledge Layer 는 새 core 가 아니다. 기존 실행 능력 위에 얹는
**Persistent Knowledge Layer** 하나다.

---

## 0. Reference 출처에 대한 정직한 기록

이 작업의 reference 로 지정된 "LLM Wiki 설계 패턴" 은 **별도 문서 파일로
전달되지 않았다.** 저장소에도 없다 (`grep -ril "llm wiki|obsidian|second brain"`
→ 0 hit). 따라서 이 구현이 따르는 reference 는 사용자 요청문 본문의
명세(Raw Sources / Wiki / Schema, ingest·query·lint, index.md·log.md·overview.md,
incremental synthesis, contradiction 관리, qmd 는 optional)이며, 읽지 않은
외부 문서를 읽었다고 적지 않는다.

---

## 1. 재사용하는 기존 layer

| 기존 layer | 어디 | Knowledge Layer 가 쓰는 방식 |
|---|---|---|
| Canonical Company Session | `company_session/store.py` | 같은 상태 DB. **새 표만 추가**하고 기존 표·gate semantics 는 건드리지 않는다 |
| Optimistic concurrency | `SessionStore._mutation` (`expected_version` → `BEGIN IMMEDIATE` → `UPDATE ... WHERE state_version=?`) | Note-level 로 같은 형태를 **한 번 더** 적용한다 (`base_version` + `base_hash`) |
| Event ledger | `company_session_events` (`company_event_version` UNIQUE) | Knowledge revision ledger 가 같은 append-only 원칙을 따른다 |
| Evidence provenance | `company_evidence_provenance` + `company_artifacts` | Wiki page 의 provenance 는 **이 evidence_id 를 가리킨다.** 복사하지 않는다 |
| Context tiers | `context_efficiency/models.py` `ContextTier.HOT/WARM/COLD`, `CRITICAL_KINDS` | Knowledge item 을 **기존 tier 로** 넣는다. 새 tier 를 만들지 않는다 |
| Context planner | `context_efficiency/planner.py` `ContextPlanner.plan()/expand()` | `plan()` 에 optional knowledge provider 를 받는다. 기본값이면 기존 동작 그대로 |
| Progressive expansion | `ContextPlanner.expand()`, `available_expansions` | `knowledge` / `knowledge_section` / `raw_source` expansion kind 추가 |
| Telemetry (metadata-only) | `context_efficiency/telemetry.py` `FORBIDDEN_METADATA_KEYS` | 같은 `record()`/`metric()` 을 쓴다. 본문·diff·prompt 를 절대 넣지 않는다 |
| df-가중 겹침 검색 | `harness/context.py` `Scorer`, `tokenize` (Vector DB 없음) | 같은 기법을 `knowledge/search.py` 에 **작게 복제**한다 (아래 §5) |
| Provider policy | `supervisor/provider_policy.py` `route()` | **읽기만 한다.** Codex-first / HIGH≠Claude / scarcity 를 바꾸지 않는다 |
| Guard (PreToolUse) | `harness/guard.py` `_inspect_outside_project`, `policy.WRITE_ALLOWED_OUTSIDE` | Vault 가 repo 밖이므로 **provider 의 직접 Write/Edit 는 기존 guard 가 이미 막는다.** 새 금지 규칙을 만들 필요가 없다 |
| CLI 확장 지점 | `company/__main__.py` (`sys.argv[1] == "session"` → `company_session.cli`) | 같은 자리에 `knowledge` 를 추가한다. 새 CLI framework 를 만들지 않는다 |
| DB tamper 면제 | `harness/policy.py` `DB_TAMPER_ALLOWED` (`python -m (harness|company)`) | Gateway 는 `python -m company knowledge` 로 돈다 → 기존 면제 안. Agent 의 직접 sqlite 접근은 계속 차단된다 |

---

## 2. 새로 필요한 component

기존에 **없어서** 새로 만드는 것만 적는다.

| 새 component | 파일 | 왜 기존 것으로 안 되는가 |
|---|---|---|
| Vault 배치·atomic write | `knowledge/vault.py` | 기존 저장소는 SQLite 와 `_workspace/*.md` 뿐. canonical Markdown 을 temp→fsync→`os.replace` 로 바꾸는 경로가 없다 |
| Wiki Schema (frontmatter/page type) | `knowledge/schema.py` | stdlib-only 제약 때문에 YAML 라이브러리가 없다. 최소 frontmatter parser/renderer 를 직접 둔다 |
| Note-level ledger | `knowledge/ledger.py` | `company_sessions.state_version` 은 **세션 단위** 하나다. Note 별 version/hash/revision lineage 는 표현할 수 없다 |
| Knowledge Gateway | `knowledge/gateway.py` | Provider-independent read/search/candidate/promote/conflict 표면이 없다 |
| Ingest / Query / Lint | `knowledge/ingest.py` `query.py` `lint.py` | Raw Source → Wiki 갱신 workflow 가 없다 |
| Context bridge (fail-soft) | `knowledge/context.py` | planner 는 canonical session 만 읽는다. Knowledge 를 tier 로 얹는 자리가 없다 |
| 검색 | `knowledge/search.py` | `harness/context.py` 것은 `memory`/`tasks`/`states` 에 묶여 있어 그대로 쓸 수 없다 |
| CLI | `knowledge/cli.py` | |

---

## 3. Integration point (정확히 네 곳)

```
1. company/__main__.py        + "knowledge" 분기
2. context_efficiency/planner.py
                              + ContextPlanner.plan(..., knowledge=...)
                                optional·기본 None → 없으면 기존 동작 그대로
                              + available_expansions 에 knowledge 3종
3. context_efficiency/models.py
                              available_expansions 기본값에 3종 추가
                              (CRITICAL_KINDS 는 건드리지 않는다)
4. tests/test_audit.py        LOCAL 에 "knowledge" 추가 (1st-party 선언)
```

그 외 core 파일은 건드리지 않는다. 특히 **건드리지 않는 것**:

```
harness/gate.py            harness/fingerprint.py     harness/policy.py
harness/guard.py           harness/promotion.py       harness/recovery.py
harness/tasks.py           harness/validate.py        company/gates.py
company/lifecycle.py       company_session/store.py   supervisor/provider_policy.py
supervisor/pipeline.py     supervisor/authority.py
```

---

## 4. 금지되는 coupling (forbidden coupling)

| 금지 | 왜 |
|---|---|
| `harness/*` → `knowledge/*` import | harness 는 결정론적 control plane 이다. Knowledge 가 gate·recovery·promotion 의 의존성이 되면 Vault 장애가 곧 Company 장애가 된다 |
| `company_session/store.py` → `knowledge/*` | Evidence·Checkpoint·Handoff 가 Vault 를 필수로 요구하면 §56 위반 |
| `knowledge/*` → `harness/gate.py`·`promotion.py` | Knowledge update 마다 heavy completion gate 를 타면 §16 위반 (느려진다) |
| Vault 를 repo 안에 두기 | `harness/fingerprint.py` `tracked_files()` 가 `git ls-files -c -o --exclude-standard` 를 쓴다 → **untracked 파일도 지문에 들어간다.** repo 안 Vault 에 한 글자 쓰면 진행 중 task 의 test/review 근거가 전부 STALE 이 된다. 이것이 Vault 를 `/srv/ai-company/brain` 에 두는 **기술적** 이유이고 §68 의 "repository 분리" 와 같은 결론이다 |
| Wiki 를 authority 로 쓰기 | `Evidence / Raw Source wins`. Wiki 는 derived layer |

의존 방향은 한쪽이다:

```
knowledge  ──reads──▶  company_session (canonical)
knowledge  ──reads──▶  Raw Sources
context_efficiency ──optional, fail-soft──▶  knowledge
harness    ──✗ never ──▶  knowledge
```

---

## 5. 왜 `harness/context.py` 의 Scorer 를 import 하지 않는가

`harness/context.py` 는 `from . import memory, states, tasks` 로 harness 상태
DB 계층에 묶여 있다. Knowledge 검색에 그것을 끌어오면 Vault 검색이 harness DB
가용성에 의존하게 되어 §56 (no hidden dependency) 을 정면으로 깨뜨린다.

그래서 df-가중 겹침 점수(약 25줄)를 `knowledge/search.py` 에 복제한다.
같은 판단이 이 저장소에 이미 있다 — `company/cli.py:relax_encoding_errors` 는
`harness/cli.py` 에 같은 함수가 있는데도 "경계를 편의로 열면 경계가 아니게
된다" 며 여섯 줄을 복제했다. 여기서도 같은 이유로 복제한다.

---

## 6. Failure isolation 설계

Company core 와 Knowledge 사이의 모든 호출은 **한 방향, 한 함수**를 지난다.

```python
# knowledge/context.py
def knowledge_items(...) -> tuple[ContextItem, ...]:
    try:
        ...
    except Exception:          # 광범위하게 잡는 것이 의도다
        return ()              # 기존 context 만으로 계속 실행
```

| 장애 | 결과 |
|---|---|
| Vault 디렉터리 없음 | `KnowledgeUnavailable` → bridge 가 `()` → 기존 context 로 실행 |
| Vault 파일 손상 | 같음. 해당 note 만 lint report 에 오른다 |
| Ledger 표 없음 | Gateway 가 자기 표를 만든다 (`CREATE TABLE IF NOT EXISTS`). 실패하면 UNAVAILABLE |
| Note write conflict | `WRITE_CONFLICT` 반환. Task 상태는 건드리지 않는다 |
| Knowledge conflict | `KNOWLEDGE_CONFLICT` 기록. Provider task 는 실패하지 않는다 |
| Obsidian sync 실패 | Gateway 는 sync 를 호출하지 않는다. canonical safety 는 ledger + atomic write 가 담당 |
| Knowledge-only task | 이때만 Knowledge 실패가 그 task 의 실패다 (§5 예외) |

**예외**: `--strict` 를 명시했을 때만 실패를 올린다. 기본은 fail-soft.

---

## 7. Concurrency 설계 (single-host Ubuntu)

분산 lock 을 도입하지 않는다. Vault 전체 global lock 도 쓰지 않는다.

```
읽기            lock 없음. 파일 읽기 + ledger SELECT
서로 다른 note  동시 commit 허용 (note_id 가 PK 이므로 서로 막지 않는다)
같은 note       SQLite BEGIN IMMEDIATE 구간에서
                base_version / base_hash 대조 → 불일치면 WRITE_CONFLICT
외부 편집       디스크 hash != ledger hash → EXTERNAL_EDIT_DETECTED
                (덮어쓰지 않는다. 사람 입력이 provider 보다 높다)
파일 쓰기       tmp → flush+fsync → os.replace (같은 디렉터리, POSIX atomic)
```

Last-writer-wins 경로는 **코드에 존재하지 않는다**. `commit()` 안에서
version/hash 대조 없이 파일을 쓰는 분기가 없다는 것을 테스트가 소스로 단언한다.

---

## 8. Knowledge lifecycle 과 기존 Authority 의 관계

```
RAW        Raw Source / Company Evidence        (immutable)
CANDIDATE  Codex·Claude 제안                    (unique id, 서로 덮어쓰지 않음)
VALIDATED  provenance·schema·중복·모순 검사 통과  (결정론적)
CANONICAL  retrieval 이 쓰는 현재 지식            (ledger 가 version 을 올린다)
```

`VALIDATED` 판정은 **결정론적 검사**다 — provider 가 "내가 썼으니
canonical" 이라고 말할 수 없다는 §16 은 이것으로 충족된다. 기존 heavy
completion gate(`harness/gate.py`: 지문 + test + review)는 **타지 않는다.**
Knowledge 는 코드가 아니라 파생 지식이고, 지문 기반 gate 를 태우면 note 한 장
갱신이 전체 regression 을 요구하게 된다 (§16 후단이 금지하는 것).

기존 Authority semantics 와 모순되지 않는 이유: Knowledge promotion 은
`approvals` / `project_transitions` / `gate_results` / Evidence 상태를 **쓰지
않는다.** 읽기만 한다. 따라서 Authority 가 결정하는 것을 Knowledge 가
결정하는 경로가 없다.

---

## 9. 지금 baseline (Phase 0 freeze)

`docs/second-brain/OPERATIONS.md` §Baseline 에 실제 숫자를 기록한다.
