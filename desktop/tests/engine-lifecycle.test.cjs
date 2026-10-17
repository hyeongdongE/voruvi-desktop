const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path'),{EventEmitter}=require('node:events');
function fixture(){const children=[];function spawn(){const child=new EventEmitter();child.pid=123;child.exitCode=null;child.stdout=new EventEmitter();child.stdout.setEncoding=()=>{};child.stderr={resume(){}};child.stdin={writes:[],write(s,encoding,cb){this.writes.push(s);cb?.();},end(){this.ended=true;}};child.kill=()=>{child.killed=true;child.exitCode=1;child.emit('exit',1);};children.push(child);return child;}
 const module={exports:{}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../engine-client.cjs'),'utf8'),{module,exports:module.exports,require:n=>n==='node:child_process'?{spawn}:require(n),process:{env:{}},Buffer,setTimeout,clearTimeout});
 const client=new module.exports.EngineClient({python:'TEST',backend:'TEST',stateDir:'TEST'});return {client,children,ready(){children.at(-1).stdout.emit('data',JSON.stringify({ready:true,protocol_version:1})+'\n');}};
}
test('concurrent start is idempotent and never spawns a duplicate engine',async()=>{const f=fixture();const first=f.client.start(),second=f.client.start();assert.equal(f.children.length,1);f.ready();await Promise.all([first,second]);f.client.close();});
test('pre-ready RPC is rejected without writing to the engine pipe',async()=>{const f=fixture(),start=f.client.start();await assert.rejects(()=>f.client.invoke('draft.save',{instruction:'TEST'}));assert.equal(f.children[0].stdin.writes.length,0);f.ready();await start;f.client.close();});
test('unknown readiness protocol fails closed and terminates the failed child',async()=>{const f=fixture(),start=f.client.start();f.children[0].stdout.emit('data','{"ready":true,"protocol_version":99}\n');await assert.rejects(start);assert.equal(f.client.state,'FAILED');f.client.close();});
test('engine exit rejects pending RPC and exposes finite failed state',async()=>{const f=fixture(),start=f.client.start();f.ready();await start;const pending=f.client.invoke('draft.load',{});f.children[0].emit('exit',1);await assert.rejects(pending);assert.equal(f.client.state,'FAILED');f.client.close();});

test('host publishes failure diagnostics without stderr/path values and retries only after stop',async()=>{
 const {RuntimeHost}=require('../lifecycle.cjs'),events=[];let count=0,stopped=0;
 const host=new RuntimeHost({createEngine:()=>{const engine=new EventEmitter();engine.state='STOPPED';engine.start=async()=>{count++;if(count===1)throw Object.assign(new Error('PRIVATE_SECRET_PATH'),{code:'ENGINE_PROFILE_UNAVAILABLE'});engine.state='RUNNING';};engine.stop=async()=>{stopped++;};return engine;},record:e=>events.push(e)});
 await assert.rejects(()=>host.start());assert.equal(host.snapshot().state,'FAILED');assert.doesNotMatch(JSON.stringify(host.diagnostics()),/PRIVATE_SECRET_PATH/);
 await host.retry();assert.equal(host.snapshot().state,'RUNNING');assert.equal(stopped,1);assert.equal(count,2);
});
