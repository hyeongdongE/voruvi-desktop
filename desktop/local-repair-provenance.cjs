// Observed snapshot intervals, never proof of the causal author of a file.
// This module does not grant Provider, filesystem or Governed authority.
'use strict';
const {randomUUID}=require('node:crypto');
const {hash,changes}=require('./local-verification-io.cjs');
const pathKey=p=>process.platform==='win32'?p.toLowerCase():p;
function fileMap(snapshot){
 if(!snapshot||snapshot.coverage!=='COMPLETE'||snapshot.fileListCoverage==='TRUNCATED'||snapshot.changeListCoverage==='TRUNCATED'||snapshot.head!==null&&!/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(snapshot.head)||!Array.isArray(snapshot.files)||snapshot.files.length>5000||snapshot.fingerprint!==hash(JSON.stringify({head:snapshot.head,files:snapshot.files})))throw Error('INVALID_SNAPSHOT');
 const map=new Map();let total=0,previousPath=null;
 for(const f of snapshot.files){
  if(!f||typeof f.path!=='string'||!f.path||f.path.length>1024||f.path.startsWith('/')||f.path.includes('\\')||f.path.split('/').some(p=>!p||p==='.'||p==='..'||p.toLowerCase()==='.git')||/[:*?<>|"\x00-\x1f]/.test(f.path)||map.has(pathKey(f.path))||previousPath!==null&&previousPath>=f.path)throw Error('INVALID_SNAPSHOT');
  previousPath=f.path;const keys=Object.keys(f).sort().join(',');
  if(Object.hasOwn(f,'missing')?f.missing!==true||keys!=='missing,path':keys!=='bytes,path,sha256'||!/^[a-f0-9]{64}$/.test(f.sha256)||!Number.isSafeInteger(f.bytes)||f.bytes<0||f.bytes>16*1024*1024)throw Error('INVALID_SNAPSHOT');
  total+=f.bytes||0;if(total>256*1024*1024)throw Error('INVALID_SNAPSHOT');map.set(pathKey(f.path),f);
 }
 return map;
}
function assessRepairLineage(input){
 const result={version:1,kind:'OBSERVED_INTERVAL_LINEAGE',authorizesDispatch:false,status:'NEEDS_REVIEW',reason:null,dependencies:[],owners:[],intervalIds:[]};
 const hold=reason=>({...result,reason});
 try{
  const {taskId,taskRunId,contractHash,workspace,criteria,assessment,evidence,attempts,sourceExecutions,snapshot,hostVerificationChanges}=input;
  if(!taskId||!taskRunId||!contractHash||!workspace||!Array.isArray(criteria)||!Array.isArray(assessment?.rows)||!Array.isArray(evidence)||!Array.isArray(attempts)||!Array.isArray(sourceExecutions)||!Array.isArray(hostVerificationChanges))return hold('MISSING_LINEAGE');
  fileMap(snapshot);
  const failed=assessment.rows.filter(r=>r.required&&r.status==='FAIL');if(!failed.length)return hold('NO_REQUIRED_FAILURE');
  for(const row of failed){
   const criterion=criteria.find(c=>c.id===row.criterionId&&c.taskId===taskId&&c.required),ev=evidence.find(e=>e.id===row.evidenceId&&e.criterionId===row.criterionId&&e.status==='FAIL'&&e.sourceFingerprint===snapshot.fingerprint);
   if(!criterion||!ev)return hold('INVALID_FAILURE_EVIDENCE');
   if(criterion.kind==='change_scope')return hold('SCOPE_VIOLATION');
   const direct=['file_exists','file_contains','file_json'].includes(criterion.kind)&&typeof criterion.path==='string'&&criterion.path;
   result.dependencies.push({criterionId:criterion.id,scope:direct?'PATH':'WORKSPACE',paths:direct?[criterion.path]:[]});
  }
  const start=sourceExecutions.findIndex(s=>s.executionId===taskRunId);if(start<0)return hold('MISSING_INTERVAL');
  const sequence=sourceExecutions.slice(start),seen=new Set(),owners=new Map();let previous=null;
  for(const source of sequence){
   if(!source.executionId||source.kind==='EXTERNAL_SOURCE')return hold('UNKNOWN_SOURCE');
   if(seen.has(source.executionId))return hold('DUPLICATE_INTERVAL');seen.add(source.executionId);
   const found=attempts.filter(a=>a.runId===source.executionId&&a.workspace===workspace&&a.contractHash===contractHash&&a.taskId===source.taskId);
   if(found.length!==1)return hold('MISSING_INTERVAL');const attempt=found[0];fileMap(attempt.before);fileMap(attempt.after);
   if(attempt.before.head!==attempt.after.head)return hold('HEAD_CHANGED');
   if(previous&&previous.fingerprint!==attempt.before.fingerprint)return hold('INTERVAL_GAP');
   result.intervalIds.push(attempt.id);
   for(const change of changes(attempt.before,attempt.after)){const k=pathKey(change.path),set=owners.get(k)||new Set();set.add(source.executionId);owners.set(k,set);}
   previous=attempt.after;
  }
  if(!previous||previous.fingerprint!==snapshot.fingerprint)return hold('CURRENT_SNAPSHOT_GAP');
  const relevant=new Set(),workspaceDependency=result.dependencies.some(d=>d.scope==='WORKSPACE');
  if(workspaceDependency)for(const k of owners.keys())relevant.add(k);
  for(const dep of result.dependencies)for(const path of dep.paths)relevant.add(pathKey(path));
  if(hostVerificationChanges.some(c=>workspaceDependency||relevant.has(pathKey(c.path))))return hold('HOST_CHECK_INTERVAL');
  if(!relevant.size)return hold('UNOBSERVED_OWNER');
  const selected=new Set();
  for(const k of relevant){const set=owners.get(k);if(!set?.size)return hold('UNOBSERVED_OWNER');for(const owner of set)selected.add(owner);}
  result.owners=[...selected].sort();
  if(selected.size!==1)return hold('MIXED_OWNERS');if(!selected.has(taskRunId))return hold('DIFFERENT_OWNER');
  return {...result,status:'ELIGIBLE',reason:'OBSERVED_TARGET_INTERVAL'};
 }catch{return hold('INVALID_SNAPSHOT');}
}

// The persisted receipt is descriptive. Only this host object's private Map
// holds authority, and a new instance cannot restore it from a receipt.
class RepairPermits{
 #issued=new Map();
 issue(binding){const bindingHash=hash(JSON.stringify(binding)),receipt=Object.freeze({id:'repair_permit_'+randomUUID(),bindingHash,version:1});this.#issued.set(receipt.id,{bindingHash,deliveryHash:null});return receipt;}
 matches(receipt,binding){return !!receipt&&this.#issued.get(receipt.id)?.bindingHash===receipt.bindingHash&&receipt.bindingHash===hash(JSON.stringify(binding));}
 sealDelivery(receipt,binding,envelope){
  const entry=this.#issued.get(receipt?.id);if(!this.matches(receipt,binding)||entry.deliveryHash!==null)throw Error('Repair delivery cannot be sealed or rebound');
  const serialized=JSON.stringify(envelope);if(typeof serialized!=='string'||Buffer.byteLength(serialized)>1024*1024)throw Error('Repair delivery exceeds its local bound');
  const value=JSON.parse(serialized),freeze=v=>{if(v&&typeof v==='object'){for(const child of Object.values(v))freeze(child);Object.freeze(v);}return v;};
  entry.deliveryHash=hash(serialized);return {value:freeze(value),hash:entry.deliveryHash};
 }
 matchesDelivery(receipt,envelope){const entry=this.#issued.get(receipt?.id);return !!entry&&entry.bindingHash===receipt.bindingHash&&entry.deliveryHash!==null&&envelope!==undefined&&entry.deliveryHash===hash(JSON.stringify(envelope));}
 consume(receipt,binding,envelope){const entry=this.#issued.get(receipt?.id),valid=this.matches(receipt,binding)&&(entry.deliveryHash===null?envelope===undefined:this.matchesDelivery(receipt,envelope));if(receipt?.id)this.#issued.delete(receipt.id);return valid;}
 revoke(receipt){if(receipt?.id)this.#issued.delete(receipt.id);}
 clear(){this.#issued.clear();}
}
module.exports={assessRepairLineage,RepairPermits};
