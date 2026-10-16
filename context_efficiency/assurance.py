from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .broker import ToolSummary
from .models import ContextPackage


@dataclass(frozen=True)
class AssuranceResult:
    passed: bool
    violations: tuple[str, ...]


class ContextAssuranceGate:
    """Fail closed when an efficient projection weakens required assurance."""

    def verify(self, package: ContextPackage, *, required_item_ids=(),
               required_paths=(), tool_results: tuple[ToolSummary, ...] = (),
               canonical_decisions: dict[str, object] | None = None) -> AssuranceResult:
        violations: list[str] = []
        try: package.validate()
        except ValueError as exc: violations.append(str(exc))
        ids = {item.item_id for item in package.items}
        for item_id in required_item_ids:
            if item_id not in ids: violations.append(f"REQUIRED_CONTEXT_MISSING:{item_id}")
        projected_paths = set()
        for item in package.items:
            if item.kind == "recent_diff_paths" and isinstance(item.value, list):
                projected_paths.update(str(path) for path in item.value)
            target = item.metadata.get("target")
            if item.kind == "expanded_file" and target:
                projected_paths.add(str(target))
        for path in required_paths:
            if path not in projected_paths:
                violations.append(f"REQUIRED_FILE_UNREAD:{path}")
        for result in tool_results:
            if result.exit_code != 0:
                violations.append(f"TOOL_FAILURE:{result.raw_log_path}:{result.exit_code}")
            if result.timed_out:
                violations.append(f"TOOL_TIMEOUT:{result.raw_log_path}")
        if canonical_decisions is not None:
            decisions = {item.item_id: item for item in package.items
                         if item.kind in {"decision", "architecture_decision"}}
            for decision_id, value in canonical_decisions.items():
                item = decisions.get(decision_id)
                expected = hashlib.sha256(json.dumps(
                    value, sort_keys=True, ensure_ascii=False,
                    default=str).encode("utf-8")).hexdigest()
                if item is not None and item.content_hash != expected:
                    violations.append(f"CANONICAL_DECISION_CONFLICT:{decision_id}")
        return AssuranceResult(not violations, tuple(violations))
