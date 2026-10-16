"""Compact EQK facts for the existing Context Planner Task validation view."""
from __future__ import annotations

from .policy import QualityDecision
from .perspectives import perspective


def quality_context(decision: QualityDecision, *, profile: str | None = None,
                    profile_version: int | None = None) -> dict:
    if profile is not None and profile not in ("spring-java", "react-ts"):
        raise ValueError("UNKNOWN_QUALITY_PROFILE")
    return {
        "schema_version": 1, "quality": decision.as_dict(),
        "profile": {"name": profile, "version": profile_version} if profile else None,
        "review_criteria": {name: list(perspective(name).criteria)
                            for name in decision.required_perspectives},
        "authority": "Task/Test/Review/Evidence/Gate remain canonical",
    }
