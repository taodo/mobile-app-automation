"""Collect live evidence for the M1 banking transfer charter."""
import argparse
from decimal import Decimal
from pathlib import Path

from appium.webdriver.extensions.android.nativekey import AndroidKey

from apps.banking.runtime import connect, create_run, device, record, reset, save_summary
from apps.banking.screens import BankingScreen, rid
from mda.evidence import now


CASES = ("BANK-003", "BANK-004", "BANK-005", "BANK-006", "BANK-007", "BANK-008")


def observe(screen, case, sender, receiver):
    if case == "BANK-005":
        screen.open_transfer(sender, receiver)
        screen.get("edt_transfer_amount").click()
        screen.driver.press_keycode(AndroidKey.MINUS)
        screen.record_view("amount after Minus key", screen.get("edt_transfer_amount").text)
        screen.driver.press_keycode(AndroidKey.DIGIT_1)
        screen.hide_keyboard()
        screen.record_view("amount after digit control", screen.get("edt_transfer_amount").text)
        screen.open_menu("Accounts")
        return {"after": screen.ledger(sender, receiver)}

    amount = {
        "BANK-003": Decimal("37.25"), "BANK-004": Decimal("0.00"),
        "BANK-006": sender.balance + Decimal("0.01"), "BANK-007": sender.balance,
        "BANK-008": Decimal("37.25"),
    }[case]
    screen.draft(sender, receiver, amount)
    feedback = screen.confirm_with_feedback()
    if case == "BANK-003":
        screen.record_view("form retained after first confirm", screen.get("edt_transfer_amount").text)
        screen.tap(rid("btn_confirm_transfer"))
        screen.capture_feedback()
    screen.open_menu("Accounts")
    posted = screen.ledger(sender, receiver)
    if case == "BANK-008":
        screen.restart_and_login()
        screen.open_menu("Accounts")
        return {"feedback": feedback, "before_restart": posted, "after": screen.ledger(sender, receiver)}
    return {"feedback": feedback, "after": posted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("serial")
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    adb = device(args.serial)
    run = create_run("exploratory", args.serial, adb, args.run_dir)
    run.meta(ai_involved=True, model_calls=0, charter="M1 banking transfer validation")
    results = []
    try:
        for case in CASES:
            first_step = record(run, "exploratory", f"{case} reset", test=case)
            reset(adb)
            driver = connect(args.serial)
            try:
                screen = BankingScreen(driver, run, case, phase="exploratory")
                accounts = screen.setup_accounts()
                sender, receiver = accounts["Cash"], accounts["Reserve"]
                actual = observe(screen, case, sender, receiver)
                last_step = record(run, "exploratory", f"{case} observations", test=case, actual=actual)
                results.append({"case": case, "first_step": first_step, "last_step": last_step, **actual})
                print(f"{case}: steps {first_step}-{last_step}", flush=True)
            finally:
                driver.quit()
    finally:
        save_summary(run, results)
        run.meta(finished_at=now())


if __name__ == "__main__":
    main()
