from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ROIDecision:
    allowed: bool
    reason: str
    score: float


class SubagentROIGate:
    def __init__(self, *, minimum_score: float = 2.0, max_parallel: int = 3) -> None:
        self.minimum_score = minimum_score
        self.max_parallel = max_parallel
        self.active_scopes: set[str] = set()

    def evaluate(self, *, scope: str, independence: float,
                 parallel_benefit: float, isolation_benefit: float,
                 expected_cost: float, merge_overhead: float) -> ROIDecision:
        if scope in self.active_scopes:
            return ROIDecision(False, "DUPLICATE_SCOPE", float("-inf"))
        if len(self.active_scopes) >= self.max_parallel:
            return ROIDecision(False, "PARALLEL_LIMIT", float("-inf"))
        score = independence + parallel_benefit + isolation_benefit - expected_cost - merge_overhead
        if score < self.minimum_score:
            return ROIDecision(False, "ROI_BELOW_THRESHOLD", score)
        self.active_scopes.add(scope)
        return ROIDecision(True, "INDEPENDENT_HIGH_ROI", score)

    def complete(self, scope: str) -> None:
        self.active_scopes.discard(scope)


class MCPROIPolicy:
    LOCAL_OPERATIONS = frozenset({"git", "file_read", "repository_search", "shell"})

    def __init__(self) -> None:
        self.calls: dict[tuple[str, str], int] = {}

    def route(self, *, operation: str, target: str, remote_required: bool = False) -> ROIDecision:
        if operation in self.LOCAL_OPERATIONS and not remote_required:
            return ROIDecision(False, "USE_LOCAL_TOOL", 0)
        key = operation, target
        count = self.calls.get(key, 0)
        self.calls[key] = count + 1
        if count:
            return ROIDecision(False, "DUPLICATE_MCP_CALL", -1)
        return ROIDecision(True, "REMOTE_SYSTEM_REQUIRED", 1)
