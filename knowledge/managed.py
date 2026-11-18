"""Customer-owned RAW sources in the existing Knowledge Ledger.

Not a second Gateway, semantic lifecycle, approval engine or execution context.
Only explicit Gateway calls register copies in knowledge_sources/revisions.
"""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat

from . import ledger, schema, search
from .errors import KnowledgeUnavailable, WriteConflict
from .vault import default_vault_path, disabled
from .workspace import MAX_FILE_BYTES, preview

POLICY = "managed-raw-copy-v1"
CLASSIFICATION = "customer-managed-raw"
MAX_SPACE_BYTES = 8 * 1024 * 1024  # Development safety limit, not a pricing tier.
SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_managed_spaces (
 space_id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, project_id INTEGER NOT NULL,
 epoch INTEGER NOT NULL, active INTEGER NOT NULL, last_receipt TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(owner_id,project_id)
);
CREATE TABLE IF NOT EXISTS knowledge_managed_entries (
 note_id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES knowledge_managed_spaces(space_id),
 source_path TEXT NOT NULL, version INTEGER NOT NULL, content_hash TEXT NOT NULL,
 source_id TEXT NOT NULL REFERENCES knowledge_sources(source_id), archived INTEGER NOT NULL,
 updated_at TEXT NOT NULL, UNIQUE(space_id,source_path COLLATE NOCASE)
);
"""


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def home(repository):
    root=Path(repository).resolve()
    path=root.parent/'customer-knowledge'/hashlib.sha256(str(root).encode()).hexdigest()[:24]
    company=default_vault_path(root)
    if any(path==r or path in r.parents or r in path.parents for r in (root,company)):
        raise KnowledgeUnavailable("Managed storage overlaps canonical source")
    return path


def _require_posix():
    if (os.name != 'posix' or not all(hasattr(os, name) for name in ('O_NOFOLLOW','O_DIRECTORY','O_NONBLOCK'))
            or os.open not in os.supports_dir_fd):
        raise KnowledgeUnavailable('POSIX private storage isolation unavailable')


@contextmanager
def directory(path, *, create=False, private_root=None):
    """Walk each absolute component without symlinks; never chmod ancestors."""
    _require_posix()
    fd=os.open(path.anchor,os.O_RDONLY|os.O_DIRECTORY)
    try:
        walked=Path(path.anchor)
        for part in path.parts[1:]:
            try:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            except FileNotFoundError:
                if not create: raise
                try: os.mkdir(part,mode=0o700,dir_fd=fd)
                except FileExistsError: pass
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
            walked/=part
            if private_root is not None and (walked==private_root or private_root in walked.parents):
                info=os.fstat(fd)
                if info.st_uid!=os.geteuid() or info.st_mode & 0o077:
                    raise KnowledgeUnavailable("Managed ancestor is not private")
        info=os.fstat(fd)
        if info.st_uid!=os.geteuid() or info.st_mode & 0o077:
            raise KnowledgeUnavailable("Managed directory is not private")
        yield fd
    finally:
        os.close(fd)


class ManagedSources:
    def __init__(self,gateway,owner_id,project_id):
        if not isinstance(owner_id,str) or not owner_id or len(owner_id)>320 or type(project_id) is not int or project_id<1:
            raise ValueError("Exact owner and Project required")
        if disabled(): raise KnowledgeUnavailable("Knowledge disabled")
        self.gateway=gateway;self.owner=owner_id;self.pid=project_id
        self.space=digest([owner_id,project_id]);self.path=home(gateway.root)/self.space

    @staticmethod
    def initialized(conn):
        return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='knowledge_managed_spaces'").fetchone())

    def state(self,conn):
        row=conn.execute("SELECT * FROM knowledge_managed_spaces WHERE space_id=? AND owner_id=? AND project_id=?",
                         (self.space,self.owner,self.pid)).fetchone() if self.initialized(conn) else None
        entries=[dict(r) for r in conn.execute("SELECT * FROM knowledge_managed_entries WHERE space_id=? ORDER BY source_path",(self.space,))] if row else []
        basis={'space_id':self.space,'epoch':row['epoch'] if row else 0,'active':bool(row['active']) if row else True,
               'entries':[{k:r[k] for k in ('note_id','source_path','version','content_hash','source_id','archived')} for r in entries]}
        return row,entries,digest(basis)

    def metadata(self,conn):
        row,entries,revision=self.state(conn)
        return {'scope_id':self.space,'initialized':row is not None,'active':bool(row['active']) if row else True,
                'revision':revision,'entry_count':len(entries),'policy':POLICY,
                'storage_kind':'SERVER_PLAINTEXT_COPY','retention':'ARCHIVE_RETAINS_HISTORY',
                'permanent_erasure':'NOT_IMPLEMENTED','storage_limit_bytes':MAX_SPACE_BYTES,
                'notes':[],'edges':[],'errors':[],'mode':'MANAGED_RAW','persisted':row is not None,
                'execution_cost_type':'DETERMINISTIC','provider_invocations':0,
                'evolution':{'improvement':'NOT_MEASURED','applications':[]}}

    def read_blob(self,conn,entry, *, version=None):
        wanted=entry['version'] if version is None else version
        revision=conn.execute("SELECT * FROM knowledge_revisions WHERE note_id=? AND version=? AND operation LIKE 'managed-%'",
                              (entry['note_id'],wanted)).fetchone()
        if not revision: raise KnowledgeUnavailable("Managed revision missing")
        meta=json.loads(revision['provider_metadata_json']);source_id=meta.get('source_id','')
        if meta.get('scope_id')!=self.space or not source_id.startswith('mksrc_') or len(source_id)!=38:
            raise KnowledgeUnavailable("Managed revision identity mismatch")
        source=conn.execute("SELECT * FROM knowledge_sources WHERE source_id=? AND origin=? AND classification=?",
                            (source_id,self.space,CLASSIFICATION)).fetchone()
        if not source: raise KnowledgeUnavailable("Managed source missing")
        with directory(self.path,private_root=self.path.parent.parent) as folder:
            fd=os.open(source_id+'.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=folder)
            try:
                info=os.fstat(fd)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.geteuid() or
                        info.st_mode & 0o077 or info.st_size>65536):
                    raise KnowledgeUnavailable("Invalid managed blob")
                data=os.read(fd,65537)
            finally: os.close(fd)
        if hashlib.sha256(data).hexdigest()!=source['content_hash']:
            raise KnowledgeUnavailable("Managed source hash mismatch")
        payload=json.loads(data)
        expected={'scope_id':self.space,'owner_id':self.owner,'project_id':self.pid,
                  'note_id':entry['note_id'],'version':wanted,'source_path':entry['source_path'],'source_id':source_id}
        if any(payload.get(k)!=v for k,v in expected.items()):
            raise KnowledgeUnavailable("Managed source ownership mismatch")
        content=payload.get('content')
        if not isinstance(content,str) or len(content.encode())>MAX_FILE_BYTES:
            raise KnowledgeUnavailable("Invalid managed content")
        actual=hashlib.sha256(content.encode()).hexdigest()
        if (actual!=payload.get('payload_hash') or actual!=revision['new_hash'] or
                (version is None and (actual!=entry['content_hash'] or source_id!=entry['source_id']))):
            raise KnowledgeUnavailable("Managed payload identity mismatch")
        return payload

    def view(self, *, metadata_only=False):
        with closing(self.gateway.ledger.connect(read_only=True)) as conn:
            value=self.metadata(conn);row,entries,_=self.state(conn)
            if metadata_only or not value['active']: return value
            for entry in entries:
                history=[{'version':r['version'],'content_hash':r['new_hash'],'operation':r['operation'],'created_at':r['created_at']}
                         for r in conn.execute("SELECT version,new_hash,operation,created_at FROM knowledge_revisions WHERE note_id=? AND operation LIKE 'managed-%' ORDER BY version DESC LIMIT 50",(entry['note_id'],))]
                item={'id':entry['note_id'],'path':entry['source_path'],'title':PurePosixPath(entry['source_path']).stem,
                      'content':'','type':'source','status':'archived' if entry['archived'] else 'MANAGED_RAW',
                      'origin_kind':'MANAGED_COPY','version':entry['version'],'content_hash':entry['content_hash'],
                      'trust':'UNVALIDATED','sources':['source:'+entry['source_id']],'revisions':history,'candidates':[]}
                try:
                    payload=self.read_blob(conn,entry)
                    if schema.scan_secrets(payload['content']): raise ValueError("Sensitive content")
                    note=schema.parse(payload['content']);item.update(title=note.title or item['title'],content=note.body)
                except (OSError,ValueError,KnowledgeUnavailable):
                    item['status']='UNAVAILABLE';value['errors'].append({'id':entry['note_id'],'code':'SOURCE_INTEGRITY_UNAVAILABLE'})
                value['notes'].append(item)
            valid={n['id'] for n in value['notes'] if n['status']=='MANAGED_RAW'}
            for source in valid:
                for link in conn.execute("SELECT target FROM knowledge_links WHERE note_id=?",(source,)):
                    if link[0] in valid: value['edges'].append({'source':source,'target':link[0],'type':'WIKILINK'})
            return value

    def write_blob(self,payload,created):
        data=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        if len(data)>65536: raise ValueError("Encoded source too large")
        with directory(self.path,create=True,private_root=self.path.parent.parent) as folder:
            name=payload['source_id']+'.json'
            fd=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=folder)
            created.append(name)
            try:
                with os.fdopen(fd,'wb',closefd=False) as stream: stream.write(data);stream.flush();os.fsync(fd)
                os.fchmod(fd,0o400)
            finally: os.close(fd)
            os.fsync(folder)
        return hashlib.sha256(data).hexdigest(),len(data)

    def record(self,conn,entry,text, *, operation,receipt,archived,created,restored_from=None):
        source_id=ledger.new_id('mksrc');version=entry['version']+1;stamp=ledger.now()
        payload={'scope_id':self.space,'owner_id':self.owner,'project_id':self.pid,'note_id':entry['note_id'],
                 'version':version,'source_id':source_id,'source_path':entry['source_path'],
                 'payload_hash':hashlib.sha256(text.encode()).hexdigest(),'content':text}
        sha,size=self.write_blob(payload,created)
        conn.execute("INSERT INTO knowledge_sources VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (source_id,PurePosixPath(entry['source_path']).name,f'managed/{self.space}/{source_id}.json','managed-markdown',sha,size,self.space,CLASSIFICATION,self.gateway.company_session_id,None,stamp))
        meta={'scope_id':self.space,'source_id':source_id,'receipt_id':receipt,'policy':POLICY,'restored_from':restored_from}
        conn.execute("INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ledger.new_id('krev'),entry['note_id'],version,entry['version'],entry['content_hash'],payload['payload_hash'],operation,
             self.owner,'human',ledger.dumps(meta),self.gateway.company_session_id,None,None,None,'[]','Customer-approved raw source copy',stamp))
        conn.execute("INSERT INTO knowledge_managed_entries VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(note_id) DO UPDATE SET version=excluded.version,content_hash=excluded.content_hash,source_id=excluded.source_id,archived=excluded.archived,updated_at=excluded.updated_at",
            (entry['note_id'],self.space,entry['source_path'],version,payload['payload_hash'],source_id,int(archived),stamp))

    def relink(self,conn):
        entries=[dict(r) for r in conn.execute("SELECT * FROM knowledge_managed_entries WHERE space_id=? AND archived=0",(self.space,))]
        targets={};notes={}
        for entry in entries:
            note=schema.parse(self.read_blob(conn,entry)['content']);notes[entry['note_id']]=note
            path=entry['source_path']
            for alias in {path,str(PurePosixPath(path).with_suffix('')),PurePosixPath(path).stem}:
                targets.setdefault(alias,set()).add(entry['note_id'])
        for note_id,note in notes.items():
            links={next(iter(targets[l])) for l in note.links() if len(targets.get(l,set()))==1}
            self.gateway.ledger.replace_links(conn,note_id,links)

    def mutate(self, *, action,expected_revision,receipt_id,authorize,files=None,note_id=None,version=None):
        _require_posix()
        if action not in {'import','archive','restore','disconnect','reconnect'}: raise ValueError("Unknown managed operation")
        authorize()
        if not isinstance(receipt_id,str) or not receipt_id.startswith('wcr_'): raise ValueError("Authenticated command receipt required")
        if action=='import':
            if not isinstance(files,list) or not files or len(files)>20: raise ValueError("Select 1–20 files")
            if any(not isinstance(f,dict) or set(f)!={'path','content','content_hash','base_version','base_hash'} for f in files):
                raise ValueError("Exact file identities required")
            checked=preview([{'path':f['path'],'content':f['content']} for f in files])
            if checked['errors'] or len(checked['notes'])!=len(files): raise ValueError("Sensitive or invalid selected content")
            for f in files:
                if hashlib.sha256(f['content'].encode()).hexdigest()!=f['content_hash']:
                    raise WriteConflict("Selected source changed after preview")
                if type(f['base_version']) is not int or f['base_version']<0 or not isinstance(f['base_hash'],str): raise ValueError("Invalid base revision")
        created=[];conn=self.gateway.ledger.connect()
        try:
            conn.execute('PRAGMA foreign_keys=ON');conn.executescript(SCHEMA)
            conn.execute('BEGIN IMMEDIATE')
            row,entries,current=self.state(conn)
            if expected_revision!=current: raise WriteConflict("Managed store changed; reload before approving")
            if row and not row['active'] and action!='reconnect': raise KnowledgeUnavailable("Managed store disconnected")
            if not row:
                if action!='import': raise ValueError("Import approved files first")
                stamp=ledger.now();conn.execute("INSERT INTO knowledge_managed_spaces VALUES(?,?,?,?,?,?,?,?)",(self.space,self.owner,self.pid,0,1,receipt_id,stamp,stamp))
            authorize()
            by_path={e['source_path'].casefold():e for e in entries}
            if action=='import':
                if len(set(by_path)|{f['path'].casefold() for f in files})>80: raise ValueError("Managed entry limit reached")
                for f in files:
                    entry=by_path.get(f['path'].casefold()) or {'note_id':'mkn-'+digest([self.space,f['path'].casefold()]),'source_path':f['path'],'version':0,'content_hash':'','archived':0}
                    if entry['source_path']!=f['path']: raise WriteConflict("Case-colliding source name")
                    if (f['base_version'],f['base_hash'])!=(entry['version'],entry['content_hash']): raise WriteConflict("Managed note revision conflict")
                    if entry['version']: self.read_blob(conn,entry)
                    if entry['version'] and f['content_hash']==entry['content_hash'] and not entry['archived']: continue
                    self.record(conn,entry,f['content'],operation='managed-import',receipt=receipt_id,archived=False,created=created)
            elif action in {'archive','restore'}:
                entry=next((e for e in entries if e['note_id']==note_id),None)
                if not entry: raise KnowledgeUnavailable("Managed note unavailable")
                if action=='restore' and (type(version) is not int or version<1): raise ValueError("Exact prior version required")
                text=self.read_blob(conn,entry,version=version if action=='restore' else None)['content']
                if schema.scan_secrets(text): raise ValueError("Sensitive historical content")
                self.record(conn,entry,text,operation='managed-'+action,receipt=receipt_id,archived=action=='archive',created=created,restored_from=version)
            used=conn.execute("SELECT COALESCE(SUM(size_bytes),0) FROM knowledge_sources WHERE origin=? AND classification=?",(self.space,CLASSIFICATION)).fetchone()[0]
            if used>MAX_SPACE_BYTES: raise ValueError("Managed history safety quota exhausted; archive does not erase history")
            if action in {'import','archive','restore'}: self.relink(conn)
            conn.execute("UPDATE knowledge_managed_spaces SET active=?,epoch=epoch+1,last_receipt=?,updated_at=? WHERE space_id=? AND owner_id=? AND project_id=?",
                         (int(action!='disconnect'),receipt_id,ledger.now(),self.space,self.owner,self.pid))
            authorize();conn.commit()
        except BaseException:
            conn.rollback()
            if created:
                with directory(self.path,private_root=self.path.parent.parent) as folder:
                    for name in created: os.unlink(name,dir_fd=folder)
                    os.fsync(folder)
            raise
        finally: conn.close()
        return {'scope_id':self.space,'action':action,'revision':self.view(metadata_only=True)['revision'],'stored_raw_only':True}

    def context_preview(self,query):
        if not isinstance(query,str) or len(query)>160: raise ValueError("Invalid context query")
        view=self.view();documents={n['id']:n['title']+'\n'+n['content'] for n in view['notes'] if n['status']=='MANAGED_RAW'}
        ranked=search.rank(query,documents,limit=5) if query.strip() else []
        by_id={n['id']:n for n in view['notes']}
        return {'revision':view['revision'],'retrieved':[{'id':i,'version':by_id[i]['version'],'content_hash':by_id[i]['content_hash'],'state':'MANAGED_RAW','eligible':False} for i,_ in ranked],
                'included':[],'agent_application':'NOT_RUN','reason':'RAW_NOT_VALIDATED_AND_NO_AGENT_USAGE_CONSENT','provider_invocations':0}
