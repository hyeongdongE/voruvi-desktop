const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function contract(){try{return require('../renderer/file-tools-contract.js');}catch(error){if(error.code==='MODULE_NOT_FOUND')return {};throw error;}}
const pdf=[{kind:'pdf',name:'첫 번째.pdf'},{kind:'pdf',name:'두 번째.pdf'}];
test('every shipped script is served by the real native asset allowlist',()=>{
 const {assetPath}=require('../security.cjs'),root=path.resolve(__dirname,'..'),html=fs.readFileSync(path.join(root,'renderer/index.html'),'utf8');
 for(const [,src]of html.matchAll(/<script[^>]+src="([^"]+)"/g))assert.ok(fs.statSync(assetPath('supervisor://app/'+src,root)).isFile(),src);
 for(const suffix of ['/../main.cjs','/file-tools-contract.js/secret','/file-tools-contract.js?path=private','/file-tools-contract.json'])assert.throws(()=>assetPath('supervisor://app'+suffix,root));
});
test('supported starters are real plans for the same four native operations',()=>{
 const C=contract();assert.equal(typeof C.choices,'function','a shared catalog must exist before any runnable starter is shown');
 for(const [tool,files]of [['merge',pdf],['extract',pdf.slice(0,1)],['images',[{kind:'png',name:'그림.png'}]],['text',[{kind:'text',name:'메모.txt'}]]]){
  const choice=C.choices(files).find(v=>v.id===tool);assert.ok(choice?.enabled,tool);const p=C.plan(choice.example,files);assert.equal(p.tool,tool);assert.equal(C.preview(choice.example,files).ready,true);
 }
 assert.deepEqual(C.choices([]).map(v=>v.id),['merge','extract','images','text']);
});
test('file compatibility explains correction without claiming any work executed',()=>{
 const C=contract();assert.equal(typeof C.preview,'function');
 assert.equal(C.preview('PDF를 합쳐줘',[]).ready,false);
 for(const files of [[pdf[0]],[pdf[0],{kind:'png',name:'a.png'}],[{kind:'unsupported',name:'a.docx'}]]){
  assert.equal(C.choices(files).find(v=>v.id==='merge').enabled,false);assert.ok(C.choices(files).find(v=>v.id==='merge').reason);
  const p=C.preview('PDF를 합쳐줘',files);assert.equal(p.ready,false);assert.ok(p.message);assert.equal(p.checks,undefined);
 }
});
test('preview includes actual order/range/output contract, never a passed verification',()=>{
 const C=contract();assert.equal(typeof C.preview,'function');
 const merge=C.preview('PDF를 합쳐줘',pdf);assert.equal(merge.ready,true);assert.match(merge.summary,/2.*순서/);assert.equal(merge.tool,'merge');assert.doesNotMatch(JSON.stringify(merge),/"passed"|검증 완료|검사 통과/);
 const extract=C.preview('2-3페이지 추출해줘',pdf.slice(0,1));assert.match(extract.summary,/2-3/);assert.deepEqual(extract.ranges,['2-3']);
 assert.equal(C.preview('합치고 압축해줘',pdf).ready,false);assert.equal(C.preview('요약해줘',pdf).ready,false);assert.equal(C.preview('PDF를 합치지 마',pdf).ready,false);
});
test('browser and native use the same pure planner without changing its legacy error contract',()=>{
 const C=contract();assert.equal(typeof C.plan,'function');const root={};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/file-tools-contract.js'),'utf8'),{globalThis:root});
 for(const text of ['PDF 두 개를 합쳐줘','PDF 두 개를 하나로 만들어줘','합치고 이메일 보내줘','b.pdf를 먼저 합쳐줘','합칠 수 있어?']){
  let a,b;try{a=C.plan(text,pdf);}catch(e){a={code:e.code,message:e.message};}try{b=root.SupervisorFileTools.plan(text,pdf);}catch(e){b={code:e.code,message:e.message};}assert.equal(JSON.stringify(a),JSON.stringify(b));
 }
 const {plan}=require('../local-playground.cjs');assert.equal(plan,C.plan);assert.throws(()=>plan('요약해줘',pdf),{code:'FILE_WORK_REJECTED'});
 assert.ok(Object.isFrozen(C.tasks)&&C.tasks.every(Object.isFrozen));
});
