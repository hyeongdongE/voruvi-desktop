"""User-owned local work records; independent of Company evidence and AI execution."""
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone

MAX_STATE = 4 * 1024 * 1024
FACTS = frozenset(('size', 'rows', 'columns', 'inconsistentRows', 'lines', 'width', 'height', 'paragraphs', 'tables', 'slides', 'sheets', 'formulas', 'formulaErrors', 'missingFormulaCache', 'words', 'outOfBoundsShapes', 'checkedSumFormulas', 'sumMismatches','sections','pageWidthMm','pageHeightMm','slideWidthMm','slideHeightMm','worksheetRows','nonEmptyCells'))


def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex


def text(value, maximum=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or '\0' in value:
        raise ValueError('Invalid text')
    return value.strip()


def exact(body, keys):
    if not isinstance(body, dict) or set(body) != set(keys): raise ValueError('Invalid fields')


def find(rows, key):
    row = next((r for r in rows if r['id'] == key), None)
    if row is None: raise ValueError('Record not found')
    return row


def criterion(body):
    exact(body, ('label', 'kind', 'fact', 'operator', 'value'))
    result = {'id': uid(), 'label': text(body['label'], 300), 'kind': body['kind']}
    if body['kind'] == 'human':
        if any(body[k] is not None for k in ('fact', 'operator', 'value')): raise ValueError('Unexpected manual fields')
    elif body['kind'] == 'literal':
        if body['fact'] is not None or body['operator'] is not None:raise ValueError('Invalid literal fields')
        result['value']=text(body['value'],300)
    elif body['kind'] == 'machine':
        if body['fact'] not in FACTS or body['operator'] not in ('eq','min','max') or type(body['value']) is not int or not 0 <= body['value'] <= 10**12:
            raise ValueError('Invalid numeric criterion')
        result.update(fact=body['fact'], operator=body['operator'], value=body['value'])
    else: raise ValueError('Invalid criterion kind')
    return result


def evaluate(rule, report):
    if not report:return 'NOT_RUN'
    if rule['kind']=='literal':
        value=report.get('literalMatches',{}).get(rule['id'])
        return 'PASS' if value is True else 'FAIL' if value is False else 'UNVERIFIED'
    if rule['kind'] != 'machine': return 'NOT_RUN'
    value = report['size'] if rule['fact'] == 'size' else report.get('facts', {}).get(rule['fact'])
    if type(value) is not int: return 'UNVERIFIED'
    expected = rule['value']
    return 'PASS' if {'eq': value == expected, 'min': value >= expected, 'max': value <= expected}[rule['operator']] else 'FAIL'


def archive_work(work):
    history=work.setdefault('history',[])
    if len(history)>=50:raise ValueError('Work version limit')
    history.append({'version':work['version'],'title':work['title'],'goal':work['goal'],'criteria':[dict(r) for r in work['criteria']]})


def fresh_work(title, goal, criteria=()):
    return {'id': uid(), 'title': title, 'goal': goal, 'version': 1, 'status':'OPEN', 'history':[], 'criteria': [{**r, 'id': uid()} for r in criteria], 'artifacts': [], 'reviews': [], 'opinions':[], 'createdAt': now()}


class PersonalWorkspace:
    def __init__(self, path): self.path = path

    def action(self, op, body):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS personal_workspace (id INTEGER PRIMARY KEY CHECK (id=1), revision INTEGER NOT NULL, data TEXT NOT NULL)')
            db.execute('INSERT OR IGNORE INTO personal_workspace VALUES (1,0,?)', (json.dumps({'works':[], 'knowledge':[], 'templates':[]}),))
            db.commit()
            db.execute('BEGIN IMMEDIATE')
            revision, raw = db.execute('SELECT revision,data FROM personal_workspace WHERE id=1').fetchone()
            state = json.loads(raw)
            if op == 'list':
                exact(body, ())
                return {'revision':revision, **state}
            if op == 'brief':
                exact(body, ('workId','knowledgeIds'))
                work = find(state['works'], body['workId'])
                ids = body['knowledgeIds']
                if not isinstance(ids,list) or len(ids)>10 or len(set(ids))!=len(ids): raise ValueError('Invalid knowledge selection')
                selected = [find(state['knowledge'], v) for v in ids]
                lines = [work['title'], work['goal'], 'Requirements:'] + [f'- {r["label"]}' + (f' ({r["fact"]} {r["operator"]} {r["value"]})' if r['kind']=='machine' else f' (required literal: {r["value"]})' if r['kind']=='literal' else '') for r in work['criteria']]
                if selected: lines += ['User-provided reference notes (not independently verified):'] + [f'{v["title"]}: {v["content"]}' for v in selected]
                return {'brief':'\n'.join(lines), 'workVersion':work['version']}
            if not isinstance(body,dict) or type(body.get('revision')) is not int or body['revision'] != revision: raise ValueError('Refresh workspace before changing it')
            body = {k:v for k,v in body.items() if k != 'revision'}
            works, knowledge, templates = state['works'], state['knowledge'], state['templates']
            if op == 'create':
                exact(body, ('title','goal'))
                if len(works)>=100: raise ValueError('Work limit')
                work = fresh_work(text(body['title'],150),text(body['goal']))
                works.append(work)
            elif op == 'knowledge':
                exact(body, ('title','content'))
                if len(knowledge)>=100: raise ValueError('Knowledge limit')
                knowledge.append({'id':uid(),'title':text(body['title'],150),'content':text(body['content']), 'createdAt':now()})
            elif op == 'repeat':
                exact(body, ('templateId',))
                template = find(templates,body['templateId'])
                if len(works)>=100: raise ValueError('Work limit')
                work = fresh_work(template['title'],template['goal'],template['criteria'])
                works.append(work)
            else:
                work = find(works,body.get('workId'))
                if op == 'requirement':
                    exact(body, ('workId','criterion'))
                    if len(work['criteria'])>=30: raise ValueError('Requirement limit')
                    new_rule=criterion(body['criterion']);archive_work(work);work['criteria'].append(new_rule); work['version']+=1
                elif op == 'status':
                    exact(body, ('workId','status'))
                    if body['status'] not in ('OPEN','CLOSED_BY_USER'):raise ValueError('Invalid status')
                    work['status']=body['status']
                elif op == 'learn':
                    exact(body, ('workId','content'))
                    if len(knowledge)>=100:raise ValueError('Knowledge limit')
                    knowledge.append({'id':uid(),'title':work['title'],'content':text(body['content']),'sourceWorkId':work['id'],'sourceWorkVersion':work['version'],'createdAt':now()})
                elif op == 'goal':
                    exact(body, ('workId','title','goal'))
                    title=text(body['title'],150);goal=text(body['goal']);archive_work(work);work['title']=title;work['goal']=goal;work['version']+=1
                elif op == 'attach':
                    exact(body, ('workId','artifactId','report'))
                    report = body['report']
                    if not isinstance(report,dict) or len(json.dumps(report)) > 100000: raise ValueError('Invalid report')
                    if body['artifactId'] is None:
                        if len(work['artifacts'])>=20: raise ValueError('Artifact limit')
                        work['artifacts'].append({'id':uid(),'version':1,'report':report,'history':[]})
                    else:
                        artifact=find(work['artifacts'],body['artifactId'])
                        if artifact['report']['sha256']!=report['sha256']:
                            history=artifact.setdefault('history',[])
                            if len(history)>=20:raise ValueError('Artifact version limit')
                            history.append({'version':artifact['version'],'report':artifact['report']})
                            artifact['version']+=1
                        artifact['report']=report
                elif op == 'review':
                    exact(body, ('workId','criterionId','artifactId','status','note'))
                    rule=find(work['criteria'],body['criterionId']);artifact=find(work['artifacts'],body['artifactId'])
                    if rule['kind']!='human' or body['status'] not in ('PASS','FAIL','UNVERIFIED'): raise ValueError('Invalid review')
                    if len(work['reviews'])>=100: raise ValueError('Review limit')
                    work['reviews'].append({'criterionId':rule['id'],'artifactId':artifact['id'],'artifactVersion':artifact['version'],'workVersion':work['version'],'status':body['status'],'note':text(body['note'],1000),'source':'USER_REVIEW','at':now()})
                elif op == 'opinion':
                    exact(body, ('workId','artifactId','provider','note'))
                    artifact=find(work['artifacts'],body['artifactId'])
                    opinions=work.setdefault('opinions',[])
                    if len(opinions)>=30:raise ValueError('Opinion limit')
                    opinions.append({'artifactId':artifact['id'],'artifactVersion':artifact['version'],'workVersion':work['version'],'provider':text(body['provider'],150),'note':text(body['note'],4000),'source':'USER_IMPORTED_AI_OPINION','at':now()})
                elif op == 'template':
                    exact(body, ('workId','name'))
                    if len(templates)>=100: raise ValueError('Template limit')
                    templates.append({'id':uid(),'name':text(body['name'],150),'title':work['title'],'goal':work['goal'],'criteria':work['criteria'],'createdAt':now()})
                else: raise ValueError('Unknown workspace action')
            raw=json.dumps(state,ensure_ascii=False)
            if len(raw.encode())>MAX_STATE: raise ValueError('Workspace storage limit')
            db.execute('UPDATE personal_workspace SET revision=?,data=? WHERE id=1',(revision+1,raw))
            return {'revision':revision+1,**state}


def project_checks(state):
    for work in state['works']:
        for artifact in work['artifacts']:
            artifact['requirements'] = []
            for rule in work['criteria']:
                relevant = [r for r in work['reviews'] if r['criterionId']==rule['id'] and r['artifactId']==artifact['id']]
                latest = relevant[-1] if relevant else None
                if rule['kind']!='human': status=evaluate(rule,artifact['report'])
                elif latest and latest['artifactVersion']==artifact['version'] and latest['workVersion']==work['version']: status=latest['status']
                elif latest: status='STALE'
                else: status='NOT_RUN'
                artifact['requirements'].append({'criterionId':rule['id'],'status':status,'source':'SNAPSHOT_MEASUREMENT' if rule['kind']!='human' else 'USER_REVIEW','note':latest['note'] if latest else None})
    return state
