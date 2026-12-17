# Adaptive Desktop for Windows

Use the Task 1 checkout as the workspace. Follow the [Windows setup guide](../README.md)
first, including the Python dependencies in requirements.txt. Run these commands
from the checkout root in PowerShell.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
.\.venv\Scripts\python.exe desktop\AdaptiveDesktop.py
```

Use a dedicated test emulator. Discovery reinstalls the selected app and replay
resets its data. Settings can override the Android SDK, JDK and AVD paths and
toggle the emulator window. Only workspace and tool paths go into local
desktop-settings.json. Use a trusted checkout because Desktop executes its scripts.

## Project & Setup

Select a configured workspace and app, or use **Import APK** and give it a new
app ID starting with a lowercase letter, followed by lowercase letters, digits, hyphens or underscores. Check the package, build and emulator status. Use Refresh after changing
a profile or its files externally.

* **Business Rules** accepts UTF-8 TXT and Markdown, searchable PDF and DOCX.
  Use one rule per line or Word paragraph. Plain text gets a generated ID.
  Use `RULE A1: ...` for stable IDs. Headings beginning with # are skipped.
  Check extracted text against line, page or paragraph references. Run OCR
  externally for scans. Imports create normalized copies in the app's rules
  folder. Give revised files a new name. Imported text is untrusted and
  requires QA review.
* **Test Data** is optional. Leave it empty unless a case needs reusable values.
  Enter a name and value or import a UTF-8 text file with one `name=value` per
  line. Use `{test_user}` in place of the value saved under `test_user`.
  Values are stored locally in plain text under the active app, in data.txt.
  Use synthetic data only. Existing redaction replaces values of at least two
  characters in supported text fields. Screenshots and XML can still contain data.

## Discover & Review

Enter the goal, choose OpenAI or Anthropic and check the rule selection.
Select All toggles the whole list. Clear the list and apply to run with zero
rules. Refreshing or changing apps reloads the selection from stored rules.
Run Discovery requires the selected provider's API key. Cancel leaves the
runner idle. Settings → Manage provider and API key shows the key status and
model ID for each provider. The test defaults are `gpt-6-luna` for OpenAI
and `claude-haiku-5-5` for Anthropic. Leaving the replacement field blank keeps the
current key. Closing Desktop clears the session. If the provider rejects a
model, enter an ID supported by your account without a provider prefix.
Discovery and optional AI recovery can incur charges.

Select a pending proposal, open its evidence and check each action. Add
an expected result for the last step. For Visible, select Resource ID and
pick the control that proves success from the last XML snapshot. If the list
is empty, enter the ID manually or choose On-screen text and type the exact
label. Absent checks that a control is gone. Text equals checks a control's
value. Confirm that the preview matches your intent, resolve the questions,
check the confirmation box and choose a persona. **Approve & Export** updates the selected case and exports it
to the qa suite. Check Detailed logs for edited files and validation errors.
The CLI's plain `-Export` still processes the whole review.

## Run & Results

Choose Single case for the exact exported ID, or Suite & persona for a group.
Standard selects ordinary tests. All combines Perfectionist, Diligent and
Chaotic. Assign a case in review when a persona is empty. Leave AI recovery
off for deterministic replay. Stop interrupts the job and its children and
leaves the emulator open. An interrupted run can have incomplete evidence.

Read the runner verdict and exit code, inspect per-case outcomes and use
Open report or Evidence for the local files. Expand Detailed logs for
diagnostics. Historical runs and QA-authored content keep their original text.
