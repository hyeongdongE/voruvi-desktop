const test=require('node:test'),assert=require('node:assert/strict'),{setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');

test('compact composers leave room for the conversation and keep consent and the next action visible',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await page.setViewportSize({width:1280,height:800});
  await page.evaluate(()=>{__local.sessions.push({...__local.sessions[1],id:'density-conflict',cwd:__local.sessions[0].cwd,state:'RUNNING'});__emit();});
  for(const language of ['en','ko']){
   await page.evaluate(value=>{SupervisorI18n.setLanguage(value);__emit();},language);
   await page.waitForFunction(value=>document.documentElement.lang===value,language);
   await page.getByTestId('local-workspace-info').waitFor();
   const height=selector=>page.locator(selector).evaluate(node=>node.offsetHeight);
   assert.ok(await height('.local-composer-box')<=92,'The idle message box should fit in 92 CSS pixels');
   assert.ok(await height('.local-composer')<=180,'The blocked composer should leave room for messages');
   assert.equal(await page.getByTestId('factory-from-chat').count(),0);
   assert.equal(await page.getByTestId('local-send').isDisabled(),true);
   assert.equal(await page.locator('#local-consent').isChecked(),false);
   assert.equal(await page.locator('#local-consent').isVisible(),true);
   assert.equal(await page.locator('.local-composer-footer #local-consent').count(),1);
   assert.equal(await page.locator('.local-composer-footer [data-testid=local-workspace-info]').count(),1);
   assert.ok(await height('.local-chat-header')<=64);
   if(language==='en')assert.doesNotMatch(await page.locator('.local-consent,.local-send-guidance,.local-attention-scope').allTextContents().then(parts=>parts.join(' ')),/[가-힣]/);
   await page.getByTestId('local-message').fill('Check the layout.\nThen check the result.\nKeep this draft.');
   assert.equal(await page.getByTestId('factory-from-chat').count(),0);
   assert.ok(await height('.local-composer-box')>92,'Multiline drafting expands the input');
   await page.getByTestId('local-message').fill('');
  }
  await seedWorkflow(page);
  assert.ok(await page.locator('.workflow-composer .local-composer-box').evaluate(node=>node.offsetHeight)<=92);
  assert.equal(await page.getByTestId('workflow-send').isDisabled(),true);
  assert.deepEqual(await page.evaluate(()=>__calls.filter(c=>/local\.(session\.send|workflow\.start|verify\.)/.test(c.action))),[]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('Git history opens on demand for the active worktree and keeps the same conversation',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await page.evaluate(()=>{
   const invoke=aiSupervisor.invoke;
   aiSupervisor.invoke=async(action,payload)=>{
    if(action!=='local.git'||!payload.includeHistory)return invoke(action,payload);
    const response=await invoke(action,payload);
    return {...response,data:{...response.data,history:[{shortHash:'a1b2c3',date:'2026-11-24T00:00:00Z',subject:'<img src=x onerror=alert(1)> Commit for this worktree'}]}};
   };
  });
  await page.getByTestId('local-detail-toggle').click();
  await page.getByTestId('workspace-open-files').click();
  await page.locator('.local-file-list').waitFor();
  assert.equal(await page.evaluate(()=>__calls.some(c=>c.action==='local.git'&&c.payload.includeHistory)),false);
  await page.getByTestId('local-git-history').click();
  const history=page.getByTestId('local-git-commits');
  assert.match(await history.innerText(),/Commit for this worktree/);
  assert.equal(await history.locator('img').count(),0);
  assert.equal(await page.getByTestId('local-conversation').getAttribute('data-session-id'),'a');
  assert.deepEqual(await page.evaluate(()=>__calls.filter(c=>c.action==='local.git'&&c.payload.includeHistory).at(-1).payload),{projectId:'p',cwd:'C:/TEST/tree-a',includeHistory:true});
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('all-project attention opens the current failed check without running it',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await seedWorkflow(page);
  await page.evaluate(()=>{
   const p=__local.plans[0],t=p.tasks[0],record=p.checks.tasks[t.id];
   p.checks.status='FAIL';record.status='FAIL';record.current.assessment.rows[0].status='FAIL';
   for(const criterion of p.checks.contract.criteria)criterion.argv=['node','fixture-check.cjs'];
   p.checks.contract.criteria.find(c=>c.taskId===t.id).label='Windows fixture check';
   Object.assign(record.current.evidence[0],{evidenceType:'command',result:{exitCode:1,stderr:'fixture check failed'}});
   __emit();
  });
  await page.locator('#local-project').selectOption('q');
  await page.locator('[data-action=local-attention-scope]').click();
  await page.locator('[data-action=local-attention-open][data-project-id=p]').click();
  const failed=page.getByTestId('workspace-check-status').filter({hasText:'검사 실패'});
  await failed.waitFor();
  assert.equal(await page.locator('#local-project').inputValue(),'p');
  assert.match(await page.getByTestId('local-details').innerText(),/fixture check failed/);
  await page.waitForFunction(()=>document.activeElement?.matches('[data-testid=workspace-check-status][data-check-state=FAIL]'));
  const focusMatches=()=>{const node=document.activeElement;return !!node?.isConnected&&node.matches('[data-testid=workspace-check-status][data-check-state=FAIL]')&&node.textContent.includes('검사 실패');};
  assert.equal(await page.evaluate(focusMatches),true);
  await page.waitForFunction(()=>__calls.some(c=>c.action==='local.snapshot'&&c.payload.freshnessOnly));
  // A refresh replaces the element, not the semantic target. Check the
  // currently connected node rather than a locator's pre-refresh handle.
  await page.waitForFunction(focusMatches);
  assert.equal(await page.evaluate(focusMatches),true);
  await page.getByTestId('workflow-message').fill('기존 요청 초안');
  await page.getByTestId('workflow-fix-draft').click();
  assert.match(await page.getByTestId('workflow-message').inputValue(),/^기존 요청 초안\n\n[\s\S]+Windows fixture check \(종료 코드 1\)/);
  assert.equal(await page.getByTestId('local-details').count(),0);
  assert.deepEqual(await page.evaluate(()=>__calls.filter(c=>/^(local\.verify\.|local\.session\.(send|approve))/.test(c.action))),[]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('actual textarea newline normalization cannot create a dirty unchanged CRLF draft',async()=>{for(const lang of ['en','ko']){const {browser,page,errors}=await setup();try{await page.evaluate(lang=>{window.__editorInitialText='\ufeffone\r\ntwo\r\n';SupervisorI18n.setLanguage(lang);},lang);await openEditorFixture(page);const area=page.locator('#workspace-editor-text');assert.equal(await area.inputValue(),'\ufeffone\ntwo\n');await area.dispatchEvent('input');assert.equal(await page.getByTestId('workspace-editor-save').isDisabled(),true);await area.fill('\ufeffone\ntwo edited\n');await page.getByTestId('workspace-editor-save').click();await page.waitForFunction(()=>document.querySelector('#workspace-editor-text')?.readOnly);const saves=await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save'));assert.equal(saves.length,1);assert.equal(saves[0].payload.text,'\ufeffone\ntwo edited\n');assert.deepEqual(errors,[]);}finally{await browser.close();}}});

test('opening a file with a leading blank line retains it in the actual textarea',async()=>{const {browser,page,errors}=await setup();try{await page.evaluate(()=>window.__editorInitialText='\r\none\r\ntwo\r\n');await openEditorFixture(page);assert.equal(await page.locator('#workspace-editor-text').inputValue(),'\none\ntwo\n');await page.locator('#workspace-editor-text').dispatchEvent('input');assert.equal(await page.getByTestId('workspace-editor-save').isDisabled(),true);assert.deepEqual(errors,[]);}finally{await browser.close();}});
test('a beginner can open files and checks directly from task summary without starting work',async()=>{const {browser,page,errors}=await setup();try{await page.getByTestId('local-detail-toggle').click();await page.getByTestId('workspace-open-files').click();await page.locator('.local-file-list').waitFor();assert.equal(await page.getByTestId('workspace-open-files').count(),0);await page.locator('[data-action=local-detail-tab][data-value=summary]').click();await page.getByTestId('workspace-open-checks').click();assert.match(await page.locator('.workspace-terminal').innerText(),/승인된 검사 명령이 없어요/);assert.equal(await page.evaluate(()=>__calls.filter(c=>['local.workflow.start','local.session.send','local.verify.commands','local.verify.run'].includes(c.action)).length),0);assert.deepEqual(errors,[]);}finally{await browser.close();}});
test('conflict comparison preserves the draft, identifies disk content, and copy is an explicit action',async()=>{const {browser,page,errors}=await setup();try{await page.evaluate(()=>{const old=aiSupervisor.invoke;aiSupervisor.invoke=async(action,p={})=>{if(action==='local.git'){const r=await old(action,p);return {ok:true,data:{...r.data,selectedFile:p.file||null}};}if(!action.startsWith('local.editor.')&&action!=='local.clipboard.write')return old(action,p);__calls.push({action,payload:p});if(action==='local.editor.open')return {ok:true,data:{ticketId:'ticket-'+__calls.length,projectId:p.projectId,cwd:p.cwd,file:p.file,text:window.__external?'outside <img src=x onerror=alert(1)>':'before'}};if(action==='local.editor.save'){window.__external=true;return {ok:false,error:{code:'EDITOR_CONFLICT',message:'파일이 바뀌었어요. 작성한 내용은 유지했어요. 다시 열고 확인해 주세요.',status:409}};}return {ok:true,data:{}};};});await page.getByTestId('local-detail-toggle').click();await page.getByTestId('workspace-open-files').click();await page.locator('[data-action=local-file-select]').first().click();await page.getByTestId('workspace-editor-open').click();await page.locator('#workspace-editor-text').fill('내가 작성한 내용');await page.getByTestId('workspace-editor-save').click();await page.getByTestId('workspace-editor-recover').waitFor();assert.equal(await page.getByTestId('workspace-editor-save').isDisabled(),true);await page.getByTestId('workspace-editor-copy').click();assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.clipboard.write').at(-1).payload.text),'내가 작성한 내용');await page.getByTestId('workspace-editor-recover').click();assert.equal(await page.locator('#workspace-editor-text').inputValue(),'내가 작성한 내용');assert.match(await page.locator('.workspace-file-comparison').innerText(),/현재 디스크.*outside/s);assert.equal(await page.locator('.workspace-file-comparison img').count(),0);for(const lang of ['en','ko']){await page.evaluate(lang=>{SupervisorI18n.setLanguage(lang);__emit();},lang);await page.waitForFunction(v=>document.documentElement.lang===v,lang);await page.waitForTimeout(150);for(const [width,height] of [[1440,900],[819,614],[683,512]]){await page.setViewportSize({width,height});const bounds=await page.locator('.workspace-editor').evaluate(n=>{const b=n.getBoundingClientRect();return {left:b.left,right:b.right,w:innerWidth,scroll:n.scrollWidth,client:n.clientWidth};});assert.ok(bounds.left>=0&&bounds.right<=bounds.w+2&&bounds.scroll<=bounds.client+2,JSON.stringify(bounds));for(const id of ['dialog-close','workspace-editor-save']){const b=await page.getByTestId(id).evaluate(n=>{n.scrollIntoView({block:'nearest',behavior:'instant'});const b=n.getBoundingClientRect();return {x:b.x,y:b.y,width:b.width,height:b.height};});assert.ok(b.x>=0&&b.x+b.width<=width+2&&b.y>=0&&b.y+b.height<=height+2,JSON.stringify({id,b,width,height}));}}}assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save').length),1);await page.getByTestId('dialog-close').click();await page.getByTestId('workspace-editor-keep').click();assert.equal(await page.locator('#workspace-editor-text').inputValue(),'내가 작성한 내용');assert.deepEqual(errors,[]);}finally{await browser.close();}});
test('current running and stop-request states are distinct from folded previous output across languages and screen sizes',async()=>{const {browser,page,errors}=await setup();try{await seedWorkflow(page);await page.evaluate(()=>{const p=__local.plans[0],t=p.tasks[0];p.checks.contract.criteria=[{id:'qa',taskId:t.id,kind:'command',label:'프로젝트에 허용한 공개 검사',argv:['node','long-folder/'.repeat(35)+'check.cjs']}];p.checks.status='NOT_RUN';const previous=p.checks.tasks[t.id];p.checks.tasks[t.id]={...previous,phase:'VERIFYING',status:'NOT_RUN',current:{...previous.current,assessment:{status:'PASS',rows:[{criterionId:'qa',status:'PASS',evidenceId:'old-qa'}]},evidence:[{id:'old-qa',criterionId:'qa',evidenceType:'command',result:{exitCode:0,stdout:'PREVIOUS_SUCCESS',stderr:''}}]}};__emit();});await page.getByTestId('local-detail-toggle').click();await page.getByTestId('workspace-open-checks').click();for(const lang of ['en','ko']){await page.evaluate(lang=>{SupervisorI18n.setLanguage(lang);__emit();},lang);await page.waitForFunction(expected=>document.querySelector('[data-testid=workspace-check-status]')?.textContent.includes(expected),lang==='en'?'Running':'검사 중');for(const theme of ['light','dark']){await page.emulateMedia({colorScheme:theme});for(const [width,height] of [[1440,900],[819,614]]){await page.setViewportSize({width,height});assert.match(await page.getByTestId('workspace-check-status').innerText(),lang==='en'?/Running/:/검사 중/);assert.equal(await page.locator('[data-check-history]').evaluate(n=>n.open),false);assert.equal(await page.locator('[data-command-details]').evaluate(n=>n.open),false);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2),false);}}}await page.evaluate(()=>{const p=__local.plans[0];p.checks.stopped=true;p.checks.tasks[p.tasks[0].id].phase='IDLE';__emit();});await page.waitForFunction(()=>document.querySelector('[data-testid=workspace-check-status]')?.textContent.includes('중단 요청'));assert.match(await page.getByTestId('workspace-check-status').innerText(),/중단 요청/);assert.doesNotMatch(await page.getByTestId('workspace-check-status').innerText(),/통과|0/);await page.locator('[data-check-history] summary').click();assert.match(await page.locator('.workspace-terminal-output').innerText(),/PREVIOUS_SUCCESS/);assert.deepEqual(errors,[]);}finally{await browser.close();}});

async function openEditorFixture(page){await page.evaluate(()=>{const old=aiSupervisor.invoke;aiSupervisor.invoke=async(action,p={})=>{if(action==='local.git'){const r=await old(action,p);return {ok:true,data:{...r.data,selectedFile:p.file||null}};}if(!action.startsWith('local.editor.'))return old(action,p);__calls.push({action,payload:p});if(action==='local.editor.open')return {ok:true,data:{ticketId:'editor-ticket-'+__calls.length,projectId:p.projectId,cwd:p.cwd,file:p.file,text:window.__editorInitialText??'before'}};if(window.__conflict)return {ok:false,error:{code:'EDITOR_CONFLICT',message:'Conflict',status:409}};return {ok:true,data:{saved:true,backup:'C:/private/recovery.bak'}};};});await page.getByTestId('local-detail-toggle').click();await page.getByTestId('workspace-open-files').click();await page.locator('[data-action=local-file-select]').first().click();await page.getByTestId('workspace-editor-open').click();await page.locator('#workspace-editor-text').waitFor();}
test('Ctrl+S saves only the active edited file and preserves conflict guards and keyboard focus',async()=>{const {browser,page,errors}=await setup();try{await openEditorFixture(page);await page.locator('#workspace-editor-text').focus();await page.keyboard.press('Control+s');assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save').length),0);await page.locator('#workspace-editor-text').fill('keyboard draft');await page.keyboard.press('Control+s');await page.waitForFunction(()=>document.querySelector('#workspace-editor-text')?.readOnly,null,{timeout:1800});assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save').length),1);await page.keyboard.press('Control+s');assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save').length),1);await page.getByTestId('workspace-editor-again').click();await page.locator('#workspace-editor-text').fill('preserved conflicting draft');await page.evaluate(()=>window.__conflict=true);await page.keyboard.press('Control+s');await page.getByTestId('workspace-editor-recover').waitFor();await page.keyboard.press('Control+s');assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='local.editor.save').length),2);assert.equal(await page.locator('#workspace-editor-text').inputValue(),'preserved conflicting draft');await page.keyboard.press('Escape');await page.getByTestId('workspace-editor-keep').click();for(let i=0;i<12;i++){await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>!!document.activeElement.closest('.workspace-editor')),true);}assert.deepEqual(errors,[]);}finally{await browser.close();}});

test('unknown file status can be refreshed from the terminal without running checks or any Provider',async()=>{const {browser,page,errors}=await setup();try{await seedWorkflow(page);await page.evaluate(()=>{const p=__local.plans[0],t=p.tasks[0];p.checks.contract.criteria=[{id:'qa',taskId:t.id,kind:'command',label:'Allowed check',argv:['node','check.cjs']}];p.checks.tasks[t.id]={...p.checks.tasks[t.id],phase:'IDLE',status:'PASS',current:{...p.checks.tasks[t.id].current,evidence:[{criterionId:'qa',evidenceType:'command',result:{exitCode:0,stdout:'OLD_SUCCESS',stderr:''}}]}};__emit();});await page.getByTestId('local-detail-toggle').click();assert.deepEqual(errors,[]);await page.getByTestId('workspace-open-checks').click();await page.waitForFunction(()=>document.querySelector('[data-check-state=PASS]'));await page.evaluate(()=>{const p=__local.plans[0];__local.sourceFreshness={epoch:'test',revision:10,phase:'ERROR',issues:[{planId:p.id}]};__emit();const old=aiSupervisor.invoke;aiSupervisor.invoke=async(a,p)=>{if(a==='local.snapshot')__local.sourceFreshness={epoch:'test',revision:11,phase:'READY',issues:[]};return old(a,p);};});await page.locator('[data-check-state=SOURCE_UNKNOWN]').waitFor();await page.locator('.workspace-terminal [data-action=local-freshness-refresh]').click();await page.waitForFunction(()=>document.querySelector('[data-check-state=PASS]'));assert.equal(await page.evaluate(()=>__calls.filter(c=>['local.verify.commands','local.verify.run','local.session.send','local.workflow.start'].includes(c.action)).length),0);assert.deepEqual(errors,[]);}finally{await browser.close();}});


test('layout presets and a named width survive reload during a synthetic run',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await page.evaluate(()=>{const v=__local.sessions[0];v.state='RUNNING';v.runId='layout-run';sessionStorage.setItem('layout-fixture','ready');localStorage.setItem('workspace.fixture.state',JSON.stringify(__local));__emit();});
  await page.getByTestId('workspace-layout-menu').locator('summary').click();
  await page.getByTestId('layout-preset-review').click();
  await page.locator('.local-file-list').waitFor();
  assert.equal(await page.getByTestId('local-conversation').getAttribute('data-session-id'),'a');
  const grip=page.getByTestId('workspace-detail-grip');
  const previous=Number(await grip.getAttribute('aria-valuenow'));
  await grip.press('ArrowLeft');
  assert.equal(Number(await grip.getAttribute('aria-valuenow')),previous+20);
  const menu=page.getByTestId('workspace-layout-menu');
  if(await menu.getAttribute('open')===null)await menu.locator('summary').click();
  await page.getByTestId('workspace-layout-name').fill('My quick review');
  await page.getByTestId('workspace-layout-save').click();
  await page.getByTestId('layout-preset-runs').click();
  await grip.press('ArrowRight');
  if(await menu.getAttribute('open')===null)await menu.locator('summary').click();
  await page.getByTestId('workspace-layout-custom').click();
  assert.equal(Number(await grip.getAttribute('aria-valuenow')),previous+20);
  await page.reload();
  await page.locator('.local-file-list').waitFor();
  assert.equal(Number(await grip.getAttribute('aria-valuenow')),previous+20);
  assert.match(await menu.locator('summary').innerText(),/My quick review/);
  assert.deepEqual(await page.evaluate(()=>__calls.filter(c=>['local.workflow.start','local.session.send','local.session.approve','local.verify.run'].includes(c.action))),[]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('ordinary panel use is remembered separately for each project',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await page.getByTestId('local-detail-toggle').click();
  await page.getByTestId('workspace-open-checks').click();
  await page.locator('.workspace-terminal').waitFor();
  const project=page.getByTestId('local-project');
  await project.selectOption('q');
  assert.equal(await page.getByTestId('local-details').count(),0);
  await page.getByTestId('local-detail-toggle').click();
  await page.getByTestId('workspace-open-files').click();
  await page.locator('.local-file-list').waitFor();
  await project.selectOption('p');await page.locator('.workspace-terminal').waitFor();
  await page.reload();await page.locator('.workspace-terminal').waitFor();
  await project.selectOption('q');await page.locator('.local-file-list').waitFor();
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('an approval stays reachable from a saved review layout on a narrow screen',async()=>{
 const {browser,page,errors}=await setup();
 try{
  await page.setViewportSize({width:674,height:488});
  await page.getByTestId('workspace-layout-menu').locator('summary').click();
  await page.getByTestId('layout-preset-review').click();
  await page.getByTestId('local-details').waitFor();
  await page.evaluate(()=>{const v=__local.sessions[0];v.state='WAITING_APPROVAL';v.runId='layout-approval-run';v.approval={runId:v.runId,requestId:'layout-approval',title:'Synthetic approval'};__emit();});
  await page.locator('.local-chat-header').getByTestId('local-approval-open').click();
  const approval=page.getByTestId('local-approval');await approval.waitFor();
  assert.equal(await approval.evaluate(el=>el===document.activeElement),true);
  assert.equal(await page.getByTestId('local-approve').getAttribute('data-request-id'),'layout-approval');
  assert.deepEqual(await page.evaluate(()=>__calls.filter(({action})=>action==='local.session.approve'||action==='local.session.send')),[]);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
