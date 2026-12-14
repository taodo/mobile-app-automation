# Independent verification of the M1 closure changes

Workspace D:\Project\mobile-app-automation, branch feature/m1-reusable-automation-core, changes uncommitted
(`git status`, `git diff`, plus untracked tests_offline/test_run_result.py). Task that was implemented:
docs/orchestration/M1-task-closure.md; implementer report: M1-task-closure-report.md.

You verify, you do not implement: do not edit tracked source, do not commit/push/checkout/merge/stash, do not touch
evidence/ or memory/, do not run the emulator or adb. Put any scratch files under D:\Project\mobile-app-automation\.cache\tmp.

Try to break it:
1. Exit code and RESULT line (scripts/exit_code.ps1, run_tests.ps1) under Windows PowerShell 5.1: all PASS; PASS+SKIPPED;
   FAIL_PRODUCT; all SKIPPED; empty list; setup failure; infrastructure failure; missing / invalid / odd-shaped summary
   (object instead of list, nulls, BOM, truncated file); mixed outcomes. Can any path report success with no executed
   passing test, or print a RESULT that disagrees with the exit code? Include early exits (bad selection, bad APK,
   unknown argument) and a learner failure.
2. Upgrade warning: printed before anything can clear data? Is the persistence check really free of reset between
   seed and verify? Any doc still implying data survives a regression run?
3. M1 contracts: no app-specific logic in mda/ or scripts/, no weakened assertion (check the two changed assertions in
   test_verdicts.py), AC17 and Hermes isolation tests still pass, replay still 0 model calls.
4. Run: .venv\Scripts\python.exe -m pytest tests_offline hermes\tests qa_tools\tests --rootdir . -p no:cacheprovider
   and a clean-copy run (tracked plus the new files, without evidence/, memory/, apk/).
5. Do the new tests really fail against the old exit_code.ps1 (git show HEAD:scripts/exit_code.ps1, into scratch)?

Report: findings by severity with a concrete reproduction each, commands and counts, and a clear verdict
(accept / changes required). A finding is a valid successful deliverable.
