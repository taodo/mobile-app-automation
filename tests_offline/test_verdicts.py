"""Offline: one verdict per case across pytest phases, crash classification, assertion records and exit codes.
FIXTURE device throughout (see phase_harness.py); the BANK history check uses copies of real runs when present."""
import importlib.util
import json
import shutil
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from selenium.common.exceptions import TimeoutException, WebDriverException

from apps.banking import screens
from mda.config import ROOT
from mda.evidence import Run
from mda.verdict import classify, own_crash

spec = importlib.util.spec_from_file_location('learn_verdicts', ROOT / 'scripts' / 'learn.py')
learn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn)

PACKAGES = {'banking': ('com.example.mikebanks.bankscorpfinancial', 'bank', 'apps.banking.screens'),
            'saucelabs': ('com.saucelabs.mydemoapp.android', 'app', 'apps.saucelabs.pages')}


def crash_text(package):
    return (f'E AndroidRuntime: FATAL EXCEPTION: main\nE AndroidRuntime: Process: {package}, PID: 1\n'
            'E AndroidRuntime: java.lang.IllegalStateException: boom\n')


TEMPLATE = '''
from pathlib import Path
import pytest
from selenium.common.exceptions import TimeoutException, WebDriverException
from {module} import ProductFailure

WORK = Path(r"{work}")

def crash(package="{package}"):
    (WORK / "crash-buffer.txt").write_text({crash!r}.replace("{package}", package), encoding="utf-8")

def broken():
    raise RuntimeError("teardown broke")

@pytest.fixture
def bad_teardown({fixture}):
    yield
    broken()

@pytest.fixture
def bad_setup({fixture}):
    raise TimeoutException("setup wait")

@pytest.fixture
def crashed_setup({fixture}):
    crash()
    raise TimeoutException("setup wait")

@pytest.fixture
def stale({fixture}):
    pass

def test_pass({fixture}): pass
def test_pass_bad_teardown(bad_teardown): pass
def test_product({fixture}): raise ProductFailure("total is wrong")
def test_product_bad_teardown(bad_teardown): raise ProductFailure("total is wrong")
def test_error_bad_teardown(bad_teardown): raise RuntimeError("driver")
def test_setup_error(bad_setup): pass
def test_setup_crash(crashed_setup): pass
def test_wait_crash({fixture}):
    crash()
    raise TimeoutException("list never showed")
def test_wait_timeout({fixture}): raise TimeoutException("locator")
def test_appium_error_with_crash({fixture}):
    crash()
    raise WebDriverException("session died")
def test_other_package_crash({fixture}):
    crash("com.other.app")
    raise TimeoutException("locator")
def test_skip({fixture}): pytest.skip("no")
def test_wait_after_earlier_crash({fixture}): raise TimeoutException("locator")
'''

EXPECTED = {
    'test_pass': 'PASS', 'test_pass_bad_teardown': 'ERROR_INCONCLUSIVE', 'test_product': 'FAIL_PRODUCT',
    'test_product_bad_teardown': 'FAIL_PRODUCT', 'test_error_bad_teardown': 'ERROR_INCONCLUSIVE',
    'test_setup_error': 'ERROR_INCONCLUSIVE', 'test_setup_crash': 'FAIL_PRODUCT', 'test_wait_crash': 'FAIL_PRODUCT',
    'test_wait_timeout': 'ERROR_INCONCLUSIVE', 'test_appium_error_with_crash': 'ERROR_INCONCLUSIVE',
    'test_other_package_crash': 'ERROR_INCONCLUSIVE', 'test_skip': 'SKIPPED',
    'test_wait_after_earlier_crash': 'ERROR_INCONCLUSIVE',
}


def exit_code(pytest_exit, summary):
    script = ROOT / 'scripts' / 'exit_code.ps1'
    proc = subprocess.run(['powershell', '-NoProfile', '-Command',
                           f". '{script}'; Get-MdaExitCode {pytest_exit} '{summary}' '{sys.executable}'"],
                          capture_output=True, text=True, timeout=60, check=True)
    return int(proc.stdout.strip())


def run_harness(app, work, source=None, keyword=None):
    package, fixture, module = PACKAGES[app]
    text = TEMPLATE.format(module=module, work=work, package=package, fixture=fixture, crash=crash_text('{package}')
                           .replace('{package}', package))
    if keyword:  # keep the helpers and one test only
        head, _, body = text.partition('def test_pass(')
        blocks = ('def test_pass(' + body).split('\ndef test_')
        text = head + ''.join('\ndef test_' + b.removeprefix('def test_') for b in blocks
                              if b.removeprefix('def test_').startswith(keyword.removeprefix('test_') + '('))
    work.mkdir(parents=True, exist_ok=True)
    (work / 'test_phases.py').write_text(source or text, encoding='utf-8')
    (work / 'pytest.ini').write_text('[pytest]\nmarkers =\n    origin: x\n    case: x\n', encoding='utf-8')
    proc = subprocess.run([sys.executable, str(ROOT / 'tests_offline' / 'phase_harness.py'), app, str(work)],
                          cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    summary = work / 'run' / 'summary.json'
    assert summary.exists(), proc.stdout + proc.stderr
    return proc.returncode, json.loads(summary.read_text(encoding='utf-8')), summary


@pytest.mark.parametrize('app', list(PACKAGES))
def test_one_primary_verdict_per_case_across_phases(app, tmp_path):
    code, rows, summary = run_harness(app, tmp_path)
    assert [r['test'] for r in rows] == list(EXPECTED), 'one row per test, no duplicates'
    by_name = {r['test']: r for r in rows}
    assert {n: r['status'] for n, r in by_name.items()} == EXPECTED
    assert by_name['test_product_bad_teardown']['message'] == 'total is wrong'
    assert by_name['test_product_bad_teardown']['teardown_error'] == 'teardown broke'
    assert by_name['test_error_bad_teardown']['message'] == 'driver'
    assert by_name['test_pass_bad_teardown']['call_status'] == 'PASS'
    logs = sorted(p.name for p in (tmp_path / 'run').glob('crash-*.log'))
    assert logs == ['crash-test_appium_error_with_crash.log',  # evidence only, still inconclusive
                    'crash-test_setup_crash.log', 'crash-test_wait_crash.log']
    assert code == 1 and exit_code(code, summary) == 2  # errors outrank the product failures beside them


@pytest.mark.parametrize('app', list(PACKAGES))
@pytest.mark.parametrize('name, expected', [('test_pass', 0), ('test_pass_bad_teardown', 2),
                                            ('test_product_bad_teardown', 2), ('test_setup_error', 2),
                                            ('test_setup_crash', 1)])
def test_runner_exit_code_for_one_case(app, name, expected, tmp_path):
    code, rows, summary = run_harness(app, tmp_path, keyword=name)
    assert [r['test'] for r in rows] == [name]
    assert exit_code(code, summary) == expected


def test_teardown_failure_beside_a_passing_case_is_not_exit_0(tmp_path):
    source = ('import pytest\n@pytest.fixture\ndef bad(bank):\n    yield\n    raise RuntimeError("x")\n'
              'def test_a(bank): pass\ndef test_b(bad): pass\n')
    code, rows, summary = run_harness('banking', tmp_path, source=source)
    assert [r['status'] for r in rows] == ['PASS', 'ERROR_INCONCLUSIVE'] and exit_code(code, summary) == 2


@pytest.mark.parametrize('pytest_exit', [0, 1, 2, 3, 5])
def test_exit_code_without_summary(pytest_exit, tmp_path):
    assert exit_code(pytest_exit, tmp_path / 'none.json') == 2  # nothing is verified without a summary


def test_crash_needs_the_expected_package_and_a_wait():
    package = PACKAGES['banking'][0]
    assert own_crash(crash_text(package), package) and not own_crash(crash_text(package + '2'), package)
    assert own_crash(f'>>> {package} <<<', package) and not own_crash('', package)
    crashed = lambda: 'crash'
    assert classify('call', TimeoutException(), AssertionError, crashed) == 'FAIL_PRODUCT'
    assert classify('call', TimeoutException(), AssertionError, lambda: '') == 'ERROR_INCONCLUSIVE'
    assert classify('call', WebDriverException(), AssertionError, crashed) == 'ERROR_INCONCLUSIVE'
    assert classify('teardown', TimeoutException(), AssertionError, crashed) == 'ERROR_INCONCLUSIVE'
    assert classify('setup', AssertionError(), AssertionError, lambda: '') == 'ERROR_INCONCLUSIVE'


class FakeDriver:
    page_source = '<hierarchy/>'

    def get_screenshot_as_png(self):
        return b'png'


def banking_failure(tmp_path, run_id, actual, expected):
    """A failed BankingScreen.check as the learner sees it."""
    run = Run(run_id, tmp_path / run_id)
    with pytest.raises(screens.ProductFailure):
        screens.BankingScreen(FakeDriver(), run, 't').check('posts once', actual, expected)
    step = json.loads((run.dir / 'steps.jsonl').read_text(encoding='utf-8'))
    return run, step, {'dir': run.dir, 'steps': [step], 'meta': {}}


def test_banking_check_is_recorded_and_read_as_an_assertion(tmp_path):
    expected, actual = {'balance': str(Decimal('82.75'))}, {'balance': '45.50'}
    run, step, loaded = banking_failure(tmp_path, 'new', actual, expected)
    assert (step['action'], step['check'], step['result'], step['test']) == ('check', 'posts once', 'FAIL', 't')
    assert (step['expected'], step['actual']) == (expected, actual)
    assert step['evidence'][0].endswith('posts-once.png')
    new = learn.signature(loaded, {'test': 't'})
    old = learn.signature({**loaded, 'steps': [{**step, 'action': 'posts once'}]}, {'test': 't'})
    assert new['kind'] == 'assertion' and new['id'] == old['id']


def test_history_timestamps_do_not_change_the_identity(tmp_path):
    ids = set()
    for name, time in (('a', '2026/12/14 - 08:02 AM'), ('b', '2026/12/15 - 11:59 PM')):
        _, _, loaded = banking_failure(tmp_path, name, {'timestamp': time, 'rows': 2}, {'rows': 1})
        ids.add(learn.signature(loaded, {'test': 't'})['id'])
    assert len(ids) == 1


REAL_BANK_003 = sorted((ROOT / 'tests_offline' / 'fixtures' / 'runs').glob('20261214T*-replay'))
BANK_003 = 'test_confirming_completed_transfer_again_does_not_double_post'


def failed_bank_003(folder):
    path = folder / 'summary.json'
    return path.exists() and any(r['test'] == BANK_003 and r['status'] == 'FAIL_PRODUCT'
                                 for r in json.loads(path.read_text(encoding='utf-8')))


def test_real_bank_003_repeats_across_old_and_new_records(tmp_path):
    """REAL runs, copied. The newest copy is rewritten to the new record shape, the originals are not touched."""
    sources = [p for p in REAL_BANK_003 if failed_bank_003(p)]
    assert len(sources) >= 2, 'tracked BANK-003 fixtures are missing'
    for source in sources:
        shutil.copytree(source, tmp_path / 'runs' / source.name, ignore=shutil.ignore_patterns('*.png', '*.xml', '*.log'))
    newest = tmp_path / 'runs' / sources[-1].name
    steps = [json.loads(line) for line in (newest / 'steps.jsonl').read_text(encoding='utf-8').splitlines()]
    for step in steps:
        if step.get('check'):
            step['action'] = 'check'
    (newest / 'steps.jsonl').write_text(''.join(json.dumps(s) + '\n' for s in steps), encoding='utf-8')
    learn.analyse(newest, tmp_path / 'runs', tmp_path / 'out')
    result = json.loads((tmp_path / 'out' / 'evidence' / 'reports' / 'banking' / f'analysis-{newest.name}.json')
                        .read_text(encoding='utf-8'))
    case = next(c for c in result['cases'] if c['test'] == BANK_003)
    assert case['comparison'] == 'repeated_failure' and case['signature'].startswith('assertion: one completed draft')
    knowledge = json.loads((tmp_path / 'out' / 'memory' / 'banking' / 'knowledge.json').read_text(encoding='utf-8'))
    failures = [f for b in knowledge['builds'].values() for f in b['failures'].values() if f['test'] == BANK_003]
    assert [(f['kind'], len(f['runs'])) for f in failures] == [('assertion', len(sources))]
