"""Best-effort timing around the WebDriver command seam."""
import logging
from contextlib import contextmanager
from time import perf_counter

from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.remote.command import Command

LOOKUPS = {
    Command.FIND_ELEMENT, Command.FIND_ELEMENTS, Command.FIND_CHILD_ELEMENT, Command.FIND_CHILD_ELEMENTS,
    Command.FIND_ELEMENT_FROM_SHADOW_ROOT, Command.FIND_ELEMENTS_FROM_SHADOW_ROOT,
}
INTERACTIONS = {
    Command.CLICK_ELEMENT, Command.CLEAR_ELEMENT, Command.SEND_KEYS_TO_ELEMENT, Command.GO_BACK,
    Command.W3C_ACTIONS, Command.W3C_CLEAR_ACTIONS, Command.W3C_EXECUTE_SCRIPT,
    Command.W3C_EXECUTE_SCRIPT_ASYNC, 'pressKeyCode', 'longPressKeyCode', 'swipe', 'tap',
}
EVIDENCE = {Command.SCREENSHOT, Command.ELEMENT_SCREENSHOT, Command.GET_PAGE_SOURCE}
CATEGORIES = ('reset_s', 'session_s', 'lookup_s', 'interaction_s', 'evidence_s',
              'other_driver_s', 'hermes_s', 'quit_s')
_warned = set()
_log = logging.getLogger(__name__)


@contextmanager
def protect(operation):
    """Keep optional instrumentation failures out of the pytest and driver paths."""
    try:
        yield
    except Exception as error:
        if operation not in _warned:
            _warned.add(operation)
            _log.warning('%s failed (%s)', operation, type(error).__name__)


def _category(command):
    if command in LOOKUPS:
        return 'lookup_s'
    if command in INTERACTIONS:
        return 'interaction_s'
    if command in EVIDENCE:
        return 'evidence_s'
    if command in {Command.QUIT, Command.DELETE_SESSION}:
        return 'quit_s'
    return 'other_driver_s'


class Telemetry:
    def __init__(self, observer=None):
        self.observer = observer
        self.recovery = None
        self._owned = False
        self._times = dict.fromkeys(CATEGORIES, 0.0)
        self._phases = dict.fromkeys(('setup_s', 'call_s', 'teardown_s'), 0.0)
        self._lookups = self._failed_lookups = self._wait_timeouts = 0
        self._started = self._phase_start = self._phase_stop = None
        with protect('Telemetry clock'):
            self._started = perf_counter()

    @contextmanager
    def measure(self, category):
        start = None
        with protect('Telemetry clock'):
            accounted = sum(self._times.values())
            start = perf_counter()
        try:
            yield
        finally:
            with protect('Telemetry clock'):
                if start is not None:
                    elapsed = perf_counter() - start
                    nested = sum(self._times.values()) - accounted
                    self._times[category] += max(0.0, elapsed - nested)

    @contextmanager
    def own(self):
        """Time the outermost Hermes scope, including its commands and polling sleeps."""
        if self._owned:
            yield
            return
        self._owned = True
        try:
            with self.measure('hermes_s'):
                yield
        finally:
            self._owned = False

    def _notify(self, hook, *args):
        with protect(f'Hermes observer {hook}'):
            callback = getattr(self.observer, hook, None)
            if callback is not None:
                with self.own():
                    callback(*args)

    def _execute(self, execute, command, params):
        if self._owned:
            return execute(command, params)

        category = 'other_driver_s'
        with protect('Telemetry command classification'):
            category = _category(command)
            if category == 'lookup_s':
                self._lookups += 1

        with protect('Recovery moves'):
            if self.recovery:
                self.recovery.sent(command, params)
        refused = None
        with protect('Recovery reads'):
            if self.recovery:
                refused = self.recovery.refuse(command, params)
        if refused is not None:
            raise refused
        self._notify('before', command, params)
        try:
            with self.measure(category):
                response = execute(command, params)
        except NoSuchElementException as missing:
            with protect('Telemetry lookup result'):
                if category == 'lookup_s':
                    self._failed_lookups += 1
            response = self._recover(execute, command, params, missing)
            if response is None:
                raise
        else:
            with protect('Telemetry lookup result'):
                if category == 'lookup_s' and (not response or not response.get('value')):
                    self._failed_lookups += 1
            with protect('Recovery history'):
                if self.recovery and command == Command.FIND_ELEMENT:
                    self.recovery.found(params)
        self._notify('after', command, params, response)
        return response

    def _recover(self, execute, command, params, missing):
        """Only a failed singular lookup can be recovered; None keeps the original error."""
        with protect('Recovery'):
            if command == Command.FIND_ELEMENT and self.recovery and self.recovery.wants(params):
                with self.own():
                    return self.recovery.recover(execute, params, missing)
        return None

    def phase(self, report, call):
        self._phases[f'{report.when}_s'] = report.duration
        if self._phase_start is None:
            self._phase_start = report.start
        self._phase_stop = report.stop
        if report.failed and isinstance(call.excinfo.value, TimeoutException):
            self._wait_timeouts = 1

    def data(self):
        accounted = sum(self._times.values())
        total = 0.0
        with protect('Telemetry clock'):
            if self._phase_start is not None:
                total = self._phase_stop - self._phase_start
            elif self._started is not None:
                total = perf_counter() - self._started
        total = max(total, sum(self._phases.values()), accounted)
        return {
            'total_s': total, **self._phases, **self._times, 'idle_s': total - accounted,
            'lookups': self._lookups, 'failed_lookups': self._failed_lookups,
            'wait_timeouts': self._wait_timeouts,
        }


def attach(driver, observer=None, *, timing=None):
    """Wrap execute once per driver, optionally using timing started before the connection."""
    tele = timing if timing is not None else Telemetry()
    with protect('Telemetry driver attachment'):
        original = driver.execute
        existing = getattr(original, '_mda_telemetry', None)
        if existing is not None:
            if observer is not None:
                existing.observer = observer
            return existing

        def execute(driver_command, params=None):
            return tele._execute(original, driver_command, params)

        execute._mda_telemetry = tele
        driver.execute = execute
        tele.observer = observer
    return tele