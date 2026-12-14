# M1 addendum 2: framework genericity (Worker A)

Owner: the product is an app-independent framework; Sauce Labs and BankAppDemo are reference apps. A new Android
app must be onboarded with its own profile, adapter and tests only, with ZERO edits to shared code. Keep changes
proportional: no new AI, personas, Hermes capabilities or unrelated restructuring. Offline only until the Lead
gives you the emulator. Do not commit. Do not touch `qa_tools/` (someone else's). You own the same files as before,
including `apps/banking/**` and `scripts/**`.

Lead audit, category A (fix):
1. `mda/evidence.py:15-17` loads the saucelabs profile at import of a shared module.
2. `mda/app.py` is the Sauce adapter inside the shared package (screen ids, business flows, 'Sauce Labs Onesie'),
   and `mda/app.py:36` restricts learned knowledge to app_id 'saucelabs'.
3. Driver/session lifecycle, run creation, reset, recording and the pytest verdict/selection/crash hooks live in
   `apps/banking/{runtime.py,tests/conftest.py}` and again in `tests/conftest.py`; a new app would have to copy
   them. Move them into a shared module parameterised by the app profile; both existing apps use it; a new app's
   conftest should be a few lines. Shared ProductFailure and shared screen-level primitives (wait, tap, fill,
   check) only where existing code is genuinely duplicated.

Audit the rest yourself (ports, directories, package/activity, Hermes, evidence, upgrade scripts, learn.py) and
classify each finding A (shared coupling), B (legitimate adapter logic) or C (default / historical migration),
with file:line. Expected C: default `-App saucelabs`, `learn.py` DEFAULT_APP for old runs.

Hard constraints: default commands, test names, case ids, assertions, verdicts and Hermes failure identities and
memory keys unchanged; model_calls 0; old run folders stay analysable. All offline tests pass.

Then write `docs/ONBOARDING.md`: shared vs app-specific responsibilities as actually implemented, and the files a
new app needs. Do NOT write the AC17 temporary profile; Worker B does that independently from your doc.
Report the findings table, changed files and which emulator runs the Lead needs.
