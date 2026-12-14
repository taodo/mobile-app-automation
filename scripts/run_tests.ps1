# One command replay: checks the selection and APK, boots the test emulator, installs, starts Appium, runs pytest,
# writes the report.
#   powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
#   ... -App banking                        banking default suite (default app: saucelabs)
#   ... -Suite transfer_validation | all    other suite(s) of the app
#   ... -Case BANK-003                      one exact case
#   ... -Filter "cart or checkout"          pytest -k inside the selected suite
#   ... -ListSuites | -ListCases            list and exit (no emulator, no run folder)
#   ... -Apk <path> [-InstallMode default|fresh|upgrade]
#   ... -ShowWindow                         show the emulator window
# Exit code: 0 all pass, 1 at least one test failed, 2 setup failed (bad selection or APK included).
param([string]$App = 'saucelabs', [string]$Filter, [switch]$ShowWindow, [int]$AppiumPort,
      [string]$Suite, [string]$Case, [string]$Apk, [string]$InstallMode = 'default',
      [switch]$ListSuites, [switch]$ListCases)
$ErrorActionPreference = 'Stop'
# Without this a misspelt flag would be ignored and the whole default suite would run.
if ($args.Count) { Write-Host "SETUP FAILED: unknown argument(s): $($args -join ' ')" -ForegroundColor Red; exit 2 }
. "$PSScriptRoot\env.ps1"
. "$PSScriptRoot\appium.ps1"
$python = "$Root\.venv\Scripts\python.exe"
$env:PYTHONPATH = $Root
$appium = $null
$code = 2

# Runs a project Python module and returns its stdout lines; its stderr goes to the console.
function Invoke-Mda([string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    $out = & $python -m @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$($Arguments[0]) rejected the request (see above)" }
    return $out
}

try {
    if (-not (Test-Path $python)) { throw "Missing $python. Run scripts\setup.ps1 first." }
    # "--name=value" keeps values that start with "-" attached to their option.
    $query = @('mda.catalog', "--app=$App")
    foreach ($name in 'Suite', 'Case', 'Filter') {
        if ($PSBoundParameters.ContainsKey($name)) {
            $value = [string]$PSBoundParameters[$name]
            if (-not $value.Trim()) { throw "-$name is empty" }
            $query += "--$($name.ToLower())=$value"
        }
    }
    if ($ListSuites -or $ListCases) {
        if ($PSBoundParameters.ContainsKey('Apk') -or $PSBoundParameters.ContainsKey('InstallMode')) {
            throw '-ListSuites/-ListCases cannot be combined with -Apk or -InstallMode'
        }
        if ($ListSuites) { $query += '--list-suites' }
        if ($ListCases) { $query += '--list-cases' }
        Invoke-Mda $query | ForEach-Object { Write-Host $_ }
        exit 0
    }

    # Everything that can be rejected is rejected here, before the emulator or the app is touched.
    if ($InstallMode -notin 'default', 'fresh', 'upgrade') { throw "Unknown -InstallMode '$InstallMode'. Use default, fresh or upgrade." }
    $planJson = Invoke-Mda $query
    $plan = $planJson | ConvertFrom-Json
    $config = Get-Content "$Root\apps\$App\app.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $PSBoundParameters.ContainsKey('AppiumPort')) { $AppiumPort = $config.appium_port }
    $apkArgs = @("--app=$App")
    if ($PSBoundParameters.ContainsKey('Apk')) {
        if (-not $Apk.Trim()) { throw '-Apk is empty' }
        $apkArgs += "--apk=$($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Apk))"
    }
    $candidate = Invoke-Mda (@('mda.apk', 'check') + $apkArgs) | ConvertFrom-Json
    Write-Host "App: $App ($($config.package))  APK: $($candidate.version_name) ($($candidate.version_code))"
    Write-Host "Selected: suite $($plan.suite), $(@($plan.case_ids).Count) case(s): $($plan.case_ids -join ', ')"
    if (-not (Test-Path "$Root\.tools\appium\node_modules\appium\index.js")) { throw 'Appium is missing. Run scripts\setup.ps1 first.' }

    $serial = & "$PSScriptRoot\start_emulator.ps1" -ShowWindow:$ShowWindow | Select-Object -Last 1
    Write-Host "Emulator: $serial"
    $adb = "$env:ANDROID_HOME\platform-tools\adb.exe"
    $installed = Invoke-Mda (@('mda.apk', 'install') + $apkArgs + "--serial=$serial" + "--mode=$InstallMode") | ConvertFrom-Json
    Write-Host "Installed: $($installed.build) sha256 $($installed.sha256) (mode $InstallMode)"

    # A crash dialog left by an earlier suite (Sauce Labs crash cases) covers whatever app starts next.
    # force-stop closes it and keeps app data. Only the runner's own test apps are touched.
    $ErrorActionPreference = 'Continue'
    foreach ($file in Get-ChildItem "$Root\apps\*\app.json") {
        & $adb -s $serial shell am force-stop (Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json).package | Out-Null
    }

    $runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ') + '-replay'
    $env:MDA_RUN_DIR = "$Root\evidence\runs\$runId"
    New-Item -ItemType Directory -Force $env:MDA_RUN_DIR | Out-Null
    $env:MDA_SERIAL = $serial
    $env:MDA_APPIUM = "http://127.0.0.1:$AppiumPort"
    $env:MDA_APK = $installed.path
    $env:MDA_APK_SHA256 = $installed.sha256
    $env:MDA_INSTALL_MODE = $InstallMode
    $env:MDA_SELECTION = [string]$planJson

    $appium = Start-MdaAppium $AppiumPort "$env:MDA_RUN_DIR\appium.log"

    $pytestArgs = @('-m', 'pytest') + @($plan.nodeids | ForEach-Object { "$Root\$_" }) +
                  @('--rootdir', $Root, '-v', '-p', 'no:cacheprovider', "--junitxml=$env:MDA_RUN_DIR\junit.xml", '--tb=short')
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
