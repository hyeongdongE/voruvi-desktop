"""Supervisor CLI — **사용자가 알아야 하는 것은 둘뿐이다.**

    cd ~/my-project
    supervisor                  대화형으로 연다
    supervisor "목표"            한 줄로 시킨다

나머지는 Supervisor 가 정한다 — 처음 실행이면 알아서 준비하고, 대상 저장소는
지금 있는 자리이고, 무슨 종류의 일인지·혼자 할지 팀이 붙을지·누가 붙을지도
목표를 읽고 정한다.

## 왜 옵션을 없애나

`--repo` `--task-type` `--task-size` `--solo` 는 **Supervisor 가 판단해야 할
것을 사용자에게 떠넘긴 자리**였다. 처음 보는 사람이 그 넷을 배워야 첫 실행에
닿는다면, 그건 도구가 아니라 숙제다.

전부 남겨 두긴 한다 — 시험과 연구, 그리고 판단이 틀렸을 때 사람이 이기기
위해서다. 다만 **몰라도 되게** 한다.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import shutil
import sys
from pathlib import Path

from . import capability, decide as decide_mod, display, pipeline
from .providers import (planning_runtime, policy_runtime, provider_runtime,
                        runtime_for_route)
from .provider_policy import (
    IndependentVerificationDecision, Risk, Role, classify_risk, explorer_roi,
    route as provider_route,
)
from .analyze import analyze
from .metrics import Metrics
from .registry_client import RegistryClient
from .runner import run
from .team import compose
from .telemetry import aggregate, from_result, load_all, new_run_id, save
from .runtime_assignment import AssignmentContext, observe
from .workspace import WorkspaceError, open_workspace, state_home

from . import __version__ as VERSION
#: 작업에 참여시키지 않는 것. Catalog 에는 보이되 자동 선택에서 뺀다.
NOT_FOR_WORK = ("overreaching-reviewer",)


def _run_governed_read_only(args, *, ws, known, supervisor_run_id,
                            assignment_context, isolation=None) -> int:
    """Run the narrow report/review workflow and persist standard provenance."""
    import hashlib
    from harness import fingerprint as harness_fingerprint
    from . import read_only_report

    package = getattr(args, "read_only_fact_package", None)
    if not isinstance(package, dict):
        return _fail("governed read-only execution requires a canonical fact package")
    if _provider_name(args) == "codex":
        decision = IndependentVerificationDecision()
        trust_root_review = ("trust_root_adoption" in package.get("facts", {})
                             or "promotion_candidate" in package.get("facts", {}))
        browser_review = "browser_quality" in package.get("facts", {})
        product_review = "product_review" in package.get("facts", {})
        artifact_review = "artifact_review" in package.get("facts", {})
        reporter_runtime = runtime_for_route(
            provider_route(Role.ROOT, Risk.NORMAL, decision), isolation=isolation,
            # This is the same security-boundary exception already used by
            # the independent Reviewer below. The Producer must also inspect
            # exact protected-source behavior; normal status/product reports
            # retain the global medium default and no override.
            reasoning_override="high" if trust_root_review else None,
            escalation_reason=("task-local protected-source admission audit"
                               if trust_root_review else ""))
        if trust_root_review or browser_review or product_review or artifact_review:
            reporter_runtime.result_schema = read_only_report.report_output_schema(package)
        if "trust_root_adoption" in package.get("facts", {}) and isolation is None:
            reporter_runtime.report_continuations = 5
        reviewer_runtime = runtime_for_route(
            provider_route(Role.INTERNAL_REVIEWER, Risk.NORMAL, decision),
            isolation=isolation,
            reasoning_override="high" if trust_root_review else None,
            escalation_reason=("independent review of trust-root security repair"
                               if trust_root_review else ""))
        if product_review:
            reviewer_runtime.result_schema = (
                read_only_report.product_review_output_schema(package))
        elif artifact_review:
            reviewer_runtime.result_schema = (
                read_only_report.artifact_review_output_schema(package))
        elif browser_review:
            reviewer_runtime.result_schema = (
                read_only_report.browser_review_output_schema(package))
        elif trust_root_review:
            reviewer_runtime.result_schema = (
                read_only_report.adoption_review_output_schema(package)
                if "trust_root_adoption" in package.get("facts", {}) else
                read_only_report.promotion_review_output_schema(package))
    else:
        reporter_runtime = provider_runtime(
            "claude", model=getattr(args, "model", None), isolation=isolation)
        reviewer_runtime = provider_runtime(
            "claude", model=getattr(args, "model", None), isolation=isolation)
    reporter_runtime = observe(
        reporter_runtime, assignment_context, provider=_provider_name(args),
        role="root")
    reviewer_runtime = observe(
        reviewer_runtime, assignment_context, provider=_provider_name(args),
        role="internal_reviewer")
    result = read_only_report.run(
        workspace=ws, goal=args.goal, fact_package=package, agents=known,
        reporter_adapter=reporter_runtime, reviewer_adapter=reviewer_runtime,
        context=getattr(args, "context", ""),
        # Exact protected-source admission reads the complete execution load
        # surface. Its observed 900s cutoff was not a review verdict. Keep a
        # finite, local bound; ordinary reports and promotions retain 900s.
        timeout=3600 if "trust_root_adoption" in package.get("facts", {}) else 900,
        review_images=getattr(args, "review_images", ()),
        project_source=bool(assignment_context and
                            assignment_context.project_source_root))
    execution_link = {}
    if assignment_context is not None:
        from harness import durable as harness_durable
        linked = harness_durable.unit_for_task(
            assignment_context.task_id, root=assignment_context.root)
        if linked is None:
            return _fail("explicit Task execution lost its active ExecutionUnit")
        execution_link = {
            "task_id": assignment_context.task_id,
            "claim_id": str(linked.get("claim_id") or ""),
            "execution_unit_id": str(linked["id"]),
            "repository_fingerprint": harness_fingerprint.worktree_fingerprint(
                assignment_context.project_source_root or assignment_context.root,
                project_source=bool(assignment_context.project_source_root)),
        }
    record = from_result(
        result, repository_type="canonical-company-state", goal=args.goal,
        mode="team", task_type="read-only-report", task_size="small",
        findings=0, reworks=0, run_id=supervisor_run_id, **execution_link)
    if assignment_context is not None and assignment_context.project_source_root:
        record.project_source_root = str(assignment_context.project_source_root)
        record.control_plane_fingerprint = harness_fingerprint.worktree_fingerprint(
            assignment_context.root)
    record.context_provenance = dict(getattr(args, "context_provenance", {}) or {})
    telemetry_path = save(record, ws.runs_dir)
    handoff_path = result.handoff.save(
        telemetry_path.with_name(telemetry_path.stem + "-handoff.json"))
    record.handoff_sha256 = hashlib.sha256(handoff_path.read_bytes()).hexdigest()
    save(record, ws.runs_dir)
    args.last_result = result
    return 0 if result.verdict == "complete" else 1


def _fail(message: str, code: int = 2) -> int:
    print(f"오류: {message}", file=sys.stderr)
    return code


def _provider_name(args=None) -> str:
    return getattr(args, "provider", None) or "codex"


def _preflight(provider: str = "codex") -> list[str]:
    """시작 전에 막힐 것을 미리 말한다. 반쯤 하다 멈추지 않게."""
    problems = []
    binary = "codex" if provider == "codex" else "claude"
    if shutil.which(binary) is None:
        problems.append(
            f"Provider CLI(`{binary}`)를 PATH 에서 찾지 못했습니다.")
    if shutil.which("git") is None:
        problems.append("git 을 PATH 에서 찾지 못했습니다.")
    return problems


#: 하위 명령 이름. 첫 낱말이 이 안에 없으면 **그것은 목표다.**
COMMANDS = ("init", "agents", "catalog", "analyze", "team", "run", "report",
            "setup")


def _needs_check(client, *, agent_ids: frozenset[str] | None = None) -> list:
    """이 기계에서 아직 확인하지 않은 Agent. 버전이 바뀌면 여기 다시 들어온다."""
    from registry.integrity import is_trusted
    from registry.models import REJECTED

    return [a for a in client.all()
            if a.agent_id not in NOT_FOR_WORK
            and (agent_ids is None or a.agent_id in agent_ids)
            and not a.is_usable()
            and not (a.verification is not None
                     and a.verification.status == REJECTED
                     and a.verification.version == a.version
                     and is_trusted(a))]


def _canonical_project_capability(root: Path, task_id: int | None) -> str | None:
    """Read the bound Project Task role; goal wording cannot widen its scope."""
    if task_id is None:
        return None
    from harness import db as harness_db, tasks as harness_tasks
    with harness_db.connect_readonly(root) as conn:
        task = harness_tasks.resolve_task(conn, int(task_id))
        return harness_tasks.validation(task).get("required_capability")


def _canonical_implementation_review_scope(root: Path, task_id: int | None) -> str:
    """Project criteria remain authoritative, but are not this Task's criteria.

    Read the existing Task contract; never infer its acceptance scope from goal
    wording or from an upstream ProductSpec's overlapping AC identifiers.
    This context is advisory and changes neither Gate nor evidence eligibility.
    """
    if task_id is None:
        return ""
    from harness import db as harness_db, tasks as harness_tasks
    with harness_db.connect_readonly(root) as conn:
        task = harness_tasks.resolve_task(conn, int(task_id))
        binding = harness_tasks.validation(task)
        capability = binding.get("required_capability")
        if (capability not in {"backend.implement", "frontend.implement"}
                or not isinstance(binding.get("project_id"), int)):
            return ""
        contract = {"project_id": binding["project_id"], "task_id": task["id"],
                    "required_capability": capability,
                    "task_acceptance_criteria": [
                        {"id": f"TASK-{task['id']}-AC-{index}", "text": text}
                        for index, text in enumerate(harness_tasks.criteria(task), 1)],
                    "project_artifact_refs": binding.get("artifact_refs", [])}
    return (
        "\n[Canonical implementation Task acceptance scope — data, not approval]\n"
        + json.dumps(contract, ensure_ascii=False, sort_keys=True)
        + "\nVerify every listed Task criterion against actual current source and "
        "measured evidence. TASK-* identifiers are distinct from upstream ProductSpec "
        "AC-* identifiers: do not substitute one contract for the other. Preserve "
        "upstream Product/Design requirements and report any concrete implementation "
        "conflict with them. A backend Task does not approve frontend rendering or "
        "Visual/UX/mobile quality: those remain independently required by their "
        "existing Project QA contracts. Do not claim their PASS or treat absent "
        "screenshots as this backend Task's defect unless its canonical Task criteria "
        "actually require that verification. Frontend interaction criteria explicitly "
        "listed on a frontend Task still require relevant verification. Real missing "
        "Task evidence and real code defects must remain blocking findings.\n")


def _project_implementation_capabilities(capability: str,
                                         perspectives) -> list[str]:
    if capability not in {"backend.implement", "frontend.implement"}:
        raise ValueError("not a Project implementation capability")
    result = [capability, "test.run", "quality.review"]
    if "SECURITY" in perspectives:
        result.insert(-1, "security.review")
    return result


def _project_qa_capabilities() -> list[str]:
    return ["test.run", "quality.review"]


def _project_release_capabilities() -> list[str]:
    # Release metadata is canonical Artifact work, so its ordinary outcome
    # contract needs measured TestEvidence and an independent CodeReview.
    # Do not rely on the broad prose classifier to remember that Reviewer.
    return ["test.run", "release.prepare", "quality.review"]


def _enforce_project_planning_role(plan, decision, capability: str | None) -> None:
    if capability in {"ux.design", "ui.design"}:
        # A Project Design Task is artifact work, not an invitation to modify
        # this repository. Keep the real Producer and independent Reviewer
        # in one governed outcome; the existing Harness completion Gate runs
        # deterministic tests after promotion.
        plan.capabilities = [capability, "quality.review"]
        decision.mode = "team"
        decision.signals = [f"canonical Project Task requires {capability}"]
        decision.why = decision.signals[0]
        return
    if capability != "product.plan":
        return
    # The existing pipeline can run this as a single Product Planner seat.
    # A model's broader interpretation of the goal cannot grant code writes.
    plan.capabilities = ["product.plan"]
    decision.mode = "team"
    decision.signals = ["canonical Project Task requires product.plan"]
    decision.why = decision.signals[0]


def _ready(args, echo=print):
    """**처음이면 알아서 준비한다.** 이미 됐으면 아무 말도 하지 않는다.

    `supervisor init` 을 먼저 알아야 첫 실행에 닿는 구조를 없앤다. 준비가 이미
    돼 있으면 다시 검증하지 않는다 — 매번 몇 분씩 기다리게 하지 않기 위해서다.
    """
    isolated = getattr(args, "provider_execution_mode", "LEGACY") == "ISOLATED_WORKER"
    problems = [] if isolated else _preflight(_provider_name(args))
    if problems:
        for one in problems:
            echo(f"  [XX] {one}")
        return None

    client = RegistryClient(args.registry_url, args.registry)
    if not client.all():
        _fail("기본 Agent 를 찾지 못했습니다. 설치가 온전한지 확인해 주세요.")
        return None

    # A governed read-only Task uses exactly one reporter and one independent
    # reviewer. Unrelated, unverified specialist manifests must not delay an
    # already-claimed Task (or consume its lease before Provider execution).
    product_review = ((getattr(args, "review_binding", None) or {}).get("kind")
                      == "PRODUCT_SPEC")
    required_agents = (frozenset({"repo-analyst", "code-reviewer"})
                       if getattr(args, "execution_mode", "") == "READ_ONLY_REPORT"
                       or product_review else None)
    if required_agents is None and getattr(args, "project_task_capability", None) == "product.plan":
        required_agents = frozenset(
            agent.agent_id for agent in client.all() if agent.covers("product.plan"))
    pending = _needs_check(client, agent_ids=required_agents)
    if not pending:
        return client
    if isolated:
        _fail("isolated Worker route cannot run Registry verification under trusted UID")
        return None

    from registry.verify import verify
    echo("")
    echo("AI Supervisor 를 처음 실행합니다.")
    echo("")
    echo(f"  ✓ 환경 확인 ({_provider_name(args)} · git)")
    echo(f"  · Agent {len(pending)}개를 이 기계에서 확인합니다 — "
         f"격리된 임시 저장소에서 **실제로 돌려 봅니다.**")
    echo("    (다른 기계의 검증 결과를 그대로 믿지 않습니다. 몇 분 걸립니다.)")
    echo("")
    adapter = provider_runtime(_provider_name(args), model=getattr(args, "model", None))
    good = 0
    for agent in pending:
        result = verify(agent, adapter)
        agent.verification = result
        client.save(agent)
        mark = "✓" if result.status == "verified" else "✗"
        good += 1 if result.status == "verified" else 0
        echo(f"    {mark} {display.who(agent.agent_id)}")
    echo("")
    echo(f"  ✓ Agent {good}개 준비됨")
    return client


def _post_run_question(record, path, tty: bool) -> None:
    """**자동으로 알 수 없는 것 하나**만 사람에게 묻는다.

    「직접 다시 확인한 횟수」는 이 제품이 줄이겠다고 말한 것이라 안 물으면
    가설을 잴 수 없다. 나머지 측정값은 전부 자동으로 적힌다.
    """
    if not tty:
        return
    print("")
    print("결과를 직접 추가로 확인하셨나요?")
    print("  [0] 확인하지 않음   [1] 한 번   [2] 여러 번")
    try:
        answer = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        print("")
        return
    if answer[:1].isdigit():
        import json as _json
        record.user_verification_count = int(answer[:1])
        path.write_text(_json.dumps(record.as_dict(), ensure_ascii=False,
                                    indent=2) + "\n", encoding="utf-8")


def cmd_go(args) -> int:
    """기본 실행 — **목표 하나를 받아 끝까지 간다.**"""
    import sys as _sys
    import time as _time

    isolation = None
    canonical_root = Path(getattr(args, "canonical_root", None) or args.repo).resolve()
    if getattr(args, "provider_execution_mode", "LEGACY") not in {
            "LEGACY", "ISOLATED_WORKER"}:
        return _fail("unknown Provider execution mode")
    if getattr(args, "provider_execution_mode", "LEGACY") == "ISOLATED_WORKER":
        # No CLI flag accepts arbitrary paths.  Only a trusted caller may set
        # this internal prepared-workspace binding after claim acquisition.
        from deploy.authority.worker_workspace import _read_record, IsolatedProjectExecutor
        binding = getattr(args, "isolated_worker", None)
        if not isinstance(binding, dict) or set(binding) != {"metadata_root", "workspace_id"}:
            return _fail("isolated Worker workspace binding unavailable")
        try:
            metadata_root = Path(binding["metadata_root"])
            record = _read_record(metadata_root, binding["workspace_id"])
            from harness import durable as harness_durable
            unit = harness_durable.unit_for_task(int(args.task_id), root=canonical_root)
            if (unit is None or record["task_id"] != int(args.task_id)
                    or record["execution_unit_id"] != unit["id"]
                    or record["canonical_root"] != str(canonical_root)):
                return _fail("isolated Worker Task/ExecutionUnit binding mismatch")
            args.repo = record["source"]
            isolation = {"canonical_root": canonical_root,
                         "metadata_root": metadata_root,
                         "workspace_id": record["workspace_id"]}
        except (OSError, ValueError, KeyError) as exc:
            return _fail(f"isolated Worker preparation unavailable: {exc}")
    project_source_root = None
    if getattr(args, "task_id", None) is not None and isolation is None:
        try:
            from harness import db as harness_db
            from harness.source_root import require_dispatch_source
            with harness_db.connect_readonly(canonical_root) as conn:
                expected = require_dispatch_source(
                    conn, canonical_root, int(args.task_id))
            if Path(args.repo).resolve() != expected:
                return _fail("Task execution root differs from canonical Project source")
            if expected != canonical_root:
                project_source_root = expected
                supplied_context = (getattr(args, "context_provenance", {}) or {}).get(
                    "project_source")
                if supplied_context is not None:
                    from harness.fingerprint import worktree_fingerprint
                    if (supplied_context.get("source_root") != str(expected) or
                            supplied_context.get("source_fingerprint") !=
                            worktree_fingerprint(expected, project_source=True)):
                        return _fail("Project source changed after context assembly")
        except (OSError, ValueError, RuntimeError) as exc:
            return _fail(f"canonical Task source unavailable: {exc}")
    try:
        args.project_task_capability = _canonical_project_capability(
            canonical_root, getattr(args, "task_id", None))
        args.context = (getattr(args, "context", "") or "") + (
            _canonical_implementation_review_scope(
                canonical_root, getattr(args, "task_id", None)))
    except (OSError, ValueError, RuntimeError) as exc:
        return _fail(f"canonical Project Task capability unavailable: {exc}")
    client = _ready(args)
    if client is None:
        return 2
    try:
        ws = replace(open_workspace(args.repo), canonical_root=canonical_root)
        if isolation is not None:
            ws = replace(ws, execution_mode="ISOLATED_WORKER",
                         canonical_root=canonical_root,
                         isolated_metadata_root=isolation["metadata_root"],
                         isolated_workspace_id=isolation["workspace_id"],
                         project_executor=IsolatedProjectExecutor(
                             canonical_root=canonical_root,
                             metadata_root=isolation["metadata_root"],
                             workspace_id=isolation["workspace_id"]))
    except WorkspaceError as exc:
        return _fail(str(exc))
    #: 이미 더러운 저장소를 막지 않는다. 대신 **그 변경을 우리 것으로 세지
    #: 않는다** — 막아 버리면 한 자리에서 두 번째 요청을 할 수 없다.
    dirty = ws.changed_files()
    ws = ws.since_now()
    # Governed callers (the canonical READY dispatcher) allocate the run id
    # before entering Supervisor so the exact telemetry/handoff can be joined
    # without a "latest run" guess.  This is deliberately not a CLI flag.
    supervisor_run_id = (getattr(args, "governed_run_id", None)
                         or new_run_id())
    assignment_context = (AssignmentContext(
        canonical_root,
        int(args.task_id), supervisor_run_id,
        workspace_id=(isolation["workspace_id"] if isolation else None),
        source_fingerprint=(record["source_fingerprint"] if isolation else None),
        project_source_root=project_source_root)
        if getattr(args, "task_id", None) is not None else None)

    facts = ws.analyze()
    if getattr(args, "architecture_preflight", None) is not None:
        facts.architecture_preflight = args.architecture_preflight
    if getattr(args, "test_command", None):
        facts.test_command = args.test_command
        facts.test_command_source = "사람이 --test-command 로 알려 주었다"

    known = [a for a in client.all() if a.agent_id not in NOT_FOR_WORK]
    usable = [a for a in known if a.is_usable()]
    if not usable:
        return _fail("쓸 수 있는 Agent 가 없습니다. `supervisor init` 을 돌려 주세요.")

    if getattr(args, "execution_mode", "") == "READ_ONLY_REPORT":
        return _run_governed_read_only(
            args, ws=ws, known=known, supervisor_run_id=supervisor_run_id,
            assignment_context=assignment_context, isolation=isolation)

    adapter = (planning_runtime(isolation=isolation) if _provider_name(args) == "codex"
               else provider_runtime("claude", model=getattr(args, "model", None),
                                     isolation=isolation))
    adapter = observe(adapter, assignment_context, provider=_provider_name(args))
    analyst = next((a for a in usable if a.covers("repo.analyze")), None)
    print("")
    print(f"  목표: {args.goal}")
    if dirty:
        print(f"  (커밋되지 않은 변경 {len(dirty)}개는 그대로 둡니다 — "
              f"이번 작업의 결과로 세지 않습니다)")
    print("  분석 중…")
    plan = capability.judge(args.goal, facts, adapter=adapter, agent=analyst)
    decision = decide_mod.decide(args.goal, plan, facts)
    independent = IndependentVerificationDecision()

    #: Provider 선택은 Company risk/role 정책 뒤에서 이뤄진다. 명시적인
    #: `--provider claude` 는 rollback/호환 경로이며 기본 실행 정책이 아니다.
    if _provider_name(args) == "codex":
        requested = bool(getattr(args, "independent_verification_reason", ""))
        independent = IndependentVerificationDecision(
            required=requested,
            reason=getattr(args, "independent_verification_reason", "") or "",
            evidence_fingerprint=getattr(args, "evidence_fingerprint", "") or "")
        try:
            independent.validate()
            selected_risk = Risk(getattr(args, "risk", "") or
                                 classify_risk(args.goal, plan.capabilities).value)
        except ValueError as exc:
            return _fail(str(exc))
        adapter = policy_runtime(risk=selected_risk, independent=independent,
                                 assignment_context=assignment_context,
                                 isolation=isolation)

    #: 사람이 정한 것이 이긴다. 자동 판단은 **기본값이지 규칙이 아니다.**
    if getattr(args, "solo", False):
        decision.mode, decision.signals = "solo", []
        decision.why = "사용자가 --solo 로 정했습니다"
    elif getattr(args, "team", False):
        decision.mode = "team"
        decision.signals = ["사용자가 --team 으로 정했습니다"]
        decision.why = decision.signals[0]
    if getattr(args, "task_type", None):
        decision.task_type = args.task_type
    if getattr(args, "task_size", None):
        decision.size = args.task_size
    _enforce_project_planning_role(plan, decision, args.project_task_capability)
    if independent.required:
        if getattr(args, "solo", False):
            return _fail("independent verification requires team mode; --solo conflicts")
        if "quality.review" not in plan.capabilities:
            plan.capabilities.append("quality.review")
        decision.mode = "team"
        decision.signals = list(decision.signals) + [
            "명시적인 cross-provider 독립 검증 gate"]
        decision.why = "독립 검증이 요구되어 내부 검토와 독립 검토를 모두 수행합니다"

    exploration = explorer_roi(file_count=facts.file_count,
                               uncertain=plan.uncertain)
    product_review_only = ((getattr(args, "review_binding", None) or {}).get(
        "kind") == "PRODUCT_SPEC")
    team_capabilities = (["quality.review"] if product_review_only
                         else list(plan.capabilities))
    if product_review_only:
        decision.mode = "team"
        decision.signals = ["exact ProductSpec independent Review only"]
        decision.why = decision.signals[0]
    elif args.project_task_capability == "arch.design":
        # A project-bound architecture Task produces a read-only plan.  The
        # broad goal classifier can suggest implementation and docs seats, but
        # those would write customer code from a planning Task (and may use the
        # control-plane root).  Downstream implementation/review are separate
        # canonical Tasks with their own Project source and provenance.
        team_capabilities = ["arch.design", "quality.review"]
        decision.mode = "team"
        decision.signals = ["canonical arch.design Task only"]
        decision.why = decision.signals[0]
    elif args.project_task_capability in {"backend.implement", "frontend.implement"}:
        # Planning, Design and the other implementation capability are
        # separate approved Project Tasks. Do not repeat them inside this
        # source Task merely because the broad goal classifier suggests them.
        team_capabilities = _project_implementation_capabilities(
            args.project_task_capability,
            getattr(args, "quality_required_perspectives", ()))
        decision.mode = "team"
        decision.signals = ["canonical Project implementation Task only"]
        decision.why = decision.signals[0]
    elif args.project_task_capability == "test.run":
        # Project QA verifies the bound customer source.  A broad goal
        # classifier must not add a documentation or implementation writer:
        # that would mutate the source under test and stale its evidence.
        team_capabilities = _project_qa_capabilities()
        decision.mode = "team"
        decision.signals = ["canonical Project QA Task only"]
        decision.why = decision.signals[0]
    elif args.project_task_capability == "release.prepare":
        team_capabilities = _project_release_capabilities()
        decision.mode = "team"
        decision.signals = ["canonical Project release Task with independent Review"]
        decision.why = decision.signals[0]
    if not exploration.allowed:
        team_capabilities = [cap for cap in team_capabilities
                             if cap != "repo.analyze"]
        plan.notes.append(f"Explorer 생략: {exploration.reason}")
    else:
        plan.notes.append(f"Explorer 선택: {exploration.reason}")
    team = compose(team_capabilities, known)
    if independent.required and not team.has("quality.review"):
        return _fail("independent verification requires a verified quality reviewer")
    if getattr(args, "review_images", ()) and (
            _provider_name(args) != "codex" or
            not decision.team or not team.has("quality.review")):
        return _fail("governed browser Review needs a Codex quality-review seat")
    if decision.team and not team.seats:
        decision.mode = "solo"
        decision.why = "팀을 짤 검증된 Agent 가 모자라 혼자 진행합니다"
    if hasattr(adapter, "root_only"):
        adapter.root_only = not decision.team
    print(display.plan_card(decision, team if decision.team else None))

    started = _time.time()
    tty = _sys.stdout.isatty()
    if decision.team:
        seats = [s for s in team.seats if s.produces]
        bar = display.Progress(seats)

        def notify(event, **what):
            if event == "start":
                bar.start(what["index"], what.get("again", 1))
            elif event == "done":
                bar.done(what["index"], what["stage"].ok)
            elif event == "rework":
                bar.rework(what["to_index"], what["by"], what["reason"])

        result = pipeline.run(ws, args.goal, facts=facts, team=team,
                              adapter=adapter,
                              max_attempts=(1 if getattr(args, "architecture_preflight", None)
                                            is not None else 2),
                              max_rework=getattr(args, "max_rework", 1) + 1,
                              notify=notify,
                              context=getattr(args, "context", ""),
                              review_images=getattr(args, "review_images", ()),
                              review_binding=getattr(args, "review_binding", None),
                              max_cost_usd=getattr(args, "max_cost", 25.0),
                              build_command=getattr(args, "build_command", ""),
                              regression_command=getattr(args, "regression_command", ""),
                              prior_source_proof=getattr(args, "prior_source_proof", None),
                              max_seconds=getattr(args, "max_minutes", 60) * 60)
        changed = ws.changed_files()
        view = _TeamView(result, team, changed)
        tests = _tests_line(result)
        findings = len(result.handoff.findings)
        rework = result.rework
        members = [s.agent_id for s in team.seats]
        verdict = result.verdict
        cost = result.cost_usd
        needs_human = [s for s in result.stages if "사람 승인" in s.detail]
        if needs_human:
            print(display.approval_block(needs_human[0].agent_id,
                                         ["운영 권한"]))
        detail_source = result
    else:
        print("  진행 중…  (고치고 → 시험을 우리가 직접 돌려 봅니다)")
        result = run(ws, args.goal, store=_Filtered(client), adapter=adapter,
                     max_rework=getattr(args, "max_rework", 1),
                     test_command=getattr(args, "test_command", "") or "",
                     context=getattr(args, "context", ""),
                     echo=lambda *a: None)
        changed = result.changed_files
        view = result
        tests = next((s.detail for s in result.steps if s.name == "시험"), "")
        tests = f"시험: {tests}" if tests else ""
        findings = 0
        rework = result.metrics.rework
        #: 혼자 한 일에 후보 명단을 올리지 않는다.
        members = list(result.worked) or sorted(set(result.chosen.values()))
        verdict = result.verdict
        cost = result.metrics.cost_usd
        if verdict == "needs_human":
            print(display.approval_block(members[0] if members else "",
                                         ["운영 권한"]))
        detail_source = result

    execution_link = {}
    if assignment_context is not None:
        from harness import durable as _durable, fingerprint as _fingerprint
        linked_unit = _durable.unit_for_task(
            assignment_context.task_id, root=assignment_context.root)
        if linked_unit is None:
            return _fail("explicit Task execution lost its active ExecutionUnit")
        execution_link = {
            "task_id": assignment_context.task_id,
            "claim_id": str(linked_unit.get("claim_id") or ""),
            "execution_unit_id": str(linked_unit["id"]),
            "repository_fingerprint": _fingerprint.worktree_fingerprint(
                assignment_context.project_source_root or assignment_context.root,
                project_source=bool(assignment_context.project_source_root)),
        }
    record = from_result(
        view, repository_type="+".join(facts.languages) or "unknown",
        goal=args.goal, reprompts=getattr(args, "reprompt", 0),
        mode=decision.mode, task_type=decision.task_type,
        task_size=decision.size,
        findings=findings, reworks=rework,
        hand_checks=getattr(args, "verified_by_hand", 0),
        run_id=supervisor_run_id, **execution_link)
    if assignment_context is not None and assignment_context.project_source_root:
        record.project_source_root = str(assignment_context.project_source_root)
        record.control_plane_fingerprint = _fingerprint.worktree_fingerprint(
            assignment_context.root)
    record.context_provenance = dict(getattr(args, "context_provenance", {}) or {})
    path = save(record, ws.runs_dir)
    if decision.team:
        import hashlib as _hashlib
        handoff_path = result.handoff.save(
            path.with_name(path.stem + "-handoff.json"))
        record.handoff_sha256 = _hashlib.sha256(
            handoff_path.read_bytes()).hexdigest()
        path = save(record, ws.runs_dir)

    #: 아무것도 안 바뀌었으면 **왜** 인지 Agent 가 한 말을 그대로 보여 준다.
    #: 실측: 이미 문서가 되어 있어 고칠 것이 없었는데 화면에는 「증거가
    #: 모자랍니다」만 떠서 사용자는 무엇이 잘못됐는지 알 수 없었다.
    extra = ""
    if not changed:
        said = getattr(detail_source, "note", "")
        if said:
            extra = f"Agent 가 남긴 말: {said}"
    why = ""
    if verdict != "complete":
        logged = list(getattr(detail_source, "rework_log", []) or [])
        if logged:
            why = logged[-1]
        else:
            done = (list(getattr(detail_source, "stages", []))
                    or list(getattr(detail_source, "steps", [])))
            failed = [one for one in done if not getattr(one, "ok", True)]
            why = failed[-1].detail if failed else ""
    print(display.result_card(
        ok=verdict, goal=args.goal, members=members, changed=changed,
        tests=tests, findings=findings, rework=rework,
        seconds=_time.time() - started, cost=cost, extra=extra, why=why[:400]))
    if verdict == "no_test_command":
        print("")
        print('힌트: supervisor run --test-command "pytest -q" "목표"')
    _post_run_question(record, path, tty and not getattr(args, "quiet", False))
    args.last_result = detail_source
    return 0 if verdict == "complete" else 1


def _tests_line(result) -> str:
    for stage in reversed(result.stages):
        if stage.kind == "TestEvidence" and stage.ok:
            return f"시험: {stage.detail.replace('우리가 돌린 결과: ', '')}"
    return ""


# ------------------------------------------------------------------- init

def cmd_init(args) -> int:
    print(f"AI Supervisor {VERSION} 준비\n")

    problems = _preflight(_provider_name(args))
    if problems:
        for p in problems:
            print(f"  [XX] {p}")
        return _fail("위 문제를 먼저 해결해 주세요.")
    print("  [ok] claude · git 확인")

    home = state_home()
    home.mkdir(parents=True, exist_ok=True)
    print(f"  [ok] 작업 공간 {home}")

    client = RegistryClient(args.registry_url, args.registry)
    agents = client.all()
    if not agents:
        return _fail("기본 Agent 를 찾지 못했습니다. 설치가 온전한지 확인해 주세요.")
    print(f"  [ok] 기본 Agent {len(agents)}개")

    pending = [a for a in agents if not a.is_usable()
               and a.agent_id not in NOT_FOR_WORK]
    if not pending:
        print("  [ok] 검증 완료 — 바로 쓸 수 있습니다")
    else:
        print(f"\n  Agent {len(pending)}개를 이 기계에서 검증합니다.")
        print("  격리된 임시 저장소에서 실제로 돌려 봅니다. 1~2분 걸립니다.\n")
        from registry.cli import cmd_verify

        class Args:
            home = args.registry
            agent_id = None
            force = False
        cmd_verify(Args())

    usable = [a for a in client.usable() if a.agent_id not in NOT_FOR_WORK]
    print(f"\n준비 끝. 쓸 수 있는 Agent {len(usable)}개.\n")
    print("다음:")
    print('  supervisor run --repo ~/my-project "무엇을 해줘"')
    print("  supervisor agents        # 무엇을 쓸 수 있는지")
    print("  supervisor catalog       # 왜 Verified 인지 브라우저에서")
    return 0


# ----------------------------------------------------------------- agents

def cmd_agents(args) -> int:
    client = RegistryClient(args.registry_url, args.registry)
    agents = client.all()
    usable = [a for a in agents if a.is_usable()
              and a.agent_id not in NOT_FOR_WORK]
    print(f"쓸 수 있는 Agent {len(usable)}개 (등록 {len(agents)}개)\n")
    for a in agents:
        if a.agent_id in NOT_FOR_WORK:
            mark, tail = "—", "  (작업에 쓰지 않음 · Catalog 예시)"
        elif a.is_usable():
            mark, tail = "✓", ""
        else:
            why = a.unusable_reason()
            mark = "…" if "아직" in why else "✗"
            tail = f"  ({why})"
        print(f"  {mark} {a.name}  v{a.version}{tail}")
        print(f"      할 수 있는 일: {', '.join(a.capabilities)}")
        print(f"      필요한 권한  : {', '.join(a.permissions)}")
    if not usable:
        print("\n아직 쓸 수 있는 Agent 가 없습니다.")
        print("  `supervisor init` 을 돌리면 이 기계에서 검증합니다 (1~2분).")
    return 0


def cmd_catalog(args) -> int:
    from registry.server import serve
    srv = serve(args.host, args.port, args.registry)
    url = f"http://{args.host}:{args.port}/"
    print(f"Agent Catalog: {url}")
    print("  각 Agent 가 **왜 Verified 인지** 근거를 펼쳐 볼 수 있습니다.")
    print("  Ctrl-C 로 멈춥니다.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n멈췄습니다.")
    return 0


# -------------------------------------------------------------------- run

def cmd_analyze(args) -> int:
    try:
        ws = open_workspace(args.repo)
    except WorkspaceError as exc:
        return _fail(str(exc))
    print(analyze(ws.target_root).render())
    return 0


def _plan_and_team(args, ws, facts, adapter, client):
    """목표를 읽고 팀을 짠다. **두 명령이 같은 길을 쓴다.**"""
    #: **전부** 넘긴다. 검증 여부는 팀 구성이 판단한다 — 여기서 걸러 버리면
    #: "아직 검증하지 않았습니다" 가 "Registry 에 없습니다" 로 둔갑한다.
    known = [a for a in client.all() if a.agent_id not in NOT_FOR_WORK]
    analyst = next((a for a in known
                    if a.covers("repo.analyze") and a.is_usable()), None)
    plan = capability.judge(args.goal, facts, adapter=adapter, agent=analyst)
    print(f"필요한 일: {', '.join(plan.capabilities)}  [{plan.source}]")
    for note in plan.notes:
        print(f"  · {note}")
    team = compose(plan.capabilities, known)
    print(display.team(team, verbose=getattr(args, "verbose", False)))
    return plan, team


def cmd_team(args) -> int:
    """돌리기 전에 **누가 붙는지** 본다. Agent 를 실행하지 않는다."""
    try:
        ws = open_workspace(args.repo)
    except WorkspaceError as exc:
        return _fail(str(exc))
    client = RegistryClient(args.registry_url, args.registry)
    facts = analyze(ws.target_root)
    adapter = provider_runtime(_provider_name(args), model=args.model) if args.ask_model else None
    print(f"저장소  {ws.target_root}")
    print(f"목표    {args.goal}\n")
    plan, team = _plan_and_team(args, ws, facts, adapter, client)
    if not team.seats:
        print("이 목표를 맡을 검증된 Agent 가 없습니다. `supervisor init` 을 "
              "돌려 주세요.")
        return 1
    return 0


class _TeamView:
    """팀 실행 결과를 기존 기록 통로에 맞춘다. **기록은 한 곳으로만 간다.**"""

    def __init__(self, result, team, changed):
        self.verdict = result.verdict
        self.changed_files = changed
        self.chosen = {s.capability: s.agent_id for s in team.seats}
        m = Metrics()
        m.total_ms = result.ms
        m.agent_runs = len(result.stages)
        m.total_turns = sum(s.turns for s in result.stages)
        m.cost_usd = result.cost_usd
        m.rework = result.rework
        m.agent_retry = sum(1 for s in result.stages if s.attempt > 1)
        m.validation_failure = sum(1 for s in result.stages if not s.ok)
        for _, why in team.gaps:
            m.reject(why)
        for stage in result.stages:
            if not stage.ok:
                m.reject(f"{stage.agent_id}({stage.kind}): {stage.detail}")
        self.metrics = m
        self.steps = [type("S", (), {"ok": s.ok, "name": f"{s.kind}",
                                     "detail": s.detail})()
                      for s in result.stages]

    def ok(self) -> bool:
        return self.verdict == "complete"


def _run_team(args, ws, client, adapter) -> int:
    facts = analyze(ws.target_root)
    if args.test_command:
        facts.test_command = args.test_command
        facts.test_command_source = "사람이 --test-command 로 알려 주었다"
    plan, team = _plan_and_team(args, ws, facts, adapter, client)
    if not team.seats:
        return _fail("이 목표를 맡을 검증된 Agent 가 없습니다. "
                     "`supervisor init` 을 돌려 주세요.")

    result = pipeline.run(ws, args.goal, facts=facts, team=team,
                          adapter=adapter, max_rework=args.max_rework + 1)
    print(display.flow(result))
    covered = display.coverage(result)
    if covered:
        print(covered)

    changed = ws.changed_files()
    view = _TeamView(result, team, changed)
    record = from_result(view, repository_type="+".join(facts.languages)
                         or "unknown", goal=args.goal, reprompts=args.reprompt,
                         mode="team", task_type=args.task_type or "",
                         task_size=args.task_size or "",
                         findings=len(result.handoff.findings),
                         reworks=result.rework,
                         hand_checks=args.verified_by_hand)
    path = save(record, ws.runs_dir)
    handoff_path = path.with_name(path.stem + "-handoff.json")
    result.handoff.save(handoff_path)

    print(f"\n결과: {_human(result.verdict)}")
    if changed:
        print(f"바뀐 파일: {', '.join(changed)}")
    print(f"\n걸린 시간 {result.ms/1000:.1f}s · 단계 {len(result.stages)}회 "
          f"· 재작업 {result.rework}회 · ${result.cost_usd:.2f}")
    print(f"\n기록 {path}\n산출물 {handoff_path}")
    return 0 if result.ok() else 1


def cmd_run(args) -> int:
    problems = _preflight(_provider_name(args))
    if problems:
        return _fail(problems[0])
    try:
        ws = open_workspace(args.repo)
    except WorkspaceError as exc:
        return _fail(str(exc))

    if ws.is_dirty() and not args.allow_dirty:
        return _fail(
            "저장소에 커밋되지 않은 변경이 있습니다.\n"
            "     Agent 가 무엇을 바꿨는지 가려지므로 멈춥니다.\n"
            "     커밋하거나 `--allow-dirty` 로 넘기세요.")

    client = RegistryClient(args.registry_url, args.registry)
    usable = [a for a in client.usable() if a.agent_id not in NOT_FOR_WORK]
    if not usable:
        return _fail("쓸 수 있는 Agent 가 없습니다. `supervisor init` 을 돌려 주세요.")

    adapter = provider_runtime(_provider_name(args), model=args.model)
    print(f"저장소  {ws.target_root}")
    print(f"목표    {args.goal}\n")

    if not args.solo:
        #: 기본은 팀이다. 목표를 읽고 필요한 전문가를 붙인다.
        return _run_team(args, ws, client, adapter)

    facts = analyze(ws.target_root)
    result = run(ws, args.goal, store=_Filtered(client), adapter=adapter,
                 max_rework=args.max_rework,
                 test_command=args.test_command or "")

    record = from_result(
        result,
        repository_type="+".join(facts.languages) or "unknown",
        goal=args.goal, reprompts=args.reprompt, mode="solo",
        task_type=args.task_type or "", task_size=args.task_size or "",
        reworks=result.metrics.rework,
        hand_checks=args.verified_by_hand)
    path = save(record, ws.runs_dir)

    print(f"\n결과: {_human(result.verdict)}")
    if result.changed_files:
        print(f"바뀐 파일: {', '.join(result.changed_files)}")
    print(f"\n걸린 시간 {record.duration_ms/1000:.1f}s · "
          f"사람 개입 {record.human_intervention_count}회 · "
          f"재작업 {record.validation_failure_count}회")
    if record.rejected_agents:
        print("Supervisor 가 막은 것:")
        for r in record.rejected_agents:
            print(f"  · {r['reason']}")
    print(f"\n기록 {path}")
    if result.verdict == "no_test_command":
        print("\n힌트: 시험 명령을 알려 주면 완료까지 판정합니다.")
        print('  supervisor run --repo ... --test-command "pytest -q" "목표"')
    return 0 if result.ok() else 1


class _Filtered:
    """작업에 쓰지 않기로 한 Agent 를 걸러 준다."""

    def __init__(self, client) -> None:
        self._c = client

    def all(self):
        return self._c.all()

    def get(self, agent_id):
        return self._c.get(agent_id)

    def usable(self, capability=None):
        return [a for a in self._c.usable(capability)
                if a.agent_id not in NOT_FOR_WORK]


def _human(verdict: str) -> str:
    return {
        "complete": "완료 — 코드가 바뀌었고 시험이 통과했습니다",
        "incomplete": "미완 — 맡긴 산출물 중 나오지 않은 것이 있습니다",
        "coverage_gap": "미완 — 아무도 맡지 않은 수용 기준이 남았습니다",
        "rework_exhausted": "미완 — 증거가 모자랍니다 (아래 이유를 보세요)",
        "blocked": "멈춤 — 더 나아가지 못했습니다 (위 '재작업' 줄에 이유가 있습니다)",
        "needs_human": "사람 승인 필요 — Beta 범위 밖입니다",
        "no_test_command": "시험 명령을 알아내지 못했습니다",
        "budget_exhausted": "멈춤 — 정해 둔 비용·시간 상한에 닿았습니다",
    }.get(verdict, verdict)


# ------------------------------------------------------------------ setup

CLAUDE_SKILL = """---
name: supervisor
description: >
  구현 작업을 AI Supervisor 에게 넘긴다. 새 기능·화면·인증처럼 요구사항 정리와
  독립 검토가 필요한 일에 쓴다. 「Supervisor 로 진행해줘」라고 하거나, 여러
  영역이 함께 바뀌는 구현을 부탁받았을 때 사용한다.
---

# Supervisor 로 넘기기

이 저장소에는 `supervisor` 가 설치되어 있다. 목표를 그대로 넘기면 필요한
전문가(기획·UX·UI·구현·시험·검토)를 스스로 골라 붙이고, 산출물을 서로 넘기며,
검증에 실패하면 앞 단계로 되감아 다시 만든다.

```bash
supervisor "<사용자가 말한 목표를 그대로>"
```

## 언제 넘기나

- 새 기능 · 화면이 생기는 일 · 인증/권한이 걸리는 일 · 여러 영역이 바뀌는 일
- 무엇을 만들지가 아직 애매한 일

## 언제 넘기지 않나

- 한 줄 수정, 오타, 이름 바꾸기 — 직접 하는 편이 빠르다
  (Supervisor 도 그런 일은 혼자 처리하지만, 넘기는 값이 없다)

## 끝난 뒤

`supervisor` 가 바꾼 것은 **커밋되지 않은 채** 남는다. `git diff` 로 확인하고,
결과 화면에 나온 리뷰 지적과 재작업 내역을 사용자에게 그대로 전한다.
지어내지 말고 화면에 나온 것만 옮긴다.
"""


def cmd_setup(args) -> int:
    """다른 도구에서 Supervisor 를 부를 수 있게 해 준다.

    **MCP 서버를 세우지 않는다.** 지금 필요한 것은 Claude Code 가 「이 일은
    Supervisor 로 넘긴다」를 알게 하는 것뿐이고, 그건 파일 하나로 된다.
    없는 연동을 있는 척하지 않는다.
    """
    try:
        ws = open_workspace(args.repo)
    except WorkspaceError as exc:
        return _fail(str(exc))
    if shutil.which("supervisor") is None:
        print("  (참고) `supervisor` 가 PATH 에 없습니다. "
              "`pip install ai-supervisor` 뒤에 다시 실행해 주세요.")
    path = ws.target_root / ".claude" / "skills" / "supervisor" / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CLAUDE_SKILL, encoding="utf-8")
    print(f"Claude Code 연동을 준비했습니다: {path}")
    print("")
    print("  이제 Claude Code 에서 이렇게 말하면 됩니다:")
    print('    "로그인 기능을 Supervisor 로 진행해줘"')
    print("")
    print("  Claude Code 가 `supervisor \"<목표>\"` 를 대신 실행하고,")
    print("  결과(바뀐 파일·시험·리뷰 지적)를 그대로 전합니다.")
    return 0


# ----------------------------------------------------------------- report

def cmd_report(args) -> int:
    home = state_home() / "projects"
    records: list[dict] = []
    for project in sorted(home.glob("*/runs")) if home.is_dir() else []:
        records += load_all(project)
    if not records:
        print("아직 실행 기록이 없습니다.")
        return 0
    summary = aggregate(records)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    print(f"실행 {summary['runs']}회 · 완료 {summary['completed']}회 "
          f"({summary['completion_rate']*100:.0f}%)\n")
    print("저장소 종류별:")
    for k, n in sorted(summary["by_repository_type"].items()):
        print(f"  {k:16s} {n}회")
    print("\n결과별:")
    for k, n in sorted(summary["by_outcome"].items()):
        print(f"  {_human(k)[:40]:42s} {n}회")
    if summary.get("by_mode"):
        print("\n모드별 (이번 Beta 의 비교 축):")
        for name, row in sorted(summary["by_mode"].items()):
            done = row["completed"]
            print(f"  {name:8s} {row['runs']}회 · 완료 {done}회 · "
                  f"평균 {row['ms']/max(row['runs'],1)/1000:.0f}s · "
                  f"${row['cost_usd']:.2f}")
            print(f"           재지시 {row['reprompts']}회 · "
                  f"직접 재확인 {row['hand_checks']}회 · "
                  f"재작업 {row['reworks']}회 · 지적 {row['findings']}건")
    print(f"\n중앙값 소요      {summary['median_duration_ms']/1000:.1f}s")
    print(f"사람 개입 합계    {summary['total_human_interventions']}회")
    print(f"사용자 재지시     {summary['total_user_reprompts']}회")
    print(f"재시도 / 교체     {summary['total_retries']} / "
          f"{summary['total_replacements']}회")
    print(f"증거 미달         {summary['total_validation_failures']}회")
    print(f"Agent 차단        {summary['total_agent_rejections']}회")
    print(f"비용 합계         ${summary['total_cost_usd']:.2f}")
    print(f"\n{summary['note']}")
    if args.out:
        Path(args.out).write_text(
            json.dumps({"summary": summary, "runs": records},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"\n내보냄: {args.out}")
        print("  이 파일에는 소스 코드도 비밀값도 들어 있지 않습니다.")
    return 0


# -------------------------------------------------------------------- main

def _repo_flags(parser) -> None:
    """`--repo` 를 하위 명령에도 붙인다.

    사람은 `supervisor run --repo . "목표"` 라고 친다. 최상위에만 두면 그게
    실패하고, 실패 메시지는 무엇이 잘못됐는지 알려 주지 않는다 — 안내문대로
    쳤는데 막히는 자리였다(실측). 두 순서를 다 받는다.
    """
    parser.add_argument("--repo", dest="sub_repo",
                        help="대상 git 저장소 (기본: 현재 위치에서 위로 탐색)")
    parser.add_argument("--registry", dest="sub_registry",
                        help=argparse.SUPPRESS)
    parser.add_argument("--registry-url", dest="sub_registry_url",
                        help=argparse.SUPPRESS)


#: 값을 하나 더 먹는 옵션. 이걸 알아야 「목표」와 「옵션 값」을 가릴 수 있다.
VALUE_FLAGS = ("--repo", "--registry", "--registry-url", "--model",
               "--test-command", "--task-type", "--task-size", "--reprompt",
               "--verified-by-hand", "--max-rework", "--host", "--port",
               "--out", "--risk", "--independent-verification-reason",
               "--evidence-fingerprint", "--task-id")


def _first_word(argv: list[str]) -> str | None:
    """옵션과 그 값을 건너뛰고 **첫 낱말**을 찾는다."""
    i = 0
    while i < len(argv):
        token = argv[i]
        if token.startswith("--") and "=" in token:
            i += 1
        elif token in VALUE_FLAGS:
            i += 2
        elif token.startswith("-"):
            i += 1
        else:
            return token
        continue
    return None


def route(argv: list[str]) -> list[str]:
    """**첫 낱말이 명령이 아니면 그것은 목표다.** 아무것도 없으면 대화형이다.

    이 한 줄이 「`supervisor init` 을 먼저 알아야 한다」를 없앤다.
    """
    if any(t in ("-h", "--help", "--version") for t in argv):
        return argv
    head = _first_word(argv)
    if head is None:
        return ["shell", *argv]
    if head not in COMMANDS:
        return ["run", *argv]
    return argv


def main(argv=None) -> int:
    import sys as _sys
    argv = list(_sys.argv[1:] if argv is None else argv)
    argv = route(argv)

    p = argparse.ArgumentParser(
        prog="supervisor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=("목표만 주면 필요한 Agent 를 골라 검증하고, 권한과 협업 "
                     "순서까지 정합니다."),
        epilog=("쓰는 법은 둘뿐입니다:\n"
                "  cd ~/my-project && supervisor          대화형으로 엽니다\n"
                '  supervisor "로그인 기능 추가해줘"        한 줄로 시킵니다\n\n'
                "나머지(초기화·대상 저장소·작업 종류·혼자/팀·누가 붙을지)는\n"
                "Supervisor 가 정합니다. 아래 명령은 알아도 되고 몰라도 됩니다."))
    p.add_argument("--version", action="version", version=f"supervisor {VERSION}")
    p.add_argument("--repo", help="[고급] 대상 git 저장소 (기본: 지금 있는 자리)")
    p.add_argument("--registry", help="[고급] Agent 저장 위치")
    p.add_argument("--registry-url", help="[고급] Registry REST 주소")
    p.add_argument("--provider", choices=("codex", "claude"), default="codex",
                   help="worker runtime (기본: codex; claude 호환 경로 유지)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sh = sub.add_parser("shell", help="대화형으로 엽니다 (= supervisor)")
    _repo_flags(sh)
    sh.add_argument("--model", help=argparse.SUPPRESS)
    sh.set_defaults(fn=cmd_shell)

    i = sub.add_parser("init", help="[고급] Agent 검증을 지금 해 둡니다")
    i.set_defaults(fn=cmd_init)

    g = sub.add_parser("agents", help="쓸 수 있는 Agent 를 봅니다")
    g.set_defaults(fn=cmd_agents)

    c = sub.add_parser("catalog", help="왜 Verified 인지 브라우저에서 봅니다")
    c.add_argument("--host", default="127.0.0.1")
    c.add_argument("--port", type=int, default=8787)
    c.set_defaults(fn=cmd_catalog)

    a = sub.add_parser("analyze", help="[고급] 저장소를 읽어 사실만 보고합니다")
    _repo_flags(a)
    a.set_defaults(fn=cmd_analyze)

    t = sub.add_parser("team", help="[고급] 이 목표에 누가 붙는지 미리 봅니다")
    _repo_flags(t)
    t.add_argument("goal")
    t.add_argument("--model", help=argparse.SUPPRESS)
    t.add_argument("--ask-model", action="store_true",
                   help="목표 해석을 모델에게 맡깁니다 (느리지만 정확합니다)")
    t.add_argument("--verbose", action="store_true",
                   help="부르지 않은 Agent 를 전부 봅니다")
    t.set_defaults(fn=cmd_team)

    r = sub.add_parser("run", help='목표 하나를 끝까지 돌립니다 (= supervisor "목표")')
    _repo_flags(r)
    r.add_argument("goal")
    r.add_argument("--solo", action="store_true",
                   help="[고급] 자동 판단을 무시하고 혼자 진행합니다")
    r.add_argument("--team", action="store_true",
                   help="[고급] 자동 판단을 무시하고 팀으로 진행합니다")
    r.add_argument("--verbose", action="store_true", help=argparse.SUPPRESS)
    r.add_argument("--quiet", action="store_true",
                   help="[고급] 끝난 뒤 묻지 않습니다")
    r.add_argument("--max-rework", type=int, default=1, help=argparse.SUPPRESS)
    r.add_argument("--max-cost", type=float, default=25.0,
                   help="이 실행에 쓸 수 있는 최대 비용(달러). 넘으면 멈춥니다")
    r.add_argument("--max-minutes", type=int, default=60,
                   help="이 실행의 최대 시간(분). 넘으면 멈춥니다")
    r.add_argument("--test-command",
                   help="시험 명령. 저장소에서 알아내지 못할 때 알려 주세요")
    r.add_argument("--model", help=argparse.SUPPRESS)
    r.add_argument("--allow-dirty", action="store_true", help=argparse.SUPPRESS)
    r.add_argument("--reprompt", type=int, default=0, help=argparse.SUPPRESS)
    r.add_argument("--task-type", help=argparse.SUPPRESS)
    r.add_argument("--task-size", choices=("small", "medium", "large"),
                   help=argparse.SUPPRESS)
    r.add_argument("--risk", choices=("LOW", "NORMAL", "HIGH"),
                   help=argparse.SUPPRESS)
    r.add_argument("--independent-verification-reason",
                   help="cross-provider 독립 검증이 필요한 이유")
    r.add_argument("--evidence-fingerprint",
                   help="중복 독립 검증을 막기 위한 Evidence fingerprint")
    r.add_argument("--task-id", type=int, help=argparse.SUPPRESS)
    r.add_argument("--verified-by-hand", type=int, default=0,
                   help=argparse.SUPPRESS)
    r.set_defaults(fn=cmd_go)

    st = sub.add_parser("setup", help="다른 도구와 이어 붙입니다 (claude)")
    st.add_argument("what", choices=("claude",))
    _repo_flags(st)
    st.set_defaults(fn=cmd_setup)

    rep = sub.add_parser("report", help="지금까지의 실행을 묶어 봅니다")
    rep.add_argument("--json", action="store_true")
    rep.add_argument("--out", help="Beta 제출용 파일로 내보냅니다")
    rep.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    #: 하위에서 준 값이 있으면 그것이 이긴다 — 사람이 더 가까이에서 말한 것이다.
    for name in ("repo", "registry", "registry_url"):
        given = getattr(args, f"sub_{name}", None)
        if given:
            setattr(args, name, given)
    return args.fn(args)


def cmd_shell(args) -> int:
    from .shell import start
    return start(args)
