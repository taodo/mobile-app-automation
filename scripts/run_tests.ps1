# One command replay: boots the test emulator, installs the APK, starts Appium, runs pytest, writes the report.
#   ... -App banking                 run the banking suite (default: saucelabs)
#   powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
#   ... -Filter "cart or checkout"   run a subset
#   ... -ShowWindow                  show the emulator window
# Exit code: 0 all pass, 1 at least one test failed, 2 setup failed.
param([ValidateSet('saucelabs', 'banking')][string]$App = 'saucelabs',
      [string]$Filter, [switch]$ShowWindow, [int]$AppiumPort = 4733)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
# Banking has its own Appium port so it cannot collide with a Sauce Labs session.
if ($App -eq 'banking' -and -not $PSBoundParameters.ContainsKey('AppiumPort')) { $AppiumPort = 4741 }
$python = "$Root\.venv\Scripts\python.exe"
$appiumMain = "$Root\.tools\appium\node_modules\appium\index.js"
$appium = $null
$code = 2
try {
    if ($App -eq 'saucelabs') {
        $config = @{ package = 'com.saucelabs.mydemoapp.android'; apk = 'apk/mda-2.2.0-25.apk'; tests = 'tests'
                     apk_sha256 = '318ef64bdcaff18e576d962ab1f557e0a2683b9b5210a6bb6b25cb0caeef62b4' }
    } else {
        $configFile = "$Root\apps\$App\app.json"
        if (-not (Test-Path $configFile)) { throw "Missing $configFile" }
        $config = Get-Content $configFile -Raw -Encoding UTF8 | ConvertFrom-Json
    }
    $apk = Join-Path $Root $config.apk
    $tests = Join-Path $Root $config.tests
    $expectedSha = $config.apk_sha256
    Write-Host "App: $App ($($config.package))"
    foreach ($f in $python, $appiumMain, $apk, $tests) { if (-not (Test-Path $f)) { throw "Missing $f. Run scripts\setup.ps1 first." } }
    if ((Get-FileHash $apk -Algorithm SHA256).Hash.ToLower() -ne $expectedSha) { throw "APK hash differs from the tested build" }

    $serial = & "$PSScriptRoot\start_emulator.ps1" -ShowWindow:$ShowWindow | Select-Object -Last 1
    Write-Host "Emulator: $serial"
    $adb = "$env:ANDROID_HOME\platform-tools\adb.exe"
    $ErrorActionPreference = 'Continue'
    $installed = & $adb -s $serial install -r $apk 2>&1 | Out-String
    if ($installed -notmatch 'Success') { throw "APK install failed: $installed" }

    # A crash dialog left by an earlier suite (Sauce Labs crash cases) covers whatever app starts next.
    # force-stop closes it and keeps app data. Only the runner's own test apps are touched.
    foreach ($p in 'com.saucelabs.mydemoapp.android', $config.package | Select-Object -Unique) {
        & $adb -s $serial shell am force-stop $p | Out-Null
    }

    $runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ') + '-replay'
    $env:MDA_RUN_DIR = "$Root\evidence\runs\$runId"
    New-Item -ItemType Directory -Force $env:MDA_RUN_DIR | Out-Null
    $env:MDA_SERIAL = $serial
    $env:MDA_APPIUM = "http://127.0.0.1:$AppiumPort"

    if (Get-NetTCPConnection -LocalPort $AppiumPort -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $AppiumPort is already in use. Pass -AppiumPort <free port>."
    }
    $appium = Start-Process node -PassThru -WindowStyle Hidden -ArgumentList @(
        "`"$appiumMain`"", '--address', '127.0.0.1', '--port', $AppiumPort,
        '--log', "`"$env:MDA_RUN_DIR\appium.log`"", '--log-no-colors')
    $deadline = (Get-Date).AddSeconds(90)
    while ($true) {
        try { Invoke-RestMethod "$env:MDA_APPIUM/status" -TimeoutSec 3 | Out-Null; break }
        catch { if ((Get-Date) -gt $deadline) { throw "Appium did not start" }; Start-Sleep -Milliseconds 700 }
    }

    $pytestArgs = @('-m', 'pytest', $tests, '--rootdir', $Root, '-v', '-p', 'no:cacheprovider',
                    "--junitxml=$env:MDA_RUN_DIR\junit.xml", '--tb=short')
    if ($Filter) { $pytestArgs += @('-k', $Filter) }
    & $python @pytestArgs | Tee-Object -FilePath "$env:MDA_RUN_DIR\pytest.log"
    # pytest: 0 pass, 1 test failures; anything else (collection, usage, no tests) is a setup problem.
    $code = if ($LASTEXITCODE -in 0, 1) { $LASTEXITCODE } else { 2 }
    # Nothing but setup errors means no test gave a verdict: report that as a setup failure, not a test failure.
    if ($code -eq 1 -and (Test-Path "$env:MDA_RUN_DIR\summary.json")) {
        $statuses = @((Get-Content "$env:MDA_RUN_DIR\summary.json" -Raw -Encoding UTF8 | ConvertFrom-Json) | ForEach-Object { $_.status })
        if (-not ($statuses -contains 'PASS' -or $statuses -contains 'FAIL_PRODUCT')) { $code = 2 }
    }
    Write-Host "Run evidence: $env:MDA_RUN_DIR"
    if (Test-Path "$env:MDA_RUN_DIR\summary.json") {
        & $python "$PSScriptRoot\learn.py" --run $env:MDA_RUN_DIR
        if ($LASTEXITCODE -ne 0) {
            Write-Host "ANALYSIS INCOMPLETE: learn.py exited $LASTEXITCODE. The test verdicts above still stand." -ForegroundColor Yellow
        }
    } else {
        Write-Host "ANALYSIS SKIPPED: the run produced no summary.json" -ForegroundColor Yellow
    }
}
catch { Write-Host "SETUP FAILED: $($_.Exception.Message)" -ForegroundColor Red }
finally {
    if ($appium -and -not $appium.HasExited) { Stop-Process -Id $appium.Id -Force }
}
exit $code
