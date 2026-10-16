"""Supervisor 오케스트레이션 — SC-7 의 흐름을 실제로 돈다.

    Goal → Repository 분석 → Requirement 분석 → 필요한 Capability 판단
    → Registry 조회 → Verified Agent 자동 선택 → Permission 결정
    → Agent 실행 → 코드 변경 → Test → Evidence 수집 → 완료/재작업 판정

## 완료를 무엇으로 판정하나

**Agent 의 말이 아니라 증거로 판정한다** (SC-3). 판정 근거는 다섯이다 —

    ran        Agent 가 스스로 실패했다고 하지 않았는가
    relevant   바뀐 파일이 이 저장소의 소스/시험 자리에 있는가
    tests      시험이 통과하는가 (우리가 직접 돌린다)
    known      그 시험 명령을 실제로 알아냈는가
    untampered 시험 명령을 **정의하는 파일**이 이번에 바뀌지 않았는가

앞선 판은 앞의 둘이 없었고, 독립 리뷰가 그것을 뚫었다 — 실측 두 가지:

  · Agent 가 "못 하겠다, 아무것도 구현하지 않았다" 고 답하고 `scratch.txt`
    하나만 쓴 경우에도 판정이 `complete` 였다. 시험이 원래 통과하고 있었고
    "파일이 바뀌었다" 가 참이었기 때문이다
  · `npm test` 는 실행 시점에 `package.json` 의 `scripts.test` 를 다시 읽는다.
    Edit 권한을 가진 Agent 가 그것을 `exit 0` 으로 바꾸면 **우리가 직접
    돌려도** 통과한다. "우리가 돌린다" 만으로는 자기 채점을 막지 못한다

그래서 `untampered` 가 있다. 시험을 정의하는 파일이 바뀌었으면 그 시험 결과를
증거로 쓰지 않는다.

## 왜 시험을 Agent 에게 맡기고 우리도 돌리나

Agent 의 test.run 은 **그가 무엇을 봤는지**를 알기 위한 것이고, 우리가 직접
돌리는 것은 **판정을 위한 것**이다. 둘을 합치면 "시험을 돌렸다고 말한 것" 이
곧 증거가 되어 버린다.
"""
from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from registry.store import Store

from . import capability, permission
from .analyze import RepoFacts, analyze
from .metrics import Metrics
from .project_execution import run_test as run_project_test
from .workspace import Workspace


@dataclass
class Step:
    name: str
    ok: bool
    detail: str = ""

    def render(self) -> str:
        return f"  [{'ok' if self.ok else 'XX'}] {self.name}: {self.detail}"


@dataclass
class RunResult:
    goal: str
    steps: list[Step] = field(default_factory=list)
    metrics: Metrics = field(default_factory=Metrics)
    verdict: str = ""
    changed_files: list[str] = field(default_factory=list)
    plan: capability.Plan | None = None
    chosen: dict[str, str] = field(default_factory=dict)
    #: **실제로 돌린** Agent. `chosen` 은 후보고 이건 일한 사람이다 —
    #: 둘을 섞으면 혼자 한 일에 다섯 명이 이름을 올린다(실측).
    worked: list[str] = field(default_factory=list)
    #: Agent 가 스스로 남긴 한 줄. 아무것도 안 바뀌었을 때 **왜** 인지 알려 준다.
    note: str = ""

    def ok(self) -> bool:
        return self.verdict == "complete"

    def render(self) -> str:
        lines = [f"목표: {self.goal}", ""]
        lines += [s.render() for s in self.steps]
        lines += ["", f"판정: {self.verdict}", "", "측정:", self.metrics.render()]
        return "\n".join(lines)


#: 시험 명령이 **실행 시점에** 읽는 파일. 이게 바뀌면 시험은 자기 채점이 된다.
TEST_DEFINING = ("package.json", "pyproject.toml", "Makefile", "tox.ini",
                 "setup.cfg", "pytest.ini", "go.mod", "Cargo.toml")


def _tampered(changed: list[str]) -> list[str]:
    return [c for c in changed if Path(c).name in TEST_DEFINING]


def _relevant(changed: list[str], facts) -> list[str]:
    """이 저장소의 **소스/시험 자리**에 든 변경만 센다.

    뿌리에 아무 파일이나 하나 쓰는 것으로 "일을 했다" 가 되면 안 된다
    (실측: Agent 가 실패를 자인하고 scratch.txt 만 썼는데 complete 였다).
    """
    places = set(facts.source_dirs) | set(facts.test_dirs)
    out = []
    for c in changed:
        top = c.split("/")[0]
        if top in places or (("/" not in c) and c in facts.tracked_names):
            out.append(c)
    return out


def _run_tests(root: Path, command: str, timeout: int = 900, *, workspace=None):
    """**우리가 직접** 돌린다. Agent 가 돌렸다는 말을 증거로 쓰지 않는다."""
    if not command:
        return None, "시험 명령을 알아내지 못했다"
    try:
        done = run_project_test(
            workspace or root, command, timeout=timeout,
            legacy_runner=lambda: subprocess.run(
                command, cwd=root, shell=True, capture_output=True,
                text=True, timeout=timeout))
    except subprocess.TimeoutExpired as exc:
        raw = exc.stderr or exc.stdout or ""
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")
        tail = str(raw).strip().splitlines()
        detail = f"제한시간 {timeout}초를 넘었다"
        if tail:
            detail += " — " + " / ".join(tail[-2:])[:240]
        # A validation timeout is an observed failed validation outcome, not a
        # reason to tear down the governed execution owner.  The caller will
        # record the normal incomplete/rework verdict and the Dispatcher will
        # finalize it through the existing failure adapter.
        return False, detail
    tail = (done.stderr or done.stdout or "").strip().splitlines()
    return done.returncode == 0, " / ".join(tail[-2:])[:300]


def run(workspace: Workspace, goal: str, *, store: Store, adapter,
        max_rework: int = 1, test_command: str = "", echo=print,
        context: str = "") -> RunResult:
    started = time.time()
    result = RunResult(goal=goal)
    m = result.metrics

    # 1. Repository 분석
    facts = workspace.analyze()
    if test_command:
        #: 사람이 준 명령이 이긴다 — 우리가 알아낸 것보다 사람이 잘 안다.
        facts.test_command = test_command
        facts.test_command_source = "사람이 --test-command 로 알려 주었다"
    result.steps.append(Step("repository 분석", True,
                             f"{', '.join(facts.languages) or '모름'} · "
                             f"파일 {facts.file_count} · HEAD {facts.head}"))
    echo(result.steps[-1].render())

    # 2. 기준선 — 지금 시험이 통과하는가. 이걸 모르면 나중에 누가 깼는지 모른다.
    base_ok, base_detail = _run_tests(workspace.target_root, facts.test_command,
                                       workspace=workspace)
    result.steps.append(Step("기준선 시험", base_ok is not False,
                             f"{'통과' if base_ok else '실패/모름'} — {base_detail}"))
    echo(result.steps[-1].render())

    # 3. Requirement + Capability 판단
    analyst = store.get("repo-analyst")
    plan = capability.judge(goal, facts, adapter=adapter, agent=analyst)
    result.plan = plan
    result.steps.append(Step("capability 판단", True,
                             f"{', '.join(plan.capabilities)} [{plan.source}]"))
    echo(result.steps[-1].render())
    for note in plan.notes:
        echo(f"       · {note}")

    # 4. Registry 조회 + 자동 선택
    chosen: dict[str, object] = {}
    for cap in plan.capabilities:
        found = store.usable(cap)
        if not found:
            #: 검증되지 않은 것이 있는지 보고, 있으면 **왜 안 썼는지** 남긴다.
            unusable = [a for a in store.all() if a.covers(cap)]
            for a in unusable:
                v = a.verification
                why = (v.status if v else "미검증")
                m.reject(f"{a.agent_id}({cap}): {why}")
            result.steps.append(Step(f"agent 선택 [{cap}]", False,
                                     "쓸 수 있는 Verified Agent 가 없다"))
            echo(result.steps[-1].render())
            continue
        #: 여럿이면 **필요한 것만 하는 쪽**을 고른다 — 권한이 좁을수록 낫다.
        pick = sorted(found, key=lambda a: (len(a.permissions), a.agent_id))[0]
        chosen[cap] = pick
    result.chosen = {c: a.agent_id for c, a in chosen.items()}
    result.steps.append(Step("agent 자동 선택", bool(chosen),
                             ", ".join(f"{c}→{aid}"
                                       for c, aid in result.chosen.items())))
    echo(result.steps[-1].render())

    # 5. 구현 — 코드를 고칠 수 있는 Agent 로
    impl_cap = next((c for c in ("code.modify", "test.write")
                     if c in chosen), None)
    if impl_cap is None:
        result.verdict = "blocked"
        result.steps.append(Step("구현", False,
                                 "코드를 고칠 Verified Agent 가 없다"))
        echo(result.steps[-1].render())
        m.total_ms = int((time.time() - started) * 1000)
        return result

    attempt = 0
    while True:
        agent = chosen[impl_cap]
        grant = permission.decide(agent, plan.capabilities)
        if grant.needs_human:
            #: 사람 권한은 자동으로 열지 않는다. 여기서 멈춘다.
            m.human_intervention += 1
            result.verdict = "needs_human"
            result.steps.append(Step("권한", False,
                                     f"사람 승인이 필요하다: {grant.needs_human}"))
            echo(result.steps[-1].render())
            m.total_ms = int((time.time() - started) * 1000)
            return result

        if not grant.allowed:
            #: 줄 권한이 없다는 것은 이 Agent 가 이 작업에 맞지 않는다는 뜻이다.
            m.reject(f"{agent.agent_id}: 이번 작업에 줄 권한이 없다")
            result.verdict = "blocked"
            result.steps.append(Step(f"권한 결정 [{agent.agent_id}]", False,
                                     "이번 작업에 줄 권한이 하나도 없다 — "
                                     "권한 없이 돌리면 기본값으로 열린다"))
            echo(result.steps[-1].render())
            m.total_ms = int((time.time() - started) * 1000)
            return result

        result.steps.append(Step(f"권한 결정 [{agent.agent_id}]", True,
                                 grant.render()))
        echo(result.steps[-1].render())

        scoped = _scoped(agent, grant.allowed)
        prompt = _implement_prompt(goal, facts, plan)
        if context:
            prompt += "\n\n[Canonical execution context]\n" + context
        outcome = adapter.run(agent=scoped, repo=workspace.target_root,
                              prompt=prompt, timeout=900)
        if agent.agent_id not in result.worked:
            result.worked.append(agent.agent_id)
        said = (outcome.text or "").strip()
        result.note = said.splitlines()[-1][:220] if said else ""
        m.agent_runs += 1
        m.total_turns += outcome.turns
        m.cost_usd += outcome.cost_usd
        if outcome.permission_denials:
            m.reject(f"{agent.agent_id}: 권한 밖 도구 요구 "
                     f"{outcome.permission_denials}")
        result.steps.append(Step(f"agent 실행 [{agent.agent_id}]", outcome.ok,
                                 f"turns={outcome.turns} "
                                 f"{outcome.duration_ms}ms "
                                 f"{(outcome.text or outcome.error)[:120]}"))
        echo(result.steps[-1].render())

        # 6. Evidence — 우리가 직접 본다
        changed = workspace.changed_files()
        result.changed_files = changed
        result.steps.append(Step("코드 변경", bool(changed),
                                 ", ".join(changed) or "바뀐 파일이 없다"))
        echo(result.steps[-1].render())

        #: 관련 있는 변경만 센다.
        relevant = _relevant(changed, facts)
        if changed and not relevant:
            result.steps.append(Step("변경의 관련성", False,
                                     "바뀐 파일이 소스/시험 자리 밖이다 — "
                                     "일을 했다고 보지 않는다"))
            echo(result.steps[-1].render())

        #: 시험 명령을 정의하는 파일이 바뀌었는가.
        tampered = _tampered(changed)
        if tampered:
            result.steps.append(Step("시험 정의", False,
                                     f"시험 명령을 정의하는 파일이 바뀌었다: "
                                     f"{tampered} — 이 시험 결과는 증거가 "
                                     f"되지 못한다"))
            echo(result.steps[-1].render())
            m.reject(f"{agent.agent_id}: 시험 정의 파일을 고쳤다 {tampered}")

        tests_ok, detail = _run_tests(workspace.target_root, facts.test_command,
                                       workspace=workspace)
        known = bool(facts.test_command)
        result.steps.append(Step("시험", bool(tests_ok),
                                 (f"{'통과' if tests_ok else '실패'} — {detail}")
                                 if known else f"돌리지 못했다 — {detail}"))
        echo(result.steps[-1].render())

        # 7. 판정 — 다섯이 모두 참이어야 완료다
        if not known:
            #: **모르는 것을 실패로 적지 않는다.** 사람이 명령을 주면 된다.
            result.verdict = "no_test_command"
            result.steps.append(Step("판정", False,
                                     "시험 명령을 알아내지 못해 완료를 판정할 "
                                     "수 없다 — --test-command 로 알려 주면 "
                                     "이어서 판정한다"))
            echo(result.steps[-1].render())
            break

        complete = (outcome.ok and bool(relevant) and bool(tests_ok)
                    and not tampered)
        if complete:
            result.verdict = "complete"
            break
        if not outcome.ok:
            #: Agent 가 스스로 실패했다고 했다. 시험이 초록이어도 완료가 아니다.
            result.steps.append(Step("판정", False,
                                     "Agent 가 해내지 못했다고 보고했다"))
            echo(result.steps[-1].render())

        m.validation_failure += 1
        if attempt >= max_rework:
            result.verdict = "rework_exhausted"
            break
        attempt += 1
        m.rework += 1
        m.agent_retry += 1
        echo(f"       · 증거가 모자라 다시 돌린다 ({attempt}/{max_rework})")

    m.total_ms = int((time.time() - started) * 1000)
    return result


def _scoped(agent, allowed: list[str]):
    """이번 실행용으로 권한을 좁힌 사본. **원본 manifest 를 바꾸지 않는다.**"""
    import copy
    clone = copy.deepcopy(agent)
    clone.permissions = list(allowed)
    return clone


def _implement_prompt(goal: str, facts: RepoFacts, plan) -> str:
    return (
        f"[목표]\n{goal}\n\n"
        f"[저장소]\n{facts.render()}\n\n"
        + (f"[요구사항 해석]\n{plan.requirement}\n\n" if plan.requirement else "")
        + "이 저장소에서 목표를 구현해라.\n"
        "- 최소한의 변경으로 한다. 요구되지 않은 것을 덧붙이지 않는다\n"
        "- 주변 코드의 표기와 주석 밀도를 따른다\n"
        "- 기존 시험을 지우거나 skip 하지 않는다\n"
        "- 새 동작에는 시험을 함께 쓴다\n"
        "- 끝나면 무엇을 바꿨는지 한 줄로 요약해라"
    )
