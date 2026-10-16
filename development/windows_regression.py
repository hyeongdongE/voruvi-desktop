"""Selected source-distribution regressions; never full T4 or Root996 proof.

The original Ubuntu399 reference used THREE independent Python processes.
Runtime groups use disposable tests under the existing ordinary-user manager;
this runner does not install, reconfigure or restart OS services.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
import uuid

ROOT=Path(__file__).resolve().parents[1]
GROUPS = {
    'core': (
        [
            'tests.test_migration_audit',
            'tests.test_knowledge_schema',
            'tests.test_verification_contract',
            'tests.test_registry_seed_sync',
            'tests.test_managed_knowledge',
            'tests.test_customer_task_context',
        ], 96),
    'gate': (
        [
            'tests.test_gate',
            'tests.test_redact',
            'tests.test_guard',
        ], 162),
    'user-runtime': (
        [
            'tests.test_verification_execution',
            'tests.test_verification_execution_web',
            'tests.test_local_context_delivery',
            'tests.test_web_read_model',
            'tests.test_web_operator_auth',
        ], 141),
    'expanded': (
        [
            'tests.test_context_planner',
            'tests.test_knowledge_autonomy',
            'tests.test_knowledge_concurrency',
            'tests.test_knowledge_context',
            'tests.test_knowledge_gateway',
            'tests.test_knowledge_growth',
            'tests.test_knowledge_harvest',
            'tests.test_knowledge_lifecycle',
            'tests.test_knowledge_mcp',
            'tests.test_knowledge_nonregression',
            'tests.test_knowledge_outcome',
            'tests.test_knowledge_overview_path',
            'tests.test_knowledge_schema',
            'tests.test_knowledge_workflow',
            'tests.test_knowledge_workspace',
            'tests.test_migration_audit',
            'tests.test_provider_connection_contracts',
            'tests.test_provider_observations',
            'tests.test_read_only_results',
            'tests.test_registry_seed_sync',
            'tests.test_verification_completion',
            'tests.test_verification_contract',
            'tests.test_web_live_monitor',
            'tests.test_web_office_projection',
            'tests.test_web_operator_auth',
            'tests.test_web_organization',
            'tests.test_web_read_model',
            'tests.test_web_task_detail',
        ], 712),
    'boundary': (
        [
            'tests.test_knowledge_dependency_boundary',
            'tests.test_pilot_synthetic',
            'tests.test_windows_regression_profiles',
            'tests.test_trust_root_adoption.CandidateContractTests.test_current_function_import_frontier_is_explicitly_classified',
        ], 14),
    'runtime-boundary': (
        [
            'tests.test_context_evidence_boundary',
        ], 1),
}
PROFILES={'baseline':('core','gate','user-runtime'),
          'expanded':('expanded',), 'boundary':('boundary','runtime-boundary')}


def run_group(name, modules, expected, output):
    command=[sys.executable,'-B','-m','unittest',*modules,'-q']
    try:
        child=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,timeout=900,
            env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        text=child.stdout+child.stderr; code=child.returncode
    except subprocess.TimeoutExpired as exc:
        text='Test subprocess exceeded900 seconds.\n'
        for stream in (exc.stdout,exc.stderr):
            if stream: text+=stream.decode('utf-8','replace') if isinstance(stream,bytes) else stream
        code=124
    log=output/(name+'.log')
    with log.open('x',encoding='utf-8') as stream: stream.write(text)
    found=re.search(r'Ran (\d+) tests? in ',text)
    count=int(found.group(1)) if found else None
    skipped_match=re.search(r'skipped=(\d+)',text)
    skipped=int(skipped_match.group(1)) if skipped_match else 0
    ok=bool(code==0 and count==expected and skipped==0 and re.search(r'\nOK\s*$',text))
    return {'group':name,'command':command,'expected':expected,'run':count,
            'skipped':skipped,'exit_code':code,'successful':ok,'log':str(log)}


def _ids(suite):
    for item in suite:
        if isinstance(item,unittest.TestSuite): yield from _ids(item)
        else: yield item.id()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=PROFILES,required=True)
    parser.add_argument('--list',action='store_true',help='collect exact IDs without executing tests')
    args=parser.parse_args(argv)
    names=PROFILES[args.profile]
    if args.list:
        selected=[]; unique=set()
        for name in names:
            modules,expected=GROUPS[name]
            ids=list(_ids(unittest.defaultTestLoader.loadTestsFromNames(modules)))
            unique.update(ids)
            selected.append({'group':name,'modules':modules,'expected':expected,'collected':len(ids),'test_ids':ids})
        print(json.dumps({'profile':args.profile,'groups':selected,'unique_test_ids':len(unique),'full_T4':'NOT_RUN'},indent=2))
        return 0
    os.umask(0o077)
    output=ROOT/'_workspace/windows-regression'/uuid.uuid4().hex
    output.mkdir(parents=True,mode=0o700)
    results=[]
    for name in names:
        modules,expected=GROUPS[name]
        result=run_group(name,modules,expected,output)
        results.append(result)
        print(json.dumps(result),flush=True)
    report={'profile':args.profile,'groups':results,'successful':all(r['successful'] for r in results),
            'provider_scope':'No LIVE invocation is authorized','scope':'DISPOSABLE_DEVELOPMENT_TESTS_NOT_CANONICAL_EVIDENCE','full_T4':'NOT_RUN'}
    with (output/'summary.json').open('x') as stream: json.dump(report,stream,indent=2)
    return 0 if report['successful'] else 1


if __name__=='__main__': raise SystemExit(main())
