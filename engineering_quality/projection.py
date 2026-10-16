"""Repository-local policy projections: preview first, never blind overwrite."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .policy import QualityDecision


PROJECTION_VERSION = 1
PROFILE_COMMANDS = {
    "spring-java": frozenset(("./gradlew test", "./gradlew check")),
    "react-ts": frozenset(("npm test", "npm run typecheck", "npm run lint")),
}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def expected_projection(*, profile: str, decision: QualityDecision,
                        verification_commands: tuple[str, ...]) -> dict[str, str]:
    if profile not in ("spring-java", "react-ts"):
        raise ValueError("UNKNOWN_PROJECTION_PROFILE")
    if not verification_commands or any("\n" in command or not command.strip()
                                        for command in verification_commands):
        raise ValueError("VERIFICATION_COMMAND_REQUIRED")
    if not set(verification_commands) <= PROFILE_COMMANDS[profile]:
        raise ValueError("UNSANCTIONED_PROJECTION_COMMAND")
    projected_commands = list(verification_commands)
    if "conventions" in decision.required_checks:
        projected_commands.append(
            f"python -m engineering_quality conventions --root . --profile {profile}")
    if "security" in decision.required_checks:
        tool = "npm-audit" if profile == "react-ts" else "gradle-audit"
        projected_commands.append(
            f"python -m engineering_quality security --root . --stack {profile} "
            f"--tool {tool} --required")
    guidance = (
        "# AI Company project projection\n\n"
        f"Projection v{PROJECTION_VERSION}; profile `{profile}`. The canonical policy lives "
        "in AI Company, not this file.\n\n"
        f"Quality level: {decision.level}. Reason: {decision.reason}.\n"
        f"Required checks: {', '.join(decision.required_checks)}.\n"
        f"Review perspectives: {', '.join(decision.required_perspectives) or 'none'}.\n"
        "Do not mark unavailable or failed checks PASS. Escalate scope and auth decisions.\n\n"
        "Verification commands:\n" + "".join(f"- `{command}`\n" for command in projected_commands)
    )
    workflow = (
        "name: ai-company-engineering-quality\n"
        "on: [push, pull_request]\n"
        "jobs:\n  verify:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - uses: actions/checkout@v4\n"
        "      - name: Project verification\n"
        "        run: |\n" + "".join(f"          {command}\n" for command in projected_commands)
    )
    metadata = json.dumps({
        "projection_version": PROJECTION_VERSION, "profile": profile,
        "quality_level": decision.level, "matched_rules": decision.matched_rules,
        "required_checks": decision.required_checks,
        "required_perspectives": decision.required_perspectives,
        "verification_commands": verification_commands,
        "projected_commands": projected_commands,
    }, sort_keys=True, indent=2) + "\n"
    return {"AGENTS.md": guidance,
            ".github/workflows/ai-company-quality.yml": workflow,
            ".ai-company/quality-profile.json": metadata}


def preview_projection(root: Path, expected: dict[str, str]) -> dict:
    root = Path(root).resolve()
    files = {}
    for relative, body in expected.items():
        path = root / relative
        if path.resolve().is_relative_to(root) is False:
            raise ValueError("PROJECTION_PATH_OUTSIDE_ROOT")
        existing = path.read_text(encoding="utf-8") if path.is_file() else None
        files[relative] = {
            "status": "MISSING" if existing is None else
                      "MATCH" if existing == body else "DRIFT",
            "expected_sha256": _sha(body),
            "current_sha256": _sha(existing) if existing is not None else None,
        }
    return {"projection_version": PROJECTION_VERSION, "files": files,
            "drift_detected": any(item["status"] == "DRIFT" for item in files.values())}


def install_projection(root: Path, expected: dict[str, str]) -> dict:
    """Install only missing files; a user edit is never overwritten."""
    root = Path(root).resolve()
    preview = preview_projection(root, expected)
    if preview["drift_detected"]:
        raise ValueError("PROJECTION_DRIFT_REQUIRES_REVIEW")
    for relative, body in expected.items():
        if preview["files"][relative]["status"] != "MISSING":
            continue
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as handle:
            handle.write(body)
    return preview_projection(root, expected)
