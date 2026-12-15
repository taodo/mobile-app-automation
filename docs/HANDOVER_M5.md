# Handover M5 — Assisted onboarding and new cases

**Owner UAT passed on 2026-12-15** for the OpenAI workflow on Android API Demos. Tested revision `7a9cc90`.
Branch `feature/m5-assisted-onboarding` from `be20c64` (M4 merged through PR #4) awaits owner approval for
integration into `main`. No push, PR, merge or release yet.

Lead Claude Opus 5.5; Claude Sonnet 5.5 workers (A: discovery and Hermes bridge, B: rules, review, export, replay
runtime); Codex GPT-6.2 Sol independent review. Contract: `docs/orchestration/M5-CONTRACT.md`.

## What QA does

```powershell
.\scripts\onboard.ps1 -App myapp -Apk D:\apks\my.apk -Rules rules.txt -Data data.txt   # blank profile + review file
.\scripts\onboard.ps1 -App myapp -Charter "..." -AI [-Provider openai|anthropic]        # AI discovery -> review.md
#   edit apps\myapp\review.md: confirm expectations, status: approved
.\scripts\onboard.ps1 -App myapp -Export                                                 # approved -> pytest files
.\scripts\run_tests.ps1 -App myapp -Case MYAPP-001                                       # replay, AI off
```

Flow B (existing app): write one block in `apps\<app>\review.md`, `-Export`, `run_tests.ps1 -Case <ID>`.
Vietnamese owner guide: `docs/UAT_M5_VI.md`.

## How it works

- Profile: `mda/export.create_profile` builds `app.json` from the APK (package, launchable activity, hash, free
  Appium port, suite `qa`) and a generic `tests/conftest.py`. Rules and data are copied into `apps/<id>/rules/` and
  `apps/<id>/data.txt`; an existing file with other content is never overwritten.
- Rules (`mda/rules.py`): `RULE <ID> [topic=..] [build=<versionName>]: text`, one per line. Rules outside the
  installed build are dropped; same topic or same ID with different text is a conflict shown as a QA question.
- Discovery (`mda/discovery.py`): official Hermes Agent through the M3 launcher, profile `mda-<app>`, toolsets
  memory and skills only, limits 20 steps, 25 calls (one kept for case proposals), 120 s per call. Each turn Hermes
  gets the charter, applicable rules, data names, a masked screen summary and the last actions; it answers one action
  (tap, type, scrollto, back, swipe, done). The runner checks the grammar, that the locator is on the current screen
  and that values are literals or `{name}`, then executes through Appium with the explore.py mechanics. Data values
  are masked everywhere the model or the records see them. `discovery.json` is rewritten after every step; any stop
  (limit, invalid answers, Hermes unavailable or timed out, crash) keeps the evidence.
- Review (`mda/review.py`): one block per case with goal, steps, expects with source (`rule ID (file:line)`, `QA`,
  `PENDING`), observed evidence, Hermes notes and questions. Discovery never produces an exportable expect: every
  proposed check is `PENDING`, shown as `PENDING rule <ID> (<file>:<line>)` when Hermes cited an applicable rule. QA
  confirms by deleting `PENDING` (the rule must exist in `apps/<id>/rules`, apply to the build and be undisputed) or
  by writing `QA`. Merging the same discovery again adds nothing; existing blocks are never rewritten.
- Export (`mda/export.py`): only `approved` cases without `PENDING` or `question:`; one readable test per case with
  `case` and `origin` markers and a hash header. A file edited by QA is kept; a case ID that the normal pytest
  collection already finds in the app is refused.
  Tests run on `mda/steps.py` (shared fixture `app`, mismatches are product failures with evidence).

## Owner UAT — Android API Demos 3.1.0 (18)

The owner imported a previously unknown APK as the blank profile `apidemos` and supplied five Alert Dialogs
rules. Discovery and replay recorded the same package (`io.appium.android.apis`), build and APK SHA-256.
The paths below refer to local evidence. The APK, profile, review, generated tests, evidence and memory stay outside Git.

1. **Discovery.** In `evidence/runs/20261215T035233954430Z-exploratory/`, `discovery.json` records 20 completed
   emulator actions and the step limit. Hermes used OpenAI `gpt-6-luna`. The first drafting attempt failed in
   the Windows launcher (`hermes-22.json`, exit 255). The original discovery file retained its SHA-256.
2. **Live retry.** In the same directory, `discovery-retry-1.json` references `discovery.json` and retains its
   charter, rules and steps. `-FromRun` produced five proposals without repeating discovery. `hermes-23.json`
   records exit 0 from the official installation. `hermes-23-usage.json` records one OpenAI `gpt-6-luna`
   request and 8,504 tokens for drafting alone.
3. **Review and export.** The owner approved two cases in `apps/apidemos/review.md`. Only those cases were
   exported to `apps/apidemos/tests/` and registered in suite `qa` in `apps/apidemos/app.json`.

| Case | Owner decision | Check or remaining question |
|---|---|---|
| APIDEMOS-001 | Approved, exported, PASS | Open the dialog and check that Cancel is visible (`DIALOG-01`, steps 3, 4, 5). |
| APIDEMOS-002 | Pending | Which observable result proves confirmation? |
| APIDEMOS-003 | Pending | Dismissal alone cannot distinguish cancellation from confirmation. |
| APIDEMOS-004 | Approved, exported, PASS | Dismiss the dialog, reopen it from the previous screen and check that Cancel is visible again (`DIALOG-04`, steps 3, 4, 7, 8, 21). |
| APIDEMOS-005 | Pending | How should QA verify that repeated opening and closing did not crash the app? |

**Deterministic replay.** In `evidence/runs/20261215T0807311658103Z-replay/`, `run.json` shows suite `qa`
selected and executed exactly APIDEMOS-001 and APIDEMOS-004 with AI off and zero model calls. `summary.json`
links both results to the discovery steps. `junit.xml` confirms two passes with no failures, errors or skips.
`result.txt` records exit 0 and `pytest.log` reports 27.56 seconds.

`evidence/reports/apidemos/report-20261215T0807311658103Z-replay.md` records two new screen-readiness
candidates and no prior knowledge reuse. This run provides no evidence of a speedup or fewer retries.

## Earlier acceptance evidence (2026-12-15, emulator API 33, scripted discovery)

APK: BankAppDemo 1.0 (1), `apk/banking/bank-app-demo-1.0-1.apk`, onboarded as the blank profile `bankonb` with
isolated `MDA_MEMORY` and `HERMES_HOME` under `.cache\m5\demo`. Limits: same APK as an existing demo; the model in
the discovery run is a scripted fixture.

| Run | Kind | Result |
|---|---|---|
| `20261215T020010671008Z-exploratory` | Lead reconnaissance with explore.py (no AI) | UI of login and create-profile screens |
| `20261215T020155016248Z-exploratory`, `20261215T020330895771Z-exploratory`, `20261215T0212006651110Z-replay`, `20261215T0212350450256Z-replay` | first pass before the review fixes (fixture bug, then the same results as below with the older review format) | superseded |
| `20261215T023432847680Z-exploratory` | **discovery on a new blank profile, scripted fixture model** (`.cache\m5\demo\fake_hermes.py`) | 12 real device steps, done; 2 proposals; every expect PENDING (LOGIN-01/02 cited), PWD-01/02 conflict and an open question; export before QA: both skipped |
| `20261215T0235323817092Z-replay` | normal replay `-App bankonb -Case BANKONB-001` | PASS, exit 0, AI calls 0 |
| `20261215T0235528369644Z-replay` | normal replay `-App bankonb` (suite qa) | 001, 002 PASS; 003 **controlled mismatch** FAIL_PRODUCT (expected kept), exit 1, AI calls 0 |
| `20261215T021727800773Z-exploratory` | **real Hermes 0.22.2**, empty isolated home, no credentials | Hermes invoked, profile `mda-bankonb` created, exit 1; discovery stopped with launch evidence, exit 0 |
| `20261215T0214337700650Z-replay`, `20261215T0244133384417Z-replay` (final code) | flow B: QA case `-App banking -Case BANKING-001` | PASS, exit 0, AI calls 0 |
| `20261215T0215036573042Z-replay` | flow B: old suite `-App banking` | BANK-001, BANK-002 PASS, exit 0 |

QA decisions in the demo (Lead acting as QA): approved 001 and 002, deleted `PENDING` on the rule-cited checks,
confirmed the observed text as `QA`, removed the questions, added 003 with a deliberately wrong expected text. Re-export: all `unchanged`; merging the same discovery
again: 0 added, file unchanged. Data values were found in no review file, generated test, `discovery.json`,
`hermes-N.json` or report. The demo files are not committed; copies are in `.cache\m5\demo\archived-v2` (and `archived` for the first pass).

App-specific files created by onboarding (all under `apps/<id>/`): `app.json`, `data.txt`, `rules/*.txt`,
`review.md`, `tests/conftest.py`, `tests/test_<id>_NNN.py`; flow B adds `review.md`, a test file and suite `qa` to the
existing `app.json`. Shared code holds no package, locator, case ID or rule of a demo app.

Offline: 457 passed at the first M5 commit; 500 passed, 1 skipped after the owner UAT fix (M5 tests: `test_m5_discovery.py`, `test_m5_review_export.py`, `test_m5_onboard.py`).

## Owner UAT fix (2026-12-15): API Demos 3.1.0, run `20261215T035233954430Z-exploratory`

Real OpenAI discovery (gpt-6-luna) on a blank `apidemos` profile: 20 real actions on Alert Dialogs, then case
drafting failed (`hermes-22.json`: exit 255, empty answer), no proposals.

- **Root cause (reproduced offline).** `hermes.cmd` carries a ~9,180-character bootstrap line ending in `%*`.
  cmd.exe refuses a batch line past about 16,383 characters after expansion; the drafting prompt (6,587 characters,
  outer command 7,411) crossed it. Our guard measured only the outer command (limit 7,500). A same-length fake
  launcher passes at 7,219 and fails at 7,431.
- **Fix.** Hermes is started through the launcher's published runtime command (`--print-runtime-command`), directly,
  without cmd.exe (limit ~32,000); a launcher without it keeps the batch path with a limit taken from its own line
  length. Failures record the exit code and the last stderr line (masked). Timeouts end the process tree.
- **Recovery without exploring again.** `onboard.ps1 -App <id> -FromRun <run> -AI` rebuilds the done steps and the
  screen texts from the run's stored (masked) XML and asks Hermes once to draft cases. It checks app, package and the
  recorded build, writes `discovery-retry-K.json` and `hermes-N.json` next to the original files and never rewrites
  them; a second run makes no model request. Without `-AI` it only uses drafts already made.
- **Outcomes.** Proposals (complete or partial), drafting failed (reason + exact retry command, exit 2), no eligible
  flows (exit 0), Hermes unavailable (exit 2). No "approve" hint without cases.
- **Usage.** Partial counts stay partial: `21 confirmed model request(s), 1 invocation(s) with unknown usage`;
  `run.json` keeps `model_calls` (known) and `model_calls_unknown`.
- **Exploration.** Each turn gets the completed steps with counts and the actions left; Hermes is told not to repeat
  a covered path and to finish when the charter has evidence. Conflicting rules never reach the model.
- **Environment corrected with owner approval.** Removed only the demo bin entry from user PATH. The project
  respects `MDA_HERMES_CMD`, then prefers `D:\DevTools\Hermes\home\bin\hermes.cmd` over inherited PATH entries.
  The bare `hermes` command still resolves to a separate C: executable. Hermes 0.22.2 uses its existing managed
  Python 3.14.7 on C: and code from `D:\DevTools\Hermes\source`. Created `home\profiles\mda-apidemos` under
  the official installation. Both it and `mda-banking` report `auth.adopt_external_logins=false`.
- **Retry checks.** The prompt retains all 523 charter characters, 5 rules and 20 completed steps. A scripted
  answer on a copy of the run produced one pending case from two identical drafts. QA sees preconditions, step
  references, reasons and open questions. Export skipped the pending case. Reuse with or without `-AI` reported
  zero new requests. All 88 source files were unchanged. Inconsistent app/build records stop the retry.
- **Offline results before owner export.** `tests_offline` had 507 passes and one skip because API Demos had
  no exported cases yet. The broader README suite had 527 passes, the same skip and four failures in
  `hermes/tests/test_learn.py`. The same four failed on `be20c64`. Fixture resource IDs use different package
  names from the run metadata, so the learner excludes them. The learner and its fixtures are unchanged.
- Codex GPT-6.2 Sol reviewed (`.cache\m5\fix\codex-review*.md`).

## Not verified / limits

- Owner acceptance covers the OpenAI workflow and the two approved cases. Three drafts still need QA decisions.
  Anthropic has not been tested live. The retry reused the original actions, so the effect of the new progress
  hint on repeated actions remains unmeasured.
- Without `-AI` nothing is discovered: QA writes cases in `review.md` (flow B format).
- Local screenshots, XML hierarchies and `appium.log` can show demo data; they never go to the model, review, tests
  or report.
- A PowerShell binding error (a parameter without its value) exits 1 before the script runs, as in `run_tests.ps1`.
- Export rewrites `app.json` formatting when it adds suite `qa` (content of other suites unchanged).
- The grammar has no hide-keyboard or wait step; a screen that needs more stays a QA edit of the generated test.
- Export is conservative with near-identical case IDs (`X-003` and `X_003` map to one file name): it skips them with a
  reason, even when one of them is already used by another test file; rename the case ID in `review.md`.
- Codex review: six rounds; all blocking findings fixed except the conservative skip above (accepted by the Lead,
  `.cache\m5\codex-review-6.md`).
