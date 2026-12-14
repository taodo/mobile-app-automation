"""M2 offline: observe -> learn -> apply -> evaluate -> retire, on an invented app. No device, adb or Appium.

The driver is a FIXTURE; the telemetry seam, the observer and the learner are the real ones.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from datetime import datetime, timedelta, timezone
from itertools import count

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import InvalidSelectorException, TimeoutException, WebDriverException
from selenium.webdriver.remote.command import Command

from mda import knowledge, telemetry
from mda.config import ROOT
from mda.evidence import Run, record, save_summary
from mda.verdict import ProductFailure

spec = importlib.util.spec_from_file_location('learn_under_test', ROOT / 'scripts' / 'learn.py')
learn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn)

APP, PACKAGE = 'orchard', 'org.example.orchard'
TEST = 'test_pick_one_pear'
STATE_CHANGING = (Command.CLICK_ELEMENT, Command.SEND_KEYS_TO_ELEMENT, Command.GO_BACK)
CLOCK = count()


def screens(package, marker='ripeness'):
    return {'gate': ['enter'], 'rows': ['enter', 'pear'], 'fruit': ['pear_picture', marker, 'android:id/system_panel']}


class Element:
    def __init__(self, driver, name):
        self.driver, self.id = driver, name

    def click(self):
        self.driver.execute(Command.CLICK_ELEMENT, {'id': self.id})


class Driver:
    """gate --click enter--> rows --click pear--> fruit --back--> rows."""

    def __init__(self, package=PACKAGE, marker='ripeness', broken_source=False):
        self.package, self.screens = package, screens(package, marker)
        self.screen, self.sent, self.broken_source = 'gate', [], broken_source

    def rid(self, name):
        return name if ':' in name else f'{self.package}:id/{name}'

    def execute(self, command, params=None):
        value = None
        if command in (Command.FIND_ELEMENT, Command.FIND_ELEMENTS):
            found = [Element(self, params['value']) for n in self.screens[self.screen]
                     if self.rid(n) == params['value']]
            value = found if command == Command.FIND_ELEMENTS else found[0]
        elif command == Command.GET_PAGE_SOURCE:
            if self.broken_source:
                raise WebDriverException('no hierarchy')
            value = '<hierarchy>' + ''.join(
                f'<node resource-id="{self.rid(n)}" text="t"/>' for n in self.screens[self.screen]) + '</hierarchy>'
        else:
            self.sent.append((command, (params or {}).get('id')))
            if command == Command.CLICK_ELEMENT:
                self.screen = 'rows' if params['id'].endswith('enter') else 'fruit'
            elif command == Command.GO_BACK:
                self.screen = 'rows'
        return {'value': value}

    def find_element(self, by, value):
        return self.execute(Command.FIND_ELEMENT, {'using': by, 'value': value})['value']

    def find_elements(self, by, value):
        return self.execute(Command.FIND_ELEMENTS, {'using': by, 'value': value})['value']

    @property
    def page_source(self):
        return self.execute(Command.GET_PAGE_SOURCE)['value']


def write_run(root, app=APP, package=PACKAGE, build='9.1 (4)', sha='a' * 64, seconds=20, tests=(TEST,),
              selected=None, failed_lookups=None, steps=(), status='PASS'):
    """A finished replay run folder; steps are rows added as recorded evidence."""
    moment = datetime(2026, 12, 14, tzinfo=timezone.utc) + timedelta(minutes=next(CLOCK))
    run = Run(moment.strftime('%Y%m%dT%H%M%S000000Z') + '-replay', root / moment.strftime('%H%M%S'))
    run.meta(kind='replay', app_id=app, package=package, build=build, apk_sha256=sha, installed='versionName=9.1',
             device={'model': 'FIXTURE', 'api': '33'}, started_at=moment.isoformat(),
             finished_at=(moment + timedelta(seconds=seconds)).isoformat(), pytest_exit=0,
             selected_tests=list(selected or tests))
    for row in steps:
        record(run, 'replay', **row)
    save_summary(run, [{'test': t, 'status': status, 'message': None} for t in tests])
    if failed_lookups is not None:
        row = {'failed_lookups': failed_lookups, 'wait_timeouts': 0}
        (run.dir / 'timing.json').write_text(json.dumps({'tests': {t: row for t in tests[:1]}}), encoding='utf-8')
    return run


def replay(tmp_path, driver=None, app=APP, build='9.1 (4)', sha='a' * 64, observer=True):
    """One test of the invented app, the way app_session wires it. Returns (run, driver)."""
    driver = driver or Driver()
    run = write_run(tmp_path / 'runs', app=app, package=driver.package, build=build, sha=sha)
    tele = telemetry.attach(driver)
    if observer:
        tele.observer = knowledge.Observer(driver, tele, run, TEST, tmp_path / 'out' / 'memory' / app /
                                           'knowledge.json', f'{sha}|{build}', app, wait=0.05, poll=0.01)
    for name in ('enter', 'pear'):
        driver.find_element(AppiumBy.ID, driver.rid(name)).click()
    driver.execute(Command.GO_BACK)
    record(run, 'replay', 'check', result='PASS', test=TEST, check='back on the list', expected=1, actual=1)
    return run, driver


def analyse(tmp_path, run):
    path, summary = learn.analyse(run.dir, tmp_path / 'runs', tmp_path / 'out')
    result = json.loads((path.parent / f'analysis-{run.id}.json').read_text(encoding='utf-8'))
    return result, summary, path.read_text(encoding='utf-8')


def memory(tmp_path, app=APP, key='a' * 64 + '|9.1 (4)'):
    data = json.loads((tmp_path / 'out' / 'memory' / app / 'knowledge.json').read_text(encoding='utf-8'))
    return data['builds'][key]


def rows(run, action):
    return [r for r in map(json.loads, (run.dir / 'steps.jsonl').read_text(encoding='utf-8').splitlines())
            if r['action'] == action]


def changing(driver):
    return [c for c in driver.sent if c[0] in STATE_CHANGING]


STEP = f'id={PACKAGE}:id/enter>id={PACKAGE}:id/pear'


def test_unfamiliar_app_is_observed_learned_applied_and_verified(tmp_path):
    first, _ = replay(tmp_path)
    transition, = rows(first, 'transition')
    assert transition['step'] == STEP
    assert 'pear"' in (first.dir / transition['before']).read_text(encoding='utf-8')
    assert 'ripeness' in (first.dir / transition['after']).read_text(encoding='utf-8')

    result, summary, report = analyse(tmp_path, first)
    candidate, = memory(tmp_path)['candidates'].values()
    assert candidate['status'] == 'candidate' and memory(tmp_path)['observed_steps'] == [STEP]
    system = [candidate['marker'], *candidate['other_possible_markers']]
    assert system and all(m.startswith(f'{PACKAGE}:id/') for m in system)  # system UI is never a marker
    assert summary == result['hermes'] and summary[0] == 'Dùng lại: chưa có kiến thức nào được dùng trong run này.'
    assert '## Hermes' in report and summary[2] in report

    second, _ = replay(tmp_path)
    applied, = rows(second, 'apply_knowledge')
    assert (applied['result'], applied['candidate'], applied['source_run']) == ('PASS', candidate['id'], first.id)
    assert not rows(second, 'transition')  # already observed
    result, summary, _ = analyse(tmp_path, second)
    used, = memory(tmp_path)['candidates'][candidate['id']]['applications']
    assert used == {'run_id': second.id, 'seq': applied['seq'], 'test': TEST, 'result': 'PASS', 'verified': True}
    assert '1 lần marker xuất hiện' in summary[0]

    analysis_files = lambda: [p.read_bytes() for p in sorted((tmp_path / 'out').rglob('*')) if p.is_file()]
    before = analysis_files()
    analyse(tmp_path, second)
    assert analysis_files() == before  # re-analysis is idempotent


def test_stale_marker_is_not_met_adds_no_command_and_is_retired(tmp_path):
    first, _ = replay(tmp_path)
    analyse(tmp_path, first)
    candidate, = memory(tmp_path)['candidates'].values()
    changed = [n for n in ('ripeness', 'pear_picture') if candidate['marker'].endswith('/' + n)]
    stale = Driver()
    stale.screens['fruit'] = [n for n in stale.screens['fruit'] if n not in changed]

    second, driver = replay(tmp_path, stale)
    applied, = rows(second, 'apply_knowledge')
    assert applied['result'] == 'NOT_MET'
    _, plain = replay(tmp_path, Driver(), observer=False)
    assert changing(driver) == changing(plain)  # nothing repeated or added
    again, _ = replay(tmp_path, Driver(marker='ripeness'))  # same process: not applied again
    assert not rows(again, 'apply_knowledge')

    result, summary, _ = analyse(tmp_path, second)
    assert memory(tmp_path)['candidates'][candidate['id']]['status'] == 'ineffective'
    assert candidate['id'] in summary[1]
    third, _ = replay(tmp_path)
    analyse(tmp_path, third)
    assert not rows(third, 'apply_knowledge')
    assert memory(tmp_path)['candidates'][candidate['id']]['status'] == 'ineffective'


@pytest.mark.parametrize('command', [Command.W3C_ACTIONS, Command.W3C_EXECUTE_SCRIPT])
def test_a_gesture_or_script_drops_the_transition(tmp_path, command):
    driver = Driver()
    run = write_run(tmp_path / 'runs')
    tele = telemetry.attach(driver)
    tele.observer = knowledge.Observer(driver, tele, run, TEST, None, 'k', APP)
    for name in ('enter', 'pear'):
        driver.find_element(AppiumBy.ID, driver.rid(name)).click()
    driver.execute(command, {})
    driver.execute(Command.GO_BACK)
    assert not (run.dir / 'steps.jsonl').exists()


def test_observer_errors_never_break_a_command(tmp_path):
    path = tmp_path / 'out' / 'memory' / APP / 'knowledge.json'
    path.parent.mkdir(parents=True)
    path.write_text('{damaged', encoding='utf-8')
    run, driver = replay(tmp_path, Driver(broken_source=True))
    assert len(changing(driver)) == 3 and not rows(run, 'transition')
    assert len(rows(run, 'hermes_warning')) == 1
    assert knowledge.ready_candidate(path, 'k', 'open_product', APP) is None


def test_apps_and_builds_stay_isolated(tmp_path):
    other = 'org.example.quarry'
    first, _ = replay(tmp_path)
    analyse(tmp_path, first)
    theirs, _ = replay(tmp_path, Driver(package=other), app='quarry')  # same test and locator labels
    assert rows(theirs, 'transition') and not rows(theirs, 'apply_knowledge')
    analyse(tmp_path, theirs)
    newer, _ = replay(tmp_path, build='9.2 (5)', sha='b' * 64)
    assert rows(newer, 'transition') and not rows(newer, 'apply_knowledge')
    result, _, _ = analyse(tmp_path, newer)
    assert result['history_run_ids'] == []
    assert memory(tmp_path)['runs'] == [first.id] and memory(tmp_path, 'quarry')['runs'] == [theirs.id]
    ids = [set(memory(tmp_path)['candidates']), set(memory(tmp_path, 'quarry')['candidates']),
           set(memory(tmp_path, key='b' * 64 + '|9.2 (5)')['candidates'])]
    assert all(ids) and len(set().union(*ids)) == 3


APPLIED = {'action': 'apply_knowledge', 'result': 'PASS', 'test': TEST, 'candidate': 'ready-x'}


@pytest.mark.parametrize('without, with_, verdict', [
    ([30, 31, 32], [20, 21, 22], 'improved'),
    ([30, 31, 32], [30, 21, 32], 'no_change'),
    ([30, 31], [20, 21, 22], 'insufficient'),
    ([20, 21, 22], [30, 31, 32], 'worse'),
])
def test_effectiveness_needs_three_separated_runs_per_side(tmp_path, without, with_, verdict):
    root = tmp_path / 'runs'
    write_run(root, seconds=500, steps=[{'action': 'transition', 'step': 's', 'auto': True}])  # learning run: no baseline
    write_run(root, seconds=1, selected=[TEST, 'test_other'], tests=[TEST, 'test_other'])  # other selection
    for value in without:
        write_run(root, seconds=value, failed_lookups=value)
    for value in with_:
        last = write_run(root, seconds=value, failed_lookups=value, steps=[APPLIED])
    result, summary, _ = analyse(tmp_path, last)
    measured = result['effectiveness']
    assert measured['duration_s'] == {'verdict': verdict, 'without': without, 'with': with_}
    assert measured['failed_lookups']['verdict'] == verdict
    assert learn.VERDICT_VI[verdict] in summary[4] and measured['verdict_changes'] == []


def test_partial_selection_is_not_compared_and_nothing_is_marked_missing(tmp_path):
    root = tmp_path / 'runs'
    write_run(root, tests=[TEST, 'test_other'])
    part = write_run(root)
    result, _, _ = analyse(tmp_path, part)
    assert [c['test'] for c in result['cases']] == [TEST]
    assert result['effectiveness']['runs_without'] == [part.id]


def test_damaged_history_and_timing_are_tolerated(tmp_path):
    root = tmp_path / 'runs'
    for name, meta in (('broken', '{'), ('a-list', '[1]')):
        (root / name).mkdir(parents=True)
        (root / name / 'run.json').write_text(meta, encoding='utf-8')
    current = write_run(root)
    (current.dir / 'timing.json').write_text('{"tests": {"x": 3}}', encoding='utf-8')
    result, summary, _ = analyse(tmp_path, current)
    assert 'chưa có số liệu' in summary[3]
    assert sum('broken' in w or 'a-list' in w or 'timing.json' in w for w in result['warnings']) == 3


def test_main_prints_the_short_block_before_the_report_path(tmp_path, capsys):
    run = write_run(tmp_path / 'runs')
    assert learn.main(['--run', str(run.dir), '--runs', str(tmp_path / 'runs'), '--out', str(tmp_path / 'out')]) == 0
    printed = capsys.readouterr().out.strip().splitlines()
    assert printed[0] == f'# {APP} 9.1 (4): 1 case' and printed[-1].startswith('Report: ')
    assert printed[2:-1] == [
        'Kết quả: 1 chạy | 1 PASS | 0 lỗi sản phẩm | 0 lỗi khác (ERROR/thiếu kết quả)',
        'Thời gian: 20s | Gọi AI: không ghi',
        'Hermes: không dùng lại chỉ dấu màn hình nào',
        'Học mới: chưa có',
        'Hiệu quả: chưa chứng minh nhanh hơn hay ít retry hơn']
    report = next((tmp_path / 'out').rglob('report-*.md')).read_text(encoding='utf-8')
    assert report.index(printed[-2]) < report.index(learn.DETAILS)


def test_short_block_lists_failures_and_never_credits_a_marker_with_a_later_check(tmp_path):
    steps = [APPLIED, {**APPLIED, 'candidate': 'ready-y', 'result': 'NOT_MET'},
             {'action': 'check', 'result': 'PASS', 'test': TEST, 'check': 'later'}]
    run = write_run(tmp_path / 'runs', steps=steps, status='FAIL_PRODUCT', selected=[TEST, 'test_gone'])
    run.meta(selected_case_ids=['O-1', 'O-2'], model_calls=0)
    save_summary(run, [{'test': TEST, 'case': 'O-1', 'status': 'FAIL_PRODUCT', 'message': 'pear ' * 80}])
    _, _, report = analyse(tmp_path, run)
    block = report.split(learn.DETAILS)[0]
    assert block.startswith(f'# {APP} 9.1 (4): O-1, O-2') and '1 chạy | 0 PASS | 1 lỗi sản phẩm | 1 lỗi khác' in block
    assert '- O-1: FAIL, mới: pear' in block and 'test_gone: KHÔNG CÓ KẾT QUẢ, thiếu kết quả' in block
    assert max(map(len, block.splitlines())) < 250
    assert 'dùng lại 2 chỉ dấu màn hình: 1 có mặt đúng lúc, 1 không (đã ngừng dùng)' in block
    assert 'xác nhận' not in report


def test_short_block_states_a_measured_effect_with_run_counts(tmp_path):
    root = tmp_path / 'runs'
    for value in (30, 31, 32):
        write_run(root, seconds=value, failed_lookups=1)
    for value in (80, 81, 82):
        last = write_run(root, seconds=value, failed_lookups=1, steps=[APPLIED])
    block = analyse(tmp_path, last)[2].split(learn.DETAILS)[0]
    assert 'Hiệu quả: thời gian kém hơn (3 run không dùng / 3 run có dùng kiến thức)' in block
    assert 'retry' not in block and 'Thời gian: 1m 22s' in block


# ---------- review findings ----------
CANDIDATE = {'id': 'ready-x', 'type': 'screen_ready', 'step': STEP, 'marker': f'{PACKAGE}:id/gone',
             'source_run': 'r', 'status': 'candidate'}


def write_memory(path, *candidates, key='k'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'app_id': APP, 'builds': {key: {'candidates': {
        str(i): c for i, c in enumerate(candidates)}}}}), encoding='utf-8')
    return path


def test_stale_marker_is_looked_up_exactly_once_before_the_click(tmp_path):
    driver, run = Driver(), write_run(tmp_path / 'runs')
    tele = telemetry.attach(driver)
    path = write_memory(tmp_path / 'slow' / 'knowledge.json', CANDIDATE)
    tele.observer = knowledge.Observer(driver, tele, run, TEST, path, 'k', APP)  # default: no wait
    looked, execute = [], driver.execute
    driver.execute = lambda c, p=None: (looked.append(p) if c == Command.FIND_ELEMENTS else None) or execute(c, p)
    for name in ('enter', 'pear'):
        driver.find_element(AppiumBy.ID, driver.rid(name)).click()
    driver.execute(Command.GO_BACK)
    assert len(looked) == 1 and rows(run, 'apply_knowledge')[0]['result'] == 'NOT_MET'


@pytest.mark.parametrize('missing', ['id', 'marker', 'step', 'source_run'])
def test_incomplete_candidate_is_ignored_on_the_adapter_path(tmp_path, missing):
    broken = {k: v for k, v in CANDIDATE.items() if k != missing}
    path = write_memory(tmp_path / 'knowledge.json', broken, 'not a candidate')
    assert knowledge.ready_candidate(path, 'k', STEP, APP) is None


def test_hermes_off_stops_the_adapter_path(tmp_path, monkeypatch):
    path = write_memory(tmp_path / 'knowledge.json', CANDIDATE)
    assert knowledge.ready_candidate(path, 'k', STEP, APP) == CANDIDATE
    monkeypatch.setenv('MDA_HERMES', 'off')
    assert knowledge.ready_candidate(path, 'k', STEP, APP) is None


@pytest.mark.parametrize('value', ['1e309', 'NaN', '-1', '"7"', 'null', 'true', '1' + '0' * 400])
def test_absurd_timing_values_are_ignored(tmp_path, value):
    run = write_run(tmp_path / 'runs')
    (run.dir / 'timing.json').write_text(
        '{"tests": {"t": {"failed_lookups": %s, "wait_timeouts": 0}}}' % value, encoding='utf-8')
    assert learn.main(['--run', str(run.dir), '--runs', str(tmp_path / 'runs'), '--out', str(tmp_path / 'out')]) == 0
    result = json.loads(next((tmp_path / 'out').rglob('analysis-*.json')).read_text(encoding='utf-8'))
    assert 'chưa có số liệu' in result['hermes'][3] and any('timing.json' in w for w in result['warnings'])


@pytest.mark.parametrize('fault', ['teardown_row', 'teardown_step', 'inconclusive', 'missing'])
def test_broken_runs_are_not_comparable(tmp_path, fault):
    root = tmp_path / 'runs'
    extra = {'teardown_step': [{'action': 'teardown_error', 'result': 'ERROR_INCONCLUSIVE', 'test': TEST}]}
    bad = write_run(root, steps=extra.get(fault, []), selected=[TEST, 'test_other'] if fault == 'missing' else None,
                    status='ERROR_INCONCLUSIVE' if fault == 'inconclusive' else 'FAIL_PRODUCT')
    if fault == 'teardown_row':
        save_summary(bad, [{'test': TEST, 'status': 'FAIL_PRODUCT', 'teardown_error': 'x'}])
    assert learn.comparable_key(learn.load_run(bad.dir) | {'build_key': 'k'}) is None


@pytest.mark.parametrize('command', ['executeDriver', 'executeScript', Command.W3C_EXECUTE_SCRIPT_ASYNC])
def test_script_commands_invalidate_pending_and_due(tmp_path, command):
    driver, run = Driver(), write_run(tmp_path / 'runs')
    tele = telemetry.attach(driver)
    path = write_memory(tmp_path / 'knowledge.json', CANDIDATE)
    tele.observer = knowledge.Observer(driver, tele, run, TEST, path, 'k', APP, wait=0, poll=0)
    for name in ('enter', 'pear'):
        driver.find_element(AppiumBy.ID, driver.rid(name)).click()
    driver.execute(command, {})
    driver.execute(Command.GO_BACK)
    assert not (run.dir / 'steps.jsonl').exists()


def test_retirement_survives_archiving_the_rejecting_run(tmp_path):
    first, _ = replay(tmp_path)
    analyse(tmp_path, first)
    stale = Driver()
    stale.screens['fruit'] = ['android:id/system_panel']
    rejecting, _ = replay(tmp_path, stale)
    analyse(tmp_path, rejecting)
    cid, = memory(tmp_path)['candidates']
    report = analyse(tmp_path, rejecting)[0]['learned']
    assert [c['status'] for c in report if c.get('id') == cid] == ['ineffective']  # still idempotent
    shutil.rmtree(rejecting.dir)
    later, _ = replay(tmp_path, observer=False)
    for _ in range(2):
        analyse(tmp_path, later)
        assert memory(tmp_path)['candidates'][cid]['status'] == 'ineffective'
    shutil.rmtree(first.dir)  # even the teaching run
    analyse(tmp_path, later)
    assert memory(tmp_path)['candidates'][cid]['status'] == 'ineffective'


def test_system_ids_are_never_markers(tmp_path):
    run, _ = replay(tmp_path, Driver(marker='com.android.systemui:id/clock'))
    analyse(tmp_path, run)
    candidate, = memory(tmp_path)['candidates'].values()
    markers = [candidate['marker'], *candidate['other_possible_markers']]
    assert markers == [f'{PACKAGE}:id/pear_picture']


def test_verified_status_needs_a_confirmed_application(tmp_path):
    first, _ = replay(tmp_path)
    analyse(tmp_path, first)
    cid, = memory(tmp_path)['candidates']
    run = write_run(tmp_path / 'runs', status='FAIL_PRODUCT', steps=[{**APPLIED, 'candidate': cid}])
    result, _, report = analyse(tmp_path, run)
    assert memory(tmp_path)['candidates'][cid]['status'] == 'candidate'
    assert result['applied'][0]['verified'] is False
    assert f'| `{cid}` | `None` | 1 | 0 | 0 | 0 |' in report and 'xác nhận' not in report


@pytest.mark.parametrize('failure', [WebDriverException, InvalidSelectorException])
def test_adapter_lookup_error_is_recorded_and_does_not_propagate(failure):
    written = []

    def find(locator):
        raise failure('lookup broke')

    knowledge.apply_ready_marker(CANDIDATE, STEP, 'k', find, lambda action, result, **f: written.append(result))
    assert written == ['ERROR']


def test_lookup_error_is_neither_promotion_nor_retirement(tmp_path):
    first, _ = replay(tmp_path)
    analyse(tmp_path, first)
    cid, = memory(tmp_path)['candidates']
    driver = Driver()
    execute = driver.execute

    def failing(command, params=None):
        if command == Command.FIND_ELEMENTS:
            raise WebDriverException('session hiccup')
        return execute(command, params)

    driver.execute = failing
    second, _ = replay(tmp_path, driver)
    assert rows(second, 'apply_knowledge')[0]['result'] == 'ERROR' and len(changing(driver)) == 3
    result, summary, _ = analyse(tmp_path, second)
    assert memory(tmp_path)['candidates'][cid]['status'] == 'candidate' and '1 lần không kiểm tra được' in summary[0]
    third, _ = replay(tmp_path)
    assert rows(third, 'apply_knowledge')[0]['result'] == 'PASS'  # still in use


def test_no_marker_is_derived_without_a_package(tmp_path):
    run, _ = replay(tmp_path)
    run.meta(package=None)
    analyse(tmp_path, run)
    assert memory(tmp_path)['candidates'] == {} and memory(tmp_path)['observed_steps'] == []


def test_adapter_does_not_reapply_a_not_met_marker_in_the_same_process(tmp_path):
    path = write_memory(tmp_path / 'knowledge.json', CANDIDATE)
    elsewhere = write_memory(tmp_path / 'other' / 'knowledge.json', CANDIDATE)
    newer = write_memory(tmp_path / 'newer' / 'knowledge.json', CANDIDATE, key='k2')
    written = []

    def find(locator):
        raise TimeoutException('not there')

    for _ in range(2):  # two tests of one run
        knowledge.apply_ready_marker(knowledge.ready_candidate(path, 'k', STEP, APP), STEP, path, find,
                                     lambda action, result, **f: written.append(result))
    assert written == ['NOT_MET']
    assert knowledge.ready_candidate(elsewhere, 'k', STEP, APP) and knowledge.ready_candidate(newer, 'k2', STEP, APP)


def test_a_trace_that_cannot_be_written_fails_no_test(tmp_path, monkeypatch):
    def full_disk(*args, **fields):
        raise OSError('disk full')

    def crashed(locator):
        raise ProductFailure('app crashed')

    knowledge.apply_ready_marker(CANDIDATE, STEP, 'k', lambda locator: None, full_disk)
    with pytest.raises(ProductFailure):
        knowledge.apply_ready_marker(CANDIDATE, STEP, 'k', crashed, full_disk)
    driver, run = Driver(), write_run(tmp_path / 'runs')
    observer = knowledge.Observer(driver, telemetry.attach(driver), run, TEST, None, 'k', APP)
    monkeypatch.setattr(knowledge, 'record', full_disk)
    observer._apply(CANDIDATE)


def test_a_run_without_package_does_not_fix_the_teaching_run(tmp_path):
    unknown, _ = replay(tmp_path)
    unknown.meta(package=None)
    analyse(tmp_path, unknown)
    known, _ = replay(tmp_path)  # the step is observed again
    analyse(tmp_path, known)
    candidate, = memory(tmp_path)['candidates'].values()
    assert candidate['source_run'] == known.id


@pytest.mark.parametrize('device', [None, {'api': '33'}, {'model': 'FIXTURE'}])
def test_runs_without_device_model_and_api_are_not_comparable(tmp_path, device):
    run = write_run(tmp_path / 'runs')
    run.meta(device=device)
    assert learn.comparable_key(learn.load_run(run.dir) | {'build_key': 'k'}) is None


def test_reuse_line_accounts_for_every_application(tmp_path):
    results = ['PASS', 'NOT_MET', 'APP_CRASHED', 'APP_CRASHED', 'ERROR']
    run = write_run(tmp_path / 'runs', steps=[{**APPLIED, 'result': r} for r in results])
    line = analyse(tmp_path, run)[1][0]
    assert '5 lần áp dụng' in line and '1 lần marker xuất hiện' in line and '1 lần không đạt' in line
    assert '2 lần app crash khi đang kiểm (không tính cho kiến thức)' in line and '1 lần không kiểm tra được' in line
    clean = write_run(tmp_path / 'runs', steps=[APPLIED])
    line = analyse(tmp_path, clean)[1][0]
    assert 'crash' not in line and 'không kiểm tra được' not in line


def test_adapter_transitions_do_not_make_a_learning_run(tmp_path):
    root = tmp_path / 'runs'
    own = write_run(root, steps=[{'action': 'transition', 'step': 'open_product'}])
    result, _, _ = analyse(tmp_path, own)
    assert result['effectiveness']['runs_without'] == [own.id]
    observed, _ = replay(tmp_path)
    assert rows(observed, 'transition')[0]['auto'] is True
