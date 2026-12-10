const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
const writes=page=>page.evaluate(()=>__calls.filter(c=>/local\.(session\.(send|create|approve)|workflow\.(start|configure)|plan\.(approve|retry))/.test(c.action)));
async function entry(page){await page.locator('[data-action=local-new]').first().click();await page.getByTestId('workflow-entry').waitFor();}
async function setLanguage(page,language){await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.getByTestId('interface-language').selectOption(language);await page.waitForFunction(v=>document.documentElement.lang===v&&!document.querySelector('#interface-language').disabled,language);await page.locator('[data-action=local-return-to-work]').click();}

test('empty first launch has one folder action and concise steps without creating work or granting access',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.projects=[];__local.sessions=[];__local.plans=[];__emit();});await entry(page);
  assert.equal(await page.getByTestId('first-project-pick').count(),1);
  assert.equal(await page.locator('.workflow-first-steps li').count(),3);
  assert.match(await page.locator('.workflow-free-note').innerText(),/무료/);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('preparation retains the selected AI and preserves the request without granting or executing',async()=>{
 const {browser,page,errors}=await setup();try{
  // The fixture opens a Claude conversation. New conversation must retain it.
  await entry(page);await page.getByTestId('workflow-message').fill('Keep this exact request.');
  assert.equal(await page.locator('#workflow-ready-provider,#workflow-provider').count(),0);
  assert.match(await page.locator('.workflow-ready').innerText(),/Claude Code/);
  assert.equal(await page.getByTestId('workflow-message').inputValue(),'Keep this exact request.');
  assert.equal(await page.getByTestId('workflow-setup-open').count(),1);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

for(const language of ['ko','en'])test(`${language}: connection return and examples preserve drafts, remain free, and never invoke AI`,async()=>{
 const {browser,page,errors}=await setup();try{
  await entry(page);await page.getByTestId('workflow-message').fill('Original user request.');
  await setLanguage(page,language);assert.equal(await page.getByTestId('workflow-message').inputValue(),'Original user request.');
  const example=page.locator('[data-action=workflow-example]').first();await example.click();assert.equal(await page.getByTestId('workflow-message').inputValue(),'Original user request.');
  await page.getByTestId('workflow-message').fill('');await example.click();
  const draft=await page.getByTestId('workflow-message').inputValue();assert.ok(draft.length>20);
  assert.equal(/[가-힣]/.test(draft),language==='ko');
  assert.match(await page.locator('.workflow-free-note').innerText(),language==='ko'?/무료/:/free/i);
  const other=language==='ko'?'en':'ko';await setLanguage(page,other);
  assert.equal(await page.getByTestId('workflow-message').inputValue(),draft,'Language switches must not translate the draft');
  assert.equal(/[가-힣]/.test(await page.locator('.workflow-composer [role=status]').innerText()),other==='ko','Product guidance must follow the interface language');
  await page.setViewportSize({width:683,height:512});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('follow-up focuses the same conversation and retains its draft without overstating unrun checks',async()=>{
 const {browser,page,errors}=await setup();try{
  const p=await seedWorkflow(page);await page.getByTestId('workflow-message').fill('My next question.');
  const before=await page.locator('[data-action=local-conversation-select]').count();
  await page.locator('[data-action=workflow-follow-up]').click();
  assert.equal(await page.getByTestId('workflow-message').inputValue(),'My next question.');
  // The renderer replaces DOM nodes on refresh. Read the live focused node
  // and the live composer atomically, not a locator-resolved detached node.
  await page.waitForFunction(()=>document.activeElement===document.getElementById('workflow-message'));
  assert.equal(await page.evaluate(()=>document.activeElement===document.getElementById('workflow-message')&&document.activeElement.isConnected),true);
  assert.equal(await page.locator('[data-action=local-conversation-select]').count(),before);
  assert.equal(await page.locator(`.workflow-process[data-disclosure="process-${p.id}"]`).evaluate(n=>n.open),false);
  assert.ok(await page.locator('[data-check-code=NOT_RUN], [data-process-check=NOT_RUN]').count());
  assert.deepEqual(await writes(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('short screens keep the first request input in view alongside preparation',async()=>{
 const {browser,page}=await setup();try{
  await page.setViewportSize({width:683,height:512});await entry(page);
  // Snapshot updates can replace the composer after the entry first appears.
  // Wait for the actual controls and inspect their current attached nodes.
  await page.getByTestId('workflow-message').waitFor({state:'visible'});
  await page.getByTestId('workflow-send').waitFor({state:'visible'});
  // Wait for font/layout readiness, then measure both controls in one frame.
  // Separate evaluations could straddle a queued snapshot render.
  await page.evaluate(async()=>{await document.fonts.ready;await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));});
  const frame=await page.evaluate(()=>{const rect=selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {y:r.y,bottom:r.bottom,height:r.height};};return {box:rect('#workflow-message'),send:rect('[data-testid=workflow-send]'),overflow:document.documentElement.scrollWidth>innerWidth+1};});
  assert.ok(frame.box.height>0&&frame.box.y>=0&&frame.box.bottom<=512,'The first request must be visible without searching below the introduction: '+JSON.stringify(frame));
  assert.ok(frame.send.height>0&&frame.send.y>=0&&frame.send.bottom<=512,'The send action must stay visible too: '+JSON.stringify(frame));
  assert.equal(frame.overflow,false);
 }finally{await browser.close();}
});

test('read-only examples discard risky request options without modifying stored project grants',async()=>{
 const {browser,page}=await setup();try{
  const result=await page.evaluate(()=>{
   const grant={provider:'codex',permission:'PROJECT_AUTO',maxInitialRequests:3},ui={text:'',full:true,fullConfirmed:true,allowedChanges:'["old/**"]',consent:true,consentSend:true,consentChange:true},s={localProjectId:'p',local:{projects:[{id:'p',workflow:grant}]},workflowInputs:{p:ui}};
   const before=JSON.stringify(grant),w=SupervisorWorkflow.wire(s,{render:()=>{}});w.handlers['workflow-example']({dataset:{value:'summary'}});
   const afterExample={...ui};w.handlers['workflow-example']({dataset:{value:'__proto__'}});
   return {ui,afterExample,grantUnchanged:before===JSON.stringify(grant)};
  });
  assert.equal(result.ui.full,false);assert.equal(result.ui.fullConfirmed,false);assert.equal(result.ui.allowedChanges,'[]');
  assert.equal(result.ui.consent,false);assert.equal(result.ui.consentSend,false);assert.equal(result.ui.consentChange,false);assert.equal(result.grantUnchanged,true);
  assert.deepEqual(result.ui,result.afterExample);
 }finally{await browser.close();}
});
