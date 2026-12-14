from decimal import Decimal

import pytest

from apps.banking.screens import BankingScreen, rid


@pytest.fixture
def accounts(bank, request):
    screen = BankingScreen(bank, request.config.banking_run, request.node.name)
    accounts = screen.setup_accounts()
    return screen, accounts["Cash"], accounts["Reserve"]


@pytest.mark.case("BANK-001")
@pytest.mark.origin(run="20261213T1518053046740Z-exploratory", steps=[22, 36, 37, 39, 40, 42],
                    finding="Confirming one transfer debits/credits both accounts and creates matching history.")
def test_transfer_updates_both_balances_and_histories(accounts):
    screen, source, destination = accounts
    amount = Decimal("37.25")
    screen.draft(source, destination, amount)
    screen.tap(rid("btn_confirm_transfer"))
    screen.open_menu("Accounts")
    screen.check_balances({source.name: source.balance - amount,
                           destination.name: destination.balance + amount})
    screen.check_history(source, destination, amount)


@pytest.mark.case("BANK-002")
@pytest.mark.origin(run="20261213T1518053046740Z-exploratory", steps=[22, 25, 28, 29, 31, 34],
                    finding="Leaving the form before confirming discards the draft without posting funds.")
def test_leaving_unconfirmed_transfer_preserves_balances_and_histories(accounts):
    screen, source, destination = accounts
    screen.draft(source, destination, Decimal("19.50"))
    screen.open_menu("Accounts")
    screen.check_balances({source.name: source.balance, destination.name: destination.balance})
    for account in (source, destination):
        screen.check(f"{account.name} has no posted transfer", screen.transfers(account), [])
    screen.open_menu("Make a Transfer")
    screen.check("reopened transfer has no draft amount", screen.get("edt_transfer_amount").text,
                 "Transfer Amount", rid("edt_transfer_amount")[1])

