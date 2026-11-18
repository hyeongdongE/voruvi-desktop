// User-selected content-free diagnostics, never a backup or an entitlement authority.
const policy=require('./local-provider-policy.cjs');
const fs=require('node:fs/promises'),{randomUUID}=require('node:crypto');
const rows=v=>Array.isArray(v)?v:[];
const tally=(items,read,allowed)=>{const out={};for(const v of rows(items)){const raw=read(v),key=allowed.includes(raw)?raw:'UNKNOWN';out[key]=(out[key]||0)+1;}return out;};
const version=v=>typeof v==='string'&&/^\d{1,4}\.\d{1,4}\.\d{1,4}(?:-[A-Za-z0-9.-]{1,32})?$/.test(v)?v:'UNKNOWN';
function report(snapshot={},app={}){
 const providers=[];for(const provider of ['codex','claude']){const p=rows(snapshot.providers).find(p=>p?.provider===provider);if(p)providers.push({provider,version:version(p.version),available:p.available===true,authenticated:p.authenticated===true,authMethod:policy.review(provider,p.authMethod).method,commercial:'NOT_CONFIRMED'});}
 return {format:'voruvi-support-v1',createdAt:new Date().toISOString(),app:{version:version(app.version),platform:['win32','darwin','linux'].includes(app.platform)?app.platform:'UNKNOWN',arch:['x64','arm64'].includes(app.arch)?app.arch:'UNKNOWN'},counts:{projects:rows(snapshot.projects).length,sessions:rows(snapshot.sessions).length,plans:rows(snapshot.plans).length},sessions:tally(snapshot.sessions,v=>v?.state,['CREATED','STARTING','RUNNING','WAITING_APPROVAL','INTERRUPTING','COMPLETED','FAILED','RECOVERABLE','INTERRUPTED']),plans:tally(snapshot.plans,v=>v?.state,['DRAFT','RUNNING','COMPLETED','FAILED','PAUSED','STOPPED','CANCELLED']),verification:tally(snapshot.plans,v=>v?.checks?.status,['NOT_RUN','PASS','FAIL','BLOCKED','INCONCLUSIVE','STALE']),providers,storageIssue:!!snapshot.storageError,freshness:['CHECKING','ERROR','READY'].includes(snapshot.sourceFreshness?.phase)?snapshot.sourceFreshness.phase:'UNKNOWN',userAttentionSeconds:'UNKNOWN',uploaded:false};
}
const filename=()=>`voruvi-support-${new Date().toISOString().replace(/[:.]/g,'-')}-${randomUUID().slice(0,8)}.json`;
async function save(data,selection){if(selection?.canceled||!selection?.filePath)return {saved:false};try{await fs.writeFile(selection.filePath,JSON.stringify(data,null,2),{encoding:'utf8',flag:'wx'});return {saved:true};}catch(error){if(error.code==='EEXIST')return {saved:false,reason:'EXISTS'};throw error;}}
module.exports={report,filename,save};
