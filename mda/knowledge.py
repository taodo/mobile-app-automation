"""Applying what Hermes learned (scripts/learn.py writes it). Any adapter may use it."""
import json
from pathlib import Path

from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import TimeoutException

from mda.verdict import ProductFailure


def ready_candidate(knowledge, build_key, step, app_id):
    """Screen-ready candidate for this exact app, build and step, from the file the learner wrote."""
    if not knowledge or not Path(knowledge).exists():
        return None
    data = json.loads(Path(knowledge).read_text(encoding='utf-8'))
    if data.get('app_id') != app_id:
        return None
    candidates = data.get('builds', {}).get(build_key, {}).get('candidates', {})
    return next((c for c in candidates.values()
                 if c['type'] == 'screen_ready' and c['step'] == step and c['status'] != 'ineffective'), None)


def apply_ready_marker(found, step, knowledge, find, record):
    """Wait for the learned marker, verify it, and leave a trace. Without a candidate nothing changes.
    find(locator) waits for an element; record(action, result, **fields) writes a step."""
    if not found:
        return
    trace = {'candidate': found['id'], 'marker': found['marker'], 'step': step,
             'source_run': found['source_run'], 'knowledge_file': str(knowledge)}
    try:
        find((AppiumBy.ID, found['marker']))
    except ProductFailure:
        record('apply_knowledge', 'APP_CRASHED', **trace)
        raise
    except TimeoutException:
        # candidate did not work: say so and carry on with the ordinary check, which still decides
        record('apply_knowledge', 'NOT_MET', **trace)
        return
    record('apply_knowledge', 'PASS', **trace)
