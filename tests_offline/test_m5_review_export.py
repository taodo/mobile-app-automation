"""Offline M5: rules, review file, export, blank profile and the generated-test runtime.
Everything invented here is a FIXTURE; no emulator, Appium, aapt2 or network."""
import json
import subprocess
import sys

import pytest
from selenium.common.exceptions import InvalidSelectorException, NoSuchElementException

from mda import apk, export, review, rules, steps
from mda.config import ROOT, SetupError
from mda.evidence import Run
from mda.verdict import ProductFailure

BADGING = ("package: name='com.example.demo' versionCode='1' versionName='1.0'\nsdkVersion:'21'\n"
           "launchable-activity: name='com.example.demo.Main'  label='Demo' icon=''\n")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def profile(root, app_id='demo', monkeypatch=None):
    monkeypatch.setattr(apk, 'inspect', lambda path: {**apk.parse_badging(BADGING), 'sha256': 'a' * 64,
                                                      'path': str(path)})
    return export.create_profile(app_id, write(root / 'demo.apk', 'x'), root=root)


def approve(path):
    path.write_text(path.read_text(encoding='utf-8').replace('status: pending\ngoal', 'status: approved\ngoal'),
                    encoding='utf-8')


def confirm(path):
    """QA deletes the word PENDING in front of every cited rule."""
    path.write_text(path.read_text(encoding='utf-8').replace('| PENDING rule ', '| rule '), encoding='utf-8')


def discovery(root, rule='LOGIN-01', conflicts=(), check='expect visible text=Accounts', run='20300101T000000Z-exploratory'):
    data = {
        'app_id': 'demo', 'build': '1.0 (1)',
        'rules': [{'id': 'LOGIN-01', 'text': 'Sign in opens accounts.', 'file': 'rules.txt', 'line': 2}],
        'conflicts': list(conflicts),
        'steps': [{'seq': 3, 'step': 'type id=username | {user}', 'result': 'DONE', 'evidence': ['003-a.png']},
                  {'seq': 4, 'step': 'tap text=LOGIN', 'result': 'DONE', 'evidence': ['004-b.png', '004-b.xml']}],
        'proposals': [{'title': 'Sign in\n## CASE X-1: injected', 'goal': 'Demo user signs in', 'steps': [3, 4],
                       'expects': [{'check': check, 'rule': rule, 'reason': 'list appeared'}], 'questions': []}]}
    return write(root / run / 'discovery.json', json.dumps(data))


# ---------- rules ----------
def test_rules_scope_conflicts_and_line_numbered_errors(tmp_path):
    first = write(tmp_path / 'rules.txt', '# comment\n\nRULE A-1: Opens the list.\n'
                  'RULE T-1 topic=limit: Refused.\nRULE T-2 topic=limit build=1.1: Allowed.\nnot a rule\n'
                  'RULE B-1 colour=red: x\n')
    second = write(tmp_path / 'more.txt', 'RULE A-1: Opens something else.\nRULE A-1: Opens the list.\n')
    loaded = rules.load([first], '1.0')
    assert [r['id'] for r in loaded['rules']] == ['A-1', 'T-1'] and loaded['conflicts'] == []
    assert loaded['rules'][0] == {'id': 'A-1', 'text': 'Opens the list.', 'topic': None, 'build': None,
                                  'file': 'rules.txt', 'line': 3}
    assert [e.split(' ')[0] for e in loaded['errors']] == ['rules.txt:6:', 'rules.txt:7:']
    newer = rules.load([first, second], '1.1 (2)')
    assert [c['rules'] for c in newer['conflicts']] == [['A-1', 'A-1'], ['T-1', 'T-2']]
    assert '"Refused."' in newer['conflicts'][1]['question'] and '"Allowed."' in newer['conflicts'][1]['question']
    assert len(newer['rules']) == 4  # the word-for-word repeat counts once
    assert rules.load([tmp_path / 'none.txt'], '1.0')['errors']


# ---------- grammar ----------
def test_grammar():
    assert steps.parse_step('type id=a | {user}') == ('type', 'id=a', '{user}')
    assert steps.parse_step('scrollto Terms of use') == ('scrollto', 'Terms of use')
    assert steps.parse_check("expect text xpath=//a[@b = 'c'] = 5") == ('text', "xpath=//a[@b = 'c']", '5')
    for direction in ('up', 'down', 'left', 'right'):
        assert steps.parse_step(f'swipe {direction}') == ('swipe', direction)
    for bad in ('tap Accounts', 'swipe diagonal', 'run x', 'back now', 'type id=a'):
        with pytest.raises(ValueError):
            steps.parse_step(bad)
    with pytest.raises(ValueError):
        steps.parse_check('expect enabled id=a')


# ---------- review ----------
def test_merge_creates_commented_example_only(tmp_path):
    result = review.merge('demo', root=tmp_path)
    assert result['added'] == [] and review.parse(result['path']) == {'cases': [], 'errors': []}


def test_merge_is_idempotent_allocates_ids_and_never_rewrites(tmp_path):
    write(tmp_path / 'apps/demo/tests/test_old.py', "import pytest\n@pytest.mark.case('DEMO-004')\ndef test_old(): pass\n")
    found = discovery(tmp_path)
    first = review.merge('demo', found, root=tmp_path)
    assert first['added'] == ['DEMO-005'] and first['pending'] == ['DEMO-005']
    text = first['path'].read_text(encoding='utf-8')
    edited = text.replace('status: pending\ngoal: Demo', 'status: approved\ngoal: Demo')
    first['path'].write_text(edited, encoding='utf-8')
    again = review.merge('demo', found, root=tmp_path)
    assert (again['added'], again['already_present']) == ([], 1)
    assert first['path'].read_text(encoding='utf-8') == edited
    later = review.merge('demo', discovery(tmp_path, run='20300102T000000Z-exploratory'), root=tmp_path)
    assert later['added'] == ['DEMO-006']
    assert first['path'].read_text(encoding='utf-8').startswith(edited)
    parsed = review.parse(first['path'])
    assert parsed['errors'] == [] and [c['id'] for c in parsed['cases']] == ['DEMO-005', 'DEMO-006']
    case = parsed['cases'][0]
    assert case['steps'] == ['type id=username | {user}', 'tap text=LOGIN']
    assert case['expects'][0]['ref'] == 'PENDING rule LOGIN-01 (rules.txt:2)'
    assert case['source'] == {'run': '20300101T000000Z-exploratory', 'steps': [3, 4]}
    assert case['observed'] == ['steps 3, 4 DONE; evidence 004-b.png']


@pytest.mark.parametrize('rule, conflicts, question', [
    (None, [], False),
    ('NOPE-1', [], False),
    ('LOGIN-01', [{'rules': ['LOGIN-01', 'LOGIN-02'], 'question': 'Rules disagree: "a" vs "b".'}], True),
    (None, [{'rules': ['T-1', 'T-2'], 'question': 'Rules disagree: "a" vs "b".'}], True),
])
def test_missing_or_disputed_rule_is_pending_and_never_qa(tmp_path, rule, conflicts, question):
    result = review.merge('demo', discovery(tmp_path, rule, conflicts), root=tmp_path)
    case = review.parse(result['path'])['cases'][0]
    assert [e['source'] for e in case['expects']] == ['PENDING'] and result['pending'] == ['DEMO-001']
    assert bool(case['questions']) is question


def test_proposals_without_valid_steps_are_not_merged_into_one(tmp_path):
    found = discovery(tmp_path)
    data = json.loads(found.read_text(encoding='utf-8'))
    data['proposals'] = [{'title': title, 'steps': [], 'expects': []} for title in ('First', 'Second')]
    write(found, json.dumps(data))
    assert review.merge('demo', found, root=tmp_path)['added'] == ['DEMO-001', 'DEMO-002']
    again = review.merge('demo', found, root=tmp_path)
    assert (again['added'], again['already_present']) == ([], 2)


def test_parse_reports_line_numbers(tmp_path):
    path = write(tmp_path / 'review.md', '## CASE A-1: x\nstatus: yes\nstep: jump\nexpect visible text=a\n'
                 '## case bad\n## CASE A-1: y\nstatus: pending\nsurprise\n')
    assert [e.split(':')[1] for e in review.parse(path)['errors']] == ['2', '3', '4', '5', '6', '8']


# ---------- profile and export ----------
def test_create_profile_from_badging(tmp_path, monkeypatch):
    write(tmp_path / 'apps/other/app.json', json.dumps(
        {'app_id': 'other', 'package': 'p', 'activity': 'a', 'apk': 'x', 'apk_sha256': 'x', 'appium_port': 4750,
         'tests': 't', 'default_suite': 'qa', 'suites': {'qa': []}}))
    config = profile(tmp_path, monkeypatch=monkeypatch)
    assert (config['package'], config['activity']) == ('com.example.demo', 'com.example.demo.Main')
    assert config['appium_port'] == 4751 and config['suites'] == {'qa': []} and config['default_suite'] == 'qa'
    assert "app_hooks('demo')" in (tmp_path / 'apps/demo/tests/conftest.py').read_text(encoding='utf-8')
    with pytest.raises(SetupError, match='never overwritten'):
        export.create_profile('demo', tmp_path / 'demo.apk', root=tmp_path)


def test_export_only_approved_keeps_qa_edits_and_refuses_duplicates(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', discovery(tmp_path), root=tmp_path)['path']
    with path.open('a', encoding='utf-8') as handle:
        handle.write('\n## CASE DEMO-002: unsure\nstatus: approved\nexpect visible text=a | PENDING\n'
                     '\n## CASE DEMO-003: asked\nstatus: approved\nexpect visible text=a | QA\nquestion: which?\n'
                     '\n## CASE DEMO-004: taken\nstatus: approved\nexpect visible text=a | QA\n')
    write(tmp_path / 'apps/demo/tests/test_mine.py', 'import pytest\n@pytest.mark.case("DEMO-004")\ndef test_mine(): pass\n')
    outcomes = lambda: {r['case']: r['outcome'] for r in export.run('demo', root=tmp_path)}  # noqa: E731
    assert set(outcomes().values()) == {'skipped'}

    path.write_text(path.read_text(encoding='utf-8').replace('status: pending', 'status: approved'), encoding='utf-8')
    confirm(path)
    write(tmp_path / 'apps/demo/rules/rules.txt', 'RULE LOGIN-01: Sign in opens accounts.\n')
    assert outcomes() == {'DEMO-001': 'exported', 'DEMO-002': 'skipped', 'DEMO-003': 'skipped', 'DEMO-004': 'skipped'}
    generated = tmp_path / 'apps/demo/tests/test_demo_001.py'
    source = generated.read_text(encoding='utf-8')
    assert source.startswith('# generated by mda.export sha256=')
    assert "app.type('id=username', '{user}')" in source and '# rule LOGIN-01 (rules.txt:2)' in source
    config = json.loads((tmp_path / 'apps/demo/app.json').read_text(encoding='utf-8'))
    assert config['suites'] == {'qa': ['apps/demo/tests/test_demo_001.py']}
    assert outcomes()['DEMO-001'] == 'unchanged'

    generated.write_text(source + '# QA note\n', encoding='utf-8')
    assert outcomes()['DEMO-001'] == 'kept-edited'
    assert generated.read_text(encoding='utf-8') == source + '# QA note\n'


def test_generated_file_is_collected_by_the_catalog(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', discovery(tmp_path), root=tmp_path)['path']
    path.write_text(path.read_text(encoding='utf-8').replace('status: pending', 'status: approved'), encoding='utf-8')
    confirm(path)
    write(tmp_path / 'apps/demo/rules/rules.txt', 'RULE LOGIN-01: Sign in opens accounts.\n')
    export.run('demo', root=tmp_path)
    script = ('import sys, json, pathlib, mda.config as c, mda.testing, mda.catalog\n'
              'root = pathlib.Path(sys.argv[1]); real = c.load\n'
              'mda.testing.load = lambda app: real(app, root)\n'
              'print(json.dumps(mda.catalog.plan("demo", root=root)))\n')
    proc = subprocess.run([sys.executable, '-c', script, str(tmp_path)], cwd=ROOT, capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=180)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    plan = json.loads(proc.stdout)
    assert plan['case_ids'] == ['DEMO-001'] and plan['suite'] == 'qa'


# ---------- runtime ----------
class Element:
    def __init__(self, text=''):
        self.text, self.typed = text, []

    def is_displayed(self):
        return True

    def is_enabled(self):
        return True

    def click(self):
        pass

    def clear(self):
        pass

    def send_keys(self, value):
        self.typed.append(value)


class Driver:
    page_source = '<hierarchy/>'

    def __init__(self, elements):
        self.elements = elements

    def find_element(self, by, value):
        if value not in self.elements:
            raise NoSuchElementException(value)
        return self.elements[value]

    def get_screenshot_as_png(self):
        return b'png'


def test_expect_mismatch_is_a_product_failure_with_redacted_evidence(tmp_path):
    field = Element()
    driver = Driver({'p:id/name': field, 'p:id/total': Element('hello secret-user')})
    run = Run('fixture-replay', tmp_path / 'run')
    app = steps.Steps(driver, run, 'test_x', 'p', {'user': 'secret-user'}, timeout=0.1)
    app.type('id=name', '{user}')
    assert field.typed == ['secret-user']
    app.expect('text', 'id=total', 'hello secret-user')
    app.expect('absent', 'id=missing')
    for args in (('visible', 'id=missing'), ('text', 'id=total', '{user}'), ('absent', 'id=total')):
        with pytest.raises(ProductFailure):
            app.expect(*args)
    log = (run.dir / 'steps.jsonl').read_text(encoding='utf-8')
    assert 'secret-user' not in log and '{user}' in log
    assert list(run.dir.glob('*.png')) and list(run.dir.glob('*.xml'))
    with pytest.raises(SetupError):
        app.type('id=name', '{unknown}')


def test_rule_errors_never_quote_the_line(tmp_path):
    path = write(tmp_path / 'rules.txt', 'password SecretFixture\nRULE A SecretFixture=1: x\n')
    errors = rules.load([path], '1.0')['errors']
    assert len(errors) == 2 and 'SecretFixture' not in ''.join(errors)


def test_evidence_and_failure_mask_two_character_values_everywhere(tmp_path):
    driver = Driver({'p:id/pin': Element('PIN=42'), 'p:id/name': Element()})
    run = Run('fixture-replay', tmp_path / 'run')
    app = steps.Steps(driver, run, 'test_x', 'p', {'pin': '42'}, timeout=0.1)
    app.type('id=name', 'code 42')
    with pytest.raises(ProductFailure) as failure:
        app.expect('text', 'id=pin', 'PIN=43')
    log = (run.dir / 'steps.jsonl').read_text(encoding='utf-8')
    assert '42' not in str(failure.value) and 'PIN={pin}' in str(failure.value)
    assert '"code {pin}"' in log and 'PIN=42' not in log


def test_placeholders_inside_values_and_last_equals(tmp_path):
    field, greeting = Element(), Element('Welcome demo!')
    driver = Driver({'p:id/demo_field': field, 'p:id/owner': greeting})
    app = steps.Steps(driver, Run('fixture-replay', tmp_path / 'run'), 'test_x', 'p', {'user': 'demo'}, timeout=0.1)
    app.type('id={user}_field', '{user}@example.test')
    assert field.typed == ['demo@example.test']
    app.expect('text', 'id=owner', 'Welcome {user}!')
    with pytest.raises(SetupError) as error:
        app.value('token={missing} demo')
    assert '{missing}' in str(error.value) and 'demo' not in str(error.value)
    assert steps.parse_check('expect text text=a = b = c') == ('text', 'text=a = b', 'c')
    assert steps.redact('{user} us', {'user': 'us'}) == '{user} {user}'


def test_merge_and_export_never_write_data_values(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    write(tmp_path / 'apps/demo/data.txt', 'user=alice@example.test\npass=SecretFixture\n')
    found = discovery(tmp_path)
    data = json.loads(found.read_text(encoding='utf-8'))
    data['steps'][1]['step'] = 'tap id=com.example:id/SecretFixture'
    data['proposals'] = [{'title': 'As alice@example.test', 'goal': 'use SecretFixture', 'steps': [3, 4],
                          'preconditions': ['alice@example.test exists\n in the fixture', None, 'SecretFixture is set'],
                          'expects': [{'check': 'expect visible text=alice@example.test', 'rule': 'LOGIN-01',
                                       'reason': 'saw SecretFixture'},
                                      {'check': 'nonsense SecretFixture'}],
                          'questions': ['Is SecretFixture right?']}]
    write(found, json.dumps(data))
    path = review.merge('demo', found, root=tmp_path)['path']
    text = path.read_text(encoding='utf-8')
    assert 'SecretFixture' not in text and 'alice@' not in text and 'tap id=com.example:id/{pass}' in text
    assert 'precondition: {user} exists in the fixture\nprecondition: {pass} is set\n' in text
    parsed = review.parse(path)
    assert not parsed['errors']
    case, = parsed['cases']
    assert case['preconditions'] == ['{user} exists in the fixture', '{pass} is set']
    assert case['source']['steps'] == [3, 4] and case['expects'][0]['ref'] == 'PENDING rule LOGIN-01 (rules.txt:2)'
    assert 'Is {pass} right?' in case['questions']
    assert review.merge('demo', found, root=tmp_path)['added'] == []
    path.write_text(text + '\n## CASE DEMO-009: SecretFixture\nstatus: approved\n'
                    'step: type id=a | SecretFixture\nexpect text id=b = alice@example.test | QA\n', encoding='utf-8')
    export.run('demo', root=tmp_path)
    source = (tmp_path / 'apps/demo/tests/test_demo_009.py').read_text(encoding='utf-8')
    assert 'SecretFixture' not in source and 'alice@' not in source
    assert "app.type('id=a', '{pass}')" in source


def test_proposed_expected_text_is_always_pending(tmp_path):
    found = discovery(tmp_path, check='expect text id=balance = 17')
    path = review.merge('demo', found, root=tmp_path)['path']
    case = review.parse(path)['cases'][0]
    assert [e['source'] for e in case['expects']] == ['PENDING']
    assert case['hermes'][0] == 'Verify the proposed text against a requirement or an independent QA check.'


@pytest.mark.parametrize('marker', ['@pytest.mark.case ("DEMO-001")', "@pytest.mark.case(\n    'DEMO-001')"])
def test_spaced_case_markers_count_as_used_ids(tmp_path, marker):
    write(tmp_path / 'apps/demo/tests/test_mine.py', 'import pytest\n' + marker + '\ndef test_mine(): pass\n')
    assert list(review.case_markers('demo', tmp_path)) == ['DEMO-001']


@pytest.mark.parametrize('check', ['expect visible text=A', 'expect absent text=A', 'expect text id=a = 1'])
def test_discovery_never_writes_an_exportable_expect(tmp_path, monkeypatch, check):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', discovery(tmp_path, check=check), root=tmp_path)['path']
    case = review.parse(path)['cases'][0]
    assert [(e['source'], e['ref']) for e in case['expects']] == [('PENDING', 'PENDING rule LOGIN-01 (rules.txt:2)')]
    approve(path)
    assert [r['outcome'] for r in export.run('demo', root=tmp_path)] == ['skipped']


def test_confirmed_rule_source_must_be_a_stored_applicable_rule(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', discovery(tmp_path), root=tmp_path)['path']
    approve(path)
    confirm(path)
    stored = tmp_path / 'apps/demo/rules/rules.txt'
    for text in ('', 'RULE LOGIN-01 build=2.0: later only\n', 'RULE LOGIN-01: a\nRULE LOGIN-01: b\n'):
        write(stored, text)
        result = export.run('demo', root=tmp_path)[0]
        assert result['outcome'] == 'skipped' and 'LOGIN-01' in result['reason']
    write(stored, 'RULE LOGIN-01: Sign in opens accounts.\n')
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'


def test_citations_file_names_and_run_ids_are_masked(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    write(tmp_path / 'apps/demo/data.txt', 'pin=4711\nword=hunter\n')
    found = discovery(tmp_path, run='run-hunter')
    data = json.loads(found.read_text(encoding='utf-8'))
    data['rules'] = [{'id': 'LOGIN-01', 'text': 't', 'file': 'hunter.txt', 'line': 4711}]
    write(found, json.dumps(data))
    path = review.merge('demo', found, root=tmp_path)['path']
    text = path.read_text(encoding='utf-8')
    assert 'hunter' not in text and '4711' not in text
    assert 'PENDING rule LOGIN-01 ({word}.txt:{pin})' in text
    assert review.parse(path)['errors'] == [] and review.merge('demo', found, root=tmp_path)['added'] == []
    write(tmp_path / 'apps/demo/rules/r.txt', 'RULE LOGIN-01: t\n')
    approve(path)
    confirm(path)
    export.run('demo', root=tmp_path)
    source = (tmp_path / 'apps/demo/tests/test_demo_001.py').read_text(encoding='utf-8')
    assert 'hunter' not in source and '4711' not in source


@pytest.mark.parametrize('error, kind', [
    (InvalidSelectorException('bad //a[@t="SecretFixture"]', None, ['at SecretFixture']), InvalidSelectorException),
    (KeyError('SecretFixture'), KeyError),
    (UnicodeDecodeError('utf-8', b'x', 0, 1, 'SecretFixture'), RuntimeError),
])
def test_errors_raised_by_a_step_are_masked(tmp_path, error, kind):
    class Broken(Driver):
        def find_element(self, by, value):
            raise error

        def back(self):
            raise error

    app = steps.Steps(Broken({}), Run('fixture-replay', tmp_path / 'run'), 'test_x', 'p',
                      {'pass': 'SecretFixture'}, timeout=0.1)
    for act in (lambda: app.tap('id=a'), app.back, lambda: app.expect('visible', 'id=a')):
        with pytest.raises(kind) as raised:
            act()
        assert 'SecretFixture' not in str(raised.value) and '{pass}' in str(raised.value)
        assert raised.value.__suppress_context__


def test_case_ids_come_from_pytest_collection(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    mine = write(tmp_path / 'apps/demo/tests/test_mine.py',
                 'import pytest\n# @pytest.mark.case("DEMO-009")\n@pytest.mark.case(  # why\n    "DEMO-001"\n)\n'
                 'def test_mine(): pass\n')
    assert list(review.case_markers('demo', tmp_path)) == ['DEMO-001']
    path = review.merge('demo', root=tmp_path)['path']
    with path.open('a', encoding='utf-8') as handle:
        handle.write('\n## CASE DEMO-002: x\nstatus: approved\nexpect visible text=a | QA\n')
    write(mine, 'def broken(:\n')
    with pytest.raises(SetupError, match='(?s)could not collect.*test_mine'):
        export.run('demo', root=tmp_path)
    assert not (tmp_path / 'apps/demo/tests/test_demo_002.py').exists()


def test_escaped_forms_of_a_value_are_masked_in_errors(tmp_path):
    secret = 'pa"ss\\wd\'x\u00e9'
    data = {'pass': secret}
    for form in (secret, json.dumps(secret), json.dumps(secret, ensure_ascii=False), repr(secret),
                 repr(json.dumps(secret))):
        masked = steps.redact_error(f'selector {form} failed', data)
        assert '{pass}' in masked and 'wd' not in masked, (form, masked)

    class Broken(Driver):
        def back(self):
            raise KeyError(f'new UiSelector().text({json.dumps(secret)})')

    app = steps.Steps(Broken({}), Run('fixture-replay', tmp_path / 'run'), 'test_x', 'p', data)
    with pytest.raises(KeyError) as raised:
        app.back()
    assert 'wd' not in str(raised.value) and '{pass}' in str(raised.value)


def test_run_reference_is_verbatim_or_absent(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    write(tmp_path / 'apps/demo/data.txt', 'pin=2030\n')
    run_id = '20300101T000000Z-exploratory'
    path = review.merge('demo', discovery(tmp_path), root=tmp_path)['path']
    assert f'source run: {run_id} (steps 3, 4)' in path.read_text(encoding='utf-8')
    approve(path)
    confirm(path)
    write(tmp_path / 'apps/demo/rules/r.txt', 'RULE LOGIN-01 build=1.0: opens\n')
    write(tmp_path / 'evidence/runs' / run_id / 'discovery.json', json.dumps({'build': '1.0 (1)'}))
    monkeypatch.setattr(apk, 'inspect', lambda p: pytest.fail('the build comes from the source run'))
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    assert f"origin(run='{run_id}'" in (tmp_path / 'apps/demo/tests/test_demo_001.py').read_text(encoding='utf-8')

    other = discovery(tmp_path, run='not-a-run-id')
    assert review.merge('demo', other, root=tmp_path)['added'] == ['DEMO-002']  # no source run: not the same proposal
    assert review.parse(path)['cases'][1]['source'] is None and 'not-a-run-id' not in path.read_text(encoding='utf-8')
    assert review.merge('demo', other, root=tmp_path)['already_present'] == 1
    path.write_text(path.read_text(encoding='utf-8').replace(run_id, '../../x'), encoding='utf-8')
    parsed = review.parse(path)
    assert parsed['errors'] == [] and parsed['cases'][0]['source'] is None


def test_case_ids_from_generated_and_dynamic_marks(tmp_path):
    write(tmp_path / 'apps/demo/tests/test_mine.py',
          'import pytest\nPREFIX = "DEMO"\n@pytest.mark.case(f"{PREFIX}-007")\ndef test_mine(): pass\n')
    assert list(review.case_markers('demo', tmp_path, strict=True)) == ['DEMO-007']


def test_build_line_decides_which_scoped_rule_applies(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    monkeypatch.setattr(apk, 'inspect', lambda p: pytest.fail('the APK never decides rule applicability'))
    path = review.merge('demo', discovery(tmp_path), root=tmp_path)['path']
    assert 'build: 1.0 (1)' in path.read_text(encoding='utf-8') and review.parse(path)['cases'][0]['build'] == '1.0 (1)'
    approve(path)
    confirm(path)
    stored = tmp_path / 'apps/demo/rules/r.txt'
    write(stored, 'RULE LOGIN-01 build=1.0: opens\n')
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    write(stored, 'RULE LOGIN-01 build=2.0: opens\n')
    assert 'not an applicable' in export.run('demo', root=tmp_path)[0]['reason']

    text = path.read_text(encoding='utf-8').replace('build: 1.0 (1)\n', '')  # an old or hand-written block
    path.write_text(text, encoding='utf-8')
    result = export.run('demo', root=tmp_path)[0]
    assert result['outcome'] == 'skipped'
    assert result['reason'].startswith('cannot tell which build rule LOGIN-01 applies to: add a build: line or use QA')
    write(tmp_path / 'evidence/runs/20300101T000000Z-exploratory/discovery.json', '{"build": "2.0 (3)"}')
    generated = tmp_path / 'apps/demo/tests/test_demo_001.py'
    assert "rule_build='1.0'" in generated.read_text(encoding='utf-8')
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    assert "rule_build='2.0'" in generated.read_text(encoding='utf-8')
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'unchanged'
    write(stored, 'RULE LOGIN-01: opens\n')
    (tmp_path / 'evidence/runs/20300101T000000Z-exploratory/discovery.json').unlink()
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    assert 'rule_build=' not in generated.read_text(encoding='utf-8')
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'unchanged'


@pytest.mark.parametrize('stored', [
    'RULE LOGIN-01 topic=t: a\nRULE OTHER topic=t build=2.0: b\n',
    'RULE LOGIN-01: a\nRULE LOGIN-01 build=2.0: b\n',
])
def test_unknown_build_skips_a_rule_sharing_id_or_topic_with_a_scoped_one(tmp_path, monkeypatch, stored):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', root=tmp_path)['path']
    with path.open('a', encoding='utf-8') as handle:
        handle.write('\n## CASE DEMO-001: x\nstatus: approved\nexpect visible text=a | rule LOGIN-01\n')
    write(tmp_path / 'apps/demo/rules/r.txt', stored)
    result = export.run('demo', root=tmp_path)[0]
    assert result['outcome'] == 'skipped'
    assert result['reason'] == 'cannot tell which build rule LOGIN-01 applies to: add a build: line or use QA'


@pytest.mark.parametrize('other', ['status: rejected\nexpect visible text=a | QA',
                                   'status: pending\nexpect visible text=a | QA',
                                   'status: approved\nexpect visible text=a | PENDING',
                                   'status: approved\nexpect visible text=a | QA\nquestion: which?'])
def test_an_ineligible_case_never_blocks_a_shared_file_name(tmp_path, monkeypatch, other):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', root=tmp_path)['path']
    with path.open('a', encoding='utf-8') as handle:
        handle.write(f'\n## CASE DEMO-003: x\nstatus: approved\nexpect visible text=a | QA\n'
                     f'\n## CASE DEMO_003: y\n{other}\n')
    assert [r['outcome'] for r in export.run('demo', root=tmp_path)] == ['exported', 'skipped']


def test_cases_sharing_an_output_file_are_all_skipped(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    path = review.merge('demo', root=tmp_path)['path']
    with path.open('a', encoding='utf-8') as handle:
        for case_id, status in (('DEMO-003', 'approved'), ('DEMO_003', 'approved'), ('DEMO-004', 'approved')):
            handle.write(f'\n## CASE {case_id}: x\nstatus: {status}\nexpect visible text=a | QA\n')
    results = {r['case']: r for r in export.run('demo', root=tmp_path)}
    for case_id in ('DEMO-003', 'DEMO_003'):
        assert results[case_id]['outcome'] == 'skipped'
        assert 'DEMO-003 and DEMO_003' in results[case_id]['reason']
    assert results['DEMO-004']['outcome'] == 'exported'
    assert not (tmp_path / 'apps/demo/tests/test_demo_003.py').exists()


def test_data_file(tmp_path):
    path = write(tmp_path / 'data.txt', '# demo\nuser=a=b\n\npin=1234\n')
    assert steps.load_data(path) == {'user': 'a=b', 'pin': '1234'}
    assert steps.load_data(tmp_path / 'none') == {}
    with pytest.raises(SetupError, match='data.txt:1'):
        steps.load_data(write(path, 'no separator\n'))


def test_targeted_export_preserves_other_tests_and_suite(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    app = tmp_path / 'apps/demo'
    first = '## CASE DEMO-001: first\nstatus: approved\nexpect visible text=First | QA\n'
    second = '## CASE DEMO-002: second\nstatus: approved\npersona: diligent\nstep: swipe left\nstep: swipe right\nexpect visible text=Second | QA\n'
    path = write(app / 'review.md', first)
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    original = app / 'tests/test_demo_001.py'
    snapshot = original.read_bytes()
    write(path, first.replace('First', 'Changed') + '\n' + second)
    result, = export.run('demo', root=tmp_path, case_id='DEMO-002')
    assert result['case'] == 'DEMO-002' and result['outcome'] == 'exported'
    assert original.read_bytes() == snapshot
    generated = (app / 'tests/test_demo_002.py').read_text(encoding='utf-8')
    assert "@pytest.mark.persona('diligent')" in generated
    assert "app.swipe('left')" in generated and "app.swipe('right')" in generated
    suites = json.loads((app / 'app.json').read_text(encoding='utf-8'))['suites']
    assert suites['qa'] == ['apps/demo/tests/test_demo_001.py', 'apps/demo/tests/test_demo_002.py']
    with pytest.raises(SetupError, match='Unknown review case'):
        export.run('demo', root=tmp_path, case_id='DEMO-099')


def test_batch_export_preserves_unselected_tests(tmp_path, monkeypatch):
    profile(tmp_path, monkeypatch=monkeypatch)
    app = tmp_path / 'apps/demo'
    first = '## CASE DEMO-001: first\nstatus: approved\nexpect visible text=First | QA\n'
    path = write(app / 'review.md', first)
    assert export.run('demo', root=tmp_path)[0]['outcome'] == 'exported'
    original = app / 'tests/test_demo_001.py'
    snapshot = original.read_bytes()
    cases = ('DEMO-002', 'DEMO-003')
    write(path, first.replace('First', 'Changed') + ''.join(
        f'\n## CASE {case}: next\nstatus: approved\npersona: diligent\nexpect visible text=Menu | QA\n'
        for case in cases))

    results = export.run('demo', root=tmp_path, case_ids=cases)

    assert [(row['case'], row['outcome']) for row in results] == [(case, 'exported') for case in cases]
    assert original.read_bytes() == snapshot
    assert json.loads((app / 'app.json').read_text(encoding='utf-8'))['suites']['qa'] == [
        'apps/demo/tests/test_demo_001.py',
        'apps/demo/tests/test_demo_002.py',
        'apps/demo/tests/test_demo_003.py',
    ]
