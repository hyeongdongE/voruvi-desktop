"""Closed Beta 기록 — **비교할 수 있게 남긴다.**

## 무엇을 남기나

Beta 가 끝난 뒤 "기존 도구 단독 사용보다 나았는가" 를 묻게 된다. 그때
기억이나 인상이 아니라 **센 것**으로 답해야 한다.

## 무엇을 남기지 않나

**소스 코드와 비밀값은 남기지 않는다.** 바뀐 파일은 개수와 확장자만 남기고
경로도 내용도 남기지 않으며, goal 문장은 사용자가 쓴 것이라 흔한 비밀값 모양을
지운 뒤 남긴다.

이 파일들은 **사용자 기계 안에만** 있다. 밖으로 보내는 코드는 없다 — Beta 에서
받아 볼 때는 사용자가 직접 건네는 방식이다.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import __version__ as _VERSION

#: 흔한 비밀값 모양. goal 문장에서만 지운다 — 완벽하지 않지만 흔한 사고는 막는다.
SECRETISH = [
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "sk-***"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}"), "gh_***"),
    (re.compile(r"AKIA[0-9A-Z]{12,}"), "AKIA***"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
     "jwt.***"),
    (re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|token)\s*[:=]\s*\S+"),
     r"\1=***"),
]


def redact(text: str) -> str:
    out = text or ""
    for pattern, replacement in SECRETISH:
        out = pattern.sub(replacement, out)
    return out


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    """Allocate the Supervisor run identity before execution starts."""
    return uuid.uuid4().hex[:12]


@dataclass
class RunRecord:
    """한 번의 Supervisor 실행. Beta 집계의 단위다."""

    run_id: str = field(default_factory=new_run_id)
    # Optional canonical Harness execution linkage.  These are populated only
    # for explicit --task-id runs and are never inferred from recent activity.
    task_id: int | None = None
    claim_id: str = ""
    execution_unit_id: str = ""
    repository_fingerprint: str = ""
    project_source_root: str = ""
    control_plane_fingerprint: str = ""
    handoff_sha256: str = ""
    # References and hashes only; never persist the assembled provider prompt.
    context_provenance: dict = field(default_factory=dict)
    #: 저장소의 **종류**만. 경로도 이름도 남기지 않는다.
    repository_type: str = ""
    #: 팀으로 돌았는가, 구현자 하나로 돌았는가. **이번 Beta 의 비교 축이다.**
    mode: str = ""
    #: 사람이 붙이는 꼬리표 — 작업의 성격과 크기. 둘 다 없어도 실행은 된다.
    task_type: str = ""
    task_size: str = ""
    #: 사용자가 쓴 목표. 비밀값 모양은 지운다.
    goal: str = ""
    started_at: str = field(default_factory=_now)
    ended_at: str = ""
    duration_ms: int = 0

    selected_agents: list[str] = field(default_factory=list)
    rejected_agents: list[dict] = field(default_factory=list)

    retry_count: int = 0
    replacement_count: int = 0
    validation_failure_count: int = 0
    human_intervention_count: int = 0
    #: 사용자가 같은 목표를 다시 시킨 횟수.
    user_reprompt_count: int = 0
    #: 뒤 Agent 가 앞 Agent 에게 낸 지적의 수 (팀 실행에서만 는다).
    finding_count: int = 0
    #: 앞 단계로 되감은 횟수.
    rework_count: int = 0
    #: **사용자가 결과를 직접 다시 확인한 횟수.** 이 도구가 줄이겠다고 한 것이
    #: 실제로 줄었는지는 이 숫자로만 말할 수 있다. 사람이 적어 준다.
    user_verification_count: int = 0

    final_result: str = ""
    failure_reason: str = ""

    #: 곁수치 — 규모와 비용. 코드 내용은 없다.
    agent_runs: int = 0
    total_turns: int = 0
    cost_usd: float = 0.0
    changed_file_count: int = 0
    #: 파일 **확장자**만. 경로도 내용도 남기지 않는다.
    changed_kinds: list[str] = field(default_factory=list)

    supervisor_version: str = _VERSION

    def close(self, duration_ms: int) -> "RunRecord":
        self.ended_at = _now()
        self.duration_ms = duration_ms
        return self

    def as_dict(self) -> dict:
        return asdict(self)


def from_result(result, *, repository_type: str, goal: str,
                reprompts: int = 0, mode: str = "", task_type: str = "",
                task_size: str = "", findings: int = 0, reworks: int = 0,
                hand_checks: int = 0, run_id: str | None = None,
                task_id: int | None = None, claim_id: str = "",
                execution_unit_id: str = "",
                repository_fingerprint: str = "") -> RunRecord:
    """실행 결과에서 기록을 만든다. **여기가 유일한 통로다.**"""
    m = result.metrics
    kinds = sorted({Path(c).suffix or "(확장자 없음)"
                    for c in result.changed_files})
    failure = ""
    if result.verdict != "complete":
        failing = [s for s in result.steps if not s.ok]
        failure = "; ".join(f"{s.name}: {s.detail}" for s in failing)[:600]
    record = RunRecord(
        run_id=run_id or new_run_id(),
        task_id=task_id,
        claim_id=claim_id,
        execution_unit_id=execution_unit_id,
        repository_fingerprint=repository_fingerprint,
        repository_type=repository_type,
        mode=mode,
        task_type=task_type[:60],
        task_size=task_size[:20],
        goal=redact(goal)[:500],
        selected_agents=sorted(set(result.chosen.values())),
        rejected_agents=[{"reason": r} for r in m.rejection_reasons],
        retry_count=m.agent_retry,
        replacement_count=m.agent_replacement,
        validation_failure_count=m.validation_failure,
        human_intervention_count=m.human_intervention,
        user_reprompt_count=reprompts,
        finding_count=findings,
        rework_count=reworks,
        user_verification_count=hand_checks,
        final_result=result.verdict,
        failure_reason=redact(failure),
        agent_runs=m.agent_runs,
        total_turns=m.total_turns,
        cost_usd=round(m.cost_usd, 4),
        changed_file_count=len(result.changed_files),
        changed_kinds=kinds,
    )
    return record.close(m.total_ms)


def save(record: RunRecord, runs_dir: Path) -> Path:
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = record.started_at.replace(":", "").replace("-", "")
    path = runs_dir / f"{stamp}-{record.run_id}.json"
    path.write_text(json.dumps(record.as_dict(), ensure_ascii=False, indent=2)
                    + "\n", encoding="utf-8")
    return path


def load_all(runs_dir: Path) -> list[dict]:
    out = []
    for path in sorted(runs_dir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if "run_id" in raw:
            out.append(raw)
    return out


def aggregate(records: list[dict]) -> dict:
    """Beta 종료 후 비교할 수 있게 묶는다."""
    if not records:
        return {"runs": 0}
    done = [r for r in records if r.get("final_result") == "complete"]

    def total(key):
        return sum(r.get(key, 0) or 0 for r in records)

    kinds: dict[str, int] = {}
    outcomes: dict[str, int] = {}
    modes: dict[str, dict] = {}
    for r in records:
        k = r.get("repository_type") or "(모름)"
        kinds[k] = kinds.get(k, 0) + 1
        o = r.get("final_result") or "(모름)"
        outcomes[o] = outcomes.get(o, 0) + 1
        #: **모드별로 갈라 본다.** 합쳐 놓으면 이번 Beta 의 질문에 답할 수 없다.
        m = r.get("mode") or "(모름)"
        seat = modes.setdefault(m, {"runs": 0, "completed": 0, "ms": 0,
                                    "cost_usd": 0.0, "reprompts": 0,
                                    "hand_checks": 0, "reworks": 0,
                                    "findings": 0})
        seat["runs"] += 1
        seat["completed"] += 1 if r.get("final_result") == "complete" else 0
        seat["ms"] += r.get("duration_ms", 0) or 0
        seat["cost_usd"] = round(seat["cost_usd"] + (r.get("cost_usd") or 0), 4)
        seat["reprompts"] += r.get("user_reprompt_count", 0) or 0
        seat["hand_checks"] += r.get("user_verification_count", 0) or 0
        seat["reworks"] += r.get("rework_count", 0) or 0
        seat["findings"] += r.get("finding_count", 0) or 0
    durations = sorted(r.get("duration_ms", 0) for r in records)
    return {
        "runs": len(records),
        "completed": len(done),
        "completion_rate": round(len(done) / len(records), 3),
        "by_repository_type": kinds,
        "by_outcome": outcomes,
        "by_mode": modes,
        "total_hand_checks": total("user_verification_count"),
        "total_reworks": total("rework_count"),
        "total_findings": total("finding_count"),
        "median_duration_ms": durations[len(durations) // 2],
        "total_human_interventions": total("human_intervention_count"),
        "total_user_reprompts": total("user_reprompt_count"),
        "total_retries": total("retry_count"),
        "total_replacements": total("replacement_count"),
        "total_validation_failures": total("validation_failure_count"),
        "total_agent_rejections": sum(
            len(r.get("rejected_agents") or []) for r in records),
        "total_cost_usd": round(total("cost_usd"), 4),
        "note": ("완료율은 목표의 난이도에 좌우된다. 도구 단독 사용과 비교하려면 "
                 "사용자 응답(재지시·직접 검증 횟수)과 함께 읽어야 한다."),
    }
