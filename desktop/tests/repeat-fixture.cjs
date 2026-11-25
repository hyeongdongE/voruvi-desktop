const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {fixture}=require('./workflow-fixture.cjs'),outcomes=require('../local-outcomes.cjs');
async function verified(t,{allowedChanges=['answer.txt'],git=false,prFollowupsEnabled=false}={}){
 const f=await fixture(t,{prFollowupsEnabled});await fs.writeFile(path.join(f.dir,'package.json'),JSON.stringify({name:'synthetic-repeat',scripts:{test:'node check.cjs'}}));
 await fs.writeFile(path.join(f.dir,'check.cjs'),"if(require('node:fs').readFileSync('answer.txt','utf8')!=='OK')process.exit(1)");await fs.writeFile(path.join(f.dir,'answer.txt'),'OK');
 if(git){const state=await fs.mkdtemp(path.join(require('node:os').tmpdir(),'schedule-state-'));f.r.stateDir=state;t.after(async()=>{await f.r.shutdown();await fs.rm(state,{recursive:true,force:true,maxRetries:5});});await fs.writeFile(path.join(f.dir,'.gitignore'),'ignored.csv\n');await fs.mkdir(path.join(f.dir,'data'));await fs.writeFile(path.join(f.dir,'data/orders.csv'),'order,amount\nA,10\n');for(const argv of [['init'],['config','user.name','Synthetic Test'],['config','user.email','test@example.invalid'],['add','--','.gitignore','package.json','check.cjs','answer.txt','data/orders.csv'],['commit','-m','Synthetic baseline']])await f.r.git(f.dir,argv);}
 await f.configure({testArgv:[process.execPath,'check.cjs']});
 const finish=async i=>{f.workers[i].emit('message',{kind:'provider-meta',executionId:'synthetic-protocol-'+i});await f.finish(i);};
 const wait=async predicate=>{const end=Date.now()+45000;while(Date.now()<end){await new Promise(setImmediate);await f.r.idle();await f.r.composition.idle();await f.r.composition.verifier.drain();await f.r.composition.idle();if(predicate())return;}assert.ok(predicate(),'Repeat fixture did not reach expected verification boundary');};
 const p=await f.start({allowedChanges});await f.wait(()=>f.workers.length===1);await finish(0);await wait(()=>outcomes.report(f.r.data,p.id).execution.verifiedSuccess);
 const saved=await f.r.saveReusable({planId:p.id,name:'API 확인 방식'});
 return {...f,finish,wait,source:f.r.composition.plan(p.id),saved};
}
module.exports={verified};
