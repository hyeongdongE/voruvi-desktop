// Tests use real SQLite accounting with a fake Provider transport, never a model.
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),{spawnSync}=require('node:child_process');
const roots=[];require('node:test').after(()=>{for(const root of roots)fs.rmSync(root,{recursive:true,force:true});});
function ledgerStore(delegate){
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'voruvi-proposal-test-'));roots.push(root);
 const repo=path.resolve(__dirname,'../..'),python=require('./helpers/test-python.cjs').testPython({env:{...process.env,TEST_PYTHON:process.env.TEST_PYTHON||process.env.PROPOSAL_TEST_PYTHON}});
 const script="import json,sys; from personal_tools.provider_ledger import ProviderLedger; p=json.load(sys.stdin); print(json.dumps(ProviderLedger(sys.argv[1]).action(p['operation'],p['body'])))";
 return async(action,p)=>{
  if(action!=='factory.provider-ledger')return delegate(action,p);
  const result=spawnSync(python,['-B','-c',script,root],{cwd:repo,input:JSON.stringify(p),encoding:'utf8',windowsHide:true});
  if(result.status!==0)throw Error('Ledger rejected request');return JSON.parse(result.stdout);
 };
}
module.exports={ledgerStore};
