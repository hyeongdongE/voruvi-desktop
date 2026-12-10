// Bounded plain-text editor. Never executes file contents or sends them to a model.
const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID,createHash}=require('node:crypto'),{spawn}=require('node:child_process'),{reviewPath}=require('./local-file-review.cjs');
const MAX=1024*1024,hash=b=>createHash('sha256').update(b).digest('hex'),key=p=>path.resolve(p).toLowerCase();
const fail=(code,message)=>Object.assign(Error(message),{code,status:409});
function validFile(file){reviewPath(file);if(file.replaceAll('\\','/').split('/').some(p=>/[. ]$/.test(p)))throw fail('EDITOR_PATH','변경 목록에서 현재 텍스트 파일을 선택해 주세요.');}
function preserveFormat(original,text){if(original.charCodeAt(0)!==0xfeff&&text.charCodeAt(0)===0xfeff)throw fail('EDITOR_FORMAT','붙여 넣은 내용이 파일 형식을 바꿔요. 외부 편집기에서 확인해 주세요.');const bare=original.replaceAll('\r\n','');if(bare.includes('\r')||original.includes('\r\n')&&bare.includes('\n')||text.replaceAll('\r\n','').includes('\r'))throw fail('EDITOR_FORMAT','줄바꿈 형식이 섞인 파일이에요. 원본을 유지하려면 외부 편집기에서 수정해 주세요.');let value=text.replaceAll('\r\n','\n');if(original.charCodeAt(0)===0xfeff&&value.charCodeAt(0)!==0xfeff)value='\ufeff'+value;if(original.includes('\r\n'))value=value.replaceAll('\n','\r\n');if(Buffer.byteLength(value)>MAX)throw fail('EDITOR_TYPE','1 MB 이하의 일반 UTF-8 텍스트 파일을 열어 주세요.');return value;}
async function read(root,file){validFile(file);const target=path.resolve(root,file);if(!target.toLowerCase().startsWith(path.resolve(root).toLowerCase()+path.sep))throw fail('EDITOR_PATH','변경 목록에서 현재 텍스트 파일을 선택해 주세요.');let cursor=path.parse(target).root;for(const part of path.relative(cursor,target).split(path.sep)){cursor=path.join(cursor,part);const s=await fs.lstat(cursor);if(s.isSymbolicLink())throw fail('EDITOR_PATH','연결된 경로는 편집할 수 없어요.');}const s=await fs.lstat(target);if(!s.isFile()||s.nlink!==1||s.size>MAX)throw fail('EDITOR_TYPE','1 MB 이하의 일반 UTF-8 텍스트 파일을 열어 주세요.');const handle=await fs.open(target,'r');try{const stat=await handle.stat(),buffer=Buffer.alloc(MAX+1),{bytesRead}=await handle.read(buffer,0,buffer.length,0),bytes=buffer.subarray(0,bytesRead);if(stat.ino!==s.ino||stat.dev!==s.dev||bytes.length>MAX||bytes.includes(0)||[stat.dev,stat.ino,stat.birthtimeMs,stat.mtimeMs,stat.size].join(':')!==[s.dev,s.ino,s.birthtimeMs,s.mtimeMs,s.size].join(':')||[...(await Promise.all([handle.stat(),fs.lstat(target)]))].some(v=>v.size!==bytes.length||v.ino!==s.ino||v.mtimeMs!==s.mtimeMs))throw fail('EDITOR_CONFLICT','파일이 바뀌었어요. 다시 열고 저장해 주세요.');let text;try{text=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(bytes);}catch{throw fail('EDITOR_TYPE','1 MB 이하의 일반 UTF-8 텍스트 파일을 열어 주세요.');}return {target,text,sha256:hash(bytes),identity:[s.dev,s.ino,s.birthtimeMs,s.mtimeMs,s.size].join(':')};}finally{await handle.close();}}
// Fixed native implementation, not a shell assembled from user text. ReplaceFile
// preserves target ACLs; never ignore metadata/ACL errors and never fall back to rename.
const script=String.raw`
$ErrorActionPreference='Stop'
try {
 $stage='PREPARING'; $detail='INPUT'
 $q=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))|ConvertFrom-Json
 $sha=[Security.Cryptography.SHA256]::Create()
 function Digest($p){([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($p)))).Replace('-','').ToLowerInvariant()}
 # Only the OS-added SE_DACL_AUTO_INHERITED marker is tolerated on a regular
 # file after replacement. Preserve ACE order, masks, SIDs, ACE flags, and
 # DACL protection/auto-inherit-request flags exactly. No other transition.
 function SameFileDacl($original,$actual){
  if($original -ceq $actual){return $true}
  if($original -cmatch '^D:((?:P|AR)*)(\(.+)$'){
   return $actual -ceq ('D:'+$Matches[1]+'AI'+$Matches[2])
  }
  return $false
 }
 function NoLinks($p){$at=[IO.Path]::GetFullPath($p);while($at){if(([IO.File]::GetAttributes($at)-band [IO.FileAttributes]::ReparsePoint)-ne 0){throw 'LINK'};$next=[IO.Path]::GetDirectoryName($at);if($next-eq $at){break};$at=$next}}
 NoLinks $q.source
 if((Digest $q.source)-ne $q.sha256){throw 'CONFLICT'}
 $access=[Security.AccessControl.AccessControlSections]::Access
 $detail='READ_ACL'
 $security=[IO.File]::GetAccessControl($q.source,$access)
 $acl=$security.GetSecurityDescriptorSddlForm($access)
 $detail='CREATE_TEMP'
 $empty=[IO.File]::Open($q.temporary,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None);$empty.Dispose()
 $allowed=@([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544')
 $detail='CHECK_TEMP_ACL'
 $tempAcl=[IO.File]::GetAccessControl($q.temporary)
 foreach($rule in $tempAcl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])){if($rule.AccessControlType-eq 'Allow' -and $allowed-notcontains $rule.IdentityReference.Value){throw 'PRIVATE_TEMP'}}
 $bytes=[Convert]::FromBase64String($q.content)
 $detail='WRITE_TEMP'
 $stream=[IO.File]::Open($q.temporary,[IO.FileMode]::Open,[IO.FileAccess]::Write,[IO.FileShare]::None)
 try{$stream.Write($bytes,0,$bytes.Length);$stream.Flush($true)}finally{$stream.Dispose()}
 NoLinks $q.source
 if((Digest $q.source)-ne $q.sha256){throw 'CONFLICT'}
 if([IO.File]::GetAccessControl($q.source,$access).GetSecurityDescriptorSddlForm($access)-ne $acl){throw 'ACL'}
 $stage='REPLACING'; $detail='REPLACE_FILE'
 [IO.File]::Replace($q.temporary,$q.source,$q.backup,$false)
 $stage='REPLACED'; $detail='RESTORE_ACL'
 # ReplaceFile preserves the original DACL. Reapplying an already identical
 # descriptor can re-evaluate inherited rules and change ACL control flags.
 # Restore only if the DACL differs beyond the narrowly defined OS marker.
 # The same strict permission check is mandatory after any restoration.
 if(-not (SameFileDacl $acl ([IO.File]::GetAccessControl($q.source,$access).GetSecurityDescriptorSddlForm($access)))){
  $restored=[Security.AccessControl.FileSecurity]::new();$restored.SetSecurityDescriptorSddlForm($acl,$access)
  [IO.File]::SetAccessControl($q.source,$restored)
 }
 $detail='VERIFY_BACKUP'
 if((Digest $q.backup)-ne $q.sha256){throw 'CONFLICT_AFTER_REPLACE'}
 $detail='VERIFY_ACL'
 if(-not (SameFileDacl $acl ([IO.File]::GetAccessControl($q.source,$access).GetSecurityDescriptorSddlForm($access)))){throw 'ACL_AFTER_REPLACE'}
 [Console]::Out.Write('SAVED')
}catch{[Console]::Error.Write(('VORUVI_EDITOR_DIAG {0} {1} {2}' -f $stage,$detail,$_.Exception.HResult));if($_.Exception.Message-eq 'CONFLICT_AFTER_REPLACE'){[Console]::Out.Write('CONFLICT_SAVED')}elseif($stage-eq 'PREPARING' -and [IO.File]::Exists($q.temporary)){[Console]::Out.Write('DRAFT_RETAINED')}elseif($stage-eq 'PREPARING'){[Console]::Out.Write('NOT_SAVED')}else{[Console]::Out.Write('UNCONFIRMED')};exit 1}
`;
function replace(q,onStopping){if(process.platform!=='win32')throw fail('EDITOR_PLATFORM','이 운영체제에서는 파일 저장을 검증하지 않았어요.');return new Promise((resolve,reject)=>{const executable=path.join(process.env.SystemRoot||'C:\\Windows','System32/WindowsPowerShell/v1.0/powershell.exe'),c=spawn(executable,['-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',Buffer.from(script,'utf16le').toString('base64')],{windowsHide:true,stdio:['pipe','pipe','pipe']});let output='',diagnostic='',settled=false;const timer=setTimeout(()=>{onStopping?.();try{c.kill();}catch{}},15000),finish=(ok,exitCode=null)=>{if(settled)return;settled=true;clearTimeout(timer);if(ok)return resolve();const code=output==='CONFLICT_SAVED'?'EDITOR_CONFLICT_SAVED':output==='DRAFT_RETAINED'?'EDITOR_DRAFT_RETAINED':output==='NOT_SAVED'?'EDITOR_NOT_SAVED':'EDITOR_SAVE_UNCONFIRMED';const message=code==='EDITOR_CONFLICT_SAVED'?'저장 도중 외부에서 파일이 바뀌었어요. 현재 파일에는 작성한 내용이 있을 수 있고 외부 변경본은 이곳에 보관했어요: '+q.backup:code==='EDITOR_DRAFT_RETAINED'?'저장하지 못했어요. 작성한 내용은 유지했어요. 임시 사본은 일부만 기록됐을 수 있어요: '+q.temporary:code==='EDITOR_NOT_SAVED'?'파일을 저장하지 못했어요. 작성한 내용은 유지했어요. 현재 파일과 접근 권한을 확인해 주세요.':'저장 결과를 확인하지 못했어요. 재시도 전에 현재 파일과 임시·복구 사본을 확인해 주세요: '+q.temporary+' | '+q.backup;const detail=diagnostic.match(/VORUVI_EDITOR_DIAG (PREPARING|REPLACING|REPLACED) ([A-Z_]+) (-?\d+)/);reject(fail(code,message+' [native exit='+exitCode+' stdout='+output.length+' saved='+output.includes('SAVED')+' unconfirmed='+output.includes('UNCONFIRMED')+' stderr='+diagnostic.length+(detail?' '+detail.slice(1).join(' '):'')+']'));};c.on('error',()=>{if(!c.pid)finish(false);});c.stdout.on('data',b=>{output+=b.toString();if(output.length>100)c.kill();});c.stderr.on('data',b=>{if(diagnostic.length<8192)diagnostic+=b.toString().slice(0,8192-diagnostic.length);});c.stdin.on('error',()=>{});c.on('close',code=>finish(code===0&&output==='SAVED',code));c.stdin.end(Buffer.from(JSON.stringify(q),'utf8').toString('base64'));});}
class LocalEditor{
 constructor(runtime){this.r=runtime;this.tickets=new Map();}
 async open(p){await this.r.gitView(p.projectId,p.cwd,p.file);const project=this.r.project(p.projectId),cwd=p.cwd||project.path,record=await read(cwd,p.file);for(const [id,t] of this.tickets)if(t.used||t.expires<Date.now()||t.projectId===p.projectId&&t.cwd===cwd&&t.file===p.file)this.tickets.delete(id);while(this.tickets.size>=20)this.tickets.delete(this.tickets.keys().next().value);const ticketId=randomUUID();this.tickets.set(ticketId,{...p,cwd,...record,expires:Date.now()+30*60000});return {ticketId,projectId:p.projectId,cwd,file:p.file,text:record.text,sha256:record.sha256};}
 async save({ticketId,text}){const t=this.tickets.get(ticketId),r=this.r;if(!t||t.used||t.expires<Date.now())throw fail('EDITOR_STALE','현재 파일을 다시 열고 저장해 주세요.');if(typeof text!=='string'||Buffer.byteLength(text)>MAX||text.includes('\0'))throw fail('EDITOR_TYPE','1 MB 이하의 일반 UTF-8 텍스트 파일을 열어 주세요.');const cwdKey=key(t.cwd);if(r.closed||r.storageError||r.upgradeQuiescing||r.workspaceEdits.has(cwdKey)||r.removing.has(cwdKey)||[...r.active.keys()].some(id=>key(r.session(id).cwd)===cwdKey)||r.data.sessions.some(s=>s.previousProcessAlive&&key(s.cwd)===cwdKey)||r.composition.verifier.busyWorkspace(t.cwd))throw fail('EDITOR_BUSY','같은 작업 공간의 실행과 검사가 끝난 뒤 저장해 주세요.');r.workspaceEdits.add(cwdKey);let outcome;try{await r.gitView(t.projectId,t.cwd,t.file);const current=await read(t.cwd,t.file);if(current.sha256!==t.sha256||current.identity!==t.identity)throw fail('EDITOR_CONFLICT','파일이 바뀌었어요. 작성한 내용은 유지했어요. 다시 열고 확인해 주세요.');text=preserveFormat(current.text,text);const recovery=path.join(r.stateDir,'editor-recovery'),roots=[t.cwd,...(r.data.projects||[]).map(p=>p.path),...(r.data.worktrees||[]).map(t=>t.path)].filter(Boolean);if(roots.some(root=>key(recovery)===key(root)||key(recovery).startsWith(key(root)+path.sep)))throw fail('EDITOR_RECOVERY','복구 저장소가 프로젝트 밖에 있어야 파일을 저장할 수 있어요.');await fs.mkdir(r.stateDir,{recursive:true});await require('./execution-service.cjs').preparePrivateDirectory(recovery);if((await fs.stat(recovery)).dev!==(await fs.stat(path.dirname(t.target))).dev)throw fail('EDITOR_RECOVERY','파일과 앱 복구 저장소가 같은 드라이브에 있을 때만 안전한 저장을 지원해요.');t.used=true;const id=randomUUID(),temporary=path.join(recovery,id+'.tmp'),backup=path.join(recovery,id+'.bak');await replace({source:t.target,temporary,backup,sha256:t.sha256,content:Buffer.from(text,'utf8').toString('base64')},()=>{r.editorStopPending=true;r.broadcast?.();});outcome={saved:true,backup,file:t.file,freshness:'CHECKED'};}finally{try{await r.composition.verifier.refresh();}catch{if(outcome)outcome.freshness='UNAVAILABLE';const v=r.composition.verifier,issues=r.data.plans.flatMap(p=>p.tasks.filter(t=>t.sessionId&&key(r.session(t.sessionId).cwd)===cwdKey).map(t=>({planId:p.id,taskId:t.id,phase:'ERROR',reason:'파일은 저장했지만 현재 검증 상태를 새로 확인하지 못했어요.'})));v.setSourceIssues([...(v.freshness?.issues||[]),...issues]);}finally{r.editorStopPending=false;r.workspaceEdits.delete(cwdKey);r.composition.verifier.wake();r.broadcast?.();}}return outcome;}
}
module.exports={LocalEditor,validFile,MAX};
