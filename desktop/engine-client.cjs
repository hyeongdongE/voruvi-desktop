const {spawn}=require('node:child_process');
class EngineClient{
 constructor({python,backend,stateDir}){this.options={python,backend,stateDir};this.pending=new Map();this.next=1;this.buffer='';this.closed=false;}
 start(){
  return new Promise((resolve,reject)=>{
   const {python,backend,stateDir}=this.options;
   // Python isolated mode plus an embedded ._pth allowlist prevents ambient
   // PYTHONPATH, sitecustomize and provider credentials becoming authority.
   const env={SystemRoot:process.env.SystemRoot||'',WINDIR:process.env.WINDIR||'',TEMP:process.env.TEMP||'',TMP:process.env.TMP||'',PYTHONIOENCODING:'utf-8'};
   this.child=spawn(python,['-I','-B','-m','desktop_engine','--state-dir',stateDir],{cwd:backend,env,windowsHide:true,stdio:['pipe','pipe','pipe']});
   const timer=setTimeout(()=>{reject(new Error('엔진 시작 시간이 초과되었습니다.'));this.close();},20000);
   const fail=()=>{clearTimeout(timer);reject(new Error('로컬 엔진이 종료되었습니다.'));for(const p of this.pending.values()){clearTimeout(p.timer);p.reject(new Error('로컬 엔진이 종료되었습니다.'));}this.pending.clear();};
   this.child.on('error',fail);this.child.on('exit',fail);
   this.child.stderr.resume(); // Never display private paths, traceback or source data.
   this.child.stdout.setEncoding('utf8');
   this.child.stdout.on('data',chunk=>{
    this.buffer+=chunk;if(Buffer.byteLength(this.buffer)>32*1024*1024){fail();this.close();return;}
    let index;while((index=this.buffer.indexOf('\n'))>=0){const line=this.buffer.slice(0,index);this.buffer=this.buffer.slice(index+1);let msg;
     try{msg=JSON.parse(line);}catch{fail();this.close();return;}
     if(Object.hasOwn(msg,'ready')){clearTimeout(timer);msg.ready?resolve():reject(new Error('로컬 엔진을 시작하지 못했습니다.'));continue;}
     const p=this.pending.get(msg.id);if(p){clearTimeout(p.timer);this.pending.delete(msg.id);p.resolve(msg);}
    }
   });
  });
 }
 invoke(method,params={}){
  if(this.closed||!this.child||this.child.exitCode!==null)return Promise.reject(new Error('로컬 엔진이 연결되지 않았습니다.'));
  const id=this.next++;
  return new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>{this.pending.delete(id);reject(new Error('응답을 확인하지 못했습니다. 변경 요청을 자동 재시도하지 않습니다.'));},30000);
   this.pending.set(id,{resolve,reject,timer});
   this.child.stdin.write(JSON.stringify({id,method,params})+'\n','utf8',error=>{if(error){clearTimeout(timer);this.pending.delete(id);reject(new Error('엔진 연결이 종료되었습니다.'));}});
  });
 }
 close(){if(this.closed)return;this.closed=true;if(this.child){this.child.stdin.end();const t=setTimeout(()=>{if(this.child.exitCode===null)this.child.kill();},1500);t.unref();}}
}
module.exports={EngineClient};
