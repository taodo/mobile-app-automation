# Portable JDK and the Android SDK components used by the runner.
param([switch]$UseExistingToolchain)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot\env.ps1"

$sdkFiles = @('platform-tools\adb.exe', 'emulator\emulator.exe', 'build-tools\34.0.0\aapt2.exe',
              'platforms\android-33\android.jar', 'system-images\android-33\google_apis\x86_64\system.img')
$missing = @($sdkFiles | Where-Object { -not (Test-Path -LiteralPath (Join-Path $env:ANDROID_HOME $_) -PathType Leaf) })
$hasJava = Test-Path -LiteralPath "$env:JAVA_HOME\bin\java.exe" -PathType Leaf
if ($UseExistingToolchain -and (-not $hasJava -or $missing.Count)) {
    $missingPaths = @($missing | ForEach-Object { Join-Path $env:ANDROID_HOME $_ })
    if (-not $hasJava) { $missingPaths += "$env:JAVA_HOME\bin\java.exe" }
    throw "Existing toolchain is incomplete: $($missingPaths -join ', '). Check MDA_JAVA_HOME and MDA_ANDROID_HOME."
}

function Expand-Package($zip) {
    $dest = Join-Path $env:TEMP ([guid]::NewGuid())
    New-Item -ItemType Directory -Path $dest | Out-Null
    tar.exe -xf $zip -C $dest
    if ($LASTEXITCODE -ne 0) { throw "Extract failed: $zip" }
    return $dest
}

$dl = Join-Path $Root '.cache\downloads'
if (-not $hasJava) {
    if (Test-Path -LiteralPath $env:JAVA_HOME) {
        throw "JDK is incomplete at $env:JAVA_HOME. Move that folder aside or set MDA_JAVA_HOME to an installed JDK."
    }
    $meta = (Invoke-RestMethod 'https://api.adoptium.net/v3/assets/latest/17/hotspot?architecture=x64&image_type=jdk&os=windows')[0].binary.package
    New-Item -ItemType Directory -Force -Path $dl, (Split-Path $env:JAVA_HOME) | Out-Null
    $zip = Join-Path $dl $meta.name
    Invoke-WebRequest $meta.link -OutFile $zip -UseBasicParsing
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $meta.checksum) { throw 'JDK checksum mismatch.' }
    $expanded = Expand-Package $zip
    $jdk = Get-ChildItem -LiteralPath $expanded -Directory | Select-Object -First 1
    Move-Item -LiteralPath $jdk.FullName -Destination $env:JAVA_HOME
}

$sdkm = "$env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat"
$avdm = "$env:ANDROID_HOME\cmdline-tools\latest\bin\avdmanager.bat"
$avd = Join-Path $env:ANDROID_AVD_HOME 'mda_api33.ini'
if (-not $UseExistingToolchain -and ($missing.Count -or -not (Test-Path -LiteralPath $avd))) {
    # 19.0 runs on the signed JDK. Newer Android CLI binaries can be blocked by Windows Smart App Control.
    if (-not (Test-Path -LiteralPath $sdkm) -or -not (Test-Path -LiteralPath $avdm)) {
        if (Test-Path -LiteralPath "$env:ANDROID_HOME\cmdline-tools\latest") {
            throw "Android command-line tools are incomplete in $env:ANDROID_HOME\cmdline-tools\latest. Move that folder aside and rerun setup."
        }
        [xml]$repo = (Invoke-WebRequest 'https://dl.google.com/android/repository/repository2-3.xml' -UseBasicParsing).Content
        $pkg = $repo.'sdk-repository'.remotePackage | Where-Object { $_.path -eq 'cmdline-tools;19.0' } | Select-Object -First 1
        $arc = $pkg.archives.archive | Where-Object { $_.'host-os' -eq 'windows' }
        New-Item -ItemType Directory -Force -Path $dl, "$env:ANDROID_HOME\cmdline-tools" | Out-Null
        $zip = Join-Path $dl $arc.complete.url
        Invoke-WebRequest "https://dl.google.com/android/repository/$($arc.complete.url)" -OutFile $zip -UseBasicParsing
        $want = $arc.complete.checksum.'#text'
        if (-not $want) { $want = $arc.complete.checksum }
        if ((Get-FileHash -LiteralPath $zip -Algorithm SHA1).Hash -ne $want) { throw 'Android command-line tools checksum mismatch.' }
        $expanded = Expand-Package $zip
        Move-Item -LiteralPath "$expanded\cmdline-tools" -Destination "$env:ANDROID_HOME\cmdline-tools\latest"
    }
    if ($missing.Count) {
        Write-Host 'Review and respond to the Android SDK license prompts in this PowerShell window.'
        & $sdkm --licenses
        if ($LASTEXITCODE -ne 0) { throw 'Android SDK license review failed.' }
        & $sdkm 'platform-tools' 'emulator' 'build-tools;34.0.0' 'platforms;android-33' 'system-images;android-33;google_apis;x86_64'
        if ($LASTEXITCODE -ne 0) { throw 'Android SDK package installation failed.' }
        foreach ($file in $missing) {
            if (-not (Test-Path -LiteralPath (Join-Path $env:ANDROID_HOME $file) -PathType Leaf)) {
                throw "SDK package missing after installation: $file"
            }
        }
    }
}
Write-Host "Toolchain ready: JAVA_HOME=$env:JAVA_HOME ANDROID_HOME=$env:ANDROID_HOME"
