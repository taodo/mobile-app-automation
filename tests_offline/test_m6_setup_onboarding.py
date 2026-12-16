"""Release regressions for import validation and the approved cases visible to the runner."""
import json

import pytest

from mda import catalog, export, onboard, review
from mda.config import SetupError


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


@pytest.fixture
def profile(tmp_path, monkeypatch):
    root = tmp_path
    monkeypatch.setenv('PYTEST_ADDOPTS', '--import-mode=importlib')
    folder = root / 'apps' / 'sample'
    manual = 'apps/sample/tests/test_handwritten.py'
    _write(root / manual, "import pytest\n@pytest.mark.case('MANUAL')\ndef test_handwritten(): pass\n")
    _write(folder / 'app.json', json.dumps({
        'app_id': 'sample', 'package': 'example.sample', 'activity': 'example.sample.Main',
        'apk': 'sample.apk', 'apk_sha256': '0' * 64, 'appium_port': 4788,
        'tests': 'apps/sample/tests', 'default_suite': 'smoke', 'suites': {'smoke': [manual]},
    }))
    return folder


def _case(case_id, *, status='approved', source='QA', build=None):
    scope = f'build: {build}\n' if build else ''
    return (f'## CASE {case_id}: Show the screen\nstatus: {status}\n{scope}'
            f'expect visible text=Home | {source}\n\n')


def test_invalid_import_does_not_change_the_profile_or_copy_earlier_inputs(tmp_path, profile):
    folder = profile
    profile_bytes = (folder / 'app.json').read_bytes()
    data = _write(tmp_path / 'input-data.txt', 'user=demo\n')
    good = _write(tmp_path / 'good.TXT', 'RULE LOGIN: Open Home.\n')
    bad = _write(tmp_path / 'bad.txt', 'invalid sample marker\n')
    with pytest.raises(SetupError, match='bad.txt:1') as error:
        onboard.prepare('sample', data=data, rule_files=[good, bad], root=tmp_path)
    assert 'invalid sample marker' not in str(error.value)
    assert not (folder / 'data.txt').exists()
    assert not (folder / 'rules').exists()
    assert (folder / 'app.json').read_bytes() == profile_bytes

    bad.write_text('RULE FINISH: Return to Home.\n', encoding='utf-8')
    onboard.prepare('sample', data=data, rule_files=[good, bad], root=tmp_path)
    onboard.prepare('sample', data=folder / 'data.txt', rule_files=onboard.stored_rules('sample', tmp_path),
                    root=tmp_path)
    assert [path.name for path in onboard.stored_rules('sample', tmp_path)] == ['bad.txt', 'good.TXT']


def test_invalid_new_profile_data_fails_before_creating_the_profile(tmp_path):
    data = _write(tmp_path / 'input.txt', 'missing-separator\n')
    with pytest.raises(SetupError, match='input.txt:1: expected name=value'):
        onboard.prepare('sample', apk=tmp_path / 'unused.apk', data=data, root=tmp_path)
    assert not (tmp_path / 'apps').exists()


@pytest.mark.parametrize('withdrawn', ['pending', 'deleted'])
def test_export_preserves_withdrawn_files_and_removes_their_cases_from_every_suite(tmp_path, profile, withdrawn):
    folder = profile
    path = _write(folder / 'review.md', _case('SAMPLE-001') + _case('SAMPLE-002'))
    assert [r['outcome'] for r in export.run('sample', tmp_path)] == ['exported', 'exported']
    old_test = folder / 'tests' / 'test_sample_001.py'
    original = old_test.read_text(encoding='utf-8')
    # Editing or removing the generated header must not erase export ownership.
    edited = original.split('\n', 1)[1] + '# QA note\n'
    old_test.write_text(edited, encoding='utf-8')
    config_path = folder / 'app.json'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    config['suites']['extra'] = [config['suites']['qa'][0], *config['suites']['smoke']]
    config_path.write_text(json.dumps(config), encoding='utf-8')

    approved = _case('SAMPLE-002')
    path.write_text(approved + (_case('SAMPLE-001', status='pending') if withdrawn == 'pending' else ''),
                    encoding='utf-8')
    export.run('sample', tmp_path)
    assert old_test.read_text(encoding='utf-8') == edited
    assert catalog.plan('sample', suite='all', root=tmp_path)['case_ids'] == ['MANUAL', 'SAMPLE-002']
    with pytest.raises(SetupError, match="Unknown case 'SAMPLE-001'"):
        catalog.plan('sample', case='SAMPLE-001', root=tmp_path)

    path.write_text(_case('SAMPLE-001') + approved, encoding='utf-8')
    assert export.run('sample', tmp_path)[0]['outcome'] == 'kept-edited'
    assert old_test.read_text(encoding='utf-8') == edited


def test_export_migrates_legacy_owned_files_and_removes_empty_qa_suite(tmp_path, profile):
    folder = profile
    path = _write(folder / 'review.md', _case('SAMPLE-001'))
    export.run('sample', tmp_path)
    config_path = folder / 'app.json'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    del config['exported_tests']
    config_path.write_text(json.dumps(config), encoding='utf-8')
    path.write_text('# No cases remain approved\n', encoding='utf-8')
    assert export.run('sample', tmp_path) == []
    assert (folder / 'tests' / 'test_sample_001.py').is_file()
    assert catalog.plan('sample', suite='all', root=tmp_path)['case_ids'] == ['MANUAL']
    assert 'qa' not in json.loads(config_path.read_text(encoding='utf-8'))['suites']


def test_export_rule_scope_updates_generated_metadata_and_blocks_stale_edited_metadata(tmp_path, profile):
    folder = profile
    rule = _write(folder / 'rules' / 'scope.txt',
                  'RULE HOME build=1.0: Show Home.\nRULE GENERAL: Show help.\n')
    scoped = _case('SAMPLE-001', source='rule HOME', build='1.0 (25)')
    general = _case('SAMPLE-002', source='rule GENERAL', build='1.0 (25)')
    _write(folder / 'review.md', scoped + general)
    export.run('sample', tmp_path)
    test_path = folder / 'tests' / 'test_sample_001.py'
    original = test_path.read_text(encoding='utf-8')
    assert "rule_build='1.0'" in original
    assert 'rule_build=' not in (folder / 'tests' / 'test_sample_002.py').read_text(encoding='utf-8')
    edited = original + '# QA note\n'
    test_path.write_text(edited, encoding='utf-8')

    rule.write_text('RULE HOME: Show Home.\nRULE GENERAL: Show help.\n', encoding='utf-8')
    result = export.run('sample', tmp_path)[0]
    assert result['outcome'] == 'skipped' and 'origin marker' in result['reason']
    assert test_path.read_text(encoding='utf-8') == edited
    assert catalog.plan('sample', suite='qa', root=tmp_path)['case_ids'] == ['SAMPLE-002']


def test_export_rejects_invalid_rule_file_and_review_diagnostics_omit_source_text(tmp_path, profile):
    folder = profile
    _write(folder / 'rules' / 'scope.txt', 'RULE HOME: Show Home.\nmalformed demo input\n')
    path = _write(folder / 'review.md', _case('SAMPLE-001', source='rule HOME'))
    result, = export.run('sample', tmp_path)
    assert result['outcome'] == 'skipped' and 'scope.txt:2' in result['reason']
    assert 'malformed demo input' not in result['reason']
    path.write_text(_case('SAMPLE-001') + 'step: malformed demo input\n', encoding='utf-8')
    assert review.parse(path)['errors'] == ['review.md:5: invalid step (tap, type, scrollto, back or swipe)']
