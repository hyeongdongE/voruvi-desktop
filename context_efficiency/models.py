from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ContextTier(str, Enum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"


CRITICAL_KINDS = frozenset({
    "goal", "active_requirement", "authority", "evidence_requirement",
    "contract", "blocker", "active_security_finding", "permission_boundary",
    "architecture_decision",
})


@dataclass(frozen=True)
class ContextItem:
    item_id: str
    kind: str
    value: Any
    tier: ContextTier
    source: str
    canonical_version: int
    required: bool = False
    content_hash: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.item_id or not self.source:
            raise ValueError("context items require an id and canonical source")
        if self.kind in CRITICAL_KINDS and self.tier == ContextTier.COLD:
            raise ValueError(f"critical context cannot be COLD: {self.kind}")
        if not self.content_hash:
            encoded = json.dumps(self.value, sort_keys=True, ensure_ascii=False,
                                 default=str).encode("utf-8")
            object.__setattr__(self, "content_hash", hashlib.sha256(encoded).hexdigest())

    @property
    def bytes(self) -> int:
        return len(json.dumps(self.value, ensure_ascii=False, default=str).encode("utf-8"))


@dataclass(frozen=True)
class ContextRequest:
    provider: str
    task_id: int | None = None
    task_type: str = "general"
    focus: str = ""
    requirement_ids: tuple[str, ...] = ()
    decision_ids: tuple[str, ...] = ()
    paths: tuple[str, ...] = ()
    symbols: tuple[str, ...] = ()
    required_skills: tuple[str, ...] = ()
    required_evidence: tuple[str, ...] = ()
    scope_digest: str = ""


@dataclass
class ContextPackage:
    company_session_id: str
    canonical_version: int
    provider: str
    git_head: str
    git_branch: str
    items: list[ContextItem] = field(default_factory=list)
    #: `knowledge*` 와 `raw_source` 는 Persistent Knowledge Layer 가 쓴다.
    #: 새 tier 를 만들지 않고 **기존 progressive expansion 계약을 그대로**
    #: 쓴다 — expansion 은 canonical_version 과 git_head 가 그대로일 때만
    #: 허용되고, Knowledge 라고 해서 그 예외를 만들지 않는다.
    available_expansions: tuple[str, ...] = (
        "symbol", "file", "module", "dependency", "history", "logs",
        "evidence", "decision", "knowledge", "knowledge_section", "raw_source",
    )
    expansion_history: list[dict[str, Any]] = field(default_factory=list)
    #: Knowledge Layer 계측. **provider_view 에 넣지 않는다** — 측정치는
    #: provider 가 읽을 context 가 아니고, 넣으면 Knowledge 가 자기 비용을
    #: context 에 더한다.
    knowledge_telemetry: dict[str, Any] = field(default_factory=dict)

    def by_tier(self, tier: ContextTier) -> list[ContextItem]:
        return [item for item in self.items if item.tier == tier]

    def validate(self) -> None:
        seen: set[str] = set()
        for item in self.items:
            if item.item_id in seen:
                raise ValueError(f"duplicate context item: {item.item_id}")
            seen.add(item.item_id)
            if item.canonical_version > self.canonical_version:
                raise ValueError("context item is newer than its canonical package")
            if item.kind in CRITICAL_KINDS and item.tier == ContextTier.COLD:
                raise ValueError(f"critical item was demoted: {item.item_id}")

    def provider_view(self, *, include_warm: bool = True) -> dict[str, Any]:
        self.validate()
        tiers = {ContextTier.HOT}
        if include_warm:
            tiers.add(ContextTier.WARM)
        visible = [asdict(item) for item in self.items if item.tier in tiers]
        for item in visible:
            item["tier"] = item["tier"].value
        return {
            "company_session_id": self.company_session_id,
            "canonical_version": self.canonical_version,
            "provider": self.provider,
            "git": {"head": self.git_head, "branch": self.git_branch},
            "items": visible,
            "available_expansions": list(self.available_expansions),
        }

    @property
    def projected_bytes(self) -> int:
        return len(json.dumps(self.provider_view(), ensure_ascii=False,
                              default=str).encode("utf-8"))
