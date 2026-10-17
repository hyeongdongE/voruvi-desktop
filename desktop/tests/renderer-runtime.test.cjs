const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
function runtime(invoke){const c={globalThis:{},setTimeout,clearTimeout};for(const n of ['model','experience','runtime'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,`../renderer/${n}.js`),'utf8'),c);return new c.globalThis.SupervisorRuntime({invoke,changed:()=>{},uuid:()=> 'fixed-id'});}
test('mock transport: failed Company write preserves draft and never replays mutation during resync',async()=>{
  const calls=[];const app=runtime(async(a,p)=>{calls.push([a,p]);if(a==='company.draft')return {ok:false,error:{status:401,code:'UNAUTHENTICATED'}};if(a==='auth.resync')return {ok:true,data:{authenticated:true,session:{scopes:['harness.task.create']}}};if(a==='company.project')return {ok:true,data:{expected_revision:'new',target_commit:'new-commit'}};if(a==='company.projects')return {ok:true,data:{projects:[]}};return {ok:true,data:{}};});
  app.state.status={capabilities:{company:true,test_fixture:true}};app.state.session={authenticated:true,session:{scopes:['harness.task.create']}};app.state.context={expected_revision:'old',target_commit:'commit'};app.state.projectId=1;app.state.draft.instruction='  retain\nexact ';app.state.draft.criteria='one\n\n two';
  await assert.rejects(()=>app.companyMutation('draft'));assert.equal(app.state.draft.instruction,'  retain\nexact ');assert.equal(app.state.error.kind,'AUTH_REQUIRED');
  await app.resync();assert.equal(app.state.mutationReviewRequired,true);assert.equal(app.state.dialog,'auth-review');assert.equal(calls.filter(([a])=>a==='company.draft').length,1);
  const sent=calls.find(([a])=>a==='company.draft')[1];assert.equal(sent.body.expected_revision,'old');assert.equal(sent.body.target_commit,'commit');assert.equal(sent.body.idempotency_key,'desktop_fixed-id');assert.deepEqual(Array.from(sent.body.criteria),['one','two']);
});
test('mock transport: selecting files does not import until consent is explicit',async()=>{
 const calls=[];const app=runtime(async(a,p)=>{calls.push([a,p]);return {ok:true,data:a==='files.pick'?{files:[{selection_id:'ticket',name:'test.txt',size_bytes:4}]}:a==='knowledge.import'?{sources:[{source_id:'s'}]}:{sources:[],candidates:[],notes:[]}};});
 await app.pickFiles();assert.equal(app.state.dialog,'import');assert.equal(calls.length,1);await assert.rejects(()=>app.importFiles(),/동의/);assert.equal(calls.length,1);app.state.importConsent=true;await app.importFiles();const payload=calls.find(([a])=>a==='knowledge.import')[1];assert.equal(payload.consent,true);assert.deepEqual(Array.from(payload.selection_ids),['ticket']);
});
test('mock transport: preview parses criteria while saved draft preserves exact criteria text',async()=>{
 const sent=[];const app=runtime(async(a,p)=>{sent.push([a,p]);return {ok:true,data:a==='draft.save'?{...p,saved_at:'now'}:{criteria:p.criteria,contract_preview:{},execution_status:'BLOCKED',cost:'UNKNOWN',duration:'UNKNOWN'}};});
 app.state.draft.criteria=' first\n\n second ';app.state.draft.instruction='do work';await app.saveDraft();await app.preview();assert.equal(sent[0][1].criteria,' first\n\n second ');assert.equal(app.state.savedAt,'now');assert.deepEqual(Array.from(sent[1][1].criteria),['first','second']);
});
test('mock transport: STALE read drops prior source content and exposes error instead of outdated receipt',async()=>{
 const app=runtime(async()=>({ok:false,error:{status:409,code:'STALE',message:'Source changed'}}));app.state.drawer={kind:'source',content:'old'};await app.readSource('s');assert.equal(app.state.drawer,null);assert.equal(app.state.error.code,'STALE');
});
test('mock transport: partial import shows committed sources and retains only failed tickets for explicit retry',async()=>{
 const calls=[];let attempt=0;
 const app=runtime(async(action,payload)=>{calls.push([action,payload]);if(action==='knowledge.import'){attempt++;return {ok:true,data:attempt===1?{sources:[{source_id:'saved'}],errors:[{selection_id:'bad',name:'bad.txt',code:'STALE',message:'선택 후 자료가 바뀌었습니다.'}],partial:true}:{sources:[{source_id:'retried'}],errors:[],partial:false}};}return {ok:true,data:{sources:[{source_id:'saved'}],candidates:[],notes:[]}};});
 app.state.selectedFiles=[{selection_id:'good',name:'good.txt'},{selection_id:'bad',name:'bad.txt'}];app.state.importConsent=true;
 await app.importFiles();
 assert.equal(app.state.knowledge.sources[0].source_id,'saved');assert.equal(app.state.dialog,'import');assert.equal(app.state.importConsent,true);
 assert.deepEqual(Array.from(app.state.selectedFiles,x=>x.selection_id),['bad']);assert.equal(app.state.importResult.errors[0].code,'STALE');assert.equal(app.state.importResult.savedCount,1);assert.match(app.state.notice,/1건 저장 실패/);
 assert.equal(calls.filter(([a])=>a==='knowledge.import').length,1);
 await app.importFiles();assert.deepEqual(Array.from(calls.filter(([a])=>a==='knowledge.import')[1][1].selection_ids),['bad']);assert.equal(app.state.dialog,null);assert.equal(app.state.selectedFiles.length,0);
});
test('mock transport: rejected import retains all tickets and consent without claiming committed success',async()=>{
 const app=runtime(async()=>({ok:false,error:{status:400,code:'INVALID_SELECTION',message:'파일을 다시 선택하세요.'}}));
 app.state.selectedFiles=[{selection_id:'one',name:'one.txt'},{selection_id:'two',name:'two.txt'}];app.state.importConsent=true;
 await assert.rejects(()=>app.importFiles());assert.equal(app.state.selectedFiles.length,2);assert.equal(app.state.importConsent,true);assert.equal(app.state.notice,'');
});
test('mock transport: refresh during post-request detail read retains Task and shows newer server Test PASS',async()=>{
 let releaseOld,started;const readStarted=new Promise(resolve=>{started=resolve;});const oldRead=new Promise(resolve=>{releaseOld=resolve;});let taskReads=0;const calls=[];
 const detail=status=>({task:{task_id:7},verification:{contract:{contract_hash:'hash'},execution_available:true,execution_state:status==='PASS'?'REVIEWING':'NOT_REQUESTED',assurance:{test:{status}}}});
 const app=runtime(async(action,payload)=>{calls.push(action);if(action==='company.request')return {ok:true,data:{status:'READY'}};if(action==='company.projects')return {ok:true,data:{projects:[]}};if(action==='company.project')return {ok:true,data:{expected_revision:'new',target_commit:'commit'}};if(action==='company.task'){taskReads++;if(taskReads===1){started();return oldRead;}return {ok:true,data:detail('PASS')};}throw Error(action);});
 app.state.status={capabilities:{company:true,test_fixture:true}};app.state.session={authenticated:true,session:{scopes:['harness.task.start']}};app.state.projectId=1;app.state.detail=detail('NOT_RUN');
 const request=app.companyMutation('request');await readStarted;await app.refreshCompany();releaseOld({ok:true,data:detail('NOT_RUN')});await request;
 assert.equal(app.state.detail?.task?.task_id,7);assert.equal(app.state.detail.verification.assurance.test.status,'PASS');assert.equal(app.state.busy,false);assert.equal(calls.filter(a=>a==='company.request').length,1);
});
test('mock transport: leaving selected Task while refresh is pending prevents reopening it',async()=>{
 let releaseProjects,started;const projectsStarted=new Promise(resolve=>{started=resolve;});const projects=new Promise(resolve=>{releaseProjects=resolve;});let taskReads=0;
 const app=runtime(async action=>{if(action==='company.projects'){started();return projects;}if(action==='company.project')return {ok:true,data:{}};if(action==='company.task'){taskReads++;return {ok:true,data:{task:{task_id:7}}};}throw Error(action);});
 app.state.status={capabilities:{company:true}};app.state.projectId=1;app.state.detail={task:{task_id:7}};
 const refresh=app.refreshCompany();await projectsStarted;app.closeTask();releaseProjects({ok:true,data:{projects:[]}});await refresh;
 assert.equal(app.state.detail,null);assert.equal(taskReads,0);
});
