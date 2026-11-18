const test=require('node:test'),assert=require('node:assert/strict'),lock=require('../package-lock.json'),pkg=require('../package.json');
test('app release versions match the lock root without relabeling dependency tarballs',()=>{
 assert.equal(lock.version,pkg.version);assert.equal(lock.packages[''].version,pkg.version);
 const mismatch=[];
 for(const [name,item]of Object.entries(lock.packages))if(name&&typeof item.resolved==='string'&&item.resolved.startsWith('https://registry.npmjs.org/')){
  const filename=decodeURIComponent(new URL(item.resolved).pathname.split('/').at(-1));
  if(!filename.endsWith('-'+item.version+'.tgz'))mismatch.push({name,version:item.version,filename});
 }
 assert.deepEqual(mismatch,[],'Dependency metadata must describe its resolved package, not the app release');
});
