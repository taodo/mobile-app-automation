# Progress

- **M1 Reusable Automation Core: READY_FOR_OWNER_UAT** (2026-12-14), branch `feature/m1-reusable-automation-core`,
  Draft PR to `main`, not merged. Details, acceptance matrix and limits: `docs/HANDOVER_M1.md`; owner steps:
  `docs/UAT_M1_VI.md`.
- Runtime code tested on device at `577b492` (unchanged since). Offline: 126 pass here; 123 pass and 3 skip with
  stated reasons in a clean clone. Shared core is app-independent (AC17, offline fixture); `docs/ONBOARDING.md`.
- `qa_tools/`: standalone offline utilities, tracked, not part of the runner. `evidence/`, `memory/`: local only.
- Open app defects: Sauce 3 known (quantity, two crashes); banking BANK-003 duplicate posting on second Confirm
  (judged against a QA assumption the owner should confirm).
- M2 leftovers, not started: banking does not apply learned knowledge; stale-marker rejection seen only in fixtures.
