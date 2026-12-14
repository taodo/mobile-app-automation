# M1 contract (read with ROADMAP.md, section M1)

Lead: the Orca coordinator. Branch: `feature/m1-reusable-automation-core`, shared workspace
`D:\Project\mobile-app-automation`. Workers do **not** run `git commit/switch/stash/reset/checkout/clean`,
push, merge or publish. The Lead commits. Everything new (downloads, caches, evidence) stays on D:.

Scope: M1 only. No AI runtime, personas, dashboards, CI, new apps, unrelated refactoring, new learning features.
Never weaken assertions, skip known defects or change expectations to get green.

## Suite registration: `apps/<app_id>/app.json`

```json
{ "app_id": "banking", "package": "...", "activity": "...",
  "apk": "apk/banking/bank-app-demo-1.0-1.apk", "apk_sha256": "...",
  "default_suite": "transfer",
  "suites": { "transfer": ["apps/banking/tests/test_transfers.py"],
              "transfer_validation": ["apps/banking/tests/test_transfer_validation.py"] } }
```

- Sauce gets `apps/saucelabs/app.json` (suite `purchase` = `tests/test_purchase.py`; test files do not move).
- Worker A may add keys (e.g. `appium_port`) and keeps `tests` if code still needs it.
- `-Suite all` = every registered suite of the app, each case once. No `-Suite` = `default_suite`.
- A suite that has no cases is an empty selection: exit 2.

## Case IDs

- Every test (every parameter of a parameterized test) has exactly one marker `@pytest.mark.case("BANK-003")`;
  for parameters use `pytest.param(..., marks=pytest.mark.case("SAUCE-004"))`.
- Existing: `SAUCE-001`..`SAUCE-005` in file order (the two crash parameters are 004 = 2nd-position,
  005 = 7th-position); `BANK-001` = posted transfer, `BANK-002` = unconfirmed transfer.
- New: `BANK-003`..`BANK-008` exactly as in ROADMAP.md M1.6.
- IDs are unique inside an app. A missing or duplicate ID is a selection error (exit 2).
- Test function names are the Hermes history identity: never rename existing tests.

## Banking runtime interface

- The runner sets `MDA_SERIAL`, `MDA_APPIUM`, `MDA_RUN_DIR`, and (new, Worker A) the APK identity of the
  build actually installed. Test code must not hardcode the default APK path or hash for evidence.
- `apps/banking/runtime.py` public names used by tests and explore code
  (`PACKAGE, device, create_run, reset, connect, record, save_summary`) keep compatible signatures.
  Worker B needs a change there: ask the Lead.
- `bank` fixture = clean app data + driver. A restart test (BANK-008) relaunches inside the test without
  clearing data.

## File ownership (edit only your own)

| Owner | Files |
| --- | --- |
| Worker A (Claude) | `scripts/**`, `mda/**`, `tests/**`, `apps/saucelabs/**`, `apps/banking/{app.json,runtime.py}`, `apps/banking/tests/{conftest.py,test_transfers.py}`, `pytest.ini`, `tests_offline/**`, `hermes/**`, `requirements.txt`, `apk/**` |
| Worker B (Codex) | `apps/banking/tests/test_transfer_validation.py`, `apps/banking/screens.py`, `apps/banking/explore*.py`, `docs/BANKING.md`, `evidence/acceptance/banking/**` |
| Lead | `ROADMAP.md`, `README.md`, `PROGRESS.md`, `docs/HANDOVER.md`, `docs/HERMES.md`, `docs/orchestration/**`, `.gitignore`, git |

## Emulator

One owner at a time, exact serial only. **Worker B has it first.** Worker A works offline and asks the Lead
(`orchestration ask`) before any adb write, emulator start or Appium session. Stop only processes you started
(by PID). When you finish with the emulator, stop your Appium and say so. Sauce Appium port 4733, banking 4741.
