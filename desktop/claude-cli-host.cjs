const {spawn,execFile}=require('node:child_process'),{promisify}=require('node:util'),{randomUUID}=require('node:crypto');
const exec=promisify(execFile),permissions=require('./local-permissions.cjs'),previews=require('./local-approval.cjs'),diagnostics=require('./local-diagnostics.cjs'),{claudeUsage}=require('./local-usage.cjs');
async function authenticate(binary){try{const result=await exec(binary,['auth','status','--json'],{windowsHide:true,timeout:15000,maxBuffer:65536});return require('./local-provider-policy.cjs').authentication('claude',result.stdout);}catch{return {authenticated:false};}}
function supportedVersion(version){const v=String(version||'').match(/^(\d+)\.(\d+)\.(\d+)/);if(!v)return false;const [major,minor,patch]=v.slice(1).map(Number);return major>2||major===2&&(minor>1||minor===1&&patch>=207);}
async function startClaudeCLI(config,emit,approval,team,{authenticate:auth=authenticate,version=async binary=>{const result=await exec(binary,['--version'],{windowsHide:true,timeout:15000,maxBuffer:65536});return (result.stdout.match(/\d+\.\d+\.\d+/)||[])[0];},launch=spawn,initializationTimeoutMs=60000}={}){
 const {safeError,claudeFrame,terminateTree}=require('./local-providers.cjs');
 if(!(await auth(config.binary))?.authenticated)throw Object.assign(Error('Claude Code에 먼저 로그인해 주세요.'),{code:'PROVIDER_LOGIN_REQUIRED'});
 if(!supportedVersion(await version(config.binary)))throw Object.assign(Error('Claude Code를 2.1.207 이상으로 업데이트해 주세요. 안전한 승인 연결에 필요한 버전이에요.'),{code:'PROVIDER_UPDATE_REQUIRED'});
 const permission=permissions.request('claude',config.permission?.requested||'MANUAL',config.cwd,config.permission?.confirmed),options=permissions.claude(permission);
 let child,finished=false,resultReceived=false,stopping=false,initialized=false,sessionId=config.providerSessionId,cliVersion,streamed=false,buffer='',stderr='',startupTimer,closePromise;
 let resolveDone;const done=new Promise(resolve=>{resolveDone=resolve;});
 const bridge=await require('./claude-cli-mcp.cjs').createBridge({active:()=>initialized&&!finished&&!stopping,
  coordinate:config.collaboration&&typeof team==='function'?team:null,
  permission:async({tool_name:tool,input},signal)=>{
   const answer=await approval({requestId:randomUUID(),title:tool,detail:safeError(JSON.stringify(['Write','Edit'].includes(tool)?{file_path:input.file_path}:input)),preview:previews.claude(tool,input,config.cwd)},signal);
   return answer?.allow&&!signal.aborted&&!finished&&!stopping?{behavior:'allow'}:{behavior:'deny',message:'The user declined or this execution ended.'};
  }});
 const finish=event=>{if(finished)return;finished=true;clearTimeout(startupTimer);emit(event);resolveDone();};
 const fail=error=>{if(finished)return;finish({kind:'terminal',status:stopping?'INTERRUPTED':'FAILED',error:stopping?null:safeError(error.message||error)});if(child)terminateTree(child).catch(()=>{});};
 const serverName='voruvi_'+randomUUID().replaceAll('-','');
 const args=['--print','--output-format','stream-json','--verbose','--include-partial-messages','--permission-mode',options.permissionMode,'--permission-prompt-tool',`mcp__${serverName}__permission`,'--mcp-config',JSON.stringify({mcpServers:{[serverName]:bridge.config}})];
 if(options.allowDangerouslySkipPermissions)args.push('--allow-dangerously-skip-permissions');
 if(config.collaboration&&team)args.push('--allowedTools',`mcp__${serverName}__coordinate`);
 if(sessionId){if(typeof sessionId!=='string'||sessionId.length>200||!sessionId.trim()){await bridge.close();throw Error('기존 Claude Code 세션을 확인해 주세요.');}args.push('--resume',sessionId);}
 try{child=launch(config.binary,args,{cwd:config.cwd,env:process.env,windowsHide:true,stdio:['pipe','pipe','pipe']});}catch(error){await bridge.close();throw error;}
 function message(m){
  if(finished||stopping)return;
  if(!m||typeof m!=='object'||typeof m.type!=='string')throw Error('Claude Code JSON protocol error');
  if(m.type==='system'&&m.subtype==='init'){
   if(initialized||typeof m.session_id!=='string'||!m.session_id||sessionId&&m.session_id!==sessionId)throw Error('Claude Code session mismatch');
   const mode=m.permissionMode==='manual'?'default':m.permissionMode;
   emit({kind:'permission',effective:{permissionMode:m.permissionMode||'UNKNOWN'},status:mode===options.permissionMode?'APPLIED':'MISMATCH'});
   if(mode!==options.permissionMode)throw Error('Provider의 실제 적용 권한이 요청과 다릅니다.');
   if(m.claude_code_version&&!supportedVersion(m.claude_code_version))throw Error('Claude Code approval-host version mismatch');
   initialized=true;clearTimeout(startupTimer);sessionId=m.session_id;cliVersion=m.claude_code_version;emit({kind:'provider-meta',providerSessionId:sessionId,model:m.model,cliVersion});
  }
  if(!initialized){if(m.type==='system'&&['hook_started','hook_progress','hook_response'].includes(m.subtype))return;throw Error('Claude Code initialization was not confirmed');}
  if(m.session_id&&m.session_id!==sessionId)throw Error('Claude Code session mismatch');
  if(m.type==='result'&&(typeof m.is_error!=='boolean'||m.session_id!==sessionId))throw Error('Claude Code result schema mismatch');
  for(const diagnostic of diagnostics.claude(m))emit(diagnostic);
  const usage=claudeUsage(m,cliVersion);if(usage)emit(usage);
  const event=claudeFrame(m);if(!event)return;
  if(event.kind==='terminal'){resultReceived=true;finish(event);}
  else if(event.kind==='text'){streamed=true;emit(event);}
  else if(event.kind==='assistant'){if(!streamed&&event.text)emit({kind:'text',text:event.text});streamed=false;}
  else emit(event);
 }
 child.stdout.setEncoding('utf8');child.stdout.on('data',chunk=>{if(finished)return;buffer+=chunk;if(Buffer.byteLength(buffer)>8*1024*1024)return fail(Error('Claude Code frame limit'));let at;while(!finished&&(at=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,at);buffer=buffer.slice(at+1);if(!line.trim())continue;try{message(JSON.parse(line));}catch(error){fail(error);}}});
 child.stderr.setEncoding('utf8');child.stderr.on('data',chunk=>{stderr=(stderr+chunk).slice(-3000);});child.stdin.on('error',fail);child.on('error',fail);
 child.on('close',()=>{if(!finished&&buffer.trim())try{message(JSON.parse(buffer));}catch(error){fail(error);}if(!finished)fail(Error(stderr||'Claude Code exited without a result'));});
 startupTimer=setTimeout(()=>fail(Error('Claude Code initialization timeout')),initializationTimeoutMs);startupTimer.unref?.();child.stdin.end(config.text);
 const close=()=>closePromise||=(async()=>{await bridge.close();if(resultReceived&&child.exitCode===null&&!child.signalCode)await new Promise(resolve=>{const timer=setTimeout(()=>{child.removeListener('close',exited);resolve();},5000),exited=()=>{clearTimeout(timer);resolve();};child.once('close',exited);});await terminateTree(child);})();
 return {child,ready:done.finally(()=>bridge.close()),close,stop:async()=>{if(!finished){stopping=true;await bridge.close();await terminateTree(child);finish({kind:'terminal',status:'INTERRUPTED',error:null});}else await close();}};
}
module.exports={startClaudeCLI,supportedVersion};
