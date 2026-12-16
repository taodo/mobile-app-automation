"""FIXTURE tests for scripts/learn.py: invented run folders, no device. Not evidence about either app.

    .venv\\Scripts\\python.exe -m pytest hermes\\tests --rootdir . -p no:cacheprovider
"""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location('learn', ROOT / 'scripts' / 'learn.py')
learn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn)
from mda.knowledge import ready_candidate  # noqa: E402

SAUCE, BANK = 'saucelabs', 'banking'
SAUCE_MARKER, BANK_MARKER = f'pkg.{SAUCE}:id/payNow', f'pkg.{BANK}:id/otp'


def xml(*ids):
    return '<hierarchy>' + ''.join(f'<node resource-id="{i}" text="Continue" clickable="true"/>' for i in ids) \
           + '</hierarchy>'


def make_run(runs, n, app=SAUCE, tests=(), sha=None, marker=None, apply=None, crash=None, actual='10'):
    """tests: [(name, status)]. marker: element that only exists after the 'confirm' step."""
    run_id = f'2026010{n}T000000{app}Z-replay'
    path = runs / run_id
    path.mkdir(parents=True)
    package = f'pkg.{app}'
    meta = {'run_id': run_id, 'app_id': app, 'kind': 'replay', 'build': '1.0 (1)', 'package': package,
            'apk_sha256': sha or f'sha-{app}', 'started_at': f'2026-01-0{n}T00:00:00+00:00', 'model_calls': 0}
    (path / 'run.json').write_text(json.dumps(meta), encoding='utf-8')
    steps, seq = [], 0
    for name, status in tests:
        if marker:
            (path / 'before.xml').write_text(xml(f'{package}:id/title'), encoding='utf-8')
            (path / 'after.xml').write_text(xml(f'{package}:id/title', marker), encoding='utf-8')
            seq += 1
            steps.append({'seq': seq, 'test': name, 'action': 'transition', 'step': 'confirm', 'result': 'DONE',
                          'before': 'before.xml', 'after': 'after.xml', 'locator': 'text=Continue'})
        if status == 'FAIL_PRODUCT' and not crash:
            seq += 1
            steps.append({'seq': seq, 'test': name, 'action': 'check', 'check': 'confirm', 'result': 'FAIL',
                          'expected': '1', 'actual': actual, 'evidence': []})
        if crash and status == 'FAIL_PRODUCT':
            (path / f'crash-{name}.log').write_text(
                f'12-13 20:42:4{n}.195 800{n} 800{n} E AndroidRuntime: FATAL EXCEPTION: main\n'
                f'12-13 20:42:4{n}.195 800{n} 800{n} E AndroidRuntime: {crash}\n'
                f'12-13 20:42:4{n}.195 800{n} 800{n} E AndroidRuntime: \tat android.view.View.click(View.java:1)\n'
                f'12-13 20:42:4{n}.195 800{n} 800{n} E AndroidRuntime: \tat pkg.{app}.Main.open(Main.java:7)\n',
                encoding='utf-8')
    if apply:
        steps.append({'seq': seq + 1, 'test': tests[0][0], 'action': 'apply_knowledge', 'candidate': apply[0],
                      'result': apply[1]})
    (path / 'steps.jsonl').write_text(''.join(json.dumps(s) + '\n' for s in steps), encoding='utf-8')
    summary = [{'test': n_, 'status': s, 'message': f'{n_} failed' if s != 'PASS' else None} for n_, s in tests]
    (path / 'summary.json').write_text(json.dumps(summary), encoding='utf-8')
    return path


def analyse(tmp_path, run):
    assert learn.main(['--run', str(run), '--runs', str(tmp_path / 'runs'), '--out', str(tmp_path / 'out')]) == 0
    meta = json.loads((run / 'run.json').read_text(encoding='utf-8'))
    out = tmp_path / 'out'
    result = json.loads((out / 'evidence' / 'reports' / meta['app_id'] / f"analysis-{meta['run_id']}.json")
                        .read_text(encoding='utf-8'))
    result['by_test'] = {c['test']: c['comparison'] for c in result['cases']}
    return result


def memory(tmp_path, app):
    return json.loads((tmp_path / 'out' / 'memory' / app / 'knowledge.json').read_text(encoding='utf-8'))


def test_comparison_branches_and_history_is_strictly_older(tmp_path):
    runs = tmp_path / 'runs'
    one = make_run(runs, 1, tests=[('a', 'FAIL_PRODUCT'), ('b', 'PASS'), ('c', 'FAIL_PRODUCT'),
                                   ('d', 'FAIL_PRODUCT'), ('e', 'FAIL_PRODUCT')])
    two = make_run(runs, 2, actual='7', tests=[('a', 'FAIL_PRODUCT'), ('b', 'FAIL_PRODUCT'), ('c', 'PASS'),
                                               ('d', 'ERROR_INCONCLUSIVE'), ('f', 'PASS')])
    assert set(analyse(tmp_path, two)['by_test'].items()) == {
        ('a', 'changed_failure'), ('b', 'new_failure'), ('c', 'now_passing'), ('d', 'inconclusive'),
        ('e', 'missing_result'), ('f', 'first_seen_pass')}
    # analysing the older run afterwards must not see the newer one
    first = analyse(tmp_path, one)
    assert first['history_run_ids'] == [] and set(first['totals']) == {'new_failure', 'first_seen_pass'}


def test_reanalysis_is_identical_and_counts_a_run_once(tmp_path):
    runs = tmp_path / 'runs'
    make_run(runs, 1, tests=[('a', 'FAIL_PRODUCT')])
    two = make_run(runs, 2, tests=[('a', 'FAIL_PRODUCT')])
    first = analyse(tmp_path, two)
    stored = memory(tmp_path, SAUCE)
    assert analyse(tmp_path, two) == first and memory(tmp_path, SAUCE) == stored
    (failure,) = stored['builds']['sha-saucelabs|1.0 (1)']['failures'].values()
    assert len(failure['runs']) == 2


def test_crash_identity_ignores_time_and_pid_but_not_exception(tmp_path):
    runs = tmp_path / 'runs'
    make_run(runs, 1, tests=[('a', 'FAIL_PRODUCT')], crash='java.lang.IllegalStateException: boom @1a2b3c4d')
    same = make_run(runs, 2, tests=[('a', 'FAIL_PRODUCT')], crash='java.lang.IllegalStateException: boom @9f8e7d6c')
    other = make_run(runs, 3, tests=[('a', 'FAIL_PRODUCT')], crash='java.lang.NullPointerException: x')
    assert analyse(tmp_path, same)['by_test'] == {'a': 'repeated_failure'}
    result = analyse(tmp_path, other)
    assert result['by_test'] == {'a': 'changed_failure'}
    assert 'Main.open(Main.java:7)' in result['cases'][0]['signature']


def test_two_apps_with_same_step_label_and_test_id_stay_apart(tmp_path):
    runs = tmp_path / 'runs'
    make_run(runs, 1, SAUCE, [('confirm', 'PASS')], marker=SAUCE_MARKER)
    make_run(runs, 2, BANK, [('confirm', 'FAIL_PRODUCT')], marker=BANK_MARKER)
    make_run(runs, 3, BANK, [('confirm', 'FAIL_PRODUCT')], marker=BANK_MARKER)
    sauce = make_run(runs, 4, SAUCE, [('confirm', 'FAIL_PRODUCT')], marker=SAUCE_MARKER)
    assert analyse(tmp_path, sauce)['by_test'] == {'confirm': 'new_failure'}  # banking's same failure is not history
    bank = make_run(runs, 5, BANK, [('confirm', 'FAIL_PRODUCT')], marker=BANK_MARKER)
    result = analyse(tmp_path, bank)
    assert result['by_test'] == {'confirm': 'repeated_failure'} and len(result['history_run_ids']) == 2
    for app, marker, count in ((SAUCE, SAUCE_MARKER, 2), (BANK, BANK_MARKER, 3)):
        data = memory(tmp_path, app)['builds'][f'sha-{app}|1.0 (1)']
        (candidate,) = data['candidates'].values()
        assert candidate['marker'] == marker and len(data['locators']['text=Continue']['runs']) == count
    path = tmp_path / 'out' / 'memory'
    assert ready_candidate(path / SAUCE / 'knowledge.json', 'sha-saucelabs|1.0 (1)', 'confirm', SAUCE)['marker'] == SAUCE_MARKER
    assert ready_candidate(path / SAUCE / 'knowledge.json', 'sha-banking|1.0 (1)', 'confirm', SAUCE) is None
    assert ready_candidate(path / BANK / 'knowledge.json', 'sha-banking|1.0 (1)', 'confirm', SAUCE) is None  # another app's file is never used


def test_foreign_package_marker_is_not_learned(tmp_path):
    run = make_run(tmp_path / 'runs', 1, tests=[('a', 'PASS')], marker=BANK_MARKER)
    result = analyse(tmp_path, run)
    assert all(entry['type'] != 'screen_ready' for entry in result['learned'])
    assert memory(tmp_path, SAUCE)['builds']['sha-saucelabs|1.0 (1)']['candidates'] == {}


def test_new_build_has_no_history_and_no_candidate(tmp_path):
    runs = tmp_path / 'runs'
    make_run(runs, 1, tests=[('a', 'PASS')], marker=SAUCE_MARKER)
    newer = make_run(runs, 2, tests=[('a', 'FAIL_PRODUCT')], sha='sha-next')
    assert analyse(tmp_path, newer)['by_test'] == {'a': 'new_failure'}
    assert ready_candidate(tmp_path / 'out' / 'memory' / SAUCE / 'knowledge.json', 'sha-next|1.0 (1)', 'confirm', SAUCE) is None


@pytest.mark.parametrize('result,status', [('PASS', 'verified'), ('NOT_MET', 'ineffective'),
                                           ('APP_CRASHED', 'candidate')])
def test_candidate_status_follows_applications(tmp_path, result, status):
    runs = tmp_path / 'runs'
    one = make_run(runs, 1, tests=[('a', 'PASS')], marker=SAUCE_MARKER)
    (learned,) = analyse(tmp_path, one)['learned'][:1]
    assert learned['status'] == 'candidate'
    two = make_run(runs, 2, tests=[('a', 'PASS')], apply=(learned['id'], result))
    assert analyse(tmp_path, two)['applied'][0]['result'] == result
    (candidate,) = memory(tmp_path, SAUCE)['builds']['sha-saucelabs|1.0 (1)']['candidates'].values()
    assert candidate['status'] == status
    usable = ready_candidate(tmp_path / 'out' / 'memory' / SAUCE / 'knowledge.json', 'sha-saucelabs|1.0 (1)', 'confirm', SAUCE)
    assert bool(usable) == (status != 'ineffective')


def test_setup_failure_is_reported_as_incomplete(tmp_path):
    run = make_run(tmp_path / 'runs', 1, tests=[])
    (run / 'summary.json').unlink()
    assert learn.main(['--run', str(run), '--out', str(tmp_path / 'out')]) == 2
