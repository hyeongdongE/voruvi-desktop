"""Company CLI — 이미 있는 DB / Snapshot 을 사람이 부를 수 있게 잇는다.

    python -m company status
    python -m company snapshot export
    python -m company snapshot restore

## 새 persistence 를 만들지 않는다

저장 형식도, 검증도, 안전 정책도 전부 `company/snapshot.py` 것을 그대로 쓴다.
여기 있는 것은 **호출 통로**뿐이다. 같은 규칙이 두 곳에 생기면 언젠가 갈라진다.

## 왜 이 파일이 필요했나

`snapshot.export()` 는 구현돼 있었지만 부르는 곳이 없었다. 사람이 매번
기억해서 손으로 실행해야 했고, 잊으면 **조용히 사라졌다.** 다른 PC 로 옮길 때
그 사실을 알 방법도 없었다. `status` 가 그것을 말한다.

## DB 를 만들지 않는다

`db.connect()` 는 파일이 없으면 **만든다.** 그래서 `status` 는 연결하기 전에
파일 존재를 먼저 본다 - 상태를 보려다 빈 DB 를 만들어 두면 그 다음부터
"상태가 없다" 와 "빈 상태가 있다" 를 구분할 수 없다.

## 종료 코드

    0   할 일을 했다
    1   할 수 없거나 거부했다 (상태 없음 / 검증 실패 / 덮어쓰기 거부)
    2   잘못된 사용법

`export` 가 스냅샷을 만들지 못하면 1 이다. `export && git add` 로 이어 쓸 때
없는 파일을 담지 않기 위해서다.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from . import approvals, db, gates, labels, lifecycle, snapshot

NO_COMPANY_STATE = "NO_COMPANY_STATE"
NO_SNAPSHOT = "NO_SNAPSHOT"

EXISTS = "EXISTS"
NOT_CREATED = "NOT_CREATED"
NOT_FOUND = "NOT_FOUND"

CURRENT = "CURRENT"
STALE = "STALE"
UNKNOWN = "UNKNOWN"

READY = "READY"
SNAPSHOT_REQUIRED = "SNAPSHOT_REQUIRED"
NO_STATE = "NO_STATE"


def relax_encoding_errors() -> None:
    """좁은 콘솔 인코딩에서 출력이 죽지 않게 한다.

    `harness/cli.py` 에 같은 함수가 있지만 **가져다 쓰지 않는다.** Company 는
    Adapter 밖에서 harness 를 import 하지 않는다 - 편의를 위해 그 경계를 열면
    경계가 아니게 된다. 여섯 줄을 중복하는 편이 낫다.
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(errors="backslashreplace")
    except (ValueError, OSError):
        pass


# ------------------------------------------------------------ 상태 읽기

def open_existing(root: Path | None = None) -> sqlite3.Connection | None:
    """DB 가 **이미 있을 때만** 연다. 없으면 만들지 않고 None."""
    if not db.db_path(root).is_file():
        return None
    return db.connect(root)


def project_summary(conn: sqlite3.Connection) -> tuple[int, str]:
    """프로젝트 수와 가장 최근 프로젝트 한 줄.

    라벨만 찍으면 그 라벨이 **지금도** 사실인지 읽는 사람이 알 수 없다.
    낡았으면 그 사실이 같은 줄에 붙는다. 만족하면 예전과 같은 줄이다.
    """
    rows = list(conn.execute(
        "SELECT id, name, state FROM projects ORDER BY id DESC"))
    if not rows:
        return 0, "(없음)"
    row = rows[0]
    return len(rows), project_line(conn, row)


def project_line(conn: sqlite3.Connection, row: sqlite3.Row) -> str:
    """프로젝트 한 줄. 라벨이 낡았으면 재평가 결과가 함께 붙는다."""
    check = gates.revalidate(conn, int(row["id"]))
    return labels.annotate(
        f"#{row['id']} {row['name']} [{row['state']}]", check, row["state"])


def snapshot_freshness(conn: sqlite3.Connection | None,
                       path: Path) -> str:
    """스냅샷이 지금 DB 와 같은 내용인가.

    시각이 아니라 **내용**으로 본다. 파일 시각은 건드리기만 해도 바뀌고,
    바뀐 시각은 최신이라는 뜻이 아니다.
    """
    if not path.is_file():
        return NOT_FOUND
    try:
        stored = snapshot.load(path)
    except snapshot.SnapshotError:
        return UNKNOWN
    if conn is None:
        # 스냅샷은 있는데 DB 가 없다. 복원하면 되는 상태다.
        return UNKNOWN
    return CURRENT if stored["tables"] == snapshot.dump(conn)["tables"] else STALE


def readiness(has_state: bool, freshness: str) -> str:
    if not has_state:
        # 스냅샷이 있으면 그것이 이전 원본이다.
        return READY if freshness in (CURRENT, UNKNOWN, STALE) else NO_STATE
    return READY if freshness == CURRENT else SNAPSHOT_REQUIRED


# -------------------------------------------------------------- 명령

def cmd_status(args) -> int:
    root = Path(args.root) if args.root else None
    conn = open_existing(root)
    path = Path(args.file) if args.file else snapshot.default_path(root)

    try:
        if conn is None:
            count, last = 0, "(없음)"
        else:
            count, last = project_summary(conn)
        freshness = snapshot_freshness(conn, path)
    finally:
        if conn is not None:
            conn.close()

    has_state = count > 0
    verdict = readiness(has_state, freshness)

    print(f"Company DB:          {EXISTS if conn is not None else NOT_CREATED}")
    print(f"  path:              {db.db_path(root)}")
    print(f"Projects:            {count}")
    print(f"Last Project:        {last}")
    print(f"Snapshot:            {EXISTS if path.is_file() else NOT_FOUND}")
    print(f"  path:              {path}")
    print(f"Snapshot Status:     {freshness}")
    print(f"Migration Readiness: {verdict}")

    if verdict == SNAPSHOT_REQUIRED:
        print()
        print("  Company 상태가 있는데 이식할 스냅샷이 없거나 낡았다.")
        print("  다른 PC 로 옮기기 전에: python -m company snapshot export")
    return 0


def cmd_export(args) -> int:
    root = Path(args.root) if args.root else None
    conn = open_existing(root)
    if conn is None:
        print(NO_COMPANY_STATE)
        print("  Company DB 가 아직 없다. 내보낼 상태가 없으므로 아무것도 쓰지 않는다.")
        print(f"  (없는 DB 를 만들지 않는다: {db.db_path(root)})")
        return 1

    try:
        count, _ = project_summary(conn)
        if count == 0:
            print(NO_COMPANY_STATE)
            print("  DB 는 있으나 프로젝트가 없다. 빈 스냅샷을 만들지 않는다.")
            return 1
        target = snapshot.export(
            conn, Path(args.file) if args.file else None, root)
    finally:
        conn.close()

    print(f"내보냄: {target}")
    print(f"  프로젝트 {count}개")
    print("  이 파일을 커밋해야 다른 PC 에서 이어갈 수 있다.")
    return 0


def cmd_restore(args) -> int:
    root = Path(args.root) if args.root else None
    path = Path(args.file) if args.file else snapshot.default_path(root)
    if not path.is_file():
        print(NO_SNAPSHOT)
        print(f"  스냅샷이 없다: {path}")
        return 1

    conn = db.connect(root)   # 복원 대상이므로 여기서는 만들어도 된다
    try:
        restored = snapshot.restore(conn, path)
    except snapshot.SnapshotError as exc:
        print("복원 거부:")
        print(f"  {exc}")
        return 1
    finally:
        conn.close()

    print(f"복원함: {path}")
    for table, rows in restored.items():
        print(f"  {table:<22} {rows}행")
    return 0


# ------------------------------------------------- 프로젝트 실행 명령
#
# 전부 `company/lifecycle.py` 를 부르기만 한다. 판단은 부서와 게이트에 있다.

def open_or_create(args) -> sqlite3.Connection:
    """실행 명령은 DB 가 없으면 만든다. 조회 명령(status)과 다른 점이다."""
    return db.connect(Path(args.root) if args.root else None)


def _pid(conn, args) -> int:
    if getattr(args, "project", None):
        return int(args.project)
    if getattr(args, "name", None):
        return lifecycle.project_id(conn, args.name)
    raise lifecycle.LifecycleError("--project 또는 --name 이 필요하다")


def cmd_project_new(args) -> int:
    conn = open_or_create(args)
    if args.request_file:
        from .delivery_spine import create_project
        raw = json.loads(Path(args.request_file).read_text(encoding="utf-8"))
        pid = create_project(conn, args.name, raw)
    else:
        pid = lifecycle.create(conn, args.name)
    print(lifecycle.show(conn, pid))
    return 0


def cmd_project_list(args) -> int:
    conn = open_or_create(args)
    rows = lifecycle.projects(conn)
    if not rows:
        print(NO_COMPANY_STATE)
        return 1
    for row in rows:
        print(project_line(conn, row))
    return 0


def cmd_project_show(args) -> int:
    conn = open_or_create(args)
    print(lifecycle.show(conn, _pid(conn, args)))
    return 0


def cmd_project_plan(args) -> int:
    from .adapters.engineering import harness_db
    from .delivery_spine import plan_project
    root = Path(args.root).resolve() if args.root else db.project_root()
    with db.connect(root) as conn, harness_db.connect(root) as harness_conn:
        steps = json.loads(Path(args.file).read_text(encoding="utf-8"))
        result = plan_project(conn, harness_conn, root, _pid(conn, args), steps)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


def cmd_project_delivery(args) -> int:
    from .adapters.engineering import harness_db
    from .delivery_spine import delivery_readiness
    root = Path(args.root).resolve() if args.root else db.project_root()
    with db.connect(root) as conn, harness_db.connect(root) as harness_conn:
        result = delivery_readiness(conn, harness_conn, root, _pid(conn, args))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["ready"] else 1


def cmd_discover(args) -> int:
    conn = open_or_create(args)
    brief = lifecycle.discover(conn, _pid(conn, args), args.sources,
                               args.inputs, args.research_plan)
    print(f"OpportunityBrief {brief['artifact_id']} "
          f"hypotheses={len(brief['hypotheses'])}")
    return 0


def cmd_validate(args) -> int:
    conn = open_or_create(args)
    report = lifecycle.validate(conn, _pid(conn, args), args.sources,
                                args.research_plan)
    print(f"ValidationReport {report['artifact_id']} "
          f"verdict={report['verdict']} evidence={len(report['evidence'])}")
    return 0


def cmd_decide(args) -> int:
    conn = open_or_create(args)
    outcome, record = lifecycle.decide(conn, _pid(conn, args), args.sources)
    print(f"decide -> {outcome} (DecisionRecord {record['artifact_id']})")
    return 0


def cmd_experiment(args) -> int:
    conn = open_or_create(args)
    charter = lifecycle.charter(conn, _pid(conn, args), args.plan)
    print(f"ExperimentCharter {charter['artifact_id']} "
          f"반증={len(charter['known_refutations'])} "
          f"측정={len(charter['behavioural_metrics'])}")
    return 0


def cmd_specify(args) -> int:
    conn = open_or_create(args)
    spec = lifecycle.specify(conn, _pid(conn, args), args.sources,
                             args.inputs, args.research_plan)
    print(f"ProductSpec {spec['artifact_id']} features={len(spec['features'])} "
          f"success_metrics={len(spec.get('success_metrics') or [])}")
    return 0


def cmd_revise(args) -> int:
    conn = open_or_create(args)
    spec = lifecycle.revise(conn, _pid(conn, args), args.sources, args.inputs,
                            list(args.resolves or []))
    print(f"ProductSpec {spec['artifact_id']} (개정) "
          f"resolves={len(spec.get('resolves_feedback') or [])}")
    return 0


def cmd_design(args) -> int:
    conn = open_or_create(args)
    spec = lifecycle.design(conn, _pid(conn, args), args.hint, args.references)
    print(f"DesignSpec {spec['artifact_id']} flows={len(spec['user_flows'])} "
          f"screens={len(spec['screen_specs'])} "
          f"references={len(spec.get('reference_digests') or [])}")
    return 0


def cmd_advance(args) -> int:
    conn = open_or_create(args)
    pid = _pid(conn, args)
    before = lifecycle.company(conn).state_of(pid)
    print(f"{before} -> {lifecycle.advance(
        conn, pid, args.to, note=args.note,
        expected_state=getattr(args, "expected_state", None),
        expected_version=getattr(args, "expected_version", None),
        request_id=getattr(args, "request_id", None))}")
    return 0


def cmd_approve(args) -> int:
    conn = open_or_create(args)
    decision = approvals.REJECTED if args.reject else approvals.APPROVED
    lifecycle.approve(conn, _pid(conn, args), args.subject, args.by,
                      decision, args.note)
    print(f"{decision}: {args.subject!r} by {args.by}")
    return 0


def cmd_correct(args) -> int:
    conn = open_or_create(args)
    lifecycle.correct(conn, _pid(conn, args), args.by, args.note, args.artifact)
    print(f"correction recorded by {args.by}")
    return 0


def cmd_report(args) -> int:
    conn = open_or_create(args)
    print(lifecycle.report(conn, _pid(conn, args)))
    return 0



def _verification(args) -> dict:
    """이 프로젝트를 무엇으로 검증하는가. 호출자가 준다 - 기본값을 두지 않는다."""
    given = {
        "test_command": args.test_command,
        "build_command": args.build_command,
        "regression_command": args.regression_command,
        "targeted_command": args.targeted_command,
        "integration_command": args.integration_command,
    }
    return {k: v for k, v in given.items() if v}


def cmd_engineering_submit(args) -> int:
    conn = open_or_create(args)
    pid = _pid(conn, args)
    run_id = lifecycle.submit(conn, pid, _verification(args), root=args.root)
    print(f"submitted {run_id}")
    # 무엇이 얼마나 내려갔는지 적재한 자리에서 보여준다. 화면 0개로 내려간
    # 것을 나중에 알면 이미 만들어지지 않은 채로 진행한 뒤다.
    note = lifecycle.submission_note(conn, pid, run_id)
    if note:
        print(f"  {note}")
    print("  구현과 검증은 하네스가 한다: python -m harness board")
    return 0


def cmd_engineering_collect(args) -> int:
    conn = open_or_create(args)
    result = lifecycle.collect(conn, _pid(conn, args), args.run,
                               _verification(args), root=args.root)
    print(f"EngineeringResult {result['artifact_id']} "
          f"tasks_completed={result['tasks_completed']} "
          f"tests_passed={result['tests_passed']}")
    return 0


# -------------------------------------------------------------- 진입점

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m company",
        description="Company 상태 확인과 이식 (기존 DB / Snapshot 을 그대로 쓴다)",
    )
    parser.add_argument("--root", help="저장소 루트 (기본: 자동 탐색)")
    sub = parser.add_subparsers(dest="command")

    status = sub.add_parser("status", help="상태와 이전 준비 여부")
    status.add_argument("--file", help="스냅샷 경로")
    status.set_defaults(fn=cmd_status)

    snap = sub.add_parser("snapshot", help="스냅샷 내보내기 / 복원")
    snap_sub = snap.add_subparsers(dest="action")

    export = snap_sub.add_parser("export", help="현재 상태를 스냅샷으로")
    export.add_argument("--file", help="스냅샷 경로")
    export.set_defaults(fn=cmd_export)

    restore = snap_sub.add_parser("restore", help="스냅샷을 빈 DB 로")
    restore.add_argument("--file", help="스냅샷 경로")
    restore.set_defaults(fn=cmd_restore)

    def with_project(sub_parser):
        sub_parser.add_argument("--project", type=int, help="프로젝트 id")
        sub_parser.add_argument("--name", help="프로젝트 이름 (id 대신)")
        return sub_parser

    def with_sources(sub_parser):
        sub_parser.add_argument("--sources", required=True,
                                help="관측 파일 (projects/<slug>/sources.json)")
        return sub_parser

    def with_research_plan(sub_parser):
        """Skill 을 실제로 돌리는 명령에만 붙인다.

        `decide` 는 저장된 보고서만 보고 `revise` 는 명세를 고칠 뿐이라
        계획을 받아도 쓸 곳이 없다. 받고 무시하는 인자는 "줬는데 왜 안 되지" 를
        만든다 (task #150 리뷰 지적).
        """
        # 주지 않으면 **예전 그대로** 전부 조사한다. 계획을 빠뜨리는 것이
        # 조사를 건너뛰는 방법이 되면 안 된다 (company/research/necessity.py).
        sub_parser.add_argument(
            "--research-plan", default=None,
            help="조사 계획 (projects/<slug>/research-plan.json). 주면 "
                 "조사하지 않기로 판정한 물음의 Skill 을 돌리지 않는다")
        return sub_parser

    project = sub.add_parser("project", help="프로젝트 만들기 / 보기")
    project_sub = project.add_subparsers(dest="action")
    new = project_sub.add_parser("new", help="새 프로젝트 (IDEA 에서 시작)")
    new.add_argument("name")
    new.add_argument("--request-file", help="structured SI Project request JSON")
    new.set_defaults(fn=cmd_project_new)
    listing = project_sub.add_parser("list", help="프로젝트 목록")
    listing.set_defaults(fn=cmd_project_list)
    showing = with_project(project_sub.add_parser("show", help="한 건 상세"))
    showing.set_defaults(fn=cmd_project_show)
    planning = with_project(project_sub.add_parser(
        "plan", help="PM work plan을 기존 Harness Goal/Task로 연결"))
    planning.add_argument("--file", required=True, help="PM plan JSON")
    planning.set_defaults(fn=cmd_project_plan)
    delivering = with_project(project_sub.add_parser(
        "delivery", help="SI 납품 준비 상태를 읽기 전용으로 판정"))
    delivering.set_defaults(fn=cmd_project_delivery)

    discover = with_research_plan(with_sources(with_project(
        sub.add_parser("discover", help="OpportunityBrief 를 만든다"))))
    discover.add_argument("--inputs", required=True, help="사람 입력 파일")
    discover.set_defaults(fn=cmd_discover)

    validate = with_research_plan(with_sources(with_project(
        sub.add_parser("validate", help="ValidationReport 를 만든다"))))
    validate.set_defaults(fn=cmd_validate)

    decide = with_sources(with_project(
        sub.add_parser("decide", help="판정하고 DecisionRecord 로 남긴다")))
    decide.set_defaults(fn=cmd_decide)

    #: `--sources` 를 받지 않는다 — 헌장은 이미 저장된 보고서만 읽는다.
    experiment = with_project(sub.add_parser(
        "experiment",
        help="ExperimentCharter 를 만든다 (Founder 승인 실험의 근거)"))
    experiment.add_argument(
        "--plan", required=True,
        help="실험 계획 파일 (projects/<slug>/experiment.json)")
    experiment.set_defaults(fn=cmd_experiment)

    specify = with_research_plan(with_sources(with_project(
        sub.add_parser("specify", help="사람이 정한 features 로 ProductSpec 을 적는다"))))
    specify.add_argument("--inputs", required=True, help="사람 입력 파일")
    specify.set_defaults(fn=cmd_specify)

    revise = with_sources(with_project(
        sub.add_parser("revise", help="DesignFeedback 을 반영해 ProductSpec 개정")))
    revise.add_argument("--inputs", required=True, help="사람 입력 파일")
    revise.add_argument("--resolves", nargs="+", required=True,
                        help="반영한 DesignFeedback artifact_id")
    revise.set_defaults(fn=cmd_revise)

    design = with_project(sub.add_parser("design", help="DesignSpec 을 만든다"))
    design.add_argument("--hint", action="append", help="레퍼런스 힌트")
    design.add_argument("--references",
                        help="레퍼런스 파일 (projects/<slug>/references.json). "
                             "주면 외부 참고처가 실제로 열린다")
    design.set_defaults(fn=cmd_design)

    def with_verification(sub_parser):
        sub_parser.add_argument("--test-command", required=True,
                                dest="test_command",
                                help="이 프로젝트를 검증하는 테스트 명령")
        sub_parser.add_argument("--build-command", dest="build_command")
        sub_parser.add_argument("--regression-command", dest="regression_command")
        # unit 등급별 회귀 명령. 주지 않으면 그 등급은 full(regression)로
        # 떨어진다 - 등급이 없다고 검증이 조용히 약해지지 않는다.
        sub_parser.add_argument("--targeted-command", dest="targeted_command",
                                help="targeted 등급 unit 의 회귀 명령 "
                                     "(기본: full 로 떨어진다)")
        sub_parser.add_argument("--integration-command",
                                dest="integration_command",
                                help="integration 등급 unit 의 회귀 명령 "
                                     "(기본: full 로 떨어진다)")
        return sub_parser

    engineering = sub.add_parser(
        "engineering", help="기존 Engineering Harness 에 넣고 결과를 읽는다")
    engineering_sub = engineering.add_subparsers(dest="action")

    submit = with_verification(with_project(engineering_sub.add_parser(
        "submit", help="ProductSpec + DesignSpec 을 하네스에 적재한다")))
    submit.set_defaults(fn=cmd_engineering_submit)

    collect = with_verification(with_project(engineering_sub.add_parser(
        "collect", help="하네스 결과를 EngineeringResult 로 남긴다")))
    collect.add_argument("--run", required=True, help="engineering_run_id")
    collect.set_defaults(fn=cmd_engineering_collect)

    advance = with_project(sub.add_parser("advance", help="게이트를 거쳐 상태를 옮긴다"))
    advance.add_argument("--to", required=True, help="목표 상태")
    advance.add_argument("--note", help="전이 메모")
    advance.add_argument("--expected-state", help="읽었던 Project state")
    advance.add_argument("--expected-version", type=int,
                         help="읽었던 Project state_version")
    advance.add_argument("--request-id", help="재시도에도 동일하게 사용할 요청 ID")
    advance.set_defaults(fn=cmd_advance)

    approve = with_project(sub.add_parser("approve", help="사람 승인을 남긴다"))
    approve.add_argument("--subject", required=True,
                         help="승인 사안 (production release | scale investment | major pivot | shut down | product experiment)")
    approve.add_argument("--by", required=True, help="누가 결정했나")
    approve.add_argument("--reject", action="store_true", help="반려로 남긴다")
    approve.add_argument("--note", help="결정 메모")
    approve.set_defaults(fn=cmd_approve)

    correct = with_project(sub.add_parser("correct", help="사람이 고친 것을 남긴다"))
    correct.add_argument("--by", required=True, help="누가 고쳤나")
    correct.add_argument("--note", required=True, help="무엇을 왜 고쳤나")
    correct.add_argument("--artifact", help="관련 artifact_id")
    correct.set_defaults(fn=cmd_correct)

    report = with_project(sub.add_parser("report", help="실행 요약"))
    report.set_defaults(fn=cmd_report)

    return parser


def main(argv: list[str] | None = None) -> int:
    relax_encoding_errors()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "fn"):
        parser.print_help()
        return 2
    try:
        return args.fn(args)
    except (OSError, ValueError, sqlite3.Error,
            lifecycle.LifecycleError, RuntimeError) as exc:
        print(f"[company] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
