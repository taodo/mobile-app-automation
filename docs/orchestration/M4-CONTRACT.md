# M4 contract — Optional personas (Lead decisions, 2026-12-14)

Scope (ROADMAP M4): default standard regression; perfectionist (UI integrity), diligent (business rules and
boundaries), chaotic (interruption and recovery), and all. Same executor, distinct observable actions or
assertions, per-persona evidence, AI off. Business assertions and verdicts unchanged.

## How a case belongs to a persona
- A persona case carries exactly one `@pytest.mark.persona("perfectionist"|"diligent"|"chaotic")` besides its
  `@pytest.mark.case(ID)`. Unmarked case = standard. Any other value or two markers = selection error (exit 2).
- Persona cases live in the app's own tests (e.g. `apps/<app>/tests/test_personas.py`) registered in app.json as
  suite `personas`. Core never names an app, a case or a persona test.

## Selection (mda/catalog.py, runner -Persona)
- No -Persona, or `-Persona standard`: exactly today's behaviour; persona-marked cases are never selected by
  any suite (default, named, all) or -Filter. Existing case counts stay the same.
- `-Persona perfectionist|diligent|chaotic`: the persona-marked cases of that persona inside the selected suite;
  with no -Suite the suite is `all`. `-Persona all`: the three extended personas.
- -Filter narrows as today. `-Case` with `-Persona` = error (the case already names one test). `-Case` of a
  persona case alone runs it.
- No case for the chosen persona = SELECTION ERROR, exit 2. Unknown persona value = SELECTION ERROR listing
  standard, perfectionist, diligent, chaotic, all.
- The plan JSON adds `persona` (asked) and `personas` (list, persona of each selected case in plan order). -ListCases appends
  `persona=<name>` to persona cases only; standard lines are unchanged.

## Evidence and report
- run.json `selection.persona` and `selected_personas` {test name: persona}; summary rows keep their verdicts.
- Short report: when the run holds any persona case, one line
  `Persona: perfectionist 2 PASS | diligent 1 PASS, 1 lỗi sản phẩm | chaotic 1 PASS` (counts from summary).
  Standard runs show no persona line. Technical details list the persona next to each test.
- Personas run with or without -AI like any case (AI only acts on a blocked locator).
- M1 exit codes unchanged; Hermes, AI recovery and history comparison unchanged.

## Shared helpers (mda/personas.py, app-agnostic)
- `ui_integrity_issues(xml, width, height)`: list of plain issues for visible elements on a page source: zero
  size or outside the screen, overlapping clickable controls, clickable control with neither text nor
  content-desc nor a resource-id. Apps decide which screens to check and may add their own label checks.
- `interrupt(driver, package, kind)`: `background` (HOME then activate the package), `rotate` (landscape and back
  to the original orientation), recorded by the caller. No app names.

## Ownership
- Codex: mda/catalog.py, mda/session.py, scripts/run_tests.ps1, pytest.ini, scripts/learn.py (persona line and
  details only), tests_offline/test_m4_personas.py.
- Claude worker: mda/personas.py, apps/banking/tests/test_personas.py, tests/test_purchase_personas.py (unique basename),
  apps/*/app.json (`personas` suite), tests_offline/test_m4_persona_helpers.py.
- Lead: emulator, docs, integration. Workers never touch the emulator, evidence/, memory/, or commit.
