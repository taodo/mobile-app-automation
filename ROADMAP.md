# Mobile App Automation — Roadmap v1.0

Owner scope, 2026-12-14. Read this file before picking work. Use PROGRESS.md for current execution evidence and docs/HANDOVER.md for the overnight baseline. If a task goes beyond the current milestone, flag it to the owner before expanding scope.

## Outcome

A QA engineer can onboard an Android app, add cases from QA requirements or exploratory evidence, and replay selected regression tests on subsequent builds. Appium and pytest execute the checks. Optional API-backed AI helps discovery and recovery. Optional personas vary the test strategy. Hermes learns from every run, including deterministic runs with zero model calls. Business expectations come from QA requirements or independent checks. Learning must never turn an observed defect into an expected result.

## Starting point and order

| Milestone | Status (2026-12-15) | Exit evidence |
| --- | --- | --- |
| M0 Exploratory and replay | Existing tested baseline | Sauce evidence linked to five repeatable pytest cases |
| M1 Reusable runner | **Accepted by owner** — integrated through PR #1 | Suite and case selection, additional QA cases, APK and upgrade checks, AC17 below; `docs/HANDOVER_M1.md` |
| M2 Hermes | **Accepted by owner** — integrated through the M2 pull request: readiness knowledge for any app, retirement, timing, short report; no speed gain shown (`docs/HANDOVER_M2.md`) | Learn, apply, evaluate and retire unsuitable knowledge |
| M3 Optional AI | **Owner UAT passed (OpenAI live), integrated (PR #3, `89b2605`)** — official Hermes Agent 0.22.2 for locator recovery, verified zero-call reuse; Anthropic not verified live (`docs/HANDOVER_M3.md`) | Verified fallback and deterministic reuse |
| M4 Optional personas | **Owner UAT passed, integrated (PR #4, `be20c64`)** (`docs/HANDOVER_M4.md`) | Distinct checks and evidence per strategy |
| M5 Assisted onboarding | **Owner UAT passed with OpenAI, integrated (PR #5, `18c5a44`)** (`docs/HANDOVER_M5.md`) | API Demos from a blank profile. Five proposals, two approved and exported, both passed replay with zero model calls. |
| M6 End-to-end validation | **Implemented, tested and reviewed locally** ([handoff](docs/HANDOVER_M6.md)) | [Owner UAT](docs/UAT_M6_VI.md), integration and release decision pending |

Product vision is in `CORE_VISION.md`. M5 added business rule import and QA review.

The latest local handover used Android 13 / API 33. Both replays used zero model calls.

- Sauce Labs 2.2.0 (25), run 20261213T1532595730272Z-replay. Two passes, three recurring product failures (quantity 1 became 10, crashes at positions 2 and 7), exit 1.
- BankAppDemo 1.0 (1), run 20261213T1536531907020Z-replay. Two passes (transfer and cancellation), exit 0.
- Hermes recognized recurring failures and applied a learned cartBt readiness marker on Sauce. Banking application of knowledge and rejection of a stale marker on an emulator remain unverified. No speed improvement was demonstrated.

## M1 — Reusable Android automation

Complete and validate M1 before starting new M2 work. Reuse the existing PowerShell runner, app adapters, pytest fixtures, evidence and learner. Preserve existing command defaults. The following flags are M1 targets until verified.

Verified locally on branch `feature/m1-reusable-automation-core` (2026-12-14); evidence and limits in
`docs/HANDOVER_M1.md`. Owner UAT pending, not merged. The upgrade proof uses a locally built banking version bump
(`docs/UPGRADE_PAIR.md`); it exercises no data migration.

### M1.1–M1.2 Shared execution and app profiles

- [x] One runner starts the emulator, installs the configured APK, starts Appium, runs pytest and calls the learner for both apps.
- [x] Resolve package, pinned APK/hash, suite locations, defaults and app-specific settings consistently from app configuration. Keep business actions and assertions in the appropriate adapter. Avoid a framework rewrite or moving files solely for layout.
- [x] Preserve existing Sauce and banking commands, -Filter, -ShowWindow and -AppiumPort. Exit 2 for any setup, infrastructure or inconclusive error (missing results included), else 1 for product failures, else 0 with at least one pass (owner decision, 2026-12-14).

### M1.3 APK lifecycle

- [x] Support -Apk for an explicit compatible APK. Keep default builds hash-pinned. Validate file, expected app identity and compatibility before modifying the app. Verify installed package, version name and code before tests. Record the actual input SHA-256 and build throughout evidence, reports and memory.
- [x] Support explicit fresh install and upgrade on the selected test emulator. Scope cleanup to the selected demo. Never silently uninstall on an upgrade error. Keep normal regression test isolation.
- [x] Demonstrate upgrade with two compatible, differently versioned APKs and persistent test data. Seed data in the older build and assert it survives on the newer build before any test reset. A same-version reinstall is a separate check. If a compatible pair is unavailable, record the blocker and leave this criterion open.

### M1.4 Multi-app execution

- [x] Two apps replay through scripts/run_tests.ps1 with separate evidence and memory on the overnight baseline.
- [x] On final code, run Sauce then banking on the same emulator, retaining crash-dialog isolation. Verify app/build attribution and zero model calls. Report any baseline change with evidence.

### M1.5 Suite and case selection

- [x] Add -Suite and -Case (stable exact ID, including parameterized cases). Keep the existing defaults of purchase for Sauce and transfer for banking. Support -Suite all for the selected app and show available suites and case IDs through a documented command.
- [x] Validate selection before app installation or reset. Unknown, empty, incompatible or ambiguous selections must produce a clear error and exit 2. Document filter combinations. Never silently expand a selection.
- [x] Record selected versus executed cases. Deliberately unselected cases must not become missing results, fixes or regressions in Hermes. Preserve historical identities of the seven existing cases.

### M1.6 Add QA-authored cases to an onboarded app

Use a separate banking transfer_validation suite. Reuse the current app profile and existing actions. Trace each test to its case ID, preconditions, input, steps, expected result and source or explicit QA assumption.

| ID | Scenario | Check |
| --- | --- | --- |
| BANK-003 | Confirm again after a completed transfer | Check for duplicate postings on both sides |
| BANK-004 | Zero amount | Check validation, balances and histories |
| BANK-005 | Negative amount | Check input handling and absence of unintended postings |
| BANK-006 | Amount above available balance | Check behavior against the applicable overdraft rule |
| BANK-007 | Exact available balance | Check the boundary with applicable fees and balance rules |
| BANK-008 | Restart after a successful transfer | Verify both balances and matching history survive restart |

- [x] Explore these cases against the local demo. Establish the expected behavior independently. Record unresolved rules as open questions. If the UI prevents an action, assert only what was exercised. Report observed defects as failures.
- [x] Execute the new suite alone, one exact case, both original defaults and all banking cases. Verify selection, evidence and repeatability with AI off. Include negative selection checks and an APK mismatch check. Distinguish fixtures from emulator observations.
- [x] Update README and PROGRESS with actual commands, results, outstanding criteria, integration target and tested revision. Git baseline already exists on GitHub. Reconcile the local folder with it before editing.

### M1.7 Framework genericity (AC17)

Sauce Labs and BankAppDemo are reference apps. A new Android app is onboarded with its own profile, adapter and
tests; shared code does not change.

- [x] AC17: a temporary app that is neither reference app is discovered, listed, selected and run through the real
  hooks and learner in an isolated tree without their configuration, with zero shared-source edits. Proven offline
  with a fake device (`tests_offline/test_ac17_new_app.py`); this is not proof of compatibility with a real APK.
  Guide: `docs/ONBOARDING.md`.

## M2 — Hermes Learn & Improve

- Learn from exploratory, deterministic, failed, inconclusive and recovered runs. Maintain app/build isolation and idempotent re-analysis. Preserve business verdicts and distinguish new, recurring, changed, resolved and incomplete results.
- Trace knowledge from observation to use, verify the postcondition, evaluate retries, timing or reliability, and disable stale knowledge. Show a controlled rejection and safe fallback. Validate the remaining banking and stale-marker gaps. Claim improvement only when supported by comparable runs.

## M3 — Optional API-backed AI and recovery

Follow the slot automation reference for opt-in provider/model selection (OpenAI and Anthropic), environment credentials, call limits, timeout and usage reporting. AI off must work without a key. Try deterministic actions and verified alternatives first. Bound AI suggestions to the intended action, verify the result and record the evidence. Demonstrate a controlled locator change, successful recovery, subsequent zero-call reuse, unavailable API handling and preservation of genuine failures.

## M4 — Optional personas

Default standard regression. Support perfectionist (UI integrity), diligent (business rules and boundaries), chaotic (interruption and recovery), and all. Reuse the same executor. Show distinct actions or assertions and per-persona evidence with AI disabled. Preserve QA expectations.

## M5 — Assisted onboarding and new cases

Given an APK, charter and required demo data, discover screens and actions, export readable app mappings and pytest cases, identify expectations that need QA input, and replay from a clean state with AI off. Demonstrate one verified flow from a blank profile, isolated from existing knowledge. Support additional QA-authored cases on an existing profile without repeating full discovery.

## M6 — Validation and release

Validate existing and fresh profiles, compatible APK changes, app separation, selected suites, AI on/off, persona selection, recovery, recurring defects and Hermes reuse through the normal runner. Supply reproducible commands and evidence. Track IMPLEMENTED, TESTED, REVIEWED, INTEGRATED, UAT_APPROVED and RELEASED separately. Identify unmerged work and dependencies. Owner approval is required for merge, publish and release.

## Scope boundary

Windows, Android emulator, Appium/UiAutomator2, Python/pytest, local evidence and CLI. Keep project data and new tooling on D:. Exclude dashboards, cloud services, integrations, device farms, iOS, performance platforms and development of banking or e-commerce apps. Use existing evidence and proportional checks. Do not create extra milestones or change scope without owner approval.
