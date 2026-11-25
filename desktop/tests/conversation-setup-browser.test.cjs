// Renderer IPC is synthetic; this suite cannot call a real AI Provider.
const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
const {checks}=require('./final-report-fixture.cjs');
const executions=page=>page.evaluate(()=>__calls.filter(c=>['local.session.send','local.workflow.start','local.workflow.configure','local.plan.approve'].includes(c.action)));

test('visiting settings and returning cancels pending Send and consent but preserves the draft',async()=>{const {browser,page,errors}=await setup();try{await page.getByTestId('local-new').click();await page.getByTestId('workflow-message').fill('Keep my pending request');await page.getByTestId('workflow-send').click();await page.getByTestId('workflow-consent').check();assert.match(await page.getByTestId('workflow-configure').innerText(),/허용하고 시작/);await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.locator('[data-action=local-return-to-work]').click();assert.equal(await page.getByTestId('workflow-message').inputValue(),'Keep my pending request');assert.equal(await page.getByTestId('workflow-consent').isChecked(),false);assert.doesNotMatch(await page.getByTestId('workflow-configure').innerText(),/허용하고 시작/);assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);}finally{await browser.close();}});

for(const provider of ['claude','codex'])test(`${provider} composer selection fixes the AI and one consent covers the selected permission`,async()=>{
 const {browser,page,errors}=await setup();try{
  await page.getByTestId('local-new').click();await page.getByTestId('workspace-agent').selectOption(provider);await page.locator('.local-direct-options > summary').click();await page.getByTestId('local-create').click();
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

  await page.getByTestId('local-new').click();await page.getByTestId('workspace-agent').selectOption('claude');await page.getByTestId('workflow-entry').waitFor();
  assert.equal(await page.getByTestId('workspace-agent').inputValue(),'claude');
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

test('direct handoff previews only the chosen context, stays in one conversation, and requires explicit Send',async()=>{
 const {browser,page,errors}=await setup();try{
  const list=page.getByTestId('conversation-list'),count=await list.locator('.local-session-row').count();
  await page.getByTestId('local-handoff-open').click();
  const panel=page.getByTestId('local-handoff-preview'),preview=panel.locator('pre');await preview.waitFor();
  assert.match(await preview.innerText(),/TEST Claude task[\s\S]*a\.txt[\s\S]*검사 기록이 없어요/);
  assert.doesNotMatch(await preview.innerText(),/TEST response|SECRET_OTHER_PROJECT|A_ONLY_DIFF/);
  await page.getByTestId('local-handoff-cancel').click();assert.equal(await panel.count(),0);
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.session.create')),false);
  await page.getByTestId('local-handoff-open').click();await preview.waitFor();const text=await preview.innerText();
  await page.getByTestId('local-handoff-confirm').click();await page.waitForFunction(()=>document.querySelector('.local-conversation')?.dataset.sessionId.startsWith('new-'));
  assert.equal(await page.getByTestId('local-message').inputValue(),text);
  assert.equal(await list.locator('.local-session-row').count(),count);
  assert.equal(await page.getByTestId('local-messages').getByText('TEST Claude task',{exact:true}).count(),1);
  assert.match(await page.locator('.conversation-handoff-marker').innerText(),/Codex/);
  assert.equal(await page.locator('#local-consent').isChecked(),false);
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);assert.deepEqual(await executions(page),[]);
  await page.locator('#local-consent').check();await page.getByTestId('local-send').click();
  const [sent]=await executions(page);assert.equal(sent.action,'local.session.send');assert.equal(sent.payload.text,text);assert.equal(sent.payload.permission,'MANUAL');
  await page.evaluate(()=>localStorage.setItem('workspace.fixture.state',JSON.stringify(__local)));
  await page.reload();await page.getByTestId('local-message').waitFor();
  assert.equal(await list.locator('.local-session-row').count(),count);
  assert.equal(await page.getByTestId('local-messages').getByText('TEST Claude task',{exact:true}).count(),1);assert.equal(await page.locator('.conversation-handoff-marker').count(),1);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('a team handoff retains the team answers and independent check history above the new AI',async()=>{
 const {browser,page,errors}=await setup();try{
  await seedWorkflow(page);const count=await page.getByTestId('conversation-list').locator('.local-session-row').count();
  await page.getByTestId('local-handoff-open').click();await page.getByTestId('local-handoff-preview').locator('pre').waitFor();
  assert.match(await page.getByTestId('local-handoff-preview').innerText(),/Claude Code.*인계/s);
  await page.getByTestId('local-handoff-confirm').click();await page.getByTestId('local-message').waitFor();
  assert.match(await page.getByTestId('local-messages').innerText(),/로그인 오류를 수정하고 화면 안내를 정리해 주세요/);
  assert.equal(await page.locator('.workflow-process').count(),1);
  assert.equal(await page.getByTestId('conversation-list').locator('.local-session-row').count(),count);
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('an English handoff on a small screen shows context and consent without horizontal overflow',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator('[data-action=navigate][data-value=settings]').last().click();
  await page.getByTestId('interface-language').selectOption('en');
  await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.querySelector('#interface-language').disabled);
  await page.locator('[data-action=local-return-to-work]').click();
  await page.setViewportSize({width:680,height:540});await page.getByTestId('local-handoff-open').click();
  const panel=page.getByTestId('local-handoff-preview');await panel.locator('pre').waitFor();
  assert.match(await panel.innerText(),/Hand off to Codex[\s\S]*Previous request[\s\S]*Previous verification/);
  assert.equal(await panel.evaluate(n=>n.scrollWidth>n.clientWidth+1),false);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
  await page.getByTestId('local-handoff-confirm').click();
  assert.match(await page.locator('.conversation-handoff-marker').innerText(),/Codex · Handoff draft/);
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('a current failed command suggests a reviewer and prepares a review draft with fresh consent',async()=>{
 const {browser,page,errors}=await setup();try{
  const p=await seedWorkflow(page);
  const verification=checksForReview(p);
  await page.evaluate(({id,verification})=>{
   __local.plans.find(plan=>plan.id===id).checks=verification;__local.sourceFreshness={phase:'READY'};__emit();
  },{id:p.id,verification});
  const suggestion=page.getByTestId('local-review-suggestion');
  await suggestion.getByRole('button',{name:'Claude Code에게 검토 맡기기'}).click();
  const panel=page.getByTestId('local-handoff-preview'),draft=panel.locator('pre');await draft.waitFor();
  assert.match(await draft.innerText(),/검토해 주세요[\s\S]*변경 파일[\s\S]*실패/);
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.session.create')),false);
  await panel.getByRole('button',{name:'현재 AI로 계속'}).click();assert.equal(await panel.count(),0);
  await suggestion.getByRole('button').click();await draft.waitFor();
  await page.getByTestId('local-handoff-confirm').click();await page.getByTestId('local-message').waitFor();
  assert.match(await page.getByTestId('local-message').inputValue(),/검토해 주세요/);
  assert.equal(await page.locator('#local-consent').isChecked(),false);
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('review recommendations disappear when proof is stale, missing, or the alternate AI disconnects',async()=>{
 const {browser,page,errors}=await setup();try{
  const p=await seedWorkflow(page),verification=checksForReview(p);
  const set=options=>page.evaluate(({id,verification,options})=>{
   const plan=__local.plans.find(plan=>plan.id===id);plan.checks=verification;
   if(options.missing)for(const row of Object.values(plan.checks.tasks))row.current.evidence=[];
   __local.sourceFreshness={phase:options.phase||'READY'};
   __local.providers.find(tool=>tool.provider==='claude').authenticated=!options.disconnected;
   __emit();
  },{id:p.id,verification,options});
  const suggestion=page.getByTestId('local-review-suggestion');
  assert.equal(await suggestion.count(),0);
  for(const options of [{phase:'ERROR'},{missing:true},{disconnected:true}]){
   await set({});await suggestion.waitFor();
   await set(options);await suggestion.waitFor({state:'hidden'});
   await page.getByTestId('local-handoff-open').waitFor();
  }
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('opening a review recommendation rechecks the evidence before drafting anything',async()=>{
 const {browser,page,errors}=await setup();try{
  const p=await seedWorkflow(page),verification=checksForReview(p);
  await page.evaluate(({id,verification})=>{
   __local.plans.find(plan=>plan.id===id).checks=verification;__local.sourceFreshness={phase:'READY'};__emit();
  },{id:p.id,verification});
  const suggestion=page.getByTestId('local-review-suggestion');await suggestion.waitFor();
  await page.evaluate(()=>{
   const invoke=window.aiSupervisor.invoke;
   window.aiSupervisor.invoke=(action,payload)=>{
    if(action==='local.git')__local.sourceFreshness={phase:'ERROR'};
    return invoke(action,payload);
   };
  });
  await suggestion.getByRole('button').click();
  await page.getByText('검토 추천이 바뀌었어요. 현재 대화를 다시 확인해 주세요.',{exact:false}).first().waitFor();
  await suggestion.waitFor({state:'hidden'});
  assert.equal(await page.getByTestId('local-handoff-preview').count(),0);
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.session.create')),false);
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('an explicit second opinion request suggests the connected alternate AI in a direct conversation',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.sessions[0].messages[0].text='Fix the login error and ask another AI to review the changes.';__emit();});
  const suggestion=page.getByTestId('local-review-suggestion');
  await suggestion.getByRole('button',{name:'Codex에게 검토 맡기기'}).click();
  await page.getByTestId('local-handoff-preview').locator('pre').waitFor();
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.session.create')),false);
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('the English review recommendation fits a small window and respects a request to keep the current AI',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator('[data-action=navigate][data-value=settings]').last().click();
  await page.getByTestId('interface-language').selectOption('en');
  await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.querySelector('#interface-language').disabled);
  await page.locator('[data-action=local-return-to-work]').click();await page.setViewportSize({width:680,height:540});
  const suggestion=page.getByTestId('local-review-suggestion');
  const wording=text=>page.evaluate(text=>{__local.sessions[0].messages[0].text=text;__emit();},text);
  await wording("Fix the login error, but don't ask another AI to review the changes.");
  await page.getByTestId('local-messages').getByText(/don't ask another AI/).waitFor();assert.equal(await suggestion.count(),0);
  await wording('Fix the login error and ask another AI to review the changes.');
  await suggestion.getByRole('button',{name:'Ask Codex to review'}).waitFor();
  assert.match(await suggestion.innerText(),/You asked for a second opinion/);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
  assert.deepEqual(await executions(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

function checksForReview(p){
 const {policy,budget}=p.checks.contract;
 checks(p,'FAIL');
 Object.assign(p.checks.contract,{policy,budget});
 for(const record of Object.values(p.checks.tasks))for(const item of record.current.evidence)
  Object.assign(item,{evidenceType:'command',status:'FAIL',result:{exitCode:1}});
 return p.checks;
}
