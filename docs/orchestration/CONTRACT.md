# Overnight run: shared contract (read before editing anything)

Workspace `D:\Project\mobile-app-automation` is shared by three agents at once. It is **not** a Git repo, so there is
no undo: edit only what you own. Baseline copy (read-only): `.cache\baseline-overnight\`.
The owner is offline. Never ask the user; ask the Lead (coordinator).

## Ownership

| Owner | May write |
|---|---|
| Lead | `scripts\run_tests.ps1`, `scripts\env.ps1`, `scripts\setup*.ps1`, `scripts\start_emulator.ps1`, `README.md`, `PROGRESS.md`, `docs\HANDOVER.md`, this file |
| Hermes worker (Claude) | `scripts\learn.py`, `hermes\**` (optional new package), `mda\**`, `tests\**`, `memory\**`, `evidence\reports\**`, `evidence\acceptance\hermes\**`, `evidence\report.md`, `docs\HERMES*.md` |
| Banking worker (Codex) | `apps\banking\**`, `_ref\<banking repo>\**`, `apk\banking\**`, `.tools\<new banking tooling>`, `evidence\acceptance\banking\**`, `docs\BANKING*.md` |

Need a change in a file you do not own: send the Lead the exact change you want.
Existing run folders under `evidence\runs\` are read-only input. A new run gets its own new folder there.

## Run folder (all apps): `evidence\runs\<run_id>\`

`run_id` = `<UTC yyyyMMddTHHmmssfffffffZ>-replay|-exploratory`.

- `run.json`: `run_id, app_id, kind (replay|exploratory), ai_involved, model_calls, started_at, finished_at, package,
  build ("<versionName> (<versionCode>)"), apk_sha256, device{serial,android,api,model}, pytest_exit`.
- `steps.jsonl`: the shape `mda.evidence.Run.step` writes today (`seq, phase, action, result, evidence[], locator,
  check, expected, actual, test`).
- `summary.json`: `[{test, status, message, origin{run,steps,finding}}]`, `test` = pytest node name (parametrized id
  included), `status` = `PASS | FAIL_PRODUCT | ERROR_INCONCLUSIVE | SKIPPED`.
- crash logs `crash-<test>.log`; screenshots/XML referenced by relative file name.

`app_id`: `saucelabs` or `banking`. Runs that have no `app_id` (the five old ones) are `saucelabs`.
Memory, history, locator knowledge and reports are scoped by `app_id` + build. Test ids and step names may collide
across apps.

`mda.evidence.Run(run_id, path)` stays backward compatible; banking code may import it and must not edit it.

## Banking app plug-in: what `run_tests.ps1 -App banking` expects

- `apps\banking\app.json`: `{"app_id":"banking","package":"…","activity":"…","apk":"apk/banking/<file>.apk",
  "apk_sha256":"…","tests":"apps/banking/tests"}` (paths relative to the workspace root).
- `apps\banking\tests\conftest.py`: reads env `MDA_SERIAL`, `MDA_RUN_DIR`, `MDA_APPIUM`, resets only its own package,
  writes `run.json` (with `app_id`), `steps.jsonl`, `summary.json`. Needs no AI, API key or persona.
- The runner boots the emulator, installs the APK, starts Appium, runs pytest on `tests`, then calls
  `scripts\learn.py --run <run folder>`.

## Learner interface (Hermes worker provides)

`python scripts\learn.py --run <run folder>`: analyses that run against history strictly older than it, for its
`app_id`; idempotent per `run_id`; writes a report and prints `Report: <absolute path>` as its last line; exits
non-zero if analysis did not complete. It must cope with runs from either app and with exploratory runs.

## Emulator: one user at a time

One emulator (`emulator-5580`, AVD `mda_api33`). Do all offline work first. Before your first device use, `ask` the
Lead for the emulator and wait for the reply. When finished, `send` the Lead a message with subject
`RELEASE emulator`. While it is not yours: no `adb`, no Appium session, no `run_tests.ps1`.
Start it with `scripts\start_emulator.ps1` (idempotent). **Only the Lead shuts it down.**
Appium ports: Hermes 4733 (runner default), banking 4741. Stop only processes you started.

## Rules

New files, caches, dependencies on `D:` (`. .\scripts\env.ps1` sets them). No admin/system changes, do not disable or
bypass Windows security (Smart App Control already blocks some unsigned tools: use another official build or report
it). No merge/push/publish. No paid model calls, no API keys. Report only what actually ran; label each result as
live emulator, historical replay, or fixture.

## Learner interface, fixed (offline tests depend on it)

`python scripts\learn.py --run <run folder> [--runs <runs root>] [--out <output root>]`

- `--runs`: folder holding the run folders used as history. Default `<workspace>\evidence\runs`.
- `--out`: where `memory\` and `evidence\reports\` are written. Default the workspace. With `--out` set, nothing
  outside `<output root>` is written.
- History = runs of the same `app_id` and same build that started before `--run`.
- Machine-readable result: `<out>\evidence\reports\<app_id>\analysis-<run_id>.json`:
  `{"run_id","app_id","build","history_run_ids":[..],"cases":[{"test","status","comparison","signature",
  "previous_run_id","evidence":[..]}],"totals":{"<comparison>":n},"learned":[..],"applied":[..]}`
- `comparison` = `still_passing | new_failure | repeated_failure | changed_failure | now_passing | missing_result |
  inconclusive | first_seen_pass`. A previously failing test absent from the run is listed with `missing_result`.
  `signature` is null for a pass; otherwise a string without timestamps, session ids or random values.

## Offline tests (Agy worker, Gemini)

Agy owns `tests_offline\**`, `evidence\acceptance\offline\**`, `docs\TESTS_OFFLINE.md`. No emulator, adb or Appium.
Run: `.venv\Scripts\python.exe -m pytest tests_offline --rootdir .`
`tests\` is the live suite the runner collects (exactly the 5 Sauce cases): **never put unit tests there**. The
Hermes worker's own unit tests go in `hermes\tests\`.
