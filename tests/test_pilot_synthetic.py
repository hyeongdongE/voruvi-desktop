"""Portable structural examples, never replacements for recorded Pilot payloads.

The historical real-artifact assertions remain unchanged and require the
excluded operational data. These two examples only test the critic's rules.
"""
import json
from pathlib import Path
import unittest

from company.design import critic


class SyntheticPilotCriticTests(unittest.TestCase):
    def setUp(self):
        self.fixture=json.loads((Path(__file__).parent/'fixtures/pilot_structural_synthetic.json').read_text())

    def test_structural_contradictions_are_all_rejected(self):
        actual={rule for rule,_ in critic.findings(self.fixture['bad_design'])}
        self.assertEqual(actual, {'journey','uniform','anonymous'})

    def test_distinct_product_specific_flows_are_not_rejected(self):
        self.assertEqual(critic.findings(self.fixture['good_design']), [])
