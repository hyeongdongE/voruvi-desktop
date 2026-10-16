"""Canonical, bounded and read-only Web Snapshot builder."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from .contract import SnapshotLimits, bounded, DIRECT, JOINED, UNKNOWN, redact
from .read_only import SourceReadError, safe_error
from .sources import (
    CompanySource, HarnessSource, KnowledgeSource, RegistrySource,
    SessionSource, SupervisorSource,
)


SCHEMA_VERSION = 1
PROVIDER_FAILURES = frozenset({
    "FAILED", "INTERRUPTED", "USAGE_LIMIT", "TIMEOUT", "CANCELLED",
    "HUMAN_REQUIRED", "UNSUPPORTED",
})


@dataclass(frozen=True)
class SnapshotScope:
    company_session_id: str
    harness_goal_id: int | None = None
    project_id: int | None = None

    def __post_init__(self) -> None:
        if not self.company_session_id.strip():
            raise ValueError("company_session_id is required")
        if self.harness_goal_id is not None and self.harness_goal_id < 1:
            raise ValueError("harness_goal_id must be positive")
        if self.project_id is not None and self.project_id < 1:
            raise ValueError("project_id must be positive")


def _supervisor_runs(root: Path) -> Path:
    home = Path(os.environ.get("SUPERVISOR_HOME") or Path.home() / ".supervisor")
    digest = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:12]
    return home / "projects" / f"{root.name}-{digest}" / "runs"


def _same(left: Any, right: Any) -> bool:
    return json.dumps(left, sort_keys=True, separators=(",", ":")) == json.dumps(
        right, sort_keys=True, separators=(",", ":"))


class SnapshotBuilder:
    """Join observations; never creates, migrates or updates a source."""

    def __init__(self, root: Path | str, scope: SnapshotScope, *,
                 limits: SnapshotLimits | None = None,
                 harness_database: Path | str | None = None,
                 company_database: Path | str | None = None,
                 registry_directory: Path | str | None = None,
                 supervisor_runs_directory: Path | str | None = None,
                 sources: dict[str, Any] | None = None) -> None:
        self.root = Path(root).resolve()
        self.scope = scope
        self.limits = limits or SnapshotLimits()
        harness_path = Path(harness_database) if harness_database else (
            self.root / "_workspace" / "harness.db")
        company_path = Path(company_database) if company_database else (
            self.root / "_workspace" / "company.db")
        self.sources = sources or {
            "session": SessionSource(harness_path, scope.company_session_id),
            "harness": HarnessSource(harness_path, scope.harness_goal_id),
            "company": CompanySource(company_path, scope.project_id),
            "supervisor": SupervisorSource(
                supervisor_runs_directory if supervisor_runs_directory is not None
                else _supervisor_runs(self.root)),
            "knowledge": KnowledgeSource(harness_path),
            "registry": RegistrySource(
                registry_directory if registry_directory is not None
                else self.root / "registry" / "seed"),
        }

    def _watermarks(self) -> tuple[dict, dict]:
        values, health = {}, {}
        for name in sorted(self.sources):
            try:
                values[name] = self.sources[name].watermark()
                health[name] = {"source": name, "ok": True, "error_summary": None}
            except SourceReadError:
                values[name] = None
                health[name] = safe_error(name)
            except Exception:
                values[name] = None
                health[name] = safe_error(name)
        return values, health

    def watermark_observation(self) -> dict:
        """Return descriptive revisions for transport invalidation only."""
        watermark, health = self._watermarks()
        return {
            "watermark": watermark,
            "source_health": [health[name] for name in sorted(health)],
        }

    def build(self) -> dict:
        started = time.monotonic()
        start_watermark, initial_health = self._watermarks()
        observations: dict[str, Any] = {}
        health = dict(initial_health)
        for name in sorted(self.sources):
            try:
                observations[name] = self.sources[name].read(self.limits)
                health[name] = {"source": name, "ok": True, "error_summary": None}
            except SourceReadError:
                health[name] = safe_error(name)
            except Exception:
                health[name] = safe_error(name)
        end_watermark, end_health = self._watermarks()
        for name, item in end_health.items():
            if not item["ok"]:
                health[name] = item
        changed = sorted(name for name in self.sources
                         if not _same(start_watermark.get(name), end_watermark.get(name)))
        missing = sorted(name for name, item in health.items() if not item["ok"])
        consistent = not changed

        session_obs = observations.get("session", {})
        harness_obs = observations.get("harness", {})
        company_obs = observations.get("company", {})
        supervisor_obs = observations.get("supervisor", {})
        registry_obs = observations.get("registry", {})
        knowledge_obs = observations.get("knowledge", {})

        tasks = self._join_tasks(harness_obs, session_obs, company_obs)
        attention = self._attention(tasks, session_obs, company_obs)
        reviews = self._reviews(harness_obs, session_obs)
        scope = self._resolved_scope(session_obs, harness_obs, company_obs)

        elapsed = round((time.monotonic() - started) * 1000, 3)
        result = {
            "schema_version": SCHEMA_VERSION,
            "meta": {
                "generated_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                "consistent": consistent,
                "consistency_reason": None if consistent else "source_changed_during_snapshot",
                "changed_sources": changed,
                "partial": bool(missing), "unavailable_sources": missing,
                "build_ms": elapsed, "source_count": len(self.sources),
                "authority": "READ_ONLY_PROJECTION",
            },
            "scope": scope,
            "watermark": end_watermark,
            "source_health": [health[name] for name in sorted(health)],
            "company": {
                "session": session_obs.get("session"),
                "goal": harness_obs.get("goal"),
                "selected_project": company_obs.get("selected_project"),
                "delivery_spine": company_obs.get("delivery_spine"),
            },
            "projects": company_obs.get("projects", bounded([], total=0, limit=1)),
            "tasks": tasks,
            "runs": {
                "harness": harness_obs.get("runs", bounded([], total=0, limit=1)),
                "provider": session_obs.get("provider_runs", bounded([], total=0, limit=1)),
                "supervisor": supervisor_obs.get("runs", bounded([], total=0, limit=1)),
            },
            "agents": {
                "catalog": registry_obs.get("catalog", bounded([], total=0, limit=1)),
                "active_assignments": harness_obs.get(
                    "active_assignments", bounded([], total=0,
                                                  limit=self.limits.max_agent_catalog)),
            },
            "reviews": reviews,
            "approvals": company_obs.get("approvals", bounded([], total=0, limit=1)),
            "gates": company_obs.get("gates", bounded([], total=0, limit=1)),
            "attention": attention,
            "evidence_refs": session_obs.get("evidence", bounded([], total=0, limit=1)),
            "knowledge_refs": knowledge_obs.get("refs", bounded([], total=0, limit=1)),
            "knowledge_summary": knowledge_obs.get("counts"),
            "recent_events": {
                "session": session_obs.get("events", bounded([], total=0, limit=1)),
                "harness": harness_obs.get("events", bounded([], total=0, limit=1)),
            },
            "latest_checkpoint": session_obs.get("latest_checkpoint"),
        }
        return redact(result)

    def _resolved_scope(self, session_obs, harness_obs, company_obs) -> dict:
        session = session_obs.get("session") or {}
        goal = harness_obs.get("goal") or {}
        project = company_obs.get("selected_project") or {}
        session_goal = session.get("goal_id")
        harness_goal = goal.get("id")
        joined = (session_goal is not None and harness_goal is not None
                  and int(session_goal) == int(harness_goal))
        return {
            "company_session_id": self.scope.company_session_id,
            "harness_goal_id": harness_goal,
            "project_id": project.get("id"),
            "session_harness_join": ({"goal_id": int(harness_goal)} if joined else None),
            "session_harness_join_confidence": JOINED if joined else UNKNOWN,
            "project_harness_join": None,
            "project_harness_join_confidence": UNKNOWN,
            "selection": {
                "session": "CONFIGURED", "harness_goal": (
                    "CONFIGURED" if self.scope.harness_goal_id else "ACTIVE_HARNESS_GOAL"),
                "project": "CONFIGURED" if self.scope.project_id else "LATEST_COMPANY_PROJECT",
            },
        }

    def _join_tasks(self, harness_obs, session_obs, company_obs=None) -> dict:
        task_block = harness_obs.get("tasks")
        if not task_block:
            return bounded([], total=0, limit=self.limits.max_tasks)
        evidence = session_obs.get("evidence", {}).get("items", [])
        session = session_obs.get("session") or {}
        goal = harness_obs.get("goal") or {}
        goal_joined = (session.get("goal_id") is not None and goal.get("id") is not None
                       and int(session["goal_id"]) == int(goal["id"]))
        joined_tasks = []
        delivery = (company_obs or {}).get("delivery_spine") or {}
        owned = {item["task_id"]: item for item in delivery.get("work", [])}
        for original in task_block["items"]:
            task = dict(original)
            if task["task_id"] in owned:
                work = owned[task["task_id"]]
                task["project_id"] = delivery["project_id"]
                task["parent_task_id"] = work["parent_task_id"]
                task["required_capability"] = work["required_capability"]
                task["project_join_confidence"] = JOINED
            refs = [item for item in evidence if item.get("task_id") == task["task_id"]]
            refs = sorted(refs, key=lambda item: (item.get("created_at") or "",
                                                  item.get("evidence_id") or ""), reverse=True)
            refs = refs[:self.limits.max_evidence_refs_per_task]
            task["evidence_refs"] = [{
                "evidence_id": item["evidence_id"], "status": item["status"],
                "artifact_hash": item["artifact_hash"], "detail_ref": item["detail_ref"],
                "source": "company_session.evidence", "confidence": JOINED,
            } for item in refs]
            task["provider_provenance"] = [{
                "evidence_id": item["evidence_id"], "run_id": item.get("run_id"),
                "provider": item["provider"], "producer": item["producer"],
                "status": item["status"], "source": "company_session.evidence",
                "confidence": JOINED,
            } for item in refs]
            if goal_joined:
                task["session_join"] = {"company_session_id": self.scope.company_session_id}
                task["session_join_confidence"] = JOINED
            joined_tasks.append(task)
        return {**task_block, "items": joined_tasks,
                "returned": len(joined_tasks)}

    def _reviews(self, harness_obs, session_obs) -> dict:
        items = (harness_obs.get("reviews", {}).get("items", [])
                 + session_obs.get("verifications", {}).get("items", []))
        items = sorted(items, key=lambda item: (
            item.get("created_at") or item.get("updated_at") or "",
            str(item.get("run_id") or item.get("boundary") or "")))
        total = (harness_obs.get("reviews", {}).get("total", 0)
                 + session_obs.get("verifications", {}).get("total", 0))
        return bounded(items[-self.limits.max_review_items:], total=total,
                       limit=self.limits.max_review_items, detail_ref="reviews")

    def _attention(self, tasks, session_obs, company_obs) -> dict:
        items = []
        for task in tasks.get("items", []):
            if task["state"] in {"BLOCKED", "FAILED"}:
                items.append({
                    "type": task["state"], "task_id": task["task_id"],
                    "project_id": None,
                    "reason": task.get("blocked_reason") or task["state"],
                    "source": "harness.task", "confidence": DIRECT,
                })
        for run in session_obs.get("provider_runs", {}).get("items", []):
            if run.get("status") in PROVIDER_FAILURES:
                items.append({
                    "type": "PROVIDER_CONDITION", "task_id": None, "project_id": None,
                    "reason": run["status"], "provider_run_id": run["run_id"],
                    "provider": run["provider"],
                    "source": "company_session.provider_run", "confidence": DIRECT,
                })
        for gate in company_obs.get("gates", {}).get("items", []):
            if not gate.get("ok"):
                items.append({
                    "type": "GATE_FAILED", "task_id": None,
                    "project_id": gate["project_id"],
                    "reason": "; ".join(gate.get("reasons") or ["gate failed"]),
                    "gate_result_id": gate["gate_result_id"],
                    "source": "company.gate_result", "confidence": DIRECT,
                })
        items = sorted(items, key=lambda item: (
            item["type"], item.get("task_id") or -1,
            item.get("project_id") or -1, str(item.get("provider_run_id") or "")))
        return bounded(items, total=len(items), limit=self.limits.max_attention_items,
                       detail_ref="attention")


def serialized_size_report(snapshot: dict) -> dict:
    """Measure contract bytes without adding self-referential size fields."""
    encode = lambda value: len(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8"))
    sections = {key: encode(value) for key, value in snapshot.items()}
    return {
        "total_bytes": encode(snapshot), "section_bytes": sections,
        "largest_section": max(sections, key=sections.get) if sections else None,
    }
