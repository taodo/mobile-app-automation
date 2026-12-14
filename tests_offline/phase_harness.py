"""FIXTURE harness: runs a generated test file under a REAL app conftest with a fake device and driver.
    python phase_harness.py banking|saucelabs <work folder>        (exit code = pytest's)
Nothing here touches an emulator or Appium."""
import importlib.util
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
app, work = sys.argv[1], Path(sys.argv[2])
os.environ.update(MDA_SERIAL='emulator-0', MDA_APPIUM='http://fake', MDA_RUN_DIR=str(work / 'run'),
                  ANDROID_HOME=str(work), MDA_MEMORY=str(work / 'memory'))
os.environ.pop('MDA_SELECTION', None)


def fake_adb(*args, **kwargs):
    """A crash buffer in a file: 'logcat -c' empties it, so only later writes are this test's crash."""
    buffer = work / 'crash-buffer.txt'
    if args[:1] == ('logcat',):
        if '-c' in args:
            buffer.write_text('', encoding='utf-8')
            return ''
        return buffer.read_text(encoding='utf-8') if buffer.exists() else ''
    return 'x'


class Driver:
    page_source = '<hierarchy/>'

    def get_screenshot_as_png(self):
        return b'png'

    def quit(self):
        pass


if app == 'banking':
    import apps.banking.runtime as runtime
    from mda.evidence import Run
    runtime.device = lambda serial: fake_adb
    runtime.create_run = lambda kind, serial, adb, path=None: Run(Path(path).name, path)
    runtime.connect = lambda serial: Driver()
    runtime.reset = lambda adb: None
    conftest = ROOT / 'apps' / 'banking' / 'tests' / 'conftest.py'
else:
    import appium.webdriver
    import mda.app
    import mda.session
    mda.session.identity = lambda adb, package: {'package': package, 'version_name': '0', 'version_code': '0',
                                                 'sha256': '0' * 64, 'build': '0 (0)'}
    mda.app.Adb = lambda path, serial: fake_adb
    mda.app.App.on_catalog = lambda self: None
    appium.webdriver.Remote = lambda *a, **k: Driver()
    conftest = ROOT / 'tests' / 'conftest.py'

spec = importlib.util.spec_from_file_location('real_conftest', conftest)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sys.exit(pytest.main([str(work / 'test_phases.py'), '--rootdir', str(work), '-c', str(work / 'pytest.ini'),
                      '--noconftest', '-p', 'no:cacheprovider', '-q'], plugins=[module]))
