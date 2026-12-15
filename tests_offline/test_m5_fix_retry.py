"""Offline tests for drafting cases again from a stored run, and for progress and usage totals."""
import json
import shutil
from pathlib import Path

import pytest

from mda import discovery, hermes_agent
from mda.config import ROOT, SetupError

REAL_RUN = '20261215T035233954430Z-exploratory'
OTHER_RUN = '20990101T000000000000Z-exploratory'
OTHER = 'org.sample.notes'


def _profile(root, app_id, package, **extra):
    folder = root / 'apps' / app_id
    folder.mkdir(parents=True, exist_ok=True)
    config = {'app_id': app_id, 'package': package, 'activity': '.Main', 'apk': 'x.apk', 'apk_sha256': 'a' * 64,
              'appium_port': 4799, 'tests': f'apps/{app_id}/tests', 'default_suite': 'qa', 'suites': {'qa': []},
              **extra}
    (folder / 'app.json').write_text(json.dumps(config), encoding='utf-8')


def _bytes(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


class FakeDraft:
    """Stands in for hermes_agent.propose_cases; answers are used in order."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, app_id, **context):
        self.calls.append({'app_id': app_id, **context})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _ok(steps, **usage):
    return {'status': 'ok', 'reason': '', 'explored': 'dialogs reached', 'usage': usage,
            'cases': [{'title': 'Case', 'goal': 'g', 'steps': steps, 'questions': [],
                       'expects': [{'check': 'expect visible text=Alert Dialogs', 'rule': 'DIALOG-01'}]}]}


FAILED = {'status': 'failed', 'reason': 'Hermes exited with code 255', 'cases': None, 'explored': '',
          'usage': {'api_calls': None}}


@pytest.fixture
def real(tmp_path):
    source = ROOT / 'evidence' / 'runs' / REAL_RUN
    if not (source / 'discovery.json').is_file():
        pytest.skip('owner run evidence is not present')
    folder = tmp_path / 'evidence' / 'runs' / REAL_RUN
    shutil.copytree(source, folder)
    for path in folder.glob('discovery-retry-*.json'):
        path.unlink()
    _profile(tmp_path, 'apidemos', 'io.appium.android.apis')
    return tmp_path, folder


def _retry(root, app_id='apidemos', run_id=REAL_RUN, **kwargs):
    return discovery.propose_from_run(app_id, run_id, root=root, **kwargs)


def test_real_run_is_drafted_once_from_stored_evidence(real, monkeypatch):
    root, folder = real
    doc = json.loads((folder / 'discovery.json').read_text(encoding='utf-8'))
    done = [row for row in doc['steps'] if row['result'] == 'DONE']
    before = _bytes(folder)
    fake = FakeDraft(_ok([3, 4, 5], api_calls=1, total_tokens=50, model='m-1'))
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)

    path = _retry(root, provider='p', model='m', timeout=7)

    call, = fake.calls
    assert len(done) == 20 and [(row['seq'], row['step']) for row in call['steps']] \
        == [(row['seq'], row['step']) for row in done]
    assert all(row['seen'] for row in call['steps'])
    assert 'Alert Dialogs' in call['steps'][0]['seen']  # the screen after "tap App"
    assert call['charter'] == doc['charter'] and call['rules'] == doc['rules'] and call['data_names'] == []
    assert not doc['conflicts']
    assert call['screen_xml'] and 'io.appium.android.apis:id/' not in call['screen_xml']
    assert (call['run_dir'], call['provider'], call['model'], call['timeout']) == (folder, 'p', 'm', 7)

    assert path == folder / 'discovery-retry-1.json'
    retry = json.loads(path.read_text(encoding='utf-8'))
    assert retry['retry_of'] == 'discovery.json' and 'proposal_error' not in retry
    assert retry['proposals'][0]['steps'] == [3, 4, 5]
    assert retry['proposals'][0]['expects'][0]['rule'] == 'DIALOG-01'
    assert retry['explored'] == 'dialogs reached' and retry['steps'] == doc['steps']
    assert retry['usage'] == {'agent_invocations': 1, 'api_calls': 1, 'calls_unknown': 0, 'input_tokens': None,
                              'output_tokens': None, 'total_tokens': 50, 'models': ['m-1']}
    assert _retry(root) == path and len(fake.calls) == 1  # already drafted: no model call
    after = _bytes(folder)
    assert {name: after[name] for name in before} == before and set(after) - set(before) == {path.name}


def test_failed_drafting_is_recorded_and_can_be_retried(real, monkeypatch):
    root, folder = real
    before = _bytes(folder)
    fake = FakeDraft(FAILED, OSError('disk gone'), _ok([3]))
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)

    first, second = _retry(root), _retry(root)
    failed = json.loads(first.read_text(encoding='utf-8'))
    assert failed['proposal_error'] == 'Hermes exited with code 255' and failed['proposals'] == []
    assert failed['explored'] == '20 actions done; stopped: step limit'
    assert (failed['usage']['api_calls'], failed['usage']['calls_unknown']) == (0, 1)
    assert json.loads(second.read_text(encoding='utf-8'))['proposal_error'] == 'OSError: disk gone'

    third = _retry(root)
    assert [p.name for p in (first, second, third)] == [f'discovery-retry-{n}.json' for n in (1, 2, 3)]
    assert 'proposal_error' not in json.loads(third.read_text(encoding='utf-8'))
    assert _retry(root) == third and len(fake.calls) == 3
    after = _bytes(folder)
    assert {name: after[name] for name in before} == before


def test_original_proposals_need_no_call(real, monkeypatch):
    root, folder = real
    doc = json.loads((folder / 'discovery.json').read_text(encoding='utf-8'))
    doc['proposals'] = [{'title': 't', 'goal': '', 'steps': [3], 'expects': [], 'questions': []}]
    (folder / 'discovery.json').write_text(json.dumps(doc), encoding='utf-8')
    fake = FakeDraft()
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)
    assert _retry(root) == folder / 'discovery.json' and fake.calls == []


def test_wrong_app_build_or_record_is_refused(real, monkeypatch):
    root, folder = real
    fake = FakeDraft()
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)
    _profile(root, 'other', OTHER)
    with pytest.raises(SetupError, match="belongs to app 'apidemos'"):
        _retry(root, app_id='other')
    for run_id in ('missing-run', '..', '../runs'):
        with pytest.raises(SetupError):
            _retry(root, run_id=run_id)
    _profile(root, 'apidemos', 'com.different.package')
    with pytest.raises(SetupError, match='explored package'):
        _retry(root)
    _profile(root, 'apidemos', 'io.appium.android.apis')
    _profile(root, 'apidemos', 'io.appium.android.apis', build='9.9 (99)')
    with pytest.raises(SetupError, match='explored build'):
        _retry(root)
    _profile(root, 'apidemos', 'io.appium.android.apis', build='3.1.0 (18)')
    meta = (folder / 'run.json').read_bytes()
    for broken, message in ((b'{}', 'explored package None'), (b'{broken', 'Cannot read')):
        (folder / 'run.json').write_bytes(broken)
        with pytest.raises(SetupError, match=message):
            _retry(root)
    (folder / 'run.json').write_bytes(meta)
    (folder / 'discovery.json').write_text('{broken', encoding='utf-8')
    with pytest.raises(SetupError, match='Cannot read'):
        _retry(root)
    assert fake.calls == [] and not list(folder.glob('discovery-retry-*'))


@pytest.mark.parametrize('field,wrong', [('app_id', 'other'), ('build', '2.0 (2)')])
@pytest.mark.parametrize('record', ['run.json', 'discovery-retry-1.json'])
def test_inconsistent_evidence_never_calls_or_merges(tmp_path, monkeypatch, record, field, wrong):
    _profile(tmp_path, 'notes', OTHER)
    folder = tmp_path / 'evidence' / 'runs' / OTHER_RUN
    folder.mkdir(parents=True)
    identity = {'app_id': 'notes', 'build': '1.0 (1)'}
    records = {'discovery.json': identity, 'run.json': dict(identity, package=OTHER),
               'discovery-retry-1.json': dict(identity, proposals=[{'title': 'Draft'}])}
    records[record][field] = wrong
    for name, doc in records.items():
        (folder / name).write_text(json.dumps(doc), encoding='utf-8')
    before = _bytes(folder)
    fake = FakeDraft()
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)
    with pytest.raises(SetupError, match='App or build mismatch'):
        _retry(tmp_path, 'notes', OTHER_RUN)
    assert not fake.calls and _bytes(folder) == before


def test_unrelated_app_with_data_and_a_rule_conflict(tmp_path, monkeypatch):
    _profile(tmp_path, 'notes', OTHER)
    (tmp_path / 'apps' / 'notes' / 'data.txt').write_text('owner=sam@example.test\n', encoding='utf-8')
    folder = tmp_path / 'evidence' / 'runs' / OTHER_RUN
    folder.mkdir(parents=True)

    def xml(text):
        return (f'<hierarchy><android.widget.TextView resource-id="{OTHER}:id/head" text="{text}" '
                'content-desc="" clickable="true" /></hierarchy>')

    (folder / 'run.json').write_text(json.dumps({'package': OTHER}), encoding='utf-8')
    (folder / '002-a.xml').write_text(xml('Editor for sam@example.test'), encoding='utf-8')
    (folder / '003-b.xml').write_text(xml('Saved'), encoding='utf-8')
    rows = [{'seq': 2, 'step': 'tap id=new', 'result': 'DONE', 'evidence': ['002-a.xml']},
            {'seq': 3, 'step': 'tap id=save', 'result': 'ERROR', 'evidence': ['003-b.xml']},
            {'seq': 4, 'step': 'back', 'result': 'DONE', 'evidence': []}]  # its screen was never stored
    rules = [{'id': name, 'text': name} for name in ('N-1', 'N-2', 'N-3')]
    doc = {'app_id': 'notes', 'build': '2.0 (7)', 'charter': 'Write a note', 'stop_reason': 'call limit',
           'rules': rules, 'conflicts': [{'rules': ['N-1', 'N-2'], 'question': 'Which?'}], 'data_names': ['owner'],
           'steps': rows, 'proposals': [], 'explored': '', 'proposal_error': 'Hermes invocation failed',
           'usage': {'agent_invocations': 3, 'api_calls': None}}  # an old record
    (folder / 'discovery.json').write_text(json.dumps(doc), encoding='utf-8')
    checks = [{'check': 'expect visible text=Saved', 'rule': name} for name in ('N-1', 'N-3')]
    fake = FakeDraft({'status': 'ok', 'reason': '', 'explored': '', 'usage': {},
                      'cases': [{'title': 'Note', 'goal': '', 'steps': [2, 3], 'expects': checks}]})
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)

    retry = json.loads(_retry(tmp_path, app_id='notes', run_id=OTHER_RUN).read_text(encoding='utf-8'))

    call, = fake.calls
    assert call['steps'] == [{'seq': 2, 'step': 'tap id=new', 'seen': ['Editor for {owner}']}]
    assert [rule['id'] for rule in call['rules']] == ['N-3']  # disputed rules never reach the model
    assert [rule['id'] for rule in retry['rules']] == ['N-1', 'N-2', 'N-3']
    assert 'Saved' in call['screen_xml'] and 'resource-id="head"' in call['screen_xml']
    proposal, = retry['proposals']
    assert proposal['steps'] == [2] and len(proposal['questions']) == 1  # step 3 was not completed
    assert [expect['rule'] for expect in proposal['expects']] == [None, 'N-3']
    assert retry['explored'] == '1 actions done; stopped: call limit'


def test_without_ai_only_existing_drafts_are_returned(real, monkeypatch):
    root, folder = real
    fake = FakeDraft(_ok([3]))
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)
    with pytest.raises(SetupError, match=r'no case drafts yet: add -AI .*one model request'):
        _retry(root, ai=False)
    assert fake.calls == [] and not list(folder.glob('discovery-retry-*'))
    path = _retry(root)
    assert _retry(root, ai=False) == path and len(fake.calls) == 1


def test_a_run_without_done_steps_has_no_eligible_flows(real, monkeypatch):
    root, folder = real
    doc = json.loads((folder / 'discovery.json').read_text(encoding='utf-8'))
    doc['steps'] = [row for row in doc['steps'] if row['result'] != 'DONE']
    (folder / 'discovery.json').write_text(json.dumps(doc), encoding='utf-8')
    fake = FakeDraft()
    monkeypatch.setattr(hermes_agent, 'propose_cases', fake)

    retry = json.loads(_retry(root).read_text(encoding='utf-8'))

    assert fake.calls == [] and retry['proposals'] == [] and 'proposal_error' not in retry
    assert retry['explored'] == '0 actions done; stopped: step limit'
    assert (retry['usage']['agent_invocations'], retry['usage']['calls_unknown']) == (0, 0)


def test_usage_totals_keep_unknown_invocations_apart():
    known = {'api_calls': 1, 'input_tokens': 10, 'output_tokens': 2, 'total_tokens': 12}
    totals = discovery._usage([*({**known, 'model': 'b'},) * 20, {**known, 'model': 'a'},
                               {'api_calls': None, 'input_tokens': None, 'model': None}])
    assert totals == {'agent_invocations': 22, 'api_calls': 21, 'calls_unknown': 1, 'input_tokens': 210,
                      'output_tokens': 42, 'total_tokens': 252, 'models': ['a', 'b']}


def test_progress_is_deduplicated_and_bounded():
    def row(step, result='DONE'):
        return {'step': step, 'result': result}

    rows = [row('tap id=a'), row('tap id=x', 'REJECTED'), row('back'), row('tap id=a'), row('tap id=y', 'ERROR')]
    assert discovery._progress(rows, 4) == {
        'completed': [{'step': 'tap id=a', 'times': 2}, {'step': 'back', 'times': 1}], 'actions_left': 4}
    many = discovery._progress([row(f'tap text={n} ' + 'x' * 400) for n in range(50)], 0)
    assert many['completed'][0]['step'].startswith('tap text=0 ')
    assert len(json.dumps(many['completed'])) <= discovery._PROGRESS_LIMIT


def test_discovery_passes_progress_to_the_next_action(tmp_path, monkeypatch):
    seen = []

    def next_action(app_id, **context):
        seen.append(context['progress'])
        action = 'back' if len(seen) < 3 else 'done'
        return {'status': 'ok', 'reason': '', 'usage': {'api_calls': 1},
                'action': {'action': action, 'locator': '', 'value': '', 'reason': ''}}

    class Stub(discovery._Discovery):
        def __init__(self):
            self.app, self.charter, self.agreed, self.invocations = 'x', 'c', [], []
            self.mask, self.hermes, self.data, self.package = str, {}, {}, OTHER
            self.doc = {'steps': [], 'data_names': []}
            self.run = type('Run', (), {'dir': Path(tmp_path), 'next_seq': lambda s: 1,
                                        'step': lambda s, **kw: None, 'meta': lambda s, **kw: None})()
            self.screen = '<hierarchy/>'

        observe = lambda self, seq, label: []
        crashed = lambda self: False
        save = lambda self: None

        def execute(self, action, element):
            self.doc['steps'].append({'step': action['action'], 'result': 'DONE', 'error': None})

    monkeypatch.setattr(hermes_agent, 'next_action', next_action)
    assert Stub().explore(5, 10)[0] == 'done'
    assert seen == [{'completed': [], 'actions_left': 5},
                    {'completed': [{'step': 'back', 'times': 1}], 'actions_left': 4},
                    {'completed': [{'step': 'back', 'times': 2}], 'actions_left': 3}]
