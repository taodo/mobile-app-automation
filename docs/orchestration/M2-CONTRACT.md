# M2 contract (Hermes Learn & Improve)

Branch `feature/m2-hermes-learn-improve` from `c48ad40`. Both workers edit the same tree: touch only your files,
never commit, never push, never use the emulator or adb (the Lead does). Keep it small: no new dependency,
database, config file, CLI flag or report format. Read CORE_VISION.md §4 and ROADMAP.md "M2" first.

Before any command: `$env:TEMP=$env:TMP='D:\Project\mobile-app-automation\.cache\tmp'`. Nothing written on C:.
Offline tests: `.venv\Scripts\python.exe -m pytest tests_offline -q -p no:cacheprovider --basetemp D:\Project\mobile-app-automation\.cache\tmp\pt-<yourname>`.

Shared code (`mda/`, `scripts/`) stays app-agnostic: no app id, package, resource id, screen, label, case id or
expected value of any app. Verdicts, assertions and the exit-code contract do not change. Hermes must never make a
test fail: any error inside telemetry or Hermes is swallowed (recorded once as a warning) and the driver command
behaves as without them. Never repeat or add a state-changing command (click, send keys, back).

## The one seam (both sides build against it)

All WebDriver traffic of a test goes through `driver.execute(command, params)`.

`mda/telemetry.py` (Codex) wraps it once per driver:

```python
tele = telemetry.attach(driver, observer=None)   # returns a Telemetry
tele.data()  -> dict                             # see "timing.json"
with tele.own():                                 # time and commands of Hermes itself, counted only as hermes_s
```
Observer protocol (implemented by Claude), both optional to call, exceptions swallowed by telemetry:
```python
observer.before(command, params)          # before the real command runs
observer.after(command, params, response) # only when it succeeded; response is the raw dict of driver.execute
```
Observer code issues its own lookups through the same driver inside `tele.own()`; telemetry does not call the
observer again for commands made inside `own()`.

`mda/knowledge.py` (Claude) provides the observer:
```python
obs = knowledge.Observer(driver, tele, run, test, knowledge_path, build_key, app_id)
```
`mda/testing.py` (Codex) wires it in `app_session`:
`tele = telemetry.attach(driver); tele.observer = knowledge.Observer(...)`. Environment `MDA_HERMES=off` (internal,
for measurements) means: no observer, telemetry still on.

## Behaviour of the observer (Claude)

- Locator of an element = the locator of the find that returned it (find/findChild, single and plural).
- step id of a click = `"<previous clicked locator>><clicked locator>"`. Unknown element: ignore.
- Observe: only for a step id that knowledge of this exact app+build has not observed (`observed_steps`).
  Capture page source before the click. The "after" screen of a click is the page source captured just before the
  next click or back of the same test (that next action is its postcondition). Then record the step row
  `action='transition', step=<id>, before=<xml file>, after=<xml file>` (files through `run.capture`). A transition
  whose next action never comes, or with a script/gesture/app-restart command in between that may have moved the
  screen, is dropped. Do not read the page source right after a click (transient messages must stay readable).
- Apply: when knowledge has a usable screen_ready candidate for the step id, then just before the NEXT click or
  back, wait (one presence check, no waiting: the next target is already located) for the marker, and record
  `action='apply_knowledge', candidate, marker, step, source_run, result='PASS'|'NOT_MET'`. NOT_MET: carry on as
  normal, and do not apply that candidate again in this process. A crash is for the normal checks to find.
- Existing adapter-level path (`ready_candidate`/`apply_ready_marker`, step `open_product`) keeps working.

## Learner (Claude, scripts/learn.py)

- Build knowledge gains `observed_steps`; markers only from resource ids of the app's own package (run.json
  `package`); candidate ids and existing Sauce candidates stay valid. A retired candidate stays retired.
- Each application is traceable: run, seq, test, result, and `verified` (the test reached a later passing check or
  ended PASS).
- Analysis and report get a short plain-Vietnamese "Hermes" summary at the top, and `main` prints the same few
  lines: what was reused and did it hold, what was rejected, what is new, duration and retries, comparison. Only
  claims backed by the evidence; say "chưa có" / "chưa đủ dữ liệu" otherwise.
- Effectiveness: comparable = same app, build, set of selected tests, device model+api, install mode, both
  complete. With knowledge = at least one apply_knowledge; without = none and no auto=True transition captured (adapter transitions happen in every run; learning
  runs are not a fair baseline). Verdict "improved"/"worse" only with >= 3 runs on each side and ranges that do not
  overlap (duration, failed_lookups separately); with fewer: "insufficient"; else "no_change". Report verdict
  changes separately. Duration = run.json started_at..finished_at.

## timing.json (Codex), in the run folder, read by the learner

```json
{"tests": {"<test name>": {"total_s": 0, "setup_s": 0, "call_s": 0, "teardown_s": 0, "reset_s": 0, "session_s": 0,
  "lookup_s": 0, "interaction_s": 0, "evidence_s": 0, "other_driver_s": 0, "hermes_s": 0, "quit_s": 0,
  "idle_s": 0, "lookups": 0, "failed_lookups": 0, "wait_timeouts": 0}}}
```
Categories are disjoint (no double counting); `idle_s` = the rest of total (sleeps, poll intervals, python).
`failed_lookups` = finds that returned nothing or raised NoSuchElement (the retries of polling waits).
`wait_timeouts` = tests whose failure was a TimeoutException (0 or 1 per test). `setup/call/teardown_s` come from
pytest phase durations. Instrumentation lives in shared code only; no test or adapter adds timing code.
A missing or damaged timing.json never breaks the learner.

## File ownership

- Claude: `mda/knowledge.py`, `scripts/learn.py`, `tests_offline/test_m2_learning.py`.
- Codex: `mda/telemetry.py` (new), `mda/testing.py`, `tests_offline/test_m2_telemetry.py`, and fakes in existing
  offline harnesses only if the new driver wrapper requires it.
- Lead: everything else (docs, emulator runs).
