# Progress

- **M5 Assisted onboarding — owner UAT in progress** (2026-12-15).
  OpenAI exploration of API Demos 3.1.0 (18) recorded 20 actions in `20261215T035233954430Z-exploratory`.
  Drafting failed with exit 255. Offline retry on a copy retained the full charter, five rules and 20 actions.
  Live `-FromRun`, QA review, export and AI-off replay remain open. See `docs/UAT_M5_VI.md`.
  `scripts\onboard.ps1`: blank profile from an APK, rules and demo data, optional Hermes discovery, `review.md` for QA,
  `-Export` of approved cases, replay with AI off. Blank profile on BankAppDemo 1.0: 2 exported cases PASS, a controlled
  wrong expectation FAIL_PRODUCT, 0 AI calls; QA case added to banking PASS, banking default suite unchanged. Real
  Hermes invoked without credentials stops cleanly. `tests_offline` had 507 passes and one skip (no exported
  API Demos cases). The broader README command also found four pre-existing learner fixture failures reproduced
  on M4. See `docs/HANDOVER_M5.md`.
- M4 integrated through PR #4 (`be20c64`); owner UAT runs recorded in `docs/HANDOVER_M4.md`.
- **M4 Optional personas: implemented, emulator-verified with AI off, owner UAT pending** (2026-12-14). `-Persona`
  selects perfectionist, diligent, chaotic or all; standard runs unchanged (Banking all 7 PASS + BANK-003, Sauce 2
  PASS + 3 known). Banking personas 3 PASS + BANK-P01 new UI finding (unlabelled add button); Sauce personas 4 PASS.
  396 offline tests. `docs/HANDOVER_M4.md`, `docs/UAT_M4_VI.md`.
- M3 integrated through PR #3 (`89b2605`).
- **M3 Optional AI through the official Hermes Agent: owner UAT passed with OpenAI (`gpt-6-luna`, 1 request, 5,695
  tokens, then AI-off reuse with 0 requests); integrated; Anthropic not verified live** (2026-12-14). Emulator:
  regression unchanged with AI off (0 calls); controlled `btn_login` fault recovered by real Hermes 0.22.2 with a
  simulated model, then reused with 0 calls; known product failures unchanged with `-AI`. Paid OpenAI/Anthropic
  not verified. `docs/HANDOVER_M3.md`, `docs/UAT_M3_VI.md`.
- **M2 Hermes Learn & Improve: accepted by the owner** (2026-12-14) after UAT, with a shorter report; integrated
  through the M2 pull request. Emulator: Banking learns and reuses, stale marker rejected, baseline verdicts unchanged,
  247 offline tests. No speed or retry improvement; time is mostly UI commands. `docs/HANDOVER_M2.md`.
- **M1 Reusable Automation Core: accepted by the owner** (2026-12-14), integrated through PR #1. Decisions, details
  and limits: `docs/HANDOVER_M1.md` section 17; owner steps: `docs/UAT_M1_VI.md`. Next milestone at that time: M2.
- Closure changes verified independently and on the emulator. Offline: 214 pass here; 211 pass and 3 skip in a clean copy. Shared core is
  app-independent (AC17, offline fixture); `docs/ONBOARDING.md`.
- `qa_tools/`: standalone offline utilities, tracked, not part of the runner. `evidence/`, `memory/`: local only.
- Open app defects: Sauce 3 known (quantity, two crashes); banking BANK-003 duplicate posting on second Confirm
  (rule approved by the owner for this demo app).
- M2 leftovers, not started: banking does not apply learned knowledge; stale-marker rejection seen only in fixtures.
- Owner UAT (2026-12-14): single case, single known failure, `transfer_validation` suite and all banking suites
  confirmed; see `docs/HANDOVER_M1.md` section 15. Upgrade warning and no-false-green fixes: section 16.
- Observation for M2 (Learn & Improve), not measured or acted on: owner runs took 74 s (BANK-001), 66 s (BANK-003),
  400 s (validation suite), 500 s (all banking). The per-test Appium session and app reset may contribute. Measure
  session creation, reset, login/precondition, UI interaction, waits/retries, evidence and teardown time first.

