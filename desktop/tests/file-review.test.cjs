const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{execFile}=require('node:child_process'),{promisify}=require('node:util');
const exec=promisify(execFile),{LocalRuntime}=require('../local-runtime.cjs'),{validateAction}=require('../security.cjs');
async function fixture(t){const root=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-file-review-'));let value={projects:[],sessions:[],worktrees:[]},revision=0;const r=new LocalRuntime({stateDir:root,providers:async()=>[],store:async(a,p)=>a==='local.state.read'?{value:structuredClone(value),revision}:(assert.equal(p.revision,revision),value=structuredClone(p.value),{revision:++revision})});t.after(async()=>{await r.shutdown();await fs.rm(root,{recursive:true,force:true});});await exec('git',['init','-q',root]);for(const name of ['한글 파일.txt','other.txt','--output=leak'])await fs.writeFile(path.join(root,name),'original\n');await exec('git',['-C',root,'add','--all']);await exec('git',['-C',root,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','fixture']);await r.init();const p=await r.addProject(root);for(const name of ['한글 파일.txt','other.txt','--output=leak'])await fs.writeFile(path.join(root,name),name+' changed\n');return {r,p,root};}
test('one changed file can be reviewed without showing another file or changing the source',async t=>{const f=await fixture(t);const v=await f.r.gitView(f.p.id,f.root,'한글 파일.txt');assert.equal(v.selectedFile,'한글 파일.txt');assert.match(v.diff,/한글 파일.txt changed/);assert.doesNotMatch(v.diff,/other.txt changed/);assert.equal(await fs.readFile(path.join(f.root,'한글 파일.txt'),'utf8'),'한글 파일.txt changed\n');});
test('a review identifies the exact base even when the visible diff is identical',async t=>{
 const f=await fixture(t),file='other.txt';
 const head=async()=>(await exec('git',['-C',f.root,'rev-parse','HEAD'])).stdout.trim();
 const original=await head(),first=await f.r.gitView(f.p.id,f.root,file);
 assert.equal(first.baseCommit,original);
 await exec('git',['-C',f.root,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','new base']);
 const second=await f.r.gitView(f.p.id,f.root,file);
 assert.equal(second.diff,first.diff);
 assert.equal(second.baseCommit,await head());
 assert.notEqual(second.baseCommit,first.baseCommit);
});
test('review refuses a base that changes during the Git read',async t=>{
 const f=await fixture(t),git=f.r.git.bind(f.r);
 let moved=false;
 f.r.git=async(cwd,args,options)=>{
  const result=await git(cwd,args,options);
  if(!moved&&args[0]==='rev-parse'&&args[1]==='--verify'){
   moved=true;
   await exec('git',['-C',f.root,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','concurrent commit']);
  }
  return result;
 };
 await assert.rejects(()=>f.r.gitView(f.p.id,f.root),/비교 기준이 바뀌었어요/);
});
test('binary and oversized changes do not produce an actionable text comparison',async t=>{
 const f=await fixture(t),file='other.txt',target=path.join(f.root,file);
 await fs.writeFile(target,Buffer.from([0,1,2,3]));
 const first=await f.r.gitView(f.p.id,f.root,file);
 await fs.writeFile(target,Buffer.from([0,2,3,4]));
 const second=await f.r.gitView(f.p.id,f.root,file);
 for(const view of [first,second]){assert.match(view.diff,/Binary files/);assert.equal(view.diffLimit,'BINARY');assert.equal(view.diffFingerprint,null);}
 await fs.writeFile(target,'x'.repeat(4*1024*1024+1000)+'\n');
 const large=await f.r.gitView(f.p.id,f.root,file);
 assert.equal(large.git,true);assert.equal(large.selectedFile,file);assert.equal(large.diffLimit,'TOO_LARGE');
 assert.equal(large.diffFingerprint,null);assert.ok(large.diff.length<=500000);
});
test('invalid UTF-8 text cannot enter the follow-up draft as a lossy comparison',async t=>{
 const f=await fixture(t),file='other.txt';
 await fs.writeFile(path.join(f.root,file),Buffer.from([0xfe,0xfd,0x0a]));
 const view=await f.r.gitView(f.p.id,f.root,file);
 assert.equal(view.diffLimit,'INVALID_UTF8');assert.equal(view.diffFingerprint,null);
});
test('optional local history is bounded to the selected project and never changes Git state',async t=>{
 const f=await fixture(t),sub=path.join(f.root,'sub');
 await fs.mkdir(sub);
 await fs.writeFile(path.join(sub,'item.txt'),'inside');
 await exec('git',['-C',f.root,'add','--','sub/item.txt']);
 const commit=message=>exec('git',['-C',f.root,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm',message]);
 await commit('subfolder commit');
 await exec('git',['-C',f.root,'add','--','other.txt']);
 await commit('outside commit');
 const project=await f.r.addProject(sub);
 const status=async()=>(await exec('git',['-C',f.root,'status','--porcelain'])).stdout;
 const before=await status();
 assert.equal((await f.r.gitView(project.id,sub)).history,undefined);
 const view=await f.r.gitView(project.id,sub,undefined,true);
 assert.deepEqual(view.history.map(item=>item.subject),['subfolder commit']);
 assert.match(view.history[0].shortHash,/^[a-f0-9]+$/);
 assert.ok(Number.isFinite(Date.parse(view.history[0].date)));
 assert.equal(await status(),before);
 assert.doesNotThrow(()=>validateAction('local.git',{projectId:project.id,cwd:sub,includeHistory:true}));
 assert.throws(()=>validateAction('local.git',{projectId:project.id,cwd:sub,includeHistory:'true'}));
});
test('a flag-like tracked filename stays a literal path and cannot become a Git option',async t=>{const f=await fixture(t);const v=await f.r.gitView(f.p.id,f.root,'--output=leak');assert.match(v.diff,/--output=leak changed/);await assert.rejects(()=>fs.access(path.join(f.root,'leak')));});
test('invalid paths and unlisted files are refused by IPC and host',async t=>{const f=await fixture(t);for(const file of ['../outside','C:/outside','/outside','a/../other.txt',':(glob)**','.git/config','bad\u0000.txt']){assert.throws(()=>validateAction('local.git',{projectId:f.p.id,cwd:f.root,file}));await assert.rejects(()=>f.r.gitView(f.p.id,f.root,file));}await assert.rejects(()=>f.r.gitView(f.p.id,f.root,'not-changed.txt'));});
test('new untracked files and truncated diffs report their actual limits',async t=>{const f=await fixture(t);await fs.writeFile(path.join(f.root,'new.txt'),'new file');const v=await f.r.gitView(f.p.id,f.root,'new.txt');assert.equal(v.diff,'');assert.equal(v.diffKind,'UNTRACKED');await fs.writeFile(path.join(f.root,'other.txt'),'x'.repeat(600000)+'\n');const large=await f.r.gitView(f.p.id,f.root,'other.txt');assert.equal(large.diffTruncated,true);assert.ok(large.diff.length<=500000);});
test('a registered root replaced by a junction is denied before any Git command',async t=>{
 const f=await fixture(t),original=f.root+'.original',outside=f.root+'.outside';await fs.rename(f.root,original);await fs.mkdir(outside);await fs.writeFile(path.join(outside,'secret.txt'),'do not read');let calls=0;f.r.git=async()=>{calls++;throw Error('Git must not run');};
 try{await fs.symlink(outside,f.root,process.platform==='win32'?'junction':'dir');await assert.rejects(()=>f.r.gitView(f.p.id,f.root,'other.txt'));assert.equal(calls,0);}finally{await fs.unlink(f.root);await fs.rename(original,f.root);await fs.rm(outside,{recursive:true,force:true});}
});

test('subdirectory projects expose only cwd-relative changed files and exact diff targets',async t=>{const f=await fixture(t),sub=path.join(f.root,'sub');await fs.mkdir(path.join(sub,'sub'),{recursive:true});await fs.writeFile(path.join(sub,'item.txt'),'intended original\n');await fs.writeFile(path.join(sub,'sub/item.txt'),'different nested\n');await exec('git',['-C',f.root,'add','sub']);await exec('git',['-C',f.root,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','subdirectory fixture']);await fs.writeFile(path.join(sub,'item.txt'),'intended changed\n');f.r.data.projects.find(p=>p.id===f.p.id).path=sub;const list=await f.r.gitView(f.p.id,sub);assert.deepEqual(list.files.map(v=>v.path),['item.txt']);const view=await f.r.gitView(f.p.id,sub,'item.txt');assert.match(view.diff,/intended changed/);assert.doesNotMatch(view.diff,/different nested/);const d=await f.r.editor.open({projectId:f.p.id,cwd:sub,file:'item.txt'});assert.equal(d.text,'intended changed\n');await assert.rejects(()=>f.r.editor.open({projectId:f.p.id,cwd:sub,file:'sub/item.txt'}));});

test('non-Git projects may show an empty review but cannot issue editor tickets',async t=>{const f=await fixture(t);await fs.rename(path.join(f.root,'.git'),f.root+'.git-metadata');t.after(()=>fs.rm(f.root+'.git-metadata',{recursive:true,force:true}));assert.equal((await f.r.gitView(f.p.id,f.root)).git,false);await assert.rejects(()=>f.r.editor.open({projectId:f.p.id,cwd:f.root,file:'other.txt'}));assert.equal(f.r.editor.tickets.size,0);});
