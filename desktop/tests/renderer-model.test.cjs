const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
function model() {
  const context = {globalThis: {}, setTimeout, clearTimeout};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../renderer/model.js'), 'utf8'), context);
  return context.globalThis.SupervisorModel;
}
test('backend text is escaped before component interpolation', () => {
  assert.equal(model().escape('<img src=x onerror="x">&\''), '&lt;img src=x onerror=&quot;x&quot;&gt;&amp;&#39;');
});
test('auth and authorization failures remain distinct without altering exact local draft', () => {
  const m = model();
  const instruction = '  exact\ntext\t한글 ';
  const state = m.initialState(); state.draft.instruction = instruction;
  for (const [status, kind] of [[401,'AUTH_REQUIRED'],[403,'FORBIDDEN'],[503,'UNAVAILABLE'],[0,'NETWORK_UNKNOWN']]) {
    m.applyError(state, {status, message:'failed'});
    assert.equal(state.error.kind, kind);
    assert.equal(state.draft.instruction, instruction);
    assert.equal(state.mutationReviewRequired, true);
  }
});
test('native local mode cannot approve or execute company tasks even with fabricated task availability', () => {
  const m = model(); const s = m.initialState();
  s.session = {authenticated:true,session:{scopes:['harness.task.start']}};
  s.detail = {verification:{contract:{contract_hash:'a'},execution_available:true,execution_state:'READY'}};
  assert.equal(m.companyPermission(s,'request').allowed,false);
  assert.equal(m.companyPermission(s,'approve').allowed,false);
});
test('company mutation permission requires explicit resync review after transport failure', () => {
  const m=model(), s=m.initialState();
  s.status={mode:'COMPANY_FIXTURE',engine:{state:'RUNNING'},capabilities:{company:true,test_fixture:true}};
  s.session={authenticated:true,session:{scopes:['harness.task.create','harness.task.start']}};
  s.context={expected_revision:'r',target_commit:'c'};
  assert.equal(m.companyPermission(s,'draft').allowed,true);
  m.applyError(s,{status:401});
  assert.equal(m.companyPermission(s,'draft').allowed,false);
  s.session={authenticated:true,session:{scopes:['harness.task.create']}};
  assert.equal(m.companyPermission(s,'draft').allowed,false);
  s.mutationReviewRequired=false;
  assert.equal(m.companyPermission(s,'draft').allowed,true);
});
test('local receipt candidates cannot be presented as trusted Evidence or canonical knowledge', () => {
  const m=model(); const rows=m.knowledgeRows({sources:[{source_id:'s',original_name:'raw.txt',status:'PASS',verification:'PASS'}], candidates:[{candidate_id:'c',status:'Canonical'}]},'sources','');
  assert.equal(rows[0].status,'RAW'); assert.equal(rows[0].verification,'NOT_RUN');
  assert.equal(m.knowledgeRows({candidates:[{candidate_id:'c',status:'Canonical'}]},'candidates','')[0].status,'CANDIDATE');
});
test('criteria parse ignores empty lines while draft payload preserves original text', () => {
  const m=model(), d={instruction:' x ',criteria:' a\n\n b ',goal:'',priority:'normal',outputs:[],reference_ids:[]};
  assert.equal(m.draftPayload(d).criteria,d.criteria);
  assert.deepEqual(Array.from(m.criteriaLines(d.criteria)), ['a','b']);
});
test('serialized save queue persists newest text last under concurrent saves', async () => {
  const m=model(), order=[];
  const queue=m.saveQueue(async value=>{await new Promise(r=>setTimeout(r,value==='old'?15:1));order.push(value);return value;});
  await Promise.all([queue('old'),queue('new')]);
  assert.deepEqual(order,['old','new']);
});
