# Second Brain — Architecture

Persistent Knowledge Layer 다. AI Company 의 새 core 가 아니라 기존 실행 능력
위에 얹은 계층이다.

관련 문서 — **여기서 다시 적지 않는다**:

| 무엇 | 어디 |
|---|---|
| 기존 architecture 를 어떻게 읽었는가 | `ARCHITECTURE-AUDIT.md` |
| page type · frontmatter · provenance 형식 | `SCHEMA.md` |
| 명령과 운영 절차 | `OPERATIONS.md` |
| version · conflict · atomic write | `CONCURRENCY.md` |
| 장애가 무엇을 멈추고 무엇을 멈추지 않는가 | `FAILURE-MODES.md` |

---

## 1. 전체 그림

```
                             AI COMPANY
                                  │
      ┌───────────────────────────┼───────────────────────────┐
      │                           │                           │
 Existing Execution         Context Planner            Knowledge Layer
 (변경 없음)                 (3줄 추가)                   (신규)
      │                           │                           │
 Task / Attempt            HOT / WARM / COLD          knowledge/gateway.py
 Provider Policy            progressive                      │
 Evidence                   expansion             ┌──────────┴──────────┐
 Gate / Authority               │                 │                     │
 Checkpoint / Handoff           │          Knowledge Retrieval   Write Coordinator
 Recovery                       │          (search/read/query)         │
      │                         │                 │             version + hash
      │                         └─────────────────┤             conflict 판정
      │                        optional, fail-soft│                    │
      ▼                                           │              atomic write
 Codex / Claude ◄──────────────────────────────────┘                   │
                                                                       ▼
                                                             Obsidian Vault
                                                          /srv/ai-company/brain
                                                                       │
                                                            ob sync --continuous
                                                                       │
                                                                Desktop Obsidian
```

핵심은 화살표의 **방향**이다.

```
knowledge          ──reads──▶  company_session (canonical)
knowledge          ──reads──▶  Raw Sources
context_efficiency ──optional, fail-soft──▶  knowledge
harness            ──✗ never ──▶  knowledge
```

`harness` 가 `knowledge` 를 import 하면 Vault 장애가 곧 Gate·Recovery 장애가
된다. 그 금지를 `tests/test_knowledge_nonregression.py` 가 AST 로 단언한다.

---

## 2. Authority — 무엇이 이기는가

```
Raw Source + Company Evidence + Company Checkpoint + Gate / Authority
    = authoritative provenance

Wiki
    = derived, maintained knowledge
```

충돌하면 **Evidence / Raw Source 가 이긴다.** Wiki 를 고치거나 conflict 로
표시한다. Wiki 를 맞추려고 Evidence 를 바꾸지 않는다.

이것이 규칙만이 아니라 구조인 이유: `knowledge/` 안에는
`company_*` 표에 `INSERT`/`UPDATE`/`DELETE` 하는 구문이 **하나도 없다.**
`evidence:` provenance 를 확인할 때조차 `SELECT` 뿐이다.
`NoLastWriterWinsTest.test_gateway_never_writes_company_authority_tables` 가
소스를 읽어 그것을 확인한다.

Knowledge write 는 `company_sessions.state_version` 도 올리지 않는다. 올리면
진행 중 provider 의 `expected_version` 이 전부 stale 이 되어 **지식을 기록하는
일이 실행을 깨뜨린다.**

---

## 3. 계층

```
raw/      사람이 넣은 원본. ingest 후 immutable (0444). LLM 이 고치지 않는다
wiki/     LLM 이 생성하고 유지하는 Markdown knowledge layer
_system/  canonical schema, template, source manifest, lint 산출물
```

Vault 는 AI Company 저장소 **밖**이다 (`/srv/ai-company/brain`,
`AI_COMPANY_BRAIN` 으로 변경). 이유는 `ARCHITECTURE-AUDIT.md` §4 마지막 줄 —
지문(fingerprint)이 untracked 파일을 포함하므로 저장소 안 Vault 는 note 를
쓸 때마다 진행 중 task 의 검증 근거를 STALE 로 만든다.

부수 효과가 하나 더 있다. Vault 가 저장소 밖이므로
`harness/guard.py:_inspect_outside_project` 가 provider 의 직접 `Write`/`Edit`
를 **이미 차단한다.** §9 가 요구한 "provider 가 canonical 파일을 직접
overwrite 하지 않는다" 를 위해 새 금지 규칙을 만들 필요가 없었다.

---

## 4. 모듈

```
knowledge/
├── errors.py      기계가 읽는 code 와 사람이 읽는 메시지의 분리
├── schema.py      frontmatter parse/render, page type, 검사, secret 탐지
├── search.py      df 가중 겹침 (Vector DB 없음) + 최소 한국어 stemming
├── vault.py       Vault 배치, stage → fsync → os.replace
├── ledger.py      note version / revision / candidate / conflict / source 표
├── conflict.py    의미 충돌 탐지 (모순을 지우지 않고 드러낸다)
├── gateway.py     provider-independent 지식 표면 + Write Coordinator
├── ingest.py      Raw Source → 증분 Wiki 갱신
├── query.py       Wiki-first retrieval plan
├── lint.py        아홉 축 health check
├── context.py     Context Planner bridge (fail-soft)
├── bootstrap.py   Vault 초기화 + canonical schema 배치
└── cli.py         python -m company knowledge ...
```

---

## 5. Knowledge Lifecycle

```
RAW        Raw Source / Company Evidence            immutable
  ↓
CANDIDATE  Codex·Claude·사람의 제안                  unique id, 서로 덮어쓰지 않음
  ↓
VALIDATED  결정론적 검사 통과                        schema·경로·provenance 실체
  ↓                                                 ·base version·의미 충돌·중복
CANONICAL  retrieval 이 쓰는 현재 지식               ledger version + 1
```

`promote` 는 검증을 통과해야만 commit 한다. 누구든 승격을 **요청**할 수 있지만
허락하는 것은 검증 코드다 — provider 가 "내가 썼으니 canonical" 이라고 말할 수
없다는 §16 이 이것으로 충족된다.

기존 heavy completion gate(`harness/gate.py`: 지문 + test + review)는 타지
않는다. Knowledge 는 코드가 아니고, 지문 gate 를 태우면 note 한 장 갱신이 전체
regression 을 요구한다. 대신 기존 Authority semantics 와 모순되지 않는다 —
Knowledge promotion 은 `approvals`·`project_transitions`·`gate_results`·
Evidence 상태에 쓰지 않는다.

### 예외 하나 — source-summary

`source-summary` page 의 의미 충돌은 승격을 **막지 않는다.** 그 page 는 "이
source 가 무엇이라고 말하는가" 의 기록이고, 기존 synthesis 를 challenge 하는
source 가 Vault 에 못 들어오면 §18 이 요구한 모순 관리를 할 수 없다. 충돌은
기록되고, 해결은 concept/decision 층에서 한다.

concept·decision·synthesis 의 모순은 계속 막는다. 그것은 Wiki 자신의 주장이다.

---

## 6. LLM Wiki 개념 → AI Company 구현

| LLM Wiki Concept | AI Company 구현 |
|---|---|
| Raw Sources | `brain/raw/{inbox,sources,assets}` + `knowledge_sources` 표 + `_system/manifests/sources.jsonl`. ingest 후 `0444` |
| Wiki | `brain/wiki/**.md`. canonical 은 `knowledge_notes` 가 version 을 갖는다 |
| Schema | `_system/WIKI_SCHEMA.md` (유일한 truth) + `knowledge/schema.py` (집행). `AGENTS.md`·`CLAUDE.md` 는 얇은 adapter |
| Ingest | `knowledge/ingest.py` — detect → hash/manifest → 추출 → index 검색 → summary → **기존 page 증분 갱신** → 모순 탐지 → link → index → log → targeted lint |
| Query | `knowledge/query.py` — index → Wiki → 필요 절 → 필요할 때만 Raw Source. 답을 만들지 않고 retrieval plan 을 돌려준다 |
| Lint | `knowledge/lint.py` — links·index·provenance·schema·contradictions·stale·duplicates·external·gaps |
| `index.md` | ledger 에서 **생성**된다 (`rebuild_index`). 지식이 아니라 projection 이므로 candidate 를 지나지 않는다 |
| `log.md` | append-only. `## [YYYY-MM-DD] <operation> \| <summary>` |
| `overview.md` | 상위 synthesis. canonical note 이므로 ledger 를 지난다 |
| Incremental synthesis | ingest 가 관련 page 를 함께 갱신한다. 단 **정보가 실제로 달라질 때만** (claim overlap < `ALREADY_COVERED`) |
| Contradiction 관리 | `KNOWLEDGE_CONFLICT` + `## Contradictions` / `## Competing Interpretations` / `## Superseded Claims` |
| qmd / vector search | **쓰지 않는다.** optional optimization 으로 남긴다 (`SCHEMA.md` §검색) |

---

## 7. Context Planner 통합

```
Task
  ↓  ContextRequest (task_type, requirement_ids, paths, symbols, skills)
  ↓  knowledge/context.py: plan_knowledge(query)
  ↓
HOT    상위 2장의 **관련 절** (knowledge_page)
WARM   knowledge_index (후보 목록) + 나머지 page 의 한 줄 요약
COLD   raw source / note 포인터 — 펼쳐야 보인다
  ↓
Codex / Claude
```

- Knowledge kind 는 `CRITICAL_KINDS` **밖**이다. 안에 넣으면 COLD 로 내릴 수
  없게 되어(`ContextItem.__post_init__`) 파생 지식이 canonical 요구사항보다
  강해진다.
- 예산은 넣기 **전에** 묻는다 (`_Budget.fits`). 기본 6000 byte. 넘으면 본문
  대신 펼칠 수 있는 포인터만 남긴다.
- `ContextPlanner.plan(request, knowledge=None)` 의 두 번째 인자는 optional
  callable 이다. planner 는 `knowledge` 를 import 하지 않는다.
- expansion 은 기존 계약 그대로다 — `canonical_version` 과 `git HEAD` 가
  움직였으면 `ExpansionDenied`. Knowledge 라고 예외를 만들지 않는다.

---

## 8. Provider 접근

```
        Codex                    Claude
        READ   allowed           READ   allowed
        WRITE  allowed           WRITE  allowed
```

Claude 를 read-only consumer 로 제한하지 않는다. 독립 검증에서 발견한
correction·finding·new invariant 를 `--kind correction` candidate 로 낼 수
있고, 그러지 못하면 검증이 조직 기억이 되지 못한다.

provider 이름으로 쓰기 권한을 가르는 분기가 없다는 것을
`NoLastWriterWinsTest.test_providers_are_symmetric` 이 AST 로 확인한다.

**runtime 정책은 그대로다** — Codex 가 primary worker, Claude 가 scarce
independent verifier. 이 계층은 `supervisor/provider_policy.py` 를 읽지도
않는다 (import 자체가 없다).
