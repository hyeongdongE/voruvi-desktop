const {contextBridge,ipcRenderer,webUtils}=require('electron');
contextBridge.exposeInMainWorld('aiSupervisor',Object.freeze({
 invoke:(action,payload={})=>ipcRenderer.invoke('supervisor:invoke',action,payload),
 selectDroppedFiles:files=>ipcRenderer.invoke('supervisor:drop',{paths:Array.from(files).map(f=>webUtils.getPathForFile(f))}),
}));
