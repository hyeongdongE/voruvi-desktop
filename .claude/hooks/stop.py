"""Stop hook — 미완료 작업이 조용히 끝나는 것을 막는다.

Claude 가 "완료했다"고 말하며 턴을 끝내려 할 때, 하네스의 실제 상태를 확인한다.
모델의 자기 보고가 아니라 SQLite 의 상태와 검증 근거가 기준이다.

무한 루프 방지: `stop_hook_active` 가 true 면 (이미 이 훅 때문에 계속 돌고 있다는
뜻) 통과시킨다. BLOCKED 만 남았다면 사람 개입이 필요한 상황이므로 막지 않는다 —
에이전트가 혼자 풀 수 없는 것을 붙잡아 둘 이유가 없다.

exit 2 = 종료 차단, stderr 가 Claude 에게 전달된다 (2.1.233 에서 Stop 은 차단 가능
이벤트로 확인됨). 검증이 깨져도 세션을 잠그지는 않는다 — 여기는 fail-open 이다.
guard 와 달리 이 훅은 위험을 막는 것이 아니라 마무리를 챙기는 것이기 때문이다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, ValueError):
        return 0

    if payload.get("stop_hook_active"):
        return 0

    try:
        from harness import db, states, tasks, validate

        conn = db.connect(ROOT)
        goal = db.active_goal(conn)
        if goal is None:
            return 0

        pending = [
            t
            for t in tasks.goal_tasks(conn, goal["id"])
            if t["status"] not in (states.COMPLETED, states.BLOCKED)
        ]
        if not pending:
            return 0

        lines = [
            f"[harness/stop] goal #{goal['id']} 에 미완료 task 가 {len(pending)}개 남아 있다."
        ]
        for task in pending:
            lines.append(
                f"  #{task['id']} {task['status']:<10}"
                f" ({task['attempts']}/{task['max_attempts']}) {task['objective']}"
            )
            lines.append(f"      → {states.NEXT_ACTION[task['status']]}")
            if task["status"] == states.REVIEWING:
                report = validate.evaluate(conn, task["id"], ROOT)
                for check in report.failures:
                    lines.append(f"      · {check.name}: {check.detail}")
        lines.append(
            "루프를 계속하라. 진행할 수 없다면 `python -m harness task block <id> "
            "--reason ...` 으로 사유를 남겨라. 완료라고 보고하지 마라."
        )
        sys.stderr.write("\n".join(lines) + "\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"[harness/stop] 상태 확인 실패(무시): {exc}\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
