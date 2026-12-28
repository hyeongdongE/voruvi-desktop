'use strict';
// Build a separate Windows folder, never install over the user's application.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname,'..');
const manifest = require('../package.json');
const dist = path.join(root,'node_modules','electron','dist');
if (process.platform!=='win32' || process.arch!=='x64' ||
    fs.readFileSync(path.join(dist,'version'),'utf8').trim()!==manifest.devDependencies.electron) {
  throw Error('Install the locked Windows x64 Electron runtime first');
}
const build = path.resolve(root,'..','build');
fs.mkdirSync(build,{recursive:true});
const target = path.join(build,'Voruvi-Local-'+manifest.version);
if(fs.existsSync(target)) throw Error('Use a fresh build directory or increment the development version.');
const temp = fs.mkdtempSync(path.join(build,'stage-'));
const runtime = path.join(temp,'resources','engine');
execFileSync(process.env.VORUVI_BUILD_PYTHON || 'python',
  ['-I','-B',path.join(__dirname,'stage.py'),runtime],{stdio:'inherit'});
for (const item of fs.readdirSync(dist)) {
  if(item==='resources') continue;
  fs.cpSync(path.join(dist,item),path.join(temp,item==='electron.exe'?'Voruvi Local.exe':item),{recursive:true});
}
const app = path.join(temp,'resources','app');
fs.mkdirSync(app);
for(const name of ['main.cjs','preload.cjs','bridge.cjs','profile.cjs','style.css','renderer.js','package.json']){
  fs.copyFileSync(path.join(root,name),path.join(app,name));
}
const base = require('../../desktop/package.json');
if (!/^\d+[.\dA-Za-z-]+$/.test(base.version)) throw Error('Invalid desktop version');
const html = fs.readFileSync(path.join(root,'index.html'),'utf8')
  .replace('{{version}}',manifest.version).replace('{{desktopVersion}}',base.version);
fs.writeFileSync(path.join(app,'index.html'),html);
fs.copyFileSync(path.resolve(root,'../desktop/renderer/assets/brand/app-icon.svg'),path.join(app,'icon.svg'));
fs.renameSync(temp,target);
console.log(target);
