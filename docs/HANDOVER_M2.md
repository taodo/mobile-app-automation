# Handover M2: Hermes Learn & Improve

Status: **accepted by the owner** after UAT run `20261214T0835145098344Z-replay`, with the closure below (2026-12-14). Local branch `feature/m2-hermes-learn-improve`, from the integrated
M1 revision `c48ad40`. Not pushed, not merged, not released. M3 not started. Owner steps: `docs/UAT_M2_VI.md`.

## Owner closure (2026-12-14)

- Report: a short block first (cases, PASS / product failure / other counts, duration, AI calls, failures with new or
  recurring, one Hermes line), everything else under `## Chi tiết kỹ thuật`, one row per marker used. The console
  prints the same block. Checked on BANK-001 (preview of the owner's run) and a real BANK-003 run
  `20261214T0911308849700Z-replay` (FAIL, recurring, exit 1).
- Wording: marker presence, a later passing check and an execution improvement are reported as three separate facts;
  "verified" means only the first two.
- App independence: the Sauce `open_product` knowledge call lives in `apps/saucelabs/pages.py`; `mda/knowledge.py`
  takes the step name as a parameter. No app identity in `mda/` or `scripts/` logic (the M1 default app and a comment
  aside). Nothing removed.
- 247 offline tests.

## Implementation

- `mda/telemetry.py` (new): wraps `driver.execute` once; per-test timing and retry counts to `timing.json`.
- `mda/knowledge.py`: `Observer` learns and checks screen-ready markers for every app at the same seam; the existing
  Sauce `open_product` path is kept and hardened.
- `mda/testing.py`: wires both in; no test or app adapter changed.
- `scripts/learn.py`: observed steps, own-package markers, retirement that survives archiving, verified
  applications, effectiveness comparison, plain-Vietnamese `Hermes` summary in the report and console.
- Tests: `tests_offline/test_m2_learning.py`, `test_m2_telemetry.py`; one M1 fixture aligned (packages in
  `test_multiapp_isolation_fixture.py` now match its XML).
- Docs: `HERMES.md`, README, this file, `UAT_M2_VI.md`, ROADMAP, PROGRESS, `docs/orchestration/M2-CONTRACT.md`.

No new dependency, command, flag or configuration. `MDA_HERMES=off` is an internal switch used for control runs.

Who did what: Claude Sonnet 5.5 (learning, application, evaluation), Codex gpt-6.2-sol (telemetry, contract tests),
each reviewing the other; Lead Claude Sonnet 5.5 (contract, fixture line, emulator runs, docs). Codex found blocking
defects in three review rounds; all were fixed and the last recheck accepted.

## Knowledge lifecycle

Observe (XML before a click and before the next click or Back) → learn (an own-app element on every "after" screen,
on no "before" screen) → apply (one presence check before the next action, same app, build and step) → verify (a
later passing check) → keep as `verified`, or retire on `NOT_MET`. `ERROR` neither promotes nor retires. See
`docs/HERMES.md`.

## Emulator evidence (API 33, `evidence\runs\`, local only)

| Purpose | Run | Result |
| --- | --- | --- |
| Banking observes and learns (BANK-001) | `20261214T0736052056098Z-replay` | PASS; 24 transitions, 13 candidates |
| Banking reuses (3 runs) | `0739290140451Z`, `0740375990462Z`, `0741430971815Z` | PASS; 14 applications each, all held and verified |
| Controls, `MDA_HERMES=off` | `0748501787599Z`, `0749549452646Z`, `0751021363969Z` | PASS |
| Banking all suites | `0752089801590Z` | 7 PASS, 1 FAIL_PRODUCT (BANK-003), exit 1; 113 applications, 0 not met |
| Banking default | `0804473702641Z` | 2 PASS, exit 0; 29 applications |
| Sauce purchase, first | `0800316351570Z` | 2 PASS, 3 known FAIL_PRODUCT; old `cartBt` knowledge reused |
| Sauce purchase, second | `0809481829332Z` | same verdicts; 21 applications, 19 held, 2 during the known crashes |
| Stale knowledge (isolated copy) | `.cache\m2\demo\runs\` `0746394320623Z`, `0747390856162Z` | see below |

Run ids after the first row are shortened; all start with `20261214T`.

Stale knowledge: in a copy of the teaching run and memory under `.cache\m2\demo\`, one learned marker was altered.
Run 1: `NOT_MET`, the test carried on normally and passed, the learner retired the candidate. Run 2: it was not
applied (13 applications instead of 14) and the test passed. Real memory holds no retired candidate. These two runs
used `pytest_main.py` and `learn.py` directly with a separate memory root, not `run_tests.ps1`.

## Performance

BANK-001 total per test, same build and device:

| Mode | Runs (seconds) | Failed lookups |
| --- | --- | --- |
| Hermes off | 58.0, 60.1, 59.4 | 7, 8, 5 |
| Reusing knowledge | 60.6, 58.3, 59.1 | 8, 7, 6 |
| Learning (one run) | 76.2 | 6 |

**No speed or retry improvement.** Verdicts are unchanged. The learning run was slower mostly in session creation
and test setup, with 1.5 s attributed to Hermes; one run cannot separate the causes. Banking all suites took 495 s
(owner measured 500 s on M1).

Where the 495 s went (banking all suites, `timing.json`):

| Part | Seconds | Share |
| --- | --- | --- |
| Clicks, typing, other interaction | 212 | 43% |
| Element lookups | 116 | 23% |
| Other driver commands (reading text, state) | 69 | 14% |
| Session creation | 41 | 8% |
| Evidence capture | 26 | 5% |
| Idle between commands | 20 | 4% |
| Hermes | 5 | 1% |
| Reset and session close | 5 | 1% |

For a later owner decision: reusing sessions could save at most about 10% and would change test isolation, so it is
not justified by these numbers. The larger cost is inside UI commands. Why those are slow was not investigated.

## Acceptance

| AC | Result | How verified |
| --- | --- | --- |
| 01 commands unchanged, no key, no model call | Pass | Emulator |
| 02 learns from deterministic runs | Pass | Emulator |
| 03 exploratory, failed, inconclusive, recovered analysed without unsafe promotion | Pass, partly offline | Failed: emulator. Exploratory: historical evidence. Inconclusive: fixtures only. Recovered: only the `NOT_MET` fallback exists in M2 |
| 04 re-analysis idempotent | Pass | Real run analysed twice, identical output; fixtures |
| 05 app and build isolation | Pass | Fixtures; real memory is separate per app and build |
| 06 partial selection history | Pass | Fixtures; real partial and full runs |
| 07 Banking learns, reuses, verifies | Pass | Emulator |
| 08 Sauce learning still works | Pass | Emulator |
| 09 traceable to source and application | Pass | Real memory: source run, run, step, test, result, verified |
| 10 stale knowledge rejected, fallback | Pass | Emulator, isolated copy |
| 11 assertions and known defects unchanged | Pass | Emulator; no assertion or test edited |
| 12 timing and retries without per-test code | Pass | Emulator |
| 13 comparable evidence; improved, not, insufficient | Pass | Real "no change" and "insufficient"; improved and worse by fixtures only |
| 14 readable report | Pass for content; owner to judge | UAT |
| 15 unfamiliar app, no shared-code change | Pass (offline) | Fixtures; not proof for a real third APK |
| 16 no new app-specific hardcoding | Pass | Search of `mda\` and `scripts\`; Codex review. Pre-existing Sauce default app remains |
| 17 M1 regression and exit codes protected | Pass | 245 offline tests; emulator exit codes |
| 18 baseline works without usable knowledge | Pass | Emulator (off, none, stale); damaged files by fixtures |

## Limitations

- Readiness is a check before the next action, not a wait and not a speed-up. No locator substitution, no timing
  changes.
- A candidate is fixed by the first run that taught it, and one `NOT_MET` retires it for good, so a single slow
  screen can retire a good marker.
- Observing adds a page read before an unseen click, and every applied step adds one lookup. A control that vanishes
  within that time could be affected; none did in the demo apps.
- Gestures, scrolling searches, scripts and app restarts drop the current observation.
- The Sauce `open_product` path still waits up to 20 s for a stale marker, once per run.
- The comparison counts older runs made before this milestone as runs without knowledge (duration only).
- The stale demo exercised the shared observer path, not the Sauce adapter path.
- `docs/orchestration/M2-CONTRACT.md` is the working contract; this file and the code are authoritative.

## Git and data

Commit: see `git log c48ad40..` on the branch. `evidence\` and `memory\` are local and untracked; the M1 backup
`.cache\backup-20261214-integrated\` is unchanged. The M2 runs added run folders and rewrote `memory\*.json` and
`evidence\report.md`.
