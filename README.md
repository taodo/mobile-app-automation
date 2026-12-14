# Mobile regression suites (Android emulator)

Appium (UiAutomator2) + pytest tests exported from an exploratory session on Sauce Labs My Demo App 2.2.0 (25).
Replay needs no Claude, no AI key and no model call.

A second app, BankAppDemo (local SQLite bank demo), runs through the same script with `-App banking`:
see `docs/BANKING.md`.

## Run

```powershell
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1 -App banking
# subset:        ... run_tests.ps1 -Filter "cart or checkout"
# see the screen: ... run_tests.ps1 -ShowWindow
```

The script boots AVD `mda_api33` on port 5580 (if needed), installs the APK, starts its own Appium on port 4733,
runs the tests, then has the learner (`scripts/learn.py`) analyse the run. The Sauce suite takes about 4-5 minutes,
the banking suite about 1-2 minutes (port 4741). The emulator is left running;
stop it with `D:\Android\Sdk\platform-tools\adb.exe -s emulator-5580 emu kill`.

Exit code: `0` all passed, `1` a test failed, `2` setup failed (including: no test reached a verdict).

**Expected on build 2.2.0: 2 pass, 3 fail.** The three failures are app defects (F1-F3), kept as failures on purpose.

Fresh machine or deleted tools: `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1`
(accepts the Android SDK licence terms on your behalf).

## Tests

| Test (tests/test_purchase.py) | Exploratory steps | Main assertion |
|---|---|---|
| `test_cart_edits_keep_right_items_quantities_and_total` | 035-051 | lines, quantities, count and total after +, -, re-add, remove |
| `test_checkout_review_follows_changed_quantity_and_order_empties_cart` | 053-089 | review total = price x qty + 5.99, before and after a change; cart empty after order |
| `test_bolt_tshirt_cart_quantity_matches_selection` | 091-093 | 1 selected means 1 in cart |
| `test_listed_product_opens_without_crash[2nd-position, 7th-position]` | 021, 108, 110 | detail opens with the catalog price |

Unit prices are read from the catalog during the test; totals are computed from them. Each test runs
`pm clear` on the demo app only, so tests are independent.

## Result meanings

- `PASS`
- `FAIL_PRODUCT` - a business check failed or the app crashed
- `ERROR_INCONCLUSIVE` - locator, setup or infrastructure problem; says nothing about the product

## Evidence

- `evidence/runs/<run_id>/` - `run.json` (build, APK hash, device, AI involvement), `steps.jsonl`
  (action, locator, expected/actual, result), screenshots + UI XML, `junit.xml`, logs
- `evidence/report.md` - report of the last analysed run (either app); per app and run in
  `evidence/reports/<app_id>/`
- `memory/<app_id>/knowledge.json` - learner knowledge, per app and build (see `docs/HERMES.md`)
- Offline tests of the learner, no device: `.venv\Scripts\python.exe -m pytest tests_offline hermes\tests --rootdir .`
- `docs/EXPLORATORY_FINDINGS.md` - findings from the AI-driven session

`scripts/explore.py` is the interactive driver used for the exploratory session (needs an Appium server on 4723).

## Notes

- Everything large is on D: (`D:\Android\Sdk`, `D:\Android\AVD`, caches under the workspace).
- `sdkmanager` is pinned to command-line tools 19.0: newer releases use an "Android CLI" binary that
  Windows Smart App Control blocked on this machine.
- `_ref/` holds read-only clones of the reference repo and app source; it can be deleted.
