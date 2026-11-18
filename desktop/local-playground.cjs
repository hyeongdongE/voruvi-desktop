const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID,createHash}=require('node:crypto'),{fork}=require('node:child_process');
const LIMITS=Object.freeze({files:20,perFile:20*1024*1024,total:40*1024*1024,ttl:600000,jobs:100,retainedBytes:128*1024*1024,timeout:30000});
const fail=message=>Object.assign(new Error(message),{code:'FILE_WORK_REJECTED',status:400}),digest=b=>createHash('sha256').update(b).digest('hex');
const {plan}=require('./renderer/file-tools-contract.js');
async function safeAncestors(file){for(let current=path.resolve(file);;current=path.dirname(current)){const st=await fs.lstat(current).catch(e=>{if(e.code==='ENOENT')return null;throw e;});if(st&&(st.isSymbolicLink()||st.isFile()&&st.nlink!==1))throw fail('연결 파일 대신 일반 파일과 폴더를 선택해 주세요.');if(path.dirname(current)===current)break;}}
async function readFile(file,max){await safeAncestors(file);const st=await fs.lstat(file);if(!st.isFile()||st.size>max)throw fail('일반 파일을 선택해 주세요. 파일당 20 MB까지 처리해요.');const handle=await fs.open(file,'r');try{const a=await handle.stat();if(a.ino!==st.ino||a.dev!==st.dev||a.size!==st.size||a.mtimeMs!==st.mtimeMs)throw fail('파일이 변경됐어요. 다시 선택해 주세요.');const bytes=Buffer.alloc(a.size+1),{bytesRead}=await handle.read(bytes,0,bytes.length,0),b=await handle.stat();await safeAncestors(file);const c=await fs.lstat(file);if(bytesRead!==a.size||b.size!==a.size||b.mtimeMs!==a.mtimeMs||c.ino!==a.ino||c.dev!==a.dev||c.mtimeMs!==a.mtimeMs)throw fail('파일이 변경됐어요. 다시 선택해 주세요.');return {bytes:bytes.subarray(0,bytesRead),stamp:[a.dev,a.ino,a.size,a.mtimeMs].join('/'),hash:digest(bytes.subarray(0,bytesRead))};}finally{await handle.close();}}
function kind(name,bytes){const ext=path.extname(name).toLowerCase();if(ext==='.pdf'&&bytes.subarray(0,5).toString()==='%PDF-')return 'pdf';if(ext==='.png'&&bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10])))return 'png';if(['.txt','.md','.csv','.tsv'].includes(ext)){try{if(!new TextDecoder('utf-8',{fatal:true}).decode(bytes).includes('\0'))return 'text';}catch{}}throw fail('현재 구조가 올바른 PDF, PNG, UTF-8 텍스트 파일만 지원해요.');}
function work(host,payload){
 return new Promise((resolve,reject)=>{
  const env={ELECTRON_RUN_AS_NODE:'1',...(process.env.SystemRoot?{SystemRoot:process.env.SystemRoot}:{}),...(process.env.TEMP?{TEMP:process.env.TEMP}:{})};
  const child=fork(path.join(__dirname,'playground-worker.cjs'),[],{cwd:host.root,env,execArgv:['--max-old-space-size=256'],serialization:'advanced',stdio:['ignore','ignore','ignore','ipc'],windowsHide:true});
  host.child=child;let response=null,problem=null,finished=false,exitTimer;
  const settle=()=>{if(finished)return;finished=true;clearTimeout(timer);clearTimeout(exitTimer);host.abortWork=null;if(host.child===child)host.child=null;problem?reject(problem):response?.ok?resolve(response):reject(fail('파일 처리 결과를 받지 못했어요.'));};
  const stop=error=>{if(error&&!problem)problem=error;child.kill();if(!exitTimer)exitTimer=setTimeout(()=>{if(finished)return;finished=true;clearTimeout(timer);host.abortWork=null;reject(fail('파일 처리기 종료를 확인하지 못했어요. 앱을 종료하지 말고 상태를 확인해 주세요.'));},5000);};
  const timer=setTimeout(()=>stop(fail('파일 처리 시간이 초과됐어요. 더 작은 파일로 다시 시도해 주세요.')),host.timeout);
  host.abortWork=()=>stop(fail('앱 종료 요청으로 파일 처리를 중단했어요. 원본은 보존했어요.'));
  child.once('error',()=>{problem=fail('파일 처리기를 시작하지 못했어요.');if(!child.pid)settle();else stop(problem);});
  child.once('exit',()=>{if(!finished)settle();else if(host.child===child)host.child=null;});
  child.once('message',value=>{response=value;if(!value?.ok)problem=fail('파일 처리 실패: '+String(value?.message||'구조를 확인해 주세요.').slice(0,200));stop();});
  child.send(payload,error=>{if(error)stop(fail('파일 처리기로 요청을 전달하지 못했어요.'));});
 });
}
class PlaygroundHost{
 constructor({root,enabled=false,now=Date.now,timeout=LIMITS.timeout}){this.root=path.resolve(root);this.enabled=enabled;this.now=now;this.timeout=timeout;this.tickets=new Map();this.busy=false;this.jobs=null;this.child=null;this.closing=false;this.loading=null;this.current=null;this.verified=new Map();}
 guard(){if(!this.enabled)throw fail('파일 도구는 현재 별도 프로필 평가 모드에서만 사용할 수 있어요.');if(this.closing)throw fail('앱을 종료하고 있어요. 새 작업은 시작하지 않아요.');if(this.child)throw fail('이전 파일 처리기 종료를 확인하고 있어요.');}
 load(){if(this.loading)return this.loading;if(this.jobs)return Promise.resolve();if(!this.loading)this.loading=this.readHistory().catch(error=>{this.loading=null;throw error;});return this.loading;}
 async readHistory(){
  await safeAncestors(this.root);await fs.mkdir(path.join(this.root,'outputs'),{recursive:true});const file=path.join(this.root,'history.json');let value;
  try{value=JSON.parse((await readFile(file,1024*1024)).bytes.toString('utf8'));}catch(e){if(e.code==='ENOENT'){this.jobs=[];return;}throw fail('파일 작업 기록을 읽지 못했어요. 기존 기록은 보존했어요.');}
  const keys=['id','requestId','fingerprint','text','tool','label','extension','inputs','createdAt','status','checks','error','size','sha256','pageCount'];
  const invalid=j=>!j||Object.keys(j).some(k=>!keys.includes(k))||!/^[-a-f0-9]{36}$/.test(j.id)||!['SUCCEEDED','FAILED','RUNNING'].includes(j.status)||typeof j.requestId!=='string'||!/^[\w-]{1,100}$/.test(j.requestId)||!/^[a-f0-9]{64}$/.test(j.fingerprint)||typeof j.text!=='string'||j.text.length>2000||typeof j.label!=='string'||j.label.length>100||!['merge','extract','images','text'].includes(j.tool)||!Array.isArray(j.inputs)||j.inputs.length>20||j.inputs.some(f=>!f||Object.keys(f).some(k=>!['name','kind','size'].includes(k))||typeof f.name!=='string'||f.name.length>255||!['pdf','png','text'].includes(f.kind)||!Number.isSafeInteger(f.size)||f.size<0||f.size>LIMITS.perFile)||!['pdf','txt'].includes(j.extension)||!Number.isFinite(Date.parse(j.createdAt))||!Array.isArray(j.checks)||j.checks.length>5||j.checks.some(c=>!c||Object.keys(c).some(k=>!['label','passed'].includes(k))||typeof c.label!=='string'||c.label.length>100||c.passed!==true)||j.error!==undefined&&(typeof j.error!=='string'||j.error.length>400)||j.status==='SUCCEEDED'&&(!/^[a-f0-9]{64}$/.test(j.sha256)||!Number.isSafeInteger(j.size)||j.size<0||j.size>LIMITS.total||!j.checks.length||j.extension==='pdf'&&(!Number.isInteger(j.pageCount)||j.pageCount<1||j.pageCount>200));
  if(!Array.isArray(value)||value.length>LIMITS.jobs||new Set(value.map(j=>j?.id)).size!==value.length||new Set(value.map(j=>j?.requestId)).size!==value.length||value.some(invalid)||value.reduce((n,j)=>n+(j.status==='SUCCEEDED'?j.size:0),0)>LIMITS.retainedBytes)throw fail('파일 작업 기록을 확인하지 못했어요. 기존 기록은 보존했어요.');
  // A prior pending record is never automatically re-executed after a restart.
  let recovered=false;
  for(const j of value)if(j.status==='RUNNING'){const target=this.outputPath(j);await safeAncestors(target);const st=await fs.lstat(target).catch(e=>{if(e.code==='ENOENT')return null;throw e;});if(st){if(!st.isFile()||st.nlink!==1)throw fail('중단된 결과를 안전하게 정리하지 못했어요. 기록을 보존했어요.');await fs.unlink(target);}recovered=true;}
  this.jobs=value.map(j=>j.status==='RUNNING'?{...j,status:'FAILED',checks:[],error:'이전 실행이 중단돼 미확인 임시 결과를 정리했어요. 원본을 다시 선택해 주세요.'}:j);if(recovered)await this.persist();
 }
 async persist(){
  const value=JSON.stringify(this.jobs);if(Buffer.byteLength(value)>1024*1024)throw fail('파일 작업 기록 한도에 도달했어요.');
  await safeAncestors(this.root);await safeAncestors(path.join(this.root,'history.json'));const file=path.join(this.root,'history-'+randomUUID()+'.tmp');
  try{const handle=await fs.open(file,'wx',0o600);try{await handle.writeFile(value);await handle.sync();}finally{await handle.close();}await fs.rename(file,path.join(this.root,'history.json'));}finally{await fs.unlink(file).catch(()=>{});}
 }
 outputPath(job){return path.join(this.root,'outputs',job.id+'.'+job.extension);}
 async resultBytes(job){const r=await readFile(this.outputPath(job),LIMITS.total);if(r.hash!==job.sha256||r.bytes.length!==job.size)throw fail('보관된 결과가 변경됐어요. 결과 검사를 다시 확인해 주세요.');return r.bytes;}
 async project(job){const copy=structuredClone(job);if(copy.status==='SUCCEEDED')try{const file=this.outputPath(copy);await safeAncestors(file);const st=await fs.lstat(file),identity=[st.dev,st.ino,st.size,st.mtimeMs,st.ctimeMs].join('/');if(!st.isFile()||st.size!==copy.size)throw Error('changed');if(this.verified.get(copy.id)!==identity){await this.resultBytes(copy);this.verified.set(copy.id,identity);}}catch{this.verified.delete(copy.id);copy.status='INCONCLUSIVE';copy.checks=[];copy.error='보관된 결과가 없거나 변경돼 현재 결과를 확인할 수 없어요. 원본을 다시 선택해 주세요.';}return copy;}
 async snapshot(){if(!this.enabled)return {enabled:false,jobs:[]};await this.load();const jobs=[];for(const j of this.jobs)jobs.push(await this.project(j));return {enabled:true,busy:this.busy,jobs};}
 async pick(paths){
  this.guard();if(this.busy)throw fail('현재 파일 작업이 끝난 뒤 선택해 주세요.');if(!Array.isArray(paths)||paths.length<1||paths.length>LIMITS.files)throw fail('파일은 한 번에 20개까지 선택해 주세요.');
  for(const [id,t]of this.tickets)if(this.now()-t.at>LIMITS.ttl)this.tickets.delete(id);if(this.tickets.size+paths.length>100)throw fail('파일을 너무 많이 선택했어요. 앱을 다시 열어 주세요.');let total=0;const pending=[];
  for(const file of paths){if(typeof file!=='string'||!path.isAbsolute(file))throw fail('파일 선택을 확인해 주세요.');const r=await readFile(file,LIMITS.perFile);total+=r.bytes.length;if(total>LIMITS.total)throw fail('전체 파일은 40 MB 이내로 선택해 주세요.');pending.push({id:randomUUID(),path:path.resolve(file),name:path.basename(file),kind:kind(file,r.bytes),size:r.bytes.length,stamp:r.stamp,hash:r.hash,at:this.now()});}
  for(const t of pending)this.tickets.set(t.id,t);return {files:pending.map(({id,name,kind,size})=>({id,name,kind,size}))};
 }
 run(payload){if(this.busy)return Promise.reject(fail('현재 파일 작업이 끝난 뒤 보내 주세요.'));this.busy=true;this.current=this.runOne(payload).finally(()=>{this.busy=false;});return this.current;}
 async runOne({requestId,text,selectionIds}){
  this.guard();if(typeof requestId!=='string'||!/^[\w-]{1,100}$/.test(requestId)||!Array.isArray(selectionIds)||selectionIds.length<1||selectionIds.length>LIMITS.files||new Set(selectionIds).size!==selectionIds.length)throw fail('파일 선택과 요청을 다시 확인해 주세요.');
  await this.load();const previous=this.jobs.find(j=>j.requestId===requestId),fingerprint=digest(JSON.stringify({text,selectionIds}));if(previous){if(previous.fingerprint!==fingerprint)throw fail('같은 요청 번호의 내용이 바뀌었어요.');return this.project(previous);}
  if(this.jobs.length>=LIMITS.jobs)throw fail('파일 작업 기록 100개 한도에 도달했어요. 기존 기록은 보존했어요.');let total=0;const selected=selectionIds.map(id=>this.tickets.get(id));if(selected.some(t=>!t||this.now()-t.at>LIMITS.ttl))throw fail('파일을 다시 선택해 주세요.');const p=plan(text,selected),inputs=[];
  for(const t of selected){const r=await readFile(t.path,LIMITS.perFile);if(r.hash!==t.hash||r.stamp!==t.stamp)throw fail('선택한 파일이 변경됐어요. 다시 선택해 주세요.');total+=r.bytes.length;if(total>LIMITS.total)throw fail('전체 파일 한도를 넘었어요.');inputs.push({bytes:r.bytes});}
  const job={id:randomUUID(),requestId,fingerprint,text,tool:p.tool,label:p.label,extension:p.extension,inputs:selected.map(({name,kind,size})=>({name,kind,size})),createdAt:new Date(this.now()).toISOString(),status:'RUNNING',checks:[]};
  this.jobs.push(job);try{await this.persist();}catch{this.jobs.pop();throw fail('파일 작업 기록을 저장하지 못했어요. 원본은 변경하지 않았어요.');}
  let generated=false;
  try{
   this.guard();const output=await work(this,{tool:p.tool,inputs,ranges:p.ranges});if(!Buffer.isBuffer(output.bytes)||output.bytes.length>LIMITS.total||!Array.isArray(output.checks)||output.checks.some(c=>c.passed!==true))throw fail('파일 처리 결과 검사를 확인하지 못했어요.');
   if(this.jobs.reduce((n,j)=>n+(j.status==='SUCCEEDED'?j.size:0),0)+output.bytes.length>LIMITS.retainedBytes)throw fail('보관 결과 128 MB 한도에 도달했어요. 기존 결과는 보존했어요.');
   const target=this.outputPath(job);await safeAncestors(target);const handle=await fs.open(target,'wx',0o600);generated=true;try{await handle.writeFile(output.bytes);await handle.sync();}finally{await handle.close();}
   Object.assign(job,{status:'SUCCEEDED',size:output.bytes.length,sha256:digest(output.bytes),pageCount:output.pageCount,checks:[...output.checks,{label:'원본 덮어쓰기 없음',passed:true}]});
  }catch(error){if(generated){await fs.unlink(this.outputPath(job)).catch(()=>{});generated=false;}job.status='FAILED';job.checks=[];job.error=error.code==='FILE_WORK_REJECTED'?error.message:'파일 처리 결과를 보관하지 못했어요.';}
  try{await this.persist();}catch{if(generated)await fs.unlink(this.outputPath(job)).catch(()=>{});job.status='FAILED';job.checks=[];job.error='파일 작업 기록을 저장하지 못했어요.';throw fail('파일 작업 기록을 저장하지 못했어요. 원본은 변경하지 않았어요.');}
  return structuredClone(job);
 }
 async save(id,selection){
  this.guard();await this.load();const job=this.jobs.find(j=>j.id===id&&j.status==='SUCCEEDED');if(!job)throw fail('저장할 결과를 다시 선택해 주세요.');if(selection?.canceled||!selection?.filePath)return {saved:false};const bytes=await this.resultBytes(job),target=path.resolve(selection.filePath);
  return saveNewFile(bytes,selection);
 }
 async close(){this.closing=true;this.tickets.clear();this.abortWork?.();await this.current?.catch(()=>{});if(this.child)throw fail('파일 처리기 종료를 확인하지 못했어요.');}
}
async function saveNewFile(bytes,selection){
  if(selection?.canceled||!selection?.filePath)return {saved:false};
  const target=path.resolve(selection.filePath);
  await safeAncestors(target);const parent=path.dirname(target),parentIdentity=await fs.realpath(parent),temporary=path.join(parent,'.voruvi-result-'+randomUUID()+'.tmp');
  let written=false;try{const handle=await fs.open(temporary,'wx',0o600);written=true;try{await handle.writeFile(bytes);await handle.sync();}finally{await handle.close();}await safeAncestors(target);if(await fs.realpath(parent)!==parentIdentity)throw fail('저장 폴더가 변경됐어요. 다시 선택해 주세요.');await fs.link(temporary,target);return {saved:true};}finally{if(written)await fs.unlink(temporary).catch(()=>{});}
}
module.exports={PlaygroundHost,plan,LIMITS,readFile,safeAncestors,saveNewFile};
