"""보이는 것 — **팀과 흐름이 눈에 보여야 한다.**

## 왜 굳이 보여 주나

같은 일을 도구 하나로 시켜도 코드는 나온다. 다른 점은 **누가 무엇을 맡았고,
무엇을 넘겼고, 어디서 걸려 다시 했는가** 다. 그게 안 보이면 사용자에게는
그냥 느린 Claude Code 다.

## 왜 대시보드를 만들지 않나

여기서 필요한 것은 관제탑이 아니라 **한 화면에 들어오는 진행 상황**이다.
터미널 몇 줄로 끝나는 것을 웹으로 옮기면 관리할 것만 늘어난다.
"""
from __future__ import annotations

from .artifacts import (
    CODE_REVIEW, DESIGN_SPEC, IMPLEMENTATION, PRODUCT_BRIEF, SECURITY_REVIEW,
    TEST_EVIDENCE, UX_SPEC,
)

#: 우리가 아는 산출물. 이 밖을 향한 지적은 되감을 자리가 없다.
KINDS = (PRODUCT_BRIEF, UX_SPEC, DESIGN_SPEC, IMPLEMENTATION, TEST_EVIDENCE,
         SECURITY_REVIEW, CODE_REVIEW)

BAR = "─" * 58


def _wide(text: str) -> int:
    """터미널에서 차지하는 칸 수. 한글은 한 글자가 두 칸이다."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
               for ch in text)


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _wide(text))


def team(team_obj, *, verbose: bool = False) -> str:
    """누가 왜 뽑혔고, 누가 왜 빠졌는가."""
    lines = [BAR, f"팀 {len(team_obj.members())}명"]
    for seat in team_obj.seats:
        made = f" → {seat.produces}" if seat.produces else " → (배경 조사)"
        caps = ", ".join([seat.capability, *seat.also])
        lines.append(f"  ● {seat.agent_id:22s} {caps}{made}")
        lines.append(f"      {seat.why}")
    if team_obj.gaps:
        lines.append("  맡을 사람이 없는 일:")
        for cap, why in team_obj.gaps:
            lines.append(f"  ○ {cap:22s} {why}")
    if team_obj.passed_over:
        lines.append("  부르지 않은 Agent:")
        shown = team_obj.passed_over if verbose else team_obj.passed_over[:6]
        for agent_id, why in shown:
            lines.append(f"  ○ {agent_id:22s} {why}")
        if len(team_obj.passed_over) > len(shown):
            lines.append(f"      … {len(team_obj.passed_over) - len(shown)}명 더 "
                         f"(--verbose 로 전부)")
    lines.append(BAR)
    return "\n".join(lines)


def flow(result) -> str:
    """무엇이 무엇을 딛고 만들어졌는가. **판 번호가 재작업의 흔적이다.**"""
    lines = [BAR, "산출물"]
    arts = result.handoff.all()
    if not arts:
        lines.append("  (아무것도 만들어지지 않았다)")
    seen: dict[str, str] = {}
    for art in arts:
        stands = f" ← {len(art.stands_on)}개 위에" if art.stands_on else ""
        #: 같은 사람이 다시 낸 것만 재작업이다. 다른 사람이 이어 만든 것은
        #: 판이 올라가도 재작업이 아니다 (구현자가 둘일 때).
        mark = "↻" if seen.get(art.kind) == art.producer else "·"
        seen[art.kind] = art.producer
        lines.append(f"  {mark} {art.kind:16s} v{art.version} "
                     f"{art.producer}{stands}")
        if art.covers:
            lines.append(f"      다루는 기준: {', '.join(art.covers)}")
    findings = result.handoff.findings
    if findings:
        lines.append("주고받은 지적")
        for f in findings:
            where = f" [{f.requirement_id}]" if f.requirement_id else ""
            #: Agent 가 없는 산출물 이름을 대기도 한다(실측: Goal, Environment,
            #: TestPlan). 버리지 않되, 되감을 자리가 없다는 것은 밝힌다.
            off = "" if f.against in KINDS else " (되감을 단계가 아니다)"
            lines.append(f"  ! {f.severity:8s} → {f.against}{where}{off}: "
                         f"{f.summary[:70]}")
    if result.rework_log:
        lines.append("재작업")
        for entry in result.rework_log:
            lines.append(f"  ↩ {entry}")
    lines.append(BAR)
    return "\n".join(lines)


def coverage(result) -> str:
    """수용 기준마다 **누가 맡았는가.** 빈칸이 있으면 완료가 아니다."""
    handoff = result.handoff
    ids = handoff.requirement_ids()
    if not ids:
        return ""
    owners: dict[str, list[str]] = {i: [] for i in ids}
    for art in handoff.all():
        for cid in art.covers:
            if cid in owners and art.producer not in owners[cid]:
                owners[cid].append(art.producer)
        if art.kind == IMPLEMENTATION:
            for row in art.body.get("how") or []:
                cid = str(row.get("requirement_id") or "") if isinstance(
                    row, dict) else ""
                if cid in owners and art.producer not in owners[cid]:
                    owners[cid].append(art.producer)
    lines = ["수용 기준 담당"]
    for cid in ids:
        who = ", ".join(owners[cid]) or "(아무도 맡지 않았다)"
        mark = "✓" if owners[cid] else "✗"
        lines.append(f"  {mark} {cid:8s} {who}")
    return "\n".join(lines)


# ------------------------------------------------------------------ 화면
#
# 여기부터는 **처음 보는 사람에게 보이는 것**이다. 내부 이름(artifact 종류,
# capability)을 그대로 보여 주지 않는다 — 알 필요가 없다.

KIND_LABEL = {
    PRODUCT_BRIEF: "요구사항 정리",
    UX_SPEC: "UX 설계",
    DESIGN_SPEC: "UI 설계",
    TEST_EVIDENCE: "테스트",
    SECURITY_REVIEW: "보안 검토",
    CODE_REVIEW: "독립 리뷰",
}
CAP_LABEL = {
    "repo.analyze": "저장소 분석",
    "frontend.implement": "화면 구현",
    "backend.implement": "서버 구현",
    "code.modify": "구현",
}
#: 사람이 읽는 이름. **여기 없으면 agent_id 가 그대로 나온다** — 틀린 이름을
#: 지어내지 않는다. 새 Agent 를 들일 때 같이 채운다.
AGENT_LABEL = {
    "repo-analyst": "저장소 분석가",
    "product-planner": "기획",
    "ux-designer": "UX 디자이너",
    "ui-designer": "UI 디자이너",
    "solution-architect": "구조 설계자",
    "database-implementer": "DB 개발자",
    "backend-implementer": "서버 개발자",
    "frontend-implementer": "화면 개발자",
    "performance-engineer": "성능 담당",
    "test-engineer": "테스터",
    "test-adversary": "시험 공격자",
    "security-reviewer": "보안 검토자",
    "code-reviewer": "코드 리뷰어",
    "technical-writer": "기술 문서 담당",
    "release-engineer": "릴리스 담당",
}
TYPE_LABEL = {"maintenance": "고치기", "feature": "새 기능",
              "product-development": "새로 만들기", "review": "검토"}
SIZE_LABEL = {"small": "작음", "medium": "보통", "large": "큼"}


def who(agent_id: str) -> str:
    return AGENT_LABEL.get(agent_id, agent_id)


def step_label(seat) -> str:
    if seat.produces in KIND_LABEL:
        return KIND_LABEL[seat.produces]
    return CAP_LABEL.get(seat.capability, seat.capability)


def plan_card(decision, team_obj=None) -> str:
    """무엇으로 보았고 왜 이렇게 하기로 했는지. **먼저 보여 준다.**"""
    lines = ["", "작업을 분석했습니다.", "",
             f"  종류   {TYPE_LABEL.get(decision.task_type, decision.task_type)}",
             f"  크기   {SIZE_LABEL.get(decision.size, decision.size)}",
             f"  방식   {'팀' if decision.team else '혼자'}",
             "", "  왜 이렇게 하나:"]
    for reason in (decision.signals or [decision.why]):
        lines.append(f"    · {reason}")
    if team_obj is not None and team_obj.seats:
        lines += ["", f"  이번 작업의 팀 ({len(team_obj.members())}명)"]
        for seat in team_obj.seats:
            lines.append(f"    ✓ {who(seat.agent_id)}")
        if team_obj.passed_over:
            lines.append("  부르지 않음:")
            for agent_id, reason in team_obj.passed_over[:4]:
                short = reason.split(" — ")[0].split("(")[0].strip()
                lines.append(f"    · {who(agent_id)}: {short}")
    lines.append("")
    return "\n".join(lines)


class Progress:
    """진행 상황 한 판. **20분을 아무것도 모른 채 기다리게 하지 않는다.**

    터미널이면 같은 자리를 다시 그리고, 아니면(로그 파일 등) 한 줄씩 쌓는다.
    """

    def __init__(self, seats, out=None, tty=None) -> None:
        import sys
        self.out = out or sys.stdout
        self.tty = self.out.isatty() if tty is None else tty
        self.labels = [step_label(s) for s in seats]
        self.state = ["○"] * len(seats)
        self.note = ""
        self.drawn = 0

    def _render(self) -> list[str]:
        rows = []
        for i, (mark, label) in enumerate(zip(self.state, self.labels), 1):
            tail = "  실행 중" if mark == "●" else ""
            rows.append(f"  [{i}/{len(self.labels)}] "
                        f"{_pad(label, 20)} {mark}{tail}")
        if self.note:
            rows.append(f"      {self.note}")
        return rows

    def _paint(self) -> None:
        rows = self._render()
        if self.tty and self.drawn:
            self.out.write(f"\033[{self.drawn}A")
        for row in rows:
            self.out.write(_pad(row, 60) + "\n")
        self.out.flush()
        self.drawn = len(rows) if self.tty else 0

    def start(self, index: int, again: int = 1) -> None:
        for i in range(len(self.state)):
            if self.state[i] == "●":
                self.state[i] = "○"
        self.state[index] = "●"
        self.note = f"다시 {again}번째" if again > 1 else ""
        self._paint()

    def done(self, index: int, ok: bool) -> None:
        self.state[index] = "✓" if ok else "✗"
        self.note = ""
        self._paint()

    def rework(self, to_index: int, by, reason: str) -> None:
        """되감기는 **줄여서 보여 준다.** 협업이 보이는 자리다."""
        for i in range(to_index, len(self.state)):
            self.state[i] = "○"
        self.note = ""
        self._paint()
        head = reason.split("]", 1)[-1].strip()
        self.out.write(f"\n  {who(getattr(by, 'agent_id', ''))} → "
                       f"{self.labels[to_index]} 재작업 요청\n"
                       f"    {head[:100]}\n\n")
        self.out.flush()
        self.drawn = 0


def result_card(*, ok: str, goal: str, members, changed, tests, findings,
                rework, seconds, cost, extra="", why="") -> str:
    mark = {"complete": "✓ 완료", "coverage_gap": "△ 미완 — 빠진 요구사항이 있습니다",
            "incomplete": "△ 미완 — 나오지 않은 산출물이 있습니다",
            "blocked": "✗ 멈춤", "needs_human": "⚠ 사람 승인이 필요합니다",
            "rework_exhausted": "△ 미완 — 증거가 모자랍니다",
            "no_test_command": "△ 시험 명령을 알아내지 못했습니다"}.get(ok, ok)
    lines = ["", mark, "", "작업:", f"  {goal[:70]}", ""]
    if why:
        #: **왜 못 갔는지 말한다.** 「멈춤」만 띄우면 사용자는 무엇을 할지 모른다.
        lines += ["멈춘 이유:"] + [f"  {line}" for line in why.splitlines()[:4]]
        lines.append("")
    if members:
        lines.append("함께한 사람:")
        for agent_id in members:
            lines.append(f"  {who(agent_id)}")
        lines.append("")
    lines.append("결과:")
    lines.append(f"  파일 {len(changed)}개 변경")
    if tests:
        lines.append(f"  {tests}")
    if findings:
        lines.append(f"  리뷰 지적 {findings}건")
    if rework:
        lines.append(f"  자동 재작업 {rework}회")
    if extra:
        lines.append(f"  {extra}")
    lines += ["", f"걸린 시간 {int(seconds // 60)}분 {int(seconds % 60)}초"
              + (f" · 비용 ${cost:.2f}" if cost else ""), ""]
    if changed:
        lines += ["바뀐 파일:"] + [f"  {c}" for c in changed[:12]]
        if len(changed) > 12:
            lines.append(f"  … {len(changed) - 12}개 더")
        lines += ["", "확인: git diff"]
    lines.append("자세히: supervisor report")
    return "\n".join(lines)


def approval_block(agent_id: str, needs) -> str:
    return "\n".join([
        "", "⚠ 사람 승인이 필요합니다", "",
        f"  {who(agent_id)} 이(가) 다음 권한을 요구합니다:", ]
        + [f"    - {n}" for n in needs]
        + ["", "  Closed Beta 범위에서는 운영 배포·비밀값 접근·되돌리기 어려운",
           "  작업을 제외했습니다. 그래서 이 실행은 여기서 멈춥니다.", ""])
