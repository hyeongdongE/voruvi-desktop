const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {spawnSync}=require('node:child_process');
const pkg=require('../package.json');
const sha=file=>createHash('sha256').update(fs.readFileSync(file)).digest('hex');

function run(executable,args,options){
 const result=spawnSync(executable,args,{stdio:'inherit',windowsHide:true,...options});
 if(result.error)throw result.error;
 if(result.status!==0)throw Error('Release check failed: '+path.basename(executable));
}

function powershell(script,env){
 const executable=path.join(process.env.SystemRoot||'C:/Windows','System32','WindowsPowerShell','v1.0','powershell.exe');
 run(executable,['-NoProfile','-NonInteractive','-Command',script],{env});
}

function verifyQaPayload(resources,expected){
 const actual={asar:sha(path.join(resources,'app.asar')),engine:engineHash(path.join(resources,'engine'))};
 for(const [key,hash] of Object.entries(actual)){
  if(!/^[a-f0-9]{64}$/.test(expected[key]||'')||hash!==expected[key])throw Error('Signed candidate does not match the approved QA '+key+' hash.');
 }
}

function inventory(directory,include){
 const output=[];
 function read(folder){
  for(const entry of fs.readdirSync(folder,{withFileTypes:true}).sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0)){
   const absolute=path.join(folder,entry.name);
   if(entry.isSymbolicLink())throw Error('Unexpected link in signed candidate.');
   if(entry.isDirectory())read(absolute);
   else if(entry.isFile()&&include(entry.name)){
    const bytes=fs.readFileSync(absolute);
    output.push({path:path.relative(directory,absolute).replaceAll('\\','/'),size:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
   }
  }
 }
 read(directory);
 return output;
}

function engineHash(directory){
 return createHash('sha256').update(JSON.stringify(inventory(directory,()=>true))).digest('hex');
}

function signedConfig(thumbprint,output){
 const {build,version}=pkg;
 return {...build,forceCodeSigning:true,directories:{...build.directories,output},
  win:{...build.win,signExecutable:true,
   // electron-builder matches positive suffixes before exclusions. Keep embedded Python's original bytes and signature.
   signExts:['Voruvi.exe','Voruvi Setup '+version+'.exe','__uninstaller.exe','!.exe'],
   signtoolOptions:{certificateSha1:thumbprint,signingHashAlgorithms:['sha256'],rfc3161TimeStampServer:'http://timestamp.digicert.com'}},
  nsis:{...build.nsis,runAfterFinish:false}};
}

function release(){
 const thumbprint=String(process.env.VORUVI_WINDOWS_SIGNING_THUMBPRINT||'').trim().toUpperCase();
 if(!/^[A-F0-9]{40}$/.test(thumbprint))throw Error('Set VORUVI_WINDOWS_SIGNING_THUMBPRINT to the approved publisher certificate thumbprint.');
 if(process.platform!=='win32')throw Error('Run the signed release build on Windows.');
 if(process.argv.length!==2)throw Error('Signed release builds do not accept builder overrides.');
 const root=path.resolve(__dirname,'..'),destination=path.join(root,'release-signed-candidate');
 if(fs.existsSync(destination))throw Error('Use a new staging folder. The existing signed release is preserved.');
 const env={...process.env,VORUVI_WINDOWS_SIGNING_THUMBPRINT:thumbprint};
 powershell(`
$ErrorActionPreference = 'Stop'
$now = Get-Date
$certs = @(foreach ($location in @('CurrentUser','LocalMachine')) {
  $store = New-Object System.Security.Cryptography.X509Certificates.X509Store('My', $location)
  try {
    $store.Open('ReadOnly')
    $store.Certificates | Where-Object {
      $usage = $_.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' }
      $_.Thumbprint -eq $env:VORUVI_WINDOWS_SIGNING_THUMBPRINT -and $_.HasPrivateKey -and
      $_.NotBefore -le $now -and $_.NotAfter -gt $now -and
      $usage.EnhancedKeyUsages.Value -contains '1.3.6.1.5.5.7.3.3'
    }
  } finally { $store.Close() }
})
if ($certs.Count -ne 1) { throw 'Exactly one valid publisher certificate with a private key must be available.' }
`,env);
 const expected={
  asar:String(process.env.VORUVI_QA_ASAR_SHA256||'').trim().toLowerCase(),
  engine:String(process.env.VORUVI_QA_ENGINE_SHA256||'').trim().toLowerCase()
 };
 if(Object.values(expected).some(hash=>!/^[a-f0-9]{64}$/.test(hash)))throw Error('Set both approved QA hashes in VORUVI_QA_ASAR_SHA256 and VORUVI_QA_ENGINE_SHA256.');

 const scratch=fs.mkdtempSync(path.join(root,'.voruvi-signed-'));
 const output=path.join(scratch,'candidate'),config=path.join(scratch,'electron-builder.json');
 fs.writeFileSync(config,JSON.stringify(signedConfig(thumbprint,output)),{flag:'wx'});
 const cli=require.resolve('electron-builder/cli.js');
 run(process.execPath,[cli,'--win','nsis','--publish','never','--config',config],{cwd:root,env});

 const unpacked=path.join(output,'win-unpacked'),installer=path.join(output,'Voruvi Setup '+pkg.version+'.exe');
 verifyQaPayload(path.join(unpacked,'resources'),expected);
 for(const file of [path.join(unpacked,'Voruvi.exe'),installer]){
  powershell(`
$ErrorActionPreference = 'Stop'
$signature = Get-AuthenticodeSignature -LiteralPath $env:VORUVI_SIGNED_ARTIFACT
if ($signature.Status -ne 'Valid' -or !$signature.TimeStamperCertificate -or
    $signature.SignerCertificate.Thumbprint -ne $env:VORUVI_WINDOWS_SIGNING_THUMBPRINT) {
  throw 'Artifact must have a valid, timestamped signature from the approved publisher.'
}
`,{...env,VORUVI_SIGNED_ARTIFACT:file});
 }
 fs.writeFileSync(path.join(output,'signed-candidate.json'),JSON.stringify({
  version:pkg.version,publisherThumbprint:thumbprint,qa:expected,installerSha256:sha(installer),
  nativeFiles:inventory(unpacked,name=>/\.(exe|dll|pyd)$/i.test(name)),requiresSignedInstallationAcceptance:true,publicReleaseReady:false
 },null,2)+'\n',{flag:'wx'});
 fs.renameSync(output,destination);
 console.log('Signed Windows candidate awaiting installation acceptance: '+destination);
}

module.exports={verifyQaPayload,engineHash,signedConfig};
if(require.main===module){try{release();}catch(error){console.error(error.message);process.exitCode=1;}}
