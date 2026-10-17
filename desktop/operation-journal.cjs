const fs=require('node:fs/promises'),path=require('node:path'),{randomUUID}=require('node:crypto');
const {validateAction,BoundaryError}=require('./security.cjs');
const fail=()=>new BoundaryError('이전 요청의 로컬 복구 기록을 확인할 수 없어요. 원본을 보존하고 진단을 확인하세요.',409);
function validate(value){
 const object=(v,keys)=>{if(!v||typeof v!=='object'||Array.isArray(v)||Object.keys(v).some(k=>!keys.includes(k)))throw fail();};
 object(value,['action','payload','owner','copy','status','result','review_plan']);
 if(!['draft','approve','request','cancel'].includes(value.action)||!['OUTCOME_UNKNOWN','REFRESH_FAILED'].includes(value.status))throw fail();
 validateAction('company.'+value.action,value.payload);object(value.owner,['principal','company','session']);
 if(Object.keys(value.owner).length!==3||Object.values(value.owner).some(v=>typeof v!=='string'||v.length>200))throw fail();
 object(value.copy,['kind','title','projectId','projectName','taskId','taskName','parentTaskId','parentTaskName','contractVersion','principalName','sessionExpires','principal','requestText','criteria','contractHash','targetCommit','facts','authGeneration','maxMicros','projectLimitMicros','planHash']);
 if(value.copy.kind!==value.action||value.copy.projectId!==value.payload.project_id||!Array.isArray(value.copy.facts))throw fail();
 if(value.result){object(value.result,['task_id','receipt_id']);if(!Number.isSafeInteger(value.result.task_id)||value.result.task_id<1||value.result.receipt_id!==null&&typeof value.result.receipt_id!=='string')throw fail();}
 const c=value.copy,b=value.payload.body,plan=value.review_plan;
 if(c.planHash||b.agent_plan_hash){
  object(plan,['plan_hash','replacements','required_permissions','selected']);
  if(plan.plan_hash!==c.planHash||!Array.isArray(plan.selected)||!Array.isArray(plan.required_permissions))throw fail();
  for(const item of plan.selected){object(item,['agent_id','version','display_name','required_permissions']);if(['agent_id','version','display_name'].some(k=>typeof item[k]!=='string')||!Array.isArray(item.required_permissions))throw fail();}
  if(value.action==='draft'&&(plan.plan_hash!==b.agent_plan_hash||JSON.stringify(plan.replacements)!==JSON.stringify(b.agent_replacements)))throw fail();
 }else if(plan)throw fail();
 if(c.contractHash!==b.expected_revision||c.principal!==value.owner.principal)throw fail();
 if(value.action==='draft'){
  if(c.taskId!==null||c.parentTaskId!==b.parent_task_id||c.requestText!==b.instruction||JSON.stringify(c.criteria)!==JSON.stringify(b.criteria)||c.targetCommit!==b.target_commit)throw fail();
 }else if(c.taskId!==value.payload.task_id)throw fail();
 if(value.action==='approve'&&(c.maxMicros!==b.max_micros||c.projectLimitMicros!==b.project_limit_micros))throw fail();
 if(value.status==='OUTCOME_UNKNOWN'&&value.result||value.status==='REFRESH_FAILED'&&!value.result)throw fail();
 if(value.result&&value.action!=='draft'&&value.result.task_id!==value.payload.task_id)throw fail();
 const encoded=JSON.stringify(value);if(Buffer.byteLength(encoded)>65536)throw fail();
 return JSON.parse(encoded);
}
class OperationJournal{
 constructor(root){this.root=path.resolve(root);this.file=path.join(this.root,'operation.json');this.queue=Promise.resolve();}
 async safe(){for(let current=this.file;;current=path.dirname(current)){const st=await fs.lstat(current).catch(e=>{if(e.code==='ENOENT')return null;throw e;});if(st&&(st.isSymbolicLink()||st.isFile()&&st.nlink!==1))throw fail();if(path.dirname(current)===current)break;}}
 async load(){await this.safe();let bytes;try{bytes=await fs.readFile(this.file);}catch(e){if(e.code==='ENOENT')return {attempt:null};throw fail();}if(bytes.length>65536)throw fail();try{return {attempt:validate(JSON.parse(bytes))};}catch{throw fail();}}
 async save(attempt){const value=validate(attempt);const next=this.queue.catch(()=>{}).then(async()=>{const old=(await this.load()).attempt;if(old&&JSON.stringify([old.action,old.payload,old.owner,old.copy,old.review_plan])!==JSON.stringify([value.action,value.payload,value.owner,value.copy,value.review_plan]))throw fail();if(old?.status==='REFRESH_FAILED'&&(value.status!=='REFRESH_FAILED'||JSON.stringify(old.result)!==JSON.stringify(value.result)))throw fail();await this.safe();const temporary=path.join(this.root,'operation-'+randomUUID()+'.tmp');try{const handle=await fs.open(temporary,'wx',0o600);try{await handle.writeFile(JSON.stringify(value));await handle.sync();}finally{await handle.close();}await fs.rename(temporary,this.file);}finally{await fs.unlink(temporary).catch(()=>{});}return {saved:true};});this.queue=next;return next;}
 clear(){const next=this.queue.catch(()=>{}).then(async()=>{await this.safe();await fs.unlink(this.file).catch(e=>{if(e.code!=='ENOENT')throw e;});return {cleared:true};});this.queue=next;return next;}
}
module.exports={OperationJournal,validate};
