"""apps/<app_id>/review.md: the file QA reads and edits. Discovery appends blocks; existing text is never rewritten."""
import json
import re
import subprocess
import sys
from pathlib import Path

from mda.config import ROOT, SetupError
from mda.steps import load_data, parse_check, parse_step, redact, redact_check, redact_error, redact_step

STATUSES = ('pending', 'approved', 'rejected')
HEADING = re.compile(r'^## CASE ([A-Za-z][A-Za-z0-9_-]*):\s*(.*)$')
# braces: a rule ID or line number that holds a data value is written as its {name}
RULE_SOURCE = re.compile(r'^rule ([A-Za-z0-9_.{}-]+)(?: \((.+):([^():]+)\))?$')
# framework timestamps (mda.evidence.new_run_id), never QA data: written and read verbatim
RUN_ID = re.compile(r'\d{8}T\d{6,}Z-[a-z]+(?:[-_][a-z]+)*')
SOURCE_RUN = re.compile(r'^(\S+)(?:\s+\(steps ([\d, ]*)\))?$')
MARKER = re.compile(r'''mark\s*\.\s*case\s*\(\s*['"]([^'"]+)['"]''')

TEMPLATE = """# Review: {app_id}

<!--
One block per case. Copy the example below this comment, edit it, set "status: approved", then export.
Source of every expect: "rule <ID> (<file>:<line>)", "QA" (you confirmed it) or "PENDING".
Discovery writes PENDING: confirm by deleting the word PENDING (keeps the cited rule) or by writing QA.
A PENDING expect or a "question:" line blocks export.
Use "precondition:" for any starting condition QA should review.

## CASE {prefix}-001: Sign in
status: pending
goal: A demo user can sign in.
step: type id=username | {{user}}
step: tap text=Sign in
expect visible text=Welcome | QA
-->
"""


def review_path(app_id, root=ROOT):
    return Path(root) / 'apps' / app_id / 'review.md'


def id_prefix(app_id):
    return re.sub(r'[^A-Za-z0-9]+', '-', app_id).upper()


# the runner's own collection, in a fresh process so that no earlier import of a test module is reused
COLLECT = """
import json, pathlib, sys
import mda.catalog, mda.config, mda.testing
root = pathlib.Path(sys.argv[1])
real = mda.config.load
mda.testing.load = lambda app_id: real(app_id, root)
print(json.dumps(mda.catalog.collect(sys.argv[2:], root=root)[0]))
"""


def case_markers(app_id, root=ROOT, *, strict=False):
    """{case ID: [test files of this app that mark it]}, as pytest collects them.

    When collection fails: SetupError if strict, else the IDs are read from the text (enough to number new cases).
    """
    root = Path(root).resolve()
    files = set((root / 'apps' / app_id / 'tests').glob('test_*.py'))
    profile = root / 'apps' / app_id / 'app.json'
    if profile.is_file():
        config = json.loads(profile.read_text(encoding='utf-8-sig'))
        files |= {root / f for group in config.get('suites', {}).values() for f in group}
    files = sorted(f for f in files if f.is_file())
    if not files:
        return {}
    try:
        proc = subprocess.run([sys.executable, '-c', COLLECT, str(root), *(f.relative_to(root).as_posix()
                              for f in files)], cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', timeout=180)
        failure = None if proc.returncode == 0 else (proc.stderr or proc.stdout).strip()[-1500:]
    except subprocess.TimeoutExpired:
        failure = 'collection timed out'
    found = {}
    if failure is None:
        for case in json.loads(proc.stdout.strip().splitlines()[-1]):
            if case['case']:
                found.setdefault(case['case'], []).append(root / case['file'])
    elif strict:
        raise SetupError("Cannot export: pytest could not collect this app's tests, so the case IDs already in "
                         f'use are unknown.\n{redact_error(failure, app_data(app_id, root))}')
    else:
        for file in files:
            for case in MARKER.findall(file.read_text(encoding='utf-8-sig', errors='replace')):
                found.setdefault(case, []).append(file)
    return found


def app_data(app_id, root=ROOT):
    return load_data(Path(root) / 'apps' / app_id / 'data.txt')


def parse(path):
    """{"cases": [case], "errors": ["review.md:<line>: message"]}."""
    path = Path(path)
    cases, errors, case, comment, ids = [], [], None, False, set()

    def error(number, message):
        errors.append(f'{path.name}:{number}: {message}')

    number = 0
    for number, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line = raw.strip()
        if comment:
            comment = '-->' not in line
            continue
        if line.startswith('<!--'):
            comment = '-->' not in line
            continue
        if not line:
            continue
        if line.startswith('##'):
            match = HEADING.match(line)
            if not match:
                error(number, "expected '## CASE <ID>: <title>'")
                case = None
                continue
            case = {'id': match[1], 'title': match[2].strip(), 'status': None, 'goal': '', 'source': None, 'build': None,
                    'preconditions': [], 'steps': [], 'expects': [], 'observed': [], 'hermes': [], 'questions': [],
                    'line': number}
            if case['id'] in ids:
                error(number, f"case ID {case['id']} is used twice")
            ids.add(case['id'])
            cases.append(case)
            continue
        if case is None:
            if not line.startswith('#'):
                error(number, 'text outside a case block')
            continue
        key, separator, value = line.partition(':')
        value = value.strip()
        if line.startswith('expect '):
            _expect(case, line, number, error)
        elif not separator:
            error(number, 'unrecognized case line')
        elif key == 'status':
            if value not in STATUSES or case['status']:
                error(number, f"one 'status:' of {', '.join(STATUSES)} per case")
            case['status'] = value
        elif key == 'persona':
            if 'persona' in case or value not in ('standard', 'perfectionist', 'diligent', 'chaotic'):
                error(number, 'expected one persona: standard, perfectionist, diligent or chaotic')
            case['persona'] = value
        elif key == 'build':
            if case['build'] is not None:
                error(number, "one 'build:' per case")
            case['build'] = value
        elif key == 'goal':
            case['goal'] = value
        elif key == 'source run':
            match = SOURCE_RUN.match(value)
            if match and RUN_ID.fullmatch(match[1]):  # anything else: no source run
                case['source'] = {'run': match[1],
                                  'steps': [int(n) for n in re.findall(r'\d+', match[2] or '')]}
        elif key == 'step':
            try:
                parse_step(value)
                case['steps'].append(value)
            except ValueError:
                error(number, 'invalid step (tap, type, scrollto, back or swipe)')
        elif key in ('precondition', 'observed', 'hermes', 'question'):
            field = f'{key}s' if key in ('precondition', 'question') else key
            case[field].append(value)
        else:
            error(number, 'unrecognized case field')
    if comment:
        error(number, "comment '<!--' is never closed")
    for case in cases:
        if case['status'] is None:
            error(case['line'], f"case {case['id']} has no status")
    return {'cases': cases, 'errors': errors}


def _expect(case, line, number, error):
    check, separator, source = line.rpartition(' | ')
    source = source.strip()
    pending = source == 'PENDING' or source.startswith('PENDING ')
    rule = RULE_SOURCE.match(source[len('PENDING '):] if source.startswith('PENDING ') else source)
    if not separator or not (rule or source in ('QA', 'PENDING')):
        error(number, "an expect ends with '| rule <ID> (<file>:<line>)', '| QA' or '| PENDING [rule ...]'")
        return
    try:
        parse_check(check)
    except ValueError:
        error(number, 'invalid expect (visible, absent or text)')
        return
    case['expects'].append({'check': check.strip(), 'source': 'PENDING' if pending else 'rule' if rule else source,
                            'rule': rule[1] if rule else None, 'ref': source})


def merge(app_id, discovery_json_path=None, root=ROOT):
    """Create review.md, or append the proposals it does not hold yet.

    Returns {"path", "added": [case ids], "already_present": int, "pending": [case ids not ready to export]}.
    """
    path = review_path(app_id, root)
    prefix = id_prefix(app_id)
    discovery = None
    if discovery_json_path:  # read first: a bad input creates nothing
        source = Path(discovery_json_path)
        discovery = json.loads(source.read_text(encoding='utf-8-sig'))
        run_id = discovery.get('run_id') or source.resolve().parent.name
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(TEMPLATE.format(app_id=app_id, prefix=prefix), encoding='utf-8', newline='\n')
    added, present, blocks = [], 0, []
    if discovery:
        known = parse(path)['cases']
        data = app_data(app_id, root)
        run_id = str(run_id) if RUN_ID.fullmatch(str(run_id)) else ''
        same_steps = {(c['source']['run'] if c['source'] else '', tuple(c['steps'])) for c in known}
        same_seqs = {(c['source']['run'], tuple(c['source']['steps']), c['title']) for c in known if c['source']}
        used = [c for c in case_markers(app_id, root)]
        used += re.findall(r'(?m)^\s*## CASE (\S+?):', _without_comments(path.read_text(encoding='utf-8-sig')))
        number = max((int(m[1]) for m in (re.fullmatch(re.escape(prefix) + r'-(\d+)', c) for c in used) if m),
                     default=0)
        done = {s['seq']: s for s in discovery.get('steps', []) if s.get('result') == 'DONE'}
        for proposal in discovery.get('proposals', []):
            seqs = list(proposal.get('steps', []))
            title = _line(redact(str(proposal.get('title') or ''), data)) or 'Untitled case'
            texts = tuple(redact_step(done[n]['step'], data) for n in seqs if n in done and _is_step(done[n]['step']))
            # no valid step left: the steps text identifies nothing, only seqs and title do
            if (texts and (run_id, texts) in same_steps) or (run_id, tuple(seqs), title) in same_seqs:
                present += 1
                continue
            same_steps.add((run_id, texts))
            same_seqs.add((run_id, tuple(seqs), title))
            number += 1
            case_id = f'{prefix}-{number:03d}'
            blocks.append(_block(case_id, title, proposal, run_id, seqs, done, discovery, data))
            added.append(case_id)
    if blocks:
        current = path.read_bytes()
        newline = '\r\n' if b'\r\n' in current else '\n'
        lead = '' if current.endswith(b'\n') else '\n'
        with path.open('a', encoding='utf-8', newline=newline) as handle:
            handle.write(lead + ''.join('\n' + block for block in blocks))
    pending = [c['id'] for c in parse(path)['cases']
               if c['questions'] or any(e['source'] == 'PENDING' for e in c['expects'])]
    return {'path': path, 'added': added, 'already_present': present, 'pending': pending}


def _line(value):
    """Model or file text as one harmless line."""
    return ' '.join(str(value or '').split())


def _without_comments(text):
    return re.sub(r'(?ms)^\s*<!--.*?-->', '', text)


def _is_step(text):
    try:
        parse_step(text)
        return True
    except ValueError:
        return False


def _block(case_id, title, proposal, run_id, seqs, done, discovery, data):
    """One case block, free of data values. Every proposed expectation is PENDING until QA confirms it; an
    applicable, undisputed rule it cited is kept behind that word."""
    def clean(value):
        return _line(redact(str(value or ''), data))

    rules = {r['id']: r for r in discovery.get('rules', [])}
    conflicts = discovery.get('conflicts', [])
    questions = [clean(q) for q in proposal.get('questions') or []]
    lines = [f'## CASE {case_id}: {title}', 'status: pending', f"goal: {clean(proposal.get('goal'))}"]
    if discovery.get('build'):
        lines.append(f"build: {_line(discovery['build'])}")  # APK identity, not QA data: verbatim
    if run_id:
        lines.append(f"source run: {run_id} (steps {', '.join(str(n) for n in seqs)})")
    preconditions = proposal.get('preconditions')
    if isinstance(preconditions, list):
        for item in preconditions:
            if isinstance(item, str) and (condition := clean(item)):
                lines.append(f'precondition: {condition}')
    for seq in seqs:
        if seq in done and _is_step(done[seq]['step']):
            lines.append(f"step: {redact_step(done[seq]['step'], data)}")
        else:
            questions.append(f'Proposed step {seq} was not performed successfully; check the steps of this case.')
    reasons, expects = [], 0
    for expect in proposal.get('expects') or []:
        check = str(expect.get('check') or '').strip()
        try:
            kind = parse_check(check)[0]
        except ValueError:
            questions.append(f'Unreadable check proposed, write it by hand: {clean(check)}')
            continue
        rule_id = expect.get('rule')
        disputed = [c for c in conflicts if not rule_id or rule_id in c.get('rules', [])]
        questions += [clean(c.get('question')) for c in disputed]
        rule = rules.get(rule_id)
        cited = f" rule {clean(rule['id'])} ({clean(rule['file'])}:{clean(rule['line'])})" if rule and not disputed else ''
        lines.append(f"{redact_check(check, data)} | PENDING{cited}")
        expects += 1
        if kind == 'text':
            reasons.append('Verify the proposed text against a requirement or an independent QA check.')
        if rule and rule.get('reference') and not disputed:
            reasons.append("Rule source: " + clean(rule['reference']))
        if expect.get('reason'):
            reasons.append(clean(expect['reason']))
    if not expects:
        questions.append('No expected result was proposed: add an expect line.')
    if seqs:
        shots = [f for n in seqs if n in done for f in done[n].get('evidence') or [] if f.endswith('.png')]
        performed = ', '.join(str(n) for n in seqs if n in done) or 'none'
        lines.append(f"observed: steps {performed} DONE" + (f'; evidence {clean(shots[-1])}' if shots else ''))
    lines += [f'hermes: {reason}' for reason in dict.fromkeys(reasons)]
    lines += [f'question: {question}' for question in dict.fromkeys(questions)]
    return '\n'.join(lines) + '\n'
