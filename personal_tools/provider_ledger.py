"""Native-only proposal accounting in the existing local desktop engine.

No prompts, credentials or Provider calls. Unknown billing retains the full hold.
The separate additive DB leaves existing tool, session and Brain schemas untouched.
"""
import hashlib
import json
import math
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager

from .model import require, canonical

APP_ID = 0x5652504C
EVALUATION_SCOPE = 'VORUVI_BETA47_2_EVALUATION'
DDL = [
    'CREATE TABLE grants(id TEXT PRIMARY KEY, policy TEXT NOT NULL)',
    'CREATE TABLE requests(id TEXT PRIMARY KEY, grant_id TEXT NOT NULL REFERENCES grants(id), digest TEXT NOT NULL, owner TEXT NOT NULL, attempt TEXT NOT NULL, state TEXT NOT NULL, reserved INTEGER NOT NULL, held INTEGER NOT NULL, lease_until REAL NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, metadata TEXT NOT NULL, settlement TEXT)',
]


def identifier(value):
    require(type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,100}', value), 'AI 요청 식별자를 확인해 주세요.')
    return value


def fields(p, allowed, required=()):
    require(type(p) is dict and not set(p)-set(allowed) and not set(required)-set(p), 'AI 장부 요청의 형식이 맞지 않습니다.')


def integer(value, maximum=100_000_000):
    require(type(value) is int and 0 < value <= maximum, '승인된 AI 예산을 확인해 주세요.')
    return value


def grant_policy(grant, now):
    names={'id','approved','provider','model','scope','calls','totalMicroUsd','requestMicroUsd','expiresAt'}
    fields(grant,names,names)
    identifier(grant['id'])
    require(grant['approved'] is True and grant['provider']=='claude','승인된 Provider 평가가 아닙니다.')
    model=grant['model']
    require(type(model) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}',model) and model.lower() not in {'unknown','multiple','auto','default','sonnet','opus','haiku'} and grant['scope']==EVALUATION_SCOPE,'이번 평가의 승인된 모델과 범위를 확인해 주세요.','GRANT_MODEL_POLICY')
    integer(grant['calls'],100);integer(grant['totalMicroUsd']);integer(grant['requestMicroUsd'],1_000_000)
    require(type(grant['expiresAt']) in {int,float} and math.isfinite(grant['expiresAt']) and now<grant['expiresAt'],'AI 평가 승인이 만료됐습니다.')
    return grant


class ProviderLedger:
    def __init__(self, root):
        from desktop_engine.service import _safe_path
        self.safe = _safe_path
        self.root = self.safe(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root/'provider.sqlite3'
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            objects = c.execute("SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            if not objects:
                for statement in DDL: c.execute(statement)
                c.execute(f'PRAGMA application_id={APP_ID}'); c.execute('PRAGMA user_version=1')
            self.schema(c)
            c.commit()

    def schema(self, c):
        actual = [r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name")]
        require(actual == DDL and c.execute('PRAGMA application_id').fetchone()[0] == APP_ID and c.execute('PRAGMA user_version').fetchone()[0] == 1, '다른 AI 장부 형식입니다. 원본을 보존했습니다.', 'FOREIGN_DATABASE')

    @contextmanager
    def connection(self):
        for suffix in ['', '-journal', '-wal', '-shm']: self.safe(str(self.path)+suffix)
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try: yield c
        except BaseException: c.rollback(); raise
        finally: c.close()

    def public(self, row, **extra):
        return {**json.loads(row['metadata']), 'requestId': row['id'], 'attemptId': row['attempt'],
                'state': row['state'], 'reservedMicroUsd': row['reserved'], 'heldMicroUsd': row['held'],
                'createdAt': row['created'], 'updatedAt': row['updated'], 'leaseUntil': row['lease_until'], **extra}

    def row(self, c, p):
        row = c.execute('SELECT * FROM requests WHERE id=?', (identifier(p['requestId']),)).fetchone()
        require(row is not None, 'AI 요청 기록을 찾지 못했습니다.')
        return row

    def action(self, name, p):
        methods = {'reserve': self.reserve, 'dispatch': self.dispatch, 'settle': self.settle, 'recover': self.recover, 'status': self.status, 'lookup': self.lookup, 'note': self.note, 'revoke':self.revoke}
        require(name in methods, '지원하지 않는 AI 장부 작업입니다.')
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE'); self.schema(c)
            result = methods[name](c, p)
            c.commit()
            return result

    def model_mismatch(self,c,gid):
        return any(json.loads(row[0]).get('modelPolicyState')=='MISMATCH' for row in c.execute('SELECT metadata FROM requests WHERE grant_id=?',(gid,)))

    def reserve(self, c, p):
        fields(p, {'requestId','digest','owner','maxMicroUsd','grant'}, {'requestId','digest','owner','maxMicroUsd','grant'})
        rid = identifier(p['requestId']); owner = identifier(p['owner']); budget = integer(p['maxMicroUsd'], 1_000_000)
        require(type(p['digest']) is str and re.fullmatch('[a-f0-9]{64}', p['digest']), 'AI 요청 지문을 확인해 주세요.')
        now=time.time();grant=grant_policy(p['grant'],now);gid=grant['id']
        require(budget <= grant['requestMicroUsd'], '요청별 AI 예산 한도를 넘었습니다.', 'BUDGET_EXCEEDED')
        policy = canonical(grant)
        existing = c.execute('SELECT policy FROM grants WHERE id=?', (gid,)).fetchone()
        require(existing is None or 'revokedAt' not in json.loads(existing[0]),'이 평가 승인은 취소됐습니다.','GRANT_REVOKED')
        require(existing is None or existing[0] == policy, '기존 평가 승인의 한도가 바뀌었습니다.', 'GRANT_CHANGED')
        if existing is None: c.execute('INSERT INTO grants VALUES(?,?)', (gid,policy))
        old = c.execute('SELECT * FROM requests WHERE id=?', (rid,)).fetchone()
        if old:
            require(old['digest'] == p['digest'] and old['grant_id'] == gid and old['reserved'] == budget, '동일 AI 요청의 내용이 바뀌었습니다.', 'REQUEST_CONFLICT')
            return self.public(old, new=False)
        require(not self.model_mismatch(c,gid),'승인과 다른 모델이 관측되어 이 평가의 추가 호출을 중단했습니다.','MODEL_POLICY_BLOCKED')
        usage = c.execute("SELECT coalesce(sum(held),0),count(*),coalesce(max(CASE WHEN held>reserved THEN 1 ELSE 0 END),0) FROM requests WHERE grant_id=? AND state!='CANCELLED'", (gid,)).fetchone()
        require(usage[2]==0,'요청 한도를 넘긴 사용량이 있어 이 평가의 추가 호출을 중단했습니다.','BUDGET_OVERRUN')
        require(usage[0]+budget <= grant['totalMicroUsd'] and usage[1] < grant['calls'], '전체 AI 평가 예산이나 호출 한도를 넘었습니다.', 'BUDGET_EXCEEDED')
        require(c.execute('SELECT count(*) FROM requests').fetchone()[0] < 10000, 'AI 장부 보관 한도에 도달했습니다.')
        metadata = {'provider':'claude', 'executionId':uuid.uuid4().hex, 'purpose':'PROBLEM_TO_TOOL', 'modelId':'UNKNOWN', 'approvalId':gid, 'consent':True, 'retryCount':0,
                    'approvedModel':grant['model'],'evaluationScope':grant['scope'],'modelPolicyState':'NOT_OBSERVED',
                    'actualCost':'UNKNOWN', 'estimatedCost':'UNKNOWN', 'costState':'UNKNOWN', 'costBasis':'PROVIDER_ESTIMATE_NOT_INVOICE', 'tokens':'UNKNOWN', 'settlementState':'RESERVED', 'failureReason':None}
        c.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (rid,gid,p['digest'],owner,uuid.uuid4().hex,'RESERVED',budget,budget,now+120,now,now,canonical(metadata),None))
        return self.public(self.row(c,p), new=True)

    def dispatch(self, c, p):
        fields(p, {'requestId','owner','attemptId'}, {'requestId','owner','attemptId'})
        row = self.row(c,p); now=time.time()
        require(row['owner'] == identifier(p['owner']) and row['attempt'] == identifier(p['attemptId']) and row['state'] == 'RESERVED' and row['lease_until'] > now, '이미 실행했거나 오래된 AI 요청입니다.', 'STALE')
        grant=json.loads(c.execute('SELECT policy FROM grants WHERE id=?',(row['grant_id'],)).fetchone()[0])
        require('revokedAt' not in grant,'이 평가 승인은 취소됐습니다.','GRANT_REVOKED')
        grant_policy(grant,now)
        require(not self.model_mismatch(c,row['grant_id']),'승인과 다른 모델이 관측되어 이 평가의 추가 호출을 중단했습니다.','MODEL_POLICY_BLOCKED')
        c.execute("UPDATE requests SET state='DISPATCHED',updated=? WHERE id=?", (now,row['id']))
        return self.public(self.row(c,p))

    def settle(self, c, p):
        fields(p, {'requestId','owner','attemptId','outcome','usage'}, {'requestId','owner','attemptId','outcome','usage'})
        require(p['outcome'] in {'COMPLETED','FAILED','CANCELLED','TIMEOUT'}, 'AI 종료 상태를 확인해 주세요.')
        row=self.row(c,p); now=time.time()
        require(row['owner'] == identifier(p['owner']) and row['attempt'] == identifier(p['attemptId']), '오래된 AI 응답입니다.', 'STALE')
        usage=p['usage']; require(usage is None or type(usage) is dict, 'AI 사용량 형식이 맞지 않습니다.')
        fingerprint=hashlib.sha256(canonical({'outcome':p['outcome'],'usage':usage}).encode()).hexdigest()
        if row['settlement']:
            if row['settlement'] == fingerprint: return self.public(row,duplicate=True,applyAllowed=False)
            require(row['state'] == 'UNCERTAIN' and usage is not None, '이미 정산된 AI 기록의 내용이 달라졌습니다.', 'SETTLEMENT_CONFLICT')
        if row['state']=='CANCELLED' and usage is None and p['outcome']!='COMPLETED':
            return self.public(row,duplicate=True,applyAllowed=False)
        was_dispatched = row['state'] != 'RESERVED' and row['state'] != 'CANCELLED'
        require(row['state'] in {'RESERVED','DISPATCHED','UNCERTAIN'}, 'AI 종료 기록이 확정됐습니다.', 'STALE')
        require(was_dispatched or usage is None and p['outcome'] != 'COMPLETED', '호출하지 않은 요청에 사용량을 확정할 수 없습니다.')
        cost = usage.get('providerEstimatedUSD') if usage else None
        require(cost is None or type(cost) in {int,float} and math.isfinite(cost) and 0 <= cost <= 100, 'AI 비용을 확인할 수 없습니다.')
        observed = math.ceil(cost*1_000_000) if cost is not None else None
        metadata=json.loads(row['metadata'])
        prior_model_state=metadata.get('modelPolicyState')
        metadata.update(estimatedCost=cost if cost is not None else 'UNKNOWN', costState='ESTIMATED' if cost is not None else 'UNKNOWN', actualCost='UNKNOWN')
        if usage:
            models=usage.get('models',[])
            require(type(models) is list and len(models)<=64, 'AI 사용 모델 형식이 맞지 않습니다.')
            tokens=[]
            for model in models:
                require(type(model) is dict, 'AI 사용 모델 형식이 맞지 않습니다.')
                name=model.get('model','UNKNOWN')
                require(type(name) is str and re.fullmatch(r'[A-Za-z0-9._:/-]{1,128}',name), '모델 식별자를 확인해 주세요.')
                raw=model.get('tokens',{}); require(type(raw) is dict, '토큰 형식이 맞지 않습니다.')
                clean={k:raw.get(k,'UNKNOWN') for k in ['inputTokens','cacheReadTokens','cacheWriteTokens','outputTokens']}
                require(all(v=='UNKNOWN' or type(v) is int and 0<=v<=1_000_000_000 for v in clean.values()), '토큰 수를 확인해 주세요.')
                tokens.append({'model':name,'tokens':clean})
            metadata['tokens']=tokens or 'UNKNOWN'
            metadata['modelId']=tokens[0]['model'] if len(tokens)==1 else 'MULTIPLE' if tokens else 'UNKNOWN'
        grant=json.loads(c.execute('SELECT policy FROM grants WHERE id=?',(row['grant_id'],)).fetchone()[0])
        approved=grant.get('model') if grant.get('scope')==EVALUATION_SCOPE else None
        reported=usage.get('reportedModel','UNKNOWN') if usage else 'UNKNOWN'
        require(type(reported) is str and re.fullmatch(r'[A-Za-z0-9._:/-]{1,128}',reported),'관측된 모델 식별자를 확인해 주세요.')
        if usage:metadata['reportedModel']=reported
        models_seen=[m['model'] for m in metadata['tokens']] if type(metadata['tokens']) is list else []
        model_state='MATCH' if approved and models_seen==[approved] and reported==approved else 'MISMATCH' if approved and (reported not in {approved,'UNKNOWN'} or any(m not in {approved,'UNKNOWN'} for m in models_seen)) else 'UNKNOWN'
        if len(models_seen)>1:model_state='MISMATCH'
        metadata['modelPolicyState']='MISMATCH' if prior_model_state=='MISMATCH' else model_state
        state='CANCELLED' if not was_dispatched else 'SETTLED' if cost is not None else 'UNCERTAIN'
        held=0 if not was_dispatched else max(row['held'], observed or 0)
        frozen=self.model_mismatch(c,row['grant_id'])
        apply=was_dispatched and row['state']=='DISPATCHED' and row['lease_until']>now and p['outcome']=='COMPLETED' and observed is not None and observed<=row['reserved'] and metadata['modelPolicyState']=='MATCH' and not frozen and 'revokedAt' not in grant
        metadata['settlementState']=state
        if apply:metadata['failureReason']=None
        else:
            metadata['failureReason']=metadata.get('failureReason') or ('GRANT_REVOKED' if 'revokedAt' in grant else 'MODEL_MISMATCH' if metadata['modelPolicyState']=='MISMATCH' else 'MODEL_POLICY_BLOCKED' if frozen else 'MODEL_UNCONFIRMED' if p['outcome']=='COMPLETED' and metadata['modelPolicyState']!='MATCH' else 'RESULT_NOT_APPLIED' if p['outcome']=='COMPLETED' else p['outcome'])
            metadata['analysisState']='REJECTED'
        c.execute('UPDATE requests SET state=?,held=?,updated=?,metadata=?,settlement=? WHERE id=?', (state,held,now,canonical(metadata),fingerprint,row['id']))
        return self.public(self.row(c,p), duplicate=False, applyAllowed=apply)

    def recover(self,c,p):
        fields(p,set()); now=time.time()
        rows=c.execute("SELECT * FROM requests WHERE state IN ('RESERVED','DISPATCHED') AND lease_until<=?",(now,)).fetchall()
        for row in rows:
            state='CANCELLED' if row['state']=='RESERVED' else 'UNCERTAIN'
            meta=json.loads(row['metadata']); meta.update(settlementState=state,failureReason=meta.get('failureReason') or 'LEASE_EXPIRED')
            c.execute('UPDATE requests SET state=?,held=?,updated=?,metadata=? WHERE id=?',(state,0 if state=='CANCELLED' else row['held'],now,canonical(meta),row['id']))
        return {'recovered':len(rows),'automaticRetry':False}

    def revoke(self,c,p):
        fields(p,{'grantId','grant'},{'grantId'});gid=identifier(p['grantId'])
        row=c.execute('SELECT policy FROM grants WHERE id=?',(gid,)).fetchone()
        if row is None:
            policy=dict(grant_policy(p.get('grant'),time.time()))
            require(policy['id']==gid,'평가 승인 식별자가 맞지 않습니다.')
            c.execute('INSERT INTO grants VALUES(?,?)',(gid,canonical(policy)))
        else:policy=json.loads(row[0])
        if 'revokedAt' not in policy:
            policy['revokedAt']=time.time()
            c.execute('UPDATE grants SET policy=? WHERE id=?',(canonical(policy),gid))
            rows=c.execute("SELECT * FROM requests WHERE grant_id=? AND state IN ('RESERVED','DISPATCHED')",(gid,)).fetchall()
            for request in rows:
                unstarted=request['state']=='RESERVED';state='CANCELLED' if unstarted else 'DISPATCHED'
                meta=json.loads(request['metadata']);meta.update(settlementState=state,analysisState='REJECTED',failureReason=meta.get('failureReason') or 'GRANT_REVOKED')
                c.execute('UPDATE requests SET state=?,held=?,updated=?,metadata=? WHERE id=?',(state,0 if unstarted else request['held'],policy['revokedAt'],canonical(meta),request['id']))
        return {'grantId':gid,'revoked':True,'revokedAt':policy['revokedAt']}

    def note(self,c,p):
        fields(p,{'requestId','owner','attemptId','analysisState','reason'},{'requestId','owner','attemptId','analysisState','reason'})
        row=self.row(c,p)
        require(row['owner']==identifier(p['owner']) and row['attempt']==identifier(p['attemptId']) and row['state']=='SETTLED','오래된 AI 분석 기록입니다.','STALE')
        policy=json.loads(c.execute('SELECT policy FROM grants WHERE id=?',(row['grant_id'],)).fetchone()[0])
        require(p['analysisState']=='REJECTED' or not self.model_mismatch(c,row['grant_id']),'모델 정책 위반으로 중단된 평가 결과는 적용할 수 없습니다.','MODEL_POLICY_BLOCKED')
        if 'revokedAt' in policy:
            require(p['analysisState']=='REJECTED','취소된 평가 승인의 분석 결과는 적용할 수 없습니다.','GRANT_REVOKED')
            p={**p,'reason':'GRANT_REVOKED'}
        require(p['analysisState'] in {'PLANNING','NEEDS_REVIEW','BLOCKED','REJECTED'} and (p['reason'] is None or p['reason'] in {'INVALID_PROPOSAL','PROPOSAL_COST_UNCONFIRMED','PROPOSAL_FAILED','PROPOSAL_CANCELLED','LEDGER_UNCONFIRMED','GRANT_REVOKED'}),'분석 상태를 확인해 주세요.')
        metadata=json.loads(row['metadata'])
        require((p['analysisState']=='REJECTED')==(p['reason'] is not None),'분석 상태와 실패 사유가 맞지 않습니다.')
        previous=metadata.get('analysisState')
        if previous:
            if previous==p['analysisState'] and metadata.get('failureReason')==p['reason']:return self.public(row)
            require(previous!='REJECTED' and p['analysisState']=='REJECTED','확정된 분석 상태를 바꿀 수 없습니다.','ANALYSIS_CONFLICT')
        if p['analysisState']!='REJECTED':require(metadata.get('failureReason') is None,'적용할 수 없는 응답을 정상 분석으로 바꿀 수 없습니다.','ANALYSIS_CONFLICT')
        metadata.update(analysisState=p['analysisState'],failureReason=p['reason'])
        c.execute('UPDATE requests SET metadata=?,updated=? WHERE id=?',(canonical(metadata),time.time(),row['id']))
        return self.public(self.row(c,p))

    def lookup(self,c,p):
        fields(p,{'requestId'},{'requestId'})
        row=c.execute('SELECT * FROM requests WHERE id=?',(identifier(p['requestId']),)).fetchone()
        return self.public(row) if row else {'found':False}

    def status(self,c,p):
        fields(p,set())
        rows=c.execute('SELECT * FROM requests ORDER BY created DESC LIMIT 100').fetchall()
        return {'heldMicroUsd':c.execute('SELECT coalesce(sum(held),0) FROM requests').fetchone()[0], 'requests':[self.public(row) for row in rows],
                'revokedApprovals':[g['id'] for g in c.execute('SELECT id,policy FROM grants') if 'revokedAt' in json.loads(g['policy'])],
                'modelBlockedApprovals':sorted({r['grant_id'] for r in c.execute('SELECT grant_id,metadata FROM requests') if json.loads(r['metadata']).get('modelPolicyState')=='MISMATCH'}),
                'actualBilling':'UNKNOWN','policy':'DISPATCHED_RESERVATIONS_NOT_REFUNDED_ON_TIMEOUT','automaticRetry':False}
