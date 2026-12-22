const path=require('node:path');
const schemas={
 'local.room':['projectId','op','revision','body'],
 'personal.list':[],'personal.change':['op','body'],'personal.attach':['revision','workId','artifactId'],'personal.brief':['workId','knowledgeIds'],'personal.export':['workId'],
 'artifact.pick':[],'artifact.export':['sha256','inspectedAt'],
 'playground.status':[],'playground.pick':[],'playground.run':['requestId','text','selectionIds'],'playground.save':['id'],
 'local.schedule.pickInputs':['projectId','workflowId'],'local.schedule.prepare':['projectId','workflowId','rule','time','weekday','maxRuns','inputSelectionId'],'local.schedule.create':['quoteId','confirmed'],'local.schedule.pause':['scheduleId','revision'],'local.schedule.resume':['scheduleId','revision','confirmed'],'local.schedule.archive':['scheduleId','revision'],'local.schedule.unarchive':['scheduleId','revision'],
 'local.batch.prepare':['items'],'local.batch.start':['quoteId','maxProviderRequests','confirmed'],'local.batch.stop':['batchId'],'local.batch.resume':['batchId'],
 'local.outcome.report':['planId'],'local.review.prepare':['planId'],'local.outcome.export':['planId'],'local.records.export':[],'local.support.export':[],
 'local.reusable.save':['planId','name'],'local.reusable.use':['projectId','workflowId'],'local.reusable.prepare':['projectId','workflowId','worktreePath'],
 'local.companion.preview':['projectIds'],
 'local.workflow.inspect':['projectId'],
 'local.workflow.configure':['projectId','provider','permission','consent','revoke','maxInitialRequests','maxRework','testArgv','protectedPaths'],
 'local.workflow.start':['projectId','text','preferred','executionMode','worktreePath','permission','permissionConfirmed','consent','uiStartId','allowedChanges','continuePlanId','repeatWorkflowId','repeatStamp','executionLimits','expectedGrantId','completionCriteria','completionChecks'],
 'local.brain.graph':['projectId','query','focus','limit'],
 'local.brain.obsidian':['projectId','open'],'local.brain.list':['projectId','query'],'local.brain.detail':['projectId','candidateId'],
 'local.brain.configure':['projectId','enabled','limit','budget','includePersonal'],
 'local.brain.remember':['projectId','title','content','scope','mode','kind','consent'],
 'local.brain.manage':['projectId','candidateId','operation','consent','content'],
 'local.brain.attest':['projectId','candidateId','planId','taskId','verificationId','operation','consent'],
 'local.clipboard.write':['text'],'local.link.open':['url'],'local.storage.inspect':[],
 'local.plan.catalog':[],'local.plan.preview':['projectId','text','preferred','worktreePath','permission','executionMode'],
 'local.plan.save':['planId','version','tasks'],'local.plan.approve':['planId','version','consent','verificationConsent','permissionConfirmed'],
 'local.verify.commands':['planId','version','consent'],'local.verify.configure':['planId','version','value'],'local.verify.run':['planId','version','consent'],'local.verify.stop':['planId','version'],
 'local.plan.stop':['planId','version'],'local.plan.retry':['planId','version','consent','permissionConfirmed'],
 'local.snapshot':['freshnessOnly'],'local.providers':[],'local.project.pick':[],'local.project.select':['projectId'],
 'local.session.create':['projectId','provider','worktreePath','handoff'],
 'local.session.send':['sessionId','text','consent','permission','permissionConfirmed','executionMode'],'local.session.stop':['sessionId'],
 'local.session.approve':['sessionId','runId','requestId','previewId','allow','answers'],
 'local.editor.open':['projectId','cwd','file'],'local.editor.save':['ticketId','text'],'local.git':['projectId','cwd','file','includeHistory'],'local.worktree.create':['projectId'],
 'local.worktree.remove':['projectId','path','confirm'],
 'runtime.probe':[],'operation.load':[],'operation.save':['attempt'],'operation.clear':[],
 'app.language':['language'],'app.status':[], 'app.retry':[], 'app.diagnostics':[], 'app.preferences':[], 'app.preferences.save':['sidebar_collapsed','notifications','background_on_close','compact_layout'],
 'draft.load':[], 'draft.save':['instruction','criteria','goal','priority','outputs','reference_ids'],
 'plan.preview':['instruction','criteria'],'agents.list':[],'files.pick':[],
 'knowledge.import':['selection_ids','consent'],'knowledge.list':[],'knowledge.search':['query'],
 'knowledge.read':['source_id'],'knowledge.export':['source_id'],
 'auth.session':[],'auth.exchange':['exchange_code'],'auth.resync':[],'auth.clear':[],
 'company.projects':[],'company.project':['project_id'],'company.task':['project_id','task_id'],
 'company.agents':['project_id'],'company.plan':['project_id','body'],
 'company.knowledge':['project_id'],'company.draft':['project_id','body'],
 'company.approve':['project_id','task_id','body'],'company.request':['project_id','task_id','body'],
 'company.cancel':['project_id','task_id','body'],
};
class BoundaryError extends Error {constructor(message='요청 경계를 확인해 주세요.',status=400){super(message);this.code='BOUNDARY_DENIED';this.status=status;}}
function object(value,keys){if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!keys.includes(k)))throw new BoundaryError();}
function string(value,max=20000){if(typeof value!=='string'||value.length>max||value.includes('\0'))throw new BoundaryError();}
function list(value,max=50){if(!Array.isArray(value)||value.length>max)throw new BoundaryError();for(const v of value)string(v,32768);}
function validateAction(action,payload={}){
 if(!Object.hasOwn(schemas,action))throw new BoundaryError('지원하지 않는 작업입니다.',403);
 object(payload,schemas[action]);
 if(action==='local.room'){
  string(payload.projectId,180);string(payload.op,20);string(payload.revision,64);
  try{require('./team-room.cjs').validate(payload);}catch(e){throw new BoundaryError(e.code==='TEAM_ROOM'?e.message:undefined);}
  return payload;
 }
 if(action.startsWith('personal.')){
  const id=v=>{if(typeof v!=='string'||! /^[a-f0-9]{32}$/.test(v))throw new BoundaryError();};
  if(action==='personal.attach'){id(payload.workId);if(payload.artifactId!==null)id(payload.artifactId);if(!Number.isSafeInteger(payload.revision)||payload.revision<0)throw new BoundaryError();}
  if(action==='personal.brief'){id(payload.workId);list(payload.knowledgeIds,10);payload.knowledgeIds.forEach(id);}
  if(action==='personal.export')id(payload.workId);
  if(action==='personal.change'){
   const operations={create:['revision','title','goal'],goal:['revision','workId','title','goal'],status:['revision','workId','status'],learn:['revision','workId','content'],requirement:['revision','workId','criterion'],knowledge:['revision','title','content'],review:['revision','workId','criterionId','artifactId','status','note'],opinion:['revision','workId','artifactId','provider','note'],template:['revision','workId','name'],repeat:['revision','templateId']};
   if(!Object.hasOwn(operations,payload.op))throw new BoundaryError();object(payload.body,operations[payload.op]);if(JSON.stringify(payload.body).length>16000||!Number.isSafeInteger(payload.body.revision)||payload.body.revision<0)throw new BoundaryError();
   for(const key of ['workId','criterionId','artifactId','templateId'])if(key in payload.body)id(payload.body[key]);
   for(const key of ['title','goal','content','status','note','name','provider'])if(key in payload.body)string(payload.body[key],4000);
   if(payload.op==='requirement'){const c=payload.body.criterion;object(c,['label','kind','fact','operator','value']);string(c.label,300);if(!['human','machine','literal'].includes(c.kind))throw new BoundaryError();if(c.kind==='machine'){string(c.fact,80);string(c.operator,10);if(!Number.isSafeInteger(c.value)||c.value<0)throw new BoundaryError();}else if(c.kind==='literal'){string(c.value,300);if(c.fact!==null||c.operator!==null)throw new BoundaryError();}else if(c.fact!==null||c.operator!==null||c.value!==null)throw new BoundaryError();}
  }
  return payload;
 }

 if(action==='artifact.export'){string(payload.sha256,64);string(payload.inspectedAt,64);if(!/^[a-f0-9]{64}$/.test(payload.sha256)||!Number.isFinite(Date.parse(payload.inspectedAt)))throw new BoundaryError();return payload;}
 if(action.startsWith('playground.')){if(action==='playground.run'){string(payload.requestId,100);if(!/^[\w-]{1,100}$/.test(payload.requestId))throw new BoundaryError();string(payload.text,2000);list(payload.selectionIds,20);if(!payload.selectionIds.length||new Set(payload.selectionIds).size!==payload.selectionIds.length||payload.selectionIds.some(id=>!/^[-a-f0-9]{36}$/.test(id)))throw new BoundaryError();}if(action==='playground.save'&&(typeof payload.id!=='string'||!/^[-a-f0-9]{36}$/.test(payload.id)))throw new BoundaryError();return payload;}
 if(action==='local.editor.open'){string(payload.projectId,200);if(payload.cwd!==undefined)string(payload.cwd,32768);require('./local-editor.cjs').validFile(payload.file);}
 if(action==='local.editor.save'){string(payload.ticketId,200);string(payload.text,1024*1024);if(Buffer.byteLength(payload.text)>1024*1024)throw new BoundaryError();}
 if(action==='local.git'){
  if(Object.hasOwn(payload,'file'))require('./local-file-review.cjs').reviewPath(payload.file);
  if(Object.hasOwn(payload,'includeHistory')&&typeof payload.includeHistory!=='boolean')throw new BoundaryError();
 }
 if(action.startsWith('local.')){
  if(action==='local.schedule.pickInputs'){string(payload.projectId,200);string(payload.workflowId,200);}
  if(action==='local.schedule.prepare'){string(payload.projectId,200);string(payload.workflowId,200);if(payload.inputSelectionId!==undefined)string(payload.inputSelectionId,200);require('./local-schedules.cjs').validateRule(payload);if(!Number.isSafeInteger(payload.maxRuns)||payload.maxRuns<1||payload.maxRuns>30)throw new BoundaryError();}
  if(action==='local.schedule.create'){string(payload.quoteId,200);if(payload.confirmed!==true)throw new BoundaryError();}
  if(['local.schedule.pause','local.schedule.resume','local.schedule.archive','local.schedule.unarchive'].includes(action)){string(payload.scheduleId,200);if(!Number.isSafeInteger(payload.revision)||payload.revision<1||action==='local.schedule.resume'&&payload.confirmed!==true)throw new BoundaryError();}
  if(action==='local.companion.preview'){list(payload.projectIds,10);if(payload.projectIds.some(id=>!id||id.length>128))throw new BoundaryError();}
  if(action==='local.batch.prepare'){if(!Array.isArray(payload.items)||payload.items.length<2||payload.items.length>5)throw new BoundaryError();for(const i of payload.items){object(i,['projectId','workflowId']);string(i.projectId,200);string(i.workflowId,200);}}
  if(action==='local.batch.start'){string(payload.quoteId,200);if(payload.confirmed!==true||!Number.isSafeInteger(payload.maxProviderRequests)||payload.maxProviderRequests<1||payload.maxProviderRequests>65)throw new BoundaryError();}
  if(['local.batch.stop','local.batch.resume'].includes(action))string(payload.batchId,200);
  for(const key of ['projectId','sessionId','runId','requestId','provider','cwd','worktreePath','path','planId','preferred'])if(key in payload)string(payload[key],32768);
  if('version'in payload&&(!Number.isSafeInteger(payload.version)||payload.version<1))throw new BoundaryError();
  if('tasks'in payload){if(!Array.isArray(payload.tasks)||payload.tasks.length>12)throw new BoundaryError();for(const t of payload.tasks){object(t,['id','agentId','manifestHash','provider','scope','dependsOn','workspace']);for(const k of ['id','agentId','manifestHash','provider','workspace'])string(t[k],200);string(t.scope,20000);list(t.dependsOn,12);}}
  if('freshnessOnly'in payload&&typeof payload.freshnessOnly!=='boolean')throw new BoundaryError();
  if('enabled'in payload&&typeof payload.enabled!=='boolean')throw new BoundaryError();
  for(const k of ['workflowId','name','uiStartId','continuePlanId','repeatWorkflowId','repeatStamp'])if(k in payload)string(payload[k],200);
  if('previewId'in payload)string(payload.previewId,200);
  if(action==='local.session.create'&&'handoff'in payload){
   const h=payload.handoff;object(h,['sessionId','planId','stamp']);
   if(('sessionId'in h)===('planId'in h)||'worktreePath'in payload)throw new BoundaryError();
   const id=h.sessionId??h.planId;string(id,200);string(h.stamp,4096);
   if(!id.trim()||!h.stamp)throw new BoundaryError();
  }
  if('text'in payload)string(payload.text,action==='local.clipboard.write'?500000:100000);
  if('executionMode'in payload&&!['AUTO','PLANNING','DEVELOPMENT','DOCUMENTATION'].includes(payload.executionMode))throw new BoundaryError();
  if('permission'in payload&&!['MANUAL','PROJECT_AUTO','FULL_ACCESS'].includes(payload.permission))throw new BoundaryError();
  if(action==='local.workflow.configure'){
   if(payload.permission==='FULL_ACCESS')throw new BoundaryError('전체 허용은 이번 작업에만 적용하세요.');
   if('revoke'in payload&&typeof payload.revoke!=='boolean')throw new BoundaryError();
   if('maxInitialRequests'in payload&&(!Number.isSafeInteger(payload.maxInitialRequests)||payload.maxInitialRequests<1||payload.maxInitialRequests>12))throw new BoundaryError();
   if('maxRework'in payload&&![0,1].includes(payload.maxRework))throw new BoundaryError();
   if('testArgv'in payload)list(payload.testArgv,32);if('protectedPaths'in payload)list(payload.protectedPaths,30);
  }
  if(action==='local.workflow.start'&&payload.permission!=='FULL_ACCESS'&&('consent'in payload||'permissionConfirmed'in payload))throw new BoundaryError('프로젝트 허용 설정을 사용하세요.');
  if(action==='local.workflow.start'){string(payload.expectedGrantId,200);if(!payload.expectedGrantId.trim())throw new BoundaryError();}
  if(action==='local.workflow.start'&&'executionLimits'in payload){object(payload.executionLimits,['maxProviderRequests','maxRework']);if(!Number.isSafeInteger(payload.executionLimits.maxProviderRequests)||payload.executionLimits.maxProviderRequests<1||payload.executionLimits.maxProviderRequests>13||![0,1].includes(payload.executionLimits.maxRework))throw new BoundaryError();}
  if(action==='local.workflow.start'&&(('repeatWorkflowId'in payload)!==('repeatStamp'in payload)||'repeatStamp'in payload&&!/^[a-f0-9]{64}$/.test(payload.repeatStamp)))throw new BoundaryError();
  if(action==='local.workflow.start'&&'allowedChanges'in payload){list(payload.allowedChanges,60);for(const value of payload.allowedChanges)string(value,1024);}
  if(action==='local.workflow.start'&&'completionCriteria'in payload&&!require('./renderer/local-final-report.js').validCompletionCriteria(payload.completionCriteria))throw new BoundaryError();
  if(action==='local.workflow.start'&&'completionChecks'in payload&&!require('./renderer/local-final-report.js').validCompletionChecks(payload.completionCriteria,payload.completionChecks))throw new BoundaryError();
  for(const key of ['consent','allow','confirm','verificationConsent','permissionConfirmed'])if(key in payload&&typeof payload[key]!=='boolean')throw new BoundaryError();
  if(action==='local.verify.configure')object(payload.value,['criteria','policy','budget']);
  if(action.startsWith('local.brain.')){
   string(payload.projectId,200);
   if(action==='local.brain.graph'){if('focus'in payload)string(payload.focus,250);if('limit'in payload&&(!Number.isSafeInteger(payload.limit)||payload.limit<1||payload.limit>500))throw new BoundaryError();if('query'in payload)string(payload.query,2000);}
   if('open'in payload&&typeof payload.open!=='boolean')throw new BoundaryError();
   if('includePersonal'in payload&&typeof payload.includePersonal!=='boolean')throw new BoundaryError();
   if(action==='local.brain.remember'){string(payload.title,200);string(payload.content,12000);if(!['PROJECT','PERSONAL'].includes(payload.scope)||!['AUTO','PLANNING','DEVELOPMENT','DOCUMENTATION'].includes(payload.mode)||!['USER_PROVIDED','DRAFT','FAILED'].includes(payload.kind))throw new BoundaryError();}
   if('candidateId'in payload)string(payload.candidateId,200);
   if('verificationId'in payload)string(payload.verificationId,200);
   if('taskId'in payload)string(payload.taskId,200);
   if('operation'in payload){string(payload.operation,30);if(!(action==='local.brain.attest'?['reference','application']:['promote','disable','correct','share','validate']).includes(payload.operation))throw new BoundaryError();}
   if('query'in payload)string(payload.query,20000);
   if('content'in payload)string(payload.content,20000);
   if('enabled'in payload&&typeof payload.enabled!=='boolean')throw new BoundaryError();
   if(action!=='local.brain.graph'&&'limit'in payload&&(!Number.isInteger(payload.limit)||payload.limit<1||payload.limit>5))throw new BoundaryError();
   if('budget'in payload&&(!Number.isInteger(payload.budget)||payload.budget<600||payload.budget>6000))throw new BoundaryError();
  }
  if('answers'in payload){object(payload.answers,Object.keys(payload.answers||{}));for(const value of Object.values(payload.answers))string(value,20000);}
 }
 if(Buffer.byteLength(JSON.stringify(payload))>1024*1024)throw new BoundaryError();
 if(action==='local.clipboard.write')string(payload.text,500000);
 if(action==='local.link.open'){string(payload.url,8192);let url;try{url=new URL(payload.url);}catch{throw new BoundaryError();}if(!['https:','http:'].includes(url.protocol)||url.username||url.password)throw new BoundaryError();}
 for(const key of ['project_id','task_id'])if(schemas[action].includes(key)&&(!Number.isSafeInteger(payload[key])||payload[key]<1))throw new BoundaryError();
 for(const key of ['instruction','source_id','query','exchange_code'])if(schemas[action].includes(key)&&!(action==='local.brain.list'&&key==='query'&&!(key in payload)))string(payload[key],key==='exchange_code'?1024:20000);
 if(action==='operation.save'&&(!payload.attempt||typeof payload.attempt!=='object'))throw new BoundaryError();
 if(action==='draft.save'){
  for(const key of ['goal','priority'])if(key in payload)string(payload[key],100);
  for(const key of ['outputs','reference_ids'])if(key in payload)list(payload[key]);
 }
 if('criteria'in payload){if(typeof payload.criteria==='string')string(payload.criteria);else list(payload.criteria);}
 if(action==='knowledge.import'){list(payload.selection_ids,20);if(!payload.selection_ids.length||payload.consent!==true)throw new BoundaryError('자료 저장에 동의해 주세요.');}
 if(action==='files.select'){list(payload.paths,20);if(!payload.paths.length)throw new BoundaryError();}
 if(action==='app.language'&&!['en','ko'].includes(payload.language))throw new BoundaryError();
 if(action==='app.preferences.save'&&Object.values(payload).some(v=>typeof v!=='boolean'))throw new BoundaryError();
 if(action.startsWith('company.')&&schemas[action].includes('body')){
  const keys=action==='company.plan'?['instruction','replacements']:action==='company.draft'?['idempotency_key','expected_revision','instruction','criteria','target_commit','parent_task_id','agent_plan_hash','agent_replacements']:
   action==='company.approve'?['idempotency_key','expected_revision','max_micros','project_limit_micros']:['idempotency_key','expected_revision'];
  object(payload.body,keys);
  if(action==='company.plan')string(payload.body.instruction,3000);
  else {string(payload.body.idempotency_key,200);string(payload.body.expected_revision,200);}
  const replacements=payload.body.replacements??payload.body.agent_replacements;
  if(replacements!==undefined){object(replacements,Object.keys(replacements));if(Object.keys(replacements).length>32)throw new BoundaryError();for(const [k,v]of Object.entries(replacements)){string(k,80);string(v,80);}}
  if('agent_plan_hash'in payload.body&&!/^[a-f0-9]{64}$/.test(payload.body.agent_plan_hash))throw new BoundaryError();
  if(action==='company.draft'){string(payload.body.instruction);list(payload.body.criteria,30);string(payload.body.target_commit,40);if(!/^[a-f0-9]{40}$/.test(payload.body.target_commit))throw new BoundaryError();if(payload.body.parent_task_id!==null&&(!Number.isSafeInteger(payload.body.parent_task_id)||payload.body.parent_task_id<1))throw new BoundaryError();}
  if(action==='company.approve')for(const k of ['max_micros','project_limit_micros'])if(!Number.isSafeInteger(payload.body[k])||payload.body[k]<0)throw new BoundaryError();
 }
 return payload;
}
function trustedSender(event,contents){return event.sender===contents&&event.senderFrame===contents.mainFrame&&event.senderFrame.url==='supervisor://app/index.html';}
function assetPath(raw,root){
 if(/(?:^|\/)\.{1,2}(?:\/|$)|%2e|%2f|%5c|\\/i.test(raw))throw new BoundaryError();
 const url=new URL(raw);if(url.protocol!=='supervisor:'||url.hostname!=='app'||url.port||url.username||url.password||url.search||url.hash)throw new BoundaryError();
 const name=decodeURIComponent(url.pathname);
 if(/^\/(?:index\.html|i18n\.js|i18n-en\.js|i18n-en-details\.js|i18n-en-tools\.js|i18n-en-workspace\.js|app\.js|model\.js|experience\.js|components\.js|runtime\.js|local\.js|local-workspace\.js|local-layout\.js|local-approval\.js|local-view\.js|local-artifact-check\.js|local-personal-workspace\.js|team-room\.js|team-room\.css|local-task\.js|local-team\.js|local-conversations\.js|local-final-report\.js|local-product\.js|local-schedule-reasons\.js|local-schedules\.js|local-batches\.js|local-playground\.js|file-tools-contract\.js|local-workflow\.js|local-markdown\.js|local-composition\.js|local-verification\.js|local-brain\.js|local-wiki\.js|local-readable\.js|styles\.css|brand\.css)$/.test(name))return path.join(root,'renderer',name.slice(1));
 if(/^\/assets\/brand\/(?:symbol(?:-small|-reverse)?\.svg|logo-horizontal(?:-reverse)?\.svg|app-icon(?:-small)?\.svg|app-icon-256\.png|app-icon-windows\.ico)$/.test(name))return path.join(root,'renderer',name.slice(1));
 if(/^\/assets\/fonts\/(?:albert-sans-latin-(?:400|500|600)|jetbrains-mono-latin-(?:400|500))-normal\.woff2$/.test(name))return path.join(root,'renderer',name.slice(1));
 if(name==='/vendor/cytoscape-3.34.4.min.js')return path.join(root,'renderer',name.slice(1));
 if(name==='/node_modules/markdown-it/dist/browser/markdown-it.umd.min.js')return path.join(root,name.slice(1));
 if(/^\/node_modules\/@fontsource\/ibm-plex-(?:sans-kr|mono)\/(?:[\w-]+\.css|files\/[\w-]+\.woff2?)$/.test(name))return path.join(root,name.slice(1));
 throw new BoundaryError();
}
module.exports={validateAction,trustedSender,assetPath,BoundaryError};
