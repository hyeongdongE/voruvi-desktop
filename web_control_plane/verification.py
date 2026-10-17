"""Authenticated product workspace adapters over Company and Harness.

Customer mode never projects global Snapshot/SSE/Office records. Every SQL
lookup starts with the authenticated Project grant and canonical goal binding.
"""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import uuid
import threading
import time

from company import db as company_db, project_source
from harness import db, execution_authority, tasks, gate, validate
from harness import verification_contract as contract
from harness import verification_execution as execution
from .operator_auth import AuthorizationError
from .read_only import connect_read_only
from .task_detail import TaskDetailBuilder
from supervisor.adapters.base import ExecutionCostType, customer_connection_options
from knowledge.errors import KnowledgeUnavailable


class VerificationAdapter:
    def __init__(self, root, *, company_session_id, auth_store):
        self.root = Path(root).resolve()
        self.sid = company_session_id
        self.auth = auth_store
        self.runners = CustomerRunnerCoordinator(self)

    def _authorize(self, session, project_id, scope="auth.read"):
        live = self.auth.authenticate(session._credential or "")
        if live.public() != session.public():
            raise AuthorizationError("authenticated session required")
        self.auth.authorize(session, scope=scope, company_session_id=self.sid,
                            project_id=project_id)

    def agent_catalog(self, session, project_id):
        self._project(session, project_id)
        from .agent_registry import project_catalog
        return project_catalog(self.root, project_id)

    def agent_plan(self, session, project_id, body):
        self._project(session, project_id)
        if not isinstance(body, dict) or set(body)-{'instruction','replacements'} or 'instruction' not in body:
            raise ValueError('Invalid plan preview')
        from .agent_registry import make_plan
        return {'agent_plan':make_plan(self.root,project_id,self.sid,session.principal.principal_id,
            body['instruction'],body.get('replacements'),operator_session_id=session.session_id)}

    def local_context_delivery(self, session, project_id, task_id, *, context_id, consent):
        """Authenticated in-process adapter, not browser execution/remote pairing.

        Only the existing live HumanPrincipal credential (in memory) authorizes
        access. Exported packages or caller-supplied labels grant no authority.
        """
        from harness.verification_execution import LocalContextDelivery
        from .knowledge import KnowledgeWorkspace
        workspace = KnowledgeWorkspace(self)
        digest = contract.digest
        if consent is not True:
            raise ValueError('Explicit local deterministic context delivery consent required')
        def authorize():
            self._task(session, project_id, task_id, 'harness.task.start')
            self._task(session, project_id, task_id, 'knowledge.manage')
            workspace.require_manage(session, project_id)
        authorize()
        state = workspace.task_context(session, project_id, task_id)
        if not state['contexts'] or state['contexts'][0]['context_id'] != context_id or state['contexts'][0]['validity'] != 'CURRENT':
            raise KnowledgeUnavailable('Exact current prepared Context required')
        managed = workspace._managed(session, project_id)
        manifest = managed.gateway.task_contexts(scope_id=managed.space).history(task_id)[0]['manifest']
        if manifest['scope_id'] != digest([session.principal.company_id+'/'+session.principal.principal_id,project_id]):
            raise AuthorizationError('Private Context owner binding mismatch')
        refs = manifest['references']
        body = {'consent': True, 'expected_revision': state['expected_revision'],
                'selected_raw': [{k:r[k] for k in ('id','version','content_hash')}
                                 for r in refs if r['selection']=='EXPLICIT_RAW'],
                'include_canonical': any(r['selection']=='CANONICAL_SEARCH' for r in refs)}
        compiled, _, _ = workspace.compile_task_context(session, project_id, task_id, body)
        if (compiled.provenance['provider_view_sha256'] != manifest['provider_view_sha256']
                or compiled.provenance['customer_knowledge']['references'] != refs):
            raise KnowledgeUnavailable('Prepared Context cannot be reproduced exactly; prepare again')
        return LocalContextDelivery(self.root, manifest, compiled,
            authorize=authorize, expires_at=session.expires_at,
            knowledge_config_hash=digest(json.loads((self.root/'deploy/knowledge_workspaces.json').read_text())))

    def projects(self, session):
        self.auth.authorize(session, scope="auth.read", company_session_id=self.sid)
        ids = sorted(session.project_ids)
        if not ids:
            return {"projects": []}
        with connect_read_only(self.root / "_workspace/company.db", "company") as conn:
            rows = conn.execute("SELECT id,name FROM projects WHERE id IN ("+",".join("?" for _ in ids)+") ORDER BY id", ids).fetchall()
        return {"projects": [dict(row) for row in rows]}

    def _project(self, session, project_id, scope="auth.read"):
        self._authorize(session, project_id, scope)
        with connect_read_only(self.root / "_workspace/company.db", "company") as conn:
            row = conn.execute("SELECT id,name FROM projects WHERE id=?", (project_id,)).fetchone()
            goals = [x[0] for x in conn.execute("SELECT goal_id FROM project_goals WHERE project_id=? ORDER BY goal_id", (project_id,))]
            if not row or not goals:
                raise AuthorizationError("Project is unavailable")
            identity = project_source.source_identity(conn, self.root, project_id)
        return dict(row), goals, identity

    def context(self, session, project_id):
        project, goals, identity = self._project(session, project_id)
        with connect_read_only(self.root / "_workspace/harness.db", "harness") as conn:
            rows = conn.execute("SELECT id,objective,status FROM tasks WHERE goal_id IN ("+",".join("?" for _ in goals)+") ORDER BY id DESC LIMIT 100", goals).fetchall()
            budget=contract.budget_status(conn,project_id)
            # Use the existing source resolver to prove a target, not a browser
            # path. HEAD is only queried for this sanctioned Project binding.
        from harness.fingerprint import head_ref
        commit = head_ref(Path(identity["source_root"]))
        available = execution.availability(self.root, project_id)
        basis = {"project_id": project_id, "goals": goals, "source_fingerprint": identity["source_fingerprint"], "target_commit": commit,
                 "verification_profile": available["profile"]}
        return {"project": project, "tasks": [dict(row) for row in rows],
                "target_commit": commit, "expected_revision": contract.digest(basis),"budget":budget,
                "execution_available": available["available"], "verification_profile": available["profile"],
                "execution_blocker": available["reason"] + " Paid API billing upper bound NOT_AVAILABLE; customer subscription connections require their own verified entitlement contract.",
                "provider_connections": {
                    "scope": "CUSTOMER_PROJECT", "default_ai_connection_id": None,
                    "platform_funded_api_default": False,
                    "management_fee": {"status": "PRICE_HYPOTHESIS", "currency": "KRW", "monthly_amount": 19900,
                                       "unlimited_model_usage_included": False},
                    "options": customer_connection_options("codex") + customer_connection_options("claude"),
                    "current_test_path": {"execution_cost_type": ExecutionCostType.DETERMINISTIC.value,
                                          "provider_invocations": 0, "model_usage_charge_micros": 0,
                                          "infrastructure_cost": "NOT_MEASURED", "available": available["available"]},
                }}

    def _task(self, session, project_id, task_id, scope="auth.read"):
        project, goals, identity = self._project(session, project_id, scope)
        with connect_read_only(self.root / "_workspace/harness.db", "harness") as conn:
            task = conn.execute("SELECT * FROM tasks WHERE id=? AND goal_id IN ("+",".join("?" for _ in goals)+")", (task_id, *goals)).fetchone()
        if not task:
            raise AuthorizationError("Task unavailable")
        return dict(task), identity

    def detail(self, session, project_id, task_id):
        task, _ = self._task(session, project_id, task_id)
        detail = TaskDetailBuilder(self.root, company_session_id=self.sid, goal_id=task["goal_id"]).build(task_id)
        with connect_read_only(self.root / "_workspace/harness.db", "harness") as conn:
            item = contract.contract(conn, task_id)
            consent=conn.execute("SELECT max_micros FROM execution_budget_consents WHERE task_id=?",(task_id,)).fetchone() if item else None
            previous = [dict(row) for row in conn.execute("SELECT t.id,t.objective,c.version FROM verification_contracts c JOIN tasks t ON t.id=c.task_id WHERE c.series_task_id=? AND c.project_id=? AND c.version<? ORDER BY c.version LIMIT 20",
                (item["series_task_id"],project_id,item["version"]))] if item else []
            status, reason = "NOT_APPROVED", "Approve the exact criteria and Commit before requesting verification."
            requested = False
            reservation = None
            execution_result = None
            assurance = None
            if item:
                requested = bool(conn.execute("SELECT 1 FROM events WHERE task_id=? AND source='verification' AND tool='execution.request' AND detail=?", (task_id, item["contract_hash"])).fetchone())
                reservation = conn.execute("SELECT status,max_micros,actual_micros FROM execution_budget_reservations WHERE task_id=? ORDER BY created_at DESC LIMIT 1", (task_id,)).fetchone()
                recorded = conn.execute("SELECT detail FROM events WHERE task_id=? AND source='verification' AND tool='execution.result' ORDER BY id DESC LIMIT 1", (task_id,)).fetchone()
                if recorded:
                    ref = json.loads(recorded[0])
                    evidence = conn.execute("SELECT e.artifact_hash,a.path FROM company_evidence_provenance e JOIN company_artifacts a ON a.artifact_id=e.artifact_id WHERE e.evidence_id=? AND e.task_id=? AND e.company_session_id=?", (ref["evidence_id"], task_id, self.sid)).fetchone()
                    if evidence:
                        import hashlib
                        path = self.root / evidence["path"]
                        if path.resolve().is_relative_to(self.root / "_workspace/verification") and not path.is_symlink() and path.is_file() and path.stat().st_size < 100000:
                            data = path.read_bytes()
                            if hashlib.sha256(data).hexdigest() == evidence["artifact_hash"]:
                                payload = json.loads(data)
                                execution_result = {k: payload.get(k) for k in ("status", "claim_id", "execution_unit_id", "run_id", "duration_seconds", "provider_actual_cost_micros", "infrastructure_cost", "execution_cost_type")}
                                execution_result["evidence_id"] = ref["evidence_id"]
                try:
                    assurance = execution.assurance_status(conn, self.root, task_id)
                    if assurance["freshness"] != "CURRENT":
                        raise contract.ContractError(assurance["gate"]["reasons"][0])
                    complete = assurance["completion"]["status"] == "PASS"
                    status, reason = ("VERIFIED", "Current Harness completion Gate passed.") if complete else ("NOT_VERIFIED", "Required current tests, independent Review or completion validation are missing or failed.")
                    if not complete and any(assurance[k]["status"] == "FAIL" for k in ("test", "review")):
                        status, reason = "FAILED", "A current recorded check failed. Inspect its evidence before revalidation."
                    elif assurance["test"]["status"] == "INELIGIBLE":
                        execution_result = None  # Do not present unverified report bytes as a current Test PASS.
                        reason = "Recorded test evidence is missing or inconsistent. A current isolated run is required."
                except contract.ContractError as exc:
                    reason = str(exc)
                    status = "STALE" if "STALE" in reason or "changed" in reason else "NOT_APPROVED"
        available = execution.availability(self.root, project_id)
        if status == "NOT_VERIFIED" and execution_result and execution_result["status"] == "PASS":
            reason = "Isolated tests passed. Current independent Review and full completion validation are still required."
        detail['agent_plan'] = tasks.validation(task).get('agent_plan')
        detail["verification"] = {"status": status, "reason": reason, "contract": item,
                                  "execution_available": available["available"] and status == "NOT_VERIFIED" and not requested and tasks.validation(task).get("verification_profile") == available["profile"],
                                  "execution_blocker": available["reason"] + " Paid API billing upper bound NOT_AVAILABLE; subscription connection/usage entitlement remains unverified.",
                                  "execution_state": task["status"] if requested else "NOT_REQUESTED",
                                  "execution_result": execution_result,
                                  "execution_cost_type": ExecutionCostType.DETERMINISTIC.value if tasks.validation(task).get("verification_profile") else None,
                                  "assurance": assurance,
                                  "budget_reservation": dict(reservation) if reservation else None,
                                  "previous_requests":previous,
                                  "approved_max_micros":consent[0] if consent else None}
        return detail

    def create(self, session, project_id, body):
        project, goals, _ = self._project(session, project_id, "harness.task.create")
        current = self.context(session, project_id)
        if current["expected_revision"] != body["expected_revision"]:
            raise contract.ContractError("Project source changed; refresh before saving")
        criteria, request = body["criteria"], body["instruction"]
        if (not isinstance(request, str) or not request.strip() or len(request)>3000 or
                not isinstance(criteria, list) or not 1<=len(criteria)<=30 or
                any(not isinstance(x,str) or not x.strip() or len(x)>500 for x in criteria)):
            raise contract.ContractError("explicit request and bounded criteria required")
        parent_id = body["parent_task_id"]
        if parent_id is not None:
            if type(parent_id) is not int:
                raise contract.ContractError("invalid revision parent")
            self._task(session, project_id, parent_id)
        if body["target_commit"] != current["target_commit"]:
            raise contract.ContractError("only the exact currently connected Commit may be selected")
        agent_plan = None
        if 'agent_plan_hash' in body:
            agent_plan=self.agent_plan(session,project_id,{'instruction':request,
                'replacements':body.get('agent_replacements',{})})['agent_plan']
            if body['agent_plan_hash']!=agent_plan['plan_hash']:
                raise contract.ContractError('Agent plan changed; preview and confirm again')
        elif 'agent_replacements' in body:
            raise ValueError('Agent plan hash required')
        conn = db.connect(self.root)
        try:
            try:
                selected = execution.profile(self.root, project_id)
            except contract.ContractError:
                selected = None
            policy = execution_authority.define_policy(conn, policy_ref="verification-"+uuid.uuid4().hex,
                project_id=project_id, automated_allowed=True, approval_subject="verification:"+uuid.uuid4().hex,
                source="authenticated exact criteria/Commit verification consent")
            task_id = tasks.create_task(conn, goal_id=goals[-1], objective=request, acceptance_criteria=criteria,
                validation={"verification_required":True, "project_source_bound":True,
                            "project_id":project_id, "company_session_id":self.sid,
                            "execution_mode":"IMPLEMENTATION", "required_capability":"test.run",
                            "verification_profile_available":bool(selected),
                            **({"agent_plan":agent_plan} if agent_plan else {}),
                            **({"verification_profile": selected} if selected else {})}, execution_policy=policy,
                policy_bound_by=session.principal.canonical_actor, policy_provenance="authenticated verification draft")
            item = contract.bind(conn,self.root,task_id,project_id=project_id,company_session_id=self.sid,
                                 expected_commit=body["target_commit"],parent_task_id=parent_id)
            tasks.refresh_ready(conn, goals[-1])
            return {"task_id":task_id, "contract":item, "canonical_state":"READY"}
        finally:
            conn.close()

    def approve(self, session, project_id, task_id, body, receipt_id):
        self._task(session, project_id, task_id, "harness.task.start")
        receipt = self.auth.command_receipt(receipt_id, session)
        from .command_plane import request_digest
        if (not receipt or receipt["status"] != "PENDING" or
                receipt["target_id"] != task_id or receipt["target_type"] != "verification_task" or receipt["command_name"] != "verification.approve" or
                receipt["request_hash"] != request_digest("verification.approve", body)):
            raise AuthorizationError("exact authenticated approval receipt required")
        cap, limit = contract.money(body["max_micros"]), contract.money(body["project_limit_micros"])
        conn = db.connect(self.root)
        company = company_db.connect(self.root)
        try:
            with contract.transaction(conn):
                item = contract.require_current(conn,task_id,self.root,approval=False)
                if not item or body["expected_revision"] != item["contract_hash"]:
                    raise contract.ContractError("approval target changed")
                binding = execution_authority.approval_requirement(conn,task_id)
                # Company owns approval truth. A crash before the Harness import
                # leaves no eligible policy proof and therefore cannot execute.
                approval_id = company_db.record_approval(company,project_id,binding["approval_subject"],
                    session.principal.canonical_actor,"approved",json.dumps({"contract_hash":item["contract_hash"],
                    "task_id":task_id,"web_receipt_id":receipt_id,"max_micros":cap,"project_limit_micros":limit}))
                approval_ref = f"approval:{approval_id}"
                contract.consent(conn,task_id,approval_ref=approval_ref,max_micros=cap,project_limit_micros=limit)
                execution_authority.record_approval_proof(conn,task_id,project_id=project_id,
                    approval_subject=binding["approval_subject"],approval_ref=approval_ref,
                    approved_at=company_db.now(),commit=False)
            return {"task_id":task_id,"approval_ref":approval_ref,"contract_hash":item["contract_hash"],
                    "status":"APPROVED", "execution_started":False}
        finally:
            conn.close();company.close()

    def request(self, session, project_id, task_id, body):
        self._task(session, project_id, task_id, "harness.task.start")
        available = execution.availability(self.root, project_id)
        if not available["available"]:
            raise contract.ContractError(available["reason"])
        conn = db.connect(self.root)
        try:
            item = execution.require_profile(conn, self.root, task_id)
            if body["expected_revision"] != item["contract_hash"]:
                raise contract.ContractError("execution target changed")
            if tasks.resolve_task(conn, task_id)["status"] != "READY":
                raise contract.ContractError("save and approve a new version to revalidate finished work")
            contract.request_execution(conn, self.root, task_id)
            return {"task_id": task_id, "status": "QUEUED", "provider_calls": 0,
                    "detail": "Queued for the existing Dispatcher. Test PASS does not imply VERIFIED."}
        finally:
            conn.close()

    def cancel(self, session, project_id, task_id, body):
        self._task(session, project_id, task_id, "harness.task.start")
        conn = db.connect(self.root)
        try:
            item = contract.contract(conn, task_id)
            if not item or body["expected_revision"] != item["contract_hash"]:
                raise contract.ContractError("cancellation target changed")
            return execution.cancel(conn, self.root, task_id)
        finally:
            conn.close()


class CustomerRunnerChannel(execution.LocalContextDelivery):
    """Outbound device transport beneath the existing local Claim owner.

    A device assertion is never an attested control-plane sandbox result.
    The canonical worker still owns the Claim/Unit and all result persistence.
    """
    runner_kind='CUSTOMER_DEVICE_DETERMINISTIC_UNATTESTED'

    def __init__(self, local, runner_id, request_id):
        self.__dict__.update(local.__dict__)
        self.runner_id=runner_id;self.request_id=request_id
        self.packet=None;self.report=None;self.started=False;self.finished=False
        self.lock=threading.RLock();self.last_poll=time.monotonic()
        self.validate=None;self.cancelled=None;self.outcome='QUEUED';self.evidence_id=None

    def run_sandbox(self, source, *, cancelled, context_file, context_hash, validate_context):
        self.validate=validate_context;self.cancelled=cancelled
        with self.lock:
            self.packet=json.loads(context_file.read_text());self.last_poll=time.monotonic()
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            try:validate_context()
            except (contract.ContractError,execution_authority.OutcomeRejected,ValueError):
                # A published remote assignment may already be executing.
                # Revocation/staleness does not prove device-side teardown.
                return {'status':'UNKNOWN','output':'Runner authorization/input changed; remote teardown unproven',
                        'context_receipt':None,'unit':None}
            with self.lock:
                if self.report is not None:return self.report
                if time.monotonic()-self.last_poll>15:break
            time.sleep(.1)
        # Without a terminal device report, teardown cannot be proved. Keep
        # exposure UNKNOWN instead of manufacturing cancellation/refund.
        return {'status':'UNKNOWN','output':'Runner disconnected or report deadline expired',
                'context_receipt':None,'unit':None}

    def public(self):
        return {'task_id':self.manifest['task_id'],'context_id':self.manifest['context_id'],
            'request_id':self.request_id,'runner_id':self.runner_id,'outcome':self.outcome,
            'started':self.started,'finished':self.finished,'evidence_id':self.evidence_id,
            'reported_status':self.report['status'] if self.report else None,
            'execution_trust':'UNATTESTED_CUSTOMER_RUNNER','agent_delivery':'NOT_RUN',
            'final_verification':'BLOCKED','improvement':'NOT_MEASURED'}

    def validate_transport(self):
        # HTTP handlers must not borrow the owning worker thread's SQLite
        # connection. Reopen canonical state and apply the SAME exact checks.
        conn=db.connect(self.root)
        try:
            claim=execution_authority.claim(conn,self.packet['execution_id'])
            from harness import durable
            unit=durable.load_unit(self.packet['execution_unit_id'],root=self.root)
            self.revalidate(conn,self.root,claim,unit,self.packet)
            return execution.cancelled(conn,self.manifest['task_id'],self.manifest['contract_hash'])
        finally:conn.close()


class CustomerRunnerCoordinator:
    """Small adapter, no new Task store, scheduler or completion engine.

    Live delivery is deliberately ephemeral. Restart loses pending transport;
    existing durable Claim recovery, not replayed HTTP, owns recovery truth.
    """
    def __init__(self, adapter):
        self.adapter=adapter;self.jobs={};self.seen={};self.lock=threading.RLock();self.provider_observations={}

    def _user(self, session, pid, *, execution_required=False):
        self.adapter._project(session,pid,'harness.task.start')
        self.adapter._project(session,pid,'knowledge.manage')
        if execution_required:
            execution_authority.require_source_reuse_integrity(self.adapter.root)
            execution.profile(self.adapter.root,pid)

    def view(self, session, pid):
        self._user(session,pid)
        records=self.adapter.auth.runner_registrations(session,pid)
        for row in records:
            key=row['runner_id'];stamp=self.seen.get(key)
            row['connected']=bool(row['status']=='REGISTERED' and stamp and time.monotonic()-stamp<15)
            row['connection_state']='CONNECTED' if row['connected'] else row['status'] if row['status']!='REGISTERED' else 'DISCONNECTED'
            with self.lock:observations=self.provider_observations.get((key,row.get('session_id')),([],0))[0]
            row['provider_observations']=[]
            if row['status']=='REGISTERED':
                from datetime import datetime, timezone
                for value in observations:
                    age=(datetime.now(timezone.utc)-datetime.fromisoformat(value['observed_at'])).total_seconds()
                    row['provider_observations'].append({**value,'trust':'RUNNER_REPORTED_UNVERIFIED',
                        'validity':'CURRENT' if row['connected'] and -30<=age<=300 else 'STALE',
                        'launch_allowed':False,'actual_provider_execution':'NOT_RECORDED'})
            row.pop('authorizing_session_id',None);row.pop('session_id',None)
        try:self._user(session,pid,execution_required=True);enabled=True;reason=None
        except (execution_authority.OutcomeRejected,contract.ContractError) as exc:
            enabled=False;reason='Protected adoption and sanctioned Project profile are required.'
        if 'local_runner.execute' not in session.principal.allowed_scopes:
            enabled=False;reason='Runner delegation is not enabled in the pre-provisioned principal policy.'
        owner=session.principal.company_id+'/'+session.principal.principal_id
        with self.lock:
            jobs=[j.public() for j in self.jobs.values() if j.manifest['project_id']==pid and j.owner==owner]
        # This server is not the customer's device. Keep its OS observations
        # separate from untrusted opt-in Runner reports, and operator-only.
        server_readiness=None
        if session.principal.principal_id=='human_founder':
            from deploy.authority.preflight import public_provider_readiness
            server_readiness=public_provider_readiness()
        return {'runners':records,'jobs':jobs,'pairing_available':enabled,'blocker':reason,
            'server_provider_readiness':server_readiness,
            'expected_revision':contract.digest({'project_id':pid,'registrations':records}),
            'supported_os':'Linux with Python 3.12, Bubblewrap and delegated systemd cgroups',
            'provider_live':'BLOCKED','provider_connections':customer_connection_options('codex')+customer_connection_options('claude'),
            'installation':'Source CLI: python -m harness.customer_runner --help. No installer binary is published.',
            'result_policy':'Authenticated device reports are untrusted; existing Test/Review/Gate admission is unchanged.'}

    def pair(self, session, pid, body):
        self._user(session,pid,execution_required=True)
        if body['consent'] is not True:raise ValueError('Explicit device/Project pairing consent required')
        return self.adapter.auth.runner_pairing(session,pid,body['runner_request'])

    def disconnect(self, session, pid, runner_id):
        self._user(session,pid)
        row=next((r for r in self.adapter.auth.runner_registrations(session,pid) if r['runner_id']==runner_id),None)
        if not row:raise AuthorizationError('Runner unavailable')
        if row['session_id']:self.adapter.auth.revoke_session(row['session_id'])
        self.adapter.auth.revoke_grant(row['grant_id'])
        self.seen.pop(runner_id,None)
        with self.lock:
            self.provider_observations={k:v for k,v in self.provider_observations.items() if k[0]!=runner_id}
        # Native client loses its lease and kills the exact sandbox cgroup.
        # Do not disconnect the server's provenance callback prematurely: keep
        # the Claim alive to record missing teardown as UNKNOWN if necessary.
        return {'runner_id':runner_id,'status':'REVOKED'}

    def request(self, session, pid, tid, body):
        self._user(session,pid,execution_required=True)
        if body['consent'] is not True:raise ValueError('Explicit local execution consent required')
        connected={r['runner_id'] for r in self.view(session,pid)['runners'] if r['connected']}
        rows=self.adapter.auth.runner_registrations(session,pid)
        row=next((r for r in rows if r['runner_id']==body['runner_id'] and r['runner_id'] in connected),None)
        if not row:raise contract.ContractError('Runner is disconnected or requires pairing')
        local=self.adapter.local_context_delivery(session,pid,tid,context_id=body['context_id'],consent=True)
        channel=CustomerRunnerChannel(local,body['runner_id'],'rr_'+uuid.uuid4().hex)
        channel.runner_identity={'runner_id':row['runner_id'],'grant_id':row['grant_id'],
            'session_id':row['session_id'],'device_hash':row['device_hash'],'owner':row['owner']}
        channel.owner=session.principal.company_id+'/'+session.principal.principal_id
        with self.lock:
            if any(j.manifest['task_id']==tid for j in self.jobs.values()):
                raise contract.ContractError('Task already delegated; inspect its result, do not retry execution')
            if len(self.jobs)>=100 or any(j.runner_id==channel.runner_id and not j.finished for j in self.jobs.values()):
                raise contract.ContractError('Runner already executing or transport history limit reached')
            conn=db.connect(self.adapter.root)
            try:
                item=execution.require_profile(conn,self.adapter.root,tid)
                if body['expected_revision']!=item['contract_hash'] or tasks.resolve_task(conn,tid)['status']!='READY':
                    raise contract.ContractError('Exact approved READY Task required')
                with contract.transaction(conn):
                    conn.execute("INSERT INTO events(task_id,source,tool,detail,created_at) VALUES(?,'verification','execution.delegate',?,?)",
                        (tid,json.dumps({'request_id':channel.request_id,'runner_id':channel.runner_id,'contract_hash':item['contract_hash']}),db.now()))
                contract.request_execution(conn,self.adapter.root,tid)
                self.jobs[channel.request_id]=channel
            finally:conn.close()
        def work():
            from harness.dispatcher import ReadyTaskDispatcher
            try:
                outcome=ReadyTaskDispatcher(self.adapter.root,local_context_delivery=channel,
                    status_path=self.adapter.root/'_workspace/runner-dispatch'/channel.request_id).dispatch_once(task_id=tid)
                channel.outcome=outcome.outcome
                with connect_read_only(self.adapter.root/'_workspace/harness.db','harness') as conn:
                    ref=conn.execute("SELECT detail FROM events WHERE task_id=? AND tool='execution.result' ORDER BY id DESC LIMIT 1",(tid,)).fetchone()
                    if ref:channel.evidence_id=json.loads(ref[0])['evidence_id']
            except Exception:channel.outcome='WORKER_ERROR'
            finally:channel.finished=True
        channel.worker=threading.Thread(target=work,daemon=True);channel.worker.start()
        return {'ok':True,**channel.public()}

    def transport(self, session, binding, action, body):
        if session.company_session_id!=self.adapter.sid:raise AuthorizationError('Wrong Company Session')
        rid=binding['runner_id'];self.seen[rid]=time.monotonic()
        with self.lock:
            jobs=[j for j in self.jobs.values() if j.runner_id==rid and j.owner==session.principal.company_id+'/'+session.principal.principal_id and j.manifest['project_id']==binding['project_id']]
        if action=='poll':
            if body:
                if set(body)!={'provider_observations'}:raise ValueError('Poll takes no caller paths/commands')
                from supervisor.adapters.base import validate_provider_observations
                values=validate_provider_observations(body['provider_observations'])
                with self.lock:
                    self.provider_observations={k:v for k,v in self.provider_observations.items() if time.monotonic()-v[1]<300}
                    if len(self.provider_observations)>=1000:raise ValueError('Status cache full; no execution authority granted')
                    self.provider_observations[(rid,session.session_id)]=(values,time.monotonic())
            else:
                with self.lock:self.provider_observations.pop((rid,session.session_id),None)
            job=next((j for j in jobs if j.packet is not None and not j.finished),None)
            if not job:return {'status':'IDLE','runner_id':rid}
            job.check()
            with job.lock:job.last_poll=time.monotonic();return {'status':'ASSIGNED','package':job.packet}
        if set(body) not in ({'execution_id','package_sha256'},{'execution_id','package_sha256','report'}):
            raise ValueError('Exact execution request required')
        job=next((j for j in jobs if j.packet and j.packet['execution_id']==body['execution_id']),None)
        if not job or body['package_sha256']!=job.packet['package_sha256']:
            raise AuthorizationError('Wrong Runner/Project/execution package')
        if session.session_id!=job.runner_identity['session_id']:
            raise AuthorizationError('Wrong Runner session')
        with job.lock:
            job.last_poll=time.monotonic()
            if action=='result' and job.report is not None:
                if contract.digest(job.report)!=contract.digest(self._report(job.packet,body['report'])):
                    raise contract.ContractError('Conflicting repeated result')
                return {'status':'RECORDED','idempotent':True}
            if job.finished:raise contract.ContractError('Execution lease is terminal')
            if action in {'start','lease'}:
                if job.validate_transport():return {'status':'CANCEL'}
                if action=='start':
                    if job.started:raise contract.ContractError('Execution already started; never start it twice')
                    job.started=True
                return {'status':'START_ALLOWED' if action=='start' else 'CURRENT'}
            if action=='result':
                if not job.started:raise contract.ContractError('Execution was never acknowledged')
                report=self._report(job.packet,body['report'])
                if report['status']=='PASS' and job.validate_transport():
                    raise contract.ContractError('Cancellation already requested; late PASS is not accepted')
                job.report=report
                return {'status':'RECORDED','idempotent':False}
        raise ValueError('Unsupported Runner action')

    @staticmethod
    def _report(packet, value):
        fields={'status','exit_code','duration_seconds','output','customer_test_counts','context_receipt','unit','source_fingerprint','commit','profile_hash'}
        if not isinstance(value,dict) or set(value)!=fields:raise ValueError('Bounded native report required')
        if (value['status'] not in {'PASS','FAIL','CANCELLED','TIMEOUT','UNKNOWN','ERROR','BLOCKED','MEMORY_LIMIT','OUTPUT_LIMIT'}
                or not isinstance(value['output'],str) or len(value['output'].encode())>8192
                or value['source_fingerprint']!=packet['project_source_fingerprint']
                or value['commit']!=packet['target_commit'] or value['profile_hash']!=packet['permissions']['profile']['sha256']):
            raise contract.ContractError('Runner result identity mismatch')
        if value['status']=='PASS':
            counts=value['customer_test_counts'];receipt=value['context_receipt']
            if (not isinstance(counts,dict) or set(counts)!={'tests','skipped','errors','failures'}
                    or any(type(v) is not int or v<0 for v in counts.values()) or counts['tests']<=counts['skipped']
                    or counts['errors'] or counts['failures'] or not isinstance(receipt,dict)
                    or receipt!={'context_received':packet['package_sha256'],'context_id':packet['context_id']}):
                raise contract.ContractError('Runner PASS lacks exact test/receipt assertions')
        return {k:value[k] for k in fields-{'source_fingerprint','commit','profile_hash'}}
