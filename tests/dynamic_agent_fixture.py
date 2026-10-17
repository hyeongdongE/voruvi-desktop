"""Disposable TEST-only deployments of existing Agent definitions.

Verification proves local profile metadata binding, NOT LLM Agent competence.
No production key, customer data or remote verification is imported.
"""
import json
from pathlib import Path
from registry.models import AgentManifest, Verification, VERIFIED
from registry.integrity import sign
from registry.store import Store

def install(f):
    home=f.root/'_workspace/agent-registry'/str(f.pid)
    store=Store(home,sync_seed=False);key=home/'local.key'
    seeds=Path(__file__).resolve().parents[1]/'registry/seed'
    for aid in ('repo-analyst','test-engineer'):
        a=AgentManifest.from_dict(json.loads((seeds/(aid+'.json')).read_text()))
        a.version+='-test.1';a.permissions=['Read','Glob','Grep'] if aid=='repo-analyst' else ['Read','Glob','Grep','Bash']
        a.input_contract=[]
        a.runtime=dict(provider_requirements=['TEST'],supported_platforms=['linux'],availability='available',
            execution_modes=['TEST'],adapter='verification-profile',input_schema={'type':'object'},output_schema={'type':'object'},
            external_data_transfer=False,cost={'currency':'USD','max_micros':0},provenance={'kind':'LOCAL_TEST_FIXTURE'})
        a.verification=Verification(VERIFIED,'TEST',version=a.version,
            checks={'local_deterministic_profile_binding':True},
            evidence={'scope':'TEST metadata admission only; no Agent or LLM invocation'})
        a.verification.signature=sign(a,key_file=key);store.save(a)
    return store
