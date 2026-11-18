const test=require('node:test'),assert=require('node:assert/strict'),reasons=require('../renderer/local-schedule-reasons.js');
test('known schedule reasons have a useful next action; legacy unknown text is not exposed',()=>{
 for(const code of reasons.codes.filter(c=>c!=='NONE')){const r=reasons.info({reasonCode:code});assert.ok(r.message&&r.next,code);}
 assert.match(reasons.info({reasonCode:'CHECK_FAILED'}).message,/검사/);assert.match(reasons.info({reasonCode:'WORKSPACE_BUSY'}).message,/건너뛰/);
 const r=reasons.info({state:'ATTENTION',reason:'PRIVATE_RAW_ERROR'});assert.doesNotMatch(JSON.stringify(r),/PRIVATE_RAW_ERROR/);assert.ok(r.next);assert.equal(reasons.info({state:'ACTIVE',reason:'__proto__'}).message,'');
});
