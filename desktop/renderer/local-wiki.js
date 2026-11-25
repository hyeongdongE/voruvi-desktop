(function(root){
 'use strict';const I=globalThis.SupervisorI18n||{text:v=>v,fragment:v=>v,labels:v=>v,html:(s,...v)=>s.reduce((o,p,i)=>o+p+(i<v.length?v[i]:''),'')};
 const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const button=(action,text,value='',disabled=false)=>`<button class="btn" type="button" data-action="${action}" data-value="${escape(value)}" ${disabled?'disabled':''}>${escape(text)}</button>`;
 const relation=I.labels({cites:'출처 참조',references:'명시적 참조',revisionOf:'이전 버전'});
 let cy=null,host=null,project=null,signature=null,resize=null,pendingViewport=null;const views=new Map();
 const theme=root.matchMedia?.('(prefers-color-scheme: dark)');
 function updateTheme(){if(cy){const accent=root.document&&root.getComputedStyle?.(root.document.documentElement).getPropertyValue('--accent').trim();cy.style().selector('node').style({color:theme?.matches?'#E5E4E2':'#3F3530'}).selector('node[kind="knowledge"]').style({'background-color':accent||(theme?.matches?'#9BCDB6':'#2E6553')}).update();}}
 theme?.addEventListener?.('change',updateTheme);
 function state(s){return s.wiki||(s.wiki={query:'',busy:false});}
 function trust(n){return n.kind==='source'?I.text('기록된 출처'):n.provenanceValid===false?I.text('출처 확인 필요'):n.current===false?I.text('이전·비활성 기록'):n.status==='VERIFIED_CHECKS'?I.text('검사 근거 있음'):I.text('참고 지식');}
 function nodeTitle(node){if(node?.kind==='source'&&node.title==='검증 기록')return I.text('검증 기록');if(node?.kind==='source'&&node.title==='기록된 원문')return I.text('기록된 원문');return node?.title||'';}
 function body(item){
  const raw=String(item.content||'');
  // Backend-parsed user context is a display projection; the complete stored
  // document remains available below. Unknown or mismatched envelopes stay raw.
  const header=raw.match(/^---\r?\n([\s\S]{0,16384}?)\r?\n---(?:\r?\n|$)/);
  if(!header||!item.noteId||!header[1].split(/\r?\n/).includes('id: '+item.noteId))return raw;
  const content=raw.slice(header[0].length).replace(/^\s*\n/,'');
  if(item.sourceKind==='desktop-user-context-v1'){
   const section=content.match(/^## User Context\r?\n([\s\S]*?)(?=^## |$(?![\s\S]))/m);
   return item.provenanceValid!==false&&typeof item.lesson==='string'&&item.lesson&&section?.[1].trim()===item.lesson?item.lesson:raw;
  }
  if(item.knowledgeStatus==='VERIFIED_CHECKS'&&String(item.noteId).startsWith('desktop-experience-')){
   const section=content.match(/^## Lesson\r?\n([\s\S]*?)(?=^## |$(?![\s\S]))/m);
   return item.provenanceValid!==false&&typeof item.lesson==='string'&&item.lesson&&section?.[1].trim()===item.lesson?item.lesson:raw;
  }
  const lines=content.split(/\r?\n/);return lines[0]==='# '+item.title?lines.slice(1).join('\n').replace(/^\n+/,''):content;
 }
 function activeGraph(s){const graph=state(s).graph;return graph?.projectId===s.localProjectId?graph:null;}
 function scopedGraph(s,graph){return graph?.projectId===s.localProjectId?graph:null;}
 function canvasGraph(s){const w=state(s);return w.appliedQuery?scopedGraph(s,w.overview):activeGraph(s);}
 function selectedNode(s){const w=state(s);return w.selection?.projectId===s.localProjectId&&w.selection?.node.id===w.selected?w.selection.node:null;}
 function edgeDetail(g,edge){const from=g.nodes.find(n=>n.id===edge.source),to=g.nodes.find(n=>n.id===edge.target),basis=({'source-metadata':I.text('지식에 기록된 원문 출처를 가리켜요.'),'explicit-wikilink':I.text('본문에 작성된 링크로 연결됐어요.'),'recorded-context-lineage':I.text('같은 지식의 이전 버전으로 기록돼 있어요.')})[edge.basis?.type]||I.text('저장된 참조 기록으로 연결됐어요.');return I.html`<aside class="wiki-detail" data-testid="wiki-edge-detail" aria-label="지식 연결 설명"><div class="wiki-detail-heading"><h2>${escape(relation[edge.kind]||I.text('기록된 연결'))}</h2>${button('wiki-close',I.text('닫기'))}</div><p>${escape(nodeTitle(from))} → ${escape(nodeTitle(to))}</p><p>${escape(basis)}</p>${edge.basis?.reference?`<p class="wiki-source">${escape(edge.basis.reference)}</p>`:''}<p class="caption">저장된 기록을 바탕으로 표시한 연결이에요.</p></aside>`;}
 function catalog(w,g,p){
  if(!p)return I.fragment('<p>왼쪽에서 프로젝트를 선택하면 저장된 지식을 볼 수 있어요.</p>');
  if(!g)return '';
  const filtering=w.filter&&w.filter!=='all',entries=(g.catalog||[]).filter(n=>!filtering||(w.filter==='previous'?n.current===false:n.current!==false)),searching=!!w.appliedQuery;
  if(!searching&&!filtering&&!entries.length)return I.html`<section class="wiki-empty"><h2>아직 표시할 지식이 없어요.</h2><p>저장한 메모와 출처·검증 근거가 기록된 경험을 여기서 찾아볼 수 있어요.</p>${button('local-new',I.text('새 대화'))}</section>`;
  const row=n=>{
   const saved=typeof n.savedAt==='string'?Date.parse(n.savedAt):NaN;
   const date=Number.isFinite(saved)?new Date(saved).toLocaleDateString(I.locale,{month:'short',day:'numeric',year:'numeric'}):'';
   return `<li><button class="wiki-record" type="button" data-action="wiki-node-open" data-value="${escape(n.id)}" aria-current="${w.selected===n.id}" aria-label="${escape(nodeTitle(n))}"><span class="wiki-record-title">${escape(nodeTitle(n))}</span><span class="wiki-record-meta caption">${escape(trust(n))}${date?`<time datetime="${escape(n.savedAt)}">${escape(date)}</time>`:''}</span></button></li>`;
  };
  const visible=entries.slice(0,12);
  const empty=searching?I.text('일치하는 지식이 없어요. 검색어를 바꿔 다시 찾아보세요.'):filtering?I.text('이 조건의 기록이 없어요.'):I.text('아직 표시할 지식이 없어요.');
  return I.html`<section class="wiki-records" aria-labelledby="wiki-records-heading"><div class="wiki-record-heading"><h2 id="wiki-records-heading">${searching?I.text('검색 결과'):I.text('최근 지식')}</h2><label><span class="sr-only">기록 상태</span><select id="wiki-record-filter" data-local-input="wiki-filter"><option value="all">전체</option><option value="current" ${w.filter==='current'?'selected':''}>현재 기록</option><option value="previous" ${w.filter==='previous'?'selected':''}>이전 기록</option></select></label></div>${entries.length?`<ul class="wiki-record-list">${visible.map(row).join('')}</ul>`:`<p class="wiki-empty">${escape(empty)}</p>`}${visible.length<entries.length?I.html`<details class="wiki-catalog" data-disclosure="wiki-catalog-${escape(p.id)}"><summary data-action="advanced-toggle">더 많은 지식 보기</summary><ul class="wiki-record-list">${entries.slice(visible.length).map(row).join('')}</ul></details>`:''}${g.catalogTruncated?I.fragment('<p class="caption">일부 지식만 표시하고 있어요. 검색으로 범위를 좁힐 수 있어요.</p>'):''}</section>`;
 }
 function reader(w,selected){
  const detail=w.detail?.item;
  if(!selected)return I.fragment('<p class="wiki-reader-empty">목록에서 읽을 기록을 선택하세요.</p>');
  return I.html`<article class="wiki-detail wiki-reader" data-testid="wiki-detail" aria-labelledby="wiki-reader-title"><div class="wiki-detail-heading"><h2 id="wiki-reader-title" tabindex="-1">${escape(nodeTitle(selected))}</h2>${button('wiki-close',I.text('기록 목록으로'))}</div><p class="wiki-reader-status">${escape(trust(selected))}</p>${selected.kind==='source'?`<p class="wiki-source">${escape(selected.sourceRef)}</p>`:detail?I.html`<div class="wiki-page-content">${root.SupervisorMarkdown?.render(body(detail),'wiki-'+selected.id)||`<pre>${escape(body(detail))}</pre>`}</div><details class="wiki-sources" data-disclosure="wiki-sources-${escape(selected.id)}"><summary data-action="advanced-toggle">근거와 출처</summary>${detail.sources?.length?`<ul>${detail.sources.map(ref=>`<li>${escape(ref)}</li>`).join('')}</ul>`:I.fragment('<p>이 기록에 저장된 출처가 없어요.</p>')}${detail.provenanceValid===false?I.fragment('<p>출처를 확인하지 못했어요.</p>'):''}<p>버전 ${escape(detail.revision)} · ${escape(detail.lifecycle)}</p><p class="mono">${escape(detail.revisionHash)}</p></details>${detail.knowledgeStatus==='VERIFIED_CHECKS'?I.html`<p class="caption">기록 당시의 검사 경험이에요. 현재 작업의 통과를 뜻하지 않아요.</p><details class="wiki-applicability" data-disclosure="wiki-applicability-${escape(selected.id)}"><summary data-action="advanced-toggle">적용 조건</summary><p>${escape(detail.appliesWhen)}</p><p>${escape(detail.doesNotApplyWhen)}</p></details>`:''}<details class="wiki-original" data-disclosure="wiki-original-${escape(selected.id)}"><summary data-action="advanced-toggle">원문과 기술 정보</summary><pre>${escape(detail.content)}</pre></details>${button('wiki-tab',I.text('이 기록의 연결 보기'),'connections')}`:w.detailError?`<p role="alert">${escape(w.detailError)}</p>`:I.fragment('<p role="status">지식 내용을 확인하고 있어요.</p>')}</article>`;
 }
 function overview(s,w,g){
  if(!g?.nodes?.length)return '';
  const pages=Math.ceil(g.edges.length/50),edgePage=Math.max(0,Math.min(w.edgePage||0,Math.max(0,pages-1)));
  return I.html`<section class="wiki-graph-section" aria-labelledby="wiki-graph-heading"><div class="wiki-section-heading"><h2 id="wiki-graph-heading">지식 그래프</h2>${button('wiki-fit',I.text('화면에 맞추기'))}</div><div class="wiki-canvas-wrap"><div class="wiki-graph" data-testid="wiki-graph" role="img" aria-label="현재 프로젝트의 지식 관계 그래프"></div><p class="wiki-legend"><span>● 지식</span><span>◆ 출처</span><span>선을 누르면 연결 근거를 볼 수 있어요.</span></p></div>${g.edges.length?I.html`<details class="wiki-edge-catalog" data-disclosure="wiki-edge-list-${escape(s.localProjectId)}"><summary data-action="advanced-toggle">연결 목록으로 탐색</summary><ul>${g.edges.slice(edgePage*50,(edgePage+1)*50).map(e=>`<li>${button('wiki-edge-open',`${nodeTitle(g.nodes.find(n=>n.id===e.source))} → ${nodeTitle(g.nodes.find(n=>n.id===e.target))} · ${relation[e.kind]||e.kind}`,e.id)}</li>`).join('')}</ul>${pages>1?I.html`<nav class="wiki-edge-pages" aria-label="연결 목록 페이지">${button('wiki-edges-page',I.text('이전'),String(edgePage-1),edgePage===0)}<span>${edgePage+1} / ${pages}</span>${button('wiki-edges-page',I.text('다음'),String(edgePage+1),edgePage===pages-1)}</nav>`:''}</details>`:''}</section>`;
 }
 function connectionTitle(node){return node.kind==='source'&&node.sourceRef?.startsWith('desktop-user-input:')?I.text('직접 입력한 메모'):nodeTitle(node);}
 function connections(w,g,selected){
  if(!selected)return I.fragment('<p class="wiki-empty">기록을 선택하면 출처와 관련 기록을 볼 수 있어요.</p>');
  const groups=[
   {id:'sources',label:I.text('출처'),items:[]},
   {id:'related',label:I.text('관련 기록'),items:[]},
   {id:'versions',label:I.text('버전 기록'),items:[]}
  ];
  const nodes=new Map((g?.nodes||[]).map(n=>[n.id,n]));
  for(const edge of g?.edges||[]){
   const outgoing=edge.source===selected.id;
   if(!outgoing&&edge.target!==selected.id)continue;
   const node=nodes.get(outgoing?edge.target:edge.source);
   if(!node)continue;
   if(edge.kind==='cites')groups[outgoing?0:1].items.push({node,label:outgoing?I.text('인용한 출처'):I.text('이 출처를 인용한 기록')});
   else if(edge.kind==='references')groups[1].items.push({node,label:outgoing?I.text('참고한 기록'):I.text('이 기록을 참고한 항목')});
   else if(edge.kind==='revisionOf')groups[2].items.push({node,label:outgoing?I.text('이전 버전'):I.text('이후 버전')});
  }
  const groupList=group=>{
   group.items.sort((a,b)=>nodeTitle(a.node).localeCompare(nodeTitle(b.node),I.language||'ko')||a.node.id.localeCompare(b.node.id));
   const row=({node,label})=>`<li><button class="wiki-record wiki-relation" type="button" data-action="wiki-node-open" data-value="${escape(node.id)}"><span class="caption">${escape(label)}</span><span class="wiki-record-title">${escape(connectionTitle(node))}</span></button></li>`;
   if(!group.items.length)return '';
   return I.html`<section><h3>${escape(group.label)}</h3><ul class="wiki-record-list">${group.items.slice(0,6).map(row).join('')}</ul>${group.items.length>6?I.html`<details data-disclosure="wiki-relations-${escape(selected.id)}-${group.id}"><summary data-action="advanced-toggle">연결 더 보기</summary><ul class="wiki-record-list">${group.items.slice(6).map(row).join('')}</ul></details>`:''}</section>`;
  };
  return I.html`<section class="wiki-relations" data-testid="wiki-relations" aria-labelledby="wiki-focus-heading"><div class="wiki-focus"><div><span class="caption">보고 있는 기록</span><h2 id="wiki-focus-heading" tabindex="-1">${escape(connectionTitle(selected))}</h2><p class="caption">${escape(trust(selected))}</p>${selected.kind==='source'?`<p class="wiki-source">${escape(selected.sourceRef)}</p>`:''}</div>${button('wiki-tab',I.text('기록 읽기'),'records')}</div>${w.focusError?`<p role="alert">${escape(w.focusError)} ${button('wiki-focus-retry',I.text('다시 시도'))}</p>`:!g?I.fragment('<p role="status">연결을 불러오는 중이에요.</p>'):groups.every(group=>!group.items.length)?I.fragment('<p class="wiki-empty">기록된 연결이 없어요.</p>'):`<div class="wiki-relation-groups">${groups.map(groupList).join('')}</div>`}${g?.truncated?I.fragment('<p class="caption">연결이 많아 일부만 표시하고 있어요.</p>'):''}</section>`;
 }
 function page(s){
  const w=state(s),g=activeGraph(s),p=(s.local?.projects||[]).find(p=>p.id===s.localProjectId),selected=selectedNode(s),full=canvasGraph(s),edge=full?.edges.find(e=>e.id===w.selectedEdge);
  const tab=w.tab||'records',onRecords=tab==='records';
  return I.html`<div class="page knowledge-page wiki-page" data-testid="wiki-page"><header class="page-heading"><div><h1>내 지식</h1><p>${escape(p?.name||I.text('프로젝트를 선택해 주세요.'))}</p></div></header><nav class="wiki-tabs" aria-label="지식 보기"><button class="btn" type="button" data-action="wiki-tab" data-value="records" data-testid="wiki-records-tab" aria-pressed="${onRecords}">기록</button><button class="btn" type="button" data-action="wiki-tab" data-value="connections" data-testid="wiki-connections-tab" aria-pressed="${!onRecords}">연결</button></nav>${onRecords&&p?I.html`<div class="wiki-toolbar"><label class="search-field" for="wiki-query"><span class="sr-only">지식 검색</span><input id="wiki-query" type="search" data-action="brain-field" data-local-input="wiki-query" placeholder="지식 제목이나 내용 찾기" value="${escape(w.query)}" maxlength="2000"></label>${button('wiki-search',I.text('찾기'))}${button('wiki-refresh',I.text('새로고침'))}</div>`:''}${w.error?`<p role="alert">${escape(w.error)} ${button('wiki-refresh',I.text('다시 시도'))}</p>`:''}${w.busy?I.fragment('<p role="status">지식을 불러오는 중이에요.</p>'):''}
${onRecords?`<div class="wiki-layout${selected?' has-selection':''}">${catalog(w,g,p)}${p&&(g||selected)?reader(w,selected):''}</div>`:`${connections(w,w.focusFor===w.selected?scopedGraph(s,w.focusGraph):null,selected)}${p&&!selected?catalog(w,g,p):''}${p?I.html`<div class="wiki-overview-actions">${button('wiki-overview',w.showOverview?I.text('전체 연결 닫기'):I.text('전체 연결 보기'))}</div>${w.showOverview?(w.overviewBusy?I.fragment('<p role="status">연결을 불러오는 중이에요.</p>'):`${edge?edgeDetail(full,edge):''}${overview(s,w,full)||I.fragment('<p class="wiki-empty">기록된 연결이 없어요.</p>')}`):''}`:''}`}
<details class="wiki-more" data-disclosure="wiki-tools-${escape(s.localProjectId)}"><summary data-action="advanced-toggle">지식 관리와 외부 도구</summary><p>Obsidian은 선택 사항이에요. 지식 그래프는 이 앱 안에서 동작해요.</p>${g?I.html`<details data-disclosure="wiki-structure-${escape(s.localProjectId)}"><summary data-action="advanced-toggle">Wiki 구조와 점검 결과</summary><dl>${Object.entries(g.architecture||{}).map(([k,v])=>`<dt>${escape(k)}</dt><dd>${escape(v)}</dd>`).join('')}</dl><p>누락된 참조 ${g.health?.missingLinks||0} · 모호한 참조 ${g.health?.ambiguousLinks||0} · 출처 확인 필요 ${g.health?.invalidProvenance||0}</p><p>의미적 모순·정확성은 이 구조 점검만으로 검증되지 않아요.</p></details>`:''}${root.SupervisorBrain?.panel(s)||''}</details></div>`;
 }
 function beforeRender(){if(cy&&host?.isConnected){pendingViewport={zoom:cy.zoom(),pan:cy.pan()};resize?.disconnect();cy.unmount();host=null;}}
 function reveal(ident){
  if(!cy||!ident||cy.width()<80||cy.height()<80)return;
  const node=cy.getElementById(ident);if(!node.length)return;
  const b=node.renderedBoundingBox(),width=cy.width(),height=cy.height(),pad=24;
  const shift=(low,high,size)=>high-low>size-pad*2?(size-low-high)/2:low<pad?pad-low:high>size-pad?size-pad-high:0;
  const x=shift(b.x1,b.x2,width),y=shift(b.y1,b.y2,height);if(x||y)cy.panBy({x,y});
 }
 function dispose(){if(cy){views.set(project,{zoom:cy.zoom(),pan:cy.pan(),positions:Object.fromEntries(cy.nodes().map(n=>[n.id(),n.position()]))});if(views.size>8)views.delete(views.keys().next().value);cy.destroy();}resize?.disconnect();cy=null;host=null;project=null;signature=null;}
 function mount(s){const placeholder=root.document?.querySelector('[data-testid=wiki-graph]'),w=state(s),g=canvasGraph(s);
  if(!placeholder||!root.cytoscape){dispose();return null;}
  if(project!==s.localProjectId)dispose();
  host=placeholder;project=s.localProjectId;if(cy){cy.mount(host);if(pendingViewport)cy.viewport(pendingViewport);}else{cy=root.cytoscape({container:host,elements:[],style:[{selector:'node',style:{label:'data(displayTitle)','font-size':12,'font-family':'IBM Plex Sans KR, sans-serif','text-wrap':'wrap','text-max-width':135,'text-valign':'bottom','text-margin-y':9,width:24,height:24,'background-color':'#8E7CC8',color:'#4A3F38'}},{selector:'node[kind="source"]',style:{shape:'diamond',width:18,height:18,'background-color':'#b79862'}},{selector:'node.stale',style:{opacity:0.55}},{selector:'edge',style:{width:1.4,'curve-style':'bezier','line-color':'#9C8D82','target-arrow-shape':'triangle','target-arrow-color':'#9C8D82','arrow-scale':0.65}},{selector:'edge[kind="cites"]',style:{'line-style':'dashed','line-color':'#b79862','target-arrow-color':'#b79862'}},{selector:'edge[kind="revisionOf"]',style:{'line-style':'dotted','line-color':'#7a87a7','target-arrow-color':'#7a87a7'}},{selector:'edge.show-label, edge:selected',style:{label:'data(relationLabel)','font-size':12,'text-background-color':'#F4F2EF','text-background-opacity':0.95,'text-background-padding':4,color:'#1A1310','text-rotation':'autorotate'}},{selector:':selected',style:{'border-width':3,'border-color':'#b79862'}}],minZoom:0.2,maxZoom:3,wheelSensitivity:0.2,layout:{name:'preset'}});cy.on('tap','node',event=>w.select?.(event.target.id()));cy.on('tap','edge',event=>w.selectRelation?.(event.target.id()));cy.on('mouseover','edge',event=>event.target.addClass('show-label'));cy.on('mouseout','edge',event=>event.target.removeClass('show-label'));}const size={width:host.clientWidth,height:host.clientHeight};resize=root.ResizeObserver?new root.ResizeObserver(()=>{if(!cy||!host)return;const changed=size.width!==host.clientWidth||size.height!==host.clientHeight;size.width=host.clientWidth;size.height=host.clientHeight;cy.resize();if(changed)reveal(w.selected);}):null;resize?.observe(host);pendingViewport=null;
  const next=JSON.stringify([I.language,g?.nodes,g?.edges]);
  if(next!==signature){const old=Object.fromEntries(cy.nodes().map(n=>[n.id(),n.position()])),saved=views.get(project);cy.elements().remove();cy.add([...(g?.nodes||[]).map(n=>({group:'nodes',data:{...n,displayTitle:Array.from(nodeTitle(n)).length>60?Array.from(nodeTitle(n)).slice(0,60).join('')+'…':nodeTitle(n)},classes:n.kind==='knowledge'&&(n.current===false||n.provenanceValid===false)?'stale':'',position:old[n.id]||saved?.positions[n.id]})),...(g?.edges||[]).map(e=>({group:'edges',data:{...e,relationLabel:relation[e.kind]||I.text('기록된 연결')}}))]);
   if(g?.nodes?.length){const unchanged=g.nodes.every(n=>old[n.id]||saved?.positions[n.id]);cy.layout({name:unchanged?'preset':'cose',animate:false,randomize:false,nodeDimensionsIncludeLabels:true,padding:45,idealEdgeLength:120,nodeRepulsion:9000,fit:!unchanged}).run();if(saved&&unchanged){cy.zoom(saved.zoom);cy.pan(saved.pan);}}
   signature=next;
  }
  updateTheme();cy.resize();if(w.reveal){reveal(w.reveal);w.reveal=null;}cy.forceRender();return cy;
 }
 function wire(s,env){const w=state(s);let sequence=0,detailSequence=0,focusSequence=0,overviewSequence=0;
  function invalidateConnections(){focusSequence++;overviewSequence++;w.focusGraph=null;w.focusFor=null;w.focusError=null;w.overview=null;w.overviewBusy=false;w.showOverview=false;}
  async function loadFocus(){
   const id=s.localProjectId,ident=w.selected,request=++focusSequence;
   if(!ident)return;
   w.focusGraph=null;w.focusFor=ident;w.focusError=null;env.render(s);
   try{
    const graph=await env.call('local.brain.graph',{projectId:id,query:'',focus:ident,limit:500});
    if(request===focusSequence&&s.localProjectId===id&&w.selected===ident){
     if(!graph?.nodes?.some(n=>n.id===ident)||graph.projectId!==id)throw Error(I.text('이 기록의 연결을 찾지 못했어요.'));
     w.focusGraph=graph;
    }
   }catch(e){if(request===focusSequence&&s.localProjectId===id)w.focusError=e.message;}
   finally{if(request===focusSequence&&s.localProjectId===id)env.render(s);}
  }
  async function toggleOverview(){
   const id=s.localProjectId,request=++overviewSequence;
   w.showOverview=!w.showOverview;w.selectedEdge=null;w.overviewBusy=false;
   if(!w.showOverview||!w.appliedQuery||canvasGraph(s)){env.render(s);return;}
   w.overviewBusy=true;env.render(s);
   try{
    const graph=await env.call('local.brain.graph',{projectId:id,query:'',limit:250});
    if(request===overviewSequence&&s.localProjectId===id)w.overview=graph;
   }catch(e){if(request===overviewSequence&&s.localProjectId===id){w.error=e.message;w.showOverview=false;}}
   finally{if(request===overviewSequence&&s.localProjectId===id){w.overviewBusy=false;env.render(s);}}
  }
  function focusList(ident){
   const buttons=root.document?.querySelectorAll('.wiki-record[data-action=wiki-node-open]')||[];
   ([...buttons].find(node=>node.dataset.value===ident)||root.document?.getElementById('wiki-query'))?.focus({preventScroll:true});
  }
  async function load(){const id=s.localProjectId,request=++sequence;detailSequence++;invalidateConnections();w.busy=true;w.error=null;w.detail=null;w.detailError=null;w.selected=null;w.selectedEdge=null;w.edgePage=0;s.route='knowledge';if(w.projectId!==id){w.graph=null;w.projectId=id;w.query='';w.appliedQuery='';w.tab='records';w.filter='all';}env.render(s);if(!id){w.busy=false;env.render(s);return;}
   const query=(w.query||'').trim();
   try{const graph=await env.call('local.brain.graph',{projectId:id,query,limit:250});if(request!==sequence||s.localProjectId!==id)return;w.graph=graph;w.appliedQuery=query;}catch(e){if(request===sequence&&s.localProjectId===id)w.error=e.message;}finally{if(request===sequence&&s.localProjectId===id){w.busy=false;env.render(s);}}
  }
  async function select(ident){const id=s.localProjectId,request=++detailSequence,graph=activeGraph(s),choices=[graph,scopedGraph(s,w.focusGraph),canvasGraph(s)];
   const node=choices.map(g=>g?.nodes.find(n=>n.id===ident)||g?.catalog?.find(n=>n.id===ident)).find(Boolean);if(!node)return;
   if(!choices.some(g=>g?.nodes.some(n=>n.id===ident))){const graphRequest=++sequence;w.busy=true;env.render(s);try{const focused=await env.call('local.brain.graph',{projectId:id,query:'',focus:ident,limit:250});if(s.localProjectId!==id||request!==detailSequence||graphRequest!==sequence)return;w.focusGraph=focused;w.focusFor=ident;}catch(e){if(request===detailSequence&&s.localProjectId===id)w.error=e.message;return;}finally{if(s.localProjectId===id&&graphRequest===sequence){w.busy=false;env.render(s);}}}
   w.selected=ident;w.selection={projectId:id,node};w.reveal=ident;w.selectedEdge=null;w.detail=null;w.detailError=null;env.render(s);
   root.document?.getElementById(w.tab==='connections'?'wiki-focus-heading':'wiki-reader-title')?.focus({preventScroll:true});
   if(w.tab==='connections')void loadFocus();
   if(node.kind!=='knowledge')return;
   try{const detail=await env.call('local.brain.detail',{projectId:id,candidateId:node.candidateId});if(request===detailSequence&&s.localProjectId===id&&w.selected===ident){w.detail=detail;env.render(s);}}catch(e){if(request===detailSequence&&s.localProjectId===id){w.detailError=e.message;env.render(s);}}
  }
  function selectRelation(ident){if(!canvasGraph(s)?.edges.some(e=>e.id===ident))return;detailSequence++;focusSequence++;w.selected=null;w.selectedEdge=ident;w.detail=null;w.detailError=null;env.render(s);}
  async function openCandidate(candidateId){
   const id=s.localProjectId,request=++sequence;detailSequence++;invalidateConnections();w.projectId=id;w.graph=null;w.query='';w.appliedQuery='';w.tab='records';w.filter='all';w.selected=null;w.selectedEdge=null;w.detail=null;w.detailError=null;w.error=null;w.busy=true;s.route='knowledge';env.render(s);
   try{
    const [graph,focused]=await Promise.all([
     env.call('local.brain.graph',{projectId:id,query:'',limit:250}),
     env.call('local.brain.graph',{projectId:id,query:'',focus:'knowledge:'+candidateId,limit:250})
    ]);
    if(request!==sequence||s.localProjectId!==id||s.route!=='knowledge')return;
    if(graph?.projectId===id)w.graph=graph;
    const node=focused?.projectId===id&&focused.nodes?.find(n=>n.kind==='knowledge'&&n.candidateId===candidateId);
    if(!node)throw Error(I.text('이 지식의 출처를 찾지 못했어요.'));
    w.focusGraph=focused;w.focusFor=node.id;w.busy=false;await select(node.id);
   }catch(error){if(request===sequence&&s.localProjectId===id&&s.route==='knowledge'){w.error=error.message;w.busy=false;env.render(s);}}
   finally{if(request===sequence&&s.localProjectId===id){w.busy=false;env.render(s);}}
  }
  w.select=select;w.selectRelation=selectRelation;
  return {openCandidate,handlers:{
   'wiki-open':()=>{w.tab='records';return load();},'wiki-search':load,'wiki-refresh':load,'wiki-fit':()=>cy?.fit(undefined,45),
   'wiki-tab':node=>{const tab=node.dataset.value;if(!['records','connections'].includes(tab))return;w.tab=tab;env.render(s);root.document?.querySelector(`[data-testid=wiki-${tab}-tab]`)?.focus({preventScroll:true});if(tab==='connections'&&w.selected&&w.selected!==w.focusFor)return loadFocus();},
   'wiki-focus-retry':loadFocus,'wiki-overview':toggleOverview,
   'wiki-close':()=>{const ident=w.selected;detailSequence++;focusSequence++;w.selected=null;w.focusFor=null;w.selectedEdge=null;w.detail=null;env.render(s);if(ident)focusList(ident);},
   'wiki-edge-open':node=>selectRelation(node.dataset.value),
   'wiki-edges-page':node=>{const graph=canvasGraph(s),page=Number(node.dataset.value);if(!graph||!Number.isSafeInteger(page))return;w.edgePage=Math.max(0,Math.min(page,Math.max(0,Math.ceil(graph.edges.length/50)-1)));env.render(s);},
   'wiki-node-open':node=>select(node.dataset.value)
  },input(node){
   if(node.dataset.localInput==='wiki-query'){w.query=node.value;return true;}
   if(node.dataset.localInput==='wiki-filter'){if(['all','current','previous'].includes(node.value)&&w.filter!==node.value){w.filter=node.value;env.render(s);}return true;}
   return false;
  }};
 }
 root.SupervisorWiki=Object.freeze({page,beforeRender,mount,wire});
})(globalThis);
