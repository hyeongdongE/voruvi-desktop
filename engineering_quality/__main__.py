"""Operator entrypoint for derived EQK tools; no independent Gate commands."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .conventions import check_conventions
from .metrics import project_metrics
from .policy import decide_quality
from .profiles import generate, scaffold_plan
from .projection import expected_projection, install_projection, preview_projection
from .security import configured_tools, run_check


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m engineering_quality")
    sub = parser.add_subparsers(dest="command", required=True)
    metrics = sub.add_parser("metrics")
    metrics.add_argument("--root", type=Path, required=True)
    metrics.add_argument("--project", type=int, required=True)
    policy = sub.add_parser("policy")
    policy.add_argument("--objective", required=True)
    policy.add_argument("--capability", default="")
    policy.add_argument("--path", action="append", default=[])
    policy.add_argument("--minimum", choices=("LITE", "STANDARD", "STRICT"))
    scaffold = sub.add_parser("scaffold")
    scaffold.add_argument("--root", type=Path, required=True)
    scaffold.add_argument("--profile", choices=("spring-java", "react-ts"), required=True)
    scaffold.add_argument("--project", type=int, required=True)
    scaffold.add_argument("--task", type=int, required=True)
    scaffold.add_argument("--apply", action="store_true")
    conventions = sub.add_parser("conventions")
    conventions.add_argument("--root", type=Path, required=True)
    conventions.add_argument("--profile", choices=("spring-java", "react-ts"), required=True)
    security = sub.add_parser("security")
    security.add_argument("--root", type=Path, required=True)
    security.add_argument("--stack", choices=("spring-java", "react-ts"), required=True)
    security.add_argument("--tool", required=True)
    security.add_argument("--required", action="store_true")
    security.add_argument("--image")
    projection = sub.add_parser("projection")
    projection.add_argument("--root", type=Path, required=True)
    projection.add_argument("--profile", choices=("spring-java", "react-ts"), required=True)
    projection.add_argument("--objective", required=True)
    projection.add_argument("--capability", default="")
    projection.add_argument("--path", action="append", default=[])
    projection.add_argument("--verify", action="append", required=True)
    projection.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "metrics":
        result = project_metrics(args.root, args.project)
    elif args.command == "policy":
        result = decide_quality(objective=args.objective, paths=tuple(args.path),
                                capability=args.capability,
                                project_level=args.minimum).as_dict()
    elif args.command == "scaffold":
        plan = scaffold_plan(args.root, profile=args.profile,
                             project_id=args.project, task_id=args.task)
        result = generate(args.root, plan) if args.apply else plan.__dict__
    elif args.command == "conventions":
        result = check_conventions(args.root, profile=args.profile)
    elif args.command == "security":
        if args.tool not in configured_tools(args.stack, container_image=args.image):
            parser.error("tool is not configured for stack")
        result = run_check(args.tool, target=args.root, stack=args.stack,
                           required=args.required, container_image=args.image).as_dict()
    else:
        decision = decide_quality(objective=args.objective, paths=tuple(args.path),
                                  capability=args.capability)
        expected = expected_projection(profile=args.profile, decision=decision,
                                       verification_commands=tuple(args.verify))
        result = (install_projection(args.root, expected) if args.apply else
                  preview_projection(args.root, expected))
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result.get("status", result.get("result", "PASS")) not in (
        "FAIL", "ERROR") else 1


if __name__ == "__main__":
    raise SystemExit(main())
