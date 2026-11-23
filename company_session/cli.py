"""Small operator interface for shared company sessions."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from .store import ConflictError, SessionStore


def _store(args) -> SessionStore:
    return SessionStore(Path(args.root or "."))


def _payload(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m company session")
    parser.add_argument("--root")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init"); init.add_argument("goal")
    init.add_argument("--provider", choices=("codex", "claude"), default="codex")
    init.add_argument("--provider-session-ref"); init.add_argument("--goal-id", type=int)
    boot = sub.add_parser("bootstrap"); boot.add_argument("--session")
    bind = sub.add_parser("bind"); bind.add_argument("provider", choices=("codex", "claude"))
    bind.add_argument("--provider-session-ref"); bind.add_argument("--session", required=True)
    bind.add_argument("--version", required=True, type=int)
    cp = sub.add_parser("checkpoint"); cp.add_argument("--session", required=True)
    cp.add_argument("--provider", required=True, choices=("codex", "claude"))
    cp.add_argument("--phase", required=True); cp.add_argument("--summary", required=True)
    cp.add_argument("--version", required=True, type=int)
    hc = sub.add_parser("handoff-create"); hc.add_argument("--session", required=True)
    hc.add_argument("--checkpoint", required=True); hc.add_argument("--from-provider", required=True)
    hc.add_argument("--to-provider", required=True); hc.add_argument("--payload", required=True)
    hc.add_argument("--version", required=True, type=int)
    ha = sub.add_parser("handoff-accept"); ha.add_argument("--session", required=True)
    ha.add_argument("--handoff", required=True); ha.add_argument("--provider", required=True)
    ha.add_argument("--version", required=True, type=int)
    er = sub.add_parser("evidence-register",
                        help="index an existing Evidence artifact into provenance")
    er.add_argument("--session", required=True)
    er.add_argument("--artifact", required=True,
                    help="path to the existing artifact, inside the repository")
    er.add_argument("--provider", required=True, choices=("codex", "claude"))
    er.add_argument("--status", required=True,
                    help="provenance status, e.g. VERIFIED / PASS / PRODUCED")
    er.add_argument("--version", required=True, type=int)
    er.add_argument("--producer", help="defaults to --provider")
    er.add_argument("--task", type=int); er.add_argument("--run")
    er.add_argument("--validator"); er.add_argument("--model")
    args = parser.parse_args(argv)
    store = _store(args)
    try:
        if args.command == "init":
            result = store.create(args.goal, provider=args.provider,
                                  provider_session_ref=args.provider_session_ref,
                                  goal_id=args.goal_id)
        elif args.command == "bootstrap": result = store.bootstrap(args.session)
        elif args.command == "bind":
            result = {"state_version": store.bind_provider(
                args.session, provider=args.provider,
                provider_session_ref=args.provider_session_ref,
                expected_version=args.version)}
        elif args.command == "checkpoint":
            result = store.checkpoint(args.session, provider=args.provider,
                phase=args.phase, summary=_payload(args.summary), expected_version=args.version)
        elif args.command == "handoff-create":
            result = store.create_handoff(args.session, checkpoint_id=args.checkpoint,
                from_provider=args.from_provider, to_provider=args.to_provider,
                payload=_payload(args.payload), expected_version=args.version)
        elif args.command == "evidence-register":
            result = store.register_evidence(args.session,
                artifact_path=args.artifact, provider=args.provider,
                producer=args.producer or args.provider, status=args.status,
                expected_version=args.version, task_id=args.task,
                run_id=args.run, validator=args.validator, model=args.model)
        else:
            result = store.accept_handoff(args.session, args.handoff,
                provider=args.provider, expected_version=args.version)
    except sqlite3.OperationalError as exc:
        if args.command != 'bootstrap' or not str(exc).startswith(('no such table:', 'no such column:')):
            raise
        print(json.dumps({'ok': False, 'error': 'INCOMPATIBLE_SCHEMA',
                          'detail': 'Existing Company session schema is incomplete. No schema was changed. Review the documented migration path.'}, ensure_ascii=True))
        return 1
    except (ConflictError, KeyError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": getattr(exc, "code", type(exc).__name__),
                          "detail": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0
