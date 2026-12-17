# Assisted onboarding: a blank profile from an APK, optional AI discovery, a review file, export of approved cases.
#   powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\onboard.ps1
#   ... -App myapp -Apk D:\apks\my.apk                  new profile + review file (no AI, nothing discovered)
#   ... -App myapp -Charter "..." [-Rules r.txt] [-Data d.txt] -AI [-Provider openai|anthropic] [-Model <id>]
#                                                       AI discovery on the emulator; proposals go to the review file
#   ... -App myapp -FromRun <run-id> -AI [-Provider ..] [-Model ..]
#                                                       draft cases again from an earlier discovery (no emulator,
#                                                       one model request; without -AI only drafts already made)
#   ... -App myapp -Export                              approved cases -> apps\myapp\tests (no emulator)
# Then: scripts\run_tests.ps1 -App myapp -Case <ID>      replay with AI off.
# Exit code: 0 done (a discovery that stopped early still keeps its evidence), 2 setup or infrastructure error,
#            or case drafting failed / Hermes unavailable (the output prints the retry command).
param([string]$App, [string]$Apk, [string]$Charter, [string[]]$Rules, [string]$Data, [switch]$AI,
      [string]$Provider, [string]$Model, [string]$FromRun, [switch]$Export, [string[]]$ExportCase, [switch]$ShowWindow, [string]$AppiumPort)
$ErrorActionPreference = 'Stop'
if ($args.Count) {
    Write-Host "SETUP FAILED: unknown argument(s): $($args -join ' ')" -ForegroundColor Red
    exit 2
}
$appium = $null
$code = 2

function Invoke-Mda([string[]]$Arguments, [switch]$Outcome) {
    # -Outcome: the Python side printed what happened and why; return its exit code instead of throwing.
    $ErrorActionPreference = 'Continue'
    & $python -m @Arguments 2>&1 | ForEach-Object { Write-Host $_ }
    if ($Outcome) { return $LASTEXITCODE }
    if ($LASTEXITCODE -ne 0) { throw "$($Arguments[0]) stopped (see above)" }
}

function Resolve-Input([string]$Path, [string]$Name) {
    if (-not $Path.Trim()) { throw "-$Name is empty" }
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
    if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { throw "-$Name file not found: $full" }
    return $full
}

try {
    if (-not $App -or -not $App.Trim()) { throw '-App is required, for example -App myapp' }
    if (-not $AI -and ($PSBoundParameters.ContainsKey('Provider') -or $PSBoundParameters.ContainsKey('Model'))) {
        throw '-Provider and -Model require -AI'
    }
    if ($PSBoundParameters.ContainsKey('Provider') -and $Provider -notin 'openai', 'anthropic') {
        throw '-Provider must be openai or anthropic'
    }
    $fromSavedRun = $PSBoundParameters.ContainsKey('FromRun')
    $importInputs = $PSBoundParameters.ContainsKey('Apk') -or $PSBoundParameters.ContainsKey('Charter') -or
                    $PSBoundParameters.ContainsKey('Rules') -or $PSBoundParameters.ContainsKey('Data')
    $deviceOptions = $PSBoundParameters.ContainsKey('ShowWindow') -or $PSBoundParameters.ContainsKey('AppiumPort')
    if ($fromSavedRun) {
        if (-not $FromRun.Trim()) { throw '-FromRun is empty: give the run ID printed by the discovery' }
        if ($importInputs -or $Export -or $deviceOptions) {
            throw '-FromRun only takes -App, -AI, -Provider and -Model: the run already holds charter, rules and steps'
        }
    }
    if ($Export -and ($AI -or $importInputs -or $deviceOptions)) {
        throw '-Export only takes -App: run discovery and export as two commands'
    }
    if (-not $fromSavedRun -and $AI -and (-not $Charter -or -not $Charter.Trim())) {
        throw '-AI needs -Charter "<what to explore>"'
    }
    if (-not $AI -and ($PSBoundParameters.ContainsKey('Charter') -or $deviceOptions)) {
        throw '-Charter, -ShowWindow and -AppiumPort require discovery with -AI'
    }
    $port = 0
    if ($PSBoundParameters.ContainsKey('AppiumPort') -and
        (-not [int]::TryParse($AppiumPort, [ref]$port) -or $port -lt 1 -or $port -gt 65535)) {
        throw "-AppiumPort '$AppiumPort' is not a port number"
    }
    . "$PSScriptRoot\env.ps1"
    . "$PSScriptRoot\appium.ps1"
    $python = "$Root\.venv\Scripts\python.exe"
    $env:PYTHONPATH = $Root
    if (-not (Test-Path $python)) { throw "Missing $python. Run scripts\setup.ps1 first." }

    $outcome = 0
    if ($Export) {
        $exportArgs = @('mda.onboard', 'export', "--app=$App")
        foreach ($id in $ExportCase) { $exportArgs += "--export-case=$id" }
        Invoke-Mda $exportArgs
    } elseif ($fromSavedRun) {
        $retry = @('mda.onboard', 'retry', "--app=$App", "--run=$($FromRun.Trim())")
        if ($Provider) { $retry += "--provider=$($Provider.ToLowerInvariant())" }
        if ($Model) { $retry += "--model=$Model" }
        if ($AI) { $retry += '--ai' }
        $outcome = Invoke-Mda $retry -Outcome
    } else {

        # Everything that can be rejected is checked before the emulator starts.
        $prep = @('mda.onboard', 'prepare', "--app=$App")
        $resolvedApk = $null
        if ($PSBoundParameters.ContainsKey('Apk')) {
            $resolvedApk = Resolve-Input $Apk 'Apk'
            $prep += "--apk=$resolvedApk"
        }
        if ($PSBoundParameters.ContainsKey('Data')) { $prep += "--data=$(Resolve-Input $Data 'Data')" }
        foreach ($file in $Rules) { $prep += "--rules=$(Resolve-Input $file 'Rules')" }
        Invoke-Mda $prep

        if (-not $AI) {
            Invoke-Mda @('mda.onboard', 'review', "--app=$App")
        } else {
            $config = Get-Content "$Root\apps\$App\app.json" -Raw -Encoding UTF8 | ConvertFrom-Json
            if (-not $port) { $port = $config.appium_port }
            if (-not (Test-Path "$Root\.tools\appium\node_modules\appium\index.js")) { throw 'Appium is missing. Run scripts\setup.ps1 first.' }
            if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
                throw "Port $port is already in use. Pass -AppiumPort <free port>."
            }
            Write-Host "Discovery reinstalls $($config.package) on the test emulator: its app data there is erased." -ForegroundColor Yellow
            $serial = & "$PSScriptRoot\start_emulator.ps1" -ShowWindow:$ShowWindow | Select-Object -Last 1
            Write-Host "Emulator: $serial"
            $apkArgs = @("--app=$App", "--serial=$serial", '--mode=fresh')
            if ($resolvedApk) { $apkArgs += "--apk=$resolvedApk" }
            $ErrorActionPreference = 'Continue'
            $installed = & $python -m mda.apk install @apkArgs
            if ($LASTEXITCODE -ne 0) { throw 'APK install failed (see above)' }
            $ErrorActionPreference = 'Stop'
            Write-Host "Installed: $(($installed | ConvertFrom-Json).build)"

            $log = "$Root\.cache\onboard-appium-$App.log"
            $appium = Start-MdaAppium $port $log
            $env:MDA_SERIAL = $serial
            $env:MDA_APPIUM = "http://127.0.0.1:$port"
            $discover = @('mda.onboard', 'discover', "--app=$App", "--charter=$Charter", '--ai')
            if ($Provider) { $discover += "--provider=$($Provider.ToLowerInvariant())" }
            if ($Model) { $discover += "--model=$Model" }
            $outcome = Invoke-Mda $discover -Outcome
        }
    }
    $code = $outcome
}
catch {
    Write-Host "SETUP FAILED: $($_.Exception.Message)" -ForegroundColor Red
    $code = 2
}
finally {
    try { if ($appium -and -not $appium.HasExited) { Stop-Process -Id $appium.Id -Force -ErrorAction Stop } }
    catch { Write-Host "WARNING: could not stop Appium: $($_.Exception.Message)" -ForegroundColor Yellow }
}
exit $code
