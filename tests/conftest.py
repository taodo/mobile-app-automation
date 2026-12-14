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
from mda.evidence import ACTIVITY, PACKAGE, ROOT, Run, apk_sha256, new_run_id, now  # noqa: E402

RESULTS = []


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
    installed = config._mda_adb('shell', 'dumpsys', 'package', PACKAGE)
    version = next((ln.strip() for ln in installed.splitlines() if 'versionName=' in ln), 'NOT INSTALLED')
    code = next((ln.split()[0].split('=')[1] for ln in installed.splitlines() if 'versionCode=' in ln), '?')
    build = f"{version.replace('versionName=', '')} ({code})"
    config._mda_build_key = f'{apk_sha256()}|{build}'
    config._mda_knowledge = Path(os.environ.get('MDA_MEMORY') or ROOT / 'memory') / 'saucelabs' / 'knowledge.json'
    run.meta(app_id='saucelabs', build=build, kind='replay', ai_involved=False, model_calls=0, started_at=now(), apk_sha256=apk_sha256(),
             package=PACKAGE, installed=version, device={'serial': serial,
             'android': config._mda_adb('shell', 'getprop', 'ro.build.version.release').strip(),
             'api': config._mda_adb('shell', 'getprop', 'ro.build.version.sdk').strip(),
             'model': config._mda_adb('shell', 'getprop', 'ro.product.model').strip()})


@pytest.fixture
def app(request):
    config = request.config
    adb, run = config._mda_adb, config._mda_run
    test_id = request.node.name
    adb('shell', 'pm', 'clear', PACKAGE)  # clean state for this one app only
    adb('logcat', '-b', 'crash', '-c')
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


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    failed = report.failed
    if not (report.when == 'call' or failed):
        return
    if not failed:
        status = 'SKIPPED' if report.skipped else 'PASS'
    elif report.when == 'call' and call.excinfo.errisinstance(ProductFailure):
        status = 'FAIL_PRODUCT'
    else:
        status = 'ERROR_INCONCLUSIVE'  # locator, setup or infrastructure: not evidence about the product
    helper = getattr(item, '_mda_app', None)
    message = str(call.excinfo.value).split('\n')[0][:600] if failed else None
    if helper:
        if failed:
            try:
                log = helper.crash_log()
                if log:
                    (helper.run.dir / f'crash-{item.name}.log').write_text(log, encoding='utf-8')
            except Exception:  # evidence capture must not replace the real failure
                pass
        try:
            helper.record('test_end', status, shot=failed, message=message)
        except WebDriverException:
            pass
    marker = item.get_closest_marker('origin')
    RESULTS.append({'test': item.name, 'status': status, 'message': message,
                    'origin': marker.kwargs if marker else None})


def pytest_sessionfinish(session, exitstatus):
    if session.config.option.collectonly:
        return
    run = session.config._mda_run
    run.meta(finished_at=now(), pytest_exit=int(exitstatus))
    (run.dir / 'summary.json').write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False), encoding='utf-8')
