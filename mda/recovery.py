"""Recovery of a blocked singular lookup: a verified local alternative first, then Hermes Agent when AI is on.

Sits behind telemetry's driver.execute seam (docs/orchestration/M3-CONTRACT.md). It only finds an element: the
adapter performs its own action, and nothing is clicked or repeated here. Nothing is substituted until the same
locator has been missing for BLOCKED_S with no move in between; whatever goes wrong in here, the test gets its
original NoSuchElement.

Only a singular FIND_ELEMENT is ever recovered. This seam cannot tell a positive wait from an absence check, so
the rule for adapters is: check absence with the plural find_elements, which is never recovered (not with
invisibility_of_element_located, which looks up one element).

A substituted element is for actions only: click, send keys, clear, isDisplayed and isEnabled. Any other command
that carries its id anywhere in the params (text, attribute, rect, screenshot, child lookup, a script or gesture
argument, ...) gets the original NoSuchElement, so a substitute can never supply what a business check observes. This
holds until the test ends, also when an ordinary lookup later returns the same id."""
import importlib
import json
import os
import re
from collections import deque
from time import monotonic
from types import SimpleNamespace

from appium.webdriver.mobilecommand import MobileCommand
from selenium.common.exceptions import NoSuchElementException
from selenium.webdriver.remote.command import Command

from mda import knowledge, telemetry
from mda.evidence import record

BLOCKED_S = 5.0  # one locator missing for this long, with no move in between, is blocked
MOVING = telemetry.INTERACTIONS | knowledge.MOVES  # after one of these the screen may be another one
ACTIONS = {Command.CLICK_ELEMENT, Command.SEND_KEYS_TO_ELEMENT, Command.CLEAR_ELEMENT, MobileCommand.CLEAR,
           Command.IS_ELEMENT_ENABLED, MobileCommand.IS_ELEMENT_DISPLAYED}
STRATEGIES = {'id', 'accessibility id', '-android uiautomator', 'xpath'}
RESULTS = {'unavailable': 'UNAVAILABLE', 'failed': 'UNAVAILABLE', 'timeout': 'TIMEOUT', 'invalid': 'INVALID'}


_SECRET_NAME = re.compile(r'(^|_)(API_?KEY|KEY|TOKEN|SECRET|PASSWORD|CREDENTIALS?|PASSWD|AUTHORIZATION)(_|$)', re.I)
_SECRET_FORMAT = re.compile(r'\b(?:sk-[\w-]{8,}|gh[pousr]_[\w-]{8,}|Bearer [\w.+/=-]{8,})', re.I)


def _redactor():
    """hermes_agent's masking; the same rule here when that module cannot be loaded."""
    try:
        return importlib.import_module('mda.hermes_agent')._redactor()
    except Exception:
        secrets = sorted((v for k, v in os.environ.items() if v and _SECRET_NAME.search(k)), key=len, reverse=True)

        def redact(text):
            for secret in secrets:
                text = text.replace(secret, '[MASKED]')
            return _SECRET_FORMAT.sub('[MASKED]', text)

        return redact


def _masked(value, redact):
    if isinstance(value, dict):
        return {k: _masked(v, redact) for k, v in value.items()}
    return redact(value) if isinstance(value, str) else value


class Settings:
    """AI settings and the call budget of one run."""

    def __init__(self, enabled=False, provider=None, model=None, timeout=120, max_calls=3):
        self.enabled, self.provider, self.model = enabled, provider, model
        self.timeout, self.max_calls = timeout, max_calls
        self.calls, self.model_calls, self.involved = 0, 0, False
        self.calls_unknown = False  # a Hermes turn ran but reported no request count

    @classmethod
    def from_env(cls):
        def number(name, default):
            try:
                return int(os.environ.get(name) or default)
            except ValueError:
                raise ValueError(f'{name} must be a whole number') from None  # the value is not echoed

        if os.environ.get('MDA_AI') != '1':
            return cls()  # AI off: the other MDA_AI_* settings are not even read
        return cls(True, os.environ.get('MDA_AI_PROVIDER') or None, os.environ.get('MDA_AI_MODEL') or None,
                   number('MDA_AI_TIMEOUT', 120), number('MDA_AI_MAX_CALLS', 3))


class Recovery:
    """One test. crashed() says whether the app under test has crashed since the test began."""

    def __init__(self, settings, run, test, knowledge_path, build_key, app_id, crashed):
        self.settings, self.run, self.test, self.crashed = settings, run, test, crashed
        self.knowledge_path, self.build_key, self.app_id = knowledge_path, build_key, app_id
        self.episodes = {}   # locator -> its current continuous absence; gone on a move or when it is found
        self.asked = set()   # locators whose one AI call of this test is spent
        self.handed = None   # step number of the last substitution handed out in this test
        self.crash = ''      # what the crash guard confirmed; the verdict takes it even if the test goes on
        self.attempted = False  # any recovery attempt: the verdict then reads the crash buffer whatever happened
        self.substitutes = {}   # element id -> (action, ai, row fields, original error) of what was handed out
        self.missing = None     # the NoSuchElement being recovered
        self.history = deque(maxlen=10)
        self.warned = False

    def sent(self, command, params):
        """Every command of the test, before it runs."""
        if command in MOVING or (command in knowledge.FINDS and 'UiScrollable' in str((params or {}).get('value'))):
            self.episodes.clear()

    def found(self, params):
        self.episodes.pop((params['using'], params['value']), None)
        self.history.append({'using': params['using'], 'value': params['value']})

    def _substituted(self, value):
        """The first substituted element id anywhere in command params (ids, element references, elements)."""
        value = getattr(value, 'id', value)
        if isinstance(value, str):
            return value if value in self.substitutes else None
        if isinstance(value, dict):
            value = [*value, *value.values()]
        if not isinstance(value, (list, tuple)):
            return None
        return next((found for found in map(self._substituted, value) if found is not None), None)

    def refuse(self, command, params):
        """The original NoSuchElement when anything but an action uses a substituted element, else None."""
        element_id = self._substituted(params) if self.substitutes and command not in ACTIONS else None
        if element_id is None:
            return None
        action, ai, fields, error = self.substitutes[element_id]
        reason = 'substituted element used for something other than an action'
        try:
            self._record(action, 'REJECTED', ai, **fields, reason=reason, cached=True,
                         model_calls=0)
        except Exception as err:  # the command is refused whether or not it can be written down
            self._warn(err)
        return error or NoSuchElementException(reason)

    def wants(self, params):
        """False when there is nothing to try, so a run with AI off and nothing learned behaves as before."""
        if knowledge.probing:  # a learned marker being checked: its absence is the answer
            return False
        original = {'using': params['using'], 'value': params['value']}
        return (self.settings.enabled
                or knowledge.alternative(self.knowledge_path, self.build_key, self.app_id, original) is not None
                or getattr(self.episodes.get((params['using'], params['value'])), 'substitute', None) is not None)

    def recover(self, execute, params, error=None):
        """A response for the failed lookup, or None to let the original error through."""
        key, now = (params['using'], params['value']), monotonic()
        episode = self.episodes.setdefault(key, SimpleNamespace(since=now, tried=False, substitute=None))
        if now - episode.since < BLOCKED_S:
            return None
        self.missing = error
        try:
            element = self._element(execute, key, episode)
            return None if element is None else {'value': element}
        except Exception as err:
            self._warn(err)
            return None

    def doubt(self, passed):
        """Why this test's verdict cannot stand because of a substitution, or ''."""
        if self.handed is None:
            return ''
        try:
            lines = (self.run.dir / 'steps.jsonl').read_text(encoding='utf-8').splitlines()
            rows = [json.loads(line) for line in lines]
            checked = any(r.get('test') == self.test and r.get('action') == 'check' and r.get('result') == 'PASS'
                          and r['seq'] > self.handed for r in rows)
        except Exception:
            return 'Cannot establish whether a locator substitution was verified'
        return '' if passed or checked else 'Failed after an unverified locator substitution, so not product evidence'

    def _crashed(self):
        crash = self.crashed()
        if crash:
            self.crash = crash if isinstance(crash, str) else 'crash confirmed during recovery'
        return bool(crash)

    def _element(self, execute, key, episode):
        original = {'using': key[0], 'value': key[1]}
        if episode.substitute:  # same screen: no move since it was found
            action, locator, ai, fields = episode.substitute
            element = self._only(execute, locator)
            if element is None:
                return None
            return self._hand_out(action, element, ai, **fields, cached=True, model_calls=0)
        if not episode.tried:
            element = self._reuse(execute, key, original, episode)
            if element is not None:
                return element
        settings = self.settings
        if not (settings.enabled and key not in self.asked and settings.calls < settings.max_calls):
            return None
        if self._crashed():
            return None
        self.asked.add(key)
        self.attempted = True
        settings.calls += 1
        return self._ask(execute, key, original, episode)

    def _only(self, execute, locator):
        """The element when the locator matches exactly one now."""
        found = execute(Command.FIND_ELEMENTS, dict(locator))['value']
        return found[0] if len(found) == 1 else None

    def _hand_out(self, action, element, ai, **fields):
        """The only way a substitute reaches the test: not after a crash, and always with its own step."""
        if self._crashed():
            self._record(action, 'APP_CRASHED', ai, **fields)
            return None
        self.handed = self._record(action, 'APPLIED' if action == 'ai_recovery' else 'PASS', ai, **fields)
        kept = {k: v for k, v in fields.items() if k in ('original', 'replacement', 'alternative_id', 'source_run',
                                                        'source_seq', 'session_id', 'knowledge_file')}
        self.substitutes[getattr(element, 'id', element)] = (action, ai, kept, self.missing)
        return element

    def _reuse(self, execute, key, original, episode):
        """The verified local alternative, tried once per blocked episode."""
        known = knowledge.alternative(self.knowledge_path, self.build_key, self.app_id, original)
        if not known:
            return None
        episode.tried = self.attempted = True
        replacement = known['replacement']
        fields = {'original': original, 'replacement': replacement, 'alternative_id': known['id'],
                  'source_run': known['source_run'], 'source_seq': known.get('source_seq'),
                  'session_id': known.get('session_id'), 'knowledge_file': str(self.knowledge_path)}
        element = self._only(execute, replacement)
        if element is None:
            result = 'APP_CRASHED' if self._crashed() else 'NOT_MET'
            if result == 'NOT_MET':
                knowledge.reject(self.knowledge_path, self.build_key, known['id'])
            self._record('reuse_locator', result, False, **fields, model_calls=0)
            return None
        element = self._hand_out('reuse_locator', element, False, **fields, model_calls=0)
        if element is not None:
            episode.substitute = ('reuse_locator', replacement, False, fields)
        return element

    def _ask(self, execute, key, original, episode):
        xml = execute(Command.GET_PAGE_SOURCE)['value']
        settings = self.settings
        try:
            suggest = importlib.import_module('mda.hermes_agent').suggest
            answer = suggest(self.app_id, self.build_key, self.test, original, xml,
                             list(self.history),  # oldest first
                             run_dir=self.run.dir, provider=settings.provider, model=settings.model,
                             timeout=settings.timeout)
            status = answer['status']
        except Exception as err:
            answer, status = {'reason': f'hermes_agent failed: {type(err).__name__}'}, 'unavailable'
        usage = answer.get('usage') or {}
        calls = usage.get('api_calls') or 0
        ran = status != 'unavailable' or bool(calls or usage.get('session_id'))
        settings.model_calls += calls
        settings.involved = settings.involved or ran
        # Hermes ran but reported no request count: the run total is unknown, never shown as 0
        settings.calls_unknown = settings.calls_unknown or (ran and not isinstance(usage.get('api_calls'), int))
        self.run.meta(model_calls=settings.model_calls, ai_involved=settings.involved,
                      model_calls_unknown=settings.calls_unknown)

        locator, reason, element = answer.get('locator'), str(answer.get('reason') or ''), None
        result = RESULTS.get(status, 'INVALID')
        if status == 'ok':
            result, element, problem = self._validate(execute, key, locator)
            reason = problem or reason
        fields = {'original': original, 'replacement': locator if isinstance(locator, dict) else None,
                  'session_id': usage.get('session_id')}
        attempt = {'reason': reason[:300], 'usage': usage or None, 'model_calls': calls, 'agent_ran': ran,
                   'ai_evidence': answer.get('evidence')}
        if element is None:
            self._record('ai_recovery', result, ran, **fields, **attempt)
            return None
        element = self._hand_out('ai_recovery', element, True, **fields, **attempt)
        if element is not None:
            episode.substitute = ('ai_recovery', locator, True,
                                  {**fields, 'source_run': self.run.id, 'source_seq': self.handed})
        return element

    def _validate(self, execute, key, locator):
        """(result, element, why it was refused)."""
        if not (isinstance(locator, dict) and all(isinstance(locator.get(k), str) and locator[k]
                                                  for k in ('using', 'value'))):
            return 'INVALID', None, 'no locator in the answer'
        if locator['using'] not in STRATEGIES:
            return 'REJECTED', None, f"strategy not allowed: {locator['using']}"
        if (locator['using'], locator['value']) == key:
            return 'REJECTED', None, 'same as the failed locator'
        if not knowledge.read_only(locator):
            return 'REJECTED', None, 'not a read-only UiSelector chain'
        try:
            element = self._only(execute, {'using': locator['using'], 'value': locator['value']})
        except Exception as err:  # an unusable selector is a refused suggestion
            return 'REJECTED', None, f'lookup failed: {type(err).__name__}'
        if element is None:
            return 'REJECTED', None, 'does not match exactly one element'
        return 'APPLIED', element, None

    def _record(self, action, result, ai, **fields):
        """Everything this module writes leaves through here, masked. Returns the step number."""
        return record(self.run, 'replay', action, result=result, test=self.test, ai_involved=ai,
                      **_masked(fields, _redactor()))

    def _warn(self, err):
        if self.warned:
            return
        self.warned = True
        try:
            self._record('hermes_warning', 'WARNING', False, message=f'recovery failed: {type(err).__name__}')
        except Exception:
            pass  # the warning itself must not reach the test
