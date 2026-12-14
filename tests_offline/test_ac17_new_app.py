"""AC17 FIXTURE only. No physical device, emulator, Appium server or Android APK."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import venv
from pathlib import Path
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = "fieldnotes"
PACKAGE = "com.example.fieldnotes"
ACTIVITY = f"{PACKAGE}.MainActivity"
FOREIGN_APP = "fieldlabels"
SERIAL = "emulator-9876"
TEST_NAME = "test_title_keeps_spaces"
CASE_ID = "NOTES-002"
APK_BYTES = b"FIXTURE placeholder, never install"
APK_SHA = hashlib.sha256(APK_BYTES).hexdigest()

# The new adapter and hooks follow the snippets in docs/ONBOARDING.md.
SCREENS = """
    from mda.screen import Screen


    class FieldNotesScreen(Screen):
        def add_note(self, title):
            self.tap(self.rid('add'))
            self.fill('title', title)
            self.tap(self.rid('save'))

        def check_first_note(self, title):
            self.check('first note title', self.get('row_title').text, title, 'row_title')
"""
CONFTEST = """
    import pytest

    from apps.fieldnotes.screens import FieldNotesScreen
    from mda.testing import app_hooks, app_session

    pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = app_hooks('fieldnotes')


    @pytest.fixture
    def fieldnotes(request):
        with app_session(request) as session:
            yield FieldNotesScreen(session.driver, session.run, session.test, session.profile['package'])
"""
TEST_FILE = """
    import pytest


    @pytest.mark.case({case_id!r})
    @pytest.mark.origin(run='FIXTURE', steps=[1], finding='User-entered title appears in the list')
    def {test_name}(fieldnotes):
        title = {title!r}
        fieldnotes.add_note(title)
        fieldnotes.check_first_note(title)
"""
# This subprocess runs real pytest and real hooks. Only adb and the remote driver are faked.
REPLAY = """
    import base64
    import json
    import os
    import sys
    from pathlib import Path
    from unittest.mock import patch

    import pytest

    package, serial, digest, port, trace_file = sys.argv[1:]
    plan = json.loads(os.environ["MDA_SELECTION"])
    trace = {"source": "FIXTURE", "adb": [], "drivers": [], "quit": 0}
    apk_path = "/data/app/fixture/base.apk"

    def adb_factory(requested_serial):
        assert requested_serial == serial

        def adb(*args):
            trace["adb"].append(list(args))
            responses = {
                ("shell", "dumpsys", "package", package): "versionName=1.0\\nversionCode=1",
                ("shell", "pm", "path", package): f"package:{apk_path}",
                ("shell", "sha256sum", apk_path): f"{digest}  {apk_path}",
                ("shell", "getprop", "ro.build.version.release"): "13",
                ("shell", "getprop", "ro.build.version.sdk"): "33",
                ("shell", "getprop", "ro.product.model"): "FIXTURE",
                ("shell", "pm", "clear", package): "Success",
                ("logcat", "-b", "crash", "-c"): "",
                ("logcat", "-d", "-b", "crash"): "",
            }
            return responses[args]

        return adb

    class Element:
        def __init__(self, driver, name):
            self.driver = driver
            self.name = name

        def is_displayed(self):
            return True

        def is_enabled(self):
            return True

        def click(self):
            if self.name == "save":
                self.driver.saved = self.driver.draft

        def clear(self):
            assert self.name == "title"
            self.driver.draft = ""

        def send_keys(self, title):
            assert self.name == "title"
            self.driver.draft = title

        @property
        def text(self):
            assert self.name == "row_title"
            return self.driver.saved

    class Driver:
        page_source = '<hierarchy source="FIXTURE"/>'

        def __init__(self):
            self.draft = self.saved = ""

        def find_element(self, strategy, locator):
            prefix = f"{package}:id/"
            assert strategy == "id" and locator.startswith(prefix)
            name = locator.removeprefix(prefix)
            assert name in {"add", "title", "save", "row_title"}
            return Element(self, name)

        def get_screenshot_as_png(self):
            return base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwABAQEAsTj2FAAAAABJRU5ErkJggg=="
            )

        def quit(self):
            trace["quit"] += 1

    def remote(url, *, options):
        trace["drivers"].append({"url": url, "options": options.to_capabilities()})
        assert url == f"http://127.0.0.1:{port}"
        return Driver()

    with patch("mda.device.emulator_adb", side_effect=adb_factory), patch("mda.device.webdriver.Remote", side_effect=remote):
        code = pytest.main([*plan["nodeids"], "--rootdir", ".", "-q", "-p", "no:cacheprovider"])
    Path(trace_file).write_text(json.dumps(trace), encoding="utf-8")
    sys.exit(code)
"""


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def fixture_repo(tmp_path):
    repo = tmp_path / "fixture_repo"
    for folder in ("mda", "scripts"):
        shutil.copytree(ROOT / folder, repo / folder, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "pytest.ini", repo)
    adapter = repo / "apps" / APP
    (adapter / "tests").mkdir(parents=True)
    suites = {
        "smoke": [f"apps/{APP}/tests/test_smoke.py"],
        "titles": [f"apps/{APP}/tests/test_titles.py"],
    }
    apk = f"apk/{APP}/fieldnotes-1.0.apk"
    profile = {
        "app_id": APP,
        "package": PACKAGE,
        "activity": ACTIVITY,
        "apk": apk,
        "apk_sha256": APK_SHA,
        "appium_port": 4751,
        "tests": f"apps/{APP}/tests",
        "default_suite": "smoke",
        "suites": suites,
    }
    write_json(adapter / "app.json", profile)
    (repo / apk).parent.mkdir(parents=True)
    (repo / apk).write_bytes(APK_BYTES)
    (adapter / "screens.py").write_text(dedent(SCREENS), encoding="utf-8")
    (adapter / "tests" / "conftest.py").write_text(dedent(CONFTEST), encoding="utf-8")
    for suite, case, title, test in (
        ("smoke", "NOTES-001", "Milk", "test_added_note_is_listed_first"),
        ("titles", CASE_ID, "Oat milk", TEST_NAME),
    ):
        (repo / suites[suite][0]).write_text(
            dedent(TEST_FILE).format(case_id=case, title=title, test_name=test), encoding="utf-8"
        )

    # The unmodified PowerShell runner looks for this project-relative interpreter.
    env_root = repo / ".venv"
    venv.EnvBuilder(with_pip=False).create(env_root)
    dependencies = Path(sysconfig.get_path("purelib"))
    (env_root / "Lib" / "site-packages" / "fixture_dependencies.pth").write_text(
        str(dependencies) + "\n", encoding="utf-8"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("MDA_") and not k.startswith("PYTEST_")}
    env.update(PYTHONPATH=str(repo), PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return repo, env_root / "Scripts" / "python.exe", env, profile


def run(repo, env, *command, expected=0):
    proc = subprocess.run(
        list(map(str, command)), cwd=repo, env=env, text=True, encoding="utf-8",
        errors="replace", capture_output=True, timeout=90,
    )
    assert proc.returncode == expected, f"{command[0]}: {proc.stdout}\n{proc.stderr}"
    return proc.stdout + proc.stderr


def seed_foreign_history(repo, run_meta):
    """Same test name and build fingerprint, with a different app and a prior product failure."""
    foreign = repo / "evidence" / "runs" / "20010101T000000Z-FIXTURE-foreign-replay"
    write_json(foreign / "run.json", {
        **run_meta, "run_id": foreign.name, "app_id": FOREIGN_APP, "package": f"com.example.{FOREIGN_APP}",
        "started_at": "2001-01-01T00:00:00Z", "finished_at": "2001-01-01T00:00:01Z", "pytest_exit": 1,
    })
    write_json(foreign / "summary.json", [{"test": TEST_NAME, "case": CASE_ID, "status": "FAIL_PRODUCT"}])
    (foreign / "steps.jsonl").write_text(json.dumps({
        "seq": 1, "test": TEST_NAME, "action": "check", "check": "FIXTURE foreign title",
        "result": "FAIL", "expected": "fresh", "actual": "old",
    }) + "\n", encoding="utf-8")
    return foreign


@pytest.mark.skipif(sys.platform != "win32", reason="The PowerShell runner uses the Windows toolchain layout")
def test_new_app_onboards_without_reference_apps(fixture_repo):
    repo, python, env, profile = fixture_repo
    runner = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", repo / "scripts/run_tests.ps1"]
    catalog = [python, "-m", "mda.catalog"]
    assert list((repo / "apps").glob("*/app.json")) == [repo / "apps" / APP / "app.json"]
    loaded = run(repo, env, python, "-c",
                 "import json; from mda.config import app_ids, load; print(json.dumps([app_ids(), load('fieldnotes')]))")
    assert json.loads(loaded) == [[APP], profile]

    suites = run(repo, env, *runner, "-App", APP, "-ListSuites")
    assert "smoke (default): 1 case(s)" in suites
    assert "titles: 1 case(s)" in suites
    cases = run(repo, env, *runner, "-App", APP, "-ListCases")
    assert cases.splitlines() == [
        "NOTES-001  smoke  test_added_note_is_listed_first", f"{CASE_ID}  titles  {TEST_NAME}",
    ]
    assert json.loads(run(repo, env, *catalog, f"--app={APP}"))["case_ids"] == ["NOTES-001"]
    plan = json.loads(run(repo, env, *catalog, f"--app={APP}", f"--case={CASE_ID}"))
    assert plan["case_ids"] == [CASE_ID]
    assert plan["nodeids"] == [f"apps/{APP}/tests/test_titles.py::{TEST_NAME}"]
    assert "Unknown app 'missing_fixture'" in run(repo, env, *runner, "-App", "missing_fixture", expected=2)
    assert "Unknown app 'missing_fixture'" in run(repo, env, *catalog, "--app=missing_fixture", expected=2)
    assert "Unknown case 'NOTES-999'" in run(repo, env, *runner, "-App", APP, "-Case", "NOTES-999", expected=2)
    assert not (repo / "evidence").exists()
    assert not (repo / "memory").exists()

    replay = repo / "evidence" / "runs" / "FIXTURE-fieldnotes-replay"
    trace_file = repo / "fixture-device.json"
    run(repo, {
        **env, "MDA_SERIAL": SERIAL, "MDA_RUN_DIR": str(replay), "MDA_APK_SHA256": APK_SHA,
        "MDA_SELECTION": json.dumps(plan),
    }, python, "-c", dedent(REPLAY), PACKAGE, SERIAL, APK_SHA, profile["appium_port"], trace_file)
    trace = read_json(trace_file)
    assert trace["source"] == "FIXTURE"
    assert trace["quit"] == len(trace["drivers"]) == 1
    options = trace["drivers"][0]["options"]
    assert (options["appium:appPackage"], options["appium:appActivity"], options["appium:udid"]) == (
        PACKAGE, ACTIVITY, SERIAL,
    )
    assert [c for c in trace["adb"] if c[:3] == ["shell", "pm", "clear"]] == [["shell", "pm", "clear", PACKAGE]]
    assert trace["adb"].count(["logcat", "-b", "crash", "-c"]) == 1

    meta = read_json(replay / "run.json")
    assert (meta["app_id"], meta["package"], meta["apk_sha256"]) == (APP, PACKAGE, APK_SHA)
    assert (meta["selected_case_ids"], meta["executed_case_ids"]) == ([CASE_ID], [CASE_ID])
    assert (meta["ai_involved"], meta["model_calls"], meta["pytest_exit"]) == (False, 0, 0)
    summary = read_json(replay / "summary.json")
    assert [(r["test"], r["case"], r["status"], r["origin"]["run"]) for r in summary] == [
        (TEST_NAME, CASE_ID, "PASS", "FIXTURE"),
    ]
    steps = [json.loads(line) for line in (replay / "steps.jsonl").read_text(encoding="utf-8").splitlines()]
    check, = [s for s in steps if s["action"] == "check"]
    assert (check["check"], check["expected"], check["actual"], check["result"]) == (
        "first note title", "Oat milk", "Oat milk", "PASS",
    )
    screenshot, hierarchy = [replay / file for file in check["evidence"]]
    assert screenshot.read_bytes().startswith(b"\x89PNG")
    assert 'source="FIXTURE"' in hierarchy.read_text(encoding="utf-8")

    foreign = seed_foreign_history(repo, meta)
    learner = [python, repo / "scripts/learn.py", "--run"]
    run(repo, env, *learner, foreign)
    foreign_memory = repo / "memory" / FOREIGN_APP / "knowledge.json"
    before = foreign_memory.read_bytes()
    run(repo, env, *learner, replay)
    assert foreign_memory.read_bytes() == before
    ours = read_json(repo / "memory" / APP / "knowledge.json")
    theirs = json.loads(before)
    build_key = f"{meta['apk_sha256']}|{meta['build']}"
    own_history = ours["builds"][build_key]["tests"][TEST_NAME]
    other_history = theirs["builds"][build_key]["tests"][TEST_NAME]
    assert [(o["run_id"], o["status"]) for o in own_history] == [(replay.name, "PASS")]
    assert [(o["run_id"], o["status"]) for o in other_history] == [(foreign.name, "FAIL_PRODUCT")]
    analysis = read_json(repo / "evidence" / "reports" / APP / f"analysis-{replay.name}.json")
    assert [(c["test"], c["comparison"]) for c in analysis["cases"]] == [(TEST_NAME, "first_seen_pass")]

