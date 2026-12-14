# AC17: framework reusability (Worker B)

Onboard a temporary app that is neither Sauce Labs nor banking, using ONLY `docs/ONBOARDING.md` as the guide.
Do not copy and rename an existing adapter; no new mobile app; offline only (fake device/driver boundary, label
evidence FIXTURE). You must NOT edit shared code (`mda/`, `scripts/`, `pytest.ini`) or the reference apps: if
onboarding needs such a change, that is an AC17 finding: report it, do not fix it. Do not touch `qa_tools/`,
the emulator or Appium (the Lead is running device acceptance). Do not commit.

Deliver `tests_offline/test_ac17_new_app.py`: it builds the temporary profile/adapter/tests in an isolated tree on
D: (tmp_path), with NO Sauce or banking configuration present, and verifies through the normal interfaces
(run_tests.ps1 listing/rejection, mda.catalog, the real pytest hooks, scripts/learn.py): discovery, profile
loading, package and activity reaching the driver, suite discovery, case listing, exact case selection, evidence
destination, memory isolation (also against another app's data with the same test name), unknown-app rejection.
Also write `evidence/acceptance/m1-ac17/REPORT.md`: commands, results, `git diff --stat HEAD -- mda scripts
pytest.ini apps tests` (expected empty), files a new app needs, every place where ONBOARDING was wrong or
insufficient, and what this offline test does not prove.
