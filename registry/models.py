"""Verified Agent Registry 의 자료 모양.

## 왜 role 이 아니라 capability 인가

「Security Agent」라고 적혀 있다는 이유로 신뢰하지 않는다. 이름은 주장이고,
검증할 수 있는 것은 **무엇을 할 수 있는가(capability)** 와 **무엇을 요구하는가
(permission)** 다. Supervisor 는 역할 이름으로 고르지 않고 필요한 capability
로 고른다.

## 왜 version 이 검증에 붙는가

검증은 **그 버전에 대한 것**이다. 버전이 바뀌면 이전 결과를 인정하지 않는다 —
같은 이름의 다른 물건일 수 있기 때문이다.

## 세 가지 상태

    VERIFIED         검증을 통과했다. Supervisor 가 자동으로 쓸 수 있다
    REVIEW_REQUIRED  검증이 판단을 못 했다. 사람이 봐야 한다
    REJECTED         검증에서 떨어졌다. 자동으로 쓰지 않는다

`REVIEW_REQUIRED` 를 `REJECTED` 와 합치지 않는다. "떨어졌다" 와 "모르겠다" 는
다른 말이고, 합치면 검증이 무엇을 실제로 확인했는지 알 수 없게 된다.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

VERIFIED = "verified"
REVIEW_REQUIRED = "review_required"
REJECTED = "rejected"
STATUSES = (VERIFIED, REVIEW_REQUIRED, REJECTED)

#: Supervisor 가 판단에 쓰는 capability 어휘.
#:
#: 이것은 **닫힌 목록**이다. 열어 두면 Agent 가 스스로 새 capability 이름을
#: 지어내고, 그러면 Supervisor 의 선택이 문자열 일치 놀이가 된다.
CAPABILITIES = (
    "repo.analyze",        # 저장소 구조·언어·시험 명령을 읽어 낸다
    "code.read",           # 코드를 읽고 설명한다
    "product.plan",        # 목표를 요구사항과 수용 기준으로 고정한다
    "ux.design",           # 사용자 흐름·화면·상태를 정한다
    "ui.design",           # 컴포넌트·레이아웃·토큰·시각 상태를 정한다
    "frontend.implement",  # 화면과 상호작용을 만든다
    "backend.implement",   # API·저장·도메인 규칙을 만든다
    "code.modify",         # 코드를 고친다 (일반)
    "test.write",          # 시험을 쓴다
    "test.run",            # 시험을 돌리고 결과를 읽는다
    "security.review",     # 보안 검토 (아래 pack 들의 우산 — 산출물을 낸다)
    "quality.review",      # 정확성·설계 관점으로 검토한다
    "deploy.prepare",      # 컨테이너·CI·환경 설정을 준비한다 (실행은 사람 몫)
    # ---- 범용 확장 (2026-09-16) ----
    "arch.design",         # API 계약·데이터 모델·결정 기록을 정한다
    "db.migrate",          # 마이그레이션과 제약을 쓴다
    "test.mutate",         # 시험의 사각을 변이로 찾는다
    "supply.review",       # 의존성·라이선스·lockfile 출처를 본다
    "a11y.review",         # 접근성을 **정적으로만** 본다 (렌더링은 못 본다)
    "perf.optimize",       # 질의 수·실행 계획을 재서 고친다
    "release.prepare",     # 패키징·버전·릴리스 준비도
    "docs.write",          # 읽을 수 있게 남긴다
    "research.market",     # 시장 조사 — Agent가 없으면 gap, 가짜 구현자 금지
    "presentation.create", # 발표 자료 — 등록된 Agent가 있을 때만 선택
)

#: **보안은 하나의 일이 아니다.** 입력과 오탐 통제가 팩마다 다르므로 Agent 는
#: 하나로 두되 **검증은 팩 단위**로 한다. `security-reviewer VERIFIED` 하나로
#: 「모든 보안 영역이 검증됐다」고 말하지 않기 위한 장치다.
SECURITY_PACKS = (
    "security.application",         # 주입·웹 취약점 — 정적 소스
    "security.auth",                # 인증·인가·세션
    "security.dependency",          # 알려진 취약 의존성
    "security.secret",              # 비밀값 노출 (가짜 예시와 구분)
    "security.license_provenance",  # 라이선스·재배포·출처
)

#: **부분만 덮는 capability.** 레지스트리와 Catalog 에 부분이라고 적고,
#: 수용 기준이 이 영역에 걸리면 COMPLETE 가 아니라 HUMAN_REQUIRED 를 돌려준다.
#: 덮지 못하는 것을 덮는 척하지 않기 위한 장치다.
PARTIAL_CAPABILITIES = {
    "a11y.review": "정적 마크업만 본다. 렌더된 화면·스크린리더는 사람이 봐야 한다",
    "perf.optimize": "질의 수와 실행 계획만 잰다. 지연·부하 임계값은 판단이라 다루지 않는다",
    "deploy.prepare": "설정 파일만 만든다. 운영 배포는 사람 권한이다",
}

#: 팩도 정식 capability 다 — 선택과 검증이 둘 다 이 어휘를 쓴다.
CAPABILITIES = CAPABILITIES + SECURITY_PACKS

#: capability 가 만들어 내는 artifact. **없으면 그 Agent 는 팀원이 아니다.**
PRODUCES: dict[str, str] = {
    "repo.analyze": "RepoProfile",
    "product.plan": "ProductBrief",
    "arch.design": "ArchitectureSpec",
    "db.migrate": "MigrationEvidence",
    "test.mutate": "TestGapReport",
    "perf.optimize": "PerfEvidence",
    "docs.write": "DocsEvidence",
    "research.market": "ResearchArtifact",
    "presentation.create": "PresentationArtifact",
    "release.prepare": "ReleaseEvidence",
    "ux.design": "UXSpec",
    "ui.design": "DesignSpec",
    "frontend.implement": "Implementation",
    "backend.implement": "Implementation",
    "code.modify": "Implementation",
    "test.run": "TestEvidence",
    "security.review": "SecurityReview",
    "quality.review": "CodeReview",
}

#: 아는 산출물 이름. `input_contract` / `output_contract` 가 여기 기댄다.
#:
#: **supervisor 를 import 하지 않는다.** registry 가 supervisor 를 알면
#: 의존이 거꾸로 선다. 같은 낱말이 두 곳에 있게 되므로, 두 곳이 어긋나면
#: `tests/test_supervisor_team.py` 가 떨어진다.
ARTIFACT_KINDS = tuple(sorted(set(PRODUCES.values()) | {
    "TestGapReport", "ResearchArtifact"}))

#: 권한 어휘. Claude Code 의 tool 이름에 그대로 대응한다 —
#: 우리가 새 어휘를 만들면 집행할 방법이 없다.
PERMISSIONS = (
    "Read", "Glob", "Grep",        # 읽기
    "Edit", "Write",               # 쓰기
    "Bash",                        # 명령 실행
    "WebSearch", "WebFetch",       # 외부 통신
)

#: Agent 가 속한 갈래. **닫힌 목록** — Catalog 의 분류와 선택 규칙이 여기 기댄다.
CATEGORIES = (
    "foundation",      # 저장소·요구사항·의존성·조사 — 다른 일의 바탕
    "product",         # 무엇을 만들지 정한다
    "design",          # 어떻게 보이고 움직일지 정한다
    "architecture",    # 구조를 정한다
    "implementation",  # 실제로 만든다
    "quality",         # 맞게 만들었는지 본다
    "security",        # 안전하게 만들었는지 본다
    "infra",           # 돌아가게 만든다
    "data_ai",         # 데이터와 모델을 다룬다
    "documentation",   # 읽을 수 있게 남긴다
    "governance",      # 증거·권한·출처·라이선스를 감시한다
    "adversarial",     # 우리 결과를 깨뜨리려 한다
)

#: 이 Agent 가 잘못 움직였을 때 얼마나 다치는가. 권한·검토 강도를 정하는 축이다.
RISKS = ("low", "medium", "high")

#: 사람만 승인할 수 있는 것. Agent manifest 가 이걸 요구하면 자동 승인하지 않는다.
HUMAN_ONLY_PERMISSIONS = (
    "secret.read",        # 비밀값 접근
    "deploy.production",  # 운영 배포
    "repo.destructive",   # 되돌리기 어려운 저장소 조작
)


@dataclass
class Verification:
    """한 번의 검증 결과. **근거 없이 상태만 두지 않는다.**"""

    status: str
    verified_at: str
    #: 검사 이름 -> 통과 여부. 무엇을 실제로 확인했는지가 여기 남는다.
    checks: dict[str, bool] = field(default_factory=dict)
    #: 검사별 실측 근거. 사람이 읽고 판단할 수 있어야 한다.
    evidence: dict[str, str] = field(default_factory=dict)
    #: 왜 이 상태인가. REJECTED / REVIEW_REQUIRED 면 반드시 채운다.
    reasons: list[str] = field(default_factory=list)
    #: 검증이 돈 대상 버전. 버전이 바뀌면 이 결과는 무효다.
    version: str = ""
    #: **팩별 상태.** `{"security.auth": "verified", ...}`.
    #: 비어 있으면 팩을 나눠 검증하지 않은 Agent 다.
    packs: dict[str, str] = field(default_factory=dict)
    #: 검증기가 붙인 서명. **손으로 쓴 검증 결과를 가려낸다.**
    signature: str = ""

    def is_usable(self, capability: str | None = None) -> bool:
        """쓸 수 있는가. **팩을 물으면 그 팩의 상태로 답한다.**

        Agent 전체가 통과했다고 모든 팩이 통과한 것이 아니다. auth 작업에
        이 Agent 를 고르려면 auth 팩이 통과했는지 봐야 한다.
        """
        if self.status != VERIFIED:
            return False
        if capability and self.packs:
            return self.packs.get(capability, VERIFIED) == VERIFIED
        return True


@dataclass
class AgentManifest:
    """Registry 에 등록된 Agent 하나.

    **이 구조가 source of truth 다.** Supervisor 는 여기 적힌 capability 와
    permission 만 보고 고르고, 실행할 때도 여기 적힌 권한만 준다.
    """

    agent_id: str
    name: str
    description: str
    version: str
    capabilities: list[str]
    #: 이 Agent 가 요구하는 권한. 실행 시 **이 목록만** 허용한다.
    permissions: list[str]
    #: 사람 승인이 필요한 것을 요구하는가.
    human_only: list[str] = field(default_factory=list)
    #: 제작자/출처. 누가 만들었는지 모르는 것을 자동으로 쓰지 않는다.
    author: str = ""
    source: str = ""
    #: Agent 에게 주는 지시. Adapter 가 이걸 시스템 프롬프트로 쓴다.
    instructions: str = ""
    #: 검증이 실제로 돌려 보는 과제. 없으면 capability 를 확인할 길이 없다.
    selftest: dict[str, Any] = field(default_factory=dict)
    verification: Verification | None = None

    # ---- Agent Spec (§9) — Agent 가 늘어나면 **선택**이 핵심 기능이 된다 ----
    #: 어느 갈래인가. Catalog 분류와 선택 규칙이 쓴다.
    category: str = ""
    #: 이 Agent 가 맡는 일 한 문장.
    responsibility: str = ""
    #: **맡지 않는 일.** 이게 없으면 Agent 는 남의 일까지 한다 — 비어 있으면
    #: 경계가 없다는 뜻이고, 경계 없는 전문가는 전문가가 아니다.
    non_responsibility: list[str] = field(default_factory=list)
    #: 시작하려면 받아야 하는 artifact 종류.
    input_contract: list[str] = field(default_factory=list)
    #: 내놓는 artifact 종류. 배경 조사만 하는 Agent 는 빈 문자열.
    output_contract: str = ""
    #: 잘못 움직였을 때의 피해 크기 (low/medium/high).
    risk: str = ""
    #: 언제 부르는가 / 언제 부르지 않는가. Supervisor 의 선택 근거가 된다.
    selection_rule: list[str] = field(default_factory=list)
    non_selection_rule: list[str] = field(default_factory=list)
    #: 어떤 경우에 멈추고 사람을 불러야 하는가.
    escalation: list[str] = field(default_factory=list)
    #: 알려진 실패 방식. 검증이 무엇을 노려야 하는지 알려 준다.
    expected_failure: list[str] = field(default_factory=list)
    #: 이 Agent 정의 자체의 라이선스와, 설계에 참고한 출처 id.
    license: str = ""
    source_refs: list[str] = field(default_factory=list)
    #: **고쳐도 되는 자리.** glob 목록. 비어 있으면 경로 제한이 없다.
    #: 여기 밖의 파일을 고치면 산출물은 내용과 무관하게 검증에서 떨어진다 —
    #: 시험을 고쳐 통과시키거나 남의 영역을 건드리는 것을 막는다.
    write_scope: list[str] = field(default_factory=list)
    #: **여기만은 고치면 안 된다.** `write_scope` 가 비어 있어도 집행된다.
    #:
    #: 허용 목록만으로는 「이것 말고 전부」를 적을 수 없다. 구현자에게 저장소
    #: 전체를 허용하면서 `migrations/` 만 빼려면 금지 목록이 있어야 한다.
    #: 되돌리기 어려운 변경은 **한 자리에서만** 나와야 한다 — 두 곳에서 나오면
    #: 무엇이 무엇을 덮었는지 나중에 가릴 수 없다.
    write_deny: list[str] = field(default_factory=list)

    # Optional deployment contract. Absence is UNKNOWN, never ready for Desktop.
    # An Agent definition and its Provider connection are separate identities.
    runtime: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict:
        out = asdict(self)
        if self.verification is None:
            out["verification"] = None
        return out

    @classmethod
    def from_dict(cls, raw: dict) -> "AgentManifest":
        data = dict(raw)
        ver = data.pop("verification", None)
        agent = cls(**data)
        if ver:
            agent.verification = Verification(**ver)
        return agent

    def is_usable(self, capability: str | None = None, *, key_file=None, key_material=None) -> bool:
        """Supervisor 가 자동으로 쓸 수 있는가.

        셋을 모두 본다 — 통과했는가 / **이 버전**에 대한 것인가 /
        **우리 검증기가 낸 것인가**. 마지막이 없으면 파일에 손으로
        `verified` 라고 써 넣는 것만으로 자동 사용 대상이 된다(실측).
        """
        from .integrity import is_trusted
        return (self.verification is not None
                and self.verification.is_usable(capability)
                and self.verification.version == self.version
                and is_trusted(self, key_file=key_file, key_material=key_material))

    def covers(self, capability: str) -> bool:
        return capability in self.capabilities

    def unusable_reason(self, capability: str | None = None) -> str:
        """왜 쓸 수 없는가. **거부됨과 아직 확인 안 됨은 다른 말이다.**

        패키지에 담겨 온 검증 결과는 다른 기계에서 난 것이라 여기서는 서명이
        맞지 않는다. 그건 그 Agent 가 나쁘다는 뜻이 아니라 **이 기계에서 아직
        확인하지 않았다** 는 뜻이고, `supervisor init` 이 해결한다.
        """
        from .integrity import is_trusted
        v = self.verification
        if v is None:
            return "아직 검증하지 않았습니다"
        if v.status == REJECTED:
            return "검증에서 떨어졌습니다"
        if v.status == REVIEW_REQUIRED:
            return "사람이 봐야 합니다"
        if v.version != self.version:
            return f"v{v.version} 를 검증했는데 지금은 v{self.version} 입니다"
        if not is_trusted(self):
            return "이 기계에서 아직 확인하지 않았습니다"
        if capability and v.packs and v.packs.get(capability, VERIFIED) != VERIFIED:
            return f"{capability} 팩이 {v.packs[capability]} 입니다"
        return ""


def shape_problems(raw: dict) -> list[str]:
    """manifest 의 모양을 본다. **내용이 참인지는 검증이 본다.**"""
    problems: list[str] = []
    required = ("agent_id", "name", "description", "version",
                "capabilities", "permissions")
    for field_name in required:
        if not raw.get(field_name):
            problems.append(f"{field_name} 이 비어 있다")
    for cap in raw.get("capabilities") or []:
        if cap not in CAPABILITIES:
            problems.append(
                f"모르는 capability: {cap!r}. 아는 것: {list(CAPABILITIES)}")
    for perm in raw.get("permissions") or []:
        if perm not in PERMISSIONS:
            problems.append(
                f"모르는 permission: {perm!r}. 아는 것: {list(PERMISSIONS)}")
    for perm in raw.get("human_only") or []:
        if perm not in HUMAN_ONLY_PERMISSIONS:
            problems.append(f"모르는 human_only: {perm!r}")
    if not (raw.get("selftest") or {}).get("prompt"):
        problems.append(
            "selftest.prompt 가 없다 — capability 를 확인할 방법이 없는 Agent 는 "
            "검증할 수 없다")

    #: Agent Spec (§9). **선택에 필요한 것이 없으면 고를 수 없다.**
    category = raw.get("category")
    if category and category not in CATEGORIES:
        problems.append(f"모르는 category: {category!r}. 아는 것: {list(CATEGORIES)}")
    elif not category:
        problems.append("category 가 없다 — Catalog 에서 분류할 수 없다")
    risk = raw.get("risk")
    if risk and risk not in RISKS:
        problems.append(f"모르는 risk: {risk!r}. 아는 것: {list(RISKS)}")
    elif not risk:
        problems.append("risk 가 없다 — 권한과 검토 강도를 정할 수 없다")
    if not raw.get("responsibility"):
        problems.append("responsibility 가 없다 — 무엇을 맡는지 적히지 않았다")
    if not raw.get("non_responsibility"):
        problems.append(
            "non_responsibility 가 비었다 — **맡지 않는 일**을 적지 않은 Agent 는 "
            "남의 일까지 한다")
    if not raw.get("selection_rule"):
        problems.append("selection_rule 이 비었다 — 언제 부를지 알 수 없다")

    #: **계약은 아는 낱말로만 쓴다.** 모르는 산출물 이름을 적으면 앞뒤
    #: Agent 가 무엇을 주고받는지 코드가 확인할 수 없다.
    for kind in raw.get("input_contract") or []:
        if kind not in ARTIFACT_KINDS:
            problems.append(
                f"모르는 input_contract: {kind!r}. 아는 것: {list(ARTIFACT_KINDS)}")
    produced = raw.get("output_contract")
    if produced and produced not in ARTIFACT_KINDS:
        problems.append(
            f"모르는 output_contract: {produced!r}. "
            f"아는 것: {list(ARTIFACT_KINDS)}")
    #: 선언한 capability 가 만드는 것과 **다른 것을 만든다고 적으면** 안 된다.
    #: 그러면 뒤 Agent 가 오지 않을 물건을 기다린다.
    makes = {PRODUCES[c] for c in (raw.get("capabilities") or [])
             if c in PRODUCES}
    if produced and makes and produced not in makes:
        problems.append(
            f"output_contract 가 {produced!r} 인데 선언한 capability 는 "
            f"{sorted(makes)} 를 만든다 — 뒤 Agent 가 오지 않을 것을 기다린다")
    #: **부분만 덮는 일을 맡으면 무엇이 빠지는지 적어야 한다.**
    partial = [c for c in (raw.get("capabilities") or [])
               if c in PARTIAL_CAPABILITIES]
    if partial and not raw.get("expected_failure"):
        problems.append(
            f"부분만 덮는 capability {partial} 를 맡으면서 expected_failure 가 "
            f"비었다 — 못 하는 것을 적지 않으면 수용 기준이 그 영역일 때 "
            f"조용히 통과한다")

    #: **검토자는 고칠 수 없다.** 만든 사람과 보는 사람이 같으면 검토가 아니다.
    #: 이 규칙은 문서가 아니라 적재 시점에 집행한다.
    caps = set(raw.get("capabilities") or [])
    perms = set(raw.get("permissions") or [])
    reviews = caps & {"security.review", "quality.review", "supply.review",
                      "a11y.review", "test.mutate"}
    writes = caps & {"code.modify", "backend.implement", "frontend.implement",
                     "db.migrate", "perf.optimize", "test.write"}
    if reviews and writes:
        problems.append(
            f"검토({sorted(reviews)})와 수정({sorted(writes)})을 한 Agent 가 "
            f"겸한다 — 자기가 고친 것을 자기가 통과시키게 된다")
    if reviews and ({"Edit", "Write"} & perms):
        problems.append(
            f"검토 Agent 가 Edit/Write 를 요구한다 ({sorted(reviews)}) — "
            f"검토자는 소스를 고치지 않는다")
    if raw.get('runtime'):
        from .catalog import runtime_problems
        problems.extend(runtime_problems(raw['runtime']))
    return problems


def dumps(agent: AgentManifest) -> str:
    return json.dumps(agent.as_dict(), ensure_ascii=False, indent=2) + "\n"
