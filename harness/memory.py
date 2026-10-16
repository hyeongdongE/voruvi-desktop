"""Long-Term Memory — 검증된 것만 남긴다.

## 세 종류

| kind | 무엇 | 예 |
|---|---|---|
| `episodic` | 실제로 일어난 사건과 결과 | "race condition 발생, locking 후 test/regression PASS" |
| `semantic` | 프로젝트에 대해 검증된 사실 | "Python 3.10 stdlib 전용, pytest 없음" |
| `procedural` | 반복적으로 검증된 작업 방법 | "테스트 실패 시 harness test run 으로 재현 후 수정" |

## Evidence 는 선언이 아니라 검증이다

`evidence_type` 만 적게 하면 "test 다" 라고 **주장**하기만 하면 통과한다. 그래서
기계가 확인할 수 있는 **참조**를 함께 요구하고, 저장 전에 실제로 확인한다.

| 참조 | 무엇을 확인하나 |
|---|---|
| `run:<id>` | `runs` 표에 그 id 가 있고 `result='pass'` 인가 |
| `trace:<tool_use_id>` | `tool_trace` 표에 그 도구 실행이 기록돼 있는가 |
| `file:<경로>` | 그 파일이 실제로 있는가 |
| `file:<경로>#<문자열>` | 그 파일에 그 문자열이 실제로 있는가 |
| `task:<id>` | 그 task 가 실제로 COMPLETED 인가 |

확인되지 않으면 **저장되지 않는다.** AI 의 추측은 근거가 될 수 없다.

## confidence 는 계산된다

에이전트가 "confidence 0.99" 라고 적을 수 있으면 그 값은 의미가 없다.
confidence 는 evidence 종류와 확인된 참조 개수에서 **유도**한다.

## 저장 위치

원본은 `memory/<kind>/<slug>.md` — git 이 추적하고 사람이 리뷰한다.
SQLite `memories` 표는 검색용 색인이며 `harness memory reindex` 로 언제든 재생성된다.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import db

KINDS = ("episodic", "semantic", "procedural")

EVIDENCE_TYPES = (
    "test",             # 실제 테스트 통과 기록
    "execution",        # 실제 명령 실행 기록
    "repo_fact",        # 저장소에서 확인 가능한 사실
    "user_feedback",    # 사용자가 직접 말한 것
    "repeated_pattern", # 두 번 이상 성공한 패턴
)

#: procedural 은 "반복적으로 검증된 작업 방법" 이다. 한 번 통한 것은 방법이 아니라
#: 일화(episodic)다. 그래서 procedural 은 반복 근거만 받는다.
PROCEDURAL_EVIDENCE = ("repeated_pattern",)

#: repeated_pattern 이 성립하려면 서로 다른 성공 근거가 최소 이만큼 필요하다.
MIN_REPETITIONS = 2

REF = re.compile(r"(?P<kind>run|trace|file|task):(?P<value>[^\s,]+)")

SLUG_OK = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


class MemoryError(RuntimeError):
    """저장 규칙 위반. 메시지는 그대로 에이전트에게 보여준다."""


@dataclass
class Memory:
    kind: str
    slug: str
    claim: str
    evidence_type: str
    evidence_ref: str
    evidence: str = ""
    scope: str = "repo"
    confidence: float = 0.0
    source_task: int | None = None
    source_goal: int | None = None
    created_at: str = ""
    updated_at: str = ""
    status: str = "active"
    superseded_by: str | None = None
    verified_refs: list[str] = field(default_factory=list)

    def path(self, root: Path) -> Path:
        return memory_dir(root) / self.kind / f"{self.slug}.md"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def memory_dir(root: Path) -> Path:
    return root / "memory"


# ------------------------------------------------------------ evidence 검증

def _verify_ref(
    conn: sqlite3.Connection, root: Path, kind: str, value: str
) -> tuple[bool, str]:
    if kind == "run":
        if not value.isdigit():
            return False, f"run:{value} — id 가 숫자가 아니다"
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (int(value),)).fetchone()
        if row is None:
            return False, f"run:{value} — 그런 실행 기록이 없다"
        if row["result"] != "pass":
            return False, f"run:{value} — 통과가 아니라 {row['result']} 다"
        return True, f"run:{value} ({row['kind']} pass)"

    if kind == "trace":
        row = conn.execute(
            "SELECT * FROM tool_trace WHERE tool_use_id = ?", (value,)
        ).fetchone()
        if row is None:
            return False, f"trace:{value} — 그런 도구 실행 기록이 없다"
        return True, f"trace:{value} ({row['tool']} {'ok' if row['success'] else 'fail'})"

    if kind == "file":
        path_part, _, needle = value.partition("#")
        target = root / path_part
        if not target.is_file():
            return False, f"file:{path_part} — 그런 파일이 없다"
        if needle:
            try:
                text = target.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                return False, f"file:{path_part} — 읽을 수 없다 ({exc})"
            if needle not in text:
                return False, f"file:{path_part}#{needle} — 그 내용이 파일에 없다"
            return True, f"file:{path_part} (내용 확인)"
        return True, f"file:{path_part} (존재 확인)"

    if kind == "task":
        if not value.isdigit():
            return False, f"task:{value} — id 가 숫자가 아니다"
        row = conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (int(value),)
        ).fetchone()
        if row is None:
            return False, f"task:{value} — 그런 task 가 없다"
        if row["status"] != "COMPLETED":
            return False, f"task:{value} — COMPLETED 가 아니라 {row['status']} 다"
        return True, f"task:{value} (완료 확인)"

    return False, f"{kind}:{value} — 알 수 없는 참조 종류"


def verify_evidence(
    conn: sqlite3.Connection, root: Path, evidence_type: str, evidence_ref: str
) -> tuple[list[str], list[str]]:
    """참조를 하나씩 실제로 확인한다. (확인된 것, 실패한 것) 을 돌려준다."""
    refs = list(REF.finditer(evidence_ref or ""))
    if not refs:
        return [], [
            "확인 가능한 참조가 없다. run:<id> / trace:<id> / file:<경로> /"
            " task:<id> 중 최소 하나가 필요하다"
        ]

    verified, failed = [], []
    for match in refs:
        ok, detail = _verify_ref(conn, root, match["kind"], match["value"])
        (verified if ok else failed).append(detail)
    return verified, failed


#: evidence_type 별로 허용되는 참조 종류
REQUIRED_REF_KINDS = {
    "test": {"run"},
    "execution": {"run", "trace"},
    "repo_fact": {"file"},
    "user_feedback": {"task", "file"},
    "repeated_pattern": {"run", "task", "trace"},
}


def derive_confidence(evidence_type: str, verified: list[str]) -> float:
    """confidence 는 주장하는 값이 아니라 근거에서 계산되는 값이다."""
    n = len(verified)
    if evidence_type == "repeated_pattern":
        return round(min(0.95, 0.55 + 0.10 * n), 2)
    base = {
        "repo_fact": 0.95,
        "test": 0.90,
        "execution": 0.85,
        "user_feedback": 0.80,
    }[evidence_type]
    return round(min(0.95, base + 0.02 * (n - 1)), 2)


def check_admissible(
    conn: sqlite3.Connection,
    root: Path,
    kind: str,
    evidence_type: str,
    evidence_ref: str,
) -> tuple[list[str], float]:
    """저장해도 되는지 판정한다. 안 되면 MemoryError."""
    if kind not in KINDS:
        raise MemoryError(f"알 수 없는 kind: {kind}. 가능: {', '.join(KINDS)}")
    if evidence_type not in EVIDENCE_TYPES:
        raise MemoryError(
            f"알 수 없는 evidence_type: {evidence_type}."
            f" 가능: {', '.join(EVIDENCE_TYPES)}"
        )

    if kind == "procedural" and evidence_type not in PROCEDURAL_EVIDENCE:
        raise MemoryError(
            "procedural memory 는 '반복적으로 검증된 작업 방법' 이다.\n"
            f"  evidence_type 은 {', '.join(PROCEDURAL_EVIDENCE)} 여야 한다"
            f" (받은 값: {evidence_type}).\n"
            "  한 번 통한 것은 방법이 아니라 일화다 — episodic 으로 저장하라."
        )

    verified, failed = verify_evidence(conn, root, evidence_type, evidence_ref)
    if failed:
        raise MemoryError(
            "근거를 확인할 수 없다. 확인되지 않은 것은 저장하지 않는다:\n"
            + "\n".join(f"  - {f}" for f in failed)
        )

    allowed = REQUIRED_REF_KINDS[evidence_type]
    used = {m["kind"] for m in REF.finditer(evidence_ref)}
    if not used & allowed:
        raise MemoryError(
            f"evidence_type={evidence_type} 에는 {'/'.join(sorted(allowed))}"
            f" 참조가 필요하다 (받은 것: {'/'.join(sorted(used))})"
        )

    if evidence_type == "repeated_pattern" and len(verified) < MIN_REPETITIONS:
        raise MemoryError(
            f"repeated_pattern 은 서로 다른 성공 근거가 {MIN_REPETITIONS}개 이상"
            f" 필요하다 (확인된 것: {len(verified)}개).\n"
            "  한 번의 성공은 패턴이 아니다."
        )

    return verified, derive_confidence(evidence_type, verified)


# ------------------------------------------------------------- 파일 입출력

FRONTMATTER_KEYS = (
    "kind", "slug", "claim", "evidence_type", "evidence_ref", "confidence",
    "scope", "source_task", "source_goal", "created_at", "updated_at",
    "status", "superseded_by",
)


def render(memory: Memory) -> str:
    lines = ["---"]
    for key in FRONTMATTER_KEYS:
        value = getattr(memory, key)
        if value is None or value == "":
            continue
        lines.append(f"{key}: {value}")
    lines.append("---")
    lines.append("")
    lines.append("## Evidence")
    lines.append("")
    lines.append(memory.evidence.strip() or "(참조 확인만 있음)")
    lines.append("")
    return "\n".join(lines)


def parse(text: str) -> Memory:
    if not text.startswith("---"):
        raise MemoryError("frontmatter 가 없다")
    _, front, body = text.split("---", 2)

    data: dict[str, str] = {}
    for line in front.strip().splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        data[key.strip()] = value.strip()

    evidence = body.split("## Evidence", 1)[-1].strip() if "## Evidence" in body else ""

    def as_int(key):
        raw = data.get(key)
        return int(raw) if raw and raw.isdigit() else None

    return Memory(
        kind=data.get("kind", ""),
        slug=data.get("slug", ""),
        claim=data.get("claim", ""),
        evidence_type=data.get("evidence_type", ""),
        evidence_ref=data.get("evidence_ref", ""),
        evidence=evidence,
        scope=data.get("scope", "repo"),
        confidence=float(data.get("confidence", 0) or 0),
        source_task=as_int("source_task"),
        source_goal=as_int("source_goal"),
        created_at=data.get("created_at", ""),
        updated_at=data.get("updated_at", ""),
        status=data.get("status", "active"),
        superseded_by=data.get("superseded_by") or None,
    )


def write_file(memory: Memory, root: Path) -> Path:
    path = memory.path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(memory), encoding="utf-8")
    return path


def load_all(root: Path) -> list[Memory]:
    found = []
    for kind in KINDS:
        directory = memory_dir(root) / kind
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            try:
                found.append(parse(path.read_text(encoding="utf-8")))
            except (MemoryError, ValueError):
                continue
    return found


# ------------------------------------------------------------------ 색인

def index(conn: sqlite3.Connection, memory: Memory) -> None:
    conn.execute(
        "INSERT INTO memories(kind, slug, claim, evidence_type, evidence_ref,"
        " evidence, scope, confidence, source_task, source_goal, created_at,"
        " updated_at, status, superseded_by)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(slug) DO UPDATE SET"
        " kind=excluded.kind, claim=excluded.claim,"
        " evidence_type=excluded.evidence_type, evidence_ref=excluded.evidence_ref,"
        " evidence=excluded.evidence, scope=excluded.scope,"
        " confidence=excluded.confidence, updated_at=excluded.updated_at,"
        " status=excluded.status, superseded_by=excluded.superseded_by",
        (
            memory.kind, memory.slug, memory.claim, memory.evidence_type,
            memory.evidence_ref, memory.evidence, memory.scope, memory.confidence,
            memory.source_task, memory.source_goal, memory.created_at,
            memory.updated_at, memory.status, memory.superseded_by,
        ),
    )
    conn.commit()


def reindex(conn: sqlite3.Connection, root: Path) -> int:
    """파일이 원본이다. 색인은 언제든 파일에서 다시 만든다."""
    conn.execute("DELETE FROM memories")
    memories = load_all(root)
    for memory in memories:
        index(conn, memory)
    conn.commit()
    return len(memories)


# ------------------------------------------------------------------- 저장

def remember(
    conn: sqlite3.Connection,
    root: Path,
    kind: str,
    slug: str,
    claim: str,
    evidence_type: str,
    evidence_ref: str,
    evidence: str = "",
    scope: str = "repo",
    source_task: int | None = None,
    source_goal: int | None = None,
) -> Memory:
    if not SLUG_OK.match(slug):
        raise MemoryError(
            f"slug 형식이 아니다: {slug!r} (소문자/숫자/하이픈, 2~61자)"
        )
    if not claim.strip():
        raise MemoryError("claim 은 비워 둘 수 없다")
    if "\n" in claim:
        raise MemoryError("claim 은 한 줄이어야 한다. 자세한 내용은 evidence 에 적어라")

    verified, confidence = check_admissible(
        conn, root, kind, evidence_type, evidence_ref
    )

    existing = conn.execute(
        "SELECT * FROM memories WHERE slug = ?", (slug,)
    ).fetchone()

    memory = Memory(
        kind=kind,
        slug=slug,
        claim=claim.strip(),
        evidence_type=evidence_type,
        evidence_ref=evidence_ref,
        evidence=(evidence or "\n".join(f"- {v}" for v in verified)),
        scope=scope,
        confidence=confidence,
        source_task=source_task,
        source_goal=source_goal,
        created_at=existing["created_at"] if existing else now(),
        updated_at=now(),
        verified_refs=verified,
    )
    write_file(memory, root)
    index(conn, memory)
    return memory


def retire(conn: sqlite3.Connection, root: Path, slug: str, superseded_by=None) -> Memory:
    row = conn.execute("SELECT * FROM memories WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise MemoryError(f"그런 memory 가 없다: {slug}")
    memory = parse((memory_dir(root) / row["kind"] / f"{slug}.md").read_text("utf-8"))
    memory.status = "retired"
    memory.superseded_by = superseded_by
    memory.updated_at = now()
    write_file(memory, root)
    index(conn, memory)
    return memory


# ------------------------------------------------------------------ 보존

#: episodic 은 계속 쌓인다. 상한을 두지 않으면 검색 품질이 먼저 무너진다.
#: semantic/procedural 은 사실과 방법이라 수가 자연히 제한되므로 상한을 두지 않는다.
EPISODIC_CAP = 40

#: 이보다 오래된 episodic 은 **신뢰도와 무관하게** 정리한다.
#:
#: 처음에는 "오래되고 신뢰도가 낮은 것" 만 정리하게 했는데, test 근거의 신뢰도가
#: 0.90 이라 임계값을 넘어 사실상 아무것도 정리되지 않았다. 나이 규칙이 죽어 있으면
#: 저장소는 상한에 걸릴 때까지만 자라는 것이 아니라 계속 자란다.
#:
#: episodic 은 "무슨 일이 있었나" 다 — 코드가 바뀌면 낡는다. 근거가 튼튼했다는 것과
#: 지금도 유효하다는 것은 다른 문제다. 반면 semantic(사실)과 procedural(방법)은
#: 나이로 지우지 않는다. 그것들은 낡으면 **폐기되는 것이 아니라 대체된다**
#: (`memory retire --superseded-by`).
EPISODIC_MAX_AGE_DAYS = 90


def consolidate(conn: sqlite3.Connection, root: Path) -> dict[str, list[str]]:
    """오래되고 약한 episodic 기억을 정리한다.

    **memory 는 CLAUDE.md 에 절대 들어가지 않는다.** 기억이 늘어도 CLAUDE.md 는
    그대로다 — 기억은 Context Manager 가 task 마다 골라서 넣는 것이지,
    상시 로드되는 문서에 쌓아 두는 것이 아니다. 이 함수는 기억 저장소 자체가
    무한히 커지는 것을 막는다.
    """
    from datetime import timedelta

    retired: list[str] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=EPISODIC_MAX_AGE_DAYS)

    rows = conn.execute(
        "SELECT * FROM memories WHERE kind = 'episodic' AND status = 'active'"
        " ORDER BY confidence DESC, updated_at DESC"
    ).fetchall()

    for position, row in enumerate(rows):
        reason = None
        if position >= EPISODIC_CAP:
            reason = f"episodic 상한 {EPISODIC_CAP}개 초과"
        else:
            try:
                created = datetime.fromisoformat(row["created_at"])
            except (TypeError, ValueError):
                created = None
            if created is not None and created < cutoff:
                reason = f"{EPISODIC_MAX_AGE_DAYS}일 경과"
        if reason:
            retire(conn, root, row["slug"])
            retired.append(f"{row['slug']} ({reason})")

    return {"retired": retired, "kept": [r["slug"] for r in rows][:EPISODIC_CAP]}


def active(conn: sqlite3.Connection, kind: str | None = None) -> list[sqlite3.Row]:
    sql = "SELECT * FROM memories WHERE status = 'active'"
    params: list = []
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    return conn.execute(sql + " ORDER BY confidence DESC, id", params).fetchall()
