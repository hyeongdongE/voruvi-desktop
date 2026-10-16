"""상태 라벨을 **사람에게 보여줄 때** 재평가 결과를 함께 말한다.

## 왜 표시 층이 따로 있나

상태 라벨은 전이 시점의 사실이다. 그 뒤 명세가 개정되면 라벨은 그대로인데
그 상태의 진입 조건은 더 이상 만족되지 않을 수 있다 - Project 3 의
`RELEASE_READY` 가 그랬다. 다음 게이트가 출시를 막긴 했지만, 화면에는
`RELEASE_READY` 만 보여서 **읽는 사람이 오독할 수 있었다.**

판정은 `gates.revalidate()` 가 한다. 여기서 규칙을 다시 적지 않는다 - 적으면
화면과 게이트가 언젠가 다른 말을 한다. 라벨도 바꾸지 않는다: 지금 상태가
무엇인지는 여전히 `projects.state` 만이 말한다.

라벨을 찍는 자리가 네 곳(`lifecycle.show`, `run_report.report`,
`cli project list`, `cli status`)이라서 문구를 여기 한 곳에 둔다. 각자 적으면
같은 사실이 화면마다 다른 말로 나온다.

## 만족하면 조용하다

경고는 드물어야 읽힌다. 재평가가 통과하면 목록·보고서는 예전과 **한 글자도
다르지 않다**(`annotate`). 자세히 보는 화면(`show`)만 통과 사실까지 말한다.

## 경고와 안내가 모순되지 않는다

라벨이 낡았는데 `state.NEXT_ACTION` 을 그대로 내면 "조건을 만족하지 않는다"
바로 아래에 "출시" 가 붙는다. 그래서 낡았을 때는 **무엇을 해야 라벨이 다시
참이 되는지**를 대신 보여준다. 그 복구 문구는 새로 짓지 않고 판정이 이미
돌려준 이유(`company/freshness.py` 의 REMEDY)에서 가져온다 - 두 곳에서 다른
말을 하면 언젠가 어긋난다.

`state.NEXT_ACTION` 표 자체는 건드리지 않는다. 상태에서 다음에 할 일이
무엇인지는 그대로이고, 여기서는 **지금 그것을 보여줄 때인가**만 정한다.
"""

from __future__ import annotations

from . import freshness, state

#: 라벨 옆에 붙는 짧은 표시. 목록에서 눈에 걸리라고 있다.
MARK = "낡음"

#: 왜 낡았는지 알 수 없을 때의 복구 안내. freshness 말고 다른 이유로 막힌
#: 경우다 (요구 Artifact 가 사라졌다든가).
GENERIC_REMEDY = "위에 적힌 조건을 다시 만족시켜야 한다"


def stale_note(check, current: str) -> str:
    """라벨이 지금 사실이 아니면 그 이유 한 줄. 사실이면 빈 문자열.

    한 줄이다. 여러 줄이면 목록이 무너진다.
    """
    if check is None or check.ok:
        return ""
    return (f"라벨은 {current} 이지만 지금은 그 조건을 만족하지 않는다: "
            + " / ".join(check.reasons))


def note(check, current: str) -> str:
    """통과했을 때까지 말하는 판. 프로젝트 한 건을 자세히 보는 화면용."""
    if check is None or check.ok:
        return f"지금 다시 봐도 {current}: 진입 조건을 아직 만족한다"
    return stale_note(check, current)


def annotate(line: str, check, current: str) -> str:
    """라벨을 찍은 줄에 재평가 결과를 붙인다. 만족하면 그 줄 그대로다."""
    warning = stale_note(check, current)
    if not warning:
        return line
    return f"{line} ({MARK}) {warning}"


def next_action(check, current: str) -> str:
    """지금 무엇을 할 차례인가.

    라벨이 아직 사실이면 `state.NEXT_ACTION` 그대로다. 사실이 아니면 그
    안내는 경고와 모순되므로 내지 않고, 라벨을 되살리는 방법을 보여준다.
    """
    if check is None or check.ok:
        return state.NEXT_ACTION.get(current, "(없음)")
    return f"{current} 라벨을 되살리려면: {_remedy(check)}"


def _remedy(check) -> str:
    """판정이 이미 돌려준 안내를 그대로 쓴다. 새로 짓지 않는다."""
    for reason in check.reasons:
        if freshness.REMEDY in reason:
            return freshness.REMEDY
    return GENERIC_REMEDY
