# Offline QA Tools (`qa_tools`)

Standalone, **zero-emulator, zero-AI, read-only** companions for this Android automation framework.
They never modify APKs, `evidence/runs/`, `memory/`, or the emulator, and use only the Python standard library
plus Android SDK `build-tools` (`aapt2`, `apksigner`).

---

## 1. APK Pre-Flight & Locator Breakage Predictor (`qa_tools.apk_preflight`)

Run **before** booting the emulator on a new build to catch install/upgrade blockers and predicted locator breakage in <2 seconds.

```powershell
# Compare a candidate APK against the app's pinned baseline + Hermes memory
.venv\Scripts\python.exe -m qa_tools.apk_preflight --app banking --new apk\banking\bank-app-demo-1.1-2.apk
.venv\Scripts\python.exe -m qa_tools.apk_preflight --app saucelabs --new apk\saucelabs-2.3.0\mda-2.3.0-27.apk

# Compare any two APKs directly
.venv\Scripts\python.exe -m qa_tools.apk_preflight --old apk\saucelabs-2.0.0\mda-2.0.0-21.apk --new apk\mda-2.2.0-25.apk

# Write JSON and Markdown outputs
.venv\Scripts\python.exe -m qa_tools.apk_preflight --app saucelabs --new apk\saucelabs-2.3.0\mda-2.3.0-27.apk --json-out out.json --md-out out.md
```

**Checks:**
- Package & configured launch activity vs. `apps/<app>/app.json`
- `minSdkVersion` vs. target emulator API (default `33`) and native ABI compatibility vs. target ABI (default `x86_64`; pure-DEX APKs pass all ABIs)
- Upgrade compatibility (`versionCode` direction + `apksigner` certificate SHA-256 match)
- Added permissions (runtime prompt risk) and `aapt2 dump resources` `id/*` delta
- Cross-check of all known locators & Hermes `screen_ready` markers in `memory/<app>/knowledge.json` against the new APK's resource IDs, with fuzzy rename suggestions

**Exit codes:** `0` ready/caution (no blockers), `1` blockers detected (unless `--no-fail`), `2` CLI/input/tool error.

---

## 2. Offline XML UI Integrity & Layout-Drift Linter (`qa_tools.ui_lint`)

Audits captured Appium/UiAutomator `.xml` hierarchies from any run folder (offline foundation for M4 `perfectionist` UI integrity checks).

```powershell
# Lint all XML captures in a run
.venv\Scripts\python.exe -m qa_tools.ui_lint --run evidence\runs\20261213T1532595730272Z-replay

# Lint a run and compare layout drift against an older baseline run
.venv\Scripts\python.exe -m qa_tools.ui_lint --run evidence\runs\20261213T1532595730272Z-replay --baseline evidence\runs\20261213T1513387626577Z-replay

# Lint a single XML file (include INFO rules)
.venv\Scripts\python.exe -m qa_tools.ui_lint --xml evidence\runs\20261213T1536531907020Z-replay\030-entered-transfer-amount.xml --severity info

# Fail CI / scripts on ERROR findings (e.g. crash dialog overlay, zero-area control, heavy overlap)
.venv\Scripts\python.exe -m qa_tools.ui_lint --run evidence\runs\20261213T1531444051391Z-replay --fail-on-error
```

**Rules:**
- `FOREIGN_OVERLAY` (`ERROR`): system crash/ANR dialog covering the app under test
- `ZERO_AREA_VISIBLE_CONTROL` (`ERROR`): visible interactive or text element with 0 width/height
- `OVERLAPPING_CLICKABLES` (`ERROR`/`WARN`): sibling clickable controls overlapping (>15% / >50%), ignoring ancestor-child, different windows, and open `DrawerLayout` panes
- `CLIPPED_OR_OFFSCREEN` (`WARN`): interactive/text element extending outside screen bounds (ignoring scroll-container children)
- `SMALL_TOUCH_TARGET` (`WARN`): clickable control smaller than 48dp (ignoring scroll-edge-clipped items)
- `MISSING_ACCESSIBILITY_LABEL` (`WARN`): clickable control with no text/content-desc/hint on itself or any descendant
- `AMBIGUOUS_RESOURCE_ID` (`INFO`): duplicate `resource-id` outside repeating lists/collections
- `BOUNDS_SHIFT` / `ELEMENTS_MISSING` (with `--baseline`): layout drift across runs

---

## Run Tests (Offline)

```powershell
.venv\Scripts\python.exe -m pytest qa_tools\tests --rootdir . -p no:cacheprovider -v
```

## Prerequisites and scope

- The unit tests need only the project Python environment: no emulator, APK or local evidence.
- Real-data tests skip, with the reason, when their APK, run folder or tools are missing: Android SDK build-tools
  (`aapt2`, `apksigner`) and Java (`JAVA_HOME`, `java` on PATH or `.tools\jdk`).
- Running the tools themselves needs the SDK; signer comparison also needs Java.
- Advisory only: `mda/apk.py` decides what the runner installs. These tools are not part of the runner.

