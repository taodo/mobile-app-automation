You are Worker B for milestone M1 of D:\Project\mobile-app-automation. Read ROADMAP.md (M1.6),
docs/orchestration/M1-CONTRACT.md (binding: interfaces, file ownership, you hold the emulator first),
docs/BANKING.md and apps/banking/*. Use the existing BankAppDemo only; do not re-discover the whole app and do
not modify the app. Worker A is concurrently editing the runner, conftest and runtime (public names stay
compatible).

## Explore on the emulator (emulator-* serial only; scripts/start_emulator.ps1; your own Appium on port 4741)
- BANK-003 press Confirm again after a completed transfer: duplicate posting? both balances and histories.
- BANK-004 amount zero: validation, balances, histories.
- BANK-005 negative amount: can it be entered; any unintended posting?
- BANK-006 amount above available balance: first establish the applicable overdraft rule.
- BANK-007 amount equal to available balance: boundary, fees, both balances.
- BANK-008 after a valid transfer, close and relaunch without clearing data: balances and histories persist.
For each: preconditions, expected result derived independently (QA rule or source; label assumptions; if a rule
cannot be established write it as an open question, do not invent a requirement), steps, observed, evidence,
defect or not, app behaviour vs automation problem. If the UI prevents an input, assert the prevention; do not
bypass the UI.

## Export
Suite `transfer_validation` in apps/banking/tests/test_transfer_validation.py: one independent test per case,
`@pytest.mark.case("BANK-00N")`, `origin` marker pointing to the exploratory run and steps, deterministic setup,
decimal business assertions, reuse BankingScreen/fixtures/record (add to screens.py only what is needed, do not
change existing assertions), no model calls. Raise ProductFailure only for real app mismatches; a confirmed
defect stays a failing test. Worker A registers the suite in app.json per the contract.

## Verify
Run the exported cases on the emulator (direct pytest with MDA_SERIAL/MDA_APPIUM/MDA_RUN_DIR set is fine),
at least twice for anything that fails. Then stop your Appium, leave the emulator running, and report that it is
free. Update docs/BANKING.md: traceability table, open questions, which components were reused and what was
new, and confirm no shared-framework restructuring was needed for the suite.

Report: per case verdict + run id + evidence path, findings, files changed, anything unverified. Product
failures are a valid result, not task failure. Do not commit.
