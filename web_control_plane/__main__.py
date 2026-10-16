"""Run the canonical Web Control Plane."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .server import serve
from .snapshot import SnapshotBuilder, SnapshotScope
from .organization import OrganizationBuilder
from .office_projection import OfficeBuilder
from .operator_auth import OperatorAuthStore, PrincipalRegistry
from .sanctioned_commands import (CompanyApprovalAdapter, ProjectClarificationAdapter,
                                 TaskCreateAdapter,
                                 TaskUnblockAdapter, TrustRootAdoptionAdapter)
from .task_detail import TaskDetailBuilder


def _auth_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m web_control_plane auth",
        description="Manage local, short-lived Web operator authentication")
    parser.add_argument("--root", default=".")
    parser.add_argument("--principal-registry")
    sub = parser.add_subparsers(dest="auth_command", required=True)
    sub.add_parser("bootstrap", help="create the separate operator auth store")
    issue = sub.add_parser("issue", help="issue a one-time browser exchange code")
    issue.add_argument("--principal", required=True)
    issue.add_argument("--session", required=True)
    issue.add_argument("--scope", action="append", required=True)
    issue.add_argument("--project", action="append", type=int, default=[])
    issue.add_argument("--task", action="append", type=int, default=[])
    issue.add_argument("--ttl", type=int, default=300)
    revoke = sub.add_parser("revoke", help="revoke an exchange grant or browser session")
    target = revoke.add_mutually_exclusive_group(required=True)
    target.add_argument("--operator-session")
    target.add_argument("--exchange-grant")
    args = parser.parse_args(argv)
    root = Path(args.root)
    registry = PrincipalRegistry(args.principal_registry) if args.principal_registry else None
    store = OperatorAuthStore(root / "_workspace" / "web_operator_auth.db",
                              principals=registry, canonical_root=root)
    if args.auth_command == "bootstrap":
        store.bootstrap()
        print("operator auth store bootstrapped")
        return 0
    if args.auth_command == "issue":
        result = store.issue_exchange(
            principal_id=args.principal, company_session_id=args.session,
            scopes=args.scope, project_ids=args.project, task_ids=args.task,
            ttl_seconds=args.ttl)
        # This is the only intentional raw credential output.  It is shown once
        # to the local operator and is never persisted or logged in plaintext.
        print(result["exchange_code"])
        return 0
    changed = (store.revoke_session(args.operator_session)
               if args.operator_session else store.revoke_grant(args.exchange_grant))
    print("revoked" if changed else "not found or already revoked")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "auth":
        return _auth_main(argv[1:])
    parser = argparse.ArgumentParser(description="AI Company Web Control Plane")
    parser.add_argument("--root", default=".")
    parser.add_argument("--session", required=True)
    parser.add_argument("--goal", type=int)
    parser.add_argument("--project", type=int)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--unix-socket", help="Tailscale Serve Unix socket (required for code-free adoption)")
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--heartbeat-interval", type=float, default=15.0)
    parser.add_argument("--auth-db")
    parser.add_argument("--enable-command-plane", action="store_true")
    parser.add_argument("--customer-workspace", action="store_true", help="authenticated Project-scoped product API; denies global monitor endpoints")
    parser.add_argument(
        "--trusted-origin", action="append", default=[],
        help="exact HTTPS reverse-proxy origin; repeatable, no wildcards")
    parser.add_argument(
        "--trust-root-tailnet-login",
        help="exact Tailscale Serve Founder login for code-free TrustRoot adoption only")
    args = parser.parse_args(argv)
    builder = SnapshotBuilder(
        Path(args.root), SnapshotScope(args.session, args.goal, args.project))
    organization = OrganizationBuilder(builder)
    office = OfficeBuilder(builder, organization)
    task_detail = TaskDetailBuilder(
        Path(args.root), company_session_id=args.session, goal_id=args.goal)
    auth_path = (Path(args.auth_db) if args.auth_db else
                 Path(args.root) / "_workspace" / "web_operator_auth.db")
    auth_store = None
    if auth_path.is_file():
        auth_store = OperatorAuthStore(auth_path, canonical_root=Path(args.root))
        auth_store.validate_existing()
    command_adapters = {}
    verification_adapter = None
    if args.customer_workspace:
        if auth_store is None:
            parser.error("--customer-workspace requires existing operator authentication")
        from .verification import VerificationAdapter
        verification_adapter = VerificationAdapter(args.root, company_session_id=args.session, auth_store=auth_store)
    if args.enable_command_plane:
        if auth_store is None:
            parser.error("--enable-command-plane requires a bootstrapped auth store")
        command_adapters["harness.task.unblock"] = TaskUnblockAdapter(
            Path(args.root), goal_id=args.goal)
        command_adapters["harness.task.create"] = TaskCreateAdapter(
            Path(args.root), goal_id=args.goal, project_id=args.project,
            company_session_id=args.session)
        command_adapters["company.project.approval"] = CompanyApprovalAdapter(
            Path(args.root), project_id=args.project)
        command_adapters["project.clarification.answer"] = ProjectClarificationAdapter(
            Path(args.root), project_id=args.project)
        command_adapters["trust_root.adopt"] = TrustRootAdoptionAdapter(
            Path(args.root), company_session_id=args.session)
    server = serve(builder=builder, organization_builder=organization,
                   office_builder=office,
                   task_detail_builder=task_detail,
                   auth_store=auth_store,
                   command_adapters=command_adapters,
                   verification_adapter=verification_adapter,
                   trusted_origins=args.trusted_origin,
                   trust_root_tailnet_login=args.trust_root_tailnet_login,
                   unix_socket=args.unix_socket,
                   host=args.host, port=args.port,
                   poll_interval=args.poll_interval,
                   heartbeat_interval=args.heartbeat_interval)
    mode = "authenticated customer workspace" if verification_adapter else "authenticated command plane" if command_adapters else "read-only monitor"
    print(f"{mode}: " + (f"unix:{args.unix_socket}" if args.unix_socket else f"http://{args.host}:{server.server_port}/"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
