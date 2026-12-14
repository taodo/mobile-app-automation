# One-time setup of portable JDK + Android SDK on D:. Safe to re-run (skips what exists).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot\env.ps1"
$dl = Join-Path $Root '.cache\downloads'
New-Item -ItemType Directory -Force $dl, "$Root\.tools", $env:ANDROID_HOME | Out-Null

function Expand-Fresh($zip, $name) {
    $dest = Join-Path $Root ".cache\extract\$name"
    if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
    New-Item -ItemType Directory -Force $dest | Out-Null
    tar.exe -xf $zip -C $dest
    if ($LASTEXITCODE -ne 0) { throw "extract failed: $zip" }
    return $dest
}

if (-not (Test-Path "$env:JAVA_HOME\bin\java.exe")) {
    $meta = (Invoke-RestMethod 'https://api.adoptium.net/v3/assets/latest/17/hotspot?architecture=x64&image_type=jdk&os=windows')[0].binary.package
    $zip = Join-Path $dl $meta.name
    Invoke-WebRequest $meta.link -OutFile $zip -UseBasicParsing
    $hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $meta.checksum) { throw "JDK checksum mismatch" }
    $x = Expand-Fresh $zip 'jdk'
    Move-Item (Get-ChildItem $x -Directory | Select-Object -First 1).FullName $env:JAVA_HOME
}

# Pinned to 19.0: newer releases replace sdkmanager with an 'Android CLI' binary that
# Windows Smart App Control blocks. 19.0 is pure Java and runs on the signed JDK.
$sdkm = "$env:ANDROID_HOME\cmdline-tools\latest\bin\sdkmanager.bat"
if (-not (Test-Path $sdkm)) {
    [xml]$repo = (Invoke-WebRequest 'https://dl.google.com/android/repository/repository2-3.xml' -UseBasicParsing).Content
    $pkg = $repo.'sdk-repository'.remotePackage | Where-Object { $_.path -eq 'cmdline-tools;19.0' } | Select-Object -First 1
    $arc = $pkg.archives.archive | Where-Object { $_.'host-os' -eq 'windows' }
    $zip = Join-Path $dl $arc.complete.url
    Invoke-WebRequest "https://dl.google.com/android/repository/$($arc.complete.url)" -OutFile $zip -UseBasicParsing
    $want = $arc.complete.checksum.'#text'; if (-not $want) { $want = $arc.complete.checksum }
    if ((Get-FileHash $zip -Algorithm SHA1).Hash.ToLower() -ne $want) { throw "cmdline-tools checksum mismatch" }
    $x = Expand-Fresh $zip 'cmdline'
    New-Item -ItemType Directory -Force "$env:ANDROID_HOME\cmdline-tools" | Out-Null
    Move-Item "$x\cmdline-tools" "$env:ANDROID_HOME\cmdline-tools\latest"
}

# Accepts the Android SDK licence terms for the packages below.
$yes = Join-Path $env:TEMP 'yes.txt'
Set-Content $yes (@('y') * 30) -Encoding ascii
cmd /c "`"$sdkm`" --licenses < `"$yes`"" | Select-Object -Last 2
cmd /c "`"$sdkm`" platform-tools emulator `"build-tools;34.0.0`" `"platforms;android-33`" `"system-images;android-33;google_apis;x86_64`" < `"$yes`"" | Select-Object -Last 3
foreach ($f in 'platform-tools\adb.exe', 'emulator\emulator.exe', 'build-tools\34.0.0\aapt2.exe',
               'platforms\android-33\android.jar', 'system-images\android-33\google_apis\x86_64\system.img') {
    if (-not (Test-Path (Join-Path $env:ANDROID_HOME $f))) { throw "SDK package missing after install: $f" }
}
Write-Host "Toolchain ready: JAVA_HOME=$env:JAVA_HOME ANDROID_HOME=$env:ANDROID_HOME"
