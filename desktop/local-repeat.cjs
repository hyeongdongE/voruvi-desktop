// Historical methods are references. Current project grants and fresh checks remain authoritative.
const fs=require('node:fs/promises'),path=require('node:path'),io=require('./local-verification-io.cjs'),memory=require('./local-workflow-memory.cjs'),outcomes=require('./local-outcomes.cjs');
const same=(a,b)=>process.platform==='win32'?path.resolve(a).toLowerCase()===path.resolve(b).toLowerCase():path.resolve(a)===path.resolve(b);
const fail=message=>Object.assign(Error(message),{code:'LOCAL_TRUSTED_ERROR',status:409});
const canonicalPaths=paths=>[...new Set(paths)].sort();
async function sourceSnapshot(r,projectId,cwd,paths,input){
 const first=await io.snapshot(r,projectId,cwd),view=await r.gitView(projectId,cwd),blank={files:[],changed:[],coverage:'COMPLETE'};
 const ignored=async()=>{
  if(!view.git)return [];
  const names=(await r.git(cwd,['ls-files','-z','--others','--ignored','--exclude-standard'])).split('\0').filter(Boolean);
  // Enumerate names only, and read ignored bytes only when the historical scope permits them.
  const result=io.scopeChanges(blank,{...blank,files:names.map(path=>({path,sha256:'name-only'}))},paths);
  if(result.status==='BLOCKED')throw fail('일부 허용 파일을 안전하게 관측하지 못했어요. 입력만 불러와 범위를 확인해 주세요.');
  const excluded=new Set(result.violations.map(v=>v.path));return names.filter(n=>!excluded.has(n)).sort();
 };
 const names=await ignored(),files=[];let bytes=first.files.reduce((n,v)=>n+(v.bytes||0),0);
 if(first.files.length+names.length>5000)throw fail('반복 준비의 파일 수 한도를 넘었어요. 더 좁은 작업 범위가 필요해요.');
 for(const name of names){const info=await fs.lstat(await io.safePath(cwd,name));if(bytes+info.size>256*1024*1024)throw fail('반복 준비의 입력 크기 한도 256MiB를 초과했어요. 범위를 좁혀 주세요.');const v=await io.artifact(cwd,name,{textLimit:0});bytes+=v.bytes;if(bytes>256*1024*1024)throw fail('반복 준비 입력 크기를 확인할 수 없어요.');files.push({path:name,sha256:v.sha256,bytes:v.bytes});}
 const second=await io.snapshot(r,projectId,cwd);
 if(second.fingerprint!==first.fingerprint||JSON.stringify(names)!==JSON.stringify(await ignored()))throw fail('파일이 준비 중 변경됐어요. 작업 방식을 다시 불러와 주세요.');
 for(const v of files){const current=await io.artifact(cwd,v.path,{textLimit:0});if(current.sha256!==v.sha256||current.bytes!==v.bytes)throw fail('허용 파일이 준비 중 변경됐어요. 다시 불러와 주세요.');}
 if(input){if(files.length)throw require('./local-schedule-inputs.cjs').fail();for(const f of input.files)if(!second.files.some(v=>v.path===f.path&&v.sha256===f.sha256&&v.bytes===f.bytes))throw require('./local-schedule-inputs.cjs').fail();await require('./local-schedule-inputs.cjs').unchanged(cwd,input.files);}
 const masked=input&&io.hash(JSON.stringify({head:second.head,files:second.files.map(f=>input.files.some(v=>v.path===f.path)?{path:f.path,schemaHash:input.files.find(v=>v.path===f.path).schemaHash}:f)}));
 return {fingerprint:io.hash(JSON.stringify({project:second.fingerprint,allowedIgnored:files})),...(input?{ruleFingerprint:io.hash(JSON.stringify({project:masked,allowedIgnored:files}))}:{})};
}
function historical(data,p){
 // A passive STALE marker does not erase an immutable prior PASS, and is never reset in storage.
 const copy=structuredClone(p);
 for(const t of copy.tasks||[]){const r=copy.checks?.tasks?.[t.id];if(r?.status==='STALE'&&r.current?.assessment?.status==='PASS')r.status='PASS';}
 if(copy.checks?.status==='STALE'&&copy.tasks.every(t=>copy.checks.tasks[t.id]?.status==='PASS'))copy.checks.status='PASS';
 return outcomes.report({...data,plans:[copy]},copy.id).execution.verifiedSuccess;
}
function scope(p){
 const sets=(p.tasks||[]).map(t=>(p.checks?.contract?.criteria||[]).filter(c=>c.taskId===t.id&&c.required&&c.kind==='change_scope').map(c=>c.allowedPaths));
 if(!sets.length||sets.some(a=>a.length!==1||!Array.isArray(a[0])))throw fail('이전 작업의 변경 허용 범위를 확인할 수 없어요. 입력만 불러와 새로 준비해 주세요.');
 const paths=canonicalPaths(sets[0][0]),blank={files:[],changed:[],coverage:'COMPLETE'};
 if(io.scopeChanges(blank,blank,paths).status!=='PASS'||sets.some(a=>JSON.stringify(canonicalPaths(a[0]))!==JSON.stringify(paths)))throw fail('역할별 변경 범위가 달라요. 입력만 불러와 현재 범위를 직접 확인해 주세요.');
 return paths;
}
async function prepare(r,{projectId,workflowId,worktreePath,inputPaths}={}){
 await r.init();const project=r.project(projectId),item=r.data.reusableRequests?.find(w=>w.id===workflowId&&w.projectId===projectId),p=item&&r.data.plans?.find(p=>p.id===item.sourcePlanId&&p.projectId===projectId);
 const sourceValid=()=>p&&p.state==='COMPLETED'&&r.composition.approvalCurrent(p)&&historical(r.data,p)&&item.text===p.goal&&item.executionMode===(p.executionMode||'AUTO')&&item.memoryReference?.sourcePlanId===p.id&&item.memoryReference?.contractHash===p.checks?.contract?.hash;
 if(!sourceValid())throw fail('검증된 이전 작업 방식이 없어요. 기본 입력 불러오기는 계속 사용할 수 있어요.');
 if([...r.active.keys()].some(id=>r.session(id).projectId===projectId)||r.data.plans.some(p=>p.projectId===projectId&&['RUNNING','STOPPING'].includes(p.state)))throw fail('진행 중인 작업이 끝난 뒤 반복 작업을 준비해 주세요.');
 const g=r.composition.workflowGrant(projectId,p.preferred||project.workflow?.provider),cwd=worktreePath||project.path;
 if(!path.isAbsolute(cwd)||!same(await fs.realpath(cwd),cwd)||!same(await fs.realpath(project.path),project.path))throw fail('프로젝트 경로가 변경됐어요. 다시 준비해 주세요.');
 if(!same(cwd,project.path)&&!(await r.worktreeList(projectId)).some(t=>t.managed&&t.status==='READY'&&same(t.path,cwd)))throw fail('허용된 프로젝트 또는 관리 작업 폴더를 선택해 주세요.');
 const inspection=await r.composition.inspect(projectId),reference=memory.compare(item.memoryReference,{versions:inspection.versions,grantId:g.id,provider:g.provider,testArgv:g.testArgv});
 if(reference.status!=='MATCHED_DECLARED_CONTEXT')throw fail('이전 작업과 현재 허용 설정·검사 방법이 달라요. 입력만 불러와 다시 준비해 주세요.');
 const allowedChanges=scope(p),input=inputPaths?await require('./local-schedule-inputs.cjs').observe(r,projectId,cwd,inputPaths,allowedChanges,g):null,source=await sourceSnapshot(r,projectId,cwd,allowedChanges,input),catalog=await r.composition.catalog();
 if(!sourceValid())throw fail('이전 검증 기록이 변경됐어요. 다시 준비해 주세요.');
 const context={item,grant:g,cwd,versions:inspection.versions,fingerprint:source.fingerprint,roles:catalog.roles.map(v=>[v.agentId,v.manifestHash]).sort(),source:{version:p.version,approval:p.approval,contract:p.checks.contract.hash,checks:p.tasks.map(t=>[t.id,t.runId,p.checks.tasks[t.id].current.id])},allowedChanges},stamp=io.hash(JSON.stringify(context));
 return {projectId,workflowId,sourcePlanId:p.id,name:item.name,text:item.text,executionMode:item.executionMode,provider:g.provider,worktreePath:cwd,allowedChanges,stamp,...(input?{inputPolicy:input.policy,inputSourceFingerprint:source.fingerprint,inputFiles:input.files.map(({path,sha256,bytes})=>({path,sha256,bytes})),ruleStamp:io.hash(JSON.stringify({...context,fingerprint:source.ruleFingerprint}))}:{}),automaticExecution:false,currentVerification:'NOT_RUN',sourceCoverage:'PROJECT_AND_ALLOWED_IGNORED_FILES',suggestedLimits:{maxProviderRequests:Math.min(g.maxInitialRequests+g.maxRework,p.tasks.length+g.maxRework),maxRework:g.maxRework},memoryReference:reference};
}
async function confirm(r,payload,worktreePath){
 if(!payload.repeatWorkflowId&&!payload.repeatStamp)return null;
 if(!payload.repeatWorkflowId||typeof payload.repeatStamp!=='string'||!/^[a-f0-9]{64}$/.test(payload.repeatStamp)||payload.permission==='FULL_ACCESS')throw fail('반복 작업은 현재 프로젝트 허용 범위에서 다시 준비해 주세요.');
 const inputPaths=r.schedules?.repeatInputs(payload);
 const prepared=await prepare(r,{projectId:payload.projectId,workflowId:payload.repeatWorkflowId,worktreePath,...(inputPaths?{inputPaths}:{})});
 if(payload.text!==prepared.text||payload.executionMode!==prepared.executionMode||payload.preferred!==prepared.provider||payload.repeatStamp!==prepared.stamp||Object.hasOwn(payload,'allowedChanges')&&JSON.stringify(canonicalPaths(payload.allowedChanges))!==JSON.stringify(prepared.allowedChanges))throw fail('요청 내용·파일·작업 범위가 달라졌어요. 작업 방식을 다시 불러와 준비해 주세요.');
 return prepared;
}
async function assertInputSource(r,p){if(!p.workflow?.schedule?.inputFiles)return;const current=await sourceSnapshot(r,p.projectId,p.basePath,scope(p));if(current.fingerprint!==p.workflow.schedule.inputSourceFingerprint)throw require('./local-schedule-inputs.cjs').fail();}
module.exports={prepare,confirm,historical,assertInputSource};
