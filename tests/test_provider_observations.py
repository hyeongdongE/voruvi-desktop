"""Untrusted, opt-in device metadata reuses existing authenticated Runner path."""
import json
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch

from supervisor.adapters.base import provider_observation,prepare_customer_local,validate_provider_observations
from tests import test_customer_runner as runners


def observation(provider='claude'):
    return {'provider':provider,'version':'2.1.284' if provider=='claude' else '0.160.1',
        'binary_sha256':'a'*64,'authentication':'REAUTHENTICATION_REQUIRED','auth_method':'none',
        'observed_at':datetime.now(timezone.utc).isoformat(),'test_only':True}


class ObservationSchemaTests(unittest.TestCase):
    def test_allowlist_strips_local_paths_and_never_becomes_authority(self):
        result=prepare_customer_local('claude')
        result['binary']['resolved_path']='/private/home/SECRET'
        result['diagnostic']={'email':'SECRET','access_token':'SECRET','auth_method':'none','authentication':'REAUTHENTICATION_REQUIRED'}
        value=provider_observation(result,test_only=True)
        self.assertNotIn('SECRET',json.dumps(value));self.assertEqual(value['version'],None)
        self.assertEqual(value['authentication'],'REAUTHENTICATION_REQUIRED')

    def test_secrets_future_times_duplicates_and_arbitrary_claims_rejected(self):
        for value in ([{**observation(),'access_token':'secret'}], [observation(),observation()],
            [{**observation(),'version':'secret@example.test'}],
            [{**observation(),'observed_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}],
            [{**observation(),'authentication':'VERIFIED'}], [{**observation(),'auth_method':[]}],
            [{**observation(),'launch_allowed':True}]):
            with self.assertRaises(ValueError):validate_provider_observations(value)


class DeviceObservationTests(runners.local_tests.ManagedFixture,unittest.TestCase):
    setUp=runners.CustomerRunnerTests.setUp
    request=runners.CustomerRunnerTests.request;login=runners.CustomerRunnerTests.login
    context=runners.CustomerRunnerTests.context;body=runners.CustomerRunnerTests.body
    prepare=runners.CustomerRunnerTests.prepare;report=runners.CustomerRunnerTests.report
    cli=runners.CustomerRunnerTests.cli;stop_workers=runners.CustomerRunnerTests.stop_workers
    native=runners.CustomerRunnerTests.native;command=runners.CustomerRunnerTests.command
    pair_device=runners.CustomerRunnerTests.pair_device

    def view(self):
        code,value,_=self.request('GET',f'/api/verification/projects/{self.pid}/runners')
        self.assertEqual(code,200,value);return value

    def share(self,value=None):
        return self.native('poll',{'provider_observations':[value or observation()]})

    def test_same_project_device_report_is_untrusted_and_does_not_enable_provider(self):
        self.pair_device();self.assertEqual(self.share()[0],200)
        view=self.view();value=view['runners'][0]['provider_observations'][0]
        self.assertEqual(value['trust'],'RUNNER_REPORTED_UNVERIFIED');self.assertFalse(value['launch_allowed'])
        self.assertEqual(value['actual_provider_execution'],'NOT_RECORDED');self.assertEqual(value['validity'],'CURRENT')
        self.assertEqual(view['provider_live'],'BLOCKED')
        self.assertEqual(view['server_provider_readiness']['scope'],'THIS_CONTROL_PLANE_SERVER_NOT_CUSTOMER_DEVICE')
        self.assertFalse(view['server_provider_readiness']['launch_allowed'])
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)

    def test_native_auth_project_scope_and_secret_payload_rejection(self):
        self.pair_device()
        self.assertEqual(self.native('poll',{'provider_observations':[observation()]},token='invalid')[0],401)
        self.assertEqual(self.share({**observation(),'token':'SECRET'})[0],409)
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid+1}/runners')[0],403)
        self.assertEqual(self.view()['runners'][0]['provider_observations'],[])

    def test_no_share_and_disconnect_remove_cached_observations(self):
        self.pair_device();self.assertEqual(self.share()[0],200)
        self.native('poll',{});self.assertEqual(self.view()['runners'][0]['provider_observations'],[])
        self.assertEqual(self.share()[0],200)
        self.assertEqual(self.command('disconnect',runner_id=self.runner_id)[0],200)
        self.assertEqual(self.native('poll',{'provider_observations':[observation()]})[0],401)
        self.assertEqual(self.view()['runners'][0]['provider_observations'],[])

    def test_old_observation_is_stale_not_fresh_auth(self):
        self.pair_device();self.share({**observation(),'observed_at':(datetime.now(timezone.utc)-timedelta(minutes=6)).isoformat()})
        value=self.view()['runners'][0]['provider_observations'][0]
        self.assertEqual(value['validity'],'STALE');self.assertFalse(value['launch_allowed'])

    def test_another_customer_with_project_access_cannot_see_device_report(self):
        self.pair_device();self.share()
        issued=self.fixture.auth.issue(principal_id='customer_b',company_session_id=self.fixture.f.sid,
            scopes=['auth.read','knowledge.manage','harness.task.start'],project_ids=[self.pid],task_ids=[])
        credential,_=self.fixture.auth.store.exchange(issued['exchange_code'])
        self.cookie='aicp_operator='+credential
        view=self.view()
        self.assertEqual(view['runners'],[])
        self.assertIsNone(view['server_provider_readiness'])
