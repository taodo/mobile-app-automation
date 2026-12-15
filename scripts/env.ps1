# Session-scoped environment. Dot-source from project scripts:  . "$PSScriptRoot\env.ps1"
# Everything that grows (SDK, AVD, caches, temp, Appium home) stays on D:.
$Root = Split-Path $PSScriptRoot -Parent

$env:JAVA_HOME           = if ($env:MDA_JAVA_HOME) { $env:MDA_JAVA_HOME } else { Join-Path $Root '.tools\jdk' }
$env:ANDROID_HOME        = if ($env:MDA_ANDROID_HOME) { $env:MDA_ANDROID_HOME } else { 'D:\Android\Sdk' }
$env:ANDROID_SDK_ROOT    = $env:ANDROID_HOME
$env:ANDROID_AVD_HOME    = if ($env:MDA_AVD_HOME) { $env:MDA_AVD_HOME } else { 'D:\Android\AVD' }
$env:ANDROID_USER_HOME   = Join-Path $Root '.android'
$env:APPIUM_HOME         = Join-Path $Root '.appium'
$env:npm_config_cache    = Join-Path $Root '.cache\npm'
$env:PIP_CACHE_DIR       = Join-Path $Root '.cache\pip'
$env:GRADLE_USER_HOME    = Join-Path $Root '.cache\gradle'
$env:TEMP                = Join-Path $Root '.cache\tmp'
$env:TMP                 = $env:TEMP

foreach ($d in $env:ANDROID_USER_HOME, $env:APPIUM_HOME, $env:npm_config_cache, $env:PIP_CACHE_DIR, $env:TEMP) {
    if (-not (Test-Path $d)) { New-Item -ItemType Directory -Force $d | Out-Null }
}

$env:PATH = @(
    "$env:JAVA_HOME\bin",
    "$env:ANDROID_HOME\platform-tools",
    "$env:ANDROID_HOME\emulator",
    "$env:ANDROID_HOME\cmdline-tools\latest\bin",
    (Join-Path $Root '.tools\appium\node_modules\.bin'),
    $env:PATH
) -join ';'
