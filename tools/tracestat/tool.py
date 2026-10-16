"""trace JSONL 을 읽어 agent/tool 별 성공·실패 수를 센다.

선언한 것만 한다: _workspace 아래를 읽고, _workspace/tmp 아래에만 쓴다.
네트워크도 프로세스 실행도 하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

READ_ROOT = Path("_workspace")
WRITE_ROOT = Path("_workspace/tmp")


def summarize(lines):
    counts = Counter()
    for line in lines:
        line = line.strip()
        if not line:
            continue
        record = json.loads(line)
        key = (record.get("agent", "?"), record.get("tool", "?"))
        counts[key + ("ok" if record.get("success") else "err",)] += 1
    return counts


def render(counts) -> str:
    rows = ["agent,tool,outcome,count"]
    for (agent, tool, outcome), n in sorted(counts.items()):
        rows.append(f"{agent},{tool},{outcome},{n}")
    return "\n".join(rows) + "\n"


def selftest() -> int:
    sample = [
        json.dumps({"agent": "implementer", "tool": "Bash", "success": True}),
        json.dumps({"agent": "implementer", "tool": "Bash", "success": False}),
        json.dumps({"agent": "reviewer", "tool": "Write", "success": True}),
    ]
    text = render(summarize(sample))
    assert "implementer,Bash,ok,1" in text, text
    assert "implementer,Bash,err,1" in text, text

    WRITE_ROOT.mkdir(parents=True, exist_ok=True)
    out = WRITE_ROOT / "tracestat-selftest.csv"
    out.write_text(text, encoding="utf-8")
    print(f"selftest ok -> {out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--trace-dir", default=str(READ_ROOT / "trace"))
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    lines = []
    for path in sorted(Path(args.trace_dir).glob("*.jsonl")):
        lines.extend(path.read_text(encoding="utf-8").splitlines())
    sys.stdout.write(render(summarize(lines)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
