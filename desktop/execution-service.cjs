// Local transport only. No provider, shell or engine method is exposed here.
const net=require('node:net'),fs=require('node:fs/promises'),path=require('node:path');
const {EventEmitter}=require('node:events'),{randomBytes,createHmac,createHash,timingSafeEqual}=require('node:crypto');
const {execFile}=require('node:child_process'),{promisify}=require('node:util');
const exec=promisify(execFile),LIMIT=32*1024*1024,PROTOCOL=1;
const hex=(n)=>randomBytes(n).toString('hex');
const profileKey=directory=>createHash('sha256').update(process.platform==='win32'?path.resolve(directory).toLowerCase():path.resolve(directory)).digest('hex');
const fault=(code,message='로컬 실행 연결을 확인해 주세요.')=>Object.assign(new Error(message),{code,status:409});
const object=v=>v&&typeof v==='object'&&!Array.isArray(v);
const proof=(secret,...parts)=>createHmac('sha256',secret).update(JSON.stringify(parts)).digest('hex');
const equal=(a,b)=>typeof a==='string'&&typeof b==='string'&&/^[a-f0-9]{64}$/.test(a)&&/^[a-f0-9]{64}$/.test(b)&&timingSafeEqual(Buffer.from(a,'hex'),Buffer.from(b,'hex'));
async function acquireOwnership(stateDir){
 if(process.platform!=='win32')throw fault('EXECUTION_PLATFORM_NOT_VERIFIED');
 const name='\\\\.\\pipe\\voruvi-owner-'+profileKey(stateDir),server=net.createServer(s=>s.destroy());
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(name,resolve);});let closed=false;
 return {close:async()=>{if(closed)return;closed=true;await new Promise(r=>server.close(r));}};
}
async function privatePath(filename){
 const absolute=path.resolve(filename);let current=path.parse(absolute).root;
 for(const part of absolute.slice(current.length).split(path.sep).filter(Boolean)){current=path.join(current,part);const stat=await fs.lstat(current);if(stat.isSymbolicLink())throw fault('EXECUTION_UNSAFE_PROFILE');}
 if(process.platform==='win32'){
  // Audit existing DACLs; never change the user's profile permissions.
  const script="$ErrorActionPreference='Stop'; $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value; $item=Get-Item -LiteralPath $env:VORUVI_ACL_TARGET -Force; $acl=$item.GetAccessControl(); $safe=@($sid,'S-1-5-18','S-1-5-32-544','S-1-3-4'); $ok=$safe -contains $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value; foreach($r in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) { if($r.AccessControlType -eq 'Allow' -and ($safe -notcontains $r.IdentityReference.Value) -and (($r.FileSystemRights.value__ -band 0x1f01ff) -ne 0)) {$ok=$false} }; if(-not $ok){exit 1}";
  try{await exec(path.join(process.env.SystemRoot||'C:/Windows','System32/WindowsPowerShell/v1.0/powershell.exe'),['-NoProfile','-NonInteractive','-Command',script],{env:{...process.env,VORUVI_ACL_TARGET:absolute},windowsHide:true,timeout:10000,maxBuffer:1024});}catch{throw fault('EXECUTION_UNSAFE_PROFILE');}
 }else{const s=await fs.stat(absolute);if(s.uid!==process.getuid()||(s.mode&0o077))throw fault('EXECUTION_UNSAFE_PROFILE');}
}
async function prepareDirectory(directory){
 const created=await fs.mkdir(directory,{recursive:true,mode:0o700});
 if(created&&path.toNamespacedPath(path.resolve(created)).toLowerCase()===path.toNamespacedPath(path.resolve(directory)).toLowerCase()&&process.platform==='win32'){
  // Only this newly created empty service folder gets a private DACL.
  // Existing profile folders and permissions are never rewritten.
  const script="$ErrorActionPreference='Stop'; $dir=Get-Item -LiteralPath $env:VORUVI_ACL_TARGET -Force; if(($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or @($dir.EnumerateFileSystemInfos()).Count -ne 0){exit 1}; $acl=[Security.AccessControl.DirectorySecurity]::new(); $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; $acl.SetAccessRuleProtection($true,$false); foreach($id in @($sid.Value,'S-1-5-18','S-1-5-32-544')){$rule=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new($id),[Security.AccessControl.FileSystemRights]::FullControl,([Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit),[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow); $acl.AddAccessRule($rule)}; $dir.SetAccessControl($acl)";
  try{await exec(path.join(process.env.SystemRoot||'C:/Windows','System32/WindowsPowerShell/v1.0/powershell.exe'),['-NoProfile','-NonInteractive','-Command',script],{env:{...process.env,VORUVI_ACL_TARGET:path.resolve(directory)},windowsHide:true,timeout:10000,maxBuffer:1024});}catch{throw fault('EXECUTION_UNSAFE_PROFILE');}
 }
 await privatePath(directory);
}
function validDescriptor(d){
 if(!object(d)||Object.keys(d).sort().join()!=='build,instance,pid,pipe,profile,protocol,secret'||d.protocol!==PROTOCOL||!Number.isSafeInteger(d.pid)||d.pid<1||typeof d.build!=='string'||d.build.length>200||!/^[a-f0-9]{64}$/.test(d.profile)||!/^([a-f0-9]{32})$/.test(d.instance)||!/^[a-f0-9]{64}$/.test(d.secret))throw fault('EXECUTION_BAD_ENDPOINT');
 const expected=process.platform==='win32'?`\\\\.\\pipe\\voruvi-${d.instance}`:path.join(require('node:os').tmpdir(),`voruvi-${d.instance}.sock`);
 if(d.pipe!==expected)throw fault('EXECUTION_BAD_ENDPOINT');return d;
}
async function descriptor(directory){
 await privatePath(directory);const file=path.join(directory,'endpoint.json');await privatePath(file);const s=await fs.lstat(file);
 if(!s.isFile()||s.nlink!==1||s.size>4096)throw fault('EXECUTION_BAD_ENDPOINT');
 const h=await fs.open(file,'r');try{const opened=await h.stat();if(s.ino!==opened.ino||s.dev!==opened.dev)throw fault('EXECUTION_BAD_ENDPOINT');const bytes=await h.readFile();const after=await h.stat();if(bytes.length>4096||after.size!==s.size||after.mtimeMs!==s.mtimeMs)throw fault('EXECUTION_BAD_ENDPOINT');let value;try{value=JSON.parse(bytes.toString('utf8'));}catch{throw fault('EXECUTION_BAD_ENDPOINT');}return validDescriptor(value);}finally{await h.close();}
}
// Only called while holding the lifetime owner (and launch mutex when spawning).
// Preserve the old descriptor; never relax the private-file/link checks to recover.
async function quarantineEndpoint(directory){
 try{await privatePath(directory);const file=path.join(directory,'endpoint.json');await privatePath(file);const s=await fs.lstat(file);if(!s.isFile()||s.nlink!==1||s.size>4096)throw fault('EXECUTION_UNSAFE_PROFILE');await fs.rename(file,path.join(directory,'stale-'+hex(16)+'.json'));return true;}catch(e){if(e.code==='ENOENT')return false;throw e;}
}
function channel(socket,onMessage,onClose,maxFrame=()=>LIMIT){
 let buffer=Buffer.alloc(0),closed=false;
 socket.on('error',()=>{});socket.on('close',()=>{if(!closed){closed=true;onClose?.();}});
 socket.on('data',chunk=>{if(closed)return;if(buffer.length+chunk.length>maxFrame()){socket.destroy();return;}buffer=Buffer.concat([buffer,chunk]);let end;
  while((end=buffer.indexOf(10))!==-1){const bytes=buffer.subarray(0,end);buffer=buffer.subarray(end+1);let value;try{value=JSON.parse(bytes.toString('utf8'));if(!object(value))throw Error();}catch{socket.destroy();return;}try{onMessage(value);}catch{socket.destroy();return;}}
 });
 return value=>{const bytes=Buffer.from(JSON.stringify(value)+'\n');if(bytes.length>LIMIT||socket.destroyed||socket.writableLength>LIMIT){socket.destroy();throw fault('EXECUTION_FRAME_LIMIT');}socket.write(bytes);};
}
class ExecutionServer{
 constructor({directory,build,dispatch,isRead=()=>false,admit=()=>()=>{}}){Object.assign(this,{directory,build,dispatch,isRead,admit});this.connections=new Set();this.clients=new Map();this.requests=new Map();this.cachedBytes=0;this.event=0;}
 async listen(){
  await prepareDirectory(this.directory);
  const instance=hex(16);this.endpoint={protocol:PROTOCOL,instance,profile:profileKey(this.directory),secret:hex(32),build:this.build,pid:process.pid,pipe:process.platform==='win32'?`\\\\.\\pipe\\voruvi-${instance}`:path.join(require('node:os').tmpdir(),`voruvi-${instance}.sock`)};
  const file=path.join(this.directory,'endpoint.json');const handle=await fs.open(file,'wx',0o600);
  try{await handle.writeFile(JSON.stringify(this.endpoint));await handle.sync();}finally{await handle.close();}
  this.ownsEndpoint=true;await privatePath(file);
  this.server=net.createServer(socket=>this.accept(socket));await new Promise((resolve,reject)=>{this.server.once('error',reject);this.server.listen(this.endpoint.pipe,resolve);});return this;
 }
 accept(socket){
  if(this.connections.size>=16){socket.destroy();return;}this.connections.add(socket);let authenticated=false,inflight=0,clientId,purpose='CONTROL';
  const challenge=hex(32),d=this.endpoint,timer=setTimeout(()=>socket.destroy(),5000);
  const send=channel(socket,msg=>{
   if(!authenticated){
    const maintenance=msg.purpose==='MAINTENANCE',keys=maintenance?'client,nonce,proof,purpose,type':'client,nonce,proof,type';if(Object.keys(msg).sort().join()!==keys||msg.type!=='auth'||!/^[a-f0-9]{32}$/.test(msg.client)||!/^[a-f0-9]{64}$/.test(msg.nonce)||!equal(msg.proof,proof(d.secret,'client',d.instance,this.build,d.profile,challenge,msg.nonce,msg.client,...(maintenance?['MAINTENANCE']:[])))){socket.destroy();return;}purpose=maintenance?'MAINTENANCE':'CONTROL';
    if(!this.clients.has(msg.client)&&this.clients.size>=64){socket.destroy();return;}
    clientId=msg.client;if(!this.clients.has(clientId))this.clients.set(clientId,{sequence:0,connections:0});this.clients.get(clientId).connections++;authenticated=true;socket.voruviPurpose=purpose;clearTimeout(timer);send({type:'authenticated',proof:proof(d.secret,'server',d.instance,this.build,d.profile,challenge,msg.nonce,clientId,...(purpose==='MAINTENANCE'?['MAINTENANCE']:[]))});return;
   }
   if(Object.keys(msg).sort().join()!=='action,payload,requestId,sequence,type'||msg.type!=='request'||typeof msg.action!=='string'||msg.action.length>100||!object(msg.payload)||!/^[a-f0-9]{32}$/.test(msg.requestId)||!Number.isSafeInteger(msg.sequence)||msg.sequence<1){socket.destroy();return;}
   if(msg.sequence<=this.clients.get(clientId).sequence){send({type:'response',sequence:msg.sequence,ok:false,error:{code:'EXECUTION_REPLAY',message:'이미 전달한 실행 요청입니다.'}});return;}
   this.clients.get(clientId).sequence=msg.sequence;
   const maintenanceAction=['service.upgrade.inspect','service.upgrade.stopIdle'].includes(msg.action);if((purpose==='MAINTENANCE')!==maintenanceAction){send({type:'response',sequence:msg.sequence,ok:false,error:{code:'EXECUTION_MAINTENANCE_ONLY',message:'업데이트 연결에서는 작업 실행과 자료 조회를 허용하지 않습니다.'}});return;}
   if(inflight>=16){send({type:'response',sequence:msg.sequence,ok:false,error:{code:'EXECUTION_BUSY',message:'진행 중인 요청을 먼저 확인해 주세요.'}});return;}
   inflight++;this.execute(msg).then(result=>send({type:'response',sequence:msg.sequence,...result})).catch(()=>socket.destroy()).finally(()=>inflight--);
  },()=>{clearTimeout(timer);this.connections.delete(socket);if(authenticated){const record=this.clients.get(clientId);if(record&&!--record.connections)this.clients.delete(clientId);}},()=>authenticated?LIMIT:8192);
  send({type:'challenge',protocol:PROTOCOL,instance:d.instance,build:this.build,profile:d.profile,maintenance:true,challenge});socket.voruviSend=value=>{if(authenticated&&purpose==='CONTROL')send(value);};
 }
 async dispatchAdmitted(action,payload){const release=this.admit(action,payload);try{return await this.dispatch(action,payload);}finally{release();}}
 async controlAtCapacity(msg,hash){
  const stop=msg.action==='service.stop',upgrade=msg.action==='service.upgrade.stopIdle';
  if(!stop&&!upgrade)return {ok:false,error:{code:'EXECUTION_REQUEST_CAPACITY',message:'실행 기록 보호 한도에 도달했습니다. 작업을 마친 뒤 실행 연결을 다시 시작해 주세요.'}};
  if(stop?Object.keys(msg.payload).length:Object.keys(msg.payload).sort().join()!=='expectedInstance,expectedRevision'||!/^[a-f0-9]{32}$/.test(msg.payload.expectedInstance)||!Number.isSafeInteger(msg.payload.expectedRevision)||msg.payload.expectedRevision<0)return {ok:false,error:{code:'EXECUTION_BAD_CONTROL',message:'현재 종료 확인 요청을 다시 준비해 주세요.'}};
  const key=stop?'capacityStop':'capacityUpgrade',previous=this[key];if(previous)return previous.hash===hash?previous.pending:{ok:false,error:{code:'EXECUTION_BUSY',message:'진행 중인 종료 확인을 기다려 주세요.'}};
  // These two idempotent safety actions can only retire the current host; normal
  // mutations remain blocked. Never evict a write tombstone to make room.
  const record={hash};this[key]=record;record.pending=this.dispatchAdmitted(msg.action,msg.payload).then(data=>({ok:true,data}),e=>({ok:false,error:{code:typeof e.code==='string'?e.code:'EXECUTION_STOP_UNCONFIRMED',message:'실행 종료를 확인하지 못했습니다.'}}));
  const result=await record.pending;if(!result.ok&&this[key]===record)delete this[key];return result;
 }
 async execute(msg){
  if(this.isRead(msg.action))return this.dispatchAdmitted(msg.action,msg.payload).then(data=>({ok:true,data}),e=>({ok:false,error:{code:typeof e.code==='string'?e.code:'EXECUTION_READ_FAILED',message:typeof e.code==='string'?String(e.message).slice(0,1000):'현재 작업 상태를 확인하지 못했습니다.'}}));
  const hash=createHash('sha256').update(JSON.stringify([msg.action,msg.payload])).digest('hex');let record=this.requests.get(msg.requestId);
  if(record){if(record.hash!==hash)return {ok:false,error:{code:'EXECUTION_REQUEST_CONFLICT',message:'다른 내용의 요청에는 새 실행 확인이 필요합니다.'}};return record.pending||record.result||{ok:false,error:{code:'EXECUTION_OUTCOME_UNKNOWN',message:'기존 요청의 결과를 작업 기록에서 확인해 주세요.'}};}
  if(this.requests.size>=4096)return this.controlAtCapacity(msg,hash);
  record={hash};this.requests.set(msg.requestId,record);
  record.pending=this.dispatchAdmitted(msg.action,msg.payload).then(data=>({ok:true,data}),e=>({ok:false,error:{code:typeof e.code==='string'?e.code:'LOCAL_OPERATION_FAILED',message:e.code?String(e.message).slice(0,1000):'로컬 작업을 완료하지 못했습니다.',status:e.status||409}}));
  const result=await record.pending,bytes=Buffer.byteLength(JSON.stringify(result));delete record.pending;
  if(this.cachedBytes+bytes<=64*1024*1024){record.result=result;this.cachedBytes+=bytes;}return result;
 }
 broadcast(snapshot){const frame={type:'changed',event:++this.event,snapshot};for(const s of this.connections)try{s.voruviSend(frame);}catch{s.destroy();}}
 close(){if(!this.closing)this.closing=this.finishClose().catch(e=>{this.closing=null;throw e;});return this.closing;}
 async finishClose(){for(const s of this.connections)s.destroy();if(this.server?.listening)await new Promise(r=>this.server.close(r));if(this.ownsEndpoint){const d=await descriptor(this.directory).catch(()=>null);if(d?.instance===this.endpoint.instance)await fs.unlink(path.join(this.directory,'endpoint.json'));this.ownsEndpoint=false;}}
}
class ExecutionClient extends EventEmitter{
 constructor({directory,build,readDescriptor,timeout=30000,purpose='CONTROL'}){super();if(!['CONTROL','MAINTENANCE'].includes(purpose))throw fault('EXECUTION_BAD_PURPOSE');Object.assign(this,{directory,build,readDescriptor,timeout,purpose});this.clientId=hex(16);this.sequence=0;this.pending=new Map();}
 descriptor(){return this.readDescriptor?this.readDescriptor():descriptor(this.directory);}
 async connect(){
  if(this.connected)return;if(this.connecting)return this.connecting;
  this.connecting=this.open().finally(()=>{this.connecting=null;});return this.connecting;
 }
 async open(){
  const d=validDescriptor(await this.descriptor());if(d.profile!==profileKey(this.directory))throw fault('EXECUTION_PROFILE_MISMATCH');if(d.build!==this.build)throw fault('EXECUTION_VERSION_MISMATCH');
  if(this.instance&&this.instance!==d.instance){this.clientId=hex(16);this.sequence=0;this.lastEvent=0;}this.instance=d.instance;this.hostPid=d.pid;
  const generation=(this.generation||0)+1;this.generation=generation;
  await new Promise((resolve,reject)=>{
   const socket=net.createConnection(d.pipe);this.socket=socket;let expected,authenticated=false;const timer=setTimeout(()=>{socket.destroy();reject(fault('EXECUTION_CONNECT_TIMEOUT'));},5000);
   const send=channel(socket,msg=>{
    if(this.socket!==socket||this.generation!==generation)return;
    if(!authenticated){
     if(msg.type==='challenge'&&msg.protocol===PROTOCOL&&msg.instance===d.instance&&msg.build===this.build&&msg.profile===d.profile&&(this.purpose!=='MAINTENANCE'||msg.maintenance===true)&&/^[a-f0-9]{64}$/.test(msg.challenge)&&!expected){const nonce=hex(32);expected=proof(d.secret,'server',d.instance,this.build,d.profile,msg.challenge,nonce,this.clientId,...(this.purpose==='MAINTENANCE'?['MAINTENANCE']:[]));send({type:'auth',client:this.clientId,nonce,...(this.purpose==='MAINTENANCE'?{purpose:'MAINTENANCE'}:{}),proof:proof(d.secret,'client',d.instance,this.build,d.profile,msg.challenge,nonce,this.clientId,...(this.purpose==='MAINTENANCE'?['MAINTENANCE']:[]))});return;}
     if(msg.type==='authenticated'&&equal(msg.proof,expected)){authenticated=true;this.connected=true;this.send=send;clearTimeout(timer);resolve();return;}socket.destroy();return;
    }
    if(msg.type==='changed'&&Number.isSafeInteger(msg.event)&&msg.event>0){if(!this.lastEvent||msg.event>this.lastEvent){this.lastEvent=msg.event;this.emit('changed',msg.snapshot);}return;}
    if(msg.type!=='response'||!Number.isSafeInteger(msg.sequence)||typeof msg.ok!=='boolean'){socket.destroy();return;}
    const pending=this.pending.get(msg.sequence);if(!pending)return;this.pending.delete(msg.sequence);clearTimeout(pending.timer);msg.ok?pending.resolve(msg.data):pending.reject(fault(msg.error?.code||'LOCAL_OPERATION_FAILED',msg.error?.message));
   },()=>{clearTimeout(timer);reject(fault('EXECUTION_CONNECTION_CLOSED'));if(this.socket!==socket||this.generation!==generation)return;this.connected=false;this.rejectPending(generation);this.emit('disconnected');});
  });
 }
 async invoke(action,payload={}, {requestId=hex(16)}={}){
  if(!this.connected)throw fault('EXECUTION_NOT_CONNECTED');const sequence=++this.sequence;
  return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{this.pending.delete(sequence);reject(fault('EXECUTION_OUTCOME_UNKNOWN'));},this.timeout);this.pending.set(sequence,{resolve,reject,timer,generation:this.generation});try{this.send({type:'request',sequence,requestId,action,payload});}catch(e){clearTimeout(timer);this.pending.delete(sequence);reject(e);}});
 }
 rejectPending(generation){for(const [id,p] of this.pending)if(p.generation===generation){clearTimeout(p.timer);p.reject(fault('EXECUTION_OUTCOME_UNKNOWN','실행 결과를 아직 확인하지 못했습니다. 같은 요청을 자동으로 다시 실행하지 않습니다.'));this.pending.delete(id);}}
 disconnect(){this.connected=false;this.rejectPending(this.generation);this.socket?.destroy();}
}
module.exports={preparePrivateDirectory:prepareDirectory,ExecutionServer,ExecutionClient,privatePath,descriptor,acquireOwnership,quarantineEndpoint};
