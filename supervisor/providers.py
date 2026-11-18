"""Provider selection stays at the runtime boundary."""
from __future__ import annotations

import copy
import json

from registry.probes import _json_block
from .adapters.base import Outcome
from .adapters.claude_code import ClaudeCodeAdapter
from .adapters.codex import CodexAdapter
from .provider_policy import (
    ExecutionProfile, IndependentReviewLedger,
    IndependentVerificationDecision, Risk, Role, Route,
    evidence_fingerprint as fingerprint_of, role_for_capabilities, route,
)
from .workspace import open_workspace
from .runtime_assignment import AssignmentContext, observe


CODEX_PROFILES = {
    ExecutionProfile.STANDARD_IMPLEMENTATION: ("gpt-6-sol", "medium"),
    ExecutionProfile.CHEAP_EXPLORATION: ("gpt-6-luna", "medium"),
    ExecutionProfile.DEEP_INTERNAL_REVIEW: ("gpt-6-sol", "medium"),
    ExecutionProfile.PLAN: ("gpt-6-sol", "medium"),
}


def _reasoning(default: str, override: str | None, reason: str) -> str:
    if override is None:
        return default
    if override not in {"medium", "high", "xhigh", "max"}:
        raise ValueError("unsupported Codex reasoning override")
    if override in {"high", "xhigh", "max"} and not reason.strip():
        raise ValueError("high reasoning escalation requires a task-local reason")
    return override


def provider_runtime(name: str = "codex", *, model: str | None = None,
                     isolation: dict | None = None,
                     reasoning_override: str | None = None,
                     escalation_reason: str = ""):
    if isolation is not None and reasoning_override is not None:
        raise ValueError("isolated reasoning override is not implemented")
    if isolation is not None:
        from .adapters.isolated_worker import IsolatedWorkerAdapter
        return IsolatedWorkerAdapter(name, **isolation)
    if name == "codex":
        default_model, default_reasoning = CODEX_PROFILES[
            ExecutionProfile.STANDARD_IMPLEMENTATION]
        return CodexAdapter(model=model or default_model,
                            reasoning=_reasoning(default_reasoning,
                                                 reasoning_override,
                                                 escalation_reason))
    if name == "claude":
        if reasoning_override is not None:
            raise ValueError("Codex reasoning override cannot apply to Claude")
        return ClaudeCodeAdapter(model=model)
    raise ValueError(f"unknown provider: {name}")


def runtime_for_route(selected: Route, *, isolation: dict | None = None,
                      reasoning_override: str | None = None,
                      escalation_reason: str = ""):
    """Resolve semantic Company policy at the provider boundary."""
    if isolation is not None and reasoning_override is not None:
        raise ValueError("isolated reasoning override is not implemented")
    if isolation is not None:
        from .adapters.isolated_worker import IsolatedWorkerAdapter
        return IsolatedWorkerAdapter(selected.provider, **isolation)
    if selected.provider == "claude":
        if reasoning_override is not None:
            raise ValueError("Codex reasoning override cannot apply to Claude")
        return ClaudeCodeAdapter()
    if (selected.execution_profile is ExecutionProfile.CHEAP_EXPLORATION
            and reasoning_override in {"high", "xhigh", "max"}):
        raise ValueError("high reasoning escalation requires a Sol execution profile")
    model, reasoning = CODEX_PROFILES[selected.execution_profile]
    return CodexAdapter(model=model, reasoning=_reasoning(
        reasoning, reasoning_override, escalation_reason))


def planning_runtime(*, isolation: dict | None = None,
                     reasoning_override: str | None = None,
                     escalation_reason: str = ""):
    """Codex Root planning profile; concrete details stay at this boundary."""
    if isolation is not None and reasoning_override is not None:
        raise ValueError("isolated reasoning override is not implemented")
    if isolation is not None:
        from .adapters.isolated_worker import IsolatedWorkerAdapter
        return IsolatedWorkerAdapter("codex", **isolation)
    model, reasoning = CODEX_PROFILES[ExecutionProfile.PLAN]
    return CodexAdapter(model=model, reasoning=_reasoning(
        reasoning, reasoning_override, escalation_reason))


def _valid_review(value, *, require_coverage: bool,
                  require_nonempty_coverage: bool = False) -> bool:
    if not isinstance(value, dict):
        return False
    checked = value.get("checked")
    findings = value.get("findings")
    if (not isinstance(checked, list) or not checked
            or not all(isinstance(item, str) and item.strip()
                       for item in checked)):
        return False
    if not isinstance(findings, list) or not all(
            isinstance(item, dict) for item in findings):
        return False
    if require_coverage:
        coverage = value.get("requirement_coverage")
        if not isinstance(coverage, dict):
            return False
        if require_nonempty_coverage and not coverage:
            return False
    return True


def _review_payload(text: str, *, require_coverage: bool = True,
                    require_nonempty_coverage: bool = False) -> dict | None:
    value = _json_block(text or "", ("checked", "requirement_coverage"))
    return value if _valid_review(
        value, require_coverage=require_coverage,
        require_nonempty_coverage=require_nonempty_coverage) else None


def _combined_review(internal: Outcome, independent: Outcome) -> Outcome:
    """Preserve findings from both blind reviews in one pipeline artifact."""
    left = _review_payload(internal.text)
    right = _review_payload(independent.text, require_nonempty_coverage=True)
    if left is None or right is None:
        return Outcome(
            ok=False, status="INVALID_OUTPUT",
            error="internal and independent reviews must both return JSON artifacts",
            raw={"internal": internal.raw, "independent": independent.raw})
    missing = set(left.get("requirement_coverage") or {}) - set(
        right.get("requirement_coverage") or {})
    if missing:
        return Outcome(
            ok=False, status="INVALID_OUTPUT",
            error=("independent review omitted requirement coverage: "
                   + ", ".join(sorted(str(item) for item in missing))),
            raw={"internal": internal.raw, "independent": independent.raw})
    checked = list(dict.fromkeys(
        list(left.get("checked") or []) + list(right.get("checked") or [])))
    findings = list(left.get("findings") or []) + list(right.get("findings") or [])
    coverage = dict(left.get("requirement_coverage") or {})
    for requirement, judgment in (right.get("requirement_coverage") or {}).items():
        prior = str(coverage.get(requirement) or "").lower()
        current = str(judgment or "").lower()
        coverage[requirement] = (prior if prior not in ("", "ok", "pass")
                                 else current or prior)
    body = dict(right)
    body.update({"checked": checked, "findings": findings,
                 "requirement_coverage": coverage})
    independent.text = "```json\n" + json.dumps(body, ensure_ascii=False) + "\n```"
    independent.raw["internal_review"] = {
        "status": internal.status,
        "provider_session_ref": internal.provider_session_ref,
        "runtime_assignment": internal.raw.get("runtime_assignment"),
        "review_target": internal.raw.get("review_target"),
    }
    return independent


def _blocking_findings(payload: dict | None) -> list[dict]:
    return [finding for finding in (payload or {}).get("findings", [])
            if isinstance(finding, dict)
            and str(finding.get("severity") or "").lower()
            in {"blocker", "major"}]


class PolicyRuntime:
    """One pipeline runtime that routes each Company role independently."""

    name = "codex-first-policy"
    READ_ONLY_TOOLS = frozenset({"Read", "Glob", "Grep", "WebSearch"})

    def __init__(self, *, risk: Risk = Risk.NORMAL,
                 independent: IndependentVerificationDecision | None = None,
                 runtime_factory=runtime_for_route,
                 root_only: bool = False,
                 assignment_context: AssignmentContext | None = None,
                 isolation: dict | None = None) -> None:
        self.risk = risk
        self.independent = independent or IndependentVerificationDecision()
        self.independent.validate()
        self.runtime_factory = (lambda selected: runtime_for_route(
            selected, isolation=isolation)) if isolation is not None else runtime_factory
        self.isolation = isolation
        self.root_only = root_only
        self.ledger = IndependentReviewLedger()
        self._ledger_bound = False
        self.records: list[dict] = []
        self.assignment_context = assignment_context

    def available(self) -> bool:
        return provider_runtime("codex", isolation=self.isolation).available()

    def unavailable_reason(self) -> str:
        return provider_runtime("codex", isolation=self.isolation).unavailable_reason()

    def _route(self, agent) -> Route:
        role = role_for_capabilities(getattr(agent, "capabilities", ()))
        if self.root_only and role is Role.WORKER:
            role = Role.ROOT
        return route(role, self.risk, self.independent)

    def _run_one(self, selected: Route, *, agent, repo, prompt, timeout,
                 evidence_key: str = "", image_paths: tuple = ()) -> Outcome:
        scoped = copy.deepcopy(agent)
        if selected.read_only:
            scoped.permissions = [p for p in scoped.permissions
                                  if p in self.READ_ONLY_TOOLS]
        runtime = self.runtime_factory(selected)
        runtime = observe(runtime, self.assignment_context,
                          provider=selected.provider, role=selected.role.value)
        reviewer = selected.role in {
            Role.INTERNAL_REVIEWER, Role.INDEPENDENT_REVIEWER}
        if image_paths and (not reviewer or selected.provider != "codex"):
            return Outcome(ok=False, status="UNSUPPORTED",
                           error="governed image Review requires a Codex Reviewer")
        target_before = None
        if reviewer and self.assignment_context is not None:
            from harness import fingerprint as harness_fingerprint
            target_before = harness_fingerprint.worktree_fingerprint(
                self.assignment_context.project_source_root or
                self.assignment_context.root,
                project_source=bool(self.assignment_context.project_source_root))
        kwargs = {"agent": scoped, "repo": repo, "prompt": prompt,
                  "timeout": timeout}
        if image_paths:
            kwargs["image_paths"] = image_paths
        outcome = runtime.run(**kwargs)
        if target_before is not None:
            target_after = harness_fingerprint.worktree_fingerprint(
                self.assignment_context.project_source_root or
                self.assignment_context.root,
                project_source=bool(self.assignment_context.project_source_root))
            outcome.raw = {**outcome.raw, "review_target": {
                "before_fingerprint": target_before,
                "after_fingerprint": target_after,
            }}
            if target_before != target_after:
                outcome.ok = False
                outcome.status = "REVIEW_TARGET_MUTATED_DURING_REVIEW"
                outcome.error = "review target changed during reviewer execution"
        requires_coverage = (selected.role is Role.INDEPENDENT_REVIEWER
                             or "quality.review" in set(
                                 getattr(agent, "capabilities", ()) or ()))
        review = (_review_payload(outcome.text,
                                  require_coverage=requires_coverage,
                                  require_nonempty_coverage=(
                                      selected.role is Role.INDEPENDENT_REVIEWER))
                  if reviewer else None)
        if outcome.ok and reviewer and review is None:
            outcome.ok = False
            outcome.status = "INVALID_OUTPUT"
            outcome.error = "reviewer did not return a structured review artifact"
        blocking = _blocking_findings(review)
        record = {
            "provider": selected.provider,
            "role": selected.role.value,
            "risk": selected.risk.value,
            "execution_profile": selected.execution_profile.value,
            "read_only": selected.read_only,
            "independent_verification_requested": self.independent.required,
            "independent_verification_reason": self.independent.reason,
            "evidence_fingerprint": (evidence_key or
                                     self.independent.evidence_fingerprint),
            "status": outcome.status,
            "provider_session_ref": outcome.provider_session_ref,
            "review_type": ("independent" if selected.role is Role.INDEPENDENT_REVIEWER
                            else "internal" if selected.role is Role.INTERNAL_REVIEWER
                            else "none"),
            "review_result": ("REWORK_REQUIRED" if outcome.ok and blocking
                              else "APPROVE" if outcome.ok and review is not None
                              else "NOT_APPLICABLE"),
            "provider_failure": not outcome.ok,
            "context_bytes": len((prompt or "").encode("utf-8")),
            "tool_output_bytes": len((outcome.text or "").encode("utf-8")),
        }
        self.records.append(record)
        outcome.raw = {**outcome.raw, "company_route": record}
        return outcome

    def run(self, *, agent, repo, prompt: str, timeout: int,
            image_paths: tuple = ()) -> Outcome:
        selected = self._route(agent)
        quality_review = (selected.role is Role.INTERNAL_REVIEWER
                          and "quality.review" in set(
                              getattr(agent, "capabilities", ()) or ()))
        fingerprint = (fingerprint_of((self.independent.evidence_fingerprint, prompt))
                       if quality_review and self.independent.required else "")
        if quality_review and self.independent.required and not self._ledger_bound:
            if repo is not None:
                state = open_workspace(repo).state_root / "independent-reviews"
                self.ledger.bind(state)
            self._ledger_bound = True
        if (quality_review and self.independent.required
                and self.ledger.contains(fingerprint)):
            return Outcome(ok=False, status="NOT_RUN",
                           error="duplicate independent review of unchanged Evidence denied",
                           raw={"route": selected.__dict__, "duplicate_review": True})
        outcome = self._run_one(selected, agent=agent, repo=repo, prompt=prompt,
                                timeout=timeout, evidence_key=fingerprint,
                                image_paths=image_paths)
        if not (outcome.ok and quality_review and self.independent.required):
            return outcome
        if _blocking_findings(_review_payload(outcome.text)):
            return outcome

        claim = IndependentVerificationDecision(
            True, self.independent.reason, fingerprint)
        if not self.ledger.reserve(claim):
            return Outcome(ok=False, status="NOT_RUN",
                           error="duplicate independent review of unchanged Evidence denied",
                           raw={"route": selected.__dict__, "duplicate_review": True})

        # The scarce review is blind: it receives the same Company-owned
        # package, not Codex's conclusion. Codex's outcome remains recorded.
        independent_route = route(Role.INDEPENDENT_REVIEWER, self.risk,
                                  self.independent)
        try:
            independent_outcome = self._run_one(
                independent_route, agent=agent, repo=repo, prompt=prompt,
                timeout=timeout, evidence_key=fingerprint,
                image_paths=image_paths)
            if independent_outcome.ok:
                combined = _combined_review(outcome, independent_outcome)
                if combined.ok:
                    self.ledger.complete(fingerprint)
                else:
                    self.ledger.release(fingerprint)
                return combined
            self.ledger.release(fingerprint)
            return independent_outcome
        except Exception as exc:
            self.ledger.release(fingerprint)
            return Outcome(
                ok=False, status="INVALID_OUTPUT",
                error=("independent review processing failed: "
                       f"{type(exc).__name__}: {exc}"),
                raw={"route": independent_route.__dict__})


def policy_runtime(*, risk: Risk = Risk.NORMAL,
                   independent: IndependentVerificationDecision | None = None,
                   root_only: bool = False,
                   assignment_context: AssignmentContext | None = None,
                   isolation: dict | None = None):
    return PolicyRuntime(risk=risk, independent=independent,
                         root_only=root_only,
                         assignment_context=assignment_context,
                         isolation=isolation)
