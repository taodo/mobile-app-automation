# One-time setup on a fresh checkout. Safe to re-run: existing pieces are kept.
# Needs on PATH: Python 3.12+, Node ^22.22.2 or ^24.15 (with npm). JDK and Android SDK are downloaded to D:.
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
$ProgressPreference = 'SilentlyContinue'

& "$PSScriptRoot\setup_toolchain.ps1"

$appium = "$Root\.tools\appium"
if (-not (Test-Path "$appium\node_modules\appium\index.js")) {
    New-Item -ItemType Directory -Force $appium | Out-Null
    npm.cmd install --prefix $appium appium@4.1.0 --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Appium install failed' }
}
if (-not (Test-Path "$env:APPIUM_HOME\node_modules\appium-uiautomator2-driver")) {
    & "$appium\node_modules\.bin\appium.cmd" driver install uiautomator2@10.8.5
    if ($LASTEXITCODE -ne 0) { throw 'UiAutomator2 driver install failed' }
}

if (-not (Test-Path "$Root\.venv\Scripts\python.exe")) { python -m venv "$Root\.venv" }
& "$Root\.venv\Scripts\python.exe" -m pip install -q -r "$Root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

# Reference APKs: every app profile that names a download. Other apps place their APK where app.json says.
foreach ($file in Get-ChildItem "$Root\apps\*\app.json") {
    $config = Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json
    $apk = Join-Path $Root $config.apk
    if ($config.apk_url -and -not (Test-Path $apk)) {
        New-Item -ItemType Directory -Force (Split-Path $apk) | Out-Null
        Invoke-WebRequest $config.apk_url -OutFile $apk -UseBasicParsing
    }
}

if (-not (Test-Path "$env:ANDROID_AVD_HOME\mda_api33.ini")) {
    cmd /c "echo no| `"$env:ANDROID_HOME\cmdline-tools\latest\bin\avdmanager.bat`" create avd -n mda_api33 -k `"system-images;android-33;google_apis;x86_64`" -d pixel_5 -p `"$env:ANDROID_AVD_HOME\mda_api33.avd`""
    if (-not (Test-Path "$env:ANDROID_AVD_HOME\mda_api33.ini")) { throw 'AVD creation failed' }
}
& "$env:ANDROID_HOME\emulator\emulator.exe" -accel-check
Write-Host 'Setup complete. Run: powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1'
