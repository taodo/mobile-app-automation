"""CLI glue for scripts/onboard.ps1: profile and inputs, discovery, review file, export. No logic of its own."""
import argparse
import json
import re
import sys
from pathlib import Path

from mda import export, review, rules
from mda.config import ROOT, SetupError, app_ids, load
from mda.steps import load_data


def _app_dir(app_id, root):
    return Path(root) / 'apps' / app_id


def prepare(app_id, apk=None, data=None, rule_files=(), root=ROOT):
    """Validate the inputs before creating or editing files in the app profile."""
    existing = app_id in app_ids(root)
    if existing:
        config = load(app_id, root)
        if apk:
            from mda import apk as apk_tools
            apk_tools.check(config, apk)  # same package, any build
    else:
        if not apk:
            raise SetupError(f"No profile '{app_id}' yet: give -Apk to create it")
        export.validate_app_id(app_id)

    folder = _app_dir(app_id, root)
    inputs = {}
    data_target = folder / 'data.txt'
    if data:
        path = Path(data)
        content = path.read_bytes()
        if data_target.exists() and data_target.read_bytes() != content:
            raise SetupError(f"apps/{app_id}/data.txt already exists with other values: edit that file instead")
        load_data(path)
        inputs[data_target] = content
    else:
        load_data(data_target)

    rule_paths = {path.name.lower(): path for path in stored_rules(app_id, root)}
    for path in rule_files:
        path = Path(path)
        if path.suffix.lower() != '.txt':
            raise SetupError(f'Rules files must have a .txt extension: {path.name}')
        content = path.read_bytes()
        key = path.name.lower()
        target = folder / 'rules' / path.name
        prior = rule_paths.get(key)
        if prior and prior.read_bytes() != content:
            raise SetupError(f"apps/{app_id}/rules/{target.name} already exists with other rules: edit it there "
                             "or give the new file another name")
        if prior is None:
            rule_paths[key] = path
            inputs[target] = content
    if rule_paths:
        loaded = rules.load(rule_paths.values(), None)
        if loaded['errors']:
            raise SetupError('Rules file errors:\n  ' + '\n  '.join(loaded['errors']))

    if not existing:
        config = export.create_profile(app_id, apk, root=root)
    for target, content in inputs.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open('xb') as handle:
                handle.write(content)
        except FileExistsError:
            if target.read_bytes() != content:
                raise SetupError(f'{target} changed during import. Review it and retry.') from None
    status = 'existing' if existing else 'created'
    print(f"Profile: apps/{app_id}/app.json ({status}, {config['package']})")
    if data:
        print(f"Demo data: apps/{app_id}/data.txt")
    if rule_paths:
        print(f"Rules: {', '.join(p.name for p in rule_paths.values())} checked (build scope is applied at discovery)")
    return config


def stored_rules(app_id, root=ROOT):
    return rules.stored(_app_dir(app_id, root) / 'rules')


def _summary(result):
    print(f"Review file: {result['path']}")
    if result['added']:
        print(f"New cases to review: {', '.join(result['added'])}")
    if result['pending']:
        print(f"Need a QA decision before export: {', '.join(result['pending'])}")
    if not result['added'] and not result['pending']:
        print('No new case proposals.')
        return
    print('Next: check expectations and resolve questions in the review file. '
          'Set "status: approved" only for cases ready to export, then run '
          f'.\\scripts\\onboard.ps1 -App {result["path"].parent.name} -Export')


def usage_line(usage):
    """Hermes usage in words: a partial count is never shown as an exact total."""
    invocations = usage.get('agent_invocations', 0)
    calls, unknown = usage.get('api_calls'), usage.get('calls_unknown')
    if unknown is None:  # files written before partial counts were kept
        unknown = invocations if calls is None else 0
    if unknown == 0:
        requests = f"model requests: {calls or 0}"
    elif unknown >= invocations:
        requests = "model requests: unknown"
    else:
        requests = f"{calls or 0} confirmed model request(s), {unknown} invocation(s) with unknown usage"
    tokens = f", {usage['total_tokens']} tokens counted" if usage.get('total_tokens') else ''
    return f"Hermes: {invocations} invocation(s), {requests}{tokens}"


def _ps(value):
    """A PowerShell argument that survives copy-paste."""
    text = str(value)
    return text if re.fullmatch(r'[\w.:@+/=-]+', text) and not text.startswith('-') else "'" + text.replace("'", "''") + "'"


def retry_command(app_id, run_id, provider=None, model=None):
    command = f".\\scripts\\onboard.ps1 -App {_ps(app_id)} -FromRun {_ps(run_id)} -AI"
    return command + (f" -Provider {_ps(provider)}" if provider else '') + (f" -Model {_ps(model)}" if model else '')


def report(app_id, found_path, provider=None, model=None, root=ROOT, *, cached=False):
    """Print one discovery outcome and merge its proposals. Returns the exit code (0 usable, 2 not)."""
    found_path = Path(found_path)
    found = json.loads(found_path.read_text(encoding='utf-8'))
    run_id = found_path.parent.name
    done = sum(1 for step in found.get('steps', []) if step.get('result') == 'DONE')
    stop = str(found.get('stop_reason') or '')
    print(f"Discovery run: {run_id}  ({found.get('status')}: {stop})")
    print(f"Explored: {found.get('explored')}")
    if cached:
        print(f"Reusing saved case drafts. {usage_line({})} for this command.")
    else:
        print(usage_line(found.get('usage') or {}))
    if found.get('proposal_error'):
        print(f"Case drafting failed: {found['proposal_error']}")
        print(f"The {done} explored action(s) are kept in evidence\\runs\\{run_id}. Draft cases again, without exploring:")
        print('  ' + retry_command(app_id, run_id, provider, model))
        return 2
    if not found.get('proposals'):
        # A retry file keeps the exploration's stop reason; its own drafting succeeded here.
        if stop.startswith('Hermes ') and found.get('status') != 'done' and not found.get('retry_of'):
            print(f"Hermes stopped the exploration: {stop}")
            if done:
                print(f"The {done} explored action(s) are kept. Once Hermes works, draft cases from them:")
                print('  ' + retry_command(app_id, run_id, provider, model))
            else:
                print('Nothing was explored: check the provider setup, then run the discovery again.')
            return 2
        print('No eligible flows to propose: nothing to review from this run.')
        return 0
    if found.get('status') != 'done':
        print(f"Exploration stopped early ({stop}): the cases cover what was explored.")
    _summary(review.merge(app_id, found_path, root=root))
    return 0


def discover(app_id, charter, provider=None, model=None, root=ROOT):
    from mda import discovery
    data = _app_dir(app_id, root) / 'data.txt'
    run_dir = discovery.run(app_id, charter, stored_rules(app_id, root), data if data.exists() else None,
                            provider=provider, model=model)
    return report(app_id, Path(run_dir) / 'discovery.json', provider, model, root)


def retry(app_id, run_id, provider=None, model=None, root=ROOT, ai=True):
    """Draft cases again from an existing discovery run: no device, at most one Hermes call (none without ai)."""
    from mda import discovery
    if not review.RUN_ID.fullmatch(str(run_id or '')):
        raise SetupError(f"Not a run ID: {run_id!r} (copy it from the discovery output, e.g. 20261215T...-exploratory)")
    found, cached = discovery._propose_from_run(app_id, run_id, provider=provider, model=model, root=root, ai=ai)
    return report(app_id, found, provider, model, root, cached=cached)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='mda.onboard')
    parser.add_argument('action', choices=('prepare', 'review', 'discover', 'retry', 'export'))
    parser.add_argument('--app', required=True)
    parser.add_argument('--export-case', action='append')
    parser.add_argument('--apk')
    parser.add_argument('--data')
    parser.add_argument('--rules', action='append', default=[])
    parser.add_argument('--charter')
    parser.add_argument('--provider')
    parser.add_argument('--model')
    parser.add_argument('--run')
    parser.add_argument('--ai', action='store_true')
    args = parser.parse_args(argv)
    try:
        if (args.provider is not None or args.model is not None) and not args.ai:
            raise SetupError('--provider and --model require --ai')
        if args.action == 'prepare':
            prepare(args.app, args.apk, args.data, args.rules)
        elif args.action == 'review':
            load(args.app)
            _summary(review.merge(args.app))
        elif args.action == 'discover':
            if not args.ai or not args.charter or not args.charter.strip():
                raise SetupError('Discovery requires --ai and a non-empty --charter')
            load(args.app)
            return discover(args.app, args.charter, args.provider, args.model)
        elif args.action == 'retry':
            load(args.app)
            return retry(args.app, args.run, args.provider, args.model, ai=args.ai)
        else:
            load(args.app)
            results = export.run(args.app, case_ids=args.export_case)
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
