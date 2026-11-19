const test=require('node:test'),assert=require('node:assert/strict'),{EventEmitter}=require('node:events');
const {dispatchExecution}=require('../execution-dispatch.cjs');
test('execution host validates public grants before any runtime call',async()=>{
 let calls=0;const runtime={init:async()=>{},composition:{start:async()=>{calls++;}}};
 await assert.rejects(()=>dispatchExecution(runtime,'local.workflow.start',{projectId:'p',text:'x',preferred:'codex',consent:true}));assert.equal(calls,0);
});
test('execution host refuses generic engine, shell and native renderer operations',async()=>{
 const runtime={init:async()=>{throw Error('must not be reached');}};
 for(const action of ['local.state.write','engine.invoke','local.link.open','local.project.pick','native.shell','__proto__','constructor'])await assert.rejects(()=>dispatchExecution(runtime,action,{}));
});
test('native project selection accepts only an absolute path without extra authority',async()=>{
 const runtime={init:async()=>{},addProject:async path=>({path})};
 await assert.rejects(()=>dispatchExecution(runtime,'native.project.add',{path:'../outside'}));
 await assert.rejects(()=>dispatchExecution(runtime,'native.project.add',{path:process.cwd(),full:true}));
 assert.deepEqual(await dispatchExecution(runtime,'native.project.add',{path:process.cwd()}),{path:process.cwd()});
});
