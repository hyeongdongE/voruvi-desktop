"""Deterministic test adapter for existing Dispatcher/Claim/Test/Evidence.

Does not complete a Task, manufacture a Review or promote an outcome. A real
test result can advance VERIFYING to REVIEWING; the unchanged Gate decides
whether any eventual independent Review is eligible.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
import tempfile
from datetime import datetime, timedelta, timezone
import uuid

from . import db, durable, execution_authority, recovery, states, tasks
from . import verification_contract as contract
from . import verification_sandbox as sandbox
from deploy.authority.source_snapshot import _git
from supervisor.adapters.base import ExecutionCostType
from knowledge.errors import KnowledgeError


class LocalContextDelivery:
    """Ephemeral authenticated adapter for the EXISTING local worker.

    Not a remotely enrolled device or a bearer ticket. Only the trusted local
    process holds the live authorization callback; exported JSON grants no
    execution authority. Restart loses this connection, never resumes a Claim.
    """
    runner_kind = 'COLOCATED_ISOLATED_DETERMINISTIC'

    def run_sandbox(self, source, **kwargs):
        return sandbox.run(source, **kwargs)

    def __init__(self, root, manifest, compiled, *, authorize, expires_at, knowledge_config_hash):
        self.root = Path(root).resolve()
        self.manifest = json.loads(json.dumps(manifest))
        self.compiled = compiled
        self.authorize = authorize
        self.expires_at = datetime.fromisoformat(expires_at)
        self.runner_id = 'lr_' + uuid.uuid4().hex
        self.connected = True
        self.knowledge_config_hash = knowledge_config_hash

    def disconnect(self):
        self.connected = False

    def check(self):
        if not self.connected:
            raise contract.ContractError('Local context connection disconnected')
        if datetime.now(timezone.utc) >= self.expires_at:
            raise contract.ContractError('Local context authentication expired; reauthenticate')
        from knowledge.errors import KnowledgeError
        try:
            unsigned = dict(self.manifest); claimed = unsigned.pop('integrity_hash', None)
            if contract.digest(unsigned) != claimed:
                raise contract.ContractError('Prepared Context manifest integrity mismatch')
            self.authorize()
            self.compiled.before_execution()
        except (PermissionError, KnowledgeError, ValueError) as exc:
            raise contract.ContractError('Local context authorization/staleness: ' + str(exc)) from exc
        if hashlib.sha256(self.compiled.text.partition('\n')[2].encode()).hexdigest() != self.manifest['provider_view_sha256']:
            raise contract.ContractError('Compiled context integrity changed')

    def package(self, conn, root, claim, unit):
        self.check()
        if claim['task_id'] != self.manifest['task_id']:
            raise contract.ContractError('Local context Task mismatch')
        item = require_profile(conn, root, claim['task_id'])
        m = self.manifest
        if (Path(root).resolve() != self.root or m['task_id'] != claim['task_id']
                or m['project_id'] != item['project_id'] or m['contract_hash'] != item['contract_hash']
                or m['target_commit'] != item['target_commit']
                or m['project_source_fingerprint'] != item['source_fingerprint']):
            raise contract.ContractError('Local context Project/Task/source binding mismatch')
        from .source_root import for_task
        source = for_task(conn, self.root, claim['task_id'])
        now = datetime.now(timezone.utc)
        value = {'schema_version': 1, 'execution_id': claim['claim_id'],
            'execution_unit_id': unit['id'], 'runner_id': self.runner_id,
            'runner_kind': self.runner_kind, 'task_id': item['task_id'],
            'project_id': item['project_id'], 'company_session_id': item['company_session_id'],
            'scope_id': m['scope_id'], 'contract_hash': item['contract_hash'], 'contract_version': item['version'],
            'contract_task_id': item['task_id'], 'contract_series_task_id': item['series_task_id'],
            'target_commit': item['target_commit'], 'project_source_fingerprint': item['source_fingerprint'],
            'workspace_identity': contract.digest({'root': str(source.resolve()), 'project_id': item['project_id']}),
            'context_id': m['context_id'], 'context_manifest_hash': m['integrity_hash'],
            'knowledge_configuration_sha256': self.knowledge_config_hash,
            'references': m['references'], 'context': self.compiled.text,
            'context_sha256': hashlib.sha256(self.compiled.text.encode()).hexdigest(),
            'provider_view_sha256': m['provider_view_sha256'],
            'permissions': {'profile': profile(root, item['project_id']), 'source': 'READ_ONLY',
                            'network': False, 'provider': None, 'arbitrary_commands': False},
            'issued_at': now.isoformat(), 'expires_at': min(now + timedelta(seconds=120), self.expires_at).isoformat()}
        if hasattr(self,'runner_identity'):
            value['runner_identity']=dict(self.runner_identity)
        value['package_sha256'] = contract.digest(value)
        if hasattr(self, '_bound_package'):
            raise contract.ContractError('Local connection already bound; reconnect for a new execution')
        self._bound_package = json.loads(json.dumps(value))
        return value

    def revalidate(self, conn, root, claim, unit, package):
        self.check()
        value = dict(package); claimed = value.pop('package_sha256')
        if contract.digest(value) != claimed:
            raise contract.ContractError('Local context package integrity mismatch')
        if package != self._bound_package or Path(root).resolve() != self.root:
            raise contract.ContractError('Local context package target changed')
        actual = execution_authority.claim(conn, claim['claim_id'])
        actual_unit = durable.load_unit(unit['id'], root=root)
        item = require_profile(conn, root, claim['task_id'])
        from .source_root import for_task
        source = for_task(conn, self.root, claim['task_id'])
        if (actual['released_at'] is not None or actual['task_id'] != package['task_id']
                or actual['execution_unit_id'] != unit['id'] or actual_unit['state'] != durable.ACTIVE
                or actual_unit['claim_id'] != actual['claim_id']
                or package['contract_hash'] != item['contract_hash']
                or package['workspace_identity'] != contract.digest({'root':str(source.resolve()),'project_id':item['project_id']})):
            raise contract.ContractError('Local context Claim/source no longer current')
        if datetime.now(timezone.utc) >= datetime.fromisoformat(package['expires_at']):
            raise contract.ContractError('Local context request expired')


def customer_context_exists(conn, task_id):
    from knowledge.gateway import Gateway
    return Gateway.has_customer_context(conn, task_id)


def context_delivery_current(conn, root, report):
    """Exact input freshness for existing Test evidence, not a new Gate."""
    from knowledge.gateway import Gateway
    delivery = report['context_delivery']
    gateway = Gateway(root, company_session_id=report['contract']['company_session_id'])
    records = gateway.task_contexts(scope_id=delivery['scope_id'])
    history = records.manifests(conn, report['task_id'])
    if not history or history[0]['reuse_id'] != delivery['context_id']:
        return False
    manifest = history[0]['manifest']
    unsigned = dict(manifest); claimed = unsigned.pop('integrity_hash', None)
    if contract.digest(unsigned) != claimed:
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
    if (contract.digest(config) != delivery['knowledge_configuration_sha256']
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


def profile(root, project_id):
    path = Path(root) / "deploy/verification_profiles.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 65536:
        raise contract.ContractError("sanctioned Project verification profile NOT_AVAILABLE")
    try:
        config = json.loads(path.read_text())
        if (set(config) != {"schema_version", "projects"} or config["schema_version"] != 1
                or not isinstance(config["projects"], dict)
                or config["projects"].get(str(project_id)) != [sandbox.PROFILE_ID]):
            raise ValueError()
    except (ValueError, TypeError):
        raise contract.ContractError("sanctioned Project verification profile NOT_AVAILABLE") from None
    # Server-owned profile version includes runner bytes, limits and the
    # isolation implementation. Changing any of these requires new approval.
    return sandbox.profile_definition()


def require_profile(conn, root, task_id):
    item = contract.require_current(conn, task_id, root)
    expected = profile(root, item["project_id"])
    if tasks.validation(tasks.resolve_task(conn, task_id)).get("verification_profile") != expected:
        raise contract.ContractError("verification profile changed; save and approve a new version")
    return item


def availability(root, project_id):
    try:
        execution_authority.require_source_reuse_integrity(Path(root))
        selected = profile(root, project_id)
        ready = sandbox.readiness()
        return {**ready, "profile": selected}
    except execution_authority.OutcomeRejected:
        return {"available": False, "reason": "Protected control-plane changes are not adopted (SELF_INTEGRITY); execution remains blocked until sanctioned adoption.", "profile": None}
    except contract.ContractError:
        return {"available": False, "reason": "No sanctioned isolated Project verification profile is connected (NOT_AVAILABLE). Operator configuration is required.", "profile": None}


def capture_commit(source, target, item):
    """Copy only committed regular blobs, never .git/config/ignored secrets.

Compare snapshot bytes with the approved worktree fingerprint. Dirty trees,
symlinks, submodules, LFS/smudge substitutions and untracked source fail closed.
Git archive/external filters and repository hooks are never executed.
"""
    listing = _git(source, "ls-tree", "-rz", "--long", item["target_commit"])
    entries = [x for x in listing.split(b"\0") if x]
    if len(entries) > 1000:
        raise contract.ContractError("profile source file limit exceeded")
    total = 0
    files = []
    for entry in entries:
        meta, raw_path = entry.split(b"\t", 1)
        mode, kind, oid, size = meta.split()
        rel = raw_path.decode("utf-8")
        parts = Path(rel).parts
        if (mode not in {b"100644", b"100755"} or kind != b"blob" or not parts
                or Path(rel).is_absolute() or ".." in parts or parts[0] in {".git", "_workspace", ".codex", ".claude"}
                or Path(rel).suffix.lower() in {".pem", ".key", ".db", ".sqlite", ".p12"}
                or any(word in Path(rel).name.lower() for word in ("credential", "secret", "token"))
                or Path(rel).name.startswith(".env")):
            raise contract.ContractError("unsafe committed path for verification profile")
        total += int(size)
        if int(size) > 1048576 or total > 16777216:
            raise contract.ContractError("profile source byte limit exceeded")
        data = _git(source, "cat-file", "blob", oid.decode())
        if len(data) != int(size):
            raise contract.ContractError("Commit blob identity differs")
        files.append((rel, data))
    fp = hashlib.sha256()
    for rel, data in sorted(files):
        fp.update(rel.encode()); fp.update(b"\0"); fp.update(hashlib.sha256(data).digest()); fp.update(b"\n")
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    if fp.hexdigest() != item["source_fingerprint"]:
        raise contract.ContractError("profile requires clean committed source; save changes and approve the new Commit")
    if not (target / "tests").is_dir():
        raise contract.ContractError("profile requires committed tests/ with stdlib unittest cases")


def cancelled(conn, task_id, contract_hash):
    return bool(conn.execute("SELECT 1 FROM events WHERE task_id=? AND source='verification' AND tool='execution.cancel' AND detail=?",
                             (task_id, contract_hash)).fetchone())


def test_evidence_valid(conn, root, task_id, run):
    """An unlinked/manual PASS is not an isolated execution result."""
    try:
        row = conn.execute("SELECT detail FROM events WHERE task_id=? AND source='verification' AND tool='execution.result' ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
        ref = json.loads(row[0])
        if ref["run_id"] != run["id"]:
            return False
        evidence = conn.execute("SELECT e.*,a.path FROM company_evidence_provenance e JOIN company_artifacts a ON a.artifact_id=e.artifact_id WHERE e.evidence_id=? AND e.task_id=? AND a.task_id=?",
                                (ref["evidence_id"], task_id, task_id)).fetchone()
        path = Path(root) / evidence["path"]
        if path.is_symlink() or not path.resolve().is_relative_to(Path(root).resolve() / "_workspace/verification"):
            return False
        data = path.read_bytes()
        payload = json.loads(data)
        # Authentication proves the reporting device, not the truth of code
        # executed on a customer-controlled OS. Never silently broaden the
        # existing trusted isolated-test admission contract.
        if payload.get('execution_trust') == 'UNATTESTED_CUSTOMER_RUNNER':
            return False
        item = require_profile(conn, root, task_id)
        claim = execution_authority.claim(conn, payload["claim_id"])
        unit = durable.load_unit(payload["execution_unit_id"], root=root)
        if payload.get('context_delivery'):
            if not context_delivery_current(conn, root, payload):
                return False
        elif customer_context_exists(conn, task_id):
            return False
        return (hashlib.sha256(data).hexdigest() == evidence["artifact_hash"]
                and payload["task_id"] == task_id and payload["run_id"] == run["id"]
                and payload["contract"] == item and payload["status"] == "PASS"
                and claim["task_id"] == task_id and claim["attempt_number"] == run["attempt"]
                and claim["execution_unit_id"] == payload["execution_unit_id"]
                and claim["released_at"] is not None
                and unit["task_id"] == task_id and unit["claim_id"] == claim["claim_id"]
                and unit["attempt"] == run["attempt"] and unit["state"] == durable.RELEASED
                and run["fingerprint"] == item["source_fingerprint"]
                and run["head_ref"] == item["target_commit"]
                and evidence["producer"] == "harness.verification_execution"
                and evidence["company_session_id"] == item["company_session_id"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error, durable.DurableError, KnowledgeError):
        return False


def assurance_status(conn, root, task_id):
    """Read-only projection of existing Gate/Review/completion decisions.

    This authorizes no invocation, creates no Review and stores no readiness
    flag. Every read re-evaluates the exact current source and evidence.
    """
    from . import gate, validate
    task = tasks.resolve_task(conn, task_id)
    result = {"test": {"status": "NOT_RUN", "run_id": None},
              "review": {"status": "NOT_RUN", "run_id": None,
                         "execution_available": False, "blockers": []},
              "completion": {"status": "BLOCKED", "checks": []},
              "gate": {"ok": False, "evidence": {}, "reasons": []},
              "budget": {"settled": False}, "freshness": "UNKNOWN"}
    try:
        item = contract.require_current(conn, task_id, root)
        if item is None:
            raise contract.ContractError("versioned verification contract required")
    except contract.ContractError as exc:
        result["freshness"] = "STALE" if "STALE" in str(exc) or "changed" in str(exc) else "NOT_APPROVED"
        result["gate"]["reasons"] = [str(exc)]
        return result
    result["freshness"] = "CURRENT"
    verdict = gate.evaluate(conn, task_id, root)
    completion = validate.evaluate(conn, task_id, root)
    result["gate"] = {"ok": verdict.ok, "evidence": verdict.evidence, "reasons": verdict.reasons}
    for kind, name in (("test", "test"), ("review", "review")):
        row = conn.execute("SELECT * FROM runs WHERE task_id=? AND kind=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
                           (task_id, kind, item["source_fingerprint"])).fetchone()
        if row is not None:
            result[name].update({"run_id": row["id"], "status":
                "PASS" if kind in verdict.evidence else "FAIL" if row["result"] == "fail" else "INELIGIBLE"})
    reason = contract.completion_budget_reason(conn, task_id)
    result["budget"] = {"settled": reason is None, "reason": reason}
    result["completion"] = {"status": "PASS" if verdict.ok and completion.ok and task["status"] == states.COMPLETED else "BLOCKED",
                            "checks": [{"name": c.name, "ok": c.ok, "run_id": c.run_id} for c in completion.checks]}
    if result["review"]["status"] != "PASS":
        # Exact target preparation is useful even while invocations are blocked.
        # A test worker is not an Agent producer. Do not invent a producer RA
        # or silently relax the existing two-assignment Review contract.
        result["review"]["blockers"] = [
            {"code": "BOUNDED_PROVIDER_CONTRACT_REQUIRED", "detail": "Review needs an authorized connection and its applicable contract: verified subscription entitlement/usage consent or bounded API billing consent. Neither is configured here. Test-only consent does not authorize AI."},
            {"code": "GOVERNED_EXECUTION_CHAIN_REQUIRED", "detail": "The existing Review contract requires actual independent producer/reviewer executions. A deterministic test has no Agent producer assignment."}]
        test_id = verdict.evidence.get("test")
        if test_id is not None:
            ref = conn.execute("SELECT e.evidence_id,e.artifact_hash FROM events x JOIN company_evidence_provenance e ON e.evidence_id=json_extract(x.detail,'$.evidence_id')"
                " WHERE x.task_id=? AND e.task_id=? AND x.source='verification' AND x.tool='execution.result' AND json_extract(x.detail,'$.run_id')=? ORDER BY x.id DESC LIMIT 1",
                (task_id, task_id, test_id)).fetchone()
            if ref:
                target = {"task_id": task_id, "project_id": item["project_id"],
                          "contract_hash": item["contract_hash"], "target_commit": item["target_commit"],
                          "source_fingerprint": item["source_fingerprint"], "test_run_id": test_id,
                          "test_evidence_id": ref["evidence_id"], "test_evidence_sha256": ref["artifact_hash"]}
                result["review"]["target"] = {**target, "target_hash": contract.digest(target)}
    return result


def require_review_target(conn, root, task_id, target):
    """Preflight exact Review inputs; this is NOT permission to call a model."""
    current = assurance_status(conn, root, task_id)["review"].get("target")
    if (current is None or not isinstance(target, dict) or current != target
            or contract.digest(current) != contract.digest(target)):
        raise contract.ContractError("Review target is missing, stale or belongs to another Project/Task")
    return current


def cancel(conn, root, task_id):
    with contract.transaction(conn):
        # Stale/superseded input must not prevent stopping its running sandbox.
        # Web authorization and exact immutable contract hash are checked by
        # the owning adapter; cancellation cannot authorize new execution.
        item = contract.contract(conn, task_id)
        if not item:
            raise contract.ContractError("versioned verification required")
        conn.execute("INSERT INTO events(task_id,source,tool,detail,created_at) VALUES(?,'verification','execution.cancel',?,?)",
                     (task_id, item["contract_hash"], db.now()))
    return {"task_id": task_id, "status": "CANCELLATION_REQUESTED"}


def execute(conn, root, claim, unit, *, context_delivery=None):
    """Only Dispatcher calls after its normal atomic claim + budget reserve."""
    import os
    canonical = execution_authority.claim(conn, claim["claim_id"])
    actual_unit = durable.load_unit(unit["id"], root=root)
    reservation = conn.execute("SELECT status FROM execution_budget_reservations WHERE claim_id=?", (claim["claim_id"],)).fetchone()
    if (canonical["released_at"] is not None or canonical["owner_pid"] != os.getpid()
            or canonical["owner_pid_key"] != recovery.process_identity(os.getpid())
            or canonical["task_id"] != claim["task_id"]
            or unit["id"] != canonical["execution_unit_id"]
            or actual_unit["task_id"] != canonical["task_id"] or actual_unit["state"] != durable.ACTIVE
            or not reservation or reservation[0] != "HELD"):
        # Do not release a caller-substituted unit or write a result for it.
        raise contract.ContractError("active exact Claim/ExecutionUnit/reservation required")
    task_id = claim["task_id"]
    path = Path(root) / "_workspace/verification" / (claim["claim_id"] + ".json")
    result = {"status": "BLOCKED", "output": "", "provider_calls": 0}
    run_id = None
    try:
        item = require_profile(conn, root, task_id)
        execution_authority.require_source_reuse_integrity(Path(root))
        has_context = customer_context_exists(conn, task_id)
        if has_context and context_delivery is None:
            raise contract.ContractError('Prepared private Context requires authenticated local delivery; refusing silent omission')
        package = None
        if context_delivery is not None:
            if not isinstance(context_delivery, LocalContextDelivery):
                raise contract.ContractError('Authenticated local adapter required, not an exported package')
            package = context_delivery.package(conn, root, claim, unit)
            if context_delivery.runner_kind != LocalContextDelivery.runner_kind:
                result['execution_trust']='UNATTESTED_CUSTOMER_RUNNER'
            result['context_delivery'] = {k:v for k,v in package.items() if k != 'context'}
            result['context_delivery'].update(agent_delivery='NOT_RUN', improvement='NOT_MEASURED',
                outcome_verified='BLOCKED', phases=['CONTEXT_PREPARED'])
        from .source_root import for_task
        source = for_task(conn, Path(root), task_id)
        tasks.transition(conn, task_id, states.VERIFYING, "orchestrator", "approved isolated deterministic verification")
        with tempfile.TemporaryDirectory(prefix="ai-verification-") as folder:
            snapshot = Path(folder) / "source"
            snapshot.mkdir(mode=0o700)
            capture_commit(source, snapshot, item)
            require_profile(conn, root, task_id)
            context_file = None
            def revalidate():
                # Admission is a live lease, including executions without
                # private knowledge. Never rely only on a start-time check.
                current = require_profile(conn, root, task_id)
                live = execution_authority.claim(conn, claim['claim_id'])
                if (current != item or live['released_at'] is not None
                        or live['execution_unit_id'] != unit['id']
                        or durable.load_unit(unit['id'],root=root)['state'] != durable.ACTIVE):
                    raise contract.ContractError('Execution input/Claim lease changed')
                if context_delivery is not None:
                    context_delivery.revalidate(conn, root, claim, unit, package)
                elif customer_context_exists(conn, task_id):
                    raise contract.ContractError('Private context appeared during execution; prepare an authenticated run')
            if package is not None:
                context_file = Path(folder) / 'context.json'
                with context_file.open('x', encoding='utf-8') as stream:
                    json.dump(package, stream, ensure_ascii=False, sort_keys=True)
                context_file.chmod(0o400)
            revalidate()
            if cancelled(conn, task_id, item["contract_hash"]):
                result["status"] = "CANCELLED"
            else:
                runner = context_delivery.run_sandbox if context_delivery is not None else sandbox.run
                result.update(runner(snapshot, cancelled=lambda: cancelled(conn, task_id, item["contract_hash"]),
                    validate_context=revalidate,
                    **({'context_file':context_file, 'context_hash':package['package_sha256']}
                       if package is not None else {})))
            if package is not None:
                delivery = result['context_delivery']
                if result.get('context_receipt'):
                    delivery['phases'].extend(['RUNNER_RECEIVED','EXECUTION_STARTED','CONTEXT_DELIVERED'])
                if result.get('context_receipt') and result['status'] not in {'UNKNOWN','ERROR'}:
                    delivery['phases'].append('EXECUTION_COMPLETED')
                delivery.update(status=result['status'], tool_version=profile(root,item['project_id'])['sha256'],
                    runtime_unit=result.get('unit'), receipt_verified=bool(result.get('context_receipt')),
                    input_validation='PENDING_FINAL_REVALIDATION')
            revalidate()
            require_profile(conn, root, task_id)  # Never stamp changed source as tested.
            if package is not None:
                result['context_delivery']['input_validation']='PASS'
        if result["status"] not in {"BLOCKED", "UNKNOWN", "ERROR"}:
            run_id = tasks.record_run(conn, task_id, "test", "pass" if result["status"] == "PASS" else "fail",
                                      source, f"profile:{sandbox.PROFILE_ID}",
                                      f"{result['status']}; claim={claim['claim_id']}; evidence={path.relative_to(root)}; independent Review required")
    except (contract.ContractError, execution_authority.OutcomeRejected, OSError,
            ValueError, subprocess.SubprocessError) as exc:
        if result["status"] != "UNKNOWN":
            result["status"] = "BLOCKED"
        result["reason"] = str(exc)
        if tasks.resolve_task(conn, task_id)["status"] in {states.RUNNING, states.VERIFYING}:
            tasks.block(conn, task_id, "deterministic profile preflight failed", actor="orchestrator")
    finally:
        result.update({"task_id": task_id, "claim_id": claim["claim_id"], "execution_unit_id": unit["id"],
                       "contract": contract.contract(conn, task_id), "run_id": run_id,
                       "provider_actual_cost_micros": 0, "infrastructure_cost": "NOT_AVAILABLE"})
        result["execution_cost_type"] = ExecutionCostType.DETERMINISTIC.value
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as handle:
                json.dump(result, handle, ensure_ascii=False, sort_keys=True)
            from company_session.store import SessionStore, StaleState
            store = SessionStore(root)
            sid = result["contract"]["company_session_id"]
            for retry in range(3):
                try:
                    registered = store.register_evidence(sid, artifact_path=str(path.relative_to(root)),
                        provider="deterministic", producer="harness.verification_execution", status="PARTIAL",
                        task_id=task_id, run_id=str(run_id) if run_id else None,
                        validator="isolated-stdlib-unittest-v1", expected_version=store.state_version(sid))
                    break
                except StaleState:
                    if retry == 2:
                        raise
            result["evidence_id"] = registered["evidence_id"]
            conn.execute("INSERT INTO events(task_id,source,tool,detail,created_at) VALUES(?,'verification','execution.result',?,?)",
                         (task_id, json.dumps({"run_id": run_id, "evidence_id": result["evidence_id"]}), db.now()))
            conn.commit()
            if tasks.resolve_task(conn, task_id)["status"] == states.VERIFYING:
                tasks.transition(conn, task_id, states.REVIEWING if result["status"] == "PASS" else states.BLOCKED,
                                 "orchestrator", f"deterministic {result['status']}; independent Review required")
        except Exception:
            if tasks.resolve_task(conn, task_id)["status"] in {states.RUNNING, states.VERIFYING}:
                tasks.block(conn, task_id, "test Evidence registration incomplete; no eligible result", actor="orchestrator")
            raise
        finally:
            if result["status"] == "UNKNOWN":
                conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE claim_id=?", (claim["claim_id"],))
                conn.commit()
            durable.release(unit["id"], root=root, note="deterministic test terminal; Review remains independent")
            execution_authority.release_claim(conn, claim["claim_id"], reason="deterministic test terminal")
    return result
