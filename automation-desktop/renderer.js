'use strict';
const $ = id => document.getElementById(id);
const api=window.workspace;
const labels={tasks:'내 자동화',inbox:'검토함',history:'실행 기록',archive:'보관함'};
const subtitles={
  tasks:'저장한 업무를 열고 새 CSV 파일로 다시 검사하세요.',
  inbox:'중복 후보와 입력 오류를 확인하세요. 확인 후에도 원래 검사 결과는 남습니다.',
  history:'저장한 업무에서 실행한 검사 결과입니다. 예제와 빠른 검사는 제외됩니다.',
  archive:'보관한 업무는 복원한 뒤 다시 실행할 수 있습니다.'
};
const messages={
  HEADER:'거래처, 주문번호, 주문행, 금액 네 열의 이름을 확인하세요.',
  FORMAT:'파일 형식 또는 열 개수를 확인하세요.', EMPTY:'제목 아래에 데이터가 필요합니다.',
  KEY:'거래처, 주문번호, 주문행의 빈 값이나 앞뒤 공백을 확인하세요.',
  AMOUNT:'금액은 쉼표와 통화 기호 없이 정수 12자리, 소수 2자리 이내로 입력하세요.',
  LIMIT:'최대 8개 파일, 합계 1.5 MiB, 5,000행까지 선택할 수 있습니다.',
  CHANGED:'파일이 변경됐습니다. 다시 선택하세요.', ENCODING:'UTF-8 또는 CP949로 저장한 CSV를 선택하세요.',
  ENGINE:'검사 엔진을 시작하지 못했습니다. 앱 폴더를 확인하세요.',
  READ:'파일을 읽을 수 없습니다. 파일을 다시 확인하세요.',
  INVALID:'이름, 목표와 입력값을 확인하세요.', DUPLICATE:'이미 가져온 업무입니다. 보관함도 확인하세요.',
  IMPORT:'이전 Voruvi에서 내보낸 업무 기록 JSON을 선택하세요.',
  STORAGE:'로컬 저장소를 열거나 저장하지 못했습니다. 저장 공간과 권한을 확인하세요.',
  VERSION:'이 데이터는 다른 버전으로 저장되었습니다. 해당 버전의 앱으로 열어 주세요.',
  STALE:'업무가 변경되었습니다. 다시 열어 현재 내용을 확인하세요.',
  MISSING:'업무를 찾을 수 없습니다.',USED:'수정하거나 실행한 업무는 가져오기를 취소할 수 없습니다. 보관함을 이용하세요.'
};
const states={READY:'중복 없음',REVIEW:'중복 검토',BLOCKED:'입력 확인'};
let active=null, busy=false, editing=false, dirty=false;
function node(parent,tag,text,css){
  const item=document.createElement(tag);
  item.textContent=text;
  if(css)item.className=css;
  parent.append(item);
  return item;
}
function button(parent,label,action,css=''){
  const el=node(parent,'button',label,css);
  el.type='button';
  el.onclick=()=>run(action);
  return el;
}
function feedback(message,err=false){
  $('feedback').textContent=message;
  $('feedback').className=err?'error':'';
  $('feedback').hidden=!message;
  if(message)window.scrollTo(0,0);
}
function ask(title,explain,yes){
  const dialog=$('confirm');
  $('question').textContent=title;
  $('explain').textContent=explain;
  $('confirmYes').textContent=yes;
  dialog.returnValue='no';
  return new Promise(resolve=>{
    dialog.onclose=()=>resolve(dialog.returnValue==='yes');
    dialog.showModal();
  });
}
async function run(action){
  if(busy)return;
  busy=true;
  const panels=document.querySelectorAll('main,aside');
  panels.forEach(el=>el.inert=true);
  const locked=[...document.querySelectorAll('button:not(dialog button),input,textarea')].filter(x=>!x.disabled);
  locked.forEach(el=>el.disabled=true);
  feedback('');
  try{await action();}
  catch(e){feedback(messages[e.message]||'처리하지 못했습니다. 다시 시도해 주세요.',true);}
  finally{locked.forEach(el=>el.disabled=false);panels.forEach(el=>el.inert=false);busy=false;}
}
async function checked(request){
  const value=await request;
  if(value?.error)throw Error(value.error);
  return value;
}
async function leave(){
  return !dirty || await ask('작성 중인 내용을 닫을까요?','저장하지 않은 입력은 사라집니다.','닫기');
}
function screen(view,title,note){
  for(const id of ['editor','check','listing','detail','report'])$(id).hidden=true;
  for(const id of ['tools','listing','detail','report'])$(id).replaceChildren();
  document.querySelectorAll('[data-view]').forEach(el=>el.classList.toggle('current',el.dataset.view===view));
  $('title').textContent=title;$('subtitle').textContent=note;
  active=null;editing=false;dirty=false;
  delete document.body.dataset.state;
  window.scrollTo(0,0);
}
function badges(data){
  for(const [key,n] of Object.entries(data.counts))$(key+'Count').textContent=n||'';
}
async function counts(){
  const data=await checked(api.list('tasks'));
  badges(data);
  return data;
}
function form(item=null){
  screen(item?'tasks':'new',item?'업무 수정':'새 업무',
    '검사할 업무를 저장하고 같은 기준으로 반복해서 실행하세요. 목표는 기록용입니다.');
  active=item;editing=Boolean(item);
  $('name').value=item?.title||'';
  $('goal').value=item?.goal||'';
  $('save').textContent=item?'변경 저장':'업무 저장';
  $('editor').hidden=false;
  $('cancel').hidden=!item;
  if(!item)checker();
}
function checker(){
  $('check').hidden=false;
  $('checkTitle').textContent=active?'CSV 검사 실행':'CSV 빠른 검사';
  $('checkNote').textContent=active?'파일 수와 검사 요약만 기록합니다. 예제는 저장하지 않습니다.':'저장 없이 바로 검사할 수 있습니다. 실행 기록은 남지 않습니다.';
}
async function openTask(id){
  const item=await checked(api.get(id));
  screen(item.archived?'archive':'tasks',item.title,item.archived?'보관된 업무입니다.':'매출표 사전 검사 · 직접 실행');
  active=item;
  $('detail').hidden=false;
  const detail=node($('detail'),'div','','card');
  node(detail,'h2','업무 목표');
  node(detail,'p',item.goal,'taskGoal');
  if(item.batch)node(detail,'p','이전 Voruvi에서 가져온 이름과 목표입니다. 기존 검사 기준과 실행 권한은 적용되지 않습니다.','notice');
  const tools=$('tools');
  button(tools,'실행 기록',()=>list('history',0,item.id));
  if(!item.archived){
    button(tools,'수정',()=>form(item));
    checker();
  }
  const actions=node(detail,'div','','controls right');
  if(item.batch && item.revision===1){
    button(actions,'가져오기 취소',async()=>{
      if(!await ask('가져오기를 취소할까요?','가져온 업무를 이 앱에서 제거합니다. 원본은 유지됩니다.','가져오기 취소'))return;
      await checked(api.undo(item.batch));
      await list('tasks');feedback('가져오기를 취소했습니다.');
    },'plain');
  }
  button(actions,item.archived?'업무 복원':'보관함으로 이동',async()=>{
    await checked(api.archive(item.id,item.revision,!item.archived));
    await list('tasks');feedback(item.archived?'복원했습니다.':'보관했습니다. 기존 실행 기록은 유지됩니다.');
  },'plain');
}
function money(amount){
  const [whole,decimals]=amount.split('.');
  return (whole==='-0'?'-0':BigInt(whole).toLocaleString('ko-KR'))+'.'+decimals;
}
function report(panel,data,names){
  panel.replaceChildren();
  panel.hidden=false;
  const heading=node(panel,'div','','block');
  const blocked=data.state==='BLOCKED';
  node(heading,'h2',blocked?'검사 중단':data.rows+'행 검사');
  node(heading,'span',data.held?'검토 보류 '+data.held+'행':states[data.state],'status '+data.state);
  if(blocked){
    const pos=data.file ? (names?.[data.file-1]||'파일 '+data.file)+(data.row?' · '+data.row+'번째 레코드':'')+'  ' : '';
    node(panel,'p',pos+(messages[data.reason]||messages.READ),'notice');
    return;
  }
  const metrics=node(panel,'div','','metrics');
  for(const [name,amount] of [['전체 금액',data.total],['중복 제외 후보',data.candidate],['검토 보류',data.pending]]){
    const cell=node(metrics,'div','','metric');
    node(cell,'p',name);node(cell,'strong',money(amount));
  }
  node(panel,'p',data.held?'거래처·주문번호·주문행이 같은 행을 모두 보류했습니다.'+
    (data.held>10?' 처음 10건만 표시합니다.':''):'거래처·주문번호·주문행이 같은 행이 없습니다.','notice');
  const refs=names||Array.from({length:Math.max(0,...data.examples.map(x=>x.file))},(_,i)=>'파일 '+(i+1));
  refs.forEach((name,i)=>{
    const hits=data.examples.filter(x=>x.file===i+1).map(x=>x.row);
    if(!names&&!hits.length)return;
    const row=node(panel,'div','','source');
    node(row,'span',name);node(row,'span',hits.length?'검토할 레코드 '+hits.join(', '):data.held>10?'':'중복 없음');
  });
}
async function inspect(example){
  const task=active?{id:active.id,revision:active.revision}:null;
  const data=await checked(example?api.example():api.pick(task));
  if(!data)return;
  report($('report'),data,data.names);
  document.body.dataset.state=data.state;
  if(task&&!example)await counts();
  $('report').scrollIntoView({block:'nearest'});
}
function drawTasks(data,view){
  for(const item of data.items){
    const card=node($('listing'),'article','','card entry');
    const bar=node(card,'div','','bar');
    node(bar,'h2',item.title);
    button(bar,view==='archive'?'상세 보기':'업무 열기',()=>openTask(item.id));
    node(card,'p',item.goal);
    const tags=node(card,'div','','tags');
    node(tags,'span','검사 '+item.executions+'회');
    if(item.batch)node(tags,'span','이전 업무','status soft');
    if(item.lastState)node(tags,'span',states[item.lastState],'status '+item.lastState);
  }
}
function drawRuns(data,view,focus){
  for(const item of data.items){
    const card=node($('listing'),'article','','card entry');
    const bar=node(card,'div','','bar');
    node(bar,'h2',item.title);
    node(bar,'span',states[item.state],'status '+item.state);
    const when=new Date(item.created).toLocaleString('ko-KR');
    node(card,'p',when+' · 파일 '+item.files+'개 · 업무 버전 '+item.revision+(item.acknowledged?' · 검토 확인됨':''));
    const section=node(card,'div','','summary');
    section.hidden=true;
    const actions=node(card,'div','','controls');
    const toggle=button(actions,'결과 보기',()=>{
      if(section.hidden){report(section,item.summary);toggle.textContent='접기';}
      else{section.hidden=true;toggle.textContent='결과 보기';}
    });
    button(actions,'업무 열기',()=>openTask(item.task),'plain');
    if(view==='inbox'){
      button(actions,'검토 확인',async()=>{
        if(!await ask('검토함에서 정리할까요?','확인 표시만 남깁니다. 오류나 중복이 해결된 것으로 판정하지 않습니다.','확인 표시'))return;
        await checked(api.ack(item.id));
        await list(view,data.page,focus);feedback('실행 기록에 확인 표시를 남겼습니다.');
      },'plain');
    }
  }
}
async function list(view,page=0,focus=null,existing=null){
  const data=existing||await checked(api.list(view,page,focus));
  badges(data);
  const title=focus?(await checked(api.get(focus))).title+' · 실행 기록':labels[view];
  screen(view,title,subtitles[view]);
  $('listing').hidden=false;
  if(focus)button($('tools'),'업무로 돌아가기',()=>openTask(focus));
  if(!data.items.length){
    const empty=node($('listing'),'div','','card empty');
    node(empty,'h2',{tasks:'저장한 업무가 없습니다',inbox:'확인할 항목이 없습니다',history:'실행 기록이 없습니다',archive:'보관한 업무가 없습니다'}[view]);
    if(view==='tasks')button(empty,'첫 업무 만들기',()=>form(),'primary');
    return;
  }
  if(view==='tasks'||view==='archive')drawTasks(data,view);else drawRuns(data,view,focus);
  if(data.page||data.more){
    const nav=node($('listing'),'div','','pages');
    if(data.page)button(nav,'이전',()=>list(view,data.page-1,focus));
    node(nav,'small','전체 '+data.size+'건 · '+(data.page+1)+'페이지');
    if(data.more)button(nav,'다음',()=>list(view,data.page+1,focus));
  }
}
for(const el of document.querySelectorAll('[data-view]')){
  el.onclick=()=>run(async()=>{
    if(!await leave())return;
    if(el.dataset.view==='new')form();else await list(el.dataset.view);
  });
}
$('taskForm').oninput=()=>{dirty=true;};
$('taskForm').onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
    const name=$('name').value.trim(),goal=$('goal').value.trim();
    if(!name||!goal)throw Error('INVALID');
    const result=await checked(editing?api.edit(active.id,active.revision,name,goal):api.create(name,goal));
    await counts();await openTask(result.id);feedback('업무를 이 PC에 저장했습니다.');
  });
};
$('cancel').onclick=()=>run(async()=>{if(await leave())await openTask(active.id);});
$('example').onclick=()=>run(()=>inspect(true));
$('pick').onclick=()=>run(()=>inspect(false));
$('import').onclick=()=>run(async()=>{
  if(!await leave())return;
  if(!await ask('이전 업무 가져오기','기존 Voruvi에서 내보낸 JSON의 업무 이름과 목표만 복사합니다. 파일 권한과 검토 결과는 가져오지 않습니다.','JSON 선택'))return;
  const result=await checked(api.importRecord());
  if(result){await counts();await openTask(result.id);feedback('이전 업무를 가져왔습니다.');}
});
window.workspaceReady=run(async()=>{
  const data=await counts();
  if(data.counts.tasks)await list('tasks',0,null,data);
  else form();
});
