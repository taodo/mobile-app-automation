"""Offline black-box tests of the learner CLI, written against docs/orchestration/CONTRACT.md.

Written by the Lead (the Agy worker was blocked on permission prompts). No device, Appium, AI or network.
REAL data: copies of the two final Sauce Labs replays. Everything built by `fixture_run` is a FIXTURE.
The learner always runs with --runs/--out inside tmp_path, so workspace memory is never touched.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REAL = ['20261213T1333378708004Z-replay', '20261213T1338510748561Z-replay']
SECOND = 'test_listed_product_opens_without_crash[2nd-position]'
SEVENTH = 'test_listed_product_opens_without_crash[7th-position]'


def learn(run_dir, runs, out):
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'learn.py'), '--run', str(run_dir), '--runs', str(runs),
         '--out', str(out)], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip().splitlines()[-1].startswith('Report: ')
    meta = json.loads((run_dir / 'run.json').read_text(encoding='utf-8'))
    app = meta.get('app_id', 'saucelabs')
    path = out / 'evidence' / 'reports' / app / f"analysis-{meta['run_id']}.json"
    return json.loads(path.read_text(encoding='utf-8'))


def cases(analysis):
    return {c['test']: c for c in analysis['cases']}


def copy_real(tmp_path):
    runs = tmp_path / 'runs'
    for name in REAL:
        source = ROOT / 'tests_offline' / 'fixtures' / 'runs' / name
        shutil.copytree(source, runs / name, ignore=shutil.ignore_patterns('*.png', '*.xml', 'appium.log'))
    return runs


def fixture_run(runs, hour, results, app_id='saucelabs', build='1.0 (1)', kind='replay', steps=()):
    """FIXTURE run folder. results: {test: (status, message)}. app_id=None imitates a legacy run."""
    run_id = f'20300101T{hour:02d}00000000000Z-{kind}'
    folder = runs / run_id
    folder.mkdir(parents=True)
    meta = {'run_id': run_id, 'kind': kind, 'ai_involved': False, 'model_calls': 0, 'build': build,
            'started_at': f'2030-01-01T{hour:02d}:00:00.000+00:00', 'package': f'fixture.{app_id}'}
    if app_id:
        meta['app_id'] = app_id
    (folder / 'run.json').write_text(json.dumps(meta), encoding='utf-8')
    (folder / 'summary.json').write_text(json.dumps(
        [{'test': t, 'status': s, 'message': m, 'origin': None} for t, (s, m) in results.items()]), encoding='utf-8')
    (folder / 'steps.jsonl').write_text(''.join(
        json.dumps({'run_id': run_id, 'seq': n, 'ts': meta['started_at'], **row}) + '\n'
        for n, row in enumerate(steps, 1)), encoding='utf-8')
    return folder


def fail(expected, actual):
    return 'FAIL_PRODUCT', f"total: expected '{expected}', got '{actual}'"


# ---------- REAL replays ----------
def test_real_second_replay_is_two_still_passing_three_repeated(tmp_path):
    runs = copy_real(tmp_path)
    analysis = learn(runs / REAL[1], runs, tmp_path / 'out')
    comparisons = sorted(c['comparison'] for c in analysis['cases'])
    assert comparisons == ['repeated_failure'] * 3 + ['still_passing'] * 2
    assert analysis['history_run_ids'] == [REAL[0]]
    assert cases(analysis)[SECOND]['signature'] != cases(analysis)[SEVENTH]['signature']


def test_real_first_replay_never_sees_the_later_run(tmp_path):
    runs = copy_real(tmp_path)
    analysis = learn(runs / REAL[0], runs, tmp_path / 'out')
    assert analysis['history_run_ids'] == []
    assert {c['comparison'] for c in analysis['cases']} <= {'new_failure', 'first_seen_pass'}


def test_real_reanalysis_gives_same_conclusions_and_no_duplicate_memory(tmp_path):
    runs, out = copy_real(tmp_path), tmp_path / 'out'
    first = learn(runs / REAL[1], runs, out)
    memory = {p.relative_to(out): p.read_text(encoding='utf-8') for p in (out / 'memory').rglob('*.json*')}
    second = learn(runs / REAL[1], runs, out)
    assert (second['cases'], second['totals']) == (first['cases'], first['totals'])
    assert memory
    assert {p.relative_to(out): p.read_text(encoding='utf-8') for p in (out / 'memory').rglob('*.json*')} == memory


# ---------- FIXTURES: history branches ----------
def test_fixture_new_changed_repeated_and_now_passing(tmp_path):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'a': ('PASS', None), 'b': fail(1, 2), 'c': fail(1, 2), 'd': fail(1, 2)})
    current = fixture_run(runs, 2, {'a': fail(1, 2), 'b': fail(1, 3), 'c': ('PASS', None), 'd': fail(1, 2)})
    got = {t: c['comparison'] for t, c in cases(learn(current, runs, tmp_path / 'out')).items()}
    assert got == {'a': 'new_failure', 'b': 'changed_failure', 'c': 'now_passing', 'd': 'repeated_failure'}


@pytest.mark.parametrize('results, comparison', [
    ({'other': ('PASS', None)}, 'missing_result'),
    ({'other': ('PASS', None), 'bug': ('ERROR_INCONCLUSIVE', 'Timed out waiting for element x')}, 'inconclusive'),
])
def test_fixture_absent_or_setup_error_is_not_a_fix(tmp_path, results, comparison):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'bug': fail(1, 2), 'other': ('PASS', None)})
    current = fixture_run(runs, 2, results)
    assert cases(learn(current, runs, tmp_path / 'out'))['bug']['comparison'] == comparison


def test_fixture_bug_survives_an_inconclusive_run(tmp_path):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'bug': fail(1, 2)})
    fixture_run(runs, 2, {'bug': ('ERROR_INCONCLUSIVE', 'Appium not reachable')})
    current = fixture_run(runs, 3, {'bug': fail(1, 2)})
    assert cases(learn(current, runs, tmp_path / 'out'))['bug']['comparison'] == 'repeated_failure'


# ---------- FIXTURES: isolation between apps and builds ----------
def confirm_step(locator):
    return {'action': 'tap', 'result': 'DONE', 'test': 'test_confirm', 'locator': locator, 'check': 'confirm',
            'evidence': []}


def test_fixture_same_names_in_two_apps_stay_separate(tmp_path):
    runs, out = tmp_path / 'runs', tmp_path / 'out'
    fixture_run(runs, 1, {'test_confirm': fail(1, 2)}, steps=[confirm_step('id=sauce:id/continueBt')])
    bank = fixture_run(runs, 2, {'test_confirm': fail(1, 2)}, app_id='banking',
                       steps=[confirm_step('id=bank:id/continueBt')])
    analysis = learn(bank, runs, out)
    assert analysis['app_id'] == 'banking'
    assert analysis['history_run_ids'] == []
    assert cases(analysis)['test_confirm']['comparison'] == 'new_failure'
    knowledge = (out / 'memory' / 'banking' / 'knowledge.json').read_text(encoding='utf-8')
    assert 'bank:id/continueBt' in knowledge and 'sauce:id/continueBt' not in knowledge


def test_fixture_other_build_is_not_history(tmp_path):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'a': fail(1, 2)}, build='1.0 (1)')
    current = fixture_run(runs, 2, {'a': fail(1, 2)}, build='2.0 (2)')
    analysis = learn(current, runs, tmp_path / 'out')
    assert analysis['history_run_ids'] == []
    assert cases(analysis)['a']['comparison'] == 'new_failure'


def test_fixture_run_without_app_id_is_saucelabs(tmp_path):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'a': fail(1, 2)}, app_id=None)
    current = fixture_run(runs, 2, {'a': fail(1, 2)})
    assert cases(learn(current, runs, tmp_path / 'out'))['a']['comparison'] == 'repeated_failure'


def test_fixture_exploratory_run_is_accepted(tmp_path):
    runs = tmp_path / 'runs'
    current = fixture_run(runs, 1, {}, kind='exploratory',
                          steps=[{'action': 'note', 'result': 'bug', 'note': 'fixture note'}])
    assert learn(current, runs, tmp_path / 'out')['cases'] == []
