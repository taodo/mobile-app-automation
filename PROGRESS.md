# Progress

- **M1 Reusable Automation Core: READY_FOR_OWNER_UAT** (2026-12-14), branch `feature/m1-reusable-automation-core`,
  not merged or pushed. Details, AC01-AC16 and limits: `docs/HANDOVER_M1.md`.
- Tested revision: code at `577b492`; 111 offline tests pass. Shared core is app-independent (AC17, offline
  fixture); guide `docs/ONBOARDING.md`.
- `qa_tools/` (another agent's offline utilities) is untracked, not part of the runner.
- Open app defects: Sauce 3 known (quantity, two crashes); banking BANK-003 duplicate posting on second Confirm
  (judged against a QA assumption the owner should confirm).
- M2 leftovers, not started: banking does not apply learned knowledge; stale-marker rejection seen only in fixtures.
