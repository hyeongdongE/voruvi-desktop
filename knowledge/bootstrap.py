"""Vault 초기화 — 디렉터리, canonical schema, template, adapter.

`_system/WIKI_SCHEMA.md` 가 **유일한 truth** 다. `AGENTS.md` 와 `CLAUDE.md` 는
그것을 가리키는 얇은 adapter 다 (§1 후단). provider 별 규칙 파일을 각각
truth 로 만들면 Codex 와 Claude 가 같은 Vault 를 다른 계약으로 고치기 시작하고,
그 drift 는 조용히 누적된다.

이 저장소가 같은 패턴을 이미 쓴다 — repo 의 `CLAUDE.md` 와 `AGENTS.md` 는
`docs/` 의 공유 문서를 가리키는 얇은 adapter 이고, "shared policy 는 이 파일에
속하지 않는다" 고 명시한다.
"""

from __future__ import annotations

from pathlib import Path

from . import schema
from .gateway import Gateway
from .vault import ENV_DISABLED, ENV_VAULT, Vault

WIKI_SCHEMA = """# WIKI_SCHEMA — Provider-independent canonical 계약

이 파일이 **유일한 truth** 다. `AGENTS.md` 와 `CLAUDE.md` 는 이것을 가리키는
얇은 adapter 다. provider 별 규칙을 따로 두지 않는다.

집행하는 코드는 `knowledge/schema.py` 이고, 여기 적힌 것과 다르면 코드가 맞다.

---

## 0. Authority

    Raw Source + Company Evidence + Company Checkpoint + Gate/Authority
        = authoritative provenance

    Wiki
        = derived, maintained knowledge

충돌하면 **Evidence / Raw Source 가 이긴다.** Wiki 를 맞추려고 Evidence 를
고치지 않는다. Wiki 를 고치거나 conflict 로 표시한다.

---

## 1. 세 층

    raw/      사용자가 넣은 원본. ingest 후 **immutable**. LLM 이 고치지 않는다.
    wiki/     LLM 이 생성하고 유지하는 Markdown knowledge layer.
    _system/  이 계약과 template, manifest, lint 산출물.

---

## 2. Vault 파일을 직접 고치지 않는다

canonical Wiki 는 Gateway 를 지나서만 바뀐다.

    python -m company knowledge read <note-id>
    python -m company knowledge propose --file <후보.md> --reason "..."
    python -m company knowledge promote <candidate-id>

Vault 는 저장소 밖에 있으므로 provider 의 직접 `Write`/`Edit` 는 하네스
guard 가 이미 차단한다. 직접 편집은 사람이 Obsidian 에서 하는 것만 상정하고,
그때는 `EXTERNAL_EDIT_DETECTED` 로 감지해 `reconcile` 로 받아들인다.

---

## 3. Page type → 디렉터리

| type | 디렉터리 |
|---|---|
{TYPE_TABLE}

---

## 4. Frontmatter

필수는 다섯 개뿐이다. 모든 field 를 모든 note 에 강제하지 않는다.

```yaml
---
id: decision-codex-first        # kebab-case slug, Vault 전체에서 유일
type: decision                  # 위 표의 type
status: canonical               # candidate | canonical | superseded | archived
created: 2026-09-22
updated: 2026-09-22
sources:                        # provenance. 아래 §5 형식만 받는다
  - evidence:ev_...
tags:
  - ai-company
---
```

선택: `title` `supersedes` `related` `contradicts` `evidence` `confidence`
(`low|medium|high`) `source_count`.

schema 밖 field 는 거부된다 — 받으면 두 provider 가 서로 다른 field 를 쓴다.

---

## 5. Source citation — 기계가 확인할 수 있어야 한다

`sources:` 의 모든 항목은 저장 전에 **실제로 확인된다.** 형식만 맞으면
통과하지 않는다.

    source:<source_id>          raw/ 에 ingest 된 Raw Source
    evidence:<evidence_id>      Company Evidence provenance
    checkpoint:<checkpoint_id>   Company Checkpoint
    repo:<상대경로>              AI Company 저장소 파일
    wiki:<note-id>              다른 Wiki page
    task:<task_id>              Harness Task (읽기만 한다)
    run:<run_id>                Harness test/review run (읽기만 한다)

`question` 과 `runbook` 만 source 없이 존재할 수 있다 — 전자는 "근거가 아직
없다" 가 내용이고, 후자는 절차이지 주장이 아니다.

본문에는 `## Sources` section 을 둔다. Wiki → Source 로 되돌아갈 수 있어야 한다.

---

## 6. 본문 구조

강제하는 것은 `# 제목` 하나와 `## Sources` 뿐이다. 나머지는 page type 에 맞게
쓴다. 아래 heading 은 **뜻이 정해져 있다.**

    ## Current Synthesis        현재 유지되는 주장. lint 가 provenance 를 본다
    ## Claims                   같음 (Current Synthesis 가 없을 때)
    ## Sources                  provenance
    ## Related                  의미 있는 관계
    ## Contradictions           모순을 지우지 않고 관리한다
    ## Competing Interpretations
    ## Superseded Claims
    ## Open Questions           아직 자료로 해결되지 않은 것

### `experience` — 일에서 배운 재사용 가능한 교훈

Evidence 는 무슨 일이 있었나, Experience 는 거기서 무엇을 배웠나, 일반
Knowledge 는 회사가 계속 알아야 할 것이다. 셋을 섞지 않는다.

    experience_type: ARCHITECTURE_DECISION | FAILURE_PATTERN | RECOVERY_PATTERN |
                     SECURITY_BOUNDARY | TEST_PATTERN | PERFORMANCE_FINDING |
                     TOOLING_LESSON | PROVIDER_LIMITATION | WORKFLOW_PATTERN |
                     DOMAIN_LESSON
    harvest_id:      어느 harvest 가 거뒀나 (선택)
    observed_commit: 관측 당시 Git HEAD (선택, 낡음 판단용)

필수 section — 사실과 교훈을 떼어 둔다:

    ## Problem
    ## Observed Facts           관측된 사실. provenance 가 직접 받친다
    ## Lesson                   유도한 교훈. 모순 탐지가 보는 주장은 여기뿐
    ## Applies When             과잉 일반화를 막는 경계
    ## Does Not Apply When

선택: `## Attempted Approaches` `## Failed Approaches` `## Resolution`.
`sources:` 에 실제 일의 참조(`evidence:` `checkpoint:` `task:` `run:`)가 하나
이상 있어야 한다. `confidence` 는 적지 않는다.

---

## 7. 모순을 지우지 않는다

새 source 가 기존 주장을 strengthen / challenge / contradict / supersede 할 수
있다. "새 source 가 왔으니 기존 내용 삭제" 는 금지다.

    같은 주제 + 반대 극성          → KNOWLEDGE_CONFLICT 로 올라간다
    명시적 contradicts: 선언        → 같음
    대체가 맞다면                   → supersedes: 와 status: superseded
    둘 다 유효하다면                → ## Competing Interpretations

어떤 source 가 어떤 주장을 지지하는지 추적한다.

---

## 8. Lifecycle

    RAW → CANDIDATE → VALIDATED → CANONICAL

provider 는 "내가 썼으니 canonical" 이라고 결정할 수 없다. `promote` 는
결정론적 검사(schema, 경로, provenance 실체, base version 신선도, 의미 충돌,
중복)를 통과해야만 commit 한다.

### 내용 수정은 lifecycle 전이가 아니다

    새 note            status 를 주지 않으면 canonical
    기존 note          status 를 주지 않으면 **저장된 lifecycle 을 보존**
    superseded note    일반 update 를 해도 superseded 그대로

page 를 고치는 것과 그 page 의 지위를 바꾸는 것은 다른 일이다. 그래서 일반
update 는 지위를 건드리지 않는다.

lifecycle 전이는 **전용 operation** 으로만 한다. 지금 있는 것은 `supersede`
하나다. superseded 를 다시 canonical 로 만드는 operation 은 **없다**.

### 후보 frontmatter 는 lifecycle 권한을 갖지 않는다

일반 update 의 frontmatter 에 현재와 다른 `status:` 를 적으면 그 write 는

    LIFECYCLE_VIOLATION

으로 거부된다. 조용히 무시하지도, 받아들이지도 않는다 — 제출한 것과 저장된
것이 말없이 달라지는 것 자체가 사고이기 때문이다.

`status: candidate` 는 예외다. template 기본값이자 "아직 승격 전" 표식이며
lifecycle 주장이 아니다.

### 이 규칙은 provider 와 무관하다

Codex 와 Claude 에 같은 규칙이 적용된다. 누가 썼는지는 lifecycle 판정을
바꾸지 않는다.

revision 은 append-only 다. 과거 revision 을 고쳐 지위를 바꾸지 않는다.

`reconcile` 은 여기 해당하지 않는다 — 사람이 Obsidian 에서 직접 고친 것을
받아들이는 별도의 external-edit 경로이고, 자기 정책을 따른다 (§14).

---

## 9. 동시성

    note_id + version + content_hash

읽을 때 version 과 hash 를 받고, 쓸 때 `base_version` / `base_hash` 로 되돌린다.
현재와 다르면 `WRITE_CONFLICT` 다. Silent overwrite 도 last-writer-wins 도 없다.

서로 다른 note 에 대한 쓰기는 병렬로 성공한다. Vault 전체 lock 을 쓰지 않는다.

---

## 10. index.md 와 log.md

    index.md    ledger 에서 **생성**된다. 직접 고치지 말 것
    log.md      append-only. 과거 entry 를 다시 쓰지 말 것

`wiki/` 바로 아래에 있는 것은 이 둘뿐이다. `overview` 는 특수 파일이 아니라
`type: concept` 인 보통의 note 이므로 다른 note 와 같은 규칙으로

    wiki/concepts/overview.md

에 있고, Gateway 를 지나 고친다. 상위 synthesis 로서 모든 세부를 담지 않고
link 한다.

`log.md` entry 형식:

    ## [YYYY-MM-DD] <operation> | <summary>

---

## 11. Secret

password · API key · OAuth token · session token · private key · credential 을
Vault 에 넣지 않는다. 탐지되면 ingest 와 write 가 거부된다.

---

## 12. Link

의미 있는 관계만 만든다. 모든 고유명사를 wikilink 로 만들지 않는다.
Graph 가 예뻐 보이기 위한 link 는 만들지 않는다.
"""

ADAPTER = """# {NAME} — thin adapter

이 파일은 규칙을 담지 않는다. canonical Wiki 계약은 한 곳에만 있다:

    _system/WIKI_SCHEMA.md

Codex 와 Claude 는 **같은** 계약을 쓴다. provider 별 규칙 파일을 truth 로
만들면 같은 Vault 가 두 계약으로 갈라진다.

Vault 파일을 직접 고치지 말 것. Gateway 를 지난다:

    python -m company knowledge status
    python -m company knowledge search "<질의>"
    python -m company knowledge read <note-id>
    python -m company knowledge propose --file <후보.md> --reason "..."
    python -m company knowledge promote <candidate-id>
    python -m company knowledge lint
"""

TEMPLATES: dict[str, str] = {
    "concept.md": """---
id: <kebab-case-slug>
type: concept
status: candidate
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
sources:
  - repo:<경로>
tags:
  - ai-company
---

# <개념 이름>

한 줄 요약. index.md 가 이 줄을 쓴다.

## Current Synthesis

- 현재 유지되는 주장.

## Related

- [[다른-page]]

## Sources

- `repo:<경로>` — 무엇을 근거로 했는가
""",
    "decision.md": """---
id: decision-<slug>
type: decision
status: candidate
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
sources:
  - evidence:<evidence_id>
tags:
  - ai-company
---

# <결정 한 줄>

## Decision

무엇을 정했는가.

## Reasoning

왜. 근거는 Sources 로 되돌아갈 수 있어야 한다.

## Alternatives Considered

## Sources

- `evidence:<evidence_id>`
""",
    "question.md": """---
id: q-<slug>
type: question
status: candidate
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
tags:
  - ai-company
---

# <질문>

## Why It Matters

## What Would Answer It

## Sources

- (아직 없다. 그것이 이 page 의 내용이다)
""",
    "synthesis.md": """---
id: synth-<slug>
type: synthesis
status: candidate
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
sources:
  - wiki:<note-id>
tags:
  - ai-company
---

# <엮은 주제>

## Current Synthesis

## Contradictions

## Related

- [[엮은-page-1]]
- [[엮은-page-2]]

## Sources

- `wiki:<note-id>`
""",
}

OVERVIEW = """---
id: overview
type: concept
status: canonical
created: {TODAY}
updated: {TODAY}
sources:
  - repo:docs/second-brain/ARCHITECTURE.md
tags:
  - ai-company
---

# AI Company — Overview

AI Company 의 상위 synthesis. **모든 세부를 담지 않는다** — 관련 page 로 link 한다.

## Current Architecture

(seed 후 채워진다)

## Active Major Projects

## Key Decisions

## Important Concepts

## Major Unresolved Questions

## Sources

- `repo:docs/second-brain/ARCHITECTURE.md`
"""

LOG_HEADER = """# Log

append-only operational history. 과거 entry 를 다시 쓰지 않는다.

    ## [YYYY-MM-DD] <operation> | <summary>
"""

README = """# Brain — AI Company Organizational Memory

Obsidian Vault 다. 이 디렉터리를 Obsidian Desktop 에서 Vault 로 열면 된다.

**canonical page 를 직접 고치기 전에** `_system/WIKI_SCHEMA.md` 를 읽을 것.
직접 편집은 감지되고(`EXTERNAL_EDIT_DETECTED`) 사람 입력으로 받아들여지지만,
Wiki 는 기본적으로 LLM 이 유지하는 layer 다.

생각을 넣고 싶으면 `raw/inbox/human-notes/` 에 파일로 남긴다 — ingest 대상
Source 로 처리된다.

설정:

    {ENV_VAULT}=<이 디렉터리>   Vault 위치
    {ENV_DISABLED}=1            Knowledge Layer 끄기 (Company 는 그대로 동작한다)
"""


def initialize(repository: Path | str, vault_path: Path | str | None = None,
               *, company_session_id: str | None = None,
               db_path: Path | str | None = None,
               gateway: Gateway | None = None) -> dict:
    if gateway is not None:
        if (gateway.root != Path(repository).resolve() or
            vault_path is None or gateway.vault.root != Path(vault_path).resolve() or
            db_path is None or gateway.ledger.path.resolve() != Path(db_path).resolve() or
            gateway.company_session_id != company_session_id):
            raise ValueError("bootstrap Gateway binding mismatch")
    else:
        gateway = Gateway(repository, vault=vault_path, db_path=db_path,
                          company_session_id=company_session_id)
    vault: Vault = gateway.vault
    created: list[str] = []
    for directory in vault.layout.directories():
        if not directory.exists():
            directory.mkdir(parents=True, exist_ok=True)
            created.append(str(directory.relative_to(vault.root)))

    type_table = "\n".join(
        f"| `{page_type}` | `wiki/{directory}/` |"
        for page_type, directory in sorted(schema.PAGE_DIRECTORIES.items()))
    files = {
        "_system/WIKI_SCHEMA.md": WIKI_SCHEMA.replace("{TYPE_TABLE}", type_table),
        "_system/AGENTS.md": ADAPTER.format(NAME="AGENTS"),
        "_system/CLAUDE.md": ADAPTER.format(NAME="CLAUDE"),
        "README.md": README.format(ENV_VAULT=ENV_VAULT, ENV_DISABLED=ENV_DISABLED),
    }
    for name, content in TEMPLATES.items():
        files[f"_system/templates/{name}"] = content

    written = []
    for relative, content in files.items():
        target = vault.resolve(relative)
        if target.exists() and target.read_text(encoding="utf-8") == content:
            continue
        vault.atomic_write(relative, content)
        written.append(relative)

    if not vault.layout.log.exists():
        vault.atomic_write("wiki/log.md", LOG_HEADER)
        written.append("wiki/log.md")

    # overview 는 canonical note 이므로 ledger 를 지난다.
    #
    # ledger 에 행이 있는데 Vault 에 파일이 없는 경우를 **스스로 고친다.**
    # 다른 Vault 경로로 ledger 를 쓴 뒤 새 Vault 를 초기화하면 정확히 그 상태가
    # 된다. "행이 있으면 건너뛴다" 로 두면 overview.md 가 없는 Vault 가 남고
    # lint 가 그때서야 발화한다 — 초기화가 자기 결과를 보장하는 편이 낫다.
    overview_created = False
    if not _has_overview_file(vault):
        with gateway.ledger.connect() as conn:
            row = gateway.ledger.note(conn, "overview")
        gateway.commit(
            OVERVIEW.format(TODAY=schema.today()),
            base_version=int(row["version"]) if row else 0,
            base_hash=row["content_hash"] if row else "",
            writer="harness", provider="harness",
            operation="update" if row else "new",
            summary="vault initialized", status="canonical")
        overview_created = True
    gateway.rebuild_index()
    gateway.log("init", f"vault initialized at {vault.root}")
    return {"vault": str(vault.root), "directories": created,
            "files": written, "overview_created": overview_created}


def _has_overview_file(vault: Vault) -> bool:
    return vault.layout.overview.is_file()
