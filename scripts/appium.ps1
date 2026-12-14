# Dot-source. Starts this project's Appium on a free port and returns its process; the caller stops it.
function Start-MdaAppium([int]$Port, [string]$LogFile) {
    if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
        throw "Port $Port is already in use. Pass -AppiumPort <free port>."
    }
    $main = "$Root\.tools\appium\node_modules\appium\index.js"
    $process = Start-Process node -PassThru -WindowStyle Hidden -ArgumentList @(
        "`"$main`"", '--address', '127.0.0.1', '--port', $Port, '--log', "`"$LogFile`"", '--log-no-colors')
    $deadline = (Get-Date).AddSeconds(90)
    while ($true) {
        try { Invoke-RestMethod "http://127.0.0.1:$Port/status" -TimeoutSec 3 | Out-Null; return $process }
        catch {
            if ((Get-Date) -gt $deadline) {
                if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force }
                throw 'Appium did not start'
            }
            Start-Sleep -Milliseconds 700
        }
    }
}

# A crash dialog left by an earlier suite covers whatever app starts next.
# force-stop closes it and keeps app data. Only the runner's own test apps are touched.
function Stop-MdaApps([string]$Adb, [string]$Serial) {
    foreach ($file in Get-ChildItem "$Root\apps\*\app.json") {
        $package = (Get-Content $file -Raw -Encoding UTF8 | ConvertFrom-Json).package
        & $Adb -s $Serial shell am force-stop $package | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not stop $package on $Serial (adb exit $LASTEXITCODE)" }
    }
}
