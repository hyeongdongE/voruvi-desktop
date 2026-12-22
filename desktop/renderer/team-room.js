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
const date=v=>v?new Date(v).toLocaleString(tr('ko-KR','en-US')):'—';
const lines=value=>value.split('\n').map(f=>f.trim()).filter(Boolean);
const sample=()=>({goal:'센서 연결이 끊겼을 때 오래된 수온을 현재 수온으로 오인하지 않게 한다.',rules:'시간은 UTC로 전송한다. 599초와 600초를 각각 테스트한다.',
 contract:'status = FRESH | STALE | NO_DATA. 측정 후 600초부터 STALE, 이력이 없으면 NO_DATA.',why:'재전송된 과거 자료가 최신 수온을 덮어쓸 수 있다.',
 tasks:[{id:'API',who:'백엔드',scope:'서버에서 측정 시각으로 상태 판정',files:['src/status.ts'],done:'역순 수신 시 최신 측정값 유지',checks:'src/status.ts | + | measuredAt'},
 {id:'WEB',who:'프론트엔드',scope:'서버가 준 상태를 화면에 표시',files:['src/tank.tsx'],done:'측정 이력이 없을 때 0°C로 표시하지 않음',checks:'src/tank.tsx | + | NO_DATA'}]});
const select=(name,label,items,current)=>'<label>'+esc(label)+'<select name="'+name+'">'+items.map(v=>'<option value="'+esc(v)+'" '+(current===v?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select></label>';
function specRow(kind,r={}){
 const api=kind==='apis';
 return '<div class="vr-box" data-spec="'+kind+'"><div class="vr-row vr-between"><b>'+(api?tr('API 명세','API specification'):tr('요구사항','Requirement'))+'</b>'+button('removeSpec',tr('삭제','Remove'))+'</div>'+
  input('id',tr('식별자','ID'),r.id,false,api?'API-1':'REQ-1',32)+
  (api?'<div class="vr-grid">'+select('method',tr('메서드','Method'),['GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'],r.method)+input('path',tr('경로','Path'),r.path,false,'/v1/sensors/{id}',220)+'</div>'+
   input('request',tr('요청 값 · 인증 조건','Request and authentication'),r.request,true,tr('키와 토큰은 예시 값만 사용하세요.','Use placeholder credentials only.'),900)+
   input('response',tr('응답 형식 · 오류 코드','Response and errors'),r.response,true,'200 OK / 404',900):
   input('description',tr('필요한 기능과 사용자 행동','User story'),r.description,true,'',900)+input('acceptance',tr('인수 조건 · 성공과 실패 기준','Acceptance criteria'),r.acceptance,true,'',700))+'</div>';
}
function specifications(b){
 return '<div class="vr-hero"><h3>'+tr('개발 전에 팀의 기준을 정하세요','Define your brief before development')+'</h3>'+
  muted(tr('요구사항과 API를 각각 하나 이상 등록하세요. 먼저 명세만 승인한 뒤 작업을 추가해도 됩니다. 승인된 변경 사항은 AI 연결을 다시 확인한 뒤 적용됩니다.','Register at least one requirement and API. Assign tasks now or later. Review AI links after changes.'))+'</div>'+
  ['requirements','apis'].map((kind,i)=>'<div class="vr-row vr-between"><h3>'+(i?tr('02　API 명세','02　API specifications'):tr('01　요구사항','01　Requirements'))+'</h3>'+
   button('addSpec',i?tr('+ API 추가','+ Add API'):tr('+ 요구사항 추가','+ Add requirement'),false,kind)+'</div><div class="vr-grid" data-list="'+kind+'">'+
   (b[kind]?.length?b[kind]:[{id:i?'API-1':'REQ-1'}]).map(r=>specRow(kind,r)).join('')+'</div>').join('')+
   '<h3>'+tr('03　개발 방향과 규약','03　Direction and conventions')+'</h3>';
}
function specView(b){
 if(!b.requirements)return '';
 return '<div class="vr-grid"><div class="vr-box"><h3>'+tr('요구사항','Requirements')+'</h3>'+b.requirements.map(r=>'<div>'+tag(r.id)+' <b>'+esc(r.description)+'</b>'+muted(r.acceptance)+'</div>').join('')+'</div>'+
  '<div class="vr-box"><h3>'+tr('API 명세','API specifications')+'</h3>'+b.apis.map(r=>detail(r.id+' · '+r.method+' '+r.path,muted(tr('요청','Request'))+pre(r.request)+muted(tr('응답','Response'))+pre(r.response))).join('')+'</div></div>';
}
function taskForm(t={},w,b){
 const refs=w?'<div class="vr-grid">'+select('requirement',tr('요구사항','Requirement'),b.requirements.map(r=>r.id),t.requirement)+select('api',tr('API 명세','API specification'),b.apis.map(r=>r.id),t.api)+'</div>':'';
 return '<div class="vr-box" data-task><div class="vr-row vr-between"><h3>'+tr('담당 작업','Assignment')+'</h3>'+button('remove',tr('삭제','Remove'))+'</div><div class="vr-grid">'+
 input('id',tr('작업 ID','Task ID'),t.id,false,'API',32)+(w?select('who',tr('담당 팀원','Assignee'),w.people.map(p=>p.name),t.who):input('who',tr('담당자 · 역할','Owner · role'),t.who,false,'',80))+'</div>'+refs+
 input('scope',tr('개발 범위','Scope'),t.scope,true,'',500)+input('done',tr('완료 조건','Acceptance criteria'),t.done,true,'',800)+
 input('files',tr('담당 파일 · 한 줄에 한 경로','Files · one path per line'),t.files?.join('\n'),true,'src/status.ts',6000)+
 input('checks',tr('선택 검사 · 경로 | + 포함 또는 - 제외 | 문자열','Optional checks · file | + include or - exclude | literal'),t.checks,true,'src/status.ts | + | measuredAt',1500)+'</div>';
}
function editor(b,empty,owner,w){
 return '<div class="vr-stack"><div class="vr-row vr-between"><h3>'+tr('프로젝트 기준','Project brief')+'</h3>'+
 ((empty||!b.requirements&&!b.tasks?.length)?button('sample',tr('해수어항 예시 불러오기','Load aquarium example')):'')+'</div>'+(w?specifications(b):'')+'<div class="vr-grid">'+
 input('goal',tr('목표와 개발 방향','Goal and direction'),b.goal,true,'',1200)+input('rules',tr('공통 개발 규약','Shared conventions'),b.rules,true,'',1800)+
 input('contract',w?tr('추가 합의 사항 · 선택','Additional agreements · optional'):tr('요구사항 · API 명세','Requirements · API contract'),b.contract,true,'',1800)+input('why',tr('결정 이유와 제약','Rationale and limits'),b.why,true,'',1000)+'</div>'+
 (w?'<h3>'+tr('04　작업 배정','04　Assignments')+'</h3>':'')+'<div class="vr-grid" data-tasks>'+(b.tasks?.length?b.tasks:w?[]:[{}]).map(t=>taskForm(t,w,b)).join('')+'</div><div class="vr-row">'+button('add',tr('+ 작업 추가','+ Add task'))+'</div>'+
 (!empty&&!w?input('author',tr('제안자 이름 · 변경 제안 시에만 사용','Name for proposals only'),'',false,'',60):'')+
 '<div class="vr-row">'+(empty?button('create',tr('이 PC에 팀 만들기','Create on this PC'),true):
 (owner?button('save',tr('기준 변경 승인','Approve revision'),true):'')+button('propose',tr('변경 제안','Propose changes'),!owner))+'</div></div>';
}
function field(container,name){return container.querySelector('[name="'+name+'"]').value.trim();}
function takeBoard(section){
 const value={};for(const k of ['goal','rules','contract','why'])value[k]=field(section,k);
 if(section.querySelector('[data-list]'))for(const kind of ['requirements','apis']){
  value[kind]=[...section.querySelectorAll('[data-spec="'+kind+'"]')].map(n=>Object.fromEntries((kind==='apis'?['id','method','path','request','response']:['id','description','acceptance']).map(k=>[k,field(n,k)])));
 }
 value.tasks=[...section.querySelectorAll('[data-task]')].map(node=>{
  const t={};for(const k of ['id','who','scope','done','checks'])t[k]=field(node,k);
  if(value.requirements){t.requirement=field(node,'requirement');t.api=field(node,'api');}
  t.files=lines(field(node,'files'));return t;
 });return value;
}
function diff(old,next){
 const a=old.split('\n'),b=next.split('\n');
 return pre([...a.filter(x=>!b.includes(x)).map(x=>'− '+x),...b.filter(x=>!a.includes(x)).map(x=>'+ '+x)].join('\n'));
}
async function open(s,runtime,create,selectChat){
 const projectId=s.localProjectId,project=s.local.projects.find(p=>p.id===projectId);
 if(!project||document.querySelector('.vr-room'))return;
 const d=document.createElement('dialog');d.className='vr-room';d.setAttribute('aria-label',tr('팀 워크스페이스','Team workspace'));
 d.innerHTML='<header><div><div class="vr-muted">VORUVI　/　'+esc(project.name)+'</div><h2>'+tr('팀 워크스페이스','Team workspace')+'</h2></div><div class="vr-row" data-tools></div></header><nav></nav><div role="status" aria-live="polite"></div><section></section><footer class="vr-muted"></footer>';
 document.body.append(d);d.showModal();
 const $=q=>d.querySelector(q),area=$('section'),notice=$('[role="status"]');
 let data,tab='overview',selected='',busy=false,pending=null,attemptId='',editDraft=null;
 const call=(op,body={})=>runtime.call('local.room',{projectId,op,revision:data?.revision||'',body},()=>false);
 const task=()=>data?.tasks?.find(t=>t.id===selected)||data?.tasks?.[0];
 const targets=()=>s.local.sessions.filter(v=>v.projectId===projectId&&!v.planId&&['codex','claude'].includes(v.provider));
 const name=v=>(v.provider==='—'?'—':aiName(v.provider))+' · '+(v.conversationTitle||v.messages?.find(m=>m.role==='user')?.text||tr('새 대화 ','New chat ')+v.id.slice(-6)).slice(0,60);
 const targetName=id=>id==='workflow'?tr('프로젝트의 일반 작업 전체','All standard project requests'):name(targets().find(a=>a.id===id)||{provider:'—',id});
 function welcome(){
  return '<div class="vr-stack"><div class="vr-hero"><h3>'+tr('한 팀의 기준으로, 각자의 AI와 개발하세요','One team brief for everyone’s AI')+'</h3>'+
   muted(tr('팀장은 워크스페이스를 만들고 팀원을 초대하세요. 팀원은 같은 Git 저장소를 열고 초대 코드를 입력하세요.','Create a workspace and invite teammates. To join, open a clone of the same Git repository and enter your code.'))+'</div>'+
   '<div class="vr-grid"><div class="vr-box"><h3>'+tr('워크스페이스 만들기','Create a workspace')+'</h3>'+
   input('workspaceName',tr('워크스페이스 이름','Workspace name'),project.name,false,'',60)+input('lead',tr('내 표시 이름','Your display name'),'',false,tr('예시 · 이형동','Your name'),60)+
   button('workspace',tr('워크스페이스 만들기','Create workspace'),true)+'</div>'+
   '<div class="vr-box"><h3>'+tr('초대받은 팀원인가요?','Have an invitation?')+'</h3>'+input('code',tr('내 초대 코드','Your invite code'),'',true,'VOR1-…',120)+
   muted(tr('팀원마다 코드가 다릅니다. 참여하려면 저장소에 쓰기 권한이 필요합니다.','Use your own code. Write access to the repository is required.'))+
   button('preview',tr('초대 확인하기','Review invitation'))+'</div></div>'+
   detail(tr('이전 버전의 팀 기록 가져오기','Join a legacy team'),button('join',tr('Git으로 참여','Join through Git')))+'</div>';
 }
 function people(){
  const w=data.workspace,joined=w.people.filter(p=>p.joined).length;
  return '<div class="vr-hero"><div class="vr-row vr-between"><h3>'+esc(w.name)+'</h3>'+tag(tr('참여 ','Joined · ')+joined+' / '+w.people.length)+'</div>'+
   muted(tr('같은 저장소의 팀 전용 브랜치에 이름, 담당 작업, 연결한 AI 종류와 검사 요약이 공유됩니다. 로그인 정보, 대화와 면접 답변은 내 PC에 남습니다.','Names, tasks, linked AI providers and check summaries are shared on a dedicated branch. Credentials, chats and practice answers stay on this PC.'))+'</div>'+
   (!data.online?'<div class="vr-box"><h3>'+tr('팀원 초대를 위해 저장소를 연결하세요','Connect the repository to invite people')+'</h3>'+
    muted(tr('원격 저장소마다 워크스페이스를 하나 만들 수 있습니다. 저장소를 읽을 수 있는 모든 사람이 팀 기록을 볼 수 있습니다.','One workspace per remote. Everyone with repository read access can see shared records.'))+
    button('publish',tr('저장소 확인 후 공유','Review and share'),true)+'</div>':
    data.owner?'<div class="vr-box">'+input('names',tr('초대할 팀원 이름 · 한 줄에 한 명','Names to invite · one per line'),'',true,tr('김민지\n박준호','Alex\nSam'),6100)+
    '<div class="vr-row">'+button('invite',tr('개인별 초대 코드 만들기','Generate individual codes'),true)+muted(tr('각 코드를 해당 팀원에게만 전달하세요. 저장소 권한은 별도로 부여해 주세요.','Send each code privately. Grant repository write access separately.'))+'</div></div>':'')+
   '<div class="vr-box"><div class="vr-row vr-between"><h3>'+tr('팀원과 연결한 AI','Members and AI links')+'</h3>'+muted(tr('마지막 동기화 기준','At last sync'))+'</div>'+
   w.people.map(p=>'<div class="vr-member"><span class="vr-avatar">'+esc(Array.from(p.name)[0])+'</span><div><strong>'+esc(p.name)+'</strong> '+(p.id===w.me?tag(tr('나','You')):'')+' '+(p.id==='owner'?tag(tr('팀장','Lead')):'')+
   muted(!p.joined?tr('초대 대기 중','Invited'):!p.links.length?tr('참여 완료 · 연결한 AI 없음','Joined · no AI linked'):p.links.map(l=>l.task+' · '+aiName(l.provider)+(data.tasks.some(t=>t.stamp===l.stamp)?'':tr(' (재연결 필요)',' (relink)'))).join('  /  '))+
   '</div><div class="vr-row">'+(p.code?button('copy',tr('초대 코드 복사','Copy code'),false,p.id)+button('cancelInvite',tr('초대 취소','Revoke invitation'),false,p.id):'')+'</div></div>').join('')+'</div>'+
   '<div class="vr-row">'+(data.tasks.length?button('tab',tr('내 AI 연결하기','Link my AI'),true,'link'):data.owner?button('tab',tr('공통 기준과 작업 정하기','Set brief and tasks'),true,'edit'):muted(tr('팀장이 공통 기준을 등록하면 새로고침 후 AI를 연결할 수 있습니다.','Refresh after the lead publishes the brief to link your AI.')))+'</div>';
 }
 function aiName(provider){return provider==='claude'?'Claude Code':'Codex';}
 function providers(){
  const row=['codex','claude'].map(provider=>{
   const p=s.local.providers?.find(v=>v.provider===provider);
   const ready=p?.available&&p.authenticated&&p.hostSupported!==false;
   const status=!p?tr('상태 확인 필요','Check status'):!p.available?tr('설치 필요','Install CLI'):!p.authenticated?tr('로그인 필요','Sign in'):!ready?tr('업데이트 필요','Update CLI'):tr('사용 가능','Ready');
   return '<div class="vr-box"><div class="vr-row vr-between"><h3>'+aiName(provider)+'</h3>'+tag(status)+'</div>'+
    (ready?button(provider,tr('새 대화 만들기','New chat')):muted(tr('이 PC에서 설치와 로그인을 확인하세요.','Check installation and sign-in on this PC.'))+pre(provider==='codex'?'codex login':'claude auth login'))+'</div>';
  });
  return '<div class="vr-row vr-between"><h3>'+tr('이 PC의 AI 계정','Your AI accounts on this PC')+'</h3>'+button('providers',tr('연결 상태 확인','Check sign-in'))+'</div><div class="vr-grid">'+row.join('')+'</div>';
 }
 function me(){return data.workspace?.people.find(p=>p.id===data.workspace.me)?.name;}
 function activity(){
  return '<h3>'+tr('팀원별 작업 기록','Contributions')+'</h3>'+muted(tr('본인이 공유한 최근 60건입니다. 커밋은 검사한 시점을 가리키며 작성자를 증명하지 않습니다.','Last 60 self-reports. A commit identifies the checked snapshot, not authorship.'))+
   (data.reports.map(r=>'<div class="vr-box"><div class="vr-row">'+tag(r.who||'—')+tag(r.task)+tag(r.requirement)+tag(r.api)+muted(date(r.at))+'</div><h3>'+esc(r.work)+'</h3>'+muted(r.scope)+
    muted('v'+r.version+' · '+r.head.slice(0,10)+' · '+(r.provider==='UNCONFIRMED'?tr('AI 요청 기록 없음','No linked request'):aiName(r.provider))+' · '+tr(({TEXT_PASS:'문자열 검사 통과',TEXT_FAIL:'문자열 검사 실패',NO_CHECKS:'검사 없음',MISSING_FILES:'파일 누락'})[r.result]||'미확인',r.result))+'</div>').join('')||muted(tr('공유한 내역이 없습니다. 코드 검사 후 기여 내용을 남겨 보세요.','Inspect code to share a contribution.')));
 }
 function overview(){
  const b=data.board;
  return '<div class="vr-box vr-tint"><div class="vr-row">'+tag('v'+data.version)+esc(data.owner?tr('승인자','Reviewer'):tr('팀원','Member'))+'</div><h3>'+esc(b.goal)+'</h3>'+muted(b.why)+'</div>'+specView(b)+
   '<div class="vr-grid"><div class="vr-box"><h3>'+tr('공통 개발 규약','Conventions')+'</h3>'+pre(b.rules)+'</div><div class="vr-box"><h3>'+(data.workspace?tr('추가 합의 사항','Additional agreements'):tr('요구사항 · API','Requirements · API'))+'</h3>'+pre(b.contract)+'</div></div>'+
   '<div class="vr-row vr-between"><h3>'+tr('담당 작업','Assignments')+'</h3>'+muted(tr('최근 공유된 자체 보고 기준','Latest self-reported status'))+'</div><div class="vr-grid">'+data.tasks.map(t=>{
    const r=data.reports.find(r=>r.task===t.id),bindings=data.bindings.filter(a=>a.task===t.id);
    return '<div class="vr-box"><div class="vr-row">'+tag(t.id)+'<b>'+esc(t.who)+'</b>'+(t.requirement?tag(t.requirement)+tag(t.api):'')+'</div><h3>'+esc(t.scope)+'</h3>'+muted(t.done)+
     (t.overlaps.length?warn(tr('담당 파일 중복 · ','Overlapping files · ')+t.overlaps.join(', ')):'')+
     (bindings.some(a=>a.stamp!==t.stamp)?warn(tr('연결된 세션의 기준 확인 필요','Linked session needs review')):muted(tr('연결 수 ','Linked here · ')+bindings.length))+
     (r?muted((['codex','claude'].includes(r.provider)?aiName(r.provider):tr('AI 미확인','Unconfirmed'))+' · '+tr(({TEXT_PASS:'문자열 검사 통과',TEXT_FAIL:'문자열 검사 실패',MISSING_FILES:'파일 누락',NO_CHECKS:'검사 없음'})[r.result]||'미확인',r.result)+' · '+r.head.slice(0,8)+' · '+date(r.at))+(r.stamp!==t.stamp?warn(tr('이전 기준으로 검사함','Based on older rules')):''):muted(tr('아직 공유된 검사 없음','No shared checks yet')))+
     '<div class="vr-row">'+(!data.workspace||t.who===me()?button('link',tr('AI 연결','Link AI'),true,t.id):'')+button('check',tr('검사','Inspect'),false,t.id)+'</div></div>';
   }).join('')+'</div>'+data.proposals.map(p=>'<div class="vr-box"><h3>'+tr('변경 제안 · ','Proposal · ')+esc(p.author)+' · v'+p.base+'</h3>'+diff(JSON.stringify(b,null,2),JSON.stringify(p.board,null,2))+detail(tr('제안 전문','Full proposal'),pre(JSON.stringify(p.board,null,2)))+
    (data.owner?'<div class="vr-row">'+(p.base===data.version?button('accept',tr('승인','Approve'),true,p.id):warn(tr('이전 버전','Outdated')))+button('reject',tr('반려','Reject'),false,p.id)+'</div>':'')+'</div>').join('')+
   '<div class="vr-box"><h3>'+tr('팀 동기화','Team sync')+'</h3>'+muted(tr('승인자 지문 · 참여 전에 팀원과 대조하세요.','Verify this reviewer fingerprint with the team before joining.'))+pre(data.pin)+
   (data.online?muted('origin / voruvi/team-v1 · '+date(data.synced)):button('publish',tr('Git으로 팀 기준 공유','Publish through Git')))+
   muted(tr('팀원 목록과 기준, 제안, 검사 요약, 기여 기록은 저장소에서 볼 수 있습니다. 개인 대화와 면접 답변은 공유되지 않습니다.','The roster, brief, proposals, checks and contributions are visible in Git. Conversations and interview answers stay private.'))+'</div>';
 }
 function links(t){
  const rows=data.bindings.map(a=>{
   const now=data.tasks.find(k=>k.id===a.task);
   return '<div class="vr-box"><div class="vr-row vr-between"><b>'+esc(a.task+' · '+targetName(a.target))+'</b>'+'<div class="vr-row">'+(targets().some(v=>v.id===a.target)&&now?.stamp===a.stamp?button('chat',tr('대화 열기','Open chat'),true,a.target):'')+button('unbind',tr('연결 해제','Unlink'),false,a.target)+'</div>'+'</div>'+
    (now?.stamp!==a.stamp?warn(tr('기준 변경 · 재연결 필요','Review changes and relink'))+diff(a.text,now?.text||''):muted(a.last?tr('최근 요청 접수 · ','Last request · ')+date(a.last):tr('연결됨 · 첫 요청 대기','Linked · waiting for a request')))+'</div>';
  }).join('');
  if(data.workspace&&t.who!==me())return rows+muted(tr('자신에게 배정된 작업을 선택하세요.','Select a task assigned to you.'));
  return providers()+rows+'<div class="vr-box"><h3>'+tr('다음 요청에 포함할 내용','Context for subsequent requests')+'</h3>'+pre(t.text)+
   '<label>'+tr('연결할 대상','Link to')+'<select name="target">'+targets().map(v=>'<option value="'+esc(v.id)+'" '+(v.id===s.localSessionId?'selected':'')+'>'+esc(name(v))+'</option>').join('')+(data.workspace?'':'<option value="workflow">'+targetName('workflow')+'</option>')+'</select></label>'+
   muted(tr('선택한 대상의 이후 요청마다 위 내용을 함께 보냅니다. 공유 중이면 먼저 origin에 연결합니다. 예약과 자동 재시도에는 적용되지 않습니다.','Each new request to this target includes the preview. Shared rooms check origin first. Schedules and automatic retries are excluded.'))+
   (data.workspace?muted(tr('연결하거나 해제하면 담당 작업과 AI 종류가 팀원 목록에 반영됩니다. 대화 내용은 공유하지 않습니다.','Link changes share the task and provider in the roster. Chat contents stay private.')):'')+
   (targets().length||!data.workspace?button('bind',tr('담당 작업에 연결','Link to task'),true):muted(tr('먼저 위에서 새 대화를 만들어 주세요.','Create a chat above to get started.')))+'</div>';
 }
 function checks(t){
  const e=t.evidence;
  return '<div class="vr-box"><h3>'+esc(t.done)+'</h3>'+pre(t.files.join('\n'))+
   muted(tr('커밋된 HEAD에서 문자열 규약만 검사합니다. 동작 검증은 기존 테스트와 코드 리뷰에서 확인하세요.','Only literal rules on committed HEAD are checked. Use normal tests and review for behavior.'))+
   (data.code?.dirty?warn(tr('커밋되지 않은 변경이 있습니다.','Uncommitted changes.')):'')+
   '<div class="vr-row">'+button('inspect',tr('최근 커밋 검사','Inspect HEAD'),true)+'</div></div>'+
   (e?'<div class="vr-box">'+(e.current?tag(e.head.slice(0,10)):warn(tr('재검사 필요','Recheck required')))+muted(date(e.at))+
    (e.rows.map(r=>(r.pass?tag(tr('통과','Pass')):warn(r.reason))+pre(r.line)).join('')||muted(tr('설정된 문자열 검사가 없습니다.','No literal checks configured.')))+
    (e.missing?.length?warn(tr('읽을 수 없는 파일 · ','Unreadable files · ')+e.missing.join(', ')):'')+
    (e.workflow?detail(tr('연결된 작업의 검사 기록 · 당시 상태','Linked workflow · historical result'),pre(JSON.stringify(e.workflow,null,2))):'')+
    (e.symbols?.length?detail(tr('코드 위치','Declarations'),pre(e.symbols.map(x=>x.file+' · '+x.line+' · '+x.name).join('\n'))):'')+
    pre(e.history||tr('담당 파일의 커밋 기록 없음','No commits for these paths'))+(e.current?(data.workspace&&t.who===me()?input('work',tr('내가 한 일과 확인한 결과','My contribution and result'),'',true,'',600):'')+'<div class="vr-row">'+(!data.workspace||t.who===me()?button('report',tr('검사 요약 공유','Share summary')):'')+button('study',tr('면접 연습','Practice'),true,t.id)+'</div>':'')+'</div>':'');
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
  const w=data?.workspace,hasTasks=!!data?.tasks?.length,hasBrief=!!data?.board?.requirements||hasTasks;
  if(w&&!hasTasks&&!(hasBrief&&['overview','activity'].includes(tab))&&!['people','edit'].includes(tab))tab='people';
  $('h2').textContent=w?.name||tr('팀 워크스페이스','Team workspace');
  const tabs=[...(w?[['people',tr('팀원 초대','Members')]]:[]),...(hasBrief?[['overview',tr('팀 현황','Overview')]]:[]),
   ...((hasBrief||data?.owner)?[['edit',tr('요구사항 · API','Requirements & APIs')]]:[]),...(w&&hasBrief?[['activity',tr('기여 기록','Contributions')]]:[]),
   ...(hasTasks?[['link',tr('내 AI 연결','My AI')],['check',tr('코드 검사','Checks')],['study',tr('면접 연습','Practice')]]:[])];
  $('nav').innerHTML=ready?tabs.map(([id,label])=>'<button data-do="tab" data-key="'+id+'" aria-current="'+(tab===id)+'">'+label+'</button>').join(''):'';
  $('footer').textContent=ready&&data.online?'origin / voruvi/team-v1　·　'+tr('최근 확인 ','Last sync ')+date(data.synced):tr('이 PC에만 저장','Local to this PC');
  if(!ready){area.innerHTML=welcome();return;}
  const t=task();selected=t?.id||'';
  const picker=['link','check','study'].includes(tab)?'<label>'+tr('담당 작업','Task')+'<select name="task">'+data.tasks.map(k=>'<option value="'+esc(k.id)+'" '+(k.id===t.id?'selected':'')+'>'+esc(k.id+' · '+k.who+' · '+k.scope)+'</option>').join('')+'</select></label>':'';
  area.innerHTML='<div class="vr-stack">'+picker+({people,overview,activity,edit:()=>editor(editDraft||data.board,false,data.owner,w),link:()=>links(t),check:()=>checks(t),study:()=>study(t)})[tab]()+'</div>';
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
   if(pending)cancel();
   if(tab==='edit')editDraft=takeBoard(area);
   if(op!=='tab'){selected=key;tab=op;}else {tab=key;if(tab==='link'&&data.workspace)selected=data.tasks.find(t=>t.who===me())?.id;}
   attemptId='';data=await call('read');paint();return;
  }
  if(op==='chat'){
   if(!targets().some(v=>v.id===key))throw Error(tr('해당 프로젝트에서 대화를 다시 선택하세요.','Select a conversation in this project.'));
   await selectChat(key);d.close();return;
  }
  if(op==='refresh'&&tab==='edit')editDraft=takeBoard(area);
  if(op==='providers'){
   const fresh=await runtime.call('local.providers',{},()=>false);s.local.providers=fresh.providers;paint();return;
  }
  if(op==='copy'){
   const code=data.workspace.people.find(p=>p.id===key)?.code;
   if(!code)throw Error(tr('초대를 다시 확인하세요.','Check this invitation.'));
   await runtime.call('local.clipboard.write',{text:code},()=>false);
   notice.textContent=tr('초대 코드를 복사했습니다. 해당 팀원에게만 전달하세요.','Copied. Send this invitation only to its recipient.');return;
  }
  if(op==='sample'){
   editDraft=sample();
   if(data.workspace){
    editDraft.requirements=[{id:'REQ-1',description:editDraft.goal,acceptance:'측정 후 600초가 되면 오래된 값으로 표시한다.'}];
    editDraft.apis=[{id:'API-1',method:'GET',path:'/v1/sensors/{id}',request:'id · 센서 식별자',response:'200 · '+editDraft.contract+' 404 · 센서 없음'}];
    editDraft.tasks.forEach((t,i)=>Object.assign(t,{requirement:'REQ-1',api:'API-1',who:(data.workspace.people[i]||data.workspace.people[0]).name}));
   }
   paint();return;
  }
  if(op==='addSpec'){
   const list=$('[data-list="'+key+'"]'),used=Array.from(list.querySelectorAll('[name=id]'),n=>n.value);
   let i=1,prefix=key==='apis'?'API-':'REQ-';while(used.includes(prefix+i))i++;
   if(used.length<50){list.insertAdjacentHTML('beforeend',specRow(key,{id:prefix+i}));list.lastElementChild.querySelector('input').focus();refreshRefs();}return;
  }
  if(op==='removeSpec'){node.closest('[data-spec]').remove();refreshRefs();return;}
  if(op==='add'){
   const b=takeBoard(area);
   if(data.workspace&&(!b.requirements.length||!b.apis.length))throw Error(tr('요구사항과 API 명세를 먼저 추가하세요.','Add a requirement and API first.'));
   if(area.querySelectorAll('[data-task]').length<20){
    $('[data-tasks]').insertAdjacentHTML('beforeend',taskForm({},data.workspace,b));
    $('[data-tasks]').lastElementChild.querySelector('input').focus();
   }
   return;
  }
  if(op==='remove'){node.closest('[data-task]').remove();return;}
  if(op==='attempt'){attemptId=key;paint();return;}
  if(op==='codex'||op==='claude'){
   if(s.localProjectId!==projectId)throw Error(tr('프로젝트를 다시 선택하세요.','Select the project again.'));
   await create({dataset:{value:op}});paint();return;
  }
  const t=task(),body={};
  async function run(which=op,args=body){
   data=await call(which,args);
   if(['create','connect','save','propose','accept','reject'].includes(which)){tab='overview';editDraft=null;}
   if(['workspace','redeem','publish','invite','cancelInvite'].includes(which)&&data.workspace)tab='people';
   if(which==='bind'&&data.workspace)tab='link';if(which==='contribute')tab='activity';
   if(which==='learn')attemptId=data.practice[0].id;
   paint(which==='bind'?tr('연결했습니다. 대화 열기를 누르면 담당 작업을 시작할 수 있습니다.','Linked. Open the chat to begin.'):tr('반영했습니다.','Updated.'));
  }
  if(op==='workspace')return run(op,{name:field(area,'workspaceName'),lead:field(area,'lead')});
  if(op==='invite'){
   const names=field(area,'names');
   return confirmStep(tr('표시 이름이 저장소에 공유됩니다.','These names will be shared in the repository.'),pre(names),()=>run(op,{names}));
  }
  if(op==='cancelInvite')return confirmStep(tr('이 초대 코드를 취소할까요?','Revoke this code?'),pre(data.workspace.people.find(p=>p.id===key).name),()=>run(op,{id:key}));
  if(op==='join'||op==='publish'||op==='preview'){
   const {id:remote,label}=await call('origin');
   const info=pre(label+'\nvoruvi/team-v1')+muted(tr('신뢰하는 저장소인지 확인하세요. 이후 연결된 요청마다 Git으로 기준을 확인합니다.','Use a trusted repository. Linked requests check Git before submission.'));
   if(op==='preview'){
    const code=field(area,'code');
    return confirmStep(tr('이 저장소에서 초대를 확인할까요?','Look up the invitation here?'),info,async()=>{
     const v=await call('preview',{remote,code});
     confirmStep(tr('이 워크스페이스에 참여할까요?','Join this workspace?'),pre(v.name+' · '+tr('팀장 ','Lead ')+v.lead+'\n'+tr('내 이름 ','Your name ')+v.display)+muted(tr('참여 여부와 연결한 AI 종류, 작업 이름이 저장소에 공유됩니다.','Your membership, linked providers and task names are shared in the repository.')),()=>run('redeem',{remote,code}));
    });
   }
   if(op==='publish'&&data.workspace)return confirmStep(tr('팀 기록을 이 저장소에 공유할까요?','Publish team records here?'),info+pre(data.workspace.name+' · '+data.workspace.people[0].name)+muted(tr('저장소에 접근할 수 있는 모든 사람이 팀 기록과 변경 이력을 읽을 수 있습니다.','Everyone with repository access can read the team records and their history.'))+(data.board.requirements?pre(JSON.stringify({board:data.board,reports:data.reports,proposals:data.proposals},null,2)):''),()=>run('publish',{remote}));
   if(op==='publish')return confirmStep(tr('팀 기준과 제안, 검사 요약을 이 저장소에 공유합니다.','Share the brief, proposals and check summaries here.'),info+pre(JSON.stringify({board:data.board,proposals:data.proposals,reports:data.reports},null,2)),()=>run('publish',{remote}));
   return confirmStep(tr('팀 기록 가져오기','Fetch team record'),info,async()=>{
    const {pin,goal}=await call('join',{remote});
    confirmStep(tr('팀 승인자와 지문을 대조하세요.','Compare this fingerprint with the team reviewer.'),pre(goal+'\n'+pin),()=>run('connect',{remote,pin}));
   });
  }
  if(['create','save','propose'].includes(op)){
   body.board=takeBoard(area);
   if(data.workspace){
    if(!body.board.requirements.length||!body.board.apis.length)throw Error(tr('요구사항과 API 명세가 각각 하나 이상 필요합니다.','Add at least one requirement and API.'));
    const missing=[...area.querySelectorAll('input,textarea,select')].find(n=>!['checks','contract'].includes(n.name)&&!n.value.trim());
    if(missing){
     const message=tr('필수 항목을 입력하세요 · ','Required field · ')+missing.closest('label').firstChild.textContent;
     area.inert=false;missing.focus();throw Error(message);
    }
   }
   if(op==='propose')body.author=me()||field(area,'author');
  }
  if(['accept','reject'].includes(op))body.id=key;
  if(['bind','inspect','report','learn','answer'].includes(op))body.task=t.id;
  if(op==='bind'){body.target=field(area,'target');body.stamp=t.stamp;}
  if(op==='report'&&data.workspace){
   const work=field(area,'work');
   return confirmStep(tr('기여 내용과 검사 결과를 공유할까요?','Share your contribution and check result?'),pre([me(),t.id,t.requirement,t.api,t.evidence.head,work].join('\n'))+muted(tr('연결한 AI 종류와 검사 시각이 포함됩니다.','Includes provider and inspection time.')),()=>run('contribute',{task:t.id,work}));
  }
  if(op==='unbind')body.target=key;
  if(op==='learn'){body.language=tr('ko','en');body.head=t.evidence.head;for(const k of ['role','decision','alternative','proof'])body[k]=field(area,k);}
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
 function refreshRefs(){
  if(!data.workspace)return;
  const b=takeBoard(area);
  for(const k of ['requirement','api']){
   const ids=b[k==='api'?'apis':'requirements'].map(r=>r.id);
   for(const el of area.querySelectorAll('select[name="'+k+'"]')){
    const value=el.value;
    el.replaceChildren(...ids.map(id=>new Option(id,id)));
    if(value)el.value=value;
   }
  }
 }
 d.addEventListener('change',e=>{e.stopPropagation();if(e.target.closest('[data-spec]')&&e.target.name==='id')refreshRefs();if(e.target.name==='task'){selected=e.target.value;attemptId='';paint();}});
 $('[data-tools]').innerHTML=button('close',tr('닫기','Close'));
 await guard(async()=>{data=await call('read');if(data.workspace)tab='people';paint();});
}
root.VoruviRoom={open};
})(globalThis);
