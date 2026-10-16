"""Ordinary developer runtime test of fail-closed existing evidence admission."""
import unittest
from unittest.mock import patch
from harness import gate, verification_execution as execution


class ContextEvidenceBoundaryTests(unittest.TestCase):
    def test_existing_context_evidence_rejects_bridge_runtime_failure(self):
        from tests.test_local_context_delivery import LocalContextDeliveryTests
        case=LocalContextDeliveryTests('test_real_context_package_sandbox_receipt_evidence_gate')
        self.addCleanup(case.doCleanups)
        case.setUp()
        result=case.dispatch(case.delivery())
        self.assertEqual(result.outcome,'TEST_PASS')
        run=case.fixture.f.conn.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 1').fetchone()
        self.assertTrue(execution.test_evidence_valid(case.fixture.f.conn,case.root,case.tid,run))
        with patch('context_efficiency.execution.context_delivery_current',
                   side_effect=RuntimeError('Context source unavailable')):
            self.assertFalse(execution.test_evidence_valid(case.fixture.f.conn,case.root,case.tid,run))
            self.assertNotIn('test',gate.evaluate(case.fixture.f.conn,case.tid,case.root).evidence)
