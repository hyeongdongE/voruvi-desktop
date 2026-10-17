"""목표에서 **필요한 capability 를 판단한다.**

## 왜 사용자가 Agent 를 고르지 않나

SC-3: 「사용자가 Agent 를 매번 직접 선택하지 않는다」. 그러려면 목표를 읽고
어떤 일이 필요한지 판단하는 쪽이 Supervisor 여야 한다.

## 어떻게 판단하나

두 층이다.

    1. 모델에게 묻는다   — 목표를 읽고 capability 를 고르게 한다
    2. 규칙으로 조인다   — 모델이 고른 것을 **닫힌 어휘**로 거르고, 빠뜨리면
                          안 되는 것을 더한다

2층이 있는 이유: 모델이 없는 capability 이름을 지어내거나, 코드를 고치면서
시험을 안 돌리겠다고 하는 일이 실제로 일어난다. 그때 **규칙이 이긴다.**

모델을 못 부르면 규칙만으로 간다 — 조용히 실패하지 않고, 어느 쪽으로 정했는지
`source` 에 남긴다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from registry.models import CAPABILITIES

#: 목표에 이런 말이 있으면 그 capability 가 필요하다. 모델이 없을 때의 바닥.
HINTS = {
    "code.modify": ("추가", "구현", "고치", "고쳐", "수정", "만들", "바꾸",
                    "바꿔", "지원", "없애", "지워", "붙여", "달아", "넣어",
                    "넣자", "생기", "되도록",
                    "개선", "리팩터", "정리", "삭제", "제거",
                    "add", "implement", "fix", "support", "refactor",
                    "improve", "remove", "delete", "rename"),
    "product.plan": ("만들", "구현", "제품", "기능", "앱", "서비스", "새로",
                     "요구", "build", "app", "product", "feature"),
    "ux.design": ("화면", "흐름", "사용자", "앱", "페이지", "screen", "flow",
                  "ux", "user"),
    "ui.design": ("디자인", "레이아웃", "스타일", "ui", "design", "layout",
                  "컴포넌트"),
    "frontend.implement": ("화면", "페이지", "프론트", "웹", "앱", "컴포넌트",
                           "frontend", "react", "html", "css", "ui"),
    "backend.implement": ("api", "서버", "저장하", "데이터", "모델", "backend",
                          "server", "database", "endpoint"),
    "test.write": ("시험", "테스트", "test"),
    "test.run": ("시험 실행", "테스트 실행", "검증", "run tests", "run committed tests"),
    "security.review": ("보안", "취약", "인증", "권한", "security", "auth"),
    "quality.review": ("검토", "리뷰", "품질", "review"),
    "deploy.prepare": ("배포", "릴리스", "deploy", "release"),
    #: ---- 범용 확장 ----
    #:
    #: 여기가 비어 있으면 **Agent 는 있는데 고를 수가 없다.** 실측: 새 Agent
    #: 6개를 만들고 검증까지 마쳤는데, 규칙 바닥에 낱말이 없어 모델이 없는
    #: 환경에서는 한 번도 불리지 않았다. 등록된 것과 닿을 수 있는 것은 다르다.
    #:
    #: 낱말은 **다른 자리와 겹치지 않는 것**으로 고른다. 예를 들어 「설계」는
    #: ui.design 과 겹치므로 arch.design 에는 「구조」·「아키텍처」를 쓴다.
    "arch.design": ("아키텍처", "구조 설계", "시스템 구조", "도메인 모델",
                    "api 설계", "adr", "architecture", "schema design"),
    "db.migrate": ("마이그레이션", "스키마 변경", "테이블 추가", "컬럼 추가",
                   "migration", "alter table", "ddl"),
    "perf.optimize": ("성능", "느리", "느려", "최적화", "병목", "n+1",
                      "performance", "slow", "optimi"),
    "test.mutate": ("시험이 약", "테스트가 약", "사각", "변이", "mutation",
                    "test gap"),
    "docs.write": ("문서", "readme", "사용법", "가이드", "docs", "document"),
    "release.prepare": ("패키징", "버전", "changelog", "배포 준비",
                        "packaging", "version bump"),
    "supply.review": ("의존성", "공급망", "라이선스", "dependency",
                      "supply chain", "license"),
    "a11y.review": ("접근성", "스크린리더", "wcag", "a11y", "accessib"),
}


#: 닫힌 어휘. 모델이 새 이름을 지어내면 버린다 — 기록이 문자열 놀이가 된다.
TASK_TYPES = ("maintenance", "feature", "product-development", "review")
SIZES = ("small", "medium", "large")


@dataclass
class Plan:
    """무엇이 필요한가에 대한 판단."""

    capabilities: list[str]
    requirement: str = ""
    source: str = ""
    notes: list[str] = field(default_factory=list)
    #: 무슨 종류의 일인가 — maintenance | feature | product-development | review
    task_type: str = ""
    #: 얼마나 큰 일인가 — small | medium | large
    size: str = ""
    #: 목표만 읽고는 무엇을 만들지 정할 수 없는가. 팀을 붙일 큰 이유가 된다.
    uncertain: bool = False

    def render(self) -> str:
        return (f"필요한 capability: {', '.join(self.capabilities)}\n"
                f"판단 근거: {self.source}"
                + ("\n" + "\n".join(f"  · {n}" for n in self.notes)
                   if self.notes else ""))


#: 무엇을 **만들거나 고치라는** 말. 이게 없으면 만드는 일로 보지 않는다.
ACTION_WORDS = HINTS["code.modify"]
#: 만드는 일일 때만 부르는 자리. "저장소 구조를 설명해줘" 에 구현자를 부르지
#: 않기 위한 것이다 — 명사만 보고 팀을 짜면 읽기 작업에도 팀이 붙는다(실측).
BUILD_CAPS = ("code.modify", "frontend.implement", "backend.implement",
              "product.plan", "ui.design", "ux.design", "test.write")


def _rule_based(goal: str) -> list[str]:
    text = goal.lower()
    found = {"repo.analyze", "code.read"}
    building = any(w in text for w in ACTION_WORDS)
    for cap, words in HINTS.items():
        if cap in BUILD_CAPS and not building:
            continue
        if any(w in text for w in words):
            found.add(cap)
    return sorted(found)


def _tighten(caps: set[str], goal: str) -> tuple[set[str], list[str]]:
    """규칙으로 조인다. **모델이 빠뜨리면 안 되는 것을 여기서 채운다.**"""
    notes: list[str] = []
    caps = {c for c in caps if c in CAPABILITIES}
    #: 무엇을 하든 저장소를 먼저 읽어야 한다.
    caps |= {"repo.analyze", "code.read"}

    builds = caps & {"code.modify", "frontend.implement", "backend.implement"}
    if builds:
        #: 고쳤으면 돌려 봐야 한다. 이건 협상 대상이 아니다.
        if "test.run" not in caps:
            caps.add("test.run")
            notes.append("코드를 고치므로 test.run 을 더했다 — 고치고 안 돌려 "
                         "보는 것은 완료가 아니다")
        #: 무엇을 만족해야 하는지 정하지 않으면 완료를 판정할 수 없다.
        if "product.plan" not in caps:
            caps.add("product.plan")
            notes.append("무엇을 만드는 일이므로 product.plan 을 더했다 — "
                         "수용 기준 없이는 됐는지 판정할 수 없다")
        #: 만든 사람이 스스로 합격을 주지 않는다.
        if "quality.review" not in caps:
            caps.add("quality.review")
            notes.append("만든 쪽과 검토하는 쪽을 갈랐다 — 자기 일을 스스로 "
                         "합격시키지 않는다")
    #: 고치라는 말인데 고칠 사람이 없으면 그 실행은 아무것도 하지 못한다.
    #: 실측: 모델이 「확인 단계를 넣어줘」에 test.run·quality.review 만 골라
    #: 구현자가 빠졌고, 팀은 검토만 하다 빈손으로 끝났다.
    if not builds and any(w in goal.lower() for w in ACTION_WORDS):
        caps.add("code.modify")
        notes.append("고치라는 목표인데 고칠 capability 가 빠져 code.modify 를 "
                     "더했다 — 구현자 없이는 아무것도 바뀌지 않는다")
        builds = {"code.modify"}
        if "test.run" not in caps:
            caps.add("test.run")
        if "quality.review" not in caps:
            caps.add("quality.review")

    #: 화면을 만드는데 무엇을 어떻게 보일지 정하지 않으면 그냥 취향이 된다.
    if "frontend.implement" in caps and "ui.design" not in caps:
        caps.add("ui.design")
        notes.append("화면을 만들므로 ui.design 을 더했다")
    if "ui.design" in caps and "ux.design" not in caps:
        caps.add("ux.design")
        notes.append("보이는 것을 정하기 전에 ux.design 으로 흐름과 상태를 "
                     "먼저 정한다")
    return caps, notes


def judge(goal: str, facts, adapter=None, agent=None, *, request_domain="repository") -> Plan:
    """목표를 읽고 필요한 capability 를 정한다."""
    if request_domain == 'desktop':
        business={'research.market':('시장조사','시장 조사','market research'),
                  'presentation.create':('발표 자료','발표자료','presentation','슬라이드','ppt')}
        caps=[c for c,words in business.items() if any(w in goal.lower() for w in words)]
        if caps:
            return Plan(capabilities=caps,requirement=goal,source='결정적 업무 규칙',
                        notes=['등록되지 않은 업무 능력은 부족한 조건으로 표시합니다.'])
    model_caps: set[str] = set()
    requirement = ""
    source = "규칙"
    trouble = ""
    task_type = size = ""
    uncertain = False

    if adapter is not None and agent is not None and adapter.available():
        from registry.probes import _json_block
        prompt = (
            "너는 개발 작업을 분류한다. 아래 목표와 저장소 사실을 읽고, "
            "이 작업에 필요한 capability 를 고른다.\n\n"
            f"[목표]\n{goal}\n\n[저장소]\n{facts.render()}\n\n"
            f"[고를 수 있는 capability]\n{json.dumps(list(CAPABILITIES))}\n\n"
            "JSON 한 덩이만 출력해라. 다른 말은 하지 마.\n"
            '{"capabilities": [...],\n'
            ' "requirement": "무엇을 바꿔야 하는지 한 문장",\n'
            ' "task_type": "maintenance|feature|product-development|review",\n'
            ' "size": "small|medium|large",\n'
            ' "uncertain": true 또는 false}\n'
            "목록에 없는 이름을 지어내지 마라.\n"
            "task_type — 고치고 다듬는 일은 maintenance, 기능을 더하는 일은 "
            "feature, 무엇을 만들지부터 정해야 하는 일은 product-development, "
            "읽고 판단만 하는 일은 review.\n"
            "size — 파일 한둘이면 small, 한 영역이면 medium, 여러 영역이거나 "
            "새로 만드는 것이면 large.\n"
            "uncertain — 목표만 읽고 **무엇을 만들지 정할 수 없으면** true."
        )
        outcome = adapter.run(agent=agent, repo=facts.root, prompt=prompt,
                              timeout=300)
        if not outcome.ok:
            trouble = f"모델을 부르지 못했다: {outcome.error or '알 수 없음'}"
        else:
            data = _json_block(outcome.text or "", ("capabilities",))
            if isinstance(data, dict):
                model_caps = {str(c) for c in (data.get("capabilities") or [])}
                requirement = str(data.get("requirement") or "")
                task_type = str(data.get("task_type") or "")
                size = str(data.get("size") or "")
                uncertain = bool(data.get("uncertain"))
                source = "모델 판단 + 규칙"
            else:
                trouble = ("모델이 JSON 으로 답하지 않았다: "
                           + (outcome.text or "")[:120])

    caps = model_caps or set(_rule_based(goal))
    if not model_caps:
        source = "규칙 (모델 판단을 쓰지 못했다)"
    caps, notes = _tighten(caps, goal)
    if trouble:
        #: 조용히 규칙으로 내려가지 않는다 — 왜 내려갔는지 남긴다.
        notes.append(trouble)
    unknown = model_caps - set(CAPABILITIES)
    if unknown:
        notes.append(f"모르는 capability 를 걸러 냈다: {sorted(unknown)}")
    return Plan(capabilities=sorted(caps), requirement=requirement,
                source=source, notes=notes,
                task_type=task_type if task_type in TASK_TYPES else "",
                size=size if size in SIZES else "", uncertain=uncertain)
