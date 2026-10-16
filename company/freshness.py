"""EngineeringResult 가 **현재 명세에서 나온 것인지** 판정한다.

## 왜 이 검사가 있나

Project 3 에서 실제로 있었던 일이다. EngineeringResult 는
`ProductSpec-8453adfa6923` + `DesignSpec-4c06bf1ec644` (요청 지문
`338987fc3e2c`) 에서 나왔는데, 그 뒤 명세가 개정돼 현재 명세는
`ProductSpec-a1c31ded207e` + `DesignSpec-e1a7bcf992fe` (지문 `58142d68347f`)
가 됐다. 그런데도 프로젝트는 RELEASE_READY 를 유지했다 — 게이트가
"EngineeringResult 가 있는가"만 보고 "**어느 명세의** 결과인가"는 보지
않았기 때문이다. 낡은 결과로 출시하면 개정된 명세는 아무도 만들지 않은
채로 나간다.

## 무엇을 보나

`BUILD_READY` `RELEASE_READY` `LAUNCHED` 로 가는 길에서, EngineeringResult 의
출처를 현재 ProductSpec / DesignSpec 과 대조한다. 판정 근거는 세 겹이다.

    1. `source_artifacts`  — 결과가 스스로 밝힌 출처 (가장 정확하다)
    2. `request_ref`       — 출처 명세들의 지문. 현재 명세로 다시 계산해 대조한다
    3. 적재 기록           — 둘 다 없는 예전 결과는 department_runs 의
                             submitted 행 note 첫 토큰 `request=<12자리>` 로 되짚는다

셋 다 없으면 **통과시키지 않는다.** 출처를 알 수 없는 결과를 통과시키면
이 검사는 있으나 마나가 된다. 다시 적재(submit)하고 다시 collect 하면
lineage 칸이 채워져서 풀린다.

`BUILDING -> BUILD_READY` 에는 처음에 이 규칙을 걸지 않았다. 결과를
**만드는** 것까지는 낡은 명세로도 할 수 있고 **내보내는** 것이 문제라고 봤기
때문이다. 그 유예는 표시 층이 생기면서 뒤집혔다 — `gates.revalidate` 가 같은
표를 `(들어온 출발 상태, 지금 상태)` 로 읽으므로, 키가 없는 전이는 **점유 중인
상태의 재평가도 건너뛴다.** 그래서 낡은 결과로 들어온 BUILD_READY 가 스스로를
"아직 만족한다" 고 보고하고, 정작 freshness 로 막힐 다음 행동을 지시했다.
낡음이 태어나는 자리가 낡음을 모르면 나머지가 소용없다. 어느 전이에 거는지는
`company/gates.py` 의 FRESHNESS 표가 정한다 - 판정 규칙은 여기 그대로다.

## 왜 요청 지문 계산이 여기에 있나

`request_ref` 는 적재하는 쪽(Adapter)이 만들고 판정하는 쪽(여기)이 다시
계산해 대조한다. 계산이 두 곳에 따로 있으면 언젠가 어긋나서, 낡지 않은
결과가 막히거나 낡은 결과가 통과한다. 그래서 계산은 여기 한 곳에 두고
Adapter 가 이것을 가져다 쓴다. Project Design 의 별도 버전이 있는 경우에만
Project Artifact 소유자의 기존 governed Review 판정에 위임해 그 정확한
버전을 대조한다. 이 의존성은 Company 내부 Project Artifact 경계에 한정된다.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Sequence
from pathlib import Path

#: department_runs 에서 적재 기록을 찾을 때 쓰는 값.
#: `company/adapters/engineering.py` 의 DEPARTMENT / SUBMITTED 와 같아야 한다.
#: (Adapter 는 harness 를 import 하는 유일한 파일이라 여기서 가져올 수 없다.
#: 같음은 tests/test_company.py 가 단언한다.)
DEPARTMENT = "engineering"
SUBMITTED = "submitted"

#: 막혔을 때 무엇을 하면 풀리는지. 모든 이유 문자열에 이 안내가 담긴다.
REMEDY = "현재 명세로 다시 적재(submit)하고 다시 collect 해야 한다"


def request_fingerprint(source_artifacts: Sequence[str]) -> str:
    """무엇으로부터 만들어진 요청인지의 지문. 같은 명세면 같은 값이다.

    Adapter 의 `_request_ref` 가 이것을 그대로 쓴다. 모양을 바꾸면 이미
    적재된 기록의 `request=` 토큰과 대조할 수 없게 된다.
    """
    digest = hashlib.sha256("\0".join(source_artifacts).encode("utf-8"))
    return digest.hexdigest()[:12]


def problems(
    conn: sqlite3.Connection,
    project_id: int,
    result: dict,
    product_spec: dict,
    design_spec: dict,
) -> list[str]:
    """낡았으면 이유 목록, 현재 명세의 결과면 빈 목록.

    이유에는 **현재 명세의 artifact_id** 와 **결과가 나온 명세의
    artifact_id(또는 request_ref)** 를 함께 적는다. "낡았다"만 적으면
    사람이 무엇을 다시 만들어야 하는지 알 수 없다.
    """
    current_product = str(product_spec["artifact_id"])
    current_design = str(design_spec["artifact_id"])

    source_reasons = _project_source_problems(conn, project_id, result)
    sources = [str(item) for item in (result.get("source_artifacts") or [])]
    if sources:
        project_design = _current_project_design_id(conn, project_id)
        project_links = conn.execute(
            "SELECT project_id,logical_kind,artifact_id"
            " FROM project_artifact_links"
        ).fetchall()
        known_project_designs = {
            str(row["artifact_id"]) for row in project_links
            if row["logical_kind"] == "DESIGN_SPEC"
        }
        current_has_project_design = any(
            row["project_id"] == project_id and
            row["logical_kind"] == "DESIGN_SPEC"
            for row in project_links
        )
        linked_sources = {
            str(row["artifact_id"]) for row in project_links
            if row["project_id"] == project_id
        }
        return _judge_sources(current_product, current_design, sources,
                              project_design=project_design,
                              known_project_designs=known_project_designs,
                              linked_sources=linked_sources,
                              require_linked_sources=current_has_project_design) + source_reasons

    ref = str(result.get("request_ref") or "").strip()
    if ref:
        return (_judge_ref(current_product, current_design, ref,
                           origin="EngineeringResult.request_ref") + source_reasons)

    ref = _submitted_request_ref(conn, project_id,
                                 str(result.get("goal_ref") or ""))
    if ref:
        return (_judge_ref(current_product, current_design, ref,
                           origin="적재 기록(department_runs.note)의 request")
                + source_reasons)

    return [
        "EngineeringResult 가 어느 명세에서 나왔는지 알 수 없다 - "
        "source_artifacts 도 request_ref 도 적재 기록(department_runs)도 없다. "
        f"출처 없는 결과는 통과시키지 않는다. 현재 명세 "
        f"(ProductSpec {current_product} + DesignSpec {current_design}) 로 "
        f"{REMEDY}"
    ] + source_reasons


def _project_source_problems(conn: sqlite3.Connection, project_id: int,
                             result: dict) -> list[str]:
    """An exact customer source identity is independent of spec lineage."""
    binding = conn.execute(
        "SELECT 1 FROM project_source_bindings WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if binding is None:
        return []
    main = next((row[2] for row in conn.execute("PRAGMA database_list")
                 if row[1] == "main"), "")
    if not main:
        return ["ENGINEERING_PROJECT_SOURCE_UNAVAILABLE"]
    from .project_source import source_identity, ProjectSourceError
    try:
        current = source_identity(conn, Path(main).resolve().parent.parent,
                                  project_id)
    except ProjectSourceError:
        return ["ENGINEERING_PROJECT_SOURCE_UNAVAILABLE"]
    if result.get("fingerprint") != current["source_fingerprint"]:
        return ["ENGINEERING_PROJECT_SOURCE_STALE"]
    return []


def _current_project_design_id(conn: sqlite3.Connection,
                               project_id: int) -> str | None:
    """Resolve the exact reviewed Project Design identity, if one exists.

    Project delivery may advance a versioned DESIGN_SPEC after the older
    Company DesignSpec was first created. EngineeringResult.source_artifacts
    records the actual Project handoff artifact ID, not a rewritten Company ID.
    Delegate Review eligibility to the Project Artifact owner, which uses the
    same governed Review contract as the delivery Gate.
    """
    main = next((row[2] for row in conn.execute("PRAGMA database_list")
                 if row[1] == "main"), "")
    if not main:
        return None
    root = Path(main).resolve().parent.parent
    from .delivery_spine import current_reviewed_project_design_id
    return current_reviewed_project_design_id(conn, root, project_id)


def _judge_sources(current_product: str, current_design: str,
                   sources: list[str], *, project_design: str | None = None,
                   known_project_designs: set[str] | None = None,
                   linked_sources: set[str] | None = None,
                   require_linked_sources: bool = False
                   ) -> list[str]:
    """결과가 밝힌 출처와 현재 명세를 명세별로 대조한다."""
    reasons = []
    project_sources = set(sources) & (known_project_designs or set())
    # A legacy Company Design ID must not mask an explicitly declared old or
    # foreign Project Design. When Project lineage is present it must be the
    # exact current, independently reviewed version and no other version.
    if project_sources and project_sources != {project_design}:
        reasons.append(
            "EngineeringResult 가 낡았거나 다른 Project의 DesignSpec을 함께 "
            "출처로 기록했다. 현재 검토된 Project DesignSpec만 허용한다. "
            f"{REMEDY}"
        )
    if require_linked_sources:
        permitted = {current_product, current_design} | (linked_sources or set())
        unlinked = set(sources) - permitted
        if unlinked:
            reasons.append(
                "EngineeringResult 의 추가 출처가 현재 Project Artifact 링크로 "
                "입증되지 않는다. 삭제된 구버전이나 다른 Project 출처를 "
                f"허용하지 않는다: {','.join(sorted(unlinked))}. {REMEDY}"
            )
    for label, current_id in (("ProductSpec", current_product),
                              ("DesignSpec", current_design)):
        if current_id in sources or (label == "DesignSpec" and
                                     project_design is not None and
                                     project_design in sources):
            continue
        stale = next(
            (item for item in sources if item.startswith(f"{label}-")), None)
        origin = stale or ("source_artifacts=" + ",".join(sources))
        reasons.append(
            f"EngineeringResult 가 낡았다: 현재 {label} 은 {current_id} 인데 "
            f"결과는 {origin} 에서 나왔다. {REMEDY}"
        )
    return reasons


def _judge_ref(current_product: str, current_design: str, ref: str,
               origin: str) -> list[str]:
    """출처 지문을 현재 명세로 다시 계산한 지문과 대조한다."""
    expected = request_fingerprint([current_product, current_design])
    if ref == expected:
        return []
    return [
        f"EngineeringResult 가 낡았다: 현재 명세 "
        f"(ProductSpec {current_product} + DesignSpec {current_design}) 의 "
        f"지문은 {expected} 인데, {origin} 은 {ref} 다. {REMEDY}"
    ]


def _submitted_request_ref(conn: sqlite3.Connection, project_id: int,
                           goal_ref: str) -> str:
    """이 결과를 적재할 때 남은 요청 지문. 없으면 빈 문자열.

    external_ref 가 결과의 goal_ref 와 같은 submitted 행의 note 첫 토큰
    `request=<12자리>` 만 읽는다. 지금 최신 명세로 다시 만들어 채우지
    않는다 — 기록에 없는 것을 지어내면 lineage 가 거짓말을 한다.
    """
    if not goal_ref:
        return ""
    rows = conn.execute(
        "SELECT note FROM department_runs"
        " WHERE project_id = ? AND department = ? AND status = ?"
        " AND external_ref = ? ORDER BY id",
        (project_id, DEPARTMENT, SUBMITTED, goal_ref),
    ).fetchall()
    for row in reversed(rows):
        tokens = (row["note"] or "").split()
        if tokens and tokens[0].startswith("request="):
            ref = tokens[0][len("request="):]
            if ref:
                return ref
    return ""
