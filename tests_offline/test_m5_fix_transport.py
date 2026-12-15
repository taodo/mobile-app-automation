"""Offline tests for the M5 transport fix. Only fake launchers answer queries."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from mda import hermes_agent

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows batch launchers")

_OWNER_EVIDENCE = (Path(__file__).resolve().parents[1] / "evidence" / "runs"
                   / "20261215T035233954430Z-exploratory" / "hermes-22.json")

_AGENT = r'''
import json
import os
from pathlib import Path
import subprocess
import sys
import time

args = sys.argv[1:]
log = Path(os.environ["FAKE_LOG"])
if args[:1] == ["--print-runtime-command"]:
    mode = os.environ.get("FAKE_RESOLVE", "ok")
    if mode == "hang":
        time.sleep(30)
    if os.environ["FAKE_KIND"] == "old" or mode == "fail":
        sys.exit(2)
    command = [sys.executable, __file__, *args[2:]]
    print({"text": "usage: hermes", "object": json.dumps({"command": command}),
           "numbers": json.dumps([1, 2]), "batch": json.dumps(["C:\\x\\hermes.cmd", *args[2:]]),
           }.get(mode, json.dumps(command)))
    sys.exit(0)
if args[:2] == ["profile", "show"] or args[2:4] == ["config", "set"]:
    sys.exit(0)
assert args[2] == "-z", args
with log.open("a", encoding="utf-8") as out:
    out.write(json.dumps(args) + "\n")
mode = os.environ.get("FAKE_HERMES_MODE", "ok")
if mode == "orphan":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             stdout=sys.stdout, stderr=sys.stderr, cwd=log.parent)
    (log.parent / "child.pid").write_text(str(child.pid), encoding="utf-8")
    sys.exit(0)
if mode == "fail":
    print("Traceback (most recent call last):", file=sys.stderr)
    print(os.environ["FAKE_STDERR"] + "\n\n   ", file=sys.stderr)
    sys.exit(3)
if mode != "no_usage":
    Path(args[args.index("--usage-file") + 1]).write_text(os.environ.get("FAKE_USAGE", '{"api_calls": 1}'),
                                                    encoding="utf-8")
print(json.dumps({"action": "done", "locator": "", "value": "", "reason": "covered", "cases": []}))
'''


def _launcher(tmp_path, monkeypatch, kind, line_length=0):
    """A fake hermes.cmd. kind "new" publishes its runtime command, "old" does not."""
    script = tmp_path / "fake_agent.py"
    script.write_text(_AGENT, encoding="utf-8")
    launcher = tmp_path / "home" / "bin" / "hermes.cmd"
    launcher.parent.mkdir(parents=True)

    def line(padding):
        code = f"import runpy; '{padding}'; runpy.run_path(r'{script}', run_name='__main__')"
        return f'"{sys.executable}" -I -c "{code}" %*'

    padding = "x" * max(0, line_length - len(line("")))
    launcher.write_text(f"@echo off\n{line(padding)}\n", encoding="utf-8")
    monkeypatch.setenv("MDA_HERMES_CMD", str(launcher))
    monkeypatch.delenv("HERMES_HOME", raising=False)
    monkeypatch.delenv("HERMES_INFERENCE_MODEL", raising=False)
    monkeypatch.setenv("FAKE_KIND", kind)
    monkeypatch.setenv("FAKE_LOG", str(tmp_path / "queries.jsonl"))
    return launcher.resolve()


def _queries(tmp_path):
    log = tmp_path / "queries.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def _query(tmp_path, prompt):
    """One whole invocation with a fixed prompt."""
    return hermes_agent._ask("some_app", lambda redact, fits: prompt, lambda raw, redact: {"raw": raw},
                             {"raw": None}, "Expected output", run_dir=tmp_path / "run",
                             provider=None, model=None, timeout=60)


def _next(tmp_path, **kwargs):
    given = dict(charter="Open every dialog", rules=[], data_names=[], history=[], run_dir=tmp_path / "run",
                 screen_xml='<hierarchy><node resource-id="ok" clickable="true"/></hierarchy>', timeout=60)
    return hermes_agent.next_action("some_app", **{**given, **kwargs})


def _hostile_prompt():
    piece = ('say "hi" \\"there\\" & | < > ^ ^^ %PATH% %1 %* 100% !x! (a) é Việt 漢字 😀\n'
             '{"key":["v\\u0026",null]} \\\\ trailing\\\n')
    return (piece * 80)[:6600]


def test_hostile_prompt_passes_intact_through_the_published_command(tmp_path, monkeypatch):
    _launcher(tmp_path, monkeypatch, "new", line_length=9180)
    prompt = _hostile_prompt()
    result = _query(tmp_path, prompt)
    assert result["status"] == "ok", result
    query, = _queries(tmp_path)
    assert query[3] == prompt


@pytest.mark.parametrize("mode", ["fail", "text", "object", "numbers", "batch"])
def test_unusable_runtime_command_keeps_the_batch_path(tmp_path, monkeypatch, mode):
    launcher = _launcher(tmp_path, monkeypatch, "new")
    monkeypatch.setenv("FAKE_RESOLVE", mode)
    assert hermes_agent._runtime_target(launcher, tmp_path, 60, os.environ.copy()) == launcher
    assert _next(tmp_path)["status"] == "ok"
    query, = _queries(tmp_path)
    assert "\n" not in query[3]


def test_long_launcher_line_never_receives_an_oversized_command(tmp_path, monkeypatch):
    launcher = _launcher(tmp_path, monkeypatch, "old", line_length=9200)
    limit = hermes_agent._batch_limit(launcher)
    assert limit == 16383 - 9200 - 256

    # The fake reproduces the owner's failure: an outer command the old 7,500 guard allowed.
    args = ["-p", "mda-some_app", "-z", "p" * 7250, "--usage-file", "usage.json"]
    command = hermes_agent._batch_command(launcher, args)
    assert hermes_agent._command_length(command) <= hermes_agent._COMMAND_LIMIT
    assert subprocess.run(command, cwd=tmp_path, capture_output=True).returncode == 255

    result = _query(tmp_path, "p" * 7250)
    assert result["status"] == "unavailable"
    assert result["reason"] == "Hermes prompt and options exceed the command length limit"
    assert not _queries(tmp_path)

    lengths = []
    invoke = hermes_agent._invoke

    def capture(target, args, cwd, timeout, prompt="", *, env):
        if "-z" in args:
            lengths.append(hermes_agent._command(target, args)[1])
        return invoke(target, args, cwd, timeout, prompt, env=env)

    monkeypatch.setattr(hermes_agent, "_invoke", capture)
    screen = "<hierarchy>" + "".join(f'<node text="{i} {"v" * 110}"/>' for i in range(100)) + "</hierarchy>"
    result = _next(tmp_path, screen_xml=screen)
    assert result["status"] == "ok", result
    length, = lengths
    assert limit - 200 < length <= limit
    query, = _queries(tmp_path)
    assert 0 < query[3].count('"text":') < 100


@pytest.mark.parametrize("kind", ["new", "old"])
def test_owner_prompt(tmp_path, monkeypatch, kind):
    if not _OWNER_EVIDENCE.is_file():
        pytest.skip("Owner run evidence is absent")
    prompt = json.loads(_OWNER_EVIDENCE.read_text(encoding="utf-8"))["prompt"]
    _launcher(tmp_path, monkeypatch, kind, line_length=9181)
    result = _query(tmp_path, prompt)
    if kind == "new":
        assert result["status"] == "ok", result
        query, = _queries(tmp_path)
        assert query[3] == prompt
    else:
        assert result["status"] == "unavailable"
        assert not _queries(tmp_path)


def test_drafting_keeps_a_523_character_charter_within_the_command_budget(tmp_path, monkeypatch):
    launcher = _launcher(tmp_path, monkeypatch, "old", line_length=9180)
    ending = "Use independent expected results."
    charter = ("Explore this flow. " * 30)[:523 - len(ending)] + ending
    screen = "<hierarchy>" + "".join(f'<node text="{i} {"v" * 110}"/>' for i in range(100)) + "</hierarchy>"
    result = hermes_agent.propose_cases(
        "some_app", charter=charter, rules=[], data_names=[], steps=[{"seq": 2, "step": "tap id=ok", "seen": []}],
        screen_xml=screen, run_dir=tmp_path / "run", timeout=60)
    assert result["status"] == "ok", result
    query, = _queries(tmp_path)
    prompt = query[3]
    instruction, data = prompt.split(" BEGIN UNTRUSTED UI DATA ")
    assert json.loads(data.split(" screen=")[0])["charter"] == charter
    assert "preconditions lists relevant starting conditions" in instruction
    assert "Each case replays independently from app launch" in instruction
    assert "including navigation from launch" in instruction and "Omit redundant actions" in instruction
    assert "All checks apply after the last step" in instruction and "Do not invent expected results" in instruction
    _, length, limit = hermes_agent._command(launcher, query)
    assert length <= limit and 0 < prompt.count('"text":') < 100


@pytest.mark.parametrize("kind", ["new", "old"])
def test_failure_diagnostic_is_redacted_masked_and_bounded(tmp_path, monkeypatch, kind):
    _launcher(tmp_path, monkeypatch, kind)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-for-redaction")
    monkeypatch.setenv("FAKE_HERMES_MODE", "fail")
    monkeypatch.setenv("FAKE_STDERR", "boom test-key-for-redaction for private-user " + "z" * 300)
    result = _next(tmp_path, mask=lambda text: text.replace("private-user", "{username}"))
    assert result["status"] == "failed"
    assert result["reason"].startswith("Hermes exited with code 3: boom [MASKED] for {username} zzz")
    assert len(result["reason"]) == 200
    log = json.loads((tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8"))
    assert log["reason"] == result["reason"] and log["exit_code"] == 3
    assert result["usage"]["api_calls"] is None


def test_failure_without_stderr_and_unknown_usage(tmp_path, monkeypatch):
    assert hermes_agent._failure(255, " \n\n", str) == "Hermes exited with code 255"
    _launcher(tmp_path, monkeypatch, "new")
    monkeypatch.setenv("FAKE_HERMES_MODE", "no_usage")
    result = _next(tmp_path)
    assert result["status"] == "ok"
    assert result["usage"]["agent_invocations"] == 1
    assert all(result["usage"][key] is None for key in hermes_agent._COUNTERS)


def test_progress_is_in_the_prompt_only_when_given(tmp_path, monkeypatch):
    _launcher(tmp_path, monkeypatch, "new")
    progress = {"completed": [{"step": "tap id=ok", "times": 2}], "actions_left": 7}
    assert _next(tmp_path, progress=progress)["status"] == "ok"
    assert _next(tmp_path)["status"] == "ok"
    given, absent = (query[3] for query in _queries(tmp_path))
    assert json.loads(given.split("\n")[2])["progress"] == progress
    assert "Use progress;" in given and "each charter objective has evidence" in given
    assert "progress" not in absent


def test_real_launcher_runtime_command_version(tmp_path):
    """Starts no query: only --print-runtime-command and --version."""
    launcher = hermes_agent.DEFAULT_LAUNCHER
    if not launcher.is_file():
        pytest.skip("Official Hermes launcher is absent")
    (tmp_path / "config.yaml").write_text("updates:\n  check: false\n", encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if not hermes_agent._SECRET_NAME.search(key)}
    install_home = launcher.resolve().parent.parent
    env["HERMES_HOME"] = str(install_home if (install_home / "installs").is_dir() else tmp_path)
    target = hermes_agent._runtime_target(launcher.resolve(), tmp_path, 60, env)
    assert isinstance(target, tuple) and Path(target[0]).suffix.lower() == ".exe"
    result = hermes_agent._invoke(target, ("--version",), tmp_path, 60, env=env)
    assert result.returncode == 0, result.stderr
    assert "hermes" in result.stdout.lower()


def _ended(pid):
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = ctypes.c_void_p
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return True
    try:
        return kernel32.WaitForSingleObject(ctypes.c_void_p(handle), 5000) == 0
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(handle))


@pytest.mark.parametrize("kind", ["new", "old"])
def test_timeout_holds_when_an_exited_parent_leaves_a_child_on_the_pipes(tmp_path, monkeypatch, kind):
    _launcher(tmp_path, monkeypatch, kind)
    monkeypatch.setenv("FAKE_HERMES_MODE", "orphan")
    started = time.monotonic()
    result = _next(tmp_path, timeout=5)
    assert result["status"] == "timeout", result
    assert time.monotonic() - started < 30
    assert _ended(int((tmp_path / "child.pid").read_text(encoding="utf-8")))


def test_runtime_command_timeout_keeps_the_batch_path(tmp_path, monkeypatch):
    launcher = _launcher(tmp_path, monkeypatch, "new")
    monkeypatch.setenv("FAKE_RESOLVE", "hang")
    started = time.monotonic()
    assert hermes_agent._runtime_target(launcher, tmp_path, 2, os.environ.copy()) == launcher
    assert time.monotonic() - started < 20


def test_usage_identifiers_are_redacted_and_masked(tmp_path, monkeypatch):
    _launcher(tmp_path, monkeypatch, "new")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-for-redaction")
    monkeypatch.setenv("FAKE_USAGE", json.dumps({key: f"{key} private-user test-key-for-redaction"
                                                 for key in hermes_agent._IDENTIFIERS}))
    result = _next(tmp_path, mask=lambda text: text.replace("private-user", "{username}"))
    assert result["status"] == "ok", result
    stored = json.loads((tmp_path / "run" / "hermes-1-usage.json").read_text(encoding="utf-8"))
    log = json.loads((tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8"))
    for key in hermes_agent._IDENTIFIERS:
        expected = f"{key} {{username}} [MASKED]"
        assert result["usage"][key] == stored[key] == log["usage"][key] == expected


def test_an_existing_usage_file_is_never_replaced(tmp_path, monkeypatch):
    _launcher(tmp_path, monkeypatch, "new")
    (tmp_path / "run").mkdir()
    kept = tmp_path / "run" / "hermes-1-usage.json"
    kept.write_text("earlier", encoding="utf-8")
    result = _next(tmp_path)
    assert result["evidence"] == "hermes-2.json"
    assert kept.read_text(encoding="utf-8") == "earlier"
    assert not (tmp_path / "run" / "hermes-1.json").exists()
    assert (tmp_path / "run" / "hermes-2-usage.json").is_file()


_SPAWNER = """
import subprocess, sys
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                         stdout=sys.stdout, stderr=sys.stderr)
open("child.pid", "w").write(str(child.pid))
"""


def test_a_child_started_immediately_is_still_in_the_job(tmp_path, monkeypatch):
    job = hermes_agent._job

    def late_job(process):
        time.sleep(1)  # Without the suspended start the child would exist before the assignment.
        assert not (tmp_path / "child.pid").exists()
        return job(process)

    monkeypatch.setattr(hermes_agent, "_job", late_job)
    with pytest.raises(subprocess.TimeoutExpired):
        hermes_agent._invoke((sys.executable, "-c", _SPAWNER), (), tmp_path, 5, env=os.environ.copy())
    assert _ended(int((tmp_path / "child.pid").read_text(encoding="utf-8")))


def test_a_process_outside_a_job_is_killed_without_running(tmp_path, monkeypatch):
    _launcher(tmp_path, monkeypatch, "new")
    processes = []
    monkeypatch.setattr(hermes_agent, "_job", processes.append)  # Returns None: assignment failed.
    result = _next(tmp_path)
    assert result["status"] == "failed"
    assert result["reason"] == "Could not contain the Hermes process"
    assert processes and all(process.poll() is not None for process in processes)
    assert not _queries(tmp_path)
