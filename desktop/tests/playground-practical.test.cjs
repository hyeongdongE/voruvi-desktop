const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function ui(){const root={SupervisorModel:{escape:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}};for(const file of ['file-tools-contract.js','local-playground.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root,crypto:require('node:crypto').webcrypto});return root.SupervisorPlayground;}
const job={id:'old-job',status:'SUCCEEDED',text:'2-3페이지 추출해줘',tool:'extract',label:'PDF 페이지 추출',extension:'pdf',pageCount:2,size:100,inputs:[{name:'old.pdf',kind:'pdf',size:1}],checks:[{label:'PDF 재열기',passed:true}]};
test('a beginner can discover actual tools and see a plan before any worker starts',()=>{
 const U=ui(),empty=U.page({fileWork:{enabled:true,files:[],jobs:[]}});assert.match(empty,/playground-example/);assert.match(empty,/PDF 합치기/);assert.match(empty,/PNG를 PDF로/);
 const planned=U.page({fileWork:{enabled:true,text:'PDF를 합쳐줘',files:[{id:'a',kind:'pdf',name:'a.pdf'},{id:'b',kind:'pdf',name:'b.pdf'}],jobs:[]}});assert.match(planned,/처리 예정/);assert.match(planned,/PDF 2개/);assert.match(planned,/실행 후/);assert.doesNotMatch(planned,/검증 완료|Ari|Noa/);
});
test('a starter changes only an editable draft, never selection authority or execution',()=>{
 const s={fileWork:{enabled:true,files:[],jobs:[],text:'',requestId:'old'}};let calls=0;const W=ui().wire(s,{call:()=>{calls++;},render:()=>{}});assert.equal(typeof W.handlers['playground-example'],'function');
 W.handlers['playground-example']({dataset:{value:'extract'}});assert.equal(s.fileWork.text,'1페이지 추출해줘');assert.equal(s.fileWork.requestId,null);assert.equal(calls,0);assert.equal(s.fileWork.files.length,0);
 W.input({dataset:{playgroundInput:'text'},value:'2-3페이지 추출해줘'});assert.equal(s.fileWork.text,'2-3페이지 추출해줘');
});
test('repeat prepares request text only and requires fresh files, preserving all prior history',()=>{
 const s={fileWork:{enabled:true,files:[{id:'stale-ticket',kind:'pdf',name:'stale.pdf'}],jobs:[structuredClone(job)],text:'old draft',requestId:'old-id',saved:'old-job'}};const before=JSON.stringify(s.fileWork.jobs);let calls=0;const W=ui().wire(s,{call:()=>{calls++;},render:()=>{}});assert.equal(typeof W.handlers['playground-reuse'],'function');
 W.handlers['playground-reuse']({dataset:{value:job.id}});assert.equal(s.fileWork.text,job.text);assert.equal(s.fileWork.files.length,0);assert.equal(s.fileWork.requestId,null);assert.equal(s.fileWork.saved,null);assert.match(s.fileWork.hint,/새 파일/);assert.equal(JSON.stringify(s.fileWork.jobs),before);assert.equal(calls,0);
 const draft=s.fileWork.text;W.handlers['playground-reuse']({dataset:{value:'forged'}});assert.equal(s.fileWork.text,draft);assert.equal(calls,0);
});
test('preflight rejects incompatible or compound work without dispatching or discarding draft',async()=>{
 const s={fileWork:{enabled:true,files:[{id:'f',kind:'pdf',name:'a.pdf'}],jobs:[],text:'PDF를 합쳐줘'}};let calls=0;const W=ui().wire(s,{call:()=>{calls++;},render:()=>{}});
 await W.handlers['playground-send']();assert.equal(calls,0);assert.equal(s.fileWork.files.length,1);assert.equal(s.fileWork.text,'PDF를 합쳐줘');assert.ok(s.fileWork.error);
 s.fileWork.text='합치고 압축해줘';await W.handlers['playground-send']();assert.equal(calls,0);assert.match(s.fileWork.error,/한 가지/);
});
test('valid sending still uses existing run API exactly once and displays only actual checks',async()=>{
 const s={fileWork:{enabled:true,files:[{id:'f',kind:'pdf',name:'new.pdf'}],jobs:[structuredClone(job)],text:'2-3페이지 추출해줘'}};let sent=[];const W=ui().wire(s,{call:async(a,p)=>{sent.push({a,p});return {...job,id:'new-job'};},render:()=>{}});
 await W.handlers['playground-send']();assert.equal(sent.length,1);assert.equal(sent[0].a,'playground.run');assert.deepEqual(Array.from(sent[0].p.selectionIds),['f']);assert.equal(s.fileWork.jobs.length,2);assert.equal(s.fileWork.files.length,0);
 const html=ui().page(s);assert.match(html,/다른 파일로 다시 하기/);assert.match(html,/PDF 재열기/);assert.doesNotMatch(html,/<details[^>]*\bopen/);
});
test('untrusted request/file content stays escaped and failed work cannot offer success reuse',()=>{
 const html=ui().page({fileWork:{enabled:true,files:[],jobs:[{...job,status:'FAILED',error:'<img src=x onerror=alert(1)>',text:'<script>bad</script>'}]}});assert.doesNotMatch(html,/<script>|<img|data-action="playground-reuse"/);assert.match(html,/&lt;img/);
});
test('late status cannot unlock a pending run or erase a newer draft when the run finishes',async()=>{
 const s={fileWork:{enabled:true,busy:false,files:[{id:'f',kind:'pdf',name:'a.pdf'}],jobs:[],text:'1페이지 추출해줘'}};let statusDone,runDone;
 const W=ui().wire(s,{call:a=>new Promise(resolve=>{if(a==='playground.status')statusDone=resolve;else if(a==='playground.run')runDone=resolve;else assert.fail(a);}),render:()=>{}});
 const oldStatus=W.handlers['playground-open'](),running=W.handlers['playground-send']();assert.equal(s.fileWork.busy,true);
 statusDone({enabled:true,busy:false,jobs:[]});await oldStatus;assert.equal(s.fileWork.busy,true,'stale status must not reenable editing during a run');
 W.input({dataset:{playgroundInput:'text'},value:'새 요청을 작성했어요'});s.fileWork.files=[{id:'new-ticket',kind:'text',name:'new.txt'}];
 runDone({...job,id:'new-result'});await running;assert.equal(s.fileWork.text,'새 요청을 작성했어요');assert.equal(s.fileWork.files[0].id,'new-ticket');assert.equal(s.fileWork.jobs[0].id,'new-result');assert.equal(s.fileWork.busy,false);
});
test('a slow picker does not replace a draft changed after the dialog opened',async()=>{
 const s={fileWork:{enabled:true,busy:false,files:[],jobs:[],text:''}};let done;const W=ui().wire(s,{call:()=>new Promise(r=>done=r),render:()=>{}});
 const picking=W.handlers['playground-pick']();W.input({dataset:{playgroundInput:'text'},value:'텍스트 공백 정리해줘'});done({files:[{id:'old',kind:'pdf',name:'old.pdf'}]});await picking;assert.equal(s.fileWork.files.length,0);assert.equal(s.fileWork.text,'텍스트 공백 정리해줘');
});
