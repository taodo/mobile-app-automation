import json
import os
import sys
from pathlib import Path

import pytest
from appium import webdriver
from appium.options.android import UiAutomator2Options
from selenium.common.exceptions import WebDriverException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mda.app import Adb, App, ProductFailure  # noqa: E402
from mda.catalog import case_id  # noqa: E402
from mda.evidence import ACTIVITY, PACKAGE, ROOT, Run, new_run_id, now  # noqa: E402
from mda.session import apk_meta, executed_meta, identity, selection_meta  # noqa: E402
from mda.verdict import add_phase, classify, error_message, open_crash_window  # noqa: E402

RESULTS = {}  # test name -> its single row


def pytest_configure(config):
    config.addinivalue_line('markers', 'origin(run, steps, finding): exploratory evidence this test came from')
    if config.option.collectonly:
        return  # listing tests must not touch the device or create a run folder
    serial = os.environ.get('MDA_SERIAL', '')
    if not serial.startswith('emulator-'):
        raise pytest.UsageError('Set MDA_SERIAL to the test emulator serial (use scripts\\run_tests.ps1). '
                                'The suite clears app data, so it only runs against emulators.')
    run_dir = os.environ.get('MDA_RUN_DIR')
    run = Run(Path(run_dir).name, run_dir) if run_dir else Run(new_run_id('replay'))
    config._mda_run = run
    config._mda_adb = Adb(str(Path(os.environ['ANDROID_HOME']) / 'platform-tools' / 'adb.exe'), serial)
    found = identity(config._mda_adb, PACKAGE)
    config._mda_build_key = f"{found['sha256']}|{found['build']}"
    config._mda_knowledge = Path(os.environ.get('MDA_MEMORY') or ROOT / 'memory') / 'saucelabs' / 'knowledge.json'
    run.meta(app_id='saucelabs', kind='replay', ai_involved=False, model_calls=0, started_at=now(),
             **apk_meta(found), device={'serial': serial,
             'android': config._mda_adb('shell', 'getprop', 'ro.build.version.release').strip(),
             'api': config._mda_adb('shell', 'getprop', 'ro.build.version.sdk').strip(),
             'model': config._mda_adb('shell', 'getprop', 'ro.product.model').strip()})


def pytest_collection_finish(session):
    run = getattr(session.config, '_mda_run', None)
    if run is not None:
        run.meta(**selection_meta(session.items))


@pytest.fixture
def app(request):
    config = request.config
    adb, run = config._mda_adb, config._mda_run
    test_id = request.node.name
    adb('shell', 'pm', 'clear', PACKAGE)  # clean state for this one app only
    open_crash_window(adb)
    options = UiAutomator2Options().load_capabilities({
        'platformName': 'Android', 'appium:udid': os.environ['MDA_SERIAL'], 'appium:appPackage': PACKAGE,
        'appium:appActivity': ACTIVITY, 'appium:appWaitActivity': '*', 'appium:noReset': True,
        'appium:disableWindowAnimation': True, 'appium:newCommandTimeout': 300})
    driver = webdriver.Remote(os.environ.get('MDA_APPIUM', 'http://127.0.0.1:4723'), options=options)
    helper = App(driver, adb, run, test_id, config._mda_knowledge, config._mda_build_key)
    request.node._mda_app = helper
    try:
        helper.on_catalog()
        yield helper
    finally:
        driver.quit()


def crash_of(helper):
    """This package's crash since the current test began; '' when there is none or it cannot be read."""
    if not helper:
        return ''
    try:
        return helper.crash_log()
    except Exception:  # evidence capture must not replace the real failure
        return ''


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    failed, phase = report.failed, report.when
    if not (phase == 'call' or failed):
        return
    helper = getattr(item, '_mda_app', None)
    status, message, crash = 'PASS', None, ''
    if report.skipped:
        status = 'SKIPPED'
    elif failed:
        error = call.excinfo.value
        crash = crash_of(helper) if phase != 'teardown' else ''
        status = classify(phase, error, ProductFailure, lambda: crash)
        message = error_message(error)
        if status == 'FAIL_PRODUCT' and not isinstance(error, ProductFailure):
            message = f'App crashed during a wait: {message}'
    if helper:
        if crash:
            (helper.run.dir / f'crash-{item.name}.log').write_text(crash, encoding='utf-8')
        try:
            if phase == 'teardown':  # the driver may already be gone
                helper.record('teardown_error', status, message=message)
            else:
                helper.record('test_end', status, shot=failed, message=message)
        except WebDriverException:
            pass
    marker = item.get_closest_marker('origin')
    add_phase(RESULTS, {'test': item.name, 'case': case_id(item), 'origin': marker.kwargs if marker else None},
              phase, status, message)


def pytest_sessionfinish(session, exitstatus):
    if session.config.option.collectonly:
        return
    run = session.config._mda_run
    run.meta(finished_at=now(), pytest_exit=int(exitstatus), **executed_meta(list(RESULTS.values())))
    (run.dir / 'summary.json').write_text(json.dumps(list(RESULTS.values()), indent=2, ensure_ascii=False), encoding='utf-8')
