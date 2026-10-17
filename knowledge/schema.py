"""Wiki Schema — Provider-independent canonical 계약.

Codex 와 Claude 가 서로 다른 규칙으로 Wiki 를 고치면 Wiki 는 지식이 아니라
두 provider 의 흔적이 된다. 그래서 규칙은 **한 곳**에만 있다.

    _system/WIKI_SCHEMA.md   사람과 provider 가 읽는 계약 (Vault 안)
    knowledge/schema.py      그 계약을 집행하는 코드 (이 파일)
    _system/AGENTS.md        WIKI_SCHEMA 를 가리키는 얇은 adapter
    _system/CLAUDE.md        WIKI_SCHEMA 를 가리키는 얇은 adapter

provider 별 규칙 파일을 truth 로 만들지 않는다. adapter 는 가리키기만 한다.

## 왜 YAML 라이브러리를 쓰지 않는가

이 저장소는 stdlib 만 쓴다 (`tests/test_audit.py::test_no_external_dependencies`).
frontmatter 에 필요한 것은 scalar 와 문자열 list 뿐이므로 40줄로 충분하다.
필요 없는 YAML 의 표현력(anchor, 중첩, 타입 추론)은 **받지 않는다** — 받으면
두 provider 가 같은 파일을 다르게 쓸 여지가 생긴다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .errors import SchemaViolation, SecretDetected

#: Page type → Wiki 하위 디렉터리.
#:
#: §21 의 초기안에서 `company/` 를 뺐다 — AI Company 자신은 `overview.md` 와
#: concept/entity page 가 이미 다루고, 디렉터리를 하나 더 두면 같은 지식이 두
#: 자리에 생긴다. 대신 `sources/` 를 넣었다: source-summary page 는 concept 도
#: entity 도 아니어서 둘 중 하나에 끼워 넣으면 그 디렉터리의 뜻이 흐려진다.
PAGE_DIRECTORIES: dict[str, str] = {
    "source-summary": "sources",
    "entity": "entities",
    "concept": "concepts",
    "architecture": "concepts",
    "decision": "decisions",
    "project": "projects",
    "runbook": "runbooks",
    "research": "research",
    "synthesis": "syntheses",
    "comparison": "syntheses",
    "question": "questions",
    "postmortem": "postmortems",
    "experience": "experiences",
}

PAGE_TYPES = frozenset(PAGE_DIRECTORIES)

#: 초기에 만드는 디렉터리. `postmortems/` 는 첫 note 가 생길 때 만든다 —
#: 빈 디렉터리를 미리 늘리면 Vault 를 읽는 사람이 없는 지식을 찾게 된다.
SEEDED_DIRECTORIES = tuple(sorted(set(PAGE_DIRECTORIES.values())
                                  - {"postmortems", "experiences"}))

STATUSES = frozenset({"candidate", "canonical", "superseded", "archived"})

REQUIRED_FIELDS = ("id", "type", "status", "created", "updated")

#: 여러 값을 받는 field. 하나만 적어도 list 로 정규화한다.
LIST_FIELDS = frozenset({"sources", "tags", "related", "supersedes",
                         "contradicts", "evidence"})

SCALAR_FIELDS = frozenset({"id", "type", "status", "created", "updated",
                           "confidence", "source_count", "title",
                           "experience_type", "harvest_id", "observed_commit"})

KNOWN_FIELDS = LIST_FIELDS | SCALAR_FIELDS

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WIKILINK = re.compile(r"\[\[([^\]|#]+?)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")

#: 사실적 주장을 담는 section. provenance lint 가 이 section 을 본다.
#:
#: `## Decision` 과 `## Reasoning` 을 함께 넣는다 — decision page 의 주장은
#: 거기 있고, 빼면 decision 끼리의 모순을 볼 수 없다.
CLAIM_HEADINGS = ("## Current Synthesis", "## Claims", "## Summary",
                  "## Decision", "## Reasoning", "## Lesson")

#: **주장이 아닌** section. 모순 탐지와 provenance 검사에서 뺀다.
#:
#: 이것이 없으면 `## Sources` 의 `` `repo:docs/...` `` 같은 줄이 "주장" 으로
#: 올라와 서로 모순으로 판정된다. 실측으로 초기 seed 20장 중 8장이 그 이유로
#: 거부됐다 — 두 page 가 같은 문서를 인용했다는 사실이 모순으로 읽혔다.
NON_CLAIM_HEADINGS = ("## Sources", "## Related", "## Open Questions",
                      "## Alternatives Considered", "## Contradictions",
                      "## Competing Interpretations", "## Superseded Claims",
                      "## Problem", "## Observed Facts", "## Applies When",
                      "## Does Not Apply When", "## Attempted Approaches",
                      "## Failed Approaches", "## Resolution")

#: 모순을 지우지 않고 관리하기 위한 명시적 구조 (§18).
CONTRADICTION_HEADINGS = ("## Contradictions", "## Competing Interpretations",
                          "## Superseded Claims")

SOURCES_HEADING = "## Sources"

# ------------------------------------------------------------- experience
#
# Experience 는 **Evidence 에서 배운 재사용 가능한 교훈**이다. Evidence(무슨 일이
# 있었나)도, 일반 Knowledge(회사가 계속 알아야 할 것)도 아니다. 그래서 세 칸을
# 떼어 둔다:
#
#     ## Observed Facts   관측된 사실. provenance 가 직접 받친다
#     ## Lesson           그 사실에서 유도한 교훈. 모순 탐지가 보는 주장은 여기뿐
#     ## Applies When / ## Does Not Apply When   과잉 일반화를 막는 경계
#
# 종류는 작게 시작한다. 늘리면 판번(`EXPERIENCE_SCHEMA_VERSION`)을 올린다.
EXPERIENCE_SCHEMA_VERSION = 1

EXPERIENCE_TYPES = frozenset({
    "ARCHITECTURE_DECISION", "FAILURE_PATTERN", "RECOVERY_PATTERN",
    "SECURITY_BOUNDARY", "TEST_PATTERN", "PERFORMANCE_FINDING",
    "TOOLING_LESSON", "PROVIDER_LIMITATION", "WORKFLOW_PATTERN",
    "DOMAIN_LESSON",
})

EXPERIENCE_REQUIRED_SECTIONS = ("## Problem", "## Observed Facts", "## Lesson",
                                "## Applies When", "## Does Not Apply When")

#: Experience 는 **실제 일**에서 나와야 한다. `repo:` 나 `wiki:` 만으로는 부족하다
#: — 파일이 있다는 것은 그 교훈을 겪었다는 증거가 아니다.
EXPERIENCE_EVIDENCE_PREFIXES = ("evidence:", "checkpoint:", "task:", "run:")

#: Vault 에 들어가면 안 되는 것 (§67). 탐지되면 write 를 거부한다.
#: 완벽한 detector 는 없다. 그러나 "없는 것보다" 가 아니라 "명백한 것은 반드시
#: 막는다" 가 목표다 — 모호한 것은 사람에게 보이도록 lint 가 함께 보고한다.
SECRET_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bsk-(?:(?:proj|svcacct)-)?[A-Za-z0-9_-]{16,}", "OpenAI 형식 API key"),
    (r"\bsk-ant-[A-Za-z0-9_\-]{16,}", "Anthropic 형식 API key"),
    (r"\bghp_[A-Za-z0-9]{20,}", "GitHub personal access token"),
    (r"\bgithub_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained token"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key id"),
    (r"\bey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
     "JWT 형식 토큰"),
    (r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----", "private key"),
    (r"(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|"
     r"client[_-]?secret)\b\s*[:=]\s*['\"]?[^\s'\"#]{8,}", "credential 대입"),
)


@dataclass
class Note:
    """Wiki page 한 장. frontmatter + 본문."""

    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""

    @property
    def note_id(self) -> str:
        return str(self.meta.get("id", ""))

    @property
    def type(self) -> str:
        return str(self.meta.get("type", ""))

    @property
    def status(self) -> str:
        return str(self.meta.get("status", ""))

    @property
    def title(self) -> str:
        for line in self.body.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return str(self.meta.get("title") or self.note_id)

    @property
    def summary(self) -> str:
        """첫 문단 한 줄. index.md 의 one-line summary 로 쓴다."""
        for line in self.body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "---", ">", "|")):
                continue
            return stripped.lstrip("-* ").strip()
        return ""

    @property
    def sources(self) -> list[str]:
        return [str(x) for x in self.meta.get("sources", [])]

    def links(self) -> list[str]:
        return sorted({m.strip() for m in WIKILINK.findall(self.body)})

    def section(self, heading: str) -> str:
        """`## X` 한 절의 본문. 없으면 빈 문자열.

        progressive expansion 이 page 전체가 아니라 절만 읽을 수 있어야 한다 —
        그것이 §38 의 `selective section` 단계다.
        """
        lines = self.body.splitlines()
        target = heading.strip().lower()
        level = len(heading) - len(heading.lstrip("#"))
        out: list[str] = []
        collecting = False
        for line in lines:
            if line.strip().lower() == target:
                collecting = True
                continue
            if collecting:
                if line.startswith("#"):
                    here = len(line) - len(line.lstrip("#"))
                    if here <= level:
                        break
                out.append(line)
        return "\n".join(out).strip()

    def headings(self) -> list[str]:
        return [line.strip() for line in self.body.splitlines()
                if line.startswith("#")]

    def claims(self) -> list[str]:
        """사실적 주장으로 취급하는 줄.

        문단 전체를 한 덩어리로 보면 긴 page 에서 모순이 희석된다. 그래서
        문장/불릿 단위로 쪼갠다.

        **주장이 아닌 것은 넣지 않는다** — provenance 줄, 관계 목록, 코드 블록,
        셸 명령. 넣으면 "같은 문서를 인용했다" 가 모순으로 읽힌다.
        """
        text = "\n".join(self._claim_sections()) or self._claim_body()
        out: list[str] = []
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", "|", ">")):
                continue
            line = line.lstrip("-*0123456789. ").strip()
            if not _is_prose(line):
                continue
            for piece in re.split(r"(?<=[.。!?])\s+|(?<=다)\.\s*", line):
                piece = piece.strip()
                if _is_prose(piece):
                    out.append(piece)
        return out

    def _claim_sections(self) -> list[str]:
        return [text for text in (self.section(h) for h in CLAIM_HEADINGS)
                if text]

    def _claim_body(self) -> str:
        """주장 section 이 없을 때의 대체. 주장 아닌 section 은 빼고 돌려준다."""
        excluded = {h.strip().lower() for h in NON_CLAIM_HEADINGS}
        kept: list[str] = []
        skipping = False
        fenced = False
        for line in self.body.splitlines():
            if line.strip().startswith("```"):
                fenced = not fenced
                continue
            if fenced:
                continue
            if line.startswith("##"):
                skipping = line.strip().lower() in excluded
                continue
            if not skipping:
                kept.append(line)
        return "\n".join(kept)


#: 셸 명령·경로·식별자만으로 된 줄. 주장이 아니다.
_SHELL = re.compile(r"^\s*(?:\$|#!|python\s+-m|pip\s|npm\s|git\s|cd\s|ob\s|"
                    r"export\s|cp\s|mv\s|rm\s|sudo\s)")


def _is_prose(line: str) -> bool:
    """이 줄이 사실을 주장하는 산문인가.

    최소 길이만 보면 `` `source:ksrc_...` — `raw/sources/...` `` 같은 줄이
    주장으로 들어온다. 그래서 **백틱 밖에 실제 낱말이 남는가**를 함께 본다.
    """
    if len(line) < 8:
        return False
    if _SHELL.match(line):
        return False
    bare = re.sub(r"`[^`]*`", " ", line)
    bare = re.sub(r"\[\[[^\]]*\]\]", " ", bare)
    words = [w for w in re.split(r"[\s,·:;—\-()\[\]/]+", bare) if len(w) > 1]
    return len(bare.strip()) >= 8 and len(words) >= 2


# ------------------------------------------------------------- frontmatter

def parse(text: str) -> Note:
    """`---` frontmatter 를 가진 Markdown 을 Note 로 읽는다."""
    if not text.startswith("---"):
        return Note({}, text)
    lines = text.splitlines()
    closing = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"),
                   None)
    if closing is None:
        return Note({}, text)
    meta: dict[str, Any] = {}
    key: str | None = None
    for raw in lines[1:closing]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.lstrip().startswith("- ") and key:
            meta.setdefault(key, [])
            if not isinstance(meta[key], list):
                meta[key] = [meta[key]] if meta[key] != "" else []
            meta[key].append(_scalar(raw.lstrip()[2:]))
            continue
        if ":" not in raw:
            continue
        name, _, value = raw.partition(":")
        key = name.strip()
        value = value.strip()
        meta[key] = _scalar(value) if value else ""
    for name in LIST_FIELDS:
        if name in meta and not isinstance(meta[name], list):
            meta[name] = [meta[name]] if meta[name] not in ("", None) else []
    body = "\n".join(lines[closing + 1:]).lstrip("\n")
    return Note(meta, body)


def _scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value.strip()


def render(note: Note) -> str:
    """Note 를 canonical Markdown 문자열로. **결정론적 순서**로 적는다.

    dict 순서에 맡기면 같은 지식이 provider 마다 다른 바이트가 되어 content
    hash 가 흔들린다. 그러면 외부 편집 탐지가 오탐으로 가득 찬다.
    """
    order = ("id", "type", "status", "title", "experience_type", "harvest_id",
             "observed_commit", "created", "updated",
             "confidence", "source_count", "supersedes", "contradicts",
             "related", "evidence", "sources", "tags")
    keys = [k for k in order if k in note.meta]
    keys += sorted(k for k in note.meta if k not in order)
    out = ["---"]
    for key in keys:
        value = note.meta[key]
        if key in LIST_FIELDS or isinstance(value, (list, tuple)):
            items = list(value) if isinstance(value, (list, tuple)) else [value]
            items = [str(x) for x in items if str(x).strip()]
            if not items:
                continue
            out.append(f"{key}:")
            out.extend(f"  - {item}" for item in items)
        else:
            if str(value).strip() == "":
                continue
            out.append(f"{key}: {value}")
    out.append("---")
    out.append("")
    out.append(note.body.rstrip() + "\n")
    return "\n".join(out)


# ---------------------------------------------------------------- 검사

def scan_secrets(text: str) -> list[str]:
    """§67 — 자격증명은 Wiki 에 들어가지 않는다."""
    found = []
    for pattern, label in SECRET_PATTERNS:
        if re.search(pattern, text):
            found.append(label)
    return found


def validate(note: Note, *, strict_provenance: bool = True) -> list[str]:
    """Schema 위반 목록. 빈 list 면 통과.

    예외를 던지지 않고 목록을 돌려준다 — lint 는 **전부** 보고해야 하고, 첫
    위반에서 멈추면 사람이 같은 page 를 여러 번 고치게 된다.
    """
    problems: list[str] = []
    meta = note.meta
    for name in REQUIRED_FIELDS:
        if not str(meta.get(name, "")).strip():
            problems.append(f"필수 frontmatter 누락: {name}")
    note_id = str(meta.get("id", ""))
    if note_id and not SLUG.match(note_id):
        problems.append(f"id 는 kebab-case slug 여야 한다: {note_id}")
    page_type = str(meta.get("type", ""))
    if page_type and page_type not in PAGE_TYPES:
        problems.append(f"알 수 없는 page type: {page_type} "
                        f"(허용: {', '.join(sorted(PAGE_TYPES))})")
    status = str(meta.get("status", ""))
    if status and status not in STATUSES:
        problems.append(f"알 수 없는 status: {status}")
    for name in ("created", "updated"):
        value = str(meta.get(name, ""))
        if value and not ISO_DATE.match(value):
            problems.append(f"{name} 는 YYYY-MM-DD 여야 한다: {value}")
    unknown = sorted(set(meta) - KNOWN_FIELDS)
    if unknown:
        problems.append(f"schema 밖 frontmatter field: {', '.join(unknown)}")
    if not note.body.strip():
        problems.append("본문이 비어 있다")
    elif not any(line.startswith("# ") for line in note.body.splitlines()):
        problems.append("`# 제목` 이 없다")
    confidence = str(meta.get("confidence", ""))
    if confidence and confidence not in {"low", "medium", "high"}:
        problems.append(f"confidence 는 low|medium|high: {confidence}")
    for name in ("experience_type", "harvest_id", "observed_commit"):
        if page_type != "experience" and str(meta.get(name, "")).strip():
            problems.append(f"{name} 는 experience page 에만 쓴다")
    if page_type == "experience":
        problems.extend(_validate_experience(note))

    # provenance — question 과 runbook 은 source 없이 존재할 수 있다.
    # question 은 "아직 근거가 없다" 는 것이 그 page 의 내용이고,
    # runbook 은 절차이지 주장이 아니다.
    if strict_provenance and page_type not in ("question", "runbook"):
        if not note.sources:
            problems.append("frontmatter `sources` 가 비어 있다 — "
                            "사실적 주장에는 provenance 가 필요하다 (§27)")
        if SOURCES_HEADING not in note.headings():
            problems.append(f"`{SOURCES_HEADING}` section 이 없다")

    secrets = scan_secrets(render(note))
    if secrets:
        problems.append(f"자격증명으로 보이는 내용: {', '.join(secrets)}")
    return problems


def _validate_experience(note: Note) -> list[str]:
    problems: list[str] = []
    kind = str(note.meta.get("experience_type", ""))
    if kind not in EXPERIENCE_TYPES:
        problems.append(f"experience_type 이 없거나 알 수 없다: {kind or '(없음)'} "
                        f"(허용: {', '.join(sorted(EXPERIENCE_TYPES))})")
    if str(note.meta.get("confidence", "")).strip():
        # 확신도는 주장이지 근거가 아니다. 근거는 sources 가 말한다.
        problems.append("experience 는 confidence 를 적지 않는다 — "
                        "근거는 sources 로만 말한다")
    headings = {h.lower() for h in note.headings()}
    for heading in EXPERIENCE_REQUIRED_SECTIONS:
        if heading.lower() not in headings:
            problems.append(f"experience 에 `{heading}` section 이 없다")
        elif not note.section(heading):
            problems.append(f"experience 의 `{heading}` 이 비어 있다")
    if not any(ref.startswith(EXPERIENCE_EVIDENCE_PREFIXES)
               for ref in note.sources):
        problems.append("experience 는 실제 일의 provenance 가 필요하다 "
                        f"({', '.join(EXPERIENCE_EVIDENCE_PREFIXES)} 중 하나)")
    return problems


def assert_valid(note: Note, **kwargs: Any) -> None:
    problems = validate(note, **kwargs)
    if not problems:
        return
    secret = [p for p in problems if "자격증명" in p]
    if secret:
        raise SecretDetected("; ".join(secret))
    raise SchemaViolation("; ".join(problems))


def path_for(note: Note) -> str:
    """Note 의 canonical Vault 상대 경로."""
    directory = PAGE_DIRECTORIES.get(note.type)
    if directory is None:
        raise SchemaViolation(f"알 수 없는 page type: {note.type}")
    return f"wiki/{directory}/{note.note_id}.md"


def today() -> str:
    return date.today().isoformat()
