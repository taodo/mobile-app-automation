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
