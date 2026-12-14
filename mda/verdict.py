"""Verdict, assertion-record and crash rules shared by both apps. No device access of its own."""
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException, TimeoutException

# What an ordinary wait raises when the screen never shows. Other Appium errors are never product evidence.
WAIT_ERRORS = (TimeoutException, NoSuchElementException, StaleElementReferenceException)


class ProductFailure(AssertionError):
    """A business expectation was not met by the app (not a locator or setup problem)."""


def check_fields(name, ok, expected, actual):
    """Step row of one business check; the learner takes the failure identity from it."""
    return {'action': 'check', 'check': name, 'result': 'PASS' if ok else 'FAIL', 'expected': expected,
            'actual': actual}


def open_crash_window(adb):
    """Empty the crash buffer: whatever is in it afterwards happened during the current test."""
    adb('logcat', '-b', 'crash', '-c')


def own_crash(log, package):
    """The part of a crash buffer that proves a crash of this package, else ''."""
    java = ['FATAL EXCEPTION:' + block for block in log.split('FATAL EXCEPTION:')[1:]
            if f'Process: {package},' in block]
    if java:
        return '\n'.join(java)
    # Native crash: keep only this package's tombstone, never another process's Java crash in the same buffer.
    native = '\n'.join(line for line in log.splitlines() if 'AndroidRuntime' not in line)
    return '\n'.join(block for block in native.split('*** *** ***') if f'>>> {package} <<<' in block)


def classify(phase, error, product, crashed):
    """Status of one failed phase. product: that app's ProductFailure. crashed(): own_crash() of this window."""
    if phase != 'teardown' and isinstance(error, (product, *WAIT_ERRORS)) and crashed():
        return 'FAIL_PRODUCT'
    if phase == 'call' and isinstance(error, product):
        return 'FAIL_PRODUCT'
    return 'ERROR_INCONCLUSIVE'  # locator, setup or infrastructure: not evidence about the product


def error_message(error):
    lines = str(error).strip().splitlines()
    return lines[0][:600] if lines and lines[0].strip() != 'Message:' else type(error).__name__


def add_phase(results, base, phase, status, message=None):
    """Fold one reported phase into the single row of a test. results: {test name: row}."""
    row = results.get(base['test'])
    if phase != 'teardown' or row is None:
        results[base['test']] = {**base, 'status': status, 'message': message}
        return
    if status != 'ERROR_INCONCLUSIVE':
        return
    row['teardown_error'] = message  # secondary: never replaces a product failure or an earlier error
    if row['status'] == 'PASS':
        row.update(status=status, call_status='PASS', message=f'teardown failed after a passing call: {message}')
