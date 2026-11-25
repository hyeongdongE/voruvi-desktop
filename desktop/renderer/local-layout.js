(function(root){
 'use strict';
 const I=root.SupervisorI18n, key='voruvi.workspaceLayout.v1';
 const presets={
  default:{label:'기본',open:false,tab:'summary'},
  review:{label:'변경 검토',open:true,tab:'files'},
  runs:{label:'실행 보기',open:true,tab:'terminal'}
 };
 const bounds={sidebar:[200,340],detail:[280,520]};
 const property={sidebar:'--workspace-sidebar',detail:'--workspace-detail'};
 const defaultLayout={preset:'default',sidebar:280,detail:380,open:false,tab:'summary',name:''};
 const tabs=new Set(['summary','files','terminal','verification','logs','info']);
 const escape=v=>String(v??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
 const clamp=(panel,value)=>Math.max(bounds[panel][0],Math.min(bounds[panel][1],Math.round(value)));
 function readLayout(value){
  if(!value||Object.keys(value).length!==6||!Object.hasOwn(presets,value.preset)||typeof value.open!=='boolean'||!tabs.has(value.tab)||typeof value.name!=='string'||value.name.length>48||/[\u0000-\u001f\u007f]/.test(value.name))return null;
  for(const panel of Object.keys(bounds))if(!Number.isInteger(value[panel])||value[panel]!==clamp(panel,value[panel]))return null;
  const {preset,sidebar,detail,open,tab,name}=value;return {preset,sidebar,detail,open,tab,name};
 }
 function readProjects(entries){
  if(!Array.isArray(entries)||entries.length>150)return null;
  const projects=new Map();
  for(const entry of entries){
   if(!Array.isArray(entry)||entry.length!==2||typeof entry[0]!=='string'||!entry[0]||entry[0].length>128||projects.has(entry[0]))return null;
   const layout=readLayout(entry[1]);if(!layout)return null;projects.set(entry[0],layout);
  }
  return projects;
 }
 function readSettings(keyName){
  try{
   const record=JSON.parse(root.localStorage?.getItem(keyName));
   if(record?.version!==1||Object.keys(record).some(field=>!['version','base','projects','customs'].includes(field)))return null;
   const base=record.base===null?null:readLayout(record.base);
   const projects=readProjects(record.projects),customs=readProjects(Object.hasOwn(record,'customs')?record.customs:[]);
   if((record.base!==null&&!base)||!projects||!customs)return null;
   return {base,projects,customs};
  }catch{return null;}
 }
 function menu(s){
  const ui=s.workspaceLayout;if(!ui||!s.local?.projects.some(p=>p.id===s.localProjectId))return '';
  const current=ui.current;
  return I.html`<details class="workspace-layout-menu" data-testid="workspace-layout-menu" data-disclosure="workspace-layout-menu"><summary class="btn">${escape(I.text('화면 배치'))}${current.name?`<span class="workspace-layout-name" title="${escape(current.name)}">${escape(current.name)}</span>`:''}</summary><div class="workspace-layout-popover"><div class="workspace-layout-presets" role="group" aria-label="기본 화면 배치">${Object.entries(presets).map(([id,preset])=>`<button class="btn" type="button" data-action="workspace-layout-preset" data-testid="layout-preset-${id}" data-value="${id}" aria-pressed="${!current.name&&current.preset===id}">${escape(I.text(preset.label))}</button>`).join('')}${ui.custom?I.html`<button class="btn" type="button" data-action="workspace-layout-custom" data-testid="workspace-layout-custom" title="${escape(ui.custom.name)}">내 배치 열기</button>`:''}</div><label for="workspace-layout-name">내 배치 이름</label><input id="workspace-layout-name" type="text" maxlength="48" data-testid="workspace-layout-name" data-local-input="workspace-layout-name" value="${escape(ui.draft)}"><div class="workspace-layout-actions"><button class="btn primary" type="button" data-action="workspace-layout-save" data-testid="workspace-layout-save">내 배치 저장</button><button class="btn" type="button" data-action="workspace-layout-default">앱 기본 배치로 저장</button><button class="btn" type="button" data-action="workspace-layout-reset" data-testid="workspace-layout-reset">기본 배치 복원</button></div>${ui.notice?`<p role="status">${escape(I.text(ui.notice))}</p>`:''}</div></details>`;
 }
 function grip(s,panel){
  const current=s.workspaceLayout?.current;if(!current)return '';
  return `<div class="workspace-layout-grip workspace-grip-${panel}" data-workspace-grip="${panel}" data-testid="workspace-${panel}-grip" tabindex="0" role="separator" aria-orientation="vertical" aria-label="${escape(I.text(panel==='sidebar'?'왼쪽 패널 너비':'작업 상세 너비'))}" aria-valuemin="${bounds[panel][0]}" aria-valuemax="${bounds[panel][1]}" aria-valuenow="${current[panel]}"></div>`;
 }
 function wire(s,{render,git}){
  const settings=readSettings(key)||readSettings(key+'.backup')||{base:null,projects:new Map(),customs:new Map()};
  const ui=s.workspaceLayout={current:defaultLayout,custom:null,draft:'',project:null,notice:null};
  let drag=null;
  const selectable=()=>s.local?.projects.some(p=>p.id===s.localProjectId);
  function store(){
   try{
    const raw=JSON.stringify({version:1,base:settings.base,projects:[...settings.projects],customs:[...settings.customs]});
    root.localStorage.setItem(key,raw);root.localStorage.setItem(key+'.backup',raw);return true;
   }catch{ui.notice='화면 배치를 저장하지 못했어요.';return false;}
  }
  function persist(value){
   if(!selectable())return;
   settings.projects.delete(s.localProjectId);settings.projects.set(s.localProjectId,value);
   if(settings.projects.size>150)settings.projects.delete(settings.projects.keys().next().value);
   ui.current=value;store();
  }
  function restore(){
   const project=selectable()?s.localProjectId:null;
   if(ui.project===project)return;
   ui.project=project;
   const value=project?(settings.projects.get(project)||settings.base):null;
   ui.current=value||defaultLayout;ui.custom=settings.customs.get(project)||null;ui.draft=ui.current.name;ui.notice=null;
   if(project){s.localDetails=ui.current.open;s.localDetailTab=ui.current.tab;}
  }
  function paint(){
   const style=root.document?.documentElement.style;if(!style)return;
   for(const panel of Object.keys(bounds))style.setProperty(property[panel],`${drag?.panel===panel?drag.width:ui.current[panel]}px`);
  }
  function capture(){
   if(!selectable()||ui.project!==s.localProjectId||!['dashboard','requests','new-request','inbox','result','file-work'].includes(s.route))return;
   if(!tabs.has(s.localDetailTab)||ui.current.open===s.localDetails&&ui.current.tab===s.localDetailTab)return;
   persist({...ui.current,open:s.localDetails,tab:s.localDetailTab});
  }
  function apply(value){
   s.localDetails=value.open;s.localDetailTab=value.tab;ui.draft=value.name;render(s);
   if(value.open&&['files','info'].includes(value.tab))void git().catch(()=>{});
  }
  function size(panel,value){
   const width=clamp(panel,value);if(width===ui.current[panel])return;
   persist({...ui.current,open:!!s.localDetails,tab:s.localDetailTab||'summary',[panel]:width});render(s);
   root.document?.querySelector(`[data-workspace-grip=${panel}]`)?.focus({preventScroll:true});
  }
  function closeMenu(focus=false){
   const menu=root.document?.querySelector('.workspace-layout-menu[open]');if(!menu)return false;
   menu.open=false;if(focus)menu.querySelector('summary')?.focus({preventScroll:true});return true;
  }
  root.document?.addEventListener('pointerdown',event=>{if(!event.target.closest('.workspace-layout-menu'))closeMenu();});
  root.document?.addEventListener('keydown',event=>{
   if(event.isComposing||event.keyCode===229)return;
   if(event.key==='Escape'&&closeMenu(true)){event.preventDefault();event.stopImmediatePropagation();return;}
   const panel=event.target.dataset?.workspaceGrip;
   if(!Object.hasOwn(bounds,panel)||!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
   event.preventDefault();
   const direction=(event.key==='ArrowRight'?1:-1)*(panel==='sidebar'?1:-1);
   size(panel,event.key==='Home'?bounds[panel][0]:event.key==='End'?bounds[panel][1]:ui.current[panel]+direction*20);
  });
  root.document?.addEventListener('pointerdown',event=>{
   const panel=event.target.dataset?.workspaceGrip;if(event.button!==0||!Object.hasOwn(bounds,panel))return;
   event.preventDefault();drag={panel,project:ui.project,start:event.clientX,original:ui.current[panel],width:ui.current[panel]};
  });
  root.document?.addEventListener('pointermove',event=>{
   if(!drag)return;
   drag.width=clamp(drag.panel,drag.original+(event.clientX-drag.start)*(drag.panel==='sidebar'?1:-1));paint();
  });
  root.document?.addEventListener('pointerup',()=>{if(!drag)return;const {panel,width,project}=drag;drag=null;if(project===ui.project)size(panel,width);paint();});
  root.document?.addEventListener('pointercancel',()=>{drag=null;paint();});
  root.addEventListener?.('blur',()=>{if(drag){drag=null;paint();}});
  const snapshot=()=>({...ui.current,open:!!s.localDetails,tab:s.localDetailTab||'summary'});
  return {restore,paint,capture,handlers:{
   'workspace-layout-preset':node=>{
    const preset=node.dataset.value;if(!selectable()||!Object.hasOwn(presets,preset))return;
    const {open,tab}=presets[preset],value={...ui.current,preset,open,tab,name:''};ui.notice=null;closeMenu(true);persist(value);apply(value);
    if(open)root.document?.getElementById('local-detail-close')?.focus({preventScroll:true});
   },
   'workspace-layout-save':()=>{
    if(!selectable())return;
    const name=ui.draft.replace(/[\u0000-\u001f\u007f]/g,'').trim().slice(0,48)||I.text('내 배치');
    const value={...snapshot(),name};ui.custom=value;settings.customs.set(ui.project,value);
    if(settings.customs.size>150)settings.customs.delete(settings.customs.keys().next().value);
    ui.notice='화면 배치를 저장했어요.';persist(value);apply(value);
   },
   'workspace-layout-custom':()=>{if(!selectable()||!ui.custom)return;closeMenu(true);persist(ui.custom);apply(ui.custom);},
   'workspace-layout-default':()=>{
    if(!selectable())return;settings.base=snapshot();ui.notice='앱 기본 배치로 저장했어요.';store();render(s);
   },
   'workspace-layout-reset':()=>{
    if(!selectable())return;settings.projects.delete(s.localProjectId);ui.current=settings.base||defaultLayout;ui.notice='기본 배치로 돌아왔어요.';store();apply(ui.current);
   }
  },input(node){if(node.dataset.localInput!=='workspace-layout-name')return false;ui.draft=node.value;return true;}};
 }
 root.SupervisorLayout=Object.freeze({menu,grip,wire});
})(globalThis);
