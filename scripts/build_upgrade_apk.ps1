# Builds the second banking version used by the upgrade check: same source and patch as the pinned 1.0 (1),
# same local debug key, only versionCode/versionName changed. Works on a copy; _ref is not edited.
# Needs the banking toolchain described in docs/BANKING.md.  Output: apk\banking\bank-app-demo-1.1-2.apk
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\env.ps1"
$source = Join-Path $Root '_ref\BankAppDemo'
$gradle = Join-Path $Root '.tools\banking-gradle\gradle-8.7\bin\gradle.bat'
foreach ($f in $source, $gradle) { if (-not (Test-Path $f)) { throw "Missing $f (see docs/BANKING.md)" } }
$work = Join-Path $Root '.cache\banking-1.1'
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force $work | Out-Null
Get-ChildItem $source -Force | Where-Object { $_.Name -notin '.git', '.gradle', '.idea' } |
    Copy-Item -Destination $work -Recurse -Force
if (Test-Path "$work\app\build") { Remove-Item -Recurse -Force "$work\app\build" }
$file = "$work\app\build.gradle"
$bumped = (Get-Content $file -Raw) -replace 'versionCode\s+1\b', 'versionCode 2' -replace 'versionName\s+"1\.0"', 'versionName "1.1"'
if ($bumped -notmatch 'versionCode 2' -or $bumped -notmatch 'versionName "1\.1"') { throw "Unexpected version lines in $file" }
[IO.File]::WriteAllText($file, $bumped)
$env:GRADLE_USER_HOME = Join-Path $Root '.tools\banking-gradle\cache'
$env:JAVA_TOOL_OPTIONS = "-Duser.home=$Root\.tools\banking-gradle"
$ErrorActionPreference = 'Continue'
& $gradle -p $work --console=plain --no-daemon '-Pandroid.nonFinalResIds=false' :app:assembleDebug
if ($LASTEXITCODE -ne 0) { throw 'Gradle build failed' }
$out = Join-Path $Root 'apk\banking\bank-app-demo-1.1-2.apk'
Copy-Item "$work\app\build\outputs\apk\debug\app-debug.apk" $out -Force
Write-Host "Built $out sha256 $((Get-FileHash $out -Algorithm SHA256).Hash.ToLower())"
