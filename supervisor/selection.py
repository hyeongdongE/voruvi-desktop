"""Deterministic admission + existing capability/team/permission contracts.

Selection is a proposal, never an ExecutionClaim, approval or Agent invocation.
"""
from __future__ import annotations
import hashlib
import json
from registry.models import CAPABILITIES, RISKS
from registry.catalog import public_manifest, runtime_problems
from .capability import judge
from .permission import decide, NEEDS
from .team import compose, excluded_by_rule

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def exclusion(agent,environment,key_file,capabilities,key_material):
    r=agent.runtime
    if not r or runtime_problems(r):return 'RUNTIME_METADATA_NOT_AVAILABLE'
    if not agent.is_usable(key_file=key_file,key_material=key_material):return 'VERIFICATION_NOT_TRUSTED'
    if environment['platform'] not in r['supported_platforms']:return 'PLATFORM_INCOMPATIBLE'
    if r['availability']!='available':return 'AGENT_UNAVAILABLE'
    if environment['mode'] not in r['execution_modes']:return 'MODE_UNSUPPORTED'
    if set(r['provider_requirements'])-set(environment['providers']):return 'PROVIDER_DISCONNECTED'
    if set(agent.permissions)-set(environment['permissions']) or agent.human_only:return 'PERMISSION_NOT_ALLOWED'
    if any(NEEDS.get(c,set())-set(agent.permissions) for c in capabilities if agent.covers(c)):return 'CAPABILITY_PERMISSION_MISSING'
    if agent.risk not in RISKS or RISKS.index(agent.risk)>RISKS.index(environment['max_risk']):return 'RISK_NOT_ALLOWED'
    if r['external_data_transfer']:return 'EXTERNAL_TRANSFER_NOT_AUTHORIZED'
    if r['cost']['max_micros'] is None:return 'COST_UNKNOWN'
    return ''

def resolve(instruction, agents, *, environment, key_file=None, capabilities=None, replacements=None):
    if len(agents)>20:raise ValueError('Registry limit exceeded')
    from registry.integrity import existing_key, key_path
    key_material=existing_key(key_file if key_file is not None else key_path()) or b''
    plan=judge(instruction,None,request_domain='desktop')  # No adapter => no LLM path.
    caps=list(dict.fromkeys(capabilities if capabilities is not None else plan.capabilities))
    if not caps or len(caps)>32 or set(caps)-set(CAPABILITIES):raise ValueError('Unknown capability')
    replacements=replacements or {}
    if not isinstance(replacements,dict) or set(replacements)-set(caps):raise ValueError('Invalid replacement')
    allowed=[];excluded=[]
    for a in agents:
        reason=exclusion(a,environment,key_file,caps,key_material)
        if reason:excluded.append({'agent_id':a.agent_id,'reason':reason})
        else:allowed.append(a)
    # Replacement constrains eligibility, never grants it. An invalid requested
    # agent leaves a gap; do not silently substitute an unapproved alternative.
    for cap,aid in replacements.items():
        allowed=[a for a in allowed if not a.covers(cap) or a.agent_id==aid]
    team=compose(caps,allowed,instruction,key_file=key_file,key_material=key_material,minimize_agents=True)
    selected=[];steps=[];permissions=set()
    for a in team.members():
        covered=[c for c in caps if a.covers(c) and a.is_usable(c,key_file=key_file,key_material=key_material) and not excluded_by_rule(a,instruction)]
        grant=decide(a,covered)
        dto=public_manifest(a,key_file=key_file,key_material=key_material);dto['covers']=covered
        dto['reason']=a.description+' 이번 요청에 필요한 능력과 연결·권한 조건을 충족해 최소 구성으로 선택했어요.'
        dto['required_permissions']=list(a.permissions);dto['execution_permissions']=list(grant.allowed)
        selected.append(dto);permissions.update(a.permissions)
    for seat in team.seats:
        steps.append(dict(order=len(steps),capability=seat.capability,agent_id=seat.agent_id,version=seat.agent.version,
            produces=seat.produces,inputs=seat.agent.input_contract,depends_on=list(range(len(steps)))))
    gaps=[dict(capability=c,reason=why) for c,why in team.gaps]
    produced=set()
    for seat in team.seats:
        for needed in seat.agent.input_contract:
            if needed not in produced:gaps.append(dict(capability=seat.capability,reason='INPUT_CONTRACT_MISSING: '+needed))
        if seat.produces:produced.add(seat.produces)
    value=dict(schema_version=1,planner='existing-deterministic-rules-v1',request=instruction,
        required_capabilities=caps,selected=selected,steps=steps,gaps=gaps,
        excluded=excluded,alternatives=[public_manifest(a,key_file=key_file,key_material=key_material) for a in allowed if a.agent_id not in {x['agent_id'] for x in selected}],
        replacements=replacements,required_permissions=sorted(permissions),environment=environment,
        execution_authorized=False,execution_kind=environment['mode'],notes=plan.notes,
        output_location='Existing TEST Evidence store; no generated AI deliverable' if environment['mode']=='TEST' else 'NOT_AVAILABLE')
    value['plan_hash']=digest(value)
    return value
