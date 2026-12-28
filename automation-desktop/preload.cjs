'use strict';
const {contextBridge,ipcRenderer} = require('electron');
contextBridge.exposeInMainWorld('sales', {
  example: () => ipcRenderer.invoke('sales:inspect','example'),
  pick: () => ipcRenderer.invoke('sales:inspect','pick')
});
