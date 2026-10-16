"""Provider-neutral execution policy for Company-owned work.

Roles, risk, and the need for independent verification belong to AI Company.
Concrete models and provider CLI details are resolved later by ``providers``.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import os
from pathlib import Path

from context_efficiency.roi import ROIDecision, SubagentROIGate


class Role(str, Enum):
    ROOT = "ROOT"
    WORKER = "WORKER"
    EXPLORER = "EXPLORER"
    INTERNAL_REVIEWER = "INTERNAL_REVIEWER"
    INDEPENDENT_REVIEWER = "INDEPENDENT_REVIEWER"


class Risk(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"


class ExecutionProfile(str, Enum):
    STANDARD_IMPLEMENTATION = "STANDARD_IMPLEMENTATION"
    CHEAP_EXPLORATION = "CHEAP_EXPLORATION"
    DEEP_INTERNAL_REVIEW = "DEEP_INTERNAL_REVIEW"
    INDEPENDENT_VERIFICATION = "INDEPENDENT_VERIFICATION"
    PLAN = "PLAN"


@dataclass(frozen=True)
class IndependentVerificationDecision:
    required: bool = False
    reason: str = ""
    evidence_fingerprint: str = ""

    def validate(self) -> None:
        if self.required and not self.reason.strip():
            raise ValueError("independent verification requires a justification")
        if self.required and not self.evidence_fingerprint.strip():
            raise ValueError("independent verification requires an Evidence fingerprint")


@dataclass(frozen=True)
class Route:
    role: Role
    risk: Risk
    provider: str
    execution_profile: ExecutionProfile
    read_only: bool
    justification: str


REVIEW_CAPABILITIES = frozenset({
    "security.review", "supply.review", "quality.review", "a11y.review",
})
IMPLEMENTATION_CAPABILITIES = frozenset({
    "code.modify", "frontend.implement", "backend.implement", "db.migrate",
    "perf.optimize", "docs.write", "release.prepare", "deploy.prepare",
})
HIGH_WORDS = frozenset({
    "auth", "authentication", "authorization", "security", "permission",
    "payment", "settlement", "transaction", "concurrency", "migration",
    "integrity", "production-critical", "인증", "권한", "보안", "결제",
    "정산", "트랜잭션", "동시성", "마이그레이션", "무결성",
})


def role_for_capabilities(capabilities) -> Role:
    caps = set(capabilities or ())
    if caps & REVIEW_CAPABILITIES:
        return Role.INTERNAL_REVIEWER
    if "repo.analyze" in caps and not caps & IMPLEMENTATION_CAPABILITIES:
        return Role.EXPLORER
    if caps & IMPLEMENTATION_CAPABILITIES:
        return Role.WORKER
    return Role.ROOT


def classify_risk(goal: str, capabilities=()) -> Risk:
    text = (goal or "").lower()
    caps = set(capabilities or ())
    if caps & {"security.review", "db.migrate"} or any(w in text for w in HIGH_WORDS):
        return Risk.HIGH
    low = ("typo", "오타", "문구", "한 줄", "rename", "이름 변경")
    if any(w in text for w in low):
        return Risk.LOW
    return Risk.NORMAL


def route(role: Role, risk: Risk,
          independent: IndependentVerificationDecision | None = None) -> Route:
    decision = independent or IndependentVerificationDecision()
    decision.validate()
    if role is Role.INDEPENDENT_REVIEWER:
        if not decision.required:
            raise ValueError("independent reviewer requires an explicit gate decision")
        return Route(role, risk, "claude", ExecutionProfile.INDEPENDENT_VERIFICATION,
                     True, decision.reason)
    profiles = {
        Role.ROOT: ExecutionProfile.STANDARD_IMPLEMENTATION,
        Role.WORKER: ExecutionProfile.STANDARD_IMPLEMENTATION,
        Role.EXPLORER: ExecutionProfile.CHEAP_EXPLORATION,
        Role.INTERNAL_REVIEWER: ExecutionProfile.DEEP_INTERNAL_REVIEW,
    }
    return Route(role, risk, "codex", profiles[role],
                 role in {Role.EXPLORER, Role.INTERNAL_REVIEWER},
                 "Codex is the preferred executor; risk does not select Claude")


def evidence_fingerprint(parts) -> str:
    value = "\0".join(str(p) for p in parts)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def explorer_roi(*, file_count: int, uncertain: bool) -> ROIDecision:
    """Reuse the Context Efficiency ROI gate for selective exploration."""
    isolation = 2.0 if uncertain and file_count >= 200 else 0.0
    return SubagentROIGate().evaluate(
        scope="repository-exploration", independence=1.0,
        parallel_benefit=0.0, isolation_benefit=isolation,
        expected_cost=0.5, merge_overhead=0.25)


class IndependentReviewLedger:
    """Prevent duplicate scarce-provider review of unchanged Evidence.

    A bound ledger stores hash-only markers in Supervisor-owned local state, so
    the scarcity decision survives CLI process rotation without persisting a
    prompt, source, diff, or credential.
    """

    def __init__(self, directory: Path | None = None) -> None:
        self._seen: set[str] = set()
        self._directory = Path(directory) if directory is not None else None

    def bind(self, directory: Path) -> None:
        directory = Path(directory)
        if self._directory is not None and self._directory != directory:
            raise ValueError("independent review ledger cannot change workspace")
        self._directory = directory

    def _marker(self, key: str) -> Path | None:
        if self._directory is None:
            return None
        name = hashlib.sha256(key.encode("utf-8")).hexdigest() + ".reviewed"
        return self._directory / name

    @staticmethod
    def _live_pending(marker: Path) -> bool:
        try:
            value = marker.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeError):
            return True
        if not value.startswith("pending:"):
            return True
        try:
            owner = int(value.split(":", 1)[1])
            os.kill(owner, 0)
            return True
        except (ValueError, PermissionError):
            return True
        except ProcessLookupError:
            try:
                marker.unlink()
            except FileNotFoundError:
                pass
            return False

    def reserve(self, decision: IndependentVerificationDecision) -> bool:
        decision.validate()
        if not decision.required:
            return False
        key = decision.evidence_fingerprint
        if not key:
            raise ValueError("independent review requires an Evidence fingerprint")
        marker = self._marker(key)
        if key in self._seen or (marker is not None and marker.exists()
                                 and self._live_pending(marker)):
            return False
        if marker is not None:
            marker.parent.mkdir(parents=True, exist_ok=True)
            try:
                with marker.open("x", encoding="utf-8") as stream:
                    stream.write(f"pending:{os.getpid()}\n")
            except FileExistsError:
                return False
        self._seen.add(key)
        return True

    def contains(self, evidence_fingerprint: str) -> bool:
        marker = self._marker(evidence_fingerprint)
        return (evidence_fingerprint in self._seen
                or (marker is not None and marker.exists()
                    and self._live_pending(marker)))

    def complete(self, evidence_fingerprint: str) -> None:
        """Commit a claim only after valid independent review Evidence exists."""
        marker = self._marker(evidence_fingerprint)
        if evidence_fingerprint not in self._seen or marker is None:
            return
        marker.write_text("reviewed\n", encoding="utf-8")

    def release(self, evidence_fingerprint: str) -> None:
        """Release a claim when the provider never produced valid Evidence."""
        self._seen.discard(evidence_fingerprint)
        marker = self._marker(evidence_fingerprint)
        if marker is not None:
            try:
                marker.unlink()
            except FileNotFoundError:
                pass
