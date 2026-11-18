"""No network or real money: concurrency/integrity checks on a disposable ledger."""
import concurrent.futures
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from commerce.credit_ledger import SyntheticCreditLedger


class CreditLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'synthetic.sqlite'
        self.store = SyntheticCreditLedger.create(self.path)
        self.store.grant_test_credits('a', 'grant-a', 1000)

    def reserve(self, job='job', cap=400):
        return self.store.reserve('a', job, cap, 'test-rate-v1')

    def test_exclusive_create_and_foreign_database_never_migrated(self):
        with self.assertRaises(FileExistsError):
            SyntheticCreditLedger.create(self.path)
        foreign = Path(self.tmp.name) / 'desktop.sqlite'
        with closing(sqlite3.connect(foreign)) as con:
            con.execute('CREATE TABLE sessions(id TEXT)')
            con.execute("INSERT INTO sessions VALUES('preserve')")
            con.commit()
        before = foreign.read_bytes()
        with self.assertRaises(ValueError):
            SyntheticCreditLedger(foreign)
        self.assertEqual(foreign.read_bytes(), before)
        missing = Path(self.tmp.name) / 'missing.sqlite'
        with self.assertRaises((ValueError, sqlite3.OperationalError)):
            SyntheticCreditLedger(missing)
        self.assertFalse(missing.exists())

    def test_state_is_explicitly_synthetic_and_has_no_payment_authority(self):
        snap = self.store.snapshot('a')
        self.assertEqual(snap['mode'], 'SYNTHETIC_ONLY')
        self.assertFalse(snap['checkoutAvailable'])
        self.assertFalse(snap['desktopEntitlement'])
        self.assertEqual((snap['balance'], snap['reserved'], snap['available']), (1000, 0, 1000))

    def test_global_grant_event_id_is_bound_to_exact_account_and_amount(self):
        self.assertEqual(self.store.grant_test_credits('a', 'grant-a', 1000), 'DUPLICATE')
        for account, amount in [('a', 999), ('b', 1000)]:
            with self.assertRaises(ValueError):
                self.store.grant_test_credits(account, 'grant-a', amount)
        self.assertEqual(self.store.snapshot('b')['balance'], 0)
        self.assertEqual(len(self.store.audit('a')), 1)

    def test_cap_and_rate_version_cannot_be_changed_by_replay(self):
        self.assertEqual(self.reserve(), 'RESERVED')
        self.assertEqual(self.reserve(), 'DUPLICATE')
        for cap, rate in [(401, 'test-rate-v1'), (400, 'test-rate-v2')]:
            with self.assertRaises(ValueError):
                self.store.reserve('a', 'job', cap, rate)
        self.assertEqual(self.store.snapshot('a')['available'], 600)

    def test_concurrent_independent_connections_cannot_overspend(self):
        def reserve(n):
            try:
                return SyntheticCreditLedger(self.path).reserve('a', f'job-{n}', 400, 'test-rate-v1')
            except ValueError:
                return 'REJECTED'
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(reserve, range(8)))
        self.assertEqual(results.count('RESERVED'), 2)
        self.assertEqual(self.store.snapshot('a')['available'], 200)

    def test_concurrent_same_grant_applies_once(self):
        def grant(_):
            return SyntheticCreditLedger(self.path).grant_test_credits('a', 'same', 100)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(grant, range(6)))
        self.assertEqual(results.count('APPLIED'), 1)
        self.assertEqual(self.store.snapshot('a')['balance'], 1100)

    def test_settlement_releases_unused_hold_and_reopens_without_recharge(self):
        self.reserve()
        self.assertEqual(self.store.settle('a', 'job', 150), 'SETTLED')
        self.assertEqual(self.store.settle('a', 'job', 150), 'DUPLICATE')
        reopened = SyntheticCreditLedger(self.path)
        snap = reopened.snapshot('a')
        self.assertEqual((snap['balance'], snap['reserved'], snap['available']), (850, 0, 850))
        with self.assertRaises(ValueError):
            reopened.settle('a', 'job', 151)
        self.assertEqual(self.reserve(), 'DUPLICATE')
        self.assertEqual(reopened.snapshot('a'), snap)

    def test_over_cap_settlement_is_atomic_and_can_be_corrected(self):
        self.reserve()
        before = self.store.snapshot('a')
        with self.assertRaises(ValueError):
            self.store.settle('a', 'job', 401)
        self.assertEqual(self.store.snapshot('a'), before)
        self.store.settle('a', 'job', 400)
        self.assertEqual(self.store.snapshot('a')['balance'], 600)

    def test_cancel_is_terminal_and_late_simulated_cost_does_not_charge_customer(self):
        self.reserve()
        self.assertEqual(self.store.cancel('a', 'job'), 'CANCELED')
        self.assertEqual(self.store.cancel('a', 'job'), 'DUPLICATE')
        with self.assertRaises(ValueError):
            self.store.settle('a', 'job', 0)
        self.store.record_simulated_cost('a', 'job', 'cost-late', 120)
        self.assertEqual(self.store.record_simulated_cost('a', 'job', 'cost-late', 120), 'DUPLICATE')
        snap = SyntheticCreditLedger(self.path).snapshot('a')
        self.assertEqual((snap['available'], snap['simulatedCostMicrousd']), (1000, 120))
        self.assertEqual(self.reserve(), 'DUPLICATE')
        self.assertEqual(self.store.snapshot('a')['reserved'], 0)

    def test_refund_is_bounded_and_provider_cost_is_not_refunded(self):
        self.reserve()
        self.store.settle('a', 'job', 250)
        self.store.record_simulated_cost('a', 'job', 'cost', 900)
        self.store.refund('a', 'job', 'refund-1', 100)
        self.assertEqual(self.store.refund('a', 'job', 'refund-1', 100), 'DUPLICATE')
        with self.assertRaises(ValueError):
            self.store.refund('a', 'job', 'refund-2', 151)
        self.store.refund('a', 'job', 'refund-2', 150)
        snap = self.store.snapshot('a')
        self.assertEqual((snap['balance'], snap['simulatedCostMicrousd']), (1000, 900))

    def test_concurrent_refunds_cannot_exceed_charge(self):
        self.reserve()
        self.store.settle('a', 'job', 250)
        def refund(n):
            try:
                return SyntheticCreditLedger(self.path).refund('a', 'job', f'refund-{n}', 100)
            except ValueError:
                return 'REJECTED'
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(refund, range(4)))
        self.assertEqual(results.count('REFUNDED'), 2)
        self.assertEqual(self.store.snapshot('a')['balance'], 950)

    def test_account_isolation_and_cost_conflicts(self):
        self.reserve()
        for method, args in [(self.store.settle, ('b', 'job', 10)),
                             (self.store.cancel, ('b', 'job')),
                             (self.store.refund, ('b', 'job', 'refund', 10)),
                             (self.store.record_simulated_cost, ('b', 'job', 'cost', 10))]:
            with self.assertRaises(ValueError):
                method(*args)
        self.store.record_simulated_cost('a', 'job', 'cost', 10)
        with self.assertRaises(ValueError):
            self.store.record_simulated_cost('a', 'job', 'cost', 11)
        self.assertEqual(self.store.audit('b'), [])
        self.assertEqual(self.store.snapshot('b')['simulatedCostMicrousd'], 0)

    def test_numeric_and_identifier_boundaries_fail_before_mutation(self):
        before = self.store.snapshot('a')
        for value in [True, False, -1, 0, 1.5, float('nan'), '100', 10**15, None]:
            with self.assertRaises(ValueError):
                self.store.grant_test_credits('a', 'bad', value)
            with self.assertRaises(ValueError):
                self.store.reserve('a', 'bad', value, 'rate')
        for value in ['', '../path', 'x'*129, None, 12]:
            with self.assertRaises(ValueError):
                self.store.snapshot(value)
        self.assertEqual(self.store.snapshot('a'), before)

    def test_zero_settlement_and_active_hold_survive_restart(self):
        self.reserve()
        reopened = SyntheticCreditLedger(self.path)
        self.assertEqual(reopened.snapshot('a')['reserved'], 400)
        reopened.settle('a', 'job', 0)
        self.assertEqual(reopened.snapshot('a')['available'], 1000)
        with self.assertRaises(ValueError):
            reopened.cancel('a', 'job')

    def test_schema_drift_cannot_be_reopened_or_used_by_existing_handle(self):
        statements = [
            "CREATE TRIGGER duplicate_grant AFTER INSERT ON events BEGIN "
            "INSERT INTO events(id,account,kind,payload,delta,cost) "
            "VALUES('extra','a','TEST_GRANT','{}',500,0); END",
            'CREATE VIEW leaked AS SELECT * FROM events',
            'CREATE INDEX unexpected ON jobs(state)',
            'DROP INDEX events_account',
        ]
        for number, statement in enumerate(statements):
            path = Path(self.tmp.name) / f'drift-{number}.sqlite'
            store = SyntheticCreditLedger.create(path)
            with closing(sqlite3.connect(path)) as con:
                con.execute(statement)
                con.commit()
            before = path.read_bytes()
            with self.assertRaises(ValueError):
                SyntheticCreditLedger(path)
            with self.assertRaises(ValueError):
                store.grant_test_credits('a', 'grant', 100)
            self.assertEqual(path.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
