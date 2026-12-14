# M1 closure report

Nothing committed. No emulator run. `evidence/`, `memory/`, `CORE_VISION.md`, `mda/` untouched.

## Changed files

| File | Why |
| --- | --- |
| `scripts/run_tests.ps1` | Upgrade warning before the emulator and install; final `RESULT:` line; header exit codes; an error after a 0 verdict now gives 2 |
| `scripts/exit_code.ps1` | New 0/1/2 contract; `Get-MdaResultLine` |
| `scripts/upgrade_check.py`, `.ps1` | Warn (output and header) that the fresh install erases the demo app's data |
| `scripts/learn.py` | Empty result list no longer prints "no errors in this run" |
| `README.md`, `docs/HANDOVER_M1.md`, `ONBOARDING.md`, `UAT_M1_VI.md`, `UPGRADE_PAIR.md` | Wording: upgrade regression erases data; exit codes |
| `tests_offline/test_run_result.py` (new) | Real `run_tests.ps1`, `exit_code.ps1`, `learn.py` with stubbed device and pytest; upgrade_check ordering |
| `tests_offline/test_verdicts.py` | Two old assertions expected 0 and 1 for a missing summary; the new contract requires 2 |

## Results

- `pytest tests_offline hermes\tests qa_tools\tests`: **152 passed** (126 before).
- Persistence ordering confirmed from code (`upgrade_check.py`: fresh install, seed, upgrade install, verify; no reset) and by test.

## Fail-before (old `Get-MdaExitCode`)

| pytest exit, summary | Old | New |
| --- | --- | --- |
| 0, all SKIPPED | 0 | 2 |
| 0, `[]` | 0 | 2 |
| 0, missing | 0 | 2 |
| 1, missing | 1 | 2 |
| 0, ERROR_INCONCLUSIVE | 0 | 2 |

New tests run against the old exit code logic (new result-line helper kept), filtered to
`all_skipped / missing_summary / empty_results / all_pass`: 5 failed, 1 passed (`all_pass`).

## Learner

- All skipped: report shows `0 PASS, 0 FAIL, ... SKIPPED`; left unchanged.
- Empty list: had a "no test ran" banner but also "no errors in this run"; fixed.
- Missing summary: the runner skips the learner (`ANALYSIS SKIPPED`). `evidence/report.md` still holds the previous
  run's report.

## Open questions

1. Owner: `[PASS, ERROR_INCONCLUSIVE]` is exit 1 when pytest exits 1 (kept, existing test), 2 when pytest exits 0.
   Should the first also be 2?
2. An unknown status beside a PASS gives 2 (treated as an invalid summary). Confirm.

## Follow-up: independent verification findings (M1-task-closure-verification.md)

Nothing committed, no emulator run, `evidence/` and `memory/` only read.

| Finding | Fix |
| --- | --- |
| 1, 2 | New `scripts/summary_check.py`, used by the runner (through `exit_code.ps1`) and the learner: top-level list; object rows with non-empty string `test` and known `status`; no duplicate keys (also not differing in case), duplicate test names, or NaN/Infinity. Invalid gives 2 |
| 3 | `run_tests.ps1` has no script-level `param` block: parameters belong to `Invoke-MdaRun`, so binding errors are caught. Unknown argument, bad or out-of-range `-AppiumPort`, missing value and repeated parameter give 2 with one `RESULT:` line. Listing unchanged |
| 4 | The learner skips an invalid older run with a warning in the report; both read UTF-8 with or without BOM |
| 5 | Exit code and `RESULT:` line come from one read, before the learner runs |
| 6 | Skipped or incomplete analysis says on the console that `evidence\report.md` still describes an earlier run |

- Offline suite: **179 passed** (152 before). New cases are built from the reviewer's reproductions.
- Read-only check of `evidence/runs`: 63 run folders, 56 have `summary.json`, **56 of 56 valid**.
- Real script, paths that stop before the emulator: listing exit 0; bad port, unknown flag, unknown case exit 2.

Behaviour changes to note:

- An invalid summary that also names a product failure (for example `FAIL_PRODUCT` beside an unknown status) is now
  2, not 1: not reported as success, and not trusted as a verdict. This replaces open question 2 above.
- `run_tests.ps1` is mostly re-indented into the function; review with `git diff -w`.
- `-Switch:$value` pairs are re-joined before splatting (Windows PowerShell 5.1 would otherwise split them).
- Open question 1 (PASS plus ERROR_INCONCLUSIVE with pytest exit 1 stays 1) is unchanged.

## Second follow-up: Lead decisions on the re-verification

Nothing committed, no emulator run, `evidence/` and `memory/` only read. This section replaces the earlier notes on
`Invoke-MdaRun`, `-Switch:value` re-joining and `git diff -w`.

| Finding | Fix |
| --- | --- |
| 1, 3 | `Invoke-MdaRun`, splatting and re-joining removed; the script-level `param` block is back. Only change: `-AppiumPort` is a string checked in the script (bad or out of range: 2 plus `RESULT:`). Unknown arguments also print `RESULT:` |
| 2 | A summary with a string that cannot be encoded as UTF-8 (lone surrogate anywhere) is invalid |
| 4 | Appium stop uses `-ErrorAction Stop` inside `try`; a failure is a warning, never changes the exit code or drops `RESULT:` |
| 5 | `Get-MdaVerdict` / `Get-MdaExitCode` take the caller's interpreter; no `.venv` fallback; tests pass `sys.executable` |
| 6 | Skipped: "This run wrote no report: any evidence\report.md is from an earlier run." Incomplete: "Do not read evidence\report.md, if there is one, as the report of this run." |

PowerShell's own binding errors (repeated parameter, missing value) happen before the script starts and stay
PowerShell's behaviour: no `RESULT:` line, and PowerShell chooses the exit code (not the 0/1/2 contract). Documented in
`README.md` and the script header; not worked around.

- `scripts/run_tests.ps1` against HEAD: 42 insertions, 6 deletions.
- Offline suite: **189 passed**. Clean copy without `.venv`, `evidence/`, `memory/`, `apk/`: **186 passed, 3 skipped**
  (no Java for apksigner; banking evidence absent).
- `evidence/runs`: 56 of 56 `summary.json` still valid.
- Real script, before the emulator: listing 0; bad port and unknown flag 2 with `RESULT:`.
