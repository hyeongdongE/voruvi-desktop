const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
for(const followup of [false,true])test(`Korean IME keeps the ${followup?'follow-up':'new request'} composer connected across composition and background updates`,async()=>{
 const {browser,page,errors}=await setup();try{
  if(followup)await seedWorkflow(page);else await page.locator('[data-action=local-new]').first().click();
  const input=page.getByTestId('workflow-message');await input.fill('');await input.focus();
  const client=await page.context().newCDPSession(page);
  await page.evaluate(()=>{window.__imeInput=document.getElementById('workflow-message');});
  for(const syllable of [['ㅎ','하','한'],['ㄱ','그','글']]){
   for(const text of syllable){await client.send('Input.imeSetComposition',{text,selectionStart:text.length,selectionEnd:text.length});assert.equal(await page.evaluate(()=>__imeInput.isConnected),true,'Composing must not replace the native editing node');await page.evaluate(()=>__emit());assert.equal(await page.evaluate(()=>__imeInput.isConnected),true,'Background updates must not interrupt composition');}
   await input.dispatchEvent('keydown',{key:'Enter',code:'Enter',ctrlKey:true,isComposing:true,keyCode:229});
   await client.send('Input.insertText',{text:syllable.at(-1)});
   await page.evaluate(()=>{window.__imeInput=document.getElementById('workflow-message');});
  }
  assert.equal(await input.inputValue(),'한글');
  await client.send('Input.imeSetComposition',{text:'ㄴ',selectionStart:1,selectionEnd:1});await client.send('Input.imeSetComposition',{text:'',selectionStart:0,selectionEnd:0});assert.equal(await input.inputValue(),'한글','Cancelling composition must retain the committed draft');
  await input.press('End');await input.press('!');assert.equal(await input.inputValue(),'한글!');
  await page.evaluate(()=>__emit());assert.equal(await input.inputValue(),'한글!');
  assert.equal(await page.evaluate(()=>__calls.some(c=>['local.workflow.start','local.session.send','plan.preview'].includes(c.action))),false);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
