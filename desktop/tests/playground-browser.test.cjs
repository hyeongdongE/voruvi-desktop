const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
test('long file/request content cannot widen the conversation, hide controls or lose dark contrast',async()=>{
 const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),root={SupervisorModel:{escape:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/file-tools-contract.js'),'utf8'),{globalThis:root});vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer/local-playground.js'),'utf8'),{globalThis:root});const browser=await chromium.launch({headless:true});
 try{const p=await browser.newPage({viewport:{width:683,height:512},colorScheme:'dark'}),css=['styles.css','brand.css'].map(n=>fs.readFileSync(path.join(__dirname,'../renderer',n),'utf8')).join('\n');const html=root.SupervisorPlayground.page({fileWork:{enabled:true,text:'PDF를 합쳐줘 '.repeat(50),files:[{id:'f',kind:'pdf',name:'긴 파일 이름'.repeat(30)+'.pdf'},{id:'f2',kind:'pdf',name:'두 번째.pdf'}],jobs:[{id:'j',text:'요청 문장 '.repeat(50),status:'SUCCEEDED',label:'PDF 합치기',extension:'pdf',size:12,pageCount:2,inputs:[],checks:[{label:'PDF 재열기',passed:true}]}]}});
 await p.setContent(`<style>${css}</style><div id="app"><aside style="width:72px;flex:none"></aside><section class="main-shell local-main local-chat-shell"><div class="workspace"><main id="page">${html}</main></div></section></div>`);
 const result=await p.evaluate(()=>{const work=document.querySelector('.file-work'),b=work.getBoundingClientRect();return {right:b.right,width:innerWidth,controls:[...work.querySelectorAll('button')].map(n=>n.getBoundingClientRect().right),background:getComputedStyle(document.querySelector('.file-work-request')).backgroundColor,color:getComputedStyle(document.querySelector('.file-work-request')).color};});
 assert.ok(result.right<=result.width+1&&result.controls.every(x=>x<=result.width+1),JSON.stringify(result));
 const lum=c=>{const rgb=c.match(/[\d.]+/g).slice(0,3).map(v=>{v=Number(v)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];},a=lum(result.background),b=lum(result.color);assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,JSON.stringify(result));
 }finally{await browser.close();}
});
test('task explanations and ready-plan caveats remain readable in both themes, including unavailable starters',async()=>{
 const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),root={SupervisorModel:{escape:s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}};
 for(const file of ['file-tools-contract.js','local-playground.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root});
 const browser=await chromium.launch({headless:true}),css=['styles.css','brand.css'].map(n=>fs.readFileSync(path.join(__dirname,'../renderer',n),'utf8')).join('\n');
 try{const p=await browser.newPage();for(const theme of ['light','dark']){await p.emulateMedia({colorScheme:theme});await p.setContent(`<style>${css}</style>${root.SupervisorPlayground.page({fileWork:{enabled:true,text:'PDF를 합쳐줘',files:[{id:'a',kind:'pdf',name:'a.pdf'},{id:'b',kind:'pdf',name:'b.pdf'}],jobs:[]}})}`);
  const colors=await p.evaluate(()=>[...document.querySelectorAll('.file-work-starter span,.file-work-preview small')].map(n=>{const fg=getComputedStyle(n).color;let background=n;while(!getComputedStyle(background).backgroundColor.match(/^rgb\(/))background=background.parentElement;return {fg,bg:getComputedStyle(background).backgroundColor,opacity:getComputedStyle(n.closest('button')||n).opacity};}));
  const lum=c=>{const rgb=c.match(/[\d.]+/g).slice(0,3).map(v=>{v=Number(v)/255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});return .2126*rgb[0]+.7152*rgb[1]+.0722*rgb[2];};
  for(const c of colors){const a=lum(c.fg),b=lum(c.bg);assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5&&Number(c.opacity)===1,JSON.stringify({theme,...c}));}
 }}finally{await browser.close();}
});
