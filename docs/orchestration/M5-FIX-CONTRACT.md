# M5 fix: owner UAT 20261215T035233954430Z-exploratory (Android API Demos 3.1.0)

Binding for the workers of this fix. Lead: Claude Opus 5.5. Keep everything app-agnostic: the owner run
is a diagnostic reference and an offline fixture source, never a branch in code.

## Confirmed root cause (Lead, reproduced offline)

1. Prompt transport. `hermes.cmd` is a batch file whose own line is ~9,180 characters (an inline base64
   bootstrap) followed by `%*`. cmd.exe rejects a batch line longer than about 16,383 characters after
   `%*` expansion. Our guard only checked the outer command (7,500). Call 22 (case drafting, 6,587-char
   prompt, outer command 7,411) expanded past the limit: cmd printed "not recognized", exit 255, no
   usage file. Same-length fake launcher: 7,219 passes, 7,431 fails.
2. Environment leak. An earlier Lead test ran Hermes with an isolated HERMES_HOME under
   `.cache\m5\demo\hermes-empty-home`. Hermes published that home's `bin` at the front of the user PATH,
   so `shutil.which("hermes.cmd")` picked the demo launcher and its home for the owner run. Not the
   cause of exit 255 (both launchers are byte-identical), but a leak to remove (owner decision, user PATH).

## Ownership

- Worker A (Claude Sonnet 5.5): `mda/hermes_agent.py`, `tests_offline/test_m3_hermes_agent.py`,
  new `tests_offline/test_m5_fix_transport.py`.
- Worker B (Claude Sonnet 5.5): `mda/discovery.py`, `tests_offline/test_m5_discovery.py`,
  new `tests_offline/test_m5_fix_retry.py`.
- Lead: `mda/onboard.py`, `scripts/onboard.ps1`, `tests_offline/test_m5_onboard.py`, docs.
- Codex GPT-6.2 Sol: read-only verification.
- Nobody controls the emulator except the Lead. No paid provider calls.

## Interfaces

### A. Transport (Worker A)

- Windows `.cmd`/`.bat` launcher: resolve the launch command with the launcher's own published machine
  boundary `hermes.cmd --print-runtime-command -- <short args>` (Hermes `_launchers.print_runtime_command`,
  prints a JSON list). Run `[*prefix, *args]` directly with CreateProcess: no cmd.exe, no `%*`.
  Prefix = printed list minus the placeholder args. Limit: `subprocess.list2cmdline` length <= 32,000.
- If resolution fails (non-zero, not a JSON list of strings, older or fake launcher): keep today's batch
  path, but its limit is `min(7500, 16383 - longest launcher line - 256)` (read the launcher file).
- A failed invocation stores a short diagnostic: `reason` = `Hermes exited with code N` plus, when present,
  the last non-empty stderr line, redacted and masked, max 200 chars. Keep the existing credential detection.
- `next_action(..., progress=None)`: when given, `progress` (a small dict built by discovery) is added to
  the data block. Instruction text adds: use progress; do not repeat a completed path unless the charter
  asks for repetition and it is not yet covered; answer done when each charter objective has evidence.
- Usage stays per invocation; unknown stays None (never 0 unless known).

### B. Discovery (Worker B)

- Progress passed to `next_action`: `{"completed": [ {"step": text, "times": n} ... ] (DONE steps, order of
  first appearance, deduplicated), "actions_left": max_steps - executed}`. Bounded size.
- Usage in discovery.json: `{"agent_invocations": n, "api_calls": sum of known, "calls_unknown": number of
  invocations with unknown api_calls, "input_tokens"/"output_tokens"/"total_tokens": sums of known,
  "models": sorted distinct known models}`. Old files (api_calls None, no calls_unknown) still read.
- `propose_from_run(app_id, run_id, *, provider=None, model=None, timeout=120, root=ROOT) -> Path`:
  - Reads `evidence/runs/<run_id>/discovery.json`; refuses (SetupError) when missing, unreadable, another
    app_id, or a build that differs from the profile's recorded build when the profile records one.
  - Rebuilds the DONE steps and their visible texts from the stored masked screen XML of each step's
    evidence; the last stored XML is the screen. Uses the stored charter, rules (minus conflicting ids)
    and data names. Needs no device, no Appium, no APK.
  - If a proposal file for that run already holds proposals (`discovery.json` proposals, or an earlier
    retry file), makes no model call and returns that file.
  - Otherwise one `propose_cases` call; Hermes evidence goes to the next free `hermes-N.json` of the run.
  - Writes `discovery-retry-K.json` (next free K) in the run folder: a copy of discovery.json with the new
    proposals, `explored`, `proposal_error` (or none), the usage of the retry call only, and
    `retry_of: "discovery.json"`. Never rewrites discovery.json, screenshots or XML.
  - Returns the path of the file to merge.
- `run()` unchanged in behaviour otherwise; the step-limit path still drafts cases with the reserved call.

### C. CLI (Lead)

- `onboard.ps1 -App X -FromRun <run> [-AI] [-Provider] [-Model]` -> `mda.onboard retry`.
- Outcomes printed and exit codes: proposals (complete or partial) -> review summary, exit 0;
  no eligible flows -> no "approve" hint, exit 0; drafting failed -> reason, run kept, exact retry command,
  exit 2; Hermes unavailable -> reason, exit 2.
- Usage line: `21 confirmed model request(s); 1 invocation with unknown usage` when partial.
