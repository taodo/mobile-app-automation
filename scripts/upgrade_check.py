"""Seed user data on the pinned build, upgrade in place, verify it survived. Run by upgrade_check.ps1.
The app supplies apps/<app_id>/upgrade.py: seed(driver, run, test) -> before, and
verify(driver, run, test, before) -> description of what survived (it raises ProductFailure otherwise)."""
import argparse
import importlib
import os
import subprocess
import sys
import traceback
from pathlib import Path

from selenium.common.exceptions import WebDriverException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mda import device, session  # noqa: E402
from mda.apk import Adb, install  # noqa: E402
from mda.config import load  # noqa: E402
from mda.evidence import now, record  # noqa: E402
from mda.verdict import ProductFailure, classify, error_message, open_crash_window, own_crash  # noqa: E402

TEST = 'upgrade_check'


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', required=True)
    parser.add_argument('--new-apk', required=True)
    args = parser.parse_args(argv)
    serial = os.environ['MDA_SERIAL']
    profile = load(args.app)
    steps = importlib.import_module(f'apps.{args.app}.upgrade')
    installer, adb = Adb(serial), device.emulator_adb(serial)
    driver = run = None
    try:
        open_crash_window(adb)
        print(f"WARNING: this check starts with a fresh install: existing data of {profile['package']} "
              'on the emulator is ERASED.', flush=True)
        old = install(profile, installer, mode='fresh')
        os.environ['MDA_APK_SHA256'] = old['sha256']
        run = session.create_run(profile, 'upgrade', serial, adb, os.environ.get('MDA_RUN_DIR'))
        driver = device.connect(profile, serial)
        before = steps.seed(driver, run, TEST)
        driver.quit()
        driver = None

        new = install(profile, installer, path=args.new_apk, mode='upgrade')
        os.environ['MDA_APK_SHA256'] = new['sha256']
        run.meta(build=new['build'], apk_sha256=new['sha256'], apk_path=new['path'], install_mode='upgrade',
                 installed=f"versionName={new['version_name']}", version_code=new['version_code'],
                 upgrade={'from': old, 'to': new})
        record(run, 'upgrade', 'installed newer build', test=TEST, actual=new['build'])
        print(f"Upgraded {old['build']} ({old['sha256'][:12]}) -> {new['build']} ({new['sha256'][:12]})")
        driver = device.connect(profile, serial)
        survived = steps.verify(driver, run, TEST, before)
        code, verdict = 0, 'PASS'
        print(f'PASS: {survived} survived')
    except Exception as err:
        try:
            crash = own_crash(adb('logcat', '-d', '-b', 'crash'), profile['package']) if run else ''
        except (OSError, subprocess.SubprocessError):
            crash = ''  # an unreadable buffer proves nothing and must not hide the failure itself
        if classify('call', err, ProductFailure, lambda: crash) != 'FAIL_PRODUCT':
            traceback.print_exc(file=sys.stdout)
            return 2
        code, verdict = 1, 'FAIL_PRODUCT'
        if crash:
            (run.dir / f'crash-{TEST}.log').write_text(crash, encoding='utf-8')
        print(f'FAIL: {error_message(err)}')
    finally:
        if driver:
            try:
                driver.quit()
            except WebDriverException as err:  # a dead session must not discard the verdict
                print(f'WARNING: driver.quit failed: {error_message(err)}')
    run.meta(finished_at=now(), result=verdict)
    return code


if __name__ == '__main__':
    sys.exit(main())
