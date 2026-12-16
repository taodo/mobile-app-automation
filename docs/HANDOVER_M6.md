# M6 validation and release candidate

Local branch `feature/m6-validation-release` from [M5 PR #5](https://github.com/taodo/mobile-app-automation/pull/5) at `18c5a448c3c60b47acb8f698773cc38a85db894d`. Implementation, testing and targeted independent review complete. Candidate for [owner UAT](UAT_M6_VI.md). Owner acceptance, integration and release are pending.

| Status | Result |
| --- | --- |
| IMPLEMENTED / TESTED / REVIEWED | Yes, locally within the scope below |
| UAT_APPROVED / INTEGRATED / RELEASED | No |

## Reproduction

The final code revision is `ce04dd217b984f7ae7edf074ee313cc6cf78614c`. Later changes cover documentation and one offline test for discovery without business rules. The full-suite counts below refer to `ce04dd2`. Run from the repository root on Windows.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -PythonOnly
.venv\Scripts\python.exe -m pytest tests_offline hermes\tests qa_tools\tests --rootdir .
```

- With copied local fixtures, **557 passed**. On a clean local clone at the same code revision, **546 passed, 11 skipped**. Eight checks need the saved M5 exploratory evidence, two need real Banking and Sauce APKs, one needs a historical crash overlay. All eleven ran in the populated checkout. The earlier clean run at `06ff9b0` had 543 passes and the same 11 skips.
- Clean setup used existing 64-bit Python 3.12.10, Node 24.20.0, npm 11.19.0, JDK 17, Android SDK/ADB, API 33 x86_64 system image and a copy of the configured AVD. `-UseExistingToolchain` installed project dependencies into a fresh venv, Appium 4.1.0, UiAutomator2 10.8.5 and the hash-pinned Sauce APK. Missing SDK/AVD and bad pin were rejected in setup tests. Use setup to install Appium locally. Copying a development installation lost a required npm link in the first upgrade attempt.
- The clean checkout for device testing was `D:\Project\mobile-app-automation-m6-rc`. Banking and API Demos APKs, rules and approved review were supplied separately. No private assets are distributed. Fresh machine provisioning, SDK licence prompts and other Android versions were outside this run. Python-only setup supports offline work. For full setup see [README](../README.md).
- No new paid requests. Device runs used no provider keys and an unavailable agent launcher. Official Hermes Agent 0.22.2 under `D:\DevTools\Hermes` was checked separately for launcher selection and version only. Offline tests cover isolation, provider/key failures, timeout, malformed responses, stale knowledge and unknown request counts. Unknown is distinct from zero. Anthropic remains unverified live.

## Emulator evidence from M6

Android 13, API 33, x86_64. Each ID below is under `evidence/runs/` in the local RC. Add `-replay` unless indicated. Each replay recorded zero model calls. See `evidence/reports/<app_id>/report-<run_id>.md` for selection, duration, failure and learner detail. The dedicated upgrade check has its own log.

| Code | Run | Public runner selection | Observed |
| --- | --- | --- | --- |
| 06ff9b0 | 20261215T1435367938067Z | Sauce default | 2 PASS, quantity 10 instead of 1, crashes at positions 2 and 7, exit 1 |
| 06ff9b0 | 20261215T1440302873877Z | Banking 1.0 default, fresh | 2 PASS, exit 0 after Sauce crashes |
| 06ff9b0 | 20261215T1443198359325Z | Banking BANK-001 with 1.1 APK, upgrade | Same case and profile, PASS, exit 0 |
| 06ff9b0 | 20261215T1444391307167Z-upgrade | Banking upgrade_check | Cash 82.75, Reserve 67.25, two history rows preserved, exit 0 |
| 06ff9b0 | 20261215T1446267725664Z | Banking BANK-P01 | Perfectionist found unlabeled accounts/floating_action_btn, exit 1 |
| ce04dd2 | 20261215T1448178090567Z | API Demos 3.1.0 default | APIDEMOS-001 and 004 PASS, exit 0 |
| ce04dd2 | 20261215T1448496257989Z | APIDEMOS-001 | PASS, same approved expectation, one readiness marker reused |
| ce04dd2 | 20261215T1449131472170Z | QA-authored negative control on a temporary profile | Expected WrongCancel, observed Cancel, FAIL_PRODUCT, exit 1 |
| ce04dd2 | 20261215T1449445995488Z | Banking BANK-001, explicit login locator fault | PASS via one verified alternative from an isolated copy of reanalyzed M3 knowledge, AI off |
| ce04dd2 | 20261215T1451057314946Z | Banking BANK-003, ordinary replay | Duplicate posting, exit 1, no controlled fault |
| ce04dd2 | 20261215T1454232541083Z | Quickstart SAUCE-001 after cold boot | Android System UI not responding obscured the catalog, ERROR_INCONCLUSIVE, exit 2 |
| ce04dd2 | 20261215T1457486651128Z | SAUCE-001 after selecting Wait | System UI dialog recurred, ERROR_INCONCLUSIVE, exit 2 |
| ce04dd2 | 20261215T1459477697772Z | SAUCE-001 after restarting System UI | PASS, exit 0 |

Android logged a System UI ANR before app launch. Both interrupted runs have XML showing the blocking system dialog. Wait did not resolve it. On the isolated emulator, Close app on the System UI dialog restarted that Android process. Use a visible cold start as in the UAT guide. Preserve the interrupted result and investigate any recurring device problem before continuing.

The Banking pair shares a package and signing certificate `0bff66043efc1cd2067049973bb0808cedfc69d1add0c336e0decea28cf379dc`. APK hashes differ. Upgrade installation preserves app data, then ordinary regression initializes each test afresh. Only the dedicated check verifies persisted balances and history. This is a version bump, with no schema migration exercised. Offline preflight rejected the real [Sauce 2.3.0 signer mismatch](UPGRADE_PAIR.md).

M6 reanalysis at `ce04dd2` checked run metadata, selected and executed IDs, evidence files, report references, package and APK hashes. The controlled login fault appears only on the recovery run and is excluded from ordinary verdict history. In a new checkout the first occurrence of a known defect is new to that local history. Replayed historical runs and fixtures cover recurring failures.

## Historical evidence and onboarding

Historical results below were checked against local evidence. M3 and M4 references identify integrated milestones, not necessarily the exact checkout used for each historical run.

- M3 (`89b2605`), Banking `20261214T1117307990660Z-replay`. Owner ran OpenAI gpt-6-luna through Hermes, 1 request, 5,695 tokens, PASS. `20261214T1123162949020Z-replay` reused alt-ec56c418 offline, PASS.
- M4 (`be20c64`), Banking all standard `20261214T1330060256725Z-replay`, 7 PASS and BANK-003. All personas on Sauce `20261214T1350000798439Z-replay` had 4 PASS. Banking `20261214T1432327207902Z-replay` had 3 PASS and BANK-P01. Perfectionist checks UI, diligent adds business checks and chaotic interrupts flows. No screen reader was tested. M6 checked combined selection and reporting offline and repeated BANK-P01 on device.
- M5 owner UAT (`7a9cc90`), API Demos `20261215T035233954430Z-exploratory`. 20 actions and five rules. Saved-evidence retry produced five proposals (`discovery-retry-1.json`, `hermes-23.json`, `hermes-23-usage.json`, one proposal request, 8,504 tokens). Owner approved 001 and 004. Replay `20261215T0807311658103Z-replay` passed both without AI.
- M6 (`06ff9b0`) created a blank profile using the APK and rules, then used `-FromRun` without AI on a copied run. Five pending proposals, zero exports. With a copy of the owner's review, only the approved pair exported. Re-export was unchanged. The generated files matched the originals. 002, 003 and 005 remain pending. No shared app navigation, expected values or recovery responses were needed. Suite defaults and historical Sauce fallback are intentional.
- M6 (`ce04dd2`) exercised a new QA case in isolation, preserved a hand edit across export and withdrew the case. Explicit direct selection then failed. Invalid APK, wrong package, missing APK/profile, invalid flag, provider without AI and charter without AI each stopped before execution with exit 2. Offline cases cover missing or conflicting rules, changing rule versions, invalid imports, existing profiles and preservation of manually maintained tests.

- Seven focused offline checks passed on the M6 RC, including `tests_offline/test_m5_discovery.py::test_apk_discovery_without_rules_requires_qa_confirmation`. A fresh profile imported an APK with no rules. Discovery completed with an empty rules list. Export skipped the approved case while its expectation was pending. No test file or suite entry was created. The case exported after QA confirmed the expectation. APK metadata, device and Hermes responses were simulated offline.

## Proposed v1.0 release notes

- Business rules are optional for APK import and discovery. Omit `-Rules` for a new profile without rules. Existing profiles retain saved rules. An unsupported expectation stays `PENDING` until QA independently confirms it. Case approval alone cannot bypass this check.
- Replay approved Android checks without model access. Optional official Hermes Agent supports discovery and action recovery. QA controls expected results. Choose standard cases or opt into a persona.
- Re-export removes withdrawn registrations and updates version-scoped rule metadata. Re-export legacy generated cases before relying on the build guard. Check edited files manually, especially if the legacy generator header was removed before ownership tracking.
- Runner and learner reject unrelated, duplicate and mispaired results. The independent reviewer identified an extra PASS that could enter history. `ce04dd2` closes that path and tests it on analysis and reload. Missing results, empty/all-skipped runs, setup and teardown errors return 2. Product-only failure returns 1. Exit 0 requires a real pass. Individual failures remain visible. Reports identify the differing field, AI usage and evidence.
- Recovery cannot replace the locator of a generated business assertion. Fault injection requires an explicit flag each time. Learning honors the memory root and isolates apps and APK hashes. Upgrade evidence now attributes version code and path to the installed target.
- Setup supports reuse and Python-only validation. Four stale learner fixtures now use the declared package and separately check rejection of foreign IDs. A fixed Python stub reads JSON plans to avoid stale bytecode when file size and timestamp coincide. Rule-change tests now verify regenerated scope. No retries or disabled assertions.

## Handoff

Use the [Vietnamese UAT guide](UAT_M6_VI.md). The owner checkout stays on M5. Of 10,735 files checked against the backup manifest, only the emulator log grew by 1,803 bytes, with the original content intact. The AVD configuration hash matched. Keep APKs, evidence, profiles, memory and credentials local. No speed improvement has been demonstrated.

Approval remains with the owner. After approval, separately authorize branch publication and PR review, verify required checks and the integrated SHA, then decide whether to tag and publish. No M6 push, merge, tag or release has occurred.
