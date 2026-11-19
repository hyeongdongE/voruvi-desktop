const test=require('node:test'),assert=require('node:assert/strict'),{setup}=require('./helpers/workspace-fixture.cjs');
test('file review selects one file, restores all changes, and never submits an AI request',async()=>{
 const {browser,page,errors}=await setup();try{
  await page.evaluate(()=>{const old=aiSupervisor.invoke;aiSupervisor.invoke=async(action,p={})=>{if(action!=='local.git')return old(action,p);__calls.push({action,payload:p});return {ok:true,data:{git:true,branch:'test',files:[{status:' M',path:'한글 파일.txt'},{status:'??',path:'new.txt'}],diff:p.file==='한글 파일.txt'?'+<script>malicious()</script>':p.file==='new.txt'?'':'ALL_CHANGES',selectedFile:p.file||null,diffKind:p.file==='new.txt'?'UNTRACKED':'TRACKED',diffTruncated:false,worktrees:[]}};};});
  await page.getByTestId('local-detail-toggle').click();await page.locator('.local-technical > summary').click();await page.locator('[data-action=local-git-refresh]').click();
  await page.locator('[data-action=local-file-select][data-value="한글 파일.txt"]').click();assert.equal(await page.locator('.local-diff').innerText(),'+<script>malicious()</script>');assert.equal(await page.getByTestId('task-overview').count(),0);assert.equal(await page.locator('.local-diff script').count(),0);assert.equal(await page.locator('[data-action=local-file-select][data-value="한글 파일.txt"]').getAttribute('aria-pressed'),'true');
  await page.locator('[data-action=local-file-select][data-value="new.txt"]').click();assert.match(await page.getByTestId('local-details').innerText(),/새 파일.*이전 버전/);assert.equal(await page.locator('.local-diff').count(),0);
  await page.locator('[data-action=local-files-all]').click();assert.equal(await page.locator('.local-diff').innerText(),'ALL_CHANGES');assert.equal((await page.evaluate(()=>__calls.filter(c=>['local.workflow.start','local.session.send'].includes(c.action)))).length,0);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});
