const test=require('node:test'),assert=require('node:assert/strict'),lock=require('../package-lock.json'),pkg=require('../package.json');
test('unsigned QA packaging is explicit and the signed release command fails closed without a publisher',()=>{
 const {spawnSync}=require('node:child_process'),path=require('node:path');
 assert.equal(pkg.scripts.dist,'node tools/windows-release.cjs');
 assert.match(pkg.scripts['dist:qa'],/electron-builder --win nsis --publish never/);
 const result=spawnSync(process.execPath,[path.resolve(__dirname,'../tools/windows-release.cjs')],{encoding:'utf8',env:{...process.env,VORUVI_WINDOWS_SIGNING_THUMBPRINT:''}});
 assert.equal(result.status,1);
 assert.match(result.stderr,/VORUVI_WINDOWS_SIGNING_THUMBPRINT/);
 assert.doesNotMatch(result.stdout,/electron-builder/);
 assert.equal(pkg.dependencies['@anthropic-ai/claude-agent-sdk'],undefined);
});
test('signed candidates reject any change to the approved app or embedded engine',()=>{
 const fs=require('node:fs'),os=require('node:os'),path=require('node:path');
 const {createHash}=require('node:crypto');
 const {verifyQaPayload,engineHash}=require('../tools/windows-release.cjs');
 const resources=fs.mkdtempSync(path.join(os.tmpdir(),'voruvi-signed-payload-'));
 const digest=value=>createHash('sha256').update(value).digest('hex');
 const asar=path.join(resources,'app.asar'),engine=path.join(resources,'engine');
 const manifest=path.join(engine,'manifest.json'),python=path.join(engine,'python','python.exe');
 try{
  fs.mkdirSync(path.dirname(python),{recursive:true});
  fs.writeFileSync(asar,'tested app');
  fs.writeFileSync(manifest,'tested manifest');
  fs.writeFileSync(python,'tested executable');
  const approved={asar:digest('tested app'),engine:engineHash(engine)};
  assert.doesNotThrow(()=>verifyQaPayload(resources,approved));
  assert.throws(()=>verifyQaPayload(resources,{...approved,engine:''}),/approved QA engine hash/);
  fs.writeFileSync(python,'different executable');
  assert.throws(()=>verifyQaPayload(resources,approved),/approved QA engine hash/);
  fs.rmSync(python);
  assert.throws(()=>verifyQaPayload(resources,approved),/approved QA engine hash/);
  fs.writeFileSync(python,'tested executable');
  fs.writeFileSync(manifest,'different manifest');
  assert.throws(()=>verifyQaPayload(resources,approved),/approved QA engine hash/);
  fs.writeFileSync(asar,'different app');
  assert.throws(()=>verifyQaPayload(resources,approved),/approved QA asar hash/);
 }finally{fs.rmSync(resources,{recursive:true,force:true});}
});
test('app release versions match the lock root without relabeling dependency tarballs',()=>{
 assert.equal(lock.version,pkg.version);assert.equal(lock.packages[''].version,pkg.version);
 const mismatch=[];
 for(const [name,item]of Object.entries(lock.packages))if(name&&typeof item.resolved==='string'&&item.resolved.startsWith('https://registry.npmjs.org/')){
  const filename=decodeURIComponent(new URL(item.resolved).pathname.split('/').at(-1));
  if(!filename.endsWith('-'+item.version+'.tgz'))mismatch.push({name,version:item.version,filename});
 }
 assert.deepEqual(mismatch,[],'Dependency metadata must describe its resolved package, not the app release');
});
