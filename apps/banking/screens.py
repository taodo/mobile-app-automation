"""Appium actions and observations for the BankAppDemo transfer charter."""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from decimal import Decimal

from appium.webdriver.common.appiumby import AppiumBy
from appium.webdriver.extensions.android.nativekey import AndroidKey
from selenium.common.exceptions import InvalidElementStateException, TimeoutException
from selenium.webdriver.support import expected_conditions as ec
from selenium.webdriver.support.ui import WebDriverWait

from apps.banking.runtime import PACKAGE, record
from mda.verdict import check_fields


class ProductFailure(AssertionError):
    """A mismatch on an identified banking screen."""


@dataclass(frozen=True)
class Account:
    name: str
    number: str
    balance: Decimal

    @property
    def identity(self):
        return f"{self.name} ({self.number})"

    @property
    def spinner_label(self):
        return f"{self.name} (${self.balance:.2f})"


def rid(name):
    return AppiumBy.ID, f"{PACKAGE}:id/{name}"


def label(value):
    return AppiumBy.ANDROID_UIAUTOMATOR, f'new UiSelector().text("{value}")'


class BankingScreen:
    def __init__(self, driver, run, test, *, phase="replay"):
        self.phase = phase
        self.driver, self.run, self.test = driver, run, test
        self.wait = WebDriverWait(driver, 12)

    def get(self, name):
        return self.wait.until(ec.visibility_of_element_located(rid(name)))

    def tap(self, locator):
        self.wait.until(ec.element_to_be_clickable(locator)).click()
        record(self.run, self.phase, "tap", test=self.test, locator=f"{locator[0]}={locator[1]}")

    def fill(self, name, value):
        element = self.get(name)
        element.click()
        element.clear()
        element.send_keys(value)
        record(self.run, self.phase, "enter", test=self.test, locator=rid(name)[1],
               actual="<demo password>" if "password" in name else value)

    def hide_keyboard(self):
        if self.driver.is_keyboard_shown():
            try:
                self.driver.hide_keyboard()
            except InvalidElementStateException:
                if self.driver.is_keyboard_shown():
                    raise

    def check(self, name, actual, expected, locator=None):
        equal = actual == expected
        record(self.run, self.phase, **check_fields(name, equal, expected, actual),
               test=self.test, locator=locator, label=name,
               png=self.driver.get_screenshot_as_png(), xml=self.driver.page_source)
        if not equal:
            raise ProductFailure(f"{name}: expected {expected!r}, observed {actual!r}")

    def profile(self):
        self.check("reset returns to unfilled login", self.get("edt_username").text,
                   "Username", rid("edt_username")[1])
        self.tap(rid("btn_create_account"))
        for field, value in (
            ("edt_first_name", "Replay"), ("edt_last_name", "Tester"),
            ("edt_country", "Canada"), ("edt_username", "ReplayDemo"),
            ("edt_password", "DemoPass123"), ("edt_password_confirm", "DemoPass123"),
        ):
            self.fill(field, value)
        self.hide_keyboard()
        self.tap(rid("btn_create_account"))
        self.tap(rid("btn_login"))
        self.get("txt_welcome")

    def add_account(self, name, initial_balance):
        self.fill("edt_payee_name", name)
        self.fill("edt_init_bal", str(initial_balance))
        self.hide_keyboard()
        self.tap(rid("btn_add_payee"))
        self.wait.until(ec.invisibility_of_element_located(rid("edt_payee_name")))

    def open_menu(self, entry):
        self.tap((AppiumBy.ACCESSIBILITY_ID, "Open navigation drawer"))
        self.tap(label(entry))

    def setup_accounts(self):
        self.profile()
        self.tap(rid("btn_add_account"))
        self.add_account("Cash", Decimal("120.00"))
        self.tap(rid("floating_action_btn"))
        self.add_account("Reserve", Decimal("30.00"))
        accounts = self.accounts()
        self.check("opening balances", {a.name: str(a.balance) for a in accounts.values()},
                   {"Cash": "120.00", "Reserve": "30.00"}, rid("lst_accounts")[1])
        return accounts

    @staticmethod
    def rows(xml, list_id, first_field):
        root = ET.fromstring(xml)
        container = next((node for node in root.iter()
                          if node.get("resource-id") == rid(list_id)[1]), None)
        if container is None:
            raise RuntimeError(f"Banking list missing from current screen: {list_id}")
        for row in container.iter():
            fields = {child.get("resource-id", "").removeprefix(f"{PACKAGE}:id/"):
                      child.get("text", "") for child in row}
            if first_field in fields:
                yield fields

    def accounts(self):
        self.get("lst_accounts")
        accounts = {}
        for row in self.rows(self.driver.page_source, "lst_accounts", "txt_account_name"):
            name = row["txt_account_name"]
            number = row["txt_acc_no"].removeprefix("Account no: ")
            balance = Decimal(row["txt_balance"].split("$", 1)[1])
            accounts[name] = Account(name, number, balance)
        return accounts

    def open_transfer(self, sender, receiver):
        self.open_menu("Make a Transfer")
        self.select_account("spn_select_sending_acc", sender)
        self.select_account("spn_select_receiving_acc", receiver)

    def draft(self, sender, receiver, amount):
        self.open_transfer(sender, receiver)
        self.fill("edt_transfer_amount", f"{amount:.2f}")
        self.hide_keyboard()
        self.check("entered transfer amount", self.get("edt_transfer_amount").text,
                   f"{amount:.2f}", rid("edt_transfer_amount")[1])

    def record_view(self, action, actual=None):
        record(self.run, self.phase, action, test=self.test, actual=actual,
               png=self.driver.get_screenshot_as_png(),
               xml=self.driver.page_source)

    def confirm_with_feedback(self):
        self.tap(rid("btn_confirm_transfer"))
        return self.capture_feedback()

    def capture_feedback(self):
        locator = (AppiumBy.XPATH, "//android.widget.Toast")
        try:
            toast = WebDriverWait(self.driver, 3, poll_frequency=0.2).until(
                ec.presence_of_element_located(locator))
            message = toast.text
        except TimeoutException:
            message = None
        self.record_view("transfer confirmation feedback", message)
        return message

    def confirm_again_if_available(self):
        buttons = self.driver.find_elements(*rid("btn_confirm_transfer"))
        available = any(button.is_displayed() and button.is_enabled() for button in buttons)
        self.record_view("Confirm available after first posting", available)
        if available:
            self.tap(rid("btn_confirm_transfer"))

    def probe_unsigned_amount(self):
        amount_field = "edt_transfer_amount"
        self.get(amount_field).click()
        self.driver.press_keycode(AndroidKey.MINUS)
        minus = self.get(amount_field).text
        self.record_view("amount after Minus key", minus)
        self.driver.press_keycode(AndroidKey.DIGIT_1)
        self.hide_keyboard()
        digit = self.get(amount_field).text
        self.record_view("amount after digit control", digit)
        return minus, digit

    def restart_and_login(self):
        if not self.driver.terminate_app(PACKAGE):
            raise RuntimeError("Could not terminate banking app for relaunch")
        record(self.run, self.phase, "terminate banking app without clearing data", test=self.test)
        self.driver.activate_app(PACKAGE)
        self.get("edt_username")
        self.record_view("banking login after relaunch")
        self.tap(rid("btn_login"))
        self.get("txt_welcome")

    def ledger(self, sender, receiver):
        balances = {name: str(account.balance) for name, account in self.accounts().items()}
        self.record_view("account overview balances", balances)
        histories = {account.name: self.history(account) for account in (sender, receiver)}
        return {"balances": balances, "histories": histories}

    def select_account(self, spinner, account):
        self.tap(rid(spinner))
        self.tap(label(account.spinner_label))
        selected = self.get(spinner).find_element(AppiumBy.CLASS_NAME, "android.widget.TextView").text
        self.check(f"{spinner} selection", selected, account.spinner_label, rid(spinner)[1])

    def transfers(self, account):
        return self.history(account, transfers_only=True)

    def history(self, account, *, transfers_only=False):
        self.tap(label(account.name))
        self.get("txt_account_balance")
        xml = self.driver.page_source
        rows = [
            {"title": row["txt_transaction_type_id"],
             "parties": row.get("txt_transaction_info", ""),
             "amount": row.get("txt_transaction_amount", ""),
             "timestamp": row.get("txt_transaction_timestamp", "")}
            for row in self.rows(xml, "lst_transactions", "txt_transaction_type_id")
            if not transfers_only or row["txt_transaction_type_id"].startswith("TRANSFER - ")
        ]
        record(self.run, self.phase, f"{account.name} history", test=self.test,
               locator=rid("lst_transactions")[1], actual=rows,
               png=self.driver.get_screenshot_as_png(), xml=xml)
        self.driver.back()
        self.get("lst_accounts")
        return rows

    def check_balances(self, expected):
        observed = {account.name: str(account.balance) for account in self.accounts().values()}
        self.check("balances in account overview", observed,
                   {name: str(balance) for name, balance in expected.items()}, rid("lst_accounts")[1])

    def check_history(self, sender, receiver, amount, *, histories=None):
        if histories is None:
            sent = self.transfers(sender)
            received = self.transfers(receiver)
        else:
            sent, received = (
                [row for row in histories[account.name] if row["title"].startswith("TRANSFER - ")]
                for account in (sender, receiver)
            )
        expected = {"parties": f"From: {sender.identity} - To: {receiver.identity}",
                    "amount": f"Amount: ${amount:.2f}"}
        for name, rows in ((sender.name, sent), (receiver.name, received)):
            self.check(f"{name} transfer count", len(rows), 1, rid("lst_transactions")[1])
            self.check(f"{name} transfer fields",
                       {key: rows[0][key] for key in expected}, expected)
            self.check(f"{name} transfer reference populated",
                       bool(re.fullmatch(r"TRANSFER - T\d+-T\d+", rows[0]["title"])), True)
        self.check("timestamp agrees across account histories", received[0]["timestamp"],
                   sent[0]["timestamp"])

