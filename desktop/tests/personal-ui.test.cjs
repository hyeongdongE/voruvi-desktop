const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {validatePersonalAction}=require('../personal-policy.cjs');
test('native boundary rejects direct paths, model calls, unknown keys and non-JSON values',()=>{
 for(const [action,payload]of [['import.preview',{path:'C:/private'}],['provider.run',{}],['tool.query',{toolId:'x',path:'C:/private'}],['row.write',{values:{x:NaN}}],['row.write',{values:{x:Infinity}}],['row.write',{values:{x:undefined}}]])assert.throws(()=>validatePersonalAction(action,payload));
 assert.doesNotThrow(()=>validatePersonalAction('row.write',{values:{x:0,y:false,z:null},epoch:1,opId:'x',toolId:'x'}));
});
test('sparse arrays and oversized structures are rejected before serialization allocation',()=>{
 const original=JSON.stringify;let serialized=false;JSON.stringify=()=>{serialized=true;throw Error('serialization should not be reached');};
 try{assert.throws(()=>validatePersonalAction('change.preview',{operations:new Array(2**28)}));assert.equal(serialized,false);}finally{JSON.stringify=original;}
 const values=Object.fromEntries(Array.from({length:65},(_,n)=>['x'+n,1]));assert.throws(()=>validatePersonalAction('row.write',{values}));
 let deep=1;for(let i=0;i<18;i++)deep={x:deep};assert.throws(()=>validatePersonalAction('row.write',{values:deep}));
 assert.throws(()=>validatePersonalAction('row.write',{values:{x:'가'.repeat(100000)}}));
});
test('experimental UI has its own entry and renderer; original default main is not rerouted',()=>{
 assert.ok(fs.existsSync(path.join(__dirname,'../personal-main.cjs')),'separate experimental native entry missing');
 const main=fs.readFileSync(path.join(__dirname,'../main.cjs'),'utf8');assert.doesNotMatch(main,/personal_tools|personal-main/);
 const entry=fs.readFileSync(path.join(__dirname,'../personal-main.cjs'),'utf8');assert.match(entry,/VORUVI_PERSONAL_STATE/);assert.match(entry,/contextIsolation:true/);assert.match(entry,/nodeIntegration:false/);assert.match(entry,/connect-src 'none'/);assert.doesNotMatch(entry,/local-providers|LocalRuntime|shell\.openExternal/);
 const html=fs.readFileSync(path.join(__dirname,'../renderer/personal/index.html'),'utf8');assert.match(html,/id="help"[^>]*hidden/);assert.match(html,/AI 연결 전/);assert.doesNotMatch(html,/<script[^>]+https:/);
});
