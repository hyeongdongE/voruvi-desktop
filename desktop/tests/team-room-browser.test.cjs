const test=require('node:test'),assert=require('node:assert/strict');
const {setup}=require('./helpers/workspace-fixture.cjs');
const {TeamRoom}=require('../team-room.cjs');
const {validateAction}=require('../security.cjs');
const fs=require('node:fs/promises'),{git}=require('../team-git.cjs');
const os=require('node:os'),path=require('node:path');
test('team room browser connects a direct session, checks a real commit, practises privately and flags an outdated link',async t=>{
const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-ui-')),cwd=path.join(dir,'repo');
t.after(()=>fs.rm(dir,{force:true,recursive:true,maxRetries:3}));
await fs.mkdir(cwd);
await git(cwd,['init']);await fs.mkdir(cwd+'/src');await fs.writeFile(cwd+'/src/status.ts','measuredAt');await git(cwd,['add','src/status.ts']);await git(cwd,['commit','-m','test']);
const room=new TeamRoom(dir);
const {page,browser,errors}=await setup();
try{
const state=await page.evaluate(()=>__local);
const host={project:id=>({path:cwd}),view:()=>state};
await page.exposeFunction('sendRoom',async p=>{validateAction('local.room',p);return room.action(host,p);});
await page.evaluate(()=>{const old=aiSupervisor.invoke;aiSupervisor.invoke=async(a,p)=>a==='local.room'?{ok:true,data:await sendRoom(p)}:old(a,p)});
const click=async(op,key='')=>{await page.locator('[data-do="'+op+'"]'+(key?'[data-key="'+key+'"]':'')).first().click();await page.waitForFunction(()=>!document.querySelector('.vr-room section')?.inert)};
await page.getByTestId('local-room-open').click();
await page.fill('[name=lead]','팀장');await click('workspace');
await click('tab','edit');await click('sample');
await click('addSpec','requirements');await page.locator('[name=description]').last().fill('두 번째 기능');await page.locator('[name=acceptance]').last().fill('인수 조건');
await click('addSpec','apis');await page.locator('[name=path]').last().fill('/v2');await page.locator('[name=request]').last().fill('id');await page.locator('[name=response]').last().fill('200');
await page.locator('select[name=api]').first().selectOption('API-2');
await click('save');await click('confirm');
await page.getByText('팀 동기화').waitFor();
await click('link','API');await click('bind');await click('tab','check');await click('inspect');await click('study','API');
for(const name of ['role','decision','alternative','proof'])await page.fill('[name="'+name+'"]','Test personal record');
await click('learn');for(let i=0;i<4;i++){await page.fill('[name=answer]','<img src=x onerror=alert(1)>');await click('answer');}
await page.getByText('재답변 완료').waitFor();await click('tab','edit');await page.fill('[name=why]','New rationale');await click('save');await click('confirm');await click('tab','link');
await page.getByText('기준 변경 · 재연결 필요').waitFor();await page.setViewportSize({width:650,height:730});assert.equal(await page.locator('.vr-room section').evaluate(n=>n.scrollWidth<=n.clientWidth+2),true);
await click('close');assert.deepEqual(errors,[]);
}finally{await browser.close();}
});
test('two Korean workspace views invite, join, share provider labels and keep credentials private',async t=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'voruvi-roster-')),remote=path.join(dir,'test.git');
 t.after(()=>fs.rm(dir,{force:true,recursive:true,maxRetries:3}));
 await git(dir,['init','--bare',remote]);
 async function actor(id){
  const cwd=path.join(dir,id);await fs.mkdir(cwd);await git(cwd,['init']);await git(cwd,['remote','add','origin',remote]);
  const room=new TeamRoom(path.join(dir,id+'-profile'));
  const {page,browser,errors}=await setup();t.after(()=>browser.close());
  const state=await page.evaluate(()=>__local);
  const host={project:()=>({path:cwd}),view:()=>state};
  await page.exposeFunction('sendRoom',p=>{validateAction('local.room',p);return room.action(host,p);});
  await page.evaluate(()=>{const old=aiSupervisor.invoke;aiSupervisor.invoke=async(a,p)=>a==='local.room'?{ok:true,data:await sendRoom(p)}:old(a,p);});
  const click=async(op,key='')=>{
   await page.locator('[data-do="'+op+'"]'+(key?'[data-key="'+key+'"]':'')).first().click();
   await page.waitForFunction(()=>!document.querySelector('.vr-room section')?.inert);
   assert.deepEqual(errors,[]);
  };
  await page.getByTestId('local-room-open').click();
  return {page,click};
 }
 const a=await actor('a'),b=await actor('b');
 await a.page.fill('[name=lead]','팀장');await a.click('workspace');await a.click('publish');await a.click('confirm');
 await a.page.fill('[name=names]','개발자');await a.click('invite');await a.click('confirm');await a.click('copy');
 const code=await a.page.evaluate(()=>__clipboard);assert.match(code,/^VOR1-/);
 await b.page.fill('[name=code]',code);await b.click('preview');await b.click('confirm');await b.click('confirm');
 await b.page.locator('.vr-member').filter({hasText:'개발자'}).getByText('나',{exact:true}).waitFor();
 await a.click('refresh');await a.click('tab','edit');await a.click('sample');await a.click('save');await a.click('confirm');
 await b.click('refresh');await b.click('tab','link');
 await b.page.locator('[name=target]').selectOption('a');await b.click('bind');
 await a.click('refresh');await a.click('tab','people');
 await a.page.locator('.vr-member').filter({hasText:'개발자'}).getByText('WEB · Claude Code').waitFor();
 assert.equal(await a.page.locator('.vr-room').innerText().then(text=>text.includes(code)),false);
});
