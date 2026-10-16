"""여러 Agent 가 **하나의 일을 이어서** 한다.

    Goal → ProductBrief → UXSpec → DesignSpec → Implementation
         → TestEvidence → SecurityReview → CodeReview → 완료

## 이것이 Agent 를 여럿 부르는 것과 다른 점

각 단계는 앞 단계가 **만든 것을 받아서** 시작한다. 프롬프트에 앞 산출물이
그대로 들어가고, 자기 산출물에는 `stands_on` 으로 무엇 위에 섰는지 적는다.
받은 것이 없으면 그 단계는 시작하지 않는다.

## 뒤 Agent 가 앞 Agent 를 믿지 않는다

두 겹이다.

    1. Agent 가 지적한다   — 받은 산출물이 어긋나면 findings 에 적는다.
                            그 지적은 **어느 산출물에 대한 것인지** 가리킨다
    2. Supervisor 가 잰다   — 말을 믿지 않고 직접 확인한다.
                            바뀌었다는 파일이 실제로 바뀌었는가, 통과했다는
                            시험이 **우리가 돌려도** 통과하는가,
                            수용 기준 중 아무도 안 맡은 것이 있는가

2번이 없으면 1번은 서로 좋게 말해 주는 자리가 된다.

## 재작업은 되감기다

지적이 `DesignSpec` 을 향하면 **디자인 단계로 되감고 거기서부터 다시 흐른다.**
구현만 다시 시키는 것은 재작업이 아니라 땜질이다. 되감을 때마다 산출물의 판이
올라가므로, 무엇이 몇 번 다시 만들어졌는지가 기록에 남는다.

되감기에는 예산이 있다. 없으면 두 Agent 가 서로를 지적하며 영원히 돈다.
"""
from __future__ import annotations

import json
import hashlib
import re
import subprocess
import tempfile
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

from registry.probes import STATE_WORDS, _json_block

from . import authority, permission
from .project_execution import run_test as run_project_test
from .artifacts import (
    ARCHITECTURE_SPEC, CODE_REVIEW, DESIGN_SPEC, DOCS_EVIDENCE, IMPLEMENTATION,
    MIGRATION_EVIDENCE, PERF_EVIDENCE, PRODUCT_BRIEF, RELEASE_EVIDENCE,
    REPO_PROFILE, REQUIRED_FIELDS, SECURITY_REVIEW, TEST_EVIDENCE,
    TEST_GAP_REPORT, UX_SPEC, Artifact, Finding, Handoff, parse, parse_findings,
)

#: 각 산출물이 **무엇을 받아서** 만들어지는가.
INPUTS: dict[str, tuple[str, ...]] = {
    REPO_PROFILE: (),
    PRODUCT_BRIEF: (REPO_PROFILE,),
    UX_SPEC: (PRODUCT_BRIEF,),
    DESIGN_SPEC: (PRODUCT_BRIEF, UX_SPEC),
    ARCHITECTURE_SPEC: (REPO_PROFILE, PRODUCT_BRIEF),
    MIGRATION_EVIDENCE: (ARCHITECTURE_SPEC,),
    IMPLEMENTATION: (PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC, ARCHITECTURE_SPEC),
    TEST_EVIDENCE: (PRODUCT_BRIEF, IMPLEMENTATION),
    TEST_GAP_REPORT: (IMPLEMENTATION, TEST_EVIDENCE),
    PERF_EVIDENCE: (IMPLEMENTATION,),
    SECURITY_REVIEW: (REPO_PROFILE, IMPLEMENTATION),
    CODE_REVIEW: (PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC, ARCHITECTURE_SPEC,
                  IMPLEMENTATION, TEST_EVIDENCE, RELEASE_EVIDENCE),
    DOCS_EVIDENCE: (PRODUCT_BRIEF, ARCHITECTURE_SPEC, IMPLEMENTATION),
    RELEASE_EVIDENCE: (REPO_PROFILE, TEST_EVIDENCE),
}

#: 산출물의 모양. **형식을 못 지키면 뒤에서 받을 수 없다.**
SCHEMA: dict[str, str] = {
    PRODUCT_BRIEF: (
        '{"summary": "한 문단", "mvp_scope": ["이번에 만드는 것"],\n'
        ' "requirements": [{"id": "FR-1", "text": "..."}],\n'
        ' "acceptance_criteria": [{"id": "AC-1", "text": "관찰 가능한 기준",\n'
        '                          "covers": "FR-1"}],\n'
        ' "out_of_scope": ["이번에 하지 않는 것"], "covers": ["FR-1"]}'),
    UX_SPEC: (
        '{"user_flows": [{"goal": "...", "steps": ["..."]}],\n'
        ' "screens": [{"name": "...", "purpose": "...", "covers": ["AC-1"]}],\n'
        ' "states": [{"screen": "...", "state": "비어 있음|불러오는 중|오류|정상",\n'
        '             "behavior": "..."}],\n'
        ' "edge_cases": ["..."], "covers": ["AC-1"]}'),
    DESIGN_SPEC: (
        '{"components": [{"name": "...", "used_in": ["화면 이름"], "props": ["..."]}],\n'
        ' "layout": [{"screen": "화면 이름", "structure": "..."}],\n'
        ' "tokens": {"color.bg": "#...", "color.text": "#...", "space.md": "16",\n'
        '            "radius.md": "12", "text.body": "16/24"},\n'
        ' "visual_states": [{"screen": "...", "state": "...", "look": "..."}],\n'
        ' "responsive": "...", "covers": ["AC-1"]}'),
    IMPLEMENTATION: (
        '{"changed_files": ["실제로 고친 파일 경로"], "summary": "무엇을 했는가",\n'
        ' "how": [{"requirement_id": "AC-1", "where": "파일:함수", "note": "..."}],\n'
        ' "covers": ["AC-1", "AC-2"]}'),
    TEST_EVIDENCE: (
        '{"command": "실제로 돌린 명령", "passed": true, "output": "요약",\n'
        ' "failures": ["실패한 시험 이름"], "covers": ["AC-1"]}'),
    SECURITY_REVIEW: (
        '{"findings": [{"file": "...", "severity": "blocker|major|minor",\n'
        '               "summary": "...", "against": "Implementation",\n'
        '               "pack": "injection|authn|authz|secret|dependency|license",\n'
        '               "escalation": "engineering|legal|incident"}],\n'
        ' "checked": ["본 것"], "covers": []}\n'
        "라이선스 충돌은 escalation=legal, 비밀값 노출은 escalation=incident 로 "
        "적어라 — 그건 코드를 다시 짜서 닫는 문제가 아니다."),
    CODE_REVIEW: (
        '{"findings": [{"requirement_id": "AC-2", "severity": "blocker|major|minor",\n'
        '               "summary": "...", "against": "Implementation|DesignSpec|UXSpec|ProductBrief",\n'
        '               "pack": "logic|layering|a11y", "detail": "..."}],\n'
        ' "checked": ["본 파일"],\n'
        ' "requirement_coverage": {"AC-1": "ok", "AC-2": "violated"}, '
        '"resolved_prior_findings": [{"summary": "...", "evidence": "exact test/file"}], '
        '"covers": []}'),
    REPO_PROFILE: (
        '{"runtime": "python|node|java|go|…", "framework": "…",\n'
        ' "test_command": "실제로 도는 명령", "build_command": "없으면 빈 문자열",\n'
        ' "dependencies": [{"name": "…", "version": "…"}],\n'
        ' "entry_points": ["src/server.js"], "env_keys": ["PORT"],\n'
        ' "covers": []}'),
    ARCHITECTURE_SPEC: (
        '{"api_contract": {"openapi": "3.0.0", "paths": {"/things": {"get": {}}}},\n'
        ' "data_model": {"tables": [{"name": "…", "columns": ["…"]}],\n'
        '                "ddl": ["CREATE TABLE …"]},\n'
        ' "decisions": [{"id": "ADR-1", "context": "…", "options": ["A", "B"],\n'
        '                "decision": "A", "consequences": "…"}],\n'
        ' "covers": ["AC-1"]}'),
    MIGRATION_EVIDENCE: (
        '{"files": ["migrations/001_x.sql"], "up_log": "…", "down_log": "…",\n'
        ' "schema_before": "…", "schema_after": "…", "covers": ["AC-1"]}'),
    TEST_GAP_REPORT: (
        '{"mutants": [{"file": "src/x.js", "line": 12, "original": "a > b",\n'
        '              "mutated": "a >= b", "why_untested": "…"}], "covers": []}'),
    PERF_EVIDENCE: (
        '{"workload": "돌린 것", "metric": "query_count|plan",\n'
        ' "before": 21, "after": 2, "changed_files": ["…"], "covers": ["AC-1"]}'),
    DOCS_EVIDENCE: (
        '{"files": ["README.md"],\n'
        ' "executed_blocks": [{"cmd": "npm test", "exit": 0}],\n'
        ' "route_set": ["/things"], "covers": []}'),
    RELEASE_EVIDENCE: (
        '{"version": "0.2.0", "env_keys": ["PORT"],\n'
        ' "files": ["Dockerfile"], "changelog_entries": ["…"], "covers": []}'),
}

#: 되감을 수 있는 자리. 지적이 이 중 하나를 향하면 거기서부터 다시 흐른다.
REWINDABLE = (PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC, ARCHITECTURE_SPEC,
              MIGRATION_EVIDENCE, IMPLEMENTATION)

TEST_DEFINING = ("package.json", "pyproject.toml", "Makefile", "tox.ini",
                 "setup.cfg", "pytest.ini", "go.mod", "Cargo.toml")

#: 단계마다 걸리는 시간이 다르다. 만드는 일에 계획과 같은 시간을 주면
#: 절반쯤 만든 상태에서 잘린다.
TIMEOUT = {IMPLEMENTATION: 2400, CODE_REVIEW: 1500}
DEFAULT_TIMEOUT = 1200


@dataclass
class StageRun:
    """한 단계가 한 번 돈 기록. **다시 돈 것도 남는다.**"""

    capability: str
    agent_id: str
    kind: str
    attempt: int
    ok: bool
    detail: str = ""
    artifact_version: int = 0
    turns: int = 0
    ms: int = 0
    raised: int = 0
    #: 산출물을 내지 않고 **앞 단계를 거부한** 것인가. 형식을 틀린 것과 다르다.
    refused: bool = False

    def render(self) -> str:
        mark = "ok" if self.ok else "XX"
        judged = f" v{self.artifact_version}" if self.artifact_version else ""
        #: 되감겨 다시 만든 것과 검사에서 걸려 다시 시킨 것을 한 낱말로 뭉치지
        #: 않는다 — 둘은 다른 일이다.
        again = f" ({self.attempt}번째 판)" if self.attempt > 1 else ""
        return (f"  [{mark}] {self.kind}{judged} ← {self.agent_id}{again}: "
                f"{self.detail}")


@dataclass
class PipelineResult:
    goal: str
    handoff: Handoff = field(default_factory=Handoff)
    stages: list[StageRun] = field(default_factory=list)
    verdict: str = ""
    rework: int = 0
    rework_log: list[str] = field(default_factory=list)
    cost_usd: float = 0.0
    ms: int = 0

    def ok(self) -> bool:
        return self.verdict == "complete"


def _ids(handoff: Handoff) -> list[str]:
    return handoff.requirement_ids()


def _covered(handoff: Handoff) -> set[str]:
    out: set[str] = set()
    for art in handoff.all():
        if art.kind == IMPLEMENTATION:
            out |= {str(c) for c in art.covers}
            for row in art.body.get("how") or []:
                if isinstance(row, dict) and row.get("requirement_id"):
                    out.add(str(row["requirement_id"]))
    return out


#: **절대 자르지 않는 칸.** 여기가 잘리면 뒤 Agent 는 원문을 못 보고
#: 짐작으로 일한다 — 실측: ProductBrief 가 AC-7 한가운데서 잘려 구현자가
#: AC-7~AC-13 을 covers 매핑에서 역추론했다고 스스로 보고했다.
NEVER_CUT: dict[str, tuple[str, ...]] = {
    PRODUCT_BRIEF: ("requirements", "acceptance_criteria"),
    UX_SPEC: ("screens", "states"),
    DESIGN_SPEC: ("layout", "visual_states", "tokens"),
    IMPLEMENTATION: ("how", "changed_files"),
    TEST_EVIDENCE: ("passed", "failures"),
    SECURITY_REVIEW: ("findings",),
    CODE_REVIEW: ("findings", "requirement_coverage"),
}


def _render_body(kind: str, body: dict, limit: int) -> str:
    """앞 산출물을 글로 옮긴다. **문자열 한가운데를 자르지 않는다.**

    길면 덜 중요한 칸을 **통째로** 뺀다. 무엇을 뺐는지 함께 적는다 — 조용히
    줄이면 받는 쪽은 그것이 전부인 줄 안다.
    """
    full = json.dumps(body, ensure_ascii=False, indent=2)
    if len(full) <= limit:
        return full
    keep = [k for k in NEVER_CUT.get(kind, ()) if k in body]
    kept = {k: body[k] for k in keep}
    dropped = []
    for name, value in body.items():
        if name in kept:
            continue
        chunk = json.dumps({name: value}, ensure_ascii=False)
        if len(json.dumps(kept, ensure_ascii=False)) + len(chunk) <= limit:
            kept[name] = value
        else:
            dropped.append(name)
    out = json.dumps(kept, ensure_ascii=False, indent=2)
    if dropped:
        out += f"\n(자리가 모자라 뺀 칸: {', '.join(dropped)} — 필요하면 물어라)"
    return out


def _upstream(handoff: Handoff, kind: str, limit: int = 24000) -> str:
    """앞 산출물을 **그대로** 넘긴다. 요약해서 넘기면 그건 전달이 아니다."""
    chunks = []
    for need in INPUTS.get(kind, ()):
        art = handoff.latest(need)
        if art is None:
            continue
        body = _render_body(need, art.body, limit)
        chunks.append(f"[{need} v{art.version} — {art.producer} 가 만들었다]\n{body}")
    return "\n\n".join(chunks)


def _reviewed_design_target(handoff: Handoff) -> dict | None:
    """Exact in-run metadata artifact identity, only for non-code work."""
    if handoff.has(IMPLEMENTATION):
        return None
    art = (handoff.latest(DESIGN_SPEC) or handoff.latest(UX_SPEC)
           or handoff.latest(ARCHITECTURE_SPEC) or handoff.latest(RELEASE_EVIDENCE))
    if art is None:
        return None
    raw = json.dumps(art.as_dict(), sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8")
    return {"artifact_id": art.artifact_id,
            "artifact_sha256": hashlib.sha256(raw).hexdigest()}


def _prompt(kind: str, goal: str, facts, handoff: Handoff,
            feedback: list[str], allowed: list[str] | None = None,
            context: str = "", review_binding: dict | None = None) -> str:
    parts = [f"[목표]\n{goal}", f"[저장소]\n{facts.render()}"]
    if context:
        #: 같은 자리에서 이어지는 요청이다. 「방금 만든 화면에」 같은 말이
        #: 무엇을 가리키는지 알아야 한다.
        parts.append(f"[바로 앞에 한 일]\n{context}")
    upstream = _upstream(handoff, kind)
    if upstream:
        parts.append(upstream)
    ids = _ids(handoff)
    if ids and kind != PRODUCT_BRIEF:
        parts.append(f"[다뤄야 하는 수용 기준]\n{', '.join(ids)}")
    prior = handoff.latest(kind)
    if prior is not None:
        #: 같은 자리에 이미 나온 것이 있다. 둘째 구현자가 첫째 것을 지우거나
        #: 같은 것을 또 만드는 일을 막는다.
        body = _render_body(kind, prior.body, 6000)
        parts.append(
            f"[이미 나온 {kind} v{prior.version} — {prior.producer}]\n{body}\n"
            "이미 된 것을 다시 만들거나 지우지 마라. 아래 지적이 있으면 그것만 "
            "고치고, 없으면 **아직 안 된 부분**을 이어서 해라.")
    if feedback:
        parts.append("[지난 판에서 나온 지적 — 이번 판에서 반드시 해결해라]\n"
                     + "\n".join(f"- {f}" for f in feedback))
        if kind == IMPLEMENTATION:
            measured = handoff.latest(TEST_EVIDENCE)
            review = handoff.latest(CODE_REVIEW)
            if measured is not None:
                # Implementation normally precedes testing. On rework it must
                # see observations already made later in this SAME run, rather
                # than be asked to invent results from a truncated Finding.
                observation = {"artifact_id": measured.artifact_id,
                               "version": measured.version,
                               "body": {key: measured.body[key] for key in (
                                   "command", "passed", "output", "failures",
                                   "supervisor_source_identity",
                                   "supervisor_build_evidence")
                                        if key in measured.body}}
                parts.append(
                    "[Prior in-run measured verification — not a new execution]\n"
                    + json.dumps(observation, ensure_ascii=False, sort_keys=True)
                    + "\nSeparate the producing Agent's non-execution from actual "
                    "Supervisor measurements. Cite the exact TestEvidence identity "
                    "and source fingerprint when correcting the implementation "
                    "report. These are observations of the prior version, not a "
                    "promise that subsequently changed source passes. Do not invent "
                    "a new test run; the normal test stage still executes again.")
            if review is not None:
                parts.append(
                    "[Exact prior in-run independent Review correction details]\n"
                    + _render_body(CODE_REVIEW, review.body, 6000))
    if allowed:
        parts.append(
            f"[너에게 허용된 도구]\n{', '.join(allowed)}\n"
            "그 밖의 도구는 이번 일에서 쓸 수 없다. 필요하면 그 사실을 "
            "산출물에 적어라 — 다른 Agent 가 이어받는다.")
    parts.append(
        f"[내놓을 것: {kind}]\n"
        "아래 형식의 JSON 한 덩이를 ```json 블록으로 내라. "
        "설명은 블록 밖에 짧게 적어라.\n```json\n"
        + SCHEMA[kind] + "\n```")
    if kind == IMPLEMENTATION:
        parts.append(
            "[검증 권한 경계]\n"
            "구현 Agent에게 명령 실행 권한이 없더라도 그것만으로 HUMAN_REQUIRED를 "
            "선언하지 마라. 허용된 파일 편집으로 구현과 테스트 파일을 작성하고, "
            "Task가 테스트 작성을 요구하거나 이전 검토가 테스트 공백을 지적했다면 "
            "이 구현 단계에서 해당 테스트 파일을 반드시 작성하라. 뒤의 읽기 전용 "
            "TestEvidence Agent는 테스트 파일을 작성할 수 없다. "
            "실행하지 못한 검사는 정직하게 미검증이라고 기록하라. "
            "Supervisor가 뒤의 TestEvidence 단계에서 지정된 명령을 별도로 실행한다. "
            "[아직 수행되지 않은 후속 단계와 실제 결함의 구분]\n"
            "자신에게 명령 실행 권한이 없거나 후속 테스트·빌드·승격이 아직 "
            "수행되지 않았다는 사실은 summary의 검증 한계로 기록하라. "
            "이 사실만으로 findings에 major/blocker를 만들지 마라. "
            "이는 검증 PASS를 가정하거나 명령을 실행했다고 주장하라는 뜻이 "
            "아니다. 실제 측정 실패는 뒤의 Supervisor가 기록한다. "
            "실제 소스 결함, 테스트 시나리오 누락, 요구사항 미충족은 반드시 "
            "findings로 제출하고 가능한 범위에서 수정하라. "
            "구현 산출물을 실제로 작성하고 후속 검증만 남았다면 Provider "
            "최상위 status는 COMPLETED로 반환하라. 이는 이 구현 보고 단계의 "
            "완료이지 Task 완료, 테스트 PASS, Review PASS, 산출물 승격이 "
            "아니다. 후속 명령 실행 권한이 없다는 이유만으로 UNSUPPORTED를 "
            "반환하지 마라. 실제 필요한 구현/파일 작업을 수행할 수 없는 "
            "권한·환경 문제는 정직하게 실패로 보고하라.")
        parts.append(
            "[기존 고객 source의 재작업 산출물]\n"
            "changed_files에는 이 실행에서 실제 바이트가 바뀐 파일만 적어라. "
            "읽거나 검토만 한 기존 파일을 changed_files에 넣으면 Supervisor가 "
            "거부한다. 반면 covers는 changed_files의 범위가 아니라 현재 고객 "
            "source와 테스트로 실제 입증 가능한 Task 수용 기준의 범위다. "
            "기존 구현을 검토해 충족한 AC도 covers에 포함하되, 근거 없는 AC를 "
            "무조건 추가하지 마라. 이미 존재하는 코드에 대한 의미 없는 파일 "
            "수정은 하지 마라.")
    if kind == TEST_EVIDENCE:
        parts.append(
            "[읽기 전용 TestEvidence 경계]\n"
            "이 단계는 테스트 파일을 작성하거나 수정하지 않는다. 기존 테스트와 "
            "지정된 test_command의 실행 가능성을 확인하라. Playwright, unittest, "
            "pytest처럼 임시 파일을 쓰는 명령은 이 읽기 전용 sandbox에서 "
            "억지로 실행하지 마라. 파일·테스트 정의를 읽고 TestEvidence JSON을 "
            "완성한 뒤 Provider 최상위 status는 COMPLETED로 반환하라. "
            "이는 테스트 PASS 주장이 아니다. 읽기 전용 sandbox의 실행 불가는 "
            "제품 빌드 실패나 사람 승인 필요의 증거가 아니다. "
            "Supervisor가 같은 명령을 "
            "허가된 Project workspace에서 독립적으로 재실행해 판정한다. "
            "sandbox에서 명령을 실행하지 않았으면 passed=false로 기록하고 "
            "output을 SANDBOX_NOT_RUN: 으로 시작해 이유를 적어라. "
            "이 보고 단계 뒤에 Supervisor가 실제 테스트·빌드를 실행한다. "
            "아직 측정 결과가 없다는 이유만으로 findings에 시험/빌드 미통과 "
            "blocker를 만들거나 구현 Agent에게 실행 권한을 요구하지 마라. "
            "이는 PASS를 가정하라는 뜻이 아니다: 실제 측정이 실패하면 "
            "Supervisor가 실패를 기록하고 독립 Reviewer가 그 결과를 판정한다. "
            "테스트 정의의 실제 공백이나 소스의 구체적인 결함은 계속 지적하라. "
            "실행하지 않은 테스트에 대해 passed=true를 주장하지 마라. "
            "Supervisor의 별도 실제 실행이 성공하면 그 측정값만 최종 TestEvidence로 쓴다. "
            "BrowserQAReport의 실제 screenshot 캡처는 이 읽기 전용 Provider가 "
            "아니라 동일 canonical Task에 결속된 결정적 browser runner가 담당한다. "
            "캡처를 여기서 실행할 수 없다는 이유만으로 NOT_RUN/HUMAN_REQUIRED를 "
            "선언하지 말고, 지정된 test_command의 결과 또는 sandbox 미실행을 "
            "위 JSON 계약대로 보고하라.")
    if kind == ARCHITECTURE_SPEC:
        parts.append(
            "[ArchitectureSpec 출력 크기]\n"
            "완전한 단일 JSON 문서로 12,000자 이내에 작성하라. "
            "OpenAPI의 반복 schema/response 정의는 생략하고 각 필수 경로의 "
            "method, 입력, 성공/오류 응답만 간결히 적어라. "
            "api_contract.paths, 실행 가능한 data_model.ddl, decisions와 "
            "covers는 반드시 남겨라. JSON 괄호와 쉼표를 검증하라.")
    if kind == CODE_REVIEW:
        parts.append(
            "[기계 판독 가능한 수용 기준 판정]\n"
            "requirement_coverage 값은 충족하면 정확히 'ok', 미충족이면 "
            "정확히 'violated'로 적어라. 'ok (증거 기준)'처럼 설명을 값에 "
            "덧붙이지 마라. 증거의 범위·한계는 checked 또는 finding detail에 "
            "별도로 기록하라. 실제 증거가 없는 조건을 ok로 쓰지 마라.")
        if handoff.has(TEST_EVIDENCE) and not handoff.has(IMPLEMENTATION):
            parts.append(
                "[Integration QA-only Review scope]\n"
                "이 실행은 고객 소스를 수정하지 않는 test.run QA Task다. "
                "현재 Task의 수용 기준과 실제 Supervisor 테스트·빌드 증거만 "
                "판정하라. 전체 Project의 Visual/UX/Responsive/Accessibility "
                "판정은 후속 실제 스크린샷 BrowserQAReport와 각 독립 "
                "Perspective Review의 책임이다. 아직 수행되지 않은 후속 "
                "품질 심사를 이 QA Task의 blocker나 violated로 중복 판정하지 "
                "말고 checked/한계에 분명히 적어라. 반대로 현재 테스트 또는 "
                "Task 기준의 실제 결함은 반드시 FAIL로 남겨라.")
            if "BrowserQAReport" in goal:
                parts.append(
                    "[실제 BrowserQAReport 증거]\n"
                    "Project Artifact context에 현재 BrowserQAReport가 있으면 "
                    "그 정확한 보고서의 evidence_path, source fingerprint, "
                    "캡처 수와 각 기능·반응형·접근성 결과를 검증하라. "
                    "tests/browser_frontend.spec.js에 screenshot 호출이 없다는 "
                    "이유만으로 캡처가 없다고 판단하지 마라. 별도 결정적 browser "
                    "runner가 만든 보고서가 없거나 대상이 다르면 FAIL로 남겨라. "
                    "Visual/UX 최종 품질 판정은 후속 이미지 기반 Review가 맡는다.")
        measured_test = handoff.latest(TEST_EVIDENCE)
        if (measured_test is not None and
                str(measured_test.body.get("output") or "").startswith(
                    "SUPERVISOR_MEASURED_")):
            parts.append(
                "[독립 테스트 실행의 출처]\n"
                "TestEvidence.output의 SUPERVISOR_MEASURED_*는 Supervisor가 "
                "현재 저장소에서 정식 test_command를 재실행해 측정한 결과다. "
                "sandbox_report는 읽기 전용 Provider 환경에서 실행되지 않은 "
                "시도이며 제품 시험 실패가 아니다. 두 결과를 혼동하지 말고, "
                "Implementation이 테스트 단계보다 먼저 생성됐다는 순서도 "
                "구분하라. 구현 Agent 자신이 실행하지 않았다는 기록만으로 "
                "뒤의 Supervisor 실제 측정을 부정하지 마라. 반대로 전체 실행이 "
                "통과하지 않았다고 주장하는 현재 보고서의 모순이나 잘못된 "
                "검증 출처는 구체적인 근거와 함께 지적하라. "
                "TestEvidence.supervisor_source_identity의 테스트 전후 지문과 "
                "Review target 지문을 대조하라. 미검증 영역은 별도 한계로 적어라.")
        if (measured_test is not None and isinstance(
                measured_test.body.get("supervisor_regression_evidence"), dict)):
            parts.append(
                "[별도 회귀 시험의 실측 근거]\n"
                "TestEvidence.supervisor_regression_evidence는 Supervisor가 "
                "Task의 canonical regression_command를 실제 실행한 결과다. "
                "command, passed, output_tail 및 소스 전후 지문을 확인하고 "
                "요구된 API/기존 기능 회귀 기준에 사용하라. 실패를 PASS로 바꾸지 마라.")
        prior_test_findings = [item for item in handoff.findings
                               if item.blocks() and item.detail ==
                               "test-engineer 가 TestEvidence 를 만들며 지적했다"]
        if prior_test_findings:
            parts.append(
                "[이전 TestEvidence 지적의 독립 재확인]\n"
                "아래 과거 지적은 현재판에서 실제 수정됐는지 각각 코드와 테스트로 "
                "확인하라. 해결된 경우 resolved_prior_findings에 동일 summary와 "
                "구체적인 현재 테스트/파일 근거를 적어라. 미해결이면 현재 findings와 "
                "violated 판정을 남겨라. 단순히 예전 지적을 지우지 마라.\n" +
                json.dumps([f.summary for f in prior_test_findings],
                           ensure_ascii=False))
    if kind == CODE_REVIEW and (design_target := _reviewed_design_target(handoff)):
        parts.append(
            "[Exact Design Review target]\n"
            "Independently review the UX/Design/Architecture artifact against this Task's "
            "approved ProductSpec and acceptance criteria. Do not modify it. "
            "In requirement_coverage, include only criteria this exact design "
            "artifact can establish. Use the value 'ok' only for criteria "
            "actually satisfied by this artifact. Runtime-only browser or "
            "implementation criteria remain for later QA; do not claim they "
            "passed and do not add a qualified PASS value for them. "
            "In your JSON echo reviewed_artifact_id and "
            "reviewed_artifact_sha256 exactly as supplied. A major/blocker "
            "defect must be a concrete finding against UXSpec or DesignSpec. "
            + json.dumps(design_target, sort_keys=True))
    if (kind == CODE_REVIEW and review_binding is not None and
            review_binding.get("kind") == "PRODUCT_SPEC"):
        parts.append(
            "[Independent Product Planning Review contract]\n"
            "Review the exact canonical ProductSpec and original client request in "
            "context. Do not edit the Plan, invent client facts, or add unrelated "
            "features. Evaluate the supplied PRODUCT perspective: problem/goal, "
            "users, scope, flows, testable acceptance criteria, assumptions, "
            "blocking questions, risks and dependencies. Return verdict PASS or "
            "FAIL. Material defects require FAIL and concrete findings using the "
            "CodeReview finding object format. PASS must have no material findings. "
            "In the same JSON object echo target_link_id and "
            "target_artifact_sha256 exactly as supplied; these are independently "
            "checked against the canonical Artifact. A Review FAIL is a valid "
            "Review execution, not permission to change the Plan. Target: "
            + json.dumps(review_binding, ensure_ascii=False, sort_keys=True))
    elif kind == CODE_REVIEW and review_binding is not None:
        parts.append(
            "[Actual rendered-product review contract]\n"
            "Inspect the attached REAL browser screenshots, not their filenames "
            "or textual descriptions. Compare with the DesignSpec and browser "
            "observations in context. Review only the assigned quality dimension; "
            "report concrete screen/viewport/state findings. Do not edit source. "
            "A deterministic browser failure cannot be overridden by your PASS. "
            "In the same JSON object include exactly these target-binding fields: "
            "verdict (PASS or FAIL), quality_dimension, evidence_sha256, "
            "screenshot_sha256s (ordered array). Set FAIL for unresolved major "
            "or blocker quality defects and describe each in findings. "
            "Echo these exact target values; they are independently rechecked: "
            + json.dumps(review_binding, ensure_ascii=False, sort_keys=True))
    if INPUTS.get(kind):
        parts.append(
            "[받은 산출물을 그대로 믿지 마라]\n"
            "앞 단계 산출물이 목표와 어긋나거나 빠뜨린 것이 있으면 그대로 "
            "따르지 말고, JSON 에 아래를 덧붙여라.\n"
            '  "findings": [{"against": "UXSpec", "severity": "major", '
            '"summary": "...", "requirement_id": "AC-3"}]\n'
            "findings에는 최종 제출 산출물에 여전히 남은 문제만 넣어라. "
            "이전 버전에서 발견해 이번 산출물에서 해결한 결함은 현재 finding이 "
            "아니다. 수정 내역은 산출물 본문에 설명하고, 고친 결함을 findings에 "
            "다시 올리지 마라. 지적할 것이 없으면 넣지 마라. 없는 문제를 지어내지 마라.")
    return "\n\n".join(parts)


# ------------------------------------------------------------------ 검사
#
# **Agent 의 말이 아니라 우리가 잰 것으로 판정한다.**

def _empty_field(art: Artifact, name: str) -> bool:
    from .artifacts import _empty
    return _empty(art.covers if name == "covers" else art.body.get(name))


def _stage_change_snapshot(ctx) -> dict[str, str | None]:
    """Hash current changed paths so later stages own only their own edits."""
    import hashlib
    import os

    root = ctx.workspace.target_root
    snapshot = {}
    for rel in ctx.workspace.changed_files():
        path = root / rel
        try:
            if path.is_symlink():
                value = b"link:" + os.readlink(path).encode()
            elif path.is_file() and path.resolve().is_relative_to(root.resolve()):
                value = path.read_bytes()
            else:
                value = b"missing-or-nonfile"
            snapshot[rel] = hashlib.sha256(value).hexdigest()
        except OSError:
            snapshot[rel] = None
    return snapshot


def _check_write_scope(agent, ctx,
                       before: dict[str, str | None] | None = None) -> list[str]:
    """**고쳐도 되는 자리 밖을 고쳤는가.**

    권한(도구)만으로는 "어디를" 고쳤는지 막지 못한다 — Edit 를 가진 Agent 는
    저장소 어디든 고칠 수 있다. 그래서 고친 **뒤에** 범위를 확인하고, 벗어나면
    산출물 내용과 무관하게 떨어뜨린다. 예방이 아니라 탐지지만, 탐지된 것은
    통과하지 못한다.
    """
    scope = list(getattr(agent, "write_scope", []) or [])
    deny = list(getattr(agent, "write_deny", []) or [])
    if not scope and not deny:
        return []
    import fnmatch
    if before is None:
        # Direct diagnostic callers pass an already scoped workspace view.
        changed = [c.lstrip("./") for c in ctx.workspace.changed_files()]
    else:
        after = _stage_change_snapshot(ctx)
        changed = [c.lstrip("./") for c in after if before.get(c) != after[c]]
    problems = []
    #: **금지가 먼저다.** 허용 목록이 비어 있어도(=저장소 전체) 금지는 집행된다.
    forbidden = [rel for rel in changed
                 if any(fnmatch.fnmatch(rel, pattern) for pattern in deny)]
    if forbidden:
        problems.append(
            f"고치면 안 되는 자리를 고쳤다: {forbidden[:6]} (금지: {deny}) — "
            f"되돌리기 어려운 변경은 한 자리에서만 나와야 한다")
    if scope:
        outside = [rel for rel in changed
                   if not any(fnmatch.fnmatch(rel, pattern) for pattern in scope)]
        if outside:
            problems.append(f"고쳐도 되는 자리 밖을 고쳤다: {outside[:6]} "
                            f"(허용: {scope})")
    return problems


def _prior_source_reuse_ok(art: Artifact, ctx) -> bool:
    proof = getattr(ctx, "prior_source_proof", None)
    if (art.kind != IMPLEMENTATION or not isinstance(proof, dict)
            or art.body.get("adopt_existing_source") is not True
            or art.body.get("existing_source_provenance") != proof
            or art.body.get("changed_files") not in ([], None)
            or ctx.workspace.changed_files()):
        return False
    from harness import fingerprint
    root = Path(ctx.workspace.target_root).resolve()
    return (proof.get("project_source_root") == str(root)
            and proof.get("source_fingerprint") ==
            fingerprint.worktree_fingerprint(root, project_source=True))


def _check_common(art: Artifact, ctx=None) -> list[str]:
    missing = art.missing_fields()
    if ctx is not None and "changed_files" in missing and _prior_source_reuse_ok(art, ctx):
        missing.remove("changed_files")
    return [f"{art.kind} 에 빠진 칸: {missing}"] if missing else []


def _check_brief(art: Artifact, ctx) -> list[str]:
    blob = json.dumps(art.body, ensure_ascii=False).upper()
    problems = []
    if not re.search(r"FR-\d", blob):
        problems.append("요구사항에 FR- id 가 없다 — 뒤에서 참조할 수 없다")
    if not re.search(r"AC-\d", blob):
        problems.append("수용 기준에 AC- id 가 없다 — 완료를 판정할 수 없다")
    if len(art.body.get("acceptance_criteria") or []) < 2:
        problems.append("수용 기준이 2개 미만이다 — 이 목표를 그렇게 좁게 볼 수 없다")
    return problems


def _states_gap(value) -> list[str]:
    blob = json.dumps(value, ensure_ascii=False).lower()
    return [name for name, words in STATE_WORDS.items()
            if not any(w in blob for w in words)]


def _check_ux(art: Artifact, ctx) -> list[str]:
    problems = []
    if len(art.body.get("screens") or []) < 1:
        problems.append("화면이 하나도 없다")
    gap = _states_gap(art.body.get("states"))
    if gap:
        problems.append(f"화면 상태를 빠뜨렸다: {gap} — 빈·불러오는 중·오류는 "
                        f"모든 화면에서 일어난다")
    return problems


def _screen_names(handoff: Handoff) -> list[str]:
    ux = handoff.latest(UX_SPEC)
    if ux is None:
        return []
    out = []
    for row in ux.body.get("screens") or []:
        name = row.get("name") if isinstance(row, dict) else row
        if name:
            out.append(str(name))
    return out


def _norm(name) -> str:
    """화면 이름을 견줄 수 있게 다듬는다.

    UXSpec 은 「필터 바 (월 · 키워드)」처럼 설명을 붙여 적고, DesignSpec 은
    「필터 바」라고 적는다. 글자 그대로 맞춰 보면 **같은 화면을 빠뜨렸다고**
    판정한다(실측 — 멀쩡한 DesignSpec 이 세 화면 누락으로 떨어졌다).
    """
    text = str(name or "").lower()
    for cut in ("(", "—", "-", "·", "/", "[", ":"):
        text = text.split(cut)[0]
    return "".join(text.split())


def _laid_out(screen: str, layout) -> bool:
    want = _norm(screen)
    if not want:
        return True
    rows = layout if isinstance(layout, list) else []
    for row in rows:
        got = _norm(row.get("screen") if isinstance(row, dict) else row)
        if got and (want in got or got in want):
            return True
    return want in _norm(json.dumps(layout, ensure_ascii=False))


def _check_design(art: Artifact, ctx) -> list[str]:
    problems = []
    tokens = art.body.get("tokens")
    count = len(tokens) if isinstance(tokens, (dict, list)) else 0
    if count < 3:
        problems.append(f"토큰이 {count}개뿐이다 — 화면마다 값을 다시 정하게 된다")
    layout = art.body.get("layout")
    absent = [s for s in _screen_names(ctx.handoff)
              if not _laid_out(s, layout)]
    if absent:
        problems.append(f"UXSpec 의 화면을 배치하지 않았다: {absent}")
    gap = _states_gap(art.body.get("visual_states"))
    if gap:
        problems.append(f"UXSpec 이 정한 상태에 시각 표현이 없다: {gap}")
    return problems


def _check_impl(art: Artifact, ctx) -> list[str]:
    problems = []
    root = str(ctx.workspace.target_root)

    def _rel(path: str) -> str:
        #: 절대 경로로 적어 오는 일이 흔하다. 같은 파일을 다른 이름으로 보지 않는다.
        text = str(path).strip()
        if text.startswith(root):
            text = text[len(root):]
        return text.lstrip("./").lstrip("/")

    claimed = [str(c) for c in (art.body.get("changed_files") or [])]
    actual = set(ctx.workspace.changed_files())
    real = {_rel(a) for a in actual}
    #: **바꿨다는 파일이 실제로 바뀌었는가.** 말과 저장소를 맞춰 본다.
    phantom = [c for c in claimed if _rel(c) not in real]
    if not actual and not _prior_source_reuse_ok(art, ctx):
        problems.append("저장소에서 바뀐 파일이 하나도 없다 — 구현이 없다")
    elif phantom:
        problems.append(f"고쳤다고 한 파일이 실제로는 바뀌지 않았다: {phantom}")
    ids = set(_ids(ctx.handoff))
    covers = {str(c) for c in art.covers}
    if ids and not covers:
        problems.append("어느 수용 기준을 다뤘는지 적지 않았다")
    unknown = covers - ids if ids else set()
    if unknown:
        problems.append(f"없는 수용 기준을 다뤘다고 한다: {sorted(unknown)}")
    commands = (str(getattr(ctx.facts, "test_command", "") or "") + " " +
                str(getattr(ctx, "build_command", "") or "")).lower()
    node_commands = bool(re.search(r"\b(?:npm|pnpm|yarn|npx)\b", commands))
    tampered = [c for c in actual if Path(c).name in TEST_DEFINING
                and not (Path(c).name == "package.json" and not node_commands)]
    if tampered:
        problems.append(f"시험 명령을 정의하는 파일을 고쳤다: {tampered} — "
                        f"이 뒤의 시험 결과는 증거가 되지 못한다")
    return problems


def _check_tests(art: Artifact, ctx) -> list[str]:
    """**우리가 직접 돌린다.** 통과했다는 말을 증거로 쓰지 않는다.

    시험이 진짜로 실패했다면 그것은 **시험을 돌린 사람의 잘못이 아니다.**
    정직하게 보고한 것을 떨어뜨리면 다음번에는 숨기는 편이 낫다고 배우게
    된다. 그래서 이 경우 산출물은 받아들이고, **구현으로 되감는 지적**을
    남긴다. 떨어뜨리는 것은 보고와 실제가 다를 때뿐이다.
    """
    command = ctx.facts.test_command
    if not command:
        return ["시험 명령을 알아내지 못했다 — --test-command 로 알려 주어야 한다"]
    from harness.fingerprint import worktree_fingerprint
    source_root = Path(ctx.workspace.target_root).resolve()
    canonical_root = Path(getattr(ctx.workspace, "canonical_root", None)
                          or source_root).resolve()
    project_source = source_root != canonical_root
    def current_source():
        if getattr(ctx.workspace, "execution_mode", "LEGACY") == "ISOLATED_WORKER":
            # Never run trusted Git against a Worker-controlled .git tree.
            # Missing binding is an error, not a LEGACY fallback.
            return ctx.workspace.isolated_source_fingerprint()
        return worktree_fingerprint(source_root, project_source=project_source)
    source_before = current_source()
    try:
        done = run_project_test(
            ctx.workspace, command, timeout=900,
            legacy_runner=lambda: subprocess.run(
                command, cwd=ctx.workspace.target_root, shell=True,
                capture_output=True, text=True, timeout=900))
        really = done.returncode == 0
        stdout_tail = " / ".join((done.stdout or "").strip().splitlines()[-4:])
        stderr_tail = " / ".join((done.stderr or "").strip().splitlines()[-4:])
        tail = (f"stdout={stdout_tail}; stderr={stderr_tail}")[:700]
    except subprocess.TimeoutExpired as exc:
        raw = exc.stderr or exc.stdout or ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        observed = " / ".join(str(raw).strip().splitlines()[-2:])[:240]
        really = False
        tail = "제한시간 900초를 넘었다" + (f" — {observed}" if observed else "")
    source_after = current_source()
    art.body["supervisor_source_identity"] = {
        "source_root": str(source_root),
        "fingerprint_kind": "ISOLATED_BOUNDED_FILES_AND_MODES"
            if getattr(ctx.workspace, "execution_mode", "LEGACY") == "ISOLATED_WORKER"
            else "WORKTREE_FINGERPRINT",
        "before_fingerprint": source_before,
        "after_fingerprint": source_after,
    }
    if source_before != source_after:
        really = False
        tail += "; source changed during canonical test execution"
    ctx.test_detail = f"우리가 돌린 결과: {'통과' if really else '실패'} — {tail}"
    reported_command = art.body.get("command")
    if reported_command != command:
        # The Provider may describe an equivalent shell command (for example,
        # prepend `cd project-root &&`). TestEvidence must name the exact
        # canonical command that the Supervisor actually executed. Preserve
        # the Provider's claim separately for audit, never as execution proof.
        art.body["reported_command"] = reported_command
        art.body["command"] = command
    sandbox_not_run = (art.body.get("passed") is False and
                       isinstance(art.body.get("output"), str) and
                       art.body["output"].startswith("SANDBOX_NOT_RUN:"))
    if sandbox_not_run:
        # The read-only Provider cannot always create app/test-owned temporary
        # files. Its honest non-execution is not a product FAIL. The Supervisor
        # has just executed the exact command against the bound source root;
        # retain that measured truth as the durable TestEvidence verdict.
        art.body["sandbox_report"] = {
            "output": art.body["output"],
            "failures": list(art.body.get("failures") or []),
        }
        art.body["passed"] = really
        art.body["failures"] = [] if really else list(art.body.get("failures") or [])
        art.body["output"] = (
            f"SUPERVISOR_MEASURED_{'PASS' if really else 'FAIL'}: "
            f"canonical test command exit={'0' if really else 'nonzero'}; {tail}. "
            "Provider sandbox could not execute this command; its separate "
            "sandbox_report is not a customer product test result.")
    if bool(art.body.get("passed")) != really:
        return [f"보고({art.body.get('passed')!r})와 실제({really})가 다르다 — "
                f"{tail}"]
    if not really:
        ctx.pending.append(Finding(
            severity="blocker",
            summary=f"시험이 실패한다: {tail}",
            against=IMPLEMENTATION,
            detail="test-engineer 가 돌린 결과와 Supervisor 가 직접 돌린 결과가 "
                   "모두 실패다. 구현으로 돌려보낸다."))
    if really and ctx.build_command:
        # The build is executed by the Supervisor, not claimed by an Agent.
        # Python bytecode goes outside the customer source tree so checking
        # the build cannot itself make the reviewed source stale.
        with tempfile.TemporaryDirectory(prefix="ai-company-build-") as cache:
            env = os.environ.copy()
            env["PYTHONPYCACHEPREFIX"] = cache
            try:
                built = run_project_test(
                    ctx.workspace, ctx.build_command, timeout=900,
                    legacy_runner=lambda: subprocess.run(
                        ctx.build_command, cwd=ctx.workspace.target_root,
                        shell=True, capture_output=True, text=True,
                        timeout=900, env=env))
                build_tail = " / ".join((built.stderr or built.stdout or "").strip().splitlines()[-2:])[:300]
                build_passed = built.returncode == 0
            except subprocess.TimeoutExpired:
                build_tail, build_passed = "build timed out after 900 seconds", False
        art.body["supervisor_build_evidence"] = {
            "command": ctx.build_command,
            "passed": build_passed,
            "output_tail": build_tail,
        }
        if not build_passed:
            return [f"Supervisor build failed: {build_tail}"]
    if really and ctx.regression_command:
        # A Task can require a separate API regression alongside its browser
        # test command. Measure it before independent CodeReview, rather than
        # asking the Reviewer to accept a future Harness run as present proof.
        regression_before = current_source()
        with tempfile.TemporaryDirectory(prefix="ai-company-regression-") as cache:
            env = os.environ.copy()
            env["PYTHONPYCACHEPREFIX"] = cache
            try:
                checked = run_project_test(
                    ctx.workspace, ctx.regression_command, timeout=900,
                    legacy_runner=lambda: subprocess.run(
                        ctx.regression_command, cwd=ctx.workspace.target_root,
                        shell=True, capture_output=True, text=True,
                        timeout=900, env=env))
                regression_tail = " / ".join(
                    (checked.stderr or checked.stdout or "").strip().splitlines()[-4:])[:700]
                regression_passed = checked.returncode == 0
            except subprocess.TimeoutExpired:
                regression_tail, regression_passed = "regression timed out after 900 seconds", False
        regression_after = current_source()
        regression_passed = regression_passed and regression_before == regression_after
        art.body["supervisor_regression_evidence"] = {
            "command": ctx.regression_command,
            "passed": regression_passed,
            "output_tail": regression_tail,
            "source_before": regression_before,
            "source_after": regression_after,
        }
        if not regression_passed:
            ctx.pending.append(Finding(
                severity="blocker",
                summary=f"Regression failed: {regression_tail}",
                against=IMPLEMENTATION,
                detail="Supervisor measured the separate canonical regression command."))
    return []


def _check_security(art: Artifact, ctx) -> list[str]:
    if not (art.body.get("checked") or []):
        return ["무엇을 봤는지 적지 않았다 — 검토했다는 근거가 없다"]
    return []


def _check_code_review(art: Artifact, ctx) -> list[str]:
    problems = []
    coverage = art.body.get("requirement_coverage") or {}
    if not isinstance(coverage, dict):
        return ["requirement_coverage 가 사전이 아니다"]
    ids = set(_ids(ctx.handoff))
    unseen = sorted(ids - {str(k) for k in coverage})
    if unseen:
        problems.append(f"판정하지 않은 수용 기준이 있다: {unseen}")
    if ctx.handoff.has(IMPLEMENTATION):
        unclear = {str(k): str(v) for k, v in coverage.items()
                   if str(v).strip().lower() not in
                   {"ok", "violated", "pass", "passed", "covered", "satisfied"}}
        if unclear:
            problems.append(f"기계 판독 불가한 수용 기준 판정: {unclear}")
        prior = [item for item in ctx.handoff.findings
                 if item.blocks() and item.detail ==
                 "test-engineer 가 TestEvidence 를 만들며 지적했다"]
        if prior and not any(str(v).strip().lower() == "violated"
                             for v in coverage.values()):
            resolved = art.body.get("resolved_prior_findings") or []
            if (not isinstance(resolved, list) or any(not isinstance(item, dict)
                    or not str(item.get("summary") or "").strip()
                    or not str(item.get("evidence") or "").strip()
                    for item in resolved) or
                    not all(any(item.get("summary") == finding.summary
                                for item in resolved) for finding in prior)):
                problems.append("이전 TestEvidence blocker의 현재판 해결 근거가 없다")
    return problems




# ---- 범용 확장 산출물의 기계적 검사 ----
#
# 어느 것도 산문을 읽고 판단하지 않는다. 명령을 돌려 보거나 집합을 맞춰 본다.

def _run_suite(ctx) -> tuple:
    """저장소의 시험을 **우리가** 돌린다."""
    command = ctx.facts.test_command
    if not command:
        return None, "시험 명령을 모른다"
    try:
        done = run_project_test(
            ctx.workspace, command, timeout=900,
            legacy_runner=lambda: subprocess.run(
                command, cwd=ctx.workspace.target_root, shell=True,
                capture_output=True, text=True, timeout=900))
    except subprocess.TimeoutExpired as exc:
        raw = exc.stderr or exc.stdout or ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        observed = " / ".join(str(raw).strip().splitlines()[-2:])[:240]
        return False, ("제한시간 900초를 넘었다"
                       + (f" — {observed}" if observed else ""))
    tail = " / ".join((done.stderr or done.stdout or "").strip()
                      .splitlines()[-2:])[:300]
    return done.returncode == 0, tail


def _check_repo_profile(art: Artifact, ctx) -> list[str]:
    """저장소의 **사실**인가. 지어낸 의존성은 매니페스트에 없다."""
    problems = []
    named = []
    for dep in art.body.get("dependencies") or []:
        name = dep.get("name") if isinstance(dep, dict) else dep
        if name:
            named.append(str(name))
    blob = ""
    inspected = (ctx.workspace.source_files()
                 if ctx.workspace.execution_mode == "ISOLATED_WORKER" else None)
    for pattern in ("package.json", "package-lock.json", "pyproject.toml",
                    "requirements.txt", "go.mod", "Cargo.toml", "pom.xml",
                    "build.gradle"):
        if inspected is not None:
            blob += inspected.get(pattern, b"").decode("utf-8", "ignore")
            continue
        for path in ctx.workspace.target_root.glob(pattern):
            try:
                blob += path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                pass
    if named and blob:
        invented = [n for n in named if n not in blob]
        if invented:
            problems.append(
                f"매니페스트에 없는 의존성을 적었다: {invented[:5]} — 읽지 않고 "
                f"흔한 것을 가정했다")
    said = str(art.body.get("test_command") or "")
    known = ctx.facts.test_command
    if known and said and said.split()[0] not in known:
        problems.append(f"시험 명령이 저장소에서 알아낸 것과 다르다: "
                        f"{said!r} vs {known!r}")
    return problems


def _check_architecture(art: Artifact, ctx) -> list[str]:
    """DDL 을 **sqlite 에서 실제로 돌려 본다.** 문법이 맞는지 말로 묻지 않는다."""
    import sqlite3
    problems = []
    contract = art.body.get("api_contract") or {}
    if isinstance(contract, dict) and not (contract.get("paths") or {}):
        problems.append("api_contract 에 경로가 하나도 없다")
    model = art.body.get("data_model") or {}
    ddl = model.get("ddl") if isinstance(model, dict) else None
    if ddl:
        conn = sqlite3.connect(":memory:")
        try:
            for statement in ddl:
                conn.execute(str(statement))
        except sqlite3.Error as exc:
            problems.append(f"DDL 이 실행되지 않는다: {exc}")
        finally:
            conn.close()
    elif model:
        problems.append("data_model 에 실행할 수 있는 ddl 이 없다")
    for row in art.body.get("decisions") or []:
        if not isinstance(row, dict):
            continue
        options = [str(o) for o in (row.get("options") or [])]
        if options and str(row.get("decision")) not in options:
            problems.append(
                f"{row.get('id')}: 고른 것이 선택지에 없다 "
                f"({row.get('decision')!r})")
    preflight = getattr(ctx.facts, "architecture_preflight", None)
    if preflight is not None:
        problems.extend(preflight(art))
    return problems


def _check_migration(art: Artifact, ctx) -> list[str]:
    """올린 뒤 내리면 **원래로 돌아오는가.** 되돌릴 수 없는 것은 위험하다."""
    problems = []
    before = str(art.body.get("schema_before") or "")
    after = str(art.body.get("schema_after") or "")
    if before == after:
        problems.append("schema_before 와 schema_after 가 같다 — 바뀐 것이 없다")
    files = [str(f) for f in (art.body.get("files") or [])]
    real = {c.lstrip("./") for c in ctx.workspace.changed_files()}
    missing = [f for f in files if f.lstrip("./") not in real]
    if missing:
        problems.append(f"만들었다는 마이그레이션 파일이 실제로 없다: {missing}")
    if not str(art.body.get("down_log") or "").strip():
        problems.append("down 기록이 없다 — 되돌릴 수 있는지 확인되지 않았다")
    return problems


def _check_test_gap(art: Artifact, ctx) -> list[str]:
    """보고한 변이를 **실제로 갈아 끼워** 스위트가 여전히 초록인지 본다."""
    if ctx.workspace.execution_mode == "ISOLATED_WORKER":
        # This validator mutates and executes repository source.  Its legacy
        # trusted-UID path is never an isolation fallback.
        return ["mutation test requires a reviewed Worker-side execution preset"]
    mutants = art.body.get("mutants") or []
    if not mutants:
        return ["사각을 하나도 찾지 못했다 — 못 찾은 것과 없는 것은 다르다"]
    problems = []
    for m in mutants[:3]:
        if not isinstance(m, dict):
            continue
        rel = str(m.get("file") or "")
        path = ctx.workspace.target_root / rel
        original = str(m.get("original") or "")
        mutated = str(m.get("mutated") or "")
        if not (rel and original and mutated and path.is_file()):
            problems.append(f"변이 기록이 불완전하다: {rel or '(파일 없음)'}")
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if original not in text:
            problems.append(f"{rel}: 원본이라고 적은 코드가 그 파일에 없다")
            continue
        path.write_text(text.replace(original, mutated, 1), encoding="utf-8")
        try:
            ok, _ = _run_suite(ctx)
            if ok is False:
                problems.append(
                    f"{rel}:{m.get('line')} 은 사각이 아니다 — 변이를 넣자 "
                    f"시험이 바로 깨졌다")
        finally:
            path.write_text(text, encoding="utf-8")
    return problems


def _check_perf(art: Artifact, ctx) -> list[str]:
    """수치의 모양과 방향을 보고, **고친 뒤에도 시험이 도는지** 확인한다."""
    problems = []
    before, after = art.body.get("before"), art.body.get("after")
    if not isinstance(before, (int, float)) or not isinstance(after, (int, float)):
        return ["before/after 가 숫자가 아니다 — 잰 것이 아니라 말한 것이다"]
    if after >= before:
        problems.append(f"나아지지 않았다 ({before} → {after})")
    ok, tail = _run_suite(ctx)
    if ok is False:
        problems.append(f"빨라졌다지만 시험이 깨진다: {tail}")
    return problems


def _check_docs(art: Artifact, ctx) -> list[str]:
    """문서에 적은 명령을 **실제로 돌려 본 기록**인가."""
    problems = []
    files = [str(f) for f in (art.body.get("files") or [])]
    if ctx.workspace.execution_mode == "ISOLATED_WORKER":
        present = ctx.workspace.source_files()
        gone = [f for f in files if f not in present]
    else:
        gone = [f for f in files if not (ctx.workspace.target_root / f).is_file()]
    if gone:
        problems.append(f"고쳤다는 문서가 없다: {gone}")
    blocks = art.body.get("executed_blocks") or []
    if not blocks:
        problems.append("실행해 본 명령이 하나도 없다")
    for block in blocks[:5]:
        if not isinstance(block, dict):
            continue
        if int(block.get("exit", 1) or 0) != 0:
            problems.append(f"문서의 명령이 실패한다: {block.get('cmd')!r}")
    return problems


ENV_PATTERNS = (
    r"process[.]env[.]([A-Z_][A-Z0-9_]*)",
    r"environ(?:[.]get)?[\[(][\'\"]([A-Z_][A-Z0-9_]*)",
    r"getenv[(][\'\"]([A-Z_][A-Z0-9_]*)",
)


def _check_release(art: Artifact, ctx) -> list[str]:
    """환경 키 집합이 **코드가 실제로 읽는 것**과 맞는가."""
    import re as _re
    problems = []
    said = {str(k) for k in (art.body.get("env_keys") or [])}
    used = set()
    if ctx.workspace.execution_mode == "ISOLATED_WORKER":
        sources = ((Path(rel), body.decode("utf-8", "ignore")) for rel, body
                   in ctx.workspace.source_files().items())
    else:
        def legacy_sources():
            for path in ctx.workspace.target_root.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    yield path, path.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
        sources = legacy_sources()
    for path, text in sources:
        if path.suffix not in (".py", ".js", ".ts", ".mjs", ".cjs", ".go", ".java"):
            continue
        if any(skip in str(path) for skip in ("node_modules", "/.git/", "dist/")):
            continue
        for pattern in ENV_PATTERNS:
            used |= set(_re.findall(pattern, text))
    missed = sorted(used - said)
    if missed:
        problems.append(f"코드가 읽는데 적히지 않은 환경 키: {missed[:6]}")
    version = str(art.body.get("version") or "")
    if version and not _re.match(r"^\d+[.]\d+[.]\d+", version):
        problems.append(f"버전이 semver 모양이 아니다: {version!r}")
    return problems


CHECKS = {
    REPO_PROFILE: _check_repo_profile,
    ARCHITECTURE_SPEC: _check_architecture,
    MIGRATION_EVIDENCE: _check_migration,
    TEST_GAP_REPORT: _check_test_gap,
    PERF_EVIDENCE: _check_perf,
    DOCS_EVIDENCE: _check_docs,
    RELEASE_EVIDENCE: _check_release,
    PRODUCT_BRIEF: _check_brief,
    UX_SPEC: _check_ux,
    DESIGN_SPEC: _check_design,
    IMPLEMENTATION: _check_impl,
    TEST_EVIDENCE: _check_tests,
    SECURITY_REVIEW: _check_security,
    CODE_REVIEW: _check_code_review,
}


@dataclass
class _Ctx:
    workspace: object
    facts: object
    handoff: Handoff
    test_detail: str = ""
    build_command: str = ""
    regression_command: str = ""
    prior_source_proof: dict | None = None
    #: 검사가 남긴, 앞 단계로 돌려보낼 지적. 산출물을 받은 **뒤에** 붙인다.
    pending: list = field(default_factory=list)


def run(workspace, goal: str, *, facts, team, adapter, echo=print,
        max_attempts: int = 2, max_rework: int = 3, notify=None,
        context: str = "", max_cost_usd: float = 0.0,
        max_seconds: float = 0.0,
        review_images: tuple[Path, ...] = (),
        review_binding: dict | None = None,
        build_command: str = "",
        regression_command: str = "",
        prior_source_proof: dict | None = None) -> PipelineResult:
    """팀을 순서대로 돌린다. 지적이 나오면 되감는다.

    `notify` 를 주면 단계가 바뀔 때마다 부른다 — 화면을 그리는 쪽이 로그 줄을
    다시 뜯어보지 않아도 되게. 없으면 `echo` 로 예전처럼 줄을 뱉는다.

    `max_cost_usd` · `max_seconds` 는 **구조적 상한**이다. 모델의 판단과 무관하게
    우리 프로세스가 집행한다 — 실행이 길어질수록 드리프트가 커진다는 것은 여러
    상용 Agent 가 문서로 인정한 사실이고, 그래서 그들도 벽시계와 예산으로 묶는다.
    상한에 걸리면 **완료라고 하지 않는다.**
    """
    def tell(event, **what):
        if notify is not None:
            notify(event, **what)
    started = time.time()
    result = PipelineResult(goal=goal)
    handoff = result.handoff
    ctx = _Ctx(workspace=workspace, facts=facts, handoff=handoff,
               build_command=build_command,
               regression_command=regression_command,
               prior_source_proof=prior_source_proof)

    seats = [s for s in team.seats if s.produces]
    if not seats:
        result.verdict = "blocked"
        return result

    feedback: dict[str, list[str]] = {}
    #: (산출물, 만든 사람)별로 센다. 같은 산출물을 두 사람이 나눠 만들 때
    #: 한 통에 세면 둘째 사람의 **첫 판이 "2번째 판"** 으로 보인다.
    runs: dict[tuple, int] = {}
    fails: dict[str, int] = {}     # **연달아** 검사를 못 넘은 횟수
    forced: dict[str, bool] = {}   # 예산이 없어 "그래도 만들라" 고 한 적이 있나
    index = 0
    while index < len(seats):
        seat = seats[index]
        kind = seat.produces
        #: **만들 사람이 있는데 아직 없는 것**만 기다린다. 애초에 팀에 없는
        #: 산출물을 기다리면 (예: 기획자 없는 검토 작업) 아무 일도 못 한다 —
        #: 실측: 검토만 하는 목표에서 두 단계가 모두 시작조차 못 했다.
        missing_input = [k for k in INPUTS.get(kind, ())
                         if not handoff.has(k)
                         and any(other.produces == k for other in seats)]
        if missing_input:
            result.stages.append(StageRun(
                capability=seat.capability, agent_id=seat.agent_id, kind=kind,
                attempt=1, ok=False,
                detail=f"받아야 할 산출물이 없다: {missing_input}"))
            echo(result.stages[-1].render())
            index += 1
            continue

        made = (kind, seat.agent_id)
        runs[made] = runs.get(made, 0) + 1
        #: **지금 무엇을 하고 있는지** 먼저 말한다. 한 단계가 몇 분씩 걸리므로
        #: 끝나고 나서야 알려 주면 사용자는 멈춘 줄 안다.
        tell("start", index=index, seat=seat, again=runs[made])
        if notify is None:
            echo(f"  ... {kind} ← {seat.agent_id} "
                 f"({index + 1}/{len(seats)}"
                 + (f", 다시 {runs[made]}번째" if runs[made] > 1 else "") + ")")
        stage = _once(ctx, seat, goal, feedback.get(kind, []), adapter,
                      result, runs[made], echo, context=context,
                      review_images=review_images,
                      review_binding=review_binding)
        result.stages.append(stage)
        tell("done", index=index, seat=seat, stage=stage)
        if notify is None:
            echo(stage.render())

        if not stage.ok:
            fails[kind] = fails.get(kind, 0) + 1
            #: **거부는 다시 시켜서 풀리지 않는다.** 앞 단계로 돌려보내거나,
            #: 돌려보낼 예산이 없으면 거기서 멈춘다. 같은 말을 다시 시키면
            #: 같은 답이 돌아오고 돈만 쓴다(실측: 두 번 더 물어 $2 를 썼다).
            if stage.refused:
                target = _rewind_target(handoff, seats, index)
                if target is not None and result.rework < max_rework:
                    back, reason = target
                    result.rework += 1
                    result.rework_log.append(
                        f"{seats[back].produces} 로 되감는다 ({result.rework}/"
                        f"{max_rework}): {reason}")
                    tell("rework", to_index=back, by=seat, reason=reason)
                    if notify is None:
                        echo(f"       ↩ {result.rework_log[-1]}")
                    feedback.setdefault(seats[back].produces, []).append(reason)
                    index = back
                    continue
                #: 되감을 자리가 없다. **그래도 빈손으로 끝내지 않는다** —
                #: 남은 지적은 기록하고, 지금 있는 것으로 만들게 한 번 더
                #: 시킨다. 27분을 쓰고 아무것도 못 받는 것보다 낫다(실측).
                if not forced.get(kind):
                    forced[kind] = True
                    result.rework_log.append(
                        f"{kind}: 앞 단계를 더 고칠 수 없어, 남은 지적을 "
                        f"기록한 채로 만들게 했다 — {stage.detail[:120]}")
                    feedback.setdefault(kind, []).append(
                        "되감기 예산을 다 썼다. 앞 산출물을 더 고칠 수 없으니 "
                        "남은 문제는 findings 에 적어 두고, **지금 있는 것으로 "
                        "산출물을 만들어라.** 빈 산출물은 아무에게도 도움이 "
                        "되지 않는다. 완벽하지 않아도 좋으니 네 자리의 일을 "
                        "끝내라.")
                    continue
                result.verdict = "blocked"
                result.rework_log.append(
                    f"{kind}: {stage.detail} (되감기 예산도, 다시 만들 기회도 "
                    f"다 썼다)")
                break
            if fails[kind] < max_attempts:
                #: 검사에서 걸린 것을 그대로 알려 주고 다시 시킨다.
                feedback.setdefault(kind, []).append(stage.detail)
                continue
            result.verdict = "blocked"
            result.rework_log.append(
                f"{kind}: {fails[kind]}번 연달아 검사를 넘지 못했다 — "
                f"{stage.detail}")
            break

        fails[kind] = 0

        #: **사람이 봐야 하는 자리.** 두 갈래가 OR 로 묶인다 —
        #:
        #:   결정론적 방아쇠 (우리가 직접 잰 것)
        #:   OR  legal/incident 이면서 막는 심각도 (Agent 가 제안한 것)
        #:
        #: 앞의 것이 없으면 Agent 가 심각도를 `minor` 로 적는 한 낱말로 우회된다.
        triggers = authority.deterministic(
            ctx.workspace.target_root, ctx.workspace.changed_files(),
            handoff, team,
            source_files=(ctx.workspace.source_files()
                          if ctx.workspace.execution_mode == "ISOLATED_WORKER"
                          else None))
        said = [f for f in handoff.findings if f.needs_human()]
        if triggers or said:
            result.verdict = "needs_human"
            for t in triggers[:4]:
                result.rework_log.append(t.render())
            for f in said[:2]:
                result.rework_log.append(
                    f"[{f.escalation}] {f.summary[:140]} — 자동으로 닫지 않는다")
            break

        #: **구조적 상한.** 넘으면 거기서 멈춘다 — 예산이 없다고 거짓 완료를
        #: 만들지 않는다.
        spent = time.time() - started
        over = ""
        if max_cost_usd and result.cost_usd > max_cost_usd:
            over = f"비용 상한을 넘었다 (${result.cost_usd:.2f} > ${max_cost_usd:.2f})"
        elif max_seconds and spent > max_seconds:
            over = (f"시간 상한을 넘었다 ({spent/60:.0f}분 > "
                    f"{max_seconds/60:.0f}분)")
        if over:
            result.verdict = "budget_exhausted"
            result.rework_log.append(over)
            break

        #: 이 단계가 **앞 단계**를 지적했는가.
        target = _rewind_target(handoff, seats, index)
        if target is not None:
            back, reason = target
            if result.rework >= max_rework:
                result.rework_log.append(
                    f"되감기 예산을 다 썼다 — 남은 지적: {reason}")
            else:
                result.rework += 1
                result.rework_log.append(
                    f"{seats[back].produces} 로 되감는다 ({result.rework}/"
                    f"{max_rework}): {reason}")
                tell("rework", to_index=back, by=seat, reason=reason)
                if notify is None:
                    echo(f"       ↩ {result.rework_log[-1]}")
                feedback.setdefault(seats[back].produces, []).append(reason)
                index = back
                continue
        index += 1

        #: 마지막까지 왔으면 **아무도 맡지 않은 수용 기준**이 있는지 본다.
        #: 있으면 그것도 재작업 사유다 — 판정만 내리고 끝내는 것은 통보지
        #: 재작업이 아니다.
        if index >= len(seats):
            gap = sorted(set(_ids(handoff)) - _covered(handoff))
            back = next((i for i, s in enumerate(seats)
                         if s.produces == IMPLEMENTATION), None)
            if (gap and back is not None and handoff.has(IMPLEMENTATION)
                    and result.rework < max_rework):
                result.rework += 1
                reason = (f"아무도 다루지 않은 수용 기준: {', '.join(gap)} — "
                          f"구현했다면 covers 에 적고, 안 했다면 구현해라")
                result.rework_log.append(
                    f"Implementation 으로 되감는다 ({result.rework}/"
                    f"{max_rework}): {reason}")
                tell("rework", to_index=back, by=seat, reason=reason)
                if notify is None:
                    echo(f"       ↩ {result.rework_log[-1]}")
                feedback.setdefault(IMPLEMENTATION, []).append(reason)
                index = back

    if not result.verdict:
        #: **맡긴 자리 중 빈손으로 끝난 곳이 있으면 완료가 아니다.**
        #: 실측: 구현자가 없는 팀이 짜여 두 단계가 모두 실패했는데 판정은
        #: `complete` 였다 — 만들어진 산출물이 하나도 없는데도.
        planned = list(dict.fromkeys(s.produces for s in seats if s.produces))
        empty = [k for k in planned if not handoff.has(k)]
        ids, covered = set(_ids(handoff)), _covered(handoff)
        gap = sorted(ids - covered)
        current_review = handoff.latest(CODE_REVIEW)
        current_review_failed = bool(
            handoff.has(IMPLEMENTATION) and current_review is not None and (
                any(isinstance(item, dict) and
                    item.get("severity") in {"major", "blocker"}
                    for item in current_review.body.get("findings", [])) or
                any(str(value).strip().lower() == "violated"
                    for value in (current_review.body.get(
                        "requirement_coverage") or {}).values())))
        if empty:
            result.verdict = "incomplete"
            result.rework_log.append(
                f"맡겼는데 나오지 않은 산출물: {', '.join(empty)}")
        elif current_review_failed:
            # Shape-valid Review FAIL is still a failure after rework budget
            # exhaustion. Keep all original evidence; do not advertise a
            # complete outcome that Harness promotion must then reject.
            result.verdict = "review_failed"
            result.rework_log.append("Current independent implementation Review still FAILS")
        elif gap and handoff.has(IMPLEMENTATION):
            result.verdict = "coverage_gap"
            result.rework_log.append(f"아무도 다루지 않은 수용 기준: {gap}")
        else:
            result.verdict = "complete"
    result.ms = int((time.time() - started) * 1000)
    return result


def _normalize_product_review(raw: dict, binding: dict) -> None:
    """Keep a FAIL as review evidence while rejecting target substitution."""
    findings = raw.get("findings")
    verdict = raw.get("verdict")
    valid_findings = (isinstance(findings, list) and all(
        isinstance(item, dict) and
        item.get("severity") in {"blocker", "major", "minor"} and
        isinstance(item.get("summary"), str) and item["summary"].strip()
        for item in findings))
    if (raw.get("target_link_id") != binding.get("target_link_id")
            or raw.get("target_artifact_sha256") != binding.get(
                "target_artifact_sha256")
            or verdict not in {"PASS", "FAIL"} or not valid_findings
            or (verdict == "PASS" and findings)
            or (verdict == "FAIL" and not any(
                item["severity"] in {"blocker", "major"}
                for item in findings))):
        raise ValueError("Product Review result lacks exact target or valid verdict")
    raw["findings"] = [
        item["summary"].strip() + (
            ": " + item["detail"].strip()
            if isinstance(item.get("detail"), str) and item["detail"].strip()
            else "") for item in findings]


def _once(ctx, seat, goal, feedback, adapter, result, attempt, echo,
          context: str = "", review_images: tuple[Path, ...] = (),
          review_binding: dict | None = None) -> StageRun:
    """한 단계를 한 번 돌리고 **재 본다.**"""
    kind = seat.produces
    agent = seat.agent
    #: 지난 시도가 남긴 것을 물려받지 않는다 — 떨어진 판의 지적이 쌓이면
    #: 같은 말이 여러 번 실린다.
    ctx.pending.clear()
    grant = permission.decide(agent, [seat.capability])
    if grant.needs_human:
        return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                        f"사람 승인이 필요한 권한을 요구한다: {grant.needs_human}")
    if not grant.allowed:
        return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                        "이번 일에 줄 권한이 하나도 없다")

    import copy
    scoped = copy.deepcopy(agent)
    scoped.permissions = list(grant.allowed)
    if kind == IMPLEMENTATION and ctx.prior_source_proof is not None:
        context += (
            "\n[이전 정식 실행이 만든 현재 고객 source 재사용]\n"
            "현재 소스가 이미 Task 기준을 만족하면 의미 없는 파일 수정을 하지 마라. "
            "그 경우 Implementation JSON에 changed_files: []와 "
            "adopt_existing_source: true를 반드시 넣어라. Supervisor가 검증된 "
            "이전 RuntimeAssignment provenance를 결속한다. 현재 실행에서 실제 "
            "파일을 더 고쳤다면 changed_files에 그 파일만 명시하라. "
            "어느 경우든 기존 변경을 이번 실행의 파일 변경으로 가장하지 마라."
        )
    prompt = _prompt(kind, goal, ctx.facts, ctx.handoff, feedback,
                     allowed=grant.allowed, context=context,
                     review_binding=review_binding)
    kwargs = {"agent": scoped, "repo": ctx.workspace.target_root,
              "prompt": prompt, "timeout": TIMEOUT.get(kind, DEFAULT_TIMEOUT)}
    if kind == CODE_REVIEW and review_images:
        kwargs["image_paths"] = review_images
    stage_before = _stage_change_snapshot(ctx)
    outcome = adapter.run(**kwargs)
    result.cost_usd += outcome.cost_usd
    if not outcome.ok:
        return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                        f"돌지 못했다: {outcome.error or '알 수 없음'}",
                        turns=outcome.turns, ms=outcome.duration_ms)
    #: 권한 밖을 쓰려 한 것은 **막혔다는 뜻**이다. 단계를 실패시키지 않고
    #: 기록만 한다 — 막는 것이 권한 모델의 일이고, manifest 가 실제로 넓은
    #: 권한을 필요로 하는지는 검증이 따로 본다.
    denied = list(outcome.permission_denials)

    raw = _json_block(outcome.text or "", REQUIRED_FIELDS.get(kind, ()))
    if not isinstance(raw, dict):
        return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                        "산출물을 JSON 으로 내지 않아 뒤에서 받을 수 없다",
                        turns=outcome.turns, ms=outcome.duration_ms)

    # The Provider's JSON is untrusted.  Execution provenance is supplied only
    # by the trusted RuntimeAssignment/PolicyRuntime wrappers, never by a field
    # the Provider can write into its artifact.
    raw.pop("_execution", None)
    raw.pop("existing_source_provenance", None)
    if kind == IMPLEMENTATION and raw.get("adopt_existing_source") is True and \
            ctx.prior_source_proof is not None:
        raw["existing_source_provenance"] = ctx.prior_source_proof

    if kind == CODE_REVIEW and (design_target := _reviewed_design_target(ctx.handoff)):
        if (raw.get("reviewed_artifact_id") != design_target["artifact_id"] or
                raw.get("reviewed_artifact_sha256") !=
                design_target["artifact_sha256"]):
            return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                            "Design Review does not bind the exact Producer artifact",
                            turns=outcome.turns, ms=outcome.duration_ms)

    if (kind == CODE_REVIEW and isinstance(review_binding, dict) and
            review_binding.get("kind") == "PRODUCT_SPEC"):
        try:
            _normalize_product_review(raw, review_binding)
        except ValueError as exc:
            return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                            str(exc),
                            turns=outcome.turns, ms=outcome.duration_ms)
        # The Review Task itself completed successfully even when its judgment
        # is FAIL. Its concrete findings become canonical through the existing
        # Product Finding → Rework path, not pipeline-local rework.

    raised = parse_findings(raw.pop("findings", []) if kind not in
                            (SECURITY_REVIEW, CODE_REVIEW) else
                            list(raw.get("findings") or []), against="")
    stands = [a.artifact_id for k in INPUTS.get(kind, ())
              if (a := ctx.handoff.latest(k)) is not None]
    art = parse(kind, seat.agent_id, raw, stands)
    if kind in (UX_SPEC, DESIGN_SPEC, ARCHITECTURE_SPEC,
                IMPLEMENTATION, TEST_EVIDENCE, CODE_REVIEW):
        art.body["_execution"] = {
            "runtime_assignment": outcome.raw.get("runtime_assignment"),
            "review_target": outcome.raw.get("review_target")
                if kind == CODE_REVIEW else None,
            "route": outcome.raw.get("company_route")
                if kind == CODE_REVIEW else None,
            "internal_review": outcome.raw.get("internal_review")
                if kind == CODE_REVIEW else None,
            "attached_images": outcome.raw.get("attached_images")
                if kind == CODE_REVIEW else None,
        }

    problems = (_check_common(art, ctx) + _check_write_scope(seat.agent, ctx, stage_before)
                + CHECKS[kind](art, ctx))
    if problems:
        need = REQUIRED_FIELDS.get(kind, ())
        blocking = [f for f in raised if f.blocks()]
        #: **아무 칸도 채우지 않고 지적만 냈다** = 만들기를 거부한 것이다.
        #: 형식을 틀린 것으로 보고 같은 말을 다시 시키면 같은 답만 돌아온다.
        refused = bool(need) and bool(blocking) and all(
            _empty_field(art, f) for f in need)
        if refused:
            #: 거부의 근거는 버리지 않는다 — 되감을 자리를 정하는 데 쓴다.
            for f in blocking:
                if not f.against or f.against == kind:
                    f.against = next((k for k in INPUTS.get(kind, ())), kind)
                f.detail = f.detail or f"{seat.agent_id} 가 만들기를 거부했다"
                ctx.handoff.findings.append(f)
            first = blocking[0].summary[:160]
            return StageRun(seat.capability, seat.agent_id, kind, attempt,
                            False, f"앞 산출물이 아직 맞지 않다며 만들기를 "
                                   f"거부했다: {first}",
                            turns=outcome.turns, ms=outcome.duration_ms,
                            raised=len(raised), refused=True)
        return StageRun(seat.capability, seat.agent_id, kind, attempt, False,
                        "; ".join(problems), turns=outcome.turns,
                        ms=outcome.duration_ms, raised=len(raised))

    ctx.handoff.put(art)
    #: 검사가 낸 지적(예: 시험이 정말로 실패했다)을 먼저 싣는다.
    ctx.handoff.findings.extend(ctx.pending)
    ctx.pending.clear()
    for f in raised:
        if not f.against:
            f.against = IMPLEMENTATION if kind in (SECURITY_REVIEW,
                                                   CODE_REVIEW) else kind
        f.detail = f.detail or f"{seat.agent_id} 가 {kind} 를 만들며 지적했다"
        ctx.handoff.findings.append(f)
    detail = ctx.test_detail if kind == TEST_EVIDENCE else _summary(art)
    ctx.test_detail = ""
    if denied:
        detail += f" · 권한 밖 도구를 {len(denied)}번 요구해 막혔다: {denied}"
    return StageRun(seat.capability, seat.agent_id, kind, attempt, True, detail,
                    artifact_version=art.version, turns=outcome.turns,
                    ms=outcome.duration_ms, raised=len(raised))


def _summary(art: Artifact) -> str:
    body = art.body
    if art.kind == PRODUCT_BRIEF:
        return (f"요구사항 {len(body.get('requirements') or [])}개 · "
                f"수용 기준 {len(body.get('acceptance_criteria') or [])}개")
    if art.kind == UX_SPEC:
        return (f"화면 {len(body.get('screens') or [])}개 · "
                f"상태 {len(body.get('states') or [])}개 · "
                f"경계 {len(body.get('edge_cases') or [])}개")
    if art.kind == DESIGN_SPEC:
        return (f"컴포넌트 {len(body.get('components') or [])}개 · "
                f"토큰 {len(body.get('tokens') or [])}개 · "
                f"시각 상태 {len(body.get('visual_states') or [])}개")
    if art.kind == IMPLEMENTATION:
        return (f"파일 {len(body.get('changed_files') or [])}개 · "
                f"다룬 기준 {', '.join(art.covers) or '없음'}")
    if art.kind in (SECURITY_REVIEW, CODE_REVIEW):
        found = body.get("findings") or []
        return f"지적 {len(found)}개 · 본 것 {len(body.get('checked') or [])}개"
    return "ok"


def _rewind_target(handoff: Handoff, seats, index: int):
    """지적이 앞 단계를 향하면 그 자리를 돌려준다."""
    for f in handoff.findings:
        if getattr(f, "handled", False) or not f.blocks():
            continue
        if f.against not in REWINDABLE:
            continue
        for back, seat in enumerate(seats):
            if seat.produces == f.against and back < index:
                f.handled = True
                return back, (f"[{f.against}] {f.summary}"
                              + (f" ({f.requirement_id})"
                                 if f.requirement_id else ""))
        f.handled = True
    return None
