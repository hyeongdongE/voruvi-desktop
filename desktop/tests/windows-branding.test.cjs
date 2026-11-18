const test=require('node:test'),assert=require('node:assert/strict');
test('taskbar uses stable application identity and explicit approved icon while preserving launch arguments',()=>{
 const {apply}=require('../windows-branding.cjs'),calls=[];
 apply({setAppDetails:d=>calls.push(d)},{platform:'win32',iconPath:'C:\\Program Files\\Voruvi\\icon.ico',argv:['C:\\Program Files\\Voruvi\\Voruvi.exe','--user-data-dir=C:\\평가 폴더\\browser','a"b','C:\\end\\']});
 assert.equal(calls.length,1);assert.equal(calls[0].appId,'local.ai-supervisor.desktop');assert.equal(calls[0].appIconPath,'C:\\Program Files\\Voruvi\\icon.ico');assert.equal(calls[0].relaunchDisplayName,'Voruvi');assert.equal(calls[0].appIconIndex,0);
 assert.equal(calls[0].relaunchCommand,'"C:\\Program Files\\Voruvi\\Voruvi.exe" "--user-data-dir=C:\\평가 폴더\\browser" "a\\"b" "C:\\end\\\\"');
 apply({setAppDetails:()=>assert.fail('Windows-only metadata')},{platform:'linux',iconPath:'x',argv:['app']});
});

test('packaged shell resource must be the real EXE, not an Electron-only ASAR path',()=>{const {apply}=require('../windows-branding.cjs');let detail;apply({setAppDetails:v=>detail=v},{platform:'win32',isPackaged:true,iconPath:'C:/Voruvi/resources/app.asar/renderer/icon.ico',argv:['C:/Voruvi/Voruvi.exe']});assert.equal(detail.appIconPath,'C:/Voruvi/Voruvi.exe');});
