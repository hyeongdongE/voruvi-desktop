"""**사용자가 고르던 것을 Supervisor 가 고른다.**

## 무엇을 정하나

    task_type   무슨 종류의 일인가       (기록과 판단에 함께 쓴다)
    size        얼마나 큰 일인가
    mode        혼자 할 일인가, 팀이 붙을 일인가

## 왜 「팀이 고급이니까 팀」이 아닌가

실측이 반대쪽을 가리킨다 — 같은 앱을 팀은 2562초·$10.86 에, 혼자는 344초·
$1.86 에 만들었고 **둘 다 동작했다.** 그러니 팀은 기본값이 아니라 **이유가
있을 때 붙이는 것**이다. 이유가 없으면 혼자가 낫다.

## 팀을 붙이는 이유 (하나라도 있으면)

    새로 만든다 · 무엇을 만들지가 애매하다 · 화면이 생긴다
    보안·권한이 걸린다 · 여러 영역이 함께 바뀐다 · 되돌리기 어려운 범위다

## 왜 이유를 문장으로 남기나

사용자가 「왜 30분짜리를 골랐나」를 물을 수 있어야 한다. 답할 수 없는 자동
선택은 편의가 아니라 통제 상실이다.
"""
from __future__ import annotations

from dataclasses import dataclass, field

#: 화면이 생기는 일 · 보안이 걸리는 일 · 만드는 일.
UI_CAPS = ("ux.design", "ui.design", "frontend.implement")
BUILD_CAPS = ("code.modify", "frontend.implement", "backend.implement")
RISKY_WORDS = ("로그인", "인증", "권한", "비밀번호", "토큰", "결제", "개인정보",
               "세션", "암호", "login", "auth", "password", "token", "payment",
               "permission", "secret", "session")
NEW_THING_WORDS = ("새로", "새 ", "신규", "처음부터", "만들어", "구축",
                   "new ", "create ", "build ", "scratch", "mvp")
SMALL_WORDS = ("오타", "typo", "이름 바꾸", "rename", "포맷", "주석",
               "문구", "한 줄", "링크")
#: 고치고 다듬는 일. **새로 만드는 일과 값이 다르다** — 여기에 기획을 붙이면
#: 얻는 것 없이 시간만 든다.
MAINTENANCE_WORDS = SMALL_WORDS + (
    "리팩터", "refactor", "정리", "cleanup", "버그", "bug", "fix", "고쳐",
    "고치", "수정", "옮기", "제거", "삭제", "없애", "바꿔", "개선")


@dataclass
class Decision:
    task_type: str
    size: str
    mode: str            # solo | team
    why: str
    signals: list[str] = field(default_factory=list)

    @property
    def team(self) -> bool:
        return self.mode == "team"


def _areas(caps) -> set[str]:
    """바뀌는 **영역**을 센다. `code.modify` 와 `backend.implement` 는 같은
    자리다 — 이름을 세면 한 사람이 하는 일이 두 영역으로 보인다."""
    found = set()
    if "frontend.implement" in caps:
        found.add("frontend")
    if {"backend.implement", "code.modify"} & set(caps):
        found.add("backend")
    return found


def _size(goal: str, plan, facts) -> str:
    if plan.size:
        return plan.size
    text = goal.lower()
    areas = _areas(plan.capabilities)
    if any(w in text for w in SMALL_WORDS):
        return "small"
    if any(w in text for w in NEW_THING_WORDS) or len(areas) > 1:
        return "large"
    if not areas:
        return "small"
    return "medium"


def _type(goal: str, plan) -> str:
    if plan.task_type:
        return plan.task_type
    text = goal.lower()
    if not (set(plan.capabilities) & set(BUILD_CAPS)):
        return "review"
    if "product.plan" in plan.capabilities and (
            set(plan.capabilities) & set(UI_CAPS)):
        return "product-development"
    if any(w in text for w in NEW_THING_WORDS):
        return "feature"
    if any(w in text for w in MAINTENANCE_WORDS):
        return "maintenance"
    return "feature"


def decide(goal: str, plan, facts) -> Decision:
    """무슨 일이고 어떻게 할 일인지 정한다. **이유를 함께 돌려준다.**"""
    text = goal.lower()
    caps = set(plan.capabilities)
    task_type = _type(goal, plan)
    size = _size(goal, plan, facts)

    reasons: list[str] = []
    if task_type == "product-development":
        reasons.append("무엇을 만들지부터 정해야 하는 일이다")
    if plan.uncertain:
        reasons.append("목표만으로는 무엇을 만들지 정해지지 않는다")
    if caps & set(UI_CAPS):
        reasons.append("화면이 생기거나 바뀐다 — 흐름과 상태를 먼저 정해야 한다")
    if "security.review" in caps or any(w in text for w in RISKY_WORDS):
        reasons.append("인증·권한처럼 잘못되면 크게 다치는 자리다")
    if len(_areas(caps)) > 1:
        reasons.append("여러 영역(화면·서버)이 함께 바뀐다")
    if size == "large":
        reasons.append("범위가 크다 — 빠뜨린 요구사항을 나중에 찾으면 비싸다")
    #: 새 기능은 「다 됐다」를 말하려면 만족할 것을 먼저 적어 두어야 한다.
    if task_type == "feature" and size in ("medium", "large"):
        reasons.append("새 기능이라 수용 기준과 독립 검토가 값을 한다")

    #: 작고 분명한 일에는 팀을 붙이지 않는다. 값을 못 한다.
    plainly_small = (size == "small" and task_type in ("maintenance", "review")
                     and not (caps & set(UI_CAPS)))
    if plainly_small:
        reasons = []

    mode = "team" if reasons else "solo"
    if mode == "solo":
        if task_type == "review":
            why = "읽고 판단하는 일이라 검토자만 붙입니다"
        elif plainly_small:
            why = ("작고 분명한 일이라 혼자 합니다 — 팀을 붙이면 시간과 비용만 "
                   "늘고 얻는 것이 없습니다")
        else:
            why = ("한 영역에서 끝나고 화면·보안이 걸리지 않아 혼자 합니다 — "
                   "고친 뒤 시험과 검토는 그대로 합니다")
    else:
        why = " · ".join(reasons)
    return Decision(task_type=task_type, size=size, mode=mode, why=why,
                    signals=reasons)
