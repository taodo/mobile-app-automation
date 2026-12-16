# Ensures the dedicated test emulator (AVD mda_api33) is booted and prints its serial on the last line.
# Only ever returns an emulator whose AVD name matches, so other devices are never touched.
param([string]$Avd = 'mda_api33', [int]$Port = 5580, [switch]$ShowWindow)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
$adb = "$env:ANDROID_HOME\platform-tools\adb.exe"
$serial = "emulator-$Port"
$launcher = $null

# adb writes daemon notices to stderr; do not let them abort the script.
$ErrorActionPreference = 'Continue'
function Get-AdbValue([string[]]$a) { (& $adb @a 2>$null | Out-String).Trim() }

& $adb start-server 2>$null | Out-Null
if ((Get-AdbValue 'devices') -notmatch "(?m)^$serial\s") {
    # Keep userdata inside the AVD directory on D: instead of a temp partition.
    $cfg = "$env:ANDROID_AVD_HOME\$Avd.avd\config.ini"
    if (-not (Test-Path $cfg)) { throw "AVD '$Avd' not found at $cfg. Run scripts\setup.ps1 first." }
    (Get-Content $cfg) -notmatch '^disk\.dataPartition\.path' | Set-Content $cfg -Encoding ascii
    $logs = Join-Path $Root 'evidence\logs'
    New-Item -ItemType Directory -Force $logs | Out-Null
    $emuArgs = @('-avd', $Avd, '-port', $Port, '-no-audio', '-no-boot-anim', '-no-snapshot', '-gpu', 'swiftshader_indirect')
    if (-not $ShowWindow) { $emuArgs += '-no-window' }
    # Launch through cmd without -Redirect*/-NoNewWindow so the emulator does not inherit this script's
    # output handles; otherwise a caller capturing the output would hang until the emulator exits.
    $line = "`"`"$env:ANDROID_HOME\emulator\emulator.exe`" $($emuArgs -join ' ') > `"$logs\emulator.log`" 2>&1`""
    $launcher = Start-Process cmd.exe -PassThru -ArgumentList '/d', '/s', '/c', $line -WindowStyle Hidden
}

$deadline = (Get-Date).AddMinutes(6)
while ((Get-AdbValue '-s', $serial, 'shell', 'getprop', 'sys.boot_completed') -ne '1') {
    if ((Get-Date) -gt $deadline) { throw "Emulator $serial did not boot in 6 minutes. See evidence\logs\emulator.log" }
    Start-Sleep -Seconds 3
}
$name = ((Get-AdbValue '-s', $serial, 'emu', 'avd', 'name') -split "`r?`n")[0]
if ($name -ne $Avd) { throw "$serial is running AVD '$name', expected '$Avd'." }
if ($ShowWindow -and $launcher) {
    try {
        & "$PSScriptRoot\ensure_emulator_window.ps1" -LauncherPid $launcher.Id -WindowTitle "Android Emulator - ${Avd}:$Port"
    } catch {
        Write-Warning "Could not position the emulator window: $_"
    }
}
foreach ($k in 'window_animation_scale', 'transition_animation_scale', 'animator_duration_scale') {
    & $adb -s $serial shell settings put global $k 0 | Out-Null
}
Write-Output $serial
