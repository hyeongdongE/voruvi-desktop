"""대화형 — **`supervisor` 만 치면 열린다.**

## 왜 필요한가

한 줄 실행(`supervisor "목표"`)만 있으면 두 번째 요청이 늘 처음부터다. 사람은
「방금 만든 화면에 …도 넣어줘」처럼 말한다. 그 말이 통하려면 **직전에 무엇을
했는지**를 들고 있어야 한다.

## 무엇을 이어 주나

앞 작업의 목표와 결과(바뀐 파일, 만들어진 산출물의 종류)만 넘긴다. Agent 들의
속내(프롬프트·중간 추론)는 넘기지 않는다 — 사용자가 볼 것도, 다음 Agent 가
휘둘릴 것도 아니다.
"""
from __future__ import annotations

HELP = """
  무엇을 만들거나 고칠지 그냥 적으시면 됩니다.

    > 로그인 기능 추가해줘
    > 방금 만든 화면에 취소 사유도 입력받게 해줘

  그 밖에 쓸 수 있는 말:
    agents    쓸 수 있는 Agent 를 봅니다
    report    지금까지의 실행을 봅니다
    exit      끝냅니다
"""


def _context(result) -> str:
    """다음 요청이 알아야 할 만큼만. **길게 넘기지 않는다.**"""
    if result is None:
        return ""
    goal = getattr(result, "goal", "")
    changed = list(getattr(result, "changed_files", []) or [])
    handoff = getattr(result, "handoff", None)
    made = ""
    if handoff is not None:
        kinds = []
        for art in handoff.all():
            if art.kind not in kinds:
                kinds.append(art.kind)
        made = ", ".join(kinds)
    lines = [f"직전 요청: {goal}"]
    if changed:
        lines.append(f"그때 바뀐 파일: {', '.join(changed[:12])}")
    if made:
        lines.append(f"그때 만든 것: {made}")
    return "\n".join(lines)


def start(args) -> int:
    from .cli import _ready, cmd_agents, cmd_go, cmd_report
    from .workspace import WorkspaceError, open_workspace

    client = _ready(args)
    if client is None:
        return 2
    try:
        ws = open_workspace(args.repo)
    except WorkspaceError as exc:
        print(f"오류: {exc}")
        return 2
    usable = [a for a in client.usable()]
    print("")
    print("AI Supervisor")
    print(f"Project: {ws.target_root.name}")
    print(f"검증된 Agent {len(usable)}명이 대기 중입니다.")
    print("")
    print("무엇을 만들거나 수정할까요?  (도움말: help · 끝내기: exit)")

    context = ""
    while True:
        try:
            line = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0
        if not line:
            continue
        low = line.lower()
        if low in ("exit", "quit", ":q", "나가기", "종료"):
            return 0
        if low in ("help", "?", "/help", "도움말"):
            print(HELP)
            continue
        if low in ("agents", "/agents"):
            cmd_agents(args)
            continue
        if low in ("report", "/report"):
            args.json = False
            args.out = None
            cmd_report(args)
            continue

        args.goal = line
        args.context = context
        args.last_result = None
        try:
            cmd_go(args)
        except KeyboardInterrupt:
            print("\n  멈췄습니다.")
            continue
        context = _context(getattr(args, "last_result", None))
