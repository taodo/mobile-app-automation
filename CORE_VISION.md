# Adaptive Mobile App Automation — Core Vision

**Product vision · v1.0 · 14 December 2026**

A manual QA engineer should be able to import an APK, select the business rules that apply, and use AI to explore the app. The framework turns verified flows into a reusable regression suite. On each subsequent build, QA can run selected cases and see which failures are new, which have recurred, and which previously failing cases now pass.

**Verified regression tests must run with zero model calls.** Hermes learns from every run, including fully deterministic runs, and evaluates whether its recommendations improve execution.

> **How to use this document** — CORE_VISION.md defines the intended product and its design principles. [ROADMAP.md](./ROADMAP.md) governs milestone order, scope, and acceptance criteria. [PROGRESS.md](./PROGRESS.md) records implementation status and evidence. The workflows below describe the target experience. Agents should implement only the work authorized for the current task.

## 1. The QA workflow

When importing an APK, QA selects the project and confirms the app, build, device, and installation mode. The framework checks package identity, version, and compatibility before installation. If a fresh installation would erase data, QA must know what will be lost. For upgrades, verify data persistence before any test fixture resets the app.

```mermaid
flowchart TD
    A["Import APK and select project"] --> B{"Compatible with the app and device?"}
    B -->|No| X["Explain the issue and preserve existing data"]
    B -->|Yes| C["Install or upgrade and verify the build"]
    C --> D["Select or import business rules if available"]
    D --> E{"What does QA want to do?"}
    E -->|Onboard an app| F["Explore the app against a QA objective"]
    E -->|Extend coverage| G["Add cases or explore a new feature"]
    E -->|Test a new build| H["Load the saved profile and suite"]
    F --> I["Create or update the profile, flows, and tests"]
    G --> I
    I --> J["Review expected results and rule sources"]
    J --> K["Replay from a known state with AI off"]
    K --> L{"Can the test run independently and verify the outcome?"}
    L -->|Yes| H
    L -->|No| M["Record the blocked step or open business question"]
    M --> J
    H --> N["Select a suite or case and an optional persona"]
    N --> O["Run regression and capture evidence"]
    O --> P["Report verdicts and changes from prior runs"]
```

A test that reliably reproduces a product defect belongs in the regression suite. QA evaluates repeatability and the validity of each assertion. Skipping a step or weakening an expected result to obtain a pass invalidates the test.

## 2. Four core capabilities

| Capability | What QA can do | Evidence of success |
| --- | --- | --- |
| Reusable automation | Add an app or a QA-authored suite. Run one case, one suite, or all suites for an app. | Apps using supported capabilities require only their own profile, adapter, and tests. The shared runner works without source changes. |
| AI support | Enable API-backed AI for discovery or assistance with a blocked UI step. Run routine regression with AI off. | Each assisted step records the proposed action, verification result, and model usage. Call limits and timeouts bound execution. |
| Personas | Run standard regression by default or choose a testing strategy. | Evidence shows which actions, scenarios, or checks each persona actually added. |
| Hermes Learn & Improve | Learn from exploration, deterministic replay, and AI recovery, including failed and inconclusive runs. | QA can trace an observation to its source run, the step that used it, the verified postcondition, and the evaluation result. |

## 3. Business rules and the basis for a verdict

**QA selects the scope before importing rules.** An APK represents a particular build of an app. Rules can apply to a project, app, or feature. Version-specific rules can target a release or build. When QA imports a new APK, the framework shows which rules apply, which have changed, and which need clarification.

- Give each rule an ID, statement, source, revision, scope, and confirmation status. Save the exact rule revisions used in each run so that earlier reports remain explainable after requirements change.
- AI uses applicable rules to choose exploratory paths, identify boundary values, and propose assertions. QA reviews the interpretation. When rules conflict, show both sources and ask QA to resolve the conflict before declaring a violation.
- Where rules are missing, continue exploring, record crashes, and check outcomes that have an independent basis. Document assumptions and open questions for ambiguous behavior. Never derive an expected value from the result under test.
- When a rule changes, identify the affected cases for review. Preserve historical results and record the updated basis for future runs.

```mermaid
flowchart TD
    A["Imported rule or QA-authored case"] --> B{"Applicable and sufficiently defined?"}
    B -->|Yes| C["Define preconditions, inputs, and expected results"]
    B -->|Missing or conflicting| D["Document assumptions and request clarification"]
    D -->|QA confirms| C
    D -->|Unresolved| E["Record the observation and leave the rule verdict open"]
    C --> F["Link the case to the rule ID and revision"]
    F --> G["Compare actual and expected results"]
    G --> H["Report the verdict, evidence, and rule source"]
```

**Example — BANK-003.** A user transfers $37.25 from an account holding $120.00. After the transfer succeeds, the user taps Confirm again on the same form. If QA confirms that a completed instruction may post only once, the expected balance is $82.75 with one debit entry. A balance of $45.50 and two debit entries demonstrate a discrepancy. If the rule is still a QA assumption, the report must say so. Repeated observations of $45.50 must never cause Hermes to adopt that amount as the expected balance.

## 4. Execution, AI fallback, and Hermes

The runner starts with deterministic actions and verified knowledge applicable to the current app, build, screen, and step. AI assistance requires explicit enablement.

**Architecture decision (2026-12-14).** Agent capabilities (reasoning loop, model providers, agent memory, sessions and skills) come from the official NousResearch Hermes Agent, invoked only when AI is enabled. The framework keeps Appium execution, app profiles and adapters, business assertions, evidence, verdicts and the verified deterministic knowledge that the local learner (also called Hermes Learn & Improve) builds from every run. Deterministic regression never depends on Hermes Agent being installed, configured or reachable. Every recovery must reach the intended state. If an action such as Confirm may already have posted a transaction, check the resulting state before considering a retry.

```mermaid
flowchart TD
    A["Execute a deterministic step"] --> B{"Step outcome?"}
    B -->|Expected screen| C["Run the original assertion"]
    B -->|Confirmed app crash| D["FAIL_PRODUCT"]
    B -->|UI action blocked| E["Try applicable Hermes knowledge"]
    E --> F{"Postcondition met?"}
    F -->|Yes| C
    F -->|No| G{"AI enabled and within budget?"}
    G -->|Yes| H["AI (Hermes Agent) proposes a locator; the runner checks it and the test continues"]
    H --> I{"Recovery verified?"}
    I -->|Yes| C
    I -->|No| J["ERROR_INCONCLUSIVE"]
    G -->|No| J
    C -->|Passed| K["Continue or pass after all checks"]
    C -->|Business mismatch| D
    C -->|Insufficient evidence| J
    D --> L["Record verdict and evidence"]
    J --> L
    K --> L
    L --> M["Hermes analyzes every run"]
    M --> N["Verify and evaluate in a later run"]
    N --> O["Retain, disable, or flag insufficient evidence"]
```

- **Learn.** Capture locators, screen states, wait times, retries, and failure signatures. An observation can produce a candidate for later verification. Record runs even when they yield no new knowledge.
- **Apply.** Use eligible knowledge within its scope. Link the source run to the step that used it. Verify the postcondition and execute the original business assertion.
- **Evaluate.** Compare equivalent runs using retry counts, reliability, elapsed time, or model calls. Report successful use separately from measurable improvement. Disable knowledge that no longer works.
- **Preserve verdict integrity.** Record one primary verdict per case and attach teardown errors separately. A recurring failure remains a failure. Excluding a case from a partial run cannot mark it as fixed. Reanalyzing a run must not count it twice.

## 5. Boundaries that keep the core reusable

| Component or role | Responsibility |
| --- | --- |
| Shared core | Appium sessions, APK installation, common UI actions, test selection, evidence collection, verdict classification, reporting, and learning infrastructure |
| App profile, adapter, and suites | Package, activity, screens, locators, flows, test data, and app-specific business assertions |
| QA and requirement owners | Confirm expected behavior, applicability, and resolution of conflicting rules |
| AI and Hermes | Suggest exploration strategies, learn how to interact with the app, and evaluate evidence. QA retains authority over business expectations. |

Sauce Labs and BankAppDemo are reference applications. When onboarding another app that uses supported capabilities, identify the app-specific files added and demonstrate that shared core code required no changes. A temporary profile can verify discovery and selection offline. End-to-end compatibility requires execution evidence from an actual APK on a device or emulator.

The default persona is **standard**. **Perfectionist** checks UI consistency and usability. **Diligent** checks business rules and boundaries. **Chaotic** tests interruptions and recovery. **All** runs the three extended strategies. Every persona follows the same confirmed business rules and can run with AI off.

## 6. Check the roadmap before accepting work

| Milestone | Question the evidence must answer |
| --- | --- |
| M0 | Can an exploratory session produce tests that replay independently? |
| M1 | Can QA add an app, select suites, add cases, and change compatible APKs without modifying shared core code? |
| M2 | What did the current run reuse from an earlier run with AI off? How does the framework handle stale knowledge? |
| M3 | Can AI recover a blocked action, preserve the assertion, and reduce model calls on a subsequent run? |
| M4 | Where did each persona expand actual test coverage? |
| M5 | Can QA apply the right rules, explore an app or feature, review expected results, and export tests that replay independently? |
| M6 | Can QA repeat the workflow on a new build and trace each verdict to its case, applicable rules, and evidence? |

**Scope discipline.** Before changing code, identify the active milestone, the acceptance criterion being addressed, and the existing components or evidence to reuse. If the roadmap has no corresponding task, record the proposal for an owner decision. Business rule import and review belong in the M5 scope discussion. M1 retains its approved scope.

**Target experience.** QA selects the APK, applicable rules, and test scope, then reads the results without editing code for each build. Version 1 targets Android automation through the CLI. A future desktop interface and installer can reuse the same core if the owner approves that work.
