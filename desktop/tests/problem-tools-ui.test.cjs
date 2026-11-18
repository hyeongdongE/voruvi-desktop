const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function setup(call){const root={SupervisorModel:{escape:v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')},crypto:{randomUUID:()=> 'operation-1'},document:{getElementById:()=>null,querySelector:()=>null},requestAnimationFrame:fn=>fn()};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/local-tool-factory.js'),'utf8'),root);const s={route:'my-tools'};return {root,s,wire:root.SupervisorToolFactory.wire(s,{call,render:()=>{}})};}
const problem={supported:true,label:'월별 주문 CSV 정리',problem:'CSV 합치고 주문번호 중복 제거',original_request:'CSV 합치고 주문번호 중복 제거',draftId:'a'.repeat(32),processing_requirements:{keys:['주문번호'],merge:true,deduplicate:true},clarification_required:false,ambiguity_items:[]};
test('request supplies title and identity key automatically and preview binds the analyzed draft',async()=>{
 let preview;const {s,wire}=setup(async(action,p)=>{if(action==='factory.analyze')return problem;if(action==='factory.pick')return {files:[{id:'b'.repeat(32),headers:['주문번호','금액'],name:'a.csv',rows:2}]};if(action==='factory.preview'){preview=p;return {token:'c'.repeat(32)};}return {};});
 s.factory.text=problem.original_request;await wire.handlers['factory-analyze']();await wire.handlers['factory-pick']();
 assert.equal(s.factory.name,problem.label);assert.deepEqual([...s.factory.keys],['주문번호']);
 await wire.handlers['factory-preview']();assert.equal(preview.draftId,problem.draftId);assert.deepEqual([...preview.keys],['주문번호']);assert.equal(preview.name,problem.label);
});
test('clarification keeps request and sends only the missing answer',async()=>{
 const calls=[];const {s,wire,root}=setup(async(action,p)=>{calls.push({action,p});return calls.length===1?{...problem,supported:false,clarification_required:true,ambiguity_items:[{id:'inputFormat',question:'CSV 파일인가요?',options:['CSV']}]}:problem;});
 s.factory.text='파일을 합치고 주문번호가 같으면 중복 제거해줘';const original=s.factory.text;
 await wire.handlers['factory-analyze']();assert.match(root.SupervisorToolFactory.page(s),/CSV 파일인가요/);
 await wire.handlers['factory-clarify']({dataset:{field:'inputFormat',choice:'CSV'}});
 const analyses=calls.filter(c=>c.action==='factory.analyze');assert.equal(analyses.length,2);assert.equal(analyses[1].p.text,original);assert.equal(analyses[1].p.context.inputFormat,'CSV');assert.equal(s.factory.problem.clarification_required,false);
});
test('default UI distinguishes disabled real AI and receipt policy from local deterministic work',()=>{
 const {root,s}=setup(async()=>({}));s.factory.problem=problem;s.factory.problemProvider={available:false,reason:'승인된 AI 평가 예산이 없습니다.'};s.factory.retention={days:90,maxReceipts:2000};
 const html=root.SupervisorToolFactory.page(s);assert.match(html,/주문번호/);assert.match(html,/<summary>실제 AI 분석 · 꺼짐<\/summary>/);assert.match(html,/90일/);assert.match(html,/2000/);
});

test('synthetic UI evidence is explicitly labeled without claiming a real AI call or cost',()=>{
 const {root,s}=setup(async()=>({}));s.factory.problemProvider={available:true,evaluationSource:'MOCK'};s.factory.problem={...problem,confidence:{source:'PROVIDER_PROPOSAL'},providerEvidence:{providerEstimatedUSD:0.001}};
 const html=root.SupervisorToolFactory.page(s);assert.match(html,/<summary>합성 응답 시험 · 실제 AI 호출 없음<\/summary>/);assert.match(html,/합성 사용량 예시/);assert.doesNotMatch(html,/AI 구성 추정/);
});

test('selected tools retain an explicit synthetic ledger label after restart',()=>{
 const {root,s}=setup(async()=>({}));s.factory.toolId='one';s.factory.runs=[];s.factory.tools=[{id:'one',uses:1,version:1,revisions:[],definition:{name:'CSV 정리',rules:{columns:[],keys:[]}}}];
 s.factory.problemProvider={available:false,evaluationSource:'MOCK',ledger:{requests:[{createdAt:1,state:'SETTLED',heldMicroUsd:10000}]}};
 const html=root.SupervisorToolFactory.page(s);assert.match(html,/<summary>합성 AI 응답 사용 기록 · 실제 호출 없음<\/summary>/);assert.match(html,/합성 사용량 예시/);assert.doesNotMatch(html,/<summary>AI 분석 사용 기록<\/summary>/);
});
test('Provider-produced plans show estimated build cost rather than claiming zero AI calls',()=>{
 const {root,s}=setup(async()=>({}));s.factory.problem={...problem,confidence:{source:'PROVIDER_PROPOSAL'},providerEvidence:{providerEstimatedUSD:0.001,modelRequests:1}};
 const html=root.SupervisorToolFactory.page(s);assert.doesNotMatch(html,/AI 비용 없음/);assert.match(html,/0\.001/);assert.match(html,/실제 청구/);
});
test('an equivalent existing tool is presented as reuse before approval',()=>{
 const {root,s}=setup(async()=>({}));s.factory.problem=problem;s.factory.preview={state:'AWAITING_APPROVAL',columns:['주문번호'],sample:[['A1']],summary:{inputRows:1,outputRows:1,duplicates:0},checks:[{label:'checked',passed:true}],reusedExistingTool:{id:'a'.repeat(32),name:'월별 주문 CSV 정리',version:1}};
 const html=root.SupervisorToolFactory.page(s);assert.match(html,/기존 도구/);assert.match(html,/확인하고 기존 도구로 결과 보관/);
});

test('AI clarification keeps its bound draft and does not request another model call',async()=>{
 const calls=[];const {s,wire}=setup(async(a,p)=>{calls.push({a,p});return problem;});
 s.factory.problem={...problem,confidence:{source:'PROVIDER_PROPOSAL'}};s.factory.text=problem.original_request;
 await wire.handlers['factory-clarify']({dataset:{field:'inputFormat',choice:'CSV'}});
 assert.equal(calls[0].a,'factory.clarify');assert.equal(calls[0].p.draftId,problem.draftId);assert.equal(calls[0].p.context.inputFormat,'CSV');
 assert.ok(!calls.some(c=>c.a==='factory.propose'));
});

test('conversation request moves into tool creation without sending a Provider request',async()=>{
 const calls=[];const {s,wire}=setup(async(a,p)=>{calls.push(a);return a==='factory.status'?{tools:[],runs:[]}:problem;});
 s.localSessionId='session1';s.localInputs={session1:'CSV 합치고 중복 제거해줘'};
 await wire.handlers['factory-from-chat']();assert.equal(s.route,'my-tools');assert.equal(s.factory.text,s.localInputs.session1);assert.ok(!calls.includes('factory.propose'));assert.ok(!calls.includes('local.session.send'));
});
