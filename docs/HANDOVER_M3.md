# Handover M3 — Optional AI through the official Hermes Agent

Status: implemented, verified on the emulator with the real Hermes Agent CLI (simulated model), and **OpenAI live
owner UAT passed** for recovery and AI-off replay (below). Anthropic not verified with a real model.
Branch
`feature/m3-hermes-agent-integration`, based on the integrated M2 merge `5e50aad`.

## What changed

| Area | Files |
|---|---|
| Hermes Agent client: per-app profile, toolset and login restrictions, sanitized prompt, usage, evidence | `mda/hermes_agent.py` (new) |
| Recovery of a blocked lookup: verified local alternative, then Hermes; validation, crash guard, budget, verdict guard | `mda/recovery.py` (new), `mda/telemetry.py`, `mda/testing.py`, `mda/knowledge.py` |
| Learner: `locator_alternatives` lifecycle, AI lines in the short report | `scripts/learn.py` |
| Runner flags `-AI -Provider -Model` | `scripts/run_tests.ps1` |
| Banking absence wait uses a plural lookup (never recovered) | `apps/banking/screens.py` |
| Test-only controlled locator fault (opt-in pytest plugin) | `scripts/locator_fault.py` (new) |
| Tests | `tests_offline/test_m3_hermes_agent.py`, `test_m3_recovery.py`, `test_locator_fault.py` (new) |
| Docs | `CORE_VISION.md` (architecture decision), `docs/HERMES.md`, `docs/UAT_M3_VI.md`, this file, README, ROADMAP, PROGRESS |

## Official Hermes Agent

- NousResearch hermes-agent **0.22.2**, source commit `d923a5eb487a17c0a68801bba9ef0f56c81040a8`, installed at
  `D:\DevTools\Hermes`, launcher `D:\DevTools\Hermes\home\bin\hermes.cmd` (the C: `hermes.exe` is blocked by Windows
  Application Control). Not forked, not vendored.
- Interface: documented one-shot CLI, `hermes -p mda-<app_id> -z <prompt> --toolsets memory,skills --usage-file <f>
  [--provider openai-api|anthropic --model <id>]`. No always-running service.
- Reused from Hermes: agent loop, provider/model management and credentials, sessions, per-profile memory and skills,
  usage accounting (`--usage-file`), profiles for isolation (`hermes profile create`, `config set`).
- Profile setup (automatic, official CLI): `agent.disabled_toolsets` = everything except memory and skills;
  `auth.adopt_external_logins: false` (no borrowing of Claude Code or Codex CLI logins).
- Custom code needed: when to ask (blocked lookup only), what to send (condensed, masked screen), how to validate the
  answer (allowed strategies, exactly one match, non-scrolling), how to use it (actions only, never value reads), and
  verified zero-call reuse. No custom agent loop, memory or skill system.

## Flow

Deterministic step → after 5 s blocked: verified local alternative (0 calls) → if `-AI`, budget left and no crash:
Hermes proposes a locator → validated, must match exactly one element → test continues → a later passing check or the
test PASS verifies it → the learner stores it → later runs reuse it before any AI call; a stale one is retired.
Failure after an unverified substitution is `ERROR_INCONCLUSIVE`; a crash stays `FAIL_PRODUCT`; AI never makes a
test pass by itself.

## Evidence (emulator API 33, emulator-5580)

| Scenario | Run | Result |
|---|---|---|
| A — regression, AI off (final code) | `20261214T1045368946409Z` Banking all | 7 PASS, BANK-003 FAIL recurring, exit 1, AI calls 0 |
| A (final code) | `20261214T1054532981956Z` Sauce | 2 PASS, 3 known FAIL, exit 1, AI calls 0 |
| A | `20261214T1021147412329Z` Banking default | 2 PASS, exit 0, AI calls 0 |
| B — real Hermes invocation | `.cache\m3\demo\runs\20261214T1100185731900Z-replay\hermes-1.json` | Hermes 0.22.2 via `hermes.cmd`, profile `mda-banking`, exit 0, status ok, provider `openai-api`, session `20261214_180110_619a2e`, 1 model request, 120 tokens (**simulated model**) |
| C — controlled locator recovery | `.cache\m3\demo` runs `1059399327680Z`, `1100185731900Z` | Fault on Banking `btn_login`: AI off → ERROR (inconclusive); AI on → `ai_recovery APPLIED` `new UiSelector().text("LOGIN")`, BANK-001 PASS, report shows the AI use |
| D — zero-call reuse | `.cache\m3\demo` runs `1101536795367Z`, `1103055897363Z` | Same fault: `reuse_locator PASS`, 0 model calls, with AI on and with AI off |
| E — genuine failures with `-AI` | `20261214T1023518705459Z`, `20261214T1025095650604Z` | BANK-003 FAIL recurring, Sauce 3 known FAIL, 0 AI calls, exit 1 |
| F — AI unavailable | offline tests + real Hermes probes | no key (OpenAI, Anthropic) → `unavailable`, no request; timeout → `unavailable`; invalid answer, failed run, missing launcher → status, no exception; `-Provider` without `-AI` → exit 2 before the emulator |
| G — app independence | offline: unfamiliar temporary app in `test_m3_recovery.py` | same code, different package/ids/test names; app and build isolation of alternatives |

Offline: 349 tests pass. Independent review: Codex (gpt-6.2-sol) accepted after three rounds (`.cache\m3\worker-b-acceptance-3.md`, local). Controlled-fault runs are labelled at the top of their report and excluded from history and timing comparisons.

The demo runs used an isolated copy of memory and runs under `.cache\m3\demo` (`.cache\m3\recovery_demo.ps1`) and a
local stub endpoint (`.cache\m3\stub_model.py`) that answers like a model; it is not a language model.

## Owner UAT with a real model (2026-12-14, Banking 1.0 (1), BANK-001)

| Run | What happened |
|---|---|
| `20261214T1117307990660Z-replay` | Controlled fault on `btn_login`, `-AI -Provider openai`. Hermes Agent called OpenAI once: model `gpt-6-luna` (from `hermes-1-usage.json`), provider `openai-api`, 1 request, 5,695 tokens, session `20261214_181853_15dc0d`. Proposal `new UiSelector().text("LOGIN")` validated through Appium, stored as verified alternative `alt-ec56c418`. PASS, exit 0. |
| `20261214T1123162949020Z-replay` | Same fault, AI off. `reuse_locator PASS` of `alt-ec56c418` (source run above), 0 model requests. PASS, exit 0. |

Report changes after UAT: a newly verified alternative appears under `Học mới`; a Hermes turn that reports no request
count shows `Không rõ` instead of 0 (`Gọi AI` = model requests; `Hermes Agent: N lần gọi` = Hermes invocations).
Both UAT reports were re-rendered into a scratch folder from the unchanged evidence and show these lines.

## Owner live smoke test (needs a key and spending approval)

```powershell
$env:OPENAI_API_KEY = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'OpenAI API key')).Password
# M6 requires an explicit fault on each controlled replay.
$fault = 'id=com.example.mikebanks.bankscorpfinancial:id/btn_login'
powershell -ExecutionPolicy Bypass -File scripts\run_tests.ps1 -App banking -Case BANK-001 -FaultLocator $fault -AI -Provider openai -Model YOUR_MODEL
```

Verified with OpenAI by the owner run above. Still unverified: Anthropic with a real model; proposal quality beyond
this one locator.

## Limitations

- A substituted element serves actions only (click, type, clear, isDisplayed, isEnabled) for the rest of the test; a
  script or read that uses it is refused. A step that reads a business value through a broken locator stays blocked
  (ERROR), by design.
- Only singular lookups are recovered; absence checks must use plural `find_elements`. Banking's add-account wait was
  changed accordingly (different device command; checks every match, not only the first).
- Screen text other than password fields and values of secret-named environment variables reaches the model.
  Framework evidence (XML, steps) records screens as in M1/M2.
- `MDA_AI_TIMEOUT` bounds each Hermes subprocess (profile setup, agent turn), not the whole recovery.
- `-Provider` needs `-Model` (Hermes rule) unless the profile has its own configured model.
- Hermes setup on first use of a profile takes extra seconds; a real model turn took about 16 s with the stub.
- Incident during development: an early probe created `mda-banking` in the C: Hermes home and later sent one
  Anthropic request through the borrowed Claude Code login (HTTP 404, unknown model). The profile was deleted with the
  official CLI; Hermes left small files on C: (`profiles\.deleted`, a bootstrap json) and rewrote its `auth.json`.
