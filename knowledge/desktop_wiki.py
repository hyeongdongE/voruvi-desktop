"""Read-only project Wiki projection. A drawn relationship is never a truth/authority claim."""
from __future__ import annotations
import hashlib
import re
from collections import defaultdict
from . import schema

ARCHITECTURE={
    'raw':'raw/ (immutable source documents; never rewritten by this projection)',
    'wiki':'wiki/ (Gateway-controlled compiled pages and separately staged candidates)',
    'schema':'_system/AGENTS.md (existing Gateway conventions and trust policy)',
    'index':'wiki/index.md (canonical catalog); graph catalog also labels unadopted candidates',
    'log':'wiki/log.md (existing append-only Gateway changes)',
    'queryPolicy':'Index first, then read selected pages and cite original sources. Candidates are not verified truth. Current request, permissions and Evidence take priority.',
}

def _links(content):
    """Only authored references, never links shown in fenced/inline code examples."""
    body=schema.parse(content).body
    lines=[];fence=None
    for line in body.splitlines():
        match=re.match(r'^\s{0,3}(`{3,}|~{3,})',line)
        if match:
            mark=match[1]
            if fence is None:fence=(mark[0],len(mark))
            elif mark[0]==fence[0] and len(mark)>=fence[1]:fence=None
            continue
        if fence is None and not line.startswith(('    ','\t')):lines.append(line)
    return schema.WIKILINK.findall(re.sub(r'(`+).*?\1','', '\n'.join(lines)))

def project_graph(items,project_id,query='',focus='',limit=200):
    if not isinstance(query,str) or len(query)>2000 or not isinstance(focus,str) or len(focus)>250 or type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid Wiki query')
    rows=sorted((i for i in items if i.get('projectId')==project_id),key=lambda i:(str(i.get('title','')).casefold(),str(i['candidateId'])))
    rows.sort(key=lambda i:i.get('savedAt') or '',reverse=True)
    nodes={};edges={};aliases=defaultdict(set);groups=defaultdict(list)
    health=dict(missingLinks=0,ambiguousLinks=0,invalidProvenance=0,orphans=0)
    catalog=[]
    for item in rows:
        ident='knowledge:'+item['candidateId'];title=item.get('title') or '제목 없는 지식'
        current=item.get('lifecycle') in ('CANDIDATE','VALIDATED','PROMOTED')
        nodes[ident]=dict(id=ident,title=title,kind='knowledge',candidateId=item['candidateId'],revision=item.get('revision'),revisionHash=item.get('revisionHash'),status=item.get('knowledgeStatus','UNKNOWN'),lifecycle=item.get('lifecycle','UNKNOWN'),provenanceValid=item.get('provenanceValid') is True,current=current)
        catalog.append(dict(nodes[ident],summary=str(item.get('lesson',''))[:200],savedAt=item.get('savedAt')))
        for key in (item['candidateId'],item.get('noteId'),title):
            if key:aliases[str(key).casefold()].add(ident)
        if item.get('contextKey'):groups[item['contextKey']].append(item)
    def edge(source,target,kind,basis):
        if source!=target:
            key=(source,target,kind);edges[key]=dict(id='edge:'+hashlib.sha256(str(key).encode()).hexdigest()[:24],source=source,target=target,kind=kind,basis=basis)
    for item in rows:
        ident='knowledge:'+item['candidateId']
        if item.get('provenanceValid') is not True:health['invalidProvenance']+=1;continue
        for ref in sorted(set(s for s in item.get('sources',[]) if isinstance(s,str) and s)):
            source='source:'+hashlib.sha256(ref.encode()).hexdigest()
            if source not in nodes:nodes[source]=dict(id=source,title='검증 기록' if ref.startswith('evidence:') else '기록된 원문',kind='source',sourceRef=ref,status='DECLARED_SOURCE')
            edge(ident,source,'cites',dict(type='source-metadata',reference=ref,revisionHash=item.get('revisionHash')))
        for link in set(_links(item.get('content',''))):
            matches=aliases.get(link.strip().casefold(),set())
            if len(matches)==1:edge(ident,next(iter(matches)),'references',dict(type='explicit-wikilink',reference=link,revisionHash=item.get('revisionHash')))
            elif matches:health['ambiguousLinks']+=1
            else:health['missingLinks']+=1
    for versions in groups.values():
        versions=sorted(versions,key=lambda i:(i.get('revision',0),i['candidateId']))
        for old,new in zip(versions,versions[1:]):
            if old.get('provenanceValid') is True and new.get('provenanceValid') is True and old.get('revision',0)<new.get('revision',0):
                edge('knowledge:'+new['candidateId'],'knowledge:'+old['candidateId'],'revisionOf',dict(type='recorded-context-lineage',contextKey=new['contextKey'],previousRevision=old.get('revision'),revision=new.get('revision')))
    adjacent=defaultdict(set)
    for e in edges.values():adjacent[e['source']].add(e['target']);adjacent[e['target']].add(e['source'])
    health['orphans']=sum(not adjacent[n['id']] for n in catalog)
    text=query.strip().casefold()
    matches=[n['id'] for n in catalog] if not text else [n['id'] for n,item in zip(catalog,rows) if text in (n['title']+' '+schema.parse(item.get('content','')).body+' '+n['summary']).casefold()]
    if focus:matches=[focus] if focus in nodes else []
    selected=list(dict.fromkeys(matches[:limit]))
    for ident in list(selected):
        for neighbor in sorted(adjacent[ident]):
            if len(selected)>=limit:break
            if neighbor not in selected:selected.append(neighbor)
    match_ids=set(matches)
    catalog_matches=[n for n in catalog if n['id'] in match_ids]
    visible_catalog=catalog_matches[:limit]
    selected_set=set(selected)
    visible_edges=[e for e in edges.values() if e['source'] in selected_set and e['target'] in selected_set]
    return dict(projectId=project_id,nodes=[nodes[n] for n in selected],edges=visible_edges,catalog=visible_catalog,catalogTotal=len(catalog_matches),catalogTruncated=len(visible_catalog)<len(catalog_matches),health=health,architecture=ARCHITECTURE.copy(),totalKnowledge=len(rows),totalNodes=len(nodes),truncated=len(selected)<(len(nodes) if not query and not focus else len(set(matches)|{n for m in matches for n in adjacent[m]})),limit=limit)
