"""Private, single-user desktop operations over the existing Knowledge Gateway.

The OS profile owns a distinct local ledger. It is not a Company Principal,
customer-managed source store, evidence authority, or execution sandbox.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import uuid

from knowledge import schema
from knowledge.bootstrap import initialize
from knowledge.gateway import Gateway
from knowledge.desktop_brain import DesktopBrain
from knowledge.ledger import Ledger
from knowledge.ingest import ingest, TEXT_SUFFIXES
from knowledge.errors import KnowledgeError
from web_control_plane.work_request import structure_request, WorkRequestNeedsCriteria

MAX_BYTES = 4 * 1024 * 1024
PROTECTION = dict(self_integrity="TAMPERED", task_373="BLOCKED", gate="DENY",
    credential_isolation="NOT_PROVEN", live_calls=0, independent_review="BLOCKED",
    full_t4="NOT_RUN", github_export="BLOCKED", push="BLOCKED")


class EngineError(ValueError):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code, self.status = code, status


def _object(params, allowed, required=()):
    if not isinstance(params, dict) or set(params) - set(allowed) or set(required) - set(params):
        raise EngineError("INVALID_INPUT", "요청 형식을 확인해 주세요.")


def _text(value, maximum=20000):
    if not isinstance(value, str) or len(value) > maximum or '\x00' in value:
        raise EngineError("INVALID_INPUT", "텍스트 형식을 확인해 주세요.")
    return value


def _workflow_reference(value, source_plan_id):
    keys={'version','sourcePlanId','contractHash','versions','grantId','provider','commands'}
    _object(value, keys, keys)
    if type(value['version']) is not int or value['version']!=1 or value['sourcePlanId']!=source_plan_id:
        raise EngineError('INVALID_INPUT','이전 작업의 참고정보를 확인하세요.')
    _text(value['sourcePlanId'],200)
    for key in ('contractHash','grantId'):
        if value[key] is not None and not _text(value[key],256):
            raise EngineError('INVALID_INPUT','이전 작업의 참고정보를 확인하세요.')
    if value['provider'] not in (None,'codex','claude') or not isinstance(value['versions'],dict) or len(value['versions'])>32:
        raise EngineError('INVALID_INPUT','이전 작업의 참고정보를 확인하세요.')
    for key, item in value['versions'].items():
        if not _text(key,1024):raise EngineError('INVALID_INPUT','이전 작업의 파일을 확인하세요.')
        _text(item,256)
    commands=value['commands']
    if not isinstance(commands,list) or len(commands)>24:
        raise EngineError('INVALID_INPUT','이전 작업의 검사 명령을 확인하세요.')
    for argv in commands:
        if not isinstance(argv,list) or not 1<=len(argv)<=128:
            raise EngineError('INVALID_INPUT','이전 작업의 검사 명령을 확인하세요.')
        for arg in argv:_text(arg,4096)
        if not argv[0].strip():raise EngineError('INVALID_INPUT','이전 작업의 검사 명령을 확인하세요.')


def _atomic(path, value):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     delete=False, suffix='.tmp') as stream:
        temporary=Path(stream.name)
        try:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush(); os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _safe_path(path):
    """Reject links/reparse points before resolving; no POSIX guard stubs."""
    path=Path(os.path.abspath(path))
    for component in reversed((path,*path.parents)):
        if not component.exists() and not component.is_symlink():continue
        info=component.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
            raise EngineError('UNSAFE_FILE','연결된 경로는 사용할 수 없습니다.',409)
        if stat.S_ISREG(info.st_mode) and info.st_nlink!=1:
            raise EngineError('UNSAFE_FILE','공유된 파일 경로는 사용할 수 없습니다.',409)
    return path


def _read_bytes(path, maximum=MAX_BYTES):
    path=_safe_path(path)
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or not 0<before.st_size<=maximum:
        raise EngineError('UNSAFE_FILE','파일 유형 또는 크기를 확인해 주세요.',409)
    descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_BINARY',0)|getattr(os,'O_NOFOLLOW',0))
    with os.fdopen(descriptor,'rb') as stream:
        opened=os.fstat(stream.fileno())
        identity=lambda value:(value.st_dev,value.st_ino,value.st_size,value.st_mtime_ns)
        if (identity(opened)!=identity(before) or not stat.S_ISREG(opened.st_mode) or
            opened.st_nlink!=1 or getattr(opened,'st_file_attributes',0)&0x400):
            raise EngineError('STALE','파일이 변경되었습니다. 다시 확인해 주세요.',409)
        data=stream.read(maximum+1)
        after=os.fstat(stream.fileno())
        final=path.lstat()
        if identity(after)!=identity(before) or identity(final)!=identity(before) or len(data)!=before.st_size:
            raise EngineError('STALE','파일이 변경되었습니다. 다시 확인해 주세요.',409)
    return data


class _ClosingConnection:
    def __init__(self, connection):
        self.connection=connection

    def __getattr__(self, name):
        return getattr(self.connection,name)

    def __enter__(self):
        return self.connection.__enter__()

    def __exit__(self, *exception):
        try:return self.connection.__exit__(*exception)
        finally:self.connection.close()


class LocalLedger(Ledger):
    """Own desktop connection lifetimes; existing SQL/transactions unchanged."""
    def connect(self, *, read_only=False):
        return _ClosingConnection(super().connect(read_only=read_only))


def _gateway(repository, vault, db):
    gateway=Gateway(repository,vault=vault,db_path=db)
    gateway.ledger=LocalLedger(repository,db_path=db)
    return gateway

def _schedules(records):
    import re
    from datetime import timedelta
    def bad():raise EngineError('INVALID_INPUT','예약 기록을 확인해 주세요.')
    def date(v):
        if not isinstance(v,str) or len(v)>50:bad()
        try:d=datetime.fromisoformat(v.replace('Z','+00:00'))
        except (ValueError,TypeError):bad()
        if d.tzinfo is None:bad()
        return d
    def text(v):
        if not isinstance(v,str) or not v or len(v)>200 or '\x00' in v:bad()
    if len(records)>200 or sum(s.get('state')!='ARCHIVED' for s in records if isinstance(s,dict))>20:bad()
    ids=set();quotes=set();occurrences=set()
    fields={'schemaVersion','id','revision','projectId','workflowId','quoteId','stamp','grantId','sourcePlanId','permission','rule','time','weekday','timeZone','maxRuns','executionLimits','attempts','createdAt','expiresAt','nextRunAt','state','reason','occurrence','history','consent'}
    for s in records:
        _object(s,fields|{'reasonCode','inputPolicy','ruleStamp','archivedAt'},fields)
        if (s['state']=='ARCHIVED')!=('archivedAt' in s):bad()
        if 'archivedAt' in s and date(s['archivedAt'])<date(s['createdAt']):bad()
        if ('inputPolicy' in s)!=('ruleStamp' in s):bad()
        if 'inputPolicy' in s:
            policy=s['inputPolicy'];_object(policy,{'version','files'},{'version','files'})
            if type(policy['version']) is not int or policy['version']!=1 or not isinstance(policy['files'],list) or not 1<=len(policy['files'])<=8 or not isinstance(s['ruleStamp'],str) or not re.fullmatch('[a-f0-9]{64}',s['ruleStamp']):bad()
            names=set()
            for f in policy['files']:
                _object(f,{'path','schemaHash'},{'path','schemaHash'})
                name=f['path']
                if not isinstance(name,str) or len(name)>240 or not name.endswith('.csv') or any(not n or n.startswith('.') or re.search(r'[\\:*?<>|\x00-\x1f]',n) for n in name.split('/')) or name.lower() in names or not isinstance(f['schemaHash'],str) or not re.fullmatch('[a-f0-9]{64}',f['schemaHash']):bad()
                names.add(name.lower())
        if 'reasonCode' in s and (not isinstance(s['reasonCode'],str) or s['reasonCode'] not in {'NONE','PAUSED_BY_USER','RESTART_REVIEW','EXPIRED','TIME_ZONE_CHANGED','EXPIRED_OR_ZONE_CHANGED','MISSED_SLOT_SKIPPED','MISSED_OR_BUSY_SLOT_SKIPPED','WORKSPACE_BUSY','PERMISSION_CHANGED','FILES_OR_RULES_CHANGED','INPUT_CHANGED','PREVIOUS_PROCESS_RUNNING','HISTORY_CAPACITY','CHECK_FAILED','EXECUTION_FAILED','RESULT_REVIEW','BINDING_REVIEW','NEEDS_INPUT','INPUT_OR_EXECUTION_REVIEW','RUN_LIMIT_REACHED','RESTORED_PAUSED','ARCHIVED'}):bad()
        for k in ('id','projectId','workflowId','quoteId','grantId','sourcePlanId','timeZone'):text(s[k])
        if s['id'] in ids or s['quoteId'] in quotes:bad()
        ids.add(s['id']);quotes.add(s['quoteId'])
        if (type(s['schemaVersion']) is not int or s['schemaVersion']!=1 or type(s['revision']) is not int or s['revision']<1 or
            s['permission'] not in ('MANUAL','PROJECT_AUTO') or s['state'] not in ('ACTIVE','PAUSED','ATTENTION','FINISHED','ARCHIVED') or
            not isinstance(s['stamp'],str) or not re.fullmatch('[a-f0-9]{64}',s['stamp']) or
            not isinstance(s['time'],str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d',s['time']) or
            s['rule'] not in ('DAILY','WEEKLY') or (s['weekday'] is not None if s['rule']=='DAILY' else type(s['weekday']) is not int or not 0<=s['weekday']<=6) or
            type(s['maxRuns']) is not int or not 1<=s['maxRuns']<=30 or type(s['attempts']) is not int or not 0<=s['attempts']<=s['maxRuns']):bad()
        limits=s['executionLimits'];_object(limits,{'maxProviderRequests','maxRework'},{'maxProviderRequests','maxRework'})
        if type(limits['maxProviderRequests']) is not int or not 1<=limits['maxProviderRequests']<=13 or type(limits['maxRework']) is not int or not 0<=limits['maxRework']<=min(1,limits['maxProviderRequests']-1):bad()
        if not isinstance(s['reason'],str) or len(s['reason'])>200:bad()
        start=date(s['createdAt']);end=date(s['expiresAt']);date(s['nextRunAt'])
        if not timedelta(0)<end-start<=timedelta(days=30):bad()
        _object(s['consent'],{'version','at'},{'version','at'})
        if type(s['consent']['version']) is not int or s['consent']['version']!=1 or not start<=date(s['consent']['at'])<end:bad()
        if not isinstance(s['history'],list) or len(s['history'])>29:bad()
        if len(s['history'])+(s['occurrence'] is not None)!=s['attempts']:bad()
        for o in s['history']+([s['occurrence']] if s['occurrence'] is not None else []):
            _object(o,{'id','scheduledAt','status','planId','reason','stamp','inputFiles','inputSourceFingerprint'},{'id','scheduledAt','status','planId','reason'})
            if ('inputSourceFingerprint' in o)!=('inputFiles' in o) or ('stamp' in o)!=('inputFiles' in o) or ('inputPolicy' in s)!=('inputFiles' in o):bad()
            if 'inputFiles' in o:
                if not isinstance(o['inputSourceFingerprint'],str) or not re.fullmatch('[a-f0-9]{64}',o['inputSourceFingerprint']) or not isinstance(o['stamp'],str) or not re.fullmatch('[a-f0-9]{64}',o['stamp']) or not isinstance(o['inputFiles'],list) or len(o['inputFiles'])!=len(s['inputPolicy']['files']):bad()
                total=0
                for f,expected in zip(o['inputFiles'],s['inputPolicy']['files']):
                    _object(f,{'path','sha256','bytes'},{'path','sha256','bytes'})
                    if f['path']!=expected['path'] or not isinstance(f['sha256'],str) or not re.fullmatch('[a-f0-9]{64}',f['sha256']) or type(f['bytes']) is not int or not 1<=f['bytes']<=2*1024*1024:bad()
                    total+=f['bytes']
                if total>8*1024*1024:bad()
            text(o['id']);date(o['scheduledAt'])
            if o['id'] in occurrences:bad()
            occurrences.add(o['id'])
            if o['status'] not in ('RESERVED','RUNNING','VERIFIED','NEEDS_REVIEW','FAILED','INTERRUPTED') or not isinstance(o['reason'],str) or len(o['reason'])>200:bad()
            if o['planId'] is not None:text(o['planId'])
            if o['status'] in ('RUNNING','VERIFIED') and o['planId'] is None:bad()
        if any(o['status'] in ('RESERVED','RUNNING') for o in s['history']):bad()
        if s['state']=='ARCHIVED' and s['occurrence'] and s['occurrence']['status'] in ('RESERVED','RUNNING'):bad()

def _followups(records):
    import re
    from datetime import timedelta
    if len(records)>20:raise EngineError('INVALID_INPUT','PR 후속 기록 보관 한도를 확인하세요.')
    ids=set();quotes=set()
    fields={'version','id','quoteId','projectId','workflowId','provider','url','head','grantId','stamp','allowedChanges','maxProviderRequests','maxRework','state','createdAt','expiresAt','checkedAt','reason','remoteStatus','events','planId','preflight'}
    def bad():raise EngineError('INVALID_INPUT','PR 후속 기록 형식을 확인하세요.')
    def date(v):
        if not isinstance(v,str) or len(v)>100:bad()
        try:return datetime.fromisoformat(v.replace('Z','+00:00'))
        except (ValueError,TypeError):bad()
    for w in records:
        _object(w,fields,fields)
        for k in ('id','quoteId','projectId','workflowId','grantId','stamp','head'):
            if not _text(w[k],200):bad()
        if w['id'] in ids or w['quoteId'] in quotes:bad()
        ids.add(w['id']);quotes.add(w['quoteId'])
        if (type(w['version']) is not int or w['version']!=1 or w['provider'] not in ('codex','claude') or
            w['state'] not in ('WATCHING','CHECKING','STARTING','RUNNING','REVIEW_READY','ATTENTION','PAUSED','STOPPING','STOPPED') or
            type(w['maxProviderRequests']) is not int or not 1<=w['maxProviderRequests']<=13 or
            type(w['maxRework']) is not int or not 0<=w['maxRework']<=min(1,w['maxProviderRequests']-1) or
            not re.fullmatch('[a-f0-9]{40}',w['head']) or not re.fullmatch('[a-f0-9]{64}',w['stamp']) or
            not re.fullmatch(r'https://github\.com/[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+/pull/[1-9][0-9]*',_text(w['url'],1000)) or
            w['remoteStatus'] not in ('NOT_CHECKED','ACTION_NEEDED','NO_ACTIONABLE_EVENTS','WAITING')):bad()
        _text(w['reason'],4000)
        start=date(w['createdAt']);end=date(w['expiresAt'])
        if start.tzinfo is None or end.tzinfo is None or not timedelta(0)<end-start<=timedelta(days=1):bad()
        if w['checkedAt'] is not None:date(w['checkedAt'])
        if w['planId'] is not None and not _text(w['planId'],200):bad()
        paths=w['allowedChanges']
        if not isinstance(paths,list) or len(paths)>60:bad()
        for p in paths:
            _text(p,1024)
            if not p or p.startswith(('/','\\')) or any(x in ('','.','..','.git') for x in p.lower().replace('\\','/').split('/')) or re.search(r'[:?<>|"\x00-\x1f]',p):bad()
        if not isinstance(w['events'],list) or len(w['events'])>50:bad()
        event_ids=set()
        for e in w['events']:
            _object(e,{'id','kind','text','digest'},{'id','kind','text','digest'})
            if not _text(e['id'],200) or e['id'] in event_ids or e['kind'] not in ('CI_FAILURE','REVIEW_CHANGE') or not re.fullmatch('[a-f0-9]{64}',_text(e['digest'],64)):bad()
            event_ids.add(e['id']);_text(e['text'],18000)
        if w['preflight'] is not None:
            c=w['preflight'];_object(c,{'status','exitCode','at'},{'status','exitCode','at'})
            if c['status'] not in ('PASS','FAIL','BLOCKED') or c['exitCode'] is not None and type(c['exitCode']) is not int or c['status']=='PASS' and c['exitCode']!=0 or c['status']=='FAIL' and (c['exitCode'] is None or c['exitCode']==0):bad()
            date(c['at'])


class DesktopEngine:
    def __init__(self, state_dir):
        self.root=_safe_path(state_dir)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        if os.name=='posix' and (self.root.stat().st_uid!=os.getuid() or self.root.stat().st_mode&0o077):
            # Tests may create an already-empty folder with the default umask;
            # tighten only our new empty directory, never change existing data ACLs.
            if not list(self.root.iterdir()) and self.root.stat().st_uid==os.getuid():self.root.chmod(0o700)
            else:raise EngineError('PROFILE_INCOMPLETE','로컬 프로필 권한을 확인할 수 없습니다.',503)
        self.repository=self.root/'local-repository'
        self.vault=self.root/'knowledge-vault'
        db=self.root/'knowledge.sqlite3';identity=self.root/'identity.json'
        if not list(self.root.iterdir()):
            lock=self.root/'initialize.lock'
            try:
                with lock.open('x',encoding='utf-8') as stream:stream.write('initializing')
                self.repository.mkdir()
                initialize(self.repository,self.vault,db_path=db,gateway=_gateway(self.repository,self.vault,db))
                _atomic(identity,{'format':1,'id':'local_'+uuid.uuid4().hex})
                lock.unlink()
            except FileExistsError:
                raise EngineError('PROFILE_INCOMPLETE','로컬 프로필 초기화가 이미 진행 중입니다.',503) from None
        try:
            for child in (identity,db,self.vault,self.repository,self.vault/'_system/WIKI_SCHEMA.md'):
                _safe_path(child)
                if not child.exists():raise ValueError()
            manifest=json.loads(_read_bytes(identity,4096))
            if (set(manifest)!={'format','id'} or manifest['format']!=1 or
                not isinstance(manifest['id'],str) or len(manifest['id'])!=38 or
                not manifest['id'].startswith('local_')):raise ValueError()
            self.workspace_id=manifest['id']
            self.gateway=_gateway(self.repository,self.vault,db)
            with self.gateway.ledger.connect(read_only=True) as conn:
                if conn.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError()
                row=conn.execute("SELECT version,content_hash FROM knowledge_notes WHERE note_id='overview'").fetchone()
                if row is None:raise ValueError()
        except Exception:
            raise EngineError('PROFILE_INCOMPLETE','로컬 프로필이 불완전합니다. 원본을 보존하고 복구 상태를 확인해 주세요.',503) from None

        from .windows_sandbox import cleanup_stale
        self.probe_cleanup=cleanup_stale(self.root/'runtime-probes')
        self._pinned={child:(child.stat().st_dev,child.stat().st_ino)
                      for child in (self.root,db,identity,self.vault,self.repository)}

    def _check_profile(self):
        for child,identity in self._pinned.items():
            _safe_path(child)
            current=child.stat()
            if (current.st_dev,current.st_ino)!=identity:
                raise EngineError('STALE','로컬 프로필이 교체되었습니다. 원본을 보존하고 앱을 다시 열어 주세요.',409)
        manifest=json.loads(_read_bytes(self.root/'identity.json',4096))
        if manifest.get('id')!=self.workspace_id or manifest.get('format')!=1:
            raise EngineError('STALE','로컬 작업 공간 식별자가 변경되었습니다.',409)

    def inspect_artifact(self, params, phrases=()):
        from .artifacts import inspect_bytes, SUPPORTED, LIMIT
        _object(params, {'path'}, {'path'})
        filename = Path(_text(params['path'], 32768))
        if not filename.is_absolute() or filename.suffix.lower() not in SUPPORTED:
            raise EngineError('INVALID_INPUT', '지원하는 파일 형식을 선택해 주세요.')
        data = _read_bytes(filename, LIMIT)
        return {'name': filename.name, **inspect_bytes(data, filename.suffix.lower(), phrases),
                'inspectedAt': datetime.now(timezone.utc).isoformat()}

    def personal_workspace(self, params):
        from .personal_workspace import PersonalWorkspace, project_checks
        _object(params, {'op','body'}, {'op','body'})
        op, body = params['op'], params['body']
        if op == 'attach':
            _object(body, {'revision','workId','artifactId','path'}, {'revision','workId','artifactId','path'})
            current=PersonalWorkspace(_safe_path(self.root/'personal-workspace.sqlite3')).action('list',{})
            if current['revision']!=body['revision']:raise EngineError('WORKSPACE_INVALID','업무를 다시 불러오세요.',409)
            work=next((w for w in current['works'] if w['id']==body['workId']),None)
            if not work:raise EngineError('WORKSPACE_INVALID','업무를 확인하세요.',409)
            phrases=[(r['id'],r['value']) for r in work['criteria'] if r['kind']=='literal']
            body = {**body, 'report': self.inspect_artifact({'path':body['path']},phrases)}
            del body['path']
        try:
            result = PersonalWorkspace(_safe_path(self.root/'personal-workspace.sqlite3')).action(op, body)
            return project_checks(result) if 'works' in result else result
        except ValueError:
            raise EngineError('WORKSPACE_INVALID','업무 기록 또는 요구사항을 확인하고 다시 시도해 주세요.',409) from None

    def dispatch(self, method, params):
        handlers={
            **{'factory.'+name:(lambda params,name=name:self.factory_action(name,params)) for name in ('analyze','clarify','capabilities','provider-ledger','inspect','preview','confirm','receipt','cancel','status','output','restore','delete','recover','purge')},
            **{'brain.'+name:(lambda params,name=name:self.brain_action(name,params)) for name in ('capture','list','retrieve','detail','configure','include','outcome','manage','attest','remember','graph')},
            'artifact.inspect':self.inspect_artifact,'personal.workspace':self.personal_workspace,
            'verification.contract':self.verification_contract,'verification.assess':self.verification_assess,'verification.review':self.verification_review,
            'composition.preview':self.composition_preview,'composition.catalog':self.composition_catalog,'composition.validate':self.composition_validate,
            'local.state.read':self.local_state_read,'local.state.write':self.local_state_write,'local.csv.inspect':self.local_csv_inspect,
            'runtime.probe':self.runtime_probe, 'app.status':self.status, 'app.preferences':self.preferences,
            'app.preferences.save':self.save_preferences, 'draft.load':self.load_draft,
            'draft.save':self.save_draft, 'plan.preview':self.preview, 'agents.list':self.agents,
            'knowledge.import':self.import_source, 'knowledge.list':self.list_sources,
            'knowledge.search':self.search, 'knowledge.read':self.read_source,
        }
        if not isinstance(method, str) or method not in handlers:
            raise EngineError('UNSUPPORTED', '지원하지 않는 작업입니다.', 403)
        try:
            self._check_profile()
            return handlers[method](params)
        except EngineError:
            raise
        except KnowledgeError as exc:
            messages={'SECRET_DETECTED':'자격증명으로 보이는 내용이 있어 가져오기를 차단했습니다.',
                      'DUPLICATE_SOURCE':'동일한 내용의 자료가 이미 저장되어 있습니다.'}
            raise EngineError(exc.code, messages.get(exc.code, 'Knowledge 계약 검증에 실패했습니다.'),409) from None
        except ValueError as exc:
            if method.startswith('factory.'):
                raise EngineError(getattr(exc,'code','TOOL_INVALID'),str(exc),400) from None
            if method.startswith('brain.'):
                raise EngineError('BRAIN_INVALID',str(exc),400) from None
            if method.startswith('verification.'):
                raise EngineError('VERIFICATION_INVALID',str(exc),400) from None
            if method.startswith('composition.'):
                raise EngineError('COMPOSITION_INVALID',str(exc),400) from None
            raise EngineError('LOCAL_STORAGE_ERROR','로컬 자료를 처리하지 못했습니다. 상태를 확인해 주세요.',503) from None
        except (OSError, UnicodeError, KeyError, TypeError):
            raise EngineError('LOCAL_STORAGE_ERROR','로컬 자료를 처리하지 못했습니다. 상태를 확인해 주세요.',503) from None

    def factory_action(self, name, params):
        if name == 'provider-ledger':
            from personal_tools.provider_ledger import ProviderLedger
            _object(params, ('operation','body'), ('operation','body'))
            if not hasattr(self, '_provider_ledger'):
                self._provider_ledger = ProviderLedger(self.root/'tool-factory')
            return self._provider_ledger.action(params['operation'], params['body'])
        from personal_tools.factory import ToolFactory
        if not hasattr(self, '_factory'):
            self._factory = ToolFactory(self.root/'tool-factory')
        return self._factory.action(name, params)

    def status(self, params):
        _object(params, ())
        return dict(version='0.4.0', mode='WINDOWS_LOCAL_DEVELOPMENT',
            engine=dict(state='RUNNING',platform=os.name),
            workspace=dict(id=self.workspace_id,name='로컬 작업 공간'),
            account=dict(status='LOCAL_OS_PROFILE',label='이 Windows 사용자'),
            capabilities=dict(native_sandbox_probe=os.name=='nt',local_knowledge=True,dynamic_agents=True,company=False,test_fixture=False,
                              execution=False,billing=False,provider_connection=False),
            protection=PROTECTION.copy(), development_fixture=False,probe_cleanup=self.probe_cleanup)

    def brain_action(self, name, params):
        contracts={
            'capture':('planId','taskId','verificationId'),
            'graph':('projectId','query','focus','limit'),
            'list':('projectId','query'),'detail':('projectId','candidateId'),
            'retrieve':('projectId','query','context','planId','taskId','phase'),
            'configure':('projectId','enabled','limit','budget','includePersonal'),
            'remember':('projectId','title','content','scope','mode','kind','consent','context','planId','taskId'),
            'include':('projectId','selectionId','planId','taskId','runId','phase','sessionId'),
            'outcome':('planId','taskId','verificationId'),
            'manage':('projectId','candidateId','operation','consent','content'),
            'attest':('projectId','candidateId','planId','taskId','verificationId','operation','consent'),
        }
        _object(params,contracts[name])
        brain=getattr(self,'_desktop_brain',None)
        if brain is None or brain.g.ledger is not self.gateway.ledger:
            from supervisor import local_verification
            brain=self._desktop_brain=DesktopBrain(self.gateway,verification=local_verification)
        return getattr(brain,name)(**params)

    def _local_table(self, conn):
        conn.execute('CREATE TABLE IF NOT EXISTS local_trusted_runtime (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, value TEXT NOT NULL)')

    def local_csv_inspect(self, params):
        import base64, hashlib
        from personal_tools.importing import parse_source
        _object(params, {'files'}, {'files'})
        files=params['files']
        if not isinstance(files,list) or not 1<=len(files)<=8:raise EngineError('INVALID_INPUT','CSV 선택을 확인해 주세요.')
        result=[];total=0
        for f in files:
            _object(f, {'name','data'}, {'name','data'})
            if not isinstance(f['name'],str) or not f['name'].endswith('.csv') or not isinstance(f['data'],str) or len(f['data'])>2796204:raise EngineError('INVALID_INPUT','CSV 선택을 확인해 주세요.')
            try:data=base64.b64decode(f['data'],validate=True)
            except (ValueError,TypeError):raise EngineError('INVALID_INPUT','CSV 자료를 확인해 주세요.')
            total+=len(data)
            if total>8*1024*1024:raise EngineError('INVALID_INPUT','CSV 전체 크기는 8MB 이내로 선택해 주세요.')
            parsed=parse_source(f['name'],data)
            try:data.decode('utf-8-sig');encoding='utf-8'
            except UnicodeDecodeError:encoding='cp949'
            schema={'encoding':encoding,'fields':[(v['label'],v['type']) for v in parsed['fields']]}
            result.append({'sha256':hashlib.sha256(data).hexdigest(),'schemaHash':hashlib.sha256(json.dumps(schema,ensure_ascii=False,sort_keys=True).encode()).hexdigest()})
        return {'files':result}

    def local_state_read(self, params):
        _object(params, ())
        with self.gateway.ledger.connect() as conn:
            self._local_table(conn)
            row=conn.execute('SELECT revision,value FROM local_trusted_runtime WHERE id=1').fetchone()
        return dict(revision=row[0],value=json.loads(row[1])) if row else dict(revision=0,value=dict(projects=[],sessions=[],worktrees=[]))

    def local_state_write(self, params):
        _object(params, ('revision','value'), ('revision','value'))
        value=params['value'];revision=params['revision']
        if (type(revision) is not int or revision<0 or not isinstance(value,dict) or
            not {'projects','sessions','worktrees'}<=set(value) or set(value)-{'projects','sessions','worktrees','plans','membership','reusableRequests','batches','followups','schedules'} or any(not isinstance(v,list) or len(v)>2000 for k,v in value.items() if k!='membership') or len(value.get('plans',[]))>200):
            raise EngineError('INVALID_INPUT','로컬 세션 저장 형식을 확인하세요.')
        if 'membership' in value:
            member=value['membership']
            expected={'kind','issuedAt','expiresAt'} if isinstance(member,dict) and member.get('kind')=='DEVELOPMENT_PLUS' else {'kind','endedAt'}
            if (not isinstance(member,dict) or set(member)!=expected or member.get('kind') not in ('FREE','DEVELOPMENT_PLUS') or
                any(type(v) is not int or v<0 for k,v in member.items() if k!='kind')):
                raise EngineError('INVALID_INPUT','개발용 멤버십 기록을 확인하세요.')
        _schedules(value.get('schedules',[]))
        _followups(value.get('followups',[]))
        batches=value.get('batches',[])
        if len(batches)>50:
            raise EngineError('INVALID_INPUT','업무 묶음 보관 한도를 확인하세요.')
        batch_ids=set();quote_ids=set()
        for batch in batches:
            _object(batch, {'version','id','quoteId','state','createdAt','maxProviderRequests','items'}, {'version','id','quoteId','state','createdAt','maxProviderRequests','items'})
            if (type(batch['version']) is not int or batch['version']!=1 or
                batch['state'] not in ('RUNNING','PAUSED','STOPPING','STOPPED','COMPLETED','ATTENTION') or
                type(batch['maxProviderRequests']) is not int or not 1<=batch['maxProviderRequests']<=65 or
                not isinstance(batch['items'],list) or not 2<=len(batch['items'])<=5):
                raise EngineError('INVALID_INPUT','업무 묶음 기록을 확인하세요.')
            for key in ('id','quoteId','createdAt'):_text(batch[key],200)
            if not batch['id'] or not batch['quoteId'] or batch['id'] in batch_ids or batch['quoteId'] in quote_ids:
                raise EngineError('INVALID_INPUT','중복된 업무 묶음 기록입니다.')
            batch_ids.add(batch['id']);quote_ids.add(batch['quoteId']);item_ids=set();project_ids=set()
            for item in batch['items']:
                keys={'id','projectId','workflowId','name','provider','stamp','maxProviderRequests','maxRework','state','planId','reason'}
                _object(item,keys,keys)
                for key in ('id','projectId','workflowId','name','stamp'):
                    if not _text(item[key],200):raise EngineError('INVALID_INPUT','업무 연결을 확인하세요.')
                _text(item['reason'],4000)
                if (item['provider'] not in ('codex','claude') or item['state'] not in ('WAITING','STARTING','RUNNING','VERIFIED','ATTENTION','STOPPED') or
                    type(item['maxProviderRequests']) is not int or not 1<=item['maxProviderRequests']<=13 or
                    type(item['maxRework']) is not int or item['maxRework'] not in (0,1) or
                    len(item['stamp'])!=64 or any(c not in '0123456789abcdef' for c in item['stamp']) or
                    item['id'] in item_ids or item['projectId'] in project_ids):
                    raise EngineError('INVALID_INPUT','업무 실행 기록을 확인하세요.')
                if item['planId'] is not None and not _text(item['planId'],200):
                    raise EngineError('INVALID_INPUT','업무 실행 연결을 확인하세요.')
                item_ids.add(item['id']);project_ids.add(item['projectId'])
        templates=value.get('reusableRequests',[])
        if len(templates)>50:
            raise EngineError('INVALID_INPUT','반복 요청 보관 한도를 확인하세요.')
        for item in templates:
            if (not isinstance(item,dict) or set(item)-{'memoryReference'}!={'id','projectId','name','text','executionMode','sourcePlanId','experimental','createdAt'} or
                item.get('experimental') is not True or item.get('executionMode') not in ('AUTO','PLANNING','DEVELOPMENT','DOCUMENTATION') or
                any(not isinstance(item.get(k),str) or not item[k] or len(item[k])>limit for k,limit in [('id',200),('projectId',200),('name',100),('text',100000),('sourcePlanId',200),('createdAt',100)])):
                raise EngineError('INVALID_INPUT','반복 요청 기록을 확인하세요.')
            if 'memoryReference' in item:_workflow_reference(item['memoryReference'],item['sourcePlanId'])
        encoded=json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        if len(encoded.encode('utf-8'))>16*1024*1024:
            raise EngineError('LOCAL_STORAGE_FULL','로컬 기록 저장 한도에 도달했습니다. 기존 기록은 보존됩니다.',409)
        with self.gateway.ledger.connect() as conn:
            self._local_table(conn)
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT revision FROM local_trusted_runtime WHERE id=1').fetchone()
            if (row[0] if row else 0)!=revision:
                raise EngineError('LOCAL_STATE_CONFLICT','새로운 세션 기록이 있습니다. 앱을 다시 열어 주세요.',409)
            conn.execute('INSERT INTO local_trusted_runtime VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,value=excluded.value',(revision+1,encoded))
        return dict(revision=revision+1)

    def runtime_probe(self, params):
        _object(params, ())
        import sys
        from .windows_sandbox import run_probe
        folder=_safe_path(self.root/'runtime-probes');folder.mkdir(exist_ok=True)
        from .windows_sandbox import cleanup_stale
        cleanup=cleanup_stale(folder)
        if cleanup['status'] not in ('PASS','NOT_NEEDED'):raise EngineError('PROBE_CLEANUP_BLOCKED','이전 합성 검사 기록 정리가 필요해요. 원본을 보존하고 진단을 확인하세요.',409)
        return run_probe(Path(sys.executable).parent,parent=folder)

    def _load(self, filename, default):
        path=self.root/filename
        if not path.exists():return default
        value=json.loads(_read_bytes(path,1024*1024))
        if not isinstance(value,dict) or set(value)-set(default)-{'saved_at'}:
            raise EngineError('PROFILE_INCOMPLETE','저장된 상태 형식이 올바르지 않습니다.',503)
        if filename=='preferences.json':
            if any(type(v) is not bool for v in value.values()):raise EngineError('PROFILE_INCOMPLETE','설정 형식이 올바르지 않습니다.',503)
        else:
            for key in ('instruction','goal','priority','saved_at'):
                if key in value:_text(value[key],20000 if key=='instruction' else 100)
            for key in ('outputs','reference_ids','criteria'):
                if key not in value:continue
                items=value[key]
                if key=='criteria' and isinstance(items,str):_text(items);continue
                if not isinstance(items,list) or len(items)>50:raise EngineError('PROFILE_INCOMPLETE','초안 형식이 올바르지 않습니다.',503)
                for item in items:_text(item,500)
        return {**default,**value}

    def preferences(self, params):
        _object(params, ())
        return self._load('preferences.json',dict(sidebar_collapsed=False,notifications=False,background_on_close=False,compact_layout=False))

    def save_preferences(self, params):
        _object(params, ('sidebar_collapsed','notifications','background_on_close','compact_layout'))
        if any(type(value) is not bool for value in params.values()):
            raise EngineError('INVALID_INPUT','설정 값을 확인해 주세요.')
        _safe_path(self.root/'preferences.json')
        value=self.preferences({});value.update(params)
        _atomic(self.root/'preferences.json',value)
        return value

    def load_draft(self, params):
        _object(params, ())
        return self._load('draft.json',dict(instruction='',criteria='',goal='quality',
            priority='normal',outputs=[],reference_ids=[]))

    def save_draft(self, params):
        _object(params, ('instruction','criteria','goal','priority','outputs','reference_ids'), ('instruction',))
        _text(params['instruction'])
        _safe_path(self.root/'draft.json')
        value=self.load_draft({})
        for key in ('goal','priority'):
            if key in params:_text(params[key],100)
        for key in ('outputs','reference_ids','criteria'):
            if key not in params:continue
            items=params[key]
            if key=='criteria' and isinstance(items,str):_text(items);continue
            if not isinstance(items,list) or len(items)>50:
                raise EngineError('INVALID_INPUT','목록 형식을 확인해 주세요.')
            for item in items:_text(item,500)
        value.update(params)
        value['saved_at']=datetime.now(timezone.utc).isoformat()
        if len(json.dumps(value,ensure_ascii=False).encode('utf-8'))>1024*1024:
            raise EngineError('INVALID_INPUT','초안 크기 한도를 초과했습니다.',413)
        _atomic(self.root/'draft.json',value)
        return value

    def agents(self, params):
        _object(params, ())
        from registry.catalog import read_catalog, public_manifest
        from registry.store import seed_dir
        agents=read_catalog(seed_dir())
        return dict(schema_version=1,agents=[public_manifest(a) for a in agents],
                    publisher_signature='NOT_IMPLEMENTED',live_available=False)

    def verification_contract(self, params):
        _object(params,('value','taskIds','planVersion','version'),('value','taskIds','planVersion','version'))
        from supervisor.local_verification import contract
        return contract(params['value'],params['taskIds'],params['planVersion'],params['version'])

    def verification_assess(self, params):
        _object(params,('criteria','evidence','fingerprint'),('criteria','evidence','fingerprint'))
        from supervisor.local_verification import assess
        return assess(params['criteria'],params['evidence'],params['fingerprint'])

    def verification_review(self, params):
        _object(params,('text','evidenceIds','criterionIds','fingerprint'),('text','evidenceIds','criterionIds','fingerprint'))
        from supervisor.local_verification import review
        return review(params['text'],params['evidenceIds'],params['criterionIds'],params['fingerprint'])

    def composition_catalog(self, params):
        _object(params,('registryHome','registryRequired'))
        from supervisor.local_composition import catalog
        return dict(roles=catalog(home=_text(params['registryHome'],32768) if params.get('registryHome') else None,required=params.get('registryRequired',True)))

    def composition_preview(self, params):
        _object(params,('instruction','context','providers','preferred','registryHome','registryRequired'),('instruction','context','providers'))
        from supervisor.local_composition import preview
        return preview(_text(params['instruction']),params['context'],params['providers'],params.get('preferred'),home=_text(params['registryHome'],32768) if params.get('registryHome') else None,home_required=params.get('registryRequired',True))

    def composition_validate(self, params):
        _object(params,('tasks','required','providers','registryHome','registryRequired'),('tasks','required','providers'))
        from supervisor.local_composition import validate_tasks,catalog
        return dict(tasks=validate_tasks(params['tasks'],params['required'],catalog(home=_text(params['registryHome'],32768) if params.get('registryHome') else None,required=params.get('registryRequired',True)),params['providers']))

    def preview(self, params):
        _object(params, ('instruction','criteria'), ('instruction',))
        instruction=_text(params['instruction'])
        supplied=params.get('criteria')
        if isinstance(supplied,str):supplied=[line.strip() for line in supplied.splitlines() if line.strip()]
        try:
            criteria, contract=structure_request(instruction,acceptance_criteria=supplied or None)
        except WorkRequestNeedsCriteria:
            raise EngineError('NEEDS_CRITERIA','명시적인 완료 조건을 입력해 주세요.',422) from None
        from registry.catalog import read_catalog
        from registry.store import seed_dir
        from supervisor.selection import resolve
        import sys
        agent_plan=resolve(instruction,read_catalog(seed_dir()),environment=dict(platform=sys.platform,
            providers=[],permissions=[],max_risk='low',mode='NOT_AVAILABLE'))
        return dict(criteria=criteria,contract_preview=contract,agent_plan=agent_plan,execution_status='BLOCKED',
                    cost='UNKNOWN',duration='UNKNOWN')

    def _source(self, source_id):
        _text(source_id,100)
        with self.gateway.ledger.connect(read_only=True) as conn:
            row=conn.execute("SELECT * FROM knowledge_sources WHERE source_id=? AND classification='desktop-local-raw'",
                             (source_id,)).fetchone()
        if row is None:raise EngineError('NOT_FOUND','이 작업 공간에 자료가 없습니다.',404)
        return dict(row)

    def _dto(self, row, candidates=None):
        if candidates is None:
            with self.gateway.ledger.connect(read_only=True) as conn:
                candidates=[{k:c[k] for k in ('candidate_id','note_id','status')}
                    for c in self.gateway.ledger.candidates(conn)
                    if 'source:'+row['source_id'] in schema.parse(c['content']).sources]
        return {**{k:row[k] for k in ('source_id','original_name','content_hash','source_type','size_bytes')},
                'status':'RAW','verification':'NOT_RUN','candidates':list(candidates)}

    def import_source(self, params):
        _object(params, ('path','consent','expected_hash'), ('path','consent'))
        if params['consent'] is not True:raise EngineError('CONSENT_REQUIRED','로컬 자료 저장에 동의해 주세요.')
        path=Path(_text(params['path'],32768))
        name=path.name.lower()
        if (path.suffix.lower() not in TEXT_SUFFIXES or name.startswith('.') or
            any(word in name for word in ('auth.','credential','secret','password','id_rsa','id_ed25519')) or
            ':' in path.name or '\\' in path.name):
            raise EngineError('UNSAFE_FILE','이 파일 유형 또는 자격증명 파일은 가져올 수 없습니다.')
        content=_read_bytes(path)
        text=content.decode('utf-8')
        if schema.scan_secrets(path.name) or schema.scan_secrets(text):
            raise EngineError('SECRET_DETECTED','자격증명으로 보이는 내용이 있어 가져오기를 차단했습니다.',409)
        digest=hashlib.sha256(content).hexdigest()
        if 'expected_hash' in params and params['expected_hash']!=digest:
            raise EngineError('STALE','선택 후 파일 내용이 변경되었습니다. 다시 선택해 주세요.',409)
        # Stable private staging avoids re-opening mutable user input in ingest.
        with tempfile.TemporaryDirectory(dir=self.root,prefix='import-') as staging:
            stable=Path(staging)/path.name
            stable.write_bytes(content)
            result=ingest(self.gateway,stable,writer='human:desktop-local',provider='human',
                          classification='desktop-local-raw',auto_promote=False)
        row=self._source(result.source_id)
        if row['content_hash']!=digest:
            raise EngineError('STALE','저장된 자료의 Hash가 일치하지 않습니다.',409)
        self.read_source({'source_id':result.source_id})
        candidate_dtos=[{k:c[k] for k in ('candidate_id','note_id','status') if k in c}
                        for c in result.candidates]
        return {'sources':[self._dto(row,candidate_dtos)]}

    def list_sources(self, params):
        _object(params, ())
        with self.gateway.ledger.connect(read_only=True) as conn:
            if (conn.execute('SELECT COUNT(*) FROM knowledge_sources').fetchone()[0]>500 or
                conn.execute('SELECT COUNT(*) FROM knowledge_candidates').fetchone()[0]>500):
                raise EngineError('LOCAL_CAPACITY','개발용 로컬 목록 한도에 도달했습니다. 원본을 보존하고 관리 기능을 확인해 주세요.',409)
            rows=self.gateway.ledger.sources(conn)
            candidate_rows=self.gateway.ledger.candidates(conn)
        grouped={}
        candidates=[]
        for candidate in candidate_rows:
            dto={k:candidate[k] for k in ('candidate_id','note_id','status','created_at')}
            candidates.append(dto)
            for reference in schema.parse(candidate['content']).sources:
                if reference.startswith('source:'):
                    grouped.setdefault(reference[7:],[]).append(dto)
        sources=[self._dto(row,grouped.get(row['source_id'],[])) for row in rows
                 if row['classification']=='desktop-local-raw']
        return dict(sources=sources,candidates=candidates,notes=[],workspace_id=self.workspace_id)

    def search(self, params):
        _object(params, ('query',), ('query',))
        query=_text(params['query'],200).casefold()
        value=self.list_sources({})
        value['sources']=[row for row in value['sources'] if query in row['original_name'].casefold()]
        # Canonical search is provided by the existing Gateway; no Raw-to-Wiki promotion.
        value['notes']=[{k:row[k] for k in ('note_id','title','status','type','version','content_hash') if k in row}
                        for row in self.gateway.search(params['query'])] if query else []
        return value

    def read_source(self, params):
        _object(params, ('source_id',), ('source_id',))
        row=self._source(params['source_id'])
        path=self.gateway.vault.resolve(row['path'])
        try:content=_read_bytes(path)
        except (EngineError,OSError):
            raise EngineError('STALE','저장 자료의 무결성을 확인할 수 없습니다.',409) from None
        if len(content)!=row['size_bytes'] or hashlib.sha256(content).hexdigest()!=row['content_hash']:
            raise EngineError('STALE','원본 Hash가 일치하지 않아 자료 사용을 차단했습니다.',409)
        return dict(source=self._dto(row),content=content.decode('utf-8'),integrity='CURRENT',candidate_status='CANDIDATE')
