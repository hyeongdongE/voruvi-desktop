// Per-operation Provider options, never global configuration or synthetic approvals.
const path=require('node:path');
const levels=['MANUAL','PROJECT_AUTO','FULL_ACCESS'];
function supported(provider,version){const v=String(version||'').match(/^(\d+)\.(\d+)\.(\d+)/);if(!v)return ['MANUAL'];const [major,minor]=v.slice(1).map(Number);return provider==='codex'&&(major>0||minor>=163)||provider==='claude'&&(major>2||major===2&&minor>=1)?levels:['MANUAL'];}
function request(provider,level='MANUAL',cwd,confirmed=false){
 if(!['codex','claude'].includes(provider)||!levels.includes(level))throw Error('지원하지 않는 실행 권한입니다.');
 if(level!=='MANUAL'&&confirmed!==true)throw Error('이번 작업의 프로젝트 범위와 실행 권한을 명시적으로 확인해 주세요.');
 if(!path.isAbsolute(cwd))throw Error('권한을 적용할 작업 폴더를 확인하세요.');
 return {requested:level,provider,cwd:path.resolve(cwd),scope:'RUN',confirmed:confirmed===true,status:'REQUESTED',effective:null,coverage:provider==='claude'&&level==='PROJECT_AUTO'?'PARTIAL':'PROVIDER_DEFINED',ended:false};
}
function codex(value,platform=process.platform){const p=request('codex',value?.requested||'MANUAL',value.cwd,value.confirmed),full=p.requested==='FULL_ACCESS',project=p.requested==='PROJECT_AUTO',approvalPolicy=full?'never':project?'on-request':'untrusted',sandbox=full?'danger-full-access':'workspace-write';
 const policy=full?{type:'dangerFullAccess'}:project?{type:'workspaceWrite',writableRoots:[p.cwd],networkAccess:false,excludeTmpdirEnvVar:true,excludeSlashTmp:true}:{type:'workspaceWrite'};
 return {thread:{approvalPolicy,sandbox,...(project?{config:{...(platform==='win32'?{'windows.sandbox':'mxc'}:{}),'sandbox_workspace_write.writable_roots':[p.cwd],'sandbox_workspace_write.network_access':false,'sandbox_workspace_write.exclude_tmpdir_env_var':true,'sandbox_workspace_write.exclude_slash_tmp':true}}:{})},turn:{approvalPolicy,sandboxPolicy:policy}};
}
function claude(value){const p=request('claude',value?.requested||'MANUAL',value.cwd,value.confirmed);return {permissionMode:({MANUAL:'default',PROJECT_AUTO:'acceptEdits',FULL_ACCESS:'bypassPermissions'})[p.requested],...(p.requested==='FULL_ACCESS'?{allowDangerouslySkipPermissions:true}:{})};}
function codexReport(value,response){const effective={approvalPolicy:response.approvalPolicy??'UNKNOWN',sandbox:response.sandbox??'UNKNOWN'},expected=codex(value),actual=effective.sandbox?.type;
 let status=effective.approvalPolicy==='UNKNOWN'||effective.sandbox==='UNKNOWN'?'UNKNOWN':effective.approvalPolicy!==expected.thread.approvalPolicy||actual!==expected.turn.sandboxPolicy.type?'MISMATCH':'APPLIED';
 if(status==='APPLIED'&&value.requested==='PROJECT_AUTO'){
  const s=effective.sandbox,roots=s.writableRoots||[],same=(a,b)=>process.platform==='win32'?path.resolve(a).toLowerCase()===path.resolve(b).toLowerCase():path.resolve(a)===path.resolve(b);
  if(s.networkAccess!==false||s.excludeTmpdirEnvVar!==true||s.excludeSlashTmp!==true||roots.some(r=>!same(r,value.cwd)))status='MISMATCH';
 }
 return {kind:'permission',effective,status};
}
module.exports={levels,supported,request,codex,claude,codexReport};
