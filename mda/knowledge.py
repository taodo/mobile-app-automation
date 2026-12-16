"""Applying what Hermes learned (scripts/learn.py writes it) and observing what it can learn next.
Any adapter may use it; Observer works for every adapter through the one driver.execute seam."""
import json
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from appium.webdriver.common.appiumby import AppiumBy
from appium.webdriver.mobilecommand import MobileCommand
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.remote.command import Command

from mda.evidence import record
from mda.verdict import ProductFailure

FINDS = {Command.FIND_ELEMENT, Command.FIND_ELEMENTS, Command.FIND_CHILD_ELEMENT, Command.FIND_CHILD_ELEMENTS}
# Commands that may move the screen between two clicks: what was captured or expected no longer lines up.
MOVES = {Command.W3C_EXECUTE_SCRIPT, Command.W3C_EXECUTE_SCRIPT_ASYNC, Command.W3C_ACTIONS, MobileCommand.ACTIVATE_APP,
         MobileCommand.TERMINATE_APP, MobileCommand.BACKGROUND, MobileCommand.PRESS_KEYCODE, MobileCommand.LONG_PRESS_KEYCODE,
         MobileCommand.KEY_EVENT, MobileCommand.SHAKE, MobileCommand.LOCK, MobileCommand.UNLOCK, MobileCommand.SET_SCREEN_ORIENTATION,
         MobileCommand.SWITCH_TO_CONTEXT, Command.GET, Command.REFRESH}
_not_met = set()  # (knowledge file, build, candidate or alternative) that already failed in this process
probing = 0  # > 0 inside a marker or business check: recovery must not answer for it


@contextmanager
def original_locators_only():
    global probing
    probing += 1
    try:
        yield
    finally:
        probing -= 1


def reject(knowledge, build_key, knowledge_id):
    _not_met.add((str(knowledge), build_key, knowledge_id))


_SELECTOR = (r'new\s+UiSelector\(\)(?:\s*\.\s*(?!scroll)[A-Za-z]\w*\s*'
             r'\(\s*(?:-?\d+|true|false)?\s*\))*')  # one chain; strings and nested chains are collapsed to 0 first


def read_only(locator):
    """False for a locator that could act on the screen when it is looked up: -android uiautomator is code, so
    only a chain of new UiSelector() calls passes (no UiScrollable, no scroll* method, nothing else)."""
    if locator['using'] != '-android uiautomator':
        return True
    code = re.sub(r'"(?:[^"\\]|\\.)*"', '0', locator['value'].strip().removesuffix(';'))
    inner, count = re.compile(rf'\(\s*{_SELECTOR}\s*\)'), 1
    while count:
        code, count = inner.subn('(0)', code)
    return re.fullmatch(_SELECTOR, code) is not None


def alternative(knowledge, build_key, app_id, original):
    """Verified replacement of a locator for this exact app and build, from the file the learner wrote."""
    if os.environ.get('MDA_HERMES', '').lower() == 'off':
        return None
    try:
        return next((a for a in _build(knowledge, build_key, app_id).get('locator_alternatives', {}).values()
                     if a['status'] == 'verified' and a['original'] == original
                     and all(isinstance(a['replacement'][k], str) for k in ('using', 'value'))
                     and read_only(a['replacement']) and a['id'] and a['source_run'] and (str(knowledge), build_key, a['id']) not in _not_met), None)
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None


class _Found(dict):
    """A candidate that remembers its rejection key, for the adapter calls that pass no build."""
    key = None


def ready_candidate(knowledge, build_key, step, app_id):
    """Screen-ready candidate for this exact app, build and step, from the file the learner wrote."""
    if os.environ.get('MDA_HERMES', '').lower() == 'off':  # measuring without Hermes: no adapter may apply either
        return None
    try:
        candidates = _build(knowledge, build_key, app_id).get('candidates', {})
        found = _usable({k: c for k, c in candidates.items()
                         if (str(knowledge), build_key, c.get('id')) not in _not_met}, step)
        if not found:
            return None
        found = _Found(found)
        found.key = (str(knowledge), build_key, found['id'])
        return found
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None  # a damaged file means no knowledge, never a failed test


def _build(knowledge, build_key, app_id):
    """What the learner knows about this exact app and build; {} when nothing."""
    if not knowledge or not Path(knowledge).exists():
        return {}
    data = json.loads(Path(knowledge).read_text(encoding='utf-8'))
    if data.get('app_id') != app_id:
        return {}
    return data.get('builds', {}).get(build_key, {})


def _usable(candidates, step):
    return next((c for c in candidates.values() if isinstance(c, dict)
                 and all(isinstance(c.get(k), str) and c[k] for k in ('id', 'marker', 'step', 'source_run'))
                 and c.get('type') == 'screen_ready' and c['step'] == step and c.get('status') != 'ineffective'), None)


def _trace(record, *args, **fields):
    """The apply_knowledge row is evidence only: failing to write it (a full disk, say) fails no test."""
    try:
        record(*args, **fields)
    except Exception:
        pass


def apply_ready_marker(found, step, knowledge, find, record):
    """Wait for the learned marker, verify it, and leave a trace. Without a candidate nothing changes.
    find(locator) waits for an element; record(action, result, **fields) writes a step."""
    if not found:
        return
    trace = {'candidate': found['id'], 'marker': found['marker'], 'step': step,
             'source_run': found['source_run'], 'knowledge_file': str(knowledge)}
    try:
        with original_locators_only():
            find((AppiumBy.ID, found['marker']))
    except ProductFailure:
        _trace(record, 'apply_knowledge', 'APP_CRASHED', **trace)
        raise
    except TimeoutException:
        # candidate did not work: say so and carry on with the ordinary check, which still decides
        _not_met.add(getattr(found, 'key', None))  # later tests of this run do not wait for it again
        _trace(record, 'apply_knowledge', 'NOT_MET', **trace)
        return
    except WebDriverException:
        # the lookup itself failed, which says nothing about the marker: the ordinary check carries on
        _trace(record, 'apply_knowledge', 'ERROR', **trace)
        return
    _trace(record, 'apply_knowledge', 'PASS', **trace)


class Observer:
    """Follows the clicks of one test. A step id is "<previous clicked locator>><clicked locator>".
    Its screen before is read just before the click, its screen after just before the next click or back,
    so nothing is read while a transient message may be showing. It issues lookups only, inside tele.own(),
    and swallows its own errors."""

    def __init__(self, driver, tele, run, test, knowledge_path, build_key, app_id, wait=0, poll=0.2):
        self.driver, self.tele, self.run, self.test = driver, tele, run, test
        self.knowledge_path, self.build_key, self.wait, self.poll = knowledge_path, build_key, wait, poll
        self.elements, self.last = {}, None  # element id -> locator; previous clicked locator
        self.upcoming = None   # (step, screen before) of the click being issued
        self.pending = None    # (step, screen before) waiting for its screen after
        self.due = None        # learned candidate to verify before the next click or back
        self.warned = False
        self.candidates, self.observed = {}, set()
        try:
            build = _build(knowledge_path, build_key, app_id)
            self.candidates, self.observed = dict(build.get('candidates', {})), set(build.get('observed_steps', []))
        except Exception as err:
            self._warn(err)

    def before(self, command, params):
        try:
            params = params or {}
            if command in MOVES or 'execute' in command.lower() or (command in FINDS and 'UiScrollable' in str(params.get('value'))):
                self.upcoming = self.pending = self.due = None
            elif command in (Command.CLICK_ELEMENT, Command.GO_BACK):
                self._before_action(command, params)
        except Exception as err:
            self.upcoming = self.pending = self.due = None
            self._warn(err)

    def after(self, command, params, response):
        try:
            if command in FINDS:
                found = response['value']
                for element in found if isinstance(found, list) else [found]:
                    self.elements[element.id] = f"{params['using']}={params['value']}"
            elif command == Command.CLICK_ELEMENT:
                locator = self.elements.get(params.get('id'))
                if locator and self.last:
                    self.due = self._candidate(f'{self.last}>{locator}')
                self.pending, self.upcoming, self.last = self.upcoming, None, locator
        except Exception as err:
            self._warn(err)

    def _candidate(self, step):
        found = _usable(self.candidates, step)
        if found and (str(self.knowledge_path), self.build_key, found['id']) not in _not_met:
            return found
        return None

    def _before_action(self, command, params):
        pending, due, self.pending, self.due, self.upcoming = self.pending, self.due, None, None, None
        if due:
            self._apply(due)
        step = None
        if command == Command.CLICK_ELEMENT:
            locator = self.elements.get(params.get('id'))
            if locator and self.last and f'{self.last}>{locator}' not in self.observed:
                step = f'{self.last}>{locator}'
        if not (pending or step):
            return
        with self.tele.own():
            screen = self.driver.page_source
        if pending:
            seq = self.run.next_seq()
            before = self.run.capture(seq, 'hermes-before', xml=pending[1])[0]
            after = self.run.capture(seq, 'hermes-after', xml=screen)[0]
            self.run.step(seq=seq, phase='replay', ai_involved=False, test=self.test, action='transition',
                          result='DONE', auto=True, step=pending[0], before=before, after=after, evidence=[before, after])
        if step:
            self.upcoming = (step, screen)

    def _apply(self, found):
        """One look by default: the next target is already located, so a stale marker must not hold its click."""
        try:
            with self.tele.own():
                deadline = time.monotonic() + self.wait
                while True:
                    present = bool(self.driver.find_elements(AppiumBy.ID, found['marker']))
                    if present or time.monotonic() >= deadline:
                        break
                    time.sleep(self.poll)
            result = 'PASS' if present else 'NOT_MET'
        except Exception:
            result = 'ERROR'  # could not look: neither proves nor disproves the marker
        if result == 'NOT_MET':
            _not_met.add((str(self.knowledge_path), self.build_key, found['id']))
        _trace(record, self.run, 'replay', 'apply_knowledge', result=result, test=self.test,
               ai_involved=False, candidate=found['id'], marker=found['marker'], step=found['step'],
               source_run=found['source_run'], knowledge_file=str(self.knowledge_path))

    def _warn(self, err):
        if self.warned:
            return
        self.warned = True
        try:
            record(self.run, 'replay', 'hermes_warning', result='WARNING', test=self.test,
                   message=f'{type(err).__name__}: {err}'[:300])
        except Exception:
            pass  # the warning itself must not reach the test
