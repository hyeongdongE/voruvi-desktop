const {spawn,execFile}=require('node:child_process');
const {promisify}=require('node:util');const fs=require('node:fs/promises'),path=require('node:path'),{EventEmitter}=require('node:events');
const exec=promisify(execFile);
const {codexUsage,claudeUsage}=require('./local-usage.cjs');
const diagnostics=require('./local-diagnostics.cjs');
const previews=require('./local-approval.cjs');
const providerPolicy=require('./local-provider-policy.cjs');
const permissions=require('./local-permissions.cjs');
const safeError=value=>String(value||'Provider 실행을 확인하지 못했습니다.').replace(/(?:Bearer\s+|sk-)[\w.-]+/gi,'[REDACTED]').slice(0,3000);
async function binary(name){
 const dirs=(process.env.PATH||'').split(path.delimiter).filter(Boolean).map(p=>p.replace(/^"|"$/g,'')),override=process.env[name.toUpperCase()+'_BIN'];
 const candidates=override&&!/\.(cmd|bat|ps1)$/i.test(override)?[path.resolve(override)]:[];
 candidates.push(...dirs.map(p=>path.join(p,name+(process.platform==='win32'?'.exe':''))));
 if(process.platform==='win32')candidates.push(path.join(process.env.USERPROFILE||'','.local','bin',name+'.exe'));
 if(name==='codex'&&process.platform==='win32'){
  const arch=process.arch==='arm64'?'aarch64':'x86_64',npmArch=process.arch==='arm64'?'arm64':'x64';
  for(const dir of [...dirs,...(override?[path.dirname(override)]:[])])for(const prefix of [path.join(dir,'node_modules','@openai','codex','node_modules','@openai','codex-win32-'+npmArch),path.join(dir,'node_modules','@openai','codex-win32-'+npmArch),path.join(dir,'node_modules','@openai','codex')])for(const leaf of ['bin','codex'])candidates.push(path.join(prefix,'vendor',arch+'-pc-windows-msvc',leaf,'codex.exe'));
 }
 for(const candidate of candidates)try{if((await fs.stat(candidate)).isFile())return await fs.realpath(candidate);}catch{}
 return null;
}
async function detectProviders({resolveBinary=binary,run=exec}={}){return Promise.all(['codex','claude'].map(async provider=>{
 const filename=await resolveBinary(provider);const result={provider,path:filename,available:false,authenticated:false,version:null,authentication:'NOT_INSTALLED',authMethod:'UNKNOWN'};
 if(!filename)return result;
 try{const v=await run(filename,['--version'],{windowsHide:true,timeout:15000,maxBuffer:65536});result.version=(v.stdout.match(/\d+\.\d+\.\d+/)||[])[0]||null;result.available=Boolean(result.version);result.permissionSupport=permissions.supported(provider,result.version);if(provider==='claude')result.hostSupported=require('./claude-cli-host.cjs').supportedVersion(result.version);}catch{result.authentication='EXECUTION_FAILED';return result;}
 try{const v=await run(filename,provider==='codex'?['login','status']:['auth','status','--json'],{windowsHide:true,timeout:15000,maxBuffer:65536});const status=providerPolicy.authentication(provider,provider==='codex'?v.stdout+'\n'+v.stderr:v.stdout);result.authenticated=status.authenticated;result.authMethod=status.method;result.authentication=result.authenticated?'AUTHENTICATED':'LOGIN_REQUIRED';}catch{result.authentication='LOGIN_REQUIRED';}
 return result;
}));}
function codexFrame(frame){const p=frame.params||{};
 const diagnostic=diagnostics.codex(frame);if(diagnostic&&frame.method!=='item/started')return diagnostic;
 if(frame.method==='thread/tokenUsage/updated')return codexUsage(p);
 if(frame.method==='item/agentMessage/delta')return {kind:'text',text:p.delta||''};
 if(frame.method==='turn/completed')return {kind:'terminal',status:({completed:'COMPLETED',interrupted:'INTERRUPTED',failed:'FAILED'})[p.turn?.status]||'FAILED',error:p.turn?.error?.message||null};
 if(frame.method==='item/started'&&['commandExecution','fileChange','mcpToolCall'].includes(p.item?.type))return {kind:'log',text:p.item.type+': '+safeError(p.item.command||p.item.tool||p.item.status||'진행 중')};
 if(frame.method==='error')return {kind:'log',text:safeError(p.error?.message||p.message||'Provider error')};
 if(frame.method==='serverRequest/resolved')return {kind:'approval-resolved',requestId:String(p.requestId)};
 return null;
}
function claudeFrame(m){
 if(m.type==='system'&&m.subtype==='init')return {kind:'identity',providerSessionId:m.session_id};
 if(m.type==='stream_event'&&m.event?.type==='content_block_delta'&&m.event.delta?.type==='text_delta')return {kind:'text',text:m.event.delta.text};
 if(m.type==='assistant')return {kind:'assistant',text:(m.message?.content||[]).filter(b=>b.type==='text').map(b=>b.text).join('')};
 if(m.type==='result')return {kind:'terminal',status:m.is_error?'FAILED':'COMPLETED',error:m.is_error?safeError((m.errors||[]).join('\n')||m.subtype):null,providerSessionId:m.session_id};
 if(m.type==='system'&&['tool_progress','permission_denied','warning'].includes(m.subtype))return {kind:'log',text:safeError(m.message||m.subtype)};
 if(m.type==='tool_progress')return {kind:'log',text:safeError(m.tool_name||'도구 실행 중')};
 return null;
}
async function terminateTree(child){
 if(!child||!child.pid||child.exitCode!==null||child.signalCode)return;
 let failure;
 if(process.platform==='win32')await exec(path.join(process.env.SystemRoot||'C:/Windows','System32/taskkill.exe'),['/PID',String(child.pid),'/T','/F'],{windowsHide:true,timeout:6000}).catch(error=>{failure=error;});
 else child.kill('SIGTERM');
 if(child.exitCode===null&&!child.signalCode)await new Promise(resolve=>{const timer=setTimeout(resolve,1000);child.once('exit',()=>{clearTimeout(timer);resolve();});});
 if(child.exitCode===null&&!child.signalCode)throw new Error('프로세스 종료를 확인하지 못했습니다.'+(failure?' 종료 요청이 거부됐습니다.':''));
}
class CodexPeer extends EventEmitter{
 constructor(child){super();this.child=child;this.pending=new Map();this.next=0;this.buffer='';
  child.stdout.setEncoding('utf8');child.stdout.on('data',chunk=>{this.buffer+=chunk;if(Buffer.byteLength(this.buffer)>8*1024*1024){this.emit('failure',new Error('Provider frame limit'));return;}
   let at;while((at=this.buffer.indexOf('\n'))>=0){const line=this.buffer.slice(0,at);this.buffer=this.buffer.slice(at+1);if(!line.trim())continue;try{const msg=JSON.parse(line);if(Object.hasOwn(msg,'id')&&!msg.method){const item=this.pending.get(msg.id);if(item){this.pending.delete(msg.id);clearTimeout(item.timer);msg.error?item.reject(new Error(safeError(msg.error.message))):item.resolve(msg.result);}}else this.emit('frame',msg);}catch{this.emit('failure',new Error('Provider JSON protocol error'));}}
  });child.stdin.on('error',()=>{});child.on('error',error=>this.emit('failure',error));child.on('close',()=>{for(const p of this.pending.values()){clearTimeout(p.timer);p.reject(new Error('Provider connection closed'));}this.pending.clear();this.emit('closed');});
 }
 write(value){if(this.child.stdin.destroyed)throw new Error('Provider input closed');this.child.stdin.write(JSON.stringify(value)+'\n');}
 request(method,params){const id=++this.next;return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{this.pending.delete(id);reject(new Error('Provider request timeout: '+method));},30000);this.pending.set(id,{resolve,reject,timer});try{this.write({id,method,params});}catch(e){clearTimeout(timer);this.pending.delete(id);reject(e);}});}
}
async function startCodex(config,emit,approval,team){
 const permission=permissions.request('codex',config.permission?.requested||'MANUAL',config.cwd,config.permission?.confirmed),options=permissions.codex(permission);
 const child=spawn(config.binary,['app-server','--stdio'],{cwd:config.cwd,env:process.env,windowsHide:true,stdio:['pipe','pipe','pipe']});let stderr='',finished=false,turnId,threadId,stopping=false,finish;const done=new Promise(resolve=>{finish=resolve;});
 child.stderr.setEncoding('utf8');child.stderr.on('data',c=>{stderr=(stderr+c).slice(-3000);});
 const peer=new CodexPeer(child),patches=new Map(),pendingPatches=new Map();const terminal=v=>{if(finished)return;finished=true;emit(v);finish();};
 peer.on('failure',e=>{terminal({kind:'terminal',status:stopping?'INTERRUPTED':'FAILED',error:safeError(e.message)});terminateTree(child);});
 peer.on('closed',()=>{if(!finished)terminal({kind:'terminal',status:stopping?'INTERRUPTED':'FAILED',error:safeError(stderr||'Provider exited without terminal result')});});
 peer.on('frame',async frame=>{
  if(frame.id!==undefined&&frame.method){
   const p=frame.params||{};if(threadId&&p.threadId&&p.threadId!==threadId||turnId&&p.turnId&&p.turnId!==turnId){peer.write({id:frame.id,error:{code:-32602,message:'Wrong thread or turn'}});return;}
   if(frame.method==='item/tool/call'){
    if(!threadId||!turnId||p.threadId!==threadId||p.turnId!==turnId){peer.write({id:frame.id,error:{code:-32602,message:'Wrong thread or turn'}});return;}
    let value;try{value=config.collaboration&&typeof team==='function'&&p.tool==='voruvi_team'&&!p.namespace?await team(p.arguments):{error:'Team tool is unavailable in this execution'};}catch{value={error:'Team tool failed without dispatching another run'};}
    if(!finished&&!stopping)try{peer.write({id:frame.id,result:{contentItems:[{type:'inputText',text:JSON.stringify(value)}],success:!value.error}});}catch{}return;
   }
   const supported=['item/commandExecution/requestApproval','item/fileChange/requestApproval','item/permissions/requestApproval','item/tool/requestUserInput'].includes(frame.method);
   if(!supported){peer.write({id:frame.id,error:{code:-32601,message:'Unsupported host request'}});emit({kind:'log',text:'지원하지 않는 Provider 요청: '+frame.method});return;}
   try{const detail=JSON.stringify({cwd:p.cwd||config.cwd,command:p.command,reason:p.reason,grantRoot:p.grantRoot,itemId:p.itemId,questions:p.questions,permissions:p.permissions});let answer;const isPatch=frame.method==='item/fileChange/requestApproval',key=p.turnId+'/'+p.itemId,state={preview:isPatch?(patches.get(key)||previews.codex({...p,cwd:p.cwd||config.cwd},null)):frame.method==='item/commandExecution/requestApproval'?previews.codex({cwd:p.cwd||config.cwd,command:p.command},null):null};if(isPatch)pendingPatches.set(key,{state,requestId:String(frame.id)});try{for(;;){const shown=state.preview;answer=await approval({requestId:String(frame.id),title:frame.method,detail:safeError(detail),questions:p.questions||[],...(shown?{preview:shown}:{})});if(answer.previewId?answer.previewId===state.preview?.id:state.preview?.id===shown?.id)break;}}finally{pendingPatches.delete(key);}
    let result={decision:answer.allow?'accept':'decline'};
    if(frame.method==='item/permissions/requestApproval')result={permissions:answer.allow?p.permissions:{},scope:'turn'};
    if(frame.method==='item/tool/requestUserInput')result={answers:Object.fromEntries((p.questions||[]).map(q=>[q.id,{answers:[answer.allow?answer.answers?.[q.id]||'':'사용자가 취소했습니다.']}]))};
    peer.write({id:frame.id,result});
   }catch{try{peer.write({id:frame.id,result:{decision:'cancel'}});}catch{}}
  }else{const p=frame.params||{};if(threadId&&p.threadId&&p.threadId!==threadId)return;
   if(frame.method==='turn/started'){if(turnId&&p.turn?.id!==turnId)return;turnId=p.turn?.id;emit({kind:'provider-meta',providerSessionId:threadId,executionId:turnId});}
   if(turnId&&(p.turnId||p.turn?.id)&&(p.turnId||p.turn?.id)!==turnId)return;
   // A usage notification must identify this exact turn, never a background turn.
   if(frame.method==='thread/tokenUsage/updated'&&(!turnId||p.turnId!==turnId))return;
   if(p.threadId===threadId&&p.turnId===turnId&&(frame.method==='item/started'&&p.item?.type==='fileChange'||frame.method==='item/fileChange/patchUpdated')){const itemId=p.item?.id||p.itemId,key=p.turnId+'/'+itemId,changes=p.item?.changes||p.changes;if(Array.isArray(changes)){patches.set(key,previews.codex({cwd:config.cwd,itemId},changes));if(patches.size>16)patches.delete(patches.keys().next().value);const pending=pendingPatches.get(key);if(pending){pending.state.preview=patches.get(key);emit({kind:'approval-update',requestId:pending.requestId,preview:pending.state.preview});}}}
   if(frame.method==='item/completed')patches.delete(p.turnId+'/'+p.item?.id);
   if(frame.method==='turn/completed'){patches.clear();pendingPatches.clear();}
   if(frame.method==='item/started'){const diagnostic=diagnostics.codex(frame);if(diagnostic)emit(diagnostic);}
   const event=codexFrame(frame);if(event){if(event.kind==='terminal'){terminal(event);peer.child.stdin.end();}else emit(event);}}
 });
 const control={stop:async()=>{stopping=true;if(turnId&&threadId)await Promise.race([peer.request('turn/interrupt',{threadId,turnId}).catch(()=>{}),new Promise(r=>setTimeout(r,1500))]);await terminateTree(child);},close:()=>terminateTree(child),child};
 control.ready=(async()=>{await peer.request('initialize',{clientInfo:{name:'ai_supervisor_local',title:'Voruvi Local Trusted',version:'0.4.0'},...(config.collaboration&&team?{capabilities:{experimentalApi:true}}:{})});peer.write({method:'initialized',params:{}});
  if(process.platform==='win32'&&permission.requested==='PROJECT_AUTO'){
   const effective=(await peer.request('config/read',{cwd:config.cwd,includeLayers:false})).config,selected=effective.windows?.sandbox;
   if(selected!==undefined&&selected!==null){if(!['mxc','elevated','unelevated'].includes(selected))throw Error('설정된 Windows Sandbox를 프로젝트 쓰기로 변경하지 않습니다.');options.thread.config['windows.sandbox']=selected;}
   else{
    // Official, process-local MXC readiness check. No model, saved config or machine setup.
    const probe=await exec(config.binary,['-c','windows.sandbox=mxc','sandbox','--include-managed-config','--permission-profile',':workspace','-C',config.cwd,'--',path.join(process.env.SystemRoot||'C:/Windows','System32/cmd.exe'),'/d','/c','echo','VORUVI_MXC_READY'],{cwd:config.cwd,env:process.env,windowsHide:true,timeout:15000,maxBuffer:65536});
    if(!probe.stdout.includes('VORUVI_MXC_READY'))throw Error('프로젝트 쓰기를 위한 Windows Sandbox 준비를 확인하지 못했습니다.');
   }
  }
  const response=await peer.request(config.providerSessionId?'thread/resume':'thread/start',{...(config.providerSessionId?{threadId:config.providerSessionId}:{}),cwd:config.cwd,...options.thread,...(config.collaboration&&team&&!config.providerSessionId?{dynamicTools:[require('./local-team-tools.cjs').codexTool()]}:{})});threadId=response.thread.id;const report=permissions.codexReport(permission,response);emit(report);if(report.status==='MISMATCH'||report.status==='UNKNOWN'&&permission.requested!=='MANUAL')throw Error('Provider의 실제 적용 권한을 확인할 수 없거나 요청과 다릅니다.');emit({kind:'identity',providerSessionId:threadId});emit({kind:'provider-meta',providerSessionId:threadId,model:response.model});
  const turn=await peer.request('turn/start',{threadId,...options.turn,input:[{type:'text',text:config.text,text_elements:[]}]});turnId=turn.turn.id;emit({kind:'provider-meta',providerSessionId:threadId,executionId:turnId});await done;
 })().catch(e=>{terminal({kind:'terminal',status:stopping?'INTERRUPTED':'FAILED',error:safeError(e.message)});return terminateTree(child);});
 return control;
}
async function startClaudeSDK(config,emit,approval,team,{authenticate=async binary=>{try{const result=await exec(binary,['auth','status','--json'],{windowsHide:true,timeout:15000,maxBuffer:65536});return providerPolicy.authentication('claude',result.stdout);}catch{return {authenticated:false,method:'UNKNOWN'};}}}={}){
 const authentication=await authenticate(config.binary);
 if(!authentication?.authenticated||!['API_KEY','CLOUD_PROVIDER'].includes(authentication.method))throw Object.assign(Error('Claude SDK 연동은 API 키 또는 지원 클라우드 인증이 필요해요. 개인 구독 로그인만으로는 실행하지 않아요.'),{code:'PROVIDER_AUTH_UNSUPPORTED'});
 const proposal=config.proposalOnly===true;
 if(proposal&&(config.collaboration||config.providerSessionId||config.permission?.requested&&config.permission.requested!=='MANUAL'))throw Error('문제 분석에는 기존 세션·협업·작업 권한을 연결할 수 없습니다.');
 const permission=permissions.request('claude',config.permission?.requested||'MANUAL',config.cwd,config.permission?.confirmed),permissionOptions=proposal?require('./problem-provider.cjs').proposalOptions(config.maxBudgetUsd,config.model,config.evaluationScope):permissions.claude(permission);
 const {query}=await import('@anthropic-ai/claude-agent-sdk');let stopped=false,child,cliVersion;const abort=new AbortController();let streamed=false;
 const teamOptions=config.collaboration&&team?await require('./local-team-tools.cjs').claudeTeam(team):{};
 const q=query({prompt:config.text,options:{...permissionOptions,...teamOptions,cwd:config.cwd,pathToClaudeCodeExecutable:config.binary,settingSources:proposal?[]:['user','project','local'],includePartialMessages:true,abortController:abort,...(config.providerSessionId?{resume:config.providerSessionId}:{}),
  spawnClaudeCodeProcess:options=>{child=spawn(options.command,options.args,{cwd:options.cwd,env:options.env,stdio:['pipe','pipe','pipe'],windowsHide:true,signal:options.signal});return child;},
  canUseTool:async(tool,input,options)=>{if(proposal)return {behavior:'deny',message:'문제 분석은 도구를 실행할 수 없습니다.'};const response=await approval({requestId:options.toolUseID||require('node:crypto').randomUUID(),title:tool,detail:safeError(JSON.stringify(['Write','Edit'].includes(tool)?{file_path:input.file_path}:input)),preview:previews.claude(tool,input,config.cwd),questions:tool==='AskUserQuestion'?(input.questions||[]).map(q=>({id:q.question,question:q.question,options:q.options})):[]},options.signal);return response.allow?{behavior:'allow',updatedInput:tool==='AskUserQuestion'?{...input,answers:response.answers}:input}:{behavior:'deny',message:'사용자가 거부했습니다.'};}
 }});
 const control={stop:async()=>{stopped=true;await Promise.race([q.interrupt().catch(()=>{}),new Promise(r=>setTimeout(r,1500))]);abort.abort();q.close();await terminateTree(child);},close:async()=>{abort.abort();q.close();await terminateTree(child);}};
 control.ready=(async()=>{let terminal=false;for await(const message of q){if(message.type==='conversation_reset')emit({kind:'usage-reset',providerSessionId:message.session_id,newProviderSessionId:message.new_conversation_id});
   if(message.type==='system'&&message.subtype==='init'){cliVersion=message.claude_code_version;const reported=message.permissionMode;emit({kind:'permission',effective:{permissionMode:reported||'UNKNOWN'},status:reported?(reported===permissionOptions.permissionMode?'APPLIED':'MISMATCH'):'UNKNOWN'});if(reported&&reported!==permissionOptions.permissionMode||!reported&&permission.requested!=='MANUAL'||proposal&&(!reported||!Array.isArray(message.tools)||message.tools.length||!Array.isArray(message.mcp_servers)||message.mcp_servers.length))throw Error('Provider의 실제 적용 권한이 요청과 다릅니다.');emit({kind:'provider-meta',providerSessionId:message.session_id,model:message.model,cliVersion});}
   for(const diagnostic of diagnostics.claude(message))emit(diagnostic);
   const usage=claudeUsage(message,cliVersion);if(usage)emit(usage);
   const event=claudeFrame(message);if(!event)continue;if(event.kind==='text'){streamed=true;emit(event);}else if(event.kind==='assistant'){if(!streamed&&event.text)emit({kind:'text',text:event.text});streamed=false;}else{if(event.kind==='terminal'){terminal=true;if(stopped)event.status='INTERRUPTED';}emit(event);}}
  if(!terminal)emit({kind:'terminal',status:stopped?'INTERRUPTED':'FAILED',error:stopped?null:'Provider ended without a result'});
 })().catch(e=>emit({kind:'terminal',status:stopped?'INTERRUPTED':'FAILED',error:safeError(e.message)}));
 return control;
}
function startClaude(config,emit,approval,team,dependencies){return config.proposalOnly===true?startClaudeSDK(config,emit,approval,team,dependencies):require('./claude-cli-host.cjs').startClaudeCLI(config,emit,approval,team,dependencies);}
module.exports={detectProviders,resolveBinary:binary,codexFrame,claudeFrame,CodexPeer,startCodex,startClaude,startClaudeSDK,terminateTree,safeError};
