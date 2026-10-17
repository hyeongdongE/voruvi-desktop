"""Portable public metadata contract; no customer data or executable import."""
from __future__ import annotations
import hashlib
import json

RUNTIME_FIELDS={'provider_requirements','supported_platforms','availability','execution_modes','adapter',
    'input_schema','output_schema','external_data_transfer','cost','provenance'}

def runtime_problems(value):
    if not isinstance(value,dict) or set(value)!=RUNTIME_FIELDS:return ['runtime contract fields differ']
    problems=[]
    for key in ('provider_requirements','supported_platforms','execution_modes'):
        items=value[key]
        if not isinstance(items,list) or not items or len(items)>16 or any(not isinstance(x,str) or not x or len(x)>80 for x in items):problems.append(key+' invalid')
    if value['availability'] not in ('available','unavailable'):problems.append('availability invalid')
    if not isinstance(value['adapter'],str) or len(value['adapter'])>80:problems.append('adapter invalid')
    for key in ('input_schema','output_schema','provenance'):
        if not isinstance(value[key],dict):problems.append(key+' invalid')
    if type(value['external_data_transfer']) is not bool:problems.append('external_data_transfer invalid')
    c=value['cost']
    if (not isinstance(c,dict) or set(c)!={'currency','max_micros'} or c['currency']!='USD' or
        (c['max_micros'] is not None and (type(c['max_micros']) is not int or not 0<=c['max_micros']<=10**12))):problems.append('cost invalid')
    if len(json.dumps(value))>32768:problems.append('runtime too large')
    return problems

def manifest_hash(agent):
    return hashlib.sha256(json.dumps(agent.as_dict(),sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def public_manifest(agent, *, key_file=None, key_material=None):
    r=agent.runtime
    usable=agent.is_usable(key_file=key_file,key_material=key_material)
    return dict(schema_version=1,agent_id=agent.agent_id,version=agent.version,display_name=agent.name,
        description=agent.description,capabilities=list(agent.capabilities),required_permissions=list(agent.permissions),
        human_only=list(agent.human_only),risk=agent.risk,input_contract=agent.input_contract,output_contract=agent.output_contract,
        input_schema=r.get('input_schema'),output_schema=r.get('output_schema'),
        provider_requirements=r.get('provider_requirements',[]),supported_platforms=r.get('supported_platforms',[]),
        external_data_transfer=r.get('external_data_transfer'),cost=r.get('cost',{'currency':'USD','max_micros':None}),
        availability=r.get('availability','UNKNOWN'),provenance={'source_kind':'BUILTIN' if agent.source=='builtin' else 'LOCAL_REGISTERED','license':agent.license},
        visibility='LOCAL_ONLY_UNREVIEWED',marketplace_publishable=False,
        verification={'status':agent.verification.status if usable else ('NOT_TRUSTED' if agent.verification else 'NOT_RUN'),
            'declared_status':agent.verification.status if agent.verification else 'NOT_RUN',
            'version':agent.verification.version if agent.verification else None,
            'scope':r.get('execution_modes',[]),'trust':'TRUSTED_LOCAL_HMAC' if usable else 'NOT_PROVEN'},
        publisher_signature='NOT_IMPLEMENTED',manifest_sha256=manifest_hash(agent))


def read_catalog(home):
    """Bounded read-only local manifests; no seed sync, key creation or downloads."""
    import stat
    from pathlib import Path
    from .models import AgentManifest
    home=Path(home)
    for component in (home,*home.parents):
        if component.is_symlink() or (component.exists() and getattr(component.lstat(),'st_file_attributes',0)&0x400):
            raise ValueError('Linked registry path')
    paths=sorted(home.glob('*.json')) if home.is_dir() else []
    paths=[x for x in paths if x.name!='.seeded.json']
    if len(paths)>20:raise ValueError('Registry limit exceeded')
    agents=[];ids=set()
    for path in paths:
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not 0<info.st_size<=65536:raise ValueError('Invalid registry file')
        from .integrity import read_regular
        a=AgentManifest.from_dict(json.loads(read_regular(path,65536).decode('utf-8')))
        if path.name!=a.agent_id+'.json' or a.agent_id in ids:raise ValueError('Registry identity mismatch')
        ids.add(a.agent_id);agents.append(a)
    return agents
