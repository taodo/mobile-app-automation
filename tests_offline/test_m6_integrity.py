"""Release checks on synthetic cases. No device, history, credentials or provider required."""
import json
import sys
from types import SimpleNamespace

import pytest
from selenium.common.exceptions import NoSuchElementException

from mda import knowledge, recovery, steps
from mda.config import SetupError
from mda.evidence import Run
from mda.verdict import ProductFailure
from scripts import learn


def test_generated_assertions_never_recover_a_missing_business_target(tmp_path):
    class Driver:
        page_source = '<hierarchy/>'

        def get_screenshot_as_png(self):
            return b'png'

        def find_element(self, by, value):
            if guard.wants({'using': by, 'value': value}):
                return SimpleNamespace(is_displayed=lambda: True, text='expected')
            raise NoSuchElementException()

    run = Run('fixture-replay', tmp_path / 'run')
    guard = recovery.Recovery(recovery.Settings(enabled=True), run, 'test_x', tmp_path / 'none',
                              'key', 'fixture', lambda: False)
    app = steps.Steps(Driver(), run, 'test_x', 'org.fixture', timeout=0)
    for args in [('visible', 'id=missing'), ('text', 'id=missing', 'expected')]:
        with pytest.raises(ProductFailure):
            app.expect(*args)
        assert not knowledge.probing
    app.expect('absent', 'id=missing')
    assert guard.wants({'using': 'id', 'value': 'other'})


def test_build_scoped_assertion_rejected_before_session(monkeypatch):
    origin = SimpleNamespace(kwargs={'rule_build': '1.0'})
    state = SimpleNamespace(build_key='digest|1.1 (2)')
    request = SimpleNamespace(node=SimpleNamespace(get_closest_marker=lambda name: origin),
                              config=SimpleNamespace(mda=state))
    monkeypatch.setattr(steps, 'app_session', lambda request: pytest.fail('must not reset'))
    with pytest.raises(SetupError, match='1.0, installed 1.1'):
        next(steps.app.__wrapped__(request))


def test_case_identity_partial_results_report_and_memory(tmp_path, monkeypatch):
    root = tmp_path / 'isolated'
    monkeypatch.setenv('MDA_MEMORY', str(root))
    monkeypatch.setattr(learn, 'ROOT', tmp_path)
    for number, case, status in [(1, 'OLD', 'FAIL_PRODUCT'), (2, 'NEW', 'PASS')]:
        run = tmp_path / 'evidence' / 'runs' / f'2026010{number}T000000Z-replay'
        run.mkdir(parents=True)
        meta = dict(app_id='fixture', build='1.0 (2)', apk_sha256='b' * 64,
                    selected_tests=['test_label', 'test_missing'], selected_case_ids=[case, 'OTHER'],
                    executed_case_ids=[case], ai_involved=False, model_calls=0)
        row = dict(test='test_label', case=case, status=status, message='truncated')
        if number == 1:
            row['teardown_error'] = 'driver disconnected'
            check = dict(test='test_label', action='check', check='key controls labelled', result='FAIL',
                         expected={'screen': {'add': True}}, actual={'screen': {'add': False}})
            (run / 'steps.jsonl').write_text(json.dumps(check), encoding='utf-8')
        (run / 'run.json').write_text(json.dumps(meta), encoding='utf-8')
        (run / 'summary.json').write_text(json.dumps([row]), encoding='utf-8')
        monkeypatch.setattr(sys, 'argv', ['learn.py', '--run', str(run)])
        assert learn.main() == 0
        report = (tmp_path / 'evidence/report.md').read_text(encoding='utf-8')
        assert 'OTHER / test_missing: KHÔNG CÓ KẾT QUẢ' in report and meta['apk_sha256'] in report
        if number == 1:
            assert 'screen/add: expected True, observed False' in report
            assert 'Teardown ERROR: driver disconnected' in report
    assert (root / 'fixture/knowledge.json').is_file() and not (tmp_path / 'memory').exists()
    analysis = tmp_path / 'evidence/reports/fixture' / f'analysis-{run.name}.json'
    result = json.loads(analysis.read_text(encoding='utf-8'))
    assert result['totals'] == {'first_seen_pass': 1, 'missing_result': 1}
    assert result['apk_sha256'] == meta['apk_sha256']
    custom = tmp_path / 'custom'
    monkeypatch.setattr(sys, 'argv', ['learn.py', '--run', str(run), '--out', str(custom)])
    assert learn.main() == 0 and (custom / 'memory/fixture/knowledge.json').is_file()


@pytest.mark.parametrize('fault', ['surplus', 'wrong_id', 'outside_plan'])
def test_invalid_pass_cannot_resolve_a_failure_or_enter_history(tmp_path, fault):
    runs = tmp_path / 'runs'
    for day in (1, 2, 3):
        folder = runs / f'2026120{day}T000000Z-replay'
        folder.mkdir(parents=True)
        meta = dict(app_id='fixture', build='1 (1)', apk_sha256='a' * 64,
                    selected_tests=['b'], selected_case_ids=['B'])
        rows = [dict(test='b', case='B', status='FAIL_PRODUCT', message='bad total')]
        if day == 2:
            bad = folder
            rows[0]['status'] = 'PASS'
            if fault == 'surplus':
                meta.update(selected_tests=['a'], selected_case_ids=['A'])
                rows.append(dict(test='a', case='A', status='SKIPPED'))
            elif fault == 'wrong_id':
                rows[0]['case'] = 'A'
            else:
                meta['planned_case_ids'] = ['A']
        (folder / 'run.json').write_text(json.dumps(meta), encoding='utf-8')
        (folder / 'summary.json').write_text(json.dumps(rows), encoding='utf-8')
    with pytest.raises(learn.summary_check.InvalidSummary):
        learn.analyse(bad, runs, tmp_path)
    assert not (tmp_path / 'memory').exists()
    report, _ = learn.analyse(folder, runs, tmp_path)
    out = json.loads((report.parent / f'analysis-{folder.name}.json').read_text(encoding='utf-8'))
    assert out['totals'] == {'repeated_failure': 1}
    assert bad.name not in out['history_run_ids'] and any(bad.name in w for w in out['warnings'])
    memory = json.loads((tmp_path / 'memory/fixture/knowledge.json').read_text(encoding='utf-8'))
    records = next(iter(memory['builds'].values()))['tests']['b']
    assert [r['status'] for r in records] == ['FAIL_PRODUCT', 'FAIL_PRODUCT']
