// Stage current allowlisted Python source beside a copied pinned runtime for isolated native tests.
// No installation, download or source resource replacement.
const fs=require('node:fs/promises'),path=require('node:path');
async function stageEngine(desktop,base){
 const target=path.join(base,'engine');await fs.mkdir(target);
 const python=path.join(target,'python'),backend=path.join(target,'backend');
 await fs.cp(path.join(desktop,'resources/engine/python'),python,{recursive:true,errorOnExist:true,force:false});await fs.mkdir(backend);
 const files=JSON.parse(await fs.readFile(path.join(desktop,'tools/backend-files.json'),'utf8')).files;
 for(const relative of files){
  if(relative.includes('..')||path.isAbsolute(relative))throw Error('Invalid backend allowlist');
  const source=path.resolve(desktop,'..',relative),destination=path.join(backend,relative);if((await fs.lstat(source)).isSymbolicLink())throw Error('Linked source is not a test fixture');
  await fs.mkdir(path.dirname(destination),{recursive:true});await fs.copyFile(source,destination);
 }
 return {python:path.join(python,'python.exe'),backend};
}
module.exports={stageEngine};
