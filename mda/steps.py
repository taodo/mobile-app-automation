"""Runtime of generated tests and the action grammar they share with discovery and the review file.

Locators: id=<suffix or full id>, aid=<content-desc>, text=<exact text>, xpath=<expr>.
Steps:    tap <locator> | type <locator> | <value> | scrollto <text> | back | swipe up|down|left|right
Checks:   expect visible <locator> | expect absent <locator> | expect text <locator> = <value>
The expected value of `expect text` is what follows the LAST ` = ` of the line, for every locator kind, so the value
itself cannot contain ` = ` while a locator may.
`{name}` stands for a value of apps/<app_id>/data.txt. It may appear anywhere inside a locator value, a typed value,
a scrollto text or an expected text, and is replaced only on the device.
"""
import functools
import json
import re
from pathlib import Path

import pytest
from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException, WebDriverException
from selenium.webdriver.support import expected_conditions as ec

from mda.config import ROOT, SetupError
from mda.knowledge import original_locators_only
from mda.evidence import record
from mda.screen import Screen
from mda.testing import app_session

SWIPE_DIRECTIONS = ("up", "down", "left", "right")
LOCATOR = re.compile(r'^(id|aid|text|xpath)=(.+)$')
PLACEHOLDER = re.compile(r'\{([A-Za-z0-9_.-]+)\}')


def parse_locator(text):
    """(kind, value), or ValueError."""
    match = LOCATOR.match(text.strip())
    if not match:
        raise ValueError(f'not a locator (id=, aid=, text=, xpath=): {text!r}')
    return match[1], match[2]


def parse_step(text):
    """(action, *arguments) of one step line, or ValueError."""
    text = text.strip()
    if '\n' in text or '\r' in text:
        raise ValueError('a step is one line')
    action, _, rest = text.partition(' ')
    rest = rest.strip()
    if action == 'back' and not rest:
        return ('back',)
    if action == 'swipe' and rest in SWIPE_DIRECTIONS:
        return 'swipe', rest
    if action == 'scrollto' and rest:
        return 'scrollto', rest
    if action == 'tap' and rest:
        parse_locator(rest)
        return 'tap', rest
    if action == 'type':
        match = re.match(r'^(.+?) \|(?: (.*))?$', rest)
        if match:
            parse_locator(match[1])
            return 'type', match[1].strip(), (match[2] or '').strip()
    raise ValueError(f'not a step: {text!r}')


def parse_check(text):
    """(kind, locator, value or None) of one `expect ...` line, or ValueError."""
    text = text.strip()
    match = re.match(r'^expect (visible|absent|text) (.+)$', text)
    if not match or '\n' in text or '\r' in text:
        raise ValueError(f'not a check: {text!r}')
    kind, locator, value = match[1], match[2].strip(), None
    if kind == 'text':
        parts = locator.rsplit(' = ', 1)
        if len(parts) != 2:
            raise ValueError(f"expected 'expect text <locator> = <value>': {text!r}")
        locator, value = parts[0].strip(), parts[1].strip()
    parse_locator(locator)
    return kind, locator, value


def load_data(path):
    """{name: value} of a data file; {} when there is none. Error messages never quote a value."""
    path = Path(path)
    if not path.is_file():
        return {}
    data = {}
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        name, separator, value = line.partition('=')
        if not separator or not PLACEHOLDER.fullmatch('{%s}' % name.strip()):
            raise SetupError(f'{path.name}:{number}: expected name=value')
        data[name.strip()] = value
    return data


def redact(text, data):
    """text with every data value of two or more characters, wherever it occurs, replaced by its {name}."""
    names = {value: name for name, value in data.items() if len(value) >= 2}
    if text is None or not names:
        return text
    kept = '|'.join(re.escape('{%s}' % name) for name in data)  # an existing placeholder is never cut into
    values = '|'.join(re.escape(value) for value in sorted(names, key=len, reverse=True))
    return re.sub(f'({kept})|{values}', lambda match: match[1] or '{%s}' % names[match[0]], text)


def redact_locator(text, data):
    kind, value = parse_locator(text)
    return f'{kind}={redact(value, data)}'


def redact_step(text, data):
    """A valid step line with data values replaced; the action words are never touched."""
    action, *args = parse_step(text)
    if action == 'tap':
        return f'tap {redact_locator(args[0], data)}'
    if action == 'type':
        return f'type {redact_locator(args[0], data)} | {redact(args[1], data)}'
    if action == 'scrollto':
        return f'scrollto {redact(args[0], data)}'
    return text.strip()


def redact_check(text, data):
    kind, locator, value = parse_check(text)
    expected = '' if value is None else f' = {redact(value, data)}'
    return f'expect {kind} {redact_locator(locator, data)}{expected}'


def redact_error(text, data):
    """redact() for error text, which may quote a value JSON- or repr-escaped (selectors, KeyError)."""
    forms = dict(data)
    for name, value in data.items():
        if len(value) < 2:
            continue
        quoted = (json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1])
        escaped = (*quoted, repr(value)[1:-1], value.replace('\\', '\\\\').replace("'", "\\'"),
                   *(repr(form)[1:-1] for form in quoted))
        for number, form in enumerate(dict.fromkeys(escaped)):
            if form != value:
                forms[f'{name}\0{number}'] = form
    # every form is written back as the one {name} it stands for
    return re.sub('\0\\d+}', '}', redact(text, forms)) if text is not None else None


def _masked(method):
    """Whatever a step raises reaches the summary and the report: its message must not carry a data value."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            if redact_error(str(error), self.data) == str(error):
                raise
            raise _without_values(error, self.data) from None

    return wrapper


def _without_values(error, data):
    """The same type where it can be rebuilt from a message, else RuntimeError; no stacktrace or cause."""
    try:
        if isinstance(error, WebDriverException):
            return type(error)(redact_error(error.msg, data))
        return type(error)(redact_error(str(error), data))
    except Exception:
        return RuntimeError(redact_error(str(error), data))


class Steps:
    """One method per grammar action. A wait that fails while acting is inconclusive; a failed expect is not."""

    def __init__(self, driver, run, test, package, data=None, *, timeout=12):
        self.screen = Screen(driver, run, test, package, timeout=timeout)
        self.data = data or {}

    def value(self, text):
        def known(match):
            if match[1] not in self.data:
                raise SetupError(f'No value for {match[0]} in the data file of this app.')
            return self.data[match[1]]

        return PLACEHOLDER.sub(known, text)

    def _locator(self, text):
        kind, value = parse_locator(text)
        value = self.value(value)
        if kind == 'id':
            return (AppiumBy.ID, value) if ':' in value else self.screen.rid(value)
        if kind == 'aid':
            return AppiumBy.ACCESSIBILITY_ID, value
        if kind == 'text':
            return AppiumBy.ANDROID_UIAUTOMATOR, f'new UiSelector().text({json.dumps(value, ensure_ascii=False)})'
        return AppiumBy.XPATH, value

    def _record(self, action, locator=None, actual=None):
        record(self.screen.run, self.screen.phase, action, test=self.screen.test,
               locator=redact(locator, self.data), actual=redact(actual, self.data))

    @_masked
    def tap(self, locator):
        self.screen.wait.until(ec.element_to_be_clickable(self._locator(locator))).click()
        self._record('tap', locator)

    @_masked
    def type(self, locator, value):
        element = self.screen.wait.until(ec.visibility_of_element_located(self._locator(locator)))
        element.click()
        element.clear()
        element.send_keys(self.value(value))
        self._record('enter', locator, value)

    @_masked
    def scrollto(self, text):
        selector = ('new UiScrollable(new UiSelector().scrollable(true).instance(0))'
                    f'.scrollIntoView(new UiSelector().text({json.dumps(self.value(text), ensure_ascii=False)}))')
        self.screen.wait.until(ec.presence_of_element_located((AppiumBy.ANDROID_UIAUTOMATOR, selector)))
        self._record('scrollto', f'text={text}')

    @_masked
    def back(self):
        self.screen.driver.back()
        self._record('back')

    @_masked
    def swipe(self, direction):
        size = self.screen.driver.get_window_rect()
        self.screen.driver.execute_script('mobile: swipeGesture', {
            'left': size['width'] // 5, 'top': size['height'] // 4, 'width': size['width'] * 3 // 5,
            'height': size['height'] // 2, 'direction': direction, 'percent': 0.8})
        self._record(f'swipe {direction}')

    @_masked
    @original_locators_only()
    def expect(self, kind, locator, value=None):
        """kind: visible | absent | text. Mismatch: ProductFailure with screenshot and hierarchy."""
        target = self._locator(locator)
        if kind == 'visible':
            wanted, name = 'visible', f'visible {locator}'
            actual = 'visible' if self._settles(ec.visibility_of_element_located(target)) else 'absent'
        elif kind == 'absent':
            wanted, name = 'absent', f'absent {locator}'
            actual = 'absent' if self._settles(ec.invisibility_of_element_located(target)) else 'visible'
        elif kind == 'text' and value is not None:
            wanted, name = self.value(value), f'text {locator}'
            seen = [None]

            def matches(driver):
                element = driver.find_element(*target)
                seen[0] = element.text if element.is_displayed() else None
                return seen[0] == wanted

            self._settles(matches)
            actual = seen[0]
        else:
            raise ValueError(f'unknown expectation: {kind}')
        shown, expected = redact(actual, self.data), redact(wanted, self.data)
        if actual != wanted and shown == expected:
            shown = f'{shown} (differs)'
        self.screen.check(redact(name, self.data), shown, expected, redact(locator, self.data))

    def _settles(self, condition):
        try:
            self.screen.wait.until(condition)
            return True
        except (TimeoutException, StaleElementReferenceException):
            return False


@pytest.fixture
def app(request):
    """Clean app, a driver and the app's demo data for one generated test."""
    marker = request.node.get_closest_marker('origin')
    required = marker.kwargs.get('rule_build') if marker else None
    if required:
        installed = request.config.mda.build_key.split('|', 1)[1].split(' (', 1)[0]
        if installed != required:
            raise SetupError(f'Rule approved for version {required}, installed {installed}. '
                             'Review the rules for this version and export the case again.')
    with app_session(request) as session:
        app_id = session.profile['app_id']
        yield Steps(session.driver, session.run, session.test, session.profile['package'],
                    load_data(ROOT / 'apps' / app_id / 'data.txt'))
