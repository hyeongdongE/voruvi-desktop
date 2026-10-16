from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


FORBIDDEN_METADATA_KEYS = frozenset({
    "content", "source_code", "diff", "prompt", "transcript", "secret",
})


@dataclass
class ContextTelemetry:
    run_id: str
    task_id: int | None
    provider: str
    context_bytes: dict[str, int] = field(default_factory=dict)
    tool: dict[str, int] = field(default_factory=lambda: {
        "file_reads": 0, "duplicate_reads": 0, "searches": 0,
        "shell_calls": 0, "mcp_calls": 0, "subagents": 0,
    })
    cache: dict[str, int] = field(default_factory=lambda: {
        "hit": 0, "miss": 0, "invalidation": 0,
    })
    session: dict[str, int] = field(default_factory=lambda: {
        "rotations": 0, "compactions": 0, "provider_switches": 0,
    })
    tests: dict[str, int] = field(default_factory=lambda: {
        "targeted": 0, "integration": 0, "regression": 0,
    })
    outcome: dict[str, Any] = field(default_factory=lambda: {
        "success": None, "rework": 0, "human_intervention": 0,
        "missed_defect": 0,
    })
    efficiency: dict[str, Any] = field(default_factory=dict)
    measurements: dict[str, str] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def record(self, name: str, metadata: dict[str, Any] | None = None) -> None:
        metadata = metadata or {}
        def keys(value):
            if isinstance(value, dict):
                for key, child in value.items():
                    yield str(key)
                    yield from keys(child)
            elif isinstance(value, (list, tuple)):
                for child in value: yield from keys(child)
        forbidden = FORBIDDEN_METADATA_KEYS & set(keys(metadata))
        if forbidden:
            raise ValueError(f"telemetry is metadata-only; forbidden: {sorted(forbidden)}")
        self.events.append({"name": name, "metadata": dict(metadata)})
        if name == "cache_hit": self.cache["hit"] += 1
        elif name == "cache_miss": self.cache["miss"] += 1
        elif name == "cache_invalidate": self.cache["invalidation"] += 1
        elif name == "context_compact": self.session["compactions"] += 1
        elif name == "session_rotate": self.session["rotations"] += 1

    def metric(self, name: str, value: Any, *, kind: str) -> None:
        if kind not in {"MEASURED", "ESTIMATED", "NOT_EXPOSED"}:
            raise ValueError("measurement kind must be explicit")
        self.efficiency[name] = value
        self.measurements[name] = kind

    def snapshot(self) -> dict[str, Any]:
        return asdict(self)
