"""Pure Office zone and behavior projection over read-only Web contracts.

Office zones and behaviors are presentation metadata.  This module never reads
or writes a canonical store; its only inputs are Snapshot v1 and Organization
v1 values that were already produced by the canonical read path.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import time
from typing import Any

from .contract import DIRECT, JOINED, UNKNOWN, bounded, redact


OFFICE_SCHEMA_VERSION = 1

WORK_QUEUE = "WORK_QUEUE"
PRODUCT_ANALYSIS = "PRODUCT_ANALYSIS"
DESIGN_STUDIO = "DESIGN_STUDIO"
ENGINEERING_FLOOR = "ENGINEERING_FLOOR"
QUALITY_SECURITY = "QUALITY_SECURITY"
OPERATIONS_DOCUMENTATION = "OPERATIONS_DOCUMENTATION"
TEST_LAB = "TEST_LAB"
REVIEW_ROOM = "REVIEW_ROOM"
HUMAN_APPROVAL = "HUMAN_APPROVAL"
BLOCKED_RECOVERY = "BLOCKED_RECOVERY"

NONE = "NONE"
GENERIC_WORK = "GENERIC_WORK"
VERIFY = "VERIFY"
REVIEW = "REVIEW"
WAIT_BLOCKED = "WAIT_BLOCKED"
ATTENTION = "ATTENTION"

ZONE_DEFINITIONS = (
    (WORK_QUEUE, "Work Queue"),
    (PRODUCT_ANALYSIS, "Product & Analysis"),
    (DESIGN_STUDIO, "Design Studio"),
    (ENGINEERING_FLOOR, "Engineering Floor"),
    (QUALITY_SECURITY, "Quality & Security"),
    (OPERATIONS_DOCUMENTATION, "Operations & Documentation"),
    (TEST_LAB, "Test Lab"),
    (REVIEW_ROOM, "Review Room"),
    (HUMAN_APPROVAL, "Human Approval"),
    (BLOCKED_RECOVERY, "Blocked / Recovery"),
)

DEPARTMENT_ZONES = {
    "product-analysis": PRODUCT_ANALYSIS,
    "design": DESIGN_STUDIO,
    "engineering": ENGINEERING_FLOOR,
    "quality-security": QUALITY_SECURITY,
    "operations-documentation": OPERATIONS_DOCUMENTATION,
}


class OfficeProjectionError(ValueError):
    """The supplied read contracts cannot be projected safely."""


@dataclass(frozen=True)
class OfficeLimits:
    max_tasks: int = 50
    max_employees: int = 50
    max_attention: int = 50
    max_anomalies: int = 50

    def __post_init__(self) -> None:
        for value in self.__dict__.values():
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError("office limits must be positive integers")


def _same(left: Any, right: Any) -> bool:
    return json.dumps(left, sort_keys=True, separators=(",", ":")) == json.dumps(
        right, sort_keys=True, separators=(",", ":"))


def _task_id(task_ref: Any) -> int | None:
    if not isinstance(task_ref, str) or not task_ref.startswith("harness-task:"):
        return None
    raw = task_ref.removeprefix("harness-task:")
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def behavior_for_state(state: str | None, *, active: bool) -> str:
    """Return visual intent only; never invent a finer-grained activity."""
    if not active:
        return NONE
    return {
        "RUNNING": GENERIC_WORK,
        "VERIFYING": VERIFY,
        "REVIEWING": REVIEW,
        "BLOCKED": WAIT_BLOCKED,
        "FAILED": ATTENTION,
        "PLANNED": ATTENTION,
        "READY": ATTENTION,
        "COMPLETED": ATTENTION,
    }.get(state, ATTENTION)


def _state_zone(state: str) -> str | None:
    return {
        "PLANNED": WORK_QUEUE,
        "READY": WORK_QUEUE,
        "VERIFYING": TEST_LAB,
        "REVIEWING": REVIEW_ROOM,
        "FAILED": BLOCKED_RECOVERY,
        "BLOCKED": BLOCKED_RECOVERY,
    }.get(state)


def _anomaly(kind: str, explanation: str, *, task_ref=None,
             assignment_ref=None, employee_ref=None, sources=()) -> dict:
    return {
        "type": kind,
        "severity": "ERROR",
        "explanation": explanation,
        "task_ref": task_ref,
        "assignment_ref": assignment_ref,
        "employee_ref": employee_ref,
        "sources": sorted(str(value) for value in sources if value),
    }


def _latest_rejections(snapshot: dict) -> list[dict]:
    latest: dict[tuple[Any, Any], dict] = {}
    for item in snapshot.get("approvals", {}).get("items", []):
        if not isinstance(item, dict):
            continue
        key = (item.get("project_id"), item.get("subject"))
        current = latest.get(key)
        marker = (item.get("created_at") or "", item.get("approval_id") or -1)
        current_marker = ((current or {}).get("created_at") or "",
                          (current or {}).get("approval_id") or -1)
        if current is None or marker > current_marker:
            latest[key] = item
    result = []
    for item in latest.values():
        if item.get("decision") != "rejected":
            continue
        result.append({
            "approval_ref": item.get("authority_reference") or (
                f"approval:{item.get('approval_id')}"),
            "project_ref": (f"company-project:{item.get('project_id')}"
                            if item.get("project_id") is not None else None),
            "subject": item.get("subject"),
            "status": "REJECTED",
            "zone_id": HUMAN_APPROVAL,
            "source": item.get("source") or "company.approval",
            "confidence": item.get("confidence") or DIRECT,
        })
    return sorted(result, key=lambda item: (
        str(item.get("project_ref") or ""), str(item.get("subject") or ""),
        str(item.get("approval_ref") or "")))


def project_office(snapshot: dict, organization: dict, *,
                   limits: OfficeLimits | None = None,
                   generated_at: str | None = None) -> dict:
    """Project matching Snapshot/Organization observations without mutation."""
    limits = limits or OfficeLimits()
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        raise OfficeProjectionError("Office requires Snapshot schema version 1")
    if not isinstance(organization, dict) or organization.get("schema_version") != 1:
        raise OfficeProjectionError("Office requires Organization schema version 1")

    snapshot_watermark = snapshot.get("watermark")
    organization_watermark = organization.get("canonical_watermark")
    watermark_match = _same(snapshot_watermark, organization_watermark)
    anomalies: list[dict] = []
    if not watermark_match:
        anomalies.append(_anomaly(
            "WATERMARK_MISMATCH",
            "Snapshot and Organization do not describe the same canonical observation.",
            sources=("snapshot.watermark", "organization.canonical_watermark")))

    departments = {item.get("department_id"): item
                   for item in organization.get("departments", {}).get("items", [])
                   if isinstance(item, dict)}
    employees = {item.get("employee_id"): item
                 for item in organization.get("employees", {}).get("items", [])
                 if isinstance(item, dict)}
    for department_id, item in departments.items():
        if item.get("human_only"):
            if item.get("employee_count"):
                anomalies.append(_anomaly(
                    "HUMAN_BOUNDARY_STAFFED",
                    "Human Governance cannot contain AI employees.",
                    sources=("organization.departments",)))
            continue
        if department_id not in DEPARTMENT_ZONES:
            anomalies.append(_anomaly(
                "UNSUPPORTED_DEPARTMENT",
                f"Department {department_id!r} has no audited Office work zone.",
                sources=("organization.departments",)))

    tasks_by_id = {item.get("task_id"): item
                   for item in snapshot.get("tasks", {}).get("items", [])
                   if isinstance(item, dict) and item.get("task_id") is not None}
    assignments = [item for item in
                   organization.get("active_assignments", {}).get("items", [])
                   if isinstance(item, dict)]
    assignments_by_task: dict[int, list[dict]] = {}
    for assignment in assignments:
        task_id = _task_id(assignment.get("task_ref"))
        if task_id is not None:
            assignments_by_task.setdefault(task_id, []).append(assignment)

    task_items = []
    for task_id in sorted(tasks_by_id, key=lambda value: (str(type(value)), str(value))):
        task = tasks_by_id[task_id]
        state = task.get("state")
        if state == "COMPLETED":
            continue
        task_assignments = assignments_by_task.get(task_id, [])
        zone = _state_zone(state) if isinstance(state, str) else None
        confidence = task.get("state_confidence") or UNKNOWN
        derived_from = [f"harness.task.state={state}"]
        assignment_refs = sorted(str(item.get("assignment_id"))
                                 for item in task_assignments
                                 if item.get("assignment_id"))
        if state == "RUNNING":
            if not task_assignments:
                zone = WORK_QUEUE
            else:
                work_zones = set()
                for assignment in task_assignments:
                    employee = employees.get(assignment.get("employee_id"))
                    department_id = (employee or {}).get("department_id")
                    department = departments.get(department_id)
                    if (department is None or department.get("human_only")
                            or department_id not in DEPARTMENT_ZONES):
                        continue
                    work_zones.add(DEPARTMENT_ZONES[department_id])
                if len(work_zones) == 1:
                    zone = next(iter(work_zones))
                    confidence = JOINED
                    derived_from.extend(f"runtime_assignment={ref}"
                                        for ref in assignment_refs)
                elif len(work_zones) > 1:
                    zone = None
                    anomalies.append(_anomaly(
                        "TASK_HAS_MULTIPLE_WORK_ZONES",
                        "Concurrent assignments place one RUNNING Task in different department zones.",
                        task_ref=f"harness-task:{task_id}",
                        sources=("harness.task", "organization.active_assignments")))
                else:
                    zone = None
        if zone is None:
            anomalies.append(_anomaly(
                "UNKNOWN_TASK_STATE" if state not in {"RUNNING"} else "UNRESOLVED_TASK_ZONE",
                f"Task state {state!r} cannot be projected to a truthful Office zone.",
                task_ref=f"harness-task:{task_id}", sources=(task.get("state_source"),)))
            continue
        task_items.append({
            "task_id": task_id,
            "task_ref": f"harness-task:{task_id}",
            "canonical_state": state,
            "zone_id": zone,
            "assignment_refs": assignment_refs,
            "source": task.get("state_source") or "harness.task",
            "confidence": confidence,
            "derived_from": derived_from,
        })

    employee_groups: dict[str, list[dict]] = {}
    for assignment in assignments:
        employee_groups.setdefault(str(assignment.get("employee_id") or ""), []).append(
            assignment)
    employee_items = []
    for employee_id in sorted(employee_groups):
        group = sorted(employee_groups[employee_id],
                       key=lambda item: str(item.get("assignment_id") or ""))
        profile = employees.get(employee_id)
        if profile is None:
            for assignment in group:
                anomalies.append(_anomaly(
                    "UNKNOWN_EMPLOYEE",
                    "An active RuntimeAssignment has no EmployeeProfile join.",
                    assignment_ref=assignment.get("assignment_id"),
                    sources=(assignment.get("runtime_source"),)))
            continue
        department_id = profile.get("department_id")
        department = departments.get(department_id)
        if (department is None or department.get("human_only")
                or department_id not in DEPARTMENT_ZONES):
            anomalies.append(_anomaly(
                "INVALID_EMPLOYEE_DEPARTMENT",
                "An active employee has no valid AI-staffed department work zone.",
                employee_ref=employee_id, sources=("presentation_registry",)))
            continue
        projected = []
        confidence = JOINED
        for assignment in group:
            assignment_id = assignment.get("assignment_id")
            task_id = _task_id(assignment.get("task_ref"))
            task = tasks_by_id.get(task_id)
            if task is None:
                confidence = UNKNOWN
                anomalies.append(_anomaly(
                    "ASSIGNMENT_WITHOUT_TASK",
                    "An active RuntimeAssignment has no matching canonical Task.",
                    assignment_ref=assignment_id, employee_ref=employee_id,
                    sources=(assignment.get("runtime_source"),)))
                projected.append({"assignment_id": assignment_id,
                                  "runtime_instance_id": assignment.get("runtime_instance_id"),
                                  "task_id": None, "canonical_task_state": None,
                                  "zone_id": None, "behavior": ATTENTION,
                                  "provider_provenance": assignment.get("provider_provenance")})
                continue
            state = task.get("state")
            if assignment.get("canonical_task_state") not in (None, state):
                anomalies.append(_anomaly(
                    "ASSIGNMENT_TASK_STATE_MISMATCH",
                    "Organization assignment state differs from the matching Snapshot Task.",
                    task_ref=f"harness-task:{task_id}", assignment_ref=assignment_id,
                    employee_ref=employee_id,
                    sources=(assignment.get("runtime_source"), task.get("state_source"))))
            if state == "RUNNING":
                zone = DEPARTMENT_ZONES[department_id]
            elif state in {"VERIFYING", "REVIEWING", "BLOCKED", "FAILED"}:
                zone = _state_zone(state)
            elif state in {"PLANNED", "READY"}:
                zone = WORK_QUEUE
                anomalies.append(_anomaly(
                    "ACTIVE_ASSIGNMENT_BEFORE_RUNNING",
                    "An active RuntimeAssignment is bound to a Task that has not started.",
                    task_ref=f"harness-task:{task_id}", assignment_ref=assignment_id,
                    employee_ref=employee_id,
                    sources=(assignment.get("runtime_source"), task.get("state_source"))))
            elif state == "COMPLETED":
                zone = BLOCKED_RECOVERY
                anomalies.append(_anomaly(
                    "COMPLETED_TASK_HAS_ACTIVE_ASSIGNMENT",
                    "A COMPLETED Task still has a live RuntimeAssignment.",
                    task_ref=f"harness-task:{task_id}", assignment_ref=assignment_id,
                    employee_ref=employee_id,
                    sources=(assignment.get("runtime_source"), task.get("state_source"))))
            else:
                zone = None
                confidence = UNKNOWN
                anomalies.append(_anomaly(
                    "UNKNOWN_TASK_STATE",
                    f"Task state {state!r} cannot define employee behavior.",
                    task_ref=f"harness-task:{task_id}", assignment_ref=assignment_id,
                    employee_ref=employee_id,
                    sources=(assignment.get("runtime_source"), task.get("state_source"))))
            projected.append({
                "assignment_id": assignment_id,
                "runtime_instance_id": assignment.get("runtime_instance_id"),
                "task_id": task_id,
                "canonical_task_state": state,
                "zone_id": zone,
                "behavior": behavior_for_state(state, active=True),
                "provider_provenance": assignment.get("provider_provenance"),
            })
            if assignment.get("runtime_confidence") not in {DIRECT, JOINED}:
                confidence = UNKNOWN
        zones = {item["zone_id"] for item in projected if item["zone_id"] is not None}
        behaviors = {item["behavior"] for item in projected}
        if len(zones) == 1 and len(behaviors) == 1:
            zone_id = next(iter(zones))
            behavior = next(iter(behaviors))
        else:
            zone_id = None
            behavior = ATTENTION
            if len(projected) > 1:
                anomalies.append(_anomaly(
                    "CONCURRENT_ASSIGNMENT_CONFLICT",
                    "One EmployeeProfile has concurrent assignments with different Office intents.",
                    employee_ref=employee_id,
                    sources=("organization.active_assignments",)))
        employee_items.append({
            "employee_id": employee_id,
            "employee_ref": f"employee:{employee_id}",
            "department_id": department_id,
            "zone_id": zone_id,
            "behavior": behavior,
            "assignment_ids": [item["assignment_id"] for item in projected],
            "task_ids": sorted({item["task_id"] for item in projected
                                if item["task_id"] is not None}),
            "active_assignments": projected,
            "profile_source": profile.get("profile_source") or "presentation_registry",
            "runtime_source": "organization.active_assignments",
            "runtime_confidence": confidence,
        })

    unassigned = organization.get("unassigned_runtime", {}).get("items", [])
    for item in unassigned:
        if not isinstance(item, dict):
            continue
        anomalies.append(_anomaly(
            "UNASSIGNED_RUNTIME",
            "A live RuntimeAssignment has no stable EmployeeProfile; no employee marker was created.",
            task_ref=(f"harness-task:{item.get('task_id')}"
                      if item.get("task_id") is not None else None),
            assignment_ref=item.get("assignment_id"),
            sources=("organization.unassigned_runtime",)))

    human_items = _latest_rejections(snapshot)
    attention_items = []
    for item in snapshot.get("attention", {}).get("items", []):
        if not isinstance(item, dict) or item.get("type") in {"BLOCKED", "FAILED"}:
            continue
        attention_items.append({
            "type": item.get("type"),
            "task_ref": (f"harness-task:{item.get('task_id')}"
                         if item.get("task_id") is not None else None),
            "project_ref": (f"company-project:{item.get('project_id')}"
                            if item.get("project_id") is not None else None),
            "zone_id": BLOCKED_RECOVERY,
            "reason": item.get("reason"),
            "source": item.get("source"),
            "confidence": item.get("confidence") or UNKNOWN,
        })
    attention_items.sort(key=lambda item: (
        str(item.get("type") or ""), str(item.get("task_ref") or ""),
        str(item.get("project_ref") or "")))

    anomalies.sort(key=lambda item: (
        item["type"], str(item.get("task_ref") or ""),
        str(item.get("assignment_ref") or ""), str(item.get("employee_ref") or "")))
    blocking_projection_error = any(item["type"] in {
        "WATERMARK_MISMATCH", "UNSUPPORTED_DEPARTMENT",
        "HUMAN_BOUNDARY_STAFFED", "INVALID_EMPLOYEE_DEPARTMENT",
        "UNKNOWN_TASK_STATE",
    } for item in anomalies)
    source_partial = bool(snapshot.get("meta", {}).get("partial")) or bool(
        organization.get("meta", {}).get("partial"))
    source_consistent = bool(snapshot.get("meta", {}).get("consistent")) and bool(
        organization.get("meta", {}).get("consistent"))
    consistent = watermark_match and source_consistent and not blocking_projection_error
    partial = source_partial or blocking_projection_error

    task_items.sort(key=lambda item: (item["zone_id"], str(item["task_id"])))
    employee_items.sort(key=lambda item: item["employee_id"])
    zone_task_counts = {zone_id: 0 for zone_id, _ in ZONE_DEFINITIONS}
    zone_employee_counts = {zone_id: 0 for zone_id, _ in ZONE_DEFINITIONS}
    zone_attention_counts = {zone_id: 0 for zone_id, _ in ZONE_DEFINITIONS}
    for item in task_items:
        zone_task_counts[item["zone_id"]] += 1
    for item in employee_items:
        if item["zone_id"] in zone_employee_counts:
            zone_employee_counts[item["zone_id"]] += 1
    zone_attention_counts[HUMAN_APPROVAL] = len(human_items)
    for item in attention_items:
        zone_attention_counts[item["zone_id"]] += 1
    zones = [{
        "zone_id": zone_id, "label": label,
        "task_count": zone_task_counts[zone_id],
        "active_employee_count": zone_employee_counts[zone_id],
        "attention_count": zone_attention_counts[zone_id],
        "presentation_source": "office_projection.zone_registry",
    } for zone_id, label in ZONE_DEFINITIONS]

    result = {
        "schema_version": OFFICE_SCHEMA_VERSION,
        "meta": {
            "generated_at": generated_at or datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"),
            "authority": "PRESENTATION_PROJECTION",
            "consistent": consistent,
            "partial": partial,
            "consistency_reason": (None if consistent else
                                   "projection_inputs_not_consistent"),
        },
        "canonical_watermark": snapshot_watermark if watermark_match else None,
        "observed_watermarks": {
            "snapshot": snapshot_watermark,
            "organization": organization_watermark,
        },
        "zones": bounded(zones, total=len(zones), limit=len(ZONE_DEFINITIONS)),
        "tasks": bounded(task_items, total=len(task_items), limit=limits.max_tasks,
                         detail_ref="office-tasks"),
        "employees": bounded(employee_items, total=len(employee_items),
                             limit=limits.max_employees,
                             detail_ref="office-employees"),
        "human_approval": bounded(human_items, total=len(human_items),
                                  limit=limits.max_attention,
                                  detail_ref="office-human-approval"),
        "attention": bounded(attention_items, total=len(attention_items),
                             limit=limits.max_attention,
                             detail_ref="office-attention"),
        "anomalies": bounded(anomalies, total=len(anomalies),
                             limit=limits.max_anomalies,
                             detail_ref="office-anomalies"),
        "counts": {
            "active_task_count": len(task_items),
            "active_employee_count": len(employee_items),
            "human_approval_count": len(human_items),
            "anomaly_count": len(anomalies),
            "human_governance_ai_employee_count": sum(
                1 for item in employees.values()
                if item.get("department_id") == "human-governance"),
        },
        "semantics": {
            "inactive_employee_behavior": NONE,
            "office_is_authority": False,
            "animation_included": False,
        },
    }
    return redact(result)


class OfficeBuilder:
    """Build a projection from the existing Snapshot and Organization readers."""

    def __init__(self, snapshot_builder, organization_builder, *,
                 limits: OfficeLimits | None = None) -> None:
        self.snapshot_builder = snapshot_builder
        self.organization_builder = organization_builder
        self.limits = limits or OfficeLimits()

    def build(self) -> dict:
        snapshot = self.snapshot_builder.build()
        organization = self.organization_builder.build()
        return project_office(snapshot, organization, limits=self.limits)


def serialized_size_report(office: dict) -> dict:
    """Measure Office bytes without embedding self-referential measurements."""
    encode = lambda value: len(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    sections = {key: encode(value) for key, value in office.items()}
    return {
        "total_bytes": encode(office),
        "section_bytes": sections,
        "largest_section": max(sections, key=sections.get) if sections else None,
    }


def measured_build(builder: OfficeBuilder) -> tuple[dict, float]:
    """Small measurement seam for smoke/evidence; no persistence or cache."""
    started = time.monotonic()
    value = builder.build()
    return value, round((time.monotonic() - started) * 1000, 3)
