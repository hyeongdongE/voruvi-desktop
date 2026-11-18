// Historical check references, never permissions or a verdict about current code.
const canonical=value=>JSON.stringify(Object.entries(value||{}).sort(([a],[b])=>a.localeCompare(b)));
function capture(p){return {version:1,sourcePlanId:p.id,contractHash:p.checks?.contract?.hash||null,versions:structuredClone(p.context?.versions||{}),grantId:p.workflow?.grantId||null,provider:p.preferred||null,commands:(p.checks?.contract?.criteria||[]).filter(c=>c.required&&c.kind==='command'&&Array.isArray(c.argv)).map(c=>[...c.argv])};}
const text=(v,max)=>typeof v==='string'&&v.length<=max&&!v.includes('\0');
function validReference(r){return r&&typeof r==='object'&&!Array.isArray(r)&&Object.keys(r).sort().join(',')==='commands,contractHash,grantId,provider,sourcePlanId,version,versions'&&r.version===1&&text(r.sourcePlanId,200)&&!!r.sourcePlanId&&[r.contractHash,r.grantId].every(v=>v===null||text(v,256)&&!!v)&&[null,'codex','claude'].includes(r.provider)&&r.versions&&typeof r.versions==='object'&&!Array.isArray(r.versions)&&Object.keys(r.versions).length<=32&&Object.entries(r.versions).every(([k,v])=>text(k,1024)&&!!k&&text(v,256))&&Array.isArray(r.commands)&&r.commands.length<=24&&r.commands.every(a=>Array.isArray(a)&&a.length>0&&a.length<=128&&a.every(v=>text(v,4096))&&!!a[0].trim());}
function compare(reference,current){
 if(!validReference(reference))return {status:'REFERENCE_UNAVAILABLE',canExecute:false,currentSource:'NOT_RECHECKED',commands:[]};
 const reasons=[];
 if(!Object.keys(reference.versions||{}).length||canonical(reference.versions)!==canonical(current.versions))reasons.push('MANIFEST_CHANGED_OR_UNKNOWN');
 if(!reference.grantId||reference.grantId!==current.grantId)reasons.push('PROJECT_ALLOWANCE_CHANGED_OR_MISSING');
 if(!reference.provider||reference.provider!==current.provider)reasons.push('PROVIDER_CHANGED_OR_UNKNOWN');
 if(!reference.commands.length||!reference.commands.every(argv=>JSON.stringify(argv)===JSON.stringify(current.testArgv)))reasons.push('CHECK_COMMAND_CHANGED_OR_UNKNOWN');
 return {status:reasons.length?'REVIEW_REQUIRED':'MATCHED_DECLARED_CONTEXT',reasons,canExecute:false,currentSource:'NOT_RECHECKED',sourcePlanId:reference.sourcePlanId,contractHash:reference.contractHash,commands:structuredClone(reference.commands)};
}
function restore(items){return items.map(item=>{if(item?.memoryReference&&validReference(item.memoryReference)&&item.memoryReference.sourcePlanId===item.sourcePlanId)return item;if(!item||!Object.hasOwn(item,'memoryReference'))return item;const {memoryReference,...saved}=item;return saved;});}
module.exports={capture,compare,restore};
