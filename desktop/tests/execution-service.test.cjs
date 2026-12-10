const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {EventEmitter}=require('node:events');
const {ExecutionServer,ExecutionClient}=require('../execution-service.cjs');
async function setup(t){
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-service-')),dir=path.join(root,'service');let calls=0;
 const server=new ExecutionServer({directory:dir,build:'test-build',dispatch:async(action,payload)=>{calls++;if(action==='slow')await new Promise(r=>setTimeout(r,80));return {action,payload,calls};}});
 await server.listen();t.after(async()=>{await server.close();await fs.rm(root,{recursive:true,force:true});});
 const client=new ExecutionClient({directory:dir,build:'test-build'});t.after(()=>client.disconnect());await client.connect();return {server,client,dir,calls:()=>calls};
}
test('authenticated local host reconnect keeps the execution owner and state',async t=>{
 const f=await setup(t);assert.equal((await f.client.invoke('read',{a:1})).calls,1);f.client.disconnect();
 const reopened=new ExecutionClient({directory:f.dir,build:'test-build'});t.after(()=>reopened.disconnect());await reopened.connect();assert.equal((await reopened.invoke('read',{})).calls,2);assert.equal(reopened.instance,f.client.instance);
});
test('wrong secret and incompatible build fail before dispatch',async t=>{
 const f=await setup(t),descriptor=await f.client.descriptor();
 const wrong=new ExecutionClient({directory:f.dir,build:'test-build',readDescriptor:async()=>({...descriptor,secret:'a'.repeat(64)})});t.after(()=>wrong.disconnect());await assert.rejects(()=>wrong.connect());
 const old=new ExecutionClient({directory:f.dir,build:'old-build'});t.after(()=>old.disconnect());await assert.rejects(()=>old.connect());assert.equal(f.calls(),0);
});
test('a second execution owner cannot acquire the same profile',async t=>{
 const f=await setup(t),second=new ExecutionServer({directory:f.dir,build:'test-build',dispatch:async()=>{throw Error('never');}});await assert.rejects(()=>second.listen());assert.equal((await f.client.invoke('read',{})).calls,1);
});
test('disconnect during a mutation reports unknown and never replays on reconnect',async t=>{
 const f=await setup(t),pending=f.client.invoke('slow',{});await new Promise(r=>setTimeout(r,20));f.client.disconnect();await assert.rejects(()=>pending,e=>e.code==='EXECUTION_OUTCOME_UNKNOWN');await f.client.connect();await new Promise(r=>setTimeout(r,100));assert.equal(f.calls(),1);await f.client.invoke('read',{});assert.equal(f.calls(),2);
});
test('duplicate transport sequence is refused without executing it twice',async t=>{
 const f=await setup(t);await f.client.invoke('read',{});f.client.sequence=0;await assert.rejects(()=>f.client.invoke('read',{}),e=>e.code==='EXECUTION_REPLAY');assert.equal(f.calls(),1);
});
test('request identity deduplicates in-flight and completed mutations across reconnect',async t=>{
 const f=await setup(t),requestId='b'.repeat(32);const a=f.client.invoke('slow',{value:1},{requestId}),b=f.client.invoke('slow',{value:1},{requestId});assert.deepEqual(await a,await b);assert.equal(f.calls(),1);
 f.client.disconnect();await f.client.connect();assert.equal((await f.client.invoke('slow',{value:1},{requestId})).calls,1);assert.equal(f.calls(),1);await assert.rejects(()=>f.client.invoke('slow',{value:2},{requestId}),e=>e.code==='EXECUTION_REQUEST_CONFLICT');
});
test('untrusted endpoint files and links never become control channels',async t=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-bad-service-'));t.after(()=>fs.rm(dir,{recursive:true,force:true}));await fs.writeFile(path.join(dir,'endpoint.json'),JSON.stringify({protocol:1,pid:process.pid,pipe:'https://invalid.example',secret:'a'.repeat(64),instance:'b'.repeat(32),build:'test-build'}));
 const client=new ExecutionClient({directory:dir,build:'test-build'});await assert.rejects(()=>client.connect());
});
test('oversized requests fail locally without dispatch',async t=>{
 const f=await setup(t);await assert.rejects(()=>f.client.invoke('read',{text:'x'.repeat(33*1024*1024)}));assert.equal(f.calls(),0);
});
test('an old connection close or response cannot interrupt a newer connection',async t=>{
 const f=await setup(t),old=f.client.socket,emit=old.emit,delayed=[];old.emit=function(name,...args){if(name==='close'){delayed.push(()=>emit.call(old,name,...args));return true;}return emit.call(old,name,...args);};
 f.client.disconnect();await f.client.connect();const pending=f.client.invoke('slow',{});for(const deliver of delayed)deliver();emit.call(old,'data',Buffer.from(JSON.stringify({type:'response',sequence:f.client.sequence,ok:true,data:'STALE'})+'\n'));const result=await pending;assert.equal(result.action,'slow');assert.equal(f.client.connected,true);
});
test('fresh UI clients do not exhaust host authentication after 64 lifetimes',async t=>{
 const f=await setup(t),d=await f.client.descriptor();f.client.disconnect();
 for(let i=0;i<70;i++){const c=new ExecutionClient({directory:f.dir,build:'test-build',readDescriptor:async()=>d});await c.connect();assert.ok(c.connected);c.disconnect();await new Promise(r=>setImmediate(r));}
 assert.ok(f.server.clients.size<4);
});
test('pre-existing broad Windows directory is refused without changing its permissions',async t=>{
 const {privatePath}=require('../execution-service.cjs'),root=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-unsafe-acl-'));t.after(()=>fs.rm(root,{recursive:true,force:true}));
 if(process.platform==='win32'){
  const {promisify}=require('node:util'),{execFile}=require('node:child_process'),exec=promisify(execFile);const sddl=async()=>{const r=await exec('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe',['-NoProfile','-Command','$d=Get-Item -LiteralPath $env:ACL_TEST_PATH; $d.GetAccessControl().Sddl'],{env:{...process.env,ACL_TEST_PATH:root},windowsHide:true});return r.stdout;};
  // The fixture is empty and disposable. Set an explicit broad read ACE so the
  // assertion does not depend on the runner's inherited TEMP ACL.
  await exec('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe',['-NoProfile','-NonInteractive','-Command',"$ErrorActionPreference='Stop'; $d=Get-Item -LiteralPath $env:ACL_TEST_PATH; if(@($d.EnumerateFileSystemInfos()).Count -ne 0){throw 'Fixture must be empty'}; $a=$d.GetAccessControl(); $r=[Security.AccessControl.FileSystemAccessRule]::new([Security.Principal.SecurityIdentifier]::new('S-1-1-0'),[Security.AccessControl.FileSystemRights]::ReadAndExecute,[Security.AccessControl.AccessControlType]::Allow); $a.AddAccessRule($r); $d.SetAccessControl($a)"],{env:{...process.env,ACL_TEST_PATH:root},windowsHide:true});
  const before=await sddl();assert.match(before,/\(A;[^;]*;[^;]*;;;WD\)/,'fixture must contain the broad read ACE');await assert.rejects(()=>privatePath(root),e=>e.code==='EXECUTION_UNSAFE_PROFILE');assert.equal(await sddl(),before);
 }else{await fs.chmod(root,0o755);await assert.rejects(()=>privatePath(root));}
});
test('hard-linked endpoint is rejected and the original remains intact',async t=>{
 const f=await setup(t),file=path.join(f.dir,'endpoint.json'),copy=path.join(f.dir,'endpoint-copy.json');const before=await fs.readFile(file);await fs.link(file,copy);await assert.rejects(()=>f.client.descriptor(),e=>e.code==='EXECUTION_BAD_ENDPOINT');assert.deepEqual(await fs.readFile(copy),before);await fs.unlink(copy);
});
test('junction or symlink service directory never becomes an endpoint',async t=>{
 const f=await setup(t),link=path.join(path.dirname(f.dir),'linked-service');await fs.symlink(f.dir,link,process.platform==='win32'?'junction':'dir');const c=new ExecutionClient({directory:link,build:'test-build'});await assert.rejects(()=>c.connect(),e=>e.code==='EXECUTION_UNSAFE_PROFILE');await fs.unlink(link);
});
test('a copied endpoint cannot attach another profile to the original host',async t=>{
 const f=await setup(t),d=await f.client.descriptor(),other=path.join(path.dirname(f.dir),'other');const c=new ExecutionClient({directory:other,build:'test-build',readDescriptor:async()=>d});await assert.rejects(()=>c.connect(),e=>e.code==='EXECUTION_PROFILE_MISMATCH');assert.equal(f.calls(),0);
});
test('unauthenticated oversized input is dropped before dispatch',async t=>{
 const f=await setup(t),d=await f.client.descriptor(),net=require('node:net');await new Promise((resolve,reject)=>{const s=net.createConnection(d.pipe,()=>s.write('x'.repeat(9000)));s.resume();s.on('error',()=>{});s.on('close',resolve);setTimeout(()=>{s.destroy();reject(Error('unauthenticated socket not closed'));},2000).unref();});assert.equal(f.calls(),0);
});
test('concurrent shutdown calls close the endpoint once without losing confirmation',async t=>{const f=await setup(t);await Promise.all([f.server.close(),f.server.close(),f.server.close()]);await assert.rejects(()=>fs.access(path.join(f.dir,'endpoint.json')));});
test('maintenance authentication cannot invoke work or receive private snapshots',async t=>{const f=await setup(t),c=new ExecutionClient({directory:f.dir,build:'test-build',purpose:'MAINTENANCE'});t.after(()=>c.disconnect());await c.connect();let snapshots=0;c.on('changed',()=>snapshots++);await assert.rejects(()=>c.invoke('local.session.send',{}),e=>e.code==='EXECUTION_MAINTENANCE_ONLY');assert.equal((await c.invoke('service.upgrade.inspect',{})).action,'service.upgrade.inspect');await assert.rejects(()=>f.client.invoke('service.upgrade.inspect',{}),e=>e.code==='EXECUTION_MAINTENANCE_ONLY');f.server.broadcast({secret:'not part of maintenance'});await new Promise(r=>setTimeout(r,30));assert.equal(snapshots,0);assert.equal(f.calls(),1);});

test('full write history still admits idempotent stop without evicting mutations',async t=>{const f=await setup(t);for(let i=0;i<4096;i++)f.server.requests.set(i.toString(16).padStart(32,'0'),{hash:'synthetic-old',result:{ok:true,data:{old:true}}});const before=[...f.server.requests.keys()];const [a,b]=await Promise.all([f.client.invoke('service.stop',{}),f.client.invoke('service.stop',{})]);assert.equal(a.action,'service.stop');assert.equal(b.action,'service.stop');assert.equal(f.calls(),1);await assert.rejects(()=>f.client.invoke('local.session.send',{}),e=>e.code==='EXECUTION_REQUEST_CAPACITY');assert.deepEqual([...f.server.requests.keys()],before);});

test('capacity cannot bypass maintenance authentication or admit ordinary work through service names',async t=>{const f=await setup(t);for(let i=0;i<4096;i++)f.server.requests.set(String(i),{hash:'old'});const c=new ExecutionClient({directory:f.dir,build:'test-build',purpose:'MAINTENANCE'});t.after(()=>c.disconnect());await c.connect();await assert.rejects(()=>f.client.invoke('service.upgrade.stopIdle',{}),e=>e.code==='EXECUTION_MAINTENANCE_ONLY');await assert.rejects(()=>c.invoke('service.stop',{}),e=>e.code==='EXECUTION_MAINTENANCE_ONLY');await assert.rejects(()=>f.client.invoke('service.arbitrary',{}),e=>e.code==='EXECUTION_REQUEST_CAPACITY');const r=await c.invoke('service.upgrade.stopIdle',{expectedInstance:'a'.repeat(32),expectedRevision:1});assert.equal(r.action,'service.upgrade.stopIdle');assert.equal(f.calls(),1);});
