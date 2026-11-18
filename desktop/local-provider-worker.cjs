const {TeamBridge}=require('./local-team-tools.cjs');
// A per-run IPC child. Parent-channel loss stops its owned provider tree.
const {startCodex,startClaude,safeError}=require('./local-providers.cjs');let control,started=false,closing=false,text='',flushTimer;const approvals=new Map(),team=new TeamBridge(event=>emit(event));
function flush(){clearTimeout(flushTimer);flushTimer=null;if(text&&process.connected)process.send({kind:'text',text});text='';}
function emit(event){if(event.kind==='text'){text+=event.text;if(!flushTimer)flushTimer=setTimeout(flush,50);return;}flush();if(process.connected)process.send(event);}
async function stop(){if(closing)return;closing=true;team.close();for(const resolve of approvals.values())resolve({allow:false});approvals.clear();await control?.stop();setTimeout(()=>process.exit(),100).unref();}
process.on('disconnect',stop);process.on('SIGTERM',stop);process.on('uncaughtException',e=>{emit({kind:'terminal',status:'FAILED',error:safeError(e.message)});stop();});
process.on('message',async message=>{
 if(message.type==='collaboration-result')return team.receive(message);
 if(message.type==='stop')return stop();
 if(message.type==='approval'){const resolve=approvals.get(message.requestId);if(resolve){approvals.delete(message.requestId);resolve(message);}return;}
 if(message.type!=='start'||started)return;started=true;
 const approval=(request,signal)=>new Promise(resolve=>{approvals.set(request.requestId,resolve);signal?.addEventListener('abort',()=>{approvals.delete(request.requestId);resolve({allow:false});emit({kind:'approval-resolved',requestId:request.requestId});},{once:true});emit({kind:'approval',...request});});
 try{control=await (message.provider==='codex'?startCodex:startClaude)(message,emit,approval,input=>team.call(input));if(closing)await control.stop();await control.ready;await control.close();team.close();if(process.connected)process.disconnect();}
 catch(error){emit({kind:'terminal',status:'FAILED',error:safeError(error.message)});await stop();}
});
