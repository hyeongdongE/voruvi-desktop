"""Knowledge CLI — Codex 와 Claude 가 **같은 명령**을 쓴다.

    python -m company knowledge status
    python -m company knowledge search "provider independence"
    python -m company knowledge read decision-codex-first [--section "## Decision"]
    python -m company knowledge related decision-codex-first
    python -m company knowledge propose --file 후보.md --reason "..." [--kind update]
    python -m company knowledge validate <candidate-id>
    python -m company knowledge promote <candidate-id> [--accept-conflict]
    python -m company knowledge link <note-id> <target>
    python -m company knowledge supersede <note-id> --by <note-id> --reason "..."
    python -m company knowledge ingest <파일> [--origin ...] [--no-auto-promote]
    python -m company knowledge query "질문" [--verify-sources]
    python -m company knowledge lint [--axis links --axis provenance]
    python -m company knowledge conflicts
    python -m company knowledge recheck-conflicts
    python -m company knowledge resolve <conflict-id> --reason "..."
    python -m company knowledge candidates [--status CANDIDATE]
    python -m company knowledge revisions <note-id>
    python -m company knowledge reconcile <note-id>
    python -m company knowledge reindex [--from-vault]
    python -m company knowledge context "질의" [--budget 6000]
    python -m company knowledge init [--vault <경로>]

기존 CLI framework 를 쓴다 (argparse + `python -m company <sub>`). 새 CLI
framework 를 만들지 않는다 (§43).

## 종료 코드

    0   했다
    1   할 수 없거나 거부했다 (conflict / 검증 실패 / Vault 없음)
    2   잘못된 사용법

`WRITE_CONFLICT` 와 `KNOWLEDGE_CONFLICT` 는 1 이다 — **오류가 아니라 판정**이고,
호출자가 최신을 읽고 다시 시도하면 된다. 0 으로 돌려주면 conflict 를 무시한
스크립트가 조용히 지식을 잃는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import bootstrap, ingest as ingest_mod, lint as lint_mod, query as query_mod
from .errors import KnowledgeError
from .gateway import Gateway
from .vault import default_vault_path

PROVIDER_ENV = ("AI_COMPANY_PROVIDER", "COMPANY_PROVIDER")


def _default_provider() -> str:
    for name in PROVIDER_ENV:
        value = os.environ.get(name, "").strip().lower()
        if value in {"codex", "claude", "human"}:
            return value
    return "codex"


def _default_writer(provider: str) -> str:
    return os.environ.get("AI_COMPANY_WRITER", "").strip() or provider


def _emit(value: object) -> int:
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m company knowledge",
        description="Persistent Knowledge Layer (Obsidian Vault)")
    parser.add_argument("--root", default=".", help="AI Company 저장소 루트")
    parser.add_argument("--vault", help=f"Vault 경로 (기본: AI_COMPANY_BRAIN "
                                       f"또는 <root>/../brain)")
    parser.add_argument("--db", help="상태 DB 경로 (시험 격리용)")
    parser.add_argument("--session", help="company_session_id")
    parser.add_argument("--provider", choices=("codex", "claude", "human"),
                        default=_default_provider())
    parser.add_argument("--writer", help="기록에 남는 작성자 (기본: provider)")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Vault 초기화")
    init.set_defaults(fn=cmd_init)

    sub.add_parser("status", help="가용성과 규모").set_defaults(fn=cmd_status)

    search = sub.add_parser("search", help="index-first 검색")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)
    search.add_argument("--type")
    search.set_defaults(fn=cmd_search)

    read = sub.add_parser("read", help="note 읽기 (version/hash 포함)")
    read.add_argument("note_id")
    read.add_argument("--section")
    read.set_defaults(fn=cmd_read)

    related = sub.add_parser("related", help="link / backlink")
    related.add_argument("note_id")
    related.set_defaults(fn=cmd_related)

    index = sub.add_parser("index", help="index 항목 (기계 표현)")
    index.set_defaults(fn=cmd_index)

    propose = sub.add_parser("propose", help="Knowledge Candidate 제출")
    propose.add_argument("--file", required=True, help="후보 Markdown 경로")
    propose.add_argument("--reason", required=True)
    propose.add_argument("--kind", default="update",
                         choices=sorted(("new", "update", "correction", "link",
                                         "synthesis", "supersede", "archive",
                                         "source-summary")))
    propose.add_argument("--base-version", type=int)
    propose.add_argument("--base-hash")
    propose.add_argument("--task-id", type=int)
    propose.add_argument("--evidence", action="append", default=[])
    propose.set_defaults(fn=cmd_propose)

    update = sub.add_parser("update-candidate", help="충돌 후 후보 갱신")
    update.add_argument("candidate_id")
    update.add_argument("--file")
    update.add_argument("--reason")
    update.add_argument("--base-version", type=int)
    update.add_argument("--base-hash")
    update.set_defaults(fn=cmd_update_candidate)

    validate = sub.add_parser("validate", help="결정론적 검증 (CANDIDATE→VALIDATED)")
    validate.add_argument("candidate_id")
    validate.set_defaults(fn=cmd_validate)

    promote = sub.add_parser("promote", help="canonical 로 commit")
    promote.add_argument("candidate_id")
    promote.add_argument("--accept-conflict", action="store_true",
                         help="`## Contradictions` 로 모순을 관리하는 후보만")
    promote.set_defaults(fn=cmd_promote)

    reject = sub.add_parser("reject", help="후보 거부")
    reject.add_argument("candidate_id")
    reject.add_argument("--reason", required=True)
    reject.set_defaults(fn=cmd_reject)

    link = sub.add_parser("link", help="관계 추가 (candidate 를 지난다)")
    link.add_argument("note_id")
    link.add_argument("target")
    link.add_argument("--reason", default="")
    link.set_defaults(fn=cmd_link)

    supersede = sub.add_parser("supersede", help="대체 표시 (지우지 않는다)")
    supersede.add_argument("note_id")
    supersede.add_argument("--by", required=True)
    supersede.add_argument("--reason", required=True)
    supersede.set_defaults(fn=cmd_supersede)

    ingest = sub.add_parser("ingest", help="Raw Source 하나를 ingest")
    ingest.add_argument("path")
    ingest.add_argument("--origin")
    ingest.add_argument("--task-id", type=int)
    ingest.add_argument("--classification", default="internal")
    ingest.add_argument("--no-auto-promote", action="store_true")
    ingest.set_defaults(fn=cmd_ingest)

    inbox = sub.add_parser("ingest-inbox", help="raw/inbox 전체 ingest")
    inbox.add_argument("--no-auto-promote", action="store_true")
    inbox.set_defaults(fn=cmd_ingest_inbox)

    query = sub.add_parser("query", help="Wiki-first retrieval plan")
    query.add_argument("question")
    query.add_argument("--limit", type=int, default=5)
    query.add_argument("--verify-sources", action="store_true")
    query.add_argument("--budget", type=int, default=12000)
    query.set_defaults(fn=cmd_query)

    lint = sub.add_parser("lint", help="Wiki health check")
    lint.add_argument("--axis", action="append", default=[],
                      choices=list(lint_mod.AXES))
    lint.add_argument("--note", action="append", default=[])
    lint.add_argument("--save", action="store_true",
                      help="_system/lint/ 에 report 를 남긴다")
    lint.set_defaults(fn=cmd_lint)

    conflicts = sub.add_parser("conflicts", help="미해결 충돌")
    conflicts.add_argument("--status", default="OPEN",
                           choices=("OPEN", "RESOLVED"))
    conflicts.set_defaults(fn=cmd_conflicts)

    resolve = sub.add_parser("resolve", help="충돌 하나를 닫는다 (report 만)")
    resolve.add_argument("conflict_id")
    resolve.add_argument("--reason", required=True)
    resolve.set_defaults(fn=cmd_resolve)

    recheck = sub.add_parser("recheck-conflicts",
                             help="열린 충돌을 현재 내용에 대해 다시 판정")
    recheck.set_defaults(fn=cmd_recheck)

    candidates = sub.add_parser("candidates", help="후보 목록")
    candidates.add_argument("--status")
    candidates.set_defaults(fn=cmd_candidates)

    revisions = sub.add_parser("revisions", help="revision lineage")
    revisions.add_argument("note_id")
    revisions.set_defaults(fn=cmd_revisions)

    reconcile = sub.add_parser("reconcile", help="외부 편집을 새 revision 으로")
    reconcile.add_argument("note_id")
    reconcile.set_defaults(fn=cmd_reconcile)

    reindex = sub.add_parser("reindex", help="index.md 재생성")
    reindex.add_argument("--from-vault", action="store_true",
                         help="ledger 를 Vault 파일에서 재구성")
    reindex.set_defaults(fn=cmd_reindex)

    context = sub.add_parser("context", help="HOT/WARM/COLD knowledge context")
    context.add_argument("query")
    context.add_argument("--budget", type=int, default=6000)
    context.set_defaults(fn=cmd_context)

    sources = sub.add_parser("sources", help="Source manifest")
    sources.set_defaults(fn=cmd_sources)

    evidence = sub.add_parser("evidence",
                              help="Company Evidence 목록 (읽기 전용, provenance 작성용)")
    evidence.add_argument("--limit", type=int, default=50)
    evidence.set_defaults(fn=cmd_evidence)

    growth = sub.add_parser("growth",
                            help="지식 성장 보고서 (읽기 전용, Vault 없이도 돈다)")
    growth.add_argument("--recent", type=int, default=20)
    growth.set_defaults(fn=cmd_growth)

    learned = sub.add_parser("learned", help="이 기간에 회사가 배운 것 (읽기 전용)")
    learned.add_argument("--days", type=int, default=7)
    learned.set_defaults(fn=cmd_learned)

    harvest = sub.add_parser("harvest", help="끝난 일에서 교훈 후보를 거둔다")
    harvest_sub = harvest.add_subparsers(dest="harvest_command", required=True)
    run = harvest_sub.add_parser("run", help="milestone 을 훑어 후보를 낸다 (멱등)")
    run.add_argument("--since", default="", help="ISO 시각 이후 milestone 만")
    run.add_argument("--limit", type=int, default=200)
    run.add_argument("--kind", action="append", choices=("checkpoint", "task"))
    run.add_argument("--dry-run", action="store_true",
                     help="아무것도 쓰지 않고 판정만 보인다")
    run.add_argument("--semantic-tasks", action="store_true",
                     help="Task 추출 backlog 최대 2건을 read-only Codex로 제안")
    run.set_defaults(fn=cmd_harvest_run)
    hstatus = harvest_sub.add_parser("status", help="harvest 기록")
    hstatus.add_argument("--recent", type=int, default=20)
    hstatus.set_defaults(fn=cmd_harvest_status)

    autonomy = sub.add_parser("autonomy", help="자율 성장 루프 (독립 검토 → 자동 승격)")
    autonomy_sub = autonomy.add_subparsers(dest="autonomy_command", required=True)
    arun = autonomy_sub.add_parser("run", help="한 주기 실행")
    arun.add_argument("--max-reviews", type=int, default=None)
    arun.set_defaults(fn=cmd_autonomy_run)
    astatus = autonomy_sub.add_parser("status", help="최근 결정 · 신뢰 단계 · 검토")
    astatus.add_argument("--recent", type=int, default=20)
    astatus.set_defaults(fn=cmd_autonomy_status)

    mcp = sub.add_parser("mcp", help="Knowledge MCP 서버 (stdio). 후보까지만 쓴다")
    mcp.set_defaults(fn=cmd_mcp)

    dashboard = sub.add_parser(
        "dashboard", help="Obsidian 학습 대시보드 생성 (_system/reports/, 바뀔 때만)")
    dashboard.set_defaults(fn=cmd_dashboard)

    working = sub.add_parser("working-set",
                             help="Task 하나에 필요한 최소 지식 (재사용 기록)")
    working.add_argument("query")
    working.add_argument("--task-id", type=int)
    working.add_argument("--consumer", default=None)
    working.add_argument("--budget", type=int, default=6000)
    working.add_argument("--role", default="", help="canonical required capability")
    working.add_argument("--stack-profile", default="", choices=("", "react-ts", "spring-java"))
    working.add_argument("--no-record", action="store_true")
    working.set_defaults(fn=cmd_working_set)

    reuse = sub.add_parser("reuse", help="지식 재사용 기록")
    reuse_sub = reuse.add_subparsers(dest="reuse_command", required=True)
    mark = reuse_sub.add_parser("mark", help="실제로 참조했거나 반박됐음을 남긴다")
    mark.add_argument("--stage", required=True, choices=("REFERENCED", "CONTRADICTED"))
    target = mark.add_mutually_exclusive_group(required=True)
    target.add_argument("--note")
    target.add_argument("--candidate")
    mark.add_argument("--task-id", type=int)
    mark.add_argument("--reason", required=True)
    mark.set_defaults(fn=cmd_reuse_mark)
    apply = reuse_sub.add_parser("apply", help="exact revision + Project Artifact application")
    apply.add_argument("--note", required=True)
    apply.add_argument("--candidate")
    apply.add_argument("--task-id", required=True, type=int)
    apply.add_argument("--artifact-link", required=True)
    apply.add_argument("--check", required=True)
    apply.add_argument("--rule", required=True)
    apply.add_argument("--action", required=True)
    apply.set_defaults(fn=cmd_reuse_apply)
    outcome = reuse_sub.add_parser("outcome", help="derive outcome from canonical check")
    outcome.add_argument("--application", required=True)
    outcome.add_argument("--test-run", required=True, type=int)
    outcome.set_defaults(fn=cmd_reuse_outcome)
    rlist = reuse_sub.add_parser("list")
    rlist.add_argument("--limit", type=int, default=50)
    rlist.set_defaults(fn=cmd_reuse_list)

    return parser


def _gateway(args) -> Gateway:
    gateway = Gateway(Path(args.root).resolve(), vault=args.vault,
                      db_path=args.db, company_session_id=args.session)
    if not args.session:
        # revision lineage 에 session 을 남긴다. 호출자가 `--session` 을
        # 적었으면 그것을 존중하고, 적지 않았을 때만 ACTIVE 세션을 읽는다.
        gateway.company_session_id = gateway.active_company_session()
    return gateway


# ------------------------------------------------------------------ 명령

def cmd_init(args) -> int:
    return _emit(bootstrap.initialize(
        Path(args.root).resolve(), args.vault,
        company_session_id=args.session, db_path=args.db))


def cmd_status(args) -> int:
    status = _gateway(args).status()
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if status.get("available") else 1


def cmd_search(args) -> int:
    return _emit(_gateway(args).search(args.query, limit=args.limit,
                                       type=args.type))


def cmd_read(args) -> int:
    return _emit(_gateway(args).read(args.note_id, section=args.section))


def cmd_related(args) -> int:
    return _emit(_gateway(args).related(args.note_id))


def cmd_index(args) -> int:
    return _emit(_gateway(args).index())


def cmd_propose(args) -> int:
    content = Path(args.file).read_text(encoding="utf-8")
    return _emit(_gateway(args).submit_candidate(
        content, writer=_default_writer(args.provider), provider=args.provider,
        reason=args.reason, kind=args.kind, base_version=args.base_version,
        base_hash=args.base_hash, task_id=args.task_id,
        evidence_refs=args.evidence))


def cmd_update_candidate(args) -> int:
    content = (Path(args.file).read_text(encoding="utf-8") if args.file else None)
    return _emit(_gateway(args).update_candidate(
        args.candidate_id, content=content, reason=args.reason,
        base_version=args.base_version, base_hash=args.base_hash))


def cmd_validate(args) -> int:
    report = _gateway(args).validate_candidate(args.candidate_id)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def cmd_promote(args) -> int:
    return _emit(_gateway(args).promote(args.candidate_id,
                                       accept_conflict=args.accept_conflict))


def cmd_reject(args) -> int:
    return _emit(_gateway(args).reject_candidate(args.candidate_id,
                                                reason=args.reason))


def cmd_link(args) -> int:
    return _emit(_gateway(args).link(
        args.note_id, args.target, writer=_default_writer(args.provider),
        provider=args.provider, reason=args.reason))


def cmd_supersede(args) -> int:
    return _emit(_gateway(args).supersede(
        args.note_id, by=args.by, writer=_default_writer(args.provider),
        provider=args.provider, reason=args.reason))


def cmd_ingest(args) -> int:
    result = ingest_mod.ingest(
        _gateway(args), args.path, writer=_default_writer(args.provider),
        provider=args.provider, origin=args.origin, task_id=args.task_id,
        classification=args.classification,
        auto_promote=not args.no_auto_promote)
    return _emit(result.to_dict())


def cmd_ingest_inbox(args) -> int:
    gateway = _gateway(args)
    gateway.require()
    inbox = gateway.vault.layout.inbox
    results, errors = [], []
    files = sorted(p for p in inbox.rglob("*") if p.is_file())
    for path in files:
        try:
            result = ingest_mod.ingest(
                gateway, path, writer=_default_writer(args.provider),
                provider=args.provider,
                origin=f"inbox:{path.relative_to(inbox)}",
                auto_promote=not args.no_auto_promote)
            results.append(result.to_dict())
        except KnowledgeError as exc:
            errors.append({"path": str(path), "code": exc.code,
                           "detail": str(exc)})
    print(json.dumps({"ingested": results, "errors": errors},
                     ensure_ascii=False, indent=2, default=str))
    return 1 if errors else 0


def cmd_query(args) -> int:
    result = query_mod.query(_gateway(args), args.question, limit=args.limit,
                             verify_sources=args.verify_sources,
                             budget_bytes=args.budget)
    _gateway(args).log("query", args.question[:120])
    return _emit(result.to_dict())


def cmd_lint(args) -> int:
    gateway = _gateway(args)
    axes = tuple(args.axis) if args.axis else lint_mod.AXES
    report = lint_mod.lint(gateway, axes=axes, note_ids=tuple(args.note))
    payload = report.to_dict()
    if args.save:
        name = f"_system/lint/{lint_mod.schema.today()}-lint.json"
        gateway.vault.atomic_write(
            name, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        payload["saved"] = name
    gateway.log("lint", f"axes={','.join(axes)} "
                        f"findings={len(payload['findings'])}")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if report.ok else 1


def cmd_conflicts(args) -> int:
    records = _gateway(args).conflicts(status=args.status)
    print(json.dumps(records, ensure_ascii=False, indent=2, default=str))
    return 1 if records and args.status == "OPEN" else 0


def cmd_resolve(args) -> int:
    return _emit(_gateway(args).resolve_conflict(args.conflict_id,
                                                 resolution=args.reason))


def cmd_recheck(args) -> int:
    result = _gateway(args).recheck_conflicts()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["still_open"] else 0


def cmd_candidates(args) -> int:
    return _emit(_gateway(args).candidates(status=args.status))


def cmd_revisions(args) -> int:
    return _emit(_gateway(args).revisions(args.note_id))


def cmd_reconcile(args) -> int:
    return _emit(_gateway(args).reconcile(args.note_id))


def cmd_reindex(args) -> int:
    gateway = _gateway(args)
    if args.from_vault:
        return _emit(gateway.reindex_from_vault())
    gateway.rebuild_index()
    return _emit(gateway.index())


def cmd_context(args) -> int:
    from .context import plan_knowledge
    result = plan_knowledge(_gateway(args), args.query, budget_bytes=args.budget)
    payload = {
        "available": result.available, "reason": result.reason,
        "telemetry": result.telemetry(),
        "items": [{"kind": item["kind"], "tier": item["tier"],
                   "value": item["value"]} for item in result.items],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if result.available else 1


def cmd_sources(args) -> int:
    gateway = _gateway(args)
    gateway.require()
    with gateway.ledger.connect() as conn:
        return _emit(gateway.ledger.sources(conn))


def cmd_evidence(args) -> int:
    return _emit(_gateway(args).company_evidence(limit=args.limit))


def cmd_growth(args) -> int:
    from .growth import collect
    report = collect(Path(args.root).resolve(), db_path=args.db,
                     recent=args.recent)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report.get("available") else 1


def cmd_learned(args) -> int:
    from .growth import learned
    report = learned(Path(args.root).resolve(), db_path=args.db, days=args.days)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report.get("available") else 1


def cmd_harvest_run(args) -> int:
    from .harvest import Harvester
    kinds = tuple(args.kind or ("checkpoint", "task"))
    if args.semantic_tasks:
        from .semantic_extraction import TaskSemanticExtractor
        report = Harvester(_gateway(args), extractors={"task": TaskSemanticExtractor()},
                           provider="codex").run(
                               since=args.since, limit=min(args.limit, 2),
                               kinds=("task",), dry_run=args.dry_run)
    else:
        report = Harvester(_gateway(args)).run(since=args.since, limit=args.limit,
                                               kinds=kinds, dry_run=args.dry_run)
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, default=str))
    # Harvest 실패는 **이 명령의** 실패일 뿐 Company 의 실패가 아니다.
    return 0 if report.available else 1


def cmd_harvest_status(args) -> int:
    from .harvest import status
    result = status(_gateway(args), recent=args.recent)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("available") else 1


def cmd_autonomy_run(args) -> int:
    from .autonomy import MAX_REVIEWS_PER_RUN, Autonomy
    report = Autonomy(_gateway(args), max_reviews=(
        args.max_reviews if args.max_reviews is not None else MAX_REVIEWS_PER_RUN)).run()
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, default=str))
    # 꺼져 있는 것은 실패가 아니다.
    return 0 if report.available or report.reason.endswith("DISABLED") else 1


def cmd_autonomy_status(args) -> int:
    gateway = _gateway(args)
    with gateway.ledger.connect() as conn:
        payload = {
            "trust": [dict(r) for r in conn.execute(
                "SELECT note_id,trust,reason,promoted_at,updated_at FROM knowledge_trust "
                "ORDER BY updated_at DESC")],
            "recent_events": [dict(r) for r in conn.execute(
                "SELECT kind,candidate_id,note_id,reason,created_at FROM "
                "knowledge_autonomy_log ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (int(args.recent),))],
            "reviews": [dict(r) for r in conn.execute(
                "SELECT candidate_id,author_provider,reviewer_provider,verdict,"
                "duration_ms,created_at FROM knowledge_reviews ORDER BY created_at DESC "
                "LIMIT ?", (int(args.recent),))],
        }
    return _emit(payload)


def cmd_mcp(args) -> int:
    from .mcp import BrainServer, serve
    return serve(BrainServer(lambda: _gateway(args), db_path=args.db))


def cmd_dashboard(args) -> int:
    from .dashboard import write
    result = write(_gateway(args), db_path=args.db)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["available"] else 1


def cmd_working_set(args) -> int:
    from .context import compile_working_set
    gateway = _gateway(args)
    result = compile_working_set(
        gateway, args.query, budget_bytes=args.budget,
        consumer=args.consumer or args.provider or "unknown",
        task_id=args.task_id, record_reuse=not args.no_record,
        role=args.role, stack_profile=args.stack_profile)
    payload = {"available": result.available, "reason": result.reason,
               "telemetry": result.telemetry(),
               "items": [{"kind": i["kind"], "tier": i["tier"], "value": i["value"]}
                         for i in result.items]}
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if result.available else 1


def cmd_reuse_mark(args) -> int:
    from .context import record_reuse_events
    gateway = _gateway(args)
    count = record_reuse_events(
        gateway, [(args.stage, args.note, args.candidate)],
        consumer=args.provider or "unknown", task_id=args.task_id,
        query=args.reason, detail={"reason": args.reason})
    return _emit({"recorded": count, "stage": args.stage})


def cmd_reuse_apply(args) -> int:
    from .outcome import record_application
    return _emit(record_application(
        _gateway(args), note_id=args.note, candidate_id=args.candidate,
        task_id=args.task_id, artifact_link_id=args.artifact_link,
        expected_check=args.check, expected_rule=args.rule,
        action=args.action))


def cmd_reuse_outcome(args) -> int:
    from .outcome import record_check_outcome
    return _emit(record_check_outcome(
        _gateway(args), application_id=args.application,
        test_run_id=args.test_run))


def cmd_reuse_list(args) -> int:
    gateway = _gateway(args)
    with gateway.ledger.connect() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM knowledge_reuse ORDER BY created_at DESC, reuse_id "
            "LIMIT ?", (int(args.limit),))]
    return _emit(rows)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "vault", None):
        args.vault = str(default_vault_path(Path(args.root).resolve()))
    try:
        return args.fn(args)
    except KnowledgeError as exc:
        print(json.dumps({"ok": False, "error": exc.code, "detail": str(exc)},
                         ensure_ascii=False, indent=2))
        return 1
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": type(exc).__name__,
                          "detail": str(exc)}, ensure_ascii=False, indent=2),
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
