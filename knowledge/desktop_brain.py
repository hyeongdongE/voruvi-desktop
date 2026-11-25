"""Small Local Trusted adapter over the existing Knowledge Gateway.

No Company/Harness authority is synthesized. The evidence namespace below refers
only to immutable fingerprints of persisted Desktop P1-7 verification records.
Knowledge remains optional, project scoped and subordinate to the current task.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date

from . import ledger, schema, search
from .gateway import Gateway

KIND='desktop-p17-v1'
CONFIG='desktop-brain-config-v1'
USER_CONTEXT='desktop-user-context-v1'


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def sensitive(text):
    return bool(schema.scan_secrets(text) or re.search(
        r'(?i)[\w.+-]+@[\w.-]+\.[a-z]{2,}|[a-z]:[\\/]users[\\/]|/home/|(?:password|api[_-]?key|access[_-]?token)\s*[:=]|\b\d{3}-\d{2}-\d{4}\b',text))


def same_json(a,b):
    # Match P1-7 Node deep equality: JSON booleans are not numeric 0/1.
    if isinstance(a,bool) or isinstance(b,bool):return type(a) is type(b) and a==b
    if isinstance(a,(float,int)) and isinstance(b,(float,int)):return a==b
    if type(a) is not type(b):return False
    if isinstance(a,dict):return a.keys()==b.keys() and all(same_json(a[k],b[k]) for k in a)
    if isinstance(a,list):return len(a)==len(b) and all(same_json(x,y) for x,y in zip(a,b))
    return a==b


def state(conn):
    try:
        row=conn.execute('SELECT value FROM local_trusted_runtime WHERE id=1').fetchone()
        return json.loads(row[0]) if row else {}
    except Exception:
        return {}


def locate(value,plan_id,task_id,verification_id=None):
    p=next((p for p in value.get('plans',[]) if p['id']==plan_id),None)
    if not p or not p.get('checks',{}).get('configured'):raise ValueError('P1-7 configured plan required')
    t=next((t for t in p['tasks'] if t['id']==task_id),None)
    if not t:raise ValueError('Unknown task')
    record=p['checks']['tasks'][task_id]
    v=next((v for v in record.get('history',[]) if v['id']==verification_id),None) if verification_id else record.get('current')
    if not v:raise ValueError('Persisted verification required')
    return p,t,record,v


def task_capabilities(p):
    """Retain a host-owned check only when its saved approval binds that command."""
    a=p.get('analysis',{});caps=list(a.get('requiredCapabilities',[]));h=a.get('hostVerification',{})
    w=p.get('workflow',{});approval=p.get('approval',{});checks=p.get('checks',{});seal=checks.get('approval',{})
    command=lambda c: hashlib.sha256(json.dumps(c.get('argv'),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    if (h.get('kind')==w.get('kind')=='PROJECT_ALLOWANCE' and h.get('grantId')==w.get('grantId')
        and h.get('grantId') and h.get('provider')==p.get('preferred')
        and approval.get('consent') is True and approval.get('authorization')==dict(kind='PROJECT_ALLOWANCE',grantId=h['grantId'])
        and seal.get('contractHash')==checks.get('contract',{}).get('hash') and seal.get('planHash')==approval.get('hash')
        and seal.get('planVersion')==p.get('version') and seal.get('planHash')
        and 'test.run' in a.get('hostResponsibilities',[]) and 'test.run' in a.get('requestedCapabilities',[])
        and any(c.get('kind')=='command' and c.get('required') and command(c)==h.get('commandHash') for c in checks.get('contract',{}).get('criteria',[]))):
        caps.append('test.run')
    return list(dict.fromkeys(caps))


def scope_verified(p,t,v,c,e,verification):
    """Recompute the saved task interval, separate from a later shared-tree source."""
    try:
        result=e['result'];interval=result['interval'];attempts=t['scopeAttempts']
        matches=[a for a in attempts if a.get('id')==interval.get('id')]
        if len(matches)!=1:return False
        a=matches[0];run=v.get('taskExecutionId',v['runId'])
        if not run or run!=v['runId'] or e.get('worktreeId')!=a['workspace']:return False
        expected=dict(id=a['id'],planId=p['id'],taskId=t['id'],runId=run,workspace=a['workspace'],contractHash=p['checks']['contract']['hash'],beforeFingerprint=a['before']['fingerprint'],afterFingerprint=a['after']['fingerprint'])
        if interval!=expected or any(a.get(k)!=expected[k] for k in ('planId','taskId','runId','contractHash')):return False
        if v['sourceExecutionId']==run and v['sourceFingerprint']!=a['after']['fingerprint']:return False
        def files(s):
            if s['coverage']!='COMPLETE' or len(s['files'])>5000:raise ValueError('Incomplete snapshot')
            rows=[];seen=set()
            for f in s['files']:
                name=f['path']
                if '*' in name or verification._scope_paths([name])!=[name] or name in seen:raise ValueError('Invalid manifest')
                seen.add(name)
                if f.get('missing') is True:rows.append(dict(path=name,missing=True))
                else:
                    if not re.fullmatch('[a-f0-9]{64}',f['sha256']) or type(f['bytes']) is not int or f['bytes']<0:raise ValueError('Invalid file hash')
                    rows.append(dict(path=name,sha256=f['sha256'],bytes=f['bytes']))
            fp=hashlib.sha256(json.dumps(dict(head=s.get('head'),files=rows),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
            if fp!=s['fingerprint']:raise ValueError('Snapshot fingerprint mismatch')
            return {f['path']:f for f in rows if not f.get('missing')}
        before,after=files(a['before']),files(a['after'])
        untracked={f['path'] for f in a['before'].get('changed',[]) if f.get('status')=='??'}
        names=sorted(before.keys()|after.keys(),key=lambda n:n.encode('utf-16-be'))
        changes=[dict(path=n,change='ADDED' if n not in before else 'DELETED' if n not in after else 'MODIFIED',initiallyUntracked=n in untracked) for n in names if n not in before or n not in after or before[n]['sha256']!=after[n]['sha256']]
        paths=verification._scope_paths(c['allowedPaths'])
        patterns=[re.compile('^'+'/'.join('.*' if part=='**' else '[^/]*'.join(re.escape(x) for x in part.split('*')) for part in path.split('/'))+'$',re.I if sys.platform=='win32' else 0) for path in paths]
        violations=[f for f in changes if not any(pattern.fullmatch(f['path']) for pattern in patterns)]
        actual=dict(status='FAIL' if violations else 'PASS',code='OUTSIDE_TASK_SCOPE' if violations else 'IN_SCOPE',allowedPaths=paths,changes=changes,violations=violations,interval=expected)
        if violations or not same_json(result,actual) or not same_json(a['results'][c['id']],actual):return False
        if any(old.get('results',{}).get(c['id'],{}).get('status')!='PASS' for old in attempts if c['id'] in old.get('results',{})):return False
        return e['status']=='PASS'
    except (KeyError,TypeError,ValueError):return False


def reviewed(p,t,v,c,e,sessions,deterministic,verification):
    """Bind an opinion to one completed host-owned independent review call."""
    try:
        result=e['result'];sid=result['reviewerSessionId'];run=result['reviewerRunId']
        if not sid or not run or any(task.get('sessionId')==sid or task.get('runId')==run for task in p['tasks']):return False
        if run in (v['runId'],v['sourceExecutionId']):return False
        calls=[call for call in p['checks'].get('calls',[]) if call.get('sessionId')==sid and call.get('runId')==run]
        people=[s for s in sessions if s.get('id')==sid]
        if len(calls)!=1 or len(people)!=1:return False
        call=calls[0];s=people[0]
        if c['provider'] not in ('codex','claude') or any(call.get(k)!=val for k,val in dict(kind='review',taskId=t['id'],criterionId=c['id'],provider=c['provider'],status='COMPLETED').items()):return False
        if any(s.get(k)!=val for k,val in dict(projectId=p['projectId'],provider=c['provider'],state='COMPLETED',runId=run,planId=p['id'],planTaskId=t['id'],planVersion=p['version']).items()):return False
        if s.get('reviewCallId')!=call['id'] or s.get('reviewCriterionId')!=c['id']:return False
        identity=s.get('providerSessionId')
        if not isinstance(identity,str) or not identity.strip() or result.get('providerSessionId')!=identity or call.get('providerSessionId')!=identity:return False
        implementers={task.get('sessionId') for task in p['tasks']}
        if any(person.get('id') in implementers and person.get('providerSessionId')==identity for person in sessions):return False
        evidence=v['evidence'];ids=[item['id'] for item in evidence]
        if len(ids)!=len(set(ids)):return False
        source=next(item for item in evidence if item.get('criterionId')=='__source__')
        available=list(deterministic)+[source['id']]
        opinion=verification.review(json.dumps(dict(result,sourceFingerprint=e['sourceFingerprint'])),available,[c['id']],v['sourceFingerprint'])
        return e['status']==result.get('status')==opinion['status']=='PASS' and bool(deterministic.intersection(opinion['evidenceIds']))
    except (KeyError,TypeError,ValueError):return False


def verified(p,t,record,v,sessions=(),verification=None):
    """Reassess deterministic evidence; a model/reviewer PASS is insufficient."""
    if verification is None:return False
    criteria=[c for c in p['checks']['contract']['criteria'] if c['taskId']==t['id'] and c['required']]
    if not criteria or not any(c['kind']!='review' for c in criteria) or any(c['kind'] not in ('command','file_exists','file_contains','file_json','changed','change_scope','review') for c in criteria):return False
    evidence=v.get('evidence',[]);fp=v.get('sourceFingerprint');run=v.get('sourceExecutionId')
    if not fp or not run or v.get('taskId')!=t['id'] or not v.get('runId'):return False
    source=next((e for e in evidence if e.get('criterionId')=='__source__'),None)
    binding=[('planId',p['id']),('taskId',t['id']),('sourceFingerprint',fp),('executionId',run),('runId',run),('attemptId',run),('verificationId',v['id'])]
    if not source or source.get('status')!='PASS' or source.get('evidenceType')!='source' or any(source.get(k)!=val for k,val in binding):return False
    deterministic=set();reviews=[]
    for c in criteria:
        e=next((e for e in reversed(evidence) if e.get('criterionId')==c['id']),None)
        if not e or e.get('evidenceType')!=c['kind'] or any(e.get(k)!=val for k,val in binding):return False
        if c['kind']=='review':
            reviews.append((c,e));continue
        elif c['kind']=='change_scope':
            if not scope_verified(p,t,v,c,e,verification):return False
        elif c['kind']=='command':
            r=e.get('result',{})
            if r.get('argv')!=c['argv'] or r.get('timedOut') or r.get('aborted') or r.get('error') or type(r.get('exitCode')) is not int:return False
            if e['status']!=('PASS' if r['exitCode']==0 else 'FAIL'):return False
        elif c['kind'].startswith('file_'):
            r=e.get('result',{})
            if r.get('path')!=c['path'] or not re.fullmatch('[a-f0-9]{64}',r.get('sha256','')):return False
            if c['kind']!='file_exists':
                actual=r.get('actual')
                if not isinstance(actual,str) or r.get('expected')!=c.get('expected'):return False
                if hashlib.sha256(actual.encode()).hexdigest()!=r['sha256']:return False
                def invalid_constant(_):raise ValueError('Non-JSON numeric constant')
                try:ok=(c['expected'] in actual) if c['kind']=='file_contains' else same_json(json.loads(actual,parse_constant=invalid_constant),json.loads(c['expected'],parse_constant=invalid_constant))
                except (ValueError,TypeError):return False
                if e['status']!=('PASS' if ok else 'FAIL'):return False
        elif c['kind']=='changed':
            changes=e.get('result',{}).get('changed')
            if not isinstance(changes,list) or not any(not c.get('path') or f.get('path')==c['path'] for f in changes):return False
        if e.get('status')=='PASS':deterministic.add(e['id'])
    if any(not reviewed(p,t,v,c,e,sessions,deterministic,verification) for c,e in reviews):return False
    return verification.assess(criteria,evidence,fp)['status']=='PASS'


class DesktopGateway(Gateway):
    def __init__(self,*args,verification=None,**kwargs):
        super().__init__(*args,**kwargs)
        self.verification=verification

    def _evidence_exists(self,conn,evidence_id):
        if not evidence_id.startswith('desktop-'):return Gateway._evidence_exists(conn,evidence_id)
        row=conn.execute('SELECT signals_json FROM knowledge_harvests WHERE harvest_id=? AND source_kind=?',
                         (evidence_id[8:],KIND)).fetchone()
        if not row:return False
        try:
            proof=json.loads(row[0]);value=state(conn);p,t,r,v=locate(value,proof['planId'],proof['taskId'],proof['verificationId'])
            return (digest(v)==proof['verificationHash'] and verified(p,t,r,v,value.get('sessions',[]),self.verification)
                    and not (r.get('current',{}).get('id')==v['id'] and r['status'] in ('STALE','BLOCKED')))
        except (ValueError,KeyError,TypeError):return False


class DesktopBrain:
    def __init__(self,gateway,*,verification=None):
        self.verification=verification
        self.g=DesktopGateway(gateway.root,vault=gateway.vault.root,db_path=gateway.ledger.path,verification=verification)
        self.g.ledger=gateway.ledger
        self._search_index=search.SearchIndex()

    def _state(self):
        with self.g.ledger.connect(read_only=True) as c:return state(c)

    def config(self,project):
        with self.g.ledger.connect(read_only=True) as c:
            row=c.execute('SELECT signals_json FROM knowledge_harvests WHERE harvest_id=? AND source_kind=?',('brain-config-'+digest(project),CONFIG)).fetchone()
        return json.loads(row[0]) if row else dict(enabled=True,limit=3,budget=6000)

    def configure(self,projectId,enabled,limit=3,budget=6000,includePersonal=True):
        if type(enabled) is not bool or type(limit) is not int or not 1<=limit<=5 or type(budget) is not int or not 600<=budget<=6000:raise ValueError('Invalid knowledge budget')
        if not any(p['id']==projectId for p in self._state().get('projects',[])):raise ValueError('Unknown project')
        if type(includePersonal) is not bool:raise ValueError('Invalid personal knowledge setting')
        cfg=dict(enabled=enabled,limit=limit,budget=budget,includePersonal=includePersonal)
        self._receipt('brain-config-'+digest(projectId),CONFIG,projectId,digest(cfg),cfg,'CONFIGURED',[])
        return cfg

    def _receipt(self,ident,kind,ref,fp,signals,status,ids):
        stamp=ledger.now()
        with self.g.ledger.connect() as c:
            c.execute('INSERT INTO knowledge_harvests (harvest_id,source_kind,source_ref,source_fingerprint,schema_version,status,signals_json,decisions_json,candidate_ids_json,created_at,updated_at) VALUES(?,?,?,?,1,?,?,?, ?,?,?) ON CONFLICT(harvest_id) DO UPDATE SET status=excluded.status,signals_json=excluded.signals_json,candidate_ids_json=excluded.candidate_ids_json,updated_at=excluded.updated_at',
                      (ident,kind,ref,fp,status,ledger.dumps(signals),'[]',ledger.dumps(ids),stamp,stamp))

    def remember(self,projectId,title,content,scope='PROJECT',mode='AUTO',kind='USER_PROVIDED',consent=False,context=None,planId=None,taskId=None):
        """Explicit user context is a Gateway candidate, never verified Evidence."""
        value=self._state()
        if not any(p['id']==projectId for p in value['projects']):raise ValueError('Unknown project')
        if consent is not True or scope not in ('PROJECT','PERSONAL','TASK') or kind not in ('USER_PROVIDED','DRAFT','FAILED'):raise ValueError('Explicit typed knowledge consent required')
        if mode not in ('AUTO','PLANNING','DEVELOPMENT','DOCUMENTATION'):raise ValueError('Invalid mode')
        if not isinstance(title,str) or not title.strip() or len(title)>200 or not isinstance(content,str) or not content.strip() or len(content)>12000 or sensitive(title+' '+content):raise ValueError('Safe user context required')
        content=content.strip()
        context=context or {}
        if not isinstance(context,dict) or set(context)-{'versions','paths'} or len(json.dumps(context))>2000:raise ValueError('Invalid context metadata')
        if not isinstance(context.get('versions',{}),dict) or not isinstance(context.get('paths',[]),list):raise ValueError('Invalid context metadata')
        if scope=='TASK' and not any(p['id']==planId and p['projectId']==projectId and any(t['id']==taskId for t in p['tasks']) for p in value.get('plans',[])):raise ValueError('Persisted owning task required')
        owner='PROFILE' if scope=='PERSONAL' else projectId
        key=digest([scope,owner,planId if scope=='TASK' else None,taskId if scope=='TASK' else None,title.strip()])
        ident='user-context-'+digest([key,content,kind,context])
        with self.g.ledger.connect(read_only=True) as c:
            old=c.execute('SELECT * FROM knowledge_harvests WHERE harvest_id=? AND source_kind=?',(ident,USER_CONTEXT)).fetchone()
            if old:return dict(status=json.loads(old['signals_json'])['knowledgeStatus'],candidateId=json.loads(old['candidate_ids_json'])[0],deduplicated=True)
            versions=[json.loads(r[0]).get('revision',1) for r in c.execute('SELECT signals_json FROM knowledge_harvests WHERE source_kind=? AND json_extract(signals_json,\'$.contextKey\')=?',(USER_CONTEXT,key))]
        version=max(versions,default=0)+1;source='desktop-user-input:'+ident
        proof=dict(projectId=projectId,scope=scope,mode=mode,knowledgeStatus=kind,contextKey=key,revision=version,contentHash=hashlib.sha256(content.encode()).hexdigest(),planId=planId,taskId=taskId,versions=context.get('versions',{}),paths=context.get('paths',[]),shared=False,sourceKind=USER_CONTEXT)
        note=schema.Note(dict(id='user-context-'+digest(ident)[:32],type='decision',status='candidate',title=title.strip(),created=date.today().isoformat(),updated=date.today().isoformat(),harvest_id=ident,sources=[source],tags=['desktop','user-context']),f'# {title.strip()}\n\n## User Context\n{content}\n\n## Status\n{kind}: user-entered context, not independent implementation evidence.\n\n## Sources\n- {source}\n')
        submitted=self.g.submit_candidate(schema.render(note),writer='desktop:explicit-user',provider='human',reason='Explicit user context; not independently verified',kind='new',dedupe_key=ident)
        self._receipt(ident,USER_CONTEXT,source,digest([proof,content]),proof,'CANDIDATE_CREATED',[submitted['candidate_id']])
        return dict(status=kind,candidateId=submitted['candidate_id'],revision=version)

    def _user_rows(self,projectId):
        rows=[]
        with self.g.ledger.connect(read_only=True) as c:
            receipts=list(c.execute("SELECT * FROM knowledge_harvests WHERE source_kind=? AND status='CANDIDATE_CREATED' AND (json_extract(signals_json,'$.projectId')=? OR json_extract(signals_json,'$.scope')='PERSONAL') ORDER BY created_at DESC LIMIT 1000",(USER_CONTEXT,projectId)))
            latest={}
            for h in receipts:
                d=json.loads(h['signals_json']);latest[d['contextKey']]=max(latest.get(d['contextKey'],0),d['revision'])
            for h in receipts:
                d=json.loads(h['signals_json']);cid=json.loads(h['candidate_ids_json'])[0]
                row=c.execute('SELECT * FROM knowledge_candidates WHERE candidate_id=?',(cid,)).fetchone()
                if not row:continue
                note=schema.parse(row['content'])
                if note.meta.get('harvest_id')!=h['harvest_id']:continue
                lifecycle='SUPERSEDED' if d['revision']<latest[d['contextKey']] else row['status']
                rows.append(dict(**d,candidateId=cid,noteId=row['note_id'],savedAt=h['created_at'],lifecycle=lifecycle,content=row['content'],title=note.title,sources=note.sources,revisionHash=hashlib.sha256(row['content'].encode()).hexdigest(),lesson=note.section('## User Context'),appliesWhen='Explicit user context in '+d['scope']+' scope.',doesNotApplyWhen='Not verified implementation or authority; current request takes priority.',provenanceValid=hashlib.sha256(note.section('## User Context').encode()).hexdigest()==d.get('contentHash'),cause='USER_DECLARED',sequence=[],evidenceIds=[]))
        return rows

    def capture(self,planId,taskId,verificationId):
        value=self._state();p,t,r,v=locate(value,planId,taskId,verificationId)
        if not self.config(p['projectId'])['enabled']:return dict(status='OFF')
        if not verified(p,t,r,v,value.get('sessions',[]),self.verification) or (r.get('current',{}).get('id')==v['id'] and r['status'] in ('STALE','BLOCKED')):
            return dict(status='NO_REUSABLE_KNOWLEDGE',reason='Independent deterministic PASS evidence required; cause UNKNOWN')
        criteria=[c for c in p['checks']['contract']['criteria'] if c['taskId']==taskId and c['required']]
        # File existence alone is not a reusable success strategy.
        if not any(c['kind'] in ('command','file_contains','file_json') for c in criteria):return dict(status='NO_REUSABLE_KNOWLEDGE')
        labels='; '.join(' '.join(c['label'].split()) for c in criteria)[:700]
        scope_paths=sorted({x for c in criteria for x in c.get('allowedPaths',[])})
        paths=list(dict.fromkeys(scope_paths+sorted({x for c in criteria for x in ([c['path']] if c.get('path') else c.get('protectedPaths',[]))})))[:15]
        if sensitive(labels+' '.join(paths)+json.dumps(p.get('context',{}).get('versions',{}))):return dict(status='SENSITIVE_CONTENT')
        fp=digest(v);ident='dharv-'+digest([p['projectId'],planId,taskId,verificationId,fp])[:40]
        with self.g.ledger.connect(read_only=True) as c:
            prior=c.execute('SELECT candidate_ids_json FROM knowledge_harvests WHERE harvest_id=?',(ident,)).fetchone()
            if prior:
                ids=json.loads(prior[0])
                if ids:
                    row=c.execute('SELECT status FROM knowledge_candidates WHERE candidate_id=?',(ids[0],)).fetchone()
                    if row:
                        if row[0]=='CANDIDATE':
                            self.g.validate_candidate(ids[0])
                            row=c.execute('SELECT status FROM knowledge_candidates WHERE candidate_id=?',(ids[0],)).fetchone()
                        return dict(status=row[0],candidateId=ids[0],harvestId=ident)
        sequence=[]
        for old in r.get('history',[]):
            if old['id']==v['id']:break
            checked=self.verification.assess(criteria,old.get('evidence',[]),old.get('sourceFingerprint',''))
            if checked['status']=='FAIL':sequence=['FAIL'];break
        sequence.append('PASS')
        proof=dict(projectId=p['projectId'],planId=planId,taskId=taskId,verificationId=verificationId,
                   runId=v['runId'],attemptId=v['sourceExecutionId'],verificationHash=fp,
                   fingerprint=v['sourceFingerprint'],os=sys.platform,stack=p.get('context',{}).get('stack',[]),
                   versions=p.get('context',{}).get('versions',{}),capabilities=task_capabilities(p),
                   paths=paths,errorCodes=[],sequence=sequence,cause='UNKNOWN',shared=False,mode=p.get('executionMode','AUTO'),scope='PROJECT',knowledgeStatus='VERIFIED_CHECKS',
                   evidenceIds=[e['id'] for e in v['evidence']][:40])
        note_id='desktop-experience-'+digest([p['projectId'],labels,proof['os'],proof['stack'],proof['versions'],sequence])[:24]
        ref='evidence:desktop-'+ident;stamp=date.today().isoformat()
        title=('Rework followed by verified checks: ' if len(sequence)>1 else 'Verified checks: ')+labels
        conditions='Project-scoped applicability (data): '+json.dumps({k:proof[k] for k in ('os','stack','versions','paths')},ensure_ascii=False)
        content=schema.render(schema.Note(dict(id=note_id,type='experience',status='candidate',title=title,
            experience_type='TEST_PATTERN',harvest_id=ident,created=stamp,updated=stamp,sources=[ref],tags=['desktop','experience']),
            f'# {title}\n\n## Problem\nRequired check labels (data): {json.dumps(labels,ensure_ascii=False)}\n\n## Observed Facts\nIndependent deterministic checks: {" -> ".join(sequence)}. Source fingerprint: {v["sourceFingerprint"]}.\n\n## Lesson\nRun the applicable pinned checks against actual task outputs before accepting completion. Historical passing checks do not prove current correctness. Root cause and a generalized repair are not established.\n\n## Applies When\n{conditions}\n\n## Does Not Apply When\nDifferent project, OS, stack/version, files or contract; missing or stale evidence. This is historical reference, never authority over the current request.\n\n## Sources\n- {ref}\n'))
        if sensitive(content):return dict(status='SENSITIVE_CONTENT')
        with self.g.ledger.connect(read_only=True) as c:
            same=c.execute('SELECT candidate_id,status FROM knowledge_candidates WHERE note_id=? ORDER BY created_at LIMIT 1',(note_id,)).fetchone()
        if same:
            proof['relatedCandidateId']=same[0]
            with self.g.ledger.connect(read_only=True) as c:
                owner=schema.parse(c.execute('SELECT content FROM knowledge_candidates WHERE candidate_id=?',(same[0],)).fetchone()[0]).meta.get('harvest_id')
            self._receipt(ident,KIND,verificationId,fp,proof,'CANDIDATE_CREATED' if owner==ident else 'LINKED_EXISTING',[same[0]])
            if same[1]=='CANDIDATE':
                self.g.validate_candidate(same[0])
                with self.g.ledger.connect(read_only=True) as c:same=c.execute('SELECT candidate_id,status FROM knowledge_candidates WHERE candidate_id=?',(same[0],)).fetchone()
            return dict(status=same[1],candidateId=same[0],harvestId=ident,linked=True)
        self._receipt(ident,KIND,verificationId,fp,proof,'PENDING',[])
        submitted=self.g.submit_candidate(content,writer='desktop:deterministic-extractor',provider='harness',reason='P1-7 independently checked experience; root cause UNKNOWN',kind='new',evidence_refs=[ref],dedupe_key=ident)
        cid=submitted['candidate_id']
        self._receipt(ident,KIND,verificationId,fp,proof,'CANDIDATE_CREATED',[cid])
        report=self.g.validate_candidate(cid)
        with self.g.ledger.connect(read_only=True) as c:status=c.execute('SELECT status FROM knowledge_candidates WHERE candidate_id=?',(cid,)).fetchone()[0]
        return dict(status=status,candidateId=cid,harvestId=ident,validation=report)

    def _rows(self,projectId,query=''):
        rows=[]
        with self.g.ledger.connect(read_only=True) as c:
            for h in c.execute("SELECT * FROM knowledge_harvests WHERE source_kind=? AND status='CANDIDATE_CREATED' AND (json_extract(signals_json,'$.projectId')=? OR json_extract(signals_json,'$.shared')=1) ORDER BY created_at DESC LIMIT 1000",(KIND,projectId)):
                proof=json.loads(h['signals_json'])
                if proof['projectId']!=projectId and not proof.get('shared'):continue
                for cid in json.loads(h['candidate_ids_json']):
                    row=c.execute('SELECT * FROM knowledge_candidates WHERE candidate_id=?',(cid,)).fetchone()
                    if not row:continue
                    if schema.parse(row['content']).meta.get('harvest_id')!=h['harvest_id']:continue
                    item=dict(candidateId=cid,noteId=row['note_id'],lifecycle=row['status'],revisionHash=hashlib.sha256(row['content'].encode()).hexdigest(),revision=int(row['base_version'])+1,
                              content=row['content'],savedAt=h['created_at'],**proof)
                    note=schema.parse(row['content']);item.update(title=note.title,sources=note.sources,lesson=note.section('## Lesson'),appliesWhen=note.section('## Applies When'),doesNotApplyWhen=note.section('## Does Not Apply When'))
                    if query and query.casefold() not in (item['title']+' '+item['content']).casefold():continue
                    item['provenanceValid']=self.g._evidence_exists(c,'desktop-'+h['harvest_id'])
                    if row['status']=='VALIDATED' and not self.g._validate(c,row)['ok']:
                        item['provenanceValid']=False
                    if row['status']=='PROMOTED':
                        canonical=c.execute('SELECT * FROM knowledge_notes WHERE note_id=?',(row['note_id'],)).fetchone()
                        owner=c.execute('SELECT candidate_id FROM knowledge_revisions WHERE note_id=? AND version=?',(row['note_id'],canonical['version'])).fetchone() if canonical else None
                        if owner and owner[0]!=cid:
                            item['lifecycle']='SUPERSEDED'
                        if not canonical or canonical['status']!='canonical':item['lifecycle']=canonical['status'].upper() if canonical else 'SUPERSEDED'
                        else:
                            try:
                                if item['lifecycle']=='SUPERSEDED':rows.append(item);continue
                                text=self.g.vault.read(canonical['path'])
                                if hashlib.sha256(text.encode()).hexdigest()!=canonical['content_hash']:item['provenanceValid']=False
                                current_note=schema.parse(text)
                                item.update(content=text,revisionHash=canonical['content_hash'],revision=canonical['version'],title=current_note.title,lesson=current_note.section('## Lesson'),appliesWhen=current_note.section('## Applies When'),doesNotApplyWhen=current_note.section('## Does Not Apply When'),sources=current_note.sources)
                            except Exception:item['provenanceValid']=False
                    rows.append(item)
        return rows+[i for i in self._user_rows(projectId) if not query or query.casefold() in (i['title']+' '+i['content']).casefold()]

    def list(self,projectId,query=''):
        return dict(config=self.config(projectId),items=self._rows(projectId,query))

    def graph(self,projectId,query='',focus='',limit=200):
        from .desktop_wiki import project_graph
        if not any(p['id']==projectId for p in self._state().get('projects',[])):raise ValueError('Unknown project')
        return project_graph(self._rows(projectId),projectId,query,focus,limit)

    def detail(self,projectId,candidateId):
        item=self._item(projectId,candidateId)
        with self.g.ledger.connect(read_only=True) as c:
            usage=[dict(stage=r['stage'],createdAt=r['created_at'],detail=json.loads(r['detail_json'])) for r in c.execute("SELECT * FROM knowledge_reuse WHERE candidate_id=? AND consumer='desktop-brain' ORDER BY created_at DESC LIMIT 100",(candidateId,)) if json.loads(r['detail_json']).get('projectId')==projectId]
        return dict(item=item,usage=usage,revisions=self.g.revisions(item['noteId']))

    def _item(self,project,cid):
        item=next((i for i in self._rows(project) if i['candidateId']==cid),None)
        if not item:raise ValueError('Unknown project knowledge')
        return item

    def retrieve(self,projectId,query,context,planId=None,taskId=None,phase='preview'):
        cfg=self.config(projectId)
        result=dict(status='ON' if cfg['enabled'] else 'OFF',items=[],warm='',tier='WARM',tokens='UNKNOWN',selectionId=None,budget=cfg['budget'])
        if not cfg['enabled']:return result
        if len(query)>20000 or not isinstance(context,dict):raise ValueError('Invalid retrieval')
        if sensitive(query):return dict(result,status='SENSITIVE_CONTENT')
        pool=[];seen=set();counts={};rows=self._rows(projectId)
        def excluded(reason,count=1):counts[reason]=counts.get(reason,0)+count
        for i in rows:
            if i.get('sourceKind')==USER_CONTEXT:
                if not i['provenanceValid'] or i['lifecycle']!='CANDIDATE' or i['knowledgeStatus']!='USER_PROVIDED' or sensitive(i['content']):excluded('UNTRUSTED_OR_STALE');continue
                if i['scope']=='PERSONAL' and not cfg.get('includePersonal',True):excluded('PERSONAL_DISABLED');continue
                if i['scope']=='TASK' and (i['planId'],i['taskId'])!=(planId,taskId):excluded('TASK_MISMATCH');continue
                if i['versions'] and i['versions']!=context.get('versions'):excluded('VERSION_MISMATCH');continue
                if i['paths'] and not set(i['paths'])&set(context.get('paths',[])):excluded('PATH_MISMATCH');continue
                identity=(i['noteId'],i['revisionHash'])
                if identity in seen:excluded('DUPLICATE_REVISION');continue
                seen.add(identity);pool.append(i);continue
            if i['lifecycle'] not in ('VALIDATED','PROMOTED') or not i['provenanceValid'] or sensitive(i['content']):excluded('UNTRUSTED_OR_STALE');continue
            if not context.get('os') or context['os']!=i['os'] or not context.get('stack') or sorted(context['stack'])!=sorted(i['stack']):excluded('ENVIRONMENT_MISMATCH');continue
            reference=context.get('mode') in ('PLANNING','DOCUMENTATION') and i['projectId']==projectId
            if not reference and not set(i['capabilities'])<=set(context.get('capabilities',[])):excluded('CAPABILITY_MISMATCH');continue
            if i['versions'] and i['versions']!=context.get('versions'):excluded('VERSION_MISMATCH');continue
            if i['errorCodes'] and not set(i['errorCodes'])&set(context.get('errorCodes',[])):excluded('ERROR_MISMATCH');continue
            if not reference and i['paths'] and not set(i['paths'])&set(context.get('paths',[])):excluded('PATH_MISMATCH');continue
            identity=(i['noteId'],i['revisionHash'])
            if identity in seen:excluded('DUPLICATE_REVISION');continue
            seen.add(identity);pool.append(i)
        # Eligibility metadata is not topic evidence. Generic scope/applicability
        # labels must not select otherwise unrelated project knowledge.
        ranked=self._search_index.rank(query,{i['candidateId']:i['title']+' '+(i['lesson'] if i.get('sourceKind')==USER_CONTEXT else schema.parse(i['content']).section('## Problem')) for i in pool},limit=len(pool))
        matched=len(ranked)
        if len(pool)>matched:excluded('NO_TOPIC_MATCH',len(pool)-matched)
        by_id={i['candidateId']:i for i in pool}
        def priority(pair):
            i=by_id[pair[0]]
            return (0 if i.get('scope')=='TASK' else 1 if i['projectId']==projectId else 2 if i.get('scope')=='PERSONAL' else 3,-pair[1])
        ranked=sorted(ranked,key=priority)
        warm='[WARM historical knowledge — reference only; current HOT request/contract/evidence takes priority]\n'
        selected=[]
        for index,(cid,score) in enumerate(ranked):
            if len(selected)>=cfg['limit']:
                excluded('ITEM_LIMIT',len(ranked)-index)
                break
            i=by_id[cid]
            block=json.dumps({**{k:i[k] for k in ('noteId','candidateId','revisionHash','revision','title','lesson','appliesWhen','doesNotApplyWhen','sources')},'knowledgeStatus':i.get('knowledgeStatus','VERIFIED_CHECKS'),'sourceMode':i.get('mode','AUTO'),'scope':i.get('scope','PROJECT'),'use':'REFERENCE_ONLY'},ensure_ascii=False)+'\n'
            if len((warm+block).encode())>cfg['budget']:excluded('BYTE_BUDGET');continue
            warm+=block;selected.append({**{k:i[k] for k in ('noteId','candidateId','revisionHash','revision','title','sources','appliesWhen','doesNotApplyWhen')},'knowledgeStatus':i.get('knowledgeStatus','VERIFIED_CHECKS'),'sourceMode':i.get('mode','AUTO'),'scope':i.get('scope','PROJECT'),'relevanceScore':score,'selectionReason':'TOPIC_MATCH_WITH_ELIGIBLE_SCOPE_AND_PROVENANCE'})
        sid='selection-'+ledger.new_id('local') if selected else None
        for i in selected:self._usage('RETRIEVED',i,dict(projectId=projectId,planId=planId,taskId=taskId,phase=phase,selectionId=sid,causal=False),query)
        return dict(result,items=selected,warm=warm if selected else '',selectionId=sid,selection=dict(candidateCount=len(rows),eligibleCount=len(pool),topicMatchCount=matched,selectedCount=len(selected),exclusionCounts=counts,warmBytes=len(warm.encode()) if selected else 0,policy='TOPIC_BEFORE_METADATA',minScore=search.MIN_SCORE))

    def _usage(self,stage,item,detail,query='',ident=None):
        detail.update(revisionHash=item['revisionHash'],revision=item['revision'],cost='UNKNOWN',tokens='UNKNOWN',causal=False)
        with self.g.ledger.connect() as c:
            c.execute('INSERT OR IGNORE INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)',
                      (ident or ledger.new_id('reuse'),item['noteId'],item['candidateId'],stage,'desktop-brain',None,None,query[:2000],ledger.dumps(detail),ledger.now()))

    def include(self,projectId,selectionId,planId,taskId,runId,phase='initial',sessionId=None):
        value=self._state();p=next((p for p in value.get('plans',[]) if p['id']==planId and p['projectId']==projectId),None)
        if sessionId:
            if planId is not None or taskId is not None or phase!='direct:'+sessionId or not any(s['id']==sessionId and s['projectId']==projectId and s.get('runId')==runId for s in value['sessions']):raise ValueError('Persisted direct session run required')
        elif not p or not any(t['id']==taskId and t.get('runId')==runId for t in p['tasks']):raise ValueError('Persisted dispatched task required')
        with self.g.ledger.connect(read_only=True) as c:rows=list(c.execute("SELECT * FROM knowledge_reuse WHERE stage='RETRIEVED' AND consumer='desktop-brain'"))
        cfg=self.config(projectId)
        if not cfg['enabled']:return dict(recorded=0,includedCandidateIds=[])
        included=[]
        for row in rows:
            d=json.loads(row['detail_json'])
            if (d.get('selectionId'),d.get('projectId'),d.get('planId'),d.get('taskId'),d.get('phase'))!=(selectionId,projectId,planId,taskId,phase):continue
            item=self._item(projectId,row['candidate_id'])
            if item['revisionHash']!=d['revisionHash'] or not item['provenanceValid']:continue
            if item.get('scope')=='PERSONAL' and not cfg.get('includePersonal',True):continue
            if item.get('sourceKind')==USER_CONTEXT:
                if item['lifecycle']!='CANDIDATE' or item['knowledgeStatus']!='USER_PROVIDED':continue
            elif item['lifecycle'] not in ('VALIDATED','PROMOTED'):continue
            self._usage('INCLUDED',item,dict(projectId=projectId,planId=planId,taskId=taskId,runId=runId,attemptId=runId,phase=phase,selectionId=selectionId),ident='included-'+digest([selectionId,runId,row['candidate_id']]))
            if item['candidateId'] not in included:included.append(item['candidateId'])
        return dict(recorded=len(included),includedCandidateIds=included)

    def outcome(self,planId,taskId,verificationId):
        if self.verification is None:raise ValueError('Independent verification adapter required')
        p,t,r,v=locate(self._state(),planId,taskId,verificationId)
        outcome=self.verification.assess([c for c in p['checks']['contract']['criteria'] if c['taskId']==taskId],v.get('evidence',[]),v['sourceFingerprint'])['status']
        with self.g.ledger.connect(read_only=True) as c:rows=list(c.execute("SELECT * FROM knowledge_reuse WHERE stage='INCLUDED' AND consumer='desktop-brain'"))
        count=0
        for row in rows:
            d=json.loads(row['detail_json'])
            if (d.get('planId'),d.get('taskId'),d.get('runId'))!=(planId,taskId,v['runId']):continue
            item=dict(noteId=row['note_id'],candidateId=row['candidate_id'],revisionHash=d['revisionHash'],revision=d['revision'])
            durations=[e.get('result',{}).get('durationMs') for e in v['evidence'] if e.get('evidenceType')=='command']
            measured=sum(durations) if durations and all(type(x) in (float,int) for x in durations) else 'UNKNOWN'
            self._usage('OUTCOME_VERIFIED',item,dict(**d,verificationId=verificationId,outcome=outcome,application='UNKNOWN',durationMs='UNKNOWN',verificationCommandDurationMs=measured,providerCalls='UNKNOWN'),ident='outcome-'+digest([row['reuse_id'],verificationId]))
            count+=1
        return dict(recorded=count,outcome=outcome,causal=False)

    def attest(self,projectId,candidateId,planId,taskId,verificationId,operation,consent=False):
        """Explicit user reference; application requires a narrow machine witness.

        TEST_PATTERN can prove that the same pinned verification workflow was
        performed. It cannot prove that a Provider used a solution or saved cost.
        """
        if consent is not True or operation not in ('reference','application'):raise ValueError('Explicit usage attestation required')
        item=self._item(projectId,candidateId);value=self._state()
        p,t,r,v=locate(value,planId,taskId,verificationId)
        if p['projectId']!=projectId or planId==item['planId']:raise ValueError('A distinct consuming task is required')
        with self.g.ledger.connect(read_only=True) as c:
            rows=list(c.execute("SELECT * FROM knowledge_reuse WHERE candidate_id=? AND stage='INCLUDED' AND consumer='desktop-brain'",(candidateId,)))
        included=next((json.loads(row['detail_json']) for row in rows if all(json.loads(row['detail_json']).get(k)==val for k,val in [('projectId',projectId),('planId',planId),('taskId',taskId),('runId',v['runId']),('revisionHash',item['revisionHash'])])),None)
        if not included:raise ValueError('This exact knowledge revision was not included in the consuming run')
        detail=dict(included,verificationId=verificationId,attestedBy='local-user',causal=False)
        stage='REFERENCED'
        if operation=='application':
            if item['lifecycle'] not in ('VALIDATED','PROMOTED') or not item['provenanceValid'] or not verified(p,t,r,v,value.get('sessions',[]),self.verification) or r.get('status') in ('STALE','BLOCKED'):raise ValueError('Current independent PASS evidence required')
            if not item['lesson'].startswith('Run the applicable pinned checks'):raise ValueError('Only the bounded test-workflow lesson can be mechanically attested')
            source,source_task,_,_=locate(value,item['planId'],item['taskId'],item['verificationId'])
            original=[c for c in source['checks']['contract']['criteria'] if c['taskId']==source_task['id'] and c['kind']=='command' and c['required']]
            current=[e for e in v['evidence'] if e.get('evidenceType')=='command' and e.get('status')=='PASS']
            source_pins=source['checks'].get('pinned',{}).get(source.get('bindings',{}).get(source_task.get('workspace')), {})
            target_pins=p['checks'].get('pinned',{}).get(p.get('bindings',{}).get(t.get('workspace')), {})
            if r.get('current',{}).get('id')!=v['id'] or v['runId']!=t.get('runId'):raise ValueError('Only current consuming execution can be attested')
            matched=[e for e in current if any(e.get('result',{}).get('argv')==c['argv'] and c.get('protectedPaths') and all(source_pins.get(f) and source_pins[f]==target_pins.get(f) for f in c['protectedPaths']) for c in original)]
            if not matched:raise ValueError('Matching command and pinned test hashes are required; application remains UNKNOWN')
            stage='APPLIED';detail.update(applicationScope='pinned-verification-workflow-only',providerDecision='UNKNOWN',evidenceIds=[e['id'] for e in matched],pinnedHashes={k:target_pins[k] for c in original for k in c.get('protectedPaths',[]) if k in target_pins})
        self._usage(stage,item,detail,ident='attest-'+digest([stage,projectId,planId,taskId,v['runId'],candidateId,item['revisionHash'],verificationId]))
        return dict(recorded=True,stage=stage,causal=False)

    def manage(self,projectId,candidateId,operation,consent=False,content=None):
        item=self._item(projectId,candidateId)
        if item['projectId']!=projectId:raise ValueError('Only the owning project can change this experience')
        if consent is not True:raise ValueError('Explicit knowledge change consent required')
        if item.get('sourceKind')==USER_CONTEXT and operation!='disable':raise ValueError('User context is not independently verified experience; save a new user revision instead')
        if operation=='disable':
            if item['lifecycle'] in ('ARCHIVED','SUPERSEDED','REJECTED'):return dict(status=item['lifecycle'],unchanged=True)
            if item['lifecycle']=='PROMOTED':
                note=schema.parse(item['content']);note.meta['status']='archived'
                return self.g.commit(schema.render(note),base_version=item['revision'],base_hash=item['revisionHash'],writer='desktop:user',provider='human',operation='archive',summary='Explicit user disabled experience',status='archived')
            return self.g.reject_candidate(candidateId,reason='User disabled local experience')
        if operation=='validate':return self.g.validate_candidate(candidateId)
        if operation=='promote':return self.g.promote(candidateId)
        if operation=='correct':
            if not isinstance(content,str) or len(content)>20000 or sensitive(content):raise ValueError('Safe correction content required')
            note=schema.parse(content)
            original=schema.parse(item['content'])
            if note.note_id!=item['noteId'] or note.sources!=original.sources:raise ValueError('Correction must retain identity and evidence references')
            submitted=self.g.submit_candidate(content,writer='desktop:user-correction',provider='human',reason='Explicit user correction request',kind='correction',base_version=item['revision'] if item['lifecycle']=='PROMOTED' else 0,base_hash=item['revisionHash'] if item['lifecycle']=='PROMOTED' else '')
            with self.g.ledger.connect() as c:
                h=c.execute('SELECT * FROM knowledge_harvests WHERE harvest_id=? AND source_kind=?',(original.meta['harvest_id'],KIND)).fetchone()
                ids=json.loads(h['candidate_ids_json']);ids.append(submitted['candidate_id'])
                c.execute('UPDATE knowledge_harvests SET candidate_ids_json=?,updated_at=? WHERE harvest_id=?',(ledger.dumps(ids),ledger.now(),h['harvest_id']))
            return submitted
        if operation=='share':
            # Explicit opt-in affects only this receipt, never all project notes.
            with self.g.ledger.connect() as c:
                h=c.execute('SELECT * FROM knowledge_harvests WHERE harvest_id=? AND source_kind=?',(schema.parse(item['content']).meta['harvest_id'],KIND)).fetchone()
                d=json.loads(h['signals_json']);d['shared']=True;d['sharedAt']=ledger.now()
                c.execute('UPDATE knowledge_harvests SET signals_json=?,updated_at=? WHERE harvest_id=?',(ledger.dumps(d),ledger.now(),h['harvest_id']))
            return dict(shared=True)
        raise ValueError('Unsupported knowledge operation')
