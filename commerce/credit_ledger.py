"""Synthetic-only accounting prototype. No auth, payment, API or Desktop authority.

All callers are trusted tests. Never expose these methods directly to a client.
Amounts are test credit units; simulated supplier costs use separate micro-USD.
"""
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


MAX_AMOUNT = 10**12
APPLICATION_ID = 1448231762
SCHEMA = (
    'CREATE TABLE prototype(mode TEXT NOT NULL)',
    '''CREATE TABLE jobs(
        account TEXT NOT NULL, id TEXT NOT NULL, cap INTEGER NOT NULL CHECK(cap>0),
        rate TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('RESERVED','SETTLED','CANCELED')),
        charged INTEGER NOT NULL DEFAULT 0 CHECK(charged>=0 AND charged<=cap),
        refunded INTEGER NOT NULL DEFAULT 0 CHECK(refunded>=0 AND refunded<=charged),
        PRIMARY KEY(account,id))''',
    '''CREATE TABLE events(
        seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, account TEXT NOT NULL,
        kind TEXT NOT NULL, payload TEXT NOT NULL, delta INTEGER NOT NULL,
        cost INTEGER NOT NULL DEFAULT 0 CHECK(cost>=0))''',
    'CREATE INDEX events_account ON events(account)',
)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        raise ValueError('Invalid test identifier')
    return value


def amount(value, *, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value <= MAX_AMOUNT:
        raise ValueError('Bounded integer test amount required')
    return value


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


class SyntheticCreditLedger:
    """Own explicitly created disposable DB, never migrates an existing database."""

    @classmethod
    def create(cls, db):
        db = Path(db).absolute()
        # Exclusive creation is deliberate: no desktop DB or old schema migration.
        with db.open('xb'):
            pass
        with closing(sqlite3.connect(db)) as con:
            con.executescript(f'PRAGMA application_id={APPLICATION_ID}; PRAGMA user_version=1;'
                              + ';'.join(SCHEMA) + "; INSERT INTO prototype VALUES('SYNTHETIC_ONLY');")
        return cls(db)

    def __init__(self, db):
        self.db = Path(db).absolute()
        with closing(sqlite3.connect(self.db.as_uri() + '?mode=ro', uri=True)) as con:
            self._validate(con)

    @staticmethod
    def _validate(con):
        try:
            if (con.execute('PRAGMA application_id').fetchone()[0] != APPLICATION_ID
                    or con.execute('PRAGMA user_version').fetchone()[0] != 1
                    or set(r[0] for r in con.execute('SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL')) != set(SCHEMA)
                    or [tuple(r) for r in con.execute('SELECT mode FROM prototype')] != [('SYNTHETIC_ONLY',)]):
                raise ValueError('Not a supported unmodified synthetic ledger schema')
        except sqlite3.DatabaseError as exc:
            raise ValueError('Not a supported synthetic ledger') from exc

    @contextmanager
    def _transaction(self):
        con = sqlite3.connect(self.db.as_uri() + '?mode=rw', uri=True, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            con.execute('BEGIN IMMEDIATE')
            self._validate(con)
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    @staticmethod
    def _duplicate(con, event, account, kind, payload):
        row = con.execute('SELECT account,kind,payload FROM events WHERE id=?', (event,)).fetchone()
        if row and tuple(row) != (account, kind, encoded(payload)):
            raise ValueError('Event ID reused with conflicting account or data')
        return bool(row)

    @staticmethod
    def _append(con, event, account, kind, payload, delta=0, cost=0):
        con.execute('INSERT INTO events(id,account,kind,payload,delta,cost) VALUES(?,?,?,?,?,?)',
                    (event, account, kind, encoded(payload), delta, cost))

    @staticmethod
    def _balance(con, account):
        balance = con.execute('SELECT COALESCE(SUM(delta),0) FROM events WHERE account=?', (account,)).fetchone()[0]
        held = con.execute("SELECT COALESCE(SUM(cap),0) FROM jobs WHERE account=? AND state='RESERVED'", (account,)).fetchone()[0]
        return balance, held

    @staticmethod
    def _job(con, account, job):
        row = con.execute('SELECT * FROM jobs WHERE account=? AND id=?', (account, job)).fetchone()
        if not row:
            raise ValueError('Job not found for this account')
        return row

    def grant_test_credits(self, account, event, units):
        identifier(account), identifier(event), amount(units)
        payload = {'units': units}
        with self._transaction() as con:
            if self._duplicate(con, event, account, 'TEST_GRANT', payload):
                return 'DUPLICATE'
            balance, _ = self._balance(con, account)
            if balance + units > MAX_AMOUNT:
                raise ValueError('Test balance limit exceeded')
            self._append(con, event, account, 'TEST_GRANT', payload, delta=units)
        return 'APPLIED'

    def reserve(self, account, job, cap, rate_version):
        identifier(account), identifier(job), amount(cap), identifier(rate_version)
        with self._transaction() as con:
            row = con.execute('SELECT cap,rate FROM jobs WHERE account=? AND id=?', (account, job)).fetchone()
            if row:
                if tuple(row) != (cap, rate_version):
                    raise ValueError('Job cap or rate version conflict')
                return 'DUPLICATE'
            balance, held = self._balance(con, account)
            if balance - held < cap:
                raise ValueError('Insufficient available test credits')
            con.execute("INSERT INTO jobs(account,id,cap,rate,state) VALUES(?,?,?,?,'RESERVED')",
                        (account, job, cap, rate_version))
            self._append(con, f'reserve:{account}:{job}', account, 'RESERVE', {'job': job, 'cap': cap, 'rate': rate_version})
        return 'RESERVED'

    def settle(self, account, job, charged):
        identifier(account), identifier(job), amount(charged, zero=True)
        with self._transaction() as con:
            row = self._job(con, account, job)
            if row['state'] == 'SETTLED' and row['charged'] == charged:
                return 'DUPLICATE'
            if row['state'] != 'RESERVED' or charged > row['cap']:
                raise ValueError('Terminal job or charge above approved cap')
            con.execute("UPDATE jobs SET state='SETTLED',charged=? WHERE account=? AND id=?", (charged, account, job))
            self._append(con, f'settle:{account}:{job}', account, 'SETTLE', {'job': job, 'charged': charged}, delta=-charged)
        return 'SETTLED'

    def cancel(self, account, job):
        identifier(account), identifier(job)
        with self._transaction() as con:
            row = self._job(con, account, job)
            if row['state'] == 'CANCELED':
                return 'DUPLICATE'
            if row['state'] != 'RESERVED':
                raise ValueError('Already settled job cannot be canceled')
            con.execute("UPDATE jobs SET state='CANCELED' WHERE account=? AND id=?", (account, job))
            self._append(con, f'cancel:{account}:{job}', account, 'CANCEL', {'job': job})
        return 'CANCELED'

    def refund(self, account, job, event, units):
        identifier(account), identifier(job), identifier(event), amount(units)
        payload = {'job': job, 'units': units}
        with self._transaction() as con:
            if self._duplicate(con, event, account, 'REFUND', payload):
                return 'DUPLICATE'
            row = self._job(con, account, job)
            balance, _ = self._balance(con, account)
            if row['state'] != 'SETTLED' or row['refunded'] + units > row['charged'] or balance + units > MAX_AMOUNT:
                raise ValueError('Refund exceeds charge or balance limit')
            con.execute('UPDATE jobs SET refunded=refunded+? WHERE account=? AND id=?', (units, account, job))
            self._append(con, event, account, 'REFUND', payload, delta=units)
        return 'REFUNDED'

    def record_simulated_cost(self, account, job, event, microusd):
        identifier(account), identifier(job), identifier(event), amount(microusd, zero=True)
        payload = {'job': job, 'microusd': microusd}
        with self._transaction() as con:
            if self._duplicate(con, event, account, 'SIMULATED_COST', payload):
                return 'DUPLICATE'
            self._job(con, account, job)
            previous = con.execute('SELECT COALESCE(SUM(cost),0) FROM events WHERE account=?', (account,)).fetchone()[0]
            if previous + microusd > MAX_AMOUNT:
                raise ValueError('Simulated cost limit exceeded')
            self._append(con, event, account, 'SIMULATED_COST', payload, cost=microusd)
        return 'RECORDED'

    def snapshot(self, account):
        identifier(account)
        with self._transaction() as con:
            balance, held = self._balance(con, account)
            cost = con.execute('SELECT COALESCE(SUM(cost),0) FROM events WHERE account=?', (account,)).fetchone()[0]
            return {'mode': 'SYNTHETIC_ONLY', 'checkoutAvailable': False, 'desktopEntitlement': False,
                    'balance': balance, 'reserved': held, 'available': balance - held,
                    'simulatedCostMicrousd': cost}

    def audit(self, account):
        identifier(account)
        with self._transaction() as con:
            return [{'id': r['id'], 'kind': r['kind'], 'data': json.loads(r['payload']),
                     'delta': r['delta'], 'simulatedCostMicrousd': r['cost']}
                    for r in con.execute('SELECT * FROM events WHERE account=? ORDER BY seq', (account,))]
