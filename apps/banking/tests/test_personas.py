"""Optional persona cases (M4). Expected values come from inputs chosen here, never from the screen under test."""
from dataclasses import replace
from decimal import Decimal

import pytest

from apps.banking.runtime import PACKAGE
from apps.banking.screens import BankingScreen, label, rid
from mda.personas import control_label, interrupt, screen_size, ui_integrity_issues


@pytest.fixture
def screen(bank, request):
    return BankingScreen(bank, request.config.banking_run, request.node.name)


def funded(screen):
    accounts = screen.setup_accounts()
    return accounts["Cash"], accounts["Reserve"]


def check_ledger(screen, what, sender, receiver, balances, transfer_counts):
    screen.open_menu("Accounts")
    ledger = screen.ledger(sender, receiver)
    screen.check(what, {
        "balances": ledger["balances"],
        "transfer_counts": {name: sum(row["title"].startswith("TRANSFER - ") for row in rows)
                            for name, rows in ledger["histories"].items()},
    }, {
        "balances": {name: str(value) for name, value in balances.items()},
        "transfer_counts": {sender.name: transfer_counts, receiver.name: transfer_counts},
    })
    return ledger


def inspect(screen, name, keys, labelled):
    """Assert the integrity of the current screen; note which of its key controls carry a label."""
    xml = screen.driver.page_source
    found = {key: bool(control_label(xml, key)) for key in keys}
    screen.record_view(f"{name}: key control labels", found)
    screen.check(f"{name}: UI integrity",
                 ui_integrity_issues(xml, *screen_size(screen.driver.get_screenshot_as_png())), [])
    labelled.update({f"{name}/{key}": value for key, value in found.items()})


@pytest.mark.case("BANK-P01")
@pytest.mark.persona("perfectionist")
def test_transfer_flow_screens_are_intact_and_labelled(screen):
    labelled = {}
    screen.get("edt_username")
    inspect(screen, "login", ["edt_username", "edt_password", "btn_login", "btn_create_account"], labelled)
    sender, receiver = funded(screen)
    inspect(screen, "accounts", ["Open navigation drawer", "lst_accounts", "floating_action_btn"], labelled)
    screen.open_transfer(sender, receiver)
    inspect(screen, "transfer", ["Open navigation drawer", "spn_select_sending_acc", "spn_select_receiving_acc",
                                 "edt_transfer_amount", "btn_confirm_transfer"], labelled)
    screen.open_menu("Accounts")
    screen.tap(label(sender.name))
    screen.get("txt_account_balance")
    inspect(screen, "history", ["Navigate up", "lst_transactions"], labelled)
    # One assertion at the end, so an unlabelled control does not hide the screens after it.
    screen.check("every key control has a visible or spoken label", labelled, dict.fromkeys(labelled, True))


@pytest.mark.case("BANK-P02")
@pytest.mark.persona("diligent")
def test_smallest_positive_amount_posts_exactly(screen):
    sender, receiver = funded(screen)
    amount = Decimal("0.01")
    screen.draft(sender, receiver, amount)
    screen.confirm_with_feedback()
    ledger = check_ledger(screen, "one cent posts once on each side", sender, receiver,
                          {sender.name: sender.balance - amount, receiver.name: receiver.balance + amount}, 1)
    screen.check_history(sender, receiver, amount, histories=ledger["histories"])


@pytest.mark.case("BANK-P03")
@pytest.mark.persona("diligent")
def test_available_funds_limit_follows_the_posted_balance(screen):
    sender, receiver = funded(screen)
    first = Decimal("100.00")
    screen.draft(sender, receiver, first)
    screen.confirm_with_feedback()
    sender_after = replace(sender, balance=sender.balance - first)
    receiver_after = replace(receiver, balance=receiver.balance + first)
    screen.open_menu("Accounts")
    # One cent above what is left, although far below the opening balance.
    screen.draft(sender_after, receiver_after, sender_after.balance + Decimal("0.01"))
    feedback = screen.confirm_with_feedback()
    check_ledger(screen, "overdraft of the remaining balance posts nothing", sender, receiver,
                 {sender.name: sender_after.balance, receiver.name: receiver_after.balance}, 1)
    if feedback is None:
        raise RuntimeError("Appium did not capture the transient transfer feedback")
    screen.check("transfer feedback", feedback,
                 f"The account, {sender_after.spinner_label} does not have sufficient funds to make this transfer")


@pytest.mark.case("BANK-P04")
@pytest.mark.persona("chaotic")
def test_transfer_interrupted_before_and_after_confirm_posts_once(screen):
    sender, receiver = funded(screen)
    amount = Decimal("37.25")
    screen.draft(sender, receiver, amount)

    interrupt(screen.driver, PACKAGE, "background")
    screen.record_view("resumed from background before confirming")
    screen.check("draft amount survives the interruption", screen.get("edt_transfer_amount").text,
                 f"{amount:.2f}", rid("edt_transfer_amount")[1])
    screen.confirm_with_feedback()

    interrupt(screen.driver, PACKAGE, "background")
    screen.record_view("resumed from background after confirming")
    ledger = check_ledger(screen, "the interrupted transfer posts exactly once", sender, receiver,
                          {sender.name: sender.balance - amount, receiver.name: receiver.balance + amount}, 1)
    screen.check_history(sender, receiver, amount, histories=ledger["histories"])
