"""mda.onboard glue: profile inputs are copied once, conflicts and unreadable inputs are setup errors (exit 2)."""
import json

import pytest

from mda import discovery, hermes_agent, onboard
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


# Outcome reporting: only proposals lead to "approve"; failures print the reason and the retry command.
RUN = '20261215T010203123456Z-exploratory'


def _found(root, **fields):
    run = root / 'evidence' / 'runs' / RUN
    run.mkdir(parents=True)
    doc = {'app_id': 'fixture', 'build': '1.0 (1)', 'status': 'stopped', 'stop_reason': 'step limit',
           'steps': [{'seq': 2, 'step': 'tap text=Open', 'result': 'DONE'}], 'proposals': [],
           'explored': '1 actions done; stopped: step limit',
           'usage': {'agent_invocations': 3, 'api_calls': 2, 'calls_unknown': 1}, **fields}
    path = run / 'discovery.json'
    path.write_text(json.dumps(doc), encoding='utf-8')
    return path


def test_failed_drafting_prints_reason_and_retry_never_approval(tmp_path, capsys):
    _profile(tmp_path)
    path = _found(tmp_path, proposal_error='Hermes exited with code 255')
    assert onboard.report('fixture', path, 'openai', 'gpt-x', root=tmp_path) == 2
    out = capsys.readouterr().out
    assert 'Case drafting failed: Hermes exited with code 255' in out
    assert f'-App fixture -FromRun {RUN} -AI -Provider openai -Model gpt-x' in out
    assert 'approved' not in out
    assert not (tmp_path / 'apps' / 'fixture' / 'review.md').exists()


def test_no_flows_and_unavailable_are_told_apart(tmp_path, capsys):
    _profile(tmp_path)
    path = _found(tmp_path)
    assert onboard.report('fixture', path, root=tmp_path) == 0
    assert 'No eligible flows' in capsys.readouterr().out
    path.write_text(json.dumps({'status': 'stopped', 'stop_reason': 'Hermes unavailable: Hermes credentials unavailable',
                                'steps': [], 'proposals': [], 'usage': {'agent_invocations': 1, 'api_calls': None}}),
                    encoding='utf-8')
    assert onboard.report('fixture', path, root=tmp_path) == 2
    out = capsys.readouterr().out
    assert 'Nothing was explored' in out and 'approved' not in out


def test_hermes_unavailable_after_actions_keeps_them_and_exits_2(tmp_path, capsys):
    _profile(tmp_path)
    path = _found(tmp_path, stop_reason='Hermes unavailable: Hermes credentials unavailable')
    assert onboard.report('fixture', path, root=tmp_path) == 2
    out = capsys.readouterr().out
    assert 'Hermes stopped the exploration' in out and f'-FromRun {RUN} -AI' in out
    assert 'No eligible flows' not in out and 'approved' not in out


def test_retry_command_quotes_values_powershell_would_split():
    assert onboard.retry_command('fixture', RUN, 'openai', 'my model') == (
        f".\\scripts\\onboard.ps1 -App fixture -FromRun {RUN} -AI -Provider openai -Model 'my model'")


def test_proposals_from_a_partial_exploration_are_merged(tmp_path, capsys):
    _profile(tmp_path)
    path = _found(tmp_path, proposals=[{'title': 'Open it', 'goal': 'g', 'steps': [2], 'expects': [],
                                        'questions': []}])
    assert onboard.report('fixture', path, root=tmp_path) == 0
    out = capsys.readouterr().out
    assert 'stopped early (step limit)' in out and 'FIXTURE-001' in out and 'status: approved' in out


@pytest.mark.parametrize('usage, words', [
    ({'agent_invocations': 22, 'api_calls': 21, 'calls_unknown': 1, 'total_tokens': 900},
     '22 invocation(s), 21 confirmed model request(s), 1 invocation(s) with unknown usage, 900 tokens counted'),
    ({'agent_invocations': 2, 'api_calls': 2, 'calls_unknown': 0}, '2 invocation(s), model requests: 2'),
    ({'agent_invocations': 22, 'api_calls': None}, 'model requests: unknown'),  # file from before this fix
    ({'agent_invocations': 1, 'api_calls': 0, 'calls_unknown': 1}, 'model requests: unknown'),
])
def test_usage_line_never_presents_a_partial_count_as_total(usage, words):
    assert words in onboard.usage_line(usage)


def test_retry_refuses_a_value_that_is_not_a_run_id(tmp_path):
    _profile(tmp_path)
    with pytest.raises(SetupError, match='Not a run ID'):
        onboard.retry('fixture', '..\\..\\secrets', root=tmp_path)


@pytest.mark.parametrize('source', ['original', 'retry'])
def test_retry_reports_only_current_usage_and_preserves_cached_history(tmp_path, capsys, monkeypatch, source):
    _profile(tmp_path)
    proposals = [{'title': 'Open it', 'steps': [2], 'expects': [{'check': 'expect visible text=Open'}]}]
    found = _found(tmp_path, charter='Open the list', data_names=[], rules=[], conflicts=[],
                   steps=[{'seq': 2, 'step': 'tap text=Open', 'result': 'DONE', 'evidence': ['002.xml']}],
                   proposals=proposals if source == 'original' else [])
    (found.parent / 'run.json').write_text(json.dumps({'package': 'org.example.fixture'}), encoding='utf-8')
    (found.parent / '002.xml').write_text('<hierarchy><node text="Open"/></hierarchy>', encoding='utf-8')
    before = found.read_bytes()
    calls = []

    def draft(*args, **kwargs):
        calls.append(1)
        return {'status': 'ok', 'cases': proposals, 'explored': 'Opened', 'usage': {'api_calls': 1, 'total_tokens': 50}}

    monkeypatch.setattr(hermes_agent, 'propose_cases', draft)
    saved = found
    if source == 'retry':
        assert onboard.retry('fixture', RUN, root=tmp_path, ai=True) == 0
        assert 'Hermes: 1 invocation(s), model requests: 1, 50 tokens counted' in capsys.readouterr().out
        saved = found.parent / 'discovery-retry-1.json'
    history = {path: path.read_bytes() for path in found.parent.iterdir()}

    for ai in (True, False):
        assert onboard.retry('fixture', RUN, root=tmp_path, ai=ai) == 0
        out = capsys.readouterr().out
        assert 'Reusing saved case drafts. Hermes: 0 invocation(s), model requests: 0 for this command.' in out
        assert 'tokens counted' not in out and 'confirmed model request(s)' not in out
        assert discovery.propose_from_run('fixture', RUN, root=tmp_path, ai=ai) == saved

    assert len(calls) == (1 if source == 'retry' else 0)
    assert found.read_bytes() == before
    assert {path: path.read_bytes() for path in found.parent.iterdir()} == history


def test_switch_shaped_values_are_quoted():
    assert onboard.retry_command('fixture', RUN, None, '-AI').endswith("-AI -Model '-AI'")


def test_successful_empty_retry_of_a_hermes_stop_is_no_flows(tmp_path, capsys):
    _profile(tmp_path)
    path = _found(tmp_path, stop_reason='Hermes unavailable: Hermes credentials unavailable', retry_of='discovery.json')
    assert onboard.report('fixture', path, root=tmp_path) == 0
    out = capsys.readouterr().out
    assert 'No eligible flows' in out and 'FromRun' not in out
