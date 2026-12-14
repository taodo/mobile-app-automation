# M3 contract: optional AI recovery through the official Hermes Agent

Branch `feature/m3-hermes-agent-integration` (from the integrated M2 merge `5e50aad`). Workers edit only their own files,
never commit or push, never use the emulator or adb (the Lead does). TEMP/TMP = `D:\Project\mobile-app-automation\.cache\tmp`.
No new Python dependency. Shared code stays app-agnostic (no package, id, label, case id or prompt of any app).

## Official Hermes (do not re-implement it)

NousResearch hermes-agent v0.22.2, installed at `D:\DevTools\Hermes` (launcher `D:\DevTools\Hermes\home\bin\hermes.cmd`;
`hermes.exe` is blocked by Windows Application Control). Documented interfaces used, nothing else:

- `hermes profile create <name> --no-alias --no-skills`: an isolated home (own config.yaml, .env, memory, skills,
  sessions) under the install's `profiles\`. One profile per app: `mda-<app_id>`. Created automatically on first AI use.
  Its `config.yaml` gets `agent.disabled_toolsets` = every toolset except `memory` and `skills` (Hermes keeps its own
  memory and skill learning; no terminal, file, web, browser, code, delegation, vision, etc.).
- One-shot: `hermes -p <profile> -z "<fixed instruction>" [--provider P] [--model M] --usage-file <run>\hermes-<n>-usage.json`
  with the sanitized context in the -z argument (also on stdin; the installed -z reads only the argument), cwd = an empty work dir (no AGENTS.md injection). Exit 0 = completed; usage file gives
  api_calls, tokens, model, provider, session_id, even on failure.
- Providers: `-Provider openai` -> `openai-api` (OPENAI_API_KEY), `-Provider anthropic` -> `anthropic` (ANTHROPIC_API_KEY).
  No provider/model given: the profile's own Hermes configuration decides. Keys only from the environment or the
  profile's .env; never read, printed, logged or put into a prompt.

## Runtime flow (generic, at the driver.execute seam that telemetry already wraps)

On a singular FIND_ELEMENT that raises NoSuchElement (never find_elements, never other commands), once the same
locator has been missing continuously for >= 5 s with no move in between (all paths below, local reuse included);
a substituted element serves actions only, never value reads (text, attribute, property, rect):
1. Verified local alternative for (app, build, original locator) in knowledge.json -> try it once; record step
   `action=reuse_locator`, result PASS/NOT_MET, model_calls 0. PASS returns that element to the adapter.
2. Else, only when AI is on, the same locator has failed continuously for >= 5 s in this test (documented default),
   the per-run call budget is not used up (default 3, env MDA_AI_MAX_CALLS) and the app under test has not crashed:
   call `hermes_agent.suggest(...)`. Validate: strategy in {id, accessibility id, -android uiautomator, xpath},
   differs from the original, matches exactly one element now. Valid -> return it and record
   `action=ai_recovery, result=APPLIED`; else `result=REJECTED|UNAVAILABLE|TIMEOUT|INVALID` with reason. Never more than
   one AI call per locator per test. The adapter then performs its own action once; nothing is clicked or repeated by
   recovery.
3. Otherwise the original NoSuchElement propagates: deterministic behaviour unchanged.
Recovery is verified when the test later passes a check or ends PASS (same rule as M2 `held`). A test that used an
unverified AI recovery and then fails a business check is `ERROR_INCONCLUSIVE` (not FAIL_PRODUCT), message says so; a
confirmed crash stays FAIL_PRODUCT. Any exception inside recovery = original error; a failed replacement lookup is recorded as REJECTED with its exception type, anything else as one warning step.

## hermes_agent.suggest (Codex) -> dict

```python
suggest(app_id, build, test, failed_locator, screen_xml, history, *, run_dir, provider=None, model=None, timeout=120)
-> {"status": "ok"|"unavailable"|"timeout"|"failed"|"invalid",
    "locator": {"using": str, "value": str} | None, "reason": str,
    "usage": {"agent_invocations": 1, "api_calls": int|None, "input_tokens": int|None, "output_tokens": int|None,
              "total_tokens": int|None, "model": str|None, "provider": str|None, "session_id": str|None},
    "evidence": "<file name in run_dir>"}
```
Context = app id, build, test name, failed locator, recent successful locators (history), last known attributes of
the element if given, and a condensed screen list (class, resource-id, text, content-desc, clickable, bounds;
password fields masked; capped size) inside a block marked as untrusted UI data. The answer must be one JSON object
`{"using":..., "value":..., "reason":...}`; anything else -> `invalid`. Evidence file holds the sanitized prompt,
raw answer, exit code and usage. Missing launcher, profile creation failure, missing credentials -> `unavailable`.
Launcher: env MDA_HERMES_CMD, else `hermes.cmd` on PATH, else `D:\DevTools\Hermes\home\bin\hermes.cmd`, else `hermes` on PATH. HERMES_HOME for the subprocess: the inherited one, else the launcher's home (two levels above the launcher). Profiles also get `auth.adopt_external_logins false`.

## Runner and report

- `run_tests.ps1 -AI [-Provider openai|anthropic] [-Model <id>]` sets MDA_AI=1, MDA_AI_PROVIDER, MDA_AI_MODEL. Without
  -AI nothing changes and Hermes is never touched. -Provider/-Model without -AI: exit 2. Env MDA_AI_TIMEOUT (120) and
  MDA_AI_MAX_CALLS (3) are optional.
- run.json: `ai_enabled`, `model_calls` = sum of api_calls (0 when none), `ai_involved` true only if Hermes was called.
- Learner: `locator_alternatives` per build from verified `ai_recovery` (and kept by PASS `reuse_locator`, retired on
  NOT_MET), traceable to source run, step, Hermes session id. Short report: AI used yes/no, why, recoveries
  attempted/verified, verified solutions reused, agent invocations, model requests, tokens (only measured values).

## Ownership

- Codex: `mda/hermes_agent.py` (new), `scripts/run_tests.ps1`, `tests_offline/test_m3_hermes_agent.py` (with a fake
  hermes command script; also one test that runs the real launcher with `--version` when it exists, skipped otherwise).
- Claude: `mda/recovery.py` (new), `mda/telemetry.py`, `mda/testing.py`, `mda/knowledge.py`, `scripts/learn.py`,
  `tests_offline/test_m3_recovery.py` (fake suggest; unfamiliar app profile; verdict guard; reuse; retirement).
- Lead: docs, demo harness, emulator, the real Hermes runs.
