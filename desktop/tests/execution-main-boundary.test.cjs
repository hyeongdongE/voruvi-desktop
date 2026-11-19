const test=require('node:test'),assert=require('node:assert/strict');
const {guardUIStore}=require('../execution-dispatch.cjs');
test('independent mode denies both local state reads and writes in the UI engine',()=>{
 for(const action of ['local.state.read','local.state.write'])assert.throws(()=>guardUIStore(action,true),e=>e.code==='BOUNDARY_DENIED');
 assert.doesNotThrow(()=>guardUIStore('app.preferences',true));assert.doesNotThrow(()=>guardUIStore('local.state.read',false));
});
