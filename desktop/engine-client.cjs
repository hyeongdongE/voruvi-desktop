const {spawn}=require('node:child_process');
const {EventEmitter}=require('node:events');
class EngineFailure extends Error{constructor(code,message){super(message);this.code=code;this.status=503;}}
class EngineClient extends EventEmitter{
 constructor({python,backend,stateDir,readyTimeoutMs=20000}){super();this.options={python,backend,stateDir,readyTimeoutMs};this.pending=new Map();this.next=1;this.buffer='';this.closed=false;this.state='STOPPED';this.failure=null;}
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
    const error=new EngineFailure(code,'AI Supervisor를 준비하지 못했어요.');
    reject(error);for(const item of this.pending.values()){clearTimeout(item.timer);item.reject(error);}this.pending.clear();this.close();
   };
   try{this.child=spawn(python,['-I','-B','-m','desktop_engine','--state-dir',stateDir,'--parent-pid',String(process.pid)],{cwd:backend,env,windowsHide:true,stdio:['pipe','pipe','pipe']});}
   catch{fail('ENGINE_SPAWN_FAILED');return;}
   this.readyTimer=setTimeout(()=>fail('ENGINE_READY_TIMEOUT'),readyTimeoutMs);
   this.child.on('error',()=>fail('ENGINE_SPAWN_FAILED'));
   this.child.on('exit',()=>{if(!this.closed)fail('ENGINE_EXIT');this.emit('stopped');});
   this.child.stderr.resume(); // Private stderr/source/tracebacks never enter logs or UI.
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
module.exports={EngineClient,EngineFailure};
