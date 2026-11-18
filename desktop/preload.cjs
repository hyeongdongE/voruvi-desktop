const {contextBridge,ipcRenderer,webUtils}=require('electron');
contextBridge.exposeInMainWorld('aiSupervisor',Object.freeze({
 onLocal:listener=>{if(typeof listener!=='function')return ()=>{};const handler=(_event,snapshot)=>listener(snapshot);ipcRenderer.on('supervisor:local',handler);return ()=>ipcRenderer.removeListener('supervisor:local',handler);},
 onRuntime:listener=>{if(typeof listener!=='function')return ()=>{};const handler=(_event,snapshot)=>{if(!snapshot||!['STOPPED','STARTING','RUNNING','FAILED'].includes(snapshot.state))return;listener(Object.fromEntries(['state','run_id','attempt','code','elapsed_ms','pid'].map(k=>[k,snapshot[k]])));};ipcRenderer.on('supervisor:runtime',handler);return ()=>ipcRenderer.removeListener('supervisor:runtime',handler);},
 invoke:(action,payload={})=>ipcRenderer.invoke('supervisor:invoke',action,payload),
 selectDroppedFiles:files=>ipcRenderer.invoke('supervisor:drop',{paths:Array.from(files).map(f=>webUtils.getPathForFile(f))}),
}));
