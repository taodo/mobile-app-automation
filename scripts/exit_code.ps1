# Dot-source. pytest's exit code and summary.json -> runner exit code and RESULT line, from one read of the file.
# 0 successful meaningful execution, 1 product test failure, 2 setup, infrastructure or inconclusive.
# The rules and the strict summary validation are in summary_check.py, which the learner uses too.
# $Python: the interpreter the caller already uses. $Planned: case IDs the runner set out to run.
function Get-MdaVerdict([int]$PytestExit, [string]$SummaryFile, [string]$Python, [string[]]$Planned) {
    $ErrorActionPreference = 'Continue'
    # As JSON in the environment: a case ID may hold commas or quotes.
    $previousPlan = $env:MDA_PLANNED
    try {
        $env:MDA_PLANNED = if ($PSBoundParameters.ContainsKey('Planned')) {
            ConvertTo-Json -Compress -InputObject @($Planned | Where-Object { $_ })
        }
        $out = @(& $Python "$PSScriptRoot\summary_check.py" $PytestExit $SummaryFile)
        $checkExit = $LASTEXITCODE
    } finally {
        $env:MDA_PLANNED = $previousPlan
    }
    if ($checkExit -ne 0 -or $out.Count -ne 2 -or $out[0] -notmatch '^[012]$') {
        return @{ Code = 2; Line = 'RESULT: NOT VERIFIED (exit 2): summary.json could not be checked' }
    }
    return @{ Code = [int]$out[0]; Line = $out[1] }
}

function Get-MdaExitCode([int]$PytestExit, [string]$SummaryFile, [string]$Python) {
    return (Get-MdaVerdict $PytestExit $SummaryFile $Python).Code
}
