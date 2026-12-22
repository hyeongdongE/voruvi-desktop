'use strict';
const {execFile}=require('node:child_process');
const fs=require('node:fs/promises');
const path=require('node:path');
const {createHash}=require('node:crypto');
const ref='refs/heads/voruvi/team-v1';
const hash=value=>createHash('sha256').update(value).digest('hex');
function check(ok,message='팀 데이터 형식을 확인하세요.'){
 if(!ok)throw Object.assign(new Error(message),{code:'TEAM_ROOM',status:409});
}
// Never check out the collaboration branch or touch the developer's index.
function git(cwd,args,input,limit=1024*1024){
 const env={...process.env,GIT_TERMINAL_PROMPT:'0',GIT_OPTIONAL_LOCKS:'0',GIT_NO_REPLACE_OBJECTS:'1',
  GIT_AUTHOR_NAME:'Voruvi Team',GIT_AUTHOR_EMAIL:'team@voruvi.invalid',GIT_COMMITTER_NAME:'Voruvi Team',GIT_COMMITTER_EMAIL:'team@voruvi.invalid'};
 for(const k of ['GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR'])delete env[k];
 return new Promise((resolve,reject)=>{
  const child=execFile('git',['-c','core.hooksPath='+ (process.platform==='win32'?'NUL':'/dev/null'),
   '-c','core.fsmonitor=false','-c','protocol.ext.allow=never','-c','protocol.file.allow=user',
   '--no-pager','--literal-pathspecs',...args],{cwd,env,windowsHide:true,timeout:25000,maxBuffer:limit,encoding:'utf8'},(err,out)=>{
    if(err)reject(Object.assign(Error('Git 작업 실패 · 저장소, origin 접근 권한과 최신 팀 기록을 확인하세요.'),{code:'TEAM_GIT',status:409}));
    else resolve(out);
   });
  child.stdin.on('error',()=>{});child.stdin.end(input);
 });
}
async function repository(cwd){
 const root=await fs.realpath(cwd);
 check(path.resolve(cwd)===root&&path.resolve((await git(root,['rev-parse','--show-toplevel'])).trim())===root,'Git 저장소의 최상위 폴더를 선택하세요.');
}
async function destination(cwd){
 await repository(cwd);
 const url=(await git(cwd,['remote','get-url','origin'])).trim();
 const push=(await git(cwd,['remote','get-url','--push','--all','origin'])).trim();
 check(url===push&&!/[\r\n]/.test(url)&&(/^(https:\/\/[^/@\s]+\/|ssh:\/\/|git@[\w.-]+:)/i.test(url)||path.isAbsolute(url)),
  'origin 읽기 및 쓰기 주소가 같은 Git 저장소를 사용하세요. 주소에 인증 정보를 넣지 마세요.');
 return {id:hash(url),label:url.replace(/^(ssh:\/\/)[^/]*@/,'$1').split(/[?#]/)[0]};
}
async function fetchRoom(cwd,remote,previous){
 check((await destination(cwd)).id===remote,'origin이 변경되었습니다. 동기화를 중단했습니다.');
 const local='refs/voruvi/rooms/'+remote;
 await git(cwd,['fetch','--no-tags','--no-write-fetch-head','--no-recurse-submodules','origin',ref+':'+local]);
 const head=(await git(cwd,['rev-parse','--verify',local+'^{commit}'])).trim();
 if(previous&&head!==previous)await git(cwd,['merge-base','--is-ancestor',previous,head]);
 const raw=await git(cwd,['cat-file','blob',head+':team.json'],undefined,512*1024);
 try{return {head,doc:JSON.parse(raw)};}catch{check(false);}
}
async function publish(cwd,remote,parent,doc){
 check((await destination(cwd)).id===remote,'origin이 변경되었습니다. 전송을 중단했습니다.');
 const data=JSON.stringify(doc);
 check(Buffer.byteLength(data)<480*1024,'팀 기록이 용량을 초과했습니다.');
 const blob=(await git(cwd,['hash-object','-w','--stdin'],data)).trim();
 const tree=(await git(cwd,['mktree'],'100644 blob '+blob+'\tteam.json\n')).trim();
 const head=(await git(cwd,['commit-tree',tree,...(parent?['-p',parent]:[]),'-m','Update Voruvi team snapshot'])).trim();
 // A concurrent publication always wins over a stale editor. Never update a different ref.
 await git(cwd,['-c','push.followTags=false','-c','remote.origin.mirror=false','push','--no-verify','--recurse-submodules=no',
  '--force-with-lease='+ref+':'+(parent||''),'origin',head+':'+ref]);
 return head;
}
function fileName(file){
 check(typeof file==='string'&&file.length<=250&&/^[\p{L}\p{N}_@. /+-]+$/u.test(file)&&
  file.split('/').every(part=>part.trim()&&!/^(\.|\.\.|\.git|\.env.*)$/i.test(part)),'저장소 기준 파일 경로를 입력하세요. 경로 구분자는 / 입니다.');
 return file;
}
async function snapshot(cwd){
 await repository(cwd);
 const head=(await git(cwd,['rev-parse','--verify','HEAD^{commit}'])).trim();
 const dirty=!!(await git(cwd,['status','--porcelain=v1','--untracked-files=normal','--ignore-submodules=none'])).trim();
 return {head,dirty};
}
async function inspect(cwd,task){
 const {head,dirty}=await snapshot(cwd);
 check(!dirty,'현재 변경을 커밋한 뒤 검사하세요. 검사는 HEAD의 파일을 사용합니다.');
 const rows=[];
 for(const line of task.checks.split('\n').filter(Boolean)){
  const [file,op,...rest]=line.split('|'),literal=rest.join('|').trim();
  fileName(file.trim());
  check(['+','-'].includes(op?.trim())&&literal,'검사 형식은 경로 | + 또는 - | 문자열 입니다.');
  let pass=false,reason='MISSING';
  try{
   const spec=head+':'+file.trim();
   const content=await git(cwd,['cat-file','blob',spec],undefined,512*1024);
   check(!content.includes('\0'));pass=content.includes(literal)===(op.trim()==='+');reason=pass?'MATCH':'MISMATCH';
  }catch{reason='UNREADABLE';}
  rows.push({line,pass,reason});
 }
 // Read only tracked blobs at the inspected commit. Retain declaration names, never source bodies.
 const symbols=[],missing=[];
 for(const file of task.files){
  try{
   const content=await git(cwd,['cat-file','blob',head+':'+file],undefined,512*1024);
   if(content.includes('\0'))continue;
   const re=/^\s*(?:(?:export|default|public|private|protected|static|async|final|abstract)\s+)*(?:function|class|interface|def|fn|func|const|let|var|type|enum|record|struct|void|boolean|int|String)\s+([\w$]{2,80})\b/;
   for(const [i,line] of content.split('\n').entries()){
    const name=line.match(re)?.[1];
    if(name&&symbols.length<20)symbols.push({file,name,line:i+1});
   }
  }catch{missing.push(file);}
 }
 const history=(await git(cwd,['log','-5','--format=%h %s','--name-only',head,'--',...task.files])).trim().slice(0,2800);
 const end=await snapshot(cwd);
 check(!end.dirty&&end.head===head,'검사 중 코드가 변경되었습니다.');
 return {head,rows,history,symbols,missing,at:new Date().toISOString()};
}
module.exports={git,hash,check,fileName,destination,fetchRoom,publish,snapshot,inspect};
