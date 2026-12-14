# Dot-source. pytest's exit code and summary.json -> runner exit code (0 pass, 1 test failures, 2 setup).
function Get-MdaExitCode([int]$PytestExit, [string]$SummaryFile) {
    # pytest: 0 pass, 1 test failures or errors; anything else (collection, usage, no tests) is a setup problem.
    if ($PytestExit -notin 0, 1) { return 2 }
    # Nothing but errors means no test gave a verdict: report that as a setup failure, not a test failure.
    if ($PytestExit -eq 1 -and (Test-Path $SummaryFile)) {
        $statuses = @((Get-Content $SummaryFile -Raw -Encoding UTF8 | ConvertFrom-Json) | ForEach-Object { $_.status })
        if (-not ($statuses -contains 'PASS' -or $statuses -contains 'FAIL_PRODUCT')) { return 2 }
    }
    return $PytestExit
}
