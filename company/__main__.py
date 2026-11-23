import sys

from .cli import main


def _bootstrap(argv: list[str]) -> int:
    """새 provider 세션의 시작점 — canonical 세션 + Working Set.

    이 파일은 `knowledge` 를 lazy import 해도 되는 유일한 자리다
    (`tests/test_knowledge_nonregression.py::CLI_ENTRY`). 그래서 조립은 여기서만
    한다. 세션 부분은 `company session bootstrap` 과 **같은 함수**가 만들고,
    Knowledge 는 `ContextPlanner.plan(knowledge=...)` 의 optional callable 로만
    붙는다 — Vault 가 죽어도 세션 부분은 그대로 나오고 `working_set.available`
    이 false 가 될 뿐이다.
    """
    import argparse
    import json
    from pathlib import Path

    from company_session.store import SessionStore
    from context_efficiency.models import ContextRequest
    from context_efficiency.planner import ContextPlanner, SharedSessionSource

    parser = argparse.ArgumentParser(prog="python -m company bootstrap")
    parser.add_argument("--root", default=".")
    parser.add_argument("--session")
    parser.add_argument("--provider", choices=("codex", "claude"), default="codex")
    parser.add_argument("--task-id", type=int)
    parser.add_argument("--query", help="지식 질의. 없으면 현재 Task·checkpoint 로 만든다")
    parser.add_argument("--budget", type=int, default=6000)
    parser.add_argument("--no-record", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve()
    store = SessionStore(root)
    # Bootstrap is read-only; an observation cannot initialize canonical authority.
    import sqlite3
    try:
        state = store.bootstrap(args.session)
    except KeyError as error:
        if error.args != ("no active company session",):
            raise
        print(json.dumps({'state': 'UNINITIALIZED', 'ready': False,
                          'reason': 'SESSION_NOT_FOUND' if args.session else 'NO_ACTIVE_COMPANY_SESSION',
                          'message': 'No matching Company session exists. Desktop conversations are separate. No operational state was created.',
                          'next_step': 'Review docs/provider-migration/OPERATIONS.md before explicitly creating an operational session.'}, ensure_ascii=True))
        return 2
    except sqlite3.OperationalError as error:
        if not str(error).startswith(("no such table:", "no such column:")):
            raise
        print(json.dumps({'state': 'INCOMPATIBLE_SCHEMA', 'ready': False,
                          'reason': 'COMPANY_SESSION_SCHEMA_INCOMPLETE',
                          'message': 'Existing Company session schema is incomplete. No schema was changed.',
                          'next_step': 'Inspect the documented operational migration path.'}, ensure_ascii=True))
        return 2
    sid = state["session"]["company_session_id"]
    tasks = state.get("active_tasks", [])
    task = next((t for t in tasks if t.get("id") == args.task_id), None)
    if task is None and args.task_id is None:
        task = next(iter(state.get("next_actions") or []), None)
    task_id = args.task_id if args.task_id is not None else (task or {}).get("id")
    checkpoint = (state.get("latest_checkpoint") or {}).get("summary") or {}
    query = args.query or " ".join(str(part) for part in (
        (task or {}).get("objective", ""), checkpoint.get("current", ""),
        " ".join(str(item) for item in (checkpoint.get("next") or [])[:3])) if part)[:1000]

    working: dict = {"available": False, "query": query, "task_id": task_id}
    try:
        from knowledge.context import compile_working_set
        from knowledge.gateway import Gateway

        gateway = Gateway(root, company_session_id=sid)
        compiled = {}

        def knowledge(_planner_query: str):
            compiled["result"] = compile_working_set(
                gateway, query, budget_bytes=args.budget, consumer=args.provider,
                task_id=task_id, record_reuse=not args.no_record)
            return compiled["result"]

        package = ContextPlanner(SharedSessionSource(store, sid), root).plan(
            ContextRequest(provider=args.provider, task_id=task_id),
            knowledge=knowledge if query else None)
        result = compiled.get("result")
        working.update(
            available=bool(result and result.available),
            reason=(result.reason if result else "NO_QUERY"),
            telemetry=package.knowledge_telemetry,
            assurance="PASS",  # package.validate() 가 plan() 안에서 통과했다
            items=[{"kind": item.kind, "tier": item.tier.value,
                    "value": item.value} for item in package.items
                   if item.source == "knowledge_vault"])
    except Exception as exc:  # noqa: BLE001 — Knowledge 장애는 bootstrap 실패가 아니다
        working["reason"] = f"{type(exc).__name__}: {exc}"[:200]
    state["working_set"] = working
    print(json.dumps(state, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "session":
        from company_session.cli import main as session_main
        sys.exit(session_main(sys.argv[2:]))
    # Persistent Knowledge Layer. `session` 과 같은 자리에 붙인다 — 새 CLI
    # framework 를 만들지 않고, 기존 `DB_TAMPER_ALLOWED` 면제
    # (`python -m company`) 안에서 돌게 하기 위해서다.
    if len(sys.argv) > 1 and sys.argv[1] == "knowledge":
        from knowledge.cli import main as knowledge_main
        sys.exit(knowledge_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "bootstrap":
        sys.exit(_bootstrap(sys.argv[2:]))
    sys.exit(main())
