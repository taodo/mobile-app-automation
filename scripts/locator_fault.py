"""Controlled locator change for demonstrating AI recovery and reuse (M3). Not loaded by normal runs.

Makes one locator stop matching, as if the app had renamed that element, without touching the app or the tests:

    $env:MDA_FAULT_LOCATOR = 'id=<package>:id/<name>'      # exactly as the test asks for it ("using=value")
    $env:PYTEST_ADDOPTS = '-p scripts.locator_fault'
    scripts\run_tests.ps1 -App <app> -Case <id> -AI

The run records `controlled_fault` in run.json so no report can be mistaken for an ordinary run.
"""
import os

from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.remote.command import Command

from mda import device

SINGLE = {Command.FIND_ELEMENT, Command.FIND_CHILD_ELEMENT}
PLURAL = {Command.FIND_ELEMENTS, Command.FIND_CHILD_ELEMENTS}


def _shown(target):
    """The locator as it may appear in messages, reports and run.json: secret-looking values masked."""
    try:
        from mda.hermes_agent import _redactor
        return _redactor()(target)
    except Exception:
        return '[locator hidden]'


def _broken(params, target):
    return bool(target) and f"{(params or {}).get('using')}={(params or {}).get('value')}" == target


_original = None


def pytest_unconfigure(config):
    global _original
    if _original is not None:  # later sessions in the same process connect normally
        device.connect, _original = _original, None


def pytest_configure(config):
    global _original
    target = os.environ.get('MDA_FAULT_LOCATOR', '').strip()
    if not target or _original is not None:
        return
    connect = _original = device.connect

    def faulty_connect(profile, serial):
        driver = connect(profile, serial)
        execute = driver.execute

        def wrapped(command, params=None):
            if command in SINGLE and _broken(params, target):
                raise NoSuchElementException(f'controlled fault: {_shown(target)} no longer matches')
            if command in PLURAL and _broken(params, target):
                return {'value': []}
            return execute(command, params)

        driver.execute = wrapped
        return driver

    device.connect = faulty_connect


def pytest_sessionstart(session):
    state = getattr(session.config, 'mda', None)
    target = os.environ.get('MDA_FAULT_LOCATOR', '').strip()
    if state and target:
        state.run.meta(controlled_fault=_shown(target))
