@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "VQ_DIR=%~dp0"
set "VQ_DROP=%~1"
set "NODE_OPTIONS="
set "NODE_PATH="
set "PSModulePath="
set "ELECTRON_RUN_AS_NODE="
set "ELECTRON_NO_ASAR="
echo Voruvi 6-session QA - built-in runtime, no system Node.js required.
echo Uses your subscription for three Codex and three Claude Code requests.
echo Only synthetic prompts. No automatic upload. Do not start this twice.
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -Command ^
 "$ErrorActionPreference='Stop';" ^
 "function Matches([string]$f,[string]$expected){if(![IO.File]::Exists($f)){return $false}; $stream=[IO.File]::OpenRead($f); $sha=[Security.Cryptography.SHA256]::Create(); try{return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') -eq $expected} finally{$sha.Dispose();$stream.Dispose()}};" ^
 "function FindQA {foreach($p in $paths){if($p -and (Matches $p $exeHash) -and (Matches (Join-Path (Split-Path -LiteralPath $p) 'resources\app.asar') $asarHash)){return $p}}};" ^
 "$exeHash='0e749c64d8e6dc7f6b5803a867045778a2af4cb21514b273ce67701bb84133fc';" ^
 "$asarHash='c5eb2792a3442c4c61bee1746f1d35f133835de26ebaaa63cb8a08ac6a2c1dc0';" ^
 "$setupHash='548920944527fdacced1180325d1b66bd7b13b52b24df3f65686f5ee53d977a7';" ^
 "$verifyHash='5a76201e75f10f8efd38658b0555d7d8b866abd02495b4fc0ff1dffefeffef3e';" ^
 "$zipHash='09ef7b2ff10e2c5685fd51bb8b76897db81b3121adbda7b1587f9c62331d26d8';" ^
 "$work=$env:VQ_DIR; $drop=$env:VQ_DROP;" ^
 "if($drop -and (Test-Path -LiteralPath $drop -PathType Container)){$work=$drop};" ^
 "if(!(Test-Path -LiteralPath (Join-Path $work 'verify.cjs'))){ " ^
 " $zip=if($drop -and $drop.EndsWith('.zip',[StringComparison]::OrdinalIgnoreCase)){$drop}else{Join-Path $work 'Voruvi_Windows_6Sessions.zip'};" ^
 " if(!(Matches $zip $zipHash)){throw 'Place RUN_FIX.cmd beside the original Voruvi_Windows_6Sessions.zip or inside the extracted folder with verify.cjs.'};" ^
 " $work=Join-Path $env:LOCALAPPDATA ('Voruvi-QA-'+[guid]::NewGuid().ToString('N').Substring(0,8)); Write-Host 'Extracting to' $work; Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory($zip,$work) };" ^
 "$runner=Join-Path $work 'verify.cjs'; if(!(Matches $runner $verifyHash)){throw 'Wrong verify.cjs. Use the original 6-session ZIP.'};" ^
 "if(!(Test-Path -LiteralPath (Join-Path $work 'node_modules\playwright-core\index.js'))){throw 'Extract the full ZIP, including node_modules.'};" ^
 "$paths=@($drop,$env:VORUVI_INSTALLED_EXE);" ^
 "foreach($base in @((Join-Path $env:LOCALAPPDATA 'Programs'),$env:ProgramFiles,${env:ProgramFiles(x86)})){if($base){foreach($name in @('Voruvi','ai-supervisor-desktop')){$paths+=Join-Path $base ($name+'\Voruvi.exe')}}};" ^
 "foreach($dir in @((Join-Path $env:ProgramFiles 'Git\cmd'),(Join-Path $env:LOCALAPPDATA 'Programs\Git\cmd'),(Join-Path $env:USERPROFILE '.local\bin'),(Join-Path $env:APPDATA 'npm'))){if(Test-Path -LiteralPath $dir){$env:Path+=';'+$dir}};" ^
 "if(!(Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue)){throw 'Git for Windows is required. Install Git and reopen this launcher.'};" ^
 "$exe=FindQA; if(!$exe){" ^
 " $setup=Join-Path $work 'Voruvi Setup 0.4.1-beta.47.8.exe'; if(!(Matches $setup $setupHash)){throw 'Matching QA installer is missing or changed.'};" ^
 " Write-Host 'The unsigned QA installer can upgrade the current Voruvi installation. Close Voruvi first.';" ^
 " if((Read-Host 'Install the checked build now and run QA? [y/N]') -ne 'y'){exit 3};" ^
 " $install=Start-Process -FilePath $setup -PassThru -Wait; if($install.ExitCode -ne 0){throw 'Installer did not finish.'}; $exe=FindQA };" ^
 "if(!$exe){throw 'Put RUN_FIX.cmd beside verify.cjs and drop the installed Voruvi.exe onto it.'};" ^
 "Set-Location -LiteralPath $work; $env:VORUVI_INSTALLED_EXE=$exe; $env:ELECTRON_RUN_AS_NODE='1'; $startTime=Get-Date;" ^
 "Write-Host 'Confirmed QA installation. Checking the built-in runtime...';" ^
 "& $exe -p 'process.versions.node' | Out-Host; if($LASTEXITCODE -ne 0){throw 'Voruvi runtime check failed.'};" ^
 "Write-Host 'Result directory:' $work; $env:ELECTRON_NO_ASAR='1'; & $exe -e 'process.noAsar=true;delete process.env.ELECTRON_NO_ASAR;require(''node:module'').runMain()' $runner $exe | Out-Host; $rc=$LASTEXITCODE;" ^
 "$report=Get-ChildItem -LiteralPath $work -Filter 'Voruvi-result-*.json' -File | Where-Object {$_.LastWriteTime -ge $startTime} | Sort-Object LastWriteTime -Descending | Select-Object -First 1;" ^
 "if($report -and !$env:VQ_CI){Start-Process -FilePath (Join-Path $env:SystemRoot 'explorer.exe') -ArgumentList ('/select,'+[char]34+$report.FullName+[char]34)}; exit $rc"
set "VQ_EXIT=%ERRORLEVEL%"
if not defined VQ_CI pause
exit /b %VQ_EXIT%
