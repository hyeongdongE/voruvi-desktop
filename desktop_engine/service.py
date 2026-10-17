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

    def dispatch(self, method, params):
        handlers={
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
        except (OSError, UnicodeError, ValueError, KeyError, TypeError):
            raise EngineError('LOCAL_STORAGE_ERROR','로컬 자료를 처리하지 못했습니다. 상태를 확인해 주세요.',503) from None

    def status(self, params):
        _object(params, ())
        return dict(version='0.4.0', mode='WINDOWS_LOCAL_DEVELOPMENT',
            engine=dict(state='RUNNING',platform=os.name),
            workspace=dict(id=self.workspace_id,name='로컬 작업 공간'),
            account=dict(status='LOCAL_OS_PROFILE',label='이 Windows 사용자'),
            capabilities=dict(native_sandbox_probe=os.name=='nt',local_knowledge=True,dynamic_agents=True,company=False,test_fixture=False,
                              execution=False,billing=False,provider_connection=False),
            protection=PROTECTION.copy(), development_fixture=False,probe_cleanup=self.probe_cleanup)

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
        return self._load('preferences.json',dict(sidebar_collapsed=False,notifications=False))

    def save_preferences(self, params):
        _object(params, ('sidebar_collapsed','notifications'))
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
