// Actual Electron presentation checks against a disposable synthetic-workflow profile.
// This helper never starts a worker or changes any execution/permission setting.
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
async function verifyLanguageJourney({app,page,invoke,projectId,output}){
 await fs.mkdir(output,{recursive:true});
 const originalTitle='내 지식 — A long original title for checking layout without translating user records';
 const originalContent='Original knowledge content. 한국어 원문 유지. No data translation.';
 const pending='Unsent request — 한국어 원문과 a deliberately long English phrase must survive language changes.';
 await invoke('local.brain.remember',{projectId,title:originalTitle,content:originalContent,scope:'PROJECT',mode:'AUTO',kind:'USER_PROVIDED',consent:true});
 const before=await app.evaluate(()=>JSON.stringify({projects:__brainRuntime.data.projects,sessions:__brainRuntime.data.sessions,plans:__brainRuntime.data.plans}));
 const preferences=await invoke('app.preferences'),knowledge=await invoke('local.brain.list',{projectId,query:''}),calls=await app.evaluate(()=>__brainTest.starts.length);
 await page.locator('[data-action=navigate][data-value=requests]').last().click();await page.locator('[data-action=local-conversation-select]').first().click();await page.getByTestId('workflow-message').fill(pending);
 const matrix=[],screenshots=[],uxChecks=[];
 async function settings(){await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.getByTestId('interface-language').waitFor();}
 async function open(){await page.locator('[data-action=navigate][data-value=requests]').last().click();await page.getByTestId('workflow-message').waitFor();assert.equal(await page.getByTestId('workflow-message').inputValue(),pending);}
 async function check(area,language,theme,width,height,zoom){
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const problems=await page.evaluate(()=>{const issues=[];if(document.documentElement.scrollWidth>innerWidth+1)issues.push('root horizontal overflow');
   for(const n of document.querySelectorAll('.local-sidebar-footer button,.wiki-detail-heading button,.workflow-process>summary,.page-heading h1')){const r=n.getBoundingClientRect();if(!r.width||!r.height)continue;if(n.scrollWidth>n.clientWidth+2)issues.push(n.className+': '+n.innerText);if(n.matches('.wiki-detail-heading button')&&r.height>36)issues.push('knowledge Close wraps');}
   const h=document.querySelector('.wiki-detail-heading');if(h){const a=h.querySelector('h2')?.getBoundingClientRect(),b=h.querySelector('button')?.getBoundingClientRect();if(a&&b&&a.right>b.left+1)issues.push('title overlaps Close');}
   const thread=document.querySelector('.workflow-thread');if(thread&&thread.clientHeight<120)issues.push('insufficient conversation reading space');return issues;});
  assert.deepEqual(problems,[],JSON.stringify({area,language,theme,width,height,zoom,problems}));
  matrix.push({area,language,theme,width,height,zoom});
  if(theme==='light'&&width===1440&&zoom===1||theme==='dark'&&width===1024&&zoom===1.5){
   const name=`${language}-${theme}-${width}-${zoom}-${area}.png`;
   const selector=area==='settings'?'#interface-language':area==='knowledge-detail'?'[data-testid=wiki-detail]':area==='process'?'.agent-process':area==='conversation'?'.final-outcome':'[data-testid=wiki-page]';
   await page.evaluate(selector=>document.querySelector(selector)?.scrollIntoView({block:'nearest'}),selector);
   await app.evaluate(async({BrowserWindow},file)=>{const image=await BrowserWindow.getAllWindows()[0].webContents.capturePage();process.getBuiltinModule('fs').writeFileSync(file,image.toPNG());},path.join(output,name));screenshots.push(name);
  }
 }
 for(const language of ['en','ko']){
  await settings();await page.getByTestId('interface-language').selectOption(language);await page.waitForFunction(l=>document.documentElement.lang===l&&!document.querySelector('#interface-language').disabled,language);
  for(const theme of ['light','dark']){await page.emulateMedia({colorScheme:theme});
   for(const [width,height] of [[1440,900],[1280,800],[1024,768]])for(const zoom of [1,1.25,1.5]){
    await app.evaluate(({BrowserWindow},{width,height,zoom})=>{const w=BrowserWindow.getAllWindows()[0];w.setSize(width,height);w.webContents.setZoomFactor(zoom);},{width,height,zoom});
    await open();const disclosure=page.locator('.workflow-process');if(await disclosure.getAttribute('open')!==null)await disclosure.locator(':scope>summary').click();assert.match(await page.locator('.workflow-answer').innerText(),/검사 결과를 정리했어요./);await check('conversation',language,theme,width,height,zoom);
    await disclosure.locator(':scope>summary').press('Enter');assert.ok(await disclosure.locator('.team-avatar').count());await check('process',language,theme,width,height,zoom);
    await page.locator('[data-action=navigate][data-value=knowledge]').last().click();await page.getByTestId('wiki-page').waitFor();await page.locator('[data-action=wiki-node-open]').first().waitFor({state:'attached'});const selected=page.locator('[data-testid=wiki-detail] [data-action=wiki-close]');if(await selected.count())await selected.click();await check('knowledge',language,theme,width,height,zoom);
    const note=page.locator('[data-action=wiki-node-open]').filter({hasText:originalTitle});if(!await note.isVisible())await page.locator('.wiki-catalog > summary').click();await note.click();await page.getByTestId('wiki-detail').filter({hasText:originalContent}).waitFor();assert.equal(await page.locator('.wiki-page-content').innerText(),originalContent);assert.equal(await page.locator('.wiki-original').getAttribute('open'),null);await check('knowledge-detail',language,theme,width,height,zoom);
    await settings();assert.equal(await page.getByTestId('interface-language').inputValue(),language);await check('settings',language,theme,width,height,zoom);
   }
  }
  await settings();for(const id of ['general','connections','data','advanced']){await page.locator(`[data-action=settings-section][data-value=${id}]`).press('Enter');assert.equal(await page.evaluate(()=>document.activeElement.id),'preferences-'+id);assert.ok(await page.evaluate(id=>document.querySelector('#preferences-heading-'+id).getBoundingClientRect().top>=document.querySelector('.workspace-settings-nav').getBoundingClientRect().bottom+8,id));uxChecks.push({language,section:id,keyboard:true,headingVisible:true});await app.evaluate(async({BrowserWindow},file)=>{const image=await BrowserWindow.getAllWindows()[0].webContents.capturePage();process.getBuiltinModule('fs').writeFileSync(file,image.toPNG());},path.join(output,`${language}-settings-${id}.png`));}
  await page.locator('[data-action=settings-section][data-value=general]').press('Enter');
  await page.locator('[data-action=navigate][data-value=knowledge]').last().click();await page.locator('[data-action=wiki-node-open]').filter({hasText:originalTitle}).waitFor({state:'attached'});const note=page.locator('[data-action=wiki-node-open]').filter({hasText:originalTitle});if(!await note.isVisible())await page.locator('.wiki-catalog > summary').click();await note.click();await page.locator('.wiki-page-content').filter({hasText:originalContent}).waitFor();const original=page.locator('.wiki-original');await original.locator(':scope>summary').press('Enter');assert.match(await original.innerText(),/^.*\nid: user-context-/s);assert.match(await original.innerText(),/Original knowledge content. 한국어 원문 유지./);await original.locator(':scope>summary').press('Enter');uxChecks.push({language,originalAccessible:true});
  const experience=knowledge.items.find(n=>n.knowledgeStatus==='VERIFIED_CHECKS'&&n.provenanceValid&&n.lesson);assert.ok(experience,'Real deterministic checks must have produced a recorded experience');await page.locator('[data-testid=wiki-detail] [data-action=wiki-close]').click();await page.locator(`[data-action=wiki-node-open][data-value=${JSON.stringify('knowledge:'+experience.candidateId)}]`).click();await page.locator('.wiki-page-content').filter({hasText:experience.lesson}).waitFor();assert.equal(await page.locator('.wiki-page-content').innerText(),experience.lesson);assert.equal(await page.locator('.wiki-applicability').getAttribute('open'),null);assert.equal(await page.locator('.wiki-original').getAttribute('open'),null);uxChecks.push({language,verifiedExperienceBodyFirst:true});await app.evaluate(async({BrowserWindow},file)=>{const image=await BrowserWindow.getAllWindows()[0].webContents.capturePage();process.getBuiltinModule('fs').writeFileSync(file,image.toPNG());},path.join(output,`${language}-verified-experience.png`));
 }
 assert.equal(await app.evaluate(()=>JSON.stringify({projects:__brainRuntime.data.projects,sessions:__brainRuntime.data.sessions,plans:__brainRuntime.data.plans})),before);
 assert.deepEqual(await invoke('app.preferences'),preferences);assert.deepEqual(await invoke('local.brain.list',{projectId,query:''}),knowledge);assert.equal(await app.evaluate(()=>__brainTest.starts.length),calls);assert.equal(calls,4);
 await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.setSize(1280,800);w.webContents.setZoomFactor(1);});await page.emulateMedia({colorScheme:'light'});
 await fs.writeFile(path.join(output,'native-language-journey.json'),JSON.stringify({status:'PASS',matrix,screenshots,uxChecks,knowledgeBodyFirst:true,originalFolded:true,minimumConversationReadingHeight:120,realProviderCalls:0,syntheticWorkerRuns:calls,extraWorkerRunsDuringLocaleChecks:0,unchangedData:true,unchangedPreferences:true,unchangedPermissions:true,unsentDraftPreserved:true,build:'NOT_RUN',installation:'NOT_RUN'},null,2));
 return {language:'ko',originalTitle,originalContent,knowledge};
}
module.exports={verifyLanguageJourney};
