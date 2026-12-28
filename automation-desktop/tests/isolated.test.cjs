'use strict';
const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {configure} = require('../profile.cjs');
const {readInputs} = require('../bridge.cjs');
const legacy = require('../../desktop/package.json');
const current = require('../package.json');

test('profile, browser, log and crash paths are separate from production and QA', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'voruvi-unit-'));
  t.after(() => fs.rmSync(root, {recursive:true}));
  const folder = path.join(root,legacy.name);
  fs.mkdirSync(folder);
  const marker = path.join(folder,'untouched');
  fs.writeFileSync(marker, 'original');
  const app = {getPath(name){ assert.equal(name,'appData'); return root; },
    setName(name){assert.notEqual(name,legacy.build.productName);},
    setPath(name,v){assert.ok(fs.statSync(v).isDirectory());},
    setAppUserModelId(id){assert.notEqual(id,legacy.build.appId);}};
  const regular = configure(app,false), qa = configure(app,true);
  for (const key of Object.keys(regular)) {
    assert.notEqual(regular[key],qa[key]);
    assert.equal(path.relative(root, regular[key]).split(path.sep)[0], current.name);
    assert.equal(path.relative(root, qa[key]).split(path.sep)[0], current.name+'-qa');
  }
  assert.deepEqual(configure(app,false),regular);
  assert.deepEqual(fs.readdirSync(folder),['untouched']);
  assert.equal(fs.readFileSync(marker,'utf8'),'original');
});

test('reject non-CSV, directories and excess files, keep original bytes', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'voruvi-files-'));
  t.after(() => fs.rmSync(root, {recursive:true}));
  const file = path.join(root,'매출.CSV');
  fs.writeFileSync(file,'가,01,1,30');
  assert.equal((await readInputs([file]))[0].bytes.toString(),'가,01,1,30');
  assert.equal(fs.readFileSync(file,'utf8'),'가,01,1,30');
  await assert.rejects(readInputs([file+'.xlsx']),/FORMAT/);
  await assert.rejects(readInputs(Array(9).fill(file)),/LIMIT/);
  const dir=path.join(root,'folder.csv');
  fs.mkdirSync(dir);
  await assert.rejects(readInputs([dir]),/FORMAT/);
});
