"""Seed user data on the pinned banking build, upgrade in place, verify it survived. Run by upgrade_check.ps1."""
import argparse
import os
import subprocess
import sys
import traceback
from decimal import Decimal
from pathlib import Path

from selenium.common.exceptions import WebDriverException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apps.banking.runtime import APP, connect, create_run, device, record  # noqa: E402
from apps.banking.screens import BankingScreen, ProductFailure, rid  # noqa: E402
from mda.apk import Adb, install  # noqa: E402
from mda.evidence import now  # noqa: E402
from mda.verdict import classify, error_message, open_crash_window, own_crash  # noqa: E402

TEST = 'upgrade_check'
AMOUNT = Decimal('37.25')


def snapshot(screen, accounts):
    balances = {a.name: str(a.balance) for a in accounts.values()}
    return balances, {name: screen.transfers(account) for name, account in accounts.items()}


def open_accounts(screen):
    """After the reinstall the app may show the login form; sign in with the seeded demo user."""
    screen.wait.until(lambda d: d.find_elements(*rid('edt_username')) or d.find_elements(*rid('txt_welcome')))
    if screen.driver.find_elements(*rid('edt_username')):
        screen.fill('edt_username', 'ReplayDemo')
        screen.fill('edt_password', 'DemoPass123')
        screen.hide_keyboard()
        screen.tap(rid('btn_login'))
        screen.get('txt_welcome')
    screen.open_menu('Accounts')
    return screen.accounts()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--new-apk', required=True)
    args = parser.parse_args(argv)
    serial = os.environ['MDA_SERIAL']
    installer, adb = Adb(serial), device(serial)
    driver = run = None
    try:
        open_crash_window(adb)
        old = install(APP, installer, mode='fresh')
        os.environ['MDA_APK_SHA256'] = old['sha256']
        run = create_run('upgrade', serial, adb, os.environ.get('MDA_RUN_DIR'))
        driver = connect(serial)
        screen = BankingScreen(driver, run, TEST)
        accounts = screen.setup_accounts()
        screen.draft(accounts['Cash'], accounts['Reserve'], AMOUNT)
        screen.tap(rid('btn_confirm_transfer'))
        screen.open_menu('Accounts')
        screen.check_balances({'Cash': accounts['Cash'].balance - AMOUNT,
                               'Reserve': accounts['Reserve'].balance + AMOUNT})
        before = snapshot(screen, screen.accounts())
        driver.quit()
        driver = None

        new = install(APP, installer, path=args.new_apk, mode='upgrade')
        os.environ['MDA_APK_SHA256'] = new['sha256']
        run.meta(build=new['build'], apk_sha256=new['sha256'], upgrade={'from': old, 'to': new})
        record(run, 'upgrade', 'installed newer build', test=TEST, actual=new['build'])
        print(f"Upgraded {old['build']} ({old['sha256'][:12]}) -> {new['build']} ({new['sha256'][:12]})")
        driver = connect(serial)
        screen = BankingScreen(driver, run, TEST)
        after = snapshot(screen, open_accounts(screen))
        screen.check('balances survive upgrade', after[0], before[0])
        screen.check('histories survive upgrade', after[1], before[1])
        code, verdict = 0, 'PASS'
        print(f'PASS: balances {after[0]} and {sum(map(len, after[1].values()))} history rows survived')
    except Exception as err:
        try:
            crash = own_crash(adb('logcat', '-d', '-b', 'crash'), APP['package']) if run else ''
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
