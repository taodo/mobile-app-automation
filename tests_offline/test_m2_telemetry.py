"""Offline coverage for the M2 driver seam and pytest timing artifact."""
import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

import pytest
from selenium.common.exceptions import NoSuchElementException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.remote.command import Command
from selenium.webdriver.remote.webdriver import WebDriver

from mda import telemetry

ROOT = Path(__file__).resolve().parents[1]
CATEGORIES = ('reset_s', 'session_s', 'lookup_s', 'interaction_s', 'evidence_s',
              'other_driver_s', 'hermes_s', 'quit_s', 'idle_s')


def assert_partition(row):
    assert all(row[key] >= 0 for key in CATEGORIES)
    assert sum(row[key] for key in CATEGORIES) == pytest.approx(row['total_s'])


def test_driver_categories_and_lookup_failures(monkeypatch):
    clock = 0

    def advance(seconds):
        nonlocal clock
        clock += seconds

    monkeypatch.setattr(telemetry, 'perf_counter', lambda: clock)

    class Driver:
        def execute(self, command, params=None):
            advance(1)
            if command == Command.FIND_CHILD_ELEMENT:
                raise NoSuchElementException('missing child')
            if command in (Command.FIND_ELEMENTS, Command.FIND_CHILD_ELEMENTS):
                return {'value': []}
            if command == Command.FIND_ELEMENT and params == {'missing': True}:
                return {'value': None}
            return {'value': 'found'}

        def quit(self):
            self.execute(Command.QUIT)
            advance(1)

    driver = Driver()
    tele = telemetry.attach(driver)
    with tele.measure('reset_s'):
        advance(2)
    with tele.measure('session_s'):
        advance(3)
    driver.execute(Command.FIND_ELEMENT)
    driver.execute(Command.FIND_ELEMENT, {'missing': True})
    driver.execute(Command.FIND_ELEMENTS)
    driver.execute(Command.FIND_CHILD_ELEMENTS)
    with pytest.raises(NoSuchElementException):
        driver.execute(Command.FIND_CHILD_ELEMENT)
    driver.execute(Command.CLICK_ELEMENT)
    driver.execute(Command.GET_PAGE_SOURCE)
    driver.execute(Command.SCREENSHOT)
    driver.execute(Command.GET_ELEMENT_TEXT)
    with tele.own():
        driver.execute(Command.FIND_ELEMENTS)
        with tele.own():
            driver.execute(Command.FIND_ELEMENTS)
        advance(2)
    with tele.measure('quit_s'):
        driver.quit()
    advance(3)

    row = tele.data()
    assert_partition(row)
    assert [row[key] for key in CATEGORIES] == [2, 3, 5, 1, 2, 1, 4, 2, 3]
    assert (row['lookups'], row['failed_lookups'], row['wait_timeouts']) == (5, 4, 0)


def test_observer_order_own_and_fail_open(monkeypatch, caplog):
    calls = []
    response = {'value': 'clicked'}
    failure = WebDriverException('driver failure')

    class Driver:
        def execute(self, command, params=None):
            calls.append(('execute', command))
            if command == Command.GO_BACK:
                raise failure
            return response

    class Observer:
        def before(self, command, params):
            calls.append(('before', command, params))
            with tele.own():
                driver.execute(Command.GET_PAGE_SOURCE)
            raise RuntimeError('observer before')

        def after(self, command, params, result):
            assert result is response
            calls.append(('after', command, params))
            raise RuntimeError('observer after')

    def broken_clock():
        raise RuntimeError('clock failure')

    monkeypatch.setattr(telemetry, 'perf_counter', broken_clock)
    monkeypatch.setattr(telemetry, '_warned', set())
    driver = Driver()
    tele = telemetry.attach(driver, Observer())
    wrapper = driver.execute
    assert telemetry.attach(driver) is tele
    assert driver.execute is wrapper

    params = {'id': 'element'}
    assert driver.execute(Command.CLICK_ELEMENT, params) is response
    with pytest.raises(WebDriverException) as exc:
        driver.execute(Command.GO_BACK)
    assert exc.value is failure
    with tele.own():
        assert driver.execute(Command.FIND_ELEMENT) is response
    assert calls == [
        ('before', Command.CLICK_ELEMENT, params), ('execute', Command.GET_PAGE_SOURCE),
        ('execute', Command.CLICK_ELEMENT), ('after', Command.CLICK_ELEMENT, params),
        ('before', Command.GO_BACK, None), ('execute', Command.GET_PAGE_SOURCE),
        ('execute', Command.GO_BACK), ('execute', Command.FIND_ELEMENT),
    ]
    assert tele.data()['lookups'] == 0
    assert caplog.messages.count('Telemetry clock failed (RuntimeError)') == 1
    assert caplog.messages.count('Hermes observer before failed (RuntimeError)') == 1
    assert caplog.messages.count('Hermes observer after failed (RuntimeError)') == 1


def test_real_selenium_find_and_click_use_the_wrapper():
    calls = []
    observed = []

    class Executor:
        def execute(self, command, params):
            calls.append(command)
            if command == Command.NEW_SESSION:
                return {'value': {'sessionId': 'stub-session', 'capabilities': {}}}
            if command == Command.FIND_ELEMENT:
                assert params['using'] == 'css selector'
                assert params['value'] == '#fixture'
                return {'value': {'element-6066-11e4-a52e-4f735466cecf': 'fixture-element'}}
            if command == Command.CLICK_ELEMENT:
                assert params['id'] == 'fixture-element'
            return {'value': None}

        def close(self):
            pass

    class Observer:
        def after(self, command, params, response):
            observed.append((command, response['value']))

    driver = WebDriver(command_executor=Executor(), options=Options())
    tele = telemetry.attach(driver, Observer())
    try:
        element = driver.find_element('css selector', '#fixture')
        element.click()
        assert observed == [(Command.FIND_ELEMENT, element), (Command.CLICK_ELEMENT, None)]
    finally:
        driver.quit()
    assert calls == [Command.NEW_SESSION, Command.FIND_ELEMENT, Command.CLICK_ELEMENT, Command.QUIT]
    row = tele.data()
    assert row['lookups'] == 1
    assert row['failed_lookups'] == 0
    assert_partition(row)


CONFTEST = """
    import os
    import pytest
    from selenium.common.exceptions import NoSuchElementException
    from selenium.webdriver.remote.command import Command

    from mda import knowledge, testing

    class Driver:
        def execute(self, command, params=None):
            if command == Command.FIND_ELEMENT:
                raise NoSuchElementException('fixture lookup missed')
            if command == Command.GET_PAGE_SOURCE:
                return {'value': '<hierarchy/>'}
            return {'value': None}

        def get_screenshot_as_png(self):
            self.execute(Command.SCREENSHOT)
            return b'png'

        @property
        def page_source(self):
            return self.execute(Command.GET_PAGE_SOURCE)['value']

        def quit(self):
            self.execute(Command.QUIT)

    def fake_adb(*args):
        return 'Success' if args[:3] == ('shell', 'pm', 'clear') else ''

    def unavailable(*args):
        raise RuntimeError('fixture connection failed')

    class Observer:
        def __init__(self, driver, tele, run, test, knowledge_path, build_key, app_id):
            assert telemetry_for(driver) is tele
            assert knowledge_path.name == 'knowledge.json'
            assert app_id == 'fixture' and build_key == 'stub|fixture'
            with (run.dir / 'observer.log').open('a') as log:
                log.write(test + '\\n')
            if os.environ['MDA_HERMES'] == 'broken':
                raise RuntimeError('fixture observer unavailable')
            self.path = run.dir / 'commands.log'

        def before(self, command, params):
            with self.path.open('a') as log:
                log.write(command + '\\n')

    def telemetry_for(driver):
        return testing.telemetry.attach(driver)

    testing.load = lambda app_id: {'app_id': app_id, 'package': 'com.fixture.app'}
    testing.device.emulator_adb = lambda serial: fake_adb
    testing.runs.identity = lambda adb, package: {
        'package': package, 'version_name': '0', 'version_code': '0', 'sha256': 'stub', 'build': 'fixture',
    }
    def broken_attach(*args, **kwargs):
        raise RuntimeError('fixture attachment unavailable')

    knowledge.Observer = Observer
    if os.environ['MDA_HERMES'] == 'broken-attach':
        testing.telemetry.attach = broken_attach
    pytest_configure, pytest_collection_finish, pytest_runtest_makereport, pytest_sessionfinish = testing.app_hooks('fixture')

    @pytest.fixture
    def app(request, monkeypatch):
        connect = unavailable if request.node.name == 'test_setup_failed' else lambda *_: Driver()
        monkeypatch.setattr(testing.device, 'connect', connect)
        with testing.app_session(request) as session:
            yield session.driver
"""
REPLAY = """
    from selenium.webdriver.remote.command import Command
    from selenium.webdriver.support.ui import WebDriverWait

    def test_passed(app):
        app.execute(Command.CLICK_ELEMENT)

    def test_failed(app):
        WebDriverWait(app, 0.003, poll_frequency=0.001).until(
            lambda driver: driver.execute(Command.FIND_ELEMENT)
        )

    def test_setup_failed(app):
        assert False, 'setup should prevent this test body from running'
"""


@pytest.mark.parametrize('mode', ['on', 'off', 'broken', 'broken-attach'])
def test_pytest_writes_timing_for_every_outcome(tmp_path, mode):
    (tmp_path / 'conftest.py').write_text(dedent(CONFTEST), encoding='utf-8')
    (tmp_path / 'test_fixture.py').write_text(dedent(REPLAY), encoding='utf-8')
    run_dir = tmp_path / 'run'
    env = {
        **os.environ, 'MDA_HERMES': mode, 'MDA_SERIAL': 'emulator-0', 'MDA_RUN_DIR': str(run_dir),
        'MDA_MEMORY': str(tmp_path / 'memory'), 'PYTHONPATH': str(ROOT),
        'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1',
    }
    for name in ('MDA_SELECTION', 'PYTEST_ADDOPTS'):
        env.pop(name, None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider'],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert '1 failed, 1 passed, 1 error' in proc.stdout
    assert 'fixture connection failed' in proc.stdout
    assert 'TimeoutException' in proc.stdout

    rows = json.loads((run_dir / 'timing.json').read_text(encoding='utf-8'))['tests']
    assert set(rows) == {'test_passed', 'test_failed', 'test_setup_failed'}
    for row in rows.values():
        assert_partition(row)
        assert row['setup_s'] > 0

    passed, failed, setup = (rows[name] for name in ('test_passed', 'test_failed', 'test_setup_failed'))
    assert passed['reset_s'] > 0 and passed['session_s'] > 0 and passed['quit_s'] > 0
    assert passed['wait_timeouts'] == 0 and failed['wait_timeouts'] == 1
    if mode == 'broken-attach':
        assert passed['interaction_s'] == failed['lookups'] == 0
    else:
        assert passed['interaction_s'] > 0 and failed['evidence_s'] > 0
        assert failed['lookups'] == failed['failed_lookups'] >= 1
    assert setup['session_s'] > 0 and setup['call_s'] == 0 and setup['quit_s'] == 0
    assert setup['wait_timeouts'] == 0

    observer_log, command_log = run_dir / 'observer.log', run_dir / 'commands.log'
    if mode in ('off', 'broken-attach'):
        assert not observer_log.exists()
        assert all(row['hermes_s'] == 0 for row in rows.values())
    else:
        assert observer_log.read_text().splitlines() == ['test_passed', 'test_failed']
    if mode == 'on':
        assert command_log.read_text().splitlines().count(Command.CLICK_ELEMENT) == 1
    else:
        assert not command_log.exists()
    steps = [json.loads(line) for line in (run_dir / 'steps.jsonl').read_text(encoding='utf-8').splitlines()]
    warnings = [step for step in steps if step['action'] == 'hermes_warning']
    if mode in ('broken', 'broken-attach'):
        assert [(row['test'], row['result']) for row in warnings] == [
            ('test_passed', 'WARNING'), ('test_failed', 'WARNING'),
        ]
        reason = 'observer' if mode == 'broken' else 'attachment'
        assert all(row['message'] == f'RuntimeError: fixture {reason} unavailable' for row in warnings)
    else:
        assert not warnings
