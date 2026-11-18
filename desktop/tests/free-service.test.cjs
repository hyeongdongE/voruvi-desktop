const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const membership=require('../local-membership.cjs'),{validateAction}=require('../security.cjs');
function product(){const root={SupervisorModel:{escape:v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;')}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/local-product.js'),'utf8'),root);return root.SupervisorProduct;}
test('all app capabilities remain free for every legacy record without modifying stored data',()=>{
 for(const record of [null,{kind:'DEVELOPMENT_PLUS',issuedAt:1000,expiresAt:1000+14*86400000},{tier:'PLUS',paid:true}])for(const development of [false,true]){
  const before=JSON.stringify(record),m=membership.view(record,{development,now:1001});
  assert.equal(m.tier,'FREE');assert.equal(m.label,'Voruvi');assert.equal(m.paid,false);assert.equal(m.checkoutAvailable,false);assert.equal(m.developmentAvailable,false);assert.equal(m.expiresAt,null);assert.equal(m.price.mode,'FREE');assert.equal(m.price.providerIncluded,false);assert.equal(m.managedAI.available,false);assert.ok(Object.values(m.features).every(Boolean));assert.equal(JSON.stringify(record),before);
 }
});
test('retired subscription activation is unavailable through both legacy helper and public IPC',()=>{
 assert.throws(()=>membership.developmentGrant(true,{development:true}),/멤버십|중단/);
 assert.throws(()=>validateAction('local.membership.development',{enabled:true}));
 const handlers=product().wire({}, {call:()=>{throw Error('No activation call allowed');},render(){}}).handlers;
 assert.equal(handlers['product-plus-on'],undefined);assert.equal(handlers['product-plus-off'],undefined);
});
test('records page keeps export and saved requests without subscriptions, trials or credit promotion',()=>{
 const s={localProjectId:'p',local:{membership:{developmentAvailable:true,label:'OLD_PLUS'},reusableRequests:[{id:'w',projectId:'p',name:'저장한 요청',text:'원문 보존'}]}};
 const before=JSON.stringify(s),html=product().billing(s);assert.match(html,/내 기록/);assert.match(html,/무료/);assert.match(html,/사용료는 별도/);assert.match(html,/product-records/);assert.match(html,/product-use/);assert.match(html,/원문 보존/);assert.doesNotMatch(html,/Plus|Free|멤버십|크레딧|14일|구독|product-plus|checkout|OLD_PLUS/);assert.equal(JSON.stringify(s),before);
});
