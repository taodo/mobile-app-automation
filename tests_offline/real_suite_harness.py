"""FIXTURE harness: runs an app's REAL suite files under its REAL conftest and adapter; only the device is fake.
Every screen access raises FAKE-BOUNDARY, so a test that fails for any other reason has broken wiring.
    python real_suite_harness.py <app_id> <work folder>"""
import os
import sys
from pathlib import Path

import pytest
from selenium.common.exceptions import WebDriverException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
app, work = sys.argv[1], Path(sys.argv[2])
os.environ.update(MDA_SERIAL='emulator-0', MDA_APPIUM='http://fake', MDA_RUN_DIR=str(work / 'run'),
                  ANDROID_HOME=str(work), MDA_MEMORY=str(work / 'memory'))
os.environ.pop('MDA_SELECTION', None)


class Driver:
    def __getattr__(self, name):
        raise WebDriverException(f'FAKE-BOUNDARY {name}')

    def quit(self):
        pass


import mda.device  # noqa: E402
import mda.session  # noqa: E402
from mda.catalog import plan  # noqa: E402

mda.device.emulator_adb = lambda serial: lambda *args, **kwargs: 'Success' if args[:3] == ('shell', 'pm', 'clear') else ''
mda.device.connect = lambda profile, serial: Driver()
mda.session.identity = lambda adb, package: {'package': package, 'version_name': '0', 'version_code': '0',
                                             'sha256': '0' * 64, 'build': '0 (0)'}
nodes = [str(ROOT / node) for node in plan(app, 'all')['nodeids']]
if app == 'saucelabs':  # its fixture opens the catalog before the test body starts
    import apps.saucelabs.pages
    apps.saucelabs.pages.App.on_catalog = lambda self: None
sys.exit(pytest.main([*nodes, '--rootdir', str(ROOT), '-p', 'no:cacheprovider', '-q']))
