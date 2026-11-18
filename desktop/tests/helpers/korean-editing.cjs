// Shared browser/Electron editor exercise. Only synthetic text; never clicks Send.
const assert=require('node:assert/strict');
async function exercise(page,{refresh=async()=>{}}={}){
 const input=page.getByTestId('workflow-message'),client=await page.context().newCDPSession(page),checkpoints=[];
 await input.fill('');await input.focus();
 await page.evaluate(()=>{if(!window.__editingProbeInstalled){window.__editingProbeInstalled=true;document.addEventListener('compositionstart',e=>{if(e.target.id==='workflow-message')window.__editingNode=e.target;},true);}});
 const select=async(start,end=start)=>page.evaluate(p=>{const n=document.getElementById('workflow-message');n.focus();n.setSelectionRange(p.start,p.end);},{start,end});
 const check=async(name,value,caret)=>{
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  assert.equal(await input.inputValue(),value,name);
  const pos=await page.evaluate(()=>{const n=document.getElementById('workflow-message');return {start:n.selectionStart,end:n.selectionEnd,focused:document.activeElement===n};});
  assert.equal(pos.focused,true,name+' focus');if(caret!==undefined)assert.deepEqual([pos.start,pos.end],[caret,caret],name+' caret');checkpoints.push(name);
 };
 const compose=async text=>{for(const ch of text){if(/\s/.test(ch)){await client.send('Input.insertText',{text:ch});continue;}await client.send('Input.imeSetComposition',{text:ch,selectionStart:ch.length,selectionEnd:ch.length});await refresh();assert.equal(await page.evaluate(()=>__editingNode.isConnected),true,'Composing editor identity');await client.send('Input.insertText',{text:ch});}};
 let text='프로젝트를 빠르게 입력합니다';await compose(text);await check('rapid continuous Korean',text,text.length);
 for(let i=0;i<20;i++){await compose('한');await page.keyboard.press('Backspace');}
 await check('20 rapid compose/delete cycles',text,text.length);
 for(let i=0;i<5;i++)await page.keyboard.down('Backspace');await page.keyboard.up('Backspace');text=text.slice(0,-5);await check('held Backspace repeat',text,text.length);
 let at=text.indexOf('를');await select(at);await compose(' 상세');text=text.slice(0,at)+' 상세'+text.slice(at);await check('insert Korean in the middle',text,at+3);
 at=text.indexOf('빠르게');await select(at,at+3);await compose('정확하게');text=text.replace('빠르게','정확하게');await check('replace a selected Korean phrase',text,at+4);
 at=text.indexOf('상세');await select(at);await page.keyboard.press('Delete');text=text.slice(0,at)+text.slice(at+1);await check('forward Delete in the middle',text,at);
 await select(at,at+1);await page.keyboard.press('Backspace');text=text.slice(0,at)+text.slice(at+1);await check('Backspace deletes only the selection',text,at);
 await client.send('Input.imeSetComposition',{text:'프',selectionStart:1,selectionEnd:1});await refresh();await client.send('Input.imeSetComposition',{text:'ㅍ',selectionStart:1,selectionEnd:1});await refresh();await client.send('Input.imeSetComposition',{text:'',selectionStart:0,selectionEnd:0});await check('erase and cancel an unfinished syllable',text,at);
 await select(text.length);await page.keyboard.press('Shift+Enter');await page.keyboard.type('Voruvi 2.0 ');await compose('다시 확인');text+='\nVoruvi 2.0 다시 확인';await check('mixed English/numbers/Korean and a newline',text,text.length);
 await page.keyboard.press('ArrowLeft');await page.keyboard.press('ArrowLeft');const caret=text.length-2;await refresh();await check('background refresh preserves the middle caret',text,caret);
 await compose('꼼꼼히 ');text=text.slice(0,caret)+'꼼꼼히 '+text.slice(caret);await check('resume Korean at the restored caret',text,caret+4);
 await select(0,text.length);await page.keyboard.press('Backspace');await check('erase the whole draft','',0);
 await compose('프로젝트');await check('start Korean again after erasing','프로젝트',4);
 return {checkpoints,finalText:'프로젝트'};
}
module.exports={exercise};
