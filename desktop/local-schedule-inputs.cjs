// Only exact, locally selected CSV data can vary. Every execution gets a hash-bound copy.
const fs=require('node:fs/promises'),path=require('node:path'),io=require('./local-verification-io.cjs');
const {readFile}=require('./local-playground.cjs');
const fail=(message='반복할 CSV의 경로·열 구조·자료형을 확인해 주세요. 원본은 변경하지 않았어요.')=>Object.assign(Error(message),{code:'SCHEDULE_ERROR',status:409,scheduleReason:'INPUT_CHANGED'});
const blank={files:[],changed:[],coverage:'COMPLETE'};
function intersects(names,patterns){if(!patterns?.length)return false;const result=io.scopeChanges(blank,{...blank,files:names.map(path=>({path,sha256:'input'}))},patterns);return result.status==='BLOCKED'||result.violations.length!==names.length;}
function paths(values){
 if(!Array.isArray(values)||!values.length||values.length>8||new Set(values.map(v=>String(v).toLowerCase())).size!==values.length)throw fail();
 for(const v of values)if(typeof v!=='string'||v.length>240||!v.endsWith('.csv')||v.split('/').some(n=>!n||n.startsWith('.')||/[\\:*?<>|\x00-\x1f]/.test(n))||path.isAbsolute(v))throw fail();
 return values.slice().sort();
}
async function observe(r,projectId,cwd,values,allowedChanges,grant){
 const names=paths(values),project=r.project(projectId),g=grant||project.workflow;
 // Data input scheduling never runs against the original project directory.
 const view=await r.gitView(projectId,cwd);
 if(!view.git)throw fail('CSV 반복 처리는 Git 프로젝트에서만 사용할 수 있어요. 기본 예약은 계속 사용할 수 있어요.');
 if(view.files.some(v=>!names.includes(v.path)))throw fail('선택한 CSV 외의 변경 사항을 먼저 커밋해 주세요. 원본은 변경하지 않았어요.');
 if(path.resolve(cwd)!==path.resolve(project.path)||intersects(names,allowedChanges)||intersects(names,g.protectedPaths)||g.testArgv.some(a=>names.some(n=>a.replaceAll('\\','/').toLowerCase().includes(n.toLowerCase())||a.toLowerCase().includes(path.basename(n).toLowerCase()))))throw fail();
 const files=[];let size=0;
 for(const name of names){const file=await io.safePath(cwd,name),value=await readFile(file,2*1024*1024);size+=value.bytes.length;if(!value.bytes.length||size>8*1024*1024)throw fail();files.push({path:name,sha256:value.hash,bytes:value.bytes.length,data:value.bytes});}
 const schemas=await r.store('local.csv.inspect',{files:files.map(v=>({name:path.basename(v.path),data:v.data.toString('base64')}))});
 if(!Array.isArray(schemas.files)||schemas.files.length!==files.length)throw fail();
 for(let i=0;i<files.length;i++){if(schemas.files[i].sha256!==files[i].sha256||!/^[a-f0-9]{64}$/.test(schemas.files[i].schemaHash))throw fail();files[i].schemaHash=schemas.files[i].schemaHash;}
 await unchanged(cwd,files);
 return {policy:{version:1,files:files.map(({path,schemaHash})=>({path,schemaHash}))},files};
}
async function unchanged(cwd,files){for(const v of files){const now=await readFile(await io.safePath(cwd,v.path),2*1024*1024);if(now.hash!==v.sha256||now.bytes.length!==v.bytes)throw fail();}}
async function seed(r,p,cwd){
 const binding=p.workflow?.schedule;if(!binding?.inputFiles)return;
 const root=r.project(p.projectId).path;
 if(!p.git||path.resolve(cwd)===path.resolve(root)||!r.data.worktrees.some(t=>t.projectId===p.projectId&&t.status==='READY'&&path.resolve(t.path)===path.resolve(cwd))||!(await r.worktreeList(p.projectId)).some(t=>t.managed&&t.status==='READY'&&path.resolve(t.path)===path.resolve(cwd)))throw fail();
 await unchanged(root,binding.inputFiles);
 for(const v of binding.inputFiles){
  const source=await readFile(await io.safePath(root,v.path),2*1024*1024);if(source.hash!==v.sha256)throw fail();
  const target=await io.safePath(cwd,v.path);await fs.mkdir(path.dirname(target),{recursive:true});
  // Verify existing checkout targets, including hard links, before any write.
  try{await readFile(target,2*1024*1024);}catch(e){if(e.code!=='ENOENT')throw e;}
  const staged=path.join(path.dirname(target),'.schedule-'+require('node:crypto').randomUUID()+'.tmp');
  try{const handle=await fs.open(staged,'wx',0o600);try{await handle.writeFile(source.bytes);await handle.sync();}finally{await handle.close();}await io.safePath(cwd,v.path);await fs.rename(staged,target);}finally{await fs.unlink(staged).catch(e=>{if(e.code!=='ENOENT')throw e;});}
 }
 await unchanged(root,binding.inputFiles);await unchanged(cwd,binding.inputFiles);
}
module.exports={paths,observe,unchanged,seed,fail};
