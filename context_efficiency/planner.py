from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from company_session.store import SessionStore

from .models import ContextItem, ContextPackage, ContextRequest, ContextTier


class ExpansionDenied(ValueError):
    pass


class SharedSessionSource:
    """Read-only adapter from canonical Company Session to planner input."""

    def __init__(self, store: SessionStore, company_session_id: str) -> None:
        self.store = store
        self.company_session_id = company_session_id

    def load(self) -> dict[str, Any]:
        state = self.store.bootstrap(self.company_session_id)
        with self.store.connect() as conn:
            evidence = conn.execute(
                "SELECT e.*,a.path AS artifact_path FROM company_evidence_provenance e "
                "JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                "WHERE e.company_session_id=? ORDER BY e.created_at DESC",
                (self.company_session_id,)).fetchall()
            task_ids = [int(task["id"]) for task in state.get("active_tasks", [])]
            findings = []
            has_findings = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='findings'"
            ).fetchone()
            if task_ids and has_findings:
                marks = ",".join("?" for _ in task_ids)
                findings = conn.execute(
                    f"SELECT * FROM findings WHERE resolved=0 AND task_id IN ({marks}) "
                    "ORDER BY severity DESC,created_at", task_ids).fetchall()
        state["evidence"] = [dict(row) for row in evidence]
        state["active_findings"] = [dict(row) for row in findings]
        return state


class ContextPlanner:
    """Build a minimal provider view without removing canonical information."""

    def __init__(self, source: SharedSessionSource,
                 repository: str | Path) -> None:
        self.source = source
        self.repository = Path(repository).resolve()

    @staticmethod
    def _item(item_id: str, kind: str, value: Any, tier: ContextTier,
              version: int, *, required: bool = False,
              metadata: dict[str, Any] | None = None) -> ContextItem:
        return ContextItem(item_id, kind, value, tier, "shared_company_session",
                           version, required, metadata=metadata or {})

    @staticmethod
    def _matches(record: dict[str, Any], request: ContextRequest) -> bool:
        identifiers = {str(value) for value in
                       (*request.requirement_ids, *request.decision_ids)}
        record_id = str(record.get("requirement_id") or record.get("decision_id")
                        or record.get("id") or "")
        if record_id and record_id in identifiers:
            return True
        text = json.dumps(record, ensure_ascii=False, default=str).lower()
        needles = tuple(x.lower() for x in (*request.paths, *request.symbols)
                        if x)
        return bool(needles and any(needle in text for needle in needles))

    def plan(self, request: ContextRequest,
             knowledge: Callable[[str], Any] | None = None) -> ContextPackage:
        """`knowledge` 는 optional 이다. 주지 않으면 **기존 동작 그대로**다.

        Persistent Knowledge Layer 를 여기서 import 하지 않는다 — callable 만
        받는다. planner 가 Vault 를 알면 Vault 가 없는 환경에서 context 계획
        자체가 실패하고, 그것이 §54/§56 이 금지하는 hidden dependency 다.
        """
        state = self.source.load()
        session, git = state["session"], state["git"]
        version = int(session["state_version"])
        items = [self._item("goal", "goal", session["goal"], ContextTier.HOT,
                            version, required=True)]

        for requirement in state.get("requirements", []):
            status = str(requirement.get("status", "ACTIVE"))
            selected = (not request.requirement_ids or
                        str(requirement.get("requirement_id")) in
                        {str(x) for x in request.requirement_ids})
            tier = ContextTier.HOT if status == "ACTIVE" and selected else ContextTier.WARM
            kind = "active_requirement" if status == "ACTIVE" else "requirement"
            items.append(self._item(str(requirement.get("requirement_id")), kind,
                                    requirement, tier, version,
                                    required=status == "ACTIVE" and selected))
            if status == "ACTIVE" and selected and requirement.get("authority"):
                items.append(self._item(
                    f"authority:{requirement.get('requirement_id')}", "authority",
                    requirement["authority"], ContextTier.HOT, version, required=True))

        for task in state.get("active_tasks", []):
            selected = request.task_id is None or int(task.get("id", -1)) == request.task_id
            items.append(self._item(f"task:{task.get('id')}", "active_task", task,
                                    ContextTier.HOT if selected else ContextTier.WARM,
                                    version, required=selected))

        for blocker in state.get("blockers", []):
            items.append(self._item(f"blocker:{blocker.get('id', len(items))}",
                                    "blocker", blocker, ContextTier.HOT, version,
                                    required=True))

        for finding in state.get("active_findings", []):
            security = str(finding.get("category", "")).lower() == "security"
            items.append(self._item(
                f"finding:{finding.get('id')}",
                "active_security_finding" if security else "active_finding",
                finding, ContextTier.HOT if security or self._matches(finding, request)
                else ContextTier.WARM, version, required=security))

        for decision in state.get("decisions", []):
            relevant = self._matches(decision, request)
            topic = str(decision.get("topic", ""))
            kind = ("architecture_decision" if "architect" in topic.lower()
                    else "decision")
            items.append(self._item(str(decision.get("decision_id")), kind, decision,
                                    ContextTier.HOT if relevant else ContextTier.WARM,
                                    version, required=relevant))

        for contract in state.get("contracts", []):
            items.append(self._item(
                f"contract:{contract.get('id', len(items))}", "contract", contract,
                ContextTier.HOT if self._matches(contract, request) else ContextTier.WARM,
                version, required=self._matches(contract, request)))

        required_evidence = set(request.required_evidence)
        for evidence in state.get("evidence", []):
            evidence_id = str(evidence.get("evidence_id"))
            if evidence_id not in required_evidence:
                continue
            items.append(self._item(evidence_id, "evidence", evidence,
                                    ContextTier.HOT, version, required=True))

        for boundary in state.get("provider_verification", []):
            if boundary.get("boundary") == "permission_mapping":
                items.append(self._item(
                    f"permission:{boundary.get('provider')}", "permission_boundary",
                    boundary, ContextTier.HOT, version, required=True))

        checkpoint = state.get("latest_checkpoint")
        if checkpoint:
            items.append(self._item(f"checkpoint:{checkpoint['checkpoint_id']}",
                                    "checkpoint", {
                                        "checkpoint_id": checkpoint["checkpoint_id"],
                                        "phase": checkpoint["phase"],
                                        "state_version": checkpoint["state_version"],
                                    }, ContextTier.WARM, version))

        relevant_paths = sorted({path for path in git.get("changed_files", [])
                                 if any(path == root or path.startswith(root.rstrip("/") + "/")
                                        for root in request.paths)})
        if relevant_paths:
            items.append(self._item("git:relevant-diff", "recent_diff_paths",
                                    relevant_paths, ContextTier.HOT, version))

        for skill in request.required_skills:
            items.append(self._item(f"skill:{skill}", "required_skill", skill,
                                    ContextTier.HOT, version, required=True))
        known_evidence = {item.item_id for item in items if item.kind == "evidence"}
        for evidence in request.required_evidence:
            if evidence not in known_evidence:
                items.append(self._item(f"evidence-required:{evidence}",
                                        "evidence_requirement", evidence,
                                        ContextTier.HOT, version, required=True))

        package = ContextPackage(session["company_session_id"], version,
                                 request.provider, git["head"], git["branch"], items)
        if knowledge is not None:
            self._attach_knowledge(package, request, knowledge, version)
        package.validate()
        return package

    @staticmethod
    def _knowledge_query(request: ContextRequest) -> str:
        """무엇에 대한 지식을 찾을지. request 가 이미 가진 것만 쓴다."""
        return " ".join(str(part) for part in (
            request.focus, request.task_type, *request.requirement_ids,
            *request.decision_ids, *request.paths,
            *request.symbols, *request.required_skills) if part)

    def _attach_knowledge(self, package: ContextPackage, request: ContextRequest,
                          knowledge: Callable[[str], Any], version: int) -> None:
        """Knowledge item 을 기존 tier 로 덧붙인다. **절대 예외를 올리지 않는다.**

        Knowledge 조회 실패가 context 계획 실패가 되면 Knowledge 장애가 곧
        Company 장애가 된다 (§54). 그래서 여기서 삼키고, 무엇이 없었는지는
        `knowledge_telemetry` 에 남긴다 — 조용히 사라지게 두지 않는다.
        """
        try:
            result = knowledge(self._knowledge_query(request))
        except BaseException as exc:  # noqa: BLE001 — 위 docstring 이 이유다
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            package.knowledge_telemetry = {
                "knowledge_available": 0,
                "knowledge_error": f"{type(exc).__name__}"}
            return
        telemetry = getattr(result, "telemetry", None)
        package.knowledge_telemetry = (telemetry() if callable(telemetry)
                                       else {"knowledge_available": 0})
        entries = getattr(result, "items", ()) or ()
        seen = {item.item_id for item in package.items}
        for index, entry in enumerate(entries):
            try:
                kind = str(entry["kind"])
                tier = ContextTier(str(entry["tier"]))
                item_id = f"knowledge:{kind}:{index}"
                if item_id in seen:
                    continue
                seen.add(item_id)
                package.items.append(ContextItem(
                    item_id, kind, entry["value"], tier, "knowledge_vault",
                    version, False, metadata={"derived": True}))
            except (KeyError, TypeError, ValueError):
                continue

    def expand(self, package: ContextPackage, *, kind: str, target: str,
               loader: Callable[[str], Any] | None = None) -> ContextPackage:
        if kind not in package.available_expansions:
            raise ExpansionDenied(f"unsupported expansion kind: {kind}")
        current = self.source.load()
        version = int(current["session"]["state_version"])
        if version != package.canonical_version:
            raise ExpansionDenied("canonical state changed; rebuild context before expansion")
        if current["git"]["head"] != package.git_head:
            raise ExpansionDenied("Git HEAD changed; rebuild context before expansion")

        if loader is not None:
            value = loader(target)
        elif kind == "file":
            path = (self.repository / target).resolve()
            if self.repository not in path.parents and path != self.repository:
                raise ExpansionDenied("file expansion escapes repository")
            value = path.read_text(encoding="utf-8")
        elif kind == "decision":
            value = [row for row in current.get("decisions", [])
                     if str(row.get("decision_id")) == target or
                     str(row.get("topic")) == target]
        elif kind == "evidence":
            matches = [row for row in current.get("evidence", [])
                       if str(row.get("evidence_id")) == target]
            if not matches:
                raise ExpansionDenied(f"canonical evidence not found: {target}")
            value = matches[0]
        else:
            raise ExpansionDenied(f"{kind} expansion requires an explicit loader")

        item = self._item(f"expand:{kind}:{target}", f"expanded_{kind}", value,
                          ContextTier.HOT, version, metadata={"target": target})
        replaced = [existing for existing in package.items
                    if existing.item_id != item.item_id]
        replaced.append(item)
        package.items = replaced
        package.expansion_history.append({"kind": kind, "target": target,
                                          "canonical_version": version})
        package.validate()
        return package
