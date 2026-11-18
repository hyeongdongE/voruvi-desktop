const fs=require('node:fs/promises'),path=require('node:path'),{createHash}=require('node:crypto'),{fork}=require('node:child_process');
const {terminateTree,safeError}=require('./local-providers.cjs');
const hash=data=>createHash('sha256').update(data).digest('hex');
async function safePath(root,relative){
 if(typeof relative!=='string'||!relative||path.isAbsolute(relative)||relative.replace(/\\/g,'/').split('/').some(p=>!p||p==='..'||p==='.'||p.toLowerCase()==='.git'||/[:*?<>|\0]/.test(p)))throw Error('작업 공간 내부의 일반 파일 경로가 필요합니다.');
 const base=path.resolve(root);if((await fs.lstat(base)).isSymbolicLink())throw Error('연결된 작업 공간은 검증하지 않습니다.');let file=base;
 for(const segment of relative.replace(/\\/g,'/').split('/')){file=path.join(file,segment);try{if((await fs.lstat(file)).isSymbolicLink())throw Error('심볼릭 링크/Junction을 따라 검증하지 않습니다.');}catch(e){if(e.code!=='ENOENT')throw e;}}
 return file;
}
async function artifact(root,relative,{textLimit=1024*1024}={}){
 const file=await safePath(root,relative),before=await fs.lstat(file);if(!before.isFile()||before.size>16*1024*1024)throw Error('일반 파일 16MiB 이내에서 확인하세요.');
 const bytes=await fs.readFile(file),after=await fs.lstat(file);if(before.ino!==after.ino||before.mtimeMs!==after.mtimeMs||before.size!==after.size||after.isSymbolicLink())throw Error('파일을 읽는 동안 변경됐습니다. 다시 검증하세요.');
 return {path:relative,sha256:hash(bytes),bytes:bytes.length,text:bytes.length<=textLimit?bytes.toString('utf8'):null};
}
async function snapshot(runtime,projectId,cwd,{includeIgnored=false}={}){
 const view=await runtime.gitView(projectId,cwd);let head=null;
 if(view.git!==false)try{head=(await runtime.git(cwd,['rev-parse','HEAD'])).trim();}catch{}
 async function enumerate(){let names=[];if(view.git!==false){names=(await runtime.git(cwd,['ls-files','-z','--cached','--others','--exclude-standard'])).split('\0').filter(Boolean);if(includeIgnored)names.push(...(await runtime.git(cwd,['ls-files','-z','--others','--ignored','--exclude-standard'])).split('\0').filter(Boolean));}
 else{async function walk(dir,prefix=''){for(const item of await fs.readdir(dir,{withFileTypes:true})){if(item.name==='.git')continue;const relative=prefix+item.name;await safePath(cwd,relative);if(item.isDirectory())await walk(path.join(dir,item.name),relative+'/');else names.push(relative);if(names.length>5000)throw Error('검증 파일 수 한도 5000개를 초과했습니다.');}}await walk(cwd);}names=[...new Set(names)].sort();if(names.length>5000)throw Error('검증 파일 수 한도 5000개를 초과했습니다.');return names;}
 const names=await enumerate(),files=[];let total=0;
 for(const name of names){try{const a=await artifact(cwd,name,{textLimit:0});total+=a.bytes;if(total>256*1024*1024)throw Error('검증 입력 크기 한도를 초과했습니다.');files.push({path:name,sha256:a.sha256,bytes:a.bytes});}catch(e){if(e.code==='ENOENT')files.push({path:name,missing:true});else throw e;}}
 if(JSON.stringify(names)!==JSON.stringify(await enumerate()))throw Error('파일 목록이 스캔 중 변경됐어요. 완전한 검증으로 처리하지 않아요.');
 if(includeIgnored){for(const file of files){try{const latest=await artifact(cwd,file.path,{textLimit:0});if(file.missing||latest.sha256!==file.sha256||latest.bytes!==file.bytes)throw Error('파일 내용이 스캔 중 변경됐어요.');}catch(e){if(e.code==='ENOENT'&&file.missing)continue;throw e;}}if(JSON.stringify(names)!==JSON.stringify(await enumerate()))throw Error('파일 목록이 스캔 중 변경됐어요.');}
 return {fingerprint:hash(JSON.stringify({head,files})),head,files,...(includeIgnored?{coverage:'COMPLETE'}:{}),changed:view.files||[],diff:(view.diff||'').slice(0,48000)};
}
function changes(before,after){
 if(!before||!after)return null;
 const a=new Map(before.files.filter(f=>!f.missing).map(f=>[f.path,f])),b=new Map(after.files.filter(f=>!f.missing).map(f=>[f.path,f])),untracked=new Set((before.changed||[]).filter(f=>f.status==='??').map(f=>f.path));
 return [...new Set([...a.keys(),...b.keys()])].sort().flatMap(path=>{const first=a.get(path),last=b.get(path);if(first&&last&&first.sha256===last.sha256)return [];return [{path,change:!first?'ADDED':!last?'DELETED':'MODIFIED',initiallyUntracked:untracked.has(path)}];});
}
function scopeChanges(before,after,allowedPaths,{caseInsensitive=process.platform==='win32'}={}){
 if(!before||!after)return {status:'INCONCLUSIVE',code:'BASELINE_UNAVAILABLE',changes:[],violations:[],reason:'실행 전후 기준 파일을 확인할 수 없어요.'};
 if(before.head!==after.head)return {status:'BLOCKED',code:'HEAD_CHANGED',changes:changes(before,after)||[],violations:[],reason:'작업 중 Git 커밋이 변경됐어요. 자동 복구하거나 완료로 처리하지 않아요. 기존 기록과 변경 내용을 확인해 주세요.'};
 if(!Array.isArray(allowedPaths))return {status:'INCONCLUSIVE',code:'ALLOWLIST_MISSING',changes:changes(before,after),violations:[],reason:'실제 변경은 수집했지만 명시적인 변경 허용 경로가 없어요.'};
 const valid=(v,pattern=false)=>typeof v==='string'&&v.length>0&&v.length<=1024&&!v.startsWith('/')&&!v.split('/').some((p,i,a)=>!p||p==='.'||p==='..'||p.toLowerCase()==='.git'||/[. ]$/.test(p)||/[:?<>|"\x00-\x1f]/.test(p)||/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(p)||(!pattern&&p.includes('*'))||(pattern&&p.includes('**')&&(p!=='**'||i!==a.length-1)));
 const normalize=p=>typeof p==='string'?p.replace(/\\/g,'/'):p,patterns=allowedPaths.map(normalize),modified=changes(before,after);
 if(patterns.length>60||patterns.some(p=>!valid(p,true))||!modified||modified.some(f=>!valid(normalize(f.path))))return {status:'BLOCKED',code:'INVALID_SCOPE_PATH',changes:modified||[],violations:[],reason:'안전한 작업 공간 상대 경로를 확인할 수 없어요.'};
 const escape=v=>v.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const regex=patterns.map(p=>new RegExp('^'+p.split('/').map(segment=>segment==='**'?'.*':segment.split('*').map(escape).join('[^/]*')).join('/')+'$',caseInsensitive?'i':''));
 const violations=modified.filter(f=>!regex.some(re=>re.test(normalize(f.path))));return {status:violations.length?'FAIL':'PASS',code:violations.length?'OUTSIDE_TASK_SCOPE':'IN_SCOPE',allowedPaths:patterns,changes:modified,violations};
}
function runApproved(argv,cwd,{timeoutMs=60000,signal}={}){
 if(!Array.isArray(argv)||!argv.length||argv.some(a=>typeof a!=='string'||!a))return Promise.reject(Error('명시적인 argv 명령이 필요합니다.'));
 const complete=r=>r&&typeof r==='object'&&(r.exitCode===null||Number.isInteger(r.exitCode))&&(r.error===null||typeof r.error==='string')&&typeof r.aborted==='boolean'&&typeof r.timedOut==='boolean'&&typeof r.stdout==='string'&&typeof r.stderr==='string'&&typeof r.stdoutTruncated==='boolean'&&typeof r.stderrTruncated==='boolean'&&typeof r.startedAt==='string'&&typeof r.endedAt==='string'&&Number.isFinite(Date.parse(r.startedAt))&&Number.isFinite(Date.parse(r.endedAt))&&Date.parse(r.endedAt)>=Date.parse(r.startedAt);
 return new Promise((resolve,reject)=>{let result,forced=false,settled=false,stderrBytes=0,stderrTruncated=false;const stderr=[],worker=fork(path.join(__dirname,'local-verification-worker.cjs'),[],{execPath:process.execPath,env:{...process.env,ELECTRON_RUN_AS_NODE:'1'},windowsHide:true,stdio:['ignore','ignore','pipe','ipc']});
  worker.stderr.on('data',chunk=>{const remaining=3000-stderrBytes;if(chunk.length>remaining)stderrTruncated=true;if(remaining>0){const part=chunk.subarray(0,remaining);stderr.push(part);stderrBytes+=part.length;}});
  const stop=()=>{if(worker.connected===false)return;try{worker.send({type:'stop'},()=>{});}catch{}};
  const cleanup=()=>{clearTimeout(watchdog);signal?.removeEventListener('abort',stop);};signal?.addEventListener('abort',stop,{once:true});const watchdog=setTimeout(()=>{forced=true;terminateTree(worker).catch(()=>{});},timeoutMs+8000);
  worker.on('message',m=>{if(!settled&&!result&&m?.type==='result'&&complete(m.result))result=m.result;});
  worker.on('error',error=>{if(settled)return;settled=true;cleanup();reject(error);});
  // Windows can deliver exit before the buffered IPC result. close follows channel drainage.
  worker.once('close',(code,signalCode)=>{if(settled)return;settled=true;cleanup();resolve(result?{...result,aborted:!!signal?.aborted||!!result.aborted,timedOut:forced||!!result.timedOut}:{exitCode:null,aborted:!!signal?.aborted,timedOut:forced,error:'검사 결과를 받지 못했어요. 명령을 자동으로 다시 실행하지 않았어요.',stdout:'',stderr:stderrBytes?safeError(Buffer.concat(stderr).toString('utf8')):'',stderrTruncated,workerExitCode:code??null,workerSignal:signalCode??null});});
  try{worker.send({type:'run',argv,cwd,timeoutMs},error=>{if(error&&!settled){settled=true;cleanup();terminateTree(worker).catch(()=>{});reject(error);}});if(signal?.aborted)stop();}catch(error){settled=true;cleanup();terminateTree(worker).catch(()=>{});reject(error);}
 });
}
module.exports={safePath,artifact,snapshot,changes,scopeChanges,runApproved,hash};
