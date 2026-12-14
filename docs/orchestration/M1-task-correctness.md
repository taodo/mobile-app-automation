# M1 addendum: correctness findings (Worker A)

Your M1 work is accepted and committed. Do not redo it. An independent read-only review found defects that are
part of M1. The Lead checked the current code and confirms 1-3 are still present. Read M1-CONTRACT.md again;
for this round you also own `apps/banking/screens.py` and `scripts/upgrade_check.py` (Worker B is finished).
The emulator is NOT yours until the Lead says so; do all of this offline. Do not commit.

1. Banking assertion evidence. `screens.check()` records `action=<check name>`, so `learn.signature()` never
   finds it and BANK failures get a `message` identity. Failed business checks must record `action=check`,
   `check`, `expected`, `actual`, `result`, test name. Historical evidence (action = name, but a `check` field)
   must stay readable and yield the same assertion identity as new runs: after the change, BANK-003 compared
   with its earlier runs must be `repeated_failure`, not `changed_failure`. Check what knowledge.json stores and
   handle stored identities. Verify against copies of real runs, never rewriting the original evidence or memory.
2. Verdicts across pytest phases, both conftests. Exactly one primary verdict per executed case. A teardown
   failure never overwrites FAIL_PRODUCT or adds a second row; keep it as secondary evidence. A teardown failure
   after a passing call must surface as an execution problem (runner must not exit 0). Cover setup/call/teardown
   combinations with focused offline tests, including the exit code path in run_tests.ps1.
3. Banking crash classification. A confirmed crash of the package under test during a wait is FAIL_PRODUCT.
   Require the expected package and the current test's time window. Appium errors, ordinary locator timeouts and
   stale crash logs stay ERROR_INCONCLUSIVE. Apply the same force-stop of lingering crash dialogs in the upgrade
   flow as in the normal runner.
4. Share verdict, assertion-record and crash-classification helpers across the two apps where practical. Keep it
   proportional; no architecture rewrite. No assertion may be weakened or expectation changed. No new Hermes
   learning, performance work, cross-build comparison, AI or personas.

Report per finding: confirmed / already fixed / not applicable, root cause, changed files, verification
evidence, and which emulator runs you think the Lead still needs.
