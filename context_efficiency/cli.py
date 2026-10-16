from __future__ import annotations

import argparse
import json
from pathlib import Path

from company_session.store import SessionStore

from .broker import ToolOutputBroker
from .models import ContextRequest
from .planner import ContextPlanner, SharedSessionSource


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m context_efficiency")
    parser.add_argument("--root", default=".")
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan")
    plan.add_argument("--session", required=True)
    plan.add_argument("--provider", required=True, choices=("codex", "claude"))
    plan.add_argument("--task-id", type=int)
    plan.add_argument("--task-type", default="general")
    plan.add_argument("--requirement", action="append", default=[])
    plan.add_argument("--path", action="append", default=[])
    plan.add_argument("--symbol", action="append", default=[])
    plan.add_argument("--skill", action="append", default=[])
    plan.add_argument("--evidence", action="append", default=[])
    plan.add_argument("--hot-only", action="store_true")

    log = sub.add_parser("log-summary")
    log.add_argument("path")
    log.add_argument("--exit-code", type=int, required=True)
    log.add_argument("--duration-ms", type=int, default=0)
    log.add_argument("--command", action="append", default=[])

    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if args.command == "plan":
        planner = ContextPlanner(SharedSessionSource(SessionStore(root), args.session), root)
        package = planner.plan(ContextRequest(
            provider=args.provider, task_id=args.task_id, task_type=args.task_type,
            requirement_ids=tuple(args.requirement), paths=tuple(args.path),
            symbols=tuple(args.symbol), required_skills=tuple(args.skill),
            required_evidence=tuple(args.evidence)))
        print(json.dumps(package.provider_view(include_warm=not args.hot_only),
                         ensure_ascii=False, indent=2, default=str))
        return 0

    path = (root / args.path).resolve()
    if root not in path.parents:
        parser.error("log path escapes repository")
    raw = path.read_bytes()
    summary = ToolOutputBroker.summarize(tuple(args.command), args.exit_code,
                                         args.duration_ms, raw,
                                         str(path.relative_to(root)))
    print(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2))
    return 0
