"""Scoped manifests in the existing reuse ledger; never execution authority.

The caller supplies canonical Task authorization and scoped sources. Source
text, credentials, Task PASS and fabricated Provider use are not persisted.
"""
from contextlib import closing
import json
import hashlib
from pathlib import Path

from . import ledger
from .errors import KnowledgeUnavailable, WriteConflict
from .managed import digest

PREFIX = 'customer-context-v1:'


class TaskContexts:
    def __init__(self, gateway, scope_id):
        self.gateway = gateway
        self.scope = scope_id
        self.consumer = PREFIX + scope_id

    def manifests(self, conn, task_id=None):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='knowledge_reuse'").fetchone():
            return []  # Fresh read-only libraries must not initialize a Ledger.
        sql = "SELECT * FROM knowledge_reuse WHERE consumer=? AND stage='REFERENCED' AND note_id IS NULL"
        args = [self.consumer]
        if task_id is not None:
            sql += ' AND task_id=?'; args.append(task_id)
        return [{**dict(r), 'manifest': json.loads(r['detail_json'])} for r in conn.execute(
            sql + ' ORDER BY rowid DESC LIMIT 100', args)]

    def history(self, task_id=None):
        with closing(self.gateway.ledger.connect(read_only=True)) as conn:
            return self.manifests(conn, task_id)

    @staticmethod
    def has_context(conn, task_id):
        exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='knowledge_reuse'").fetchone()
        return bool(exists and conn.execute(
            "SELECT 1 FROM knowledge_reuse WHERE task_id=? AND consumer LIKE ? AND stage='REFERENCED' AND note_id IS NULL LIMIT 1",
            (task_id, PREFIX + '%')).fetchone())

    def save(self, *, task_id, expected_previous, manifest, authorize):
        authorize()
        context_id = ledger.new_id('kctx')
        value = {**manifest, 'context_id': context_id, 'scope_id': self.scope}
        value['integrity_hash'] = digest(value)
        with closing(self.gateway.ledger.connect()) as conn:
            conn.execute('BEGIN IMMEDIATE')
            try:
                current = self.manifests(conn, task_id)
                if (current[0]['reuse_id'] if current else None) != expected_previous:
                    raise WriteConflict('Task context changed; reload before approving')
                foreign = conn.execute(
                    "SELECT 1 FROM knowledge_reuse WHERE task_id=? AND consumer LIKE ? AND consumer<>? AND stage='REFERENCED' AND note_id IS NULL LIMIT 1",
                    (task_id, PREFIX + '%', self.consumer)).fetchone()
                if foreign:
                    raise KnowledgeUnavailable('Task has a different private context owner')
                stamp = ledger.now()
                conn.execute('INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (context_id, None, None, 'REFERENCED', self.consumer,
                     self.gateway.company_session_id, task_id, '', ledger.dumps(value), stamp))
                for ref in manifest['references']:
                    conn.execute('INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (ledger.new_id('kru'), ref['id'], None,
                         'REFERENCED' if ref['selection']=='EXPLICIT_RAW' else 'RETRIEVED', self.consumer,
                         self.gateway.company_session_id, task_id, '',
                         ledger.dumps({'context_id':context_id,'phase':'SOURCE_RESOLVED',**ref}), stamp))
                    conn.execute('INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (ledger.new_id('kru'), ref['id'], None, 'INCLUDED', self.consumer,
                         self.gateway.company_session_id, task_id, '',
                         ledger.dumps({'context_id': context_id, 'phase': 'CONTEXT_PREPARED', **ref}), stamp))
                authorize()
                conn.commit()
            except BaseException:
                conn.rollback(); raise
        return value

    @staticmethod
    def verify(manifest):
        value = dict(manifest); claimed = value.pop('integrity_hash', None)
        if digest(value) != claimed:
            raise KnowledgeUnavailable('Task context manifest integrity mismatch')
        return manifest


    def deliveries(self, conn, task_id, *, currentness=None):
        """Read exact immutable existing execution Evidence, scoped to owner."""
        root=self.gateway.root
        rows=conn.execute("SELECT e.evidence_id,e.artifact_hash,a.path FROM events x "
            "JOIN company_evidence_provenance e ON e.evidence_id=json_extract(x.detail,'$.evidence_id') "
            "JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
            "WHERE x.task_id=? AND e.task_id=? AND x.source='verification' AND x.tool='execution.result' "
            "ORDER BY x.id DESC LIMIT 20",(task_id,task_id))
        values=[]
        for row in rows:
            path=Path(root)/row['path']
            if path.is_symlink() or not path.resolve().is_relative_to(Path(root).resolve()/'_workspace/verification'):
                continue
            if not path.is_file() or path.stat().st_size>100000:
                continue
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()!=row['artifact_hash']:
                continue
            report=json.loads(data);delivery=report.get('context_delivery')
            if not delivery or delivery['scope_id']!=self.scope or report['task_id']!=task_id:
                continue
            # Projection cannot authorize execution. Missing or unavailable
            # composition-layer validation must never manufacture CURRENT.
            current = False
            if currentness is not None:
                try:
                    current = currentness(conn, root, report) is True
                except Exception:
                    current = False
            values.append({**delivery,'status':report['status'],'test_run_id':report['run_id'],
                'claim_id':report['claim_id'],'execution_unit_id':report['execution_unit_id'],
                'evidence_id':row['evidence_id'],'evidence_sha256':row['artifact_hash'],
                'freshness':'CURRENT' if current else 'STALE'})
        return values
