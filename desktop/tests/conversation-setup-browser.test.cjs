// Renderer IPC is synthetic; this suite cannot call a real AI Provider.
const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
const executions=page=>page.evaluate(()=>__calls.filter(c=>['local.session.send','local.workflow.start','local.workflow.configure','local.plan.approve'].includes(c.action)));

test('visiting settings and returning cancels pending Send and consent but preserves the draft',async()=>{const {browser,page,errors}=await setup();try{await page.getByTestId('local-new').click();await page.getByTestId('workflow-message').fill('Keep my pending request');await page.getByTestId('workflow-send').click();await page.getByTestId('workflow-consent').check();assert.match(await page.getByTestId('workflow-configure').innerText(),/허용하고 시작/);await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.locator('[data-action=local-return-to-work]').click();assert.equal(await page.getByTestId('workflow-message').inputValue(),'Keep my pending request');assert.equal(await page.getByTestId('workflow-consent').isChecked(),false);assert.doesNotMatch(await page.getByTestId('workflow-configure').innerText(),/허용하고 시작/);assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);}finally{await browser.close();}});

for(const provider of ['claude','codex'])test(`${provider} sidebar + fixes the AI and one consent covers the selected permission`,async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator(`.local-group-heading [data-action=local-create][data-value=${provider}]`).click();
  await page.getByTestId('local-message').fill('Synthetic request only');
  await page.locator('.local-compose-options > summary').click();
  await page.getByTestId('task-permission').selectOption('PROJECT_AUTO');
  assert.equal(await page.getByTestId('task-confirm').count(),0,'Do not ask for execution consent separately');
  assert.equal(await page.locator('.local-composer input[type=checkbox]').count(),1);
  assert.match(await page.locator('.local-consent').innerText(),/프로젝트 자동 허용/);
  assert.match(await page.locator('.local-consent').innerText(),new RegExp(provider==='claude'?'Claude Code':'Codex'));
  await page.locator('#local-consent').check();
  assert.equal(await page.getByTestId('local-send').isEnabled(),true);
  await page.getByTestId('local-send').click();
  const sent=(await executions(page)).find(c=>c.action==='local.session.send');
  assert.equal(sent.payload.consent,true);assert.equal(sent.payload.permissionConfirmed,true);assert.equal(sent.payload.permission,'PROJECT_AUTO');
  const owner=await page.evaluate(id=>__local.sessions.find(s=>s.id===id).provider,sent.payload.sessionId);assert.equal(owner,provider);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('changing direct-session permission invalidates the combined consent and FULL_ACCESS is not reused',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.getByTestId('local-message').fill('Synthetic request');await page.locator('#local-consent').check();
  await page.locator('.local-compose-options > summary').click();await page.getByTestId('task-permission').selectOption('FULL_ACCESS');
  assert.equal(await page.locator('#local-consent').isChecked(),false);assert.equal(await page.getByTestId('local-send').isDisabled(),true);
  assert.match(await page.locator('.task-more').innerText(),/손실/);
  assert.match(await page.locator('.local-consent').innerText(),/이번 작업.*전체 허용/);
  await page.locator('#local-consent').check();assert.equal(await page.getByTestId('local-send').isEnabled(),true);
  await page.getByTestId('local-message').fill('Changed after granting full access');
  assert.equal(await page.locator('#local-consent').isChecked(),false,'Full access consent belongs to the confirmed request');
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);await page.locator('#local-consent').check();
  await page.getByTestId('local-send').click();
  const sent=(await executions(page))[0];assert.equal(sent.payload.permission,'FULL_ACCESS');assert.equal(sent.payload.permissionConfirmed,true);
  await page.evaluate(()=>{const s=__local.sessions.find(s=>s.id==='a');s.state='COMPLETED';__emit();});
  await page.getByTestId('local-message').fill('Another request');
  assert.equal(await page.locator('#local-consent').isChecked(),false);assert.equal(await page.getByTestId('task-permission').inputValue(),'MANUAL');
  assert.equal((await executions(page)).length,1);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('generic new conversation retains the last selected AI without asking for it again',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator('.local-group-heading [data-action=local-create][data-value=claude]').click();
  await page.getByTestId('local-new').click();await page.getByTestId('workflow-entry').waitFor();
  assert.equal(await page.locator('#workflow-ready-provider,#workflow-provider').count(),0);
  assert.match(await page.locator('.workflow-ready').innerText(),/Claude Code/);
  await page.reload();await page.getByTestId('workflow-entry').waitFor();
  assert.match(await page.locator('.workflow-ready').innerText(),/Claude Code/,'Reload must not silently switch the selected AI');
  assert.equal((await executions(page)).length,0);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('workflow setup uses the conversation AI and a single explicit consent without changing an existing grant',async()=>{
 const {browser,page,errors}=await setup();try{
  const p=await seedWorkflow(page);
  const before=await page.evaluate(id=>{__local.plans.find(p=>p.id===id).preferred='claude';const g={id:'old-codex-grant',version:1,root:'C:/TEST/project',provider:'codex',permission:'MANUAL',consent:true,maxInitialRequests:3,maxRework:1,testArgv:[],protectedPaths:[]};__local.projects[0].workflow=g;__emit();return JSON.stringify(g);},p.id);
  await page.locator(`[data-action=local-conversation-select][data-value="${p.id}"]`).click();
  await page.getByTestId('workflow-message').fill('Keep this exact draft');await page.getByTestId('workflow-setup-open').click();
  assert.equal(await page.locator('#workflow-ready-provider,#workflow-provider').count(),0);
  assert.match(await page.getByTestId('workflow-setup').innerText(),/Claude Code/);
  assert.equal(await page.getByTestId('workflow-setup').locator('input[type=checkbox]').count(),1);
  const consent=page.getByTestId('workflow-consent');assert.equal(await consent.isChecked(),false);
  assert.match(await page.getByTestId('workflow-check-policy').innerText(),/검사하지 않은|unchecked/);assert.equal(await page.getByTestId('workflow-configure').isDisabled(),true);
  assert.equal(await page.evaluate(()=>JSON.stringify(__local.projects[0].workflow)),before);
  await consent.check();await page.getByTestId('workflow-configure').click();
  const calls=await executions(page);assert.equal(calls.length,1);assert.equal(calls[0].action,'local.workflow.configure');
  assert.equal(calls[0].payload.provider,'claude');assert.equal(calls[0].payload.permission,'MANUAL');assert.equal(calls[0].payload.consent,true);
  assert.equal(await page.getByTestId('workflow-message').inputValue(),'Keep this exact draft');assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
