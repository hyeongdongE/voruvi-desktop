const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');

function contrast(a,b){
 const luminance=value=>value.match(/[\d.]+/g).slice(0,3).map(Number).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;}).reduce((n,v,i)=>n+v*[.2126,.7152,.0722][i],0);
 const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);
}

test('desktop shell has one primary conversation action and readable neutral surfaces in both themes',async()=>{
 const {browser,page,errors}=await setup();try{
  for(const theme of ['light','dark']){
   await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
   const style=await page.evaluate(()=>{
    const css=n=>getComputedStyle(n),side=document.querySelector('.local-sidebar'),primary=side.querySelector('[data-action=local-new]'),secondary=side.querySelector('[data-action=factory-open]');
    return {primary:{bg:css(primary).backgroundColor,fg:css(primary).color},secondary:css(secondary).backgroundColor,surface:css(document.querySelector('.local-main')).backgroundColor,text:css(document.body).color,sidebar:css(side).backgroundColor};
   });
   assert.notEqual(style.primary.bg,style.secondary,'Secondary navigation must not compete with New conversation');
   assert.equal(await page.getByTestId('local-new').locator('svg').count(),1);
   assert.equal(await page.locator('.local-new-task[data-action=factory-open] svg').count(),1);
   const logo=await page.locator('.brand-wordmark:visible').boundingBox();assert.ok(logo.width<=104&&logo.height<=27,'Logo and wordmark should stay compact');
   assert.ok(contrast(style.primary.bg,style.primary.fg)>=4.5,JSON.stringify(style));
   assert.ok(contrast(style.surface,style.text)>=7,JSON.stringify(style));
   const rgb=style.sidebar.match(/\d+/g).slice(0,3).map(Number);assert.ok(Math.max(...rgb)-Math.min(...rgb)<=12,'Sidebar should have a neutral, restrained tint');
   assert.equal(await page.getByTestId('local-details').count(),0);
   assert.equal(await page.locator('#local-consent').isChecked(),false);
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('attention updates outside search, opens the exact approval with the keyboard and never sends or approves',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.getByTestId('local-search').fill('nothing matches');
  await page.evaluate(()=>{
   const a=__local.sessions.find(s=>s.id==='a'),b=__local.sessions.find(s=>s.id==='b'),q=__local.sessions.find(s=>s.id==='q');
   a.state='FAILED';a.error='Synthetic connection failure';
   b.state='WAITING_APPROVAL';b.runId='current-run';b.approval={requestId:'current-request',runId:b.runId,title:'선택한 파일 수정',detail:'Synthetic permission request'};
   q.state='WAITING_APPROVAL';q.runId='private-run';q.approval={requestId:'private-request',runId:q.runId,title:'PRIVATE_APPROVAL'};__emit();
  });
  const attention=page.getByTestId('local-attention');await page.waitForFunction(()=>document.querySelectorAll('.local-attention-row').length===2);
  assert.equal(await attention.locator('.local-attention-row').count(),2);assert.equal(await attention.locator('[data-action=local-attention-scope]').count(),1);assert.doesNotMatch(await attention.innerText(),/PRIVATE_APPROVAL|SECRET_OTHER_PROJECT/);
  const opener=attention.locator('.local-attention-row[data-value=b]');assert.equal(await opener.getAttribute('data-project-id'),'p');assert.equal(await opener.getAttribute('data-run-id'),'current-run');assert.equal(await opener.getAttribute('data-request-id'),'current-request');await opener.focus();await opener.press('Enter');
  await page.getByTestId('local-approval').waitFor();await page.waitForFunction(()=>document.querySelector('#local-approval')===document.activeElement);
  assert.equal(await page.getByTestId('local-approve').getAttribute('data-request-id'),'current-request');
  assert.equal(await page.getByTestId('local-approve').getAttribute('data-run-id'),'current-run');
  await page.evaluate(()=>{const b=__local.sessions.find(s=>s.id==='b');b.approval.runId='stale-run';__emit();});
  await page.waitForFunction(()=>document.querySelectorAll('.local-attention-row').length===1);
  assert.equal(await attention.locator('.local-attention-row[data-value=b]').count(),0);assert.equal(await attention.locator('.local-attention-row[data-value=a]').count(),1);
  assert.equal(await page.evaluate(()=>__calls.some(x=>['local.session.approve','local.session.send','local.session.create','local.workflow.start'].includes(x.action))),false);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('settings lead to free records and exports without a subscription or credit screen',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.membership={tier:'DEVELOPMENT_PLUS',developmentAvailable:true,label:'LEGACY_PLUS'};__emit();});
  await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.getByRole('button',{name:'내 기록 내보내기',exact:true}).click();
  const body=await page.getByTestId('page').innerText();assert.match(body,/내 기록/);assert.match(body,/무료/);assert.match(body,/사용료는 별도/);assert.doesNotMatch(body,/Plus|Free|LEGACY_PLUS|멤버십|크레딧|14일|청구/);
  assert.equal(await page.locator('[data-action=product-records]').count(),1);assert.equal(await page.locator('[data-action^=product-plus]').count(),0);
  assert.equal(await page.evaluate(()=>__calls.some(x=>/membership|checkout|purchase/.test(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('saved work method loads its current-project request and inspection rules without starting or carrying consent',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{
   __local.projects[0].workflow={id:'g',version:1,root:'C:/TEST/project',provider:'codex',permission:'PROJECT_AUTO',consent:true,maxInitialRequests:3,maxRework:1,testArgv:['node','--test']};
   __local.reusableRequests=[{id:'method',projectId:'p',name:'API 반복 검사',text:'합성 반복 요청',memoryReference:{commands:[['node','--test']]}}];
   window.__prepared={projectId:'p',workflowId:'method',name:'API 반복 검사',text:'합성 반복 요청',provider:'codex',executionMode:'DEVELOPMENT',worktreePath:'C:/TEST/project',allowedChanges:['src/api.cjs'],stamp:'a'.repeat(64),suggestedLimits:{maxProviderRequests:2,maxRework:1},memoryReference:{status:'MATCHED_DECLARED_CONTEXT',commands:[['node','--test']]}};__emit();
  });
  await page.getByTestId('local-new').click();await page.locator('.reusable-requests>summary').click();assert.match(await page.locator('.reusable-requests').innerText(),/검사 방법 1개/);
  await page.locator('[data-action=product-prepare]').click();await page.locator('.workflow-repeat-prepared').waitFor();assert.equal(await page.getByTestId('workflow-message').inputValue(),'합성 반복 요청');assert.match(await page.locator('.workflow-repeat-prepared').innerText(),/실행 최대 2회/);
  assert.equal(await page.evaluate(()=>__calls.some(x=>['local.workflow.start','local.session.send','local.session.approve'].includes(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('bounded compact appearance persists and resetting only layout keeps background preference intact',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator('[data-action=navigate][data-value=settings]').first().click();assert.equal(await page.locator('[data-action=preferences-compact]').count(),1);
  await page.locator('[data-action=preferences-background]').check();await page.locator('[data-action=preferences-compact]').check();await page.waitForFunction(()=>document.body.dataset.density==='compact');
  await page.reload();await page.getByTestId('local-project').waitFor();await page.waitForFunction(()=>document.body.dataset.density==='compact');
  await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.getByRole('button',{name:'화면 설정 초기화',exact:true}).click();await page.waitForFunction(()=>document.body.dataset.density==='comfortable');
  assert.equal(await page.locator('[data-action=preferences-background]').isChecked(),true);assert.equal(await page.locator('[data-action=preferences-compact]').isChecked(),false);assert.equal(await page.evaluate(()=>__calls.some(x=>['local.workflow.start','local.session.send'].includes(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('companion settings preview is local, explicitly scoped and never offers remote execution or approval',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{window.__companion={status:'PREPARATION_ONLY',transport:'NOT_CONNECTED',readOnly:true,actions:[],projects:[{id:'p',name:'TEST project'}],items:[{title:'개인 대화 1',execution:'RUNNING',needsAttention:false}],remaining:0};});
  await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.locator('.companion-settings>summary').click();await page.getByRole('button',{name:'공유할 정보 미리보기',exact:true}).click();
  const preview=page.getByRole('region',{name:'공유 정보 미리보기'});await preview.waitFor();assert.match(await preview.innerText(),/연결 안 됨|읽기 전용/);assert.match(await preview.innerText(),/개인 대화 1/);assert.equal(await preview.getByRole('button').count(),0);
  const calls=await page.evaluate(()=>__calls.filter(c=>c.action==='local.companion.preview'));assert.deepEqual(calls.map(c=>c.payload),[{projectIds:['p']}]);assert.equal(await page.evaluate(()=>__calls.some(x=>['local.workflow.start','local.session.send','local.session.approve'].includes(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('attention remains reachable with many long titles and a collapsed navigation rail',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{for(let i=0;i<14;i++)__local.sessions.push({...__local.sessions[0],id:'failed-'+i,state:'FAILED',title:'아주 긴 작업 이름과 오류 확인 '.repeat(12)});__emit();});
  const attention=page.getByTestId('local-attention');await page.waitForFunction(()=>document.querySelectorAll('.local-attention-row').length===14);
  assert.equal(await attention.locator('.local-attention-row').count(),14);assert.equal(await attention.locator('[data-action=local-attention-scope]').count(),1);
  const shape=await attention.locator('.local-attention-list').evaluate(n=>({height:n.clientHeight,scroll:n.scrollHeight,width:n.clientWidth,content:n.scrollWidth}));assert.ok(shape.height<=180);assert.ok(shape.scroll>shape.height);assert.ok(shape.content<=shape.width+1);
  await page.getByTestId('sidebar-toggle').click();await page.waitForFunction(()=>document.querySelector('.local-sidebar').classList.contains('collapsed'));
  const row=attention.locator('.local-attention-row[data-value=failed-0]');assert.ok(await row.getAttribute('aria-label'));assert.equal(await row.getAttribute('data-project-id'),'p');await row.click();
  await page.waitForFunction(()=>document.querySelector('[data-testid=local-conversation]')?.dataset.sessionId==='failed-0');
  assert.equal(await page.evaluate(()=>__calls.some(x=>['local.session.send','local.session.approve','local.session.stop'].includes(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('team process is closed, keyboard operable and retains disclosure and focus on live updates',async()=>{
 const {browser,page,errors}=await setup();try{
  await seedWorkflow(page);const process=page.locator('.workflow-process'),summary=process.locator(':scope > summary');
  assert.equal(await process.evaluate(n=>n.open),false);assert.equal(await process.locator('.workflow-team-preview .team-avatar').count(),2);assert.match(await summary.textContent(),/Ari|Lumi/);
  assert.equal(await process.locator('.agent-process').first().isVisible(),false);
  await summary.focus();await summary.press('Enter');assert.equal(await process.evaluate(n=>n.open),true);assert.equal(await process.locator('.agent-process').count(),2);
  await page.evaluate(()=>{__local.plans[0].checks.status='FAIL';__local.plans[0].checks.tasks.a.status='FAIL';__emit();});
  await page.waitForFunction(()=>document.querySelector('.workflow-process-state')?.dataset.processCheck==='FAIL');
  assert.equal(await process.evaluate(n=>n.open),true);assert.equal(await summary.evaluate(n=>n===document.activeElement),true);
  await summary.press('Space');assert.equal(await process.evaluate(n=>n.open),false);
  assert.equal(await page.evaluate(()=>__calls.some(x=>['local.workflow.start','local.session.send','local.session.approve'].includes(x.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('refined shell, attention and team process fit all 18 viewport/theme/scale combinations',{timeout:60000},async()=>{
 const {browser,page,errors}=await setup();try{
  await seedWorkflow(page);
  await page.evaluate(()=>{__local.projects[0].name='화면 검증용 긴 프로젝트 이름 '.repeat(8);__local.sessions[0].state='FAILED';__local.sessions[0].title='입력 검증 오류를 확인하고 다시 작업하는 긴 대화 제목 '.repeat(8);__emit();});
  const records=[];
  for(const theme of ['light','dark'])for(const [width,height] of [[1440,900],[1280,800],[1024,768]])for(const scale of [1,1.25,1.5]){
   await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});await page.setViewportSize({width:Math.floor(width/scale),height:Math.floor(height/scale)});
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const shape=await page.evaluate(()=>{
    const rect=selector=>{const n=document.querySelector(selector),r=n.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height,overflow:n.scrollWidth>n.clientWidth+1};};
    return {width:innerWidth,height:innerHeight,overflow:document.documentElement.scrollWidth>innerWidth+1,process:rect('.workflow-process>summary'),composer:rect('.workflow-composer'),messages:rect('.local-messages')};
   });
   const id={theme,width,height,scale};records.push({...id,shape});
   assert.equal(shape.overflow,false,JSON.stringify({...id,shape}));assert.equal(shape.process.overflow,false,JSON.stringify({...id,shape}));assert.ok(shape.process.right<=shape.width+1);
   assert.ok(shape.composer.bottom<=shape.height+1&&shape.composer.y>=0,JSON.stringify({...id,shape}));assert.ok(shape.messages.height>=100,JSON.stringify({...id,shape}));
   const summary=page.locator('.workflow-process>summary');await summary.click();assert.equal(await page.locator('.workflow-process').evaluate(n=>n.open),true);await summary.click();
   if(process.env.HERDR_CAPTURE_DIR)await page.screenshot({path:require('node:path').join(process.env.HERDR_CAPTURE_DIR,`matrix-${theme}-${width}-${height}-${scale}.png`)});
  }
  if(process.env.HERDR_CAPTURE_DIR)require('node:fs').writeFileSync(require('node:path').join(process.env.HERDR_CAPTURE_DIR,'viewport-results.json'),JSON.stringify(records,null,2));
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
