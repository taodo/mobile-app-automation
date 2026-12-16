# Android regression QA quickstart

Run Windows PowerShell from the checkout root on D:. The runner uses the dedicated
Android API 33 x86_64 emulator mda_api33, Appium and pytest. Deterministic replay
and the local Hermes learner need no model account or API key.

For the Windows interface, run `python desktop/AdaptiveDesktop.py` from the checkout
root with Python and Tk installed. Select your configured workspace in Desktop.
See the [Desktop guide](desktop/README-VI.md) for setup and review steps.

## 1. Install and run one case

Install 64-bit Python 3.12 or later and Node.js with npm on PATH. The Appium pins
require Node 22.22.2+ on 22.x, 24.15.0+ on 24.x, or 26+, and npm 10+.
Enable hardware virtualization for the Android emulator.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -ListCases
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -Case SAUCE-001
```

Setup installs Python packages, Appium 4.1.0 with UiAutomator2 10.8.5, and the
pinned Sauce Labs APK on the first run. It provisions missing JDK and Android
components and prompts for Android SDK license decisions when needed. The default
SDK and AVD folders are `D:\Android\Sdk` and `D:\Android\AVD`. An existing
toolchain can be reused with `-UseExistingToolchain`. Set `MDA_JAVA_HOME`,
`MDA_ANDROID_HOME` and `MDA_AVD_HOME` in the same PowerShell session for
nondefault locations. The reuse option checks the existing SDK and AVD and still
sets up the checkout's Python and Appium dependencies.

Expect SAUCE-001 to pass with exit 0 and zero model calls on Sauce Labs
2.2.0 (25). The default Sauce suite has two passes and three known product
failures. For banking, supply the pinned local demo APK at the path in
[its profile](apps/banking/app.json). The default banking suite has two passes.

## 2. Choose what to run

List installed profiles with `Get-ChildItem apps\*\app.json | Select-Object DirectoryName`.
Pass these flags to `scripts\run_tests.ps1`. Sauce Labs is the default app.

| Flags | Selection |
| --- | --- |
| `-App banking -ListSuites` or `-App banking -ListCases` | List without the emulator. `-ListCases` also supports suite, persona and filter selection. |
| `-App banking` | Banking's default suite, `transfer`. The Sauce default is `purchase`. |
| `-App banking -Suite transfer_validation` | One suite. `-Suite all` covers all standard cases once. |
| `-App banking -Case BANK-003` | One exact case. With `-Suite`, the case must belong to that suite. BANK-003 reproduces duplicate posting. |
| `-App banking -Suite transfer_validation -Filter relaunch` | Apply a pytest `-k` expression inside the selected suite. Choose `-Filter` or `-Case`. |
| `-App banking -Persona chaotic` | Interruption and recovery. Also available are `perfectionist` (UI), `diligent` (business and boundary checks), and `all` (all three). Persona selection can be combined with a suite or filter. |

Use `-Apk D:\builds\new.apk` to test another compatible build of the selected
package. The default mode replaces the APK in place. `-InstallMode fresh`
uninstalls the selected demo app and erases its local data. `-InstallMode
upgrade` requires a higher versionCode and keeps data during installation.
Regression tests then clear local app data between cases. Banking has a
separate [upgrade persistence check](docs/UPGRADE_PAIR.md).

## 3. Read and trace the result

Open `evidence\report.md` for the latest analyzed run. Match its run ID to
`evidence\runs\<run_id>\` and use the per-app history under
`evidence\reports\<app_id>\`. `run.json` records the build, APK hash, test selection
and AI use. `summary.json` and `junit.xml` identify case outcomes. `steps.jsonl`,
screenshots, UI XML and logs show what the runner checked and observed. A run
that fails before analysis may leave the earlier report in place.

- Exit 0 means at least one case passed, with any other cases skipped.
- Exit 1 means product failures were recorded. Recurring failures still count.
- Exit 2 means setup, infrastructure, an inconclusive case or missing results.
  It takes precedence over product failures. PowerShell parameter binding has
  its own exit behavior.

The local learner records verified knowledge by app and build under
`memory\<app_id>\`. The report shows reuse, rejection and learning. It measures
performance only when it has enough comparable runs. [Learner details](docs/HERMES.md)

## 4. Onboard or extend a profile

**Business rules are optional for both APK import and discovery.** For a new
profile you can omit `-Rules` in both commands. Existing profiles still use
any saved rules. To supply files, add `-Rules rules.txt` or `-Data data.txt`
to the import command.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\onboard.ps1 -App myapp -Apk D:\builds\my.apk
# Edit apps\myapp\review.md, resolve questions, confirm each expectation and approve the cases.
powershell -ExecutionPolicy Bypass -File scripts\onboard.ps1 -App myapp -Export
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App myapp -Case MYAPP-001
```

Use UTF-8 `.txt` files for rules. Write one `RULE ID [topic=x] [build=versionName]: text`
per line. The APK version can affect which rules apply. Resolve
conflicts and verify each expectation against an applicable rule or an
independent QA check. Export skips pending expectations and open questions.
Re-export when approval is withdrawn or a case is deleted so the runner stops
selecting it. Generated files are kept. Re-export also applies build scopes
to generated tests that cite build-dependent rules. Existing apps can create
a review file with `onboard.ps1 -App banking`.

For example, put `RULE SAVE-01 build=1.0: Saving shows a confirmation.`
in rules.txt and demo values such as `first=Demo` in data.txt. Keep real
credentials out of both. In review.md, resolve each `question:`, confirm
the cited rule or replace `| PENDING` with `| QA` after independent review,
then set `status: approved`. Approval alone cannot export a case with a
`PENDING` expectation. Keep unverified observations pending until QA can
confirm the expected behavior. Use the same format to add another case.

Optional discovery after import can incur API charges. Set up Hermes and
the provider key first. Substitute your model and the printed run ID.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\onboard.ps1 -App myapp -Charter "Save a draft and check confirmation" -AI -Provider openai -Model YOUR_MODEL
# Draft from saved steps without another emulator run or model request
powershell -ExecutionPolicy Bypass -File scripts\onboard.ps1 -App myapp -FromRun YOUR_RUN_ID
```

Append `-AI -Provider openai -Model YOUR_MODEL` to the second command only
for a paid proposal retry. Review and export as above. [M6 owner UAT](docs/UAT_M6_VI.md)

AI is opt-in. Discovery resets demo app data on the
test emulator and writes proposals for QA review. For blocked-locator recovery,
pass `-AI -Provider openai -Model <model-id>` to the runner. Use the official
Hermes Agent and configure the matching API key in the PowerShell process.
OpenAI and Anthropic have separate credentials. Reports distinguish Hermes
invocations from model requests. [AI setup and recovery](docs/UAT_M3_VI.md),
[onboarding and saved-run drafting](docs/UAT_M5_VI.md)

## Troubleshooting and offline checks

- Use `-ShowWindow` to watch the emulator and `-AppiumPort <free-port>` if
  the configured port is busy. If boot fails, verify the `mda_api33` AVD and
  hardware acceleration with the emulator's `-accel-check` option.
- On a slow cold boot, start the dedicated AVD visibly before testing with
  `powershell -ExecutionPolicy Bypass -File scripts\start_emulator.ps1 -ShowWindow`.
  If a run exits 2 on the first screen, check the screenshot and UI XML.
  A system dialog can hide the app. For **System UI isn't responding**,
  choose **Wait**. If the same Android System UI dialog returns on the
  dedicated emulator, choose **Close app** for System UI so Android restarts
  that process. Verify the UI stays responsive before a new run. Keep blocked
  runs as evidence. Never dismiss a crash of the app being tested as a device
  issue. For an already hidden emulator,
  stop the dedicated test AVD when idle before starting it visibly.
- After testing a newer APK, Android can reject the older default with
  `VERSION_DOWNGRADE`. Select a compatible newer build or use `-InstallMode
  fresh` when it is safe to erase the demo data.
- Supported input is a single APK for Android API 33 x86_64. App-specific
  flows may require an adapter. The runner clears local app state and leaves
  server-side state to the test environment. [Adapter guide](docs/ONBOARDING.md)
- Setup `-PythonOnly` installs the pinned Python dependencies for listings
  and offline pytest without provisioning Android or Appium.

```powershell
.venv\Scripts\python.exe -m pytest tests_offline hermes\tests qa_tools\tests --rootdir .
```

[Core vision](CORE_VISION.md) · [Roadmap](ROADMAP.md) · [Release evidence and status](PROGRESS.md)
