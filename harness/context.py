"""Context Manager — Task 마다 **관련된 것만** 모은다.

프로젝트 전체 memory 를 매번 넣으면 두 가지가 동시에 나빠진다: 비용이 선형으로
늘고, 정작 중요한 것이 잡음에 묻힌다. 그래서 순서와 **예산**을 정해 둔다.

    Current Task
    + Acceptance Criteria
    + Relevant Source
    + Relevant Semantic Memory
    + Relevant Procedural Memory
    + Relevant Skills
    + Related Recent Failures

## 선택 방식 — Vector DB 없이

용어 겹침에 df 가중치를 준 점수를 쓴다 (BM25 의 축소판). 흔한 단어는 자동으로
가벼워지므로 "python", "task" 같은 말이 순위를 지배하지 않는다.

**임계값이 상한보다 중요하다.** 상한(최대 N개)만 두면 관련 없는 항목도 빈자리를
채우러 들어온다. 점수가 MIN_SCORE 에 못 미치면 자리가 남아도 넣지 않는다.
"""

from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import memory, states, tasks

# ------------------------------------------------------------------- 예산
#: 섹션별 최대 항목 수. 컨텍스트는 무한하지 않다.
LIMITS = {
    "source": 6,
    "semantic": 5,
    "procedural": 3,
    "skills": 3,
    "failures": 5,
}

#: 이 점수에 못 미치면 자리가 남아도 넣지 않는다.
MIN_SCORE = 0.12

#: 최종 브리프의 문자 상한. 넘으면 낮은 점수부터 잘라낸다.
MAX_CHARS = 7000

#: 흔해서 변별력이 없는 단어. 한국어 조사는 토크나이저가 함께 잘라낸다.
STOPWORDS = frozenset(
    """
    the a an and or of to in for on with is are be do does 것 수 등 및 그 이 저
    있다 한다 하는 에서 으로 하고 python harness task tasks test tests code
    파일 코드 작업 구현 추가 사용 확인 처리
    """.split()
)

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]+|[가-힣]{2,}")


def tokenize(text: str) -> list[str]:
    tokens = [t.lower() for t in TOKEN.findall(text or "")]
    return [t for t in tokens if t not in STOPWORDS and len(t) > 1]


@dataclass
class Scored:
    score: float
    label: str
    body: str
    origin: str = ""
    scope: str = ""


#: scope 가 task 와 맞을 때 더해 주는 점수.
#: scope 는 구조적 메타데이터인데 단순 토큰으로만 쓰면 긴 claim 안에서 희석된다
#: (실제로 commitmsg/ 범위의 사실이 commitmsg 관련 task 에서 누락됐다).
#: 관련성을 뒤집을 만큼 크지는 않게 둔다.
SCOPE_BONUS = 0.15


def scope_matches(query: list[str], scope: str) -> bool:
    """scope 의 첫 경로 조각이 task 용어에 있는가.

    'repo' 는 전역 사실이라 보너스를 주지 않는다 — 모든 task 에 조금씩 관련 있다는
    말은 어느 task 에도 특별히 관련 없다는 뜻이다. 용어로 스스로 증명해야 한다.
    """
    if not scope or scope == "repo":
        return False
    head = scope.strip("/\\").split("/")[0].split("\\")[0].lower()
    return bool(head) and head in set(query)


@dataclass
class Brief:
    task_id: int
    sections: dict[str, list[Scored]] = field(default_factory=dict)
    considered: dict[str, int] = field(default_factory=dict)

    def render(self) -> str:
        out: list[str] = []
        for title, key in (
            ("Current Task", "task"),
            ("Acceptance Criteria", "criteria"),
            ("Relevant Source", "source"),
            ("Relevant Semantic Memory", "semantic"),
            ("Relevant Procedural Memory", "procedural"),
            ("Relevant Skills", "skills"),
            ("Related Recent Failures", "failures"),
        ):
            items = self.sections.get(key, [])
            considered = self.considered.get(key)
            head = f"## {title}"
            if considered is not None:
                head += f"  ({len(items)}/{considered} 선택)"
            out.append(head)
            if not items:
                out.append("(관련 항목 없음)")
            for item in items:
                out.append(f"- {item.label}")
                if item.body:
                    out.append(f"    {item.body}")
            out.append("")
        return "\n".join(out)

    def char_count(self) -> int:
        return len(self.render())


# --------------------------------------------------------------------- 점수

class Scorer:
    """작은 코퍼스용 df 가중 겹침 점수. 외부 의존성 없음."""

    def __init__(self, documents: list[list[str]]):
        self.n = max(len(documents), 1)
        self.df: dict[str, int] = {}
        for doc in documents:
            for term in set(doc):
                self.df[term] = self.df.get(term, 0) + 1

    def weight(self, term: str) -> float:
        # 흔한 단어일수록 가볍다. df=n 이면 0 에 가까워진다.
        return math.log(1 + self.n / (1 + self.df.get(term, 0)))

    def score(self, query: list[str], doc: list[str]) -> float:
        """질의 쪽 적중률과 문서 쪽 적중률의 평균.

        질의 길이로만 나누면 **토큰이 적은 문서가 구조적으로 불리**해진다.
        `commitmsg/parse.py` 같은 파일 경로는 토큰이 두어 개뿐이라, 질의어 10개 중
        하나만 맞으면 0.1 밖에 못 받아 임계값을 넘지 못한다. 실제로 관련 소스가
        하나도 선택되지 않는 문제로 나타났다.

        문서 쪽 적중률(문서 용어 중 몇 %가 질의에 맞았나)을 함께 보면 짧은 문서도
        정당하게 평가된다 — 경로 전체가 질의와 맞으면 그것은 강한 신호다.
        관련 없는 문서는 어느 쪽으로도 0 이므로 잡음이 늘지는 않는다.
        """
        if not query or not doc:
            return 0.0
        query_set, doc_set = set(query), set(doc)
        hit = sum(self.weight(t) for t in query_set if t in doc_set)
        query_total = sum(self.weight(t) for t in query_set) or 1.0
        doc_total = sum(self.weight(t) for t in doc_set) or 1.0
        return 0.5 * (hit / query_total) + 0.5 * (hit / doc_total)


def _pick(
    scorer: Scorer,
    query: list[str],
    candidates: list[tuple[list[str], Scored]],
    limit: int,
    boost=lambda item: 0.0,
) -> list[Scored]:
    ranked = []
    for tokens, item in candidates:
        score = scorer.score(query, tokens) + boost(item)
        if score >= MIN_SCORE:
            item.score = round(score, 3)
            ranked.append(item)
    ranked.sort(key=lambda i: -i.score)
    return ranked[:limit]


# ------------------------------------------------------------------ 수집기

def _source_candidates(root: Path, conn, task) -> list[tuple[list[str], Scored]]:
    """저장소 파일 + 이전 시도에서 실제로 건드린 파일."""
    from . import fingerprint

    touched = {
        row["params"]
        for row in conn.execute(
            "SELECT params FROM tool_trace WHERE task_id = ? AND tool IN"
            " ('Edit','Write','MultiEdit')",
            (task["id"],),
        )
    }
    touched_paths = set()
    for blob in touched:
        touched_paths.update(re.findall(r'"file_path":\s*"([^"]+)"', blob or ""))

    candidates = []
    for rel in fingerprint.tracked_files(root):
        if not rel.endswith((".py", ".md", ".json")):
            continue
        if rel.startswith((".claude/", "_workspace/")):
            continue
        tokens = tokenize(rel.replace("/", " ").replace("_", " "))
        item = Scored(0.0, rel, "", origin="repo")
        if rel in touched_paths:
            item.body = "이전 시도에서 수정한 파일"
            item.origin = "touched"
        candidates.append((tokens, item))
    return candidates


def _memory_candidates(conn, kind: str) -> list[tuple[list[str], Scored]]:
    candidates = []
    for row in memory.active(conn, kind):
        tokens = tokenize(f"{row['claim']} {row['scope']} {row['evidence']}")
        item = Scored(
            0.0,
            row["claim"],
            f"[{row['evidence_type']} conf={row['confidence']:.2f}"
            f" scope={row['scope']}] {row['slug']}",
            origin=row["slug"],
            scope=row["scope"],
        )
        candidates.append((tokens, item))
    return candidates


def _skill_candidates(root: Path) -> list[tuple[list[str], Scored]]:
    candidates = []
    for path in sorted((root / ".claude" / "skills").glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        description = ""
        for line in text.splitlines()[:12]:
            if line.startswith("description:"):
                description = line.split(":", 1)[1].strip()
        tokens = tokenize(path.parent.name + " " + description)
        candidates.append(
            (tokens, Scored(0.0, path.parent.name, description[:160], "skill"))
        )
    return candidates


def _failure_candidates(conn, task) -> list[tuple[list[str], Scored]]:
    """이 task 와 최근 실패들. 같은 실수를 반복하지 않기 위한 재료."""
    candidates = []

    for row in conn.execute(
        "SELECT * FROM findings WHERE resolved = 0 ORDER BY id DESC LIMIT 30"
    ):
        label = f"[미해결 {row['severity']}/{row['category']}] {row['detail']}"
        tokens = tokenize(f"{row['detail']} {row['evidence']} {row['category']}")
        item = Scored(0.0, label, row["evidence"] or "", f"finding:{row['id']}")
        # 같은 task 의 미해결 지적은 무조건 들어가야 한다.
        item.score = 99.0 if row["task_id"] == task["id"] else 0.0
        candidates.append((tokens, item))

    for row in conn.execute(
        "SELECT * FROM runs WHERE result = 'fail' ORDER BY id DESC LIMIT 20"
    ):
        tokens = tokenize(f"{row['kind']} {row['command']} {row['summary']}")
        candidates.append((
            tokens,
            Scored(0.0, f"[{row['kind']} 실패] {row['command'] or ''}"[:140],
                   row["summary"] or "", f"run:{row['id']}"),
        ))

    for row in memory.active(conn, "episodic"):
        tokens = tokenize(f"{row['claim']} {row['scope']} {row['evidence']}")
        candidates.append((
            tokens,
            Scored(0.0, row["claim"],
                   f"[episodic conf={row['confidence']:.2f}] {row['slug']}",
                   row["slug"]),
        ))
    return candidates


# ------------------------------------------------------------------- 조립

def build(conn: sqlite3.Connection, task_id: int, root: Path) -> Brief:
    task = tasks.resolve_task(conn, task_id)
    criteria = tasks.criteria(task)
    query = tokenize(task["objective"] + " " + " ".join(criteria))

    groups = {
        "source": _source_candidates(root, conn, task),
        "semantic": _memory_candidates(conn, "semantic"),
        "procedural": _memory_candidates(conn, "procedural"),
        "skills": _skill_candidates(root),
        "failures": _failure_candidates(conn, task),
    }
    scorer = Scorer([tokens for group in groups.values() for tokens, _ in group])

    brief = Brief(task_id=task_id)
    brief.sections["task"] = [
        Scored(
            1.0,
            f"#{task['id']} [{task['status']}] {task['objective']}",
            f"attempt {task['attempts']}/{task['max_attempts']}"
            f"  다음: {states.NEXT_ACTION[task['status']]}",
        )
    ]
    brief.sections["criteria"] = [Scored(1.0, c, "") for c in criteria]

    def memory_boost(item: Scored) -> float:
        # 검증 강도가 높은 기억을 살짝 앞세우고, scope 가 맞으면 더 올린다.
        match = re.search(r"conf=([0-9.]+)", item.body)
        bonus = 0.05 * float(match.group(1)) if match else 0.0
        if scope_matches(query, item.scope):
            bonus += SCOPE_BONUS
        return bonus

    for key, candidates in groups.items():
        brief.considered[key] = len(candidates)
        boost = memory_boost if key in ("semantic", "procedural") else (
            (lambda item: 0.15 if item.origin == "touched" else 0.0)
            if key == "source" else (lambda item: item.score)
        )
        brief.sections[key] = _pick(scorer, query, candidates, LIMITS[key], boost)

    _enforce_budget(brief)
    return brief


def _enforce_budget(brief: Brief) -> None:
    """문자 상한을 넘으면 점수가 낮은 것부터 잘라낸다.

    Current Task 와 Acceptance Criteria 는 자르지 않는다 — 그 둘이 없으면
    브리프가 아니다.
    """
    trimmable = ["failures", "skills", "procedural", "semantic", "source"]
    while brief.char_count() > MAX_CHARS:
        worst_key, worst_index, worst_score = None, None, None
        for key in trimmable:
            items = brief.sections.get(key) or []
            if not items:
                continue
            index = min(range(len(items)), key=lambda i: items[i].score)
            if worst_score is None or items[index].score < worst_score:
                worst_key, worst_index, worst_score = key, index, items[index].score
        if worst_key is None:
            return
        brief.sections[worst_key].pop(worst_index)
