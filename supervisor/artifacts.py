"""Agent 사이에 **실제로 넘어가는 것**.

## 왜 artifact 가 필요한가

Agent 이름만 여럿 두고 같은 프롬프트를 돌리면 팀이 아니다. 팀이 되려면
앞 사람이 **만든 것**을 뒤 사람이 **받아서** 일해야 하고, 그러려면 그 사이에
형태가 있는 물건이 있어야 한다.

## 뒤 Agent 가 앞 Agent 를 그냥 믿지 않는다

각 artifact 는 자기가 **무엇 위에 서 있는지**(`stands_on`)를 들고 다닌다.
그래서 UI 를 만든 사람이 UX 와 어긋난 것을 발견하면 그것을 finding 으로
낼 수 있고, 그 finding 은 **어느 artifact 의 어느 항목**에 대한 것인지
가리킬 수 있다.

## 왜 요구사항에 id 를 붙이나

`AC-3 이 빠졌다` 라고 말할 수 있어야 재작업을 시킬 수 있다. "대충 부족하다"
로는 누구에게 무엇을 다시 시킬지 정할 수 없다.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_PROFILE = "RepoProfile"
PRODUCT_BRIEF = "ProductBrief"
UX_SPEC = "UXSpec"
DESIGN_SPEC = "DesignSpec"
IMPLEMENTATION = "Implementation"
TEST_EVIDENCE = "TestEvidence"
SECURITY_REVIEW = "SecurityReview"
CODE_REVIEW = "CodeReview"
ARCHITECTURE_SPEC = "ArchitectureSpec"
MIGRATION_EVIDENCE = "MigrationEvidence"
TEST_GAP_REPORT = "TestGapReport"
PERF_EVIDENCE = "PerfEvidence"
DOCS_EVIDENCE = "DocsEvidence"
RELEASE_EVIDENCE = "ReleaseEvidence"
RESEARCH_ARTIFACT = "ResearchArtifact"
CANONICAL_FACT_PACKAGE = "CanonicalFactPackage"
TASK_RESULT = "TaskResult"
RESULT_REVIEW = "ResultReview"

#: 각 종류가 반드시 담아야 하는 칸. 비면 그 Agent 는 일을 하지 않은 것이다.
REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    PRODUCT_BRIEF: ("summary", "mvp_scope", "requirements", "acceptance_criteria",
                    "out_of_scope"),
    UX_SPEC: ("user_flows", "screens", "states", "edge_cases"),
    DESIGN_SPEC: ("components", "layout", "tokens", "visual_states",
                  "responsive"),
    IMPLEMENTATION: ("changed_files", "summary", "covers"),
    # A deterministic test run may not map each test to a named AC. Empty
    # coverage is honest; the Supervisor re-runs the command and the Task Gate
    # still requires its own exact evidence and independent Review.
    TEST_EVIDENCE: ("command", "passed", "output"),
    #: 검토는 **지적이 없을 수도 있다.** findings 를 필수로 두면 없는 문제를
    #: 지어내야 형식을 지키게 된다. 대신 "무엇을 봤는가" 를 필수로 둔다.
    SECURITY_REVIEW: ("checked",),
    CODE_REVIEW: ("checked", "requirement_coverage"),
    #: ---- 범용 확장 ----
    #: 저장소의 **사실**. 시험 명령은 우리가 실제로 돌려 본다.
    REPO_PROFILE: ("runtime", "test_command", "dependencies", "entry_points"),
    #: 계약·모델·결정을 한 장에. DDL 은 sqlite 에서 실제로 돌려 본다.
    ARCHITECTURE_SPEC: ("api_contract", "data_model", "decisions"),
    #: 올리고 내렸을 때 스키마가 돌아오는가.
    MIGRATION_EVIDENCE: ("files", "up_log", "down_log", "schema_before",
                         "schema_after"),
    #: 시험이 못 잡는 자리. 우리가 변이를 적용해 다시 확인한다.
    TEST_GAP_REPORT: ("mutants",),
    #: 수치는 **우리가 다시 잰다.** 보고를 그대로 믿지 않는다.
    PERF_EVIDENCE: ("workload", "metric", "before", "after"),
    #: 문서의 명령을 실제로 실행해 본 기록.
    DOCS_EVIDENCE: ("files", "executed_blocks"),
    #: 패키징·버전·환경 키.
    RELEASE_EVIDENCE: ("version", "env_keys"),
    #: **조사 결과.** Agent 가 아니라 Supervisor 절차가 만든다.
    #: `sources` 없이 `claims` 만 있는 것은 조사가 아니라 인상이다.
    #: `conflicts` 는 **비어 있어도 칸이 있어야 한다** — 충돌을 찾아봤다는
    #: 기록과 아예 보지 않은 것은 다르다 (`_empty` 를 우회해 별도로 검사한다).
    RESEARCH_ARTIFACT: ("question", "claims", "sources"),
    CANONICAL_FACT_PACKAGE: ("package_hash", "fact_ids", "facts", "sources"),
    TASK_RESULT: ("summary", "sections", "fact_refs", "limitations",
                  "next_actions"),
    RESULT_REVIEW: ("checked", "fact_coverage", "unsupported_claims", "verdict"),
}


def _empty(value) -> bool:
    """비었는가. **`False` 는 비어 있는 것이 아니다** — 시험이 실패했다는 뜻이다."""
    if value is None:
        return True
    if isinstance(value, (str, list, dict, tuple, set)):
        return len(value) == 0
    return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Finding:
    """뒤 Agent 가 앞 Agent 에게 내는 지적.

    **누구에게 다시 시킬지**가 여기서 정해진다. `against` 가 없으면 재작업을
    누구에게 보낼지 알 수 없다.
    """

    severity: str          # blocker | major | minor
    summary: str
    #: 어느 규칙 묶음에서 나왔는가 (injection·secret·license·layering·a11y…).
    #: 하나의 정적 검토자가 여러 팩을 돌리되 **escalation 으로 갈린다.**
    pack: str = ""
    #: 이 지적을 누가 받아야 하는가 — engineering | legal | incident.
    #: legal·incident 로 온 blocker/major 는 **자동 재작업 대상이 아니다.**
    escalation: str = "engineering"
    #: 어느 artifact 종류에 대한 지적인가 (재작업 대상을 정한다)
    against: str = ""
    #: 어느 요구사항 id 에 대한 것인가 (AC-3 처럼)
    requirement_id: str = ""
    detail: str = ""

    def blocks(self) -> bool:
        return self.severity in ("blocker", "major")

    def needs_human(self) -> bool:
        """사람이 봐야 하는가.

        라이선스 충돌과 비밀값 노출은 **코드를 다시 짜서 닫는 문제가 아니다.**
        법무·보안 담당이 봐야 한다. 다만 minor 까지 사람을 부르면 가짜 키가 든
        시험 fixture 하나로 저장소마다 멈추므로, 막는 심각도일 때만 부른다.
        """
        return self.blocks() and self.escalation in ("legal", "incident")


@dataclass
class Artifact:
    """한 Agent 가 만든 것."""

    kind: str
    producer: str
    version: int = 1
    artifact_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    created_at: str = field(default_factory=_now)
    #: 무엇 위에 서 있는가 — 앞 artifact 의 id 들.
    stands_on: list[str] = field(default_factory=list)
    #: 어느 요구사항을 다루는가.
    covers: list[str] = field(default_factory=list)
    body: dict = field(default_factory=dict)

    def missing_fields(self) -> list[str]:
        #: `covers` 는 본문이 아니라 artifact 자체에 실린다 — 두 곳을 본다.
        return [f for f in REQUIRED_FIELDS.get(self.kind, ())
                if _empty(self.covers if f == "covers" else self.body.get(f))]

    def as_dict(self) -> dict:
        return asdict(self)


class Handoff:
    """이번 실행에서 오간 것들. **한 곳에서만 오간다.**"""

    def __init__(self) -> None:
        self._items: list[Artifact] = []
        self.findings: list[Finding] = []

    def put(self, artifact: Artifact) -> Artifact:
        #: 같은 종류를 다시 내면 판이 올라간다 — 재작업의 흔적이다.
        prior = self.latest(artifact.kind)
        if prior is not None:
            artifact.version = prior.version + 1
        self._items.append(artifact)
        return artifact

    def latest(self, kind: str) -> Artifact | None:
        found = [a for a in self._items if a.kind == kind]
        return found[-1] if found else None

    def all(self) -> list[Artifact]:
        return list(self._items)

    def has(self, kind: str) -> bool:
        return self.latest(kind) is not None

    def requirements(self) -> list[dict]:
        brief = self.latest(PRODUCT_BRIEF)
        if brief is None:
            return []
        return list(brief.body.get("acceptance_criteria") or [])

    def requirement_ids(self) -> list[str]:
        return [str(r.get("id") or "") for r in self.requirements()
                if r.get("id")]

    def blocking(self) -> list[Finding]:
        return [f for f in self.findings if f.blocks()]

    def as_dict(self) -> dict:
        return {
            "artifacts": [a.as_dict() for a in self._items],
            "findings": [asdict(f) for f in self.findings],
        }

    def save(self, path: Path) -> Path:
        path.write_text(json.dumps(self.as_dict(), ensure_ascii=False, indent=2)
                        + "\n", encoding="utf-8")
        return path


def parse(kind: str, producer: str, raw: dict, stands_on: list[str]) -> Artifact:
    """Agent 의 응답에서 artifact 를 만든다. **모양을 여기서 본다.**"""
    return Artifact(kind=kind, producer=producer, stands_on=list(stands_on),
                    covers=[str(c) for c in (raw.get("covers") or [])],
                    body={k: v for k, v in raw.items() if k != "covers"})


def parse_findings(raw: list, against: str) -> list[Finding]:
    out = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        severity = str(item.get("severity") or "minor").lower()
        if severity not in ("blocker", "major", "minor"):
            severity = "minor"
        escalation = str(item.get("escalation") or "engineering").lower()
        if escalation not in ("engineering", "legal", "incident"):
            escalation = "engineering"
        out.append(Finding(
            severity=severity,
            summary=str(item.get("summary") or "")[:400],
            against=str(item.get("against") or against),
            requirement_id=str(item.get("requirement_id") or ""),
            detail=str(item.get("detail") or "")[:800],
            pack=str(item.get("pack") or "")[:40],
            escalation=escalation,
        ))
    return [f for f in out if f.summary]
