"""Hermes Learn & Improve: analyse one run against strictly older history. No AI, no network.

    python scripts/learn.py --run <run folder> [--runs <runs root>] [--out <output root>]

Interface: docs/orchestration/CONTRACT.md. Run folders are read-only input. Everything written is derived
from them and can be rebuilt:
    <out>/memory/<app_id>/knowledge.json                     knowledge from every run of one app, by build
    <out>/evidence/reports/<app_id>/analysis-<run_id>.json   comparison with runs older than <run_id>
    <out>/evidence/reports/<app_id>/report-<run_id>.md       the same for a human
    <out>/evidence/report.md                                 copy of the latest report
A run id counts as one observation however many times it is analysed.
Exit code: 0 analysis complete (whatever the test verdicts), 2 analysis not completed.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import summary_check  # noqa: E402

sys.path.append(str(Path(__file__).resolve().parents[1]))

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_APP = 'saucelabs'  # runs recorded before app_id existed
CONCLUSIVE = ('PASS', 'FAIL_PRODUCT')
MIN_RUNS = 3  # per side, before a difference may be called an improvement or a regression
MAX_TIMING = 10 ** 6  # no real count of one test comes near; larger is a damaged file


class Incomplete(Exception):
    pass


# ---------- reading runs ----------
def read_json(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def start_time(meta, run_id):
    if meta.get('started_at'):
        moment = datetime.fromisoformat(meta['started_at'].replace('Z', '+00:00'))
    else:
        moment = datetime.strptime(run_id[:15], '%Y%m%dT%H%M%S')
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def load_run(run_dir):
    run_dir = Path(run_dir).resolve()
    meta = read_json(run_dir / 'run.json')
    if not meta:
        raise Incomplete(f'{run_dir} has no run.json')
    steps_file = run_dir / 'steps.jsonl'
    steps = []
    if steps_file.exists():
        steps = [json.loads(ln) for ln in steps_file.read_text(encoding='utf-8').splitlines() if ln.strip()]
    run_id = meta.get('run_id') or run_dir.name
    summary = summary_check.load(run_dir / 'summary.json') if (run_dir / 'summary.json').exists() else None
    if summary and 'selected_case_ids' in meta:
        planned = meta.get('planned_case_ids', meta['selected_case_ids'])
        _, surplus = summary_check.selection_counts(summary, meta, planned)
        if surplus:
            raise summary_check.InvalidSummary(f'{run_id}: results outside the selection')
    return {
        'id': run_id, 'dir': run_dir, 'meta': meta, 'steps': steps,
        # None: never written, []: no test ran. An invalid one raises: this run is rejected, or skipped as history.
        'summary': summary,
        'app_id': meta.get('app_id') or DEFAULT_APP,
        'kind': meta.get('kind') or run_id.rsplit('-', 1)[-1],
        'started': start_time(meta, run_id),
    }


def load_runs(runs_root, warnings):
    runs = {}
    for path in sorted(Path(runs_root).glob('*')):
        if not (path / 'run.json').exists():
            continue
        try:
            run = load_run(path)
        except (ValueError, OSError, AttributeError, TypeError, KeyError) as err:  # damaged files
            warnings.append(f'Skipping unreadable run {path.name}: {err}')
            continue
        runs.setdefault(run['id'], run)
    return runs


def label_builds(runs):
    """Old runs only recorded versionName; take the full build label from another run of the same APK."""
    labels = {(r['app_id'], r['meta'].get('apk_sha256')): r['meta']['build']
              for r in runs if r['meta'].get('build') and r['meta'].get('apk_sha256')}
    for run in runs:
        sha = run['meta'].get('apk_sha256')
        version = str(run['meta'].get('installed') or 'unknown').replace('versionName=', '')
        known = labels.get((run['app_id'], sha))
        run['build'] = run['meta'].get('build') or (known if known and known.startswith(version + ' ') else version)
        run['build_key'] = f"{sha}|{run['build']}"  # history needs the same build label and the same APK


# ---------- failure identity ----------
VOLATILE = [
    (r'\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:?\d\d)?', '<time>'),
    (r'\d\d-\d\d \d\d:\d\d:\d\d\.\d+', '<time>'),
    (r'\d{4}/\d\d/\d\d - \d\d:\d\d(?: [AP]M)?', '<time>'),  # date and time shown in list rows
    (r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', '<uuid>'),
    (r'@[0-9a-f]{5,16}\b', '@<obj>'),
    (r'\b0x[0-9a-f]+\b', '<hex>'),
    (r'\b[0-9a-f]{16,}\b', '<hex>'),
    (r'(?i)\b(pid|tid|session(?: ?id)?)([:= ]+)\w+', r'\1\2<n>'),
]


def normalize(text):
    for pattern, repl in VOLATILE:
        text = re.sub(pattern, repl, str(text))
    return text.strip()


def parse_crash(log, package):
    """Exception + first app frame of an Android crash buffer; the deepest 'Caused by' wins."""
    error, location, fallback = None, None, None
    for line in log.splitlines():
        body = line.split('AndroidRuntime: ', 1)[-1].strip()
        found = re.match(r'(?:Caused by: )?([\w.$]+(?:Exception|Error))(?::\s*(.*))?$', body)
        if found and (error is None or body.startswith('Caused by')):
            error, location, fallback = (found[1], normalize(found[2] or '')), None, None
        elif error and location is None and body.startswith('at '):
            fallback = fallback or body[3:]
            if package and package in body:
                location = body[3:]
    if not error:
        return None
    return {'exception': error[0], 'detail': error[1], 'location': location or fallback or '<no frame>'}


def signature(run, item):
    """Stable identity of one failed test in one run."""
    test = item['test']
    crash_file = run['dir'] / f'crash-{test}.log'
    check = next((s for s in reversed(run['steps']) if s.get('test') == test and s.get('result') == 'FAIL'
                  # older banking runs put the check name in 'action'; both carry 'check'
                  and (s.get('action') == 'check' or s.get('check'))), None)
    crash = None
    if crash_file.exists():
        crash = parse_crash(crash_file.read_text(encoding='utf-8', errors='replace'), run['meta'].get('package'))
    if crash:
        kind = 'crash'
        where = crash['location'].split('(')
        short = f"{'.'.join(where[0].split('.')[-2:])}({where[-1]}" if len(where) > 1 else crash['location']
        text = f"{crash['exception']}: {crash['detail']} @ {short}"
        identity = [kind, crash['exception'], crash['detail'], crash['location']]
    elif check:
        kind = 'assertion'
        expected, actual = (normalize(json.dumps(check.get(k), ensure_ascii=False, sort_keys=True))
                            for k in ('expected', 'actual'))
        text = f"{check.get('check')}: expected {expected}, got {actual}"
        identity = [kind, check.get('check'), expected, actual]
    else:
        kind = 'message'
        text = normalize(item.get('message') or 'no message')
        identity = [kind, text]
    digest = hashlib.sha256(json.dumps([test, *identity], ensure_ascii=False).encode()).hexdigest()[:10]
    files = [crash_file.name] if crash_file.exists() else []
    for step in run['steps']:
        if step.get('test') == test and step.get('result') in ('FAIL', 'FAIL_PRODUCT', 'ERROR_INCONCLUSIVE'):
            files += step.get('evidence') or []
    return {'id': digest, 'kind': kind, 'text': text, 'files': files}


def controlled(run):
    """The locator fault a test-only plugin injected into this run, or None. Such a run teaches locators and
    markers, but is no QA evidence: never history, never compared, never measured."""
    return run['meta'].get('controlled_fault')


def observations(run):
    """One record per parameterized test case of a replay run."""
    if run['kind'] != 'replay':
        return {}
    result = {}
    for item in run['summary'] or []:
        failed = item['status'] == 'FAIL_PRODUCT'
        result[item['test']] = {'run_id': run['id'], 'case': item.get('case'), 'status': item['status'],
                                'message': item.get('message'), 'teardown_error': item.get('teardown_error'),
                                'signature': signature(run, item) if failed else None}
    return result


def compare(history, current):
    """history: observations of one test from older runs, oldest first. current: observation or None."""
    # A test function can be reused for another case. Older runs may predate case IDs.
    if current and current.get('case'):
        history = [o for o in history if o.get('case') in (None, current['case'])]
    conclusive = [o for o in history if o['status'] in CONCLUSIVE]
    fails = [o for o in conclusive if o['status'] == 'FAIL_PRODUCT']
    last = conclusive[-1] if conclusive else None
    if current is None or current['status'] not in CONCLUSIVE:
        why = 'absent from this run' if current is None else f"result {current['status']}"
        known = f'; last verdict {last["status"]} in {last["run_id"]}' if last else ''
        return {'code': 'missing_result' if current is None else 'inconclusive', 'refs': [last] if last else [],
                'text': f'MISSING RESULT ({why}){known}. Resolution unverified'}
    if current['status'] == 'PASS':
        if not last:
            return {'code': 'first_seen_pass', 'refs': [], 'text': 'PASS, first conclusive result'}
        if last['status'] == 'PASS':
            return {'code': 'still_passing', 'refs': [last], 'text': 'Still passing'}
        return {'code': 'now_passing', 'refs': [last], 'text': 'Previously failed, now passing'}
    sig = current['signature']['id']
    same = [o for o in fails if o['signature']['id'] == sig]
    if same:
        gap = '' if last['status'] == 'FAIL_PRODUCT' else ' (recurred after a pass)'
        return {'code': 'repeated_failure', 'refs': [same[0], same[-1]], 'text': 'Repeated failure' + gap}
    if fails and last['status'] == 'FAIL_PRODUCT':
        return {'code': 'changed_failure', 'refs': [fails[-1]],
                'text': f"CHANGED FAILURE (previously: {fails[-1]['signature']['text']})"}
    return {'code': 'new_failure', 'refs': [last] if last else [],
            'text': 'NEW FAILURE' + ('' if history else ' (no test history)')}


# ---------- knowledge ----------
def xml_nodes(path):
    nodes = {}
    for node in ET.fromstring(path.read_text(encoding='utf-8')).iter():
        rid = node.get('resource-id')
        if rid:
            nodes.setdefault(rid, []).append(node.attrib)
    return nodes


def derive_candidates(app_id, build, build_key, runs, warnings):
    """A screen-ready marker: an element of the app's own package present on every observed 'after' screen of
    one action and on no 'before' screen. Picked from the captured UI hierarchies, not from test code.
    Returns (candidates, observed step ids)."""
    seen = {}
    for run in runs:
        for step in run['steps']:
            if step.get('action') != 'transition':
                continue
            try:
                before = xml_nodes(run['dir'] / step['before'])
                after = xml_nodes(run['dir'] / step['after'])
            except (OSError, KeyError, ET.ParseError) as err:
                warnings.append(f"Transition {run['id']} seq {step.get('seq')} unreadable: {err}")
                continue
            seen.setdefault(step['step'], []).append((run['id'], step, before, after))
    candidates = {}
    packages = {r['id']: r['meta'].get('package') for r in runs}
    # Without a package no own id is known: such a run teaches nothing and leaves its steps to be observed again.
    seen = {name: taught for name, rows in seen.items() if (taught := [r for r in rows if packages[r[0]]])}
    for name, rows in seen.items():
        first_run = rows[0][0]
        rows_first = [r for r in rows if r[0] == first_run]  # the candidate is fixed by the run that taught it
        stable = set.intersection(*(set(r[3]) for r in rows_first))
        stable -= set().union(*(set(r[2]) for r in rows_first))
        package = packages[first_run]
        stable = [rid for rid in stable if all(len(r[3][rid]) == 1 for r in rows_first)
                  and rid.startswith(f'{package}:')]  # only the app's own ids: system UI says nothing about the app
        if not stable:
            continue

        def rank(rid):
            a = rows_first[0][3][rid][0]
            return (a.get('clickable') != 'true', not a.get('text'), not a.get('content-desc'), rid)

        marker = min(stable, key=rank)
        _, step, _, _ = rows_first[0]
        cid = 'ready-' + hashlib.sha256(f"{app_id}|{build_key.split('|')[0]}|{name}|{marker}".encode()).hexdigest()[:8]
        candidates[cid] = {
            'id': cid, 'type': 'screen_ready', 'app_id': app_id, 'build': build, 'step': name,
            'from_screen': step.get('from_screen'), 'screen': step.get('to_screen'), 'marker': marker,
            'source_run': first_run, 'observations': len(rows_first),
            'evidence': [f"{first_run}/{rows_first[0][1]['before']}", f"{first_run}/{rows_first[0][1]['after']}"],
            'other_possible_markers': sorted(r for r in stable if r != marker),
            'status': 'candidate', 'applications': [],
        }
    for run in runs:
        for step in run['steps']:
            if step.get('action') == 'apply_knowledge' and step.get('candidate') in candidates:
                candidates[step['candidate']]['applications'].append(
                    {'run_id': run['id'], 'seq': step.get('seq'), 'test': step.get('test'), 'result': step.get('result'),
                     'verified': held(run, step)})
    for cand in candidates.values():
        results = [a['result'] for a in cand['applications']]
        if 'NOT_MET' in results:
            cand['status'] = 'ineffective'
        elif any(a['result'] == 'PASS' and a['verified'] for a in cand['applications']):
            cand['status'] = 'verified'
    return candidates, sorted(seen)


def derive_alternatives(app_id, build, build_key, runs):
    """Replacement locators: from a verified AI recovery, kept by verified reuse, retired when reuse misses.
    A reuse row carries its own origin, so the entry survives archiving the run that first found it."""
    found, uses = {}, []
    for run in runs:
        for step in run['steps']:
            action, result = step.get('action'), step.get('result')
            if action not in ('ai_recovery', 'reuse_locator'):
                continue
            original, replacement = step.get('original'), step.get('replacement')
            if not all(isinstance(x, dict) and all(isinstance(x.get(k), str) and x[k] for k in ('using', 'value'))
                       for x in (original, replacement)) or '[MASKED]' in f'{original}{replacement}':
                continue  # a masked value is not the locator that ran
            from mda.knowledge import read_only  # only runs that recovered something need the shared package
            if not read_only(replacement):
                continue
            identity = json.dumps([app_id, build_key.split('|')[0], original, replacement], sort_keys=True)
            aid = 'alt-' + hashlib.sha256(identity.encode()).hexdigest()[:8]
            reused = action == 'reuse_locator'
            verified = held(run, step)
            if reused:
                uses.append((aid, {'run_id': run['id'], 'seq': step.get('seq'), 'test': step.get('test'),
                                   'result': result, 'verified': verified}))
            if verified or (reused and result == 'NOT_MET'):
                source = step.get('source_run') if reused else run['id']
                if source:
                    found.setdefault(aid, {
                        'id': aid, 'type': 'locator_alternative', 'app_id': app_id, 'build': build,
                        'original': original, 'replacement': replacement, 'source_run': source,
                        'source_test': None if reused else step.get('test'),
                        'source_seq': step.get('source_seq') or (None if reused else step.get('seq')),
                        'session_id': step.get('session_id'), 'status': 'verified', 'applications': []})
    for aid, use in uses:
        if aid in found:
            found[aid]['applications'].append(use)
            if use['result'] == 'NOT_MET':
                found[aid]['status'] = 'ineffective'
    return found


def held(run, applied):
    """The marker or locator worked and the test then reached a passing check or ended PASS."""
    if applied.get('result') not in ('PASS', 'APPLIED'):
        return False
    test = applied.get('test')
    # a substitute the test then tried to read proved nothing, however the test ended
    if applied.get('original') and any(
            s.get('result') == 'REJECTED' and s.get('reason') == 'substituted element used for something other than an action'
            and s.get('test') == test and s.get('original') == applied['original']
            and s.get('replacement') == applied.get('replacement') for s in run['steps']):
        return False
    return any(s.get('test') == test and s.get('action') == 'check' and s.get('result') == 'PASS'
               and s.get('seq', 0) > applied.get('seq', 0) for s in run['steps']) \
        or any(i['test'] == test and i['status'] == 'PASS' for i in run['summary'] or [])


def build_knowledge(app_id, runs, warnings):
    builds = {}
    for run in sorted(runs, key=lambda r: (r['started'], r['id'])):
        builds.setdefault(run['build_key'], []).append(run)
    out = {}
    for key, group in builds.items():
        build = group[-1]['build']
        tests, failures, locators, exploratory = {}, {}, {}, []
        for run in group:
            for test, obs in ({} if controlled(run) else observations(run)).items():
                tests.setdefault(test, []).append(obs)
                if obs['signature']:
                    entry = failures.setdefault(obs['signature']['id'], {
                        'test': test, 'kind': obs['signature']['kind'], 'text': obs['signature']['text'], 'runs': []})
                    entry['runs'].append(run['id'])
            for step in run['steps']:
                if step.get('locator'):
                    loc = locators.setdefault(step['locator'], {'runs': [], 'actions': []})
                    if run['id'] not in loc['runs']:
                        loc['runs'].append(run['id'])
                    what = step.get('check') or step.get('action')
                    if what not in loc['actions']:
                        loc['actions'].append(what)
                if step.get('action') == 'note':
                    exploratory.append({'run_id': run['id'], 'source': run['kind'], 'seq': step.get('seq'),
                                        'type': step.get('result'), 'text': step.get('note')})
            if run['kind'] != 'replay':
                for log in sorted(run['dir'].glob('crash-*.log')):
                    crash = parse_crash(log.read_text(encoding='utf-8', errors='replace'), run['meta'].get('package'))
                    if crash:
                        exploratory.append({'run_id': run['id'], 'source': run['kind'], 'type': 'CRASH',
                                            'file': log.name, **crash,
                                            'text': f"{crash['exception']}: {crash['detail']}"})
        candidates, observed = derive_candidates(app_id, build, key, group, warnings)
        out[key] = {'build': build, 'runs': [r['id'] for r in group if not controlled(r)], 'tests': tests, 'failures': failures,
                    'locators': locators,
                    'candidates': candidates, 'observed_steps': observed,
                    'locator_alternatives': derive_alternatives(app_id, build, key, group),
                    'exploratory': exploratory}
    return {'app_id': app_id, 'builds': out}


RETIRABLE = {'candidates': ('id', 'type', 'step', 'marker', 'source_run', 'status', 'applications'),
             'locator_alternatives': ('id', 'type', 'original', 'replacement', 'source_run', 'status', 'applications')}


def read_retired(path, warnings):
    """{build key: (build, {section: {id: entry}})} of what an earlier analysis already retired."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        found = {key: (entry['build'], {section: {
            cid: c for cid, c in entry.get(section, {}).items()
            if c.get('status') == 'ineffective' and all(k in c for k in keys)
            and all('run_id' in a and 'result' in a for a in c['applications'])}
            for section, keys in RETIRABLE.items()}) for key, entry in data['builds'].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        warnings.append(f'previous knowledge.json unreadable: {type(err).__name__}')
        return {}
    return {key: value for key, value in found.items() if any(value[1].values())}


def keep_retired(knowledge, retired, seen_by=lambda run_id: True):
    """What was retired stays retired even when the run that rejected it has been archived.
    seen_by(run_id) limits a snapshot to the rejections it may know about."""
    for key, (build, sections) in retired.items():
        for section, entries in sections.items():
            for cid, old in entries.items():
                rejections = [a for a in old['applications'] if a['result'] == 'NOT_MET' and seen_by(a['run_id'])]
                if not rejections:
                    continue
                entry = knowledge['builds'].setdefault(key, {**json.loads(json.dumps(EMPTY)), 'build': build})
                current = entry[section].get(cid)
                if current is None:
                    entry[section][cid] = {**old, 'applications': [a for a in old['applications']
                                                                   if seen_by(a['run_id'])]}
                    continue
                known = {(a['run_id'], a.get('seq')) for a in current['applications']}
                current['applications'] += [a for a in rejections if (a['run_id'], a.get('seq')) not in known]
                current['status'] = 'ineffective'


# ---------- report ----------
def cell(text):
    return str(text).replace('|', '\\|').replace('\n', ' ')


EMPTY = {'runs': [], 'tests': {}, 'failures': {}, 'locators': {}, 'candidates': {}, 'observed_steps': [],
         'locator_alternatives': {}, 'exploratory': []}


def compare_run(current, old):
    obs = observations(current)
    if controlled(current):
        row = {'code': 'controlled', 'refs': [], 'text': 'Simulated run excluded from history'}
        return obs, sorted(obs), dict.fromkeys(obs, row)
    names = sorted(set(old['tests']) | set(obs)) if current['kind'] == 'replay' else []
    selected = current['meta'].get('selected_tests')  # absent in older runs: they count as the full suite
    if selected is not None:  # a test nobody asked to run is neither missing, fixed nor regressed
        names = sorted(set(selected) | set(obs))
    return obs, names, {n: compare(old['tests'].get(n, []), obs.get(n)) for n in names}


def case_signature(observation):
    """Null only for a pass. Text for a run without a product verdict is descriptive and never a failure
    identity: compare() only matches signatures of FAIL_PRODUCT observations."""
    if observation is None:
        return 'missing_result: no test result in this run'
    if observation['status'] == 'PASS':
        return None
    sig = observation['signature']
    if sig:
        return f"{sig['kind']}: {sig['text']}"
    return f"inconclusive: {observation['status']}: {normalize(observation['message'] or 'no message')}"


def selection_info(current, old):
    """Selected and executed case IDs of a run that recorded them; history tests outside it, by name."""
    meta = current['meta']
    if current['kind'] != 'replay' or meta.get('selected_tests') is None:
        return None
    return {'request': meta.get('selection'), 'selected_case_ids': meta.get('selected_case_ids'),
            'executed_case_ids': meta.get('executed_case_ids'),
            'not_selected_tests': sorted(set(old['tests']) - set(meta['selected_tests']))}


# ---------- effectiveness ----------
def timing(run, warnings=None):
    """Totals over the tests of timing.json; None when it is absent or damaged."""
    path = run['dir'] / 'timing.json'
    if not path.exists():
        return None
    try:
        rows = json.loads(path.read_text(encoding='utf-8'))['tests'].values()
        totals = {k: [r[k] for r in rows] for k in ('failed_lookups', 'wait_timeouts')}
        for value in (v for values in totals.values() for v in values):
            # the range test also rejects NaN and infinity
            if type(value) not in (int, float) or not 0 <= value <= MAX_TIMING:
                raise ValueError('timing value out of range')
    except Exception as err:  # optional measurement: never the reason an analysis fails
        if warnings is not None:
            warnings.append(f"timing.json for {run['id']} unreadable: {type(err).__name__}")
        return None
    return {k: int(sum(v)) for k, v in totals.items()} if rows else None


def duration(run):
    try:
        end = datetime.fromisoformat(run['meta']['finished_at'].replace('Z', '+00:00'))
        return round((end - run['started']).total_seconds(), 3)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def comparable_key(run):
    """What two runs must share to be compared; None for a run that is not a complete replay."""
    meta = run['meta']
    if controlled(run):
        return None
    results = {i['test']: i['status'] for i in run['summary'] or []}
    selected = meta.get('selected_tests') or list(results)
    device = meta.get('device') or {}
    broken = any(i.get('teardown_error') for i in run['summary'] or []) \
        or any(s.get('action') == 'teardown_error' or s.get('result') == 'ERROR_INCONCLUSIVE' for s in run['steps'])
    if run['kind'] != 'replay' or duration(run) is None or meta.get('pytest_exit') not in (None, 0, 1) \
            or not device.get('model') or not device.get('api') \
            or not selected or broken or any(results.get(t) not in CONCLUSIVE for t in [*selected, *results]):
        return None
    return (run['app_id'], run['build_key'], tuple(sorted(selected)), device.get('model'), device.get('api'),
            meta.get('install_mode') or 'default', bool(meta.get('ai_involved')))


def judge(without, with_):
    """Lower is better. Both arguments: one value per run."""
    if len(without) < MIN_RUNS or len(with_) < MIN_RUNS:
        verdict = 'insufficient'
    elif max(with_) < min(without):
        verdict = 'improved'
    elif min(with_) > max(without):
        verdict = 'worse'
    else:
        verdict = 'no_change'
    return {'verdict': verdict, 'without': without, 'with': with_}


def effectiveness(current, older):
    key = comparable_key(current)
    sides = {'without': [], 'with': []}
    for run in sorted(older, key=lambda r: (r['started'], r['id'])) + [current]:
        if key is None or comparable_key(run) != key:
            continue
        if any(s.get('action') == 'apply_knowledge' for s in run['steps']):
            sides['with'].append(run)
        # The observer's captures make a learning run no fair baseline; an adapter's own transition is in every run.
        elif not any(s.get('action') == 'transition' and s.get('auto') for s in run['steps']):
            sides['without'].append(run)
    values = {side: {'duration_s': [duration(r) for r in group],
                     'failed_lookups': [t['failed_lookups'] for t in map(timing, group) if t]}
              for side, group in sides.items()}
    changes = []
    for test in (key[2] if key and sides['with'] and sides['without'] else []):
        seen = {side: sorted({i['status'] for r in group for i in r['summary'] if i['test'] == test})
                for side, group in sides.items()}
        if seen['with'] != seen['without']:
            changes.append({'test': test, **seen})
    return {**{m: judge(values['without'][m], values['with'][m]) for m in ('duration_s', 'failed_lookups')},
            'runs_without': [r['id'] for r in sides['without']], 'runs_with': [r['id'] for r in sides['with']],
            'verdict_changes': changes}


VERDICT_LABELS = {'improved': 'improved', 'worse': 'worse', 'no_change': 'no clear change',
              'insufficient': 'insufficient data'}


def hermes_summary(current, old, new, measured):
    """Hermes figures (analysis 'hermes' and the report details). Only what the runs' own evidence shows."""
    applied = [s for s in current['steps'] if s.get('action') == 'apply_knowledge']
    if applied:
        passed = [s for s in applied if s.get('result') == 'PASS']
        reused = (f"{len(applied)} knowledge checks: {len(passed)} markers present, "
                  f"{sum(1 for s in applied if s.get('result') == 'NOT_MET')} misses")
        crashed = sum(1 for s in applied if s.get('result') == 'APP_CRASHED')
        reused += f'; {crashed} app crashes during checks (excluded)' if crashed else ''
        errors = sum(1 for s in applied if s.get('result') == 'ERROR')
        reused += f'; {errors} driver errors during checks' if errors else ''
    else:
        reused = 'no knowledge reused in this run'
    rejected = sorted({s.get('candidate') for s in applied if s.get('result') == 'NOT_MET'})
    retired = sum(c['status'] == 'ineffective' for c in new['candidates'].values())
    fresh = fresh_knowledge(old, new, current)
    seconds, times = duration(current), timing(current)
    took = f'{seconds:.0f} seconds' if seconds is not None else 'none'
    retries = (f"{times['failed_lookups']} failed lookups, {times['wait_timeouts']} wait timeouts"
               if times else 'no measurements (timing.json)')
    compare_text = '; '.join(
        f"{label} {VERDICT_LABELS[measured[m]['verdict']]} ({len(measured[m]['without'])} runs without / "
        f"{len(measured[m]['with'])} runs with knowledge)"
        for m, label in (('duration_s', 'duration'), ('failed_lookups', 'retry')))
    if measured['verdict_changes']:
        compare_text += '; verdict differences between groups: ' + ', '.join(c['test'] for c in measured['verdict_changes'])
    return [f'Reuse: {reused}.',
            f"Rejected: {', '.join(rejected) if rejected else 'absent from this run'}"
            + (f' (retired: {retired} candidate).' if retired else '.'),
            f"New: {', '.join(fresh) if fresh else 'none'}.",
            f'Duration: {took}; retry: {retries}.',
            f'Comparison: {compare_text}.']


def analysis(current, before, after, warnings):
    """The fixed machine-readable result (CONTRACT.md)."""
    key = current['build_key']
    old, new = before['builds'].get(key, EMPTY), after['builds'][key]
    obs, names, rows = compare_run(current, old)
    cases, totals = [], {}
    for name in names:
        o, row = obs.get(name), rows[name]
        sig = o and o['signature']
        totals[row['code']] = totals.get(row['code'], 0) + 1
        cases.append({'test': name, 'case': o.get('case') if o else None,
                      'status': o['status'] if o else None, 'comparison': row['code'],
                      'signature': case_signature(o),
                      'previous_run_id': row['refs'][-1]['run_id'] if row['refs'] else None,
                      'evidence': [str(current['dir'] / f) for f in sig['files']
                                   if (current['dir'] / f).exists()] if sig else []})
    learned = [{'type': 'screen_ready', **{k: c[k] for k in ('id', 'step', 'marker', 'source_run', 'status')}}
               for cid, c in new['candidates'].items()
               if old['candidates'].get(cid, {}).get('status') != c['status']]
    learned += [{k: c[k] for k in ('type', 'id', 'original', 'replacement', 'source_run', 'session_id', 'status')}
                for aid, c in new['locator_alternatives'].items()
                if old.get('locator_alternatives', {}).get(aid, {}).get('status') != c['status']]
    learned += [{'type': 'failure_identity', 'id': sid, 'test': f['test'], 'signature': f"{f['kind']}: {f['text']}",
                 'source_run': current['id']}
                for sid, f in new['failures'].items() if sid not in old['failures'] and current['id'] in f['runs']]
    learned += [{'type': 'locator', 'locator': loc, 'source_run': current['id']}
                for loc in new['locators'] if loc not in old['locators']]
    learned += [{'type': 'exploratory_observation', 'source_run': current['id'], 'kind': e['type'], 'text': e['text']}
                for e in new['exploratory'] if e['run_id'] == current['id']]
    applied = [{'candidate': s.get('candidate'), 'marker': s.get('marker'), 'step': s.get('step'),
                'source_run': s.get('source_run'), 'test': s.get('test'), 'seq': s.get('seq'), 'result': s['result'],
                'verified': held(current, s)}
               for s in current['steps'] if s.get('action') == 'apply_knowledge']
    result = {'hermes': [], 'run_id': current['id'], 'app_id': current['app_id'], 'build': current['build'],
              'apk_sha256': current['meta'].get('apk_sha256'),
              'history_run_ids': [] if controlled(current) else old['runs'], 'cases': cases, 'totals': totals, 'learned': learned,
              'applied': applied, 'warnings': warnings}
    selected = selection_info(current, old)
    if selected:
        result['selection'] = selected
    return result


def result_line(current):
    """The RESULT line the runner printed for this run (result.txt); None for runs made without it."""
    path = current['dir'] / 'result.txt'
    return path.read_text(encoding='utf-8-sig').strip() if path.exists() else None


# ---------- the short block QA reads first ----------
DETAILS = '## Technical details'
CHANGE_LABELS = {'repeated_failure': 'repeated', 'new_failure': 'new', 'changed_failure': 'changed failure',
             'inconclusive': 'inconclusive', 'missing_result': 'missing results', 'controlled': 'excluded from history'}
MAX_CASE_IDS, MAX_MESSAGE = 8, 200


def clock(seconds):
    if seconds is None:
        return 'none'
    minutes, secs = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return ' '.join(f'{v}{unit}' for v, unit in ((hours, 'h'), (minutes, 'm')) if v) + \
        (' ' if hours or minutes else '') + f'{secs}s'


def shorten(text):
    text = ' '.join(str(text).split())
    half = (MAX_MESSAGE - 5) // 2  # keep both ends: what was expected and what was observed
    return text if len(text) <= MAX_MESSAGE else f'{text[:half]} ... {text[-half:]}'


def failure_message(current, name, observation):
    sig = observation['signature']
    if sig and sig['kind'] == 'crash':
        return sig['text']
    # The summary exception may already be truncated. Use the recorded assertion
    # to lead with a differing field, without changing the full failure signature.
    if sig and sig['kind'] == 'assertion':
        for step in reversed(current['steps']):
            if step.get('test') != name or step.get('result') != 'FAIL' or not step.get('check'):
                continue
            expected, actual = step.get('expected'), step.get('actual')
            fields = []
            while isinstance(expected, dict) and isinstance(actual, dict):
                key = next((k for k in dict.fromkeys([*expected, *actual])
                            if k not in expected or k not in actual or expected[k] != actual[k]), None)
                if key is None:
                    break
                fields.append(key)
                expected, actual = expected.get(key, '<missing>'), actual.get(key, '<missing>')
            if fields:
                return f"{'/'.join(fields)}: expected {expected!r}, observed {actual!r} ({step['check']})"
            break
    return observation['message']


def reuse_text(current):
    """Marker presence only: a later passing check is a different fact and says nothing about the marker."""
    results = {}
    for s in current['steps']:
        if s.get('action') == 'apply_knowledge':
            results.setdefault(s.get('candidate'), []).append(s.get('result'))
    if not results:
        return 'no screen markers reused'
    missed = sum('NOT_MET' in r for r in results.values())
    present = sum(all(x == 'PASS' for x in r) for r in results.values())
    other = len(results) - missed - present
    text = f'reused {len(results)} screen markers: {present} present on time, {missed} missed'
    text += ' (retired)' if missed else ''
    return text + (f', {other} unverified (crash or driver error)' if other else '')


def effect_text(measured):
    found = [f"{label} {VERDICT_LABELS[measured[m]['verdict']]} ({len(measured[m]['without'])} runs without / "
             f"{len(measured[m]['with'])} runs with knowledge)"
             for m, label in (('duration_s', 'duration'), ('failed_lookups', 'retry'))
             if measured[m]['verdict'] in ('improved', 'worse')]
    if not found:
        return 'no demonstrated reduction in duration or retries'
    differ = '; verdicts differ between groups' if measured['verdict_changes'] else ''
    return '; '.join(found) + differ


def fresh_knowledge(old, new, current):
    candidates = [c for c in new['candidates'] if c not in old['candidates']]
    steps = set(new['observed_steps']) - set(old['observed_steps'])
    failures = [s for s, f in new['failures'].items() if s not in old['failures'] and current['id'] in f['runs']]
    fresh = [f'{len(candidates)} readiness candidates'] if candidates else []
    fresh += [f'{len(steps)} new transitions'] if steps else []
    fresh += [f'{len(failures)} new failure signatures'] if failures else []
    # learned here = verified and taught by this very run; a run that only reuses one is not its source
    saved = [a for a, alt in (new.get('locator_alternatives') or {}).items()
             if alt.get('status') == 'verified' and alt.get('source_run') == current['id']]
    fresh += [f'{len(saved)} verified alternative locators'] if saved else []
    return fresh


def ai_lines(current):
    """What AI and verified locator alternatives did in this run; only measured figures. A run with AI off that
    reused nothing gets no line: 'Model calls: 0' already says it."""
    meta, steps = current['meta'], current['steps']
    # a cached substitute is the same attempt handed out again
    asked = [s for s in steps if s.get('action') == 'ai_recovery' and not s.get('cached')]
    reused = [s for s in steps if s.get('action') == 'reuse_locator' and not s.get('cached')]
    if not meta.get('ai_enabled') and not asked and not reused:
        return []
    if meta.get('ai_involved'):
        blocked = dict.fromkeys(f"`{s['original']['using']}={s['original']['value']}`" for s in asked
                                if s.get('original'))
        why = f"yes, blocked locators: {', '.join(blocked) or 'unrecorded'}"
    elif asked:
        why = f"no, Hermes unavailable: {shorten(asked[-1].get('reason') or 'unrecorded')}"
    else:
        why = 'no, no blocked locator' if meta.get('ai_enabled') else 'no (disabled)'
    verified = sum(held(current, s) for s in asked)
    again = sum(held(current, s) for s in reused)
    missed = sum(s.get('result') == 'NOT_MET' for s in reused)
    lines = [f'AI: {why}',
             f'Recovery: {len(asked)} attempts, {verified} verified | verified locator reuses: {again}'
             + (f', {missed} stale (retired)' if missed else '')]
    if asked:
        usage = [s.get('usage') or {} for s in asked if s.get('agent_ran')]

        def total(key):
            measured = [u[key] for u in usage if isinstance(u.get(key), int)]
            if len(measured) < len(usage):  # Hermes ran but did not report it: never shown as 0
                return 'Unknown' + (f' (measured {sum(measured)} in {len(measured)}/{len(usage)} invocations)' if measured else '')
            return f'{sum(measured)}'

        lines.append(f"Hermes Agent: {len(usage)} invocations | model requests: {total('api_calls')} | "
                     f"token: {total('total_tokens')}")
    return lines


def persona_line(current):
    selected = current['meta'].get('selected_personas') or {}
    labels = {'PASS': 'PASS', 'FAIL_PRODUCT': 'product failures', 'ERROR_INCONCLUSIVE': 'ERROR', 'SKIPPED': 'SKIPPED'}
    statuses = {}
    for row in current['summary'] or []:
        statuses.setdefault(selected.get(row['test']), []).append(row['status'])
    parts = []
    for persona in ('perfectionist', 'diligent', 'chaotic'):
        if persona in selected.values():
            results = statuses.get(persona, [])
            counts = ', '.join(f'{results.count(status)} {label}' for status, label in labels.items() if status in results)
            parts.append(f"{persona} {counts or '0 result'}")
    return ['Persona: ' + ' | '.join(parts)] if parts else []


def short_block(current, runs, old, new, measured):
    meta = current['meta']
    obs, names, rows = compare_run(current, old)
    case_of = {i['test']: i.get('case') for r in sorted(runs, key=lambda r: r['started'])
               if r['started'] <= current['started'] for i in r['summary'] or [] if i.get('case')}
    case_of.update(zip(meta.get('selected_tests') or [], meta.get('selected_case_ids') or []))
    ids = meta.get('selected_case_ids') or [case_of[t] for t in obs if t in case_of]
    if not ids or len(ids) > MAX_CASE_IDS:
        scope = f'{len(ids) or len(names)} case'
    else:
        scope = ', '.join(map(str, ids))
    calls = meta.get('model_calls', 0 if meta.get('ai_involved') is False else 'unrecorded')
    if meta.get('model_calls_unknown'):  # a Hermes turn ran without a reported request count
        calls = 'Unknown'
    failures = []
    if current['kind'] == 'replay':
        statuses = [o['status'] for o in obs.values()]
        passed, failed, errors = (statuses.count(x) for x in ('PASS', 'FAIL_PRODUCT', 'ERROR_INCONCLUSIVE'))
        skipped, missing = statuses.count('SKIPPED'), sum(1 for n in names if n not in obs)
        verdicts = (f'Results: {passed + failed + errors} run | {passed} PASS | {failed} product failures | '
                    f'{errors + missing} other errors (ERROR/missing results)' + (f' | {skipped} SKIPPED' if skipped else ''))
        for name in names:
            o = obs.get(name)
            if o and o['status'] == 'PASS':
                continue
            message = failure_message(current, name, o) if o else None
            verdict = {None: 'NO RESULT', 'FAIL_PRODUCT': 'FAIL', 'ERROR_INCONCLUSIVE': 'ERROR'}
            status = o['status'] if o else None
            label = case_of.get(name) or name
            if o is None and label != name:
                label = f'{label} / {name}'
            line = f"- {label}: {verdict.get(status, status)}, {CHANGE_LABELS[rows[name]['code']]}"
            failures.append(line + (f': {shorten(message)}' if message else ''))
            if o and o.get('teardown_error') and o['status'] == 'FAIL_PRODUCT':
                failures.append(f"  - Teardown ERROR: {shorten(o['teardown_error'])}")
    else:
        verdicts = 'Results: exploratory run without a pytest verdict'
    runner = result_line(current)
    fresh = fresh_knowledge(old, new, current)
    lines = [f"# {current['app_id']} {current['build']}: {scope}", '', verdicts, *persona_line(current),
             *([f'Runner: `{runner}`'] if runner else []),
             f'Duration: {clock(duration(current))} | Model calls: {calls}']
    if failures:
        lines += ['', 'Failures:', *failures, '']
    lines += [f'Hermes: {reuse_text(current)}',
              f"New learning: {', '.join(fresh) if fresh else 'none'}",
              f'Effect: {effect_text(measured)}', *ai_lines(current)]
    if controlled(current):  # first of all, so it cannot be taken for an ordinary run
        lines = [f"Controlled simulation: {shorten(controlled(current))}", '', *lines]
    # two trailing spaces keep one line per fact when the Markdown is rendered
    return [f'{line}  ' if line and not line.startswith(('#', '- ')) else line for line in lines]


def candidate_table(current):
    """One row per candidate the runner used: how often its marker was there, and nothing about later checks."""
    package = current['meta'].get('package')
    used = {}
    for s in current['steps']:
        if s.get('action') == 'apply_knowledge':
            used.setdefault((s.get('candidate'), s.get('marker')), []).append(s.get('result'))
    if not used:
        return ['The runner used no candidates in this run.']
    lines = ['| Candidate | Marker | Present | Miss | App crash | Lookup errors |', '|---|---|---|---|---|---|']
    for (cid, marker), results in used.items():
        marker = str(marker).removeprefix(f'{package}:id/')
        counts = ' | '.join(str(results.count(x)) for x in ('PASS', 'NOT_MET', 'APP_CRASHED', 'ERROR'))
        lines.append(f'| `{cell(cid)}` | `{cell(marker)}` | {counts} |')
    return lines + ['', '`Miss` = missing marker retires the candidate. Crashes and driver errors '
                        'are excluded.']


def report(current, runs, before, after, warnings, report_dir, summary, measured, knowledge_file):
    key = current['build_key']
    old = before['builds'].get(key, EMPTY)
    new = after['builds'][key]
    by_id = {r['id']: r for r in runs}

    def link(run_id, name):
        path = by_id[run_id]['dir'] / name
        try:
            target = os.path.relpath(path, report_dir).replace('\\', '/')
        except ValueError:
            target = path.as_uri()
        return f'[{name}](<{target}>)'

    meta = current['meta']
    obs, names, rows = compare_run(current, old)
    lines = [*short_block(current, runs, old, new, measured), '', DETAILS, '',
             f"- Run: `{current['id']}` ({current['kind']}, {'AI recovery' if 'ai_enabled' in meta else 'AI exploration'}: "
             f"{'yes' if meta.get('ai_involved') else 'no'}, "
             f"model calls: {'Unknown' if meta.get('model_calls_unknown') else meta.get('model_calls', 'unrecorded')})",
             f"- APK SHA-256: `{meta.get('apk_sha256') or 'unrecorded'}`",
             f"- Evidence: `{current['dir']}`",
             f"- Device: {json.dumps(meta.get('device'), ensure_ascii=False)}",
             '- Comparison history: excluded simulated run' if controlled(current) else
             f"- Comparison history: {len(old['runs'])} earlier runs with the same app and build"
             + (f" ({old['runs'][0]} .. {old['runs'][-1]})" if old['runs'] else ''), '']
    chosen = selection_info(current, old)
    if chosen:
        lines[-1:] = [f"- Selected cases: {', '.join(map(str, chosen['selected_case_ids'] or [])) or '-'}",
                      f"- Executed cases: {', '.join(map(str, chosen['executed_case_ids'] or [])) or '-'}",
                      f"- Unselected (excluded from comparison): {len(chosen['not_selected_tests'])} test", '']

    lines += ['### Hermes', '', *[f'- {line}' for line in summary], '']

    if current['kind'] == 'replay':
        if not obs:
            lines += [f"**No tests ran (pytest_exit={meta.get('pytest_exit')}): no verdict "
                      'or confirmed resolutions.**', '']
        def count(*codes):
            return sum(1 for r in rows.values() if r['code'] in codes)
        statuses = [o['status'] for o in obs.values()]
        runner = result_line(current)
        lines += ['### Verdicts', '',
                  f"- Pytest: **{statuses.count('PASS')} PASS, {statuses.count('FAIL_PRODUCT')} FAIL, "
                  f"{statuses.count('ERROR_INCONCLUSIVE')} ERROR, {statuses.count('SKIPPED')} SKIPPED**",
                  *([f'- Runner summary: `{runner}`'] if runner else []),
                  f"- History: {count('still_passing')} still passing, {count('repeated_failure')} repeated failures, "
                  f"{count('new_failure')} new failures, {count('changed_failure')} changed failure, "
                  f"{count('now_passing')} now passing, {count('first_seen_pass')} first passes, "
                  f"{count('missing_result', 'inconclusive')} missing results",
                  '- Recurring failures still count as FAIL.', '',
                  '| Test | Verdict | History | Reference run |', '|---|---|---|---|']
        for name in names:
            refs = ', '.join(dict.fromkeys(r['run_id'] for r in rows[name]['refs'])) or '-'
            status = obs[name]['status'] if name in obs else '(absent)'
            persona = (meta.get('selected_personas') or {}).get(name)
            test = f'`{cell(name)}`' + (f' ({cell(persona)})' if persona else '')
            lines.append(f"| {test} | {status} | {cell(rows[name]['text'])} | {refs} |")
        lines += ['', '### Failure details', '']
        failed = [n for n in names if n in obs and obs[n]['status'] != 'PASS']
        for name in failed:
            o = obs[name]
            lines += [f'#### `{name}`: {o["status"]}', '', f"- Message: {o['message']}"]
            sig = o['signature']
            if sig and sig['id'] in new['failures']:  # a controlled run's failure has no history
                seen = new['failures'][sig['id']]['runs']
                upto = seen  # this run and older ones only
                lines += [f"- Signature `{sig['id']}` ({sig['kind']}): {sig['text']}",
                          f'- Observed in {len(upto)} replays to date, first in {upto[0]}',
                          '- Evidence: ' + (', '.join(link(current['id'], f) for f in sig['files']
                                                      if (current['dir'] / f).exists()) or 'no file')]
                if sig['kind'] == 'crash':
                    exception = sig['text'].split(':')[0]
                    for e in new['exploratory']:
                        if e['type'] == 'CRASH' and e['exception'] == exception \
                                and by_id[e['run_id']]['started'] < current['started']:
                            lines.append(f"- Same exception in exploration (observation only): "
                                         f"{link(e['run_id'], e['file'])} from {e['run_id']}")
            lines.append('')
        if not failed:
            lines += ['No failures in this run.' if obs else 'No tests ran. Failure status is unknown.',
                      '']
    else:
        lines += ['### Exploration observations', '']
        mine = [e for e in new['exploratory'] if e['run_id'] == current['id']]
        lines += [f"- [{e['type']}] source {e['source']} {current['id']}"
                  + (f" step {e['seq']}" if e.get('seq') else f" file {link(current['id'], e['file'])}")
                  + f": {e['text']}" for e in mine] or ['No notes or crash logs in this run.']
        lines.append('')

    lines += ['### New knowledge', '']
    learned = []
    for cid, c in new['candidates'].items():
        if cid not in old['candidates'] and c['source_run'] == current['id']:
            learned += [
                f"- **Candidate `{cid}`** ({c['status']}): after step `{c['step']}`, screen `{c['screen']}` is ready when it shows "
                f"`{c['marker']}` (present after every transition and absent before it, {c['observations']} observations). "
                f"Eligible for the next run. Evidence: "
                + ', '.join(link(current['id'], e.split('/', 1)[1]) for e in c['evidence'])]
    for cid, c in new['candidates'].items():
        was = old['candidates'].get(cid, {}).get('status')
        if was and was != c['status']:
            learned.append(f"- Candidate `{cid}` status changed: {was} -> **{c['status']}**")
    for sid, f in new['failures'].items():
        if sid not in old['failures'] and current['id'] in f['runs']:
            learned.append(f"- New failure signature `{sid}` for `{f['test']}`: {f['text']}")
    fresh = [loc for loc in new['locators'] if loc not in old['locators']]
    if fresh:
        learned.append(f"- {len(fresh)} locators first used on this build: "
                       + ', '.join(f'`{x.split(":id/")[-1] if x.startswith("id=") else x}`' for x in fresh[:12]) + (' ...' if len(fresh) > 12 else ''))
    lines += learned or ['No new candidates, failures or locators.']

    lines += ['', '### Knowledge reused', '', *candidate_table(current)]

    statuses = [c['status'] for c in new['candidates'].values()]
    counts = ', '.join(f'{statuses.count(x)} {x}' for x in sorted(set(statuses))) or 'none'
    lines += ['', '### Saved candidates for this build', '', f'- {counts}', f'- Details: `{knowledge_file}`']
    notes = [e for e in old['exploratory'] if e['type'] == 'BUG']
    if notes and current['kind'] == 'replay':
        lines += ['', '### Earlier AI exploration notes (reference only)', '']
        lines += [f"- {e['run_id']} step {e['seq']}: {e['text']}" for e in notes]
    if warnings:
        lines += ['', '### Analysis warnings', ''] + [f'- {w}' for w in warnings]
    return '\n'.join(lines) + '\n'


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(path)


def analyse(run_dir, runs_root, out_root, *, memory_root=None):
    warnings = []
    current = load_run(run_dir)
    if current['kind'] == 'replay':
        if current['summary'] is None:
            raise Incomplete(f"{current['id']}: missing summary.json "
                             f"(pytest_exit={current['meta'].get('pytest_exit')})")
    elif not current['steps']:
        raise Incomplete(f"{current['id']}: exploratory run missing steps.jsonl")
    every = load_runs(runs_root, warnings)
    every[current['id']] = current
    runs = [r for r in every.values() if r['app_id'] == current['app_id']]
    label_builds(runs)
    older = [r for r in runs if r['started'] < current['started']]  # strictly
    before = build_knowledge(current['app_id'], older, [])
    upto = build_knowledge(current['app_id'], older + [current], warnings)
    everything = build_knowledge(current['app_id'], runs, [])
    out = Path(out_root).resolve()
    memory = (Path(memory_root).resolve() if memory_root else out / 'memory') / current['app_id'] / 'knowledge.json'
    retired = read_retired(memory, warnings)
    keep_retired(before, retired, lambda run_id: run_id < current['id'])  # run ids begin with their UTC time
    keep_retired(upto, retired, lambda run_id: run_id <= current['id'])
    keep_retired(everything, retired)
    report_dir = out / 'evidence' / 'reports' / current['app_id']
    result = analysis(current, before, upto, warnings)
    timing(current, warnings)  # only to say so when the file is damaged
    result['effectiveness'] = effectiveness(current, older)
    key = current['build_key']
    summary = hermes_summary(current, before['builds'].get(key, EMPTY), upto['builds'][key], result['effectiveness'])
    result['hermes'] = summary
    shared = (summary, result['effectiveness'], memory)
    text = report(current, runs, before, upto, warnings, report_dir, *shared)
    write(memory,
          json.dumps(everything, indent=2, ensure_ascii=False) + '\n')
    write(report_dir / f"analysis-{current['id']}.json", json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    write(out / 'evidence' / 'report.md', report(current, runs, before, upto, warnings, out / 'evidence', *shared))
    write(report_dir / f"report-{current['id']}.md", text)
    return report_dir / f"report-{current['id']}.md", summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run', required=True)
    parser.add_argument('--runs', default=ROOT / 'evidence' / 'runs', help='run folders used as history')
    parser.add_argument('--out', help='root for memory/ and evidence/reports/')
    args = parser.parse_args(argv)
    try:
        # An explicit --out is a self-contained analysis, even in a runner shell.
        memory_root = None if args.out else os.environ.get('MDA_MEMORY')
        path, _ = analyse(args.run, args.runs, args.out or ROOT, memory_root=memory_root)
        block = path.read_text(encoding='utf-8').split(f'\n{DETAILS}\n')[0]
    except Exception as err:  # QA must see that there is no analysis, not a stale report
        print(f'HERMES ANALYSIS NOT COMPLETED: {type(err).__name__}: {err}', file=sys.stderr)
        return 2
    print(*(line.rstrip() for line in block.strip().splitlines()), sep='\n')
    print(f'Report: {path}')
    return 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding='utf-8')
    sys.exit(main())
