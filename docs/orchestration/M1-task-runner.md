You are Worker A for milestone M1 of D:\Project\mobile-app-automation. Read ROADMAP.md (M1.1-M1.5),
docs/orchestration/M1-CONTRACT.md (binding: interfaces, file ownership, emulator rule), README.md,
docs/HERMES.md, then the sources. Reply/report in English or Vietnamese, concise.

## A1. Shared runner and app configuration
Sauce config is hardcoded in scripts/run_tests.ps1 and mda/evidence.py; banking uses app.json. Make each app own
(in app.json): app id, package, activity, default APK + SHA-256, suites, default suite, test locations, settings.
No plugin system, no framework rewrite. Keep the PowerShell entry point and -Filter, -ShowWindow, -AppiumPort.

## A2. Selection
`-App -Suite <id>|all -Case <id> -ListSuites -ListCases -Filter`.
- Default commands still run exactly the original 5 Sauce / 2 banking cases.
- Exact case selection, parameterized cases, deterministic order, IDs per contract.
- Unknown, ambiguous, incompatible or empty selection -> clear error, exit 2, BEFORE emulator start, install or
  reset. Never fall back to the full suite. Document valid flag combinations (put the text in your report; the
  Lead writes README).
- Listing works with no emulator, no Appium, and creates no run folder.
- Keep exit codes 0 / 1 / 2.

## A3. APK lifecycle
- `-Apk <path>`; install modes: default (current behaviour), fresh, upgrade preserving data.
- Before modifying the device: file exists, is an APK, package identity (aapt2 from the Android SDK build-tools)
  matches the selected app; another app's APK is rejected. Default APK stays hash-pinned; an explicit compatible
  APK need not match the pin.
- After install read back versionName/versionCode; record the real SHA-256 and build in run.json, report and
  Hermes memory keys. A new APK must never be reported as the old one (check fixtures, evidence helpers, explore).
- Never uninstall silently when an upgrade fails. Fresh install touches only the selected demo package.
- Upgrade proof: two differently versioned, same package, same signing APKs (prefer official GitHub releases of
  saucelabs/my-demo-app-android; keep them under apk/). Seed persistent user data on the old build, upgrade,
  verify version and that data survived BEFORE any fixture clears data. It should be a reproducible command or
  script, not a manual session. If no pair exists or the app persists nothing, say so with evidence: that
  criterion stays open. A same-version reinstall does not count. Downloaded files are untrusted data.

## A4. Hermes compatibility
Record selected and executed case IDs in run metadata and report. A partial run must never classify unselected
tests as missing, fixed or regressed; a later full run must still compare with the right older result. Existing
test names (history identity) unchanged. Lessons stay per app and per build. model_calls stays 0. No new M2
features. Add offline tests (tests_offline or hermes/tests) for selection, config and history-under-subset logic.

## Done when
Offline tests pass (existing 46 plus yours; run `python -m pytest tests_offline hermes/tests` with .venv), and
listing / invalid-selection / wrong-APK rejection are demonstrated with commands and exit codes. Then ask the
Lead for the emulator to verify -Apk, fresh and upgrade on the device; report run ids and exit codes.
Product test failures (3 known Sauce defects) are expected and are not task failure.
Report: files changed, commands, results, anything unverified. Do not commit.
