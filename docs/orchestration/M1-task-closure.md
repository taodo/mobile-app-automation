# M1 closure: upgrade-mode clarity and no false green

Workspace D:\Project\mobile-app-automation, branch feature/m1-reusable-automation-core (stay on it).
Do not start M2. Do not commit, push, checkout, merge, pull or stash: the Lead commits. Do not edit, delete or
regenerate anything under evidence/ or memory/. Do not run the emulator (the Lead decides). Keep CORE_VISION.md
unchanged. No app-specific logic in shared code (mda/, scripts/). Do not weaken assertions or change expected
business outcomes. New files stay on D:. Run pytest with `-p no:cacheprovider`.

## A. `-InstallMode upgrade` versus test initialisation
The upgrade install keeps app data, then every regression test runs `pm clear` (mda/testing.py app_session).
- run_tests.ps1 must print a clear warning, before the install and before anything can clear data, when
  -InstallMode upgrade starts a regression: the install keeps data, the tests then erase it, and this run proves
  nothing about data surviving. Point to `scripts\upgrade_check.ps1 -App <app>` when apps\<app>\upgrade.py exists,
  otherwise say the app has no persistence check. No prompt (the CLI is non-interactive); keep test isolation.
- upgrade_check verifies persistence before any reset. Confirm that from the code, add a focused offline test for
  the ordering (no pm clear between seed and verify), and note that it first does a fresh install, which erases the
  demo app's existing data: warn about that in its output too.
- Fix the wording in README.md ("upgrade, data kept"), docs/HANDOVER_M1.md, docs/ONBOARDING.md and other docs that
  could make a user think data survives a full regression run.
- Leave identity, signature and version checks in mda/apk.py as they are.

## B. False green exit code
scripts/exit_code.ps1 returns 0 for pytest exit 0 even when every test was skipped or summary.json is missing.
Contract: 0 successful meaningful execution, 1 product test failure, 2 setup / infrastructure / inconclusive.
- 0 only if pytest exit is 0, summary.json is readable and has at least one PASS, and no FAIL_PRODUCT or
  ERROR_INCONCLUSIVE row. PASS with SKIPPED is 0.
- All skipped, empty list, missing / invalid / unparsable summary, unknown status values only, pytest exit not 0/1:
  2. A FAIL_PRODUCT row with pytest exit 0 or 1 is 1.
- Keep the existing precedence for mixed outcomes: pytest exit 1 with a PASS or FAIL_PRODUCT stays 1 (an existing
  test asserts [PASS, ERROR_INCONCLUSIVE] -> 1). Do not change that; report it to the Lead as an owner question.
- The runner must print one final result line that agrees with the exit code (never PASS wording when the code is
  not 0 or when nothing was executed). Check what scripts/learn.py reports for all-skipped, empty and missing
  summary runs, and make sure the report does not read as a pass; change it only if it does.
- Cover in offline tests: all PASS; PASS with SKIPPED; FAIL_PRODUCT; all SKIPPED; empty results; setup failure;
  infrastructure failure; missing summary; invalid summary; mixed outcomes. Assert exit code and reported verdict.
  Show the new tests failing on the old exit_code.ps1 (all skipped / missing summary) and passing after.

## Done when
`.venv\Scripts\python.exe -m pytest tests_offline hermes\tests qa_tools\tests --rootdir . -p no:cacheprovider`
passes. Report: changed files with reasons, test counts, fail-before evidence, open questions.
