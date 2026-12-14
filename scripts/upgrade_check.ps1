# Reproducible upgrade proof on the test emulator, for an app with apps\<app>\upgrade.py (default: banking):
#   fresh install the pinned build -> seed user data -> upgrade in place to -NewApk (default: "upgrade_apk" of
#   app.json) -> verify version and data. No pm clear between seeding and verification.
# The fresh install ERASES the data the demo app already has on the emulator.
# For banking, build -NewApk first with scripts\build_upgrade_apk.ps1.   Exit: 0 data survived, 1 it did not, 2 setup failed.
param([string]$App = 'banking', [string]$NewApk, [switch]$ShowWindow, [int]$AppiumPort)
$ErrorActionPreference = 'Stop'
if ($args.Count) { Write-Host "SETUP FAILED: unknown argument(s): $($args -join ' ')" -ForegroundColor Red; exit 2 }
. "$PSScriptRoot\env.ps1"
. "$PSScriptRoot\appium.ps1"
$python = "$Root\.venv\Scripts\python.exe"
$env:PYTHONPATH = $Root
$appium = $null
$code = 2
try {
    $configFile = "$Root\apps\$App\app.json"
    if (-not (Test-Path $configFile) -or -not (Test-Path "$Root\apps\$App\upgrade.py")) {
        throw "App '$App' needs app.json and upgrade.py under apps\$App"
    }
    $config = Get-Content $configFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $PSBoundParameters.ContainsKey('AppiumPort')) { $AppiumPort = $config.appium_port }
    if (-not $NewApk) {
        if (-not $config.upgrade_apk) { throw "Pass -NewApk, or set upgrade_apk in apps\$App\app.json" }
        $NewApk = Join-Path $Root $config.upgrade_apk
    }
    $NewApk = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($NewApk)
    $ErrorActionPreference = 'Continue'
    & $python -m mda.apk check "--app=$App" "--apk=$NewApk"
    if ($LASTEXITCODE -ne 0) { throw 'The newer APK was rejected (see above)' }
    $serial = & "$PSScriptRoot\start_emulator.ps1" -ShowWindow:$ShowWindow | Select-Object -Last 1
    Stop-MdaApps "$env:ANDROID_HOME\platform-tools\adb.exe" $serial
    $env:MDA_SERIAL = $serial
    $env:MDA_APPIUM = "http://127.0.0.1:$AppiumPort"
    $runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ') + '-upgrade'
    $env:MDA_RUN_DIR = "$Root\evidence\runs\$runId"
    New-Item -ItemType Directory -Force $env:MDA_RUN_DIR | Out-Null
    $appium = Start-MdaAppium $AppiumPort "$env:MDA_RUN_DIR\appium.log"
    & $python "$PSScriptRoot\upgrade_check.py" "--app=$App" "--new-apk=$NewApk" | Tee-Object -FilePath "$env:MDA_RUN_DIR\upgrade.log"
    $code = $LASTEXITCODE
    Write-Host "Run evidence: $env:MDA_RUN_DIR"
}
catch { Write-Host "SETUP FAILED: $($_.Exception.Message)" -ForegroundColor Red }
finally {
    if ($appium -and -not $appium.HasExited) { Stop-Process -Id $appium.Id -Force }
}
exit $code
