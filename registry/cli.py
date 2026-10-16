"""Registry CLI — 등록·검증·조회."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from supervisor.adapters.claude_code import ClaudeCodeAdapter

from .models import REJECTED, REVIEW_REQUIRED, VERIFIED
from .store import Store, StoreError
from .verify import verify


def cmd_list(args) -> int:
    store = Store(args.home)
    _report_sync(store)
    for agent in store.all():
        v = agent.verification
        mark = {VERIFIED: "✓", REVIEW_REQUIRED: "?", REJECTED: "✗"}.get(
            v.status if v else "", "-")
        status = v.status if v else "미검증"
        print(f"  {mark} {agent.agent_id:24s} v{agent.version:8s} {status:16s} "
              f"{','.join(agent.capabilities)}")
    return 0


def cmd_show(args) -> int:
    store = Store(args.home)
    agent = store.get(args.agent_id)
    if agent is None:
        print(f"[registry] 없는 agent: {args.agent_id}", file=sys.stderr)
        return 1
    print(json.dumps(agent.as_dict(), ensure_ascii=False, indent=2))
    return 0


def cmd_register(args) -> int:
    store = Store(args.home)
    raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    try:
        agent = store.register(raw)
    except StoreError as exc:
        print(f"[registry] {exc}", file=sys.stderr)
        return 1
    print(f"등록: {agent.agent_id} v{agent.version} (아직 미검증)")
    return 0


def _report_sync(store) -> None:
    """원본과 홈을 맞추며 생긴 일. **조용히 넘기면 유령이 산다.**"""
    for note in store.sync_notes:
        print(f"[registry] {note}")


def cmd_verify(args) -> int:
    store = Store(args.home)
    _report_sync(store)
    adapter = ClaudeCodeAdapter()
    targets = ([store.get(args.agent_id)] if args.agent_id else store.all())
    if any(t is None for t in targets):
        print(f"[registry] 없는 agent: {args.agent_id}", file=sys.stderr)
        return 1
    worst = 0
    for agent in targets:
        #: 건너뛰는 조건은 **지금 이 기계에서 쓸 수 있는 상태**여야 한다.
        #:
        #: 버전만 보고 건너뛰던 판이 있었다. 그래서 새 기계에서는 패키지에
        #: 담겨 온 결과(서명이 이 기계 키와 맞지 않는다)를 "이미 검증됨" 으로
        #: 보고 넘어갔고, `init` 이 "쓸 수 있는 Agent 0개" 로 끝났다.
        #: 설치 직후 아무것도 못 쓰는 것은 설치 실패와 같다.
        already = (agent.is_usable()
                   or (agent.verification is not None
                       and agent.verification.status == REJECTED
                       and agent.verification.version == agent.version))
        if already and not args.force:
            print(f"  = {agent.agent_id}: 이미 확인됨 "
                  f"({agent.verification.status})")
            continue
        result = verify(agent, adapter)
        agent.verification = result
        store.save(agent)
        mark = {VERIFIED: "✓", REVIEW_REQUIRED: "?", REJECTED: "✗"}[result.status]
        print(f"  {mark} {agent.agent_id}: {result.status}")
        for name, ok in result.checks.items():
            print(f"      {name:12s} {'통과' if ok else '탈락'} — "
                  f"{result.evidence.get(name, '')[:96]}")
        #: **팩은 따로 적는다.** 전체가 통과해도 팩 하나가 떨어질 수 있고,
        #: 그때 「보안은 검증됐다」고 말하면 안 된다.
        for pack, status in sorted(result.packs.items()):
            mark = "✓" if status == VERIFIED else "✗"
            print(f"      {mark} {pack:32s} {status} — "
                  f"{result.evidence.get(f'pack:{pack}', '')[:80]}")
        for why in result.reasons:
            print(f"      ! {why}")
        if result.status == REJECTED:
            worst = max(worst, 1)
    return worst


def cmd_serve(args) -> int:
    from .server import serve
    srv = serve(args.host, args.port, args.home)
    url = f"http://{args.host}:{args.port}/"
    print(f"Verified Agent Catalog: {url}")
    print(f"  GET {url}api/agents   GET {url}api/capabilities")
    print("  Ctrl-C 로 멈춘다")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n멈췄다")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m registry")
    parser.add_argument("--home", help="Agent 저장 위치 (기본: registry/seed)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    show = sub.add_parser("show"); show.add_argument("agent_id")
    show.set_defaults(fn=cmd_show)
    reg = sub.add_parser("register"); reg.add_argument("file")
    reg.set_defaults(fn=cmd_register)
    ver = sub.add_parser("verify")
    ver.add_argument("agent_id", nargs="?")
    ver.add_argument("--force", action="store_true",
                     help="이미 검증된 버전도 다시 돌린다")
    ver.set_defaults(fn=cmd_verify)
    srv = sub.add_parser("serve", help="Registry REST + Web Catalog 를 띄운다")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8787)
    srv.set_defaults(fn=cmd_serve)
    args = parser.parse_args(argv)
    return args.fn(args)
