import unittest
import importlib.util


class VerificationTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('supervisor.local_verification'), 'Local Trusted verification is missing')
        from supervisor import local_verification
        return local_verification

    def contract(self):
        return dict(criteria=[dict(id='VC-1',taskId='t1',label='Existing regression',kind='command',required=True,
                                  argv=['node','--test','check.cjs'],protectedPaths=['check.cjs'])],
                    policy=dict(enabled=True,maxRework=1),budget=dict(codex=0,claude=0))

    def evidence(self,status='PASS',fp='fp'):
        return [dict(id='e1',criterionId='VC-1',sourceFingerprint=fp,status=status,result=dict(exitCode=0 if status=='PASS' else 1))]

    def test_contract_links_plan_and_hash_without_executing(self):
        v=self.module().contract(self.contract(),['t1'],3,1)
        self.assertEqual(v['planVersion'],3);self.assertEqual(v['version'],1)
        self.assertEqual(len(v['hash']),64);self.assertEqual(v['budget'],dict(codex=0,claude=0))

    def test_commands_require_explicit_argv_and_no_silent_defaults(self):
        for invalid in [[],[''], 'npm test']:
            c=self.contract();c['criteria'][0]['argv']=invalid
            with self.assertRaises(ValueError):self.module().contract(c,['t1'],1,1)

    def test_condition_ids_tasks_paths_and_rework_cap_are_validated(self):
        import copy
        for change in [lambda c:c['criteria'][0].update(taskId='unknown'),
                       lambda c:c['criteria'].append(copy.deepcopy(c['criteria'][0])),
                       lambda c:c['policy'].update(maxRework=3),lambda c:c['budget'].update(codex=-1),
                       lambda c:c['criteria'][0].update(path='../outside')]:
            c=self.contract();change(c)
            with self.assertRaises(ValueError):self.module().contract(c,['t1'],1,1)

    def test_file_json_contract_has_real_expected_value(self):
        c=self.contract();c['criteria'][0]=dict(id='json',taskId='t1',label='JSON',kind='file_json',required=True,path='out.json',expected='{"ok":true}')
        self.assertEqual(self.module().contract(c,['t1'],1,1)['criteria'][0]['kind'],'file_json')
        c['criteria'][0]['expected']='not json'
        with self.assertRaises(ValueError):self.module().contract(c,['t1'],1,1)

    def test_required_fresh_pass_only(self):
        c=self.module().contract(self.contract(),['t1'],1,1)
        r=self.module().assess(c['criteria'],self.evidence(),'fp')
        self.assertEqual(r['status'],'PASS');self.assertEqual(r['counts']['pass'],1)

    def test_missing_mandatory_evidence_is_not_pass(self):
        c=self.module().contract(self.contract(),['t1'],1,1)
        self.assertEqual(self.module().assess(c['criteria'],[],'fp')['status'],'INCONCLUSIVE')

    def test_old_fingerprint_is_stale(self):
        c=self.module().contract(self.contract(),['t1'],1,1)
        self.assertEqual(self.module().assess(c['criteria'],self.evidence(),'new')['status'],'STALE')

    def test_fail_creates_existing_finding_schema_with_task_and_evidence(self):
        c=self.module().contract(self.contract(),['t1'],1,1)
        r=self.module().assess(c['criteria'],self.evidence('FAIL'),'fp')
        self.assertEqual(r['status'],'FAIL');f=r['findings'][0]
        self.assertEqual(f['against'],'t1');self.assertEqual(f['requirement_id'],'VC-1');self.assertEqual(f['evidenceIds'],['e1'])

    def test_optional_failure_does_not_mask_required_pass(self):
        c=self.module().contract(self.contract(),['t1'],1,1)['criteria'];c.append(dict(id='optional',taskId='t1',label='extra',kind='manual',required=False))
        e=self.evidence()+[dict(id='e2',criterionId='optional',sourceFingerprint='fp',status='FAIL',result={})]
        r=self.module().assess(c,e,'fp');self.assertEqual(r['status'],'PASS');self.assertEqual(r['counts']['fail'],1)

    def test_unknown_method_and_environment_problem_never_pass(self):
        c=self.module().contract(self.contract(),['t1'],1,1)['criteria']
        self.assertEqual(self.module().assess(c,self.evidence('BLOCKED'),'fp')['status'],'BLOCKED')
        self.assertEqual(self.module().assess(c,self.evidence('INCONCLUSIVE'),'fp')['status'],'INCONCLUSIVE')

    def test_reviewer_needs_structured_current_evidence(self):
        m=self.module()
        self.assertEqual(m.review('Looks good!', ['e1'],['VC-1'],'fp')['status'],'INCONCLUSIVE')
        import json
        text=json.dumps(dict(status='PASS',sourceFingerprint='fp',evidenceIds=['e1'],reviewedCriteria=['VC-1'],reason='checked actual evidence'))
        self.assertEqual(m.review(text,['e1'],['VC-1'],'fp')['status'],'PASS')
        self.assertEqual(m.review(text,['other'],['VC-1'],'fp')['status'],'INCONCLUSIVE')

    def test_positive_review_cannot_override_failing_test(self):
        c=self.module().contract(self.contract(),['t1'],1,1)['criteria'];c.append(dict(id='review',taskId='t1',label='Review',kind='review',required=True))
        e=self.evidence('FAIL')+[dict(id='e2',criterionId='review',sourceFingerprint='fp',status='PASS',result={})]
        self.assertEqual(self.module().assess(c,e,'fp')['status'],'FAIL')


class ChangeScopeContractTests(unittest.TestCase):
    def criterion(self, **extra):
        return dict(criteria=[dict(id='scope',taskId='t',label='Allowed changes',kind='change_scope',required=True,**extra)])
    def test_scope_paths_are_explicit_normalized_and_hash_bound(self):
        from supervisor.local_verification import contract
        a=contract(self.criterion(allowedPaths=['src\\입력 file.cjs','tests/*.test.cjs']),['t'],1,1)
        self.assertEqual(a['criteria'][0]['allowedPaths'],['src/입력 file.cjs','tests/*.test.cjs'])
        b=contract(self.criterion(allowedPaths=['src/other.cjs']),['t'],1,1)
        self.assertNotEqual(a['hash'],b['hash'])
        self.assertEqual(contract(self.criterion(allowedPaths=[]),['t'],1,1)['criteria'][0]['allowedPaths'],[])
        self.assertNotIn('allowedPaths',contract(self.criterion(),['t'],1,1)['criteria'][0])
    def test_scope_rejects_external_traversal_git_and_unsupported_patterns(self):
        from supervisor.local_verification import contract
        for paths in [['C:/outside'],['../x'],['src/../x'],['/root'],['.git/config'],['a//b'],['src/**x'],['src/**/x'],['x?'],['a:stream'],['CON.txt'],['dir/NUL'],['src/file.'],['src/file '],['src/a\nfile'],[''],None,'src/a']:
            with self.subTest(paths=paths),self.assertRaises(ValueError):contract(self.criterion(allowedPaths=paths),['t'],1,1)
