const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('personalTools',Object.freeze({invoke:(action,payload={})=>ipcRenderer.invoke('personal:invoke',action,payload)}));
