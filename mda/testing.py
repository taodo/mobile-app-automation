"""pytest lifecycle shared by every app: run creation, per-test reset and driver, selection, verdicts, crashes.

An app's tests/conftest.py needs only:

    from mda.testing import app_hooks, app_session
    pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = app_hooks('<app_id>')
"""
import json
import os
import subprocess
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from selenium.common.exceptions import WebDriverException

from mda import device, recovery, telemetry
from mda import session as runs
from mda.catalog import case_id
from mda.config import ROOT, load
from mda.evidence import now, record, save_summary
from mda.verdict import ProductFailure, add_phase, classify, error_message, open_crash_window, own_crash


def app_hooks(app_id):
    """The four hooks of one app, in the order the docstring unpacks them."""
    profile = load(app_id)

    def pytest_configure(config):
        config.addinivalue_line('markers', 'origin(run, steps, finding): exploratory evidence this test came from')
        config.mda = None
        if config.option.collectonly:
            return  # listing tests must not touch the device or create a run folder
        serial = os.environ.get('MDA_SERIAL', '')
        if not serial.startswith('emulator-'):
            raise pytest.UsageError(f'Set MDA_SERIAL to the test emulator (use scripts\\run_tests.ps1 -App {app_id}). '
                                    'The suite clears app data, so it only runs against emulators.')
        adb = device.emulator_adb(serial)
        try:
            ai = recovery.Settings.from_env()
        except ValueError as error:
            raise pytest.UsageError(str(error)) from None
        run = runs.create_run(profile, 'replay', serial, adb, os.environ.get('MDA_RUN_DIR'))
        meta = run.meta(ai_enabled=ai.enabled)
        config.mda = SimpleNamespace(
            profile=profile, serial=serial, adb=adb, run=run, ai=ai, results={}, timings={},
            build_key=f"{meta['apk_sha256']}|{meta['build']}",
            knowledge=runs.memory_root() / app_id / 'knowledge.json')

    def pytest_collection_finish(session):
        state = session.config.mda
        if state:
            state.run.meta(**runs.selection_meta(session.items))

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(item, call):
        outcome = yield
        _report(item, call, outcome.get_result())

    def pytest_sessionfinish(session, exitstatus):
        _finish(session.config, exitstatus)

    return pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish


@contextmanager
def app_session(request):
    """Clean app data, a new crash window and a driver for one test. Yields what an adapter needs."""
    state, item = request.config.mda, request.node
    tele = _test_timing(item)
    with tele.measure('reset_s'):
        device.reset(state.adb, state.profile['package'])
    open_crash_window(state.adb)
    item.mda_crash_window = True
    record(state.run, 'replay', f"reset {state.profile['app_id']} app", test=item.name, actual='Success')
    with tele.measure('session_s'):
        driver = device.connect(state.profile, state.serial)
    item.mda_driver = driver
    try:
        try:
            tele = telemetry.attach(driver, timing=tele)
            with telemetry.protect('Recovery setup'):
                tele.recovery = recovery.Recovery(
                    state.ai, state.run, item.name, state.knowledge, state.build_key, state.profile['app_id'],
                    crashed=lambda: own_crash(state.adb('logcat', '-d', '-b', 'crash'), state.profile['package']))
                item.mda_recovery = tele.recovery
            if os.environ.get('MDA_HERMES', '').lower() != 'off':
                with tele.own():
                    from mda import knowledge

                    tele.observer = knowledge.Observer(driver, tele, state.run, item.name, state.knowledge,
                                                       state.build_key, state.profile['app_id'])
        except Exception as error:
            if not getattr(item, 'mda_hermes_setup_warned', False):
                item.mda_hermes_setup_warned = True
                with telemetry.protect('Hermes setup warning'):
                    record(state.run, 'replay', 'hermes_warning', result='WARNING', test=item.name,
                           message=f'{type(error).__name__}: {error}'[:300])
        yield SimpleNamespace(driver=driver, adb=state.adb, run=state.run, test=item.name, profile=state.profile,
                              knowledge=state.knowledge, build_key=state.build_key)
    finally:
        item.mda_driver = None
        with tele.measure('quit_s'):
            driver.quit()


def _test_timing(item):
    if not hasattr(item, 'mda_timing'):
        item.mda_timing = telemetry.Telemetry()
    return item.mda_timing


def _crash_of(item):
    """This package's crash since the current test began; '' when there is none or it cannot be read."""
    if not getattr(item, 'mda_crash_window', False):
        return ''
    state = item.config.mda
    try:
        return own_crash(state.adb('logcat', '-d', '-b', 'crash'), state.profile['package'])
    except (OSError, subprocess.SubprocessError):
        return ''


def _recovery_crash(item):
    """The crash of a test that attempted a recovery: what the guard confirmed, or what the buffer holds now."""
    recovered = getattr(item, 'mda_recovery', None)
    if not recovered:
        return ''
    return recovered.crash or (_crash_of(item) if recovered.attempted else '')


def _report(item, call, report):
    state, phase = item.config.mda, report.when
    if not state:
        return
    with telemetry.protect('Telemetry pytest report'):
        tele = _test_timing(item)
        state.timings[item.name] = tele
        tele.phase(report, call)
    if phase != 'call' and report.passed:
        return
    status, message, crash = 'PASS', None, ''
    if report.skipped:
        status = 'SKIPPED'
    elif report.failed:
        error = call.excinfo.value
        crash = _crash_of(item) if phase != 'teardown' else ''
        status = classify(phase, error, ProductFailure, lambda: crash)
        message = error_message(error)
        if status == 'FAIL_PRODUCT' and not isinstance(error, ProductFailure):
            message = f'App crashed during a wait: {message}'
    confirmed = _recovery_crash(item) if phase == 'call' else ''
    if confirmed:  # decides the call, whether it passed, skipped or raised
        status, crash = 'FAIL_PRODUCT', crash or confirmed
        message = 'App crashed in a test that attempted a recovery' + (f' ({message})' if message else '')
    substitutions = getattr(item, 'mda_recovery', None)
    if substitutions and phase == 'call' and not crash and status in ('PASS', 'FAIL_PRODUCT'):
        doubt = substitutions.doubt(status == 'PASS')
        if doubt:
            status, message = 'ERROR_INCONCLUSIVE', f'{doubt}: {message}'[:600] if message else doubt
    marker = item.get_closest_marker('origin')
    add_phase(state.results, {'test': item.name, 'case': case_id(item), 'origin': marker.kwargs if marker else None},
              phase, status, message)
    if crash:
        (state.run.dir / f'crash-{item.name}.log').write_text(crash, encoding='utf-8')
    evidence = {}
    driver = getattr(item, 'mda_driver', None)
    if report.failed and driver:
        try:
            evidence['png'] = driver.get_screenshot_as_png()
            evidence['xml'] = driver.page_source
        except WebDriverException:
            pass
    action = 'teardown_error' if phase == 'teardown' else 'test_end'
    record(state.run, 'replay', action, result=status, test=item.name, label=f'{item.name}-{action}',
           actual=message, message=message, **evidence)


def _finish(config, exitstatus):
    state = getattr(config, 'mda', None)
    if state:
        results = list(state.results.values())
        state.run.meta(finished_at=now(), pytest_exit=int(exitstatus), **runs.executed_meta(results))
        save_summary(state.run, results)
        with telemetry.protect('Telemetry timing file'):
            timings = {name: tele.data() for name, tele in state.timings.items()}
            (state.run.dir / 'timing.json').write_text(json.dumps({'tests': timings}, indent=2), encoding='utf-8')
