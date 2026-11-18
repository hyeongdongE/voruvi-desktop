(function(root){
 'use strict';const I=globalThis.SupervisorI18n||{text:v=>v,fragment:v=>v,labels:v=>v,html:(s,...v)=>s.reduce((o,p,i)=>o+p+(i<v.length?v[i]:''),'')};
 const shorten=(text,limit=240)=>{const chars=Array.from(String(text||''));return chars.slice(0,limit).join('')+(chars.length>limit?'…':'');};
 const words=text=>String(text||'').replace(/\bCLI\b/g,'AI 도구').replace(/\bProvider\b/g,'AI 서비스').replace(/\bWorktree\b/g,'별도 작업 폴더').replace(/\bMode\b/g,'작업 종류');
 function plan(s,v){if(v?.projectId!==s.localProjectId)return;return s.local?.plans?.find(p=>p.id===v.planId&&p.projectId===v.projectId);}
 function request(s,v,m){
  if(v?.projectId!==s.localProjectId)return {text:I.text('선택한 작업의 기록이 아니에요.'),materials:null};
  const record=m.presentation;
  if(record?.kind==='HOST_TASK'&&record.planId===v.planId&&record.taskId===v.planTaskId&&record.runId===m.runId&&typeof record.request==='string')return {text:record.request,materials:m.text,host:true};
  const p=plan(s,v),t=p?.tasks?.find(t=>t.id===v.planTaskId&&t.sessionId===v.id&&t.runId&&t.runId===m.runId);
  if(t&&typeof p.goal==='string')return {text:p.goal,materials:m.text,host:true,legacy:true};
  if(v.planId&&String(m.text||'').length>600)return {text:I.text('이전 요청과 전달 자료가 저장돼 있어요.'),materials:m.text,folded:true};
  return {text:m.text||'',materials:null};
 }
 function measured(s,v,shownPlan){
  const p=shownPlan||plan(s,v);if(!p||p.projectId!==s.localProjectId)return {measured:false,files:[]};
  const entries=shownPlan?p.tasks:p.tasks.filter(t=>t.id===v?.planTaskId);
  if(!entries?.length)return {measured:false,files:[]};
  const changes=[];
  for(const t of entries){const session=s.local?.sessions.find(x=>x.id===t.sessionId&&x.projectId===p.projectId),r=t.result;if(!session||!t.runId||session.runId!==t.runId||r?.runId!==t.runId||r.sessionId!==session.id||r.sourceProvenance!=='MEASURED'||!Array.isArray(r.fileChanges))return {measured:false,files:[]};changes.push(...r.fileChanges.filter(f=>typeof f.path==='string'));}
  const unique=new Map();for(const f of changes){const previous=unique.get(f.path);unique.set(f.path,{path:f.path,change:previous&&previous.change!==f.change?'CHANGED':f.change});}return {measured:true,files:[...unique.values()]};
 }
 function excerpt(text){const body=String(text||'').replace(/```[\s\S]*?```/g,'');return shorten(body.split(/\r?\n/).map(x=>x.replace(/^\s*[#>*-]+\s*/,'').replace(/\*\*/g,'').trim()).find(x=>x&&!/^[{\[]/.test(x))||'');}
 function check(s,v,status,shownPlan){
  const p=shownPlan||plan(s,v),project=s.local?.projects.find(x=>x.id===s.localProjectId);
  if(status==='NOT_RUN'){
   const command=p?.checks?.contract?.criteria?.some(c=>c.kind==='command'&&c.argv?.length)||project?.workflow?.testArgv?.length;
   if(!command)return {text:I.text('자동으로 확인할 검사 방법이 지정되지 않았어요.'),action:'workflow-scope-help',label:I.text('검사 방법 선택')};
   if(!p)return {text:I.text('이 대화에는 자동 검사 기록이 없어요.'),action:'workflow-new',label:I.text('검사와 함께 새 작업')};
   return {text:I.text('아직 결과를 확인하는 검사를 하지 않았어요.'),action:'local-summary-records',label:I.text('기록 확인')};
  }
  if(status==='BLOCKED'||status==='INCONCLUSIVE')return {text:I.text('검사가 완료되지 않았어요. 실행 기록에서 이유를 확인해 주세요.'),action:'local-summary-records',label:I.text('이유 확인')};
  if(status==='FAIL')return {text:I.text('검사에서 수정이 필요한 문제가 발견됐어요.'),action:'local-summary-records',label:I.text('발견한 문제 보기')};
  if(status==='STALE')return {text:I.text('파일이 바뀌어 이전 검사 결과를 다시 확인해야 해요.'),action:'local-summary-records',label:I.text('이전 결과 보기')};
  return {action:null};
 }
 // One place for user-facing check states: plain words, one tone and no internal codes on the default screen.
 const CHECK=I.labels({PASS:{tone:'pass',title:'확인 완료',text:'고른 검사를 모두 통과했어요.'},FAIL:{tone:'bad',title:'문제를 찾았어요',text:'검사에서 고쳐야 할 문제가 나왔어요.'},STALE:{tone:'act',title:'다시 확인이 필요해요',text:'확인한 뒤에 파일이 바뀌었어요. 지금 파일로 다시 확인해야 결과를 믿을 수 있어요.'},CHECKING:{tone:'prog',title:'확인 중',text:'지금 파일이 바뀌었는지 확인하고 있어요.'},VERIFYING:{tone:'prog',title:'확인 중',text:'Voruvi가 결과를 확인하고 있어요.'},REVIEWING:{tone:'prog',title:'검토 중',text:'Voruvi가 결과를 따로 검토하고 있어요.'},REWORKING:{tone:'prog',title:'다시 작업 중',text:'찾은 문제를 고치고 다시 확인하고 있어요.'},UNAVAILABLE:{tone:'none',title:'지금은 확인할 수 없어요',text:'파일 상태를 읽지 못했어요. 다시 확인해 주세요.'},NOT_RUN:{tone:'none',title:'확인하지 않았어요',text:'검사를 실행하지 않아 결과를 확인하지 않았어요.'},INCONCLUSIVE:{tone:'none',title:'추가 확인이 필요해요',text:'확인한 정보만으로는 통과 여부를 정할 수 없어요.'},BLOCKED:{tone:'bad',title:'확인을 끝내지 못했어요',text:'검사가 중간에 멈췄어요. 이유를 확인해 주세요.'},PARTIAL:{tone:'none',title:'일부만 확인했어요',text:'일부 항목만 확인됐어요.'},UNKNOWN:{tone:'none',title:'확인 상태를 알 수 없어요',text:'확인 기록을 찾지 못했어요.'}});
 const checkScope=(p,taskId,freshness)=>{const facts=root.SupervisorFinalReport?.facts(p,freshness);if(!taskId)return facts?.scope;const rows=(facts?.checks||[]).filter(r=>r.taskId===taskId&&r.kind==='change_scope');return !rows.length?'NOT_RUN':rows.every(r=>r.status==='PASS')?'PASS':rows.some(r=>r.status==='FAIL')?'FAIL':'INCONCLUSIVE';};
 const checkState=(status,scope)=>({status:Object.hasOwn(CHECK,status)?status:'UNKNOWN',...(CHECK[status]||CHECK.UNKNOWN),...(status==='PASS'&&scope!==undefined&&scope!=='PASS'?{tone:'none',title:I.text('고른 검사만 통과했어요'),text:scope==='FAIL'?I.text('허용 범위 밖의 파일 변경이 있어요.'):scope==='NOT_RUN'?I.text('고른 검사는 통과했지만 파일 범위는 확인하지 않았어요.'):I.text('고른 검사는 통과했지만 파일 범위는 추가 확인이 필요해요.')}:{})});
 const VALUE=I.labels({UNKNOWN:'알 수 없음',UNAVAILABLE:'확인할 수 없음',COMPLETE:'전체',PARTIAL:'일부',NOT_RUN:'실행 안 함',PASS:'통과',FAIL:'실패',STALE:'다시 확인 필요',CHECKING:'확인 중',INCONCLUSIVE:'판단 보류',BLOCKED:'멈춤',NONE:'없음',EMPTY:'없음',OFF:'꺼짐',DISABLED:'꺼짐',SELECTED:'선택됨',INCLUDED:'포함됨',READY:'준비됨',SKIPPED:'건너뜀'});
 const value=v=>v===undefined||v===null||v===''?I.text('알 수 없음'):Object.hasOwn(VALUE,v)?VALUE[v]:String(v);
 const MESSAGES=I.labels([[/^소스 또는 산출물이 바뀌어 이전 Evidence는 STALE입니다\.?$/,'확인한 뒤에 파일이 바뀌어 이전 확인 결과는 지금 파일과 맞지 않아요.'],[/^작업 상태가 바뀌어 자동 수정을 멈췄어요\. 현재 결과를 다시 확인해 주세요\.$/,'작업 상태가 바뀌어 자동 수정을 멈췄어요. 현재 결과를 다시 확인해 주세요.'],[/^파일이나 검사 기준이 바뀌어 자동 수정을 멈췄어요\. 현재 파일을 다시 확인해 주세요\.$/,'파일이나 검사 기준이 바뀌어 자동 수정을 멈췄어요. 현재 파일을 다시 확인해 주세요.'],[/^자동 수정의 현재 실행 확인이 필요해요\.$/,'자동 수정의 현재 실행 확인이 필요해요.']]);
 const plain=text=>{const raw=String(text||'');for(const [pattern,replacement] of MESSAGES)if(pattern.test(raw))return replacement;return raw;};
 root.SupervisorReadable=Object.freeze({shorten,words,request,measured,excerpt,check,checkScope,checkState,value,plain});
})(globalThis);
