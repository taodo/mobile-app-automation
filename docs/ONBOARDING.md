# Onboarding a new Android app

Assisted path (M5): `scripts\onboard.ps1` creates the profile, review file and generated tests described below;
see `docs/HANDOVER_M5.md`. The manual path in this document still works for adapters with their own helpers.

A new app adds its own files under `apps/<app_id>/` and needs no change to `mda/`, `scripts/` or `pytest.ini`.
Use an `app_id` that is a Python identifier (starts with a letter or underscore, not a keyword): its modules are imported as
`apps.<app_id>.<module>`.

## Who owns what

| Shared (do not edit) | Supplied by the app |
| --- | --- |
| Runner, emulator, Appium, APK checks and install modes (`scripts/`, `mda/apk.py`) | APK file and `app.json` |
| Suite and case selection, listings (`mda/catalog.py`) | suite files and case IDs |
| Run folder, APK identity, selected and executed cases (`mda/session.py`) | |
| Per test: `pm clear`, crash window, driver session and quit (`mda/testing.py`, `mda/device.py`) | one fixture built on `app_session` |
| Verdicts across setup/call/teardown, crash classification, exit codes (`mda/verdict.py`) | |
| Step and evidence recording (`mda/evidence.py`) | what to record beyond taps, input and checks |
| `Screen`: `rid`, `get`, `tap`, `fill`, `check` (`mda/screen.py`) | screen ids, flows, expected values, assertions |
| Learner, history, reports (`scripts/learn.py`); marker lookup and wait (`mda/knowledge.py`) | calls to them, if wanted |

## Files

```
apps/<app_id>/app.json
apps/<app_id>/screens.py            adapter (any module name)
apps/<app_id>/tests/conftest.py
apps/<app_id>/tests/test_*.py
apps/<app_id>/upgrade.py            only for the upgrade check
apk/<app_id>/<file>.apk             gitignored
```

### app.json

```json
{
  "app_id": "notes",
  "package": "com.example.notes",
  "activity": "com.example.notes.MainActivity",
  "apk": "apk/notes/notes-1.0.apk",
  "apk_sha256": "<lowercase hex of that file>",
  "appium_port": 4751,
  "tests": "apps/notes/tests",
  "default_suite": "smoke",
  "suites": { "smoke": ["apps/notes/tests/test_smoke.py"] }
}
```

All keys above are required. `all` is a reserved suite name. Pick an `appium_port` no other profile uses
(4733 and 4741 are taken). `(Get-FileHash <apk> -Algorithm SHA256).Hash.ToLower()` gives the hash.
Optional: `apk_url` (downloaded by `scripts\setup.ps1` when the APK is missing) and `upgrade_apk` (default newer
build for the upgrade check). A suite file that is listed but missing, or has no test, makes that suite unrunnable.

### tests/conftest.py

```python
import pytest

from apps.notes.screens import NotesScreen
from mda.testing import app_hooks, app_session

pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = app_hooks('notes')


@pytest.fixture
def notes(request):
    with app_session(request) as session:
        yield NotesScreen(session.driver, session.run, session.test, session.profile['package'])
```

Take all four hooks. Every test must use a fixture built on `app_session`, or it gets no clean data, no crash
detection and no driver evidence. `session` also has `adb`, `knowledge` and `build_key`. Do not touch the
device at import time or in collection: listings must work without one.

### Adapter

```python
from mda.screen import Screen


class NotesScreen(Screen):
    def add_note(self, title):
        self.tap(self.rid('add'))
        self.fill('title', title)
        self.tap(self.rid('save'))

    def check_first_note(self, title):
        self.check('first note title', self.get('row_title').text, title, 'row_title')
```

`Screen(driver, run, test, package, timeout=12)`. `check(name, actual, expected)` reads once, records the result
with a screenshot and raises `ProductFailure` on a difference; wait for the screen with `get` first. `fill` hides
values of fields whose name contains `password`. An adapter may instead keep its own primitives (the Sauce
adapter polls in its `check`): then record failures with `mda.verdict.check_fields` and raise
`mda.verdict.ProductFailure`, or the history cannot identify them.

### Tests

```python
import pytest


@pytest.mark.case('NOTES-001')
def test_added_note_is_listed_first(notes):
    notes.add_note('Milk')
    notes.check_first_note('Milk')
```

- Exactly one `@pytest.mark.case(ID)` per test and per parameter; IDs are unique inside the app.
- The test function name (with parameter id) is the history identity: do not rename it later. It must be unique
  inside the app, across files.
- Optional `@pytest.mark.origin(run=..., steps=..., finding=...)` is copied into `summary.json`.
- Expected values come from the test's own input or a stated requirement, never from the screen under test.
- Put stable values in `check`: a failure is identified by check name, expected and actual. Only timestamps
  (ISO, logcat, `YYYY/MM/DD - HH:MM AM`), UUIDs, hex object ids and pid/session numbers are normalised.

## Verdicts

`ProductFailure` in the test body is `FAIL_PRODUCT`. So is a confirmed crash of the app's package, during setup
or the test, that surfaces as a timeout, missing or stale element, or `ProductFailure`. Everything else
(locator timeout without a crash, Appium errors, teardown) is `ERROR_INCONCLUSIVE`. A `ProductFailure` raised in
fixture setup without a crash is inconclusive too: it is a precondition. Do not catch these exceptions.

## Upgrade check (optional)

`apps/<app_id>/upgrade.py` provides:

```python
def seed(driver, run, test):            # create persistent user data; return what must survive
def verify(driver, run, test, before):  # re-read it, assert with check(), return a short description
```

Then `scripts\upgrade_check.ps1 -App <app_id> [-NewApk <path>]`. Both APKs need the same package and signer and
a higher versionCode. See `apps/banking/upgrade.py`.

This is the only persistence check. It starts with a fresh install, which erases the app's existing data, then does
not clear data between `seed` and `verify`. `run_tests.ps1 -InstallMode upgrade` keeps data during the install only:
its tests run `pm clear`, so it proves nothing about data surviving an upgrade.

## Hermes

`run_tests.ps1` analyses every run and remembers it under `memory/<app_id>/`. A direct pytest run or
`explore.py` does not: run `python scripts\learn.py --run <run folder>`. Learning a
screen-ready marker needs the adapter to record `transition` steps (`step`, `from_screen`, `to_screen`, `before`
and `after` hierarchy files), and using one needs it to call `mda.knowledge.ready_candidate(knowledge,
build_key, step, app_id)` and `apply_ready_marker(...)`. `apps/saucelabs/pages.py` (`open_product`) is the only
example; skipping this is fine.

## Check the onboarding

```powershell
.\scripts\run_tests.ps1 -App <app_id> -ListSuites    # no emulator needed
.\scripts\run_tests.ps1 -App <app_id> -ListCases     # no emulator needed
.\scripts\run_tests.ps1 -App <app_id>
.\scripts\run_tests.ps1 -App <app_id> -Case <case_id>    # one case from any suite
.\scripts\run_tests.ps1 -App <app_id> -Suite all
```

Run app tests through the runner (or pass the files to pytest): a bare `pytest` only collects `tests/`. Listings
need the project environment (`scripts\setup.ps1`); the runner also checks `D:\Android\AVD` first.

`scripts/explore.py start <serial> <app_id>` is the interactive driver for finding locators (it needs an Appium
server, default `http://127.0.0.1:4723`, override with `MDA_APPIUM`).

## Limits

A confirmed crash also turns a remote Appium timeout or missing-element error into `FAIL_PRODUCT`. Thread ids and
bare hex tokens of 16 characters or more are normalised too.

Android emulator only (AVD `mda_api33`, x86_64, API 33); UiAutomator2; a single APK file (no split APKs); state
reset is `pm clear`, so data held on a server is not reset; runs call no model.

## Where the reference apps differ

The Sauce tests and conftest stay in `tests/` (their original location) and `saucelabs` is the runner's default
app. `scripts/build_upgrade_apk.ps1` builds the banking demo's second version and is not part of the framework.
