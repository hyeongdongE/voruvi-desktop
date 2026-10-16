"""Read completed Supervisor telemetry; it is provenance, not live assignment."""
from __future__ import annotations

import json
from pathlib import Path

from ..contract import bounded, clipped, DIRECT
from ..read_only import SourceReadError


class SupervisorSource:
    name = "supervisor"

    def __init__(self, runs_directory: Path | str | None) -> None:
        self.runs_directory = Path(runs_directory) if runs_directory else None

    def _files(self):
        if self.runs_directory is None or not self.runs_directory.is_dir():
            return []
        return sorted(self.runs_directory.glob("*.json"))

    def watermark(self) -> dict:
        files = self._files()
        if not files:
            return {"kind": "latest_run_file", "value": None}
        latest = files[-1]
        return {"kind": "latest_run_file", "value": {
            "name": latest.name, "size": latest.stat().st_size,
            "mtime_ns": latest.stat().st_mtime_ns}}

    def read(self, limits) -> dict:
        files = self._files()
        records = []
        try:
            for path in reversed(files):
                if path.name.endswith("-handoff.json"):
                    continue
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict) or not raw.get("run_id"):
                    continue
                records.append({
                    "run_id": raw["run_id"], "mode": raw.get("mode"),
                    "status": raw.get("final_result"),
                    "started_at": raw.get("started_at"), "finished_at": raw.get("ended_at"),
                    "selected_agent_ids": sorted(raw.get("selected_agents") or []),
                    "failure_summary": clipped(raw.get("failure_reason"), limits.max_summary_chars)[0]
                    if raw.get("failure_reason") else None,
                    "task_join": None, "task_join_confidence": "UNKNOWN",
                    "source": "supervisor.telemetry", "confidence": DIRECT,
                })
                if len(records) >= limits.max_provider_runs:
                    break
        except (OSError, ValueError, TypeError) as exc:
            raise SourceReadError(self.name, "telemetry unavailable") from exc
        return {
            "runs": bounded(records, total=sum(
                1 for p in files if not p.name.endswith("-handoff.json")),
                limit=limits.max_provider_runs, detail_ref="supervisor-runs"),
            "active_assignments": bounded([], total=0, limit=limits.max_agent_catalog),
            "watermark": self.watermark(),
        }
