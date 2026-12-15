"""Offline: app config, suite/case selection, APK rules (fake device) and Hermes under a partial run.
Everything invented here is a FIXTURE; no emulator, Appium or network."""
import importlib.util
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from mda import apk, catalog
from mda.config import ROOT, SetupError, load

SAUCE_IDS = [f'SAUCE-00{n}' for n in range(1, 6)]


def cli(*args):
    return subprocess.run([sys.executable, '-m', 'mda.catalog', *args], cwd=ROOT, capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=180)


def run_folders():
    return sorted(p.name for p in (ROOT / 'evidence' / 'runs').glob('*'))


# ---------- config and selection on the real test files ----------
def test_defaults_are_exactly_the_original_cases():
    before = run_folders()
    sauce = json.loads(cli('--app=saucelabs').stdout)
    bank = json.loads(cli('--app=banking').stdout)
    assert (sauce['suite'], sauce['case_ids']) == ('purchase', SAUCE_IDS)
    assert (bank['suite'], bank['case_ids']) == ('transfer', ['BANK-001', 'BANK-002'])
    assert [n.split('::')[1] for n in bank['nodeids']] == [
        'test_transfer_updates_both_balances_and_histories',
        'test_leaving_unconfirmed_transfer_preserves_balances_and_histories']
    assert run_folders() == before


def test_one_parameter_is_selected_exactly():
    plan = json.loads(cli('--app=saucelabs', '--case=SAUCE-005').stdout)
    assert plan['nodeids'] == ['tests/test_purchase.py::test_listed_product_opens_without_crash[7th-position]']


@pytest.mark.parametrize('args', [
    ['--app=nope'], ['--app=banking', '--suite=nope'], ['--app=banking', '--suite='],
    ['--app=banking', '--case=BANK-999'], ['--app=banking', '--case=bank-001'], ['--app=banking', '--case=SAUCE-001'],
    ['--app=banking', '--case=BANK-001', '--filter=transfer'], ['--app=saucelabs', '--filter=no_such_test'],
    ['--app=saucelabs', '--filter=and and'], ['--app=saucelabs', '--list-suites', '--case=SAUCE-001'],
])
def test_bad_selection_exits_2_and_creates_nothing(args):
    before = run_folders()
    proc = cli(*args)
    assert proc.returncode == 2 and 'SELECTION ERROR' in proc.stderr, proc.stdout + proc.stderr
    assert not proc.stdout.strip()
    assert run_folders() == before


def test_filter_narrows_the_selected_suite():
    plan = json.loads(cli('--app=saucelabs', '--filter=cart and not bolt').stdout)
    assert plan['case_ids'] == ['SAUCE-001', 'SAUCE-002']


# ---------- selection rules on a FIXTURE app ----------
CONFIG = {'app_id': 'demo', 'default_suite': 'smoke', 'suites': {'smoke': ['a.py'], 'edge': ['b.py'], 'empty': []}}


def case(file, name, ident):
    return {'nodeid': f'{file}::{name}', 'file': file, 'test': name, 'case': ident}


CASES = [case('b.py', 'test_z', 'D-3'), case('a.py', 'test_x', 'D-1'), case('a.py', 'test_y', 'D-2')]


def test_order_follows_suite_registration_and_case_searches_every_suite():
    rows = catalog.registry(CONFIG, CASES)
    assert [r['case'] for r in rows] == ['D-1', 'D-2', 'D-3']
    assert [r['case'] for r in catalog.choose(CONFIG, rows)[1]] == ['D-1', 'D-2']
    assert catalog.choose(CONFIG, rows, case='D-3')[1][0]['test'] == 'test_z'


@pytest.mark.parametrize('kwargs, message', [
    ({'suite': 'empty'}, 'no test cases'), ({'suite': 'all'}, 'no test cases'),
    ({'suite': 'edge', 'case': 'D-1'}, 'not in suite'), ({'keyword': ' '}, 'empty'),
])
def test_incompatible_or_empty_selection(kwargs, message):
    with pytest.raises(SetupError, match=message):
        catalog.choose(CONFIG, catalog.registry(CONFIG, CASES), **kwargs)


@pytest.mark.parametrize('cases, message', [
    ([case('a.py', 'test_x', None)], 'exactly one'),
    ([case('a.py', 'test_x', 'D-1'), case('b.py', 'test_z', 'D-1')], 'Duplicate'),
])
def test_missing_or_duplicate_case_id(cases, message):
    with pytest.raises(SetupError, match=message):
        catalog.registry(CONFIG, cases)


def test_registered_file_without_tests_is_not_silently_dropped(tmp_path):
    (tmp_path / 'apps' / 'demo').mkdir(parents=True)
    config = {'app_id': 'demo', 'package': 'p', 'activity': 'a', 'apk': 'x', 'apk_sha256': 'x', 'appium_port': 1,
              'tests': '.', 'default_suite': 'smoke', 'suites': {'smoke': ['a.py'], 'later': ['missing.py']}}
    (tmp_path / 'apps' / 'demo' / 'app.json').write_text(json.dumps(config), encoding='utf-8')
    (tmp_path / 'a.py').write_text("import pytest\n@pytest.mark.case('D-1')\ndef test_a():\n    pass\n", encoding='utf-8')
    proc = subprocess.run([sys.executable, '-c',
                           'import sys; from pathlib import Path; from mda import catalog; r = Path(sys.argv[1]);'
                           "print(catalog.plan('demo', root=r)['case_ids']); catalog.plan('demo', 'all', root=r)",
                           str(tmp_path)], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert proc.stdout.strip() == "['D-1']" and "Suite 'later' of demo has no test cases" in proc.stderr, proc.stderr


# ---------- APK rules with a fake device ----------
BANK = load('banking')


class Device:
    """FIXTURE adb: one package, records every command that changes something."""

    def __init__(self, installed=None, fail_install=False, api='33'):
        self.installed, self.fail_install, self.api, self.writes = installed, fail_install, api, []

    def __call__(self, *args):
        if args[:2] == ('shell', 'getprop'):
            return self.api
        if args[:2] == ('shell', 'dumpsys'):
            return f"  versionCode={self.installed[1]} minSdk=19\n  versionName={self.installed[0]}\n" \
                if self.installed else ''
        if args[:3] == ('shell', 'pm', 'path'):
            return 'package:/data/app/x/base.apk\n'
        if args[:2] == ('shell', 'sha256sum'):
            return f'{self.installed[2]}  /data/app/x/base.apk\n'
        assert args[0] == 'uninstall', args
        self.writes.append(args)
        self.installed = None
        return 'Success'

    def run(self, *args):
        self.writes.append(args)
        if self.fail_install:
            return 1, '', 'Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE]'
        self.installed = self.next
        return 0, 'Success\n', ''


@pytest.fixture
def fake_apk(monkeypatch):
    def use(device, name='1.1', code='2', package=BANK['package'], sha='b' * 64):
        found = {'package': package, 'version_name': name, 'version_code': code, 'min_sdk': 19, 'sha256': sha,
                 'path': 'new.apk'}
        monkeypatch.setattr(apk, 'inspect', lambda path: dict(found))
        device.next = (name, code, sha)
        return device
    return use


def test_explicit_apk_is_reported_as_itself(fake_apk):
    device = fake_apk(Device(('1.0', '1', 'a' * 64)))
    result = apk.install(BANK, device, 'new.apk', 'upgrade')
    assert (result['build'], result['sha256'], result['previous_build']) == ('1.1 (2)', 'b' * 64, '1.0 (1)')
    assert device.writes == [('install', '-r', 'new.apk')]


def test_wrong_package_and_unpinned_default_change_nothing(fake_apk):
    device = fake_apk(Device(('1.0', '1', 'a' * 64)), package='com.other')
    with pytest.raises(SetupError, match='Wrong APK'):
        apk.install(BANK, device, 'new.apk', 'fresh')
    fake_apk(device)
    with pytest.raises(SetupError, match='pinned'):
        apk.install(BANK, device, None, 'fresh')
    assert device.writes == []


@pytest.mark.parametrize('installed, code, message', [(None, '2', 'Nothing to upgrade'),
                                                      (('1.0', '1', 'a' * 64), '1', 'Not an upgrade')])
def test_upgrade_needs_an_older_installed_build(fake_apk, installed, code, message):
    device = fake_apk(Device(installed), code=code)
    with pytest.raises(SetupError, match=message):
        apk.install(BANK, device, 'new.apk', 'upgrade')
    assert device.writes == []


@pytest.mark.parametrize('mode', ['default', 'upgrade'])
def test_failed_install_never_uninstalls(fake_apk, mode):
    device = fake_apk(Device(('1.0', '1', 'a' * 64), fail_install=True))
    with pytest.raises(SetupError, match='Nothing was uninstalled'):
        apk.install(BANK, device, 'new.apk', mode)
    assert [w[0] for w in device.writes] == ['install']


def test_fresh_uninstalls_only_the_selected_package(fake_apk):
    device = fake_apk(Device(('1.0', '1', 'a' * 64)))
    apk.install(BANK, device, 'new.apk', 'fresh')
    assert device.writes == [('uninstall', BANK['package']), ('install', '-r', 'new.apk')]


def test_readback_mismatch_is_a_setup_error(fake_apk):
    device = fake_apk(Device())
    device.next = ('1.0', '1', 'a' * 64)
    with pytest.raises(SetupError, match='Installed version_name'):
        apk.install(BANK, device, 'new.apk')


def test_not_an_apk(tmp_path):
    text = tmp_path / 'x.apk'
    text.write_text('hello')
    with zipfile.ZipFile(tmp_path / 'y.apk', 'w') as archive:
        archive.writestr('readme', 'x')
    for path, message in ((tmp_path / 'none.apk', 'not found'), (text, 'Not an APK'), (tmp_path / 'y.apk', 'Not an APK')):
        with pytest.raises(SetupError, match=message):
            apk.inspect(path)


def test_parse_badging():
    out = "package: name='a.b' versionCode='7' versionName='1.2' platformBuildVersionName='13'\nsdkVersion:'21'\n"
    assert apk.parse_badging(out) == {'package': 'a.b', 'version_code': '7', 'version_name': '1.2', 'min_sdk': 21}


# ---------- Hermes under a partial run ----------
spec = importlib.util.spec_from_file_location('learn_subset', ROOT / 'scripts' / 'learn.py')
learn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(learn)

FAIL = ('FAIL_PRODUCT', 'boom')
PASS = ('PASS', None)


def fixture_run(runs, hour, results, selected=None):
    run_id = f'20300101T{hour:02d}00000000000Z-replay'
    folder = runs / run_id
    folder.mkdir(parents=True)
    meta = {'run_id': run_id, 'app_id': 'banking', 'kind': 'replay', 'build': '1.0 (1)', 'apk_sha256': 'x',
            'started_at': f'2030-01-01T{hour:02d}:00:00+00:00', 'model_calls': 0}
    if selected is not None:
        meta.update(selected_tests=selected, selected_case_ids=[f'ID-{n}' for n in selected],
                    executed_case_ids=[f'ID-{n}' for n in results])
    (folder / 'run.json').write_text(json.dumps(meta), encoding='utf-8')
    (folder / 'summary.json').write_text(json.dumps(
        [{'test': t, 'status': s, 'message': m, **({'case': f'ID-{t}'} if selected is not None else {})}
         for t, (s, m) in results.items()]), encoding='utf-8')
    return folder


def analyse(folder, out):
    learn.analyse(folder, folder.parent, out)
    path = out / 'evidence' / 'reports' / 'banking' / f'analysis-{folder.name}.json'
    result = json.loads(path.read_text(encoding='utf-8'))
    return result, {c['test']: c for c in result['cases']}


def test_partial_run_says_nothing_about_unselected_tests(tmp_path):
    runs, out = tmp_path / 'runs', tmp_path / 'out'
    full = fixture_run(runs, 1, {'t_a': PASS, 't_b': FAIL})
    part = fixture_run(runs, 2, {'t_a': PASS}, selected=['t_a'])
    result, cases = analyse(part, out)
    assert list(cases) == ['t_a'] and result['totals'] == {'still_passing': 1}
    assert result['selection']['not_selected_tests'] == ['t_b']
    assert result['selection']['executed_case_ids'] == ['ID-t_a']
    later = fixture_run(runs, 3, {'t_a': PASS, 't_b': FAIL}, selected=['t_a', 't_b'])
    _, cases = analyse(later, out)
    assert cases['t_b']['comparison'] == 'repeated_failure'
    assert cases['t_b']['previous_run_id'] == full.name  # skips the partial run


def test_selected_but_not_executed_is_still_missing(tmp_path):
    runs = tmp_path / 'runs'
    fixture_run(runs, 1, {'t_a': PASS, 't_b': PASS})
    part = fixture_run(runs, 2, {'t_a': PASS}, selected=['t_a', 't_b'])
    _, cases = analyse(part, tmp_path / 'out')
    assert cases['t_b']['comparison'] == 'missing_result'
