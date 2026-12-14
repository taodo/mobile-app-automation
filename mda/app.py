"""Deterministic page actions for My Demo App 2.2.0. Locators were observed on the device during
run 20261213T130635805971Z-exploratory. No AI or network fallback: an unknown screen fails the test.
"""
import json
import subprocess
import time
import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path

from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import (NoSuchElementException, StaleElementReferenceException,
                                        TimeoutException, WebDriverException)
from selenium.webdriver.support.ui import WebDriverWait

from mda.evidence import PACKAGE
from mda.verdict import check_fields, own_crash

FOREGROUND = 4
TRANSIENT = (NoSuchElementException, StaleElementReferenceException)


class ProductFailure(AssertionError):
    """A business expectation was not met by the app (not a locator or setup problem)."""


def money(text):
    return Decimal(text.replace('$', '').strip())


def ready_candidate(knowledge, build_key, step):
    """Screen-ready candidate for this exact app build and step, from the file the learner wrote."""
    if not knowledge or not Path(knowledge).exists():
        return None
    data = json.loads(Path(knowledge).read_text(encoding='utf-8'))
    if data.get('app_id') != 'saucelabs':
        return None
    candidates = data.get('builds', {}).get(build_key, {}).get('candidates', {})
    return next((c for c in candidates.values()
                 if c['type'] == 'screen_ready' and c['step'] == step and c['status'] != 'ineffective'), None)


class Adb:
    def __init__(self, path, serial):
        self.base = [path, '-s', serial]

    def __call__(self, *args):
        return subprocess.run([*self.base, *args], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', check=True, timeout=120).stdout


class App:
    def __init__(self, driver, adb, run, test_id, knowledge=None, build_key=None):
        self.driver, self.adb, self.run, self.test_id = driver, adb, run, test_id
        self.knowledge, self.build_key = knowledge, build_key
        self.last_locator = None

    # ---------- evidence ----------
    def record(self, action, result='DONE', shot=False, **fields):
        seq = self.run.next_seq()
        files = []
        if shot:
            try:
                files = self.run.capture(seq, f'{self.test_id}-{action}', self.driver.get_screenshot_as_png(),
                                         self.driver.page_source)
            except WebDriverException as err:
                fields['capture_error'] = str(err)[:200]
        self.run.step(seq=seq, phase='replay', ai_involved=False, test=self.test_id, action=action,
                      result=result, evidence=files, **fields)
        return files

    def crash_log(self):
        log = self.adb('logcat', '-b', 'crash', '-d')
        return log if own_crash(log, PACKAGE) else ''

    def fail_if_crashed(self, doing):
        log = self.crash_log()
        if log:
            cause = next((ln.split('AndroidRuntime: ')[-1] for ln in log.splitlines() if 'Exception' in ln), '')
            raise ProductFailure(f'App crashed while {doing}: {cause}')

    # ---------- primitives ----------
    @staticmethod
    def rid(name):
        return AppiumBy.ID, f'{PACKAGE}:id/{name}'

    def wait(self, condition, what, timeout=20):
        try:
            return WebDriverWait(self.driver, timeout, 0.3, ignored_exceptions=TRANSIENT).until(lambda _: condition())
        except TimeoutException:
            self.fail_if_crashed(f'waiting for {what}')
            raise TimeoutException(f'Timed out waiting for {what}') from None

    def find(self, locator, timeout=20):
        self.last_locator = f'{locator[0]}={locator[1]}'
        return self.wait(lambda: self.driver.find_element(*locator), f'element {locator[1]}', timeout)

    def text(self, name):
        return self.find(self.rid(name)).text

    def tap(self, target):
        locator = self.rid(target) if isinstance(target, str) else target
        self.find(locator).click()
        self.record('tap', locator=f'{locator[0]}={locator[1]}')

    def type(self, name, value):
        element = self.find(self.rid(name))
        element.clear()
        element.send_keys(value)
        self.record('type', locator=name, value=value)

    def check(self, what, actual, expected, timeout=10):
        """Poll actual() until it equals expected, then assert. Records expected vs actual with a screenshot."""
        deadline, seen = time.monotonic() + timeout, None
        while True:
            try:
                seen = actual()
            except (*TRANSIENT, TimeoutException) as err:
                seen = f'<unreadable: {type(err).__name__}>'
            if seen == expected or time.monotonic() > deadline:
                break
            time.sleep(0.3)
        ok = seen == expected
        files = self.record(**check_fields(what, ok, json.loads(json.dumps(expected, default=str)),
                                           json.loads(json.dumps(seen, default=str))),
                            shot=True, locator=self.last_locator)
        if not ok:
            if isinstance(seen, str) and seen.startswith('<unreadable'):
                self.fail_if_crashed(f'checking {what}')
                raise TimeoutException(f'{what}: could not read the screen {seen}')
            raise ProductFailure(f'{what}: expected {expected!r}, got {seen!r}')
        return files

    # ---------- catalog / detail ----------
    def on_catalog(self):
        self.check('catalog title', lambda: self.text('productTV'), 'Products', timeout=30)

    def scroll_into_view(self, ui_selector):
        script = f'new UiScrollable(new UiSelector().scrollable(true).instance(0)).scrollIntoView({ui_selector})'
        return self.find((AppiumBy.ANDROID_UIAUTOMATOR, script))

    def sort_price_ascending(self):
        self.tap('sortIV')
        self.tap('priceAscCL')
        self.check('first product after price sort',
                   lambda: self.driver.find_elements(*self.rid('titleTV'))[0].text, 'Sauce Labs Onesie')

    def tile(self, name, part):
        return AppiumBy.XPATH, (f"//*[android.widget.TextView[@text='{name}']]"
                                f"/*[@resource-id='{PACKAGE}:id/{part}']")

    def catalog_price(self, name):
        """Unit price as listed in the catalog: the source for every expected amount."""
        self.scroll_into_view(f'new UiSelector().text({json.dumps(name)})')
        price = money(self.find(self.tile(name, 'priceTV')).text)
        self.record('read_catalog_price', product=name, value=str(price))
        return price

    def open_product(self, name, check_what='detail product'):
        """Tap a catalog tile and assert the detail title. Uses a screen-ready marker that Hermes learned
        in an earlier run when there is one, and records the screens before/after for the learner."""
        self.scroll_into_view(f'new UiSelector().text({json.dumps(name)})')
        seq = self.run.next_seq()
        before = self.run.capture(seq, f'{self.test_id}-before-open', xml=self.driver.page_source)[0]
        self.record('screen_before', evidence_of='open_product', before=before)
        self.tap(self.tile(name, 'productIV'))
        self.apply_ready_marker('open_product')
        after = self.check(check_what, lambda: self.text('productTV'), name)
        xml = next((f for f in after if f.endswith('.xml')), None)
        if xml:
            self.record('transition', step='open_product', from_screen='catalog', to_screen='product_detail',
                        before=before, after=xml, product=name)

    def apply_ready_marker(self, step):
        """Wait for the learned marker, verify it, and leave a trace. Without a marker nothing changes."""
        found = ready_candidate(self.knowledge, self.build_key, step)
        if not found:
            return
        trace = {'candidate': found['id'], 'marker': found['marker'], 'step': step,
                 'source_run': found['source_run'], 'knowledge_file': str(self.knowledge)}
        locator = (AppiumBy.ID, found['marker'])
        try:
            self.find(locator)
        except ProductFailure:
            self.record('apply_knowledge', 'APP_CRASHED', **trace)
            raise
        except TimeoutException:
            # candidate did not work: say so and carry on with the ordinary check, which still decides
            self.record('apply_knowledge', 'NOT_MET', **trace)
            return
        self.record('apply_knowledge', 'PASS', **trace)

    def add_to_cart(self, name, quantity, unit_price, badge_after):
        self.open_product(name)
        self.check('detail unit price', lambda: money(self.text('priceTV')), unit_price)
        for n in range(2, quantity + 1):
            self.tap('plusIV')
            self.check('detail quantity', lambda: self.text('noTV'), str(n))
        self.check('detail quantity before add', lambda: self.text('noTV'), str(quantity))
        self.tap('cartBt')
        self.check('cart badge', lambda: self.text('cartTV'), str(badge_after))

    def back_to_catalog(self):
        self.driver.back()
        self.record('back')
        self.on_catalog()

    # ---------- cart ----------
    def open_cart(self):
        self.tap('cartRL')
        self.check('cart title', lambda: self.text('productTV'), 'My Cart')

    def _scroll(self, direction):
        area = self.find(self.rid('scrollView'))
        return self.driver.execute_script('mobile: scrollGesture',
                                          {'elementId': area.id, 'direction': direction, 'percent': 0.6})

    def _scroll_top(self):
        for _ in range(10):
            if not self._scroll('up'):
                return

    def cart_lines(self):
        """{title: (unit price, quantity)} for every line, scrolling because lines can be off screen."""
        self._scroll_top()
        lines = {}
        for _ in range(12):
            root = ET.fromstring(self.driver.page_source)
            for rv in root.iter():
                if rv.get('resource-id') != f'{PACKAGE}:id/productRV':
                    continue
                for row in list(rv):
                    got = {n.get('resource-id', '').split('/')[-1]: n.get('text', '') for n in row.iter()}
                    if got.get('titleTV') and got.get('priceTV'):
                        old = lines.get(got['titleTV'], (None, None))
                        qty = int(got['noTV']) if got.get('noTV') else old[1]
                        lines[got['titleTV']] = (money(got['priceTV']), qty)
            if not self._scroll('down'):
                if all(q is not None for _, q in lines.values()):
                    break
        self._scroll_top()
        return lines

    def check_cart(self, expected_lines):
        """expected_lines: {title: (unit_price, qty)}. Expected totals are computed here, never read."""
        count = sum(q for _, q in expected_lines.values())
        total = sum(p * q for p, q in expected_lines.values())
        self.check('cart item count', lambda: self.text('itemsTV'), f'{count} Items')
        self.check('cart total', lambda: money(self.text('totalPriceTV')), total)
        self.check('cart badge', lambda: self.text('cartTV'), str(count))
        self.check('cart lines', self.cart_lines, expected_lines)

    def cart_line_tap(self, title, control):
        locator = (AppiumBy.XPATH, f"//*[@resource-id='{PACKAGE}:id/productRV']/*[.//*[@text='{title}']]"
                                   f"//*[@resource-id='{PACKAGE}:id/{control}']")
        self._scroll_top()
        for _ in range(12):
            if self.driver.find_elements(*locator):
                break
            self._scroll('down')
        self.tap(locator)

    # ---------- checkout ----------
    def login_demo_user(self):
        self.tap('username1TV')
        self.tap('loginBtn')

    def fill_shipping_and_payment(self):
        self.check('shipping step', lambda: self.text('enterShippingAddressTV'), 'Enter a shipping address')
        for name, value in (('fullNameET', 'Demo Buyer'), ('address1ET', '1 Test Street'), ('cityET', 'Testville'),
                            ('zipET', '10000'), ('countryET', 'Vietnam')):
            self.type(name, value)
        self.tap('paymentBtn')
        self.check('payment step', lambda: self.text('enterPaymentMethodTV'), 'Enter a payment method')
        for name, value in (('nameET', 'Demo Buyer'), ('cardNumberET', '4111111111111111'),
                            ('expirationDateET', '03/30'), ('securityCodeET', '123')):
            self.type(name, value)
        self.tap('paymentBtn')
        self.check('review step', lambda: self.text('enterShippingAddressTV'), 'Review your order')
