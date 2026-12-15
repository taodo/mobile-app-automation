# Handover M5 — Assisted onboarding and new cases

Branch `feature/m5-assisted-onboarding` from `be20c64` (M4 merged through PR #4). Not pushed or merged.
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

## Acceptance evidence (2026-12-15, emulator API 33, AI off on every replay, locator fault plugin off)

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

Offline: 457 passed (M5 tests: `test_m5_discovery.py`, `test_m5_review_export.py`, `test_m5_onboard.py`).

## Not verified / limits

- **Live provider discovery is not verified**: no M5 cost authorisation. Smoke command (owner, OpenAI configured in
  Hermes as in M3; at most 25 requests):
  `.\scripts\onboard.ps1 -App bankdemo -Apk apk\banking\bank-app-demo-1.0-1.apk -Rules .cache\uat-m5\rules.txt -Data .cache\uat-m5\data.txt -Charter "Đăng nhập: tài khoản chưa có bị từ chối, tạo hồ sơ rồi đăng nhập" -AI -Provider openai`
  The quality of real model proposals (steps, checks, rule citations) is therefore unmeasured. Anthropic not verified.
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
