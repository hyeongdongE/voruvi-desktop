const {validateData}=require('./personal-policy.cjs');
const fields=Object.freeze({
 'factory.clarify':['draftId','context'],
 'factory.status':[],'factory.analyze':['text','context'],'factory.pick':[],
 'factory.propose':['text','context','consent','maxUsd','requestId'],'factory.proposal-cancel':[],
 'factory.preview':['text','selectionIds','toolId','version','epoch','keys','mappings','name','update','draftId'],
 'factory.confirm':['token','requestId','approved'],'factory.cancel':['token'],'factory.save':['runId'],
 'factory.restore':['toolId','version','epoch','target','requestId','approved'],'factory.delete':['toolId','version','epoch','approved','requestId'],
 'factory.recover':['toolId','version','epoch','approved','requestId'],'factory.purge':['toolId','version','epoch','approved','requestId']
});
const fail=()=>{throw Error('도구 요청과 승인 범위를 확인해 주세요.');};
function validateFactoryAction(action,p={}){
 if(!Object.hasOwn(fields,action)||!p||typeof p!=='object'||Array.isArray(p))fail();
 validateData(p);for(const k of Object.keys(p))if(!fields[action].includes(k))fail();
 const text=(v,n)=>typeof v==='string'&&v.length>0&&v.length<=n&&!v.includes('\0');
 const id=v=>typeof v==='string'&&/^[a-f0-9]{32}$/.test(v),ver=v=>Number.isSafeInteger(v)&&v>0&&v<=10000;
 if(['factory.analyze','factory.propose'].includes(action)&&!text(p.text,2000))fail();
 if(action==='factory.clarify'&&(!id(p.draftId)||!p.context))fail();
 if(p.context!==undefined){const c=p.context;if(!c||typeof c!=='object'||Array.isArray(c)||Object.keys(c).some(k=>!['inputFormat','deduplicate','keys',...(action==='factory.clarify'?['planAccepted']:[])].includes(k))||c.inputFormat!==undefined&&c.inputFormat!=='CSV'||c.deduplicate!==undefined&&c.deduplicate!=='EXACT'||c.planAccepted!==undefined&&c.planAccepted!==true||c.keys!==undefined&&(!Array.isArray(c.keys)||c.keys.length>40||!c.keys.every(k=>text(k,80))||new Set(c.keys).size!==c.keys.length))fail();}
 if(action==='factory.propose'&&(p.consent!==true||!Number.isFinite(p.maxUsd)||p.maxUsd<=0||p.maxUsd>1||!text(p.requestId,100)||!/^[\w-]+$/.test(p.requestId)))fail();
 if(action==='factory.preview'){
  if(!Array.isArray(p.selectionIds)||p.selectionIds.length<1||p.selectionIds.length>8||new Set(p.selectionIds).size!==p.selectionIds.length||!p.selectionIds.every(id))fail();
  if(p.text!==undefined&&!text(p.text,2000)||p.toolId!==undefined&&!id(p.toolId)||p.version!==undefined&&!ver(p.version)||p.toolId!==undefined&&(p.version===undefined||!Number.isSafeInteger(p.epoch)||p.epoch<1)||p.name!==undefined&&!text(p.name,80)||p.update!==undefined&&typeof p.update!=='boolean')fail();
  if(p.draftId!==undefined&&!id(p.draftId))fail();
  if(p.keys!==undefined&&(!Array.isArray(p.keys)||!p.keys.length||p.keys.length>40||!p.keys.every(v=>text(v,80))||new Set(p.keys).size!==p.keys.length))fail();
  if(p.mappings!==undefined&&(!Array.isArray(p.mappings)||p.mappings.length>8||p.mappings.some(m=>!m||typeof m!=='object'||Array.isArray(m)||Object.keys(m).length>40||Object.entries(m).some(([k,v])=>!text(k,80)||!text(v,80)))))fail();
 }
 if(['factory.confirm','factory.cancel'].includes(action)&&!id(p.token))fail();
 if(['factory.confirm','factory.restore','factory.delete','factory.recover','factory.purge'].includes(action)&&(!text(p.requestId,100)||!/^[\w-]+$/.test(p.requestId)))fail();
 if(['factory.confirm','factory.restore','factory.delete','factory.recover','factory.purge'].includes(action)&&p.approved!==true)fail();
 if(['factory.restore','factory.delete','factory.recover','factory.purge'].includes(action)&&(!id(p.toolId)||!ver(p.version)||!Number.isSafeInteger(p.epoch)||p.epoch<1))fail();
 if(action==='factory.restore'&&!ver(p.target)||action==='factory.save'&&!id(p.runId))fail();
 return p;
}
module.exports={fields,validateFactoryAction};
