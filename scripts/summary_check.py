"""The one reader of a run's summary.json, shared by the runner (exit code, RESULT line) and the learner.

    python scripts/summary_check.py <pytest exit code> <summary.json>

prints two lines from a single read of the file: the runner exit code and the RESULT line.
Runner exit code: 0 successful meaningful execution, 1 product test failure, 2 setup, infrastructure or inconclusive.
"""
import json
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


def verdict(pytest_exit, path):
    """(exit code, RESULT line)."""
    try:
        statuses = [row['status'] for row in load(path)]
    except OSError:
        return 2, 'RESULT: NOT VERIFIED (exit 2): no readable summary.json, nothing is verified'
    except InvalidSummary as err:
        return 2, f'RESULT: NOT VERIFIED (exit 2): invalid summary.json ({err}), nothing is verified'
    passed, failed, errors, skipped = (statuses.count(name) for name in STATUSES)
    # pytest: 0 pass, 1 test failures or errors; anything else (collection, usage, no tests) is a setup problem.
    if pytest_exit not in (0, 1):
        code = 2
    elif failed:
        code = 1
    elif pytest_exit == 1:  # a pass beside an error stays 1; errors or skips alone are a setup problem
        code = 1 if passed else 2
    else:
        code = 0 if passed and not errors else 2
    if code == 0:
        return 0, f'RESULT: PASS (exit 0): {passed} passed, {skipped} skipped'
    word = 'FAIL' if code == 1 else 'NOT VERIFIED'
    return code, (f'RESULT: {word} (exit {code}): {failed} product failure(s), {errors} inconclusive, '
                  f'{skipped} skipped')


if __name__ == '__main__':
    print(*verdict(int(sys.argv[1]), sys.argv[2]), sep='\n')
