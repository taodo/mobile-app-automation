"""Exercise real pytest plugin loading with a fake driver and run state."""
import os
import subprocess
import sys

import pytest

from mda.config import ROOT


@pytest.mark.parametrize('enabled', [False, True], ids=['ordinary-replay', 'controlled-replay'])
def test_pytest_applies_and_labels_only_the_explicit_controlled_fault(tmp_path, enabled):
    (tmp_path / 'conftest.py').write_text(
        "from types import SimpleNamespace\n"
        "from mda import device\n"
        "class Driver:\n"
        "    def execute(self, command, params=None):\n"
        "        return {'value': 'present'}\n"
        "device.connect = lambda *args: Driver()\n"
        "def pytest_configure(config):\n"
        "    config.run_metadata = {}\n"
        "    config.mda = SimpleNamespace(run=SimpleNamespace(meta=config.run_metadata.update))\n",
        encoding='utf-8',
    )
    locator = 'id=pkg.demo:id/login'
    metadata = {'controlled_fault': locator} if enabled else {}
    test = tmp_path / 'test_replay.py'
    test.write_text(
        "import pytest\n"
        "from mda import device\n"
        "from selenium.common.exceptions import NoSuchElementException\n"
        "def test_replay(request):\n"
        "    driver = device.connect(None, None)\n"
        "    target = {'using': 'id', 'value': 'pkg.demo:id/login'}\n"
        f"    assert request.config.run_metadata == {metadata!r}\n"
        + ("    with pytest.raises(NoSuchElementException):\n"
           "        driver.execute('findElement', target)\n" if enabled else
           "    assert driver.execute('findElement', target) == {'value': 'present'}\n"),
        encoding='utf-8',
    )
    plugin = 'scripts.locator_fault'
    env = dict(os.environ, PYTHONPATH=str(ROOT), MDA_FAULT_LOCATOR=locator,
               PYTEST_ADDOPTS=f'-p no:{plugin}' if enabled else f'-p {plugin}',
               PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1')
    proc = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'pytest_main.py'), str(test), '--rootdir', str(tmp_path),
         '-p', 'no:cacheprovider', '-p', plugin if enabled else f'no:{plugin}', '-q'],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding='utf-8', timeout=30,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
