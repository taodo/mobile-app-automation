"""Adapter for the published Adaptive v1.0.0 CLI. No GUI dependency."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

DEFAULT_MODELS = {"OpenAI": "gpt-6-luna", "Anthropic": "claude-haiku-5-5"}
APP_ID = re.compile(r"[a-z][a-z0-9_-]*\Z")
SCRIPTS = {"run_tests.ps1", "onboard.ps1"}
RESULT = re.compile(r"^RESULT: (.+)$", re.MULTILINE)
REPORT = re.compile(r"^Report: (.+)$", re.MULTILINE)
EVIDENCE = re.compile(r"^Run evidence: (.+)$", re.MULTILINE)
CLIXML = re.compile(
    r'<Objs\b[^>]*xmlns="http://schemas.microsoft.com/powershell/2004/04"[^>]*>.*?</Objs>',
    re.DOTALL,
)
PS_NS = {"ps": "http://schemas.microsoft.com/powershell/2004/04"}
PS_ESCAPE = re.compile(r"_x([0-9a-fA-F]{4})_")



def find_profiles(root):
    profiles = {}
    for path in sorted((root / "apps").glob("*/app.json")):
        if APP_ID.fullmatch(path.parent.name):
            try:
                profile = json.loads(path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(profile, dict) and isinstance(profile.get("suites"), dict):
                profiles[path.parent.name] = profile
    return profiles


def command(script, options):
    if script not in SCRIPTS:
        raise ValueError("Unsupported runner command")
    # Pass the request as data. Charter, paths and IDs never become script source.
    payload = base64.b64encode(json.dumps({"script": script, "options": options})
                              .encode("utf-8")).decode("ascii")
    ps = """
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$request = ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('%s')) | ConvertFrom-Json)
$flags = @{}
foreach ($flag in $request.options.PSObject.Properties) {
    $flags[$flag.Name] = $flag.Value
}
$runnerPath = Join-Path (Join-Path (Get-Location).Path 'scripts') $request.script
& $runnerPath @flags
exit $LASTEXITCODE
""" % payload
    encoded = base64.b64encode(ps.encode("utf-16le")).decode("ascii")
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
            "-ExecutionPolicy", "Bypass", "-OutputFormat", "Text", "-EncodedCommand", encoded]


def messages_from_clixml(stderr, stdout):
    """De-duplicate PS host messages and retain diagnostics absent from stdout."""
    already = set(stdout.splitlines())
    emitted = []
    cursor = 0

    def push(message):
        for line in message.splitlines():
            if line.strip() and line.strip() != "#< CLIXML" and line not in already:
                emitted.append(line + "\n")
                already.add(line)

    for match in CLIXML.finditer(stderr):
        push(stderr[cursor:match.start()])
        cursor = match.end()
        try:
            objects = ET.fromstring(match.group())
        except ET.ParseError:
            push(match.group())
            continue
        for record in objects:
            if record.get("S") not in {"error", "warning", "information"}:
                continue
            if record.tag.endswith("}S"):
                message = record.text
            else:
                message = record.findtext("ps:ToString", namespaces=PS_NS)
            if message:
                push(PS_ESCAPE.sub(lambda found: chr(int(found[1], 16)), message))
    push(stderr[cursor:])
    return emitted


def result_summary(output, code, replay):
    if replay:
        markers = RESULT.findall(output)
        if not markers or f"(exit {code})" not in markers[-1]:
            return "Unconfirmed verdict · exit " + str(code)
        return markers[-1]
    return "Complete" if code == 0 else f"Command failed · exit {code}"


def case_list(output):
    return list(dict.fromkeys(
        fields[0] for line in output.splitlines()
        if len(fields := line.split()) >= 3
        and re.fullmatch(r"[A-Za-z0-9_-]+", fields[0])
        and re.fullmatch(r"[A-Za-z0-9_-]+", fields[1])
        and fields[2].startswith("test_")
    ))


def output_location(root, output, pattern, directory=False):
    candidates = pattern.findall(output)
    if not candidates:
        return None
    path = Path(candidates[-1].strip().strip('"'))
    if not path.is_absolute():
        path = root / path
    try:
        path = path.resolve()
        path.relative_to((root / "evidence").resolve())
        exists = path.is_dir() if directory else path.is_file()
        if exists:
            return path
    except (ValueError, OSError):
        pass
    return None


def child_env(root, overrides, provider="", api_key=""):
    env = os.environ.copy()
    # An old QA shell can leave fault-injection variables behind.
    env.pop("MDA_FAULT_LOCATOR", None)
    env.pop("MDA_FAULT_LOCATOR_JSON", None)
    temp = root / ".cache" / "desktop" / "tmp"
    temp.mkdir(parents=True, exist_ok=True)
    env.update({"TEMP": str(temp), "TMP": str(temp), "PYTHONIOENCODING": "utf-8"})
    env.update({key: value.strip() for key, value in overrides.items() if value.strip()})
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        env.pop(name, None)
    if api_key:
        env[{"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}[provider]] = api_key
    return env


def check_avd(env):
    """The runner uses mda_api33 on 5580. Refuse a different active AVD copy."""
    sdk = env.get("MDA_ANDROID_HOME") or r"D:\Android\Sdk"
    avd_home = env.get("MDA_AVD_HOME") or r"D:\Android\AVD"
    adb = Path(sdk) / "platform-tools" / "adb.exe"
    expected = (Path(avd_home) / "mda_api33.avd").resolve()
    if not adb.is_file() or not (expected / "config.ini").is_file():
        raise RuntimeError("Check the Android SDK and AVD folders in Settings.")
    kwargs = {"env": env, "capture_output": True, "text": True, "timeout": 15,
              "encoding": "utf-8", "errors": "replace", "creationflags": subprocess.CREATE_NO_WINDOW}
    active = subprocess.run([str(adb), "devices"], **kwargs)
    if active.returncode:
        raise RuntimeError("ADB could not list devices. " + active.stderr.strip())
    if not re.search(r"(?m)^emulator-5580\s", active.stdout):
        return
    info = subprocess.run([str(adb), "-s", "emulator-5580", "emu", "avd", "path"], **kwargs)
    paths = [line.strip() for line in info.stdout.splitlines() if line.strip().lower().endswith(".avd")]
    if info.returncode or len(paths) != 1 or Path(paths[0]).resolve() != expected:
        raise RuntimeError("Cannot verify emulator-5580 against the configured AVD. "
                           "Select the matching AVD folder in Settings.")


def identity(root, app, env):
    """Read APK metadata and verify the active test AVD without booting it."""
    kwargs = dict(env=env, cwd=root, encoding="utf-8", errors="replace", capture_output=True,
                  timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if env.get("MDA_ANDROID_HOME"):
        env["ANDROID_HOME"] = env["MDA_ANDROID_HOME"]
    build = "APK unavailable · check profile and SDK"
    try:
        result = subprocess.run([str(root / ".venv/Scripts/python.exe"), "-m", "mda.apk", "check",
                                 "--app", app], **kwargs)
        if not result.returncode:
            info = json.loads(result.stdout)
            build = f"Build {info['version_name']} ({info['version_code']})"
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass
    try:
        check_avd(env)
        sdk = Path(env.get("MDA_ANDROID_HOME") or r"D:\Android\Sdk")
        status = subprocess.run([str(sdk / "platform-tools/adb.exe"), "-s", "emulator-5580",
                                 "shell", "getprop", "sys.boot_completed"], **kwargs)
        ready = status.stdout.strip() == "1"
        device = "mda_api33 · " + ("Emulator ready" if ready else "Offline or starting")
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        device = str(exc)
    return build, device
