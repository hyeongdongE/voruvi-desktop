import hashlib
import hmac
import json
import tempfile
import unittest
from pathlib import Path
from commerce.membership import SubscriptionStore, verify_paddle


class MembershipTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'membership.sqlite'
        self.secret = 'SYNTHETIC_NOTIFICATION_SECRET_NOT_REAL'

    def event(self, status='active', number=1, **patch):
        data = {'event_id': f'evt_{number}', 'event_type': 'subscription.updated',
                'occurred_at': f'2026-10-21T00:00:{number:02d}Z',
                'data': {'id': 'sub_test', 'customer_id': 'ctm_test', 'status': status,
                         'items': [{'price': {'id': 'pri_plus'}}],
                         'current_billing_period': {'ends_at': '2026-11-21T00:00:00Z'}}}
        data.update(patch)
        raw = json.dumps(data).encode()
        signature = hmac.new(self.secret.encode(), b'1000:' + raw, hashlib.sha256).hexdigest()
        return raw, f'ts=1000;h1={signature}'

    def store(self):
        return SubscriptionStore(self.db, webhook_secret=self.secret, plus_prices={'pri_plus'},
                                 bindings={'sub_test': ('account_test', 'ctm_test')})

    def test_signed_raw_body_and_timestamp_required(self):
        raw, header = self.event()
        verify_paddle(raw, header, self.secret, now=1000)
        for body, sig, secret, now in [(raw+b' ', header, self.secret, 1000),
                                      (raw, header, '', 1000), (raw, header, self.secret, 1006),
                                      (raw, header, self.secret, 994), (raw, 'ts=1000;h1=bad', self.secret, 1000)]:
            with self.assertRaises(ValueError):
                verify_paddle(body, sig, secret, now=now)

    def test_duplicate_atomic_persistence_and_unknown_account(self):
        store = self.store()
        self.assertEqual(store.accept(*self.event(), now=1000), 'APPLIED')
        self.assertEqual(store.accept(*self.event(), now=1000), 'DUPLICATE')
        reopened = self.store()
        self.assertEqual(reopened.state('account_test', now=1792537200)['state'], 'PLUS_ACTIVE')
        self.assertEqual(reopened.state('other', now=1792537200)['state'], 'FREE')
        self.assertFalse(reopened.state('account_test', now=1792537200)['desktopEntitlement'])

    def test_late_event_cannot_restore_canceled_subscription(self):
        store = self.store()
        store.accept(*self.event('canceled', 2), now=1000)
        self.assertEqual(store.accept(*self.event('active', 1), now=1000), 'STALE')
        self.assertEqual(store.state('account_test')['state'], 'CANCELED')

    def test_local_lifecycle_and_expiry(self):
        store = self.store()
        for n, (provider, expected) in enumerate([('trialing','TRIAL'), ('active','PLUS_ACTIVE'),
                    ('past_due','PAYMENT_PAST_DUE'), ('canceled','CANCELED'), ('paused','EXPIRED')], 1):
            store.accept(*self.event(provider, n), now=1000)
            self.assertEqual(store.state('account_test', now=1792537200)['state'], expected)
        store.accept(*self.event('active', 6), now=1000)
        self.assertEqual(store.state('account_test', now=1892537200)['state'], 'EXPIRED')

    def test_unbound_customer_unknown_price_and_unsigned_state_are_rejected(self):
        raw, _ = self.event()
        for bindings, prices in [({}, {'pri_plus'}), ({'sub_test':('account_test','wrong')}, {'pri_plus'}),
                                  ({'sub_test':('account_test','ctm_test')}, {'wrong'})]:
            store=SubscriptionStore(self.db,webhook_secret=self.secret,plus_prices=prices,bindings=bindings)
            with self.assertRaises(ValueError): store.accept(*self.event(), now=1000)
        self.assertEqual(self.store().state('account_test')['state'], 'FREE')

    def test_same_event_id_changed_body_and_equal_time_conflict_fail_closed(self):
        store=self.store();store.accept(*self.event(),now=1000)
        with self.assertRaises(ValueError):store.accept(*self.event('canceled'),now=1000)
        raw,header=self.event('canceled',2,occurred_at='2026-10-21T00:00:01Z')
        self.assertEqual(store.accept(raw,header,now=1000),'RECONCILE_REQUIRED')
        self.assertEqual(store.state('account_test')['state'],'INCONCLUSIVE')

    def test_withdrawn_binding_rebound_account_or_removed_price_cannot_restore_active(self):
        store=self.store();store.accept(*self.event(),now=1000)
        for bindings,prices in [({}, {'pri_plus'}), ({'sub_test':('new_account','ctm_test')},{'pri_plus'}),
                                ({'sub_test':('account_test','ctm_test')},set())]:
            reopened=SubscriptionStore(self.db,webhook_secret=self.secret,plus_prices=prices,bindings=bindings)
            self.assertEqual(reopened.state('account_test',now=1792537200)['state'],'INCONCLUSIVE')

    def test_binding_types_are_validated_before_any_event(self):
        for binding in ['ab', {'account':'a','customer':'b'}, ('','b'), ('a',None)]:
            with self.assertRaises(ValueError):
                SubscriptionStore(self.db,webhook_secret=self.secret,plus_prices={'pri_plus'},bindings={'sub_test':binding})

    def test_malformed_configuration_and_old_prototype_schema_are_rejected_without_overwrite(self):
        import sqlite3
        for secret,prices,bindings in [(1,{'pri_plus'},{}),('',{'pri_plus'},{}),
                (self.secret,'p',{}),(self.secret,{'pri_plus':True},{}),(self.secret,{'pri_plus'},[])]:
            with self.assertRaises(ValueError):
                SubscriptionStore(self.db,webhook_secret=secret,plus_prices=prices,bindings=bindings)
        con=sqlite3.connect(self.db)
        con.execute('CREATE TABLE subscriptions(id TEXT PRIMARY KEY)')
        con.execute("INSERT INTO subscriptions VALUES('preserved')");con.commit();con.close()
        with self.assertRaisesRegex(ValueError,'Unsupported prototype schema'):self.store()
        con=sqlite3.connect(self.db)
        self.assertEqual(con.execute('SELECT id FROM subscriptions').fetchone()[0],'preserved');con.close()

    def test_signed_malformed_shapes_reject_atomically_with_a_validation_error(self):
        import sqlite3
        from contextlib import closing
        store = self.store()
        store.accept(*self.event(), now=1000)
        with closing(sqlite3.connect(self.db)) as con:
            before = (con.execute('SELECT * FROM subscriptions').fetchall(),
                      con.execute('SELECT * FROM notifications').fetchall())
        good = json.loads(self.event(number=2)[0])
        malformed = [None, [], 'text', 1, {'data': []}, {'data': 'bad'}]
        for patch in [{'id': []}, {'items': [{'price': None}]},
                      {'items': [{'price': []}]}, {'items': [{'price': {'id': []}}]},
                      {'status': []}, {'current_billing_period': []},
                      {'current_billing_period': 'text'}]:
            event = json.loads(json.dumps(good))
            event['data'].update(patch)
            malformed.append(event)
        event = dict(good, event_type=[])
        malformed.append(event)
        for value in [float('nan'), float('inf'), -float('inf')]:
            malformed.append(dict(good, unused=value))
        for event in malformed:
            raw = json.dumps(event).encode()
            signature = hmac.new(self.secret.encode(), b'1000:' + raw, hashlib.sha256).hexdigest()
            with self.subTest(event=event):
                with self.assertRaises(ValueError):
                    store.accept(raw, f'ts=1000;h1={signature}', now=1000)
                with closing(sqlite3.connect(self.db)) as con:
                    self.assertEqual(before, (con.execute('SELECT * FROM subscriptions').fetchall(),
                                              con.execute('SELECT * FROM notifications').fetchall()))
                self.assertFalse(store.state('account_test', now=1792537200)['desktopEntitlement'])


if __name__ == '__main__': unittest.main()
