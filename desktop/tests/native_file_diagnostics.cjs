// Actual Windows staged engine. Fixed synthetic fault injection, no product hook.
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict'),vm=require('node:vm');
const {spawn}=require('node:child_process');
const {RuntimeHost}=require('../lifecycle.cjs');
const python=process.env.AI_SUPERVISOR_DIAG_PYTHON,backend=process.env.AI_SUPERVISOR_DIAG_BACKEND,out=process.env.AI_SUPERVISOR_DIAG_OUTPUT;
if(process.platform!=='win32'||!python||!backend||!out)throw Error('Explicit actual Windows staged runtime/backend/output required');
const fault=String.raw`
import contextlib,ctypes,io,json,sys
from pathlib import Path
from desktop_engine.service import DesktopEngine
from knowledge.bootstrap import initialize
root=Path(sys.argv[1]);engine=DesktopEngine(root);target=engine.vault/'wiki/index.md'
k=ctypes.WinDLL('kernel32',use_last_error=True);k.GetFileAttributesW.argtypes=[ctypes.c_wchar_p];k.GetFileAttributesW.restype=ctypes.c_ulong;k.SetFileAttributesW.argtypes=[ctypes.c_wchar_p,ctypes.c_ulong]
original=k.GetFileAttributesW(str(target));assert original!=0xffffffff;assert k.SetFileAttributesW(str(target),original|1)
try:
    try:initialize(engine.repository,engine.vault,db_path=engine.gateway.ledger.path,gateway=engine.gateway)
    except PermissionError as error:
        assert error.winerror==5
        print(json.dumps({'ready':False}),flush=True)
    else:raise AssertionError('Synthetic denial missing')
finally:assert k.SetFileAttributesW(str(target),original)
`;
(async()=>{
 await fs.mkdir(out,{recursive:true});const profile=await fs.mkdtemp(path.join(out,'synthetic-profile-'));let engine,host;const records=[],writes=[];
 try{
  const module={exports:{}};
  vm.runInNewContext(await fs.readFile(path.join(__dirname,'../engine-client.cjs'),'utf8'),{module,exports:module.exports,process,Buffer,setTimeout,clearTimeout,require:name=>name==='node:child_process'?{spawn:(executable,args,options)=>spawn(executable,['-I','-B','-c',fault,profile],options)}:require(name)});
  host=new RuntimeHost({createEngine:()=>engine=new module.exports.EngineClient({python,backend,stateDir:profile}),record:event=>{records.push(event);const write=fs.appendFile(path.join(out,'native-diagnostic.jsonl'),JSON.stringify(event)+'\n');writes.push(write);return write;}});
  await assert.rejects(()=>host.start(),e=>e.code==='ENGINE_PROFILE_UNAVAILABLE');await engine.stop();await Promise.all(writes);
  const recorded=records.filter(x=>x.stage==='filesystem.replace');assert.equal(recorded.length,1);const d=recorded[0].diagnostic;assert.equal(d.error.winerror,5);assert.equal(d.target.readonly,true);assert.equal(d.source.exists,true);assert.equal(d.handle_occupancy,'UNKNOWN');assert.equal(d.metadata_proves_failure_instant,false);assert.equal(recorded[0].run_id,host.snapshot().run_id);assert.equal(recorded[0].attempt,1);assert.equal(d.process.token_role,'PRIMARY');assert.equal(d.process.elevated,false);assert.equal(d.process.integrity,'MEDIUM');assert.equal(d.acl.scope,'DACL_POST_FAILURE_ONLY');
  const disk=await fs.readFile(path.join(out,'native-diagnostic.jsonl'),'utf8');assert.ok(disk.includes(d.operation_id));for(const privateValue of [profile,process.env.USERPROFILE,'aicp_operator','csrf_token'])if(privateValue)assert.ok(!disk.includes(privateValue));assert.ok(!(await fs.readdir(path.join(profile,'knowledge-vault/wiki'))).some(x=>/^\.index\.md\..*\.tmp$/.test(x)));
  await fs.writeFile(path.join(out,'native-relay.json'),JSON.stringify({scope:'ACTUAL_WINDOWS_STAGED_ENGINE_NOT_INSTALLED',status:'PASS',real_denial:5,original_startup_failure_preserved:true,diagnostic:d,run_id:host.snapshot().run_id,private_values_absent:true,provider_live_calls:0,root_cause:'NOT_PROVEN'},null,2));
  const {EngineClient}=require('../engine-client.cjs');const normalRecords=[];host=new RuntimeHost({createEngine:()=>engine=new EngineClient({python,backend,stateDir:profile}),record:e=>normalRecords.push(e)});await host.start();const status=await host.invoke('app.status',{});assert.equal(status.ok,true);assert.equal(status.data.engine.platform,'nt');assert.equal(normalRecords.filter(e=>e.diagnostic).length,0);await host.stop();
  console.log(JSON.stringify({native_failure_relay:'PASS',normal_native_startup:'PASS',privacy:'PASS',retries_added:0,installer_tested:false}));
 }finally{await engine?.stop().catch(()=>{});}
})().catch(error=>{console.error(JSON.stringify({status:'FAIL',type:error.name,code:error.code||null}));process.exitCode=1;});
