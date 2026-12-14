"""The one reader of a run's summary.json, shared by the runner (exit code, RESULT line) and the learner.

    python scripts/summary_check.py <pytest exit code> <summary.json>

MDA_PLANNED, set by exit_code.ps1, holds the planned case IDs as a JSON list.

prints two lines from a single read of the file: the runner exit code and the RESULT line.
Runner exit code, in this order of precedence:
  2  any setup, infrastructure or inconclusive error (teardown included), or a missing or invalid result
  1  product failures and none of the above
  0  at least one pass, no failure and no error (skips allowed)
The exit code never changes a test's own verdict: product failures stay in the counts and in the evidence.
"""
import json
import os
import sys
from pathlib import Path

STATUSES = ('PASS', 'FAIL_PRODUCT', 'ERROR_INCONCLUSIVE', 'SKIPPED')


class InvalidSummary(ValueError):
    pass


def _object(pairs):
    # A repeated key would silently replace a status; keys differing only in case are just as ambiguous.
    if len({key.lower() for key, _ in pairs}) != len(pairs):
        raise InvalidSummary('duplicate key in an object')
    return dict(pairs)


def _constant(value):
    raise InvalidSummary(f'{value} is not JSON')


def load(path):
    """The rows of a valid summary. OSError: unreadable. InvalidSummary: anything but the expected shape."""
    data = Path(path).read_bytes()
    try:
        rows = json.loads(data.decode('utf-8-sig'), object_pairs_hook=_object, parse_constant=_constant)
        # An escaped lone surrogate parses, but no report can be written with it.
        json.dumps(rows, ensure_ascii=False).encode('utf-8')
    except InvalidSummary:
        raise
    except (ValueError, RecursionError) as err:
        raise InvalidSummary(f'not UTF-8 JSON: {type(err).__name__}') from None
    if not isinstance(rows, list):
        raise InvalidSummary('the top level is not a list')
    names = set()
    for number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise InvalidSummary(f'row {number} is not an object')
        test, status = row.get('test'), row.get('status')
        if not isinstance(test, str) or not test.strip():
            raise InvalidSummary(f"row {number} has no 'test' name")
        if not isinstance(status, str) or status not in STATUSES:
            raise InvalidSummary(f"row {number} has no known 'status'")
        if test in names:
            raise InvalidSummary(f'row {number} repeats a test name')
        names.add(test)
    return rows


def unaccounted(rows, path):
    """Selected tests (run.json beside the summary) that have no row: the run stopped before judging them."""
    try:
        selected = json.loads((Path(path).parent / 'run.json').read_bytes().decode('utf-8-sig'))['selected_tests']
        if not isinstance(selected, list) or not all(isinstance(name, str) for name in selected):
            raise TypeError
        return len(set(selected) - {row['test'] for row in rows})
    except (OSError, ValueError, KeyError, TypeError):
        raise InvalidSummary('run.json does not say which tests were selected') from None


def verdict(pytest_exit, path, planned=()):
    """(exit code, RESULT line)."""
    try:
        rows = load(path)
        # pytest can drop a planned case before the selection is recorded, so the plan is checked as well.
        missing = max(unaccounted(rows, path), len(set(planned) - {str(row.get('case')) for row in rows}))
    except OSError:
        return 2, 'RESULT: NOT VERIFIED (exit 2): no readable summary.json, nothing is verified'
    except InvalidSummary as err:
        return 2, f'RESULT: NOT VERIFIED (exit 2): invalid summary.json ({err}), nothing is verified'
    statuses = [row['status'] for row in rows]
    passed, failed, errors, skipped = (statuses.count(name) for name in STATUSES)
    # A teardown error leaves a product failure's verdict in place but is still an infrastructure error.
    teardowns = sum('teardown_error' in row and row['status'] != 'ERROR_INCONCLUSIVE' for row in rows)
    # pytest: 0 pass, 1 test failures or errors; anything else (collection, usage, no tests) is a setup problem.
    if pytest_exit not in (0, 1) or errors or teardowns or missing:
        code = 2
    elif failed:
        code = 1
    else:  # pytest failing with no failed row is an error nothing here explains
        code = 0 if passed and pytest_exit == 0 else 2
    if code == 0:
        return 0, f'RESULT: PASS (exit 0): {passed} passed, {skipped} skipped'
    word = 'FAIL' if code == 1 else 'NOT VERIFIED'
    extra = f', {teardowns} teardown error(s)' if teardowns else ''
    extra += f', {missing} selected test(s) without a result' if missing else ''
    return code, (f'RESULT: {word} (exit {code}): {failed} product failure(s), {errors} inconclusive, '
                  f'{skipped} skipped{extra}')


if __name__ == '__main__':
    planned = json.loads(os.environ.get('MDA_PLANNED') or '[]')
    print(*verdict(int(sys.argv[1]), sys.argv[2], planned), sep='\n')
