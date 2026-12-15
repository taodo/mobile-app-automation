# Mobile regression suites (Android emulator)

**Before starting development, read [CORE_VISION.md](CORE_VISION.md) (product vision), [ROADMAP.md](ROADMAP.md)
(milestone scope and acceptance) and [PROGRESS.md](PROGRESS.md) (current status).** New apps: `docs/ONBOARDING.md`.

Appium (UiAutomator2) + pytest tests exported from an exploratory session on Sauce Labs My Demo App 2.2.0 (25).
Replay needs no Claude, no AI key and no model call.

A second app, BankAppDemo (local SQLite bank demo), runs through the same script with `-App banking`:
see `docs/BANKING.md`.

## Run

```powershell
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1               # Sauce default
powershell -ExecutionPolicy Bypass -File D:\Project\mobile-app-automation\scripts\run_tests.ps1 -App banking  # banking default
# list (no emulator needed):  ... -App banking -ListSuites      ... -App banking -ListCases
# one suite:                  ... -App banking -Suite transfer_validation
# one case:                   ... -App banking -Case BANK-003
# every suite of an app:      ... -App banking -Suite all
# fresh install:              ... -App banking -InstallMode fresh
# upgrade, then regression:   ... -App banking -Apk D:\path\newer.apk -InstallMode upgrade   (tests erase app data)
# data survives an upgrade?   powershell -ExecutionPolicy Bypass -File scripts\upgrade_check.ps1
# see the screen: ... -ShowWindow
# persona (optional):         ... -App banking -Persona perfectionist|diligent|chaotic|all
```

New app or new case (M5): `scripts\onboard.ps1 -App myapp -Apk my.apk -Rules rules.txt -Data data.txt` creates a
blank profile and `apps\myapp\review.md`; add `-Charter "..." -AI` to let the official Hermes Agent explore and
propose cases; QA approves them in `review.md`; `onboard.ps1 -App myapp -Export` writes the pytest files; replay with
`run_tests.ps1 -App myapp -Case <ID>` (AI off). Expectations come from rules or QA, never from what discovery saw.
Owner guide: `docs/UAT_M5_VI.md`.

Personas (optional, standard by default): without `-Persona` nothing changes. `-Persona perfectionist` checks UI
integrity (controls on screen, labelled, not overlapping), `diligent` business rules and boundaries, `chaotic`
interruptions (app sent to background, Back) and recovery, `all` the three together. Persona cases are ordinary
cases of each app marked `@pytest.mark.persona(...)` in the `personas` suite; the report adds one line with the
result per persona. Owner guide: `docs/UAT_M4_VI.md`.

Hermes runs by itself on every run: it learns screen-ready markers, reuses and checks them, and prints a short
summary (also at the top of `evidence\report.md`): what was reused, rejected and learned, duration, retries and a
comparison. No key, no model call, nothing to configure. Details: `docs/HERMES.md`.

Optional AI (off by default): add `-AI -Provider openai|anthropic -Model <id>` with `OPENAI_API_KEY` or
`ANTHROPIC_API_KEY` set. Only when an element stays missing does the runner ask the official NousResearch Hermes Agent
(installed at `D:\DevTools\Hermes`) for another locator. A verified answer is reused later with 0 model calls.
Owner guide: `docs/UAT_M3_VI.md`; details: `docs/HANDOVER_M3.md`.

### Selection and install flags

| Flags | Result |
| --- | --- |
| (no `-Suite`) | default suite: Sauce `purchase` (SAUCE-001..005), banking `transfer` (BANK-001..002) |
| `-Suite <id>` / `-Suite all` | one suite / every suite of the app, each case once |
| `-Case <id>` | one exact case from any suite; with `-Suite` it must belong to that suite |
| `-Filter <expr>` | pytest `-k` inside the selected suite; not with `-Case` |
| `-ListSuites` / `-ListCases` | list and exit; no emulator, Appium or run folder; not with `-Apk`/`-InstallMode` |
| `-Apk <path>` | any build of the selected app's package (another package is rejected); default APK stays hash-pinned |
| `-InstallMode default` | `adb install -r`; never uninstalls |
| `-InstallMode fresh` | uninstalls only the selected demo package (its data is lost), then installs |
| `-InstallMode upgrade` | needs an installed, lower versionCode; the install keeps data and never uninstalls, but the tests that follow erase it (`pm clear`) |

Unknown argument, app, suite or case, empty selection, wrong APK or failed install: exit 2, checked before the
emulator or app is touched (install failures aside). After testing a newer APK, the default command fails with
`VERSION_DOWNGRADE` until you run once with `-InstallMode fresh`.

Settings per app live in `apps/<app_id>/app.json` (package, default APK and SHA-256, suites, Appium port). A new
suite is a test file whose tests carry `@pytest.mark.case("ID")`, registered under `suites`.

Data-survives-upgrade check (banking only): `scripts\build_upgrade_apk.ps1`, then `scripts\upgrade_check.ps1`
(exit 0 survived, 1 lost, 2 setup). It starts with a fresh install, which erases the demo app's existing data.
A `-InstallMode upgrade` regression does not check persistence. It uses a locally built version bump, see `docs/UPGRADE_PAIR.md`.

The script boots AVD `mda_api33` on port 5580 (if needed), checks the selection and APK, installs it, starts its own Appium (port in app.json),
runs the tests, then has the learner (`scripts/learn.py`) analyse the run. The Sauce suite takes about 4-5 minutes,
the banking suite about 1-2 minutes (port 4741). The emulator is left running;
stop it with `D:\Android\Sdk\platform-tools\adb.exe -s emulator-5580 emu kill`.

Exit code, highest first: `2` any setup, infrastructure or inconclusive error (teardown included) or a missing or
invalid result, even beside product failures; `1` product failures only; `0` at least one pass and nothing else but
skips. Each test keeps its own verdict and evidence.
The last line
printed by a run is `RESULT: ...` and agrees with the exit code; PowerShell's own binding errors (a repeated
parameter or a missing value) stop the command before the script starts and keep PowerShell's behaviour.

**Expected on build 2.2.0: 2 pass, 3 fail.** The three failures are app defects (F1-F3), kept as failures on purpose.
Banking: the default suite passes; `transfer_validation` has one app failure, BANK-003 (a second Confirm posts the
transfer again, a rule the owner approved for this demo app, see `docs/BANKING.md`).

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
- Offline tests, no device: `.venv\Scripts\python.exe -m pytest tests_offline hermes\tests qa_tools\tests --rootdir .`
  (run fixtures are tracked in `tests_offline/fixtures`)
- `evidence/` and `memory/` are local only, not in Git
- `docs/EXPLORATORY_FINDINGS.md` - findings from the AI-driven session

`scripts/explore.py` is the interactive driver used for the exploratory session (needs an Appium server on 4723).

## Notes

- Everything large is on D: (`D:\Android\Sdk`, `D:\Android\AVD`, caches under the workspace).
- `sdkmanager` is pinned to command-line tools 19.0: newer releases use an "Android CLI" binary that
  Windows Smart App Control blocked on this machine.
- `_ref/` holds read-only clones of the reference repo and app source; it can be deleted.
