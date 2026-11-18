// Native selected-file capabilities. All definitions/results use the existing desktop engine.
const path=require('node:path'),{randomBytes,createHash}=require('node:crypto');
const {readFile,saveNewFile}=require('./local-playground.cjs');
const sha=b=>createHash('sha256').update(b).digest('hex');
const fail=message=>Object.assign(Error(message),{code:'TOOL_INPUT_REJECTED',status:400});
class FactoryHost{
 constructor({store,now=Date.now}){this.store=store;this.now=now;this.tickets=new Map();this.previews=new Map();this.closed=false;this.flight=null;}
 serial(work){if(this.closed||this.flight)return Promise.reject(fail(this.closed?'앱을 종료하고 있습니다.':'현재 도구 작업을 기다려 주세요.'));this.flight=Promise.resolve().then(work).catch(error=>{const messages={ENOENT:'선택한 파일이나 저장 폴더가 없습니다. 다시 선택해 주세요.',EACCES:'이 파일 또는 폴더에 접근할 권한이 없습니다.',EPERM:'파일이 잠겨 있거나 접근 권한이 없습니다.',EEXIST:'같은 이름의 파일이 있어요. 원본을 덮어쓰지 않았습니다. 다른 이름으로 저장해 주세요.',EIO:'저장 장치에서 작업을 완료하지 못했습니다. 원본은 보존했습니다.'};if(messages[error.code])error.message=messages[error.code];throw error;}).finally(()=>{this.flight=null;});return this.flight;}
 async snapshot(){return {...await this.store('factory.status',{}),busy:!!this.flight};}
 async files(ids){
  if(!Array.isArray(ids)||!ids.length||ids.length>8||new Set(ids).size!==ids.length)throw fail('파일 선택을 확인해 주세요.');
  const inputs=[];let total=0;
  for(const id of ids){const t=this.tickets.get(id);if(!t||this.now()-t.at>600000)throw fail('선택한 파일이 만료됐습니다. 다시 선택해 주세요.');
   const r=await readFile(t.path,512*1024);total+=r.bytes.length;if(r.hash!==t.hash||r.stamp!==t.stamp)throw fail('선택한 파일이 바뀌었습니다. 다시 선택해 주세요.');if(total>1536*1024)throw fail('전체1.5MiB까지 지원합니다.');inputs.push({name:t.name,data:r.bytes.toString('base64')});
  }return inputs;
 }
 pick(paths){return this.serial(async()=>{
  if(!Array.isArray(paths)||paths.length<1||paths.length>8||new Set(paths.map(p=>typeof p==='string'?p.toLowerCase():p)).size!==paths.length)throw fail('서로 다른 CSV를1~8개 선택해 주세요.');
  for(const[id,t]of this.tickets)if(this.now()-t.at>600000)this.tickets.delete(id);
  if(this.tickets.size+paths.length>64)throw fail('파일 선택 한도입니다. 앱을 다시 열어 주세요.');
  const staged=[];let total=0;
  for(const file of paths){if(typeof file!=='string'||!path.isAbsolute(file)||path.extname(file).toLowerCase()!=='.csv')throw fail('직접 고른 CSV 파일만 사용할 수 있습니다.');const r=await readFile(file,512*1024);total+=r.bytes.length;if(total>1536*1024)throw fail('전체1.5MiB까지 지원합니다.');staged.push({id:randomBytes(16).toString('hex'),path:path.resolve(file),name:path.basename(file),hash:r.hash,stamp:r.stamp,at:this.now(),bytes:r.bytes});}
  const parsed=await this.store('factory.inspect',{inputs:staged.map(t=>({name:t.name,data:t.bytes.toString('base64')}))});
  for(const t of staged){delete t.bytes;this.tickets.set(t.id,t);}
  return {files:staged.map((t,i)=>({...parsed.files[i],id:t.id}))};
 });}
 preview(payload){return this.serial(async()=>{
  const {selectionIds,...rest}=payload,inputs=await this.files(selectionIds);
  const result=await this.store('factory.preview',{...rest,inputs});
  while(this.previews.size>=4)this.previews.delete(this.previews.keys().next().value);
  this.previews.set(result.token,{ids:[...selectionIds],toolId:rest.toolId||null,at:this.now()});return result;
 });}
 confirm(payload){return this.serial(async()=>{
  if(payload.approved!==true)throw fail('결과와 권한을 확인해 주세요.');
  const old=await this.store('factory.receipt',payload);
  if(old?.found)return old.result;
  const preview=this.previews.get(payload.token);if(!preview||this.now()-preview.at>600000)throw fail('미리보기를 다시 만들어 주세요.');
  await this.files(preview.ids);
  const result=await this.store('factory.confirm',payload);
  this.previews.delete(payload.token);return result;
 });}
 async cancel(payload){this.previews.delete(payload.token);return this.store('factory.cancel',payload);}
 save(runId,selection){return this.serial(async()=>{const result=await this.store('factory.output',{runId}),bytes=Buffer.from(result.data,'base64');if(sha(bytes)!==result.sha256)throw fail('결과가 바뀌었습니다. 저장하지 않았습니다.');return saveNewFile(bytes,selection);});}
 restore(payload){return this.serial(()=>this.store('factory.restore',payload));}
 delete(payload){return this.serial(async()=>{const result=await this.store('factory.delete',payload);for(const[token,p]of this.previews)if(p.toolId===payload.toolId)this.previews.delete(token);return result;});}
 recover(payload){return this.serial(()=>this.store('factory.recover',payload));}
 purge(payload){return this.serial(()=>this.store('factory.purge',payload));}
 async close(){this.closed=true;await this.flight?.catch(()=>{});this.tickets.clear();this.previews.clear();}
}
module.exports={FactoryHost};
