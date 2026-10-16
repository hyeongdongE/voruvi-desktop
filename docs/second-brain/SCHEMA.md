# Second Brain — Schema

Provider-independent canonical 계약이다.

**truth 는 Vault 안에 있다**: `/srv/ai-company/brain/_system/WIKI_SCHEMA.md`.
그 파일이 Codex·Claude·사람이 실제로 읽는 계약이고, 집행하는 코드는
`knowledge/schema.py` 다. 이 문서는 저장소 쪽 설명이며 계약을 **두 번 적지
않는다** — 여기 있는 것은 "왜 이렇게 정했는가" 이고, "무엇인가" 는 Vault 파일에
있다.

---

## 1. Vault 구조

```
/srv/ai-company/brain/
├── README.md
├── raw/
│   ├── inbox/                미ingest 자료를 사람이 떨어뜨리는 곳
│   │   └── human-notes/      사용자가 직접 남기는 생각 (§60)
│   ├── sources/              ingest 된 텍스트 원본. 0444
│   └── assets/               이미지·PDF 등. provenance 만 기록
├── wiki/
│   ├── index.md              ledger 에서 생성 (직접 고치지 않는다)
│   ├── log.md                append-only
│   ├── concepts/             concept, architecture
│   │   └── overview.md       상위 synthesis (`type: concept` 인 보통의 note)
│   ├── decisions/            decision
│   ├── entities/             entity
│   ├── projects/             project
│   ├── questions/            question
│   ├── research/             research
│   ├── runbooks/             runbook
│   ├── sources/              source-summary
│   ├── syntheses/            synthesis, comparison
│   └── postmortems/          postmortem (첫 note 가 생길 때 만든다)
└── _system/
    ├── WIKI_SCHEMA.md        ★ 유일한 truth
    ├── AGENTS.md             얇은 adapter → WIKI_SCHEMA
    ├── CLAUDE.md             얇은 adapter → WIKI_SCHEMA
    ├── templates/            concept·decision·question·synthesis
    ├── manifests/
    │   └── sources.jsonl     append-only source manifest
    └── lint/                 lint --save 산출물
```

### §21 초기안에서 바꾼 것

| 바꾼 것 | 왜 |
|---|---|
| `wiki/company/` 를 **뺐다** | AI Company 자신은 `overview.md` 와 concept/entity page 가 이미 다룬다. 디렉터리를 하나 더 두면 같은 지식이 두 자리에 생긴다 |
| `wiki/sources/` 를 **넣었다** | `source-summary` 는 concept 도 entity 도 아니다. 둘 중 하나에 끼워 넣으면 그 디렉터리의 뜻이 흐려진다 |
| `wiki/postmortems/` 는 **lazy** | 빈 디렉터리를 미리 늘리면 Vault 를 읽는 사람이 없는 지식을 찾는다 |

---

## 2. Page type

12개다. `knowledge/schema.py:PAGE_DIRECTORIES` 가 type → 디렉터리 사상을 갖고,
그 사상 밖의 type 은 거부된다.

```
source-summary  entity  concept  architecture  decision  project
runbook  research  synthesis  comparison  question  postmortem
```

모든 page 를 같은 형식으로 강제하지 않는다. `_system/templates/` 에 네 개의
template 이 있고, 나머지 type 은 강제 항목(`# 제목`, `## Sources`)만 지킨다.

**type 을 바꾸면 경로가 바뀐다.** 조용히 옮기지 않는다 — `_validate` 가
`supersede 로 처리해야 한다` 로 거부한다. 기존 경로를 가리키던 link 가
전부 깨지는 것을 한 번의 `update` 로 일으키지 않기 위해서다.

---

## 3. Frontmatter

필수는 다섯 개뿐이다.

```yaml
id · type · status · created · updated
```

선택은 아홉 개다.

```yaml
title · sources · tags · related · supersedes · contradicts · evidence
confidence (low|medium|high) · source_count
```

### 왜 schema 밖 field 를 거부하는가

받으면 Codex 가 `owner:` 를, Claude 가 `author:` 를 쓰기 시작한다. 그 drift 는
조용히 누적되고, 나중에 어느 쪽이 맞는지 판정할 근거가 없다. 그래서
`validate()` 가 `schema 밖 frontmatter field` 로 거부한다.

### 왜 YAML 라이브러리를 쓰지 않는가

이 저장소는 stdlib 만 쓴다 (`tests/test_audit.py::test_no_external_dependencies`).
frontmatter 에 필요한 것은 scalar 와 문자열 list 뿐이다. 필요 없는 YAML 의
표현력(anchor, 중첩, 타입 추론)은 **받지 않는다** — 받으면 두 provider 가 같은
파일을 다르게 쓸 여지가 생긴다.

`render()` 의 field 순서는 고정이다. dict 순서에 맡기면 같은 지식이 provider
마다 다른 바이트가 되어 content hash 가 흔들리고, 외부 편집 탐지가 오탐으로
가득 찬다.

---

## 4. Source citation — 기계가 확인할 수 있어야 한다

`sources:` 의 모든 항목은 **저장 전에 실제로 확인된다**. 형식만 맞으면
통과하지 않는다.

| 형식 | 확인 내용 |
|---|---|
| `source:<source_id>` | `knowledge_sources` 에 그 행이 있는가 |
| `evidence:<evidence_id>` | `company_evidence_provenance` 에 있는가 (SELECT 뿐) |
| `checkpoint:<checkpoint_id>` | `company_checkpoints` 에 있는가 |
| `repo:<상대경로>` | 저장소에 그 파일이 있는가 |
| `wiki:<note-id>` | 그 note 가 ledger 에 있는가 |

이 규칙은 새로 만든 것이 아니다. 하네스의 long-term memory 가 같은 원칙을
쓴다 — "`evidence_type` 을 적는 것만으로는 부족하다. 기계가 확인할 수 있는
참조가 필요하고, 저장 전에 실제로 확인한다" (`docs/HARNESS.md`).

`question` 과 `runbook` 만 source 없이 존재할 수 있다. 전자는 "근거가 아직
없다" 가 그 page 의 내용이고, 후자는 절차이지 주장이 아니다.

---

## 5. 뜻이 정해진 heading

강제하는 것은 `# 제목` 과 `## Sources` 뿐이다. 아래 heading 은 **코드가 읽는다.**

| heading | 누가 읽는가 |
|---|---|
| `## Current Synthesis` `## Claims` `## Summary` `## Decision` `## Reasoning` | 모순 탐지가 여기서 주장을 뽑는다 |
| `## Sources` | provenance lint |
| `## Related` | link (주장으로 읽지 않는다) |
| `## Contradictions` `## Competing Interpretations` `## Superseded Claims` | 명시적 모순 관리. `--accept-conflict` 는 이 중 하나가 있을 때만 쓸 수 있다 |
| `## Open Questions` | lint 의 gaps 축 |

### 주장이 아닌 것을 주장으로 읽지 않는다

`## Sources` 의 `` `repo:docs/...` `` 나 runbook 의 셸 명령은 주장이 아니다.
초기 seed 24장 중 **8장이 정확히 그 이유로 거부됐다** — 두 page 가 같은 문서를
인용했다는 사실이 "모순" 으로 읽혔다. 그래서 `Note.claims()` 는
`NON_CLAIM_HEADINGS` 를 빼고, 코드 블록을 빼고, 백틱 밖에 실제 낱말이 둘 이상
남는 줄만 주장으로 본다 (`_is_prose`).

---

## 6. 검색 — Vector DB 없이

`knowledge/search.py` 는 df 가중 용어 겹침(BM25 의 축소판)을 쓴다.
`harness/context.py` 에 같은 기법이 있지만 import 하지 않는다 — 그 모듈은
harness 상태 DB 계층에 묶여 있어 Vault 검색이 harness 가용성에 의존하게 된다
(§56 위반). 복제 판단의 선례는 `company/cli.py:relax_encoding_errors` 다.

### 최소한의 한국어 stemming

형태소 분석기가 없으므로 조사·어미를 긴 것부터 **하나만** 떼고, 남은 길이가
2 미만이면 떼지 않는다 ("차이" → "차" 같은 과분석 방지).

이것이 없으면 "작업은" 과 "작업", "검증이" 와 "검증" 이 서로 다른 용어가 되어
검색과 모순 탐지가 조용히 실패한다. 실측으로 §17 의 예시가 겹침 0.17 로
임계값 아래였다.

### 왜 요약 축만으로는 안 되는가

처음에는 ledger 요약 축으로 먼저 좁히고 상위 후보의 본문만 읽는 2단 구조로
만들었다. **실측으로 실패했다** — "HIGH risk 와 Claude 호출 조건" 같은 질의는
요약 축과 한 낱말도 겹치지 않아 1단에서 후보가 0이 됐다. 지식은 요약이 아니라
본문에 있다. 그래서 한 번에 본문까지 읽어 순위를 매긴다 (§45 의
`ripgrep/full-text` 와 같은 선택).

§38 이 제약하는 것은 **provider context 에 무엇이 들어가는가**이고 그것은
`knowledge/context.py` 의 예산이 지킨다. 검색이 디스크에서 무엇을 읽는지와는
다른 축이다.

### qmd / BM25 / hybrid vector

optional optimization 으로 남긴다. page 수백 장 규모에서 수백 KB 를 읽는 비용은
측정할 수 없을 만큼 작다. **실제 retrieval 문제를 측정한 뒤** 도입한다 —
그것이 §45 가 요구한 순서다.

---

## 7. 모순 탐지가 판정하는 것과 하지 않는 것

두 경로가 있다.

```
강한 겹침    주제 겹침 ≥ 0.34  AND  반대 극성
약한 겹침    보편 주장 vs 부정  AND  공통 용어 ≥ 2  AND  그중 하나가 드물다
             AND 겹침 ≥ 0.12
```

약한 겹침 경로가 **보편 주장을 요구하는** 이유: "반대 극성 + 공통 용어 둘" 만
요구했더니 거짓 양성이 쏟아졌다. 한국어 설명문은 "…하지 않는다", "…없다" 를
늘 쓰기 때문에 관련 없는 두 문장이 자주 반대 극성이 된다. 그래서 약한 경로는
§17 이 실제로 가리킨 형태만 받는다.

변별력을 `df/n` 비율로 재는 이유: df 가중치는 코퍼스 크기에 따라 절대값이
움직여서 고정 임계값과 함께 쓸 수 없다. page 6장짜리 Vault 와 600장짜리
Vault 에서 같은 상수가 다른 뜻이 된다.

### 놓치는 것

의미 모순 전부를 잡지 못한다. 완곡한 표현, 조건이 다른 주장, 숫자만 다른
주장은 통과한다. 그것을 "탐지했다" 고 적지 않는다 — `lint` 의 provenance·stale
축이 함께 보고하고, 사람이 읽는 `## Contradictions` section 이 최종 안전망이다.

---

## 8. Lifecycle — 왜 내용 수정이 지위를 바꾸지 않는가

계약은 Vault 의 `_system/WIKI_SCHEMA.md` §8 에 있다. 여기 적는 것은 그 규칙이
왜 그 모양인가다.

### 실측

`commit()` 의 status 처리는 원래 이랬다.

```python
def commit(..., status: str = "canonical"):
    note.meta.setdefault("status", status)   # 죽은 줄
    if status:                               # 늘 참
        note.meta["status"] = status         # 무조건 덮어쓴다
```

기본값이 truthy 인 `"canonical"` 이었으므로 `setdefault` 는 한 번도 발화하지
못했고, 다음 줄이 후보가 적어 낸 것을 덮었다. `promote()` 는 거기에
`status="canonical"` 을 못박아 넘겼다. 결과적으로 **평범한 내용 수정이 전부
암묵적 lifecycle 전이**였다.

production 에서 실제로 일어났다.

    q-obsidian-headless-sync
    v1 new → v2 link → v3 supersede → v4 update → canonical 로 되살아남

누구도 되살리라고 하지 않았다. 그 page 의 오타를 고쳤을 뿐이다.

### 그래서 나눈 것

| 무엇을 주장하는가 | 어떻게 적는가 |
|---|---|
| 내용을 고친다 | status 를 주지 않는다 → 저장된 지위가 보존된다 |
| 지위를 옮긴다 | 전용 operation (`supersede`) |

`status` 인자의 뜻은 "이 operation 은 lifecycle 전이를 주장한다" 이고, 주지
않는 것은 아무것도 주장하지 않는다는 뜻이다.

### 왜 조용히 무시하지 않는가

후보 frontmatter 를 믿지 않기로 한 뒤에도 선택지가 둘 남는다: 무시하거나
거부하거나. **거부를 골랐다.** 제출한 내용과 저장된 내용이 말없이 달라지는
것은 위 버그와 같은 종류의 실패이기 때문이다. 그래서 `LIFECYCLE_VIOLATION` 은
`WRITE_CONFLICT` 와 다른 예외다 — 저것은 "그 사이 누가 먼저 썼다" 이고 이것은
"이 경로로는 그 전이를 할 수 없다" 다.

### 되살리는 operation 은 만들지 않았다

superseded 를 canonical 로 되돌리는 API 는 **없다**. 필요하다는 것이 실제로
관측된 적이 없고, 없는 동작을 문서로 먼저 만들면 그것이 계약이 된다.

### reconcile 은 다른 축이다

사람이 Obsidian 에서 직접 고친 것을 받아들이는 경로는 provider 의 일반 write
와 authority 가 다르다 (§14 — 사람의 편집이 provider 변경보다 높다).
`reconcile` 은 디스크의 내용을 그대로 받아 `external-edit` revision 으로
남기므로 위의 보존 규칙이 아니라 자기 정책을 따른다. 이 문서는 둘을 같은
규칙으로 적지 않는다.

---

## 9. Secret

`password` · API key · OAuth/session token · private key · credential 대입을
탐지하면 ingest 와 write 가 거부된다 (`SECRET_DETECTED`). candidate 표에도
남기지 않는다 — Vault 에 들어가기 전에 막는다.

완벽한 detector 는 없다. 목표는 "없는 것보다 낫다" 가 아니라 "명백한 것은
반드시 막는다" 이고, `SchemaViolation` 과 `SecretDetected` 를 **다른 예외로**
둔다. 하나는 고칠 일이고 하나는 사고다.
