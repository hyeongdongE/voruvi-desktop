const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {inspectRecovery}=require('../recovery-storage.cjs');
async function fixture(t){const root=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-recovery-'));t.after(()=>fs.rm(root,{recursive:true,force:true}));return path.join(root,'profile');}
test('recovery inspection does not create a profile or expose paths or content',async t=>{
 const root=await fixture(t),result=await inspectRecovery(root);assert.equal(result.editor.count,0);assert.equal(result.connections.count,0);assert.equal(result.destructive,false);assert.doesNotMatch(JSON.stringify(result),/voruvi-recovery-|profile|SECRET/);await assert.rejects(fs.stat(root),{code:'ENOENT'});
});
test('only recovery copies and archived descriptors are counted and original bytes remain unchanged',async t=>{
 const root=await fixture(t);await fs.mkdir(path.join(root,'editor-recovery'),{recursive:true});await fs.mkdir(root+'.execution');
 const file=path.join(root,'editor-recovery','a.bak');await fs.writeFile(file,'SECRET');await fs.writeFile(path.join(root,'editor-recovery','a.tmp'),'12');await fs.writeFile(path.join(root,'editor-recovery','ignore.json'),'ignored');await fs.writeFile(path.join(root+'.execution','stale-a.json'),'123');await fs.writeFile(path.join(root+'.execution','endpoint.json'),'not archived');
 const result=await inspectRecovery(root);assert.equal(result.editor.count,2);assert.equal(result.editor.bytes,8);assert.equal(result.connections.count,1);assert.equal(result.connections.bytes,3);assert.equal(await fs.readFile(file,'utf8'),'SECRET');assert.doesNotMatch(JSON.stringify(result),/SECRET|a\.bak|endpoint|ignore/);
});
test('linked recovery storage is refused without traversing or changing the target',async t=>{
 const root=await fixture(t),outside=path.join(path.dirname(root),'outside');await fs.mkdir(root);await fs.mkdir(outside);await fs.writeFile(path.join(outside,'private.bak'),'PRIVATE');await fs.symlink(outside,path.join(root,'editor-recovery'),process.platform==='win32'?'junction':'dir');const result=await inspectRecovery(root);assert.equal(result.editor.status,'UNAVAILABLE');assert.equal(result.editor.count,null);assert.equal(await fs.readFile(path.join(outside,'private.bak'),'utf8'),'PRIVATE');
});
test('bounded inspection reports a lower bound and never follows nested folders',async t=>{
 const root=await fixture(t);await fs.mkdir(path.join(root,'editor-recovery','nested'),{recursive:true});await fs.writeFile(path.join(root,'editor-recovery','nested','hidden.bak'),'PRIVATE');for(let i=0;i<4;i++)await fs.writeFile(path.join(root,'editor-recovery',i+'.bak'),'x');const result=await inspectRecovery(root,{entryLimit:2});assert.equal(result.editor.status,'LIMITED');assert.ok(result.editor.count<=2);assert.equal(result.editor.exact,false);
});
test('renderer storage action accepts no paths or destructive options',()=>{
 const {validateAction}=require('../security.cjs');assert.doesNotThrow(()=>validateAction('local.storage.inspect',{}));for(const payload of [{path:'C:/private'},{delete:true},{olderThan:1}])assert.throws(()=>validateAction('local.storage.inspect',payload));
});
test('a child disappearing during inspection is unknown, not an empty recovery directory',async t=>{
 const root=await fixture(t);await fs.mkdir(path.join(root,'editor-recovery'),{recursive:true});await fs.writeFile(path.join(root,'editor-recovery','racing.bak'),'PRIVATE');
 const original=fs.lstat;t.after(()=>{fs.lstat=original;});fs.lstat=async file=>{if(String(file).endsWith('racing.bak'))throw Object.assign(Error('gone'),{code:'ENOENT'});return original(file);};
 const result=await inspectRecovery(root);assert.equal(result.editor.status,'UNAVAILABLE');assert.equal(result.editor.count,null);assert.equal(result.editor.exact,false);
});
