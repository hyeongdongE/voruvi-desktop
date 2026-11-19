const fs=require('node:fs/promises'),path=require('node:path'),net=require('node:net');
const {createHash}=require('node:crypto'),{spawn}=require('node:child_process'),{EventEmitter}=require('node:events');
const {ExecutionClient,descriptor,acquireOwnership}=require('./execution-service.cjs');
const error=(code,message)=>Object.assign(Error(message),{code,status:409});
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function buildIdentity({root=__dirname,resources=path.join(root,'resources','engine')}={}){
 const hash=createHash('sha256');for(const file of (await fs.readdir(root)).filter(f=>f.endsWith('.cjs')||f==='package.json').sort()){hash.update(file);hash.update(await fs.readFile(path.join(root,file)));}
 const manifest=await fs.readFile(path.join(root,'tools/backend-files.json'));hash.update(manifest);
 for(const file of JSON.parse(manifest.toString('utf8')).files){if(typeof file!=='string'||path.isAbsolute(file)||file.split(/[\\/]/).includes('..'))throw Error('Invalid execution manifest');hash.update(file);hash.update(await fs.readFile(path.join(resources,'backend',file)));}
 // Bind actual engine runtime bytes as well as application/backend code.
 async function include(folder,prefix){let entries;try{entries=await fs.readdir(folder,{withFileTypes:true});}catch(e){if(e.code!=='ENOENT')throw e;hash.update(prefix+':ABSENT');return;}for(const item of entries.sort((a,b)=>a.name.localeCompare(b.name))){const full=path.join(folder,item.name),name=prefix+'/'+item.name;if(item.isSymbolicLink())throw Error('Linked execution runtime');if(item.isDirectory())await include(full,name);else{hash.update(name);hash.update(await fs.readFile(full));}}}
 try{hash.update(await fs.readFile(path.join(resources,'manifest.json')));}catch(e){if(e.code!=='ENOENT')throw e;hash.update('manifest:ABSENT');}
 await include(path.join(resources,'python'),'python');
 return hash.digest('hex');
}
async function executionMode(stateDir,requested,{waitMs=15000}={}){
 if(requested)return {independent:true,attachOnly:false};
 const directory=path.join(path.dirname(stateDir),path.basename(stateDir)+'.execution'),deadline=Date.now()+waitMs;
 do{
  let lease;try{lease=await acquireOwnership(stateDir);}catch(e){if(e.code!=='EADDRINUSE')throw e;}
  try{
   let d;try{d=await descriptor(directory);}catch(e){if(e.code!=='ENOENT')throw e;}
   let live=false;if(d)try{process.kill(d.pid,0);live=true;}catch(e){if(e.code!=='ESRCH')throw e;}
   if(live){await lease?.close();return {independent:true,attachOnly:true};}
   if(lease)return {independent:false,attachOnly:false,lease};
  }catch(e){await lease?.close();throw e;}
  await pause(50);
 }while(Date.now()<deadline);
 throw error('EXECUTION_OWNER_BUSY','다른 실행 연결이 이 작업 공간을 사용하고 있습니다.');
}
async function connectOrLaunch({stateDir,python,backend,build,attachOnly=false,allowIdleUpgrade=false,entry=path.join(__dirname,'execution-host.cjs')}){
 const directory=path.join(path.dirname(stateDir),path.basename(stateDir)+'.execution'),client=new ExecutionClient({directory,build});
 try{await client.connect();return client;}catch(e){client.disconnect();if(e.code==='EXECUTION_VERSION_MISMATCH'&&allowIdleUpgrade){await require('./execution-update-client.cjs').retireIdleHost({stateDir});attachOnly=false;try{await client.connect();return client;}catch(e){client.disconnect();if(e.code!=='ENOENT')throw e;}}else if(attachOnly||e.code==='EXECUTION_UNSAFE_PROFILE')throw e;}
 // Kernel-owned Windows named-pipe mutex disappears when its launcher dies.
 // It is a launch lock only and never accepts control commands.
 if(process.platform!=='win32')throw error('EXECUTION_PLATFORM_NOT_VERIFIED','이 운영체제의 독립 실행 연결은 아직 검증하지 않았습니다.');
 const mutex=net.createServer(socket=>socket.destroy()),name='\\\\.\\pipe\\voruvi-launch-'+createHash('sha256').update(path.resolve(stateDir).toLowerCase()).digest('hex');
 let locked=false;
 try{await new Promise((resolve,reject)=>{mutex.once('error',reject);mutex.listen(name,()=>{locked=true;resolve();});});}
 catch(e){if(e.code!=='EADDRINUSE')throw e;for(let i=0;i<80;i++){await pause(250);try{await client.connect();return client;}catch(e){client.disconnect();if(e.code==='EXECUTION_VERSION_MISMATCH'||e.code==='EXECUTION_UNSAFE_PROFILE')throw e;}}throw error('EXECUTION_LAUNCH_BUSY','다른 창에서 실행 연결을 준비하고 있습니다.');}
 try{
  let previous;try{previous=await descriptor(directory);}catch(e){if(e.code!=='ENOENT')throw e;}
  if(previous){
   let dead=false;try{process.kill(previous.pid,0);}catch(e){if(e.code==='ESRCH')dead=true;else throw e;}
   if(!dead){try{await client.connect();return client;}catch(e){if(e.code==='EXECUTION_VERSION_MISMATCH')throw e;throw error('EXECUTION_EXISTING_UNREACHABLE','기존 실행 연결을 확인하지 못했습니다. 실행 중인 작업을 보호하기 위해 새로 시작하지 않습니다.');}}
  }
  // Probe the lifetime owner before spawning. The child must acquire it again
  // itself, so a UI crash between spawn and endpoint publication cannot create
  // two writers even if a normal UI wins the lease during that interval.
  let probe;try{probe=await acquireOwnership(stateDir);}catch(e){if(e.code==='EADDRINUSE')throw error('EXECUTION_OWNER_BUSY','다른 실행 연결이 이 작업 공간을 사용하고 있습니다.');throw e;}await probe.close();
  if(previous)await fs.rename(path.join(directory,'endpoint.json'),path.join(directory,'stale-'+previous.instance+'.json'));
  const child=spawn(process.execPath,[entry,JSON.stringify({stateDir,python,backend,build})],{detached:true,windowsHide:true,stdio:'ignore',env:{...process.env,ELECTRON_RUN_AS_NODE:'1'}});let failure;child.on('error',e=>failure=e);child.unref();
  for(let i=0;i<100;i++){await pause(200);if(failure)throw error('EXECUTION_LAUNCH_FAILED','실행 연결을 준비하지 못했습니다.');try{await client.connect();return client;}catch(e){client.disconnect();if(e.code==='EXECUTION_VERSION_MISMATCH')throw e;}}
  throw error('EXECUTION_LAUNCH_TIMEOUT','실행 연결 준비가 지연되고 있습니다. 같은 작업을 다시 보내지 말고 상태를 확인해 주세요.');
 }finally{if(locked)await new Promise(r=>mutex.close(r));}
}
const methods={saveReusable:'local.reusable.save',useReusable:'local.reusable.use',prepareReusable:'local.reusable.prepare',prepareReview:'local.review.prepare',configureWorkflow:'local.workflow.configure',createSession:'local.session.create',send:'local.session.send',approve:'local.session.approve',removeWorktree:'local.worktree.remove'};
class ExecutionConnection extends EventEmitter{
 constructor(options){super();this.options=options;}
 async init(){
  if(!this.client?.connected){if(!this.connecting)this.connecting=connectOrLaunch(this.options).then(client=>{this.client=client;client.on('changed',s=>{this.changeVersion=(this.changeVersion||0)+1;this.cached=s;this.emit('changed',s);});client.on('disconnected',()=>this.emit('disconnected'));}).finally(()=>{this.connecting=null;});await this.connecting;}
  const version=this.changeVersion;const snapshot=await this.client.invoke('local.snapshot',{});if(version===this.changeVersion)this.cached=snapshot;return this;
 }
 request(action,payload={}){return this.client.invoke(action,payload);}
 view(){return structuredClone(this.cached);}
 project(id){const p=this.cached?.projects?.find(p=>p.id===id);if(!p)throw error('LOCAL_TRUSTED_ERROR','프로젝트를 다시 선택해 주세요.');return structuredClone(p);}
 records(){return this.request('native.records');}
 addProject(file){return this.request('native.project.add',{path:file});}
 selectProject(projectId){return this.request('local.project.select',{projectId});}
 snapshot(refresh=false,options={}){return this.request(refresh?'local.providers':'local.snapshot',options);}
 stop(sessionId){return this.request('local.session.stop',{sessionId});}
 get editor(){return {open:p=>this.request('local.editor.open',p),save:p=>this.request('local.editor.save',p)};}
 gitView(projectId,cwd,file){return this.request('local.git',{projectId,...(cwd?{cwd}:{}),...(file!==undefined?{file}:{})});}
 createWorktree(projectId){return this.request('local.worktree.create',{projectId});}
 async shutdown(){
  if(this.connecting)await this.connecting.catch(()=>{});
  if(!this.client)return {detached:true};
  if(!this.client.connected){const instance=this.client.instance;await this.client.connect();if(this.client.instance!==instance){this.client.disconnect();throw error('EXECUTION_HOST_CHANGED','실행 연결이 바뀌었습니다. 현재 작업 상태를 다시 확인해 주세요.');}}
  const result=await this.request('service.stop');if(result?.stopped!==true)throw error('EXECUTION_STOP_UNCONFIRMED','작업 중단을 확인하지 못했습니다.');this.client.disconnect();return result;
 }
 disconnect(){this.client?.disconnect();}
}
for(const [name,action] of Object.entries(methods))ExecutionConnection.prototype[name]=function(payload){return this.request(action,payload);};
for(const group of ['schedules','followups','batches'])Object.defineProperty(ExecutionConnection.prototype,group,{get(){const names=group==='schedules'?['prepare','create','pause','resume','archive','unarchive']:group==='followups'?['prepare','start','check','stop']:['prepare','start','stop','resume'];return Object.fromEntries(names.map(name=>[name,p=>this.request(`local.${group==='schedules'?'schedule':group==='followups'?'followup':'batch'}.${name}`,p)]).concat(group==='schedules'?[['selectInputs',(p,paths)=>this.request('native.schedule.inputs',{...p,paths})]]:[]));}});
Object.defineProperty(ExecutionConnection.prototype,'composition',{get(){return {catalog:()=>this.request('local.plan.catalog'),inspect:projectId=>this.request('local.workflow.inspect',{projectId}),...Object.fromEntries(['start','preview','save','approve','stop','retry'].map(name=>[name,p=>this.request(`local.${name==='start'?'workflow.start':'plan.'+name}`,p)])),brain:{action:(name,p)=>this.request('local.brain.'+name,p)},verifier:{runCommands:p=>this.request('local.verify.commands',p),...Object.fromEntries(['configure','run','stop'].map(name=>[name,p=>this.request('local.verify.'+name,p)]))}};}});
module.exports={ExecutionConnection,connectOrLaunch,buildIdentity,executionMode};
