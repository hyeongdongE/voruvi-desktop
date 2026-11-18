const test=require('node:test'),assert=require('node:assert/strict');
const {BackgroundWindow}=require('../background-window.cjs');
function fixture(){const calls=[];let quitting=false,failTray=false;const window={hide:()=>calls.push('hide'),show:()=>calls.push('show'),focus:()=>calls.push('focus'),isMinimized:()=>true,restore:()=>calls.push('restore'),isDestroyed:()=>false};
 const controller=new BackgroundWindow({window,isQuitting:()=>quitting,quit:()=>calls.push('quit'),createTray:actions=>{if(failTray)throw Error('Tray unavailable');calls.push('tray');return {actions,destroy:()=>calls.push('destroy')};}});
 return {controller,calls,setQuitting:v=>quitting=v,failTray:()=>failTray=true,event:()=>({preventDefault(){calls.push('prevent');}})};
}
test('closing defaults to existing quit; explicit opt-in hides without stopping execution and tray reopens',async()=>{
 const f=fixture();f.controller.restore({background_on_close:false});f.controller.close(f.event());assert.deepEqual(f.calls,['prevent','quit']);f.calls.length=0;
 await f.controller.save({background_on_close:true},async p=>p);f.controller.close(f.event());assert.deepEqual(f.calls,['tray','prevent','hide']);f.controller.tray.actions.show();assert.deepEqual(f.calls.slice(-3),['restore','show','focus']);
 f.controller.tray.actions.quit();assert.equal(f.calls.at(-1),'quit');f.controller.dispose();
});
test('failed preference persistence or unavailable tray cannot strand a hidden window or enable background mode',async()=>{
 const f=fixture();f.controller.restore({background_on_close:false});await assert.rejects(()=>f.controller.save({background_on_close:true},async()=>{throw Error('disk');}),/disk/);assert.equal(f.controller.enabled,false);assert.deepEqual(f.calls,['tray','destroy']);f.calls.length=0;
 f.failTray();let saved=false;await assert.rejects(()=>f.controller.save({background_on_close:true},async()=>{saved=true;}),/Tray/);assert.equal(saved,false);assert.equal(f.controller.enabled,false);f.controller.close(f.event());assert.deepEqual(f.calls,['prevent','quit']);
});
test('disabling background shows the window and preserves the prior mode when save fails',async()=>{
 const f=fixture();await f.controller.save({background_on_close:true},async p=>p);f.calls.length=0;
 await assert.rejects(()=>f.controller.save({background_on_close:false},async()=>{throw Error('disk');}));assert.equal(f.controller.enabled,true);assert.deepEqual(f.calls,[]);
 await f.controller.save({background_on_close:false},async p=>p);assert.equal(f.controller.enabled,false);assert.deepEqual(f.calls,['restore','show','focus','destroy']);
});
test('preference writes are serialized and unrelated preferences do not change current mode',async()=>{
 const f=fixture();let release;const first=f.controller.save({background_on_close:true},async p=>{await new Promise(r=>release=r);return p;});
 await new Promise(setImmediate);let secondStarted=false;const second=f.controller.save({background_on_close:false},async p=>{secondStarted=true;return p;});await new Promise(setImmediate);assert.equal(secondStarted,false);release();await Promise.all([first,second]);assert.equal(f.controller.enabled,false);
 await f.controller.save({notifications:true},async()=>({notifications:true,background_on_close:false}));assert.equal(f.controller.enabled,false);
});
test('saved opt-in is restored without dispatch and explicit shutdown is never intercepted',()=>{
 const f=fixture();f.controller.restore({background_on_close:true});assert.equal(f.controller.enabled,true);f.calls.length=0;f.setQuitting(true);f.controller.close(f.event());assert.deepEqual(f.calls,['prevent']);f.controller.dispose();assert.equal(f.controller.tray,null);
});

test('a close during startup waits for stored opt-in before deciding to hide or quit',()=>{
 const f=fixture();f.controller.close(f.event());assert.deepEqual(f.calls,['prevent']);f.controller.restore({background_on_close:true});assert.deepEqual(f.calls,['prevent','tray','hide']);
 const g=fixture();g.controller.close(g.event());g.controller.restore({background_on_close:false});assert.deepEqual(g.calls,['prevent','quit']);
});
test('failed tray restore stays retryable and unrelated writes cannot claim background is enabled',async()=>{
 const f=fixture();f.failTray();assert.throws(()=>f.controller.restore({background_on_close:true}),/Tray/);assert.equal(f.controller.loaded,false);
 await assert.rejects(()=>f.controller.save({notifications:true},async()=>({notifications:true,background_on_close:true})),/Tray/);assert.equal(f.controller.enabled,false);assert.equal(f.controller.loaded,false);
});
test('initialization failure keeps recovery visible and a later successful restore can still apply the saved policy',()=>{
 const f=fixture();f.controller.close(f.event());f.controller.failInitialization();assert.ok(f.calls.includes('show'));assert.equal(f.calls.includes('quit'),false);f.calls.length=0;f.controller.restore({background_on_close:true});assert.equal(f.controller.enabled,true);
});
test('an explicit reopen cancels the queued startup close under either stored policy',()=>{
 for(const enabled of [false,true]){const f=fixture();f.controller.close(f.event());f.controller.show();f.calls.length=0;f.controller.restore({background_on_close:enabled});assert.equal(f.calls.includes('hide'),false);assert.equal(f.calls.includes('quit'),false);}
});
