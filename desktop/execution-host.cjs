const path=require('node:path');
const {ExecutionServer,acquireOwnership}=require('./execution-service.cjs');
const {dispatchExecution,readActions}=require('./execution-dispatch.cjs');
const {EngineClient}=require('./engine-client.cjs');
const {LocalRuntime}=require('./local-runtime.cjs');
const {IdleHandover}=require('./execution-upgrade.cjs');
async function runHost({stateDir,python,backend,build},{runtimeOptions={},createEngine=options=>new EngineClient(options)}={}){
 if(![stateDir,python,backend].every(p=>typeof p==='string'&&path.isAbsolute(p))||typeof build!=='string'||build.length>200)throw Error('Invalid host configuration');
 const owner=await acquireOwnership(stateDir);let engine,server,runtime,stopping=false,terminalFailure=false,readyResolve,stopFlight,upgrade,admitted=0;
 const ready=new Promise(resolve=>readyResolve=resolve);
 async function stopCore(){
  if(!stopFlight)stopFlight=(async()=>{await runtime?.shutdown();await engine.stop();})().catch(e=>{stopFlight=null;throw e;});
  return stopFlight;
 }
 async function closeStopped(){await stopCore();await server.close();await owner.close();}
 async function quarantine(){
  terminalFailure=true;stopping=false;
  if(runtime){runtime.closed=true;clearTimeout(runtime.membershipTimer);runtime.composition.verifier.abort();await Promise.allSettled([runtime.schedules.halt(),runtime.followups.halt(),runtime.composition.halt()]);}
  // Keep a visible authenticated endpoint and the lifetime lease until stop is confirmed.
  readyResolve();
 }
 const handle=()=>({server,runtime,engine,stop:async()=>{stopping=true;try{await closeStopped();}catch(e){await quarantine();throw e;}}});
 try{
  engine=createEngine({stateDir,python,backend});
  server=new ExecutionServer({directory:path.join(path.dirname(stateDir),path.basename(stateDir)+'.execution'),build,isRead:a=>readActions.has(a)||a==='service.upgrade.inspect'||a==='service.status',admit:action=>{if(['service.upgrade.inspect','service.upgrade.stopIdle','service.status'].includes(action))return ()=>{};if(upgrade&&!upgrade.admitting&&action!=='service.status'&&!(terminalFailure&&action==='service.stop'))throw Object.assign(Error('업데이트 전환을 준비하고 있어요. 작업 상태를 다시 확인해 주세요.'),{code:'EXECUTION_UPGRADE_DEFERRED'});admitted++;return ()=>admitted--;},dispatch:async(action,payload)=>{
   await ready;
   if(action==='service.upgrade.inspect'){if(Object.keys(payload).length)throw Error('Invalid inspect');return terminalFailure?{state:'FAILED_NEEDS_ATTENTION',reasons:['STOP_UNCONFIRMED'],instance:server.endpoint.instance,revision:runtime?.revision||null}:upgrade?.inspect()||{state:'DEFERRED',reasons:['NOT_READY'],instance:server.endpoint.instance,revision:null};}
   if(action==='service.upgrade.stopIdle'){if(!upgrade||terminalFailure)throw Object.assign(Error('기존 실행 상태를 먼저 확인해 주세요.'),{code:'EXECUTION_UPGRADE_UNCONFIRMED'});return upgrade.stopIdle(payload);}
   if(action==='service.status'){if(Object.keys(payload).length)throw Error('Invalid status');return {instance:server.endpoint.instance,pid:process.pid,enginePid:engine.child?.pid,state:terminalFailure?'FAILED_NEEDS_ATTENTION':engine.state};}
   if(stopping)throw Object.assign(Error('실행 연결을 종료하는 중입니다.'),{code:'EXECUTION_STOPPING'});
   if(terminalFailure&&action!=='service.stop')throw Object.assign(Error('실행 연결 오류로 작업을 중단했습니다. 종료 상태를 확인해 주세요.'),{code:'EXECUTION_HOST_FAILED'});
   if(action==='service.stop'){
    if(Object.keys(payload).length)throw Error('Invalid stop');if(runtime?.workspaceEdits.size)throw Object.assign(Error('파일 저장이 진행 중이에요. 결과를 확인한 뒤 앱을 종료해 주세요.'),{code:'EXECUTION_EDITOR_BUSY'});stopping=true;
    try{await stopCore();}catch(e){await quarantine();throw e;}
    setTimeout(()=>server.close().then(()=>owner.close()).then(()=>process.exitCode=0).catch(()=>{}),50);return {stopped:true};
   }
   return dispatchExecution(runtime,action,payload);
  }});
  await server.listen();
 }catch(e){await server?.close().catch(()=>{});await owner.close();throw e;}
 try{
  await engine.start();
  const store=async(action,payload={})=>{const result=await engine.invoke(action,payload);if(!result.ok)throw Object.assign(Error(result.error.message),result.error);return result.data;};
  runtime=new LocalRuntime({...runtimeOptions,stateDir,store});runtime.on('changed',snapshot=>server.broadcast(snapshot));
  engine.on('state',s=>{if(s.state==='FAILED'&&!stopping){stopping=true;closeStopped().then(()=>process.exitCode=1).catch(()=>quarantine());}});
  await runtime.init();upgrade=new IdleHandover({runtime:()=>runtime,instance:()=>server.endpoint.instance,operations:()=>admitted,clients:()=>[...server.connections].filter(s=>s.voruviPurpose==='CONTROL'&&!s.destroyed).length,stop:async()=>{stopping=true;runtime.closed=true;try{clearTimeout(runtime.membershipTimer);await runtime.schedules.halt();await runtime.followups.halt();await runtime.idle();await engine.stop();setTimeout(()=>server.close().then(()=>owner.close()).then(()=>process.exitCode=0).catch(()=>{}),50);}catch(e){await quarantine();throw e;}}});readyResolve();
 }catch(e){
  stopping=true;
  try{await closeStopped();}catch{await quarantine();return handle();}
  readyResolve();throw e;
 }
 return handle();
}
if(require.main===module){
 let config;try{config=JSON.parse(process.argv[2]);if(Object.keys(config).sort().join()!=='backend,build,python,stateDir')throw Error();}catch{process.exit(2);}
 runHost(config).catch(()=>{process.exitCode=1;});
}
module.exports={runHost};
