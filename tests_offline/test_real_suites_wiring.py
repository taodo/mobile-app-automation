"""Every registered case of every app reaches its first screen access through the real fixtures."""
import json
import subprocess
import sys

import pytest

from mda.catalog import plan
from mda.config import ROOT, app_ids


@pytest.mark.parametrize('app', app_ids())
def test_every_case_reaches_the_device_boundary(app, tmp_path):
    config = json.loads((ROOT / 'apps' / app / 'app.json').read_text(encoding='utf-8'))
    if not any((ROOT / config['tests']).glob('test_*.py')):
        pytest.skip(f'{app} has no cases yet (a freshly onboarded profile)')
    proc = subprocess.run([sys.executable, str(ROOT / 'tests_offline' / 'real_suite_harness.py'), app, str(tmp_path)],
                          capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    summary = tmp_path / 'run' / 'summary.json'
    assert summary.exists(), proc.stdout[-3000:] + proc.stderr[-3000:]
    rows = json.loads(summary.read_text(encoding='utf-8'))
    assert sorted(r['case'] for r in rows) == sorted(plan(app, 'all')['case_ids'])
    broken = {r['case']: r['message'] for r in rows if 'FAKE-BOUNDARY' not in str(r['message'])}
    assert broken == {}
