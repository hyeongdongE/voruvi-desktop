"""Explainable LITE/STANDARD/STRICT requirements; not a Task lifecycle."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath


LEVELS = ("LITE", "STANDARD", "STRICT")
HIGH_RISK_WORDS = (
    "authentication", "authorization", "auth", "permission", "secret",
    "payment", "billing", "migration", "production deploy", "security policy",
)
HIGH_RISK_PARTS = frozenset((
    "auth", "security", "secrets", "migrations", "migration", "payments",
    "billing", ".github", "ci",
))
DOC_SUFFIXES = frozenset((".md", ".rst", ".txt"))


@dataclass(frozen=True)
class QualityDecision:
    level: str
    matched_rules: tuple[str, ...]
    reason: str
    required_checks: tuple[str, ...]
    required_perspectives: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "quality_level": self.level, "matched_rules": list(self.matched_rules),
            "reason": self.reason, "required_checks": list(self.required_checks),
            "required_perspectives": list(self.required_perspectives),
        }


def decide_quality(*, objective: str, paths: tuple[str, ...] = (),
                   capability: str = "", project_level: str | None = None,
                   artifact_kind: str = "", risk: str = "",
                   quality_dimensions: tuple[str, ...] = ()) -> QualityDecision:
    if project_level is not None and project_level not in LEVELS:
        raise ValueError("UNKNOWN_QUALITY_LEVEL")
    clean_paths = tuple(str(PurePosixPath(path)) for path in paths)
    text = f"{objective} {risk} {artifact_kind}".lower()
    rules = []
    if any(word in text for word in HIGH_RISK_WORDS):
        rules.append("high-risk task semantics")
    if any(HIGH_RISK_PARTS.intersection(PurePosixPath(path).parts) for path in clean_paths):
        rules.append("high-impact path")
    if any(path.endswith((".sql", ".tf", ".tfvars")) for path in clean_paths):
        rules.append("migration or deployment file")
    if risk.upper() in ("HIGH", "CRITICAL"):
        rules.append("declared high risk")
    if rules:
        level = "STRICT"
    elif (clean_paths and all(PurePosixPath(path).suffix in DOC_SUFFIXES
                              for path in clean_paths) and risk.upper() not in ("MEDIUM",)):
        level = "LITE"
        rules.append("documentation-only paths")
    else:
        level = "STANDARD"
        rules.append("default development work")
    if project_level and LEVELS.index(project_level) > LEVELS.index(level):
        level = project_level
        rules.append("project minimum quality level")
    perspectives = ["CODE"] if level != "LITE" else []
    if capability.startswith("frontend"):
        perspectives += [item for item in ("VISUAL", "UX", "RESPONSIVE",
                                           "ACCESSIBILITY") if item in quality_dimensions]
    if capability.startswith("architecture"):
        perspectives = ["ARCHITECTURE"]
    if level == "STRICT":
        perspectives += ["SECURITY"]
    non_engineering = capability.startswith(("product.", "ux.", "ui.",
                                             "quality.", "test.", "pm."))
    checks = ["tests"]
    if level != "LITE" and not non_engineering and not capability.startswith(
            "architecture"):
        checks += ["conventions"]
    if level == "STRICT" and not non_engineering and not capability.startswith(
            "architecture"):
        checks += ["security"]
    return QualityDecision(
        level, tuple(rules), "; ".join(rules), tuple(dict.fromkeys(checks)),
        tuple(dict.fromkeys(perspectives)))
