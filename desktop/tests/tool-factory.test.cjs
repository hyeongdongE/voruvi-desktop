const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{createHash}=require('node:crypto');
const {FactoryHost}=require('../local-tool-factory.cjs'),{validateFactoryAction}=require('../tool-factory-policy.cjs');
test('retained factory validation rejects paths, generated code, malformed mappings, unapproved changes and sparse payloads',()=>{
 assert.doesNotThrow(()=>validateFactoryAction('factory.analyze',{text:'CSV 합치고 중복 제거해줘'}));
 for(const [action,p]of [['factory.pick',{paths:['C:/secret']}],['factory.preview',{inputs:['secret']}],['factory.preview',{selectionIds:['../secret']}],['factory.confirm',{token:'a'.repeat(32),requestId:'x',approved:false}],['factory.restore',{toolId:'a'.repeat(32),version:1,target:1,requestId:'x',approved:true,command:'whoami'}],['factory.preview',{selectionIds:new Array(10000000)}],['factory.preview',{selectionIds:['x'],mappings:[{amount:()=>3}]}],['factory.output',{runId:'a'.repeat(32)}]])assert.throws(()=>validateFactoryAction(action,p),action);
});
test('native factory tickets are scoped, expire and recheck changed originals before confirmation',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-ax-')),file=path.join(dir,'a.csv');await fs.writeFile(file,'a,b\n1,2');
 let current=0,commits=0;const host=new FactoryHost({now:()=>current,store:async(action,p)=>{
  if(action==='factory.inspect')return {files:p.inputs.map(x=>({name:x.name,headers:['a','b'],rows:1,types:{a:'number',b:'number'}}))};
  if(action==='factory.preview')return {token:'b'.repeat(32)};
  if(action==='factory.confirm'){commits++;return {id:'c'.repeat(32)};}
 }});
 try{const pick=await host.pick([file]);const ids=pick.files.map(f=>f.id);
  await assert.rejects(host.preview({text:'CSV 합치기',selectionIds:['not-selected']}));
  const p=await host.preview({text:'CSV 합치기',selectionIds:ids});await fs.writeFile(file,'a,b\n9,2');
  await assert.rejects(host.confirm({token:p.token,requestId:'x',approved:true}),/바뀌|변경/);assert.equal(commits,0);
  current=600001;await assert.rejects(host.preview({text:'CSV 합치기',selectionIds:ids}));
 }finally{await host.close();await fs.rm(dir,{recursive:true,force:true});}
});
test('new-file save never overwrites originals, links or an existing destination',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-ax-save-')),file=path.join(dir,'original.csv'),bytes=Buffer.from('a\r\n1\r\n');await fs.writeFile(file,'original');
 const host=new FactoryHost({store:async()=>({data:bytes.toString('base64'),sha256:createHash('sha256').update(bytes).digest('hex')})});
 try{await assert.rejects(host.save('a'.repeat(32),{filePath:file}),{code:'EEXIST'});assert.equal(await fs.readFile(file,'utf8'),'original');
  const saved=path.join(dir,'output.csv');assert.equal((await host.save('a'.repeat(32),{filePath:saved})).saved,true);assert.deepEqual(await fs.readFile(saved),bytes);
  assert.deepEqual((await fs.readdir(dir)).sort(),['original.csv','output.csv']);
 }finally{await host.close();await fs.rm(dir,{recursive:true,force:true});}
});
test('native input rejects hardlinks and absent files; close waits for in-flight work',async()=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-ax-links-')),file=path.join(dir,'a.csv'),link=path.join(dir,'copy.csv');await fs.writeFile(file,'a\n1');await fs.link(file,link);
 const host=new FactoryHost({store:async()=>({files:[]})});
 try{await assert.rejects(host.pick([file]),/연결/);await assert.rejects(host.pick([path.join(dir,'absent.csv')]));
  let release;const pending=host.serial(()=>new Promise(r=>release=r));await new Promise(r=>setImmediate(r));await assert.rejects(host.pick([file]),/기다려/);let ended=false;const closing=host.close().then(()=>ended=true);await new Promise(r=>setImmediate(r));assert.equal(ended,false);release();await pending;await closing;assert.equal(ended,true);await assert.rejects(host.pick([file]),/종료/);
 }finally{await host.close();await fs.rm(dir,{recursive:true,force:true});}
});
test('durable receipt survives a new native host while an unknown request still needs a fresh file capability',async()=>{
 let commits=0;const result={id:'c'.repeat(32),state:'COMPLETED'},store=async(action,p)=>{
  if(action==='factory.receipt')return p.requestId==='finished'?{found:true,result}:{found:false};
  if(action==='factory.confirm')commits++;
 };
 const host=new FactoryHost({store});
 assert.deepEqual(await host.confirm({token:'a'.repeat(32),requestId:'finished',approved:true}),result);
 await assert.rejects(host.confirm({token:'a'.repeat(32),requestId:'unknown',approved:true}),/미리보기/);
 assert.equal(commits,0);await host.close();
});
