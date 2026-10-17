"""The disposable diagnostic stream must never contain credentials."""
import json
import unittest


class AuthDiagnosticTests(unittest.TestCase):
    def test_real_http_trace_has_request_binding_and_no_credentials(self):
        from development.auth_stability import AuthTrace
        from tests.test_auth_stability import AuthStabilityHTTPTests
        case=AuthStabilityHTTPTests();case.setUp();self.addCleanup(case.doCleanups)
        trace=AuthTrace()
        with trace.capture():
            cookie,csrf,_=case.login()
            self.assertEqual(case.request('GET','/api/auth/session',cookie=cookie)[0],200)
            self.assertEqual(case.request('GET','/api/auth/session')[0],401)
        text=json.dumps(trace.events)
        self.assertTrue(all(secret not in text for secret in [cookie,cookie.split('=',1)[1],csrf]))
        requests=[e for e in trace.events if e['event']=='HTTP_BEGIN']
        self.assertEqual(len({e['request_id'] for e in requests}),3)
        accepts=[e for e in trace.events if e['event']=='AUTH_ACCEPT']
        self.assertTrue(accepts[0]['session_exists'])
        self.assertFalse(accepts[0]['expired'])
        self.assertTrue(accepts[0]['credential_matches'])
        responses=[e for e in trace.events if e['event']=='HTTP_RESPONSE']
        self.assertEqual([e['status'] for e in responses],[200,200,401])

    def test_error_values_and_query_strings_are_not_recorded(self):
        from development.auth_stability import AuthTrace
        trace=AuthTrace()
        self.assertIsNone(trace.error_code('private credential value'))
        self.assertEqual(trace.error_code('AUTHENTICATION_REQUIRED'),'AUTHENTICATION_REQUIRED')
        self.assertEqual(trace.endpoint('/api/auth/session?credential=private'),'/api/auth/session')
