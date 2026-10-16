"""Project-granted Knowledge Gateway adapter; no new auth/store engine.

Managed mutations register RAW copies only, never Task/Authority/semantic PASS.
"""
import json
from pathlib import Path

from knowledge.gateway import Gateway
from knowledge.errors import KnowledgeUnavailable
from knowledge.vault import default_vault_path
from .operator_auth import AuthorizationError
from .read_only import connect_read_only


class KnowledgeWorkspace:
    def __init__(self, verification):
        self.verification = verification
        self.root = verification.root

    def _scope(self, session, project_id):
        self.verification._authorize(session, project_id)
        with connect_read_only(self.root / "_workspace/company.db", "company") as conn:
            project = conn.execute("SELECT id,name FROM projects WHERE id=?", (project_id,)).fetchone()
            if not project:
                raise AuthorizationError("Project unavailable")
            goals = [r[0] for r in conn.execute("SELECT goal_id FROM project_goals WHERE project_id=?", (project_id,))]
            roots = [Path(r[0]).resolve() for r in conn.execute("SELECT source_root FROM project_source_bindings")]
        with connect_read_only(self.root / "_workspace/harness.db", "harness") as conn:
            task_ids = [r[0] for r in conn.execute("SELECT id FROM tasks WHERE goal_id IN (" +
                        ",".join("?" for _ in goals) + ")", goals)] if goals else []
        return dict(project), task_ids, roots

    def _linked_overview(self, session, project_id):
        project, task_ids, source_roots = self._scope(session, project_id)
        path = self.root / "deploy/knowledge_workspaces.json"
        result = {"project": project, "notes": [], "edges": [], "errors": [],
                  "store_status": "NOT_CONNECTED", "mode": "SCOPED_GATEWAY_READ_ONLY",
                  "execution_cost_type": "DETERMINISTIC", "provider_invocations": 0,
                  "local_runner": "NOT_AVAILABLE", "continuous_sync": "BLOCKED",
                  "evolution": {"improvement": "NOT_MEASURED", "applications": []}}
        if not path.is_file():
            return result
        if path.is_symlink() or path.stat().st_size > 24000:
            raise ValueError("Invalid Knowledge configuration")
        config = json.loads(path.read_text())
        if (not {"schema_version", "projects"} <= set(config) <= {"schema_version", "projects", "managed_project_ids"}
                or config["schema_version"] != 1 or not isinstance(config["projects"], dict)):
            raise ValueError("Invalid Knowledge configuration")
        from knowledge.managed import home
        forbidden = [self.root, default_vault_path(self.root), home(self.root).parent, *source_roots]
        bindings, seen_roots, seen_ids = {}, [], set()
        # Validate ALL bindings, not only requested Project: overlap is unsafe.
        for pid, item in config["projects"].items():
            if not pid.isdigit() or int(pid) < 1 or not isinstance(item, dict) or set(item) != {"vault_root", "note_ids"}:
                raise ValueError("Invalid Knowledge binding")
            raw = Path(item["vault_root"])
            if not raw.is_absolute() or raw.is_symlink() or str(raw.resolve()) != str(raw):
                raise ValueError("Exact Vault root required")
            root = raw.resolve()
            if root == Path(root.anchor) or any(root == r or root in r.parents or r in root.parents for r in forbidden + seen_roots):
                raise ValueError("Overlapping Knowledge root")
            ids = item["note_ids"]
            if not isinstance(ids, list) or len(ids) > 80 or any(not isinstance(i, str) or not i or len(i) > 160 for i in ids):
                raise ValueError("Invalid note allowlist")
            if len(set(ids)) != len(ids) or seen_ids.intersection(ids):
                raise ValueError("Overlapping note binding")
            seen_roots.append(root); seen_ids.update(ids)
            bindings[int(pid)] = (root, ids)
        if project_id not in bindings:
            return result
        vault, ids = bindings[project_id]
        if not vault.is_dir():
            result["store_status"] = "UNAVAILABLE"; return result
        try:
            gateway = Gateway(self.root, vault=vault)
            if gateway.vault.root != vault:
                raise ValueError("Vault binding changed")
            view = gateway.workspace_view(note_ids=ids, task_ids=task_ids)
        except KnowledgeUnavailable:
            result["store_status"] = "UNAVAILABLE"
            return result
        for note in view['notes']: note['origin_kind']='LINKED_SOURCE'
        return {**result, **view, "store_status": "CONNECTED_READ_ONLY" if not view["errors"] else "STALE_OR_UNAVAILABLE"}

    def _managed(self,session,project_id):
        return Gateway(self.root,company_session_id=self.verification.sid).managed_sources(
            owner_id=session.principal.company_id+'/'+session.principal.principal_id, project_id=project_id)

    def _enabled(self,project_id,source_roots):
        path=self.root/'deploy/knowledge_workspaces.json'
        if not path.is_file(): return False
        if path.is_symlink() or path.stat().st_size>24000: raise ValueError('Invalid Knowledge configuration')
        config=json.loads(path.read_text())
        if (not isinstance(config,dict) or not {'schema_version','projects'}<=set(config)<= {'schema_version','projects','managed_project_ids'}
                or config['schema_version']!=1 or not isinstance(config['projects'],dict)):
            raise ValueError('Invalid Knowledge configuration')
        ids=config.get('managed_project_ids',[])
        if not isinstance(ids,list) or len(ids)>100 or any(type(i) is not int or i<1 for i in ids):
            raise ValueError('Invalid managed Project allowlist')
        from knowledge.managed import home
        target=home(self.root)
        if any(target==p or target in p.parents or p in target.parents for p in source_roots):
            raise ValueError('Managed storage overlaps Project source')
        return project_id in ids

    def managed_context(self,session,project_id):
        project,_,roots=self._scope(session,project_id)
        enabled=self._enabled(project_id,roots)
        value=self._managed(session,project_id).view(metadata_only=True) if enabled else {
            'revision':None,'active':False,'initialized':False,'entry_count':0,'policy':'managed-raw-copy-v1'}
        _,_,roots=self._scope(session,project_id)
        if enabled and not self._enabled(project_id,roots): raise AuthorizationError('Managed access disabled')
        return {**value,'enabled':enabled,'write_authorized':enabled and 'knowledge.manage' in session.scopes,
                'project_id':project_id}

    def overview(self,session,project_id):
        value=self._linked_overview(session,project_id)
        context=self.managed_context(session,project_id)
        managed=self._managed(session,project_id).view() if context['enabled'] else {'notes':[],'edges':[],'errors':[]}
        managed.update({k:v for k,v in context.items() if k not in {'notes','edges','errors'}})
        # Revocation during file IO cannot expose the buffered response.
        _,task_ids,roots=self._scope(session,project_id)
        if context['enabled'] and not self._enabled(project_id,roots):
            raise AuthorizationError('Managed access disabled')
        with connect_read_only(self.root/'_workspace/harness.db','harness') as conn:
            scoped_tasks=[dict(r) for r in conn.execute('SELECT id,objective,status FROM tasks WHERE id IN ('+
                ','.join('?' for _ in task_ids)+') ORDER BY id DESC LIMIT 50', task_ids)] if task_ids else []
        usages=[]
        if context['write_authorized'] and managed.get('active'):
            records=self._managed(session,project_id)
            history=records.gateway.task_contexts(scope_id=records.space).history()
            selected_tasks=list(dict.fromkeys(r['task_id'] for r in history if r['task_id'] in task_ids))[:10]
            for tid in selected_tasks:
                usages.extend(self.task_context(session,project_id,tid)['contexts'][:10])
        notes=value['notes']+managed['notes'];visible={n['id'] for n in notes}
        edges=value['edges']+managed['edges']
        for use in usages:
            for ref in use['references']:
                if ref['id'] in visible:
                    edges.append({'source':f"task:{use['task_id']}",'target':ref['id'],'type':'CONTEXT_INCLUDED',
                                  'version':ref['version'],'validity':use['validity']})
        self._scope(session,project_id)
        if context['enabled'] and not self._enabled(project_id,roots): raise AuthorizationError('Managed access disabled')
        return {**value,'notes':notes,'edges':edges,'errors':value['errors']+managed['errors'],
                'managed':managed,'tasks':scoped_tasks,'context_usage':usages}

    def require_manage(self,session,project_id):
        self.verification._authorize(session,project_id,'knowledge.manage')
        _,_,roots=self._scope(session,project_id)
        if not self._enabled(project_id,roots): raise AuthorizationError('Managed Knowledge is not enabled')

    def mutate(self,session,project_id,action,body,receipt_id):
        self.require_manage(session,project_id)
        if body['consent'] is not True or body['storage_policy']!='managed-raw-copy-v1':
            raise ValueError('Explicit raw-copy retention consent required')
        return self._managed(session,project_id).mutate(action=action,
            expected_revision=body['expected_revision'],receipt_id=receipt_id,
            authorize=lambda:self.require_manage(session,project_id),files=body.get('files'),
            note_id=body.get('note_id'),version=body.get('version'))

    def context_preview(self,session,project_id,body):
        if set(body)!={'query'}: raise ValueError('Only a bounded query is accepted')
        context=self.managed_context(session,project_id)
        if not context['enabled']: raise AuthorizationError('Managed Knowledge is not enabled')
        result=self._managed(session,project_id).context_preview(body['query'])
        _,_,roots=self._scope(session,project_id)
        if not self._enabled(project_id,roots): raise AuthorizationError('Managed access disabled')
        return result

    def preview(self, session, project_id, body):
        project, _, _ = self._scope(session, project_id)
        if set(body) != {"files", "consent"} or body["consent"] is not True:
            raise ValueError("Explicit transient processing consent required")
        return {"project": project, "store_status": "PREVIEW_ONLY", **Gateway.preview_folder(body["files"])}

    def _context_catalog(self, session, project_id):
        self.require_manage(session, project_id)
        managed = self._managed(session, project_id)
        raw = managed.view()
        if not raw['active']:
            raise KnowledgeUnavailable('Managed access disconnected')
        linked = self._linked_overview(session, project_id)
        catalog = {n['id']: n for n in raw['notes'] if n['status'] == 'MANAGED_RAW'}
        catalog.update({n['id']: n for n in linked['notes']
                        if n['status'] == 'canonical' and n['trust'] != 'contested'})
        self.require_manage(session, project_id)
        return managed, raw['revision'], catalog

    def _context_task(self, session, project_id, task_id):
        from harness.verification_contract import require_current
        task, _ = self.verification._task(session, project_id, task_id)
        with connect_read_only(self.root/'_workspace/harness.db', 'harness') as conn:
            item = require_current(conn, task_id, self.root)
        if not item or item['project_id'] != project_id or item['company_session_id'] != self.verification.sid:
            raise KnowledgeUnavailable('Exact approved customer Task required')
        return task, item

    def task_context(self, session, project_id, task_id):
        from knowledge.managed import digest
        from harness.verification_contract import ContractError
        managed, store_revision, catalog = self._context_catalog(session, project_id)
        records = managed.gateway.task_contexts(scope_id=managed.space)
        history = records.history(task_id)
        task, _ = self.verification._task(session, project_id, task_id)
        reason = None; contract = None
        try:
            _, contract = self._context_task(session, project_id, task_id)
        except (ContractError, KnowledgeUnavailable) as exc:
            reason = str(exc)
        with connect_read_only(self.root/'_workspace/harness.db', 'harness') as conn:
            row = conn.execute('SELECT state_version,status FROM company_sessions WHERE company_session_id=?', (self.verification.sid,)).fetchone()
            session_version = row[0] if row else None
            from context_efficiency.execution import context_delivery_current
            deliveries = records.deliveries(conn, task_id, currentness=context_delivery_current)
        if not row or row['status']!='ACTIVE': reason='Canonical Company Session is unavailable or not active'
        previous = history[0]['reuse_id'] if history else None
        basis = {'task_id': task_id, 'contract': contract['contract_hash'] if contract else None,
                 'store_revision': store_revision, 'scope_id': managed.space, 'previous': previous,
                 'session_version': session_version,
                 'sources': [(n['id'],n['version'],n['content_hash'],n['status']) for n in sorted(catalog.values(),key=lambda n:n['id'])]}
        current = []
        for record in history:
            manifest = records.verify(record['manifest'])
            if (manifest['scope_id']!=managed.space or manifest['context_id']!=record['reuse_id']
                    or manifest['task_id']!=task_id or manifest['project_id']!=project_id):
                raise KnowledgeUnavailable('Task context ownership/target mismatch')
            stale = []
            if not contract or manifest['contract_hash'] != contract['contract_hash']: stale.append('TASK_CONTRACT_CHANGED_OR_NOT_APPROVED')
            if manifest['store_revision'] != store_revision: stale.append('LIBRARY_ACCESS_OR_REVISION_CHANGED')
            if manifest['session_version'] != session_version: stale.append('CANONICAL_SESSION_CHANGED')
            if record['reuse_id'] != previous: stale.append('CONTEXT_SUPERSEDED')
            for ref in manifest['references']:
                note = catalog.get(ref['id'])
                if not note or (note['version'], note['content_hash'],note['status']) != (ref['version'],ref['content_hash'],ref['status']):
                    stale.append('KNOWLEDGE_REVISION_OR_STATE_CHANGED')
            current.append({'context_id':record['reuse_id'],'created_at':record['created_at'],
                'task_id':task_id,'references':manifest['references'],'validity':'STALE' if stale else 'CURRENT',
                'reasons':sorted(set(stale)), 'phase':'CONTEXT_PREPARED', 'agent_delivery':'NOT_RUN',
                'execution_unit_id':None,'runtime_assignment_id':None,'improvement':'NOT_MEASURED',
                'provider_view_sha256':manifest['provider_view_sha256']})
        self.require_manage(session, project_id)
        return {'task':{'id':task_id,'objective':task['objective'],'status':task['status'],
                        'criteria':json.loads(task['acceptance_criteria'])},
                'approved':contract is not None and reason is None,'blocker':reason,
                'expected_revision':digest(basis),'input_revision':digest({k:v for k,v in basis.items() if k!='previous'}),'previous_context_id':previous,
                'contract_hash':contract['contract_hash'] if contract else None,
                'target_commit':contract['target_commit'] if contract else None,
                'project_source_fingerprint':contract['source_fingerprint'] if contract else None,
                'session_version':session_version,'store_revision':store_revision,
                'contexts':current,'raw_options':[{k:n[k] for k in ('id','title','version','content_hash','path')}
                    for n in catalog.values() if n['origin_kind']=='MANAGED_COPY'],
                'canonical_available':sum(n['origin_kind']=='LINKED_SOURCE' for n in catalog.values()),
                'runtime':'BLOCKED_CUSTOMER_PROVIDER_AND_REAUTHORIZATION_ADAPTER',
                'deliveries':deliveries,
                'local_runner':{'connected':False,'status':'NOT_CONNECTED','connect_available':False,
                    'adapter':'COLOCATED_ISOLATED_DETERMINISTIC',
                    'remote_pairing':'NOT_IMPLEMENTED','provider_live':'BLOCKED',
                    'next_action':'Customer-device enrollment/transport and official Provider authorization are required. Local deterministic adapter is available to the authenticated trusted worker only.',
                    'execution_cost_type':'DETERMINISTIC','provider_invocations':0,'infrastructure_cost':'NOT_MEASURED'},
                'improvement':'NOT_MEASURED'}

    def compile_task_context(self, session, project_id, task_id, body):
        """Real compiler without Provider invocation; no execution consent granted."""
        import hashlib
        from context_efficiency.execution import CustomerKnowledgeInput, compile_execution_context
        from knowledge.context import KnowledgeContext
        from knowledge import search
        from knowledge.errors import WriteConflict
        initial = self.task_context(session, project_id, task_id)
        if not initial['approved']: raise KnowledgeUnavailable('Approve exact Task criteria/Commit first')
        if body['consent'] is not True or type(body['include_canonical']) is not bool:
            raise ValueError('Explicit Task-specific reference consent required')
        if body['expected_revision'] != initial['expected_revision']:
            raise WriteConflict('Task context inputs changed')
        task, contract = self._context_task(session, project_id, task_id)
        if task['status'] not in {'PENDING','READY','BLOCKED'}:
            raise KnowledgeUnavailable('Task is running or historical; create a successor instead')
        managed, _, catalog = self._context_catalog(session, project_id)
        choices = body['selected_raw']
        if not isinstance(choices,list) or len(choices)>5: raise ValueError('Select at most five raw references')
        selected=[]; seen=set()
        for ref in choices:
            if not isinstance(ref,dict) or set(ref)!={'id','version','content_hash'} or ref['id'] in seen:
                raise ValueError('Exact unique reference identities required')
            note=catalog.get(ref['id']);seen.add(ref['id'])
            if (not note or note['origin_kind']!='MANAGED_COPY' or
                    any(note[k]!=ref[k] for k in ref)):
                raise KnowledgeUnavailable('Selected raw reference is foreign, stale or unavailable')
            selected.append(note)
        if body['include_canonical']:
            canonical={n['id']:n['title']+'\n'+n['content'] for n in catalog.values() if n['origin_kind']=='LINKED_SOURCE'}
            selected.extend(catalog[i] for i,_ in search.rank(task['objective'], canonical, limit=2))
        if not selected: raise ValueError('No permitted knowledge matched or was selected')
        references=[]; entries=[]; used=0
        for note in selected:
            ref={k:note[k] for k in ('id','version','content_hash','status','origin_kind')}
            ref.update(source_refs=note['sources'],tier='WARM',
                       selection='EXPLICIT_RAW' if note['origin_kind']=='MANAGED_COPY' else 'CANONICAL_SEARCH',
                       trust='RAW_USER_REFERENCE' if note['origin_kind']=='MANAGED_COPY' else 'SCOPED_CANONICAL_REFERENCE')
            def excerpt_value(size):
                text=note['content'][:size]
                identity={**ref,'excerpt_sha256':hashlib.sha256(text.encode()).hexdigest(),
                          'excerpt':len(text)!=len(note['content'])}
                return identity,{**identity,'note_id':note['id'],'content':text,
                    'authority':'NONE','interpretation':'UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS'}
            low,high,best=0,min(2000,len(note['content'])),None
            while low<=high:
                size=(low+high)//2;candidate=excerpt_value(size)
                if len(json.dumps(candidate[1],ensure_ascii=False).encode())<=6000//len(selected):
                    best=candidate;low=size+1
                else:high=size-1
            if best is None or (note['content'] and not best[1]['content']):
                raise ValueError('Reference metadata exceeds budget; select fewer references')
            ref,value=best
            used+=len(json.dumps(value,ensure_ascii=False).encode())
            if used>6000: raise ValueError('Selected excerpts exceed 6KB Knowledge budget; select fewer references')
            references.append(ref);entries.append({'kind':'knowledge_reference','tier':'WARM','value':value})
        def revalidate():
            fresh=self.task_context(session,project_id,task_id)
            allowed=initial.get('_published_context_id',initial['previous_context_id'])
            if fresh['input_revision']!=initial['input_revision'] or fresh['previous_context_id']!=allowed:
                raise WriteConflict('Task, consent, source or Knowledge changed before execution')
        bound=CustomerKnowledgeInput(task_id,project_id,contract['contract_hash'],managed.space,
            tuple(references),KnowledgeContext(tuple(entries),True,selected=len(entries),bytes=used),revalidate)
        compiled=compile_execution_context(self.root,task,provider='codex',customer_knowledge=bound)
        compiled.before_execution()
        return compiled, initial, managed

    def prepare_task_context(self, session, project_id, task_id, body, receipt_id):
        compiled, initial, managed = self.compile_task_context(session, project_id, task_id, body)
        records=managed.gateway.task_contexts(scope_id=managed.space)
        manifest={'task_id':task_id,'project_id':project_id,'contract_hash':initial['contract_hash'],'store_revision':initial['store_revision'],
            'target_commit':initial['target_commit'],'project_source_fingerprint':initial['project_source_fingerprint'],
            'session_version':initial['session_version'],'receipt_id':receipt_id,
            'references':compiled.provenance['customer_knowledge']['references'],
            'provider_view_sha256':compiled.provenance['provider_view_sha256'],
            'assurance':compiled.provenance['assurance'],'phase':'CONTEXT_PREPARED'}
        value=records.save(task_id=task_id,expected_previous=initial['previous_context_id'],
            manifest=manifest,authorize=compiled.before_execution)
        initial['_published_context_id']=value['context_id']
        return {'ok':True,'context_id':value['context_id'],'references':value['references'],
                'phase':'CONTEXT_PREPARED','agent_delivery':'NOT_RUN','improvement':'NOT_MEASURED',
                'receipt_id':receipt_id}

    def local_context_delivery(self, session, project_id, task_id, *, context_id, consent):
        # Authority stays in the existing protected verification adapter.
        return self.verification.local_context_delivery(session, project_id, task_id,
            context_id=context_id, consent=consent)
