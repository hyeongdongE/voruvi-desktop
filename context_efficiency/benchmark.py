from __future__ import annotations

from dataclasses import dataclass


ASSURANCE_FIELDS = (
    "task_success", "functional_correctness", "requirement_coverage",
    "tests_pass", "regression_pass", "security_findings_detected",
    "evidence_valid", "handoff_correct", "missed_defects",
)


@dataclass(frozen=True)
class BenchmarkRun:
    context_bytes: int
    duplicate_reads: int
    searches: int
    tool_calls: int
    mcp_calls: int
    subagents: int
    duration_ms: int
    assurance: dict[str, int | bool]


@dataclass(frozen=True)
class BenchmarkComparison:
    passed: bool
    context_reduction_bytes: int
    duplicate_read_reduction: int
    tool_call_reduction: int
    assurance_regressions: tuple[str, ...]


def compare(before: BenchmarkRun, after: BenchmarkRun) -> BenchmarkComparison:
    regressions = []
    for field in ASSURANCE_FIELDS:
        old, new = before.assurance.get(field), after.assurance.get(field)
        if field == "missed_defects":
            if new is None or old is None or int(new) > int(old): regressions.append(field)
        elif new is None or old is None or int(new) < int(old):
            regressions.append(field)
    context_reduction = before.context_bytes - after.context_bytes
    duplicate_reduction = before.duplicate_reads - after.duplicate_reads
    tool_reduction = before.tool_calls - after.tool_calls
    waste_improved = context_reduction > 0 or duplicate_reduction > 0 or tool_reduction > 0
    return BenchmarkComparison(not regressions and waste_improved,
                               context_reduction, duplicate_reduction,
                               tool_reduction, tuple(regressions))
