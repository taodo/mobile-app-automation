# Handover M4 — Optional personas

Status: implemented and verified on the emulator (API 33, emulator-5580) with AI off; owner UAT pending. Branch
`feature/m4-optional-personas`, based on the integrated M3 merge `89b2605`. Not pushed, not merged.

## What changed
- `-Persona standard|perfectionist|diligent|chaotic|all` in `scripts/run_tests.ps1`. Without it, or with
  `standard`, selection is unchanged (24 existing selections compared against `89b2605`: same node IDs).
- A persona case is an ordinary app case with one `@pytest.mark.persona(name)`, registered in the app's `personas`
  suite. Standard selections never pick it. `all` = the three extended personas. Errors (unknown persona,
  `-Persona` with `-Case`, no case for that persona) stop with exit 2 before the emulator starts.
- `mda/catalog.py` selection and plan (`persona`, `personas` list); `mda/session.py` records `selection.persona` and
  `selected_personas` in run.json; `scripts/learn.py` adds one report line `Persona: ...` and the persona per test in
  the details. Exit codes, Hermes, AI recovery unchanged; personas may run with `-AI` like any case.
- `mda/personas.py` (app-agnostic): `ui_integrity_issues(xml, w, h)` (visible elements on screen, no overlapping
  clickables, clickables labelled; hidden subtrees pruned) and `interrupt(driver, package, kind)` (background and
  resume, rotate).
- Cases (app tests only):

| Case | Persona | Distinct action or assertion |
|---|---|---|
| BANK-P01 | perfectionist | UI integrity on login, accounts, transfer, history; key controls labelled |
| BANK-P02 | diligent | 0.01 posts exactly on both sides with matching history |
| BANK-P03 | diligent | after posting 100.00, one cent above the remaining balance is rejected; one transfer only |
| BANK-P04 | chaotic | background before and after confirm; exactly one posting |
| SAUCE-P01 | perfectionist | UI integrity on catalog, detail, cart, login, shipping, review; key labels |
| SAUCE-P02 | diligent | price sort keeps every (product, price) seen before sorting, non-decreasing over the whole catalog |
| SAUCE-P03 | diligent | each of the five starred shipping fields, omitted alone, blocks checkout with its error |
| SAUCE-P04 | chaotic | background on cart and review, Back and reopen; cart kept, one order empties the cart |

## Evidence (AI off, 0 model calls)
| Command | Run | Result |
|---|---|---|
| `-App banking -Persona all` | `20261214T1320459360374Z-replay` | 3 PASS, BANK-P01 FAIL_PRODUCT, exit 1; `Persona: perfectionist 1 lỗi sản phẩm \| diligent 2 PASS \| chaotic 1 PASS` |
| `-App banking -Persona chaotic` | `20261214T1326103470897Z-replay` | BANK-P04 only, PASS, exit 0 |
| `-App banking -Case BANK-P01` (final helper) | `20261214T1343487441742Z-replay` | FAIL_PRODUCT: `accounts/floating_action_btn` has no text or content-desc |
| `-App banking` | `20261214T1327415340623Z-replay` | 2 PASS, exit 0, no persona line |
| `-App banking -Suite all` | `20261214T1330060256725Z-replay` | 7 PASS + BANK-003 known FAIL, exit 1 |
| `-Persona all` (Sauce) | `20261214T1350000798439Z-replay` | 4 PASS, exit 0 |
| `-Persona diligent` (Sauce, final P02) | `20261214T1356214783325Z-replay` | SAUCE-P02, SAUCE-P03 PASS, exit 0 |
| Sauce default | `20261214T1345000186830Z-replay` | 2 PASS + 3 known FAIL, exit 1 |

Offline: 396 tests pass (25 selection/report tests, helper tests with fixture XML). Review: Codex GPT-6.2 Sol
reviewed the Claude side four rounds (shipping fields, hidden subtrees, sort duplicates, scroll seam: all fixed);
Claude Sonnet 5.5 reviewed the Codex side (accepted; plan `personas` changed to a list for PowerShell 5.1).

## Owner UAT (2026-12-14)
- `20261214T1423318950054Z-replay` (owner): Banking `-Persona all`, 3 PASS + BANK-P01 FAIL_PRODUCT, exit 1, 0 model
  calls. The M3 controlled `btn_login` fault was still loaded; the verified alternative `alt-ec56c418` was reused
  successfully in all four cases: personas work with learned locators while AI is off.
- `20261214T1432327207902Z-replay` (Lead, clean PowerShell, no fault plugin): same command, 3 PASS + BANK-P01
  FAIL_PRODUCT, exit 1, 0 model calls, no locator reuse and no controlled-fault label. Assertions unchanged.

## Findings and limits
- BANK-P01 reports a new UI finding: the accounts screen's add button has no accessible label. QA decides whether
  this is a defect; the assertion is not weakened.
- An earlier SAUCE-P02 failure (`20261214T1339223956911Z-replay`) was ours: the catalog kept its scroll offset
  after sorting. Fixed in the test; the app was not at fault.
- Both apps lock portrait, so no case uses `rotate`. SAUCE-P02 takes about 3 minutes (small scroll steps).
- Offline: `test_run_result.py::test_any_case_id_is_matched_against_the_plan` fails intermittently (about 1 in 6
  runs) on M3 `main` as well as on this branch; it is an existing runner-stub test, not caused by M4. A clean clone
  of this commit passed 396/396 on two of three full runs.
- Sauce chaotic proves the visible outcome (confirmation, empty cart); it cannot see a duplicate order hidden inside
  the app. The banking chaotic case counts postings directly.
