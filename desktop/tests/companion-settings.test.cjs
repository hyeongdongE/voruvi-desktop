const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function fixture(){const root={SupervisorLocal:{connections:()=>''}};for(const name of ['model.js','experience.js','components.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL});const s=root.SupervisorModel.initialState();s.route='settings';s.local={projects:[],sessions:[],providers:[]};return {root,s};}
test('fresh profile settings render safely before any project or companion preview exists',()=>{
 const {root,s}=fixture();for(const projectId of [undefined,null,'']){s.localProjectId=projectId;let html;assert.doesNotThrow(()=>html=root.SupervisorComponents.page(s));assert.match(html,/모바일·원격 확인 준비/);assert.match(html,/공유할 정보 미리보기/);assert.match(html,/프로젝트를 먼저 선택/);}
});
test('a preview from another project cannot appear after selection changes',()=>{
 const {root,s}=fixture();s.localProjectId='current';s.localCompanionPreview={projectId:'other',value:{projects:[{name:'PRIVATE_OTHER'}],items:[]}};assert.doesNotMatch(root.SupervisorComponents.page(s),/PRIVATE_OTHER/);
});
