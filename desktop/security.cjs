const path=require('node:path');
const schemas={
 'runtime.probe':[],'operation.load':[],'operation.save':['attempt'],'operation.clear':[],
 'app.status':[], 'app.retry':[], 'app.diagnostics':[], 'app.preferences':[], 'app.preferences.save':['sidebar_collapsed','notifications'],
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
 if(Buffer.byteLength(JSON.stringify(payload))>1024*1024)throw new BoundaryError();
 for(const key of ['project_id','task_id'])if(schemas[action].includes(key)&&(!Number.isSafeInteger(payload[key])||payload[key]<1))throw new BoundaryError();
 for(const key of ['instruction','source_id','query','exchange_code'])if(schemas[action].includes(key))string(payload[key],key==='exchange_code'?1024:20000);
 if(action==='operation.save'&&(!payload.attempt||typeof payload.attempt!=='object'))throw new BoundaryError();
 if(action==='draft.save'){
  for(const key of ['goal','priority'])if(key in payload)string(payload[key],100);
  for(const key of ['outputs','reference_ids'])if(key in payload)list(payload[key]);
 }
 if('criteria'in payload){if(typeof payload.criteria==='string')string(payload.criteria);else list(payload.criteria);}
 if(action==='knowledge.import'){list(payload.selection_ids,20);if(!payload.selection_ids.length||payload.consent!==true)throw new BoundaryError('자료 저장에 동의해 주세요.');}
 if(action==='files.select'){list(payload.paths,20);if(!payload.paths.length)throw new BoundaryError();}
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
 if(/^\/(?:index\.html|app\.js|model\.js|experience\.js|components\.js|runtime\.js|styles\.css)$/.test(name))return path.join(root,'renderer',name.slice(1));
 if(/^\/node_modules\/@fontsource\/ibm-plex-(?:sans-kr|mono)\/(?:[\w-]+\.css|files\/[\w-]+\.woff2?)$/.test(name))return path.join(root,name.slice(1));
 throw new BoundaryError();
}
module.exports={validateAction,trustedSender,assetPath,BoundaryError};
