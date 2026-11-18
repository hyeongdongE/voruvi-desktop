"""Voruvi's deterministic Problem-to-Tool slice, inside the existing desktop engine.

Only a declared CSV recipe is supported. No model, arbitrary code, external paths,
network or automatic repair. Definitions and approved results have an own SQLite DB.
"""
import base64
import csv
import hashlib
import io
import json
import re
import sqlite3
import time
import uuid
import threading
import weakref
import math
from contextlib import contextmanager
from pathlib import Path

from .importing import parse_source
from .model import ToolError, require, canonical
from .factory_verify import verify_csv, totals
from .problem import understand, capabilities, validate_plan, CAPABILITY_IDS

MAX_TOTAL = 1536 * 1024
MAX_FILE = 512 * 1024
RECEIPT_DAYS = 90
RECEIPT_MAX_COUNT = 2000
RECEIPT_MAX_BYTES = 8 * 1024 * 1024
APP_ID = 0x56524158
SCHEMA = [
    'CREATE TABLE tools(id TEXT PRIMARY KEY, version INTEGER NOT NULL, definition TEXT NOT NULL, uses INTEGER NOT NULL, created TEXT NOT NULL, deleted INTEGER NOT NULL DEFAULT 0, epoch INTEGER NOT NULL DEFAULT 1)',
    'CREATE TABLE versions(tool_id TEXT NOT NULL REFERENCES tools(id), version INTEGER NOT NULL, definition TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(tool_id,version))',
    'CREATE TABLE runs(id TEXT PRIMARY KEY, tool_id TEXT NOT NULL REFERENCES tools(id), version INTEGER NOT NULL, metadata TEXT NOT NULL, output BLOB NOT NULL)',
    'CREATE TABLE operations(id TEXT PRIMARY KEY, digest TEXT NOT NULL, result TEXT NOT NULL)',
    'CREATE TABLE faults(id TEXT PRIMARY KEY, tool_id TEXT NOT NULL REFERENCES tools(id), version INTEGER NOT NULL, created TEXT NOT NULL, code TEXT NOT NULL)',
]
V2_SCHEMA = list(SCHEMA)
SCHEMA.append('CREATE TABLE receipt_clock(id TEXT PRIMARY KEY REFERENCES operations(id) ON DELETE CASCADE, created REAL NOT NULL, kind TEXT NOT NULL)')
V1_SCHEMA = [SCHEMA[0].replace(', deleted INTEGER NOT NULL DEFAULT 0, epoch INTEGER NOT NULL DEFAULT 1',''), *SCHEMA[1:4]]
V1_TRASH_SCHEMA = [SCHEMA[0].replace(', epoch INTEGER NOT NULL DEFAULT 1',''), *SCHEMA[1:4]]
EXPECTED = {'tools':['id','version','definition','uses','created','deleted','epoch'],
            'versions':['tool_id','version','definition','created'],
            'runs':['id','tool_id','version','metadata','output'],
            'operations':['id','digest','result'], 'faults':['id','tool_id','version','created','code'],
            'receipt_clock':['id','created','kind']}


def object_keys(value, allowed, required=()):
    require(type(value) is dict and not set(value)-set(allowed) and not set(required)-set(value), '입력 형식을 확인해 주세요.')


def text(value, limit=2000):
    require(type(value) is str and 0 < len(value.strip()) <= limit and '\0' not in value, '입력 길이와 내용을 확인해 주세요.')
    return value


def identifier(value):
    require(type(value) is str and re.fullmatch(r'[a-f0-9]{32}', value), '도구 또는 실행을 다시 선택해 주세요.')
    return value


def version(value):
    require(type(value) is int and 0 < value <= 10000, '도구 버전을 확인해 주세요.')
    return value


def stamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf8')).hexdigest()


def analyze(value):
    return understand(text(value))


def problem_contract(value,supported=True):
    return {'supported': bool(supported), 'state':'PLANNING' if supported else 'BLOCKED',
            'problem':value, 'label':'CSV 합치기와 중복 정리',
            'method':'지원 작업 규칙으로 분석', 'level':2 if supported else 4,
            'inputs':'사용자가 선택한 CSV 파일', 'output':'원본을 바꾸지 않은 새 CSV 파일',
            'repeatable':True,'success':['행 수와 제거 건수 일치','남긴 값 보존','정확한 합계 일치'],
            'exceptions':['열 또는 자료형 변경','같은 키의 다른 값','손상 파일','저장 충돌'],
            'permissions':{'read':'이번에 직접 선택한 파일만','write':'새 결과 파일과 이 기기의 도구 기록','modifyInputs':False,'network':False,'process':False,'secrets':False},
            'location':'이 PC','aiCalls':0,'cost':{'modelRequests':0,'supplierBill':'NOT_APPLICABLE','currency':None},
            'confirmation':'중복 기준과 결과를 확인하고 등록 또는 실행을 승인해 주세요.' if supported else '현재 CSV 합치기와 중복 제거만 지원합니다. 다른 동작을 함께 요청하지 말고 원하는 작업을 나누어 주세요.'}


def validate_recipe(d):
    object_keys(d,{'format','name','description','request','inputSchema','outputSchema','execution','capabilities','rules','permissions','verification','aiCalls','planning'}, {'format','name','request','execution','capabilities','rules','permissions','inputSchema','outputSchema'})
    require(d['format']==1 and d['execution']=='LOCAL_DECLARATIVE' and d['capabilities']==['csv.read','rows.map','rows.merge','rows.deduplicate','csv.verify','new-file.save'],'지원하지 않는 도구 정의입니다.')
    text(d['name'],80);text(d['request'])
    rules=d['rules'];object_keys(rules,{'columns','types','keys','conflict','mapping','rowOrder','blankKeys'},{'columns','types','keys','conflict','mapping','rowOrder'})
    columns=rules['columns'];keys=rules['keys'];types=rules['types']
    require(type(columns) is list and 1<=len(columns)<=40 and all(type(n) is str and 0<len(n)<=80 for n in columns) and len(set(columns))==len(columns),'도구의 열 정의를 확인해 주세요.')
    require(type(keys) is list and 1<=len(keys)<=len(columns) and all(type(n) is str for n in keys) and len(set(keys))==len(keys) and set(keys)<=set(columns),'도구의 중복 기준을 확인해 주세요.')
    require(type(types) is dict and set(types)==set(columns) and all(t in {'text','longtext','number','boolean','date','choice','attachment'} for t in types.values()),'도구의 자료형을 확인해 주세요.')
    require(rules['conflict']=='BLOCK' and rules['mapping']=='explicit-per-run' and rules['rowOrder']=='first-occurrence','지원하지 않는 처리 규칙입니다.')
    require(d['inputSchema']=={'format':'CSV','maxFiles':8,'maxRows':5000,'columns':columns,'types':types} and d['outputSchema']=={'format':'CSV UTF-8 BOM','columns':columns},'도구의 입출력 정의를 확인해 주세요.')
    require(d['permissions']==problem_contract('saved')['permissions'] and d.get('aiCalls')==0,'이 도구의 실행 권한을 확인해 주세요.')
    if 'planning' in d:
        planning=d['planning'];object_keys(planning,{'problemId','source','capabilities','requestedKeys','blankKeyPolicy','acceptedScope'},{'problemId','source','capabilities','requestedKeys','blankKeyPolicy'})
        if 'acceptedScope' in planning:require(planning['acceptedScope']=='CSV_MERGE_EXACT_DEDUP_ONLY','사용자가 확인한 처리 범위가 맞지 않습니다.')
        identifier(planning['problemId']);validate_plan(planning['capabilities'])
        require(planning['source'] in {'DETERMINISTIC','PROVIDER_PROPOSAL','USER_RULE_EDIT'},'도구 구성 출처를 확인해 주세요.')
        requested_keys=planning['requestedKeys']
        require(type(requested_keys) is list and (requested_keys==[] or requested_keys==keys),'요청한 중복 기준이 도구 규칙과 다릅니다.')
        require(planning['blankKeyPolicy']==('BLOCK' if requested_keys else 'EXACT_ROW_VALUES'),'빈 기준 처리 방식을 확인해 주세요.')
        require(rules.get('blankKeys')==planning['blankKeyPolicy'],'구성과 실행 규칙의 빈 기준 처리 방식이 다릅니다.')
    return d


class ToolFactory:
    def __init__(self, root):
        # Reuse the desktop's reparse/hardlink checks; no default Brain/Session DB access.
        from desktop_engine.service import _safe_path
        self.safe = _safe_path
        self.root = self.safe(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.path = self.root / 'factory.sqlite3'
        self.pending = {}
        self.pending_lock = threading.RLock()
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE')
            migrated=False
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
            if not tables:
                for statement in SCHEMA:c.execute(statement)
                c.execute(f'PRAGMA application_id={APP_ID}');c.execute('PRAGMA user_version=3')
            elif self._legacy_schema(c,V1_SCHEMA) or self._legacy_schema(c,V1_TRASH_SCHEMA):
                migrated=True
                columns=[r[1] for r in c.execute('PRAGMA table_info(tools)')]
                if 'deleted' not in columns:c.execute('ALTER TABLE tools ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0')
                c.execute('ALTER TABLE tools ADD COLUMN epoch INTEGER NOT NULL DEFAULT 1')
                c.execute(V2_SCHEMA[-1]);c.execute(SCHEMA[-1]);c.execute('PRAGMA user_version=3')
            elif self._legacy_schema(c,V2_SCHEMA,2):
                migrated=True
                c.execute(SCHEMA[-1]);c.execute('PRAGMA user_version=3')
            self._schema(c)
            self._maintain_receipts(c,backfill=migrated)
            c.commit()

    def _legacy_schema(self,c,statements,schema_version=1):
        if c.execute('PRAGMA application_id').fetchone()[0]!=APP_ID or c.execute('PRAGMA user_version').fetchone()[0]!=schema_version:return False
        rows=c.execute("SELECT name,type,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
        expected={sql.split('(')[0].split()[-1]:' '.join(sql.split()) for sql in statements}
        return len(rows)==len(statements) and all(r['type']=='table' and r['name'] in expected and ' '.join(r['sql'].split())==expected[r['name']] for r in rows)

    def _schema(self,c):
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        require(tables==set(EXPECTED) and c.execute('PRAGMA application_id').fetchone()[0]==APP_ID and c.execute('PRAGMA user_version').fetchone()[0]==3, '다른 저장소 형식입니다. 기존 자료는 변경하지 않았습니다.','FOREIGN_DATABASE')
        for name,columns in EXPECTED.items():
            require([r[1] for r in c.execute('PRAGMA table_info('+name+')')]==columns, '도구 저장소 구조가 바뀌었습니다. 기존 자료는 보존했습니다.','FOREIGN_DATABASE')

    @contextmanager
    def connection(self):
        for suffix in ['', '-journal','-wal','-shm']:self.safe(str(self.path)+suffix)
        c=sqlite3.connect(self.path,timeout=5)
        c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA secure_delete=ON')
        try:yield c
        except BaseException:c.rollback();raise
        finally:c.close()

    def action(self, action, payload):
        require(type(payload) is dict, '요청 형식을 확인해 주세요.')
        handlers={'analyze':self.analyze,'clarify':self.clarify,'capabilities':lambda p: {'capabilities':capabilities()},'inspect':self.inspect,'preview':self.preview,'confirm':self.confirm,'receipt':self.receipt,'cancel':self.cancel,'status':self.status,'output':self.output,'restore':self.restore,'delete':self.delete,'recover':self.recover,'purge':self.purge}
        require(action in handlers, '지원하지 않는 도구 작업입니다.','UNSUPPORTED')
        try:return handlers[action](payload)
        except ToolError as error:
            if action=='preview' and type(payload.get('toolId')) is str and re.fullmatch(r'[a-f0-9]{32}',payload['toolId']):self._record_failure(payload['toolId'],error.code)
            raise

    def _record_failure(self,tool_id,code):
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c)
            t=c.execute('SELECT version FROM tools WHERE id=? AND deleted=0',(tool_id,)).fetchone()
            if t and c.execute('SELECT count(*) FROM faults').fetchone()[0]<500:
                c.execute('INSERT INTO faults VALUES(?,?,?,?,?)',(uuid.uuid4().hex,tool_id,t['version'],stamp(),code if code in {'SCHEMA_CHANGED','KEY_CONFLICT','VERIFICATION_FAILED','STALE','BLOCKED','INVALID_INPUT'} else 'INVALID_INPUT'))
            c.commit()

    def analyze(self,p):
        object_keys(p,{'text','context','proposal','providerEvidence'},{'text'})
        problem=understand(p['text'],p.get('context'),p.get('proposal'))
        if 'providerEvidence' in p:
            usage=p['providerEvidence'];object_keys(usage,{'provider','providerDispatches','modelRequests','providerEstimatedUSD','supplierBill','scope','modelQuality'},{'provider','providerDispatches','modelRequests','providerEstimatedUSD','supplierBill','scope','modelQuality'})
            require(p.get('proposal') is not None and usage['provider']=='claude' and usage['providerDispatches']==1 and (usage['modelRequests']=='UNKNOWN' or type(usage['modelRequests']) is int and 0<=usage['modelRequests']<=12),'AI 사용량 출처를 확인해 주세요.')
            require(type(usage['providerEstimatedUSD']) in {int,float} and math.isfinite(usage['providerEstimatedUSD']) and 0<=usage['providerEstimatedUSD']<=1 and usage['supplierBill']=='UNKNOWN' and usage['scope']=='REQUEST_TEXT_AND_CAPABILITY_METADATA_ONLY' and usage['modelQuality']=='NOT_VALIDATED','AI 비용 근거를 확인해 주세요.')
            problem['providerEvidence']=usage;problem['cost']={'modelRequests':usage['modelRequests'],'providerEstimatedUSD':usage['providerEstimatedUSD'],'supplierBill':'UNKNOWN','currency':'USD'}
        token=uuid.uuid4().hex;problem['draftId']=token
        self._remember(token,{'kind':'problem','public':problem,'analysisProposal':p.get('proposal'),'context':p.get('context',{}),'providerEvidence':p.get('providerEvidence'),'toolId':None,'expires':time.time()+600})
        return problem

    def clarify(self,p):
        object_keys(p,{'draftId','context'},{'draftId','context'});identifier(p['draftId'])
        item=self.pending.get(p['draftId'])
        require(item and item.get('kind')=='problem' and item['expires']>time.time(),'분석이 만료됐습니다. 요청을 다시 확인해 주세요.','STALE')
        object_keys(p['context'],{'inputFormat','keys','deduplicate','planAccepted'})
        body={'text':item['public']['original_request'],'context':{**item['context'],**p['context']}}
        if item.get('analysisProposal') is not None:body['proposal']=item['analysisProposal']
        if item.get('providerEvidence') is not None:body['providerEvidence']=item['providerEvidence']
        return self.analyze(body)

    def _parse(self,inputs):
        require(type(inputs) is list and 1 <= len(inputs) <= 8, 'CSV 파일을 1~8개 선택해 주세요.')
        parts=[];size=0;rows=0
        for value in inputs:
            object_keys(value,{'name','data'},{'name','data'})
            name=text(value['name'],255)
            require('/' not in name and '\\' not in name and name.lower().endswith('.csv') and ':' not in name, 'CSV 파일 이름을 확인해 주세요.')
            encoded=text(value['data'],MAX_FILE*2)
            try:data=base64.b64decode(encoded,validate=True)
            except (ValueError,TypeError):raise ToolError('파일 내용을 읽지 못했습니다.') from None
            size+=len(data)
            require(0<len(data)<=MAX_FILE and size<=MAX_TOTAL,'파일당512KiB, 전체1.5MiB까지 지원합니다.')
            parsed=parse_source(name,data)
            values=parsed['original'];rows+=len(values)
            require(rows<=5000,'합쳐서5000행까지 지원합니다.')
            for row in [parsed['headers'],*values]:
                for cell in row:
                    stripped=cell.lstrip().lstrip('\ufeff').lstrip()
                    require(not stripped.startswith(('=','+','@')) and not (stripped.startswith('-') and not re.fullmatch(r'-\d+(?:\.\d+)?',stripped)), '스프레드시트 수식으로 실행될 수 있는 셀이 있습니다. 값을 확인한 사본을 사용해 주세요.')
            parts.append({'name':name,'headers':parsed['headers'],'rows':values,'types':{f['label']:f['type'] for f in parsed['fields']},'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)})
        return parts

    def inspect(self,p):
        object_keys(p,{'inputs'},{'inputs'})
        return {'files':[{k:part[k] for k in ['name','headers','types','sha256','bytes']}|{'rows':len(part['rows'])} for part in self._parse(p['inputs'])]}

    def _tool(self,c,tool_id,deleted=False):
        record=c.execute('SELECT * FROM tools WHERE id=?',(identifier(tool_id),)).fetchone()
        require(record is not None,'도구가 없거나 삭제되었습니다.','STALE')
        require(bool(record['deleted']) is deleted,'도구가 휴지통에 있거나 상태가 바뀌었습니다.','STALE')
        validate_recipe(json.loads(record['definition']))
        return dict(record)

    def _present_tool(self,c,t):
        definition=json.loads(t['definition'])
        return {'id':t['id'],'version':t['version'],'epoch':t['epoch'],'uses':t['uses'],'created':t['created'],'definition':definition,
                'revisions':[{'version':r['version'],'created':r['created'],'name':json.loads(r['definition'])['name']} for r in c.execute('SELECT * FROM versions WHERE tool_id=? ORDER BY version DESC',(t['id'],))]}

    def _equivalent_verified_tool(self,definition):
        def signature(d):
            rules=dict(d['rules'])
            rules.setdefault('blankKeys','EXACT_ROW_VALUES' if rules['keys']==rules['columns'] else 'LEGACY_ALLOW_EMPTY')
            return {k:d[k] for k in ['inputSchema','outputSchema','execution','capabilities','permissions','verification','aiCalls']}|{'rules':rules}
        expected=signature(definition)
        with self.connection() as c:
            self._schema(c)
            for record in c.execute('SELECT * FROM tools WHERE deleted=0 ORDER BY created DESC,id'):
                candidate=json.loads(record['definition']);validate_recipe(candidate)
                if signature(candidate)!=expected:continue
                proof=c.execute('SELECT metadata,output FROM runs WHERE tool_id=? AND version=? ORDER BY rowid DESC LIMIT 1',(record['id'],record['version'])).fetchone()
                if not proof:continue
                metadata=json.loads(proof['metadata']);checks=metadata.get('checks',[])
                if metadata.get('state')=='COMPLETED' and checks and all(check.get('passed') is True for check in checks) and metadata.get('evidence',{}).get('recipeDigest')==digest(candidate) and metadata['evidence'].get('outputSha256')==hashlib.sha256(proof['output']).hexdigest():return dict(record)

    def _drop(self,token):
        with self.pending_lock:
            item=self.pending.pop(token,None)
            if item and item.get('timer'):item['timer'].cancel()

    def _remember(self,token,item):
        with self.pending_lock:
            for key,value in list(self.pending.items()):
                if value['expires']<=time.time():self._drop(key)
            while len(self.pending)>=4:self._drop(next(iter(self.pending)))
            def expire(ref=weakref.ref(self),key=token):
                instance=ref()
                if instance:instance._drop(key)
            timer=threading.Timer(600,expire);timer.daemon=True
            item['timer']=timer;self.pending[token]=item;timer.start()

    def preview(self,p):
        started=time.perf_counter()
        object_keys(p,{'text','inputs','toolId','version','epoch','keys','mappings','name','update','draftId'},{'inputs'})
        updating=p.get('update',False)
        require(type(updating) is bool,'변경 요청을 확인해 주세요.')
        previous=None
        if p.get('toolId'):
            with self.connection() as c:
                self._schema(c);previous=self._tool(c,p['toolId'])
                require(version(p.get('version'))==previous['version'],'도구 버전이 바뀌었습니다. 다시 열어 주세요.','STALE')
                if 'epoch' in p:require(type(p['epoch']) is int and p['epoch']==previous['epoch'],'도구 상태가 바뀌었습니다. 다시 열어 주세요.','STALE')
            definition=json.loads(previous['definition'])
            require(updating or 'draftId' not in p and ('text' not in p or p['text']==definition['request']),'새 요청은 규칙 변경으로 따로 확인해 주세요. 기존 도구에 임의로 붙이지 않았습니다.','NEEDS_REVIEW')
            requested=p.get('text',definition['request'])
        else:
            require(not updating,'변경할 도구를 선택해 주세요.')
            requested=p.get('text')
            definition=None
        if p.get('draftId'):
            identifier(p['draftId']);draft=self.pending.get(p['draftId'])
            require(draft is not None and draft.get('kind')=='problem' and draft['expires']>time.time(),'문제 분석이 만료됐습니다. 요청을 다시 확인해 주세요.','STALE')
            problem=draft['public'];require(requested==problem['original_request'],'분석한 요청이 바뀌었습니다.','STALE')
        else:problem=analyze(requested) if previous is None or updating and 'text' in p else problem_contract(requested)
        require(problem['supported'] and not problem.get('clarification_required'),problem['confirmation'],'BLOCKED')
        parts=self._parse(p['inputs'])
        requirements=problem.get('processing_requirements',{})
        require(len(parts)==1 or requirements.get('merge',True),'여러 파일을 합치는 조건이 요청에 없습니다. 합치기도 필요한지 확인해 주세요.','NEEDS_REVIEW')
        columns=definition['rules']['columns'] if definition else parts[0]['headers']
        types=definition['rules']['types'] if definition else parts[0]['types']
        mappings=p.get('mappings',[{} for _ in parts])
        require(type(mappings) is list and len(mappings)==len(parts),'파일별 열 연결을 확인해 주세요.')
        for part,mapping in zip(parts,mappings):
            require(type(mapping) is dict and len(mapping)<=40 and not set(mapping)-set(columns),'열 연결을 확인해 주세요.')
            names=[mapping.get(col,col) for col in columns]
            require(all(type(n) is str for n in names) and len(names)==len(part['headers']) and set(names)==set(part['headers']),'열 이름이 바뀌거나 누락됐습니다. 각 열을 연결해 주세요.','SCHEMA_CHANGED')
            for col,name in zip(columns,names):
                current=part['types'][name]
                # Empty-only columns may be text even for a prior number schema.
                empty=all(row[part['headers'].index(name)]=='' for row in part['rows'])
                require(current==types[col] or empty,'자료형이 바뀌었습니다. 현재 값과 규칙을 확인해 주세요.','SCHEMA_CHANGED')
            positions=[part['headers'].index(n) for n in names]
            part['rows']=[[r[i] for i in positions] for r in part['rows']]
        requested_keys=requirements.get('keys',[])
        if requested_keys and (not previous or 'text' in p):
            require(set(requested_keys)<=set(columns),'요청한 중복 기준 열이 없습니다. 임의의 다른 열로 바꾸지 않았습니다.','SCHEMA_CHANGED')
            require('keys' not in p or p['keys']==requested_keys,'요청한 중복 기준과 선택한 기준이 다릅니다.','KEY_REQUIREMENT_CONFLICT')
        keys=p.get('keys',requested_keys or (definition['rules']['keys'] if definition else columns))
        require(type(keys) is list and 1<=len(keys)<=len(columns) and all(type(k) is str for k in keys) and len(set(keys))==len(keys) and set(keys)<=set(columns),'중복 기준을 하나 이상 선택해 주세요.')
        name=text(p.get('name',definition['name'] if definition else problem['label']),80)
        if previous and not updating:
            require(keys==definition['rules']['keys'] and name==definition['name'],'규칙을 바꾸려면 변경 미리보기를 선택해 주세요.')
        rules={'columns':columns,'types':types,'keys':keys,'conflict':'BLOCK','mapping':'explicit-per-run','rowOrder':'first-occurrence'}
        planning=definition.get('planning') if definition else None
        if not previous or updating:
            explicit=keys if requested_keys or keys!=columns else []
            planning={'problemId':problem.get('problem_id',digest({'request':requested,'keys':keys})[:32]),'source':'USER_RULE_EDIT' if updating else problem.get('confidence',{}).get('source','DETERMINISTIC'),
                      'capabilities':[{'id':i,'version':1} for i in CAPABILITY_IDS],'requestedKeys':explicit,'blankKeyPolicy':'BLOCK' if explicit else 'EXACT_ROW_VALUES'}
            if problem.get('accepted_scope'):planning['acceptedScope']=problem['accepted_scope']
        definition={'format':1,'name':name,'description':'선택한 CSV를 합쳐 지정한 기준의 같은 행을 하나만 남깁니다.','request':requested,
                    'inputSchema':{'format':'CSV','maxFiles':8,'maxRows':5000,'columns':columns,'types':types},
                    'outputSchema':{'format':'CSV UTF-8 BOM','columns':columns},'execution':'LOCAL_DECLARATIVE',
                    'capabilities':['csv.read','rows.map','rows.merge','rows.deduplicate','csv.verify','new-file.save'],
                    'rules':rules,'permissions':problem['permissions'],'verification':['row-count','original-values','decimal-totals'],'aiCalls':0}
        if planning:definition['planning']=planning;rules['blankKeys']=planning['blankKeyPolicy']
        reused=None
        if previous is None and p.get('draftId') and p.get('name',problem['label'])==problem['label']:
            reused=self._equivalent_verified_tool(definition)
            if reused:previous=reused;definition=json.loads(reused['definition']);rules=definition['rules'];planning=definition.get('planning')
        merged=[];seen={};positions=[columns.index(k) for k in keys]
        for part in parts:
            for row in part['rows']:
                key=tuple(row[i] for i in positions)
                require(not planning or planning['blankKeyPolicy']!='BLOCK' or all(cell.strip() for cell in key),'지정한 중복 기준이 비어 있는 행이 있습니다. 자료를 확인해 주세요.','MISSING_KEY')
                require(key not in seen or seen[key]==row,'같은 중복 기준에 다른 값이 있습니다. 어떤 값을 남길지 임의로 결정하지 않았습니다.','KEY_CONFLICT')
                if key not in seen:seen[key]=row;merged.append(row)
        stream=io.StringIO(newline='');writer=csv.writer(stream);writer.writerow(columns);writer.writerows(merged)
        output=stream.getvalue().encode('utf-8-sig')
        try:verified=verify_csv(parts,rules,output)
        except ArithmeticError:raise ToolError('숫자 정밀도 범위를 확인해 주세요.') from None
        require(verified['passed'],'결과가 독립 검사 기준을 통과하지 못했습니다.','VERIFICATION_FAILED')
        token=uuid.uuid4().hex
        elapsed=round((time.perf_counter()-started)*1000,3)
        public={'token':token,'state':'AWAITING_APPROVAL','problem':problem,'definition':definition,'summary':verified['summary'],'checks':verified['checks'],
                'requestPlanning':{'problemId':problem.get('problem_id'),'source':problem.get('confidence',{}).get('source','DETERMINISTIC'),'acceptedScope':problem.get('accepted_scope'),'originalRequest':requested},
                'totals':verified['totals'],'sample':merged[:8],'columns':columns,'inputs':[{k:v for k,v in part.items() if k not in {'rows','types'}} for part in parts],
                'executionKind':'UPDATE' if updating else 'REUSE' if previous else 'CREATE',
                'costs':{'creation':problem.get('cost',{'modelRequests':0}) if not previous or p.get('draftId') else {'modelRequests':0},'verification':{'modelRequests':0},'repair':{'modelRequests':0,'status':'NOT_EXERCISED'},'execution':{'modelRequests':0,'localMs':elapsed},'aiExecution':{'modelRequests':0,'status':'NOT_RUN'},'maintenance':{'supplierBill':'UNKNOWN'}},
                'evidence':{'verifier':'factory_verify.v1','recipeDigest':digest(definition),'outputSha256':hashlib.sha256(output).hexdigest(),'testedVersion':(previous['version']+1 if updating else previous['version']) if previous else 1,'notRun':['실제 모델 자연어 해석','사진 이름 변경','거래 자동 분류'],'limitations':['CSV만 지원','다른 값의 키 충돌은 차단','외부 전송 없음']}}
        validate_recipe(definition)
        if reused:public['reusedExistingTool']={'id':reused['id'],'name':definition['name'],'version':reused['version']}
        self._remember(token,{'public':public,'parts':parts,'definition':definition,'bytes':output,'toolId':previous['id'] if previous else None,'version':previous['version'] if previous else None,'epoch':previous['epoch'] if previous else None,'update':updating,'expires':time.time()+600})
        return public

    def _operation(self,c,p,kind='confirm'):
        value=text(p['requestId'],100)
        require(re.fullmatch(r'[\w-]+',value),'요청 번호를 확인해 주세요.')
        old=c.execute('SELECT o.*,r.created AS receipt_created,r.kind AS receipt_kind FROM operations o LEFT JOIN receipt_clock r ON r.id=o.id WHERE o.id=?',(value,)).fetchone()
        if old:
            created=old['receipt_created'];now=time.time()
            require(type(created) in {int,float} and math.isfinite(created) and now-RECEIPT_DAYS*86400<=created<=now+300 and old['receipt_kind'] in {'LEGACY','confirm','restore','delete','recover','purge'},'승인 영수증의 보관 기간이나 상태를 확인할 수 없습니다. 현재 상태에서 다시 확인해 주세요.','STALE')
            legacy=kind=='confirm' and set(p)=={'token','requestId','approved'} or kind=='restore' and set(p)=={'toolId','version','target','requestId','approved'}
            require(old['digest']==digest({'action':kind,'body':p}) or legacy and old['digest']==digest(p),'같은 요청 번호의 내용이 달라졌습니다.','OPERATION_CONFLICT')
            return json.loads(old['result'])

    def _clock_legacy(self,c):
        # Old receipts have no trustworthy timestamp: start their age at migration,
        # never infer that an old user result is disposable.
        c.execute("INSERT OR IGNORE INTO receipt_clock SELECT id,?,'LEGACY' FROM operations",(time.time(),))

    def _maintain_receipts(self,c,reserve_count=0,reserve_bytes=0,backfill=False):
        # Apply the count bound in SQLite before backfilling historical clocks or
        # materializing rows. beta.45 visibility receipts could be unbounded.
        if not backfill:
            c.execute("DELETE FROM operations WHERE id IN (SELECT id FROM receipt_clock WHERE typeof(created) NOT IN ('integer','real') OR created<=0 OR created>? OR kind NOT IN ('LEGACY','confirm','restore','delete','recover','purge'))",(time.time()+300,))
            c.execute('DELETE FROM operations WHERE id NOT IN (SELECT id FROM receipt_clock)')
        c.execute('DELETE FROM receipt_clock WHERE id NOT IN (SELECT id FROM operations)')
        maximum=max(0,RECEIPT_MAX_COUNT-reserve_count)
        c.execute('DELETE FROM operations WHERE id NOT IN (SELECT o.id FROM operations o LEFT JOIN receipt_clock r ON r.id=o.id ORDER BY coalesce(r.created,?) DESC,o.rowid DESC LIMIT ?)',(time.time(),maximum))
        if backfill:self._clock_legacy(c)
        c.execute('DELETE FROM operations WHERE id IN (SELECT id FROM receipt_clock WHERE created<?)',(time.time()-RECEIPT_DAYS*86400,))
        rows=c.execute('SELECT o.id,length(CAST(o.result AS BLOB)) AS bytes FROM operations o JOIN receipt_clock r ON r.id=o.id ORDER BY r.created DESC,o.rowid DESC LIMIT ?',(maximum,)).fetchall()
        count=reserve_count;size=reserve_bytes
        for row in rows:
            count+=1;size+=row['bytes']
            if count>RECEIPT_MAX_COUNT or size>RECEIPT_MAX_BYTES:c.execute('DELETE FROM operations WHERE id=?',(row['id'],))

    def _record_receipt(self,c,p,kind,result):
        value=canonical(result);size=len(value.encode('utf8'))
        require(size<=RECEIPT_MAX_BYTES,'승인 결과 기록이 보관 한도를 초과했습니다. 결과를 확정하지 않았습니다.')
        self._maintain_receipts(c,1,size)
        c.execute('INSERT INTO operations VALUES(?,?,?)',(p['requestId'],digest({'action':kind,'body':p}),value))
        c.execute('INSERT INTO receipt_clock VALUES(?,?,?)',(p['requestId'],time.time(),kind))

    def _insert_run(self,c,run,output):
        c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(run['id'],run['tool']['id'],run['tool']['version'],canonical({k:v for k,v in run.items() if k!='tool'}),output))

    def receipt(self,p):
        object_keys(p,{'token','requestId','approved'},{'token','requestId','approved'})
        require(p['approved'] is True,'승인 요청을 확인해 주세요.');identifier(p['token'])
        with self.connection() as c:
            self._schema(c);old=self._operation(c,p)
            return {'found':False} if old is None else {'found':True,'result':old}

    def confirm(self,p):
        object_keys(p,{'token','requestId','approved'},{'token','requestId','approved'})
        require(p['approved'] is True,'결과와 권한을 확인한 승인이 필요합니다.')
        identifier(p['token'])
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c)
            old=self._operation(c,p)
            if old is not None:return old
            item=self.pending.get(p['token'])
            require(item is not None and item.get('kind')!='problem' and not item.get('committed') and item['expires']>time.time(),'미리보기가 만료됐거나 이미 적용됐습니다. 파일을 다시 선택해 주세요.','STALE')
            require(verify_csv(item['parts'],item['definition']['rules'],item['bytes'])['passed'],'결과 검사를 다시 확인해 주세요.','VERIFICATION_FAILED')
            rows=c.execute('SELECT count(*),coalesce(sum(length(output)),0) FROM runs').fetchone()
            require(rows[0]<500 and rows[1]+len(item['bytes'])<=64*1024*1024,'결과 보관 한도입니다. 필요 없는 도구와 결과를 지운 뒤 다시 실행해 주세요.')
            if item['toolId']:
                t=self._tool(c,item['toolId'])
                require(t['version']==item['version'],'도구 버전이 바뀌었습니다. 다시 미리보세요.','STALE')
                require(t['epoch']==item['epoch'],'도구 상태가 바뀌었습니다. 다시 미리보세요.','STALE')
                if item['update']:
                    require(t['version']<100,'버전 보관 한도입니다. 새 도구로 등록해 주세요.')
                    t['version']+=1;t['definition']=canonical(item['definition'])
                    t['epoch']+=1
                    c.execute('INSERT INTO versions VALUES(?,?,?,?)',(t['id'],t['version'],t['definition'],stamp()))
            else:
                require(c.execute('SELECT count(*) FROM tools').fetchone()[0]<100,'도구는100개까지 보관합니다.')
                t={'id':uuid.uuid4().hex,'version':1,'epoch':1,'definition':canonical(item['definition']),'uses':0,'created':stamp()}
                c.execute('INSERT INTO tools(id,version,definition,uses,created) VALUES(:id,:version,:definition,:uses,:created)',t)
                c.execute('INSERT INTO versions VALUES(?,?,?,?)',(t['id'],1,t['definition'],stamp()))
            t['uses']+=1
            c.execute('UPDATE tools SET version=?,definition=?,uses=?,epoch=? WHERE id=?',(t['version'],t['definition'],t['uses'],t['epoch'],t['id']))
            tool=self._present_tool(c,t)
            run={k:v for k,v in item['public'].items() if k not in {'token','sample','columns','definition','problem'}}
            run.update(id=uuid.uuid4().hex,tool=tool,state='COMPLETED',created=stamp(),approved=True)
            self._insert_run(c,run,item['bytes'])
            self._record_receipt(c,p,'confirm',run)
            c.commit()
            self._drop(p['token'])
            return run

    def cancel(self,p):
        object_keys(p,{'token'},{'token'});identifier(p['token']);self._drop(p['token'])
        return {'state':'CANCELLED'}

    def status(self,p):
        object_keys(p,{})
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c);self._maintain_receipts(c)
            tools=[self._present_tool(c,dict(r)) for r in c.execute('SELECT * FROM tools WHERE deleted=0 ORDER BY created DESC')]
            trash=[self._present_tool(c,dict(r)) for r in c.execute('SELECT * FROM tools WHERE deleted=1 ORDER BY created DESC')]
            runs=[]
            for record in c.execute('SELECT runs.* FROM runs JOIN tools ON tools.id=runs.tool_id WHERE tools.deleted=0 ORDER BY runs.rowid DESC'):
                metadata=json.loads(record['metadata'])
                if hashlib.sha256(record['output']).hexdigest()!=metadata['evidence']['outputSha256']:
                    metadata.update(state='INCONCLUSIVE',checks=[],error='보관 결과가 변경됐습니다. 검증된 결과로 사용하지 마세요.')
                metadata['toolId']=record['tool_id'];metadata['version']=record['version'];runs.append(metadata)
            faults=[dict(r) for r in c.execute('SELECT faults.* FROM faults JOIN tools ON tools.id=faults.tool_id WHERE tools.deleted=0 ORDER BY faults.rowid DESC')]
            receipts=c.execute('SELECT count(*),coalesce(sum(length(CAST(result AS BLOB))),0) FROM operations').fetchone()
            retention={'days':RECEIPT_DAYS,'maxReceipts':RECEIPT_MAX_COUNT,'maxReceiptBytes':RECEIPT_MAX_BYTES,'receipts':receipts[0],'receiptBytes':receipts[1],'scope':'COMMITTED_OPERATION_RECEIPTS_ONLY','importantResults':'PRESERVED','expiredReplay':'STALE_REQUEST_REJECTED'}
            c.commit()
        reuse=[r for r in runs if r.get('executionKind')=='REUSE']
        free=sum(all(r.get('costs',{}).get(k,{}).get('modelRequests')==0 for k in ['creation','verification','execution','aiExecution']) for r in reuse)
        metrics={'source':'STORED_APPROVED_RUNS_ONLY','observedRuns':len(runs),'problemParseSuccess':'NOT_MEASURED','capabilitySelectionAccuracy':'NOT_MEASURED','toolCompletionRate':'NOT_MEASURED','firstRunSuccess':'NOT_MEASURED','reuseSuccess':'NOT_MEASURED','recoverySuccess':'NOT_MEASURED','aiFreeReuse':{'numerator':free,'denominator':len(reuse),'rate':free/len(reuse) if reuse else 'NOT_MEASURED'},'limits':['승인 전·파일 선택 단계의 실패를 포함한 전체 시도 수는 기록하지 않습니다.','이전 버전의 실행 종류가 불명확한 기록은 재사용 비율에서 제외합니다.']}
        return {'tools':tools,'trash':trash,'runs':runs,'faults':faults,'retention':retention,'metrics':metrics,'states':['CREATED','ANALYZING','PLANNING','VERIFYING','AWAITING_APPROVAL','READY','RUNNING','COMPLETED','FAILED','BLOCKED','CANCELLED'],
                'generatedCode':False,'aiCalls':0,'storage':'도구의 요청과 규칙, 입력 파일명·해시, 승인한 결과를 이 기기에 보관합니다. 원본 경로와 원본 파일은 저장하지 않습니다. 삭제한 도구와 결과는 휴지통에서 복구할 수 있고, 영구 삭제를 따로 승인하면 이 앱에서 지웁니다.'}

    def output(self,p):
        object_keys(p,{'runId'},{'runId'});identifier(p['runId'])
        with self.connection() as c:
            self._schema(c);r=c.execute('SELECT * FROM runs WHERE id=?',(p['runId'],)).fetchone()
            require(r is not None,'저장할 실행 결과가 없습니다.')
            self._tool(c,r['tool_id'])
            metadata=json.loads(r['metadata'])
            require(hashlib.sha256(r['output']).hexdigest()==metadata['evidence']['outputSha256'],'보관 결과가 변경됐습니다. 저장을 중단했습니다.','INCONCLUSIVE')
            return {'data':base64.b64encode(r['output']).decode('ascii'),'sha256':metadata['evidence']['outputSha256'],'extension':'csv'}

    def restore(self,p):
        object_keys(p,{'toolId','version','epoch','target','requestId','approved'},{'toolId','version','target','requestId','approved'})
        require(p['approved'] is True,'이전 규칙 복원을 승인해 주세요.')
        version(p['version']);version(p['target'])
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c)
            old=self._operation(c,p,'restore')
            if old is not None:return old
            t=self._tool(c,p['toolId']);require(t['version']==p['version'],'도구 버전이 바뀌었습니다.','STALE')
            if 'epoch' in p:require(type(p['epoch']) is int and p['epoch']==t['epoch'],'도구 상태가 바뀌었습니다.','STALE')
            target=c.execute('SELECT definition FROM versions WHERE tool_id=? AND version=?',(t['id'],p['target'])).fetchone()
            require(target is not None and p['target']<t['version'],'이전 버전을 선택해 주세요.')
            require(t['version']<100,'버전 보관 한도입니다. 새 도구로 등록해 주세요.')
            t['version']+=1;t['definition']=target['definition']
            t['epoch']+=1
            c.execute('UPDATE tools SET version=?,definition=?,epoch=? WHERE id=?',(t['version'],t['definition'],t['epoch'],t['id']))
            c.execute('INSERT INTO versions VALUES(?,?,?,?)',(t['id'],t['version'],t['definition'],stamp()))
            result=self._present_tool(c,t)
            self._record_receipt(c,p,'restore',result);c.commit();return result

    def delete(self,p):
        return self._visibility(p,'delete')

    def recover(self,p):
        return self._visibility(p,'recover')

    def _visibility(self,p,mode):
        object_keys(p,{'toolId','version','epoch','approved','requestId'},{'toolId','version','approved','requestId'});require(p['approved'] is True,'도구 변경을 승인해 주세요.')
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c)
            old=self._operation(c,p,mode)
            if old is not None:return old
            t=self._tool(c,p['toolId'],deleted=mode=='recover')
            require(t['version']==version(p['version']),'도구 버전이 바뀌었습니다.','STALE')
            require(type(p.get('epoch')) is int and p['epoch']==t['epoch'],'도구 상태가 바뀌었습니다. 다시 열어 주세요.','STALE')
            t['epoch']+=1
            c.execute('UPDATE tools SET deleted=?,epoch=? WHERE id=?',(1 if mode=='delete' else 0,t['epoch'],t['id']))
            result={'deleted':True,'recoverable':True,'toolId':t['id']} if mode=='delete' else self._present_tool(c,t)
            self._record_receipt(c,p,mode,result);c.commit()
        with self.pending_lock:
            for token,item in list(self.pending.items()):
                if item['toolId']==t['id']:self._drop(token)
        return result

    def purge(self,p):
        object_keys(p,{'toolId','version','epoch','approved','requestId'},{'toolId','version','approved','requestId'});require(p['approved'] is True,'영구 삭제는 복구할 수 없습니다. 승인 여부를 확인해 주세요.')
        with self.connection() as c:
            c.execute('BEGIN IMMEDIATE');self._schema(c)
            old=self._operation(c,p,'purge')
            if old is not None:return old
            t=self._tool(c,p['toolId'],deleted=True)
            require(t['version']==version(p['version']),'도구 버전이 바뀌었습니다.','STALE')
            require(type(p.get('epoch')) is int and p['epoch']==t['epoch'],'도구 상태가 바뀌었습니다. 다시 열어 주세요.','STALE')
            for table in ['faults','runs','versions']:c.execute('DELETE FROM '+table+' WHERE tool_id=?',(t['id'],))
            # Operation receipts may contain this tool's definition/result metadata.
            c.execute('DELETE FROM operations WHERE instr(result,?)>0',(t['id'],))
            c.execute('DELETE FROM tools WHERE id=?',(t['id'],))
            result={'purged':True,'toolId':t['id']}
            self._record_receipt(c,p,'purge',result);c.commit()
        return result
