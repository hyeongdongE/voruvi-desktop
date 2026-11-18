const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function load(){const root={SupervisorModel:{escape:v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/local-product.js'),'utf8'),root);return root.SupervisorProduct;}
test('saved work makes inspection methods discoverable while retaining plain request reuse and full folded source',()=>{
 const s={localProjectId:'p',local:{reusableRequests:[{id:'w',projectId:'p',name:'로그인 검사',text:'LONG_ORIGINAL '.repeat(90),memoryReference:{commands:[['node','--test']]}},{id:'simple',projectId:'p',name:'문서 요청',text:'plain request'},{id:'foreign',projectId:'q',name:'PRIVATE',text:'secret'}]}};
 const before=JSON.stringify(s),html=load().saved(s);assert.match(html,/이전 작업 불러오기/);assert.match(html,/검사 방법 1개/);assert.match(html,/saved-method-detail/);assert.match(html,/node --test/);assert.match(html,/product-prepare/);assert.match(html,/product-use/);assert.doesNotMatch(html,/PRIVATE|secret|<details[^>]*\sopen/);assert.equal(JSON.stringify(s),before);
 assert.ok(html.indexOf('data-action="product-prepare"')<html.indexOf('class="saved-method-detail"'));
});
test('saved method labels are escaped and malformed historical commands are never offered as executable methods',()=>{
 const s={localProjectId:'p',local:{reusableRequests:[{id:'w',projectId:'p',name:'<img src=x>',text:'<script>bad</script>',memoryReference:{commands:['rm',null,{}]}}]}};
 const html=load().saved(s);assert.match(html,/&lt;img/);assert.doesNotMatch(html,/<img|<script>|product-prepare/);assert.match(html,/product-use/);
});
