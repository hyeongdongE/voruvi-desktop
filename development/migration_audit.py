"""Local, redacted Git export inventory. Never pushes, stages or repairs history.

This is a migration preflight, NOT an Authority/Gate or a certified secret scan.
Reuses Knowledge's secret patterns; no Vault, DB rows or login files are opened
outside the supplied repository. Reports locations/rules, never matched values.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from knowledge.schema import SECRET_PATTERNS

MAX_BYTES=8*1024*1024
PATTERNS=[(re.compile(p),label) for p,label in SECRET_PATTERNS]+[
    (re.compile(r'\bsk-(?:proj-|svcacct-)[A-Za-z0-9_-]{20,}'),'modern OpenAI key'),
    (re.compile(r'\bASIA[0-9A-Z]{16}\b'),'AWS temporary access key'),
    (re.compile(r'https?://[^\s/:@]+:[^\s/@]+@'),'URL embedded credential'),
]
CACHE_PARTS={'node_modules','__pycache__','.venv','venv','.git','.expo','.cache'}


def git(root,*args):
    p=subprocess.run(['git','-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null',*args],
        cwd=root,env=dict(os.environ,GIT_OPTIONAL_LOCKS='0',GIT_TERMINAL_PROMPT='0'),
        stdin=subprocess.DEVNULL,capture_output=True,timeout=60)
    if p.returncode:raise RuntimeError('Read-only git command failed: '+args[0])
    return p.stdout


def paths(raw):return [p.decode('utf-8','surrogateescape') for p in raw.split(b'\0') if p]


def path_risk(path):
    p=PurePosixPath(path);parts=p.parts;name=p.name.lower()
    if any(x in CACHE_PARTS for x in parts) or parts[:1]==('dist',):return 'CACHE_OR_BUILD'
    if (parts[:1] in (('_workspace',),('memory',),('vault',),('brain',),('backups',),('logs',))
            or parts[:2]==('docs','evidence') or path=='company/snapshot.json'
            or re.search(r'\.(?:db|sqlite|sqlite3)(?:-wal|-shm|-journal)?$',name)):
        return 'RUNTIME_OR_EVIDENCE_DATA'
    if (name in ('auth.json','credentials.json','known_hosts','id_rsa','id_ed25519')
            or name.endswith(('.key','.pem','.p12','.pfx')) or name=='.env'
            or name.startswith('.env.') and not name.endswith(('.example','.sample','.template'))
            or name=='settings.local.json'):
        return 'CREDENTIAL_FILE_REVIEW'
    if (parts[:1] in (('projects',),('products',)) or path=='.mcp.json'
            or parts[:2] in (('evolution','archive'),('evolution','experiments'),('evolution','promoted'),('evolution','rejected'))):
        return 'OWNERSHIP_OR_OPERATIONAL_RECORD_REVIEW'
    return None


def text_body(data):
    if data.startswith((b'\xff\xfe',b'\xfe\xff')):return data.decode('utf-16','replace')
    if b'\0' in data[:4096]:return None
    return data.decode('utf-8','replace')


def inspect(data):
    """Only redacted rule IDs and line numbers leave this function."""
    result=[];text=text_body(data);binary=text is None
    if data.startswith(b'SQLite format 3\x00'):result.append({'kind':'SQLITE_RUNTIME_CONTENT'})
    elif binary:result.append({'kind':'OPAQUE_BINARY_REVIEW'})
    if data.startswith(b'version https://git-lfs.github.com/spec/v1\n'):
        result.append({'kind':'LFS_PAYLOAD_NOT_SCANNED'})
    # Scan ASCII credential material in binary/SQLite bytes too, without opening
    # the database or emitting any rows. Encoded/compressed content is not proven.
    if binary:text=data.decode('latin1')
    for pattern,label in PATTERNS:
        matches=list(pattern.finditer(text))
        if matches:
            result.append({'kind':'SECRET_CANDIDATE','rule':label,
                ('offsets' if binary else 'lines'):sorted({m.start() if binary else text.count('\n',0,m.start())+1 for m in matches})[:30],
                'match_count':len(matches),'verified_live_credential':False})
    if re.search(r'/(?:home|srv|run|root)/[A-Za-z0-9_.-]+|\b(?:\d{1,3}\.){3}\d{1,3}\b',text):
        result.append({'kind':'LOCAL_PATH_OR_ADDRESS_REVIEW'})
    return result


def read_worktree(root,path):
    # Reject symlink parents as well as the leaf; never follow a linked Vault.
    parts=PurePosixPath(path).parts
    if not parts or '..' in parts or path.startswith('/'):raise ValueError('Unsafe relative path')
    parent=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
            os.close(parent);parent=child
        fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
    finally:os.close(parent)
    with os.fdopen(fd,'rb') as f:
        a=os.fstat(f.fileno())
        if not stat.S_ISREG(a.st_mode) or a.st_nlink!=1:raise ValueError('Regular single-link file required')
        if a.st_size>MAX_BYTES:raise OverflowError('Bounded content scan limit')
        body=f.read(MAX_BYTES+1);b=os.fstat(f.fileno())
    if len(body)>MAX_BYTES or (a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)!=(b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns):
        raise ValueError('Concurrent file change')
    return body


def audit(root):
    root=Path(root).resolve()
    status=git(root,'status','--porcelain=v1','-z')
    tracked=paths(git(root,'ls-files','-z'));untracked=paths(git(root,'ls-files','--others','--exclude-standard','-z'))
    ignored=paths(git(root,'ls-files','--others','--ignored','--exclude-standard','-z'))
    commits=git(root,'rev-list','--all').decode().splitlines()
    index_path=Path(git(root,'rev-parse','--git-path','index').decode().strip())
    if not index_path.is_absolute():index_path=root/index_path
    index_hash=hashlib.sha256(index_path.read_bytes()).hexdigest() if index_path.exists() else None
    findings=[];locations=defaultdict(lambda:{'paths':set(),'commits':set(),'index':False})
    def add(scope,path,kind,**more):findings.append({'scope':scope,'path':path,'kind':kind,**more})
    for commit in commits:
        for entry in git(root,'ls-tree','-r','-z','--full-tree',commit).split(b'\0'):
            if not entry:continue
            meta,name=entry.split(b'\t',1);mode,typ,oid=meta.decode().split();path=name.decode('utf8','surrogateescape')
            if typ!='blob':add('history',path,'SUBMODULE_NOT_SCANNED',commit=commit);continue
            item=locations[oid];item['paths'].add(path);item['commits'].add(commit)
            risk=path_risk(path)
            if risk:add('history',path,risk,commit=commit,oid=oid)
            if mode=='120000':add('history',path,'SYMLINK_TARGET_REVIEW',commit=commit,oid=oid)
        for item in inspect(git(root,'cat-file','commit',commit)):
            add('commit_metadata','[commit metadata]',**item,commit=commit)
    for row in git(root,'for-each-ref','--format=%(objectname) %(objecttype)').decode().splitlines():
        oid,typ=row.split()
        if typ=='tag':
            for item in inspect(git(root,'cat-file','tag',oid)):
                add('tag_metadata','[annotated tag metadata]',**item,oid=oid)
    for entry in git(root,'ls-files','--stage','-z').split(b'\0'):
        if not entry:continue
        meta,name=entry.split(b'\t',1);mode,oid,stage=meta.decode().split();path=name.decode('utf8','surrogateescape')
        if mode=='160000':
            add('index',path,'SUBMODULE_NOT_SCANNED',oid=oid);continue
        locations[oid]['paths'].add(path);locations[oid]['index']=True
        risk=path_risk(path)
        if risk:add('index',path,risk,oid=oid)
        if stage!='0':add('index',path,'UNMERGED_INDEX',oid=oid)
    scanned=0;blob_bytes=0
    for oid,where in locations.items():
        size=int(git(root,'cat-file','-s',oid))
        refs={'oid':oid,'commits':sorted(where['commits']),'in_index':where['index'],'paths':sorted(where['paths'])}
        if size>MAX_BYTES:
            add('git_blob',refs['paths'][0],'OVERSIZE_UNSCANNED',bytes=size,**refs);continue
        data=git(root,'cat-file','blob',oid);scanned+=1;blob_bytes+=len(data)
        for item in inspect(data):add('git_blob',refs['paths'][0],**item,**refs)
    worktree_bytes=0;worktree_scanned=0
    for path in sorted(set(tracked+untracked)):
        scope='tracked_worktree' if path in tracked else 'untracked_candidate'
        risk=path_risk(path)
        if risk:add(scope,path,risk)
        try:data=read_worktree(root,path)
        except (OSError,ValueError,OverflowError) as exc:
            add(scope,path,'CONTENT_NOT_SCANNED',reason=type(exc).__name__);continue
        worktree_bytes+=len(data);worktree_scanned+=1
        for item in inspect(data):add(scope,path,**item)
    # Path-only ignored inventory; no reason to read excluded login/DB/cache data.
    ignored_kinds=Counter(path_risk(p) or 'OTHER_EXCLUDED' for p in ignored)
    blockers=[f for f in findings if f['kind'] not in ('LOCAL_PATH_OR_ADDRESS_REVIEW',)]
    unchanged=(status==git(root,'status','--porcelain=v1','-z') and
               index_hash==(hashlib.sha256(index_path.read_bytes()).hexdigest() if index_path.exists() else None))
    if not unchanged:findings.append({'scope':'snapshot','path':'[worktree/index]','kind':'SNAPSHOT_CHANGED'})
    return {'schema_version':1,'created_at':datetime.now(timezone.utc).isoformat(),
        'readiness':'BLOCKED' if blockers or not unchanged else 'NO_AUTOMATED_BLOCKERS_REQUIRES_REVIEW',
        'push_authorized':False,'head':git(root,'rev-parse','HEAD').decode().strip(),
        'branch':git(root,'branch','--show-current').decode().strip(),
        'index_sha256':index_hash,'index_and_status_unchanged':unchanged,
        'refs':git(root,'for-each-ref','--format=%(objectname) %(refname)').decode().splitlines(),
        'inventory':{'tracked':len(tracked),'untracked_candidates':len(untracked),'ignored':len(ignored),
            'ignored_categories':dict(ignored_kinds),'worktree_scanned':worktree_scanned,'worktree_bytes':worktree_bytes},
        'source_candidates_not_approved':[p for p in sorted(set(tracked+untracked)) if path_risk(p) is None],
        'history':{'commits_all_refs':len(commits),'unique_blobs_with_index':len(locations),
            'blobs_scanned':scanned,'bytes_scanned':blob_bytes,'annotated_tag_metadata_scanned':True,
            'scope':'ALL_LOCAL_REFS_PLUS_CURRENT_INDEX'},
        'finding_counts':dict(Counter(f['kind'] for f in findings)),'findings':findings,
        'limitations':['Heuristic rules, NOT a certified/comprehensive secret scan or credential validity test',
            'All local refs + index scanned; remote-only refs, LFS payloads and submodule repositories NOT fetched',
            'Ignored files inventoried by path, contents NOT read; oversize/binary/symlink/races require review',
            'No matched credential values or source excerpts in report; code literals may be false positives',
            'No push/remote mutation/commit/staging/history rewrite/DB migration; manual review and explicit approval still required']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=Path.cwd())
    args=parser.parse_args();report=audit(args.root)
    directory=args.root.resolve()/'_workspace/github-migration'/('audit-'+uuid.uuid4().hex)
    directory.mkdir(parents=True,mode=0o700)
    output=directory/'audit.json'
    with output.open('x') as f:json.dump(report,f,ensure_ascii=True,indent=2)
    output.chmod(0o600)
    print(json.dumps({'report':str(output),'readiness':report['readiness'],
        'inventory':report['inventory'],'history':report['history'],'finding_counts':report['finding_counts'],
        'push_authorized':False},indent=2))
    return 1 if report['readiness']=='BLOCKED' else 0


if __name__=='__main__':raise SystemExit(main())
