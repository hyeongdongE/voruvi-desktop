"""Scoped local Registry projection/admission, not a new orchestration engine."""
from __future__ import annotations
from pathlib import Path
import sys
from registry.catalog import read_catalog, public_manifest
from registry.store import seed_dir
from supervisor.selection import resolve, digest
from harness import verification_execution as execution
from harness.verification_contract import ContractError

def location(root,project_id):
    home=Path(root)/'_workspace/agent-registry'/str(project_id)
    return (home if home.exists() else seed_dir()),home/'local.key'

def environment(root,project_id):
    ready=execution.availability(root,project_id)['available']
    return dict(platform=sys.platform,providers=['TEST'] if ready else [],
        permissions=['Read','Glob','Grep','Bash'] if ready else [],max_risk='medium',mode='TEST')

def catalog(root,project_id):
    home,key=location(root,project_id)
    try:
        agents=read_catalog(home)
        if key.exists() and (key.is_symlink() or key.stat().st_nlink!=1 or not 16<=key.stat().st_size<=128):raise ValueError()
    except (ValueError,TypeError,OSError):
        raise ContractError('Agent Registry unavailable or integrity invalid') from None
    return agents,key

def project_catalog(root,project_id):
    agents,key=catalog(root,project_id)
    return dict(schema_version=1,agents=[public_manifest(a,key_file=key) for a in agents],
        catalog_revision=digest([a.as_dict() for a in agents]),
        publisher_signature='NOT_IMPLEMENTED',execution_kind='TEST',live_available=False)

def make_plan(root,project_id,session_id,principal_id,instruction,replacements=None,*,operator_session_id):
    if not isinstance(instruction,str) or not instruction.strip() or len(instruction)>3000:raise ValueError('bounded request required')
    if replacements is not None and (not isinstance(replacements,dict) or len(replacements)>32 or
        any(not isinstance(k,str) or not isinstance(v,str) or len(k)>80 or len(v)>80 for k,v in replacements.items())):raise ValueError('replacement invalid')
    agents,key=catalog(root,project_id)
    value=resolve(instruction,agents,environment=environment(root,project_id),key_file=key,replacements=replacements)
    value.pop('plan_hash')
    value['scope']={'project_id':project_id,'company_session_id':session_id,'principal_id':principal_id,'operator_session_id':operator_session_id}
    value['catalog_revision']=digest([a.as_dict() for a in agents])
    value['plan_hash']=digest(value)
    return value

def require_plan(root,project_id,session_id,plan):
    """Called by existing require_current BEFORE consent/claim/TEST evidence."""
    try:
        unsigned=dict(plan);claimed=unsigned.pop('plan_hash')
        if digest(unsigned)!=claimed:raise ValueError()
        scope=plan['scope']
        if scope['project_id']!=project_id or scope['company_session_id']!=session_id:raise ValueError()
        current=make_plan(root,project_id,session_id,scope['principal_id'],plan['request'],plan['replacements'],operator_session_id=scope['operator_session_id'])
        if current!=plan:raise ValueError()
    except (KeyError,ValueError,TypeError):
        raise ContractError('Agent plan changed: save a new version and approve again') from None
    if plan['gaps'] or not plan['selected']:raise ContractError('Required Agent capabilities are unavailable')
    # Existing deterministic adapter is a TEST of source, not LLM execution.
    # Never let a mixed development/research plan silently take this shortcut.
    if 'test.run' not in plan['required_capabilities'] or set(plan['required_capabilities'])-{'repo.analyze','code.read','test.run'}:
        raise ContractError('Agent execution adapter NOT_AVAILABLE; TEST cannot execute this plan')
    agents,key=catalog(root,project_id)
    selected={a['agent_id'] for a in plan['selected']}
    if any(a.runtime.get('adapter')!='verification-profile' for a in agents if a.agent_id in selected):
        raise ContractError('Agent adapter NOT_AVAILABLE')
    return plan
