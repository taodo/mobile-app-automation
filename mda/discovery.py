"""Assisted discovery: Hermes proposes one action per turn, the runner validates it and drives Appium.

    python -m mda.discovery --app ID --charter TEXT [--rules FILE]... [--data FILE] [--steps 20] [--calls 25]
                            [--timeout 120] [--provider P] [--model M]

Needs MDA_SERIAL and MDA_APPIUM. Prints the run id. Exit 0 also on an early stop (recorded in
discovery.json), 2 when it cannot start.

Every data value of 2 or more characters is replaced by {name}, also inside longer text and ignoring case,
in all screen attributes and in the text of prompts, stored screen XML, discovery.json and hermes-N.json.
Values of 1 character are NOT masked: they would blot out most of any screen. Not data, so kept: the app's
resource-id prefix, grammar keywords and result codes. Screenshots show the screen as it was.
"""
import argparse
import base64
import json
import os
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

from mda import hermes_agent
from mda.apk import Adb
from mda.config import ROOT, SetupError, load
from mda.evidence import Run, now
from mda.steps import load_data, parse_check
from mda.verdict import open_crash_window, own_crash
from scripts import explore

ACTIONS = ('tap', 'type', 'scrollto', 'back', 'swipe', 'done')
_NAME = r'[A-Za-z0-9_.-]+'
_PLACEHOLDER = re.compile(r'\{(' + _NAME + r')\}')
_LOCATOR = r'(?:id|aid|text|xpath)=.+'
_CHECK_HEAD = re.compile(r'(expect (?:visible|absent|text) (?:(?:id|aid|text|xpath)=)?)(.*)')


def masker(data, package=None):
    """A function replacing every data value of 2 or more characters in a text with its {name}.

    Existing {name} placeholders and the app's resource-id prefix are identity, not data: they stay.
    """
    values = sorted(((value, name) for name, value in data.items() if len(value) > 1),
                    key=lambda item: -len(item[0]))
    if not values:
        return lambda text: text
    keep = ['[MASKED]', *('{%s}' % name for name in data)] + ([f'{package}:id/'] if package else [])
    parts, names = [], []
    for value, name in values:
        # Error messages quote selectors JSON-escaped, so that form is hidden too.
        for form in dict.fromkeys((value, json.dumps(value)[1:-1])):
            parts.append(re.escape(form))
            names.append(name)
    pattern = re.compile('|'.join([f"(?:{'|'.join(map(re.escape, keep))})", *(f'({part})' for part in parts)]), re.I)
    return lambda text: pattern.sub(
        lambda found: '{%s}' % names[found.lastindex - 1] if found.lastindex else found[0], text)


def load_rules(paths, build):
    if not paths:
        return {'rules': [], 'conflicts': [], 'errors': []}
    from mda import rules
    return rules.load(paths, build)


def _fill(text, data):
    return _PLACEHOLDER.sub(lambda found: data.get(found[1], found[0]), text)


def _find(root, locator, package):
    """Screen elements a locator matches. ValueError for an xpath that cannot be checked here."""
    kind, value = locator.split('=', 1)
    if kind == 'xpath':
        try:
            return root.findall('.' + value if value.startswith('/') else value)
        except (SyntaxError, KeyError):
            raise ValueError('unsupported xpath; use attribute predicates such as //*[@text="x"]') from None
    if kind == 'id' and ':' not in value:
        value = f'{package}:id/{value}'
    attribute = {'id': 'resource-id', 'aid': 'content-desc', 'text': 'text'}[kind]
    return [node for node in root.iter() if node.get(attribute) == value]


def check_action(action, xml, package, data):
    """(None, matched element or None) when the action may be executed, else (reason, None)."""
    name, locator, value = action['action'], action['locator'], action['value']
    kind, _, target = locator.partition('=')
    mask = masker(data, package)
    given = [target if name in ('tap', 'type') else locator, '' if name == 'swipe' else value]
    if any(mask(part) != part for part in given):  # first, so that no later reason can quote one
        return 'locator or value contains a data value; write its {name} instead', None
    if name not in ACTIONS:
        return 'unknown action', None
    if any(char in locator + value for char in '\r\n') or ' | ' in locator:
        return 'locator and value must be single-line, and the locator must not contain " | "', None
    unknown = [found for found in _PLACEHOLDER.findall(locator + ' ' + value) if found not in data]
    if unknown:
        return f'unknown data name {{{unknown[0]}}}', None
    if name == 'type' and not value:
        return 'type needs a value', None
    if name == 'scrollto' and not value:
        return 'scrollto needs the exact text', None
    if name == 'swipe' and value not in ('up', 'down'):
        return 'swipe needs up or down', None
    if name not in ('tap', 'type'):
        return None, None
    if not re.fullmatch(_LOCATOR, locator):
        return 'locator must be id=, aid=, text= or xpath=', None
    try:
        matches = _find(ElementTree.fromstring(xml), _fill(locator, data), package)
    except ValueError as error:
        return str(error), None
    return (None, matches[0]) if matches else ('locator is not on the current screen', None)


def _step_text(action, mask):
    """The grammar line of an action, its keywords intact."""
    name, locator, value = action['action'], action['locator'], action['value']
    kind, separator, target = locator.partition('=')
    locator = kind + separator + mask(target)
    if name == 'tap':
        return f'tap {locator}'
    if name == 'type':
        return f'type {locator} | {mask(value)}'
    if name == 'scrollto':
        return f'scrollto {mask(value)}'
    if name == 'swipe':
        return f"swipe {value if value in ('up', 'down') else mask(value)}"
    return name if name in ACTIONS else mask(name)


def _masked_screen(xml, mask):
    """The hierarchy with data values replaced and password text hidden: what is stored and prompted."""
    root = ElementTree.fromstring(xml)
    for node in root.iter():
        secret = node.get('password') == 'true'
        for key, value in node.attrib.items():
            node.set(key, '[MASKED]' if secret and value and key in ('text', 'content-desc') else mask(value))
    return ElementTree.tostring(root, encoding='unicode')


def _short_ids(xml, package):
    root = ElementTree.fromstring(xml)
    for node in root.iter():
        if node.get('resource-id'):
            node.set('resource-id', node.get('resource-id').removeprefix(package + ':id/'))
    return ElementTree.tostring(root, encoding='unicode')


def _visible_texts(xml):
    texts = (node.get(key) for node in ElementTree.fromstring(xml).iter() for key in ('text', 'content-desc'))
    return list(dict.fromkeys(text for text in texts if text))


def _line(value, mask):
    return ' '.join(mask(value).split()) if isinstance(value, str) else ''


def _masked_check(check, mask):
    """Mask the locator and expected value of a proposed check, never its keywords."""
    check = ' '.join(check.split()) if isinstance(check, str) else ''
    found = _CHECK_HEAD.fullmatch(check)
    return found[1] + mask(found[2]) if found else mask(check)


def _readable(check):
    try:
        parse_check(check)
    except ValueError:
        return False
    return ' | ' not in check  # the review file puts the source of a check after " | "


def _proposals(cases, done, rule_ids, mask):
    """Keep every usable draft; what cannot be accepted becomes a question that blocks its export."""
    proposals = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        questions = [_line(item, mask) for item in case.get('questions') or [] if _line(item, mask)] \
            if isinstance(case.get('questions'), list) else []
        given = case.get('steps') if isinstance(case.get('steps'), list) else []
        steps = [seq for seq in given if type(seq) is int and seq in done]
        if not steps or len(steps) != len(given):
            questions.append(_line(f'Proposed steps {given} are not all completed steps of this run; '
                                   'which steps does this case need?', mask))
        expects = []
        for item in case.get('expects') if isinstance(case.get('expects'), list) else []:
            check = _masked_check(item.get('check'), mask) if isinstance(item, dict) else ''
            if not _readable(check):
                questions.append(f'Proposed check could not be read: {check or _line(str(item), mask)}')
                continue
            rule = item.get('rule')
            expects.append({'check': check, 'rule': rule if isinstance(rule, str) and rule in rule_ids else None,
                            'reason': _line(item.get('reason'), mask)})
        proposals.append({'title': _line(case.get('title'), mask) or 'Untitled case',
                          'goal': _line(case.get('goal'), mask), 'steps': steps, 'expects': expects,
                          'questions': questions})
    return proposals


class _Discovery:
    def __init__(self, profile, serial, charter, data, rule_paths, hermes):
        self.app, self.package = profile['app_id'], profile['package']
        self.charter, self.data, self.mask = charter, data, masker(data, self.package)
        self.hermes = hermes
        self.api_calls = []
        self.seen = {}  # seq of a DONE step -> visible texts after it
        self.screen = None  # raw XML of the current screen, in memory only
        explore.SERVER = os.environ.get('MDA_APPIUM', explore.SERVER)
        session, self.run_id, found = explore.open_session(serial, profile)
        self.base = '/session/' + session
        try:
            self.run = Run(self.run_id)
            self.adb = Adb(serial)
            loaded = load_rules(rule_paths, found['version_name'])
            # Ids and file names are masked too; a cited id then still matches its rule in discovery.json.
            self.rule_errors = [self.mask(error) for error in loaded['errors']]
            self.rules = [{key: self.mask(value) if isinstance(value, str) else value for key, value in rule.items()}
                          for rule in loaded['rules']]
            conflicts = [{'rules': [self.mask(rule_id) for rule_id in item['rules']],
                          'question': self.mask(item['question'])} for item in loaded['conflicts']]
            conflicting = {rule_id for item in conflicts for rule_id in item['rules']}
            self.rule_ids = {rule['id'] for rule in self.rules} - conflicting
            self.doc = {'app_id': self.app, 'build': found['build'], 'charter': self.mask(charter),
                        'status': 'stopped', 'stop_reason': 'interrupted', 'rules': self.rules,
                        'conflicts': conflicts, 'rule_errors': self.rule_errors, 'data_names': sorted(data),
                        'steps': [], 'proposals': [], 'explored': '',
                        'usage': {'agent_invocations': 0, 'api_calls': None}}
            open_crash_window(self.adb)
            self.run.meta(discovery=True, model_calls=0)
            self.save()
        except BaseException:
            self.close()
            raise

    def save(self):
        path = self.run.dir / 'discovery.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(self.doc, indent=2, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)

    def close(self):
        try:
            explore.call('DELETE', self.base)
        except Exception as error:
            print(f'warning: session not closed: {type(error).__name__}', file=sys.stderr)
        Run(self.run_id).meta(finished_at=now())

    def observe(self, seq, label):
        """Store the masked screen and the screenshot of the current state."""
        self.screen = None
        xml = explore.stable_source(self.base)
        png = base64.b64decode(explore.call('GET', self.base + '/screenshot'))
        files = self.run.capture(seq, label, png, _masked_screen(xml, self.mask))
        self.screen = xml
        return files

    def record(self, step, label, result, error=None, reason='', evidence=(), seq=None):
        seq = seq or self.run.next_seq()
        row = {'seq': seq, 'step': step, 'label': label, 'result': result, 'error': error,
               'evidence': list(evidence), 'reason': reason}
        self.run.step(seq=seq, phase='exploratory', ai_involved=True, action=step, label=label, result=result,
                      error=error, evidence=row['evidence'])
        self.doc['steps'].append(row)
        self.save()

    def ask(self, function, **context):
        answer = function(self.app, charter=self.mask(self.charter), rules=self.rules,
                          data_names=self.doc['data_names'], run_dir=self.run.dir, mask=self.mask,
                          **self.hermes, **context)
        self.api_calls.append(answer['usage'].get('api_calls'))
        self.doc['usage'] = {'agent_invocations': len(self.api_calls),
                             'api_calls': None if None in self.api_calls else sum(self.api_calls)}
        self.run.meta(model_calls=len(self.api_calls))
        return answer

    def prompt_screen(self):
        return _short_ids(_masked_screen(self.screen, self.mask), self.package)

    def execute(self, action, element):
        name, value = action['action'], _fill(action['value'], self.data)
        step = _step_text(action, self.mask)
        target = ''
        if element is not None:
            own = element.get('text') if element.get('password') != 'true' and name == 'tap' else ''
            target = own or element.get('content-desc') or element.get('resource-id', '').split('/')[-1]
        label = _line(f'{name} {self.mask(target)}' if target else step, str)[:80]
        locator = f'text={value}' if name == 'scrollto' else _fill(action['locator'], self.data)
        seq = self.run.next_seq()
        try:
            error = explore.act(self.base, name, locator, value)
        except Exception as failure:
            error = str(failure) or type(failure).__name__
        error = self.mask(error)[:300] if error else None
        files = []
        try:
            files = self.observe(seq, label)
        finally:  # the action happened even if the screen can no longer be read
            self.record(step, label, 'ERROR' if error else 'DONE', error, _line(action['reason'], self.mask),
                        files, seq)
        if not error:
            self.seen[seq] = _visible_texts(_masked_screen(self.screen, self.mask))

    def crashed(self):
        return bool(own_crash(self.adb('logcat', '-d', '-b', 'crash'), self.package))

    def explore(self, max_steps, max_calls):
        """Run turns until something stops them. Returns (status, stop reason, Hermes usable)."""
        seq = self.run.next_seq()
        files = self.observe(seq, 'launch')
        self.run.step(seq=seq, phase='exploratory', ai_involved=True, action='start', label='launch',
                      result='DONE', evidence=files)
        executed = invalid = 0
        while True:
            if self.crashed():
                return 'stopped', 'own_crash', True
            if executed >= max_steps:
                return 'stopped', 'step limit', True
            if len(self.api_calls) >= max_calls - 1:  # the last call of the budget drafts the cases
                return 'stopped', 'call limit', True
            answer = self.ask(hermes_agent.next_action, screen_xml=self.prompt_screen(), history=[
                {key: row[key] for key in ('step', 'result', 'error')} for row in self.doc['steps']])
            if answer['status'] not in ('ok', 'invalid'):
                return 'stopped', f"Hermes {answer['status']}: {answer['reason']}", False
            action = answer['action']
            if action is None:
                error, element = answer['reason'], None
            else:
                error, element = check_action(action, self.screen, self.package, self.data)
            if error:
                invalid += 1
                step = _step_text(action, self.mask) if action else ''
                self.record(step, 'rejected answer', 'REJECTED', self.mask(error),
                            _line(action['reason'], self.mask) if action else '')
                if invalid >= 2:
                    return 'stopped', 'two invalid Hermes answers in a row', True
                continue
            invalid = 0
            if action['action'] == 'done':
                return 'done', 'done', True
            executed += 1
            self.execute(action, element)

    def propose(self, max_calls):
        done = [{'seq': row['seq'], 'step': row['step'], 'seen': self.seen[row['seq']]}
                for row in self.doc['steps'] if row['seq'] in self.seen]
        if not done or len(self.api_calls) >= max_calls:
            return
        answer = self.ask(hermes_agent.propose_cases, steps=done,
                          screen_xml=self.prompt_screen() if self.screen else None)
        if answer['status'] != 'ok':
            self.doc['proposal_error'] = answer['reason']
            return
        self.doc['proposals'] = _proposals(answer['cases'], set(self.seen), self.rule_ids, self.mask)
        self.doc['explored'] = _line(answer['explored'], self.mask)


def run(app_id, charter, rules_paths=(), data_path=None, *, provider=None, model=None, steps=20, calls=25,
        timeout=120):
    """Explore the installed app of one profile and return the run folder (discovery.json inside).

    Serial and Appium URL come from MDA_SERIAL and MDA_APPIUM; without data_path, apps/<id>/data.txt
    is used when present. Raises only when discovery cannot start; an early stop is recorded.
    """
    serial = os.environ.get('MDA_SERIAL', '')
    if not serial.startswith('emulator-'):
        raise SetupError('Set MDA_SERIAL to the test emulator.')
    profile = load(app_id)
    if data_path and not Path(data_path).is_file():
        raise SetupError(f'Data file not found: {data_path}')
    data = load_data(data_path or ROOT / 'apps' / app_id / 'data.txt')
    discovery = _Discovery(profile, serial, charter, data, list(rules_paths or ()),
                           {'timeout': timeout, 'provider': provider, 'model': model})
    for error in discovery.rule_errors:
        print(f'rules: {error}', file=sys.stderr)
    try:
        available = True
        try:
            status, reason, available = discovery.explore(steps, calls)
        except (Exception, KeyboardInterrupt) as error:
            status, available = 'stopped', False
            try:
                crashed = discovery.crashed()
            except Exception:
                crashed = False
            reason = 'own_crash' if crashed else discovery.mask(f'{type(error).__name__}: {error}')[:300]
        discovery.doc.update(status=status, stop_reason=reason)
        discovery.save()
        if available:
            try:
                discovery.propose(calls)
            except Exception as error:
                discovery.doc['proposal_error'] = discovery.mask(f'{type(error).__name__}: {error}')[:300]
        if not discovery.doc['explored']:
            discovery.doc['explored'] = f'{len(discovery.seen)} actions done; stopped: {reason}'
        discovery.save()
    finally:
        discovery.close()
    return discovery.run.dir


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m mda.discovery')
    parser.add_argument('--app', required=True)
    parser.add_argument('--charter', required=True)
    parser.add_argument('--rules', action='append', default=[])
    parser.add_argument('--data')
    parser.add_argument('--steps', type=int, default=20)
    parser.add_argument('--calls', type=int, default=25)
    parser.add_argument('--timeout', type=float, default=120)
    parser.add_argument('--provider')
    parser.add_argument('--model')
    args = parser.parse_args(argv)
    try:
        folder = run(args.app, args.charter, args.rules, args.data, provider=args.provider, model=args.model,
                     steps=args.steps, calls=args.calls, timeout=args.timeout)
    except Exception as error:
        print(f'DISCOVERY ERROR: {type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(folder.name)
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
