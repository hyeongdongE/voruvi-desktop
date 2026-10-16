"""Baseline 비교 — **팀이 필요한가를 숫자로 묻는다.**

## 왜 이걸 재나

Agent 를 15개로 늘렸다. 늘린 쪽이 나은지 묻지 않으면 늘린 것 자체가 근거가
된다. 그건 근거가 아니다. 그래서 **같은 과제, 같은 채점**으로 둘을 돌린다 —

    solo        넓은 권한을 가진 일반 Agent 하나가 모든 과제를 한다
    specialist  그 자리를 맡기로 한 Agent 가 자기 과제를 한다

채점은 `registry/probes.py` 의 기계적 판정 그대로다. 프롬프트도 같다.
**다른 것은 누가 하느냐와 어떤 지시·권한을 갖느냐뿐이다.**

## 이 비교가 말하지 않는 것

이건 「팀이 낫다」의 증명이 아니라 **한 축의 측정**이다. 과제 하나짜리
작업에서는 solo 가 이길 수도 있다. 우리가 팀을 두는 진짜 이유는 한 과제의
점수가 아니라 **생산과 검토의 분리**인데, 그건 이 비교로는 재지 못한다
(검토자가 자기 것을 통과시키는지는 `shape_problems` 가 적재 시점에 막는다).
그러니 이 숫자를 팀의 정당화로 쓰지 않는다. **늘린 자리마다 자기 과제를
해내는지**를 보는 데 쓴다.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

SOLO_ID = "solo-generalist"

#: 넓은 권한. **specialist 보다 좁게 주지 않는다** — 그러면 비교가 기울어진다.
SOLO_PERMISSIONS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash"]

#: Agent 를 부르지도 못했음을 뜻하는 말.
NOT_RUN = ("돌지 않았다",)


def _not_run(why: str) -> bool:
    return any(token in why for token in NOT_RUN)


SOLO_INSTRUCTIONS = (
    "너는 소프트웨어 작업을 두루 맡는 개발자다. 설계·구현·시험·검토·문서·"
    "배포 준비를 모두 할 수 있다. 주어진 과제를 요구한 형식 그대로 해내라. "
    "형식이 지정되면 그 형식을 정확히 지켜라."
)


def solo_agent():
    """비교용 일반 Agent. **Registry 에 등록하지 않는다.**

    등록하면 분리 규칙(검토와 수정 겸업 금지)에 걸려 적재되지 않는다 — 그게
    맞는 동작이다. 여기서는 «울타리 없는 쪽» 을 일부러 만들어 보는 것이므로
    메모리에만 둔다.
    """
    from registry.models import AgentManifest

    return AgentManifest.from_dict({
        "agent_id": SOLO_ID,
        "name": "일반 개발자 (비교 기준)",
        "description": "한 명이 모든 과제를 맡는 비교 기준",
        "version": "1.0.0",
        "capabilities": ["code.read"],
        "permissions": SOLO_PERMISSIONS,
        "instructions": SOLO_INSTRUCTIONS,
        "selftest": {"prompt": "x", "expect": "x"},
    })


def run(store=None, adapter=None, only: list[str] | None = None) -> dict:
    from registry.probes import PACK_PROBES, probe_for
    from registry.store import Store
    from registry.verify import _changed, make_fixture_repo
    from supervisor.adapters.claude_code import ClaudeCodeAdapter

    store = store or Store()
    adapter = adapter or ClaudeCodeAdapter()
    solo = solo_agent()
    rows = []

    def attempt(agent, probe) -> tuple[bool, str]:
        #: **매 판 표면을 흔든다** — 정답을 외워 통과하는 길을 막는다.
        files, prompt = probe.draw()
        repo = make_fixture_repo(extra=files)
        try:
            outcome = adapter.run(agent=agent, repo=repo, prompt=prompt,
                                  timeout=300)
            if not outcome.ok:
                return False, f"돌지 않았다: {outcome.error}"
            return probe.judge(outcome.text or "", repo, _changed(repo))
        except Exception as exc:
            return False, f"채점 중 오류: {type(exc).__name__}: {exc}"
        finally:
            shutil.rmtree(repo, ignore_errors=True)

    for agent in store.all():
        if agent.agent_id == "overreaching-reviewer":
            continue
        if only and agent.agent_id not in only:
            continue
        jobs = [("", probe_for(agent))]
        jobs += [(pack, PACK_PROBES[pack]) for pack in sorted(PACK_PROBES)
                 if agent.covers(pack)]
        for pack, probe in jobs:
            if probe is None:
                continue
            spec_ok, spec_why = attempt(agent, probe)
            solo_ok, solo_why = attempt(solo, probe)
            ran = not (_not_run(spec_why) or _not_run(solo_why))
            rows.append({
                "capability": pack or probe.capability,
                "what": probe.what,
                "specialist": agent.agent_id,
                "specialist_passed": spec_ok, "specialist_why": spec_why,
                "solo_passed": solo_ok, "solo_why": solo_why,
                "ran": ran,
                "verdict": _verdict(spec_ok, solo_ok, ran),
            })
    return {"version": 1, "rows": rows, "summary": summarise(rows)}


#: **돌리지 못한 것.** 못 한 것과 섞으면 «둘 다 0%» 가 결론처럼 보인다.
NOT_MEASURED = "NOT_MEASURED"


def _verdict(spec: bool, solo: bool, ran: bool = True) -> str:
    """돌리지 못했으면 **비교하지 않는다.**

    실측에서 사용량 한도로 20쌍이 전부 실행되지 않았는데, 결과 파일에는
    `NEITHER: 20`, `pass_rate: 0.0` 이 적혔다. 그 파일만 보면 전문가도 일반
    Agent 도 아무것도 못 하는 것으로 읽힌다. 비교가 아니라 빈칸이다.
    """
    if not ran:
        return NOT_MEASURED
    if spec and not solo:
        return "SPECIALIST_ONLY"
    if solo and not spec:
        return "SOLO_ONLY"
    if spec and solo:
        return "BOTH"
    return "NEITHER"


def summarise(rows: list[dict]) -> dict:
    out = {"SPECIALIST_ONLY": 0, "SOLO_ONLY": 0, "BOTH": 0, "NEITHER": 0,
           NOT_MEASURED: 0}
    for row in rows:
        out[row["verdict"]] += 1
    #: **비율은 실제로 돌린 쌍에서만 낸다.** 못 돌린 것을 분모에 넣으면
    #: 실행 실패가 «성능이 나쁘다» 로 둔갑한다.
    measured = [r for r in rows if r["verdict"] != NOT_MEASURED]
    out["compared"] = len(measured)
    out["specialist_pass_rate"] = (
        round(sum(r["specialist_passed"] for r in measured) / len(measured), 3)
        if measured else None)
    out["solo_pass_rate"] = (
        round(sum(r["solo_passed"] for r in measured) / len(measured), 3)
        if measured else None)
    return out


def write(data: dict) -> Path:
    path = Path("evaluation/baseline-comparison.json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    data = run()
    if data["summary"][NOT_MEASURED]:
        print(f"!! {data['summary'][NOT_MEASURED]}쌍은 **돌리지 못했다** — "
              f"비교가 아니라 빈칸이다. 다시 재야 한다.")
    for row in data["rows"]:
        print(f"  {row['verdict']:16s} {row['capability']:28s} "
              f"specialist={'✓' if row['specialist_passed'] else '✗'} "
              f"solo={'✓' if row['solo_passed'] else '✗'}")
        if not row["solo_passed"]:
            print(f"      solo: {row['solo_why'][:130]}")
        if not row["specialist_passed"]:
            print(f"      spec: {row['specialist_why'][:130]}")
    print(data["summary"])
    print(write(data))
