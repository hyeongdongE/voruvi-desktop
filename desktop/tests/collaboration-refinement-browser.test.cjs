const test=require('node:test'),assert=require('node:assert/strict');
const {setup,seedWorkflow}=require('./helpers/workspace-fixture.cjs');
const noExecution=page=>page.evaluate(()=>__calls.filter(c=>/local\.(session\.(send|approve)|workflow\.start|plan\.(approve|retry))/.test(c.action)));

test('attention expands across projects explicitly and opens the exact failed session without executing',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{__local.sessions.find(v=>v.id==='q').state='FAILED';__emit();});
  assert.equal(await page.locator('.local-attention-row[data-value=q]').count(),0);
  await page.locator('[data-action=local-attention-scope]').click();
  const row=page.locator('.local-attention-row[data-value=q]');await row.waitFor();assert.match(await row.innerText(),/TEST other/);
  await row.click();assert.equal(await page.getByTestId('local-project').inputValue(),'q');assert.equal(await page.getByTestId('local-details').count(),1);
  assert.deepEqual(await noExecution(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

async function diff(page){
  await page.evaluate(()=>{window.__diffFreshnessNode=null;const invoke=aiSupervisor.invoke;aiSupervisor.invoke=async(a,p)=>{if(a==='local.git'){__calls.push({action:a,payload:p});return {ok:true,data:{git:true,baseCommit:window.__diffBase||'a'.repeat(40),diffLimit:window.__diffLimit||null,diffFingerprint:window.__diffLimit?null:'c'.repeat(64),selectedFile:p.file||null,files:[{path:'src/login.js',status:' M'}],diff:window.__diff||'--- a/src/login.js\n+++ b/src/login.js\n@@ -1 +1 @@\n-before\n+after',worktrees:[]}};}const result=await invoke(a,p);if(a==='local.snapshot'&&p?.freshnessOnly)window.__diffFreshnessNode=document.querySelector('.local-diff');return result;};});
 await page.locator('#local-detail-open').click();await page.locator('.local-technical>summary').click();await page.locator('.local-diff').waitFor();
  // Opening details schedules a freshness read and a later render. Select only
  // after that response has actually replaced the old DOM, rather than sleeping.
  await page.waitForFunction(()=>window.__diffFreshnessNode&&!window.__diffFreshnessNode.isConnected);
}
async function selectDiff(page){await page.locator('.local-diff').evaluate(n=>{const range=document.createRange();range.selectNodeContents(n);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);});}

test('selected diff prepares a follow-up draft without replacing text, transmitting or granting',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.getByTestId('local-message').fill('Keep my original draft.');await diff(page);await selectDiff(page);
  await page.locator('[data-action=product-diff-feedback]').click();
  await page.getByTestId('local-details').waitFor({state:'detached'});
  const text=await page.getByTestId('local-message').inputValue();assert.ok(text.startsWith('Keep my original draft.'));assert.match(text,/src\/login.js/);assert.match(text,/\+after/);assert.match(text,/a{40}/);assert.equal(await page.getByTestId('local-details').count(),0);
  assert.deepEqual(await noExecution(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('diff feedback refuses the same lines when the base commit has changed',async()=>{
 const {browser,page}=await setup();try{
  await page.getByTestId('local-message').fill('Original draft.');await diff(page);await selectDiff(page);
  await page.evaluate(()=>{window.__diffBase='b'.repeat(40);});
  await page.locator('[data-action=product-diff-feedback]').click();
  await page.locator('.local-session-error[role=alert]').filter({hasText:'파일 변경이 달라졌어요. 현재 내용을 다시 선택해 주세요.'}).waitFor({timeout:5000});
  assert.equal(await page.getByTestId('local-message').inputValue(),'Original draft.');assert.deepEqual(await noExecution(page),[]);
 }finally{await browser.close();}
});

test('diff feedback rejects a changed diff and keeps the existing draft intact',async()=>{
 const {browser,page}=await setup();try{
  await page.getByTestId('local-message').fill('Do not replace this.');await diff(page);await selectDiff(page);await page.evaluate(()=>window.__diff='DIFFERENT CURRENT DIFF');
  await page.locator('[data-action=product-diff-feedback]').click();await page.locator('.local-session-error[role=alert]').filter({hasText:'파일 변경이 달라졌어요. 현재 내용을 다시 선택해 주세요.'}).waitFor();assert.equal(await page.getByTestId('local-message').inputValue(),'Do not replace this.');assert.deepEqual(await noExecution(page),[]);
 }finally{await browser.close();}
});

test('comparison limits explain what happened and do not offer to add the excerpt to a draft',async()=>{
 const {browser,page,errors}=await setup();try{
  await diff(page);
  for(const [limit,message] of [['BINARY','텍스트로 비교할 수 없는 파일'],['INVALID_UTF8','UTF-8 텍스트로 읽을 수 없는'],['TOO_LARGE','변경 내용이 너무 커서']]){
   await page.evaluate(value=>window.__diffLimit=value,limit);await page.getByTestId('local-git-refresh').click();
   await page.getByTestId('local-details').getByRole('status').filter({hasText:message}).waitFor();
   assert.equal(await page.locator('.local-diff,[data-action=product-diff-feedback]').count(),0);
   assert.equal(await page.locator('[data-action=local-file-select]').count(),1);
  }
  assert.deepEqual(await noExecution(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});

test('conversation diff feedback stays in the same conversation and preserves its draft',async()=>{
 const {browser,page,errors}=await setup();try{
  await seedWorkflow(page);await page.getByTestId('workflow-message').fill('Existing follow-up.');await diff(page);await selectDiff(page);await page.locator('[data-action=product-diff-feedback]').click();
  const draft=await page.getByTestId('workflow-message').inputValue();assert.ok(draft.startsWith('Existing follow-up.'));assert.match(draft,/src\/login.js/);assert.deepEqual(await noExecution(page),[]);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
