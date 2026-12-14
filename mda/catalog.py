"""Suite and case selection. Collects with pytest only: no device, no Appium, no run folder.

    python -m mda.catalog --app=<app_id> [--suite=ID|all] [--case=ID] [--filter=EXPR] [--list-suites|--list-cases]

Without a list flag it prints the run plan as JSON. Exit code 2 on any selection problem.
"""
import argparse
import contextlib
import io
import json
import sys

import pytest

from mda.config import ROOT, SetupError, load


def case_id(item):
    """The single case ID of a collected test, or None when it has none or more than one."""
    marks = list(item.iter_markers('case'))
    if len(marks) != 1 or len(marks[0].args) != 1 or not str(marks[0].args[0]).strip():
        return None
    return str(marks[0].args[0])


class _Collector:
    def __init__(self):
        self.all, self.kept = [], []

    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(self, items):  # before -k removes anything
        self.all = [{'nodeid': i.nodeid, 'file': i.nodeid.split('::')[0], 'test': i.name, 'case': case_id(i)}
                    for i in items]

    def pytest_collection_finish(self, session):
        self.kept = [i.nodeid for i in session.items]


def collect(files, keyword=None, root=ROOT):
    """(every case in the files, nodeids that survive -k)."""
    collector, output = _Collector(), io.StringIO()
    args = [str(root / f) for f in files]
    args += ['--collect-only', '-q', '--rootdir', str(root), '-p', 'no:cacheprovider']
    if keyword:
        args += ['-k', keyword]
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = pytest.main(args, plugins=[collector])
    if code not in (0, 5):
        raise SetupError(f'Test collection failed (pytest exit {int(code)}):\n{output.getvalue().strip()}')
    return collector.all, collector.kept


def registry(config, cases):
    """Cases in suite registration order, each once, with the suites that contain it. Validates the IDs."""
    rows, seen = [], {}
    for suite, files in config['suites'].items():
        for file in files:
            for case in (c for c in cases if c['file'] == file):
                if case['nodeid'] not in seen:
                    seen[case['nodeid']] = {**case, 'suites': []}
                    rows.append(seen[case['nodeid']])
                seen[case['nodeid']]['suites'].append(suite)
    unmarked = [r['nodeid'] for r in rows if r['case'] is None]
    if unmarked:
        raise SetupError(f"Every test needs exactly one @pytest.mark.case(ID). Fix: {', '.join(unmarked)}")
    ids = [r['case'] for r in rows]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise SetupError(f"Duplicate case ID in app {config['app_id']}: {', '.join(duplicates)}")
    names = [r['test'] for r in rows]
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:  # results and Hermes history are keyed by test name: two files may not share one
        raise SetupError(f"Duplicate test name in app {config['app_id']}: {', '.join(repeated)}")
    return rows


def choose(config, rows, suite=None, case=None, keyword=None, kept=None):
    """Pure selection. suite None = default suite, or every suite when only a case is given."""
    app_id, suites = config['app_id'], config['suites']
    for name, value in (('-Suite', suite), ('-Case', case), ('-Filter', keyword)):
        if value is not None and not value.strip():
            raise SetupError(f'{name} is empty.')
    if case is not None and keyword is not None:
        raise SetupError('-Case and -Filter cannot be combined: -Case already names one exact test.')
    if suite is not None and suite != 'all' and suite not in suites:
        raise SetupError(f"Unknown suite '{suite}' for {app_id}. Available: {', '.join(suites)}, all")
    if suite is None:
        suite = 'all' if case is not None else config['default_suite']
    wanted = list(suites) if suite == 'all' else [suite]
    if case is not None:
        match = [r for r in rows if r['case'] == case]
        if not match:
            raise SetupError(f"Unknown case '{case}' for {app_id}. Use -ListCases.")
        if not set(match[0]['suites']) & set(wanted):
            raise SetupError(f"Case {case} is not in suite '{suite}'; it belongs to: {', '.join(match[0]['suites'])}")
        return suite, match
    empty = [s for s in wanted if not any(s in r['suites'] for r in rows)]
    if empty:
        raise SetupError(f"Suite '{empty[0]}' of {app_id} has no test cases.")
    chosen = [r for r in rows if set(r['suites']) & set(wanted)]
    if keyword is not None:
        chosen = [r for r in chosen if r['nodeid'] in (kept or ())]
        if not chosen:
            raise SetupError(f"-Filter '{keyword}' matches no test in suite '{suite}'.")
    return suite, chosen


def _files(config, root):
    files = list(dict.fromkeys(f for group in config['suites'].values() for f in group))
    return files, [f for f in files if (root / f).is_file()]


def plan(app_id, suite=None, case=None, keyword=None, root=ROOT):
    config = load(app_id, root)
    _, present = _files(config, root)
    if not present:
        raise SetupError(f'No test file of {app_id} exists.')
    cases, kept = collect(present, keyword if keyword and keyword.strip() else None, root)
    rows = registry(config, cases)
    used, chosen = choose(config, rows, suite, case, keyword, set(kept))
    # A registered file that is missing or holds no test makes its suite unrunnable, not silently smaller.
    if case is None:
        for name in config['suites'] if used == 'all' else [used]:
            hollow = [f for f in config['suites'][name] if not any(c['file'] == f for c in cases)]
            if hollow:
                raise SetupError(f"Suite '{name}' has no test cases in: {', '.join(hollow)}")
    return {'app_id': app_id, 'suite': used, 'case': case, 'filter': keyword,
            'nodeids': [r['nodeid'] for r in chosen], 'case_ids': [r['case'] for r in chosen]}


def listing(app_id, suite=None, keyword=None, cases_too=True, root=ROOT):
    config = load(app_id, root)
    _, present = _files(config, root)
    cases, kept = collect(present, keyword if keyword and keyword.strip() else None, root) if present else ([], [])
    rows = registry(config, cases)
    if not cases_too:
        return [f"{name}{' (default)' if name == config['default_suite'] else ''}: "
                f"{sum(name in r['suites'] for r in rows)} case(s)  {', '.join(files)}"
                for name, files in config['suites'].items()]
    if suite is not None or keyword is not None:
        _, rows = choose(config, rows, suite if suite is not None else 'all', None, keyword, set(kept))
    return [f"{r['case']}  {','.join(r['suites'])}  {r['test']}" for r in rows]


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', required=True)
    parser.add_argument('--suite')
    parser.add_argument('--case')
    parser.add_argument('--filter')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--list-suites', action='store_true')
    group.add_argument('--list-cases', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.list_suites or args.list_cases:
            if args.case is not None or (args.list_suites and (args.suite is not None or args.filter is not None)):
                raise SetupError('-ListSuites takes only -App; -ListCases takes -App, -Suite and -Filter.')
            print('\n'.join(listing(args.app, args.suite, args.filter, args.list_cases)))
        else:
            print(json.dumps(plan(args.app, args.suite, args.case, args.filter)))
    except SetupError as err:
        print(f'SELECTION ERROR: {err}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
