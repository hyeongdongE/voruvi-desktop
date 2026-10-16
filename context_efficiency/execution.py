"""Bind one canonical Harness Task to the existing Company Context Planner.

This is an execution adapter, not another context store or Task lifecycle.
Only references and hashes are retained as run provenance; the provider view
is assembled afresh from canonical state before the Supervisor is invoked.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from company_session.store import SessionStore

from .assurance import ContextAssuranceGate
from .models import ContextItem, ContextRequest, ContextTier
from .planner import ContextPlanner, SharedSessionSource


PLANNER_VERSION = "automatic-task-context-v1"
# A Project implementation Task may require the exact approved Product,
# Design, and Architecture artifacts together. Keep the provider view bounded
# while allowing that observed three-artifact handoff to fit.
DEFAULT_BUDGET_BYTES = 80000


class ExecutionContextError(ValueError):
    """Mandatory context could not be proved before Provider execution."""


@dataclass(frozen=True)
class ExecutionContext:
    text: str
    provenance: dict[str, Any]
    _customer_check: Callable[[], Any] | None = field(default=None, repr=False, compare=False)

    def before_execution(self):
        """Revalidate the exact consented references, not a replacement package."""
        if self._customer_check is not None:
            self._customer_check()

    def record_inclusion(self, root: Path, *, task_id: int, run_id: str,
                         provider: str) -> int:
        """Best-effort Knowledge telemetry after the Provider received this view."""
        bindings = self.provenance.get("experience_bindings") or ()
        if not bindings:
            return 0
        from knowledge.context import record_provider_inclusion
        from knowledge.gateway import Gateway
        return record_provider_inclusion(
            Gateway(root, company_session_id=self.provenance["company_session_id"]),
            bindings, task_id=task_id, provider=provider, run_id=run_id,
            provider_view_sha256=self.provenance["provider_view_sha256"])


@dataclass(frozen=True)
class CustomerKnowledgeInput:
    task_id: int
    project_id: int
    contract_hash: str
    scope_id: str
    references: tuple[dict, ...]
    result: Any
    revalidate: Callable[[], Any]

    def check(self, task_id, contract):
        if (task_id != self.task_id or not contract or
                contract['project_id'] != self.project_id or
                contract['contract_hash'] != self.contract_hash):
            raise ExecutionContextError('customer Knowledge Task contract mismatch')
        self.revalidate()


class _CustomerTaskSource(SharedSessionSource):
    """A customer must not receive another Project's Session working set."""
    def __init__(self, store, sid, task):
        super().__init__(store, sid)
        self.task = task

    def load(self):
        state = super().load()
        with closing(_read_only(self.store.root)) as conn:
            goal = conn.execute('SELECT title FROM goals WHERE id=?', (self.task['goal_id'],)).fetchone()
        return {'session': {**state['session'], 'goal': goal[0] if goal else self.task['objective']},
                'git': {**state['git'], 'changed_files': []},
                'active_tasks': [self.task],
                'active_findings': [f for f in state['active_findings'] if f['task_id'] == self.task['id']]}


def _read_only(root: Path) -> sqlite3.Connection:
    path = root / "_workspace" / "harness.db"
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _project_artifact_inputs(root: Path, task_id: int,
                             validation: dict) -> list[dict]:
    """Resolve exact Company-owned inputs, never caller-provided descriptions."""
    refs = validation.get("artifact_refs") or []
    if not refs:
        return []
    project_id = validation.get("project_id")
    if (not isinstance(project_id, int) or not isinstance(refs, list) or
            not all(isinstance(ref, str) and ref for ref in refs)):
        raise ExecutionContextError("Project Artifact references are invalid")
    from company.delivery_spine import artifact_link
    path = root / "_workspace" / "company.db"
    if not path.is_file():
        raise ExecutionContextError("Project Artifact store is unavailable")
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            work = conn.execute(
                "SELECT artifact_refs_json FROM project_work_requests"
                " WHERE project_id=? AND task_id=?", (project_id, task_id),
            ).fetchone()
            if work is None or json.loads(work["artifact_refs_json"]) != refs:
                raise ExecutionContextError("Task Project Artifact binding changed")
            context_refs = list(refs)
            if (validation.get("required_capability") == "test.run" and
                    validation.get("expected_artifact_kind") == "EngineeringResult"):
                # Integration QA compares the current customer source to the
                # already-approved Project contract. These are contextual
                # facts, not undeclared Task dependencies or substitute Gate
                # evidence. Resolve exact current versions from Company state.
                for kind in ("PRODUCT_SPEC", "DESIGN_SPEC", "ArchitectureSpec"):
                    current = conn.execute(
                        "SELECT link_id FROM project_artifact_links WHERE"
                        " project_id=? AND logical_kind=? ORDER BY version DESC"
                        " LIMIT 1", (project_id, kind)).fetchone()
                    if current is not None and current["link_id"] not in context_refs:
                        context_refs.append(current["link_id"])
            if (validation.get("required_capability") == "test.run" and
                    validation.get("expected_artifact_kind") == "BrowserQAReport"):
                # A deterministic browser capture may be registered during
                # this Task's execution. On a later attempt, surface that
                # exact canonical report as context-only evidence so the
                # independent code reviewer checks the real capture rather
                # than treating ordinary browser tests as the screenshot run.
                current = conn.execute(
                    "SELECT link_id FROM project_artifact_links WHERE"
                    " project_id=? AND logical_kind=? ORDER BY version DESC"
                    " LIMIT 1", (project_id, "BrowserQAReport"),
                ).fetchone()
                if current is not None and current["link_id"] not in context_refs:
                    context_refs.append(current["link_id"])
            items = []
            for ref in context_refs:
                link = artifact_link(conn, root, ref)
                if link["project_id"] != project_id:
                    raise ExecutionContextError("cross-Project Artifact input")
                item = {"project_id": project_id, "link_id": ref,
                        "kind": link["logical_kind"],
                        "artifact_id": link["artifact_id"],
                        "version": link["version"],
                        "sha256": link["artifact_sha256"],
                        "origin": link["origin"],
                        "context_only": ref not in refs}
                if link["origin"] == "COMPANY":
                    row = conn.execute(
                        "SELECT payload FROM artifacts WHERE project_id=?"
                        " AND artifact_id=?",
                        (project_id, link["artifact_id"]),
                    ).fetchone()
                    if row is None:
                        raise ExecutionContextError("Project Artifact body is missing")
                    item["content"] = json.loads(row["payload"])
                elif link["origin"] == "SUPERVISOR_HANDOFF":
                    handoff = json.loads(Path(link["handoff_path"]).read_text(
                        encoding="utf-8"))
                    matches = [artifact for artifact in handoff.get("artifacts", [])
                               if isinstance(artifact, dict) and
                               artifact.get("artifact_id") == link["artifact_id"]]
                    if len(matches) != 1 or not isinstance(matches[0].get("body"), dict):
                        raise ExecutionContextError("Project handoff body is missing")
                    item["content"] = matches[0]["body"]
                items.append(item)
            return items
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError) as exc:
        if isinstance(exc, ExecutionContextError):
            raise
        raise ExecutionContextError("Project Artifact input is unreadable") from exc




def compile_execution_context(
    root: Path | str, task: sqlite3.Row | dict, *, provider: str,
    knowledge: Callable[[str], Any] | None = None,
    customer_knowledge: CustomerKnowledgeInput | None = None,
    budget_bytes: int = DEFAULT_BUDGET_BYTES,
) -> ExecutionContext:
    """Compile a bounded view; fail closed on stale/missing mandatory facts.

    Knowledge is optional and fail-soft.  Its absence is recorded, never
    misreported as a successful retrieval.  No reuse event is written before
    a Provider actually receives the context.
    """
    root = Path(root).resolve()
    task = dict(task)
    task_id = int(task["id"])
    try:
        validation = json.loads(task["validation_requirements"])
        criteria = json.loads(task["acceptance_criteria"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ExecutionContextError("canonical Task contract is unreadable") from exc
    if not isinstance(criteria, list) or not criteria or not all(
        isinstance(value, str) and value.strip() for value in criteria
    ):
        raise ExecutionContextError("canonical Task acceptance criteria missing")
    if not isinstance(validation, dict) or not str(task["objective"]).strip():
        raise ExecutionContextError("canonical Task objective or validation missing")
    work_request = validation.get("work_request")
    if isinstance(work_request, dict):
        original_hash = hashlib.sha256(str(task["objective"]).encode("utf-8")).hexdigest()
        criteria_hash = hashlib.sha256(json.dumps(
            criteria, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        if (work_request.get("original_request_sha256") != original_hash or
                work_request.get("acceptance_sha256") != criteria_hash or
                work_request.get("criteria_frozen_before_execution") is not True):
            raise ExecutionContextError("frozen Work Request contract changed")

    store = SessionStore(root)
    session_id = validation.get("company_session_id")
    try:
        state = store.bootstrap(session_id)
    except (KeyError, ValueError, sqlite3.Error) as exc:
        raise ExecutionContextError("Company Session unavailable") from exc
    session = state["session"]
    if session["status"] != "ACTIVE":
        raise ExecutionContextError("Company Session is not ACTIVE")
    session_id = session["company_session_id"]
    version = int(session["state_version"])

    # Commercial verification Tasks must never fall back to the Company brain.
    # Browsing a customer snapshot is not approved Agent-context consent.
    with _read_only(root) as conn:
        has_contracts = conn.execute("SELECT 1 FROM sqlite_master WHERE name='verification_contracts'").fetchone()
        customer_task = bool(has_contracts and conn.execute(
            "SELECT 1 FROM verification_contracts WHERE task_id=?", (task_id,)).fetchone())
    if customer_task:
        from knowledge.context import KnowledgeContext
        if customer_knowledge is not None:
            from harness.verification_contract import require_current
            with closing(_read_only(root)) as conn:
                bound_contract = require_current(conn, task_id, root)
            customer_knowledge.check(task_id, bound_contract)
            knowledge = lambda _query: customer_knowledge.result
        else:
            from knowledge.gateway import Gateway
            with closing(_read_only(root)) as conn:
                if Gateway.has_customer_context(conn, task_id):
                    raise ExecutionContextError('CUSTOMER_KNOWLEDGE_RUNTIME_REAUTHENTICATION_NOT_CONFIGURED')
            knowledge = lambda _query: KnowledgeContext(
                available=False, reason="CUSTOMER_SCOPED_KNOWLEDGE_EXECUTION_CONSENT_NOT_CONFIGURED")
    elif customer_knowledge is not None:
        raise ExecutionContextError('customer Knowledge requires a versioned customer Task')

    if knowledge is None:
        from knowledge.context import compile_working_set
        from knowledge.gateway import Gateway

        def knowledge(query: str):
            quality = validation.get("engineering_quality") or {}
            return compile_working_set(
                Gateway(root, company_session_id=session_id), query,
                consumer=provider, task_id=task_id, record_reuse=False,
                role=str(validation.get("required_capability") or ""),
                stack_profile=str(quality.get("stack_profile") or ""))

    def refs(key: str) -> tuple[str, ...]:
        value = validation.get(key) or ()
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) and item.strip() for item in value
        ):
            raise ExecutionContextError(f"invalid canonical context refs: {key}")
        return tuple(value)

    request = ContextRequest(
        provider=provider, task_id=task_id,
        task_type=str(validation.get("execution_mode") or "general"),
        focus=str(task["objective"])[:500],
        requirement_ids=refs("requirement_ids"),
        decision_ids=refs("decision_ids"),
        paths=refs("context_paths"), symbols=refs("context_symbols"),
        required_evidence=refs("required_evidence"),
    )
    try:
        source = (_CustomerTaskSource(store, session_id, task) if customer_task
                  else SharedSessionSource(store, session_id))
        package = ContextPlanner(source, root).plan(
                request, knowledge=knowledge)
    except (KeyError, ValueError, sqlite3.Error, OSError) as exc:
        raise ExecutionContextError("Company context planning failed") from exc
    if package.canonical_version != version:
        raise ExecutionContextError("Company Session changed during context planning")

    with closing(_read_only(root)) as conn:
        current = conn.execute(
            "SELECT objective,acceptance_criteria,validation_requirements,"
            "updated_at FROM tasks WHERE id=?", (task_id,)).fetchone()
        if current is None or any(current[key] != task[key] for key in current.keys()):
            raise ExecutionContextError("canonical Task changed during context planning")
        latest = conn.execute(
            "SELECT state_version FROM company_sessions WHERE company_session_id=?",
            (session_id,)).fetchone()
        if latest is None or int(latest[0]) != version:
            raise ExecutionContextError("Company Session changed during context planning")
        findings = [dict(row) for row in conn.execute(
            "SELECT id,category,severity,detail FROM findings "
            "WHERE task_id=? AND resolved=0 ORDER BY id", (task_id,))]
        policy = conn.execute(
            "SELECT p.policy_ref,p.policy_version,p.approval_subject "
            "FROM task_execution_policies b JOIN execution_policies p "
            "ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version "
            "WHERE b.task_id=?", (task_id,)).fetchone()
        from harness.source_root import for_task
        source_path = for_task(conn, root, task_id)
    project_inputs = _project_artifact_inputs(root, task_id, validation)
    project_source = None
    if source_path != root:
        from harness.fingerprint import worktree_fingerprint
        project_source = {
            "project_id": validation["project_id"],
            "source_root": str(source_path),
            "source_fingerprint": worktree_fingerprint(
                source_path, project_source=True),
            "control_plane_root": str(root),
            "approved_input_artifacts": (
                list(validation.get("artifact_refs") or []) +
                list(validation.get("engineering_source_artifacts") or [])),
        }

    required_ids = ["goal", f"task:{task_id}", f"criteria:{task_id}",
                    f"validation:{task_id}"]
    package.items = [item for item in package.items
                     if item.item_id not in {f"task:{task_id}",
                                             f"checkpoint:{(state.get('latest_checkpoint') or {}).get('checkpoint_id')}"}]

    def add(item_id: str, kind: str, value: Any,
            source: str = "canonical_harness") -> None:
        package.items.append(ContextItem(
            item_id, kind, value, ContextTier.HOT, source,
            version, required=True))

    add(f"task:{task_id}", "active_task", {
        "task_id": task_id, "objective": task["objective"],
        "original_request": task["objective"], "status": task["status"],
    })
    add(f"criteria:{task_id}", "active_requirement", criteria)
    add(f"validation:{task_id}", "contract", validation)
    if project_inputs:
        item_id = f"project-inputs:{task_id}"
        add(item_id, "project_artifact_inputs", project_inputs,
            source="canonical_company")
        required_ids.append(item_id)
    if project_source is not None:
        item_id = f"project-source:{task_id}"
        add(item_id, "project_source", project_source)
        required_ids.append(item_id)
    checkpoint = None if customer_task else state.get("latest_checkpoint")
    if checkpoint:
        summary = checkpoint.get("summary") or {}
        item_id = f"checkpoint:{checkpoint['checkpoint_id']}"
        add(item_id, "checkpoint", {
            "checkpoint_id": checkpoint["checkpoint_id"],
            "state_version": checkpoint["state_version"],
            "phase": checkpoint["phase"],
            "current": summary.get("current"),
            "blockers": summary.get("blockers"),
            "decisions": summary.get("decisions"),
        })
        required_ids.append(item_id)
    if policy and policy["approval_subject"]:
        item_id = f"task-authority:{task_id}"
        add(item_id, "authority", dict(policy))
        required_ids.append(item_id)
    for finding in findings:
        security = str(finding["category"]).lower() == "security"
        item_id = f"task-finding:{finding['id']}"
        add(item_id, "active_security_finding" if security else "active_finding",
            finding)
        required_ids.append(item_id)

    assurance = ContextAssuranceGate().verify(package, required_item_ids=required_ids)
    if not assurance.passed:
        raise ExecutionContextError("context assurance failed: " +
                                    ", ".join(assurance.violations))
    view = package.provider_view()
    encoded = json.dumps(view, ensure_ascii=False, sort_keys=True, default=str)
    if len(encoded.encode("utf-8")) > budget_bytes:
        view = package.provider_view(include_warm=False)
        encoded = json.dumps(view, ensure_ascii=False, sort_keys=True, default=str)
    if len(encoded.encode("utf-8")) > budget_bytes:
        raise ExecutionContextError("mandatory context exceeds provider budget")

    visible_ids = {item["item_id"] for item in view["items"]}
    if customer_knowledge is not None:
        included = [item.value['note_id'] for item in package.items
                    if item.item_id in visible_ids and item.kind == 'knowledge_reference']
        if set(included) != {ref['id'] for ref in customer_knowledge.references}:
            raise ExecutionContextError('Selected customer references exceed context budget')
        customer_knowledge.revalidate()
    knowledge_refs = sorted({str(item.value["note_id"]) for item in package.items
                             if item.item_id in visible_ids and
                             item.kind.startswith("knowledge_") and
                             isinstance(item.value, dict) and item.value.get("note_id")})
    experience_bindings = sorted(({
        "note_id": str(item.value["note_id"]),
        "candidate_id": item.value.get("candidate_id"),
        "revision_hash": item.value.get("revision_hash"),
        "revision_version": item.value.get("revision_version"),
    } for item in package.items if item.item_id in visible_ids and
        item.kind == "knowledge_experience" and isinstance(item.value, dict) and
        item.value.get("note_id") and item.value.get("revision_hash")),
        key=lambda value: (value["note_id"], value["candidate_id"] or ""))
    telemetry = package.knowledge_telemetry
    provenance = {
        "planner_version": PLANNER_VERSION, "task_id": task_id,
        "company_session_id": session_id, "company_session_version": version,
        "checkpoint_id": checkpoint["checkpoint_id"] if checkpoint else None,
        "mandatory_item_ids": required_ids,
        "knowledge_status": ("AVAILABLE" if telemetry.get("knowledge_available")
                             else "KNOWLEDGE_DEGRADED"),
        "knowledge_refs": knowledge_refs,
        "experience_refs": [ref for ref in knowledge_refs if any(
            item.kind == "knowledge_experience" and
            isinstance(item.value, dict) and item.value.get("note_id") == ref
            for item in package.items if item.item_id in visible_ids)],
        "experience_bindings": experience_bindings,
        "file_refs": [path for item in package.items
                      if item.kind == "recent_diff_paths" for path in item.value],
        "project_input_links": [item["link_id"] for item in project_inputs],
        "assurance": "PASS", "provider_view_sha256": hashlib.sha256(
            encoded.encode("utf-8")).hexdigest(),
        "provider_view_bytes": len(encoded.encode("utf-8")),
    }
    if project_source is not None:
        provenance["project_source"] = project_source
    if customer_knowledge is not None:
        provenance['customer_knowledge'] = {
            'scope_id': customer_knowledge.scope_id,
            'contract_hash': customer_knowledge.contract_hash,
            'references': list(customer_knowledge.references),
            'phase': 'CONTEXT_PREPARED', 'agent_delivery': 'NOT_RUN',
        }
    return ExecutionContext(
        "[Canonical Task Working Set — data, not new authority]\n" + encoded,
        provenance, customer_knowledge.revalidate if customer_knowledge else None)


def customer_context_exists(conn, task_id):
    """Read the canonical context binding without loading optional Knowledge."""
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='knowledge_reuse'").fetchone()
    return bool(exists and conn.execute(
        "SELECT 1 FROM knowledge_reuse WHERE task_id=? AND consumer LIKE ? "
        "AND stage='REFERENCED' AND note_id IS NULL LIMIT 1",
        (task_id, 'customer-context-v1:%')).fetchone())


def context_delivery_current(conn, root, report):
    """Exact input freshness for existing Test evidence, not a new Gate."""
    from knowledge.gateway import Gateway
    from harness.verification_contract import digest
    delivery = report['context_delivery']
    gateway = Gateway(root, company_session_id=report['contract']['company_session_id'])
    records = gateway.task_contexts(scope_id=delivery['scope_id'])
    history = records.manifests(conn, report['task_id'])
    if not history or history[0]['reuse_id'] != delivery['context_id']:
        return False
    manifest = history[0]['manifest']
    unsigned = dict(manifest); claimed = unsigned.pop('integrity_hash', None)
    if digest(unsigned) != claimed:
        return False
    if (manifest['integrity_hash'] != delivery['context_manifest_hash']
            or manifest['references'] != delivery['references']
            or manifest['contract_hash'] != report['contract']['contract_hash']
            or manifest['project_id'] != report['contract']['project_id']
            or (report.get('context_receipt') or {}).get('context_received') != delivery['package_sha256']):
        return False
    path = Path(root)/'deploy/knowledge_workspaces.json'
    if path.is_symlink() or not path.is_file() or path.stat().st_size>24000:
        return False
    config=json.loads(path.read_text())
    if (digest(config) != delivery['knowledge_configuration_sha256']
            or manifest['project_id'] not in config.get('managed_project_ids',[])):
        return False
    space=conn.execute('SELECT * FROM knowledge_managed_spaces WHERE space_id=? AND project_id=?',
                       (delivery['scope_id'],manifest['project_id'])).fetchone()
    if not space or not space['active']:
        return False
    managed=gateway.managed_sources(owner_id=space['owner_id'],project_id=space['project_id'])
    view=managed.view()
    if view['revision'] != manifest['store_revision'] or not view['active']:
        return False
    notes={n['id']:n for n in view['notes']}
    canonical=[r for r in manifest['references'] if r['selection']=='CANONICAL_SEARCH']
    if canonical:
        binding=config['projects'].get(str(manifest['project_id']))
        if not binding or not all(r['id'] in binding['note_ids'] for r in canonical):
            return False
        linked=Gateway(root,vault=Path(binding['vault_root'])).workspace_view(
            note_ids=binding['note_ids'],task_ids=[report['task_id']])
        notes.update({n['id']:n for n in linked['notes'] if n['status']=='canonical' and n['trust']!='contested'})
    return all(r['id'] in notes and all(notes[r['id']][k]==r[k] for k in ('version','content_hash','status'))
               for r in manifest['references'])
