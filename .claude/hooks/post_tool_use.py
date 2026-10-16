"""PostToolUse / PostToolUseFailure hook — 도구 실행 감사 로그.

**두 이벤트 모두에 등록해야 한다.** PostToolUse 는 도구 호출이 **성공했을 때만**
발화한다. 실패는 PostToolUseFailure 로 온다. 하나만 걸면 성공만 기록되는
감사 로그가 되고, 그건 감사 로그가 아니다.

이 훅은 절대 작업을 막지 않는다 (항상 exit 0). 로깅 실패가 개발을 멈춰서는 안 된다.
비밀 정보는 `harness/redact.py` 를 거쳐 제거된 뒤에만 기록된다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, ValueError):
        return

    try:
        from harness import trace

        trace.record_tool_use(payload, ROOT)
    except Exception:
        pass


if __name__ == "__main__":
    main()
    sys.exit(0)
