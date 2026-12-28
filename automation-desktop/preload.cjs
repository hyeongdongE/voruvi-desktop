'use strict';
const {contextBridge,ipcRenderer} = require('electron');
const invoke=(op,body={})=>ipcRenderer.invoke('automation:invoke',op,body);
contextBridge.exposeInMainWorld('workspace',{
  list:(view,page=0,task=null)=>invoke('list',{view,page,task}),
  get:id=>invoke('get',{id}),
  create:(title,goal)=>invoke('create',{title,goal}),
  edit:(id,revision,title,goal)=>invoke('edit',{id,revision,title,goal}),
  archive:(id,revision,archived)=>invoke('archive',{id,revision,archived}),
  ack:id=>invoke('ack',{id}),
  importRecord:()=>invoke('import'),
  undo:batch=>invoke('undo',{batch}),
  example:()=>invoke('example'),
  pick:(task=null)=>invoke('pick',task)
});
