# Runs only on a disposable Windows test machine with no existing Voruvi installation.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$PythonArchive,
    [Parameter(Mandatory)][string]$Output,
    [Parameter(Mandatory)][switch]$IsolatedWindowsRunner,
    [string]$PreviousInstaller
)
$ErrorActionPreference = 'Stop'
if (!$IsolatedWindowsRunner) { throw 'Use a disposable Windows runner, not a daily-use computer.' }
if ($env:OS -ne 'Windows_NT') { throw 'Windows is required.' }
$Repository = (Resolve-Path -LiteralPath $Repository).Path
$PythonArchive = (Resolve-Path -LiteralPath $PythonArchive).Path
$Output = [IO.Path]::GetFullPath($Output)
if ($Output -eq $Repository -or $Output.StartsWith($Repository.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Output must be outside checkout.' }
if (Test-Path -LiteralPath $Output) { throw 'Output must be new.' }
if (Get-Process -Name Voruvi -ErrorAction SilentlyContinue) { throw 'Voruvi is already running.' }
$existing = Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\* -ErrorAction SilentlyContinue | Where-Object DisplayName -eq 'Voruvi'
if ($existing) { throw 'An existing Voruvi installation was registered.' }
function Check-Exit([string]$Step) { if ($LASTEXITCODE -ne 0) { throw "$Step failed: $LASTEXITCODE" } }
function Hash([string]$File) { (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash.ToLowerInvariant() }
function Inventory([string]$Directory) {
    @(Get-ChildItem -LiteralPath $Directory -File -Recurse -Force | ForEach-Object {
        $relative = $_.FullName.Substring($Directory.Length+1).Replace('\','/')
        "$relative $(Hash $_.FullName)"
    } | Sort-Object)
}
$receipt = [ordered]@{ status='FAIL'; phase='prerequisites'; unsignedQaOnly=$true; startedAt=(Get-Date).ToUniversalTime().ToString('o') }
New-Item -ItemType Directory -Path $Output | Out-Null
$build = Join-Path $Output 'build'
$install = Join-Path $Output 'installed'
$evidence = Join-Path $Output 'evidence'
New-Item -ItemType Directory -Path $evidence | Out-Null
$previousLocation = Get-Location
$oldPlaywright = $env:PLAYWRIGHT_MODULE
$oldExe = $env:VORUVI_INSTALLED_EXE
$oldQa = $env:VORUVI_INSTALL_QA_DIR
$oldSkip = $env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD
try {
    python -c "import sys; assert sys.version_info >= (3,12), 'Build Python >=3.12 required'"
    Check-Exit 'Build Python'
    $receipt.phase='stage'
    python (Join-Path $Repository 'desktop/tools/stage_windows.py') --repository $Repository --output $build --python-archive $PythonArchive
    Check-Exit 'Engine staging'
    $receipt.phase='npm'
    Set-Location -LiteralPath $build
    npm.cmd ci --no-audit --no-fund
    Check-Exit 'Desktop dependencies'
    $receipt.phase='package'
    npm.cmd run dist:qa
    Check-Exit 'NSIS packaging'
    $installers = @(Get-ChildItem -LiteralPath (Join-Path $build 'release') -File -Filter '*.exe')
    if ($installers.Count -ne 1) { throw 'Expected exactly one installer.' }
    $installer = $installers[0].FullName
    $receipt.installerSha256 = Hash $installer
    $receipt.installerAuthenticode = (Get-AuthenticodeSignature -LiteralPath $installer).Status.ToString()
    $unpacked = Join-Path $build 'release/win-unpacked'
    $receipt.phase='native-test-dependencies'
    $deps = Join-Path $Output 'qa-dependencies'
    New-Item -ItemType Directory -Path $deps | Out-Null
    Copy-Item -LiteralPath (Join-Path $Repository 'tests/browser/package.json'),(Join-Path $Repository 'tests/browser/package-lock.json') -Destination $deps
    $env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD='1'
    npm.cmd ci --prefix $deps --no-audit --no-fund
    Check-Exit 'Native test dependencies'
    $env:PLAYWRIGHT_MODULE = Join-Path $deps 'node_modules/playwright'
    $env:VORUVI_INSTALLED_EXE = Join-Path $install 'Voruvi.exe'
    $env:VORUVI_INSTALL_QA_DIR = $evidence
    $receipt.osVersion = [Environment]::OSVersion.VersionString
    $receipt.architecture = $env:PROCESSOR_ARCHITECTURE
    if ($PreviousInstaller) {
        $receipt.phase='seed-previous-install'
        $PreviousInstaller=(Resolve-Path -LiteralPath $PreviousInstaller).Path
        $receipt.previousInstallerSha256=Hash $PreviousInstaller
        if ($receipt.previousInstallerSha256 -ne '7097fa9d4d2542e510b52ef71bd118485d3d2d56b9463ccb376e74eff8038c5c') { throw 'Unexpected previous installer hash' }
        $prior=Start-Process -FilePath $PreviousInstaller -ArgumentList "/S /D=$install" -Wait -PassThru -WindowStyle Hidden
        if ($prior.ExitCode -ne 0) { throw 'Previous install failed' }
        if ((Hash (Join-Path $install 'resources/app.asar')) -ne 'fad80627639a106d789e48132ac5acb8b4d5d0fbcdd7c24dd2e2c374aa80be5a') { throw 'Previous installed ASAR mismatch' }
        node (Join-Path $Repository 'desktop/tests/native_installed_upgrade.cjs') seed
        Check-Exit 'Seed previous installed profile'
    }
    $receipt.phase='install'
    $proc = Start-Process -FilePath $installer -ArgumentList "/S /D=$install" -Wait -PassThru -WindowStyle Hidden
    $receipt.installerExitCode = $proc.ExitCode
    if ($proc.ExitCode -ne 0) { throw "Installer exited $($proc.ExitCode)" }
    $exe = Join-Path $install 'Voruvi.exe'
    $receipt.phase='payload'
    foreach ($relative in @('Voruvi.exe','resources/app.asar')) {
        $actual = Hash (Join-Path $install $relative)
        if ($actual -ne (Hash (Join-Path $unpacked $relative))) { throw "Installed payload differs: $relative" }
        if ($relative -eq 'Voruvi.exe') { $receipt.exeSha256=$actual } else { $receipt.asarSha256=$actual }
    }
    $engine = @(Inventory (Join-Path $install 'resources/engine'))
    $expected = @(Inventory (Join-Path $unpacked 'resources/engine'))
    if (!$engine.Count -or (Compare-Object $expected $engine)) { throw 'Installed engine inventory differs.' }
    $receipt.engineFiles = $engine.Count
    $engine | Set-Content -LiteralPath (Join-Path $evidence 'installed-engine-inventory.txt') -Encoding UTF8
    if ($PreviousInstaller) {
        $receipt.phase='verify-upgraded-profile'
        node (Join-Path $Repository 'desktop/tests/native_installed_upgrade.cjs') check
        Check-Exit 'Upgrade acceptance'
        $upgrade=Get-Content -LiteralPath (Join-Path $evidence 'installed-upgrade-results.json') -Raw | ConvertFrom-Json
        if ($upgrade.status -ne 'PASS') { throw 'Missing upgrade evidence' }
        $receipt.upgrade='PASS'
    }
    $receipt.phase='installed-claude-bridge'
    node (Join-Path $Repository 'desktop/tests/native_installed_claude.cjs')
    Check-Exit 'Installed Claude approval bridge'
    $receipt.claudeBridge='PASS'
    $receipt.phase='native-ui'
    node (Join-Path $Repository 'desktop/tests/native_installed_personal_workspace.cjs')
    Check-Exit 'Installed Electron acceptance'
    $ui = Get-Content -LiteralPath (Join-Path $evidence 'installed-ui-results.json') -Raw | ConvertFrom-Json
    if ($ui.status -ne 'PASS') { throw 'Missing successful UI evidence.' }
    $receipt.phase='installed-team'
    node (Join-Path $Repository 'desktop/tests/native_installed_team.cjs')
    Check-Exit 'Installed six-profile workflow'
    $team=Get-Content -LiteralPath (Join-Path $evidence 'installed-team-results.json') -Raw | ConvertFrom-Json
    if ($team.status -ne 'PASS_WORKSPACE_ONLY' -or $team.profiles -ne 6 -or $team.interviews -ne 6 -or !$team.sharedSummaryChecked) { throw 'Missing six-profile evidence' }
    $receipt.teamProfiles=$team.profiles
    $receipt.teamInterviews=$team.interviews
    $receipt.phase='uninstall'
    $uninstaller = Join-Path $install 'Uninstall Voruvi.exe'
    $proc = Start-Process -FilePath $uninstaller -ArgumentList '/S' -Wait -PassThru -WindowStyle Hidden
    $receipt.uninstallerExitCode = $proc.ExitCode
    if ($proc.ExitCode -ne 0 -or (Test-Path -LiteralPath $exe)) { throw 'Uninstall did not remove application executable.' }
    $receipt.phase='complete'
    $receipt.status='PASS'
} catch {
    $receipt.error=$_.Exception.Message
    throw
} finally {
    $receipt.finishedAt=(Get-Date).ToUniversalTime().ToString('o')
    $receipt | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $evidence 'install-receipt.json') -Encoding UTF8
    Set-Location $previousLocation
    $env:PLAYWRIGHT_MODULE=$oldPlaywright
    $env:VORUVI_INSTALLED_EXE=$oldExe
    $env:VORUVI_INSTALL_QA_DIR=$oldQa
    $env:PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=$oldSkip
}