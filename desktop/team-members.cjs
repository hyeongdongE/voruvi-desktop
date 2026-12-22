'use strict';
// Git controls access. The owner signs the directory. Participation and links
// are informational, never authority to run tools or approve a change.
const crypto=require('node:crypto');
const {hash,check}=require('./team-git.cjs');
const providers=['codex','claude'];
const token=()=>crypto.randomBytes(24).toString('hex');
const unique=values=>new Set(values).size===values.length;
const label=v=>typeof v==='string'&&v.trim()===v&&v.length>0&&v.length<=60&&!/[\x00-\x1f\x7f]/.test(v);
const bytes=v=>Buffer.from(JSON.stringify(v));
const manifest=s=>s.doc.workspace.value;
function sign(s,value){
 s.doc.workspace={value,signature:crypto.sign(null,bytes(value),s.secret).toString('base64')};
}
function create(s,{name,lead}){
 check(label(name)&&label(lead),'워크스페이스 이름과 표시 이름을 입력하세요.');
 s.member='owner';s.codes={};s.doc.members=[];
 sign(s,{name,lead,version:1,slots:[]});
 update(s,{sessions:[]});
}
function verify(doc,pub,keys){
 if(doc.workspace===undefined){check(doc.members===undefined);return;}
 keys(doc.workspace,{value:null,signature:128});
 const v=doc.workspace.value;
 keys(v,{name:60,lead:60,version:null,slots:null});
 check(label(v.name)&&label(v.lead)&&Number.isSafeInteger(v.version)&&v.version>0&&
  crypto.verify(null,bytes(v),pub,Buffer.from(doc.workspace.signature,'base64')),'워크스페이스 초대 정보를 확인할 수 없습니다.');
 check(Array.isArray(v.slots)&&v.slots.length<=99&&Array.isArray(doc.members)&&doc.members.length<=100);
 const ids=['owner'],names=[v.lead];
 for(const slot of v.slots){
  keys(slot,{id:64,name:60});check(/^[0-9a-f]{64}$/.test(slot.id)&&label(slot.name));
  ids.push(slot.id);names.push(slot.name);
 }
 check(unique(ids)&&unique(names),'중복된 팀원이 있습니다.');
 for(const m of doc.members){
  keys(m,{id:64,profile:64,links:null,at:32});
  check(ids.includes(m.id)&&Array.isArray(m.links)&&m.links.length<=40&&/^[a-f0-9]{64}$/.test(m.profile));
  for(const a of m.links){
   keys(a,{task:32,provider:8,stamp:64});
   check(/^[\w-]+$/.test(a.task)&&providers.includes(a.provider)&&/^[a-f0-9]{64}$/.test(a.stamp));
  }
 }
 check(unique(doc.members.map(m=>m.id)));
}
function invite(s,names){
 check(s.secret&&s.remote&&s.doc.workspace,'워크스페이스를 먼저 공유하세요.');
 const v=manifest(s),list=names.split('\n').map(n=>n.trim()).filter(Boolean);
 check(list.length>0&&list.every(label)&&v.slots.length+list.length<=99,'표시 이름을 한 줄에 한 명씩 입력하세요. 최대 99명을 초대할 수 있습니다.');
 check(unique([v.lead,...v.slots.map(a=>a.name),...list]),'이미 사용 중인 표시 이름입니다. 구분할 수 있게 입력하세요.');
 const slots=list.map(name=>{
  const code='VOR1-'+s.pin+'-'+token(),id=hash(code);
  s.codes[id]=code;return {name,id};
 });
 sign(s,{...v,version:v.version+1,slots:[...v.slots,...slots]});
}
function cancel(s,id){
 check(s.secret&&s.doc.workspace&&!s.doc.members.some(m=>m.id===id),'이미 참여한 팀원입니다.');
 const v=manifest(s);check(v.slots.some(a=>a.id===id),'초대를 다시 확인하세요.');
 delete s.codes[id];sign(s,{...v,version:v.version+1,slots:v.slots.filter(a=>a.id!==id)});
}
function claim(doc,pin,code){
 const slot=doc.workspace?.value.slots.find(a=>a.id===hash(code));
 check(slot&&code.startsWith('VOR1-'+pin+'-'),'초대 코드와 프로젝트 폴더를 확인하세요.');
 check(!doc.members.some(m=>m.id===slot.id),'이미 사용한 초대 코드입니다.');
 return slot;
}
function guard(s,doc){
 if(!s.doc.workspace){check(!doc.workspace);return;}
 const v=manifest(s),next=doc.workspace?.value;
 check(next&&(next.version>v.version||JSON.stringify(next)===JSON.stringify(v)),'이전 초대 정보로 되돌릴 수 없습니다.');
 check(doc.members.some(m=>m.id===s.member&&m.profile===hash(s.profile)),'참여 정보가 변경되었습니다. 팀장에게 확인하세요.');
}
function update(s,state){
 s.profile||=token();
 const links=[];
 for(const a of s.bindings){
  const provider=state.sessions?.find(v=>v.id===a.target)?.provider;
  if(providers.includes(provider)&&!links.some(l=>l.task===a.task&&l.provider===provider&&l.stamp===a.stamp))
   links.push({task:a.task,provider,stamp:a.stamp});
 }
 check(links.length<=40,'이전 연결을 먼저 해제하세요.');
 s.doc.members=s.doc.members.filter(m=>m.id!==s.member);
 s.doc.members.push({id:s.member,links,profile:hash(s.profile),at:new Date().toISOString()});
}
function view(s){
 if(!s.doc.workspace)return null;
 const v=manifest(s);
 return {name:v.name,me:s.member,people:[{id:'owner',name:v.lead},...v.slots].map(slot=>{
  const m=s.doc.members.find(a=>a.id===slot.id);
  return {...slot,joined:!!m,links:m?.links||[],at:m?.at,code:!m&&s.secret?s.codes[slot.id]:undefined};
 })};
}
module.exports={create,verify,invite,cancel,claim,guard,update,view,providers};
