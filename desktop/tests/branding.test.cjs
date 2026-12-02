const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),{assetPath}=require('../security.cjs');
const desktop=path.resolve(__dirname,'..'),pkg=require('../package.json');
let chromium;try{({chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'));}catch{}
test('official brand assets and offline fonts are served only through explicit local paths',()=>{
 for(const name of ['brand.css','assets/brand/symbol-small.svg','assets/brand/logo-horizontal.svg','assets/brand/app-icon-windows.ico','assets/fonts/albert-sans-latin-400-normal.woff2','assets/fonts/jetbrains-mono-latin-400-normal.woff2']){
  const p=assetPath('supervisor://app/'+name,desktop);assert.ok(fs.statSync(p).isFile());assert.ok(p.startsWith(desktop+path.sep));
 }
 for(const name of ['assets/brand/private.txt','assets/fonts/unknown.woff2','assets/brand/../main.cjs','assets/brand/logo-horizontal.svg?x=1'])assert.throws(()=>assetPath('supervisor://app/'+name,desktop));
});
test('visible Windows brand changes retain existing application and data identity',()=>{
 assert.equal(pkg.name,'ai-supervisor-desktop');assert.equal(pkg.build.appId,'local.ai-supervisor.desktop');assert.equal(pkg.build.productName,'Voruvi');assert.equal(pkg.productName,undefined);
 assert.equal(pkg.description,'Voruvi Windows desktop workspace');assert.equal(pkg.author,'Voruvi');
 assert.equal(pkg.build.win.signExecutable,false);assert.ok(fs.statSync(path.join(desktop,pkg.build.win.icon)).size>1000);
 assert.equal(pkg.build.nsis.deleteAppDataOnUninstall,false);
});
test('1024px local sidebar retains project and session labels until explicitly collapsed',{skip:!chromium},async()=>{
 const browser=await chromium.launch({headless:true});try{
  const page=await browser.newPage({viewport:{width:1024,height:768}});
  await page.setContent('<style>'+fs.readFileSync(path.join(desktop,'renderer/styles.css'),'utf8')+'\n'+fs.readFileSync(path.join(desktop,'renderer/brand.css'),'utf8')+'</style><main id="app"></main>');
  for(const file of ['model.js','local-view.js'])await page.addScriptTag({path:path.join(desktop,'renderer',file)});
  await page.evaluate(()=>{const s={preferences:{sidebar_collapsed:false},localProjectId:'p',local:{projects:[{id:'p',name:'Project'}],sessions:[{id:'s',projectId:'p',provider:'codex',title:'Selected session',state:'CREATED'}],providers:[]}};document.getElementById('app').innerHTML=SupervisorLocalView.sidebar(s);});
  assert(await page.getByTestId('local-project').isVisible());assert(await page.locator('.local-session-title').isVisible());
  await page.locator('.local-sidebar').evaluate(n=>n.classList.add('collapsed'));assert.equal(await page.getByTestId('local-project').isVisible(),false);assert.equal(await page.locator('.local-session-title').isVisible(),false);
 }finally{await browser.close();}
});
test('1024px regular shell uses the small official mark in both OS themes',{skip:!chromium},async()=>{
 const browser=await chromium.launch({headless:true});try{
  const page=await browser.newPage({viewport:{width:1024,height:768}});
  await page.setContent('<style>'+fs.readFileSync(path.join(desktop,'renderer/styles.css'),'utf8')+'\n'+fs.readFileSync(path.join(desktop,'renderer/brand.css'),'utf8')+'</style><main id="app"></main>');
  for(const file of ['model.js','experience.js','components.js'])await page.addScriptTag({path:path.join(desktop,'renderer',file)});
  await page.evaluate(()=>document.getElementById('app').innerHTML=SupervisorComponents.shell(SupervisorModel.initialState()));
  for(const theme of ['light','dark']){await page.emulateMedia({colorScheme:theme});assert.equal(await page.locator('.brand-wordmark:visible').count(),0);assert.equal(await page.locator('.brand-small:visible').count(),1);const box=await page.locator('.brand-small:visible').boundingBox();assert(box.width<=32);}
 }finally{await browser.close();}
});
test('workspace uses neutral brand surfaces and keeps text and result states readable in both themes',{skip:!chromium},async()=>{
 const browser=await chromium.launch({headless:true});try{
  const page=await browser.newPage({viewport:{width:1024,height:768}});
  const css=['styles.css','brand.css'].map(f=>fs.readFileSync(path.join(desktop,'renderer',f),'utf8')).join('\n');
  await page.setContent('<style>'+css+'</style>');
  const rgb=hex=>hex.match(/\w{2}/g).map(v=>parseInt(v,16));
  const luminance=hex=>rgb(hex).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
  const contrast=(a,b)=>{const [hi,lo]=[luminance(a),luminance(b)].sort((x,y)=>y-x);return (hi+.05)/(lo+.05);};
  const neutral=['canvas','sidebar','surface','accent','accent-soft','primary-bg'];
  const readable=[['text','surface'],['text-3','sidebar'],['accent','accent-soft'],['primary-text','primary-bg'],['pass','pass-soft'],['danger','blocked-soft'],['review','review-soft']];
  for(const theme of ['light','dark']){
   await page.emulateMedia({colorScheme:theme});
   const colors=await page.evaluate(names=>Object.fromEntries(names.map(n=>[n,getComputedStyle(document.documentElement).getPropertyValue('--'+n).trim()])),[...new Set([...neutral,...readable.flat()])]);
   for(const n of neutral){const channels=rgb(colors[n]);assert.ok(Math.max(...channels)-Math.min(...channels)<=3,theme+': '+n+' '+colors[n]);}
   for(const [fg,bg] of readable)assert.ok(contrast(colors[fg],colors[bg])>=4.5,theme+': '+fg+' on '+bg);
   assert.notEqual(colors.pass,colors.danger);
   assert.notEqual(colors.review,colors.danger);
  }
 }finally{await browser.close();}
});
test('official asset and licensed font bytes match approved package fingerprints',()=>{
 const {createHash}=require('node:crypto'),expected=require('./fixtures/brand-assets.sha256.json');
 for(const [file,hash]of Object.entries(expected))assert.equal(createHash('sha256').update(fs.readFileSync(path.join(desktop,'renderer/assets',file))).digest('hex'),hash,file);
});

test('Windows icon includes small and large DPI frames from the official small-size mark',()=>{
 const data=fs.readFileSync(path.join(desktop,'renderer/assets/brand/app-icon-windows.ico'));
 assert.equal(data.readUInt16LE(2),1);const count=data.readUInt16LE(4),sizes=[];
 for(let i=0;i<count;i++){const o=6+i*16,n=data[o]||256;sizes.push(n);assert.equal(data[o+1]||256,n);const len=data.readUInt32LE(o+8),start=data.readUInt32LE(o+12);assert.ok(start+len<=data.length);assert.equal(data.subarray(start,start+8).toString('hex'),'89504e470d0a1a0a');}
 assert.deepEqual(sizes,[16,20,24,32,40,48,64,128,256]);
 const asset=name=>fs.readFileSync(path.join(desktop,'renderer/assets/brand',name+'.svg'),'utf8');
 assert.match(asset('logo-horizontal'),/fill="#000000"/i);
 assert.match(asset('logo-horizontal-reverse'),/fill="#9FA0A0"/i);
 assert.match(asset('app-icon-small'),/fill="#9FA0A0"/i);
 const paths=svg=>Array.from(svg.matchAll(/<path d="([^"]+)"/g),match=>match[1]);
 assert.equal(paths(asset('symbol-small')).length,2);
 assert.deepEqual(paths(asset('symbol-small')),paths(asset('app-icon-small')));
});
