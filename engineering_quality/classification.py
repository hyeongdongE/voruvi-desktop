"""Deterministic-first failure labels; labels never change source result."""
from __future__ import annotations

from dataclasses import dataclass


CATEGORIES = frozenset(("TEST_FAILURE", "BUILD_FAILURE", "FORMAT", "SECURITY",
                        "DEPENDENCY", "CONTRACT", "ARCHITECTURE", "VISUAL", "UX",
                        "RESPONSIVE", "ACCESSIBILITY", "INFRA", "TIMEOUT",
                        "FLAKY", "UNKNOWN"))


@dataclass(frozen=True)
class Classification:
    category: str
    source_status: str
    rule: str


def classify(*, source_status: str, kind: str = "", detail: str = "") -> Classification:
    if source_status.upper() not in ("FAIL", "ERROR", "TIMEOUT", "PASS"):
        raise ValueError("UNKNOWN_SOURCE_STATUS")
    status = source_status.upper()
    if status == "PASS":
        return Classification("UNKNOWN", status, "no failure to classify")
    low = f"{kind} {detail}".lower()
    for marker, category in (
            ("timeout", "TIMEOUT"), ("accessibility", "ACCESSIBILITY"),
            ("responsive", "RESPONSIVE"), ("visual", "VISUAL"),
            ("security", "SECURITY"), ("dependency", "DEPENDENCY"),
            ("contract", "CONTRACT"), ("architecture", "ARCHITECTURE"),
            ("format", "FORMAT"), ("build", "BUILD_FAILURE"),
            ("test", "TEST_FAILURE"), ("ux", "UX"),
            ("infrastructure", "INFRA")):
        if marker in low:
            return Classification(category, status, f"marker:{marker}")
    return Classification("UNKNOWN", status, "insufficient deterministic evidence")
