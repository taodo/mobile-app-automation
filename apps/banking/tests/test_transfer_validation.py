from decimal import Decimal

import pytest

from apps.banking.screens import BankingScreen

EXPLORATORY_RUN = "20261214T0034199094232Z-exploratory"


@pytest.fixture
def accounts(bank, request):
    screen = BankingScreen(bank, request.config.banking_run, request.node.name)
    accounts = screen.setup_accounts()
    return screen, accounts["Cash"], accounts["Reserve"]


def balances_after(sender, receiver, amount):
    return {
        sender.name: str(sender.balance - amount),
        receiver.name: str(receiver.balance + amount),
    }


def check_no_posting(screen, sender, receiver):
    screen.open_menu("Accounts")
    ledger = screen.ledger(sender, receiver)
    deposits = {
        account.name: [("DEPOSIT - T1-D1", f"Amount: ${account.balance:.2f}")]
        for account in (sender, receiver)
    }
    screen.check("invalid amount leaves both ledgers unchanged", {
        "balances": ledger["balances"],
        "history_rows": {
            name: [(row["title"], row["amount"]) for row in rows]
            for name, rows in ledger["histories"].items()
        },
    }, {
        "balances": balances_after(sender, receiver, Decimal("0.00")),
        "history_rows": deposits,
    })


def check_feedback(screen, feedback, expected):
    if feedback is None:
        raise RuntimeError("Appium did not capture the transient transfer feedback")
    screen.check("transfer feedback", feedback, expected)


def check_rejection(screen, sender, receiver, amount, expected):
    screen.draft(sender, receiver, amount)
    feedback = screen.confirm_with_feedback()
    check_no_posting(screen, sender, receiver)
    check_feedback(screen, feedback, expected)


@pytest.mark.case("BANK-003")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[20, 30, 32, 33, 35, 38, 40, 42],
                    finding="A second confirmation of the same completed draft posts again.")
def test_confirming_completed_transfer_again_does_not_double_post(accounts):
    screen, sender, receiver = accounts
    amount = Decimal("37.25")
    screen.draft(sender, receiver, amount)
    # QA expectation: an already completed draft posts only once.
    check_feedback(screen, screen.confirm_with_feedback(), "Transfer of $37.25 successfully made")
    screen.confirm_again_if_available()
    screen.open_menu("Accounts")
    ledger = screen.ledger(sender, receiver)
    screen.check("one completed draft posts once on each side", {
        "balances": ledger["balances"],
        "transfer_counts": {
            name: sum(row["title"].startswith("TRANSFER - ") for row in rows)
            for name, rows in ledger["histories"].items()
        },
    }, {
        "balances": balances_after(sender, receiver, amount),
        "transfer_counts": {sender.name: 1, receiver.name: 1},
    })
    screen.check_history(sender, receiver, amount, histories=ledger["histories"])


@pytest.mark.case("BANK-004")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[63, 73, 75, 78, 80, 82],
                    finding="Zero triggers minimum-amount validation and leaves both ledgers unchanged.")
def test_zero_amount_is_rejected_without_posting(accounts):
    screen, sender, receiver = accounts
    check_rejection(screen, sender, receiver, Decimal("0.00"),
                    "The minimum amount for a transfer is $0.01")


@pytest.mark.case("BANK-005")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[103, 112, 113, 116, 118, 120],
                    finding="The Minus key cannot enter a sign in the unsigned amount field.")
def test_amount_field_filters_minus_without_posting(accounts):
    screen, sender, receiver = accounts
    screen.open_transfer(sender, receiver)
    minus, digit = screen.probe_unsigned_amount()
    check_no_posting(screen, sender, receiver)
    screen.check("Minus key does not enter a sign", minus, "Transfer Amount")
    screen.check("digit key enters an unsigned amount", digit, "1")


@pytest.mark.case("BANK-006")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[141, 151, 153, 156, 158, 160],
                    finding="An amount one cent above the available balance is rejected without posting.")
def test_amount_above_available_balance_is_rejected_without_posting(accounts):
    screen, sender, receiver = accounts
    check_rejection(screen, sender, receiver, sender.balance + Decimal("0.01"),
                    f"The account, {sender.spinner_label} does not have sufficient funds to make this transfer")


@pytest.mark.case("BANK-007")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[181, 191, 193, 196, 198, 200],
                    finding="The exact available balance transfers with no fee.")
def test_exact_available_balance_transfers_without_fee(accounts):
    screen, sender, receiver = accounts
    amount = sender.balance
    screen.draft(sender, receiver, amount)
    screen.confirm_with_feedback()
    screen.open_menu("Accounts")
    ledger = screen.ledger(sender, receiver)
    screen.check("exact-balance transfer debits and credits without a fee",
                 ledger["balances"], balances_after(sender, receiver, amount))
    screen.check_history(sender, receiver, amount, histories=ledger["histories"])


@pytest.mark.case("BANK-008")
@pytest.mark.origin(run=EXPLORATORY_RUN, steps=[221, 231, 233, 236, 238, 240, 241, 242, 246, 248, 250],
                    finding="Both balances and matching transfer history survive a cold relaunch.")
def test_posted_transfer_survives_relaunch(accounts):
    screen, sender, receiver = accounts
    amount = Decimal("37.25")
    screen.draft(sender, receiver, amount)
    screen.confirm_with_feedback()
    screen.open_menu("Accounts")
    posted = screen.ledger(sender, receiver)
    screen.check("balances before relaunch", posted["balances"],
                 balances_after(sender, receiver, amount))
    screen.check_history(sender, receiver, amount, histories=posted["histories"])

    screen.restart_and_login()
    screen.open_menu("Accounts")
    screen.check("posted balances and history survive relaunch",
                 screen.ledger(sender, receiver), posted)
