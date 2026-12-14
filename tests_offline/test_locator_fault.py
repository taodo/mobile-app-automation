"""The test-only controlled-fault plugin: active only when asked, and gone after its session."""
import importlib
import sys
from pathlib import Path

import pytest
from selenium.common.exceptions import NoSuchElementException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mda import device  # noqa: E402

fault = importlib.import_module('scripts.locator_fault')


class Driver:
    def execute(self, command, params=None):
        return {'value': {'ELEMENT': 'x'}}


@pytest.fixture
def fake_connect(monkeypatch):
    monkeypatch.setattr(device, 'connect', lambda profile, serial: Driver())


def test_inactive_without_target(monkeypatch, fake_connect):
    monkeypatch.delenv('MDA_FAULT_LOCATOR', raising=False)
    before = device.connect
    fault.pytest_configure(None)
    assert device.connect is before
    fault.pytest_unconfigure(None)


def test_breaks_only_the_target_and_restores_after_session(monkeypatch, fake_connect):
    monkeypatch.setenv('MDA_FAULT_LOCATOR', 'id=app:id/target')
    original = device.connect
    fault.pytest_configure(None)
    driver = device.connect(None, None)
    with pytest.raises(NoSuchElementException):
        driver.execute('findElement', {'using': 'id', 'value': 'app:id/target'})
    assert driver.execute('findElements', {'using': 'id', 'value': 'app:id/target'}) == {'value': []}
    assert driver.execute('findElement', {'using': 'id', 'value': 'app:id/other'})['value']
    fault.pytest_unconfigure(None)
    assert device.connect is original
    assert device.connect(None, None).execute('findElement', {'using': 'id', 'value': 'app:id/target'})['value']


def test_secret_in_target_is_masked_in_messages(monkeypatch, fake_connect):
    secret = 'sk-synthetic0123456789abcdef'
    monkeypatch.setenv('OPENAI_API_KEY', secret)
    monkeypatch.setenv('MDA_FAULT_LOCATOR', f'xpath=//*[@text="{secret}"]')
    fault.pytest_configure(None)
    try:
        driver = device.connect(None, None)
        with pytest.raises(NoSuchElementException) as error:
            driver.execute('findElement', {'using': 'xpath', 'value': f'//*[@text="{secret}"]'})
        assert secret not in str(error.value)
        assert secret not in fault._shown(f'xpath=//*[@text="{secret}"]')
    finally:
        fault.pytest_unconfigure(None)
