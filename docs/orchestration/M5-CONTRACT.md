# M5 contract — Assisted onboarding and new cases

Lead: Claude Opus 5.5. Workers: Claude Sonnet 5.5 (A: discovery, B: rules/review/export). Review: Codex.
Branch `feature/m5-assisted-onboarding` from `be20c64` (M4 on main). Shared code stays app-agnostic: no package,
locator, case ID, label or business rule of a demo app in `mda/` or `scripts/`.

## QA flow (the whole UX)

```powershell
# A. new APK: blank profile, discovery (AI optional), review file
.\scripts\onboard.ps1 -Apk D:\apks\my.apk -App myapp -Charter "Đăng nhập và chuyển khoản" -Rules rules.txt -Data data.txt -AI
#    QA edits apps\myapp\review.md: fill/confirm expectations, set "status: approved"
.\scripts\onboard.ps1 -App myapp -Export
.\scripts\run_tests.ps1 -App myapp -Case MYAPP-001          # AI off, normal runner
# B. existing app: QA writes one case block in apps\<app>\review.md (same format), then the same -Export and -Case
```

Without `-AI`, onboarding creates the profile and a review file with one commented example block; nothing is
discovered. `onboard.ps1` (Lead) is a thin wrapper: env/emulator/Appium helpers already used by run_tests.ps1, then
`python -m mda.onboard ...`. Exit 0 ok, 2 setup/inconclusive.

## Files and owners

| File | Owner |
|---|---|
| `mda/discovery.py` (new), `mda/hermes_agent.py` (add `next_action`, `propose_cases`; keep `suggest` unchanged) | A |
| `tests_offline/test_m5_discovery.py` | A |
| `mda/rules.py`, `mda/review.py`, `mda/export.py`, `mda/steps.py` (new), `mda/apk.py` (add launchable activity) | B |
| `tests_offline/test_m5_review_export.py` | B |
| `mda/onboard.py` (new, CLI glue), `scripts/onboard.ps1`, docs, emulator demo | Lead |

Do not edit files you do not own; ask the Lead.

## Rules file (`-Rules`, UTF-8 text)

```
# one rule per line; blank lines and # comments ignored
RULE LOGIN-01: Đăng nhập đúng mở danh sách tài khoản.
RULE TRF-01 topic=transfer-limit: Chuyển khoản lớn hơn số dư bị từ chối.
RULE TRF-02 topic=transfer-limit build=1.1: Cho phép thấu chi đến 500.
```

`mda.rules.load(paths, build) -> {"rules": [Rule], "conflicts": [Conflict], "errors": [str]}`
- `Rule = {"id", "text", "file" (name only), "line", "topic" or None, "build" or None}`; ID `[A-Za-z0-9_.-]+`.
- Applies when `build` is None or equals the APK versionName. Non-applicable rules are dropped.
- Conflict = applicable rules sharing a topic with different text, or one ID defined twice with different text:
  `{"rules": [id, id], "question": "<both statements quoted, ask QA which applies>"}`.
- Malformed lines are reported in `errors` with file:line, never silently ignored.

## Data file (`-Data`, UTF-8 `name=value` lines)

Demo inputs (users, passwords, amounts). Values never reach the model, the review file or the report: the model
and the review see `{name}` placeholders; discovery and generated tests substitute locally. Stored for replay as
`apps/<id>/data.txt` (app-specific, may hold demo credentials, same as existing adapters).

## Action grammar (discovery, review steps, generated tests)

Locators: `id=<suffix or full id>`, `aid=<content-desc>`, `text=<exact text>`, `xpath=<expr>` (explore.py syntax).

| Step | Meaning |
|---|---|
| `tap <locator>` | wait clickable, click |
| `type <locator> \| <value>` | value is literal or `{name}` from data |
| `scrollto <exact text>` | UiScrollable into view |
| `back` | Android back |
| `swipe up\|down` | |

Checks: `expect visible <locator>`, `expect absent <locator>`, `expect text <locator> = <value>`.

## Discovery (A)

`python -m mda.discovery --app <id> --charter <text> [--rules f]... [--data f] [--steps 20] [--calls 25]
[--timeout 120] [--provider p] [--model m]` with `MDA_SERIAL`, `MDA_APPIUM` set; prints the run id; exit 0 even on
an early stop (the stop is recorded), 2 only when it cannot start.
- Reuse explore.py mechanics (session, observe, evidence) and the M3 Hermes launcher/profile/usage/redaction.
  Hermes profile `mda-<app>`; toolsets memory,skills only; no shell or code.
- Each turn Hermes gets: charter, applicable rules (id + text), data names (not values), screen summary,
  last actions with results. It answers one JSON action from the grammar above, or `done`.
- The runner validates before acting: grammar, locator present on the current screen, value is literal or a known
  `{name}`. Invalid answers are recorded and count against the call budget; two invalid in a row stops.
- Stops: `done`, step limit, call limit, Hermes unavailable/timeout/invalid, app crash (own_crash). Partial
  evidence is always kept.
- After stopping (if at least one DONE step and Hermes is available), one `propose_cases` call returns cases.
- Writes `evidence/runs/<run>/discovery.json` after every step (shape below). Run kind `exploratory`, meta
  `discovery: true`, `model_calls`, `ai_involved: true`.

```json
{"app_id": "x", "build": "1.0 (1)", "charter": "...", "status": "done|stopped", "stop_reason": "...",
 "rules": [Rule], "conflicts": [Conflict], "data_names": ["user"],
 "steps": [{"seq": 3, "step": "tap text=LOGIN", "label": "...", "result": "DONE|ERROR|REJECTED",
            "error": null, "evidence": ["003-x.png", "003-x.xml"], "reason": "<Hermes, inferred>"}],
 "proposals": [{"title": "...", "goal": "...", "steps": [3, 4, 5],
                "expects": [{"check": "expect visible text=Accounts", "rule": "LOGIN-01", "reason": "..."}],
                "questions": ["..."]}],
 "explored": "<one line: how far discovery got>", "usage": {"agent_invocations": 0, "api_calls": null}}
```
`steps` in a proposal are seqs of DONE steps of this run. A proposal is accepted only if every seq is a DONE step and
every check parses; otherwise kept with a question. `rule` must be an applicable, non-conflicting rule ID, else null.

## Review file `apps/<id>/review.md` (B)

`mda.review.merge(app_id, discovery_json_path=None)` creates or extends the file; `mda.review.parse(path)` returns
cases or line-numbered errors. One block per case:

```
## CASE MYAPP-001: Đăng nhập thành công
status: pending
goal: QA đăng nhập bằng tài khoản demo.
source run: 20261215T...-exploratory (steps 3, 4, 5)
step: type id=edt_username | {user}
step: tap text=LOGIN
expect visible text=Accounts | rule LOGIN-01 (rules.txt:2)
expect text id=lbl_total = 100.00 | QA
observed: steps 3-5 DONE; evidence 005-after-login.png
hermes: <inferred reason, informational>
question: <open question, blocks export until removed>
```
- Update (Codex review): every discovery-proposed expect is `PENDING` or `PENDING rule <ID> (<file>:<line>)`; QA deletes PENDING or writes QA.
- `status: pending|approved|rejected`. Source of every expect: `rule <ID> (<file>:<line>)`, `QA` (QA confirmed it
  explicitly) or `PENDING`. Discovery never writes `QA`; an expect without an applicable rule is `PENDING`.
  Conflicts produce `PENDING` plus a `question:` quoting both rules.
- IDs: `<APP_ID upper, non-alnum -> ->-NNN`, next free number across review.md and existing case markers.
- Merge is idempotent: a proposal already present (same steps text and source run) is not appended again;
  existing blocks are never rewritten.
- Observed actual values are shown only on `observed:` lines; never copied into an expect.

## Export (B)

`mda.export.run(app_id)` → exports `approved` cases with no `PENDING` expect and no `question:`; prints one line per
case (exported / unchanged / skipped + reason).
- One file per case `apps/<id>/tests/test_<case id lower, _>.py`; markers `case`, `origin(run, steps, finding)`.
  Header line `# generated by mda.export sha256=<hash of body>`: if the body was edited by QA, the file is kept and
  reported; never silently overwritten. A case ID already used by another test file is refused.
- Generated tests use `mda.steps` only (fixture `app` built on `mda.testing.app_session`, a `Steps` class built on
  `mda.screen.Screen.check` so mismatches are ProductFailure with structured evidence; waits via existing
  WebDriverWait; `{name}` from `apps/<id>/data.txt`).
- Files are added to suite `qa` in app.json (created if missing). For a new profile `default_suite` is `qa`.
  Existing suites and default are not changed.
- New profile (`mda.export.create_profile(app_id, apk_path)`): app.json from `apk.inspect` (package, launchable
  activity, sha256, apk path as given), a free appium_port not used by other profiles, `suites: {"qa": []}`,
  `tests/conftest.py` with `app_hooks('<id>')`. Refuses to overwrite an existing profile.

## Acceptance (Lead)
Blank profile on a real APK under a new app id with isolated `MDA_MEMORY` and Hermes profile; locator fault off;
runs labelled normal / fixture / controlled mismatch. Live provider only with owner cost authorisation; otherwise
one smoke command is handed over.
