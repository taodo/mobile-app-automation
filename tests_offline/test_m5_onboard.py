"""mda.onboard glue: profile inputs are copied once, conflicts and unreadable inputs are setup errors (exit 2)."""
import json

import pytest

from mda import onboard
from mda.config import SetupError

RULES = "RULE R-1: Sign-in opens the account list.\n"


def _profile(root, app_id='fixture'):
    folder = root / 'apps' / app_id
    (folder / 'tests').mkdir(parents=True)
    (folder / 'app.json').write_text(json.dumps({
        'app_id': app_id, 'package': 'org.example.fixture', 'activity': 'org.example.fixture.Main',
        'apk': 'none.apk', 'apk_sha256': '0', 'appium_port': 4799, 'tests': f'apps/{app_id}/tests',
        'default_suite': 'qa', 'suites': {'qa': []}}), encoding='utf-8')
    return folder


def test_existing_profile_gets_copies_of_data_and_rules(tmp_path):
    folder = _profile(tmp_path)
    data, rules = tmp_path / 'd.txt', tmp_path / 'r.txt'
    data.write_text('user=demo\n', encoding='utf-8')
    rules.write_text(RULES, encoding='utf-8')
    onboard.prepare('fixture', data=str(data), rule_files=[str(rules)], root=tmp_path)
    onboard.prepare('fixture', data=str(data), rule_files=[str(rules)], root=tmp_path)  # same files again: fine
    assert (folder / 'data.txt').read_text(encoding='utf-8') == 'user=demo\n'
    assert onboard.stored_rules('fixture', tmp_path) == [folder / 'rules' / 'r.txt']


def test_other_data_or_rules_are_never_overwritten(tmp_path):
    folder = _profile(tmp_path)
    (folder / 'data.txt').write_text('user=qa-edited\n', encoding='utf-8')
    data = tmp_path / 'd.txt'
    data.write_text('user=other\n', encoding='utf-8')
    with pytest.raises(SetupError, match='data.txt already exists'):
        onboard.prepare('fixture', data=str(data), root=tmp_path)
    assert (folder / 'data.txt').read_text(encoding='utf-8') == 'user=qa-edited\n'
    (folder / 'rules').mkdir()
    (folder / 'rules' / 'r.txt').write_text(RULES, encoding='utf-8')
    rules = tmp_path / 'r.txt'
    rules.write_text('RULE R-2: Other.\n', encoding='utf-8')
    with pytest.raises(SetupError, match='already exists with other rules'):
        onboard.prepare('fixture', rule_files=[str(rules)], root=tmp_path)


def test_new_app_needs_an_apk_and_bad_rules_stop(tmp_path):
    (tmp_path / 'apps').mkdir()
    with pytest.raises(SetupError, match='give -Apk'):
        onboard.prepare('newapp', root=tmp_path)
    _profile(tmp_path)
    rules = tmp_path / 'bad.txt'
    rules.write_text('RULE missing colon\n', encoding='utf-8')
    with pytest.raises(SetupError, match='Rules file errors'):
        onboard.prepare('fixture', rule_files=[str(rules)], root=tmp_path)


def test_cli_setup_failures_exit_2(tmp_path, capsys):
    assert onboard.main(['review', '--app', 'no-such-app']) == 2
    assert onboard.main(['export', '--app', 'no-such-app']) == 2
    missing = tmp_path / 'missing.txt'
    assert onboard.main(['prepare', '--app', 'no-such-app', '--data', str(missing)]) == 2
    assert 'SETUP FAILED' in capsys.readouterr().err
