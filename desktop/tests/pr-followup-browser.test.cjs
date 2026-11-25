const test=require('node:test'),assert=require('node:assert/strict');
const {setup}=require('./helpers/workspace-fixture.cjs');

test('the app hides retired CSV and PR controls in both languages with saved records present',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{
   __local.reusableRequests=[{id:'saved',projectId:'p',name:'Saved verified request',text:'Check API',executionMode:'AUTO',memoryReference:{commands:[['node','--test']]}}];
   __local.followups=[{id:'previous-pr',projectId:'p',state:'PAUSED',url:'https://github.com/owner/repo/pull/1',events:[]}];
   __emit();
  });
  await page.getByTestId('local-message').fill('CSV 파일을 합쳐 주세요.');
  assert.equal(await page.getByTestId('factory-from-chat').count(),0);
  for(const language of ['en','ko']){
   await page.locator('[data-action=navigate][data-value=settings]').last().click();
   await page.getByTestId('interface-language').selectOption(language);
   await page.waitForFunction(lang=>document.documentElement.lang===lang&&!document.querySelector('#interface-language').disabled,language);
   await page.locator('[data-action=local-return-to-work]').click();
   await page.getByTestId('local-new').click();
   await page.getByTestId('workflow-message').waitFor();
   assert.equal(await page.getByTestId('factory-open').count(),0);
   assert.equal(await page.locator('.pr-followup-panel,[data-action^=followup-]').count(),0);
   assert.equal(await page.locator('.reusable-requests').count(),1);
   assert.equal(await page.locator('.batch-panel').count(),1);
   assert.equal(await page.locator('script[src*="local-pr-followups"],script[src*="local-tool-factory"]').count(),0);
  }
  assert.equal(await page.evaluate(()=>__calls.some(c=>/^(factory\.|local\.followup\.)/.test(c.action))),false);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
