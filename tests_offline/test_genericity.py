"""Offline: shared code stays app-independent, and the upgrade flow takes its app steps from the adapter."""
import importlib.util
import re
import sys
from types import SimpleNamespace

import pytest

from mda.config import ROOT
from mda.verdict import ProductFailure


def test_shared_package_names_no_reference_app():
    named = re.compile(r'sauce|bank|mydemo|mikebanks', re.I)
    hits = [f'{path.name}:{number}: {line.strip()}' for path in sorted((ROOT / 'mda').glob('*.py'))
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1) if named.search(line)]
    assert hits == []


@pytest.mark.parametrize('survives, code, verdict', [(True, 0, 'PASS'), (False, 1, 'FAIL_PRODUCT')])
def test_upgrade_check_runs_the_steps_of_the_named_app(survives, code, verdict, tmp_path, monkeypatch):
    """FIXTURE app 'demo': fake install, device and adapter steps."""
    spec = importlib.util.spec_from_file_location('upgrade_check_under_test', ROOT / 'scripts' / 'upgrade_check.py')
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    meta, calls = {}, []

    def verify(driver, run, test, before):
        calls.append(('verify', before))
        if not survives:
            raise ProductFailure('data lost')
        return 'data'

    monkeypatch.setitem(sys.modules, 'apps.demo.upgrade',
                        SimpleNamespace(seed=lambda driver, run, test: 'seeded', verify=verify))
    monkeypatch.setattr(check, 'load', lambda app: {'app_id': app, 'package': 'p'})
    monkeypatch.setattr(check, 'install', lambda profile, adb, path=None, mode='default':
                        calls.append((mode, path)) or {'sha256': mode * 8, 'build': mode, 'path': path,
                                                     'version_name': mode, 'version_code': '2' if path else '1'})
    monkeypatch.setattr(check, 'Adb', lambda serial: None)
    monkeypatch.setattr(check.device, 'emulator_adb', lambda serial: lambda *args: '')
    monkeypatch.setattr(check.device, 'connect', lambda profile, serial: SimpleNamespace(quit=lambda: None))
    monkeypatch.setattr(check.session, 'create_run',
                        lambda *args: SimpleNamespace(meta=lambda **fields: meta.update(fields), dir=tmp_path))
    monkeypatch.setattr(check, 'record', lambda *args, **fields: None)
    monkeypatch.setenv('MDA_SERIAL', 'emulator-0')
    monkeypatch.setenv('MDA_APK_SHA256', '')
    assert check.main(['--app', 'demo', '--new-apk', 'new.apk']) == code
    assert calls == [('fresh', None), ('upgrade', 'new.apk'), ('verify', 'seeded')] and meta['result'] == verdict
    assert meta['installed'] == 'versionName=upgrade' and meta['version_code'] == '2'
    assert meta['apk_path'] == 'new.apk' and meta['install_mode'] == 'upgrade'
