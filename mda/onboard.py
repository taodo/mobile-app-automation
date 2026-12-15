"""CLI glue for scripts/onboard.ps1: profile and inputs, discovery, review file, export. No logic of its own."""
import argparse
import filecmp
import json
import shutil
import sys
from pathlib import Path

from mda import export, review, rules
from mda.config import ROOT, SetupError, app_ids, load


def _app_dir(app_id, root):
    return Path(root) / 'apps' / app_id


def prepare(app_id, apk=None, data=None, rule_files=(), root=ROOT):
    """Profile (new from the APK, or the existing one), then copies of the data and rules files inside it."""
    if app_id in app_ids(root):
        config = load(app_id, root)
        if apk:
            from mda import apk as apk_tools
            apk_tools.check(config, apk)  # same package, any build
        print(f"Profile: apps/{app_id}/app.json (existing, {config['package']})")
    else:
        if not apk:
            raise SetupError(f"No profile '{app_id}' yet: give -Apk to create it")
        config = export.create_profile(app_id, apk, root=root)
        print(f"Profile: apps/{app_id}/app.json created for {config['package']}")
    folder = _app_dir(app_id, root)
    if data:
        target = folder / 'data.txt'
        if target.exists() and not filecmp.cmp(data, target, shallow=False):
            raise SetupError(f"apps/{app_id}/data.txt already exists with other values: edit that file instead")
        shutil.copyfile(data, target)
        print(f"Demo data: apps/{app_id}/data.txt")
    for path in rule_files:
        target = folder / 'rules' / Path(path).name
        if target.exists() and not filecmp.cmp(path, target, shallow=False):
            raise SetupError(f"apps/{app_id}/rules/{target.name} already exists with other rules: edit it there "
                             "or give the new file another name")
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, target)
    rule_paths = stored_rules(app_id, root)
    if rule_paths:
        loaded = rules.load(rule_paths, None)
        if loaded['errors']:
            raise SetupError('Rules file errors:\n  ' + '\n  '.join(loaded['errors']))
        print(f"Rules: {', '.join(p.name for p in rule_paths)} checked (the build scope is applied at discovery)")
    return config


def stored_rules(app_id, root=ROOT):
    return sorted((_app_dir(app_id, root) / 'rules').glob('*.txt'))


def _summary(result):
    print(f"Review file: {result['path']}")
    if result['added']:
        print(f"New cases to review: {', '.join(result['added'])}")
    if result['pending']:
        print(f"Need a QA decision before export: {', '.join(result['pending'])}")
    if not result['added'] and not result['pending']:
        print('No new case proposals.')
    print('Next: edit the review file, set "status: approved", then run onboard.ps1 -App <app> -Export')


def discover(app_id, charter, provider=None, model=None, root=ROOT):
    from mda import discovery
    data = _app_dir(app_id, root) / 'data.txt'
    run_dir = discovery.run(app_id, charter, stored_rules(app_id, root), data if data.exists() else None,
                            provider=provider, model=model)
    found = json.loads((Path(run_dir) / 'discovery.json').read_text(encoding='utf-8'))
    usage = found.get('usage') or {}
    calls = usage.get('api_calls')
    print(f"Discovery run: {Path(run_dir).name}  ({found.get('status')}: {found.get('stop_reason')})")
    print(f"Explored: {found.get('explored')}")
    print(f"Hermes: {usage.get('agent_invocations', 0)} invocation(s), model requests: "
          f"{'unknown' if calls is None else calls}")
    _summary(review.merge(app_id, Path(run_dir) / 'discovery.json', root=root))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='mda.onboard')
    parser.add_argument('action', choices=('prepare', 'review', 'discover', 'export'))
    parser.add_argument('--app', required=True)
    parser.add_argument('--apk')
    parser.add_argument('--data')
    parser.add_argument('--rules', action='append', default=[])
    parser.add_argument('--charter')
    parser.add_argument('--provider')
    parser.add_argument('--model')
    args = parser.parse_args(argv)
    try:
        if args.action == 'prepare':
            prepare(args.app, args.apk, args.data, args.rules)
        elif args.action == 'review':
            load(args.app)
            _summary(review.merge(args.app))
        elif args.action == 'discover':
            load(args.app)
            discover(args.app, args.charter, args.provider, args.model)
        else:
            load(args.app)
            results = export.run(args.app)
            if any(r['outcome'] == 'exported' for r in results):
                print(f"Run one: scripts\\run_tests.ps1 -App {args.app} -Case <ID>")
    except (SetupError, OSError, ValueError) as error:  # unreadable inputs or files: setup, never a verdict
        print(f'SETUP FAILED: {type(error).__name__}: {error}' if not isinstance(error, SetupError)
              else f'SETUP FAILED: {error}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
