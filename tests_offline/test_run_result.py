"""Offline: runner exit code, final result line and upgrade warning; upgrade check keeps data between seed and verify.

run_tests.ps1, exit_code.ps1, summary_check.py and learn.py are the real files, copied to a temporary workspace. The emulator, Appium,
APK checks and pytest there are stubs, so no device is ever touched.
"""
import importlib.util
import json
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

from mda import apk
from mda.config import ROOT, load

STUBS = {
    'scripts/env.ps1': "$Root = Split-Path $PSScriptRoot\n$env:ANDROID_HOME = \"$Root\\sdk\"\n",
    # With appium.gone present: a child that claims to run but is gone when stopped (no such process id).
    'scripts/appium.ps1': 'function Stop-MdaApps {}\nfunction Start-MdaAppium {\n'
                          '    if (Test-Path "$Root\\appium.gone") { [pscustomobject]@{HasExited=$false; Id=999999999} }\n}\n',
    'scripts/start_emulator.ps1': "param([switch]$ShowWindow)\nWrite-Host 'STUB emulator start'\n'emulator-0'\n",
    '.tools/appium/node_modules/appium/index.js': '',
    'mda/__init__.py': '',
    'mda/catalog.py': "from pathlib import Path\n"
                      "print((Path(__file__).parents[1] / 'plan.in').read_text(encoding='utf-8'))\n",
    'mda/apk.py': "import json, sys\nif sys.argv[1] == 'install':\n    print('STUB install', file=sys.stderr)\n"
                  "print(json.dumps({'version_name': '1', 'version_code': '1', 'build': '1 (1)', 'sha256': 'a',"
                  " 'path': 'x'}))\n",
    'pytest/__init__.py': '',
    # Writes the summary the test prepared and exits with the prepared code.
    'pytest/__main__.py': "import json, os, sys\nfrom pathlib import Path\nroot = Path(__file__).parents[1]\n"
                          "run = Path(os.environ['MDA_RUN_DIR'])\n"
                          "if (root / 'summary.in').exists():\n"
                          "    (run / 'summary.json').write_bytes((root / 'summary.in').read_bytes())\n"
                          "selection = json.loads((root / 'selected.in').read_text(encoding='utf-8'))\n"
                          "code = int((root / 'exit.in').read_text())\n"
                          "run_meta = dict(selection, app_id='demo', kind='replay', pytest_exit=code)\n"
                          "(run / 'run.json').write_text(json.dumps(run_meta), encoding='utf-8')\n"
                          "keys = ('MDA_AI', 'MDA_AI_PROVIDER', 'MDA_AI_MODEL', 'MDA_FAULT_LOCATOR')\n"
                          "runtime = dict(args=sys.argv[1:], env={key: os.environ.get(key) for key in keys})\n"
                          "(root / 'runtime.out').write_text(json.dumps(runtime), encoding='utf-8')\n"
                          "sys.exit(code)\n",
}


@pytest.fixture(scope='module')
def workspace(tmp_path_factory):
    root = tmp_path_factory.mktemp('runner')
    venv.create(root / '.venv', with_pip=False)
    for name, text in STUBS.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding='utf-8')
    for name in ('run_tests.ps1', 'exit_code.ps1', 'learn.py', 'summary_check.py', 'pytest_main.py'):
        shutil.copy(ROOT / 'scripts' / name, root / 'scripts' / name)
    for app in ('demo', 'keeps'):
        (root / 'apps' / app).mkdir(parents=True)
        (root / 'apps' / app / 'app.json').write_text('{"package": "p", "appium_port": 1}', encoding='utf-8')
    (root / 'apps' / 'keeps' / 'upgrade.py').write_text('', encoding='utf-8')
    return root


def write_selection(root, cases, selected=None):
    test_names, case_ids = zip(*cases)
    plan = {'suite': 's', 'case_ids': case_ids, 'nodeids': ['t.py']}
    if selected is None:
        selected = {'selected_tests': test_names, 'selected_case_ids': case_ids}
    (root / 'plan.in').write_text(json.dumps(plan), encoding='utf-8')
    (root / 'selected.in').write_text(json.dumps(selected), encoding='utf-8')


def run(root, pytest_exit, summary, *args, app='demo', cases=None, selected=None):
    """summary: list of statuses, raw text, or None for no summary.json."""
    if isinstance(summary, list):
        cases = [(f't{i}', f'C-{i + 1}') for i in range(max(1, len(summary)))]
        summary = json.dumps([{'test': test, 'case': case, 'status': status}
                              for (test, case), status in zip(cases, summary)])
    write_selection(root, cases or [('t', 'C-1')], selected)
    (root / 'exit.in').write_text(str(pytest_exit))
    (root / 'summary.in').unlink(missing_ok=True)
    if summary is not None:
        (root / 'summary.in').write_text(summary, encoding='utf-8')
    proc = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                           str(root / 'scripts' / 'run_tests.ps1'), '-App', app, *args],
                          cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', timeout=120)
    return proc.returncode, proc.stdout


VERDICTS = {0: 'RESULT: PASS (exit 0)', 1: 'RESULT: FAIL (exit 1)', 2: 'RESULT: NOT VERIFIED (exit 2)'}

CASES = {
    'all_pass': (0, ['PASS', 'PASS'], 0),
    'pass_with_skipped': (0, ['PASS', 'SKIPPED'], 0),
    'product_failure': (1, ['FAIL_PRODUCT'], 1),
    'product_failure_with_pytest_0': (0, ['PASS', 'FAIL_PRODUCT'], 1),
    'all_skipped': (0, ['SKIPPED', 'SKIPPED'], 2),
    'empty_results': (0, [], 2),
    'no_tests_collected': (5, [], 2),
    'setup_failure': (1, ['ERROR_INCONCLUSIVE'], 2),
    'infrastructure_failure': (3, ['PASS'], 2),
    'missing_summary': (0, None, 2),
    'missing_summary_after_failure': (1, None, 2),
    'unparsable_summary': (0, '[{', 2),
    'empty_summary_file': (0, '', 2),
    'summary_not_a_list': (0, '{"status": "PASS"}', 2),
    'unknown_status_only': (0, ['passed', 'OK'], 2),
    'unknown_status_beside_pass': (0, ['PASS', 'OK'], 2),
    'unknown_status_beside_failure': (1, ['FAIL_PRODUCT', 'OK'], 2),
    # Reproductions of the independent verification: each of these once ended as exit 0.
    'nested_row': (0, '[[{"test":"t","status":"PASS"}]]', 2),
    'single_quotes': (0, "[{'test':'t','status':'PASS'}]", 2),
    'unquoted_keys': (0, '[{test:"t",status:"PASS"}]', 2),
    'no_test_name': (0, '[{"status":"PASS"}]', 2),
    'empty_test_name': (0, '[{"test":" ","status":"PASS"}]', 2),
    'wrong_key_case': (0, '[{"test":"t","STATUS":"PASS"}]', 2),
    'keys_differing_in_case': (0, '[{"test":"t","status":"PASS","Status":"FAIL_PRODUCT"}]', 2),
    'duplicate_key': (0, '[{"test":"t","status":"FAIL_PRODUCT","status":"PASS"}]', 2),
    'duplicate_test_name': (0, '[{"test":"t","status":"PASS"},{"test":"t","status":"SKIPPED"}]', 2),
    'not_a_json_constant': (0, '[{"test":"t","status":"PASS","message":NaN}]', 2),
    'lone_surrogate_in_test_name': (0, '[{"test":"\\ud800","status":"PASS"}]', 2),
    'lone_surrogate_in_message': (1, '[{"test":"t","status":"FAIL_PRODUCT","message":"\\udfff"}]', 2),
    'lone_surrogate_in_nested_key': (0, '[{"test":"t","status":"PASS","origin":{"\\ud800":1}}]', 2),
    'utf8_bom': (0, '\ufeff[{"test":"t","case":"C-1","status":"PASS"}]', 0),
    # Owner rule (M1 closure): any error outranks a product failure, which outranks a pass.
    'mixed_pass_and_failure': (1, ['PASS', 'FAIL_PRODUCT'], 1),
    'mixed_pass_error_pytest_1': (1, ['PASS', 'ERROR_INCONCLUSIVE'], 2),
    'mixed_pass_error_pytest_0': (0, ['PASS', 'ERROR_INCONCLUSIVE'], 2),
    'mixed_failure_and_error': (1, ['FAIL_PRODUCT', 'ERROR_INCONCLUSIVE', 'SKIPPED'], 2),
    'failure_beside_a_teardown_error': (1, '[{"test":"t","status":"FAIL_PRODUCT","teardown_error":"x"}]', 2),
    'pytest_failed_but_no_row_did': (1, ['PASS'], 2),
}


@pytest.mark.parametrize('pytest_exit, summary, expected', CASES.values(), ids=CASES)
def test_runner_exit_code_and_final_line(workspace, pytest_exit, summary, expected):
    code, out = run(workspace, pytest_exit, summary)
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert code == expected, out
    assert lines[-1].startswith(VERDICTS[expected]), out
    assert sum(ln.startswith('RESULT:') for ln in lines) == 1
    if expected:
        assert 'PASS' not in lines[-1] and 'passed' not in lines[-1]
    assert 'WARNING: -InstallMode upgrade' not in out


def test_paired_surrogate_is_a_valid_test_name(workspace):
    code, out = run(workspace, 0, '[{"test":"\\ud83d\\ude00","case":"C-1","status":"PASS"}]',
                    cases=[('\U0001f600', 'C-1')])
    assert code == 0 and final_line(out).startswith(VERDICTS[0]), out
    assert 'WARNING: -InstallMode upgrade' not in out


def test_setup_failure_before_the_tests_has_a_result_line(workspace):
    code, out = run(workspace, 0, ['PASS'], '-InstallMode', 'bogus')
    assert code == 2 and out.strip().splitlines()[-1].startswith(VERDICTS[2]), out


@pytest.mark.parametrize('app, pointer', [('keeps', 'scripts\\upgrade_check.ps1 -App keeps'),
                                          ('demo', "App 'demo' has no persistence check")])
def test_upgrade_regression_warns_before_the_device_is_touched(workspace, app, pointer):
    code, out = run(workspace, 0, ['PASS'], '-InstallMode', 'upgrade', app=app)
    assert code == 0, out
    assert 'ERASE' in out and pointer in out
    assert out.index('WARNING: -InstallMode upgrade') < out.index('STUB emulator start') < out.index('STUB install')


@pytest.mark.parametrize('summary', [[], ['SKIPPED'], None], ids=['empty', 'all_skipped', 'missing'])
def test_learner_report_of_a_run_without_verdicts_does_not_read_as_a_pass(workspace, summary):
    shutil.rmtree(workspace / 'evidence', ignore_errors=True)
    code, out = run(workspace, 0, summary)
    assert code == 2, out
    reports = list((workspace / 'evidence' / 'reports').rglob('report-*.md'))
    if summary is None:
        assert not reports and 'ANALYSIS SKIPPED' in out
        return
    text = reports[0].read_text(encoding='utf-8')
    assert '**0 PASS, 0 FAIL' in text and 'Không có lỗi' not in text


def test_upgrade_check_never_clears_data_between_seed_and_verify(tmp_path, monkeypatch, capsys):
    """Real upgrade_check, install() and device helpers with the banking profile; only adb, driver and steps are fake."""
    spec = importlib.util.spec_from_file_location('upgrade_check_order', ROOT / 'scripts' / 'upgrade_check.py')
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    profile, events, installed = load('banking'), [], ['1']

    def found(config, path=None):
        code = '2' if path else '1'
        return {'package': config['package'], 'version_code': code, 'version_name': code, 'min_sdk': 1,
                'sha256': code * 64, 'path': str(path or 'old.apk')}

    class Installer:
        def __init__(self, serial): pass

        def __call__(self, *args):
            events.append(' '.join(args))
            return {'getprop': '33', 'uninstall': 'Success'}.get(args[1] if args[0] == 'shell' else args[0], '')

        def run(self, *args):
            events.append(' '.join(args))
            installed[0] = '2' if args[-1].endswith('new.apk') else '1'
            return 0, 'Success', ''

    def adb(*args, **kwargs):
        events.append(' '.join(args))
        return ''

    steps = type('Steps', (), {
        'seed': staticmethod(lambda *a: events.append('SEED') or 'kept'),
        'verify': staticmethod(lambda *a: events.append('VERIFY') or 'data')})
    monkeypatch.setitem(sys.modules, 'apps.banking.upgrade', steps)
    monkeypatch.setattr(apk, 'check', found)
    monkeypatch.setattr(apk, 'installed_version', lambda a, package: (installed[0], installed[0]))
    monkeypatch.setattr(apk, 'installed_identity', lambda a, package: {
        'version_name': installed[0], 'version_code': installed[0], 'sha256': installed[0] * 64,
        'build': installed[0]})
    monkeypatch.setattr(check, 'Adb', Installer)
    monkeypatch.setattr(check.device, 'emulator_adb', lambda serial: adb)
    monkeypatch.setattr(check.device, 'reset', lambda *a: events.append('RESET'))
    monkeypatch.setattr(check.device, 'connect', lambda *a: type('D', (), {'quit': lambda self: None})())
    monkeypatch.setattr(check.session, 'create_run',
                        lambda *a: type('R', (), {'meta': lambda self, **f: None, 'dir': tmp_path})())
    monkeypatch.setattr(check, 'record', lambda *a, **f: None)
    monkeypatch.setenv('MDA_SERIAL', 'emulator-0')
    monkeypatch.setenv('MDA_APK_SHA256', '')

    assert check.main(['--app', 'banking', '--new-apk', 'new.apk']) == 0
    between = events[events.index('SEED') + 1:events.index('VERIFY')]
    assert any(e.startswith('install -r') for e in between)
    assert not [e for e in between if e == 'RESET' or 'pm clear' in e or e.startswith('uninstall')], between
    assert f"uninstall {profile['package']}" in events[:events.index('SEED')]
    out = capsys.readouterr().out
    assert 'ERASED' in out and out.index('ERASED') < out.index('Upgraded')


@pytest.mark.parametrize('args, enabled', [
    ([], False),
    (['-FaultLocator', 'accessibility id=Explicit control'], False),
    (['-FaultLocator', 'id=p:id/explicit', '-AI', '-Provider', 'openai', '-Model', 'fixture-model'], True),
], ids=['inherited-settings', 'explicit-ai-off', 'explicit-ai-on'])
def test_runtime_requires_explicit_ai_and_fault_settings(workspace, monkeypatch, args, enabled):
    monkeypatch.setenv('MDA_AI', '1')
    monkeypatch.setenv('MDA_AI_PROVIDER', 'anthropic')
    monkeypatch.setenv('MDA_AI_MODEL', 'inherited')
    monkeypatch.setenv('MDA_FAULT_LOCATOR', 'id=p:id/inherited')
    monkeypatch.setenv('PYTEST_ADDOPTS', '-p scripts.locator_fault')
    code, out = run(workspace, 0, ['PASS'], *args)
    assert code == 0, out
    runtime = json.loads((workspace / 'runtime.out').read_text(encoding='utf-8'))
    assert runtime['args'][-2:] == ['-p', 'scripts.locator_fault' if args else 'no:scripts.locator_fault']
    assert runtime['env'] == {
        'MDA_AI': '1' if enabled else None,
        'MDA_AI_PROVIDER': 'openai' if enabled else None,
        'MDA_AI_MODEL': 'fixture-model' if enabled else None,
        'MDA_FAULT_LOCATOR': args[1] if args else None,
    }


def test_invalid_controlled_locator_fails_before_device_setup(workspace):
    code, out = run(workspace, 0, ['PASS'], '-FaultLocator', 'id=')
    assert code == 2 and '-FaultLocator requires using=value' in out, out
    assert 'STUB emulator start' not in out


def final_line(out):
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert sum(ln.startswith('RESULT:') for ln in lines) == 1, out
    return lines[-1]


@pytest.mark.parametrize('args', [['-UnrecognizedFlag'], ['-AppiumPort', 'bad'], ['-AppiumPort', '0'],
                                  ['-AppiumPort', '70000'], ['-AppiumPort', '']],
                         ids=['unknown_flag', 'bad_port', 'port_0', 'port_too_big', 'empty_port'])
def test_argument_errors_exit_2_with_a_result_line(workspace, args):
    code, out = run(workspace, 0, ['PASS'], *args)
    assert code == 2 and final_line(out).startswith(VERDICTS[2]), out
    assert 'STUB emulator start' not in out


def test_valid_arguments_still_bind(workspace):
    code, out = run(workspace, 0, ['PASS'], '-AppiumPort', '4799', '-ShowWindow', '-Filter', 'x or y')
    assert code == 0 and final_line(out).startswith(VERDICTS[0]), out
    code, out = invoke(workspace, '-ShowWindow:$false -ListSuites:$false')
    assert code == 0 and 'STUB emulator start' in out, out


def invoke(root, flags):
    """The script called from inside PowerShell, where -Switch:$value is a boolean."""
    (root / 'exit.in').write_text('0')
    (root / 'summary.in').write_text('[{"test":"t","case":"C-1","status":"PASS"}]')
    write_selection(root, [('t', 'C-1')])
    proc = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
                           f"$global:LASTEXITCODE = 99; & '{root}\\scripts\\run_tests.ps1' -App demo {flags}; exit $LASTEXITCODE"],
                          cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace',
                          timeout=120)
    return proc.returncode, proc.stdout


@pytest.mark.parametrize('flags', ['-ListCases:$true -ListCases:$false', '-ShowWindow:$false -ShowWindow:$true'])
def test_repeated_switches_are_rejected_by_powershell(workspace, flags):
    code, out = invoke(workspace, flags)
    assert code != 0 and 'ParameterAlreadyBound' in out and 'STUB' not in out, out


@pytest.mark.parametrize('flag', ['-ShowWindow:$false', '-ListCases:$false'])
def test_literal_switch_value_from_the_native_command_line_starts_nothing(workspace, flag):
    code, out = run(workspace, 0, ['PASS'], flag)
    assert code != 0 and 'STUB' not in out, out


@pytest.mark.parametrize('pytest_exit, summary, expected', [(0, ['PASS'], 0), (1, ['FAIL_PRODUCT'], 1),
                                                            (0, [], 2)])
def test_appium_gone_at_cleanup_keeps_result_line_and_exit_code(workspace, pytest_exit, summary, expected):
    (workspace / 'appium.gone').touch()
    try:
        code, out = run(workspace, pytest_exit, summary)
    finally:
        (workspace / 'appium.gone').unlink()
    assert code == expected and final_line(out).startswith(VERDICTS[expected]), out
    assert 'WARNING: could not stop Appium' in out


def test_listing_has_no_result_line(workspace):
    code, out = run(workspace, 0, None, '-ListSuites')
    assert code == 0 and 'RESULT:' not in out, out


@pytest.fixture
def learner_stub(workspace):
    """Replaces learn.py for one test: it deletes the run's summary and fails."""
    script = workspace / 'scripts' / 'learn.py'
    real = script.read_bytes()
    script.write_text("import sys\nfrom pathlib import Path\n"
                      "(Path(sys.argv[2]) / 'summary.json').unlink()\nsys.exit(17)\n", encoding='utf-8')
    yield
    script.write_bytes(real)


def test_counts_and_exit_code_come_from_one_read(workspace, learner_stub):
    code, out = run(workspace, 0, ['PASS', 'SKIPPED'])
    assert code == 0 and final_line(out) == 'RESULT: PASS (exit 0): 1 passed, 1 skipped', out
    assert 'ANALYSIS INCOMPLETE' in out and NOT_THIS_RUN in out


NOT_THIS_RUN = 'Do not read evidence\\report.md, if there is one, as the report of this run.'
NO_REPORT = 'This run wrote no report: any evidence\\report.md is from an earlier run.'


def test_skipped_analysis_message_holds_with_and_without_an_older_report(workspace):
    shutil.rmtree(workspace / 'evidence', ignore_errors=True)
    code, out = run(workspace, 0, None)
    assert code == 2 and NO_REPORT in out and not (workspace / 'evidence' / 'report.md').exists(), out
    assert run(workspace, 0, ['PASS'])[0] == 0
    report = workspace / 'evidence' / 'report.md'
    before = report.read_bytes()
    code, out = run(workspace, 0, None)
    assert code == 2 and report.read_bytes() == before
    assert NO_REPORT in out


@pytest.mark.parametrize('old_summary', ['[[{"test":"t","status":"PASS"}]]', '[{"status":"PASS"}]', '[{',
                                         '[{"test":"\\ud800","status":"PASS"}]'],
                         ids=['nested_row', 'no_test_name', 'truncated', 'lone_surrogate'])
def test_learner_skips_an_invalid_older_run(workspace, old_summary):
    shutil.rmtree(workspace / 'evidence', ignore_errors=True)
    code, out = run(workspace, 0, old_summary)
    assert code == 2 and 'ANALYSIS INCOMPLETE' in out and NOT_THIS_RUN in out, out
    code, out = run(workspace, 0, ['PASS'])
    assert code == 0 and 'ANALYSIS INCOMPLETE' not in out, out
    report = (workspace / 'evidence' / 'report.md').read_text(encoding='utf-8')
    assert 'Bỏ qua run không đọc được' in report and '**1 PASS' in report


def test_learner_accepts_the_bom_the_runner_accepts(workspace):
    shutil.rmtree(workspace / 'evidence', ignore_errors=True)
    code, out = run(workspace, 0, '﻿[{"test":"t","case":"C-1","status":"PASS"}]')
    assert code == 0 and 'ANALYSIS INCOMPLETE' not in out, out
    assert '**1 PASS' in (workspace / 'evidence' / 'report.md').read_text(encoding='utf-8')


@pytest.mark.parametrize('spelling', ['+4799', ' 4799 '])
def test_accepted_port_spelling_reaches_appium_as_a_plain_number(workspace, spelling):
    stubs = {name: workspace / name for name in ('scripts/appium.ps1', 'pytest/__main__.py')}
    stubs['pytest/__main__.py'].write_text(
        STUBS['pytest/__main__.py'].replace('sys.exit(', "print('URL=' + os.environ['MDA_APPIUM'] + '|')\nsys.exit("),
        encoding='utf-8')
    try:
        code, out = run(workspace, 0, ['PASS'], '-AppiumPort', spelling)
    finally:
        stubs['pytest/__main__.py'].write_text(STUBS['pytest/__main__.py'], encoding='utf-8')
    assert code == 0 and 'URL=http://127.0.0.1:4799|' in out, out


def test_failing_environment_setup_is_exit_2_with_a_result_line(workspace):
    env = workspace / 'scripts' / 'env.ps1'
    env.write_text("throw 'environment is broken'\n", encoding='utf-8')
    try:
        code, out = run(workspace, 0, ['PASS'])
    finally:
        env.write_text(STUBS['scripts/env.ps1'], encoding='utf-8')
    assert code == 2 and out.count('RESULT:') == 1 and VERDICTS[2] in out and 'STUB' not in out, out


@pytest.mark.parametrize('statuses, expected', [
    (['PASS'], 0), (['PASS', 'FAIL_PRODUCT'], 1), (['FAIL_PRODUCT', 'ERROR_INCONCLUSIVE'], 2)])
def test_report_shows_the_same_result_line_as_the_console_and_keeps_failures(workspace, statuses, expected):
    code, out = run(workspace, 0 if statuses == ['PASS'] else 1, statuses)
    line = next(ln for ln in out.splitlines() if ln.startswith('RESULT:'))
    text = (workspace / 'evidence' / 'report.md').read_text(encoding='utf-8')
    assert code == expected and f'`{line}`' in text, out + text
    assert f"{statuses.count('FAIL_PRODUCT')} FAIL," in text, text


def test_a_selected_test_without_a_result_is_exit_2(workspace):
    code, out = run(workspace, 0, ['PASS'],
                    selected={'selected_tests': ['t0', 'gone'], 'selected_case_ids': ['C-1', 'C-2']})
    assert code == 2 and '1 selected test(s) without a result' in out, out


@pytest.mark.parametrize('adb_exit, stops', [(0, False), (7, True)])
def test_a_failed_force_stop_before_the_tests_is_an_error(tmp_path, adb_exit, stops):
    (tmp_path / 'apps' / 'a').mkdir(parents=True)
    (tmp_path / 'apps' / 'a' / 'app.json').write_text('{"package": "p"}', encoding='utf-8')
    (tmp_path / 'adb.cmd').write_text(f'@exit /b {adb_exit}\n', encoding='ascii')
    proc = subprocess.run(['powershell', '-NoProfile', '-Command',
                           f"$Root='{tmp_path}'; . '{ROOT / 'scripts' / 'appium.ps1'}'; "
                           f"try {{ Stop-MdaApps '{tmp_path / 'adb.cmd'}' emulator-0; 'ran' }} catch {{ 'stopped' }}"],
                          capture_output=True, text=True, timeout=60)
    assert proc.stdout.split() == ['stopped' if stops else 'ran'], proc.stdout + proc.stderr


def test_a_planned_case_without_a_result_is_exit_2(workspace):
    code, out = run(workspace, 0, '[{"test":"t","case":"C-2","status":"PASS"}]',
                    selected={'selected_tests': ['t'], 'selected_case_ids': ['C-2']})
    assert code == 2 and 'without a result' in out, out


@pytest.mark.parametrize('result, reason', [
    ([('a', 'C-1', 'SKIPPED'), ('b', 'C-2', 'PASS')], '1 result(s) outside the selection'),
    ([('a', 'C-1', 'SKIPPED'), ('b', 'C-1', 'PASS')], 'a case ID appears in more than one result'),
    ([('a', 'C-2', 'PASS')], 'a result names the wrong case ID for its test'),
    ([('a', None, 'PASS')], 'a result has no valid case ID'),
    ([('a', 1, 'PASS')], 'a result has no valid case ID'),
], ids=['unselected-pass', 'duplicate-case', 'wrong-case', 'missing-case', 'numeric-case'])
def test_runner_rejects_results_that_do_not_match_its_selection(workspace, result, reason):
    summary = json.dumps([{'test': test, 'case': case, 'status': status} for test, case, status in result])
    code, out = run(workspace, 0, summary, cases=[('a', 'C-1')])
    assert code == 2 and reason in final_line(out), out


def test_runner_rejects_swapped_case_ids(workspace):
    summary = '[{"test":"a","case":"C-2","status":"PASS"},{"test":"b","case":"C-1","status":"PASS"}]'
    code, out = run(workspace, 0, summary, cases=[('a', 'C-1'), ('b', 'C-2')])
    assert code == 2 and 'a result names the wrong case ID for its test' in final_line(out), out


@pytest.mark.parametrize('selected', [{}, '', [1]])
def test_malformed_selection_record_is_exit_2(workspace, selected):
    code, out = run(workspace, 0, ['PASS'], selected={'selected_tests': selected})
    assert code == 2 and 'which tests were selected' in out, out


@pytest.mark.parametrize('body, expected', [
    ('def test_a(): pass\n', 0), ('def test_a(): assert 0\n', 1), ('def test_a(): pass\n', 3)],
    ids=['pass', 'failure', 'unconfigure_raises'])
def test_an_exception_escaping_pytest_is_not_reported_as_a_test_failure(tmp_path, body, expected):
    (tmp_path / 'test_x.py').write_text(body, encoding='utf-8')
    if expected == 3:
        (tmp_path / 'conftest.py').write_text("def pytest_unconfigure(config): raise RuntimeError('boom')\n",
                                              encoding='utf-8')
    proc = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'pytest_main.py'), 'test_x.py', '--rootdir', '.',
                           '-p', 'no:cacheprovider'], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert proc.returncode == expected, proc.stdout + proc.stderr


@pytest.mark.parametrize('case', ['QA,001', 'QA "1" x', 'Kiểm-1'], ids=['comma', 'quotes', 'non_ascii'])
@pytest.mark.parametrize('pytest_exit, status, expected', [(0, 'PASS', 0), (1, 'FAIL_PRODUCT', 1)])
def test_any_case_id_is_matched_against_the_plan(workspace, case, pytest_exit, status, expected):
    code, out = run(workspace, pytest_exit, json.dumps([{'test': 't', 'case': case, 'status': status}]),
                    cases=[('t', case)])
    assert code == expected and 'without a result' not in out, out

