const path=require('node:path');
const {validateAction,BoundaryError}=require('./security.cjs');
// This is deliberately an explicit allowlist, never a runtime method name supplied by a client.
const actions={
 'local.verify.commands':(r,p)=>r.composition.verifier.runCommands(p),
 'local.editor.open':(r,p)=>r.editor.open(p),'local.editor.save':(r,p)=>r.editor.save(p),
 'local.reusable.save':(r,p)=>r.saveReusable(p),'local.reusable.use':(r,p)=>r.useReusable(p),'local.reusable.prepare':(r,p)=>r.prepareReusable(p),
 'local.review.prepare':(r,p)=>r.prepareReview(p),
 'local.schedule.prepare':(r,p)=>r.schedules.prepare(p),'local.schedule.create':(r,p)=>r.schedules.create(p),'local.schedule.pause':(r,p)=>r.schedules.pause(p),'local.schedule.resume':(r,p)=>r.schedules.resume(p),'local.schedule.archive':(r,p)=>r.schedules.archive(p),'local.schedule.unarchive':(r,p)=>r.schedules.unarchive(p),
 'local.followup.prepare':(r,p)=>r.followups.prepare(p),'local.followup.start':(r,p)=>r.followups.start(p),'local.followup.check':(r,p)=>r.followups.check(p),'local.followup.stop':(r,p)=>r.followups.stop(p),
 'local.batch.prepare':(r,p)=>r.batches.prepare(p),'local.batch.start':(r,p)=>r.batches.start(p),'local.batch.stop':(r,p)=>r.batches.stop(p),'local.batch.resume':(r,p)=>r.batches.resume(p),
 'local.workflow.inspect':(r,p)=>r.composition.inspect(p.projectId),'local.workflow.configure':(r,p)=>r.configureWorkflow(p),'local.workflow.start':(r,p)=>r.composition.start(p),
 'local.plan.catalog':r=>r.composition.catalog(),'local.plan.preview':(r,p)=>r.composition.preview(p),'local.plan.save':(r,p)=>r.composition.save(p),'local.plan.approve':(r,p)=>r.composition.approve(p),'local.plan.stop':(r,p)=>r.composition.stop(p),'local.plan.retry':(r,p)=>r.composition.retry(p),
 'local.verify.configure':(r,p)=>r.composition.verifier.configure(p),'local.verify.run':(r,p)=>r.composition.verifier.run(p),'local.verify.stop':(r,p)=>r.composition.verifier.stop(p),
 'local.snapshot':(r,p)=>r.snapshot(false,{freshnessOnly:p.freshnessOnly===true}),'local.providers':r=>r.snapshot(true),
 'local.project.select':(r,p)=>r.selectProject(p.projectId),'local.session.create':(r,p)=>r.createSession(p),'local.session.send':(r,p)=>r.send(p),'local.session.stop':(r,p)=>r.stop(p.sessionId),'local.session.approve':(r,p)=>r.approve(p),
 'local.git':(r,p)=>r.gitView(p.projectId,p.cwd,p.file),'local.worktree.create':(r,p)=>r.createWorktree(p.projectId),'local.worktree.remove':(r,p)=>r.removeWorktree(p),
 'local.companion.preview':(r,p)=>require('./companion-projection.cjs').projectCompanion(r.view(),p),
 'local.outcome.report':(r,p)=>require('./local-outcomes.cjs').report(r.data,p.planId),
};
for(const name of ['graph','list','detail','configure','remember','manage','attest']){
 // validateAction remains authoritative even when the brain module adds a method.
 actions['local.brain.'+name]=(r,p)=>r.composition.brain.action(name,p);
}
const readActions=new Set(['service.status','local.snapshot','local.providers','local.plan.catalog','local.workflow.inspect','local.git','local.companion.preview','local.outcome.report','local.brain.graph','local.brain.list','local.brain.detail','native.records']);
async function dispatchExecution(runtime,action,payload){
 if(action==='native.project.add'){
  if(!payload||Object.keys(payload).join()!=='path'||typeof payload.path!=='string'||payload.path.length>32768||!path.isAbsolute(payload.path))throw new BoundaryError();
  await runtime.init();return runtime.addProject(payload.path);
 }
 if(action==='native.schedule.inputs'){
  if(!payload||Object.keys(payload).sort().join()!=='paths,projectId,workflowId'||!Array.isArray(payload.paths)||!payload.paths.length||payload.paths.length>20||payload.paths.some(p=>typeof p!=='string'||p.length>32768||!path.isAbsolute(p)))throw new BoundaryError();
  validateAction('local.schedule.pickInputs',{projectId:payload.projectId,workflowId:payload.workflowId});await runtime.init();return runtime.schedules.selectInputs({projectId:payload.projectId,workflowId:payload.workflowId},payload.paths);
 }
 if(action==='native.records'){if(!payload||Object.keys(payload).length)throw new BoundaryError();await runtime.init();return structuredClone(runtime.data);}
 if(!Object.hasOwn(actions,action))throw new BoundaryError();validateAction(action,payload);await runtime.init();return actions[action](runtime,payload);
}
function guardUIStore(action,independent){if(independent&&['local.state.read','local.state.write'].includes(action))throw new BoundaryError('실행 상태는 독립 실행 연결에서만 관리합니다.',403);}
module.exports={dispatchExecution,readActions,guardUIStore};
