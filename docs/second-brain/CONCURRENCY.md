# Second Brain — Concurrency

Codex 와 Claude 가 같은 Vault 를 읽고 쓰면서 **서로의 지식을 조용히 덮어쓰지
않는다**. 그것이 이 문서가 다루는 전부다.

---

## 1. 쓰지 않은 것

| 쓰지 않은 것 | 왜 |
|---|---|
| 분산 lock infrastructure | single-host Ubuntu 다. 측정된 문제 없이 도입하지 않는다 (§12) |
| Redis / Kafka | 같은 이유 |
| Vault 전체 global lock | 서로 다른 note 에 대한 쓰기를 막는다 (§10 위반). `flock`/`filelock` 이 `knowledge/` 어디에도 없다는 것을 테스트가 확인한다 |
| 새 DB | 기존 상태 DB 에 `knowledge_*` 표만 더한다. 기존 표·인덱스·gate semantics 는 건드리지 않는다 |
| last-writer-wins | 아래 §6 |

---

## 2. 두 계층의 version

```
company_sessions.state_version   Company 사실의 canonical 축   (그대로)
knowledge_notes.version          Note 하나의 축                (추가)
```

`state_version` 은 **세션 단위 카운터 하나**다. Note 별 낙관적 동시성에는
note 마다 독립된 축이 필요하다 — 그렇지 않으면 Codex 가 note A 를 쓰는 동안
Claude 가 note B 도 쓸 수 없고, 그것이 사실상의 global lock 이다.

Knowledge write 는 `state_version` 을 **올리지 않는다**. 올리면 진행 중
provider 의 `expected_version` 이 전부 stale 이 되어 지식을 기록하는 일이
실행을 깨뜨린다 (§53).

---

## 3. 낙관적 동시성

읽을 때 세 값을 받는다.

```
note_id          provider-policy
version          8
content_hash     abc123…
```

쓸 때 그 둘을 되돌린다.

```
note_id          provider-policy
base_version     8
base_hash        abc123…
mutation         (렌더된 전문)
```

현재가 `version=9` 이면 stale write 다 → `WRITE_CONFLICT`.
version 이 맞아도 hash 가 다르면 역시 `WRITE_CONFLICT` — version 만 보면
ledger 와 디스크가 갈라진 상태를 통과시킨다.

---

## 4. 직렬화 범위

```
읽기            lock 없음. 파일 읽기 + ledger SELECT
서로 다른 note  둘 다 성공 (순서만 정해진다)
같은 note       두 번째가 WRITE_CONFLICT
```

`BEGIN IMMEDIATE` 는 write transaction 을 직렬화하지만 그 구간은 수 밀리초다.
Vault 전체를 잠그는 것과는 다르다.

---

## 5. Atomic write 순서

```
1. schema 검증              거부되면 디스크를 건드리지 않는다
2. stage                    temp 파일 write + flush + fsync (같은 디렉터리)
3. BEGIN IMMEDIATE          외부 편집 / base_version / base_hash 대조
4. ledger                   knowledge_notes UPDATE + knowledge_revisions INSERT
                            + knowledge_links 재작성
5. os.replace               atomic rename
6. COMMIT
7. 디렉터리 fsync
```

temp 를 **대상과 같은 디렉터리**에 만드는 것이 핵심이다. 다른 파일시스템에
만들면 `os.replace` 가 atomic rename 이 아니라 copy 가 되어 Obsidian sync 나
다른 provider 가 절반만 쓰인 파일을 읽을 수 있다 (§13, §50).

검증을 1번에 두는 이유: 거부될 내용으로 디스크를 건드리지 않는다.
stage 를 3번보다 앞에 두는 이유: transaction 안에서 파일을 만들면 실패 시
되돌릴 것이 두 가지가 된다.

### 남는 창 하나 — 정직하게 적는다

5번과 6번 사이에 프로세스가 죽으면 파일은 새것이고 ledger 는 옛것이다.
그때 다음 읽기는 hash 불일치를 보고 `EXTERNAL_EDIT_DETECTED` 로 **발화한다** —
조용히 덮어쓰지 않는다. 회복은 `knowledge reconcile <note-id>` 이고, 그것은
디스크 내용을 새 revision 으로 받아들인다.

이 창을 없애려면 파일시스템과 SQLite 를 한 트랜잭션에 넣어야 하고 그것은
이 규모에서 정당화되지 않는다. 대가는 "드물게 사람이 한 번 `reconcile` 한다"
이고, **지식을 잃는 쪽이 아니다.**

---

## 6. last-writer-wins 가 코드에 없다

동작 테스트만 두면 나중에 우회 경로가 추가될 수 있다. 그래서 소스를 읽는다.

| 테스트 | 무엇을 단언하는가 |
|---|---|
| `test_commit_compares_base_version_and_hash` | `commit()` 의 AST 에 `base_version`·`base_hash`·`WriteConflict`·`ExternalEdit` 가 모두 있다 |
| `test_vault_rename_is_only_reached_from_guarded_paths` | `vault.commit_staged`(= rename)를 부르는 함수가 `commit` **하나뿐**이다 |
| `test_no_vault_wide_lock` | `knowledge/` 에 `flock`/`filelock` 이 없다 |
| `test_gateway_never_writes_company_authority_tables` | `company_*`·`approvals`·`gate_results`·`tasks`·`runs` 에 쓰는 구문이 없다 |
| `test_providers_are_symmetric` | provider 이름으로 쓰기 권한을 가르는 비교가 없다 |

---

## 7. 네 가지 충돌

```
WRITE_CONFLICT           기술적 동시 수정. 같은 note, stale version/hash
KNOWLEDGE_CONFLICT       내용 의미가 모순
EXTERNAL_EDIT_DETECTED   디스크가 ledger 와 다르다 (사람의 Obsidian 편집)
DUPLICATE_PAGE           거의 같은 내용의 page 가 이미 있다
```

하나로 접지 않는다. "동시에 고쳤다" 와 "서로 다른 말을 한다" 와 "사람이
고쳤다" 는 각각 다른 대응을 요구한다.

`WRITE_CONFLICT` 는 다음 version 이 commit 되면 자동으로 RESOLVED 가 된다 —
그 충돌은 이미 지나간 일이다. `KNOWLEDGE_CONFLICT` 는 자동으로 닫히지 않는다.
`EXTERNAL_EDIT_DETECTED` 는 `reconcile` 이 닫는다.

### 외부 편집의 우선순위

사람 변경은 provider 변경보다 **높은 authority** 다 (§14). 그래서:

- provider 의 write 는 거부된다. ledger version 이 맞아도 거부된다.
- `reconcile` 은 ledger 를 디스크에 맞춘다. 그 반대로는 하지 않는다.
- revision 에 `writer='human'`, `provider=NULL`, `operation='external-edit'`
  로 남으므로 누가 고쳤는지 보인다.
- 그 내용이 schema 를 위반해도 **받아들인다.** 위반 내역은
  `provider_metadata_json` 에 기록되고 lint 가 보고한다. 사람의 입력을
  schema 를 이유로 버리지 않는다.

---

## 8. Candidate 격리

Codex 후보와 Claude 후보가 같은 note 를 겨냥해도 서로를 덮어쓰지 않는다.
각 후보는 `candidate_id` 를 갖고 `knowledge_candidates` 에 독립된 행으로 남는다.
경합은 canonical namespace 로 들어가는 시점(`promote`)에만 일어난다.

---

## 9. 검증 결과 (P1–P5)

`tests/test_knowledge_concurrency.py`, 21 tests.

| | 무엇 | 결과 |
|---|---|---|
| **P1** | Codex·Claude 가 같은 note 를 동시 read (ThreadPool) | PASS — 같은 version/hash |
| | 6개 동시 read | PASS |
| **P2** | Codex → note A, Claude → note B 동시 write | PASS — 둘 다 v1 |
| **P3** | 같은 version 에서 두 후보 → 하나만 commit | PASS — 두 번째 `WRITE_CONFLICT` |
| | 진짜 병렬 commit (ThreadPool, 같은 base) | PASS — winner 정확히 1, note v2 |
| | version 은 맞고 hash 만 stale | PASS — `WRITE_CONFLICT` |
| | 새 note 인데 base_version≠0 | PASS — `WRITE_CONFLICT` |
| | 충돌이 ledger 에 기록되는가 | PASS |
| **P4** | 충돌한 provider 가 최신 읽고 의도 재반영 → commit | PASS — v3, 양쪽 결론이 함께 남는다 |
| | 이미 promote 된 candidate 편집 | PASS — 거부 |
| **P5** | Codex/Claude 모순 candidate | PASS — `KNOWLEDGE_CONFLICT` surface |
| | 모순 candidate 가 조용히 승격되는가 | PASS — 거부되고 파일도 생기지 않는다 |
| | `## Contradictions` 로 명시하면 | PASS — 통과하고 **conflict 기록은 남는다** |
| | 문서화 없이 `--accept-conflict` | PASS — 거부 |
| | `supersedes:` 선언한 page 와의 모순 | PASS — 모순으로 보지 않는다 |

Silent overwrite: **0**.
