"""M3 offline: recovery behind the telemetry seam, its learning, and the verdict guard, on an invented app.

The driver and hermes_agent.suggest are FIXTURES: no device, Appium, Hermes or model is touched.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timedelta, timezone
from itertools import count
from types import ModuleType, SimpleNamespace

import pytest
from appium.webdriver.mobilecommand import MobileCommand
from selenium.common.exceptions import (InvalidSelectorException, NoSuchElementException,
                                        WebDriverException)
from selenium.webdriver.remote.command import Command

from mda import knowledge, recovery, telemetry, testing
from mda.config import ROOT
from mda.evidence import Run, record, save_summary
from mda.verdict import ProductFailure

spec = importlib.util.spec_from_file_location('learn_m3', ROOT / 'scripts' / 'learn.py')
learn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn)

APP, PACKAGE = 'kitebarn', 'org.example.kitebarn'
TEST = 'test_hoist_a_kite'
BUILD = 'b' * 64 + '|4.2 (7)'
OLD = {'using': 'id', 'value': f'{PACKAGE}:id/hoist'}
NEW = {'using': 'accessibility id', 'value': 'Hoist the kite'}
CLOCK = count()


class Driver:
    """present: locator tuple -> number of matches."""

    def __init__(self, *present):
        self.present = {(x['using'], x['value']): 1 for x in (present or [NEW])}
        self.sent = []

    def find_element(self, using, value):
        return self.execute(Command.FIND_ELEMENT, {'using': using, 'value': value})['value']

    def execute(self, command, params=None):
        self.sent.append(command)
        if command == Command.GET_PAGE_SOURCE:
            return {'value': '<hierarchy/>'}
        if command not in (Command.FIND_ELEMENT, Command.FIND_ELEMENTS):
            return {'value': None}
        if params['value'] == '//broken[':
            raise InvalidSelectorException('bad selector')
        found = [f"element:{params['value']}"] * self.present.get((params['using'], params['value']), 0)
        if command == Command.FIND_ELEMENT:
            if not found:
                raise NoSuchElementException(f"no {params['value']}")
            return {'value': found[0]}
        return {'value': found}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Time only moves when a test says so."""
    now = [1000.0]
    monkeypatch.setattr(recovery, 'monotonic', lambda: now[0])
    monkeypatch.delenv('MDA_HERMES', raising=False)
    return now


@pytest.fixture
def agent(monkeypatch):
    """A fake mda.hermes_agent. agent.locator is what it suggests; agent.answer overrides the whole answer."""
    module = ModuleType('mda.hermes_agent')
    module.calls, module.locator, module.answer = [], NEW, None

    def suggest(app_id, build, test, failed_locator, screen_xml, history, *, run_dir, provider=None, model=None,
                timeout=120):
        module.calls.append({'app_id': app_id, 'build': build, 'test': test, 'failed': failed_locator,
                             'history': history, 'run_dir': run_dir, 'timeout': timeout})
        if isinstance(module.answer, Exception):
            raise module.answer
        return module.answer or {
            'status': 'ok', 'locator': module.locator, 'reason': 'renamed', 'evidence': 'hermes-1.json',
            'usage': {'agent_invocations': 1, 'api_calls': 2, 'input_tokens': 10, 'output_tokens': 5,
                      'total_tokens': 15, 'model': 'fake', 'provider': 'fake', 'session_id': 'session-1'}}

    module.suggest = suggest
    monkeypatch.setitem(sys.modules, 'mda.hermes_agent', module)
    return module


def new_run(tmp_path, ai=True):
    moment = datetime(2026, 12, 14, tzinfo=timezone.utc) + timedelta(minutes=next(CLOCK))
    run = Run(moment.strftime('%Y%m%dT%H%M%S000000Z') + '-replay', tmp_path / 'runs' / moment.strftime('%H%M%S'))
    run.meta(kind='replay', app_id=APP, package=PACKAGE, build=BUILD.split('|')[1], apk_sha256=BUILD.split('|')[0],
             device={'model': 'FIXTURE', 'api': '33'}, started_at=moment.isoformat(),
             finished_at=(moment + timedelta(seconds=20)).isoformat(), pytest_exit=0, selected_tests=[TEST],
             ai_enabled=ai, ai_involved=False, model_calls=0)
    return run


def session(tmp_path, driver, run, *, ai=True, settings=None, app=APP, build=BUILD, crashed=False, test=TEST):
    """One test wired the way app_session does it."""
    tele = telemetry.attach(driver)
    tele.recovery = recovery.Recovery(settings or recovery.Settings(enabled=ai), run, test,
                                      tmp_path / 'out' / 'memory' / app / 'knowledge.json', build, app,
                                      crashed=lambda: crashed)
    return tele


def find(driver, locator=OLD):
    return driver.execute(Command.FIND_ELEMENT, dict(locator))['value']


def blocked_find(driver, clock, locator=OLD, seconds=6):
    """An explicit wait: poll twice a second until found or the time is up."""
    for _ in range(seconds * 2):
        try:
            return find(driver, locator)
        except NoSuchElementException:
            clock[0] += 0.5
    return find(driver, locator)


def check(run, ok=True, test=TEST):
    record(run, 'replay', 'check', result='PASS' if ok else 'FAIL', test=test, check='kite is up', expected=1,
           actual=int(ok))


def rows(run, *actions):
    path = run.dir / 'steps.jsonl'
    lines = path.read_text(encoding='utf-8').splitlines() if path.exists() else []
    return [r for r in map(json.loads, lines) if r['action'] in actions]


def analyse(tmp_path, run, status='PASS'):
    save_summary(run, [{'test': TEST, 'status': status, 'message': None}])
    path, _ = learn.analyse(run.dir, tmp_path / 'runs', tmp_path / 'out')
    result = json.loads((path.parent / f'analysis-{run.id}.json').read_text(encoding='utf-8'))
    return result, path.read_text(encoding='utf-8')


def stored(tmp_path):
    data = json.loads((tmp_path / 'out' / 'memory' / APP / 'knowledge.json').read_text(encoding='utf-8'))
    return list(data['builds'][BUILD]['locator_alternatives'].values())


def learned(tmp_path, clock, agent):
    """A first run in which AI found the replacement and a check confirmed it."""
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    blocked_find(driver, clock)
    check(run)
    analyse(tmp_path, run)
    agent.calls.clear()
    return run


def test_recovery_is_verified_learned_and_reused_without_a_model_call(tmp_path, clock, agent):
    first = new_run(tmp_path)
    driver = Driver()
    settings = recovery.Settings(enabled=True)
    tele = session(tmp_path, driver, first, settings=settings)
    assert blocked_find(driver, clock) == f"element:{NEW['value']}"
    assert find(driver) == f"element:{NEW['value']}"  # same screen: no second call, but its own row
    step, cached = rows(first, 'ai_recovery')
    assert cached['cached'] and cached['source_seq'] == step['seq'] and cached['model_calls'] == 0
    assert (step['result'], step['replacement'], step['session_id'], step['model_calls']) == \
        ('APPLIED', NEW, 'session-1', 2)
    assert step['ai_involved'] is True and step['seq'] == 1
    call, = agent.calls
    assert call['failed'] == OLD and call['run_dir'] == first.dir and call['app_id'] == APP
    assert first.read_meta()['model_calls'] == 2 and first.read_meta()['ai_involved'] is True
    assert len(agent.calls) == 1
    assert set(driver.sent) <= {Command.FIND_ELEMENT, Command.FIND_ELEMENTS, Command.GET_PAGE_SOURCE}
    assert tele.data()['failed_lookups'] > 0
    check(first)
    result, report = analyse(tmp_path, first)
    entry, = stored(tmp_path)
    assert (entry['status'], entry['source_run'], entry['source_seq'], entry['session_id']) == \
        ('verified', first.id, step['seq'], 'session-1')
    assert [e['type'] for e in result['learned'] if e['type'] == 'locator_alternative']
    assert 'Recovery: 1 attempts, 1 verified | verified locator reuses: 0' in report
    assert '1 invocations | model requests: 2 | token: 15' in report

    agent.calls.clear()
    second = new_run(tmp_path, ai=False)
    driver = Driver()
    session(tmp_path, driver, second, ai=False)
    assert blocked_find(driver, clock) == f"element:{NEW['value']}"
    reused, = rows(second, 'reuse_locator')
    assert (reused['result'], reused['model_calls'], reused['source_run'], reused['source_seq']) == \
        ('PASS', 0, first.id, step['seq'])
    check(second)
    _, report = analyse(tmp_path, second)
    assert not agent.calls and second.read_meta()['model_calls'] == 0
    assert 'verified locator reuses: 1' in report and 'AI: no (disabled)' in report
    assert [a['result'] for a in stored(tmp_path)[0]['applications']] == ['PASS']

    for path in first.dir.iterdir():  # archived teaching run: the verified reuse keeps the alternative
        path.unlink()
    first.dir.rmdir()
    analyse(tmp_path, second)
    assert (stored(tmp_path)[0]['source_run'], stored(tmp_path)[0]['source_seq']) == (first.id, step['seq'])


def test_an_unverified_recovery_is_not_learned(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    blocked_find(driver, clock)
    analyse(tmp_path, run, status='ERROR_INCONCLUSIVE')
    assert stored(tmp_path) == []


def test_stale_alternative_is_not_met_retired_and_falls_back(tmp_path, clock, agent):
    first = learned(tmp_path, clock, agent)
    newer = {'using': 'id', 'value': f'{PACKAGE}:id/raise'}
    agent.locator = newer
    second = new_run(tmp_path)
    driver = Driver(newer)
    session(tmp_path, driver, second)
    with pytest.raises(NoSuchElementException):
        find(driver)  # still loading perhaps: nothing is judged yet
    assert not rows(second, 'reuse_locator')
    assert blocked_find(driver, clock) == f"element:{newer['value']}"
    missed, asked = rows(second, 'reuse_locator', 'ai_recovery')
    assert (missed['result'], asked['result']) == ('NOT_MET', 'APPLIED') and len(agent.calls) == 1
    check(second)
    analyse(tmp_path, second)
    assert {a['replacement']['value']: a['status'] for a in stored(tmp_path)} == \
        {NEW['value']: 'ineffective', newer['value']: 'verified'}

    knowledge._not_met.clear()  # a later process: the file alone keeps it retired
    for path in second.dir.iterdir():
        path.unlink()
    second.dir.rmdir()
    third = new_run(tmp_path)
    analyse(tmp_path, third)
    retired, = [a for a in stored(tmp_path) if a['source_run'] == first.id]
    assert retired['status'] == 'ineffective'
    assert knowledge.alternative(tmp_path / 'out' / 'memory' / APP / 'knowledge.json', BUILD, APP, OLD) is None


def test_ai_off_changes_nothing(tmp_path, clock, agent):
    run = new_run(tmp_path, ai=False)
    driver = Driver()
    session(tmp_path, driver, run, ai=False)
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        blocked_find(driver, clock)
    assert not agent.calls and not (run.dir / 'steps.jsonl').exists()
    assert set(driver.sent) == {Command.FIND_ELEMENT}


def test_crash_means_no_call_and_no_retirement(tmp_path, clock, agent):
    learned(tmp_path, clock, agent)
    run = new_run(tmp_path)
    driver = Driver(OLD)
    driver.present.clear()
    session(tmp_path, driver, run, crashed=True)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock)
    step, = rows(run, 'reuse_locator', 'ai_recovery')
    assert step['result'] == 'APP_CRASHED' and not agent.calls
    analyse(tmp_path, run, status='FAIL_PRODUCT')
    assert stored(tmp_path)[0]['status'] == 'verified'


def test_budget_blocked_time_and_one_call_per_locator(tmp_path, clock, agent):
    agent.locator = {'using': 'id', 'value': 'nothing'}
    run = new_run(tmp_path)
    driver = Driver()
    settings = recovery.Settings(enabled=True, max_calls=2)
    session(tmp_path, driver, run, settings=settings)
    for name in ('a', 'b', 'c'):
        locator = {'using': 'id', 'value': name}
        with pytest.raises(NoSuchElementException):
            blocked_find(driver, clock, locator, seconds=4)
        assert len(agent.calls) == min(settings.calls, 2)
        clock[0] += 10
        for _ in range(2):
            with pytest.raises(NoSuchElementException):
                blocked_find(driver, clock, locator)
    assert [c['failed']['value'] for c in agent.calls] == ['a', 'b']


@pytest.mark.parametrize('command, params', [
    (Command.CLICK_ELEMENT, {'id': 'x'}), (Command.GO_BACK, {}), (Command.SEND_KEYS_TO_ELEMENT, {'id': 'x'}),
    (MobileCommand.ACTIVATE_APP, {}), (MobileCommand.PRESS_KEYCODE, {}), (Command.W3C_EXECUTE_SCRIPT, {}),
])
def test_a_move_restarts_the_blocked_time(tmp_path, clock, agent, command, params):
    driver = Driver()
    session(tmp_path, driver, new_run(tmp_path))
    for _ in range(3):
        with pytest.raises(NoSuchElementException):
            blocked_find(driver, clock, seconds=4)
        driver.execute(command, params)
    assert not agent.calls


def test_a_slow_regular_poll_still_counts_as_blocked(tmp_path, clock, agent):
    driver = Driver()
    session(tmp_path, driver, new_run(tmp_path))
    for _ in range(2):
        with pytest.raises(NoSuchElementException):
            find(driver)
        clock[0] += 2.5
    assert find(driver) == f"element:{NEW['value']}" and len(agent.calls) == 1


def test_a_cached_substitute_stays_on_its_screen_and_is_guarded_again(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    tele = session(tmp_path, driver, run)
    blocked_find(driver, clock)
    check(run)
    assert tele.recovery.doubt(False) == ''
    find(driver)  # cached, after the check: pending again
    assert 'unverified' in tele.recovery.doubt(False) and tele.recovery.doubt(True) == ''
    driver.execute(Command.CLICK_ELEMENT, {'id': 'next-screen'})
    with pytest.raises(NoSuchElementException):
        find(driver)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock)  # blocked again on the new screen: one call per locator per test
    assert len(agent.calls) == 1 and len(rows(run, 'ai_recovery')) == 2


def test_verification_that_cannot_be_established_is_doubted(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    tele = session(tmp_path, driver, run)
    assert tele.recovery.doubt(False) == ''
    blocked_find(driver, clock)
    check(run)
    with (run.dir / 'steps.jsonl').open('a', encoding='utf-8') as out:
        out.write('{"bad":\n')
    assert tele.recovery.doubt(False) and tele.recovery.doubt(True)


def test_a_plural_lookup_is_never_recovered(tmp_path, clock, agent):
    """The rule for absence checks, also after a positive wait has blocked the same locator."""
    learned(tmp_path, clock, agent)
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    assert blocked_find(driver, clock) == f"element:{NEW['value']}"
    before = len(rows(run, 'reuse_locator', 'ai_recovery'))
    for _ in range(3):
        assert driver.execute(Command.FIND_ELEMENTS, dict(OLD))['value'] == []
        clock[0] += 6
    assert len(rows(run, 'reuse_locator', 'ai_recovery')) == before and not agent.calls


@pytest.mark.parametrize('outcome, error', [
    ('passed', None), ('skipped', None), ('failed', RuntimeError('follow-up')),
    ('failed', ProductFailure('balance differs')),
], ids=['passed', 'skipped', 'other_error', 'product_failure'])
def test_a_crash_the_guard_confirmed_reaches_the_verdict(tmp_path, clock, agent, outcome, error):
    learned(tmp_path, clock, agent)
    run = new_run(tmp_path, ai=False)
    driver = Driver()
    tele = session(tmp_path, driver, run, ai=False)
    tele.recovery.crashed = lambda: 'FATAL EXCEPTION: main'
    with pytest.raises(NoSuchElementException):  # and the adapter swallows it
        blocked_find(driver, clock)
    state = SimpleNamespace(run=run, timings={}, results={}, adb=lambda *args: '', profile={'package': PACKAGE})
    item = SimpleNamespace(config=SimpleNamespace(mda=state), name=TEST, mda_recovery=tele.recovery,
                           get_closest_marker=lambda _: None, iter_markers=lambda _: iter(()))
    report = SimpleNamespace(when='call', passed=outcome == 'passed', failed=outcome == 'failed',
                             skipped=outcome == 'skipped', duration=0, start=0, stop=0)
    testing._report(item, SimpleNamespace(excinfo=error and SimpleNamespace(value=error)), report)
    assert state.results[TEST]['status'] == 'FAIL_PRODUCT'
    assert (run.dir / f'crash-{TEST}.log').read_text(encoding='utf-8') == 'FATAL EXCEPTION: main'


@pytest.mark.parametrize('value, allowed', [
    ('new UiSelector().text("Hoist")', True),
    ('new UiSelector().className("a.B").childSelector(new UiSelector().text("say \\"go\\"")).instance(0);', True),
    ('new UiSelector().text("UiScrollable scrollForward")', True),  # only text, not code
    ('new UiScrollable(new UiSelector().scrollable(true)).scrollIntoView(new UiSelector().text("a"))', False),
    ('new UiSelector().scrollForward()', False),
    ('new UiSelector().childSelector(new UiScrollable(new UiSelector()))', False),
    ('new UiSelector().text("a"); new UiScrollable(new UiSelector()).scrollToEnd(1)', False),
    ('UiSelector().text("a")', False),
    ('new UiSelector().text("a', False),
])
def test_only_read_only_uiautomator_is_accepted(tmp_path, clock, agent, value, allowed):
    agent.locator = {'using': '-android uiautomator', 'value': value}
    run = new_run(tmp_path)
    driver = Driver(agent.locator)
    session(tmp_path, driver, run)
    if allowed:
        blocked_find(driver, clock)
    else:
        with pytest.raises(NoSuchElementException):
            blocked_find(driver, clock)
        assert Command.FIND_ELEMENTS not in driver.sent  # refused before any lookup
    assert rows(run, 'ai_recovery')[0]['result'] == ('APPLIED' if allowed else 'REJECTED')
    check(run)
    analyse(tmp_path, run)
    assert len(stored(tmp_path)) == allowed


def test_a_stored_mutating_locator_is_not_reused(tmp_path, clock, agent):
    learned(tmp_path, clock, agent)
    path = tmp_path / 'out' / 'memory' / APP / 'knowledge.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    entry, = data['builds'][BUILD]['locator_alternatives'].values()
    entry['replacement'] = {'using': '-android uiautomator', 'value': 'new UiScrollable(new UiSelector())'}
    path.write_text(json.dumps(data), encoding='utf-8')
    assert knowledge.alternative(path, BUILD, APP, OLD) is None


def test_history_is_sent_oldest_first(tmp_path, clock, agent):
    names = [f'seen-{i}' for i in range(10)]
    driver = Driver(NEW, *({'using': 'id', 'value': n} for n in names))
    session(tmp_path, driver, new_run(tmp_path))
    for name in names:
        find(driver, {'using': 'id', 'value': name})
    blocked_find(driver, clock)
    assert [h['value'] for h in agent.calls[0]['history']] == names


def test_one_local_attempt_per_blocked_episode(tmp_path, clock, agent):
    learned(tmp_path, clock, agent)
    run = new_run(tmp_path, ai=False)
    driver = Driver()
    driver.present.clear()
    session(tmp_path, driver, run, ai=False)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock, seconds=4)
    assert Command.FIND_ELEMENTS not in driver.sent
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock, seconds=8)
    assert driver.sent.count(Command.FIND_ELEMENTS) == 1 and len(rows(run, 'reuse_locator')) == 1


@pytest.mark.parametrize('path', ['local', 'after the model turn', 'cached'])
def test_a_confirmed_crash_stops_every_hand_out(tmp_path, clock, agent, path):
    if path != 'after the model turn':
        learned(tmp_path, clock, agent)
    ai = path == 'after the model turn'
    run = new_run(tmp_path, ai=ai)
    driver = Driver()
    tele = session(tmp_path, driver, run, ai=ai)
    crashed = [path == 'local']
    tele.recovery.crashed = lambda: crashed[0]
    if path == 'after the model turn':  # alive when asked, dead when the answer comes
        answers = iter((False, True))
        tele.recovery.crashed = lambda: next(answers)
    if path == 'cached':
        blocked_find(driver, clock)
        crashed[0] = True
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock)
    results = [r['result'] for r in rows(run, 'reuse_locator', 'ai_recovery')]
    assert results[-1] == 'APP_CRASHED' and results.count('APP_CRASHED') >= 1
    assert results.count('PASS') == (path == 'cached') and 'APPLIED' not in results


SECRET = 'synthetic-only-test-token'


@pytest.mark.parametrize('real_module', [False, True])
def test_secrets_never_reach_the_evidence(tmp_path, clock, agent, monkeypatch, real_module):
    monkeypatch.setenv('OPENAI_API_KEY', SECRET)
    if real_module:  # masking through hermes_agent's own rule
        spec_ = importlib.util.spec_from_file_location('hermes_real', ROOT / 'mda' / 'hermes_agent.py')
        real = importlib.util.module_from_spec(spec_)
        spec_.loader.exec_module(real)
        agent._redactor = real._redactor
    agent.answer = {'status': 'invalid', 'locator': None, 'reason': f'saw {SECRET}', 'usage': {}}
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock, {'using': 'xpath', 'value': f'//*[@text="{SECRET}"]'})

    def leaking(command, params=None):
        if command == Command.GET_PAGE_SOURCE:
            raise WebDriverException(SECRET)
        raise NoSuchElementException('absent')

    other = Driver()
    other.execute = leaking
    session(tmp_path, other, run, test='test_other')
    with pytest.raises(NoSuchElementException):
        blocked_find(other, clock)
    written = (run.dir / 'steps.jsonl').read_text(encoding='utf-8')
    assert SECRET not in written and '[MASKED]' in written and 'recovery failed: WebDriverException' in written


@pytest.mark.parametrize('ai', [False, True])
def test_ai_lines_only_when_ai_was_on_or_something_was_reused(tmp_path, capsys, ai):
    run = new_run(tmp_path, ai=ai)
    check(run)
    save_summary(run, [{'test': TEST, 'status': 'PASS', 'message': None}])
    assert learn.main(['--run', str(run.dir), '--runs', str(tmp_path / 'runs'), '--out', str(tmp_path / 'out')]) == 0
    console = capsys.readouterr().out
    report = (tmp_path / 'out' / 'evidence' / 'report.md').read_text(encoding='utf-8')
    for text in (console, report):
        assert 'Model calls: 0' in text
        assert ('AI: no, no blocked locator' in text) == ai and ('Recovery:' in text) == ai


def finished(tmp_path, status='PASS', fault=None):
    run = new_run(tmp_path, ai=False)
    if fault:
        run.meta(controlled_fault=fault)
    check(run, status == 'PASS')
    result, report = analyse(tmp_path, run, status)
    return run, result, report


FAULT = f"id={OLD['value']}"


def test_a_controlled_run_is_labelled_first_in_report_and_console(tmp_path, capsys):
    run, _, report = finished(tmp_path, 'FAIL_PRODUCT', fault=FAULT)  # a failing one too
    label = f'Controlled simulation: {FAULT}'
    assert report.startswith(label) and 'Comparison history: excluded simulated run' in report
    assert learn.main(['--run', str(run.dir), '--runs', str(tmp_path / 'runs'), '--out', str(tmp_path / 'out')]) == 0
    assert capsys.readouterr().out.startswith(label)
    ordinary, _, report = finished(tmp_path)
    assert 'simulated' not in report


def test_a_controlled_run_is_no_history_and_is_not_compared(tmp_path):
    first, _, _ = finished(tmp_path)
    fake, result, _ = finished(tmp_path, 'FAIL_PRODUCT', fault=FAULT)
    assert [c['comparison'] for c in result['cases']] == ['controlled'] and result['history_run_ids'] == []
    assert not [e for e in result['learned'] if e['type'] == 'failure_identity']
    assert learn.comparable_key(learn.load_run(fake.dir) | {'build_key': BUILD}) is None
    assert learn.comparable_key(learn.load_run(first.dir) | {'build_key': BUILD}) is not None
    _, result, report = finished(tmp_path, 'FAIL_PRODUCT')
    case, = result['cases']  # the previous result is the ordinary PASS, not the injected failure
    assert (case['comparison'], case['previous_run_id']) == ('new_failure', first.id)
    assert result['history_run_ids'] == [first.id] and fake.id not in report


def test_a_controlled_run_still_teaches_the_alternative(tmp_path, clock, agent):
    run = new_run(tmp_path)
    run.meta(controlled_fault=FAULT)
    driver = Driver()
    session(tmp_path, driver, run)
    blocked_find(driver, clock)
    check(run)
    analyse(tmp_path, run)
    entry, = stored(tmp_path)
    assert (entry['status'], entry['source_run']) == ('verified', run.id)


@pytest.mark.parametrize('command', [
    Command.GET_ELEMENT_TEXT, Command.GET_ELEMENT_ATTRIBUTE, Command.GET_ELEMENT_PROPERTY,
    Command.GET_ELEMENT_VALUE_OF_CSS_PROPERTY, Command.GET_ELEMENT_RECT, Command.ELEMENT_SCREENSHOT,
    MobileCommand.LOCATION_IN_VIEW, Command.FIND_CHILD_ELEMENT,
])
def test_a_substituted_element_is_never_read(tmp_path, clock, agent, command):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    element = blocked_find(driver, clock)
    for allowed in (Command.CLICK_ELEMENT, Command.SEND_KEYS_TO_ELEMENT, Command.CLEAR_ELEMENT,
                    Command.IS_ELEMENT_ENABLED, MobileCommand.IS_ELEMENT_DISPLAYED):
        driver.execute(allowed, {'id': element})
    sent = len(driver.sent)
    with pytest.raises(NoSuchElementException, match=OLD['value']):  # the original error
        driver.execute(command, {'id': element, 'using': 'id', 'value': 'child'})
    assert len(driver.sent) == sent  # never reached the app
    refused = rows(run, 'ai_recovery')[-1]
    assert (refused['result'], refused['reason']) == ('REJECTED', 'substituted element used for something other than an action')
    check(run)
    analyse(tmp_path, run)
    assert stored(tmp_path) == []  # neither a later check nor a PASS verifies it


def test_an_ordinary_lookup_of_the_same_element_does_not_release_it(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    element = blocked_find(driver, clock)
    assert find(driver, NEW) == element
    assert driver.execute(Command.FIND_ELEMENTS, dict(NEW))['value'] == [element]  # a broad lookup, same id
    sent = len(driver.sent)
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        driver.execute(Command.GET_ELEMENT_TEXT, {'id': element})
    assert len(driver.sent) == sent


@pytest.mark.parametrize('argument', [
    lambda element: {'elementId': element, 'direction': 'down', 'percent': 0.6},
    lambda element: {'element-6066-11e4-a52e-4f735466cecf': element},
    lambda element: SimpleNamespace(id=element),  # a WebElement, before selenium turns it into a reference
    lambda element: {'targets': [{'elementId': element}]},
])
def test_a_substituted_element_is_no_script_argument(tmp_path, clock, agent, argument):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    element = blocked_find(driver, clock)
    sent = len(driver.sent)
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        driver.execute(Command.W3C_EXECUTE_SCRIPT,
                       {'script': 'mobile: scrollGesture', 'args': [argument(element)]})
    assert len(driver.sent) == sent  # the gesture never ran, so it cannot report the end of a list
    refused = rows(run, 'ai_recovery')[-1]
    assert (refused['result'], refused['reason']) == ('REJECTED',
                                                      'substituted element used for something other than an action')
    driver.execute(Command.W3C_EXECUTE_SCRIPT,
                   {'script': 'mobile: scrollGesture', 'args': [{'elementId': 'element:other'}]})
    assert len(driver.sent) == sent + 1


@pytest.mark.parametrize('suggestion, attempted', [(NEW, True), ({'using': 'id', 'value': 'nothing'}, True),
                                                  (None, False)])
@pytest.mark.parametrize('outcome, error', [('passed', None), ('skipped', None), ('failed', RuntimeError('x'))])
def test_a_crash_after_any_recovery_attempt_decides_the_call(tmp_path, clock, agent, suggestion, attempted,
                                                             outcome, error):
    agent.locator = suggestion
    run = new_run(tmp_path)
    driver = Driver()
    tele = session(tmp_path, driver, run, ai=attempted)
    if attempted and suggestion == NEW:
        blocked_find(driver, clock)
    else:
        with pytest.raises(NoSuchElementException):
            blocked_find(driver, clock)
    log = f'FATAL EXCEPTION: main\nProcess: {PACKAGE}, PID: 1'  # appears after the attempt
    state = SimpleNamespace(run=run, timings={}, results={}, adb=lambda *args: log, profile={'package': PACKAGE})
    item = SimpleNamespace(config=SimpleNamespace(mda=state), name=TEST, mda_recovery=tele.recovery,
                           mda_crash_window=True, get_closest_marker=lambda _: None, iter_markers=lambda _: iter(()))
    report = SimpleNamespace(when='call', passed=outcome == 'passed', failed=outcome == 'failed',
                             skipped=outcome == 'skipped', duration=0, start=0, stop=0)
    testing._report(item, SimpleNamespace(excinfo=error and SimpleNamespace(value=error)), report)
    unchanged = {'passed': 'PASS', 'skipped': 'SKIPPED', 'failed': 'ERROR_INCONCLUSIVE'}[outcome]
    assert state.results[TEST]['status'] == ('FAIL_PRODUCT' if attempted else unchanged)


@pytest.mark.parametrize('name', ['MDA_AI_TIMEOUT', 'MDA_AI_MAX_CALLS'])
def test_a_bad_ai_number_names_the_variable_and_not_the_value(monkeypatch, name):
    monkeypatch.setenv('MDA_AI', '1')
    monkeypatch.setenv(name, 'sk-pasted-by-mistake')
    with pytest.raises(ValueError) as error:
        recovery.Settings.from_env()
    assert str(error.value) == f'{name} must be a whole number' and error.value.__suppress_context__


def test_ai_off_never_parses_the_ai_numbers(monkeypatch):
    monkeypatch.delenv('MDA_AI', raising=False)
    monkeypatch.setenv('MDA_AI_MAX_CALLS', 'broken')
    monkeypatch.setenv('MDA_AI_TIMEOUT', 'broken')
    assert not recovery.Settings.from_env().enabled


@pytest.mark.parametrize('locator, present, result', [
    ({'using': 'css selector', 'value': 'x'}, 1, 'REJECTED'),
    (OLD, 1, 'REJECTED'),
    (NEW, 0, 'REJECTED'),
    (NEW, 2, 'REJECTED'),
    ({'using': 'xpath', 'value': '//broken['}, 1, 'REJECTED'),
    ({'using': 'id'}, 1, 'INVALID'),
])
def test_a_bad_suggestion_is_refused(tmp_path, clock, agent, locator, present, result):
    agent.locator = locator
    run = new_run(tmp_path)
    driver = Driver()
    driver.present[(NEW['using'], NEW['value'])] = present
    session(tmp_path, driver, run)
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        blocked_find(driver, clock)
    step, = rows(run, 'ai_recovery')
    assert step['result'] == result


@pytest.mark.parametrize('status, result', [('unavailable', 'UNAVAILABLE'), ('timeout', 'TIMEOUT'),
                                            ('failed', 'UNAVAILABLE'), ('invalid', 'INVALID')])
def test_agent_statuses(tmp_path, clock, agent, status, result):
    agent.answer = {'status': status, 'locator': None, 'reason': 'because', 'usage': {'api_calls': None}}
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock)
    step, = rows(run, 'ai_recovery')
    assert (step['result'], step['reason']) == (result, 'because')
    assert run.read_meta()['ai_involved'] is (status != 'unavailable') and run.read_meta()['model_calls'] == 0


@pytest.mark.parametrize('broken', ['missing', 'raising'])
def test_a_missing_or_failing_agent_is_unavailable(tmp_path, clock, agent, monkeypatch, broken):
    if broken == 'missing':
        monkeypatch.setitem(sys.modules, 'mda.hermes_agent', None)
    else:
        agent.answer = OSError('no launcher')
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        blocked_find(driver, clock)
    step, = rows(run, 'ai_recovery')
    assert step['result'] == 'UNAVAILABLE' and run.read_meta()['ai_involved'] is False
    _, report = analyse(tmp_path, run, status='ERROR_INCONCLUSIVE')
    assert 'AI: no, Hermes unavailable' in report and 'Hermes Agent: 0 invocations' in report


def test_an_error_inside_recovery_keeps_the_original_error_and_warns_once(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    tele = session(tmp_path, driver, run)
    tele.recovery.crashed = lambda: 1 / 0
    with pytest.raises(NoSuchElementException, match=OLD['value']):
        blocked_find(driver, clock)
    warning, = rows(run, 'hermes_warning')
    assert warning['message'] == 'recovery failed: ZeroDivisionError' and not agent.calls


def test_a_learned_marker_probe_is_never_recovered(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    seen = []

    def probe(locator):
        try:
            blocked_find(driver, clock)
        except NoSuchElementException:
            seen.append(True)

    knowledge.apply_ready_marker({'id': 'c', 'marker': 'm', 'source_run': 's'}, 'step', 'file', probe,
                                 lambda *a, **k: None)
    assert seen and not agent.calls and not knowledge.probing


def test_alternatives_stay_with_their_app_and_build(tmp_path, clock, agent):
    learned(tmp_path, clock, agent)
    path = tmp_path / 'out' / 'memory' / APP / 'knowledge.json'
    assert knowledge.alternative(path, BUILD, APP, OLD)['replacement'] == NEW
    assert knowledge.alternative(path, 'c' * 64 + '|4.3 (8)', APP, OLD) is None
    assert knowledge.alternative(path, BUILD, 'otherapp', OLD) is None
    for app, build in (('otherapp', BUILD), (APP, 'c' * 64 + '|4.3 (8)')):
        run = new_run(tmp_path, ai=False)
        driver = Driver()
        session(tmp_path, driver, run, ai=False, app=app, build=build)
        with pytest.raises(NoSuchElementException):
            blocked_find(driver, clock)
        assert not rows(run, 'reuse_locator')


def test_hermes_off_disables_local_reuse(tmp_path, clock, agent, monkeypatch):
    learned(tmp_path, clock, agent)
    monkeypatch.setenv('MDA_HERMES', 'off')
    assert knowledge.alternative(tmp_path / 'out' / 'memory' / APP / 'knowledge.json', BUILD, APP, OLD) is None


def test_settings_come_from_the_environment(monkeypatch):
    for name in ('MDA_AI', 'MDA_AI_PROVIDER', 'MDA_AI_MODEL', 'MDA_AI_TIMEOUT', 'MDA_AI_MAX_CALLS'):
        monkeypatch.delenv(name, raising=False)
    off = recovery.Settings.from_env()
    assert (off.enabled, off.provider, off.model, off.timeout, off.max_calls) == (False, None, None, 120, 3)
    for name, value in (('MDA_AI', '1'), ('MDA_AI_PROVIDER', 'openai'), ('MDA_AI_MODEL', 'm'),
                        ('MDA_AI_TIMEOUT', '30'), ('MDA_AI_MAX_CALLS', '0')):
        monkeypatch.setenv(name, value)
    on = recovery.Settings.from_env()
    assert (on.enabled, on.provider, on.model, on.timeout, on.max_calls) == (True, 'openai', 'm', 30, 0)


SUITE = '''
from mda import evidence, testing
from mda.verdict import ProductFailure


def use(request, verified, crash=False, fail=True):
    with testing.app_session(request) as app:
        request.node.mda_recovery.handed = evidence.record(app.run, 'replay', 'ai_recovery', result='APPLIED',
                                                           test=app.test)
        if verified:
            evidence.record(app.run, 'replay', 'check', result='PASS', test=app.test)
        if crash:
            (app.run.dir.parent / 'crash-buffer.txt').write_text(
                'FATAL EXCEPTION: main\\nProcess: ' + app.profile['package'] + ', PID: 1')
        if fail:
            raise ProductFailure('balance differs')


def test_unverified(request): use(request, False)
def test_verified(request): use(request, True)
def test_crashed(request): use(request, False, crash=True)
def test_passing(request): use(request, False, fail=False)
'''


def test_verdict_guard_under_a_real_app_conftest(tmp_path):
    """The shared hooks of a real conftest, with the fake device of phase_harness."""
    import subprocess
    (tmp_path / 'test_phases.py').write_text(SUITE, encoding='utf-8')
    (tmp_path / 'pytest.ini').write_text('[pytest]\n', encoding='utf-8')
    subprocess.run([sys.executable, str(ROOT / 'tests_offline' / 'phase_harness.py'), 'saucelabs', str(tmp_path)],
                   capture_output=True, timeout=120)
    run = tmp_path / 'run'
    results = {r['test']: r for r in json.loads((run / 'summary.json').read_text(encoding='utf-8'))}
    assert results['test_unverified']['status'] == 'ERROR_INCONCLUSIVE'
    assert 'unverified locator substitution' in results['test_unverified']['message']
    assert results['test_passing']['status'] == 'PASS'
    assert results['test_verified']['status'] == 'FAIL_PRODUCT'
    assert results['test_crashed']['status'] == 'FAIL_PRODUCT'
    assert json.loads((run / 'run.json').read_text(encoding='utf-8'))['ai_enabled'] is False


def test_new_verified_alternative_is_learned_and_a_reuse_is_not(tmp_path, clock, agent):
    first = learned(tmp_path, clock, agent)
    _, report = analyse(tmp_path, first)  # re-analysis reports the teaching run as before
    assert '1 verified alternative locators' in report
    second = new_run(tmp_path, ai=False)
    driver = Driver()
    session(tmp_path, driver, second, ai=False)
    blocked_find(driver, clock)
    check(second)
    _, report = analyse(tmp_path, second)
    assert 'verified alternative locators' not in report.split('New learning:')[1].splitlines()[0]
    assert 'verified locator reuses: 1' in report


def test_first_analysis_lists_the_new_alternative_under_learning(tmp_path, clock, agent):
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    blocked_find(driver, clock)
    check(run)
    _, report = analyse(tmp_path, run)
    assert '1 verified alternative locators' in report.split('New learning:')[1].splitlines()[0]


@pytest.mark.parametrize('usage, header, agent_line', [
    ({'agent_invocations': 1, 'session_id': 's'}, 'Model calls: Unknown', 'model requests: Unknown'),
    ({'agent_invocations': 1, 'api_calls': 0, 'total_tokens': 0, 'session_id': 's'}, 'Model calls: 0', 'model requests: 0'),
])
def test_missing_request_count_is_unknown_and_a_reported_zero_stays_zero(tmp_path, clock, agent, usage, header,
                                                                       agent_line):
    agent.answer = {'status': 'ok', 'locator': NEW, 'reason': 'renamed', 'evidence': 'hermes-1.json', 'usage': usage}
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    blocked_find(driver, clock)
    check(run)
    _, report = analyse(tmp_path, run)
    assert header in report and agent_line in report and '1 invocations' in report
    assert ('model calls: Unknown' in report) == ('Unknown' in header)


def test_hermes_that_could_not_start_is_a_known_zero(tmp_path, clock, agent):
    agent.answer = {'status': 'unavailable', 'locator': None, 'reason': 'Hermes credentials unavailable',
                    'evidence': 'hermes-1.json', 'usage': {'agent_invocations': 1}}
    run = new_run(tmp_path)
    driver = Driver()
    session(tmp_path, driver, run)
    with pytest.raises(NoSuchElementException):
        blocked_find(driver, clock)
    meta = run.read_meta()
    assert meta['model_calls'] == 0 and meta['model_calls_unknown'] is False
    _, report = analyse(tmp_path, run, status='ERROR_INCONCLUSIVE')
    assert 'Model calls: 0' in report


def test_reuse_after_the_teaching_run_is_archived_is_not_new_learning(tmp_path, clock, agent):
    first = learned(tmp_path, clock, agent)
    second = new_run(tmp_path, ai=False)
    driver = Driver()
    session(tmp_path, driver, second, ai=False)
    blocked_find(driver, clock)
    check(second)
    for path in first.dir.iterdir():
        path.unlink()
    first.dir.rmdir()
    _, report = analyse(tmp_path, second)
    assert report.split('New learning:')[1].splitlines()[0].strip() == 'none'
    assert 'verified locator reuses: 1' in report
