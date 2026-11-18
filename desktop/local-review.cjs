// A local review draft only: no Git mutation, remote API, model or publication authority.
const outcomes=require('./local-outcomes.cjs'),io=require('./local-verification-io.cjs'),limits=require('./local-execution-limits.cjs'),{publicDTO}=require('./company-client.cjs');
const clean=(value,max=4000)=>String(publicDTO(String(value??'').replace(/\b(?:Proxy-)?Authorization\s*:\s*(?:Basic|Bearer)\s+[A-Za-z0-9._~+\/=-]+/gi,'Authorization: 비공개 값').replace(/\b(?:X-API-Key|API-Key|X-Auth-Token)\s*:\s*[^\r\n"'<>]+/gi,'비공개 인증 헤더').replace(/\b([a-z][a-z0-9+.-]*:\/\/)[^\/\s@]+@/gi,'$1비공개값@').replace(/(^|\s)-[uH]\S+/gi,'$1비공개 인자').replace(/(?:Bearer\s+|sk-)[\w.-]+/gi,'[REDACTED]').replace(/(^|\s)(--?(?:token|password|passwd|secret|api[-_]?key|access[-_]?token|client[-_]?secret|authorization|credential|u|user|h|header|proxy-user))(?:\s*=\s*|\s+)(?:"[^"]*"|'[^']*'|\S+)/gi,'$1$2 [비공개 값]'))).replace(/[<>`\[\]]/g,'').slice(0,max);
function commandText(argv){const safe=[];let hide=false;for(const arg of argv){if(hide){safe.push('비공개 값');hide=false;continue;}if(/^-[uH].+/i.test(arg)&&!arg.startsWith('--')){safe.push('비공개 인자');continue;}if(/^--?(?:token|password|passwd|secret|api[-_]?key|access[-_]?token|client[-_]?secret|authorization|credential|u|user|h|header|proxy-user)(?:=|$)/i.test(arg)){const equal=arg.indexOf('=');safe.push(equal<0?line(arg):line(arg.slice(0,equal))+'=비공개 값');hide=equal<0;}else safe.push(line(arg));}return safe.join(' ');}
const line=value=>clean(value,1024).replace(/[\r\n]/g,' ');
const label=value=>({PASS:'통과',FAIL:'실패',STALE:'현재 파일 다시 확인 필요',INCONCLUSIVE:'확인 불충분',STOPPED:'중단',COMPLETED:'응답 완료',VERIFIED:'검증 완료'})[value]||'미확인';
function plainSummary(r,p,report,{ready,currentSource,commands,files}){
 const current=currentSource==='MATCHED'&&r.composition.approvalCurrent(p),final=require('./renderer/local-final-report.js').select(p,require('./renderer/local-conversations.js').executions(r.data,p))?.content;
 const state=ready&&commands.length>0?'PASS':currentSource==='BUSY'?'BUSY':currentSource==='STALE'||report.execution.verification==='STALE'?'STALE':currentSource==='UNAVAILABLE'?'UNAVAILABLE':!current?'INCONCLUSIVE':['FAIL','BLOCKED','STOPPED'].includes(report.execution.verification)?report.execution.verification:!commands.length?'NOT_RUN':'INCONCLUSIVE',items=[];
 if(state==='BUSY')items.push('작업과 검사가 끝난 뒤 다시 확인해 주세요.');
 else if(state==='STALE')items.push('파일이 바뀌었으니 현재 파일을 다시 검사해 주세요.');
 else if(state==='FAIL')items.push('검사에서 발견된 문제를 수정한 뒤 다시 검사해 주세요.');
 else if(state!=='PASS')items.push(state==='NOT_RUN'?'검사 방법과 변경 허용 범위를 정하고 검사를 실행해 주세요.':'현재 파일과 작업 설정, 검사 기록을 다시 확인해 주세요.');
 if(current&&report.execution.changeScope==='FAIL')items.push('허용 범위 밖의 변경을 확인해 주세요. 자동으로 되돌리지는 않았어요.');
 if(final)items.push(...final.remaining.map(line));else if(ready)items.push('팀원의 추가 작업 안내가 없어 결과를 한 번 확인해 주세요.');
 const actions=[...new Set(items)];
 return {version:1,changes:{reported:final?final.changes.map(c=>line(c.text)):[],files:files.map(line),total:report.files.length,coverage:report.filesCoverage,current},verification:{state,total:commands.length,passed:commands.filter(c=>c.status==='PASS'&&c.exitCode===0&&c.matched).length,scope:current?report.execution.changeScope:'INCONCLUSIVE'},next:{state:state!=='PASS'?'NEEDED':!final?'UNKNOWN':actions.length?'NEEDED':'NONE',items:actions}};
}
async function prepare(r,{planId}={}){
 await r.init();const p=r.composition.plan(planId),report=outcomes.report(r.data,p.id),reasons=[],commands=[],cache=new Map();
 // Reject mixed-time drafts: mutable verification and running sessions are not part of the approval hash.
 const revision=()=>{const sessions=r.data.sessions.filter(s=>s.planId===p.id||p.tasks.some(t=>t.sessionId===s.id)),paths=new Set(sessions.map(s=>s.cwd));return io.hash(JSON.stringify({plan:p,report:outcomes.report(r.data,p.id),sessions:sessions.map(s=>({id:s.id,state:s.state,runId:s.runId,planId:s.planId})),active:[...r.active.keys()].filter(id=>paths.has(r.session(id).cwd)).sort()}));},startedRevision=revision();
 if(!r.composition.approvalCurrent(p))reasons.push('승인된 요청·역할·실행 한도의 연결이 변경됐어요. 현재 작업을 다시 확인해 주세요.');
 const activePaths=new Set([...r.active.keys()].map(id=>r.session(id).cwd)),busy=['RUNNING','STOPPING','DRAFT'].includes(p.state)||(p.tasks||[]).some(t=>t.sessionId&&activePaths.has(r.session(t.sessionId).cwd)||p.checks?.tasks?.[t.id]?.phase!=='IDLE');
 let currentSource=busy?'BUSY':'MATCHED';
 if(busy)reasons.push('진행 중인 작업과 검증이 끝난 뒤 확인해 주세요.');
 if(!report.execution.verifiedSuccess)reasons.push('기록된 검사와 변경 범위가 모두 통과한 상태가 아니에요.');
 if(report.filesCoverage!=='COMPLETE')reasons.push('변경 파일 수집이 완전하지 않아 추가 확인이 필요해요.');
 for(const t of p.tasks||[]){
  const record=p.checks?.tasks?.[t.id],v=record?.current,s=r.data.sessions.find(s=>s.id===t.sessionId);
  for(const c of (p.checks?.contract?.criteria||[]).filter(c=>c.taskId===t.id&&c.required&&c.kind==='command')){
   const row=v?.assessment?.rows?.find(a=>a.criterionId===c.id),e=v?.evidence?.find(e=>e.id===row?.evidenceId&&e.criterionId===c.id),argv=e?.result?.argv;
   if(!Array.isArray(argv)||JSON.stringify(argv)!==JSON.stringify(c.argv))reasons.push('실제로 실행한 검사 명령을 충분히 확인할 수 없어요.');
   commands.push({taskId:t.id,status:e?.status||'NOT_RUN',exitCode:e?.result?.exitCode??'UNKNOWN',argv:Array.isArray(argv)?argv:null,matched:Array.isArray(argv)&&JSON.stringify(argv)===JSON.stringify(c.argv)});
  }
  if(busy)continue;
  if(!v||!s?.cwd){currentSource='UNAVAILABLE';continue;}
  try{if(!cache.has(s.cwd))cache.set(s.cwd,await r.composition.verifier.snapshot(p,s.cwd));const snapshot=cache.get(s.cwd);if(snapshot.coverage!=='COMPLETE')currentSource='UNAVAILABLE';else if(snapshot.fingerprint!==v.sourceFingerprint&&currentSource!=='UNAVAILABLE')currentSource='STALE';
   for(const e of v.evidence||[])if(e.result?.path&&e.result?.sha256){const file=await io.artifact(s.cwd,e.result.path);if(file.sha256!==e.result.sha256&&currentSource!=='UNAVAILABLE')currentSource='STALE';}
  }catch{currentSource='UNAVAILABLE';}
 }
 if(revision()!==startedRevision)throw Object.assign(Error('작업이나 검사 기록이 초안 작성 중 변경됐어요. 작업이 끝난 뒤 다시 정리해 주세요.'),{code:'LOCAL_TRUSTED_ERROR',status:409});
 if(r.storageError)currentSource='UNAVAILABLE';
 if(!r.composition.approvalCurrent(p))reasons.push('초안을 만드는 중 승인된 작업 연결이 변경됐어요. 다시 확인해 주세요.');
 if(currentSource==='STALE')reasons.push('현재 파일이 검사 당시와 달라요. 현재 파일은 다시 확인해야 해요.');
 if(currentSource==='UNAVAILABLE')reasons.push('현재 파일 상태를 확인하지 못했어요. 검사와 변경 범위를 다시 확인해 주세요.');
 const ready=!reasons.length&&currentSource==='MATCHED',budget=limits.state(r.data,p),provenance=report.provenance==='PROVIDER_REPORTED'?'Provider 보고 기록 · 실제 청구액은 미확인':report.provenance==='SYNTHETIC'?'합성 기록 · 실제 모델 실행 결과가 아니에요.':'합성·혼합 또는 출처 미확인 기록 · 실제 모델 성과로 확정하지 않아요.';
 const title=line(p.goal).slice(0,120)||'작업 결과 검토',files=report.files.slice(0,100),checks=commands.slice(0,48);
 const summary=plainSummary(r,p,report,{ready,currentSource,commands,files}),followUps=[...new Set([...reasons,...summary.next.items])];
 const markdown=[`# ${title}`,`검토 상태: ${ready?'설정된 검사와 변경 범위 확인 · 검토 가능':'추가 확인 필요'}`,'',provenance,'','## 요청',...clean(p.goal).split(/\r?\n/).map(v=>'> '+v),'','## 변경 파일',...(files.length?files.map(v=>'- `'+line(v)+'`'):['- 수집된 변경 파일 없음']),...(report.files.length>files.length?[`- 전체 ${report.files.length}개 중 ${files.length}개만 표시했어요. 앱 상세에서 나머지를 확인하세요.`]:[]),'','## 기록된 검사',...(checks.length?checks.map(v=>`- ${v.argv?commandText(v.argv):'명령 정보 미확인'}: ${label(v.status)} · 종료값 ${line(v.exitCode)}`):['- 실행한 공개 검사 정보를 확인할 수 없어요.']),`- 변경 범위: ${label(report.execution.changeScope)}`,`- 현재 파일 대조: ${currentSource==='MATCHED'?'검사 당시 파일과 일치':currentSource==='STALE'?'파일 변경 · 다시 검사 필요':'확인 필요'}`,'','## AI 팀 처리 기록',...report.agents.map(v=>`- ${line(v.role)}: ${label(v.status)}`),'','## 실행 및 비용',`- 호스트 실행 시도: ${line(report.providerDispatchAttempts)}회`,`- 재작업: ${line(report.rework.count)}회`,...(budget?[`- 이번 요청 실행 한도: ${line(budget.attempts)} / ${line(budget.maxProviderRequests)}회`]:[]),`- API 환산 추정: ${line(report.apiEquivalentUSD)} USD · 실제 청구액 미확인`,'','## 확인할 사항',...(followUps.length?followUps.map(v=>'- '+v):['- 설정된 검사 범위의 결과예요. 모든 요구사항과 결함이 검증됐다는 보장은 아니에요.']),'- 로컬에서 만든 초안이며 GitHub에 등록하지 않았어요. 내용과 공개 범위를 확인한 뒤 사용하세요.','- 복사 후에는 파일이 달라질 수 있어요. 실제 PR 작성·검토 전에 다시 확인하세요.'].join('\n');
 return {planId:p.id,projectId:p.projectId,title,markdown,summary,ready,currentSource,reasons:[...new Set(reasons)],localOnly:true,provenance:report.provenance};
}
module.exports={prepare};
