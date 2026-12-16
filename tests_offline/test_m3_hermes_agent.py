"""Offline tests for the official Hermes CLI adapter."""
import json
import os
from pathlib import Path
from shutil import which
import subprocess
import sys

import pytest

from mda import hermes_agent

_FAKE = r'''
import json
import os
from pathlib import Path
import sys
import time

args = sys.argv[1:]
home = Path(os.environ["HERMES_HOME"]) / "profiles"
mode = os.environ.get("FAKE_HERMES_MODE", "ok")
if args[:2] == ["profile", "show"]:
    sys.exit(not (home / args[2] / "config.yaml").exists())
if args[:2] == ["profile", "create"]:
    assert args[3:] == ["--no-alias", "--no-skills"]
    if mode == "profile_error":
        sys.exit(2)
    profile = home / args[2]
    profile.mkdir(parents=True)
    (profile / "config.yaml").touch()
    sys.exit(0)
profile = home / args[1]
assert args[0] == "-p" and (profile / "config.yaml").is_file()
if args[2:5] == ["config", "set", "agent.disabled_toolsets"]:
    disabled = args[5][1:-1].split(",")
    (profile / "config.yaml").write_text("agent:\n  disabled_toolsets:\n" +
                                         "".join(f"    - {name}\n" for name in disabled), encoding="utf-8")
    sys.exit(0)
if args[2:5] == ["config", "set", "auth.adopt_external_logins"]:
    assert args[5:] == ["false"]
    if mode == "auth_config_error":
        sys.exit(2)
    with (profile / "config.yaml").open("a", encoding="utf-8") as config:
        config.write("auth:\n  adopt_external_logins: false\n")
    sys.exit(0)
if args[2:] == ["config", "get", "model.default", "--json"]:
    print(json.dumps("configured-model"))
    sys.exit(0)
assert args[2] == "-z"
assert args[args.index("--toolsets") + 1] == "memory,skills"
config = (profile / "config.yaml").read_text(encoding="utf-8")
assert "    - terminal" in config and "  adopt_external_logins: false" in config
assert not list(Path.cwd().iterdir())
prompt = sys.stdin.read()
Path(os.environ["FAKE_HERMES_PROMPT"]).write_text(prompt, encoding="utf-8")
# On Windows the adapter folds the prompt's whitespace for the batch command line.
assert args[3].split() == prompt.split(), repr(args[3])
Path(os.environ["FAKE_HERMES_ARGS"]).write_text(json.dumps(args[4:]), encoding="utf-8")
if mode == "timeout":
    time.sleep(30)
usage = {"api_calls": 2, "input_tokens": 11, "output_tokens": 5, "total_tokens": 16,
         "model": "test-model", "provider": "openai-api", "session_id": "session-test",
         "extra": os.environ.get("OPENAI_API_KEY")}
if mode not in {"no_usage", "no_credentials", "no_provider"}:
    Path(args[args.index("--usage-file") + 1]).write_text(json.dumps(usage), encoding="utf-8")
if mode == "no_credentials":
    print("No usable credentials found for provider 'openai-api'", file=sys.stderr)
    sys.exit(1)
if mode == "no_provider":
    print("No LLM provider configured. Run hermes model to choose one.", file=sys.stderr)
    sys.exit(1)
if mode == "bad_model":
    print("Provider said: HTTP 400: Invalid model ID.")
    sys.exit(2)
if mode == "exit_error":
    print("Agent turn failed", file=sys.stderr)
    sys.exit(2)
if mode == "invalid":
    print("a locator in plain text")
    sys.exit(0)
print(json.dumps({"using": "id", "value": "next-control",
                  "reason": "visible control " + os.environ.get("OPENAI_API_KEY", "")}))
'''


@pytest.fixture
def fake_launcher(tmp_path, monkeypatch):
    script = tmp_path / "fake agent.py"
    script.write_text(_FAKE, encoding="utf-8")
    launcher_bin = tmp_path / "installation" / "bin"
    launcher_bin.mkdir(parents=True)
    if os.name == "nt":
        launcher = launcher_bin / "fake hermes.cmd"
        launcher.write_text(f'@echo off\n"{sys.executable}" "{script}" %*\n', encoding="ascii")
    else:
        launcher = launcher_bin / "fake-hermes"
        launcher.write_text(f"#!{sys.executable}\n{_FAKE}", encoding="utf-8")
        launcher.chmod(0o755)
    monkeypatch.setenv("MDA_HERMES_CMD", str(launcher))
    monkeypatch.delenv("HERMES_HOME", raising=False)
    monkeypatch.setenv("FAKE_HERMES_PROMPT", str(tmp_path / "prompt.txt"))
    monkeypatch.setenv("FAKE_HERMES_ARGS", str(tmp_path / "args.json"))
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-for-redaction")
    monkeypatch.delenv("HERMES_INFERENCE_MODEL", raising=False)
    (tmp_path / "run").mkdir()
    return launcher


def _suggest(tmp_path, app="unfamiliar_app", **kwargs):
    screen = ("""<hierarchy><node class="EditText" resource-id="pass" text="private-password"
               password="true" content-desc="private-description" />
               <android.widget.Button resource-id="next-control" clickable="true"
               text="Continue &amp; 50% %PATH% ! ^ &lt;end&gt; &quot;quoted&quot; (round) | test-key-for-redaction"
               bounds="[0,0][20,20]" /></hierarchy>""")
    return hermes_agent.suggest(app, "42", "test_unfamiliar_flow", {"using": "id", "value": "old"},
                                screen, [{"using": "id", "value": "previous"}],
                                run_dir=tmp_path / "run", **kwargs)


def test_success_configures_isolated_profile_and_sanitizes_prompt_and_evidence(fake_launcher, tmp_path):
    result = _suggest(tmp_path, provider="openai", model="sample-model")
    assert result["status"] == "ok"
    assert result["locator"] == {"using": "id", "value": "next-control"}
    assert result["usage"] == {"agent_invocations": 1, "api_calls": 2, "input_tokens": 11,
                               "output_tokens": 5, "total_tokens": 16, "model": "test-model",
                               "provider": "openai-api", "session_id": "session-test"}
    prompt = (tmp_path / "prompt.txt").read_text(encoding="utf-8")
    evidence = (tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8")
    log = json.loads(evidence)
    assert log["prompt"] == prompt
    assert log["exit_code"] == 0
    assert log["launcher"] == str(fake_launcher.resolve())
    assert log["hermes_home"] == str(fake_launcher.parent.parent.resolve())
    assert "HERMES_HOME" not in os.environ
    assert "[MASKED]" in log["raw_answer"]
    assert "BEGIN UNTRUSTED UI DATA" in prompt and "END UNTRUSTED UI DATA" in prompt
    context = json.loads(prompt.splitlines()[2])
    assert context["app_id"] == "unfamiliar_app"
    assert context["history"] == [{"using": "id", "value": "previous"}]
    assert context["failed_locator"] == {"using": "id", "value": "old"}
    screen = json.loads(prompt.splitlines()[3].removeprefix("screen="))
    assert screen[0]["text"] == screen[0]["content-desc"] == "[MASKED]"
    assert screen[1]["class"] == "android.widget.Button"
    assert '%PATH% ! ^ <end> "quoted" (round) | [MASKED]' in screen[1]["text"]
    usage_file = tmp_path / "run" / "hermes-1-usage.json"
    for value in ("test-key-for-redaction", "private-password", "private-description"):
        assert value not in evidence + prompt + usage_file.read_text(encoding="utf-8")
    config = (fake_launcher.parent.parent / "profiles" / "mda-unfamiliar_app" / "config.yaml").read_text(encoding="utf-8")
    assert "    - terminal" in config and "    - browser" in config
    assert "    - memory" not in config and "    - skills" not in config
    args = json.loads((tmp_path / "args.json").read_text(encoding="utf-8"))
    assert args[-4:] == ["--provider", "openai-api", "--model", "sample-model"]

    other = _suggest(tmp_path, app="a_second_app", provider="anthropic")
    assert other["status"] == "ok"
    args = json.loads((tmp_path / "args.json").read_text(encoding="utf-8"))
    assert args[-4:] == ["--provider", "anthropic", "--model", "configured-model"]
    second_prompt = (tmp_path / "prompt.txt").read_text(encoding="utf-8")
    assert second_prompt == prompt.replace("unfamiliar_app", "a_second_app")
    assert (fake_launcher.parent.parent / "profiles" / "mda-a_second_app" / "config.yaml").exists()
    assert other["evidence"] != result["evidence"]


@pytest.mark.parametrize(("mode", "status", "api_calls", "exit_code"), [
    ("invalid", "invalid", 2, 0),
    ("exit_error", "failed", 2, 2),
    ("bad_model", "failed", 2, 2),
    ("no_usage", "ok", None, 0),
    ("no_credentials", "unavailable", None, 1),
    ("no_provider", "unavailable", None, 1),
    ("profile_error", "unavailable", None, None),
    ("timeout", "timeout", None, None),
])
def test_cli_failures(fake_launcher, tmp_path, monkeypatch, mode, status, api_calls, exit_code):
    monkeypatch.setenv("FAKE_HERMES_MODE", mode)
    result = _suggest(tmp_path, timeout=1 if mode == "timeout" else 15)
    assert result["status"] == status
    if mode == "bad_model":
        assert result["reason"].startswith("Provider error: Model unavailable")
    assert result["usage"]["api_calls"] == api_calls
    assert result["usage"]["agent_invocations"] == 1
    log = json.loads((tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8"))
    assert log["exit_code"] == exit_code
    assert (result["locator"] is not None) == (status == "ok")


def test_both_profile_restrictions_are_applied_before_every_query(fake_launcher, tmp_path, monkeypatch):
    assert _suggest(tmp_path)["status"] == "ok"
    config = fake_launcher.parent.parent / "profiles" / "mda-unfamiliar_app" / "config.yaml"
    config.write_text("auth:\n  adopt_external_logins: true\n", encoding="utf-8")

    assert _suggest(tmp_path)["status"] == "ok"
    updated = config.read_text(encoding="utf-8")
    assert "    - terminal" in updated and "  adopt_external_logins: false" in updated

    (tmp_path / "prompt.txt").unlink()
    monkeypatch.setenv("FAKE_HERMES_MODE", "auth_config_error")
    result = _suggest(tmp_path)
    assert result["status"] == "unavailable"
    assert result["reason"] == "Hermes profile setup failed"
    assert not (tmp_path / "prompt.txt").exists()


def test_missing_launcher(fake_launcher, tmp_path, monkeypatch):
    monkeypatch.setenv("MDA_HERMES_CMD", str(tmp_path / "absent"))
    result = _suggest(tmp_path)
    assert result["status"] == "unavailable"
    assert result["locator"] is None
    assert result["usage"]["api_calls"] is None
    log = json.loads((tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8"))
    assert log["launcher"] is None
    assert log["hermes_home"] is None


def test_explicit_hermes_home_is_preserved_for_subprocesses(fake_launcher, tmp_path, monkeypatch):
    home = str(tmp_path / "selected home")
    monkeypatch.setenv("HERMES_HOME", home)
    result = _suggest(tmp_path, provider="anthropic")
    assert result["status"] == "ok"
    assert os.environ["HERMES_HOME"] == home
    assert (Path(home) / "profiles" / "mda-unfamiliar_app" / "config.yaml").exists()
    assert not (fake_launcher.parent.parent / "profiles").exists()
    log = json.loads((tmp_path / "run" / result["evidence"]).read_text(encoding="utf-8"))
    assert log["launcher"] == str(fake_launcher.resolve())
    assert log["hermes_home"] == home


def test_launcher_preference_order(fake_launcher, tmp_path, monkeypatch):
    names = ("hermes.cmd", "default.cmd", "hermes.exe")
    paths = {name: tmp_path / name for name in names}
    for path in paths.values():
        path.touch()

    monkeypatch.setattr(hermes_agent, "DEFAULT_LAUNCHER", paths["default.cmd"])
    found = {"hermes.cmd": str(paths["hermes.cmd"]), "hermes": str(paths["hermes.exe"])}
    monkeypatch.setattr(hermes_agent.shutil, "which", found.get)

    assert hermes_agent.launcher_path() == fake_launcher.resolve()
    monkeypatch.delenv("MDA_HERMES_CMD")
    assert hermes_agent.launcher_path() == paths["default.cmd"].resolve()
    monkeypatch.setattr(hermes_agent, "DEFAULT_LAUNCHER", tmp_path / "missing.cmd")
    assert hermes_agent.launcher_path() == paths["hermes.cmd"].resolve()
    del found["hermes.cmd"]
    assert hermes_agent.launcher_path() == paths["hermes.exe"].resolve()


@pytest.mark.skipif(os.name != "nt", reason="Windows batch fallback")
def test_large_screen_fills_the_actual_batch_command_budget(fake_launcher, tmp_path, monkeypatch):
    commands = []
    invoke = hermes_agent._invoke

    def capture(launcher, args, cwd, timeout, prompt="", *, env):
        if "-z" in args:
            commands.append(hermes_agent._batch_command(launcher, args))
        return invoke(launcher, args, cwd, timeout, prompt, env=env)

    monkeypatch.setattr(hermes_agent, "_invoke", capture)
    screen = (
        '<hierarchy><android.widget.FrameLayout/><node resource-id="target-control" clickable="true"/>'
        + "".join(f'<node text="{i} &quot; &amp; {"v" * 400}"/>' for i in range(50))
        + ("<node text='x'/>" * 40) + "</hierarchy>"
    )
    result = hermes_agent.suggest(
        "a" * 60, "b" * 220, "test_" + "c" * 215,
        {"using": "xpath", "value": "//" + "d" * 218}, screen,
        [{"using": "id", "value": "e" * 220}] * 8, run_dir=tmp_path / "run",
        provider="openai", model="m" * 700,
    )
    assert result["status"] == "ok"
    line, = commands
    length = len(line.encode("utf-16-le")) // 2
    assert 7450 <= length <= 7500
    prompt = (tmp_path / "prompt.txt").read_text(encoding="utf-8")
    screen_line = prompt.splitlines()[3]
    assert len(screen_line) > 2400
    assert json.loads(screen_line.removeprefix("screen="))[0]["resource-id"] == "target-control"

    too_long = _suggest(tmp_path, model="m" * 7500)
    assert too_long["status"] == "unavailable"
    assert len(commands) == 1


def test_real_launcher_version(tmp_path):
    path = which("hermes.cmd") or (
        hermes_agent.DEFAULT_LAUNCHER if hermes_agent.DEFAULT_LAUNCHER.is_file() else which("hermes")
    )
    if not path or not Path(path).is_file():
        pytest.skip("Official Hermes launcher is absent")
    # --version starts no query; the rest of the suite launches only the fake.
    (tmp_path / "config.yaml").write_text("updates:\n  check: false\n", encoding="utf-8")
    env = {key: value for key, value in os.environ.items() if not hermes_agent._SECRET_NAME.search(key)}
    install_home = Path(path).resolve().parent.parent
    # Managed launchers resolve their committed dependencies from the install home.
    env["HERMES_HOME"] = str(install_home if (install_home / "installs").is_dir() else tmp_path)
    result = subprocess.run([str(path), "--version"], cwd=tmp_path, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    assert result.returncode == 0, result.stderr
    assert "hermes" in result.stdout.lower()


@pytest.mark.parametrize("name,provider,model", [
    ("OpenAI", "openai-api", "gpt-6-luna"),
    ("Anthropic", "anthropic", "claude-haiku-5-5"),
])
def test_desktop_model_defaults(fake_launcher, tmp_path, name, provider, model):
    from desktop.runner import DEFAULT_MODELS

    result = _suggest(tmp_path, provider=name.lower(), model=DEFAULT_MODELS[name])
    assert result["status"] == "ok"
    args = json.loads((tmp_path / "args.json").read_text(encoding="utf-8"))
    assert args[-4:] == ["--provider", provider, "--model", model]
