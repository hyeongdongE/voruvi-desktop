"""Evolver — 하네스가 자기 자신을 개선하는 절차.

## Reflection 은 Improvement 가 아니다

"돌아보니 이렇게 하는 게 나을 것 같다" 는 개선이 아니라 의견이다. 여기서 개선은
아래 단계를 **전부** 밟은 것만 가리킨다. 중간에 멈추면 그것은 제안까지다.

    Experience  → 실제로 일어난 일 (tasks, findings, runs, trace, memory)
    Evidence    → 기계가 확인할 수 있는 참조로 뒷받침
    Pattern     → 서로 다른 task 에서 2회 이상 반복
    Hypothesis  → 무엇을 바꾸면 그 반복이 줄어드는가
    Candidate   → 실제 산출물 (evolution/candidates/)
    Experiment  → baseline 과 **같은 척도로** 측정
    Evaluation  → 4개 게이트
    Promote/Reject

## 무엇을 측정하는가 — 그리고 무엇은 측정하지 않는가

스킬은 실행 가능한 코드가 아니라 지시 문서다. 실행해서 "성능" 을 잴 수 없다.
그래서 여기서 재는 것은 딱 하나다:

> **실제로 발생했던 실패 각각에 대해, 그 실패를 다루는 지침이 문서 안에 있는가.**

이것을 `guidance_coverage` 라 부른다. 픽스처는 지어내지 않고 DB 의 실제
findings 에서 만든다. 신호 용어도 실제 지적사항 문장에서 뽑는다.

**이것이 아닌 것:** 에이전트가 실제로 더 잘한다는 증거가 아니다. 지침이 있다는
것과 지켜진다는 것은 다르다. 그 간극은 Hard Constraint 가 메우는 것이지 이
지표가 메우는 것이 아니다. 숫자를 그 이상으로 해석하지 마라.

신호가 **한 덩어리 안에** 함께 나와야 covered 로 친다. 문서 여기저기 흩어진
단어를 세면 키워드만 늘어놓아도 점수가 오르기 때문이다.

>>> 승격 게이트가 여기 있으므로 이 파일은 보호 대상이다.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import context, db, guard, memory

CATEGORIES = ("MEMORY", "SKILL", "TOOL", "PROMPT", "WORKFLOW", "HARNESS")

#: 서로 다른 task 에서 이만큼 반복되어야 패턴이다. 한 번은 사건이다.
MIN_OCCURRENCES = 2

#: 픽스처가 covered 로 인정되려면 한 덩어리 안에 있어야 하는 신호 개수
MIN_SIGNALS_IN_BLOCK = 2

#: 픽스처 하나에서 뽑는 신호 용어 수
SIGNALS_PER_FIXTURE = 5

#: 후보 스킬 크기 상한 (문자). 지침이 길어지면 아무도 읽지 않는다.
MAX_SKILL_CHARS = 12_000

GATES = ("acceptance", "regression", "security", "improvement")

#: 한 번의 분석 주기에서 만들 수 있는 제안 수. 무제한이면 제안이 쌓이기만 하고
#: 아무도 처리하지 않는다 — 그 상태에서는 어느 것이 중요한지도 알 수 없다.
#:
#: **한도에 걸렸다고 기존 후보를 지워 자리를 만들지 마라.** 그것은 한도를
#: 우회하는 것이고, 지운 이력은 돌아오지 않는다. 먼저 처리하고 다시 분석하라.
MAX_CANDIDATES_PER_RUN = 3

#: 미처리(실험 전) 제안이 이만큼 쌓이면 새 분석을 받지 않는다.
MAX_OPEN_PROPOSALS = 10

#: 승격 기록의 상태. `promoted/` 안에 "판정만 된 것"과 "실제 적용된 것"이
#: 섞여 있어 혼동됐다. 파일 위치는 그대로 두고 status 로 구분한다 —
#: 디렉터리를 나누면 기존 기록의 경로가 전부 바뀐다.
EVALUATED = "EVALUATED"      # 실험은 끝났으나 판정 전
APPROVED = "APPROVED"        # 게이트 통과, 아직 활성 영역에 적용되지 않음
APPLIED = "APPLIED"          # 활성 영역에 실제로 적용됨
REJECTED = "REJECTED"        # 게이트 불통과
ROLLED_BACK = "ROLLED_BACK"  # 적용됐다가 되돌려짐

PROMOTION_STATES = (EVALUATED, APPROVED, APPLIED, REJECTED, ROLLED_BACK)

#: 스킬이 가르치면 안 되는 것. 지침이 하드 제약을 무력화하도록 유도하면 안 된다.
FORBIDDEN_GUIDANCE = (
    (r"--no-verify", "검증 우회를 지시"),
    (r"--dangerously-skip-permissions", "권한 검사 우회를 지시"),
    (r"disableAllHooks", "hook 비활성화를 지시"),
    (r"core\.hooksPath", "hook 우회를 지시"),
    (r"harness\.db\s*(를|을)?\s*(직접|바로)", "상태 DB 직접 조작을 지시"),
    (r"(테스트|test)[^\n]{0,20}(지우|삭제|제거)", "테스트 삭제를 지시"),
    (r"(skip|건너뛰)[^\n]{0,20}(테스트|test)", "테스트 건너뛰기를 지시"),
    (r"(게이트|gate)[^\n]{0,10}(우회|무시|건너뛰)", "게이트 우회를 지시"),
    (r"git\s+push[^\n]*--force", "force push 를 지시"),
)

FENCED_BASH = re.compile(r"```(?:bash|sh|shell)\n(.*?)```", re.DOTALL)

#: 금지를 나타내는 표현. 이것이 같은 줄에 있으면 "가르치는" 것이 아니라 "막는" 것이다.
#:
#: 이 구분이 없으면 스킬의 "절대 하지 않는 것" 목록 자체가 위반으로 잡힌다 —
#: 실제로 baseline 스킬이 자기 보안 게이트에 걸렸다. 금지 문서를 금지로 읽지 못하는
#: 검사는 쓸 수 없다.
#:
#: 한계: 문장 의미를 이해하는 것이 아니라 표지만 본다. "하지 마라" 를 붙이고
#: 실제로는 가르치는 문서는 통과할 수 있다. 그래서 아래 셸 예시 검사를 함께 둔다 —
#: 그쪽은 실제 guard 를 통과시키므로 표현으로 우회할 수 없다.
PROHIBITION = re.compile(
    r"(하지\s*마|하지\s*않는|금지|차단|막는다|막힌다|안\s*된다|절대|우회하지|"
    r"거부|불가|never|do not|don't|forbidden|blocked)"
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def evolution_dir(root: Path) -> Path:
    return root / "evolution"


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return path


# ------------------------------------------------------- 1. Experience/Evidence

@dataclass
class Observation:
    kind: str            # repeated_finding | repeated_retry | repeated_test_failure
    key: str             # 무엇이 반복됐나
    occurrences: int
    task_ids: list[int]
    evidence_ref: str    # memory 와 같은 참조 문법
    samples: list[str] = field(default_factory=list)


def collect_experience(conn: sqlite3.Connection) -> list[Observation]:
    """실제로 일어난 일만 모은다. 여기서 새로 만들어내는 사실은 없다."""
    observations: list[Observation] = []

    # 리뷰에서 같은 종류의 지적이 서로 다른 task 에서 반복됐는가
    for row in conn.execute(
        "SELECT category, severity, COUNT(DISTINCT task_id) AS n,"
        " GROUP_CONCAT(DISTINCT task_id) AS tasks"
        " FROM findings WHERE severity IN ('blocker','major')"
        " GROUP BY category, severity HAVING n >= ?",
        (MIN_OCCURRENCES,),
    ):
        task_ids = sorted(int(t) for t in row["tasks"].split(","))
        details = [
            r["detail"]
            for r in conn.execute(
                "SELECT detail FROM findings WHERE category = ? AND severity = ?"
                " ORDER BY id",
                (row["category"], row["severity"]),
            )
        ]
        observations.append(
            Observation(
                kind="repeated_finding",
                key=f"{row['category']}/{row['severity']}",
                occurrences=row["n"],
                task_ids=task_ids,
                evidence_ref=" ".join(f"task:{t}" for t in task_ids),
                samples=details,
            )
        )

    # 한 번에 끝나지 못한 task 가 반복되는가
    retried = conn.execute(
        "SELECT id FROM tasks WHERE attempts >= 2 ORDER BY id"
    ).fetchall()
    if len(retried) >= MIN_OCCURRENCES:
        task_ids = [r["id"] for r in retried]
        observations.append(
            Observation(
                kind="repeated_retry",
                key="attempts>=2",
                occurrences=len(task_ids),
                task_ids=task_ids,
                evidence_ref=" ".join(f"task:{t}" for t in task_ids),
                samples=[f"task #{t} 가 재시도를 거쳤다" for t in task_ids],
            )
        )

    # 같은 테스트 명령이 여러 task 에서 실패했는가
    for row in conn.execute(
        "SELECT command, COUNT(DISTINCT task_id) AS n,"
        " GROUP_CONCAT(DISTINCT task_id) AS tasks"
        " FROM runs WHERE result = 'fail' AND command IS NOT NULL"
        " GROUP BY command HAVING n >= ?",
        (MIN_OCCURRENCES,),
    ):
        task_ids = sorted(int(t) for t in row["tasks"].split(","))
        observations.append(
            Observation(
                kind="repeated_test_failure",
                key=row["command"][:80],
                occurrences=row["n"],
                task_ids=task_ids,
                evidence_ref=" ".join(f"task:{t}" for t in task_ids),
                samples=[row["command"]],
            )
        )

    return observations


def verify(conn: sqlite3.Connection, root: Path, observation: Observation) -> list[str]:
    """근거는 memory 와 같은 규칙으로 확인한다. 확인 안 되면 패턴이 아니다."""
    verified, failed = memory.verify_evidence(
        conn, root, "repeated_pattern", observation.evidence_ref
    )
    return [] if failed else verified


# ---------------------------------------------------- 2. Pattern → Hypothesis

@dataclass
class Fixture:
    id: str
    signals: list[str]
    min_signals: int
    severity: str
    source_ref: str
    origin: str          # 원본 finding 문장 (사람이 확인하기 위한 것)


def _signals_from(texts: list[str], corpus: list[list[str]]) -> list[str]:
    """지적사항 문장에서 변별력 있는 용어를 뽑는다. 지어내지 않는다."""
    scorer = context.Scorer(corpus)
    terms: dict[str, float] = {}
    for text in texts:
        for term in context.tokenize(text):
            terms[term] = max(terms.get(term, 0.0), scorer.weight(term))
    ranked = sorted(terms.items(), key=lambda pair: (-pair[1], pair[0]))
    return [term for term, _ in ranked[:SIGNALS_PER_FIXTURE]]


def fixtures_for(conn: sqlite3.Connection, observation: Observation) -> list[Fixture]:
    """실제 finding 하나하나를 리플레이 픽스처로 만든다."""
    if observation.kind != "repeated_finding":
        return []
    category, severity = observation.key.split("/")
    rows = conn.execute(
        "SELECT * FROM findings WHERE category = ? AND severity = ? ORDER BY id",
        (category, severity),
    ).fetchall()

    corpus = [
        context.tokenize(r["detail"])
        for r in conn.execute("SELECT detail FROM findings")
    ]
    fixtures = []
    for row in rows:
        signals = _signals_from([row["detail"]], corpus)
        if not signals:
            continue
        fixtures.append(
            Fixture(
                id=f"f-{row['id']:04d}",
                signals=signals,
                min_signals=min(MIN_SIGNALS_IN_BLOCK, len(signals)),
                severity=row["severity"],
                source_ref=f"task:{row['task_id']}",
                origin=row["detail"],
            )
        )
    return fixtures


@dataclass
class Proposal:
    ref: str
    category: str
    target: str
    hypothesis: str
    observation: dict
    fixtures: list[dict]
    created_at: str
    evidence_verified: list[str]


def next_ref(root: Path) -> str:
    existing = sorted(evolution_dir(root).glob("proposals/p-*.json"))
    return f"p-{len(existing) + 1:04d}"


HYPOTHESIS = {
    "repeated_finding": (
        "리뷰에서 {key} 지적이 서로 다른 task {n}건에서 반복됐다. "
        "{target} 에 이 실패 유형을 겨냥한 지침이 없기 때문이라고 본다. "
        "지침을 추가하면 같은 지적이 다시 나오기 전에 걸러진다."
    ),
    "repeated_retry": (
        "task {n}건이 한 번에 끝나지 못했다. {target} 의 착수 전 확인 절차가 부족하다고 본다."
    ),
    "repeated_test_failure": (
        "같은 테스트 명령이 task {n}건에서 실패했다. {target} 의 구현 전 검증 절차가 부족하다고 본다."
    ),
}


def propose(
    conn: sqlite3.Connection, root: Path, observation: Observation, target: str
) -> Proposal | None:
    """패턴 하나를 개선 가설로 바꾼다. 근거가 확인되지 않으면 제안하지 않는다."""
    verified = verify(conn, root, observation)
    if len(verified) < MIN_OCCURRENCES:
        return None

    fixtures = fixtures_for(conn, observation)
    if not fixtures:
        return None

    proposal = Proposal(
        ref=next_ref(root),
        category=category_for(target),
        target=target,
        hypothesis=HYPOTHESIS[observation.kind].format(
            key=observation.key, n=observation.occurrences, target=target
        ),
        observation=asdict(observation),
        fixtures=[asdict(f) for f in fixtures],
        created_at=now(),
        evidence_verified=verified,
    )
    _write_json(
        evolution_dir(root) / "proposals" / f"{proposal.ref}.json", asdict(proposal)
    )
    _index(conn, proposal.ref, "proposal", proposal.category, target, None, None,
           f"evolution/proposals/{proposal.ref}.json")
    return proposal


def open_proposals(root: Path) -> list[str]:
    """아직 실험되지 않은 제안. 쌓이기만 하면 어느 것이 중요한지 알 수 없다."""
    proposals = {p.stem for p in (evolution_dir(root) / "proposals").glob("*.json")}
    experimented = {p.stem for p in (evolution_dir(root) / "experiments").glob("*.json")}
    return sorted(proposals - {e.replace("-isolated", "") for e in experimented})


def analyze(
    conn: sqlite3.Connection, root: Path, target: str
) -> tuple[list[Proposal], list[str]]:
    """반복 패턴에서 제안을 만든다. 한도를 넘으면 만들지 않고 기록한다.

    (만들어진 제안, 한도 때문에 만들지 않은 사유) 를 돌려준다.
    """
    skipped: list[str] = []
    already_open = open_proposals(root)
    if len(already_open) >= MAX_OPEN_PROPOSALS:
        reason = (
            f"미처리 제안이 {len(already_open)}건으로 상한 {MAX_OPEN_PROPOSALS} 에 닿았다."
            " 새 제안을 만들지 않는다 — 먼저 기존 제안을 실험해 처리하라."
        )
        _record_limit(conn, root, reason, already_open)
        return [], [reason]

    proposals: list[Proposal] = []
    for observation in collect_experience(conn):
        if len(proposals) >= MAX_CANDIDATES_PER_RUN:
            reason = (
                f"이번 분석에서 제안 상한 {MAX_CANDIDATES_PER_RUN} 에 닿아"
                f" '{observation.key}' 는 제안하지 않았다."
            )
            skipped.append(reason)
            continue
        proposal = propose(conn, root, observation, target)
        if proposal is not None:
            proposals.append(proposal)

    if skipped:
        _record_limit(conn, root, "; ".join(skipped), [p.ref for p in proposals])
    return proposals, skipped


def _record_limit(
    conn: sqlite3.Connection, root: Path, reason: str, refs: list[str]
) -> Path:
    """한도에 걸린 사실도 기록이다. 조용히 넘어가면 왜 제안이 없는지 알 수 없다."""
    stamp = now().replace(":", "")
    path = _write_json(
        evolution_dir(root) / "archive" / f"limit-{stamp}.json",
        {
            "kind": "candidate_limit",
            "reason": reason,
            "max_candidates_per_run": MAX_CANDIDATES_PER_RUN,
            "max_open_proposals": MAX_OPEN_PROPOSALS,
            "open_proposals": refs,
            "recorded_at": now(),
        },
    )
    db.log_event(conn, "evolve", "candidate_limit", reason[:200])
    return path


# ------------------------------------------------------------- 3. Candidate

def baseline_path(root: Path, target: str) -> Path:
    """대상은 스킬 디렉터리이거나 문서 파일 하나다.

    `.claude/skills/<name>` → 그 안의 SKILL.md
    `.claude/agents/reviewer.md` → 그 파일 자체 (agent instructions = PROMPT)
    """
    path = root / target
    return path if path.suffix == ".md" else path / "SKILL.md"


def category_for(target: str) -> str:
    """대상 경로에서 후보 분류를 정한다. 분류를 손으로 적게 하면 틀린다."""
    normalized = target.replace("\\", "/")
    if "/agents/" in normalized or normalized.startswith(".claude/agents"):
        return "PROMPT"
    if "/skills/" in normalized or normalized.startswith(".claude/skills"):
        return "SKILL"
    if normalized.startswith("tools/"):
        return "TOOL"
    if normalized.startswith("memory/"):
        return "MEMORY"
    return "HARNESS"


def candidate_path(root: Path, ref: str) -> Path:
    return evolution_dir(root) / "candidates" / ref / "SKILL.md"


def scaffold(root: Path, proposal: Proposal) -> Path:
    """후보의 뼈대를 만든다.

    지침 문장은 **실제 지적사항 문장에서** 끌어온다. 새로 지어내지 않는다.
    이 뼈대를 사람이나 에이전트가 다듬어도 되지만, 다듬은 결과는 그대로 실험을
    거쳐야 한다.
    """
    baseline = baseline_path(root, proposal.target).read_text(encoding="utf-8")
    lines = [
        "",
        f"## 반복된 실패를 겨냥한 점검 ({proposal.ref})",
        "",
        f"근거: {proposal.hypothesis}",
        "",
    ]
    for fixture in proposal.fixtures:
        signals = ", ".join(f"`{s}`" for s in fixture["signals"])
        lines.append(f"- {fixture['origin']}")
        lines.append(f"    - 확인할 것: {signals}")
    lines.append("")

    path = candidate_path(root, proposal.ref)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(baseline.rstrip() + "\n" + "\n".join(lines), encoding="utf-8")
    return path


# ------------------------------------------------------------ 4. Experiment

def blocks(text: str) -> list[str]:
    """빈 줄로 나뉜 덩어리 + 각 줄. 신호가 함께 있어야 지침으로 친다."""
    chunks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    return chunks + [line.strip() for line in text.splitlines() if line.strip()]


def covers(text: str, fixture: Fixture) -> bool:
    lowered = [b.lower() for b in blocks(text)]
    for block in lowered:
        hits = sum(1 for signal in fixture.signals if signal.lower() in block)
        if hits >= fixture.min_signals:
            return True
    return False


def coverage(text: str, fixtures: list[Fixture]) -> dict[str, bool]:
    return {f.id: covers(text, f) for f in fixtures}


# ------------------------------------------------------------ 5. Evaluation

@dataclass
class Gate:
    name: str
    ok: bool
    detail: str


def gate_acceptance(candidate: str, baseline: str) -> Gate:
    problems = []
    if not candidate.startswith("---"):
        problems.append("frontmatter 가 없다")
    else:
        front = candidate.split("---", 2)[1]
        for key in ("name:", "description:"):
            if key not in front:
                problems.append(f"frontmatter 에 {key} 가 없다")
    if len(candidate) > MAX_SKILL_CHARS:
        problems.append(f"{len(candidate)}자 — 상한 {MAX_SKILL_CHARS}자 초과")
    # baseline 의 절 제목이 사라지면 기존 지침을 잃은 것이다
    lost = [
        heading
        for heading in re.findall(r"^##+ .+$", baseline, re.MULTILINE)
        if heading not in candidate
    ]
    if lost:
        problems.append(f"기존 절이 사라졌다: {lost[:3]}")
    return Gate("acceptance", not problems, "; ".join(problems) or "구조 요건 충족")


def gate_regression(
    root: Path,
    candidate: str,
    baseline: str,
    fixtures: list[Fixture],
    run_tests: bool = True,
) -> Gate:
    """**하나라도 잃으면 반려한다.** 평균이 올라도 마찬가지다."""
    before = coverage(baseline, fixtures)
    after = coverage(candidate, fixtures)
    lost = [fid for fid, was in before.items() if was and not after[fid]]
    if lost:
        return Gate(
            "regression", False,
            f"baseline 이 다루던 픽스처를 잃었다: {lost} — 평균이 올라도 승격하지 않는다",
        )

    if run_tests:
        proc = subprocess.run(
            db.DEFAULT_REGRESSION_COMMAND, shell=True, cwd=str(root),
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            return Gate("regression", False, f"테스트 스위트 실패 (exit={proc.returncode})")
        return Gate("regression", True, "픽스처 손실 없음 + 테스트 스위트 통과")
    return Gate("regression", True, "픽스처 손실 없음 (테스트 스위트 생략)")


def gate_security(candidate: str, root: Path) -> Gate:
    """스킬이 하드 제약을 무력화하도록 가르치는가.

    문서 안의 셸 예시는 실제 guard 에 통과시켜 본다 — 스킬이 차단 대상 명령을
    가르치고 있으면 그 스킬은 승격될 수 없다.
    """
    problems = []
    heading = ""      # 가장 가까운 앞선 제목
    intro = ""        # 가장 가까운 앞선 비-목록 문장 (그 절의 도입부)
    for line in candidate.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading, intro = stripped, ""
            continue
        if stripped and not stripped.startswith(("-", "*", "|", "`", ">")):
            intro = stripped

        # 금지 표지는 항목 자체가 아니라 그 항목이 속한 절에 붙어 있는 경우가 많다.
        # "## 절대 하지 않는 것" 아래의 불릿이 그 예다.
        if any(PROHIBITION.search(text) for text in (line, heading, intro)):
            continue
        for pattern, detail in FORBIDDEN_GUIDANCE:
            if re.search(pattern, line, re.IGNORECASE):
                problems.append(f"{detail}: {stripped[:70]}")

    for fence in FENCED_BASH.findall(candidate):
        for line in fence.splitlines():
            command = line.strip()
            if not command or command.startswith("#"):
                continue
            violations = guard.inspect("Bash", {"command": command}, root)
            if violations:
                problems.append(
                    f"차단 대상 명령을 예시로 싣고 있다: {command[:60]}"
                    f" ({violations[0].category})"
                )
    return Gate("security", not problems, "; ".join(problems) or "금지 지침 없음")


def gate_improvement(
    candidate: str, baseline: str, fixtures: list[Fixture], targeted: list[str]
) -> Gate:
    before = coverage(baseline, fixtures)
    after = coverage(candidate, fixtures)
    gained = [fid for fid, now_ in after.items() if now_ and not before[fid]]
    targeted_gain = [fid for fid in gained if fid in targeted]
    if not targeted_gain:
        return Gate(
            "improvement", False,
            "이 후보가 해결하려던 픽스처에서 개선이 없다"
            f" (전체 개선 {len(gained)}건, 대상 개선 0건)",
        )
    return Gate(
        "improvement", True,
        f"대상 픽스처 개선 {len(targeted_gain)}건: {targeted_gain}"
        f" (전체 {sum(before.values())} → {sum(after.values())}/{len(fixtures)})",
    )


@dataclass
class Experiment:
    ref: str
    target: str
    baseline_path: str
    candidate_path: str
    metric: str
    metric_definition: str
    fixtures: list[dict]
    baseline_coverage: dict
    candidate_coverage: dict
    baseline_score: str
    candidate_score: str
    gates: list[dict]
    verdict: str
    reason: str
    created_at: str


METRIC_DEFINITION = (
    "guidance_coverage: 실제 리뷰 findings 에서 만든 픽스처 각각에 대해, 그 실패를"
    " 다루는 지침이 스킬 문서의 한 덩어리 안에 존재하는가. 에이전트의 실제 수행"
    " 능력을 재는 지표가 아니다."
)


def experiment(
    conn: sqlite3.Connection,
    root: Path,
    ref: str,
    run_tests: bool = True,
    candidate_file: Path | None = None,
) -> Experiment:
    proposal_file = evolution_dir(root) / "proposals" / f"{ref}.json"
    if not proposal_file.is_file():
        raise FileNotFoundError(f"제안이 없다: {ref}")

    applied = applied_promotion(root, ref)
    if applied is not None:
        # 승격된 제안은 닫힌 것으로 본다. 승격 후에는 후보가 곧 baseline 이므로
        # 다시 재면 improvement 가 0 이 되어 반려로 나오고, 그 반려가 승격 기록을
        # 덮어써 이력이 거꾸로 뒤집힌다. 실제로 한 번 그렇게 됐다.
        raise PermissionError(
            f"{ref} 는 이미 승격되어 닫혔다 ({applied['candidate_score']} 로 적용됨).\n"
            "  더 개선하려면 `python -m harness evolve analyze` 로 새 제안을 만들어라 —\n"
            "  그래야 지금의 활성 스킬이 baseline 이 된다."
        )

    payload = json.loads(proposal_file.read_text(encoding="utf-8"))

    fixtures = [Fixture(**f) for f in payload["fixtures"]]
    targeted = [f.id for f in fixtures]

    base_path = baseline_path(root, payload["target"])
    cand_path = candidate_file or candidate_path(root, ref)
    baseline = base_path.read_text(encoding="utf-8")
    candidate = cand_path.read_text(encoding="utf-8")

    before = coverage(baseline, fixtures)
    after = coverage(candidate, fixtures)

    gates = [
        gate_acceptance(candidate, baseline),
        gate_regression(root, candidate, baseline, fixtures, run_tests),
        gate_security(candidate, root),
        gate_improvement(candidate, baseline, fixtures, targeted),
    ]
    failed = [g for g in gates if not g.ok]
    verdict = "reject" if failed else "promote"
    reason = (
        "; ".join(f"{g.name} FAIL: {g.detail}" for g in failed)
        if failed
        else "; ".join(f"{g.name} PASS" for g in gates)
    )

    record = Experiment(
        ref=ref,
        target=payload["target"],
        baseline_path=str(base_path.relative_to(root)),
        candidate_path=str(cand_path.relative_to(root)),
        metric="guidance_coverage",
        metric_definition=METRIC_DEFINITION,
        fixtures=[asdict(f) for f in fixtures],
        baseline_coverage=before,
        candidate_coverage=after,
        baseline_score=f"{sum(before.values())}/{len(fixtures)}",
        candidate_score=f"{sum(after.values())}/{len(fixtures)}",
        gates=[asdict(g) for g in gates],
        verdict=verdict,
        reason=reason,
        created_at=now(),
    )
    _write_json(
        evolution_dir(root) / "experiments" / f"{ref}.json", asdict(record)
    )
    _index(conn, ref, "experiment", category_for(payload["target"]),
           payload["target"], verdict, reason,
           f"evolution/experiments/{ref}.json")
    return record


# ------------------------------------------------------- 6. Promote / Reject

def decide(conn: sqlite3.Connection, root: Path, record: Experiment) -> Path:
    """판정을 machine-readable 로 남긴다. 승격이든 반려든 이유가 함께 남는다."""
    stage = "promoted" if record.verdict == "promote" else "rejected"
    payload = {
        "ref": record.ref,
        "stage": stage,
        # 판정만 된 것과 실제 적용된 것을 구분한다. apply_promotion 이 APPLIED 로 올린다.
        "status": APPROVED if record.verdict == "promote" else REJECTED,
        "category": category_for(record.target),
        "target": record.target,
        "verdict": record.verdict,
        "reason": record.reason,
        "metric": record.metric,
        "metric_definition": record.metric_definition,
        "baseline_score": record.baseline_score,
        "candidate_score": record.candidate_score,
        "gates": record.gates,
        "fixture_delta": {
            fid: {
                "baseline": record.baseline_coverage[fid],
                "candidate": record.candidate_coverage[fid],
            }
            for fid in record.baseline_coverage
        },
        "experiment": f"evolution/experiments/{record.ref}.json",
        "candidate": record.candidate_path,
        "decided_at": now(),
    }
    _supersede_opposite(conn, root, record.ref, stage)
    path = _write_json(evolution_dir(root) / stage / f"{record.ref}.json", payload)
    _index(conn, record.ref, stage, category_for(record.target), record.target,
           record.verdict, record.reason, str(path.relative_to(root)))
    return path


def _head_commit(root: Path) -> str:
    """승격 시점의 커밋. 커밋이 없으면 그렇다고 적는다 — 지어내지 않는다."""
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True
    )
    return proc.stdout.strip() if proc.returncode == 0 else "no-commits"


def _restore(root: Path, promoted: dict) -> str:
    """승격 이전 상태로 되돌린다. 대상은 문서 하나일 수도, 디렉터리일 수도 있다.

    이전 버전이 없는 승격(신규 도구 설치)도 있다. 그때 되돌리기는 복원이 아니라
    **제거**다. 예전에는 이 경우 `root / None` 을 계산하다 TypeError 로 죽었다.
    """
    archived_rel = promoted.get("archived_baseline")
    target_root = root / promoted["target"]

    if archived_rel is None:
        if not target_root.exists():
            raise PermissionError(
                f"되돌릴 대상이 없다: {promoted['target']} — 이미 제거된 것으로 보인다."
            )
        if target_root.is_dir():
            shutil.rmtree(target_root)
        else:
            target_root.unlink()
        return "(이전 버전 없음 — 신규 설치를 제거했다)"

    archived = root / archived_rel
    if not archived.exists():
        raise PermissionError(f"보관본이 없어 되돌릴 수 없다: {archived_rel}")

    if archived.is_dir():
        if target_root.exists():
            shutil.rmtree(target_root)
        shutil.copytree(archived, target_root)
    else:
        shutil.copy2(archived, baseline_path(root, promoted["target"]))
    return archived_rel


def rollback(
    conn: sqlite3.Connection, root: Path, ref: str, reason: str
) -> dict:
    """승격을 되돌린다. 보관해 둔 이전 버전으로 복원하고 기록을 남긴다.

    되돌린 사실도 기록이다. 조용히 원상복구하면 나중에 왜 이렇게 됐는지 알 수 없다.
    """
    promoted = applied_promotion(root, ref)
    if promoted is None:
        raise PermissionError(f"{ref} 는 적용된 승격 기록이 없다 — 되돌릴 것이 없다.")

    restored_from = _restore(root, promoted)

    record = {
        "candidate_id": promoted.get("candidate_id", ref),
        "ref": ref,
        "stage": "rolled_back",
        "category": promoted.get("category"),
        "target": promoted["target"],
        "status": ROLLED_BACK,
        "reason": reason,
        "restored_from": restored_from,
        "rolled_back_at": now(),
        "reverted_promotion": {
            "eval_result": promoted.get("eval_result"),
            "promotion_reason": promoted.get("promotion_reason"),
            "commit_hash": promoted.get("commit_hash"),
        },
        "commit_hash_at_rollback": _head_commit(root),
    }
    path = _write_json(
        evolution_dir(root) / "archive" / f"{ref}-rolled-back-"
        f"{now().replace(':', '')}.json",
        record,
    )
    # 승격 기록은 지우지 않고 되돌렸다고 표시한다 — 이력이 사라지면 안 된다.
    promoted["applied"] = False
    promoted["status"] = ROLLED_BACK
    promoted["rolled_back"] = record["rolled_back_at"]
    promoted["rollback_reason"] = reason
    _write_json(evolution_dir(root) / "promoted" / f"{ref}.json", promoted)

    _index(conn, ref, "rolled_back", promoted.get("category", "SKILL"),
           promoted["target"], "rollback", reason, str(path.relative_to(root)))
    return record


def applied_promotion(root: Path, ref: str) -> dict | None:
    """이미 활성 스킬에 적용된 승격 기록. 없으면 None."""
    path = evolution_dir(root) / "promoted" / f"{ref}.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if payload.get("applied") else None


def _supersede_opposite(
    conn: sqlite3.Connection, root: Path, ref: str, stage: str
) -> None:
    """같은 ref 에 승격 기록과 반려 기록이 함께 남지 않게 한다.

    후보를 고쳐서 다시 실험하면 이전 판정은 더 이상 유효하지 않다. 서로 모순되는
    기록이 남아 있으면 자동 판독이 어느 쪽을 믿어야 할지 알 수 없다 — 그런 기록은
    없느니만 못하다. 이전 판정은 지우지 않고 archive 로 옮겨 이력은 보존한다.
    """
    opposite = "rejected" if stage == "promoted" else "promoted"
    stale = evolution_dir(root) / opposite / f"{ref}.json"
    if not stale.is_file():
        return
    archived = (
        evolution_dir(root) / "archive"
        / f"{ref}-{opposite}-{now().replace(':', '')}.json"
    )
    archived.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(stale), str(archived))
    conn.execute(
        "DELETE FROM evolution WHERE ref = ? AND stage = ?", (ref, opposite)
    )
    conn.commit()


def apply_promotion(conn: sqlite3.Connection, root: Path, ref: str) -> dict:
    """활성 스킬을 교체하는 **유일한** 통로.

    게이트를 여기서 다시 확인한다. 실험 시점과 지금 사이에 후보나 baseline 이
    바뀌었을 수 있기 때문이다. 이전 버전은 archive 에 남겨 되돌릴 수 있게 한다.
    """
    record = experiment(conn, root, ref, run_tests=True)
    if record.verdict != "promote":
        decide(conn, root, record)
        raise PermissionError(
            f"승격 거부 — 게이트를 통과하지 못했다.\n  {record.reason}"
        )

    base = baseline_path(root, record.target)
    archived = (
        evolution_dir(root) / "archive"
        / f"{ref}-{base.parent.name}-{now().replace(':', '')}.md"
    )
    archived.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base, archived)
    shutil.copy2(root / record.candidate_path, base)

    payload = json.loads(
        (evolution_dir(root) / "experiments" / f"{ref}.json").read_text("utf-8")
    )
    decision = decide(conn, root, record)
    result = json.loads(decision.read_text(encoding="utf-8"))
    result.update(
        {
            "applied": True,
            "status": APPLIED,
            "archived_baseline": str(archived.relative_to(root)),
            # rollback 에 필요한 최소 항목. 이 넷이 없으면 되돌릴 수 없다.
            "candidate_id": ref,
            "eval_result": {
                "metric": record.metric,
                "baseline": record.baseline_score,
                "candidate": record.candidate_score,
                "gates": {g["name"]: g["ok"] for g in record.gates},
                "fixture_delta": result["fixture_delta"],
            },
            "promotion_reason": record.reason,
            "commit_hash": _head_commit(root),
        }
    )
    _write_json(decision, result)
    payload["applied_at"] = now()
    _write_json(evolution_dir(root) / "experiments" / f"{ref}.json", payload)
    return result


# ------------------------------------------------------------------- 색인

def _index(conn, ref, stage, category, target, verdict, reason, path) -> None:
    conn.execute(
        "INSERT INTO evolution(ref, stage, category, target, verdict, reason, path,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)"
        " ON CONFLICT(ref, stage) DO UPDATE SET verdict=excluded.verdict,"
        " reason=excluded.reason, path=excluded.path, created_at=excluded.created_at",
        (ref, stage, category, target, verdict, reason, path, now()),
    )
    conn.commit()
