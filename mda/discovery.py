"""Assisted discovery: Hermes proposes one action per turn, the runner validates it and drives Appium.

    python -m mda.discovery --app ID --charter TEXT [--rules FILE]... [--data FILE] [--steps 20] [--calls 25]
                            [--timeout 120] [--provider P] [--model M]

Needs MDA_SERIAL and MDA_APPIUM. Prints the run id. Exit 0 also on an early stop (recorded in
discovery.json), 2 when it cannot start.

propose_from_run drafts cases again from the stored evidence of a finished run, without a device; it writes
discovery-retry-K.json beside the original files and never changes them.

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
from mda.steps import SWIPE_DIRECTIONS, load_data, parse_check
from mda.verdict import open_crash_window, own_crash
from scripts import explore

ACTIONS = ('tap', 'type', 'scrollto', 'back', 'swipe', 'done')
_NAME = r'[A-Za-z0-9_.-]+'
_PLACEHOLDER = re.compile(r'\{(' + _NAME + r')\}')
_LOCATOR = r'(?:id|aid|text|xpath)=.+'
_CHECK_HEAD = re.compile(r'(expect (?:visible|absent|text) (?:(?:id|aid|text|xpath)=)?)(.*)')
_PROGRESS_LIMIT = 1200  # characters of completed steps put into one next-action prompt
_TOKENS = ('input_tokens', 'output_tokens', 'total_tokens')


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
    selection = os.environ.get("MDA_DESKTOP_RULES")
    if selection is None:
        return rules.load(paths, build)
    return rules.load(paths, build, selected=set(json.loads(selection)))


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
    if name == 'swipe' and value not in SWIPE_DIRECTIONS:
        return 'swipe needs up, down, left or right', None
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
        return f"swipe {value if value in SWIPE_DIRECTIONS else mask(value)}"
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
        given_preconditions = case.get('preconditions')
        preconditions = [_line(item, mask) for item in given_preconditions] if isinstance(given_preconditions, list) else []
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
                          'goal': _line(case.get('goal'), mask),
                          'preconditions': [item for item in preconditions if item], 'steps': steps, 'expects': expects,
                          'questions': questions})
    return proposals


def _progress(steps, actions_left):
    """The distinct DONE steps with how often each ran, bounded; the newest are dropped first because the
    recent history already names them."""
    counts = {}
    for row in steps:
        if row['result'] == 'DONE':
            text = row['step'][:160]
            counts[text] = counts.get(text, 0) + 1
    completed = [{'step': text, 'times': times} for text, times in counts.items()]
    while completed and len(json.dumps(completed, ensure_ascii=False)) > _PROGRESS_LIMIT:
        completed.pop()
    return {'completed': completed, 'actions_left': max(actions_left, 0)}


def _usage(invocations):
    """Totals over the usage of each invocation. api_calls adds only the known counts, so it is exact only
    when calls_unknown is 0; a token total nothing reported stays None."""
    def known(key):
        return [usage[key] for usage in invocations if usage.get(key) is not None]

    return {'agent_invocations': len(invocations), 'api_calls': sum(known('api_calls')),
            'calls_unknown': len(invocations) - len(known('api_calls')),
            **{key: sum(known(key)) if known(key) else None for key in _TOKENS},
            'models': sorted(set(known('model')))}


def _agreed(rules, conflicts):
    """The rules a model may see and cite: one in an unresolved conflict backs nothing."""
    disputed = {rule_id for item in conflicts for rule_id in item['rules']}
    return [rule for rule in rules if rule['id'] not in disputed]


def _apply_drafts(doc, answer, done, rule_ids, mask):
    if answer['status'] != 'ok':
        doc['proposal_error'] = answer['reason']
        return
    doc['proposals'] = _proposals(answer['cases'], done, rule_ids, mask)
    doc['explored'] = _line(answer['explored'], mask)


def _stopped_line(done, reason):
    return f'{done} actions done; stopped: {reason}'


class _Discovery:
    def __init__(self, profile, serial, charter, data, rule_paths, hermes):
        self.app, self.package = profile['app_id'], profile['package']
        self.charter, self.data, self.mask = charter, data, masker(data, self.package)
        self.hermes = hermes
        self.invocations = []  # usage of each Hermes invocation
        self.unchanged_swipes = set()
        self.seen = {}  # seq of a DONE step -> masked screen after it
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
            self.agreed = _agreed(self.rules, conflicts)  # discovery.json keeps all; the model gets these
            self.doc = {'app_id': self.app, 'build': found['build'], 'charter': self.mask(charter),
                        'status': 'stopped', 'stop_reason': 'interrupted', 'rules': self.rules,
                        'conflicts': conflicts, 'rule_errors': self.rule_errors, 'data_names': sorted(data),
                        'steps': [], 'proposals': [], 'explored': '',
                        'usage': _usage([])}
            open_crash_window(self.adb)
            self.run.meta(discovery=True, model_calls=0, model_calls_unknown=0)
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
        answer = function(self.app, charter=self.mask(self.charter), rules=self.agreed,
                          data_names=self.doc['data_names'], run_dir=self.run.dir, mask=self.mask,
                          **self.hermes, **context)
        self.invocations.append(answer['usage'])
        self.doc['usage'] = _usage(self.invocations)
        self.run.meta(model_calls=self.doc['usage']['api_calls'],
                      model_calls_unknown=self.doc['usage']['calls_unknown'])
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
        before = self.screen
        files = []
        try:
            files = self.observe(seq, label)
        finally:  # the action happened even if the screen can no longer be read
            self.record(step, label, 'ERROR' if error else 'DONE', error, _line(action['reason'], self.mask),
                        files, seq)
        if name == "swipe" and not error and self.screen == before:
            self.unchanged_swipes.add(seq)
        if not error:
            self.seen[seq] = self.prompt_screen()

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
            if len(self.invocations) >= max_calls - 1:  # the last call of the budget drafts the cases
                return 'stopped', 'call limit', True
            turn = len(self.invocations) + 1
            print(f"Discovery progress: Waiting for AI action {turn} of up to {max_calls - 1}", flush=True)
            history = []
            for row in self.doc['steps']:
                entry = {key: row[key] for key in ('step', 'result', 'error')}
                if row['seq'] in self.unchanged_swipes:
                    entry['observation'] = 'No change in UI hierarchy'
                history.append(entry)
            answer = self.ask(hermes_agent.next_action, screen_xml=self.prompt_screen(), history=history,
                              progress=_progress(self.doc['steps'], max_steps - executed))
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
                print(f"Discovery progress: Action {turn} rejected", flush=True)
                if invalid >= 2:
                    return 'stopped', 'two invalid Hermes answers in a row', True
                continue
            invalid = 0
            if action['action'] == 'done':
                return 'done', 'done', True
            executed += 1
            self.execute(action, element)
            row = self.doc['steps'][-1]
            outcome = ('no change in UI hierarchy' if row['seq'] in self.unchanged_swipes
                       else 'sent to device' if row['result'] == 'DONE' else 'failed')
            print(f"Discovery progress: {row['label']} · {outcome}", flush=True)

    def propose(self, max_calls):
        done = [{'seq': row['seq'], 'step': row['step'],
                 'seen': _visible_texts(self.seen[row['seq']]), 'screen_xml': self.seen[row['seq']]}
                for row in self.doc['steps'] if row['seq'] in self.seen]
        if not done or len(self.invocations) >= max_calls:
            return
        print("Discovery progress: Drafting cases from observed steps", flush=True)
        answer = self.ask(hermes_agent.propose_cases, steps=done,
                          screen_xml=self.prompt_screen() if self.screen else None)
        _apply_drafts(self.doc, answer, set(self.seen), {rule['id'] for rule in self.agreed}, self.mask)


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
            discovery.doc['explored'] = _stopped_line(len(discovery.seen), reason)
        discovery.save()
    finally:
        discovery.close()
    return discovery.run.dir


def _read_doc(path):
    """A stored discovery document, or SetupError."""
    try:
        doc = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        raise SetupError(f'No discovery record: {path}') from None
    except (OSError, ValueError) as error:
        raise SetupError(f'Cannot read {path}: {type(error).__name__}') from None
    if not isinstance(doc, dict):
        raise SetupError(f'Not a discovery record: {path}')
    return doc


def _retry_files(folder):
    """{K: path} of the discovery-retry-K.json files of a run."""
    found = ((re.fullmatch(r'discovery-retry-(\d+)\.json', path.name), path) for path in folder.iterdir())
    return {int(match[1]): path for match, path in found if match}


def _stored_screen(folder, row):
    """The masked XML stored for a step, or None when it is absent or unreadable."""
    for name in row.get('evidence') or []:
        if name.endswith('.xml') and Path(name).name == name:
            try:
                xml = (folder / name).read_text(encoding='utf-8')
                ElementTree.fromstring(xml)
            except (OSError, ValueError, ElementTree.ParseError):
                return None
            return xml
    return None


def _check_identity(doc, folder, profile, app_id):
    """SetupError unless the run explored this profile's app and package, and its build when it records one."""
    if doc.get('app_id') != app_id:
        raise SetupError(f"Run {folder.name} belongs to app '{doc.get('app_id')}', not '{app_id}'")
    try:
        meta = Run(folder.name, folder).read_meta()
        package = meta.get('package')
    except (OSError, ValueError, TypeError, AttributeError):
        raise SetupError(f"Cannot read {folder / 'run.json'}") from None
    if package != profile['package']:
        raise SetupError(f"Run {folder.name} explored package {package}, not {profile['package']}")
    # A profile can use a compatible APK other than its default. Compare the actual recorded build.
    if meta.get('app_id', app_id) != app_id or meta.get('build', doc.get('build')) != doc.get('build'):
        raise SetupError(f"App or build mismatch in {folder.name}. Evidence kept. Check run.json and discovery.json.")
    build = profile.get('build')
    if build and doc.get('build') != build:
        raise SetupError(f"Run {folder.name} explored build {doc.get('build')}, the profile records {build}")


def _write_retry(folder, retry):
    number = max(_retry_files(folder), default=0) + 1
    while True:
        path = folder / f'discovery-retry-{number}.json'
        try:
            with path.open('x', encoding='utf-8') as handle:
                json.dump(retry, handle, indent=2, ensure_ascii=False)
            return path
        except FileExistsError:
            number += 1


def propose_from_run(app_id, run_id, *, provider=None, model=None, timeout=120, root=ROOT, ai=True):
    """Draft cases from the stored evidence of a run; return the discovery file to merge into the review.

    Needs no device. A run that already has proposals is returned as it is, without a model call.
    Otherwise, with ai, the outcome is written to the next discovery-retry-K.json: of one model call, or
    of none when the run completed no step. Without ai, SetupError.
    """
    path, _ = _propose_from_run(app_id, run_id, provider=provider, model=model, timeout=timeout, root=root, ai=ai)
    return path


def _propose_from_run(app_id, run_id, *, provider=None, model=None, timeout=120, root=ROOT, ai=True):
    """Return the draft path and whether it was reused from an earlier command."""
    profile = load(app_id, root)
    if not re.fullmatch(_NAME, run_id) or not run_id.strip('.'):
        raise SetupError(f'Not a run id: {run_id}')
    folder = Path(root) / 'evidence' / 'runs' / run_id
    original = folder / 'discovery.json'
    doc = _read_doc(original)
    _check_identity(doc, folder, profile, app_id)
    if doc.get('proposals'):
        return original, True
    retries = _retry_files(folder)
    for number in sorted(retries, reverse=True):
        try:
            cached = _read_doc(retries[number])
        except SetupError:
            continue  # an interrupted retry holds nothing
        if cached.get('proposals'):
            if any(cached.get(key) != doc.get(key) for key in ('app_id', 'build')):
                raise SetupError(f"App or build mismatch in {retries[number].name}. Evidence kept. "
                                 f"Check the draft against discovery.json in {folder.name}.")
            return retries[number], True
    if not ai:
        raise SetupError('This run has no case drafts yet: add -AI to draft them (one model request)')

    mask = masker(load_data(Path(root) / 'apps' / app_id / 'data.txt'), profile['package'])
    try:
        done, screen, completed = [], None, 0
        for row in doc['steps']:
            completed += row['result'] == 'DONE'
            xml = _stored_screen(folder, row)
            screen = xml or screen
            if xml and row['result'] == 'DONE':
                masked = _short_ids(_masked_screen(xml, mask), profile['package'])
                done.append({'seq': row['seq'], 'step': row['step'],
                             'seen': _visible_texts(masked), 'screen_xml': masked})
        charter, data_names = mask(doc['charter']), doc['data_names']
        rules = _agreed(doc['rules'], doc['conflicts'])
        rule_ids = {rule['id'] for rule in rules}
    except (KeyError, TypeError, AttributeError):
        raise SetupError(f'Incomplete discovery record: {original}') from None
    retry = {key: value for key, value in doc.items() if key != 'proposal_error'}
    retry.update(proposals=[], explored='', retry_of=original.name)
    if not completed:  # nothing to draft from: no eligible flows, and no call
        retry.update(usage=_usage([]), explored=_stopped_line(0, doc.get('stop_reason')))
        return _write_retry(folder, retry), False
    if not done:
        raise SetupError(f'Run {run_id} has no stored screen of its completed steps to draft cases from')

    seqs = {row['seq'] for row in done}
    usage = {}
    try:
        answer = hermes_agent.propose_cases(
            app_id, charter=charter, rules=rules, data_names=data_names, steps=done,
            screen_xml=_short_ids(_masked_screen(screen, mask), profile['package']), run_dir=folder,
            provider=provider, model=model, timeout=timeout, mask=mask)
        usage = answer['usage']
        _apply_drafts(retry, answer, seqs, rule_ids, mask)
    except Exception as error:
        retry['proposal_error'] = mask(f'{type(error).__name__}: {error}')[:300]
    retry['usage'] = _usage([usage])
    retry['explored'] = retry['explored'] or _stopped_line(len(done), doc.get('stop_reason'))
    return _write_retry(folder, retry), False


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
