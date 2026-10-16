"""Replaceable customer-project security checks, never Trust Root authority."""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class SecurityResult:
    tool: str
    version: str | None
    status: str
    target: str
    profile: str
    findings_count: int | None
    executed_at: str
    artifact_sha256: str | None
    assignment_id: str | None
    reason: str

    def as_dict(self) -> dict:
        return asdict(self)


def configured_tools(stack: str, *, container_image: str | None = None) -> tuple[str, ...]:
    if stack not in ("react-ts", "spring-java"):
        raise ValueError("UNKNOWN_SECURITY_STACK")
    base = ("gitleaks", "semgrep", "npm-audit" if stack == "react-ts" else "gradle-audit")
    return base + (("trivy",) if container_image else ())


def _command(tool: str, target: Path, container_image: str | None) -> list[str] | None:
    if tool == "gitleaks":
        return ["gitleaks", "dir", "--no-banner", "--no-color", "--redact",
                "--report-format", "json", "--report-path", "-", str(target)]
    if tool == "semgrep":
        return ["semgrep", "scan", "--config", "auto", "--json", str(target)]
    if tool == "npm-audit":
        return ["npm", "audit", "--json", "--omit=dev"]
    if tool == "gradle-audit":
        gradle = target / "gradlew"
        return [str(gradle), "dependencyCheckAnalyze", "--no-daemon"] if gradle.is_file() else None
    if tool == "trivy" and container_image:
        return ["trivy", "image", "--format", "json", container_image]
    raise ValueError("UNKNOWN_SECURITY_TOOL")


def run_check(tool: str, *, target: Path, stack: str, required: bool,
              artifact_sha256: str | None = None, assignment_id: str | None = None,
              container_image: str | None = None, timeout: int = 180) -> SecurityResult:
    """Run one tool with bounded resources and redacted, count-only output.

    No raw scanner output is persisted: even a scanner finding may contain a
    secret. Missing required tools are FAIL, optional tools NOT_AVAILABLE.
    """
    target = Path(target).resolve()
    if not target.is_dir():
        raise ValueError("SECURITY_TARGET_MISSING")
    if tool not in configured_tools(stack, container_image=container_image):
        raise ValueError("TOOL_NOT_CONFIGURED_FOR_PROFILE")
    command = _command(tool, target, container_image)
    binary = command[0] if command else None
    if command is None or (not Path(binary).is_file() and not shutil.which(binary)):
        return SecurityResult(tool, None, "FAIL" if required else "NOT_AVAILABLE",
                              str(target), stack, None, datetime.now(timezone.utc).isoformat(),
                              artifact_sha256, assignment_id, "required tool unavailable" if required else "optional tool unavailable")
    try:
        version = subprocess.run([binary, "--version"], cwd=target, capture_output=True,
                                 text=True, timeout=10).stdout.strip().splitlines()[:1]
        result = subprocess.run(command, cwd=target, capture_output=True, text=True,
                                timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return SecurityResult(tool, None, "ERROR", str(target), stack, None,
                              datetime.now(timezone.utc).isoformat(), artifact_sha256,
                              assignment_id, "tool execution failed or timed out")
    findings = None
    try:
        payload = json.loads(result.stdout)
        if tool == "gitleaks":
            findings = len(payload) if isinstance(payload, list) else None
        elif tool == "semgrep":
            findings = len(payload["results"])
        elif tool == "npm-audit":
            findings = int(payload["metadata"]["vulnerabilities"]["total"])
        elif tool == "trivy":
            findings = sum(len(item.get("Vulnerabilities") or []) for item in payload.get("Results", []))
    except (ValueError, TypeError, KeyError, AttributeError):
        pass
    status = "PASS" if result.returncode == 0 and findings == 0 else (
        "FAIL" if result.returncode in (0, 1) and findings is not None else "ERROR")
    return SecurityResult(tool, version[0] if version else None, status, str(target),
                          stack, findings, datetime.now(timezone.utc).isoformat(),
                          artifact_sha256, assignment_id,
                          "normalized scanner exit and finding count; raw output withheld")
