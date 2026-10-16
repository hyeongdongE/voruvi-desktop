"""Bounded Snapshot Contract primitives."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable


DIRECT = "DIRECT"
JOINED = "JOINED"
UNKNOWN = "UNKNOWN"
CONFIDENCE = frozenset({DIRECT, JOINED, UNKNOWN})


@dataclass(frozen=True)
class SnapshotLimits:
    max_tasks: int = 50
    max_projects: int = 20
    max_recent_events: int = 50
    max_attention_items: int = 50
    max_evidence_refs_per_task: int = 5
    max_review_items: int = 50
    max_instruction_chars: int = 280
    max_summary_chars: int = 500
    max_agent_catalog: int = 50
    max_provider_runs: int = 20
    max_knowledge_refs: int = 20

    def __post_init__(self) -> None:
        for value in self.__dict__.values():
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError("snapshot limits must be positive integers")


def clipped(text: Any, maximum: int) -> tuple[str, int, bool]:
    value = "" if text is None else str(text)
    return value[:maximum], len(value), len(value) > maximum


def bounded(items: Iterable[Any], *, total: int, limit: int,
            detail_ref: str | None = None) -> dict:
    values = list(items)[:limit]
    out = {
        "items": values,
        "total": int(total),
        "returned": len(values),
        "truncated": int(total) > len(values),
    }
    if detail_ref:
        out["detail_ref"] = detail_ref
    return out


_SECRET_KEYS = frozenset({
    "api_key", "apikey", "authorization", "credential", "password",
    "secret", "token", "provider_session_ref", "hidden_prompt",
    "reasoning", "chain_of_thought",
})
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{12,}"),
    re.compile(r"\b(?:api[_-]?key|password|secret|bearer)\s*[:=]\s*\S+", re.I),
)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key): "[REDACTED]" if str(key).lower() in _SECRET_KEYS
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    if isinstance(value, str):
        result = value
        for pattern in _SECRET_PATTERNS:
            result = pattern.sub("[REDACTED]", result)
        return result
    return value
