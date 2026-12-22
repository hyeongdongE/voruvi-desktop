const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {validateAction,assetPath}=require('../security.cjs');
function load(){const root={};for(const file of ['i18n-en.js','i18n-en-workspace.js','i18n.js','model.js','local-artifact-check.js','local-view.js','local.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root,Intl,Date});return root;}
test('native picker takes no renderer-controlled path and direct engine method is not exposed',()=>{
 assert.doesNotThrow(()=>validateAction('artifact.pick',{}));
 assert.throws(()=>validateAction('artifact.pick',{path:'C:/file.csv'}));
 assert.throws(()=>validateAction('artifact.inspect',{path:'C:/file.csv'}));
 assert.doesNotThrow(()=>validateAction('artifact.export',{sha256:'a'.repeat(64),inspectedAt:'2026-12-04T00:00:00Z'}));
 assert.throws(()=>validateAction('artifact.export',{sha256:'a'.repeat(64),inspectedAt:'2026-12-04T00:00:00Z',path:'C:/file.csv'}));
 assert.throws(()=>validateAction('artifact.export',{sha256:'invalid',inspectedAt:'2026-12-04T00:00:00Z'}));
 assert.match(assetPath('supervisor://app/local-artifact-check.js','C:/bundle'),/local-artifact-check\.js$/);
});
test('standalone check shows scope without a connected AI or project',()=>{
 const root=load();root.SupervisorI18n.setLanguage('en');const html=root.SupervisorArtifactCheck.page({});
 assert.match(html,/Check work products/);assert.match(html,/No AI connection needed/);assert.match(html,/only on this screen/);assert.match(html,/data-action="local-artifact-pick"/);
 root.SupervisorI18n.setLanguage('ko');assert.match(root.SupervisorArtifactCheck.page({}),/결과물 확인/);
});
test('check-level status and snapshot limitations remain visible; file names are escaped',()=>{
 const root=load();root.SupervisorI18n.setLanguage('en');const html=root.SupervisorArtifactCheck.page({artifactCheck:{result:{name:'<img src=x>',format:'CSV',size:30,inspectedAt:'2026-12-04T00:00:00Z',sha256:'a'.repeat(64),checks:[{id:'table_parse',status:'PASS'},{id:'table_columns',status:'FAIL'}],facts:{rows:2},contentAssessment:'NOT_RUN'}}});
 assert.match(html,/&lt;img src=x&gt;/);assert.doesNotMatch(html,/<img src=x>/);assert.match(html,/Issue found/);assert.match(html,/not guaranteed/);assert.match(html,/Select the file again/);
});

test('new navigation opens checks without changing work or calling AI; cancel keeps prior snapshot',async()=>{
 const root=load(),state={local:{projects:[],sessions:[],providers:[]},preferences:{},route:'requests'},calls=[];
 const result={name:'example.json',format:'JSON',size:2,checks:[],facts:{},sha256:'a'.repeat(64),inspectedAt:'2026-12-04T00:00:00Z'};
 let response=result;
 const wire=root.SupervisorLocal.wire({state,call:async(action,payload)=>{calls.push([action,Object.keys(payload)]);if(response instanceof Error)throw response;return response;}},{},()=>{});
 wire.handlers['local-artifact-open']();assert.equal(state.route,'artifact-check');assert.deepEqual(calls,[]);
 assert.match(root.SupervisorLocalView.sidebar(state),/data-action="local-artifact-open"/);
 await wire.handlers['local-artifact-pick']();assert.equal(state.artifactCheck.result,result);assert.deepEqual(calls,[['artifact.pick',[]]]);
 response={canceled:true};await wire.handlers['local-artifact-pick']();assert.equal(state.artifactCheck.result,result);
 response={saved:true};await wire.handlers['local-artifact-export']();assert.equal(calls.at(-1)[0],'artifact.export');assert.deepEqual(calls.at(-1)[1],['sha256','inspectedAt']);assert.equal(state.artifactCheck.exportMessage,'검사 기록을 저장했어요.');
 response=new Error('private file path');await wire.handlers['local-artifact-pick']();assert.equal(state.artifactCheck.result,null);assert.doesNotMatch(state.artifactCheck.error,/private file path/);
});
