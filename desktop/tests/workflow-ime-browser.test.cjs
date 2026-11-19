const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
const {exercise}=require('./helpers/korean-editing.cjs');
for(const followup of [false,true])test(`rapid Korean editing, deletion and middle replacements in ${followup?'follow-up':'new conversation'} preserve draft and history`,async()=>{
 const {browser,page,errors}=await setup();try{
  if(followup)await seedWorkflow(page);else await page.locator('[data-action=local-new]').first().click();
  const before=await page.evaluate(()=>JSON.stringify({plans:__local.plans,sessions:__local.sessions,projects:__local.projects}));
  const result=await exercise(page,{refresh:()=>page.evaluate(()=>__emit())});assert.equal(result.checkpoints.length,13);
  assert.equal(await page.evaluate(()=>JSON.stringify({plans:__local.plans,sessions:__local.sessions,projects:__local.projects})),before);
  assert.equal(await page.evaluate(()=>__calls.some(c=>['local.workflow.start','local.session.send','local.workflow.configure','plan.preview'].includes(c.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
test('continuous Korean syllable commits keep the same editor through end/start and the final input event',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.locator('[data-action=local-new]').first().click();
  const result=await page.evaluate(()=>{
   const n=document.getElementById('workflow-message');n.focus();const connected=[];
   for(const value of ['프','프로','프로젝','프로젝트']){
    n.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));n.value=value;
    n.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true,inputType:'insertCompositionText',data:value.at(-1)}));
    n.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:value.at(-1)}));connected.push(n.isConnected);
    // Windows can deliver the final native input before the next composition begins.
    n.dispatchEvent(new InputEvent('input',{bubbles:true,inputType:'insertText',data:value.at(-1)}));
   }
   return {connected,value:document.getElementById('workflow-message').value};
  });
  assert.deepEqual(result.connected,[true,true,true,true],'compositionend must not synchronously replace the native editor');
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  assert.equal(await page.getByTestId('workflow-message').inputValue(),'프로젝트');await page.evaluate(()=>__emit());assert.equal(await page.getByTestId('workflow-message').inputValue(),'프로젝트');assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
for(const followup of [false,true])test(`Korean IME keeps the ${followup?'follow-up':'new request'} composer connected across composition and background updates`,async()=>{
 const {browser,page,errors}=await setup();try{
  if(followup)await seedWorkflow(page);else await page.locator('[data-action=local-new]').first().click();
  const input=page.getByTestId('workflow-message');await input.fill('');await input.focus();
  const client=await page.context().newCDPSession(page);
  // Capture the node at actual composition start; an idle snapshot may redraw before the first key.
  await page.evaluate(()=>{document.addEventListener('compositionstart',event=>{if(event.target.id==='workflow-message')window.__imeInput=event.target;},true);});
  for(const syllable of [['ㅎ','하','한'],['ㄱ','그','글']]){
   for(const text of syllable){await client.send('Input.imeSetComposition',{text,selectionStart:text.length,selectionEnd:text.length});assert.equal(await page.evaluate(()=>__imeInput.isConnected),true,'Composing must not replace the native editing node');await page.evaluate(()=>__emit());assert.equal(await page.evaluate(()=>__imeInput.isConnected),true,'Background updates must not interrupt composition');}
   await input.dispatchEvent('keydown',{key:'Enter',code:'Enter',ctrlKey:true,isComposing:true,keyCode:229});
   await client.send('Input.insertText',{text:syllable.at(-1)});

  }
  assert.equal(await input.inputValue(),'한글');
  await client.send('Input.imeSetComposition',{text:'ㄴ',selectionStart:1,selectionEnd:1});await client.send('Input.imeSetComposition',{text:'',selectionStart:0,selectionEnd:0});assert.equal(await input.inputValue(),'한글','Cancelling composition must retain the committed draft');
  await input.press('End');await input.press('!');assert.equal(await input.inputValue(),'한글!');
  await page.evaluate(()=>__emit());assert.equal(await input.inputValue(),'한글!');
  assert.equal(await page.evaluate(()=>__calls.some(c=>['local.workflow.start','local.session.send','plan.preview'].includes(c.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
