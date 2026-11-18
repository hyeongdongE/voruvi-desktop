"""Paddle notification projection for isolated integration tests.

No HTTP listener, checkout, user signup, or desktop entitlement issuer. Bindings
must come from a future authenticated server-side checkout/reconciliation flow.
Never populate them from renderer fields or webhook custom_data.
"""
import hashlib
import hmac
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime


def verify_paddle(raw, header, secret, *, now=None):
    if not isinstance(raw, bytes) or len(raw) > 262144 or not secret or not isinstance(header, str) or len(header) > 4096:
        raise ValueError('Webhook configuration or size invalid')
    parts = [p.strip().split('=', 1) for p in header.split(';')]
    timestamps = [p[1] for p in parts if len(p) == 2 and p[0] == 'ts']
    signatures = [p[1] for p in parts if len(p) == 2 and p[0] == 'h1' and re.fullmatch(r'[a-f0-9]{64}', p[1])]
    if len(timestamps) != 1 or not timestamps[0].isdigit() or len(timestamps[0]) > 12 or not signatures:
        raise ValueError('Webhook signature missing')
    if abs((time.time() if now is None else now) - int(timestamps[0])) > 5:
        raise ValueError('Webhook timestamp outside tolerance')
    expected = hmac.new(secret.encode(), timestamps[0].encode()+b':'+raw, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in signatures):
        raise ValueError('Webhook signature invalid')


def epoch(value):
    if not isinstance(value, str) or not value.endswith('Z'):
        raise ValueError('UTC timestamp required')
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def reject_json_constant(value):
    raise ValueError('Non-JSON numeric constant')


class SubscriptionStore:
    """Own standalone SQLite file. Never opens the user's desktop database."""
    def __init__(self, db, *, webhook_secret, plus_prices, bindings):
        if (not isinstance(webhook_secret,str) or not webhook_secret or len(webhook_secret)>4096
                or not isinstance(plus_prices,(list,tuple,set,frozenset)) or not isinstance(bindings,dict)):
            raise ValueError('Invalid trusted configuration types')
        self.db, self.secret = str(db), webhook_secret
        self.prices, self.bindings = frozenset(plus_prices), dict(bindings)
        identifier=lambda v:isinstance(v,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}',v)
        if not all(identifier(p) for p in self.prices) or not all(
                identifier(s) and isinstance(b,(tuple,list)) and len(b)==2 and all(identifier(v) for v in b)
                for s,b in self.bindings.items()):
            raise ValueError('Invalid trusted price or binding configuration')
        with self.connect() as con:
            columns=[r[1] for r in con.execute('PRAGMA table_info(subscriptions)')]
            if columns and columns != ['id','account','customer','occurred','state','expires','prices','conflict']:
                raise ValueError('Unsupported prototype schema; reconcile in a separate database, never overwrite')
            con.executescript('''
                CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, digest TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS subscriptions(
                    id TEXT PRIMARY KEY, account TEXT NOT NULL, customer TEXT NOT NULL,
                    occurred REAL NOT NULL, state TEXT NOT NULL, expires REAL, prices TEXT NOT NULL, conflict INTEGER NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        con=sqlite3.connect(self.db, timeout=10)
        try:
            with con:
                yield con
        finally:
            con.close()

    def accept(self, raw, header, *, now=None):
        verify_paddle(raw, header, self.secret, now=now)
        event = json.loads(raw, parse_constant=reject_json_constant)
        if not isinstance(event, dict) or not isinstance(event.get('data'), dict):
            raise ValueError('Notification object and subscription data required')
        data = event['data']
        event_id, subscription = event.get('event_id'), data.get('id')
        if not isinstance(event_id, str) or not re.fullmatch(r'evt_[A-Za-z0-9]{1,80}', event_id):
            raise ValueError('Invalid event ID')
        if not isinstance(event.get('event_type'), str) or event['event_type'] not in {'subscription.created','subscription.updated','subscription.activated',
                'subscription.trialing','subscription.past_due','subscription.canceled','subscription.paused','subscription.resumed'}:
            raise ValueError('Unsupported event type')
        if not isinstance(subscription, str):
            raise ValueError('Subscription identifier required')
        binding = self.bindings.get(subscription)
        if not binding or len(binding) != 2 or data.get('customer_id') != binding[1]:
            raise ValueError('Subscription not bound by trusted checkout')
        items = data.get('items')
        if not isinstance(items,list) or not items or not all(
                isinstance(i,dict) and isinstance(i.get('price'),dict)
                and isinstance(i['price'].get('id'),str) and i['price']['id'] in self.prices for i in items):
            raise ValueError('Price not configured for Plus')
        if not isinstance(data.get('status'), str):
            raise ValueError('Subscription status required')
        state = {'trialing':'TRIAL','active':'PLUS_ACTIVE','past_due':'PAYMENT_PAST_DUE',
                 'canceled':'CANCELED','paused':'EXPIRED'}.get(data.get('status'))
        if not state: raise ValueError('Unsupported subscription status')
        occurred = epoch(event.get('occurred_at'))
        period = data.get('current_billing_period')
        if period is not None and not isinstance(period, dict):
            raise ValueError('Billing period object required')
        ends = (period or {}).get('ends_at')
        expires = epoch(ends) if ends else None
        if state in {'TRIAL','PLUS_ACTIVE'} and expires is None: raise ValueError('Missing entitlement period')
        digest=hashlib.sha256(raw).hexdigest()
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            seen=con.execute('SELECT digest FROM notifications WHERE id=?',(event_id,)).fetchone()
            if seen:
                if seen[0] != digest: raise ValueError('Event ID reused with different payload')
                return 'DUPLICATE'
            previous=con.execute('SELECT occurred FROM subscriptions WHERE id=?',(subscription,)).fetchone()
            con.execute('INSERT INTO notifications VALUES(?,?)',(event_id,digest))
            if previous and occurred < previous[0]: return 'STALE'
            if previous and occurred == previous[0]:
                con.execute('UPDATE subscriptions SET conflict=1 WHERE id=?',(subscription,))
                return 'RECONCILE_REQUIRED'
            con.execute('INSERT OR REPLACE INTO subscriptions VALUES(?,?,?,?,?,?,?,0)',
                        (subscription,binding[0],binding[1],occurred,state,expires,json.dumps(sorted(i['price']['id'] for i in items))))
            return 'APPLIED'

    def state(self, account, *, now=None):
        with self.connect() as con:
            rows=con.execute('SELECT state,expires,conflict,id,customer,prices FROM subscriptions WHERE account=?',(account,)).fetchall()
        state='FREE'
        if len(rows)==1:
            state,expires,conflict,subscription,customer,prices=rows[0]
            if (conflict or not self.secret or tuple(self.bindings.get(subscription,())) != (account,customer)
                    or not set(json.loads(prices)).issubset(self.prices)):
                state='INCONCLUSIVE'
            elif state in {'TRIAL','PLUS_ACTIVE'} and (expires is None or expires <= (time.time() if now is None else now)):
                state='EXPIRED'
        elif len(rows)>1: state='INCONCLUSIVE'
        return {'state':state,'source':'VERIFIED_WEBHOOK_PROJECTION',
                'desktopEntitlement':False,'checkoutAvailable':False}
