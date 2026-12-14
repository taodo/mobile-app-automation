"""BankAppDemo steps of the upgrade check: user data to create before, and to verify after."""
from decimal import Decimal

from apps.banking.screens import BankingScreen, rid

AMOUNT = Decimal('37.25')


def _snapshot(screen, accounts):
    balances = {a.name: str(a.balance) for a in accounts.values()}
    return balances, {name: screen.transfers(account) for name, account in accounts.items()}


def _open_accounts(screen):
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


def seed(driver, run, test):
    """Profile, two accounts and one transfer. Returns what must survive."""
    screen = BankingScreen(driver, run, test)
    accounts = screen.setup_accounts()
    screen.draft(accounts['Cash'], accounts['Reserve'], AMOUNT)
    screen.tap(rid('btn_confirm_transfer'))
    screen.open_menu('Accounts')
    screen.check_balances({'Cash': accounts['Cash'].balance - AMOUNT,
                           'Reserve': accounts['Reserve'].balance + AMOUNT})
    return _snapshot(screen, screen.accounts())


def verify(driver, run, test, before):
    screen = BankingScreen(driver, run, test)
    after = _snapshot(screen, _open_accounts(screen))
    screen.check('balances survive upgrade', after[0], before[0])
    screen.check('histories survive upgrade', after[1], before[1])
    return f'balances {after[0]} and {sum(map(len, after[1].values()))} history rows'
