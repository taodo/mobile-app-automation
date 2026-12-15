# One command replay: checks the selection and APK, boots the test emulator, installs, starts Appium, runs pytest,
# writes the report.
#   powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
#   ... -App banking                        banking default suite (default app: saucelabs)
#   ... -Suite transfer_validation | all    other suite(s) of the app
#   ... -Case BANK-003                      one exact case
#   ... -Filter "cart or checkout"          pytest -k inside the selected suite
#   ... -Persona standard|perfectionist|diligent|chaotic|all
#   ... -ListSuites | -ListCases            list and exit (no emulator, no run folder)
#   ... -Apk <path> [-InstallMode default|fresh|upgrade]
#   ... -AI [-Provider openai|anthropic] [-Model <id>]
#   ... -FaultLocator "id=<package>:id/<name>"   controlled recovery demo
#   ... -ShowWindow                         show the emulator window
# Exit code: 2 any setup, infrastructure or inconclusive error (bad selection or APK, teardown, nothing executed,
#   missing or invalid summary); else 1 product failure(s); else 0, at least one pass (skips allowed).
#   Individual verdicts and failure evidence are kept whatever the exit code.
#   A run ends with one "RESULT:" line that agrees with the exit code. PowerShell's own binding errors (repeated
#   parameter, missing value) stop it before the script starts, so they have neither.
param([string]$App = 'saucelabs', [string]$Filter, [switch]$ShowWindow, [string]$AppiumPort,
      [string]$Suite, [string]$Case, [string]$Apk, [string]$InstallMode = 'default',
      [switch]$ListSuites, [switch]$ListCases, [switch]$AI, [string]$Provider, [string]$Model, [string]$Persona,
      [string]$FaultLocator)
$ErrorActionPreference = 'Stop'
# Without this a misspelt flag would be ignored and the whole default suite would run.
if ($args.Count) {
    Write-Host "SETUP FAILED: unknown argument(s): $($args -join ' ')" -ForegroundColor Red
    Write-Host 'RESULT: NOT VERIFIED (exit 2): no test verdict, nothing is verified'
    exit 2
}
$appium = $null
$code = 2
$line = $null
$previousFaultLocator = $env:MDA_FAULT_LOCATOR

# Runs a project Python module and returns its stdout lines; its stderr goes to the console.
function Invoke-Mda([string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    $out = & $python -m @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$($Arguments[0]) rejected the request (see above)" }
    return $out
}

try {
    # A recovery demo requires an explicit flag on each invocation, including AI-off reuse demos.
    $env:MDA_FAULT_LOCATOR = $null
    if ($PSBoundParameters.ContainsKey('FaultLocator')) {
        if ($FaultLocator.Trim() -notmatch '^[^=]+=\s*\S') { throw '-FaultLocator requires using=value' }
        if ($ListSuites -or $ListCases) { throw '-FaultLocator requires a replay' }
    }
    if (-not $AI -and ($PSBoundParameters.ContainsKey('Provider') -or $PSBoundParameters.ContainsKey('Model'))) {
        throw '-Provider and -Model require -AI'
    }
    if ($PSBoundParameters.ContainsKey('Provider') -and $Provider -notin 'openai', 'anthropic') {
        throw '-Provider must be openai or anthropic'
    }
    if ($PSBoundParameters.ContainsKey('Model') -and -not $Model.Trim()) { throw '-Model is empty' }
    # Inside the handler: a failing environment is a setup failure like any other.
    . "$PSScriptRoot\env.ps1"
    . "$PSScriptRoot\appium.ps1"
    . "$PSScriptRoot\exit_code.ps1"
    $python = "$Root\.venv\Scripts\python.exe"
    $env:PYTHONPATH = $Root
    # Checked here, not by the parameter type: a binding error would exit 1, which means a test failure.
    $port = 0
    if ($PSBoundParameters.ContainsKey('AppiumPort') -and
        (-not [int]::TryParse($AppiumPort, [ref]$port) -or $port -lt 1 -or $port -gt 65535)) {
        throw "-AppiumPort '$AppiumPort' is not a port number"
    }
    # "+4799" or " 4799 " parse, but only the plain number makes a valid Appium URL.
    if ($port) { $AppiumPort = $port }
    if (-not (Test-Path $python)) { throw "Missing $python. Run scripts\setup.ps1 first." }
    # "--name=value" keeps values that start with "-" attached to their option.
    $query = @('mda.catalog', "--app=$App")
    foreach ($name in 'Suite', 'Case', 'Filter', 'Persona') {
        if ($PSBoundParameters.ContainsKey($name)) {
            $value = [string]$PSBoundParameters[$name]
            if ($name -ne 'Persona' -and -not $value.Trim()) { throw "-$name is empty" }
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
    $selectedPersona = if ($plan.case) { @($plan.personas)[0] } else { $plan.persona }
    $personaLabel = if ($selectedPersona -and $selectedPersona -ne 'standard') { ", persona $selectedPersona" }
    Write-Host "Selected: suite $($plan.suite)$personaLabel, $(@($plan.case_ids).Count) case(s): $($plan.case_ids -join ', ')"
    if (-not (Test-Path "$Root\.tools\appium\node_modules\appium\index.js")) { throw 'Appium is missing. Run scripts\setup.ps1 first.' }
    # Said before the emulator, the install or any reset, so the user can still stop the run.
    if ($InstallMode -eq 'upgrade') {
        Write-Host ('WARNING: -InstallMode upgrade keeps app data during the install only. The regression tests then ' +
                    'ERASE it (pm clear before every test), so this run proves nothing about data surviving an upgrade.') -ForegroundColor Yellow
        if (Test-Path "$Root\apps\$App\upgrade.py") {
            Write-Host "To check that data survives, use: scripts\upgrade_check.ps1 -App $App" -ForegroundColor Yellow
        } else {
            Write-Host "App '$App' has no persistence check (no apps\$App\upgrade.py)." -ForegroundColor Yellow
        }
    }

    $serial = & "$PSScriptRoot\start_emulator.ps1" -ShowWindow:$ShowWindow | Select-Object -Last 1
    Write-Host "Emulator: $serial"
    $adb = "$env:ANDROID_HOME\platform-tools\adb.exe"
    $installed = Invoke-Mda (@('mda.apk', 'install') + $apkArgs + "--serial=$serial" + "--mode=$InstallMode") | ConvertFrom-Json
    Write-Host "Installed: $($installed.build) sha256 $($installed.sha256) (mode $InstallMode)"

    $ErrorActionPreference = 'Continue'
    Stop-MdaApps $adb $serial

    $runId = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffffffZ') + '-replay'
    $env:MDA_RUN_DIR = "$Root\evidence\runs\$runId"
    New-Item -ItemType Directory -Force $env:MDA_RUN_DIR -ErrorAction Stop | Out-Null
    $env:MDA_SERIAL = $serial
    $env:MDA_APPIUM = "http://127.0.0.1:$AppiumPort"
    $env:MDA_APK = $installed.path
    $env:MDA_APK_SHA256 = $installed.sha256
    $env:MDA_INSTALL_MODE = $InstallMode
    $env:MDA_SELECTION = [string]$planJson

    $env:MDA_AI = $null
    $env:MDA_AI_PROVIDER = $null
    $env:MDA_AI_MODEL = $null
    if ($AI) {
        $env:MDA_AI = '1'
        if ($Provider) { $env:MDA_AI_PROVIDER = $Provider.ToLowerInvariant() }
        if ($Model) { $env:MDA_AI_MODEL = $Model }
    }

    $appium = Start-MdaAppium $AppiumPort "$env:MDA_RUN_DIR\appium.log"

    $pytestArgs = @("$PSScriptRoot\pytest_main.py") + @($plan.nodeids | ForEach-Object { "$Root\$_" }) +
                  @('--rootdir', $Root, '-v', '-p', 'no:cacheprovider', "--junitxml=$env:MDA_RUN_DIR\junit.xml", '--tb=short')
    if ($FaultLocator) {
        $env:MDA_FAULT_LOCATOR = $FaultLocator.Trim()
        $pytestArgs += @('-p', 'scripts.locator_fault')
    } else {
        $pytestArgs += @('-p', 'no:scripts.locator_fault')
    }
    & $python @pytestArgs | Tee-Object -FilePath "$env:MDA_RUN_DIR\pytest.log"
    $pytestExit = $LASTEXITCODE
    $env:MDA_FAULT_LOCATOR = $null
    # One read of the summary gives both the exit code and the counts of the RESULT line.
    $verdict = Get-MdaVerdict $pytestExit "$env:MDA_RUN_DIR\summary.json" $python $plan.case_ids
    $code = $verdict.Code
    $line = $verdict.Line
    Write-Host "Run evidence: $env:MDA_RUN_DIR"
    # The report quotes this file instead of judging the run a second time.
    Set-Content -LiteralPath "$env:MDA_RUN_DIR\result.txt" -Value $line -Encoding UTF8 -ErrorAction Stop
    if (Test-Path "$env:MDA_RUN_DIR\summary.json") {
        & $python "$PSScriptRoot\learn.py" --run $env:MDA_RUN_DIR
        if ($LASTEXITCODE -ne 0) {
            Write-Host "ANALYSIS INCOMPLETE: learn.py exited $LASTEXITCODE. The test verdicts above still stand." -ForegroundColor Yellow
            Write-Host 'Do not read evidence\report.md, if there is one, as the report of this run.' -ForegroundColor Yellow
        }
    } else {
        Write-Host "ANALYSIS SKIPPED: the run produced no summary.json" -ForegroundColor Yellow
        Write-Host 'This run wrote no report: any evidence\report.md is from an earlier run.' -ForegroundColor Yellow
    }
}
catch {
    Write-Host "SETUP FAILED: $($_.Exception.Message)" -ForegroundColor Red
    if ($code -ne 2) { $code = 2; $line = $null }  # the earlier line would no longer agree
}
finally {
    $env:MDA_FAULT_LOCATOR = $previousFaultLocator
    # Cleanup never changes the verdict: Appium can exit between the check and the stop.
    try { if ($appium -and -not $appium.HasExited) { Stop-Process -Id $appium.Id -Force -ErrorAction Stop } }
    catch { Write-Host "WARNING: could not stop Appium: $($_.Exception.Message)" -ForegroundColor Yellow }
}
if (-not $line) { $line = "RESULT: NOT VERIFIED (exit $code): no test verdict, nothing is verified" }
Write-Host $line
exit $code
