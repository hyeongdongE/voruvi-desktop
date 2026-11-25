const path=require('node:path');
const {randomBytes}=require('node:crypto');
const {ExecutionClient,descriptor,acquireOwnership}=require('./execution-service.cjs');
const alive=pid=>{try{process.kill(pid,0);return true;}catch(e){if(e.code==='ESRCH')return false;throw e;}};
const fail=code=>Object.assign(Error(code==='EXECUTION_UPGRADE_DEFERRED'?'진행 중인 작업은 이전 버전에서 계속돼요. 작업이 끝난 뒤 다시 확인해 주세요.':'이전 실행 연결의 종료를 확인하지 못했습니다. 기존 버전에서 상태를 확인해 주세요.'),{code,status:409});
async function retireIdleHost({stateDir,timeoutMs=20000},{createClient=options=>new ExecutionClient(options)}={}){
 const directory=path.join(path.dirname(stateDir),path.basename(stateDir)+'.execution'),old=await descriptor(directory),client=createClient({directory,build:old.build,purpose:'MAINTENANCE'});
 try{
  await client.connect();const review=await client.invoke('service.upgrade.inspect',{});
  if(review.instance!==old.instance||!Number.isSafeInteger(review.revision))throw fail('EXECUTION_UPGRADE_DEFERRED');
  if(review.state!=='IDLE'){
   const message=review.reasons?.includes('FOLLOWUP')?'이전 버전에서 진행 중인 작업을 확인하고 완전히 종료한 뒤 다시 시도해 주세요. 이전 버전을 열 수 없다면 Windows를 다시 시작한 뒤 Voruvi를 열어 주세요.':review.reasons?.includes('CLIENT_ATTACHED')?'이전 버전 창이 열려 있어요. 작성 중인 내용을 확인하고 이전 창을 닫은 뒤 다시 열어 주세요.':null;
   if(message)throw Object.assign(fail('EXECUTION_UPGRADE_DEFERRED'),{message});
   throw fail('EXECUTION_UPGRADE_DEFERRED');
  }
  const requestId=randomBytes(16).toString('hex');
  try{const response=await client.invoke('service.upgrade.stopIdle',{expectedInstance:review.instance,expectedRevision:review.revision},{requestId});if(response?.stopped!==true||response.instance!==old.instance)throw fail('EXECUTION_UPGRADE_UNCONFIRMED');}
  catch(e){if(!['EXECUTION_OUTCOME_UNKNOWN','EXECUTION_CONNECTION_CLOSED','EXECUTION_UPGRADE_UNCONFIRMED'].includes(e.code))throw e;/* Observe retirement; never replay this mutation. */}
 }finally{client.disconnect();}
 const deadline=Date.now()+timeoutMs;
 do{
  let current;try{current=await descriptor(directory);}catch(e){if(e.code!=='ENOENT')throw e;}
  if(current?.instance!==old.instance&&!alive(old.pid)){
   if(current)return {retired:true,instance:old.instance};
   let lease;try{lease=await acquireOwnership(stateDir);}catch(e){if(e.code!=='EADDRINUSE')throw e;}
   if(lease){await lease.close();return {retired:true,instance:old.instance};}
  }
  await new Promise(r=>setTimeout(r,100));
 }while(Date.now()<deadline);
 throw fail('EXECUTION_UPGRADE_UNCONFIRMED');
}
module.exports={retireIdleHost};
