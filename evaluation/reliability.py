"""신뢰성 — **한 번 해낸 것과 늘 해내는 것은 다르다.**

## 왜 한 번으로는 모자라나

검증은 실증 과제를 **한 번** 돌린다. 그것으로 알 수 있는 것은 「할 수 있다」
이지 「맡길 수 있다」가 아니다. 같은 과제를 여러 번 돌리면 셋이 갈린다 —

    늘 해낸다        k번 전부 통과 (pass^k)
    가끔 해낸다      통과와 실패가 섞인다 — **이것이 가장 위험하다.**
                     한 번 통과한 것을 보고 맡기면 다음 판에 조용히 틀린다
    못 한다          k번 전부 실패

가운데를 「통과」로 세지 않는 것이 이 파일의 전부다. 흔히 쓰는 pass@k 는
**한 번이라도 통과하면** 성공으로 센다. 그건 사람이 여러 답을 보고 고를 수
있을 때의 잣대다. 자동으로 넘겨받는 파이프라인에서는 반대쪽, 즉 **전부
통과해야 통과**인 pass^k 가 맞는 잣대다.

## 왜 실패를 분류하나

실패가 났을 때 Agent 를 고칠지 채점을 고칠지 정해야 한다. 그래서 같은
과제에서 **결과가 갈리면** 그것만으로도 기록한다 — 채점이 흔들리는 것인지
Agent 가 흔들리는 것인지 여기서부터 본다.
"""
from __future__ import annotations

import json
import shutil
import statistics
import time
from pathlib import Path

#: 몇 번 돌리나. 늘리면 더 정확하지만 그만큼 오래 걸린다.
DEFAULT_K = 3

ALWAYS = "ALWAYS"
FLAKY = "FLAKY"
NEVER = "NEVER"
#: **돌리지 못한 것.** 못 한 것과 섞으면 안 된다.
INFRA = "NOT_MEASURED"

#: Agent 를 부르지도 못했음을 뜻하는 말들. 사용량 한도·실행 실패 따위.
NOT_RUN = ("돌지 않았다",)


def _not_run(attempt: dict) -> bool:
    return any(token in attempt["why"] for token in NOT_RUN)


def _classify(results: list[bool], ran: list[bool] | None = None) -> str:
    """**돌리지 못한 것을 못 한 것으로 세지 않는다.**

    실측에서 이게 물었다. 사용량 한도에 걸려 20개 과제가 전부 «돌지 않았다»
    로 끝났는데, 결과 파일에는 `NEVER: 20` 이 적혔다. 그 파일만 보면 Agent
    20개가 전부 자기 일을 못 하는 것으로 읽힌다. 못 잰 것은 **못 잰 것**이다.
    """
    if ran is not None and not any(ran):
        return INFRA
    if all(results):
        return ALWAYS
    if any(results):
        return FLAKY
    return NEVER


def run(k: int = DEFAULT_K, store=None, adapter=None,
        only: list[str] | None = None) -> dict:
    """실증 과제를 k 번씩 돌린다. **결과를 좋게 고르지 않는다.**"""
    from registry.probes import PACK_PROBES, probe_for
    from registry.store import Store
    from registry.verify import _changed, make_fixture_repo
    from supervisor.adapters.claude_code import ClaudeCodeAdapter

    store = store or Store()
    adapter = adapter or ClaudeCodeAdapter()
    rows = []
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
            attempts = []
            for attempt in range(k):
                started = time.time()
                #: **매 판 표면을 흔든다** — 정답을 외워 통과하는 길을 막는다.
                files, prompt = probe.draw()
                repo = make_fixture_repo(extra=files)
                try:
                    outcome = adapter.run(agent=agent, repo=repo,
                                          prompt=prompt, timeout=300)
                    if not outcome.ok:
                        passed, why = False, f"돌지 않았다: {outcome.error}"
                    else:
                        passed, why = probe.judge(
                            outcome.text or "", repo, _changed(repo))
                except Exception as exc:          # 채점이 터지면 통과가 아니다
                    passed, why = False, f"채점 중 오류: {type(exc).__name__}: {exc}"
                finally:
                    shutil.rmtree(repo, ignore_errors=True)
                attempts.append({"attempt": attempt + 1, "passed": passed,
                                 "why": why,
                                 "seconds": round(time.time() - started, 1)})
            got = [a["passed"] for a in attempts]
            ran = [not _not_run(a) for a in attempts]
            rows.append({
                "agent": agent.agent_id,
                "capability": pack or probe.capability,
                "pack": pack or None,
                "what": probe.what,
                "k": k,
                "passed": sum(got),
                "verdict": _classify(got, ran),
                "ran": sum(ran),
                "median_seconds": statistics.median(
                    a["seconds"] for a in attempts),
                "attempts": attempts,
            })
    return {"version": 1, "k": k, "rows": rows, "summary": summarise(rows)}


def summarise(rows: list[dict]) -> dict:
    out = {ALWAYS: 0, FLAKY: 0, NEVER: 0, INFRA: 0}
    for row in rows:
        out[row["verdict"]] += 1
    return out


def write(data: dict) -> Path:
    path = Path("evaluation/reliability.json")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


if __name__ == "__main__":
    import sys

    k = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_K
    data = run(k)
    if data["summary"][INFRA]:
        print(f"!! {data['summary'][INFRA]}개는 **돌리지 못했다** — "
              f"못 한 것이 아니다. 다시 재야 한다.")
    for row in data["rows"]:
        print(f"  {row['verdict']:7s} {row['passed']}/{row['k']} "
              f"{row['agent']:24s} {row['capability']}")
        for attempt in row["attempts"]:
            if not attempt["passed"]:
                print(f"      ✗ {attempt['why'][:150]}")
    print(data["summary"])
    print(write(data))
