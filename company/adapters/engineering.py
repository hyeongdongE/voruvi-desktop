"""Engineering Adapter — Company 와 기존 Engineering Harness 사이의 유일한 이음매.

    ProductSpec + DesignSpec
            │
            ▼   build_request()      Company 어휘 -> Engineering 어휘
    EngineeringRequest (goal title + task 계획)
            │
            ▼   Runner.submit()      기존 Harness 에 적재
    engineering_run_id
            │
            ▼   Runner.collect()     Harness 상태를 읽는다
    RunOutcome
            │
            ▼   collect()            Engineering 어휘 -> Company 어휘
    EngineeringResult artifact  ->  Company Gate / State

## 무엇이 Engineering task 가 되는가 — 번역 계약

세 가지 입력이 먼저 `company/planning` 의 Requirement 가 된다. "무엇이
참이어야 하는가"의 목록이고, 하나도 빠지면 안 되는 쪽이다.

    ProductSpec.acceptance_criteria[i]  ->  requirement `c{i}`  (i 는 1부터)
    DesignSpec.screen_specs[n]          ->  requirement `s-<screen_id>`
    DesignSpec.user_flows[n]            ->  requirement `f-<flow_id>`

task 는 requirement 가 아니라 **ExecutionUnit** 하나당 하나다. 같은
capability(feature)의 같은 종류 요구들이 unit 하나에 함께 실린다 — 완료
조건 6개가 코드 한 덩어리로 함께 충족되는데 착수·리뷰·회귀를 6번 돌던
것(Project #3 Phase A 실측)을 없애는 자리다. task 개수는 요구 개수가 아니라
**세어 본 묶음의 개수**이고, 입력의 모양(기능 수, 화면 공유 여부)에 따라
변한다.

    Requirement ─plan_bundles()─▶ ExecutionUnit ─▶ task 하나
                                  CapabilityBundle ─▶ 순서(depends_on)

- task 의 `ref` 는 unit_id(`u1`..)다. 어느 요구를 실었는지는 entry 의
  `requirements` 칸이 requirement_id 로 말한다.
- unit 의 acceptance criteria 는 실린 요구를 한 줄씩 편 것이다. 완료 조건은
  문자열 그대로, 화면은 `primary_action` / `states` / `responsive_behavior` /
  `components` 를 한 줄씩, 흐름은 걸음을 한 줄씩. 상태나 걸음을 한 줄에
  몰면 어느 것이 빠졌는지 보이지 않는다.
- task 목록 순서는 **bundle 위상 정렬 순서**다. capability 의존은 데이터에서
  나온다 — 흐름의 `steps` 가 다른 capability 의 화면을 지나면 그 capability
  를 기다린다. 각 entry 의 `depends_on` 은 항상 목록에서 앞선 ref 만
  가리키고, `HarnessRunner.submit()` 이 그것을 하네스 `task_deps` 로
  그대로 옮긴다.
- `steps` 는 requirement 로 내려간 screen_id 만 가리킬 수 있다. 없는 화면을
  지나는 흐름은 판정할 수 없으므로 요청을 만들지 않는다.

모든 unit 에 공통으로 `DesignSpec.constraints` 와 구현 참고(디자인 시스템
컴포넌트 후보)가 acceptance criteria 뒤에 붙는다. `screen_specs` /
`user_flows` 는 계약상 선택 필드라, 둘 다 없거나 빈 예전(v1) DesignSpec 은
완료 조건 요구만 unit 으로 묶인다.

## 화면을 제약 문자열로 압축하지 마라 — Project #3 이 그렇게 사라졌다

화면·흐름 task 는 처음부터 있던 것이 아니다. Company Project #3(1인 사업자
초간단 CRM)의 DesignSpec 에는 화면 21개와 흐름 7개가 적혀 있었는데, 당시
번역은 그것을 모든 task 에 붙는 제약 문자열 몇 줄로 압축했다. 화면은 어느
task 의 완료 조건도 아니었으므로 아무도 만들지 않았고, 아무도 판정하지
않았고, 프로젝트는 사용자 화면 0개인 채로 `RELEASE_READY` 까지 갔다.

제약은 "만들 때 지켜라" 이지 "만들어라" 가 아니다. **판정하려면 판정할 것이
하나씩 있어야 한다.** 화면 21개를 제약 다섯 줄로 요약하는 것은 언제나 매력적인
최적화로 보이므로(요청이 짧아진다), 다음 사람이 같은 최적화를 다시 하지 않도록
여기에 적어 둔다.

## 돌려주기 전에 커버리지를 스스로 검사한다

`build_request()` 는 반환 직전에 `_assert_criteria_went_down()` 과
`_assert_design_went_down()` 을 돈다. ProductSpec 이 선언한 완료 조건과
DesignSpec 이 선언한 screen_id / flow_id 가 **이 요청의 task 가 실제로 실은
requirement** 에 전부 있는지 보고, 하나라도 없으면 빠진 id 를 전부 담아
`AdapterError` 를 던진다.
요청 자체가 만들어지지 않으므로 빠뜨린 채로는 적재할 수 없다. 규칙을 문서에만
적어 두는 것으로는 #3 을 다시 막지 못한다.

`department_runs.note` 와 `company engineering submit` 출력에는
`tasks=` 옆에 `screens=` / `flows=` 가 함께 남는다. `tasks=` 만 남기면 화면
0개로 적재된 실행과 화면 21개로 적재된 실행이 기록상 같아 보인다.

## 경계

**이 파일이 `company/` 안에서 `harness` 를 import 하는 유일한 파일이다.**
테스트가 그것을 강제한다. 이음매가 여러 곳이면 경계가 아니다.

반대 방향으로는 아무것도 흐르지 않는다. `harness/` 는 Company 를 모른다 —
프로젝트도, 상태도, Artifact 도. Adapter 가 넘기는 것은 하네스가 원래
이해하던 것(goal 제목과 task 계획)뿐이다.

## Runner 를 왜 갈아 끼우게 두나

`Runner` 는 "요청을 넣고(submit) 결과를 읽는다(collect)" 두 가지만 요구한다.
단위 테스트는 통제된 가짜 Runner 를 쓰고, 통합 테스트는 진짜
`HarnessRunner` 를 쓴다. 실제 개발 루프를 끝까지 도는 것은 비싸지만,
**한 번은 진짜 경로로 확인해야** 이 번역이 맞는지 알 수 있다.

## 실패한 실행에는 EngineeringResult 가 없다

`EngineeringResult` 는 "엔지니어링이 끝났다"는 증거다. 끝나지 않은 실행은
증거가 아니라 기록이므로 `department_runs` 에만 남는다. 그래서 실패하면
Company Gate 가 `BUILD_READY` 를 자동으로 막는다 — 게이트 규칙을 새로
넣지 않아도 막힌다. 게이트에 예외를 더하는 것보다 이쪽이 안전하다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sqlite3
from typing import Protocol

from .. import approvals, contracts, db, freshness, planning, state

#: `company/` 안에서 harness 를 만지는 곳은 이 adapter 하나뿐이다.
from harness import db as harness_db  # noqa: E402  (경계를 눈에 띄게 둔다)
from harness import fingerprint as harness_fingerprint  # noqa: E402
from harness import states as harness_states  # noqa: E402
from harness import tasks as harness_tasks  # noqa: E402
from harness import durable as harness_durable  # noqa: E402
from harness import gate as harness_gate  # noqa: E402
from harness import execution_authority as harness_execution_authority  # noqa: E402
from harness import read_only_results as harness_read_only_results  # noqa: E402
from harness import source_root as harness_source_root  # noqa: E402

DEPARTMENT = "engineering"


def canonical_harness_readonly(root: Path) -> sqlite3.Connection:
    """Read canonical Harness provenance without an overridable DB selector.

    This existing Company/Harness seam exposes records, not state mutation.
    """
    path = Path(root).resolve() / "_workspace" / "harness.db"
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def import_execution_approval(company_conn, harness_conn, task_id: int) -> str:
    """Bridge one exact Company Human Approval into a Harness Task policy.

    This file remains the sole Company/Harness seam.  Company selects and
    validates its authoritative Human Approval row; Harness receives only the
    immutable proof required by the Task's already-bound policy.
    """
    requirement = harness_execution_authority.approval_requirement(
        harness_conn, task_id)
    if requirement["approval_subject"] not in approvals.SUBJECTS:
        raise harness_execution_authority.PolicyRejected(
            "Task policy names an unknown canonical Company approval subject")
    row = company_conn.execute(
        "SELECT id,created_at FROM approvals WHERE project_id=? AND subject=?"
        " AND decision=? ORDER BY id DESC LIMIT 1",
        (requirement["project_id"], requirement["approval_subject"],
         approvals.APPROVED),
    ).fetchone()
    if row is None:
        raise harness_execution_authority.PolicyRejected(
            "required canonical Human Approval is absent")
    return harness_execution_authority.record_approval_proof(
        harness_conn, task_id,
        project_id=requirement["project_id"],
        approval_subject=requirement["approval_subject"],
        approval_ref=f"approval:{int(row['id'])}",
        approved_at=row["created_at"])

#: engineering_run_id 형식. 어느 시스템의 무엇인지 id 만 보고 알 수 있어야 한다.
RUN_ID_PREFIX = "harness:goal:"

#: 화면 requirement 의 id 접두사. task 가 실은 requirement_id 만 보고
#: 완료 조건(`c1`, ..)·화면(`s-..`)·흐름(`f-..`)을 구분할 수 있어야 한다.
#: 어휘의 원본은 `company/planning/requirements.py` 다 — 여기 따로 적으면
#: 두 어휘가 갈라지는 순간 커버리지 검사가 빈 목록을 세게 된다.
SCREEN_REF_PREFIX = planning.requirements.SCREEN_ID_PREFIX

#: 흐름 requirement 의 id 접두사. 위와 같은 이유로 planning 의 값을 그대로 쓴다.
FLOW_REF_PREFIX = planning.requirements.FLOW_ID_PREFIX

#: `department_runs.status`. 적재 / 수집 / 실패를 이 세 값으로 구분한다.
#: 소유권 판정이 이 값 위에서 이뤄지므로 문자열을 흩어 두지 않는다.
SUBMITTED = "submitted"
COLLECTED = "ok"
#: 이 실행은 다음 적재에 자리를 넘겼다. 실패도 완료도 아닌 **세 번째 결말**이다 —
#: 셋을 한 낱말로 적으면 "왜 이 실행이 끝났나" 에 답할 수 없다.
CANCELLED = "cancelled"
FAILED = "failed"

#: 빌드 단계가 없는 프로젝트가 **명시적으로** 쓰는 무동작 명령.
#:
#: 비워 두면 하네스가 자기 저장소용 기본값
#: (`python -m compileall -q harness commitmsg tests`)으로 넘어간다. 그 명령은
#: 다른 프로젝트에서 대상 디렉터리가 없어도 exit 0 을 내므로, 아무것도 검사하지
#: 않은 채 build 검증을 **통과한 것으로 만든다.** 검사하지 않는 것과 통과한
#: 것은 다르다. 없으면 없다고 적는다.
NO_BUILD_STEP = "python -c 'pass'"


class AdapterError(RuntimeError):
    """번역하거나 실행할 수 없다. 메시지에 무엇이 왜 막혔는지 담는다."""


@dataclass(frozen=True)
class Verification:
    """이 프로젝트를 무엇으로 검증하는가.

    ## 왜 기본값을 두지 않나

    하네스의 기본 검증 명령은 **이 저장소를 가리킨다**
    (`tests/`, `harness/`, `commitmsg/`). 다른 프로젝트 워크스페이스에서
    그대로 돌면 이렇게 된다 (실측):

        build       exit 0   대상 디렉터리가 없어도 통과한다  <- 거짓 통과
        test        exit 1   `Start directory is not importable: 'tests'`
        regression  exit 1   같은 이유

    즉 아무 프로젝트나 붙이면 **테스트는 영원히 막히고 빌드는 거짓으로
    통과한다.** 그래서 검증 방법은 프로젝트가 직접 말해야 한다.

    빌드 단계가 없는 프로젝트는 `build_command` 를 비워 두면 되고, 그때는
    하네스 기본값이 아니라 `NO_BUILD_STEP` 이 명시적으로 들어간다.

    ## 등급 명령 — targeted / integration / full

    unit 의 검증 등급(`planning.assign_tiers`)에 따라 그 task 의 회귀 명령이
    달라진다. full 은 `regression_command`(없으면 `test_command`)다.

        targeted      targeted_command      그 capability 의 테스트만
        integration   integration_command   그 capability 통합 테스트
        full          regression_command    전체 스위트

    등급 명령을 주지 않으면 그 등급은 **full 로 떨어진다** — 명령이 없다고
    검증이 조용히 약해지는 쪽이 아니라, 느리더라도 전체를 도는 쪽으로
    닫힌다(fail-closed).
    """

    test_command: str
    build_command: str | None = None
    regression_command: str | None = None
    checks: tuple[str, ...] = ()
    targeted_command: str | None = None
    integration_command: str | None = None

    def __post_init__(self) -> None:
        if not str(self.test_command or "").strip():
            raise AdapterError(
                "test_command 가 없다. 무엇으로 검증할지 프로젝트가 말해야 한다 - "
                "비워 두면 하네스가 자기 저장소용 기본값으로 넘어간다"
            )

    def full_command(self) -> str:
        """full 등급의 회귀 명령. 다른 등급이 없을 때 떨어지는 자리이기도 하다."""
        return self.regression_command or self.test_command

    def command_for_tier(self, tier: str | None) -> str:
        """이 등급의 task 에 실을 회귀 명령.

        모르는 등급, 없는 등급, 비워 둔 등급 명령은 전부 full 로 떨어진다.
        등급 정보가 흐릿할 때 검증이 좁아지면 그 틈으로 회귀가 샌다.
        """
        graded = {
            planning.TARGETED: self.targeted_command,
            planning.INTEGRATION: self.integration_command,
            planning.FULL: self.full_command(),
        }
        return graded.get(str(tier or "").strip()) or self.full_command()

    def as_requirements(self, tier: str | None = None) -> dict:
        """하네스 task 의 `validation_requirements` 모양.

        `tier` 를 주면 `regression_command` 가 그 등급의 명령이 된다.
        주지 않으면(또는 등급 명령이 없으면) full 그대로다 — 예전 호출과
        같은 모양이 나온다.
        """
        return {
            "test_command": self.test_command,
            "build_command": self.build_command or NO_BUILD_STEP,
            "regression_command": self.command_for_tier(tier),
            "checks": list(self.checks),
        }


# ------------------------------------------------------------ 번역 결과

@dataclass(frozen=True)
class EngineeringRequest:
    """Company 어휘를 Engineering 어휘로 옮긴 것.

    `request_ref` 는 **무엇으로부터 만들어졌는지**의 지문이다. 같은
    ProductSpec + DesignSpec 이면 같은 값이 나오므로, 재시도가 같은 요청의
    재시도인지 다른 요청인지 기록만 보고 구분할 수 있다.
    """

    project_id: int
    goal_title: str
    tasks: tuple[dict, ...]
    source_artifacts: tuple[str, ...]
    request_ref: str

    def as_plan(self) -> dict:
        """기존 하네스의 계획 JSON 과 같은 모양."""
        return {"tasks": [dict(entry) for entry in self.tasks]}

    def carried_requirement_ids(self) -> tuple[str, ...]:
        """task 들이 **실제로 싣고 있는** requirement_id. 실린 순서 그대로.

        task 하나는 ExecutionUnit 하나이고, 무엇을 만족시키는 일인지는 entry
        의 `requirements` 칸이 말한다. DesignSpec 을 다시 읽지 않는 이유는
        커버리지 자기검사와 같다 - 명세에 무엇이 적혀 있었는가와 무엇이 task
        로 내려갔는가는 다른 질문이고, 여기서 명세를 다시 계산하면 번역이
        요구를 빠뜨렸을 때 검사도 같이 빠뜨린다.
        """
        ids: list[str] = []
        for entry in self.tasks:
            ids.extend(str(rid) for rid in (entry.get("requirements") or ()))
        return tuple(ids)

    def screen_ids(self) -> tuple[str, ...]:
        """**실제로 내려간** 화면. 실린 순서 그대로."""
        return self._carried_under(SCREEN_REF_PREFIX)

    def flow_ids(self) -> tuple[str, ...]:
        """**실제로 내려간** 흐름. 실린 순서 그대로."""
        return self._carried_under(FLOW_REF_PREFIX)

    def _carried_under(self, prefix: str) -> tuple[str, ...]:
        return tuple(
            requirement_id[len(prefix):]
            for requirement_id in self.carried_requirement_ids()
            if requirement_id.startswith(prefix)
        )


@dataclass(frozen=True)
class RunOutcome:
    """Engineering 쪽에서 읽어 온 실행 결과. 아직 Company 어휘는 아니다."""

    engineering_run_id: str
    completed: bool
    tasks_total: int
    tasks_completed: int
    tests_passed: bool
    fingerprint: str
    detail: str = ""


@dataclass(frozen=True)
class CancelOutcome:
    """취소가 **무엇을 닫았는지**. 빈 목록은 닫을 것이 없었다는 뜻이다.

    "취소했다" 만 돌려주면 두 번째 호출과 첫 번째 호출이 기록상 같아 보인다.
    무엇을 닫았는지가 남아야 나중에 "그때 무엇이 흘러갔나" 에 답할 수 있다.
    """

    engineering_run_id: str
    goal_id: int
    blocked_task_ids: tuple[int, ...] = ()
    released_unit_ids: tuple[str, ...] = ()

    def closed_anything(self) -> bool:
        return bool(self.blocked_task_ids or self.released_unit_ids)

    def summary(self) -> str:
        return (f"goal={self.goal_id} blocked={len(self.blocked_task_ids)} "
                f"released={len(self.released_unit_ids)}")


class Runner(Protocol):
    """Engineering 을 실제로 돌리는 쪽. Adapter 는 이 세 가지만 요구한다.

    `cancel` 은 나중에 붙었다. 없던 동안 재적재가 이전 실행을 그대로 두었고,
    접힌 실행의 task 가 `RUNNING` 으로 남아 **실행 자리를 영구 점유**했다.
    그 자리 때문에 정상 task 셋이 `live_units` 한도에 걸려 멈췄다
    (G0 파일럿 실측 F-18). 시작이 있으면 끝도 이음매에 있어야 한다.
    """

    def submit(self, request: EngineeringRequest) -> str:
        """요청을 넣고 engineering_run_id 를 돌려준다."""

    def collect(self, engineering_run_id: str) -> RunOutcome:
        """그 실행이 지금 어떤 상태인지 읽는다."""

    def cancel(self, engineering_run_id: str, reason: str) -> CancelOutcome:
        """그 실행을 닫는다. 무엇을 닫았는지 돌려준다."""


# --------------------------------------------------- 기존 하네스 Runner

class HarnessRunner:
    """기존 Engineering Harness 를 그대로 쓴다.

    하네스에 넣는 것은 goal 과 task 계획뿐이고, 읽어 오는 것은 task 상태와
    지문뿐이다. 하네스 쪽 규칙(게이트, 리뷰, 재시도 한도)은 손대지 않는다 —
    **구현과 검증은 여전히 하네스의 일이다.** Adapter 는 일을 대신 하지 않는다.
    """

    def __init__(self, root: Path,
                 verification: "Verification | dict | None" = None,
                 validation: dict | None = None) -> None:
        self.root = Path(root)
        #: 검증 방법. Company 는 프로젝트 사정을 모르므로 호출자가 준다.
        #: **없이는 만들지 않는다** - 기본값으로 넘어가면 남의 저장소를 검사한다.
        given = verification if verification is not None else validation
        if given is None:
            raise AdapterError(
                "Verification 이 필요하다. 이 프로젝트를 무엇으로 검증하는지 "
                "말하지 않으면 하네스가 자기 저장소용 기본값을 쓴다"
            )
        self.verification = (
            given if isinstance(given, Verification)
            else Verification(
                test_command=given.get("test_command", ""),
                build_command=given.get("build_command"),
                regression_command=given.get("regression_command"),
                checks=tuple(given.get("checks") or ()),
                targeted_command=given.get("targeted_command"),
                integration_command=given.get("integration_command"),
            )
        )

    def submit(self, request: EngineeringRequest) -> str:
        # 적재하기 **전에** 의존을 판정한다. 중간에 멈추면 goal 이 반쯤
        # 실린 채 남고, 그 goal 은 영원히 완료되지 않는다.
        _assert_dependencies_point_backward(request.tasks)
        conn = harness_db.connect(self.root)
        try:
            from .. import db as company_db
            from ..project_source import source_identity, ProjectSourceError
            with company_db.connect(self.root) as company_conn:
                project = company_conn.execute(
                    "SELECT si_delivery FROM projects WHERE id=?",
                    (request.project_id,),
                ).fetchone()
                source_required = bool(project and project["si_delivery"])
                if source_required:
                    try:
                        source_identity(company_conn, self.root, request.project_id)
                    except ProjectSourceError as exc:
                        raise AdapterError(
                            "Project Engineering source is unavailable") from exc
            goal_id = harness_tasks.create_goal(conn, request.goal_title)
            if source_required:
                from ..delivery_spine import bind_goal
                with company_db.connect(self.root) as company_conn:
                    bind_goal(company_conn, conn, request.project_id, goal_id)
            #: entry 의 ref(`u1`..) -> 하네스가 준 task id. depends_on 이
            #: 항상 앞선 ref 만 가리키므로 한 번 훑으면서 채울 수 있다.
            task_id_of: dict[str, int] = {}
            for entry in request.tasks:
                task_id = harness_tasks.create_task(
                    conn,
                    goal_id=goal_id,
                    objective=entry["objective"],
                    acceptance_criteria=list(entry["acceptance_criteria"]),
                    priority=int(entry.get("priority", 3)),
                    max_attempts=int(entry.get("max_attempts", 3)),
                    depends_on=[
                        task_id_of[str(ref)]
                        for ref in (entry.get("depends_on") or ())
                    ],
                    validation={**self.verification.as_requirements(
                        entry.get("tier")),
                        **({"project_id": request.project_id,
                            "project_source_bound": True,
                            "required_capability": entry.get("capability"),
                            "engineering_source_artifacts": list(
                                request.source_artifacts)}
                           if source_required else {})},
                )
                if entry.get("ref") is not None:
                    task_id_of[str(entry["ref"])] = task_id
            # 의존성이 없는 task 를 READY 로 올린다. 하네스가 계획을 적재할 때
            # 하는 것과 같은 절차다. 의존이 있는 task 는 PLANNED 로 남고,
            # 선행 task 가 COMPLETED 될 때 하네스가 올린다.
            harness_tasks.refresh_ready(conn, goal_id)
            return f"{RUN_ID_PREFIX}{goal_id}"
        finally:
            conn.close()

    def cancel(self, engineering_run_id: str, reason: str) -> CancelOutcome:
        """이 실행을 닫는다 — goal 을 접고, 미완료 task 를 막고, 자리를 비운다.

        ## 왜 세 가지를 함께 하나

        `harness goal abandon` 은 `goals` 표만 고친다. 그 goal 의 task 는
        `RUNNING` 인 채로 남고, `governor.occupancy()` 는 RUNNING task 를
        실행 자리의 바닥으로 쓰면서 **그 task 의 goal 이 접혔는지 묻지 않는다.**
        그래서 접힌 실행이 자리를 영구히 차지한다 (G0 실측 F-18: 정상 task
        셋이 `live_units 5/4` 로 멈췄다).

        새 장치는 만들지 않는다. `tasks.block()` 과 `durable.release()` 는
        이미 있고, `harness task block` 이 이미 그 둘을 함께 부른다. 여기서
        하는 일은 **그 절차를 goal 단위로 도는 것**뿐이다.

        ## 무엇을 건드리지 않나

        `COMPLETED` 는 종료 상태이므로 손대지 않는다. 이미 `BLOCKED` 인 것도
        다시 막지 않는다 — 같은 실행을 두 번 취소해도 예외 없이 "닫은 것이
        없다" 가 나와야 하기 때문이다.
        """
        goal_id = parse_run_id(engineering_run_id)
        text = str(reason or "").strip()
        if not text:
            raise AdapterError("취소 사유가 필요하다. 사유 없는 중단은 기록이 아니다")

        conn = harness_db.connect(self.root)
        try:
            if harness_db.get_goal(conn, goal_id) is None:
                raise AdapterError(f"하네스에 goal {goal_id} 이 없다")

            blocked: list[int] = []
            released: list[str] = []
            for row in harness_tasks.goal_tasks(conn, goal_id):
                if row["status"] == harness_states.COMPLETED:
                    continue
                task_id = int(row["id"])
                # 이미 `BLOCKED` 인 task 는 다시 막지 않는다 —
                # `states.ALLOWED` 에 `BLOCKED -> BLOCKED` 간선이 없고,
                # 같은 실행을 두 번 닫아도 예외가 나면 안 된다.
                if row["status"] != harness_states.BLOCKED:
                    harness_tasks.block(conn, task_id, text,
                                        actor="orchestrator")
                    blocked.append(task_id)
                # **막혀 있어도 단위는 따로 본다.** 상태가 BLOCKED 인데 단위가
                # ACTIVE 로 남아 있으면 `governor.occupancy()` 가 그것을
                # `unbacked_units` 로 세어 자리를 계속 잠근다 — 이 goal 이
                # 끝내려는 증상 그 자체다 (task #145 리뷰 finding).
                unit = harness_durable.unit_for_task(task_id, root=self.root)
                if unit is not None:
                    harness_durable.release(
                        unit["id"], root=self.root, note=f"CANCELLED: {text}")
                    released.append(str(unit["id"]))

            conn.execute(
                "UPDATE goals SET status = 'abandoned', updated_at = ? WHERE id = ?",
                (harness_db.now(), goal_id),
            )
            conn.commit()
            harness_db.log_event(
                conn, "company-adapter", "goal abandon",
                f"{text} (blocked={blocked} released={released})", task_id=None)
            return CancelOutcome(
                engineering_run_id=engineering_run_id,
                goal_id=goal_id,
                blocked_task_ids=tuple(blocked),
                released_unit_ids=tuple(released),
            )
        finally:
            conn.close()

    def collect(self, engineering_run_id: str) -> RunOutcome:
        goal_id = parse_run_id(engineering_run_id)
        conn = harness_db.connect(self.root)
        try:
            goal = harness_db.get_goal(conn, goal_id)
            if goal is None:
                raise AdapterError(f"하네스에 goal {goal_id} 이 없다")

            rows = harness_tasks.goal_tasks(conn, goal_id)
            total = len(rows)
            done = sum(1 for row in rows if row["status"] == harness_states.COMPLETED)
            blocked = [
                f"#{row['id']} {row['status']}"
                for row in rows
                if row["status"] != harness_states.COMPLETED
            ]
            from harness import source_root as harness_source_root
            sources = {harness_source_root.for_task(conn, self.root, row["id"])
                       for row in rows}
            if len(sources) != 1:
                raise AdapterError("Engineering Goal source identity is ambiguous")
            source = sources.pop()
            # Historical COMPLETED labels alone cannot validate a changed
            # customer worktree at collection time.
            completed = total > 0 and done == total
            if source != self.root.resolve():
                completed = completed and all(
                    harness_gate.evaluate(conn, row["id"], self.root).ok
                    for row in rows)
            return RunOutcome(
                engineering_run_id=engineering_run_id,
                completed=completed,
                tasks_total=total,
                tasks_completed=done,
                # 하네스는 현재 지문에서 통과한 test 와 review 기록이 있어야만
                # COMPLETED 를 허용한다. 그래서 전부 COMPLETED 라는 것은
                # 테스트가 통과했다는 뜻이다. 여기서 다시 판정하지 않는다.
                tests_passed=completed,
                fingerprint=harness_fingerprint.worktree_fingerprint(
                    source, project_source=source != self.root.resolve()),
                detail=("" if completed else "미완료 task: " + ", ".join(blocked)),
            )
        finally:
            conn.close()


def _assert_dependencies_point_backward(entries) -> None:
    """모든 depends_on 이 **목록에서 앞선 entry 의 ref** 인가.

    두 가지가 같은 자리에서 막힌다.

    - 목록에 아예 없는 ref: 기다릴 대상이 없으므로 그 task 는 영원히
      PLANNED 로 남는다.
    - 뒤에 오는 ref: 적재는 목록 순서대로이므로 아직 태어나지 않은 task 를
      가리키는 것이다. 위상 정렬이 깨졌다는 뜻이고, 하네스에 넣어 봤자
      순서가 성립하지 않는다.

    적재 전에 돈다 — 반쯤 실린 goal 을 남기지 않기 위해서다.
    """
    earlier: set[str] = set()
    for entry in entries:
        ref = entry.get("ref")
        for dep in entry.get("depends_on") or ():
            if str(dep) not in earlier:
                raise AdapterError(
                    f"task {str(ref)!r} 의 depends_on {str(dep)!r} 는 목록에서 "
                    f"앞선 ref 가 아니다 (없거나 뒤에 온다). 적재하지 않는다"
                )
        if ref is not None:
            earlier.add(str(ref))


def parse_run_id(engineering_run_id: str) -> int:
    if not engineering_run_id.startswith(RUN_ID_PREFIX):
        raise AdapterError(f"알 수 없는 engineering_run_id: {engineering_run_id!r}")
    raw = engineering_run_id[len(RUN_ID_PREFIX):]
    if not raw.isdigit():
        raise AdapterError(f"알 수 없는 engineering_run_id: {engineering_run_id!r}")
    return int(raw)


# ------------------------------------------------------------- Adapter

class EngineeringAdapter:
    """Company Orchestrator 옆에 서서 Engineering 을 대신 상대한다.

    상태를 바꾸지 않는다. Artifact 를 만들어 넣을 뿐이고, 상태를 옮기는 것은
    C1 과 똑같이 `Orchestrator.transition()` 이다. 부서가 상태를 바꿀 수
    있으면 게이트는 자기 서명이 된다.
    """

    def __init__(self, company, runner: Runner) -> None:
        self.company = company
        self.runner = runner

    # -------------------------------------------------------- 번역

    def build_request(self, project_id: int) -> EngineeringRequest:
        """ProductSpec + DesignSpec -> Engineering 이 이해하는 요청.

        같은 입력이면 항상 같은 결과가 나온다. 재시도가 다른 요청이 되어
        버리면 무엇을 다시 시도한 것인지 알 수 없다.

        ## 번역 경로 — Requirement 를 거쳐 ExecutionUnit 하나가 task 하나

            ProductSpec + DesignSpec
                ─planning.requirements_from()─▶  Requirement (c* / s-* / f-*)
                ─planning.plan_bundles()──────▶  CapabilityBundle(ExecutionUnit..)
                ─_unit_entries()──────────────▶  task entry (unit 당 하나)

        요구 하나를 task 하나로 펴면 "요구 하나 = 착수 한 번 = 리뷰 한 번 =
        회귀 한 번"이 된다. 함께 끝나는 일(같은 capability 의 같은 종류
        요구들)은 unit 하나로 묶여 한 번에 내려간다. 묶다가 빠뜨리는 것은
        planning 의 커버리지 검사와 아래 자기검사가 이중으로 막는다.

        ## task 목록의 순서

        bundle 위상 정렬 순서다. capability 의존은 데이터에서 나온다 - 어느
        capability 의 흐름이 다른 capability 의 화면을 지나면(공유 표면),
        그 화면을 세우는 capability 가 먼저 온다. 각 entry 의 `depends_on`
        은 항상 목록에서 앞선 ref 만 가리킨다. `HarnessRunner.submit()` 이
        이 칸을 하네스 `task_deps` 로 그대로 옮긴다.

        `screen_specs` 와 `user_flows` 는 계약상 선택 필드다. 없거나 빈
        예전(v1) 기록에서는 완료 조건 요구만 unit 으로 묶여 내려간다.

        ## 돌려주기 전에 스스로를 검사한다

        번역이 화면을 빠뜨려도 요청은 그럴듯하게 만들어진다 - 완료 조건만
        실은 요청은 형식상 멀쩡하다. 그래서 실제로 화면 21개짜리 명세가
        화면 task 0개로 내려갔고, 아무도 그 자리에서 막지 못한 채 하네스는
        끝까지 돌았다. 규칙을 문서에 적는 것으로는 다시 막지 못한다.

        `_assert_criteria_went_down()` 과 `_assert_design_went_down()` 이
        마지막에 돈다. ProductSpec 의 완료 조건과 DesignSpec 의 screen_id /
        flow_id 가 **이 요청의 task 가 실은 requirement** 에 전부 있는지
        보고, 하나라도 없으면 빠진 id 를 전부 담아 `AdapterError` 를 던진다.
        요청 자체가 만들어지지 않으므로 빠뜨린 채로는 적재할 수 없다.
        """
        product = self.company.artifact(project_id, contracts.PRODUCT_SPEC)
        design = self.company.artifact(project_id, contracts.DESIGN_SPEC)

        missing = [
            name
            for name, payload in (
                (contracts.PRODUCT_SPEC, product),
                (contracts.DESIGN_SPEC, design),
            )
            if payload is None
        ]
        if missing:
            raise AdapterError(
                "엔지니어링에 넘길 입력이 없다: " + ", ".join(missing)
            )

        criteria = list(product["acceptance_criteria"])
        if not criteria:
            raise AdapterError(
                "ProductSpec 의 acceptance_criteria 가 비어 있다. "
                "무엇을 만족해야 끝인지 없으면 task 로 옮길 것이 없다."
            )

        # 디자인 제약은 모든 task 에 함께 걸린다. 화면 하나에만 걸리는
        # 제약을 구분하는 것은 Design 부서가 생긴 뒤의 일이다.
        constraints = [f"디자인 제약: {c}" for c in design["constraints"]]
        # 구현 후보를 함께 넘긴다. 없으면 엔지니어링이 컴포넌트를 처음부터
        # 고르게 되고, 그러면 디자인 시스템은 문서로만 남는다.
        constraints += [
            f"구현 참고: {line}"
            for line in _implementation_hints(design)
        ]

        try:
            requirements = planning.requirements_from(product, design)
        except planning.PlanningError as error:
            # 계획을 세울 수 없는 명세는 번역할 수도 없다. 무엇이 왜 막혔는지는
            # planning 이 이미 자리(index)까지 말하므로 그대로 옮긴다.
            raise AdapterError(str(error)) from error

        details = _requirement_details(requirements, design)
        try:
            bundles = planning.plan_bundles(
                requirements,
                dependencies=_capability_dependencies(requirements, design),
                unit_key=_unit_key,
            )
            tier_of = planning.tier_by_unit(planning.assign_tiers(bundles))
        except planning.PlanningError as error:
            raise AdapterError(str(error)) from error

        entries = _unit_entries(bundles, tier_of, details, constraints)

        sources = (product["artifact_id"], design["artifact_id"])
        request = EngineeringRequest(
            project_id=project_id,
            goal_title=f"[company #{project_id}] {product['problem']}",
            tasks=entries,
            source_artifacts=sources,
            request_ref=_request_ref(sources),
        )
        # 돌려주기 직전에 스스로를 검사한다. 여기서 막지 않으면 화면이 빠진
        # 요청이 그대로 하네스로 내려간다 - 실제로 그렇게 내려갔었다.
        _assert_criteria_went_down(criteria, request)
        _assert_design_went_down(design, request)
        return request

    # -------------------------------------------------------- 실행

    def submit(self, project_id: int) -> str:
        """요청을 만들어 Engineering 에 넣고, 연결을 Company DB 에 남긴다.

        ## note 에 화면·흐름 개수까지 적는 이유

        `tasks=` 만 남기면 화면 0개로 적재된 실행과 화면 21개로 적재된 실행이
        기록상 같아 보인다. 실제로 그 둘을 구분할 수 없어서 화면이 통째로
        빠진 것을 한참 뒤에야 알았다. 무엇이 얼마나 내려갔는지는 기록만 보고
        말할 수 있어야 한다.

        `request=` 는 **첫 토큰 자리를 지킨다.** 재시도가 같은 요청의
        재시도인지 보는 쪽이 `note.split()[0]` 으로 읽으므로, 뒤에 칸을
        더하되 앞을 밀지 않는다.

        `sources=` 에는 이 요청을 만들 때 쓴 ProductSpec / DesignSpec 의
        artifact_id 를 남긴다. collect 시점에는 명세가 이미 개정됐을 수
        있으므로, **적재 시점에 실제로 쓴 명세**는 이 기록으로만 말할 수 있다.
        collect() 가 EngineeringResult 의 lineage 를 여기서 읽어 간다.
        """
        request = self.build_request(project_id)
        # **먼저 닫고 나서 연다.** 반대 순서면 두 실행이 잠깐 함께 열려 있고,
        # 그 순간 하네스의 실행 자리를 둘이 나눠 쥔다 (F-18 이 그 모양이었다).
        superseded = self._close_open_runs(project_id)
        try:
            engineering_run_id = self.runner.submit(request)
        except Exception:
            # 닫은 것은 이미 닫혔다. 기록 없이 사라지면 무엇이 왜 닫혔는지
            # 알 수 없으므로, 자리를 이어받은 실행이 없다는 사실까지 남긴다.
            self._record_cancellations(project_id, superseded, "")
            raise
        self._record_cancellations(project_id, superseded, engineering_run_id)
        db.record_department_run(
            self.company.conn,
            project_id,
            DEPARTMENT,
            self.company.state_of(project_id),
            SUBMITTED,
            note=(f"request={request.request_ref} "
                  f"tasks={len(request.tasks)} "
                  f"screens={len(request.screen_ids())} "
                  f"flows={len(request.flow_ids())} "
                  f"sources={','.join(request.source_artifacts)}"),
            external_ref=engineering_run_id,
        )
        return engineering_run_id

    def open_runs(self, project_id: int) -> list[str]:
        """아직 **열려 있는** 적재. submit 기록은 있고 결말 기록이 없는 것이다.

        결말은 셋이다 — `COLLECTED`(결과로 옮겼다) · `CANCELLED`(자리를 넘겼다) ·
        그리고 아직 아무것도 아닌 것. 판단 근거는 `department_runs` 에 이미 있는
        기록이고, 새 표도 새 칸도 만들지 않는다.
        """
        rows = self.runs(project_id)
        closed = {row["external_ref"] for row in rows
                  if row["status"] in (COLLECTED, CANCELLED)}
        opened: list[str] = []
        for row in rows:
            ref = row["external_ref"]
            if (row["status"] == SUBMITTED and ref
                    and ref not in closed and ref not in opened):
                opened.append(ref)
        return opened

    def _close_open_runs(self, project_id: int) -> list:
        """이 프로젝트의 열려 있는 적재를 전부 닫는다. 하나라도 못 닫으면 거부한다.

        조용히 넘어가지 않는 이유는 하나다 — 넘어가면 **닫히지 않은 실행이 자리를
        쥔 채** 새 실행이 들어오고, 그것이 F-18 이다. 닫을 수 없으면 적재하지
        않는 편이 낫다.
        """
        opened = self.open_runs(project_id)
        if not opened:
            return []
        cancel = getattr(self.runner, "cancel", None)
        if not callable(cancel):
            raise AdapterError(
                f"프로젝트 {project_id} 에 열려 있는 적재가 {len(opened)}건 있는데 "
                f"이 Runner 는 cancel 을 갖지 않는다 — 닫지 못한 실행이 실행 자리를 "
                f"쥔 채로 새 실행을 들이지 않는다 ({', '.join(opened)})")

        closed = []
        for run_id in opened:
            try:
                closed.append(cancel(
                    run_id, f"프로젝트 {project_id} 재적재로 자리를 넘긴다"))
            except AdapterError:
                raise
            except Exception as exc:      # 하네스 예외를 이음매 밖으로 내보내지 않는다
                raise AdapterError(
                    f"이전 적재 {run_id} 를 닫지 못해 새 요청을 적재하지 않는다 "
                    f"({type(exc).__name__}: {exc})") from exc
        return closed

    def _record_cancellations(self, project_id: int, closed: list,
                              successor: str) -> None:
        """닫은 실행마다 한 줄씩. 무엇이 그 자리를 이어받았는지까지 적는다."""
        for outcome in closed:
            db.record_department_run(
                self.company.conn,
                project_id,
                DEPARTMENT,
                self.company.state_of(project_id),
                CANCELLED,
                note=(f"superseded_by={successor or 'none'} "
                      f"{outcome.summary()}"),
                external_ref=outcome.engineering_run_id,
            )

    def owns(self, project_id: int, engineering_run_id: str) -> bool:
        """이 프로젝트가 **직접 적재한** 실행인가.

        판단 근거는 `department_runs` 에 이미 남아 있는 submit 기록이다.
        새 표도 새 칸도 만들지 않는다.
        """
        return any(
            row["external_ref"] == engineering_run_id
            for row in self.runs(project_id)
            if row["status"] == SUBMITTED
        )

    def collected(self, project_id: int, engineering_run_id: str) -> bool:
        """이미 결과로 옮긴 실행인가."""
        return any(
            row["external_ref"] == engineering_run_id
            for row in self.runs(project_id)
            if row["status"] == COLLECTED
        )

    def collect(self, project_id: int, engineering_run_id: str) -> dict:
        """실행 결과를 읽어 EngineeringResult 로 옮긴다.

        끝나지 않았으면 `AdapterError` 를 던지고 **Artifact 를 만들지 않는다.**
        실패도 `department_runs` 에는 남는다 — 무엇이 막혔는지가 기록의 목적이다.

        ## 남의 실행을 가져올 수 없다

        `engineering_run_id` 는 하네스 쪽 식별자다. 그것만 보고 결과를 옮기면
        **적재한 적 없는 프로젝트가 "엔지니어링이 끝났다" 는 증거를 갖게 된다.**
        `gates.REQUIRED[BUILD_READY]` 가 그 증거를 요구하므로, 그 프로젝트는
        구현 없이 BUILD_READY 를 통과한다 - 게이트를 고치지 않고도 게이트가
        열리는 조건이 바뀌는 것이다.

        그래서 옮기기 전에 두 가지를 본다. 둘 다 이미 있는 기록으로 판단한다.

            이 프로젝트가 적재한 실행인가        submit 기록이 있는가
            이미 옮긴 실행은 아닌가              collect 기록이 없는가

        같은 실행을 두 번 옮기면 EngineeringResult 가 두 벌 생기고, 어느 것이
        그 실행의 결과인지 말할 수 없게 된다.
        """
        if not self.owns(project_id, engineering_run_id):
            raise AdapterError(
                f"project {project_id} 가 적재한 실행이 아니다 "
                f"({engineering_run_id}). 다른 프로젝트의 실행이거나 submit "
                f"기록이 없다 - 적재한 쪽만 결과를 가져올 수 있다"
            )
        if self.collected(project_id, engineering_run_id):
            raise AdapterError(
                f"이미 결과로 옮긴 실행이다 ({engineering_run_id}). "
                f"다시 옮기면 같은 실행의 EngineeringResult 가 두 벌 생긴다"
            )

        outcome = self.runner.collect(engineering_run_id)
        current = self.company.state_of(project_id)

        if not outcome.completed:
            db.record_department_run(
                self.company.conn, project_id, DEPARTMENT, current, FAILED,
                note=outcome.detail or "엔지니어링이 끝나지 않았다",
                external_ref=engineering_run_id,
            )
            raise AdapterError(
                f"엔지니어링이 끝나지 않았다 ({engineering_run_id}): "
                f"{outcome.tasks_completed}/{outcome.tasks_total} 완료. "
                f"{outcome.detail}"
            )

        artifact = self.company.save_artifact(
            project_id,
            contracts.ENGINEERING_RESULT,
            goal_ref=engineering_run_id,
            tasks_completed=outcome.tasks_completed,
            tests_passed=outcome.tests_passed,
            fingerprint=outcome.fingerprint,
            **self._submitted_lineage(project_id, engineering_run_id),
        )
        db.record_department_run(
            self.company.conn, project_id, DEPARTMENT, current, COLLECTED,
            note=f"artifact={artifact['artifact_id']}",
            external_ref=engineering_run_id,
        )
        return artifact

    def _submitted_lineage(self, project_id: int,
                           engineering_run_id: str) -> dict:
        """이 실행을 **적재할 때 실제로 쓴** 명세가 무엇이었는지 읽는다.

        collect 시점에는 ProductSpec / DesignSpec 이 이미 개정됐을 수 있다.
        지금 최신 명세를 다시 읽어 채우면 lineage 가 거짓말을 하게 되므로,
        submit 이 `department_runs.note` 에 남긴 기록에서만 읽는다.

            request=<12자리>   첫 토큰. 요청 지문 -> request_ref
            sources=<id,id>    적재에 쓴 artifact_id -> source_artifacts

        칸이 없는 예전 기록에서는 해당 필드를 채우지 않는다 — 기록에 없는
        것을 지어내는 것보다 비워 두는 쪽이 정직하다. 두 필드 모두 계약상
        선택 필드라 비어 있어도 EngineeringResult 는 유효하다.
        """
        rows = [
            row for row in self.runs(project_id)
            if row["status"] == SUBMITTED
            and row["external_ref"] == engineering_run_id
        ]
        if not rows:
            return {}
        tokens = (rows[-1]["note"] or "").split()
        lineage: dict = {}
        if tokens and tokens[0].startswith("request="):
            ref = tokens[0][len("request="):]
            if ref:
                lineage["request_ref"] = ref
        for token in tokens[1:]:
            if token.startswith("sources="):
                ids = [p for p in token[len("sources="):].split(",") if p]
                if ids:
                    lineage["source_artifacts"] = ids
        return lineage

    # -------------------------------------------------------- 조회

    def runs(self, project_id: int) -> list:
        """이 프로젝트의 엔지니어링 실행 기록. 실패한 것도 전부 남아 있다."""
        return [
            row
            for row in db.rows(self.company.conn, "department_runs", project_id)
            if row["department"] == DEPARTMENT
        ]

    def latest_run_id(self, project_id: int) -> str | None:
        rows = self.runs(project_id)
        return rows[-1]["external_ref"] if rows else None


def _unit_key(requirement) -> str:
    """요구 하나 -> 실행 단위 이름: `<capability>/<kind>`.

    ## 왜 이 묶음인가

    같은 capability(feature) 안에서 같은 종류의 요구들은 한 덩어리로 함께
    끝난다 - Project #3 Phase A 의 계정 관련 완료 조건 6개가 코드 한 덩어리로
    충족됐던 것이 실측이다. 종류(kind)까지 이름에 넣는 이유는, 완료 조건과
    화면과 흐름은 판정하는 방식이 달라서 "한 번에 하는 일"의 결이 다르기
    때문이다 - 화면을 세우는 일과 그 화면을 잇는 일은 순서가 있는 다른 일이다.

    묶음의 개수는 여기서 정하지 않는다. 기능이 몇 개인지, 화면이 공유
    표면(`*shared`)인지는 명세가 말하고, unit 수는 그것을 **세어 본 결과**다.
    feature 를 모르는 요구는 `capability_of()` 가 자기 이름으로 혼자 세운다.
    """
    return f"{planning.capability_of(requirement)}/{requirement.kind}"


def _requirement_details(requirements, design: dict) -> dict:
    """requirement_id -> 그 요구가 task 에 실릴 acceptance criteria 줄들.

    DesignSpec 이 이미 정해 둔 것만 옮긴다. 여기서 새로 정하지 않는다.
    완료 조건은 문자열 그대로 한 줄, 화면은 `_screen_criteria()`, 흐름은
    `_flow_criteria()` 가 편다.

    흐름의 `steps` 검증도 여기서 한다 - steps 가 가리킬 수 있는 것은
    **requirement 로 내려간 화면**뿐이다. 명세 없는 화면을 지나는 흐름은
    판정할 수 없으므로 `_flow_steps()` 가 그 id 를 담아 거부한다.
    """
    screens_by_id = {
        str(record.get("screen_id") or "").strip(): record
        for record in (design.get("screen_specs") or [])
        if isinstance(record, dict)
    }
    flows_by_id = {
        str(record.get("flow_id") or "").strip(): (position, record)
        for position, record in enumerate(design.get("user_flows") or [])
        if isinstance(record, dict)
    }
    screen_ids = [
        record.requirement_id[len(SCREEN_REF_PREFIX):]
        for record in requirements
        if record.kind == planning.SCREEN
    ]

    details: dict[str, list[str]] = {}
    for record in requirements:
        if record.kind == planning.CRITERION:
            details[record.requirement_id] = [record.statement]
        elif record.kind == planning.SCREEN:
            screen_id = record.requirement_id[len(SCREEN_REF_PREFIX):]
            details[record.requirement_id] = _screen_criteria(
                screen_id, screens_by_id[screen_id])
        else:
            flow_id = record.requirement_id[len(FLOW_REF_PREFIX):]
            position, flow = flows_by_id[flow_id]
            steps = _flow_steps(flow_id, position, flow, screen_ids)
            details[record.requirement_id] = _flow_criteria(
                flow_id, flow, steps)
    return details


def _capability_dependencies(requirements, design: dict) -> list:
    """capability -> 먼저 서 있어야 하는 capability 들. 데이터에서 나온다.

    흐름의 `steps` 가 다른 capability 의 화면을 지나면(여정의 공유 표면이
    대표적이다), 그 화면이 먼저 서 있어야 흐름을 이을 수 있다. 규칙을 따로
    선언하지 않는 이유는 capability 개수와 같다 - 무엇이 무엇을 기다리는지는
    명세가 이미 말하고 있고, 여기서는 그것을 읽을 뿐이다.

    자기 capability 의 화면을 지나는 것은 의존이 아니다 - bundle 안의 unit
    순서(화면 unit 이 흐름 unit 앞)가 이미 그 순서를 말한다.
    """
    capability_of_screen = {
        record.requirement_id[len(SCREEN_REF_PREFIX):]:
            planning.capability_of(record)
        for record in requirements
        if record.kind == planning.SCREEN
    }
    steps_of_flow = {
        str(record.get("flow_id") or "").strip():
            [step.strip() for step in (record.get("steps") or ())
             if isinstance(step, str) and step.strip()]
        for record in (design.get("user_flows") or [])
        if isinstance(record, dict)
    }

    holders: list[str] = []
    earlier_of: dict[str, list[str]] = {}
    for record in requirements:
        if record.kind != planning.FLOW:
            continue
        holder = planning.capability_of(record)
        flow_id = record.requirement_id[len(FLOW_REF_PREFIX):]
        for screen_id in steps_of_flow.get(flow_id, ()):  # 검증은 details 가 한다
            earlier = capability_of_screen.get(screen_id)
            if earlier is None or earlier == holder:
                continue
            if holder not in earlier_of:
                holders.append(holder)
                earlier_of[holder] = []
            if earlier not in earlier_of[holder]:
                earlier_of[holder].append(earlier)
    return [(holder, earlier_of[holder]) for holder in holders]


def _unit_entries(bundles, tier_of: dict, details: dict,
                  constraints: list[str]) -> tuple[dict, ...]:
    """ExecutionUnit 하나를 하네스 task entry 하나로 옮긴다.

    ## entry 가 들고 다니는 것

        ref             unit_id (`u1`..) - 요청 안에서 유일하다
        requirements    실은 requirement_id 들. 커버리지 검사가 세는 값이다
        capability      어느 bundle 의 일인가 (되짚기용)
        tier            targeted | integration | full (`planning.assign_tiers`)
        depends_on      목록에서 앞선 ref 만 가리킨다

    ## depends_on 의 모양

    bundle 안에서는 unit 이 바로 앞 unit 을 가리킨다(사슬). bundle 의 첫
    unit 은 이 bundle 이 기다리는 capability 들의 **마지막** unit 을
    가리킨다. bundle 목록이 위상 정렬 순서이므로 모든 ref 는 항상 목록에서
    앞선 entry 다. `HarnessRunner.submit()` 이 이 칸을 하네스 `task_deps`
    로 그대로 옮긴다.
    """
    entries: list[dict] = []
    last_ref_of: dict[str, str] = {}
    position = 0
    for bundle in bundles:
        previous_ref: str | None = None
        for unit in bundle.units:
            position += 1
            if previous_ref is None:
                depends_on = [last_ref_of[name] for name in bundle.depends_on]
            else:
                depends_on = [previous_ref]
            lines = [
                line
                for requirement_id in unit.requirement_ids
                for line in details[requirement_id]
            ]
            entries.append({
                "ref": unit.unit_id,
                "objective": unit.objective,
                "priority": min(position, 5),
                "acceptance_criteria": [*lines, *constraints],
                "max_attempts": 3,
                "requirements": list(unit.requirement_ids),
                "capability": bundle.capability,
                "tier": tier_of[unit.unit_id],
                "depends_on": depends_on,
            })
            previous_ref = unit.unit_id
        last_ref_of[bundle.capability] = str(previous_ref)
    return tuple(entries)


def _assert_criteria_went_down(criteria: list,
                               request: EngineeringRequest) -> None:
    """ProductSpec 의 완료 조건이 전부 어느 unit 엔가 실렸는가.

    `_assert_design_went_down()` 과 같은 자리, 같은 철학이다 - 비교하는
    오른쪽은 **요청의 task 가 실제로 실은 requirement_id** 이고, 명세에서
    다시 계산하지 않는다. 묶다가 완료 조건 하나가 어느 unit 에도 실리지
    않으면, 그 조건은 판정하는 사람이 없는 채로 프로젝트가 끝난다.
    """
    carried = set(request.carried_requirement_ids())
    missing = [
        f"c{index}"
        for index in range(1, len(criteria) + 1)
        if f"c{index}" not in carried
    ]
    if not missing:
        return
    named = ", ".join(
        f"{requirement_id} ({criteria[int(requirement_id[1:]) - 1]!r})"
        for requirement_id in missing
    )
    raise AdapterError(
        f"ProductSpec 의 완료 조건 {len(missing)}개가 어느 unit 에도 실리지 "
        f"않았다: {named}. (실린 requirement: "
        f"{list(request.carried_requirement_ids())}) 실리지 않은 완료 조건은 "
        "아무도 만족시키지 않고 아무도 판정하지 않는다 - 그래서 요청을 "
        "만들지 않는다"
    )


def _screen_criteria(screen_id: str, screen: dict) -> list[str]:
    """이 화면이 무엇을 만족해야 만들어진 것인가.

    DesignSpec 이 이미 정해 둔 것만 옮긴다. 여기서 새로 정하지 않는다.
    """
    lines: list[str] = []

    primary_action = str(screen.get("primary_action") or "").strip()
    if primary_action:
        lines.append(f"화면 {screen_id} 의 주 동작 '{primary_action}' 이 동작한다")

    # 상태를 한 줄에 몰면 어느 상태를 빠뜨렸는지 보이지 않는다.
    lines += [
        f"화면 {screen_id} 가 {name} 상태를 다룬다"
        for name in _ordered_unique(screen.get("states"))
    ]

    responsive = str(screen.get("responsive_behavior") or "").strip()
    if responsive:
        lines.append(f"화면 {screen_id} 의 반응형 동작: {responsive}")

    lines += [
        f"화면 {screen_id} 는 디자인 컴포넌트 {component} 를 쓴다"
        for component in _ordered_unique(screen.get("components"))
    ]
    return lines


def _flow_steps(flow_id: str, position: int, flow: dict,
                screen_ids: list[str]) -> list[str]:
    """이 흐름이 지나는 화면들. 순서 그대로, 명세가 있는 화면만."""
    raw = flow.get("steps")
    if raw is None:
        raw = []
    if not isinstance(raw, (list, tuple)):
        raise AdapterError(
            f"DesignSpec.user_flows[{position}] ({flow_id}) 의 steps 가 목록이 "
            f"아니다 (받은 것: {type(raw).__name__}). 흐름은 화면을 순서대로 "
            f"잇는 것이므로 steps 는 screen_id 의 목록이어야 한다"
        )

    steps: list[str] = []
    for index, step in enumerate(raw):
        screen_id = step.strip() if isinstance(step, str) else ""
        if not screen_id:
            raise AdapterError(
                f"흐름 {flow_id} 의 steps[{index}] 가 screen_id 가 아니다 "
                f"(받은 값: {step!r}, 받은 것: {type(step).__name__}). 어느 "
                f"화면을 지나는지 말하지 않는 걸음은 이을 수 없다"
            )
        if screen_id not in screen_ids:
            raise AdapterError(
                f"흐름 {flow_id} 의 steps[{index}] 가 명세 없는 화면을 "
                f"가리킨다: {screen_id!r} (DesignSpec.screen_specs 에 있는 "
                f"화면: {screen_ids}). 만들어지지 않을 화면을 지나는 흐름은 "
                f"동작했는지 판정할 수 없다"
            )
        steps.append(screen_id)

    if not steps:
        raise AdapterError(
            f"흐름 {flow_id} (user_flows[{position}]) 의 steps 가 비어 있다. "
            f"흐름은 화면을 잇는 것이므로 지나는 화면이 없으면 이을 것이 없다"
        )
    return steps


def _flow_criteria(flow_id: str, flow: dict, steps: list[str]) -> list[str]:
    """이 흐름이 무엇을 만족해야 이어진 것인가.

    DesignSpec 이 이미 정해 둔 것만 옮긴다. 여기서 새로 정하지 않는다.
    걸음을 한 줄에 몰지 않는 이유는 화면 상태와 같다 - 몰면 어느 걸음이
    끊겼는지 보이지 않는다. 걸음마다 번호를 붙이므로 같은 화면으로 돌아오는
    흐름도 순서가 접히지 않는다.
    """
    lines: list[str] = []

    name = str(flow.get("name") or "").strip()
    feature_ref = str(flow.get("feature_ref") or "").strip()
    user_task = str(flow.get("user_task") or "").strip()

    if name:
        lines.append(f"흐름 {flow_id} ({name}) 가 끝까지 이어진다")
    if feature_ref:
        lines.append(f"흐름 {flow_id} 는 기능 {feature_ref} 에서 나온 흐름이다")
    if user_task:
        lines.append(
            f"흐름 {flow_id} 로 사용자가 '{user_task}' 를 끝낼 수 있다")

    lines.append(
        f"흐름 {flow_id} 는 화면을 " + " -> ".join(steps) + " 순서로 잇는다")
    lines += [
        f"흐름 {flow_id} 의 {index}번째 걸음: 화면 {screen_id}"
        for index, screen_id in enumerate(steps, start=1)
    ]
    return lines


def _assert_design_went_down(design: dict, request: EngineeringRequest) -> None:
    """DesignSpec 이 선언한 화면·흐름이 전부 task 로 내려갔는가.

    ## 무엇과 무엇을 비교하나

        선언된 것    DesignSpec.screen_specs / user_flows 를 그대로 읽는다
        내려간 것    request.screen_ids() / flow_ids() - **task 가 실제로
                     실은 requirement_id**

    내려간 쪽을 명세에서 다시 계산하면 안 된다. 번역과 같은 계산을 두 번
    하면 번역이 틀렸을 때 검사도 같이 틀리고, 검사는 항상 통과한다. 검사가
    보는 것은 "요청 안에 실제로 무엇이 있는가" 하나뿐이다.

    ## 예전 기록을 막지 않는다

    `screen_specs` 와 `user_flows` 가 둘 다 없거나 빈 v1 기록은 선언한 것이
    없으므로 빠진 것도 없다. 검사는 조용히 통과한다 - 새 검사가 예전 기록을
    막으면 되돌릴 수 없는 것을 막는 것이다.
    """
    missing_screens = _uncovered(
        design.get("screen_specs"), "screen_id", "screen_specs",
        request.screen_ids())
    missing_flows = _uncovered(
        design.get("user_flows"), "flow_id", "user_flows",
        request.flow_ids())
    if not missing_screens and not missing_flows:
        return

    parts = []
    if missing_screens:
        parts.append(
            f"screen_id {len(missing_screens)}개 누락: "
            + ", ".join(missing_screens))
    if missing_flows:
        parts.append(
            f"flow_id {len(missing_flows)}개 누락: "
            + ", ".join(missing_flows))
    raise AdapterError(
        "DesignSpec 이 선언한 화면·흐름이 task 로 내려가지 않았다 - "
        + " / ".join(parts)
        + f". (내려간 화면: {list(request.screen_ids())}, "
        f"내려간 흐름: {list(request.flow_ids())}) "
        "빠진 채로 적재하면 명세에만 있고 아무도 만들지 않는 화면이 생긴다 - "
        "그래서 요청을 만들지 않는다"
    )


def _uncovered(records, key: str, label: str,
               covered: tuple[str, ...]) -> list[str]:
    """선언된 것 중 요청에 없는 id. 선언 순서 그대로 **전부** 돌려준다.

    id 를 읽을 수 없는 기록(기록이 아니거나 id 가 비어 있다)은 `label[i]` 로
    부른다. 그런 기록은 번역이 이미 거부하므로 여기까지 오지 않지만, 언젠가
    번역이 조용히 건너뛰게 바뀌면 그 자리가 누락으로 보여야 한다 - 읽을 수
    없는 것을 없는 것으로 세면 검사가 스스로 눈을 감는다.
    """
    present = set(covered)
    missing = []
    for position, record in enumerate(records or []):
        raw = record.get(key) if isinstance(record, dict) else None
        declared = str(raw or "").strip() or f"{label}[{position}]"
        if declared not in present:
            missing.append(declared)
    return missing


def _ordered_unique(values) -> list[str]:
    """목록 순서를 지키면서 빈 값과 중복을 걷어낸다.

    같은 줄을 두 번 적어도 요구가 늘어나지는 않는다. 순서를 바꾸지 않는
    이유는 같은 입력이 항상 같은 요청이어야 하기 때문이다.
    """
    result: list[str] = []
    for value in (values or []):
        text = str(value).strip()
        if text and text not in result:
            result.append(text)
    return result


def _implementation_hints(design: dict) -> list[str]:
    """DesignSpec 이 이미 정해 둔 구현 후보. 여기서 새로 고르지 않는다."""
    return [
        f"{c['component_id']}({c.get('kind')}) -> {c['primitive']}"
        for c in (design.get("components") or [])
        if c.get("primitive")
    ]


def _request_ref(source_artifacts: tuple[str, ...]) -> str:
    """무엇으로부터 만들어진 요청인지의 지문.

    계산은 `company/freshness.py` 한 곳에 있다. 게이트가 같은 계산으로
    다시 만들어 대조하므로, 여기 따로 두면 어긋나는 순간 낡은 결과가
    통과하거나 낡지 않은 결과가 막힌다.
    """
    return freshness.request_fingerprint(source_artifacts)


#: `BUILDING -> BUILD_READY` 가 이 Adapter 가 여는 문이다. C1 게이트가
#: `EngineeringResult` 를 요구하고, 그 Artifact 를 만드는 곳은 여기뿐이다.
OPENS_TRANSITION = (state.BUILDING, state.BUILD_READY)
