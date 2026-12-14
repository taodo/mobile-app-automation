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
    return 'Success' if args[:3] == ('shell', 'pm', 'clear') else 'x'


class Driver:
    page_source = '<hierarchy/>'

    def get_screenshot_as_png(self):
        return b'png'

    def quit(self):
        pass


import mda.device  # noqa: E402
import mda.session  # noqa: E402

mda.device.emulator_adb = lambda serial: fake_adb
mda.device.connect = lambda profile, serial: Driver()
mda.session.identity = lambda adb, package: {'package': package, 'version_name': '0', 'version_code': '0',
                                             'sha256': '0' * 64, 'build': '0 (0)'}
if app == 'saucelabs':
    import apps.saucelabs.pages
    apps.saucelabs.pages.App.on_catalog = lambda self: None
    conftest = ROOT / 'tests' / 'conftest.py'
else:
    conftest = ROOT / 'apps' / app / 'tests' / 'conftest.py'

spec = importlib.util.spec_from_file_location('real_conftest', conftest)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sys.exit(pytest.main([str(work / 'test_phases.py'), '--rootdir', str(work), '-c', str(work / 'pytest.ini'),
                      '--noconftest', '-p', 'no:cacheprovider', '-q'], plugins=[module]))
