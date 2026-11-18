const {spawn}=require('node:child_process');
const {EventEmitter}=require('node:events');

const FILE_DIAGNOSTIC_PREFIX='AI_SUPERVISOR_FILE_DIAGNOSTIC_V1 ';
function fileDiagnostic(value){
 try{
  const object=(v,keys)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).sort().join()===keys.split(',').sort().join();
  const one=(v,values)=>values.includes(v),integer=v=>Number.isSafeInteger(v)&&v>=0;
  if(!object(value,'schema,stage,operation,target_role,operation_id,pid,failure_observed_utc_ms,collected_utc_ms,monotonic_ms,collected_monotonic_ms,metadata_timing,metadata_proves_failure_instant,handle_occupancy,writer_closed,error,source,target,process,acl')||value.schema!==1||value.stage!=='ATOMIC_REPLACE'||value.operation!=='REPLACE'||!one(value.target_role,['WIKI_INDEX','VAULT_OTHER'])||typeof value.operation_id!=='string'||!(/^[a-f0-9]{32}$/).test(value.operation_id)||!integer(value.pid)||!value.pid||!['failure_observed_utc_ms','collected_utc_ms','monotonic_ms','collected_monotonic_ms'].every(k=>integer(value[k]))||value.collected_monotonic_ms<value.monotonic_ms||value.metadata_timing!=='POST_FAILURE'||value.metadata_proves_failure_instant!==false||value.handle_occupancy!=='UNKNOWN'||value.writer_closed!==true)return null;
  if(!object(value.error,'type,errno,winerror')||!one(value.error.type,['PermissionError','FileNotFoundError','OSError'])||!['errno','winerror'].every(k=>value.error[k]===null||integer(value.error[k])&&value.error[k]<=0x7fffffff))return null;
  for(const key of ['source','target'])if(!object(value[key],'exists,readonly,directory,reparse')||!Object.values(value[key]).every(v=>one(v,[true,false,'UNKNOWN'])))return null;
  if(!object(value.process,'token_role,integrity,elevated,appcontainer')||!one(value.process.token_role,['PRIMARY','IMPERSONATION','UNKNOWN'])||!one(value.process.integrity,['UNTRUSTED','LOW','MEDIUM','HIGH','SYSTEM','PROTECTED','UNKNOWN'])||!['elevated','appcontainer'].every(k=>one(value.process[k],[true,false,'UNKNOWN'])))return null;
  if(!object(value.acl,'scope,source_delete,target_delete,parent_delete_child')||value.acl.scope!=='DACL_POST_FAILURE_ONLY'||!['source_delete','target_delete','parent_delete_child'].every(k=>one(value.acl[k],['ALLOWED','DENIED','UNKNOWN'])))return null;
  return JSON.parse(JSON.stringify(value));
 }catch{return null;}
}
class EngineFailure extends Error{constructor(code,message){super(message);this.code=code;this.status=503;}}
class EngineClient extends EventEmitter{
 constructor({python,backend,stateDir,readyTimeoutMs=20000,backendModule='desktop_engine'}){super();if(!['desktop_engine','personal_tools'].includes(backendModule))throw new Error('Unsupported backend module');this.options={python,backend,stateDir,readyTimeoutMs,backendModule};this.pending=new Map();this.next=1;this.buffer='';this.closed=false;this.state='STOPPED';this.failure=null;this.stderrBuffer='';this.stderrOverflow=false;this.diagnosticCount=0;this.stderrCharacters=0;}
 transition(state,code=null){this.state=state;this.failure=code;this.emit('state',{state,code,pid:this.child?.pid||null});}
 start(){
  if(this.startPromise)return this.startPromise;
  if(this.closed)return Promise.reject(new EngineFailure('ENGINE_CLOSED','로컬 엔진을 다시 준비해 주세요.'));
  this.transition('STARTING');
  this.startPromise=new Promise((resolve,reject)=>{
   const {python,backend,stateDir,readyTimeoutMs}=this.options;
   const env={SystemRoot:process.env.SystemRoot||'',WINDIR:process.env.WINDIR||'',TEMP:process.env.TEMP||'',TMP:process.env.TMP||'',LOCALAPPDATA:process.env.LOCALAPPDATA||'',PYTHONIOENCODING:'utf-8'};
   const fail=code=>{
    if(this.closed)return;
    clearTimeout(this.readyTimer);this.transition('FAILED',code);
    const error=new EngineFailure(code,'Voruvi를 준비하지 못했어요.');
    reject(error);for(const item of this.pending.values()){clearTimeout(item.timer);item.reject(error);}this.pending.clear();this.close();
   };
   try{this.child=spawn(python,['-I','-B','-m',this.options.backendModule,'--state-dir',stateDir,'--parent-pid',String(process.pid)],{cwd:backend,env,windowsHide:true,stdio:['pipe','pipe','pipe']});}
   catch{fail('ENGINE_SPAWN_FAILED');return;}
   this.readyTimer=setTimeout(()=>fail('ENGINE_READY_TIMEOUT'),readyTimeoutMs);
   this.child.on('error',()=>fail('ENGINE_SPAWN_FAILED'));
   this.child.on('exit',()=>{if(!this.closed)fail('ENGINE_EXIT');this.emit('stopped');});
   this.child.stderr.setEncoding('utf8');this.child.stderr.on('data',chunk=>this.consumeStderr(chunk)); // Only validated, bounded diagnostic frames survive.
   this.child.stdin.on?.('error',()=>fail('ENGINE_PIPE_CLOSED'));
   this.child.stdout.setEncoding('utf8');
   this.child.stdout.on('data',chunk=>{
    if(this.closed)return;
    this.buffer+=chunk;if(Buffer.byteLength(this.buffer)>32*1024*1024){fail('ENGINE_PROTOCOL_INVALID');return;}
    let index;while((index=this.buffer.indexOf('\n'))>=0){const line=this.buffer.slice(0,index);this.buffer=this.buffer.slice(index+1);let msg;
     try{msg=JSON.parse(line);}catch{fail('ENGINE_PROTOCOL_INVALID');return;}
     if(!msg||typeof msg!=='object'||Array.isArray(msg)){fail('ENGINE_PROTOCOL_INVALID');return;}
     if(Object.hasOwn(msg,'ready')){
      if(this.state!=='STARTING'||msg.ready!==true||msg.protocol_version!==1){fail(msg.ready===false?'ENGINE_PROFILE_UNAVAILABLE':'ENGINE_PROTOCOL_INVALID');return;}
      clearTimeout(this.readyTimer);this.transition('RUNNING');resolve();continue;
     }
     if(this.state!=='RUNNING'||!Number.isSafeInteger(msg.id)||typeof msg.ok!=='boolean'){fail('ENGINE_PROTOCOL_INVALID');return;}
     const item=this.pending.get(msg.id);if(item){clearTimeout(item.timer);this.pending.delete(msg.id);item.resolve(msg);}
    }
   });
  });
  return this.startPromise;
 }
 consumeStderr(chunk){
  if(this.diagnosticCount>=16||this.stderrCharacters>=131072)return;
  this.stderrCharacters+=chunk.length;if(this.stderrCharacters>131072){this.stderrBuffer='';this.stderrOverflow=true;return;}
  for(const part of String(chunk).split(/(\n)/)){
   if(part==='\n'){
    if(!this.stderrOverflow&&this.diagnosticCount<16&&this.stderrBuffer.startsWith(FILE_DIAGNOSTIC_PREFIX)){
     this.diagnosticCount++;let value;try{value=fileDiagnostic(JSON.parse(this.stderrBuffer.slice(FILE_DIAGNOSTIC_PREFIX.length)));}catch{}
     if(value&&value.pid===this.child?.pid){this.emit('diagnostic',value);}
    }
    this.stderrBuffer='';this.stderrOverflow=false;
   }else if(!this.stderrOverflow){if(this.stderrBuffer.length+part.length>8192){this.stderrBuffer='';this.stderrOverflow=true;}else this.stderrBuffer+=part;}
  }
 }
 invoke(method,params={}){
  if(this.closed||this.state!=='RUNNING'||!this.child||this.child.exitCode!==null)return Promise.reject(new EngineFailure('ENGINE_NOT_READY','로컬 엔진 준비 상태를 확인해 주세요.'));
  const id=this.next++;
  return new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>{this.pending.delete(id);reject(new EngineFailure('RPC_OUTCOME_UNKNOWN','응답을 확인하지 못했습니다. 변경 요청을 자동 재시도하지 않습니다.'));},30000);
   this.pending.set(id,{resolve,reject,timer});
   this.child.stdin.write(JSON.stringify({id,method,params})+'\n','utf8',error=>{if(error){clearTimeout(timer);this.pending.delete(id);reject(new EngineFailure('ENGINE_PIPE_CLOSED','엔진 연결이 종료되었습니다.'));}});
  });
 }
 close(){
  if(this.closed)return;this.closed=true;clearTimeout(this.readyTimer);
  for(const item of this.pending.values()){clearTimeout(item.timer);item.reject(new EngineFailure('ENGINE_CLOSED','로컬 엔진이 종료되었습니다.'));}this.pending.clear();
  if(this.state!=='FAILED')this.transition('STOPPED');
  if(this.child){this.child.stdin.end();const timer=setTimeout(()=>{if(this.child.exitCode===null)this.child.kill();},1500);timer.unref();}
 }
 async stop(){
  this.close();if(!this.child||this.child.exitCode!==null)return;
  await new Promise(resolve=>{const timer=setTimeout(resolve,2000);this.child.once('exit',()=>{clearTimeout(timer);resolve();});});
  if(this.child.exitCode===null)throw new EngineFailure('ENGINE_STOP_UNCONFIRMED','이전 엔진 종료를 확인하지 못했습니다. 앱을 닫아 주세요.');
 }
}
module.exports={EngineClient,EngineFailure,fileDiagnostic};
