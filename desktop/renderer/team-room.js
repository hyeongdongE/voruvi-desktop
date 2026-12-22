(function(root){
'use strict';
const tr=(ko,en)=>root.SupervisorI18n?.language==='en'?en:ko;
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const button=(id,label,primary=false,value='')=>'<button type="button" data-do="'+id+'" data-key="'+esc(value)+'" class="'+(primary?'vr-primary':'')+'">'+esc(label)+'</button>';
const input=(name,label,value='',long=false,placeholder='',max=700)=>'<label>'+esc(label)+(long?
 '<textarea rows="2" maxlength="'+max+'" name="'+name+'" placeholder="'+esc(placeholder)+'">'+esc(value)+'</textarea>':
 '<input maxlength="'+max+'" name="'+name+'" placeholder="'+esc(placeholder)+'" value="'+esc(value)+'">')+'</label>';
const muted=s=>'<p class="vr-muted">'+esc(s)+'</p>';
const tag=s=>'<span class="vr-pill">'+esc(s)+'</span>';
const warn=s=>'<p class="vr-warn">'+esc(s)+'</p>';
const pre=s=>'<pre>'+esc(s)+'</pre>';
const detail=(title,content)=>'<details><summary>'+esc(title)+'</summary>'+content+'</details>';
const date=v=>v?new Date(v).toLocaleString():'—';
const lines=value=>value.split('\n').map(f=>f.trim()).filter(Boolean);
const sample=()=>({goal:'센서 연결이 끊겼을 때 오래된 수온을 현재 수온으로 오인하지 않게 한다.',rules:'시간은 UTC로 전송한다. 599초와 600초를 각각 테스트한다.',
 contract:'status = FRESH | STALE | NO_DATA. 측정 후 600초부터 STALE, 이력이 없으면 NO_DATA.',why:'재전송된 과거 자료가 최신 수온을 덮어쓸 수 있다.',
 tasks:[{id:'API',who:'백엔드',scope:'서버에서 측정 시각으로 상태 판정',files:['src/status.ts'],done:'역순 수신 시 최신 측정값 유지',checks:'src/status.ts | + | measuredAt'},
 {id:'WEB',who:'프론트엔드',scope:'서버가 준 상태를 화면에 표시',files:['src/tank.tsx'],done:'측정 이력이 없을 때 0°C로 표시하지 않음',checks:'src/tank.tsx | + | NO_DATA'}]});
function taskForm(t={}){
 return '<div class="vr-box" data-task><div class="vr-row vr-between"><h3>'+tr('담당 작업','Assignment')+'</h3>'+button('remove',tr('삭제','Remove'))+'</div><div class="vr-grid">'+
 input('id',tr('작업 ID','Task ID'),t.id,false,'API',32)+input('who',tr('담당자 · 역할','Owner · role'),t.who,false,'',80)+'</div>'+
 input('scope',tr('개발 범위','Scope'),t.scope,true,'',500)+input('done',tr('완료 조건','Acceptance criteria'),t.done,true,'',800)+
 input('files',tr('담당 파일 · 한 줄에 한 경로','Files · one path per line'),t.files?.join('\n'),true,'src/status.ts',6000)+
 input('checks',tr('선택 검사 · 경로 | + 포함 또는 - 제외 | 문자열','Optional checks · file | + include or - exclude | literal'),t.checks,true,'src/status.ts | + | measuredAt',1500)+'</div>';
}
function editor(b,empty,owner){
 return '<div class="vr-stack"><div class="vr-row vr-between"><h3>'+tr('프로젝트 기준','Project brief')+'</h3>'+
 (empty?button('sample',tr('해수어항 예시 불러오기','Load aquarium example')):'')+'</div><div class="vr-grid">'+
 input('goal',tr('목표와 개발 방향','Goal and direction'),b.goal,true,'',1200)+input('rules',tr('공통 개발 규약','Shared conventions'),b.rules,true,'',1800)+
 input('contract',tr('요구사항 · API 명세','Requirements · API contract'),b.contract,true,'',1800)+input('why',tr('결정 이유와 제약','Rationale and limits'),b.why,true,'',1000)+'</div>'+
 '<div class="vr-grid" data-tasks>'+(b.tasks||[{}]).map(taskForm).join('')+'</div><div class="vr-row">'+button('add',tr('+ 작업 추가','+ Add task'))+'</div>'+
 (!empty?input('author',tr('제안자 이름 · 변경 제안 시에만 사용','Name for proposals only'),'',false,'',60):'')+
 '<div class="vr-row">'+(empty?button('create',tr('이 PC에 팀 만들기','Create on this PC'),true):
 (owner?button('save',tr('기준 변경 승인','Approve revision'),true):'')+button('propose',tr('변경 제안','Propose changes'),!owner))+'</div></div>';
}
function field(container,name){return container.querySelector('[name="'+name+'"]').value.trim();}
function takeBoard(section){
 const value={};for(const k of ['goal','rules','contract','why'])value[k]=field(section,k);
 value.tasks=[...section.querySelectorAll('[data-task]')].map(node=>{
  const t={};for(const k of ['id','who','scope','done','checks'])t[k]=field(node,k);
  t.files=lines(field(node,'files'));return t;
 });return value;
}
function diff(old,next){
 const a=old.split('\n'),b=next.split('\n');
 return pre([...a.filter(x=>!b.includes(x)).map(x=>'− '+x),...b.filter(x=>!a.includes(x)).map(x=>'+ '+x)].join('\n'));
}
async function open(s,runtime,create){
 const projectId=s.localProjectId,project=s.local.projects.find(p=>p.id===projectId);
 if(!project||document.querySelector('.vr-room'))return;
 const d=document.createElement('dialog');d.className='vr-room';d.setAttribute('aria-label',tr('팀 작업과 면접','Team and practice'));
 d.innerHTML='<header><div><div class="vr-muted">VORUVI　/　'+esc(project.name)+'</div><h2>'+tr('팀 작업과 면접','Team & practice')+'</h2></div><div class="vr-row" data-tools></div></header><nav></nav><div role="status" aria-live="polite"></div><section></section><footer class="vr-muted"></footer>';
 document.body.append(d);d.showModal();
 const $=q=>d.querySelector(q),area=$('section'),notice=$('[role="status"]');
 let data,tab='overview',selected='',busy=false,pending=null,attemptId='',editDraft=null;
 const call=(op,body={})=>runtime.call('local.room',{projectId,op,revision:data?.revision||'',body},()=>false);
 const task=()=>data?.tasks?.find(t=>t.id===selected)||data?.tasks?.[0];
 const targets=()=>s.local.sessions.filter(v=>v.projectId===projectId&&!v.planId);
 const name=v=>v.provider+' · '+(v.conversationTitle||v.messages?.find(m=>m.role==='user')?.text||v.id).slice(0,60);
 const targetName=id=>id==='workflow'?tr('프로젝트의 일반 작업 전체','All standard project requests'):name(targets().find(a=>a.id===id)||{provider:'—',id});
 function overview(){
  const b=data.board;
  return '<div class="vr-box vr-tint"><div class="vr-row">'+tag('v'+data.version)+esc(data.owner?tr('승인자','Reviewer'):tr('팀원','Member'))+'</div><h3>'+esc(b.goal)+'</h3>'+muted(b.why)+'</div>'+
   '<div class="vr-grid"><div class="vr-box"><h3>'+tr('공통 개발 규약','Conventions')+'</h3>'+pre(b.rules)+'</div><div class="vr-box"><h3>'+tr('요구사항 · API','Requirements · API')+'</h3>'+pre(b.contract)+'</div></div>'+
   '<div class="vr-row vr-between"><h3>'+tr('담당 작업','Assignments')+'</h3>'+muted(tr('최근 공유된 자체 보고 기준','Latest self-reported status'))+'</div><div class="vr-grid">'+data.tasks.map(t=>{
    const r=data.reports.find(r=>r.task===t.id),bindings=data.bindings.filter(a=>a.task===t.id);
    return '<div class="vr-box"><div class="vr-row">'+tag(t.id)+'<b>'+esc(t.who)+'</b></div><h3>'+esc(t.scope)+'</h3>'+muted(t.done)+
     (t.overlaps.length?warn(tr('담당 파일 중복 · ','Overlapping files · ')+t.overlaps.join(', ')):'')+
     (bindings.some(a=>a.stamp!==t.stamp)?warn(tr('연결된 세션의 기준 확인 필요','Linked session needs review')):muted(tr('연결 수 ','Linked here · ')+bindings.length))+
     (r?muted(r.provider+' · '+r.result+' · '+r.head.slice(0,8)+' · '+date(r.at))+(r.stamp!==t.stamp?warn(tr('이전 기준으로 검사함','Based on older rules')):''):muted(tr('아직 공유된 검사 없음','No shared checks yet')))+
     '<div class="vr-row">'+button('link',tr('AI 연결','Link AI'),true,t.id)+button('check',tr('검사','Inspect'),false,t.id)+'</div></div>';
   }).join('')+'</div>'+data.proposals.map(p=>'<div class="vr-box"><h3>'+tr('변경 제안 · ','Proposal · ')+esc(p.author)+' · v'+p.base+'</h3>'+diff(JSON.stringify(b,null,2),JSON.stringify(p.board,null,2))+detail(tr('제안 전문','Full proposal'),pre(JSON.stringify(p.board,null,2)))+
    (data.owner?'<div class="vr-row">'+(p.base===data.version?button('accept',tr('승인','Approve'),true,p.id):warn(tr('이전 버전','Outdated')))+button('reject',tr('반려','Reject'),false,p.id)+'</div>':'')+'</div>').join('')+
   '<div class="vr-box"><h3>'+tr('팀 동기화','Team sync')+'</h3>'+muted(tr('승인자 지문 · 참여 전에 팀원과 대조하세요.','Verify this reviewer fingerprint with the team before joining.'))+pre(data.pin)+
   (data.online?muted('origin / voruvi/team-v1 · '+date(data.synced)):button('publish',tr('Git으로 팀 기준 공유','Publish through Git')))+
   muted(tr('공유 대상은 기준, 제안, 검사 요약입니다. 답변과 개인 대화는 공유하지 않습니다.','Only the brief, proposals and check summaries are shared. Your answers and conversations stay private.'))+'</div>';
 }
 function links(t){
  const rows=data.bindings.map(a=>{
   const now=data.tasks.find(k=>k.id===a.task);
   return '<div class="vr-box"><div class="vr-row vr-between"><b>'+esc(a.task+' · '+targetName(a.target))+'</b>'+button('unbind',tr('연결 해제','Unlink'),false,a.target)+'</div>'+
    (now?.stamp!==a.stamp?warn(tr('기준 변경 · 재연결 필요','Review changes and relink'))+diff(a.text,now?.text||''):muted(a.last?tr('최근 요청 접수 · ','Last request · ')+date(a.last):tr('연결됨 · 첫 요청 대기','Linked · waiting for a request')))+'</div>';
  }).join('');
  return rows+'<div class="vr-box"><h3>'+tr('다음 요청에 포함할 내용','Context for subsequent requests')+'</h3>'+pre(t.text)+
   '<label>'+tr('연결할 대상','Link to')+'<select name="target">'+targets().map(v=>'<option value="'+esc(v.id)+'" '+(v.id===s.localSessionId?'selected':'')+'>'+esc(name(v))+'</option>').join('')+'<option value="workflow">'+targetName('workflow')+'</option></select></label>'+
   muted(tr('선택한 대상의 이후 요청마다 위 내용을 함께 보냅니다. 공유 중이면 먼저 origin에 연결합니다. 예약과 자동 재시도에는 적용되지 않습니다.','Each new request to this target includes the preview. Shared rooms check origin first. Schedules and automatic retries are excluded.'))+
   '<div class="vr-row">'+button('bind',tr('확인 후 연결','Confirm link'),true)+button('codex','+ Codex')+button('claude','+ Claude Code')+'</div>'+muted(tr('+ 버튼은 새 대화를 만듭니다. 미리보기 확인 후 연결하세요.','The + buttons create new chats. Confirm a link after reviewing the preview.'))+'</div>';
 }
 function checks(t){
  const e=t.evidence;
  return '<div class="vr-box"><h3>'+esc(t.done)+'</h3>'+pre(t.files.join('\n'))+
   muted(tr('커밋된 HEAD에서 문자열 규약만 검사합니다. 동작 검증은 기존 테스트와 코드 리뷰에서 확인하세요.','Only literal rules on committed HEAD are checked. Use normal tests and review for behavior.'))+
   (data.code?.dirty?warn(tr('커밋되지 않은 변경이 있습니다.','Uncommitted changes.')):'')+
   '<div class="vr-row">'+button('inspect',tr('HEAD 검사','Inspect HEAD'),true)+'</div></div>'+
   (e?'<div class="vr-box">'+(e.current?tag(e.head.slice(0,10)):warn(tr('재검사 필요','Recheck required')))+muted(date(e.at))+
    (e.rows.map(r=>(r.pass?tag('PASS'):warn(r.reason))+pre(r.line)).join('')||muted(tr('설정된 문자열 검사가 없습니다.','No literal checks configured.')))+
    (e.missing?.length?warn(tr('읽을 수 없는 파일 · ','Unreadable files · ')+e.missing.join(', ')):'')+
    (e.workflow?detail(tr('연결된 작업의 검사 기록 · 당시 상태','Linked workflow · historical result'),pre(JSON.stringify(e.workflow,null,2))):'')+
    (e.symbols?.length?detail(tr('코드 위치','Declarations'),pre(e.symbols.map(x=>x.file+' · '+x.line+' · '+x.name).join('\n'))):'')+
    pre(e.history||tr('담당 파일의 커밋 기록 없음','No commits for these paths'))+(e.current?'<div class="vr-row">'+button('report',tr('검사 요약 공유','Share summary'))+button('study',tr('면접 연습','Practice'),true,t.id)+'</div>':'')+'</div>':'');
 }
 function study(t){
  const all=data.practice.filter(a=>a.task===t.id);
  const a=all.find(v=>v.id===attemptId)||all[0];
  return muted(tr('개인 기록 · 이 PC에 최근 100회 보관. 질문과 피드백은 코드 기록과 답변 키워드로 구성하며 정답을 채점하지 않습니다.','Private · last 100 attempts on this PC. Prompts use project evidence and keyword hints, without grading.'))+
   (a?'<div class="vr-box"><div class="vr-row">'+tag('v'+a.version+' · '+a.head.slice(0,8))+muted(date(a.at))+'</div>'+
    detail(tr('내 기여와 검증 근거','Contribution and evidence'),pre([a.role,a.decision,a.alternative,a.proof,a.workflow?JSON.stringify(a.workflow):'',a.history,...a.checks.map(r=>r.reason+' '+r.line)].join('\n')))+
    a.answers.map((r,i)=>detail('Q'+(i+1)+' · '+r.question,pre(r.text)+muted(r.hint))).join('')+
    (a.answers.length?muted(a.answers.at(-1).hint):'')+
    (a.question?'<div class="vr-question">'+esc(a.question)+'</div>'+input('answer',tr('내 답변','Your answer'),'',true,'',2600)+button('answer',tr('답변 저장 · 다음','Save and continue'),true,a.id):
    tag(tr('재답변 완료','Practice complete')))+'</div>'+
    (all.length>1?detail(tr('이전 연습','Practice history'),all.map(x=>button('attempt',date(x.at),false,x.id)).join(' ')):''):'')+
   (t.evidence?.current&&!t.evidence.missing?.length?'<div class="vr-box"><h3>'+tr('새 면접 · 기여 확인','New interview · confirm your role')+'</h3>'+pre(t.evidence.history||t.files.join('\n'))+
    input('role',tr('내 역할과 AI · 동료의 기여','Your role and help from AI or teammates'),'',true)+input('decision',tr('직접 판단한 내용과 이유','Your decision and why'),'',true,'',1000)+
    input('alternative',tr('검토한 대안','Alternative considered'))+input('proof',tr('실제로 확인한 테스트와 결과','Actual test and result'),'',true,'',800)+button('learn',tr('질문 시작','Start interview'),true)+'</div>':
    button('check',tr('새 연습을 위해 코드 검사','Inspect code to start practice'),true,t.id));
 }
 function paint(message=''){
  pending=null;notice.textContent=message;notice.className='';
  const ready=data&&!data.empty;
  $('[data-tools]').innerHTML=(ready?button('refresh',tr('새로고침','Refresh')):'')+button('close',tr('닫기','Close'));
  $('nav').innerHTML=ready?[['overview',tr('팀 현황','Overview')],['edit',tr('기준 편집','Edit')],['link',tr('세션 연결','Sessions')],['check',tr('코드 검사','Checks')],['study',tr('개인 면접','Practice')]].map(([id,label])=>'<button data-do="tab" data-key="'+id+'" aria-current="'+(tab===id)+'">'+label+'</button>').join(''):'';
  $('footer').textContent=ready&&data.online?'origin / voruvi/team-v1　·　'+tr('최근 확인 ','Last sync ')+date(data.synced):tr('이 PC에만 저장','Local to this PC');
  if(!ready){
   area.innerHTML='<div class="vr-stack"><div class="vr-box vr-tint"><div class="vr-row vr-between"><h3>'+tr('이미 팀이 있나요?','Joining an existing team?')+'</h3>'+button('join',tr('Git으로 참여','Join through Git'))+'</div>'+
   muted(tr('처음에는 한 명만 기준을 만들고 공유하세요. 팀원은 같은 원격 저장소에서 참여합니다.','One person creates and shares a brief. Others join from the same remote.'))+'</div>'+editor(editDraft||{},true,true)+'</div>';
   return;
  }
  const t=task();selected=t.id;
  const picker=['link','check','study'].includes(tab)?'<label>'+tr('담당 작업','Task')+'<select name="task">'+data.tasks.map(k=>'<option value="'+esc(k.id)+'" '+(k.id===t.id?'selected':'')+'>'+esc(k.id+' · '+k.who+' · '+k.scope)+'</option>').join('')+'</select></label>':'';
  area.innerHTML='<div class="vr-stack">'+picker+({overview,edit:()=>editor(editDraft||data.board,false,data.owner),link:()=>links(t),check:()=>checks(t),study:()=>study(t)})[tab]()+'</div>';
  area.scrollTop=0;
 }
 function confirmStep(title,body,run){
  pending=run;
  const panel=document.createElement('div');panel.className='vr-box';panel.dataset.remote='1';
  panel.innerHTML='<h3>'+esc(title)+'</h3>'+body+'<div class="vr-row">'+button('confirm',tr('확인','Confirm'),true)+button('cancel',tr('취소','Cancel'))+'</div>';
  for(const child of area.children)child.hidden=true;
  area.prepend(panel);area.scrollTop=0;panel.querySelector('button').focus();
 }
 function cancel(){
  pending=null;$('[data-remote]')?.remove();for(const child of area.children)child.hidden=false;
 }
 async function action(op,key,node){
  if(op==='close'){d.close();return;}
  if(op==='confirm'){const run=pending;cancel();return run?.();}
  if(op==='cancel'){cancel();return;}
  if(op==='tab'||['link','check','study'].includes(op)){
   if(tab==='edit')editDraft=takeBoard(area);
   if(op!=='tab'){selected=key;tab=op;}else tab=key;
   attemptId='';data=await call('read');paint();return;
  }
  if(op==='sample'){editDraft=sample();paint();return;}
  if(op==='add'){if(area.querySelectorAll('[data-task]').length<20)$('[data-tasks]').insertAdjacentHTML('beforeend',taskForm());return;}
  if(op==='remove'){node.closest('[data-task]').remove();return;}
  if(op==='attempt'){attemptId=key;paint();return;}
  if(op==='codex'||op==='claude'){
   if(s.localProjectId!==projectId)throw Error(tr('프로젝트를 다시 선택하세요.','Select the project again.'));
   await create({dataset:{value:op}});paint();return;
  }
  const t=task(),body={};
  async function run(which=op,args=body){
   data=await call(which,args);
   if(['create','connect','save','propose','accept','reject','refresh'].includes(which)){tab='overview';editDraft=null;}
   if(which==='learn')attemptId=data.practice[0].id;
   paint(tr('반영했습니다.','Updated.'));
  }
  if(op==='join'||op==='publish'){
   const {id:remote,label}=await call('origin');
   const info=pre(label+'\nvoruvi/team-v1')+muted(tr('신뢰하는 저장소인지 확인하세요. 이후 연결된 요청마다 Git으로 기준을 확인합니다.','Use a trusted repository. Linked requests check Git before submission.'));
   if(op==='publish')return confirmStep(tr('팀 기준과 제안, 검사 요약을 이 저장소에 공유합니다.','Share the brief, proposals and check summaries here.'),info+pre(JSON.stringify({board:data.board,proposals:data.proposals,reports:data.reports},null,2)),()=>run('publish',{remote}));
   return confirmStep(tr('팀 기록 가져오기','Fetch team record'),info,async()=>{
    const {pin,goal}=await call('join',{remote});
    confirmStep(tr('팀 승인자와 지문을 대조하세요.','Compare this fingerprint with the team reviewer.'),pre(goal+'\n'+pin),()=>run('connect',{remote,pin}));
   });
  }
  if(['create','save','propose'].includes(op)){
   body.board=takeBoard(area);if(op==='propose')body.author=field(area,'author');
  }
  if(['accept','reject'].includes(op))body.id=key;
  if(['bind','inspect','report','learn','answer'].includes(op))body.task=t.id;
  if(op==='bind'){body.target=field(area,'target');body.stamp=t.stamp;}
  if(op==='unbind')body.target=key;
  if(op==='learn'){body.head=t.evidence.head;for(const k of ['role','decision','alternative','proof'])body[k]=field(area,k);}
  if(op==='answer'){body.attempt=key;body.text=field(area,'answer');}
  if(['save','accept','propose','reject','report'].includes(op)){
   const proposal=data.proposals.find(p=>p.id===key);
   const summary=op==='report'?{task:t.id,head:t.evidence.head,stamp:t.stamp,result:t.evidence.missing?.length?'MISSING_FILES':t.evidence.rows.length?t.evidence.rows.every(r=>r.pass)?'TEXT_PASS':'TEXT_FAIL':'NO_CHECKS',provider:tr('연결된 AI 이름 및 보고 시각','Provider and time')}:proposal||body;
   return confirmStep(data.online?tr('변경을 origin / voruvi/team-v1에 공유합니다.','Publish to origin / voruvi/team-v1'):tr('변경 확인','Review changes'),pre(JSON.stringify(summary,null,2)),()=>run());
  }
  return run();
 }
 async function guard(fn){
  if(busy)return;busy=true;notice.textContent=tr('확인 중…','Working…');notice.className='';
  area.inert=true;
  try{await fn();if(notice.textContent===tr('확인 중…','Working…'))notice.textContent='';}
  catch(e){notice.textContent=e.message;notice.className='vr-warn';}
  finally{busy=false;area.inert=false;}
 }
 d.addEventListener('close',()=>d.remove(),{once:true});
 d.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
 d.addEventListener('click',e=>{e.stopPropagation();const node=e.target.closest('[data-do]');if(node)guard(()=>action(node.dataset.do,node.dataset.key,node));});
 d.addEventListener('keydown',e=>e.stopPropagation());
 d.addEventListener('input',e=>e.stopPropagation());
 d.addEventListener('change',e=>{e.stopPropagation();if(e.target.name==='task'){selected=e.target.value;attemptId='';paint();}});
 $('[data-tools]').innerHTML=button('close',tr('닫기','Close'));
 await guard(async()=>{data=await call('read');paint();});
}
root.VoruviRoom={open};
})(globalThis);
