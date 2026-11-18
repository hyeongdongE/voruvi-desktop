const {randomUUID}=require('node:crypto');
const {EngineFailure,fileDiagnostic}=require('./engine-client.cjs');
class RuntimeHost{
 constructor({createEngine,record=()=>{}}){this.createEngine=createEngine;this.record=record;this.state='STOPPED';this.events=[];this.started=Date.now();this.runId=randomUUID();this.attempt=0;}
 event(stage,code,diagnostic,origin){const value={run_id:this.runId,attempt:origin?.attempt??this.attempt,stage,code:/^[A-Z_]{1,48}$/.test(code||'')?code:'UNCLASSIFIED',elapsed_ms:Date.now()-this.started,pid:origin?.pid??this.engine?.child?.pid??null};if(diagnostic)value.diagnostic=diagnostic;this.events.push(value);if(this.events.length>64)this.events.shift();try{Promise.resolve(this.record(value)).catch(()=>{});}catch{}return value;}
 snapshot(){return {state:this.state,run_id:this.runId,attempt:this.attempt,code:this.code||null,elapsed_ms:Date.now()-this.started,pid:this.engine?.child?.pid||null};}
 diagnostics(){return {kind:'LOCAL_DIAGNOSTICS_NOT_EVIDENCE',...this.snapshot(),events:[...this.events]};}
 start(){
  if(this.starting)return this.starting;
  this.starting=this.begin();return this.starting;
 }
 async begin(){
  this.attempt++;this.state='STARTING';this.code=null;this.event('engine.spawn','STARTING');
  try{
   this.engine=this.createEngine();this.engine.on('state',value=>{if(value.state==='FAILED'){this.state='FAILED';this.code=value.code;this.event('engine.exit',value.code);}});
   const engine=this.engine,attempt=this.attempt;
   engine.on('diagnostic',value=>{const diagnostic=fileDiagnostic(value);if(diagnostic&&diagnostic.pid===engine.child?.pid)this.event('filesystem.replace','FILE_REPLACE_FAILED',diagnostic,{attempt,pid:engine.child.pid});});
   await this.engine.start();this.state='RUNNING';this.code=null;this.event('engine.ready','READY');
  }catch(error){this.state='FAILED';this.code=/^[A-Z_]{1,48}$/.test(error.code||'')?error.code:'ENGINE_START_FAILED';this.event('engine.ready',this.code);throw new EngineFailure(this.code,'Voruvi를 준비하지 못했어요.');}
 }
 retry(){if(this.retrying)return this.retrying;this.retrying=this.recover().finally(()=>{this.retrying=null;});return this.retrying;}
 async recover(){if(this.state==='RUNNING')return;if(this.state==='STARTING')return this.starting;await this.engine?.stop();this.starting=null;this.event('engine.recovery','RETRY');return this.start();}
 invoke(action,payload){if(this.state!=='RUNNING')return Promise.reject(new EngineFailure('ENGINE_NOT_READY','Voruvi 준비 상태를 확인해 주세요.'));return this.engine.invoke(action,payload);}
 async stop(){await this.engine?.stop();this.state='STOPPED';this.event('engine.stop','STOPPED');}
 close(){this.engine?.close();this.state='STOPPED';this.event('engine.stop','STOPPED');}
}
module.exports={RuntimeHost};
