"""Versioned static criteria shared by governed Review input builders."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Perspective:
    name: str
    purpose: str
    criteria: tuple[str, ...]
    required_inputs: tuple[str, ...]
    out_of_scope: str
    version: int = 1


_DEFINITIONS = {
    "CODE": ("Correctness and maintainability", ("contract correctness", "error handling", "tests", "maintainability"), ("exact artifact", "acceptance criteria", "test evidence"), "product taste"),
    "SECURITY": ("Security boundary", ("authentication", "authorization", "input validation", "secret handling", "dependency risk"), ("exact artifact", "threat model", "security check evidence"), "future hostile-worker isolation"),
    "ARCHITECTURE": ("System boundaries", ("ownership", "dependency direction", "migration safety", "transaction consistency"), ("architecture decision", "exact artifact"), "unrelated redesign"),
    "PRODUCT": ("Product planning and client intent", ("original request fidelity", "problem and target user clarity", "requirement testability and coverage", "explicit assumptions and blocking questions", "MVP versus out-of-scope discipline", "core user and recovery flows", "critical risks and dependencies", "unjustified features and missing acceptance criteria"), ("original request", "ProductSpec", "artifact"), "inventing client facts or unrelated features"),
    "VISUAL": ("Actual rendered visual quality", ("hierarchy", "spacing", "typography", "alignment", "consistency", "layout balance"), ("actual image", "DesignSpec", "viewport", "artifact version"), "source-only visual claims"),
    "UX": ("Actual user experience", ("task clarity", "navigation", "feedback", "error recovery", "CTA discoverability", "interaction friction"), ("actual image", "interaction evidence", "target users", "artifact version"), "beauty score"),
    "RESPONSIVE": ("Viewport adaptation", ("overflow", "touch usability", "mobile navigation", "content priority"), ("actual image", "viewport", "browser checks"), "unrendered source guess"),
    "ACCESSIBILITY": ("Accessible interaction", ("labels", "semantics", "keyboard and focus", "tool findings"), ("actual image", "axe/browser evidence", "artifact version"), "tool-only claim of complete accessibility"),
    "QA": ("Functional quality", ("test coverage", "failure reproduction", "regression", "acceptance criteria"), ("test result", "exact artifact"), "visual quality without images"),
}


def perspective(name: str) -> Perspective:
    key = name.upper()
    if key not in _DEFINITIONS:
        raise ValueError("UNKNOWN_REVIEW_PERSPECTIVE")
    purpose, criteria, inputs, excluded = _DEFINITIONS[key]
    return Perspective(key, purpose, criteria, inputs, excluded)


def review_contract(names: tuple[str, ...], *, supplied_inputs: set[str]) -> dict:
    selected = [perspective(name) for name in dict.fromkeys(names)]
    missing = sorted({item for definition in selected for item in definition.required_inputs}
                     - supplied_inputs)
    if missing:
        raise ValueError("REVIEW_INPUT_MISSING: " + ", ".join(missing))
    return {"perspective_version": 1, "perspectives": [
        {"name": item.name, "purpose": item.purpose, "criteria": list(item.criteria),
         "out_of_scope": item.out_of_scope} for item in selected]}
