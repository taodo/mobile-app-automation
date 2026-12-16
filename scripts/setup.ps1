# -PythonOnly is sufficient for offline pytest and case listings.
param([switch]$PythonOnly, [switch]$UseExistingToolchain)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
$ProgressPreference = 'SilentlyContinue'

$python = "$Root\.venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $basePython = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $basePython) { throw 'Install Python 3.12+ and add python.exe to PATH.' }
    & $basePython.Source -c 'import sys; sys.exit(sys.version_info < (3, 12))'
    if ($LASTEXITCODE -ne 0) { throw 'Setup needs Python 3.12+ on PATH.' }
    & $basePython.Source -m venv "$Root\.venv"
    if ($LASTEXITCODE -ne 0) { throw 'Python could not create .venv.' }
}
& $python -c 'import sys; sys.exit(sys.version_info < (3, 12))'
if ($LASTEXITCODE -ne 0) { throw '.venv needs Python 3.12+. Recreate it with a supported Python.' }
& $python -m pip install --disable-pip-version-check -q -r "$Root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw '.venv has incompatible dependencies.' }
if ($PythonOnly) {
    Write-Host 'Python setup complete. To list cases, run scripts\run_tests.ps1 -ListCases.'
    return
}

if (-not (Get-Command node.exe -CommandType Application -ErrorAction SilentlyContinue) -or
    -not (Get-Command npm.cmd -CommandType Application -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js with npm and add both to PATH.'
}
$node = [version]((& node.exe --version).TrimStart('v').Split('-')[0])
$npm = [version]((& npm.cmd --version).Split('-')[0])
if ((($node.Major -ne 22 -or $node -lt [version]'22.22.2') -and
     ($node.Major -ne 24 -or $node -lt [version]'24.15.0') -and $node.Major -lt 26) -or $npm.Major -lt 10) {
    throw 'Appium needs Node 22.22.2+ on 22.x, 24.15.0+ on 24.x, or 26+ and npm 10+.'
}

& "$PSScriptRoot\setup_toolchain.ps1" -UseExistingToolchain:$UseExistingToolchain
$avd = Join-Path $env:ANDROID_AVD_HOME 'mda_api33.ini'
if (-not (Test-Path -LiteralPath $avd -PathType Leaf)) {
    if ($UseExistingToolchain) { throw "Existing AVD not found: $avd" }
    New-Item -ItemType Directory -Force -Path $env:ANDROID_AVD_HOME | Out-Null
    $avdArgs = @('create', 'avd', '-n', 'mda_api33', '-k', 'system-images;android-33;google_apis;x86_64',
                 '-d', 'pixel_5', '-p', "$env:ANDROID_AVD_HOME\mda_api33.avd")
    'no' | & "$env:ANDROID_HOME\cmdline-tools\latest\bin\avdmanager.bat" @avdArgs
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $avd -PathType Leaf)) { throw 'AVD creation failed.' }
}

$appium = "$Root\.tools\appium"
if (-not (Test-Path "$appium\node_modules\appium\index.js")) {
    New-Item -ItemType Directory -Force $appium | Out-Null
    npm.cmd install --prefix $appium --save-exact appium@4.1.0 --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw 'Appium install failed' }
}
if (-not (Test-Path "$env:APPIUM_HOME\node_modules\appium-uiautomator2-driver\package.json")) {
    & "$appium\node_modules\.bin\appium.cmd" driver install uiautomator2@10.8.5
    if ($LASTEXITCODE -ne 0) { throw 'UiAutomator2 driver install failed' }
}

# Verify a download before publishing it at the pinned path. Profiles without a URL supply their own APK.
foreach ($file in Get-ChildItem "$Root\apps\*\app.json") {
    $config = Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $config.apk_url) { continue }
    $apk = Join-Path $Root $config.apk
    if (Test-Path -LiteralPath $apk -PathType Leaf) {
        if ((Get-FileHash -LiteralPath $apk -Algorithm SHA256).Hash -ne $config.apk_sha256) {
            throw "Default APK SHA-256 mismatch: $apk. Move it aside and rerun setup to fetch the pinned build."
        }
        continue
    }
    $download = Join-Path $env:TEMP "$([guid]::NewGuid()).apk"
    try {
        Invoke-WebRequest $config.apk_url -OutFile $download -UseBasicParsing
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $config.apk_sha256) {
            throw "Downloaded APK SHA-256 mismatch for $($config.app_id)."
        }
        New-Item -ItemType Directory -Force -Path (Split-Path $apk) | Out-Null
        Move-Item -LiteralPath $download -Destination $apk
    } finally {
        if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
    }
}
Write-Host 'Setup complete. Run: powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -Case SAUCE-001'
