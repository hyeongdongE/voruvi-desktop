// Explicit, bounded metadata inspection only. No file content reads or deletion.
const fs=require('node:fs/promises'),path=require('node:path');
const same=(a,b)=>process.platform==='win32'?a.toLowerCase()===b.toLowerCase():a===b;
async function inspectFolder(folder,accept,limit){
 const unavailable=()=>({status:'UNAVAILABLE',count:null,bytes:null,exact:false});
 let observed=false;
 try{
  const before=await fs.lstat(folder);
  observed=true;
  if(!before.isDirectory()||before.isSymbolicLink()||!same(await fs.realpath(folder),path.resolve(folder)))return unavailable();
  let count=0,bytes=0,seen=0,exact=true;
  const dir=await fs.opendir(folder);
  for await(const entry of dir){
   if(++seen>limit){exact=false;break;}
   if(!entry.isFile()||!accept(entry.name))continue;
   const stat=await fs.lstat(path.join(folder,entry.name));
   if(!stat.isFile()||stat.isSymbolicLink()||stat.nlink!==1)return unavailable();
   count++;bytes+=stat.size;
  }
  const after=await fs.lstat(folder);
  if(before.dev!==after.dev||before.ino!==after.ino||after.isSymbolicLink()||!same(await fs.realpath(folder),path.resolve(folder)))return unavailable();
  return {status:exact?'AVAILABLE':'LIMITED',count,bytes,exact};
 }catch(error){return !observed&&error.code==='ENOENT'?{status:'ABSENT',count:0,bytes:0,exact:true}:unavailable();}
}
async function inspectRecovery(stateDir,{entryLimit=4096}={}){
 if(!path.isAbsolute(stateDir)||!Number.isSafeInteger(entryLimit)||entryLimit<1||entryLimit>4096)throw Error('Invalid recovery inspection');
 return {editor:await inspectFolder(path.join(stateDir,'editor-recovery'),name=>/\.(?:bak|tmp)$/.test(name),entryLimit),connections:await inspectFolder(stateDir+'.execution',name=>/^stale-[\w-]+\.json$/.test(name),entryLimit),destructive:false};
}
module.exports={inspectRecovery};
