Task: build the offline test suite for "Hermes" (the run learner/analyser) and the multi-app integration in D:\Project\mobile-app-automation. You work OFFLINE: no emulator, adb, Appium or run_tests.ps1 (two other agents are using them).
Read first: docs\orchestration\CONTRACT.md (binding: ownership, run folder schema, learner CLI and analysis JSON, comparison values). You may write only tests_offline\**, evidence\acceptance\offline\**, docs\TESTS_OFFLINE.md. The workspace is not a Git repo; do not touch other files. The owner is offline: ask the coordinator, never the owner. All new files on D:.

Data: the two real Sauce Labs replays evidence\runs\20261213T1333378708004Z-replay and 20261213T1338510748561Z-replay (read-only; copy what you need into tmp dirs; never modify originals). Real baseline: 5 cases = 2 PASS, 3 FAIL_PRODUCT. Situations with no real evidence use small fixtures that are clearly labelled as fixtures (in file name and docstring). Always run the learner with --runs and --out pointing at temporary/isolated folders.

Cover at least:
1. On the two real replays in time order: analysing the second gives exactly 2 still_passing, 3 repeated_failure, 0 new_failure; the two crash cases ([2nd-position] NPE, [7th-position] ArrayIndexOutOfBounds) have different signatures.
2. Re-analysing the same run id does not duplicate history or observation counts and gives the same conclusions.
3. History never includes the run under evaluation or later runs.
4. Two apps (saucelabs, banking) with a test of the same name / step "confirm" / label "Continue" keep separate history, known failures, locator knowledge and observation counts (fixture).
5. A test with missing result or setup error (ERROR_INCONCLUSIVE) is never reported as a fixed bug.
6. new_failure, changed_failure, now_passing branches (fixtures); legacy runs without app_id count as saucelabs; exploratory runs do not crash the learner.

The learner interface is being implemented right now by the Hermes worker: write tests against CONTRACT.md immediately, run them when `python scripts\learn.py --help` shows --run/--runs/--out (the coordinator will also send you a message). Do not change expected values to match the implementation; if behaviour disagrees with the contract, report to the coordinator: reproduce command, expected, actual, evidence path. Command to run: .venv\Scripts\python.exe -m pytest tests_offline --rootdir . (use . .\scripts\env.ps1 for D: caches).

worker_done report (Vietnamese): command, pass/fail counts, what is real data vs fixture, defects found (repro/expected/actual/evidence), anything not verified.
