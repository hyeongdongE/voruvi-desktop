const test=require('node:test'),assert=require('node:assert/strict');
const frame=(id='item1',output='PRIVATE result',extra={})=>({method:'item/completed',params:{threadId:'thread',turnId:'turn',item:{id,type:'commandExecution',command:'Get-Content secret.txt',cwd:'C:\\Work Space',commandActions:[{type:'read',path:'secret.txt'}],aggregatedOutput:output,exitCode:0,status:'completed',...extra}}});
test('completed Codex tool exposes only hashed query/targets/output metadata, not contents',()=>{
 const {codexFrame}=require('../local-providers.cjs'),e=codexFrame(frame());assert.equal(e.kind,'diagnostic');assert.equal(e.stage,'TOOL');assert.equal(e.resultBytes,14);assert.equal(e.exitCode,0);assert.match(e.queryId,/^[a-f0-9]{64}$/);assert.equal(e.targetIds.length,1);assert.doesNotMatch(JSON.stringify(e),/secret\.txt|Get-Content|PRIVATE|Work Space/);
});
test('event replay is deduplicated while separate identical queries remain review candidates',()=>{
 const D=require('../local-diagnostics.cjs'),owner={},scope={sessionId:'s',attemptId:'a',purpose:'INITIAL'},a=D.codex(frame()),b=D.codex(frame('item2'));
 assert(D.record(owner,a,scope));assert.equal(D.record(owner,a,scope),false);assert(D.record(owner,b,scope));assert.equal(owner.diagnostics.events.length,2);assert.equal(owner.diagnostics.events[1].sameResult,true);assert.equal(owner.diagnostics.events[1].repeatCategory,'SAME_SESSION_REPEAT_CANDIDATE');assert.equal(owner.diagnostics.events[1].avoidableTokens,'UNKNOWN');
});
test('failed query retry, changed result, resumed session and independent Agent queries are distinct',()=>{
 const D=require('../local-diagnostics.cjs'),make=(id,out,exit=0)=>D.codex(frame(id,out,{exitCode:exit})),owner={},scope={sessionId:'s',attemptId:'a'};
 D.record(owner,make('1','error',1),scope);D.record(owner,make('2','OK'),scope);assert.equal(owner.diagnostics.events[1].repeatCategory,'RETRY_AFTER_FAILURE');
 D.record(owner,make('3','changed'),scope);assert.equal(owner.diagnostics.events[2].repeatCategory,'RESULT_CHANGED_RECHECK');
 const next={};D.record(next,make('4','changed'),{sessionId:'s',attemptId:'b',resumed:true},owner.diagnostics.events);assert.equal(next.diagnostics.events[0].repeatCategory,'SESSION_RECOVERY_REPEAT');
 const other={};D.record(other,make('5','changed'),{sessionId:'other',attemptId:'c',taskId:'otherTask'},owner.diagnostics.events);assert.equal(other.diagnostics.events[0].repeatCategory,'INDEPENDENT_SESSION_QUERY');
});
test('missing output remains UNKNOWN; started and completed for one item are not duplicate queries',()=>{
 const D=require('../local-diagnostics.cjs'),owner={},start=frame();start.method='item/started';delete start.params.item.aggregatedOutput;
 D.record(owner,D.codex(start),{sessionId:'s'});D.record(owner,D.codex(frame()),{sessionId:'s'});assert.equal(owner.diagnostics.events[0].resultBytes,'UNKNOWN');assert.equal(owner.diagnostics.events[1].repeatCategory,'FIRST_OBSERVATION');
});
test('diagnostic allowlist, limits and serialized restoration preserve privacy and deduplication',()=>{
 const D=require('../local-diagnostics.cjs'),owner={};let first;
 for(let i=0;i<D.LIMIT+2;i++){const e=D.codex(frame(String(i)));if(!i)first=e;D.record(owner,{...e,prompt:'PRIVATE',credential:'sk-PRIVATE'},{sessionId:'s',attemptId:'a'});}
 assert.equal(owner.diagnostics.events.length,D.LIMIT);assert.equal(owner.diagnostics.truncated,true);assert.equal(owner.diagnostics.omittedEventCount,'UNKNOWN');const restored=JSON.parse(JSON.stringify(owner));assert.equal(D.record(restored,first,{sessionId:'s'}),false);assert.doesNotMatch(JSON.stringify(restored),/PRIVATE|credential|prompt/);
});
test('knowledge preview and execution revalidation record sizes/identities without query or knowledge body',()=>{
 const D=require('../local-diagnostics.cjs'),req={projectId:'p',query:'PRIVATE query',context:{paths:['secret.txt']}},value={items:[{noteId:'n',revisionHash:'r'}],warm:'PRIVATE lesson',status:'ON'},owner={};
 D.record(owner,D.knowledge(req,value,'preview'),{sessionId:'UNKNOWN'});D.record(owner,D.knowledge(req,value,'initial'),{sessionId:'s'});assert.equal(owner.diagnostics.events[1].repeatCategory,'PREVIEW_TO_EXECUTION_REVALIDATION');assert.equal(owner.diagnostics.events[1].resultBytes,14);assert.doesNotMatch(JSON.stringify(owner),/PRIVATE|secret\.txt/);
});
test('Claude tool use/result are correlated without text/command/result duplication',()=>{
 const D=require('../local-diagnostics.cjs'),a=D.claude({type:'assistant',session_id:'s',message:{content:[{type:'tool_use',id:'t',name:'Read',input:{file_path:'C:\\private.txt'}}]}}),b=D.claude({type:'user',session_id:'s',message:{content:[{type:'tool_result',tool_use_id:'t',content:'PRIVATE'}]}});
 assert.equal(a[0].itemIdHash,b[0].itemIdHash);assert.equal(b[0].resultBytes,7);assert.doesNotMatch(JSON.stringify([a,b]),/private\.txt|PRIVATE/);
});
test('unknown ownership and conversation reset cannot backfill an old event with a new execution',()=>{
 const D=require('../local-diagnostics.cjs'),r={runId:'a',providerSessionId:'UNKNOWN',executionId:'UNKNOWN'},s={runId:'a',usageRuns:[r]};assert.equal(D.attach(s,D.codex(frame())),false);
 r.providerSessionId='old';D.attach(s,{...D.codex(frame()),providerSessionId:'old',executionId:undefined});r.providerSessionId='new';r.executionId='new-exec';D.bind(s);assert.equal(r.diagnostics.events[0].providerSessionId,'old');assert.equal(r.diagnostics.events[0].executionId,'UNKNOWN');
});
test('knowledge envelopes compare against preview and prior Attempt while explicit rework remains revalidation',()=>{
 const D=require('../local-diagnostics.cjs'),request={projectId:'p',query:'q',context:{}},value={items:[],warm:'',status:'OFF'},p={};D.record(p,D.knowledge(request,value,'preview'),{planId:'p'});
 const s={id:'s',runId:'r',usageRuns:[{runId:'r',attemptId:'r',sessionId:'s',providerSessionId:'UNKNOWN',executionId:'UNKNOWN'}]};
 D.begin(s,'HOT',D.context('HOT','','initial',D.knowledge(request,value,'initial')),p.diagnostics.events);assert.equal(s.usageRuns[0].diagnostics.events[0].repeatCategory,'PREVIEW_TO_EXECUTION_REVALIDATION');
});
test('reported cwd is compared to configured workspace using lexical hashes, never raw paths',()=>{
 const D=require('../local-diagnostics.cjs'),r={runId:'r',sessionId:'s',providerSessionId:'thread',executionId:'turn'},s={runId:'r',cwd:'c:\\WORK space',usageRuns:[r]};D.attach(s,D.codex(frame()));assert.equal(r.diagnostics.events[0].cwdMatchesWorkspace,true);
 D.attach(s,D.codex(frame('other','out',{cwd:'C:\\different'})));assert.equal(r.diagnostics.events[1].cwdMatchesWorkspace,false);assert.equal(r.diagnostics.events[0].purposeSource,'UNKNOWN');assert.doesNotMatch(JSON.stringify(r.diagnostics),/Work Space|different/);
});
test('Claude replayed user tool results are historical and excluded from the current Attempt',()=>{
 const D=require('../local-diagnostics.cjs'),m={type:'user',isReplay:true,session_id:'same-resumed-session',message:{content:[{type:'tool_result',tool_use_id:'old-tool',content:'PRIVATE old result'}]}};assert.deepEqual(D.claude(m),[]);
});
