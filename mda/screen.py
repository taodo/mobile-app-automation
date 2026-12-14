"""Screen primitives an app adapter may build on. Screen ids and business flows belong to the adapter."""
from appium.webdriver.common.appiumby import AppiumBy
from selenium.webdriver.support import expected_conditions as ec
from selenium.webdriver.support.ui import WebDriverWait

from mda.evidence import record
from mda.verdict import ProductFailure, check_fields


class Screen:
    def __init__(self, driver, run, test, package, *, phase="replay", timeout=12):
        self.driver, self.run, self.test = driver, run, test
        self.package, self.phase = package, phase
        self.wait = WebDriverWait(driver, timeout)

    def rid(self, name):
        return AppiumBy.ID, f"{self.package}:id/{name}"

    def get(self, name):
        return self.wait.until(ec.visibility_of_element_located(self.rid(name)))

    def tap(self, locator):
        self.wait.until(ec.element_to_be_clickable(locator)).click()
        record(self.run, self.phase, "tap", test=self.test, locator=f"{locator[0]}={locator[1]}")

    def fill(self, name, value):
        element = self.get(name)
        element.click()
        element.clear()
        element.send_keys(value)
        record(self.run, self.phase, "enter", test=self.test, locator=self.rid(name)[1],
               actual="<demo password>" if "password" in name else value)

    def check(self, name, actual, expected, locator=None):
        """One business check: recorded with screenshot and hierarchy, ProductFailure when it differs."""
        equal = actual == expected
        record(self.run, self.phase, **check_fields(name, equal, expected, actual),
               test=self.test, locator=locator, label=name,
               png=self.driver.get_screenshot_as_png(), xml=self.driver.page_source)
        if not equal:
            raise ProductFailure(f"{name}: expected {expected!r}, observed {actual!r}")
