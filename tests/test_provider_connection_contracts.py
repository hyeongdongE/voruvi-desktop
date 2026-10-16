"""Connection declarations are not credentials, cost quotes or Authority."""
import json
import unittest
from unittest.mock import patch

from supervisor.adapters.base import ExecutionCostType, customer_connection_options
from supervisor.adapters.codex import CodexAdapter
from supervisor.adapters.claude_code import ClaudeCodeAdapter


class ConnectionContractTests(unittest.TestCase):
    def test_three_execution_cost_types_do_not_conflate_funding(self):
        self.assertEqual({x.value for x in ExecutionCostType},
                         {'CUSTOMER_SUBSCRIPTION','CUSTOMER_API','DETERMINISTIC'})

    def test_customer_subscription_is_first_but_is_not_connected_or_zero_cost(self):
        for provider in ('codex','claude'):
            options=customer_connection_options(provider)
            self.assertEqual(options[0]['execution_cost_type'],'CUSTOMER_SUBSCRIPTION')
            self.assertEqual(options[0]['meter'],'PROVIDER_PLAN_ALLOWANCE')
            for item in options:
                self.assertFalse(item['connected']);self.assertFalse(item['connect_available'])
                self.assertIsNone(item['incremental_usd_max_micros'])
                self.assertEqual(item['payer'],'CUSTOMER')
                self.assertEqual(item['credential_owner'],'CUSTOMER')
                self.assertEqual(item['funding_scope'],'CUSTOMER_PROJECT')
                self.assertFalse(item['automatic_api_fallback'])

    def test_commercial_codex_requires_approval_not_the_oss_flow(self):
        item=customer_connection_options('codex')[0]
        self.assertEqual(item['official_support'],'COMMERCIAL_PARTNER_APPROVAL_REQUIRED')
        self.assertEqual(item['auth_method'],'REGISTERED_SIGN_IN_WITH_CHATGPT')
        self.assertEqual(item['connection_status'],'BLOCKED')

    def test_claude_native_hosting_is_distinct_from_third_party_oauth(self):
        item=customer_connection_options('claude')[0]
        self.assertEqual(item['official_support'],'CONDITIONAL_NATIVE_CLIENT_HOSTING')
        self.assertEqual(item['auth_method'],'UNMODIFIED_NATIVE_CLAUDE_CODE')
        self.assertEqual(item['blocker'],'CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED')

    def test_api_option_is_customer_owned_and_still_needs_existing_cost_guard(self):
        item=customer_connection_options('claude')[1]
        self.assertEqual(item['execution_cost_type'],'CUSTOMER_API')
        self.assertEqual(item['meter'],'USD_USAGE')
        self.assertIn('BOUNDED_COST_CONTRACT',item['blocker'])

    def test_existing_adapters_declare_without_invoking_or_probing_credentials(self):
        for adapter in (CodexAdapter(),ClaudeCodeAdapter()):
            with patch.object(adapter,'run',side_effect=AssertionError('no Provider')), \
                    patch.object(adapter,'available',side_effect=AssertionError('no probing')), \
                    patch('subprocess.run',side_effect=AssertionError('no CLI')):
                self.assertEqual(len(adapter.connection_options()),2)

    def test_declarations_are_fresh_copies_and_not_a_company_maintenance_budget(self):
        item=customer_connection_options('codex')[0];item['connected']=True;item['payer']='COMPANY'
        current=customer_connection_options('codex')[0]
        self.assertFalse(current['connected']);self.assertEqual(current['payer'],'CUSTOMER')
        self.assertNotIn('access_token',json.dumps(current));self.assertNotIn('auth.json',json.dumps(current))

    def test_unknown_provider_does_not_fall_back(self):
        for provider in ('unknown','',None):
            with self.assertRaises(ValueError):customer_connection_options(provider)
