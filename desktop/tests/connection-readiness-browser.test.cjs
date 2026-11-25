const test=require('node:test'),assert=require('node:assert/strict');
const {setup}=require('./helpers/workspace-fixture.cjs');
const writes=page=>page.evaluate(()=>__calls.filter(c=>/local\.(session\.(send|create|approve)|workflow\.(start|configure)|plan\.(approve|retry))/.test(c.action)));
async function settings(page){await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.locator('#preferences-connections').waitFor();}
test('the Claude Code plus opens one conversation and keeps its draft during connection setup',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.providers.find(p=>p.provider==='claude').authenticated=false;__emit();});
  await page.getByTestId('local-new').click();await page.getByTestId('workspace-agent').selectOption('claude');await page.locator('.local-direct-options > summary').click();await page.getByTestId('local-create').click();
  await page.getByTestId('local-message').fill('Keep this draft while I connect Claude Code.');
  await page.getByTestId('local-connect').click();await page.locator('#preferences-connections').waitFor();
  await page.evaluate(()=>{__local.providers.find(p=>p.provider==='claude').authenticated=true;__emit();});
  await page.getByTestId('nav-requests').click();
  assert.equal(await page.getByTestId('local-message').inputValue(),'Keep this draft while I connect Claude Code.');
  assert.deepEqual((await writes(page)).map(c=>[c.action,c.payload.provider]),[['local.session.create','claude']]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
test('connection setup distinguishes website login from installed CLI and copies only a fixed login command',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.providers=[{provider:'codex',available:false,authenticated:false,authentication:'NOT_INSTALLED'},{provider:'claude',available:true,authenticated:false,authentication:'LOGIN_REQUIRED'}];__emit();});
  await settings(page);const panel=page.locator('#preferences-connections');
  assert.match(await panel.innerText(),/브라우저.*로그인.*별개/);
  assert.equal(await panel.locator('[data-action=local-provider-login-copy]').count(),1);
  await panel.locator('[data-action=local-provider-login-copy][data-value=claude]').click();
  assert.equal(await page.evaluate(()=>__clipboard),'claude auth login');
  assert.match(await panel.innerText(),/복사했어요/);
  assert.equal(await panel.locator('[data-action=local-provider-login-copy][data-value=codex]').count(),0);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
test('connected AI shows no login task and English guidance remains usable on a small screen',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.providers=['codex','claude'].map(provider=>({provider,available:true,authenticated:true,authentication:'AUTHENTICATED',authMethod:'SUBSCRIPTION'}));__emit();});
  await settings(page);await page.getByTestId('interface-language').selectOption('en');
  await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.querySelector('#interface-language').disabled);
  await page.setViewportSize({width:1024,height:768});
  const panel=page.locator('#preferences-connections');
  assert.equal(await panel.locator('[data-action=local-provider-login-copy]').count(),0);
  assert.match(await panel.innerText(),/browser.*sign-in.*separate/i);
  assert.match(await panel.innerText(),/workspace folder/);
  assert.match(await panel.innerText(),/installed official AI tool/);
  assert.doesNotMatch(await panel.innerText(),/requires an API key|Check supported integration authentication/);
  assert.doesNotMatch(await panel.innerText(),/[가-힣]/);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
test('recovery storage inspection is explicit, read-only, and shows unknown values honestly',async()=>{
 const {browser,page,errors}=await setup();try{
  await settings(page);
  assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.storage.inspect').length),0);
  await page.evaluate(()=>{const original=aiSupervisor.invoke;aiSupervisor.invoke=async(action,payload)=>{if(action==='local.storage.inspect'){__calls.push({action,payload});return {ok:true,data:{editor:{status:'AVAILABLE',count:3,bytes:4096,exact:true},connections:{status:'UNAVAILABLE',count:null,bytes:null,exact:false},destructive:false}};}return original(action,payload);};});
  await page.getByTestId('local-storage-inspect').click();
  const card=page.getByTestId('recovery-storage');assert.match(await card.innerText(),/3/);assert.match(await card.innerText(),/확인하지 못했어요/);assert.match(await card.innerText(),/삭제하지 않아요/);
  assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.storage.inspect').length),1);
  await page.evaluate(()=>{const original=aiSupervisor.invoke;aiSupervisor.invoke=async(action,payload)=>{const result=await original(action,payload);if(action==='local.storage.inspect')result.data.editor={status:'LIMITED',count:3,bytes:4096,exact:false};return result;};});
  await page.getByTestId('local-storage-inspect').click();assert.match(await card.innerText(),/최소/);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
for(const language of ['ko','en'])test(`${language}: Claude subscription connects to the installed CLI without requiring a separate API login`,async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.providers=[{provider:'claude',available:true,authenticated:true,authentication:'AUTHENTICATED',authMethod:'SUBSCRIPTION'}];__emit();});await settings(page);
  if(language==='en'){await page.getByTestId('interface-language').selectOption('en');await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.querySelector('#interface-language').disabled);}
  const text=await page.locator('.provider-connect-row').filter({hasText:'Claude Code'}).innerText();
  assert.match(text,language==='ko'?/AI가 연결됐어요/:/AI connected\./);
  assert.match(text,language==='ko'?/설치된 공식 AI 도구/:/installed official AI tool/);
  assert.doesNotMatch(text,language==='ko'?/지원되는 연동 방식 확인 필요/:/Check supported integration authentication/);
  await page.locator('[data-disclosure=provider-policy-claude] summary').click();
  assert.match(await page.locator('[data-disclosure=provider-policy-claude]').innerText(),language==='ko'?/별도 승인 없이는 실행하지 않아요/:/requires separate approval/);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
for(const language of ['ko','en'])test(`${language}: older CLI offers an update guide without changing login or sending work`,async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.providers=[{provider:'claude',available:true,authenticated:true,hostSupported:false,version:'2.1.200',authMethod:'SUBSCRIPTION'}];__emit();});await settings(page);
  if(language==='en'){await page.getByTestId('interface-language').selectOption('en');await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.querySelector('#interface-language').disabled);}
  const row=page.locator('.provider-connect-row').filter({hasText:'Claude Code'});assert.match(await row.innerText(),language==='ko'?/업데이트해 주세요/:/Please update Claude Code/);assert.equal(await row.locator('[data-action=local-provider-login-copy]').count(),0);assert.equal(await row.locator('a[href="https://code.claude.com/docs/en/quickstart"]').count(),1);assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
