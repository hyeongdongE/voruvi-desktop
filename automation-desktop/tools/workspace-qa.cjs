'use strict';
// End-to-end test of the unpacked build, not a development URL.
const {_electron}=require('playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const crypto=require('node:crypto');
const path=require('node:path');
const manifest=require('../package.json');
const build=path.resolve(__dirname,'../../build');
const folder=fs.mkdtempSync(path.join(build,'accept-'));
const exe=path.join(build,'Voruvi-Local-'+manifest.version,'Voruvi Local.exe');
const id=crypto.randomUUID().replaceAll('-','');
const previous=path.join(folder,'previous.json');
const sales=path.join(folder,'거래처.csv');
fs.writeFileSync(previous,JSON.stringify({schema:'voruvi-personal-work-v1',
  work:{title:'이전 매출 확인',goal:'거래처 취합',id,grants:['NEVER_COPY'],reviews:['NEVER_COPY'],artifacts:['NEVER_COPY']}}));
fs.writeFileSync(sales,'거래처,주문번호,주문행,금액\n비공개,001,1,9000\n비공개,002,1,3000\n비공개,002,1,3000\n');
const hash=file=>crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const originals=[previous,sales].map(hash);
const env={PATH:path.join(process.env.SystemRoot,'System32'),HOME:folder};
for(const key of ['SystemRoot','WINDIR','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE','ComSpec','ProgramFiles'])env[key]=process.env[key];
const launch=()=>_electron.launch({executablePath:exe,args:['--automation-qa','--qa-id='+id],env,timeout:15000});
const taskName='금요일 매출 대조';
async function choose(client,filename){
  await client.evaluate(({dialog},file)=>{
    dialog.showOpenDialog=async()=>({canceled:false,filePaths:[file]});
  },filename);
}
async function click(page,label){
  await page.getByRole('button',{name:label,exact:true}).click();
}
async function setup(){
  const app=await launch();
  try{
    const page=await app.firstWindow();
    page.setDefaultTimeout(8000);
    await page.waitForSelector('#pick:enabled');
    assert.equal(await page.evaluate(()=>typeof window.require),'undefined');
    assert.equal(await page.evaluate(()=>typeof window.aiSupervisor),'undefined');
    await page.screenshot({path:path.join(folder,'start.png')});
    await page.fill('#name',taskName);
    await page.fill('#goal','거래처별로 중복 주문을 찾아 정산 전에 확인합니다.');
    await page.click('#save');
    await page.getByText('업무를 이 PC에 저장했습니다.').waitFor();
    await page.click('#example');
    await page.waitForSelector('body[data-state="REVIEW"] #example:enabled');
    assert.equal(await page.textContent('#historyCount'),'');
    await choose(app,sales);
    await page.click('#pick');
    await page.waitForFunction(()=>document.getElementById('inboxCount').textContent==='1');
    await page.waitForSelector('#pick:enabled');
    assert.deepEqual(await page.locator('.metric strong').allTextContents(),['15,000.00','9,000.00','6,000.00']);
    await page.screenshot({path:path.join(folder,'checked.png'),fullPage:true});
    await page.click('[data-view=tasks]');
    await page.getByRole('heading',{name:taskName}).waitFor();
  } finally{await app.close();}
}
async function restart(){
  const app=await launch();
  try{
    const page=await app.firstWindow();
    page.setDefaultTimeout(8000);
    await page.getByRole('heading',{name:taskName}).waitFor();
    await page.click('[data-view=inbox]');
    await click(page,'결과 보기');
    await page.screenshot({path:path.join(folder,'inbox.png')});
    assert.equal(await page.locator('.metric strong').last().textContent(),'6,000.00');
    await click(page,'검토 확인');
    await page.click('#confirmYes');
    await page.getByText('확인할 항목이 없습니다').waitFor();
    await page.click('[data-view=history]');
    await page.getByText(/검토 확인됨/).waitFor();
    await click(page,'업무 열기');
    await click(page,'수정');
    await page.fill('#name','업무 이름 수정');
    await page.click('#save');
    await page.getByRole('heading',{name:'업무 이름 수정'}).waitFor();
    await click(page,'보관함으로 이동');
    await page.getByText('저장한 업무가 없습니다').waitFor();
    await page.click('[data-view=archive]');
    await click(page,'상세 보기');
    await click(page,'업무 복원');
    await page.getByText('복원했습니다.').waitFor();
    await choose(app,previous);
    await page.click('#import');
    await page.click('#confirmYes');
    await page.getByRole('heading',{name:'이전 매출 확인'}).waitFor();
    await click(page,'가져오기 취소');
    await page.click('#confirmYes');
    await page.getByText('가져오기를 취소했습니다.').waitFor();
    assert.equal(await page.textContent('#tasksCount'),'1');
    const db=await app.evaluate(({app},id)=>app.getPath('userData')+'/qa-'+id+'.sqlite3',id);
    const bytes=fs.readFileSync(db);
    for(const s of ['NEVER_COPY','거래처.csv','비공개',folder])assert.equal(bytes.includes(Buffer.from(s)),false);
    await page.click('[data-view=history]');
    await page.getByRole('heading',{name:taskName,exact:true}).waitFor();
    assert.deepEqual([previous,sales].map(hash),originals);
    console.log(JSON.stringify({folder:path.basename(folder),version:manifest.version,
      saved:true,repeat:true,inbox:true,archive:true,importUndo:true,unchanged:true}));
  } finally{await app.close();}
}
setup().then(restart).catch(e=>{console.error(e);process.exitCode=1;});
