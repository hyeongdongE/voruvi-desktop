const test=require('node:test'),assert=require('node:assert/strict');
const {setup}=require('./helpers/workspace-fixture.cjs');
for(const lang of ['en','ko'])test(`${lang}: schedule review requires consent, keeps the draft, pauses and resumes without AI or overflow`,async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(lang=>{
   SupervisorI18n.setLanguage(lang);document.documentElement.lang=lang;
   __local.projects[0].workflow={provider:'codex',consent:true};__local.reusableRequests=[{id:'w',projectId:'p',name:'Synthetic saved method',text:'Check synthetic files',memoryReference:{commands:[['node','check.cjs']]}}];__local.schedules=[];
   const invoke=aiSupervisor.invoke;aiSupervisor.invoke=async(action,payload={})=>{
    if(!action.startsWith('local.schedule.'))return invoke(action,payload);__calls.push({action,payload});
    if(action==='local.schedule.prepare')return {ok:true,data:{...payload,quoteId:'q',name:'Synthetic saved method',provider:'codex',permission:'PROJECT_AUTO',nextRunAt:'2026-11-19T00:00:00Z',timeZone:'Asia/Seoul',executionLimits:{maxProviderRequests:2,maxRework:1},allowedChanges:[]}};
    if(action==='local.schedule.create')__local.schedules.push({id:'s',projectId:'p',workflowId:'w',rule:'DAILY',time:'09:00',weekday:null,attempts:0,maxRuns:5,state:'ACTIVE',revision:1,nextRunAt:'2026-11-19T00:00:00Z',occurrence:null,history:[]});
    if(action==='local.schedule.pause'){__local.schedules[0].state='PAUSED';__local.schedules[0].reasonCode='PAUSED_BY_USER';__local.schedules[0].revision++;}
    if(action==='local.schedule.resume'){__local.schedules[0].state='ACTIVE';__local.schedules[0].reasonCode='NONE';__local.schedules[0].revision++;}
    if(action==='local.schedule.archive'){__local.schedules[0].state='ARCHIVED';__local.schedules[0].reasonCode='ARCHIVED';__local.schedules[0].revision++;}
    if(action==='local.schedule.unarchive'){__local.schedules[0].state='PAUSED';__local.schedules[0].reasonCode='RESTORED_PAUSED';__local.schedules[0].revision++;}
    __emit();return {ok:true,data:__local.schedules[0]};
   };__emit();
  },lang);
  await page.locator('[data-action=local-new]').first().click();await page.getByTestId('workflow-message').fill('Do not change my draft.');
  const panel=page.locator('.schedule-panel');await panel.locator(':scope>summary').click();await page.getByTestId('schedule-method').selectOption('w');
  await page.getByTestId('schedule-prepare').click();await page.getByTestId('schedule-create').waitFor();assert.equal(await page.getByTestId('schedule-create').isDisabled(),true);
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.schedule.create')),false);assert.equal(/[가-힣]/.test(await panel.innerText()),lang==='ko',await panel.innerText());
  for(const [field,v] of [['maxRuns','3'],['time','11:00']]){await page.locator('[data-schedule-input=confirmed]').check();await page.locator(`[data-schedule-input=${field}]`).fill(v);assert.equal(await page.locator('.schedule-preview').count(),0,'Changed settings must immediately invalidate the displayed quote');assert.equal(await page.getByTestId('schedule-create').count(),0);await page.getByTestId('schedule-prepare').click();await page.locator('.schedule-preview').waitFor();assert.equal(await page.locator('[data-schedule-input=confirmed]').isChecked(),false);assert.equal(await page.getByTestId('schedule-create').isDisabled(),true);}
  await page.locator('[data-schedule-input=confirmed]').check();await page.getByTestId('schedule-create').click();await page.getByTestId('schedule-pause').waitFor();
  await page.getByTestId('schedule-pause').click();await page.locator('.schedule-reason').waitFor();assert.equal(/[가-힣]/.test(await page.locator('.schedule-reason').innerText()),lang==='ko');await page.getByTestId('schedule-resume').click();await page.getByTestId('schedule-pause').waitFor();
  const calls=await page.evaluate(()=>__calls);assert.equal(calls.filter(c=>c.action==='local.schedule.create').length,1);assert.deepEqual(calls.find(c=>c.action==='local.schedule.resume').payload,{scheduleId:'s',revision:2,confirmed:true});
  assert.equal(calls.some(c=>['local.workflow.start','local.workflow.configure','local.session.send'].includes(c.action)),false);
  assert.equal(await page.getByTestId('workflow-message').inputValue(),'Do not change my draft.');
  await page.getByTestId('schedule-pause').click();await page.getByTestId('schedule-archive').click();await page.locator('.schedule-archived>summary').click();await page.getByTestId('schedule-unarchive').click();await page.getByTestId('schedule-resume').waitFor();assert.equal(await page.getByTestId('schedule-pause').count(),0,'Restored schedules must remain paused');assert.equal(/[가-힣]/.test(await panel.innerText()),lang==='ko',await panel.innerText());
  for(const size of [{width:1440,height:900},{width:1024,height:768},{width:683,height:512}]){await page.setViewportSize(size);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);}
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
