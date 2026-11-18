// Derived local presentation only. Gateway/SQLite remain authoritative.
const fs=require('node:fs/promises'),path=require('node:path'),{createHash,randomUUID}=require('node:crypto');
const hash=value=>createHash('sha256').update(String(value)).digest('hex').slice(0,24);
const label=value=>String(value||'').replace(/[\r\n\[\]|<>]/g,' ').slice(0,200);
const filenameTitle=value=>{let title=Array.from(String(value||'').normalize('NFC').replace(/[\x00-\x1f<>:"/\\|?*\[\]#^]/g,' ').replace(/\s+/g,' ').replace(/^[ .]+|[ .]+$/g,'')).slice(0,80).join('').replace(/[ .]+$/g,'')||'제목 없는 지식';if(/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(title)||title.toLowerCase()==='knowledge map')title='지식 '+title;return title;};
const exportsPending=new Map();
async function exportVault(stateDir,project,items){
 const key=path.resolve(stateDir)+'/'+hash(project.id),previous=exportsPending.get(key)||Promise.resolve();
 const pending=previous.catch(()=>{}).then(()=>projectVault(stateDir,project,items));exportsPending.set(key,pending);
 try{return await pending;}finally{if(exportsPending.get(key)===pending)exportsPending.delete(key);}
}
async function projectVault(stateDir,project,items){
 const root=path.join(stateDir,'obsidian-knowledge'),folder=path.join(root,hash(project.id));
 await fs.mkdir(folder,{recursive:true});
 // Refuse links: exporting knowledge must never follow a replaced managed directory.
 for(const dir of [root,folder])if((await fs.lstat(dir)).isSymbolicLink())throw Error('지식 폴더 연결을 확인해 주세요.');
 // A crash can leave both links from an atomic no-clobber publication.
 for(const file of await fs.readdir(folder)){const match=/^\.voruvi-(.+\.md)-[a-f0-9-]{36}\.tmp$/.exec(file);if(!match)continue;try{const temporary=path.join(folder,file),target=path.join(folder,match[1]),a=await fs.lstat(temporary),b=await fs.lstat(target);if(a.isFile()&&b.isFile()&&!a.isSymbolicLink()&&!b.isSymbolicLink()&&a.dev===b.dev&&a.ino===b.ino){const text=await fs.readFile(target,'utf8');if(text.startsWith('---\nvoruvi_map: true\n')||/^---\nvoruvi_id: [^\n]+\nvoruvi_projection: true\n/.test(text))await fs.unlink(temporary);}}catch(error){if(error.code!=='ENOENT')throw error;}}
 async function write(name,text){const target=path.join(folder,name),temporary=path.join(folder,'.voruvi-'+name+'-'+randomUUID()+'.tmp');try{await fs.writeFile(temporary,text,{flag:'wx'});await fs.link(temporary,target);}finally{await fs.unlink(temporary).catch(error=>{if(error.code!=='ENOENT')throw error;});}}
 const config=path.join(folder,'.obsidian');await fs.mkdir(config,{recursive:true});if((await fs.lstat(config)).isSymbolicLink())throw Error('Obsidian 설정 경로를 확인해 주세요.');
 async function historyDirectory(){const history=path.join(config,'voruvi-history');await fs.mkdir(history,{recursive:true});if((await fs.lstat(history)).isSymbolicLink())throw Error('지식 이력 경로를 확인해 주세요.');return history;}
 const manifest=path.join(config,'voruvi-projection.json');let saved=[],savedMap;try{const stat=await fs.lstat(manifest);if(stat.isSymbolicLink()||!stat.isFile()||stat.nlink!==1)throw Error('지식 색인 경로를 확인해 주세요.');const value=JSON.parse(await fs.readFile(manifest,'utf8'));saved=Array.isArray(value.notes)?value.notes:[];if(typeof value.map==='string'&&path.basename(value.map)===value.map&&value.map.endsWith('.md'))savedMap=value.map;}catch(error){if(error instanceof SyntaxError)await fs.rename(manifest,path.join(await historyDirectory(),'manifest-'+randomUUID()+'.json'));else if(error.code!=='ENOENT')throw error;}
 const owned=new Map(),occupied=new Set(['knowledge map.md']);
 for(const file of await fs.readdir(folder)){occupied.add(file.normalize('NFC').toLowerCase());if(!file.endsWith('.md')||file==='Knowledge Map.md')continue;const target=path.join(folder,file),stat=await fs.lstat(target);if(!stat.isFile()||stat.isSymbolicLink()||stat.nlink!==1)continue;const text=await fs.readFile(target,'utf8');let id;try{id=JSON.parse(text.match(/^---\r?\nvoruvi_id: ([^\r\n]+)\r?\n/)?.[1]||'null');}catch{}if(typeof id==='string'&&(file==='note-'+hash(id)+'.md'||/^---\r?\nvoruvi_id: [^\r\n]+\r?\nvoruvi_projection: true\r?\n/.test(text)||saved.some(n=>n.id===id&&n.file===file)))owned.set(file,{id,text});}
 const sorted=[...items].sort((a,b)=>String(a.candidateId).localeCompare(String(b.candidateId)));if(new Set(sorted.map(i=>i.candidateId)).size!==sorted.length)throw Error('중복된 지식 ID를 확인해 주세요.');
 let mapName=savedMap||'Knowledge Map.md',mapText=null,mapIndex=1;
 for(;;){try{const target=path.join(folder,mapName),stat=await fs.lstat(target);if(stat.isFile()&&!stat.isSymbolicLink()&&stat.nlink===1){const text=await fs.readFile(target,'utf8');if(mapName===savedMap||text.startsWith('---\nvoruvi_map: true\n')||text.startsWith('# '+label(project.name)+' · 내 지식\n\nVoruvi의 로컬 지식 지도입니다.')){mapText=text;break;}}}catch(error){if(error.code==='ENOENT')break;throw error;}mapName='Voruvi Knowledge Map'+(mapIndex===1?'':' ('+mapIndex+')')+'.md';mapIndex++;}
 occupied.add(mapName.toLowerCase());
 const selected=new Set(),notes=[],links=[],outputs=[];
 for(const file of owned.keys())occupied.delete(file.normalize('NFC').toLowerCase());
 for(const item of sorted){const base=filenameTitle(item.title);let name=base+'.md',index=2;
  while(selected.has(name.toLowerCase())||name.toLowerCase()===mapName.toLowerCase()||occupied.has(name.toLowerCase()))name=base+' ('+(index++)+').md';
  selected.add(name.toLowerCase());notes.push({id:item.candidateId,file:name,title:item.title});links.push(`- [[${name.slice(0,-3)}|${label(item.title)}]]`);
  const content=`---\nvoruvi_id: ${JSON.stringify(item.candidateId)}\nvoruvi_projection: true\ntitle: ${JSON.stringify(item.title||'')}\nstatus: ${JSON.stringify(item.knowledgeStatus||item.lifecycle||'UNKNOWN')}\nrevision: ${JSON.stringify(item.revisionHash||'UNKNOWN')}\n---\n# ${label(item.title)}\n\n[[${mapName.slice(0,-3)}]]\n\n${item.content||''}\n\n## 출처\n\n${JSON.stringify(item.sources||[],null,2)}\n`;
  outputs.push({name,content});
 }
 // Move the live file atomically: edits made after our initial read are preserved too.
 async function archiveLive(file){const history=await historyDirectory();const target=path.join(folder,file),stat=await fs.lstat(target);if(!stat.isFile()||stat.isSymbolicLink()||stat.nlink!==1)throw Error('지식 원본 경로를 확인해 주세요.');await fs.rename(target,path.join(history,randomUUID()+'.md'));}
 const unchanged=new Set();
 for(const [file,note]of owned){const output=outputs.find(o=>o.name===file);if(output?.content===note.text)unchanged.add(file);else await archiveLive(file);}
 for(const output of outputs)if(!unchanged.has(output.name))await write(output.name,output.content,true);
 const nextMap=`---\nvoruvi_map: true\n---\n# ${label(project.name)} · 내 지식\n\nVoruvi의 로컬 지식 지도입니다. 원본과 검증 기록은 Voruvi에서 관리합니다.\n\n${links.join('\n')||'아직 저장된 지식이 없어요.'}\n`;
 if(mapText!==nextMap){if(mapText!==null)await archiveLive(mapName);await write(mapName,nextMap,true);}
 const temporary=path.join(config,'voruvi-projection-'+randomUUID()+'.tmp');try{await fs.writeFile(temporary,JSON.stringify({version:1,map:mapName,notes},null,2),{flag:'wx'});await fs.rename(temporary,manifest);}finally{await fs.unlink(temporary).catch(error=>{if(error.code!=='ENOENT')throw error;});}
 try{await fs.writeFile(path.join(config,'workspace.json'),JSON.stringify({main:{id:'voruvi-main',type:'split',children:[{id:'voruvi-tabs',type:'tabs',children:[{id:'voruvi-graph',type:'leaf',state:{type:'graph',state:{},icon:'lucide-git-fork',title:'Graph view'}}]}]},active:'voruvi-graph'}),{flag:'wx'});}catch(error){if(error.code!=='EEXIST')throw error;}
 return {path:folder,uri:'obsidian://open?vault='+encodeURIComponent(folder),count:items.length};
}
module.exports={exportVault};
