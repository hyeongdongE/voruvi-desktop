"""Deterministic Registry selection; no Provider calls or real credentials."""
import copy
import tempfile
import unittest
from pathlib import Path
from registry.models import AgentManifest, Verification, VERIFIED
from registry.integrity import sign
from registry.catalog import public_manifest
from supervisor.selection import resolve

class DynamicAgentsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.key=Path(self.temp.name)/'test-local.key'
        self.env=dict(platform='linux',providers=['TEST'],permissions=['Read','Glob','Grep','Bash','Edit','Write'],max_risk='medium',mode='TEST')
    def agent(self,aid,caps,**runtime):
        from supervisor.permission import NEEDS
        perms=sorted(set().union(*(NEEDS.get(c,{'Read'}) for c in caps)))
        a=AgentManifest(agent_id=aid,name=aid,description='합성 Registry 시험',version='1.0.0',capabilities=caps,permissions=perms,
            category='foundation',risk='low',selftest={'prompt':'deterministic fixture'},responsibility='TEST only',
            non_responsibility=['LIVE execution'],selection_rule=['fixture'],
            runtime=dict(provider_requirements=['TEST'],supported_platforms=['linux','win32'],availability='available',
                execution_modes=['TEST'],adapter='verification-profile',input_schema={'type':'object'},output_schema={'type':'object'},
                external_data_transfer=False,cost={'currency':'USD','max_micros':0},provenance={'kind':'LOCAL_TEST_FIXTURE'},**runtime))
        a.verification=Verification(VERIFIED,'TEST',version=a.version,checks={'synthetic':True})
        a.verification.signature=sign(a,key_file=self.key)
        return a
    def resolve(self,caps,agents,**kw):return resolve('Read repository',agents,environment=self.env,key_file=self.key,capabilities=caps,**kw)
    def test_business_request_reports_real_capability_gaps_without_fixed_development_roles(self):
        r=resolve('시장조사 결과로 발표 자료를 만들어줘',[],environment=self.env,key_file=self.key)
        self.assertEqual(set(r['required_capabilities']),{'research.market','presentation.create'})
        self.assertEqual(r['selected'],[]);self.assertEqual(len(r['gaps']),2)

    def test_pending_decision_protection_does_not_rewrite_historical_v22(self):
        from harness import policy, trust_root_adoption as adoption
        new=set(adoption.DYNAMIC_AGENT_DECISION_DEPENDENCIES)
        self.assertEqual(len(new),3);self.assertTrue(new <= set(policy.TRUSTED_HARNESS_PATHS))
        self.assertFalse(new & set(adoption.PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES))
        self.assertFalse(new & set(adoption.PHASE6_PROVIDER_INTEGRITY_TARGETS))

    def test_one_capability_one_agent(self):
        r=self.resolve(['repo.analyze'],[self.agent('reader',['repo.analyze','code.read'])])
        self.assertEqual([a['agent_id'] for a in r['selected']],['reader']);self.assertEqual(r['gaps'],[])
        self.assertEqual(r['selected'][0]['required_permissions'],['Glob','Grep','Read']);self.assertFalse(r['execution_authorized'])
    def test_multiple_capabilities_multiple_agents_and_dependencies(self):
        r=self.resolve(['repo.analyze','docs.write'],[self.agent('reader',['repo.analyze']),self.agent('writer',['docs.write'])])
        self.assertEqual(len(r['selected']),2);self.assertEqual(r['steps'][1]['depends_on'],[0])
    def test_minimum_agent_cover_before_narrow_tiebreak(self):
        r=self.resolve(['repo.analyze','docs.write'],[self.agent('r',['repo.analyze']),self.agent('w',['docs.write']),self.agent('both',['repo.analyze','docs.write'])])
        self.assertEqual([a['agent_id'] for a in r['selected']],['both'])
    def test_missing_capability_is_gap_not_invented_agent(self):
        r=self.resolve(['docs.write'],[self.agent('reader',['repo.analyze'])]);self.assertEqual(r['selected'],[]);self.assertEqual(r['gaps'][0]['capability'],'docs.write')
    def test_incompatible_platform(self):
        a=self.agent('r',['repo.analyze']);a.runtime['supported_platforms']=['darwin'];a.verification.signature=sign(a,key_file=self.key)
        self.assertIn('PLATFORM',str(self.resolve(['repo.analyze'],[a])['excluded']))
    def test_disconnected_provider(self):
        self.env['providers']=[];self.assertIn('PROVIDER',str(self.resolve(['repo.analyze'],[self.agent('r',['repo.analyze'])])['excluded']))
    def test_permissions_above_ceiling(self):
        self.env['permissions']=[];self.assertIn('PERMISSION',str(self.resolve(['repo.analyze'],[self.agent('r',['repo.analyze'])])['excluded']))
    def test_missing_tools_for_claimed_capability_is_not_selected(self):
        a=self.agent('r',['test.run']);a.permissions=['Read'];a.verification.signature=sign(a,key_file=self.key)
        result=self.resolve(['test.run'],[a]);self.assertEqual(result['selected'],[])
        self.assertIn('CAPABILITY_PERMISSION_MISSING',str(result['excluded']))

    def test_unverified_not_selected(self):
        a=self.agent('r',['repo.analyze']);a.verification=None;self.assertEqual(self.resolve(['repo.analyze'],[a])['selected'],[])
    def test_version_drift_invalidates_verification(self):
        a=self.agent('r',['repo.analyze']);a.version='2.0.0';self.assertEqual(self.resolve(['repo.analyze'],[a])['selected'],[])
    def test_every_execution_relevant_manifest_field_is_signed(self):
        original=self.agent('r',['repo.analyze'])
        for field,value in [('instructions','tampered'),('risk','high'),('input_contract',['Implementation']),('runtime',{**original.runtime,'external_data_transfer':True})]:
            with self.subTest(field=field):
                a=copy.deepcopy(original);setattr(a,field,value);self.assertEqual(self.resolve(['repo.analyze'],[a])['selected'],[])
    def test_pack_verification_tampering_is_rejected(self):
        a=self.agent('r',['security.auth']);a.verification.packs={'security.auth':'review_required'}
        self.assertEqual(self.resolve(['security.auth'],[a])['selected'],[])
    def test_missing_input_artifact_remains_blocked(self):
        a=self.agent('r',['test.run']);a.input_contract=['Implementation'];a.verification.signature=sign(a,key_file=self.key)
        r=self.resolve(['test.run'],[a]);self.assertIn('INPUT_CONTRACT_MISSING',str(r['gaps']))

    def test_unknown_cost_and_human_only_and_unavailable_block(self):
        for change in ('cost','human','availability'):
            a=self.agent('r',['repo.analyze'])
            if change=='cost':a.runtime['cost']['max_micros']=None
            if change=='human':a.human_only=['secret.read']
            if change=='availability':a.runtime['availability']='unavailable'
            a.verification.signature=sign(a,key_file=self.key)
            self.assertEqual(self.resolve(['repo.analyze'],[a])['selected'],[],change)
    def test_replacement_and_exact_version_are_bound_to_plan_hash(self):
        agents=[self.agent('a',['repo.analyze']),self.agent('b',['repo.analyze'])]
        first=self.resolve(['repo.analyze'],agents);second=self.resolve(['repo.analyze'],agents,replacements={'repo.analyze':'b'})
        self.assertNotEqual(first['plan_hash'],second['plan_hash']);self.assertEqual(second['selected'][0]['agent_id'],'b')
        self.assertEqual(self.resolve(['repo.analyze'],agents,replacements={'repo.analyze':'absent'})['selected'],[])
    def test_public_marketplace_projection_has_no_private_execution_material(self):
        a=self.agent('r',['repo.analyze']);a.instructions='private prompt';a.selftest={'prompt':'private fixture'}
        view=public_manifest(a);self.assertEqual(view['agent_id'],'r');self.assertEqual(view['publisher_signature'],'NOT_IMPLEMENTED')
        self.assertNotIn('private',str(view));self.assertNotIn('signature',view['verification']);self.assertIn('capabilities',view)
    def test_natural_request_uses_existing_planner_without_model(self):
        r=resolve('Read repository', [self.agent('r',['repo.analyze','code.read'])],environment=self.env,key_file=self.key)
        self.assertIn('repo.analyze',r['required_capabilities']);self.assertEqual(len(r['selected']),1)
    def test_twenty_agent_minimum_cover_is_bounded_and_keeps_all_unique_capabilities(self):
        from registry.models import CAPABILITIES
        from time import monotonic
        caps=list(CAPABILITIES[:20]);agents=[self.agent('a'+str(i),[cap]) for i,cap in enumerate(caps)]
        start=monotonic();result=self.resolve(caps,agents)
        # code.read is implicit in existing compose; all explicit unique seats remain.
        self.assertEqual(len(result['selected']),19);self.assertLess(monotonic()-start,2)

    def test_public_trust_projection_does_not_accept_a_claimed_verified_label(self):
        a=self.agent('r',['repo.analyze']);a.instructions='changed without verification'
        view=public_manifest(a,key_file=self.key)
        self.assertEqual(view['verification']['status'],'NOT_TRUSTED')
        self.assertEqual(view['verification']['trust'],'NOT_PROVEN')

    def test_read_verification_cannot_recreate_a_disappearing_key(self):
        from unittest.mock import patch
        from registry.integrity import is_trusted
        a=self.agent('r',['repo.analyze']);self.key.unlink()
        with patch('registry.integrity.load_key',side_effect=AssertionError('read cannot sign/create')):
            self.assertFalse(is_trusted(a,key_file=self.key))
        self.assertFalse(self.key.exists())

    def test_registry_file_swap_is_rejected_before_reading_other_manifest(self):
        from unittest.mock import patch
        from registry.catalog import read_catalog
        from registry.models import dumps
        home=Path(self.temp.name)/'catalog';home.mkdir();a=self.agent('r',['repo.analyze'])
        target=home/'r.json';target.write_text(dumps(a));original=__import__('os').open
        def swap(path,flags,*args,**kwargs):
            target.unlink();target.write_text(dumps(a)+' ')
            return original(path,flags,*args,**kwargs)
        with patch('registry.integrity.os.open',side_effect=swap):
            with self.assertRaises(ValueError):read_catalog(home)

    def test_registration_alone_never_accepts_claimed_verification(self):
        from registry.store import Store
        store=Store(Path(self.temp.name)/'agents',sync_seed=False)
        a=self.agent('r',['repo.analyze']);registered=store.register(a.as_dict())
        self.assertIsNone(registered.verification);self.assertEqual(len(store.all()),1)
