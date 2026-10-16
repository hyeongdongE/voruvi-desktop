from __future__ import annotations

from dataclasses import dataclass

from .models import CRITICAL_KINDS, ContextItem, ContextPackage, ContextRequest, ContextTier


class LifecycleBlocked(ValueError):
    pass


PERSIST_REQUIRED = frozenset({
    "checkpoint_id", "decisions", "tests", "evidence", "git",
    "completed", "current", "next", "findings", "blockers",
})


@dataclass(frozen=True)
class LifecycleResult:
    operation: str
    provider_action: str
    package: ContextPackage
    removed_items: int
    preserved_critical: int


class SessionLifecycle:
    def __init__(self, planner, event=lambda _name, _data: None) -> None:
        self.planner = planner
        self.event = event

    def compact(self, package: ContextPackage,
                *, resolved_ids: set[str] | frozenset[str] = frozenset()) -> LifecycleResult:
        kept: list[ContextItem] = []
        seen: set[tuple[str, str]] = set()
        preserved = 0
        for item in package.items:
            critical = item.kind in CRITICAL_KINDS or item.required
            if critical:
                kept.append(item); preserved += 1; continue
            if item.item_id in resolved_ids or item.tier == ContextTier.COLD:
                continue
            identity = item.kind, item.content_hash
            if identity in seen:
                continue
            seen.add(identity); kept.append(item)
        removed = len(package.items) - len(kept)
        package.items = kept
        package.validate()
        action = "/compact" if package.provider == "claude" else "REBUILD_CONTEXT_PACKAGE"
        self.event("context_compact", {"provider": package.provider,
                                       "removed": removed})
        return LifecycleResult("CONTEXT_COMPACT", action, package, removed, preserved)

    def rotate(self, *, provider: str, request: ContextRequest,
               persisted: dict) -> LifecycleResult:
        missing = sorted(PERSIST_REQUIRED - persisted.keys())
        if missing:
            raise LifecycleBlocked(f"SESSION_ROTATE missing persisted state: {missing}")
        package = self.planner.plan(request)
        action = "NEW_CODEX_SESSION" if provider == "codex" else "/clear"
        self.event("session_rotate", {"provider": provider,
                                      "checkpoint_id": persisted["checkpoint_id"]})
        return LifecycleResult("SESSION_ROTATE", action, package, 0,
                               sum(item.required or item.kind in CRITICAL_KINDS
                                   for item in package.items))

    def expand(self, package: ContextPackage, **kwargs) -> LifecycleResult:
        expanded = self.planner.expand(package, **kwargs)
        self.event("context_expand", {"provider": package.provider,
                                      "kind": kwargs.get("kind")})
        return LifecycleResult("CONTEXT_EXPAND", "LOAD_REQUESTED_CONTEXT",
                               expanded, 0, 0)
