const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {fixture}=require('./workflow-fixture.cjs'),outcomes=require('../local-outcomes.cjs');
async function verified(t,{allowedChanges=['answer.txt']}={}){
 const f=await fixture(t);await fs.writeFile(path.join(f.dir,'package.json'),JSON.stringify({name:'synthetic-repeat',scripts:{test:'node check.cjs'}}));
 await fs.writeFile(path.join(f.dir,'check.cjs'),"if(require('node:fs').readFileSync('answer.txt','utf8')!=='OK')process.exit(1)");await fs.writeFile(path.join(f.dir,'answer.txt'),'OK');
 await f.configure({testArgv:[process.execPath,'check.cjs']});
 const finish=async i=>{f.workers[i].emit('message',{kind:'provider-meta',executionId:'synthetic-protocol-'+i});await f.finish(i);};
 const wait=async predicate=>{const end=Date.now()+45000;while(Date.now()<end){await new Promise(setImmediate);await f.r.idle();await f.r.composition.idle();await f.r.composition.verifier.drain();await f.r.composition.idle();if(predicate())return;}assert.ok(predicate(),'Repeat fixture did not reach expected verification boundary');};
 const p=await f.start({allowedChanges});await f.wait(()=>f.workers.length===1);await finish(0);await wait(()=>outcomes.report(f.r.data,p.id).execution.verifiedSuccess);
 const saved=await f.r.saveReusable({planId:p.id,name:'API 확인 방식'});
 return {...f,finish,wait,source:f.r.composition.plan(p.id),saved};
}
module.exports={verified};
