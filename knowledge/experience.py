"""Typed Experience — 명시된 교훈을 Experience note 로 만들고, 기억할 가치를 판정한다.

## 무엇이 입력인가

**관측 가능한 기록에 명시된 교훈**뿐이다. 지금은 Company Checkpoint 요약의
선택 칸 `lessons` 가 그 자리다 (`docs/second-brain/LEARNING.md`). private
reasoning·scratchpad·provider transcript 는 입력이 아니다 — 이 모듈은 그런 것을
받을 인터페이스 자체가 없다.

    {"type": "SECURITY_BOUNDARY", "title": "...", "problem": "...",
     "observed_facts": ["..."], "lesson": "...",
     "applies_when": ["..."], "does_not_apply_when": ["..."],
     "attempted_approaches": [...], "failed_approaches": [...],
     "resolution": "...", "task_refs": [182], "evidence_refs": ["ev_..."],
     "run_refs": [12], "related": ["note-id"], "supersedes": ["note-id"]}

## 가치 판정은 확률이 아니다

다섯 물음에 **예/아니오와 이유**로 답한다. confidence 숫자를 만들지 않는다.

    REUSABLE         다른 일에 쓰일 경계(적용/비적용 조건)가 있는가
    NOVEL            이미 아는 교훈이 아닌가 (harvester 가 Vault 와 대조해 채운다)
    EVIDENCE_BACKED  기록된 곳(checkpoint) 말고 **실제 일**의 참조가 있는가
    SPECIFIC         일반론("테스트가 중요하다")이 아닌 구체적 교훈인가
    DURABLE          이번 일에만 쓰이는 값(Task 번호·id·날짜)에 묶이지 않았는가

하나라도 아니오면 NOISE 다. NOISE 도 기록된다 — "무엇을 버렸나" 가 보여야
버린 판단을 검토할 수 있다.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterable

from . import schema, search

WORTHINESS_AXES = ("REUSABLE", "NOVEL", "EVIDENCE_BACKED", "SPECIFIC", "DURABLE")

#: Vault 안의 기존 지식과의 관계. harvester 가 정한다.
RELATIONS = ("NEW", "EXTENDS_EXISTING", "CONTRADICTS_EXISTING", "DUPLICATE",
             "SUPERSEDES_EXISTING")

#: 교훈이 이만큼의 구별되는 낱말을 갖지 못하면 구체적이라 볼 수 없다.
MIN_LESSON_TERMS = 5

#: 어디에나 참인 말. 기억해도 다음 일을 바꾸지 못한다.
GENERIC_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"^\s*(testing|tests?) (is|are) important",
    r"^\s*review (carefully|thoroughly)",
    r"^\s*be (careful|thorough)",
    r"^\s*always (test|check|verify)\b",
    r"테스트(가|는)? 중요",
    r"꼼꼼(히|하게)",
    r"^\s*주의(해야|하라|한다)",
    r"잘 확인(해야|하라|한다)",
))

#: 이번 일에만 쓰이는 식별자. 교훈 문장에 박히면 다음 일에 옮겨지지 않는다.
#: 참조는 `task_refs`/`evidence_refs` 칸에 둔다 — 교훈 본문이 아니라.
EPHEMERAL_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"\btask\s*#?\d+\b",
    r"#\d{2,}\b",
    r"\b(?:ev|cp|cs|kcand|krev|kh|hand?off)_[0-9a-f]{6,}",
    r"\b[0-9a-f]{12,}\b",
    r"\b20\d{2}-\d{2}-\d{2}\b",
    r"\b(today|yesterday|this week|right now)\b",
    r"(오늘|어제|이번 주|방금)",
))


class LessonError(ValueError):
    """명시된 교훈의 모양이 틀렸다. 추측해서 채우지 않는다."""


@dataclass(frozen=True)
class Lesson:
    type: str
    title: str
    problem: str
    observed_facts: tuple[str, ...]
    lesson: str
    applies_when: tuple[str, ...]
    does_not_apply_when: tuple[str, ...]
    attempted_approaches: tuple[str, ...] = ()
    failed_approaches: tuple[str, ...] = ()
    resolution: str = ""
    task_refs: tuple[int, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    run_refs: tuple[int, ...] = ()
    related: tuple[str, ...] = ()
    supersedes: tuple[str, ...] = ()
    quality_check: str = ""
    quality_rule: str = ""
    role: str = ""
    stack_profile: str = ""

    @property
    def key(self) -> str:
        """교훈의 정체성. 같은 종류의 같은 교훈이면 출처가 달라도 같은 값이다."""
        identity = f"{self.type}|{_normalize(self.lesson)}"
        if self.quality_check:
            identity += f"|{self.quality_check}|{self.quality_rule}"
        if self.role or self.stack_profile:
            identity += f"|{self.role}|{self.stack_profile}"
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    @property
    def note_id(self) -> str:
        kind = self.type.lower().replace("_", "-")
        return f"exp-{kind}-{self.key[:12]}"


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def _texts(value: Any, name: str) -> tuple[str, ...]:
    if value in (None, ""):
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise LessonError(f"{name} 는 문자열 또는 문자열 목록이어야 한다")
    out = []
    for item in value:
        if not isinstance(item, str):
            raise LessonError(f"{name} 의 항목은 문자열이어야 한다")
        if item.strip():
            out.append(item.strip())
    return tuple(out)


def _ints(value: Any, name: str) -> tuple[int, ...]:
    if value in (None, ""):
        return ()
    if not isinstance(value, (list, tuple)):
        value = [value]
    out = []
    for item in value:
        text = str(item).lstrip("#").strip()
        if not text.isdigit():
            raise LessonError(f"{name} 의 항목은 정수여야 한다: {item!r}")
        out.append(int(text))
    return tuple(sorted(set(out)))


def parse_lesson(raw: Any) -> Lesson:
    """명시된 교훈 하나. 필수 칸이 비면 **거부**한다 — 채워 넣지 않는다."""
    if not isinstance(raw, dict):
        raise LessonError("lesson 은 객체여야 한다")
    kind = str(raw.get("type", "")).strip().upper()
    if kind not in schema.EXPERIENCE_TYPES:
        raise LessonError(f"알 수 없는 experience type: {kind or '(없음)'}")
    lesson = Lesson(
        type=kind,
        title=str(raw.get("title", "")).strip(),
        problem=str(raw.get("problem", "")).strip(),
        observed_facts=_texts(raw.get("observed_facts"), "observed_facts"),
        lesson=str(raw.get("lesson", "")).strip(),
        applies_when=_texts(raw.get("applies_when"), "applies_when"),
        does_not_apply_when=_texts(raw.get("does_not_apply_when"),
                                   "does_not_apply_when"),
        attempted_approaches=_texts(raw.get("attempted_approaches"),
                                    "attempted_approaches"),
        failed_approaches=_texts(raw.get("failed_approaches"), "failed_approaches"),
        resolution=str(raw.get("resolution", "") or "").strip(),
        task_refs=_ints(raw.get("task_refs"), "task_refs"),
        evidence_refs=_texts(raw.get("evidence_refs"), "evidence_refs"),
        run_refs=_ints(raw.get("run_refs"), "run_refs"),
        related=_texts(raw.get("related"), "related"),
        supersedes=_texts(raw.get("supersedes"), "supersedes"),
        quality_check=str(raw.get("quality_check", "") or "").strip(),
        quality_rule=str(raw.get("quality_rule", "") or "").strip(),
        role=str(raw.get("role", "") or "").strip(),
        stack_profile=str(raw.get("stack_profile", "") or "").strip(),
    )
    missing = [name for name in ("title", "problem", "lesson")
               if not getattr(lesson, name)]
    if not lesson.observed_facts:
        missing.append("observed_facts")
    if missing:
        raise LessonError(f"lesson 필수 칸이 비었다: {', '.join(missing)}")
    if bool(lesson.quality_check) != bool(lesson.quality_rule):
        raise LessonError("quality_check 와 quality_rule 은 함께 지정해야 한다")
    if lesson.quality_check and not re.fullmatch(r"(?:conventions|security:[a-z0-9-]+)",
                                                  lesson.quality_check):
        raise LessonError("unsupported quality_check")
    if lesson.quality_rule and not re.fullmatch(r"[A-Z][A-Z0-9_]*", lesson.quality_rule):
        raise LessonError("unsupported quality_rule")
    if lesson.role and not re.fullmatch(r"[a-z][a-z0-9_.-]*", lesson.role):
        raise LessonError("invalid role capability")
    if lesson.stack_profile and lesson.stack_profile not in ("react-ts", "spring-java"):
        raise LessonError("unsupported stack_profile")
    return lesson


@dataclass
class Worthiness:
    axes: dict[str, dict[str, Any]] = field(default_factory=dict)

    def set(self, axis: str, ok: bool, reason: str) -> None:
        self.axes[axis] = {"ok": bool(ok), "reason": reason}

    @property
    def worthy(self) -> bool:
        return all(self.axes.get(axis, {}).get("ok") for axis in WORTHINESS_AXES)

    def failed(self) -> list[str]:
        return [axis for axis in WORTHINESS_AXES
                if not self.axes.get(axis, {}).get("ok")]

    def to_dict(self) -> dict[str, Any]:
        return {"verdict": "WORTHY" if self.worthy else "NOISE",
                "failed": self.failed(), "axes": self.axes}


def judge(lesson: Lesson, *, resolvable_refs: Iterable[str]) -> Worthiness:
    """NOVEL 을 뺀 네 축을 판정한다. NOVEL 은 Vault 를 아는 harvester 가 채운다.

    `resolvable_refs` 는 **실제로 확인된** 실제-일 참조(`task:` `run:`
    `evidence:`)다. 확인은 호출자가 읽기 전용으로 한다.
    """
    out = Worthiness()
    resolved = sorted(set(resolvable_refs))
    out.set("EVIDENCE_BACKED", bool(resolved),
            f"확인된 참조 {len(resolved)}건" if resolved else
            "task/run/evidence 참조가 없거나 확인되지 않았다 — "
            "기록한 곳(checkpoint)만으로는 겪은 일의 근거가 아니다")

    terms = set(search.tokenize(lesson.lesson))
    generic = next((p.pattern for p in GENERIC_PATTERNS
                    if p.search(lesson.lesson)), None)
    same_as_fact = any(_normalize(lesson.lesson) == _normalize(fact)
                       for fact in lesson.observed_facts)
    if generic:
        out.set("SPECIFIC", False, f"일반론이다 ({generic})")
    elif len(terms) < MIN_LESSON_TERMS:
        out.set("SPECIFIC", False,
                f"구별되는 낱말 {len(terms)}개 < {MIN_LESSON_TERMS}")
    elif same_as_fact:
        out.set("SPECIFIC", False, "교훈이 관측 사실을 그대로 옮겼다 — "
                "사실과 교훈을 구분해야 한다")
    else:
        out.set("SPECIFIC", True, f"구별되는 낱말 {len(terms)}개")

    if lesson.applies_when and lesson.does_not_apply_when:
        out.set("REUSABLE", True, "적용·비적용 조건이 있다")
    else:
        out.set("REUSABLE", False, "적용 조건과 비적용 조건이 모두 있어야 "
                "다른 일에 옮길 수 있다")

    ephemeral = next((p.pattern for p in EPHEMERAL_PATTERNS
                      if p.search(" ".join((lesson.title, lesson.lesson)))), None)
    out.set("DURABLE", ephemeral is None,
            "일회성 식별자가 없다" if ephemeral is None else
            f"이번 일에만 쓰이는 값에 묶였다 ({ephemeral}) — "
            "참조는 task_refs/evidence_refs 칸에 둔다")
    return out


def render(lesson: Lesson, *, harvest_id: str, sources: Iterable[str],
           observed_commit: str = "") -> str:
    """Experience note (status: candidate). 승격은 Gateway 가 따로 판정한다."""
    sources = sorted(set(sources))

    def bullets(items: Iterable[str]) -> list[str]:
        return [f"- {item}" for item in items]

    body = [f"# {lesson.title}", "", "## Problem", "", lesson.problem, "",
            "## Observed Facts", "", *bullets(lesson.observed_facts), "",
            "## Lesson", "", lesson.lesson, "",
            "## Applies When", "", *bullets(lesson.applies_when), "",
            "## Does Not Apply When", "", *bullets(lesson.does_not_apply_when)]
    if lesson.attempted_approaches:
        body += ["", "## Attempted Approaches", "",
                 *bullets(lesson.attempted_approaches)]
    if lesson.failed_approaches:
        body += ["", "## Failed Approaches", "", *bullets(lesson.failed_approaches)]
    if lesson.resolution:
        body += ["", "## Resolution", "", lesson.resolution]
    if lesson.related or lesson.supersedes:
        body += ["", "## Related", ""]
        body += [f"- [[{ref}]]" for ref in (*lesson.related, *lesson.supersedes)]
    body += ["", "## Sources", "", *[f"- `{ref}`" for ref in sources]]
    meta: dict[str, Any] = {
        "id": lesson.note_id, "type": "experience", "status": "candidate",
        "title": lesson.title, "experience_type": lesson.type,
        "harvest_id": harvest_id, "created": schema.today(),
        "updated": schema.today(), "sources": sources,
        "tags": ["ai-company", "experience"] + (
            [f"quality-check:{lesson.quality_check}",
             f"quality-rule:{lesson.quality_rule}"]
            if lesson.quality_check else []) +
            ([f"role:{lesson.role}"] if lesson.role else []) +
            ([f"stack:{lesson.stack_profile}"] if lesson.stack_profile else []),
    }
    if observed_commit:
        meta["observed_commit"] = observed_commit
    if lesson.related:
        meta["related"] = list(lesson.related)
    if lesson.supersedes:
        meta["supersedes"] = list(lesson.supersedes)
    return schema.render(schema.Note(meta, "\n".join(body) + "\n"))
