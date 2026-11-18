const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {EngineClient}=require('../engine-client.cjs');
test('personal engine module is an explicit allowlist and default stays unchanged',()=>{
 assert.throws(()=>new EngineClient({backendModule:'arbitrary.module'}),/module|모듈/);
 assert.equal(new EngineClient({}).options.backendModule,'desktop_engine');
 assert.equal(new EngineClient({backendModule:'personal_tools'}).options.backendModule,'personal_tools');
});
test('actual private stdio engine creates and restores a local tool without any Provider',async()=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-personal-'));
 const runtime=path.join(root,'python');await fs.cp(path.resolve(__dirname,'../resources/engine/python'),runtime,{recursive:true});await fs.writeFile(path.join(runtime,'python313._pth'),'python313.zip\n.\n'+path.resolve(__dirname,'../..')+'\n');
 const start=async()=>{const c=new EngineClient({python:path.join(runtime,'python.exe'),backend:path.resolve(__dirname,'../..'),stateDir:path.join(root,'data'),backendModule:'personal_tools'});await c.start();return c;};
 let c;try{c=await start();const ask=async(method,params={})=>{const r=await c.invoke(method,params);assert.equal(r.ok,true,JSON.stringify(r));return r.data;};
 const p=await ask('import.preview',{name:'test.csv',data:Buffer.from('name,count\nbook,2').toString('base64')});
 const t=await ask('import.create',{token:p.token,title:'내 도구',opId:'create'});assert.equal((await ask('tool.query',{toolId:t.id})).total,1);
 const bad=await c.invoke('shell.execute',{command:'whoami'});assert.equal(bad.ok,false);assert.equal(bad.error.code,'UNSUPPORTED_ACTION');
 await c.stop();c=await start();const r=await c.invoke('tool.list',{});assert.equal(r.ok,true);assert.equal(r.data[0].id,t.id);
 }finally{await c?.stop();await fs.rm(root,{recursive:true,force:true});}
});
