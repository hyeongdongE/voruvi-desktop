"""Versioned presentation roster joined only to explicit runtime assignments."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from .contract import DIRECT, JOINED, UNKNOWN, bounded, redact
from .sources.registry import EXCLUDED_AGENT_IDS


ORGANIZATION_SCHEMA_VERSION = 1
DEFAULT_PROFILE_PATH = Path(__file__).with_name("organization_profiles.json")


class OrganizationConfigError(ValueError):
    """Presentation registry is invalid; never fabricate a fallback roster."""


def _required_text(item: dict, key: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise OrganizationConfigError(f"{key} must be a non-empty string")
    return value.strip()


def _unique(items: list[dict], key: str) -> None:
    values = [_required_text(item, key) for item in items]
    if len(values) != len(set(values)):
        raise OrganizationConfigError(f"duplicate {key}")


class ProfileRegistry:
    """Load human-editable metadata and read-only production manifests."""

    def __init__(self, profile_path: Path | str = DEFAULT_PROFILE_PATH,
                 manifest_directory: Path | str | None = None) -> None:
        self.profile_path = Path(profile_path)
        self.manifest_directory = Path(manifest_directory or
                                       Path(__file__).parents[1] / "registry" / "seed")

    def _manifests(self) -> tuple[dict[str, dict], set[str]]:
        if not self.manifest_directory.is_dir():
            raise OrganizationConfigError("production manifest catalog unavailable")
        production, excluded = {}, set()
        for path in sorted(self.manifest_directory.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                agent_id = _required_text(raw, "agent_id")
            except (OSError, ValueError, TypeError) as exc:
                raise OrganizationConfigError("production manifest catalog invalid") from exc
            if agent_id in EXCLUDED_AGENT_IDS:
                excluded.add(agent_id)
            else:
                if agent_id in production:
                    raise OrganizationConfigError("duplicate production manifest agent_id")
                production[agent_id] = raw
        return production, excluded

    def load(self) -> dict:
        try:
            payload = self.profile_path.read_bytes()
            raw = json.loads(payload.decode("utf-8"))
        except (OSError, UnicodeError, ValueError, TypeError) as exc:
            raise OrganizationConfigError("organization profile registry unavailable") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise OrganizationConfigError("unsupported organization profile schema")
        departments = raw.get("departments")
        employees = raw.get("employees")
        if not isinstance(departments, list) or not isinstance(employees, list):
            raise OrganizationConfigError("departments and employees must be lists")
        _unique(departments, "department_id")
        _unique(employees, "employee_id")
        _unique(employees, "display_name")
        _unique(employees, "avatar_key")
        production, excluded = self._manifests()
        department_map = {}
        for department in departments:
            department_id = _required_text(department, "department_id")
            for key in ("display_name", "description", "mapping_rationale"):
                _required_text(department, key)
            if not isinstance(department.get("human_only"), bool):
                raise OrganizationConfigError("department human_only must be boolean")
            if not isinstance(department.get("sort_order"), int):
                raise OrganizationConfigError("department sort_order must be integer")
            for key in ("mapped_categories", "mapped_capabilities"):
                if not isinstance(department.get(key), list):
                    raise OrganizationConfigError(f"department {key} must be a list")
            department_map[department_id] = department

        manifests_seen: set[str] = set()
        enabled = []
        department_counts = {department_id: 0 for department_id in department_map}
        for employee in employees:
            for key in ("employee_id", "display_name", "department_id", "job_title",
                        "agent_manifest_id", "avatar_key"):
                _required_text(employee, key)
            forbidden_runtime = {"provider", "current_task", "current_state",
                                 "current_run", "current_progress"}
            if forbidden_runtime.intersection(employee):
                raise OrganizationConfigError("runtime/provider fields cannot be part of employee identity")
            identity = " ".join(str(employee[key]).lower() for key in
                                ("employee_id", "display_name", "job_title", "avatar_key"))
            if "codex" in identity or "claude" in identity:
                raise OrganizationConfigError("provider cannot be used as employee identity")
            if not isinstance(employee.get("sort_order"), int):
                raise OrganizationConfigError("employee sort_order must be integer")
            if not isinstance(employee.get("enabled"), bool):
                raise OrganizationConfigError("employee enabled must be boolean")
            department = department_map.get(employee["department_id"])
            if department is None:
                raise OrganizationConfigError("employee references unknown department")
            if department["human_only"]:
                raise OrganizationConfigError("human-only department cannot contain AI employees")
            manifest_id = employee["agent_manifest_id"]
            if manifest_id in excluded or manifest_id in EXCLUDED_AGENT_IDS:
                raise OrganizationConfigError("fixture manifest cannot become an employee")
            manifest = production.get(manifest_id)
            if manifest is None:
                raise OrganizationConfigError("employee references unknown production manifest")
            if manifest_id in manifests_seen:
                raise OrganizationConfigError("one-to-one roster has duplicate manifest mapping")
            manifests_seen.add(manifest_id)
            categories = set(department["mapped_categories"])
            capabilities = set(department["mapped_capabilities"])
            if (manifest.get("category") not in categories
                    and not capabilities.intersection(manifest.get("capabilities") or [])):
                raise OrganizationConfigError("manifest has no audited department mapping")
            if employee["enabled"]:
                enabled.append(employee)
                department_counts[employee["department_id"]] += 1
        for department_id, department in department_map.items():
            count = department_counts[department_id]
            if department["human_only"] and count:
                raise OrganizationConfigError("human-only department cannot contain AI employees")
            if not department["human_only"] and count == 0:
                raise OrganizationConfigError("unsupported decorative department")
        if raw.get("require_complete_roster") is not True:
            raise OrganizationConfigError("complete production roster must be explicit")
        if {item["agent_manifest_id"] for item in enabled} != set(production):
            raise OrganizationConfigError("enabled employees must exactly cover production manifests")
        revision = hashlib.sha256(payload).hexdigest()
        return {"schema_version": 1, "revision": revision,
                "departments": sorted(departments, key=lambda x: (x["sort_order"], x["department_id"])),
                "employees": sorted(enabled, key=lambda x: (x["department_id"], x["sort_order"], x["employee_id"])),
                "manifests": production, "excluded_manifest_ids": sorted(excluded)}


class OrganizationBuilder:
    """Project profiles and explicit assignments without owning runtime state."""

    def __init__(self, snapshot_builder, *, profile_path: Path | str = DEFAULT_PROFILE_PATH,
                 manifest_directory: Path | str | None = None,
                 max_departments: int = 20, max_employees: int = 50,
                 max_assignments: int = 50) -> None:
        self.snapshot_builder = snapshot_builder
        if manifest_directory is None:
            registry_source = getattr(snapshot_builder, "sources", {}).get("registry")
            manifest_directory = getattr(registry_source, "seed_directory", None)
        self.registry = ProfileRegistry(profile_path, manifest_directory)
        self.max_departments = max_departments
        self.max_employees = max_employees
        self.max_assignments = max_assignments
        if min(max_departments, max_employees, max_assignments) < 1:
            raise ValueError("organization limits must be positive")

    def build(self) -> dict:
        snapshot = self.snapshot_builder.build()
        if snapshot.get("schema_version") != 1:
            raise OrganizationConfigError("organization requires Snapshot schema version 1")
        registry = self.registry.load()
        profiles_by_manifest = {item["agent_manifest_id"]: item
                                for item in registry["employees"]}
        tasks = {item["task_id"]: item for item in snapshot.get("tasks", {}).get("items", [])}
        joined, unassigned = [], []
        seen_assignments = set()
        candidates = snapshot.get("agents", {}).get("active_assignments", {}).get("items", [])
        for raw in candidates:
            if not isinstance(raw, dict) or raw.get("active") is not True:
                continue
            assignment_id = raw.get("assignment_id")
            agent_id = raw.get("agent_id")
            if not isinstance(assignment_id, str) or not assignment_id:
                continue
            if assignment_id in seen_assignments:
                raise OrganizationConfigError("duplicate active assignment_id")
            seen_assignments.add(assignment_id)
            profile = profiles_by_manifest.get(agent_id)
            if profile is None:
                unassigned.append({
                    "assignment_id": assignment_id, "agent_manifest_id": agent_id,
                    "runtime_instance_id": raw.get("runtime_instance_id"),
                    "task_id": raw.get("task_id"),
                    "attempt_number": raw.get("attempt_number"),
                    "run_ref": raw.get("run_ref"),
                    "employee_id": None, "join_confidence": UNKNOWN,
                    "reason": "NO_EMPLOYEE_PROFILE_FOR_EXPLICIT_AGENT_ID",
                })
                continue
            task_id = raw.get("task_id")
            task = tasks.get(task_id)
            source_confidence = raw.get("confidence")
            runtime_confidence = (JOINED if source_confidence in {DIRECT, JOINED}
                                  else UNKNOWN)
            joined.append({
                "assignment_id": assignment_id,
                "runtime_instance_id": raw.get("runtime_instance_id"),
                "employee_id": profile["employee_id"],
                "agent_manifest_id": agent_id,
                "task_ref": f"harness-task:{task_id}" if task is not None else None,
                "attempt_number": raw.get("attempt_number"),
                "run_ref": raw.get("run_ref"),
                "canonical_task_state": task.get("state") if task is not None else None,
                "role": raw.get("role"),
                "provider_provenance": raw.get("provider_provenance"),
                "started_at": raw.get("started_at"),
                "runtime_source": raw.get("source"),
                "runtime_confidence": runtime_confidence,
            })
        joined.sort(key=lambda x: (x["employee_id"], x["assignment_id"]))
        unassigned.sort(key=lambda x: x["assignment_id"])
        assignments_by_employee: dict[str, list[str]] = {}
        for item in joined:
            assignments_by_employee.setdefault(item["employee_id"], []).append(
                item["assignment_id"])

        employees = []
        for profile in registry["employees"]:
            manifest = registry["manifests"][profile["agent_manifest_id"]]
            refs = assignments_by_employee.get(profile["employee_id"], [])
            employees.append({
                **profile,
                "profile_source": "presentation_registry",
                "declared_capabilities": sorted(manifest.get("capabilities") or []),
                "manifest_category": manifest.get("category"),
                "manifest_source": "registry.seed",
                "manifest_confidence": JOINED,
                "assignment_status": "ASSIGNED" if refs else "NO_ACTIVE_ASSIGNMENT",
                "active_assignment_refs": refs,
            })
        counts = {department["department_id"]: 0 for department in registry["departments"]}
        for employee in employees:
            counts[employee["department_id"]] += 1
        departments = [{**item, "employee_count": counts[item["department_id"]],
                        "profile_source": "presentation_registry"}
                       for item in registry["departments"]]
        result = {
            "schema_version": ORGANIZATION_SCHEMA_VERSION,
            "meta": {
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "authority": "PRESENTATION_PROJECTION",
                "partial": bool(snapshot.get("meta", {}).get("partial")),
                "consistent": bool(snapshot.get("meta", {}).get("consistent")),
            },
            "profile_revision": registry["revision"],
            "canonical_watermark": snapshot.get("watermark"),
            "departments": bounded(departments, total=len(departments),
                                   limit=self.max_departments),
            "employees": bounded(employees, total=len(employees),
                                 limit=self.max_employees),
            "active_assignments": bounded(joined, total=len(joined),
                                           limit=self.max_assignments),
            "unassigned_runtime": bounded(unassigned, total=len(unassigned),
                                          limit=self.max_assignments),
            "counts": {"roster_count": len(employees),
                       "active_assignment_count": len(joined),
                       "unassigned_runtime_count": len(unassigned)},
        }
        return redact(result)
