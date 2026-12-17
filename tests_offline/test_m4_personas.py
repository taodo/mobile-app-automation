"""Persona selection and reports using synthetic cases and replay evidence."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from mda import catalog, session
from mda.config import ROOT


@pytest.fixture
def app_root(tmp_path):
    folder = tmp_path / 'apps' / 'demo'
    folder.mkdir(parents=True)
    config = {'app_id': 'demo', 'package': 'p', 'activity': 'a', 'apk': 'x', 'apk_sha256': 'x', 'appium_port': 1,
              'tests': '.', 'default_suite': 'smoke', 'suites': {'smoke': ['test_smoke.py'],
                                                               'edge': ['test_edge.py'],
                                                               'mixed': ['test_smoke.py', 'test_edge.py']}}
    (folder / 'app.json').write_text(json.dumps(config), encoding='utf-8')
    (tmp_path / 'pytest.ini').write_bytes((ROOT / 'pytest.ini').read_bytes())
    (tmp_path / 'test_smoke.py').write_text('''import pytest

@pytest.mark.case('D-1')
def test_shared_standard(): pass

@pytest.mark.case('D-2')
@pytest.mark.persona('perfectionist')
def test_shared_integrity(): pass
''', encoding='utf-8')
    (tmp_path / 'test_edge.py').write_text('''import pytest

@pytest.mark.case('D-3')
def test_edge_standard(): pass

@pytest.mark.case('D-4')
@pytest.mark.persona('diligent')
def test_boundary(): pass

@pytest.mark.case('D-5')
@pytest.mark.persona('chaotic')
def test_interruption(): pass
''', encoding='utf-8')
    return tmp_path


def cli(root, *args):
    # Supply the fixture root while exercising the real CLI parser and status codes.
    return subprocess.run([sys.executable, '-c',
                           'from functools import partial; from pathlib import Path; import sys; from mda import catalog; '
                           'root = Path(sys.argv[1]); catalog.plan = partial(catalog.plan, root=root); '
                           'catalog.listing = partial(catalog.listing, root=root); '
                           'sys.exit(catalog.main(sys.argv[2:]))', str(root), '--app=demo', *args],
                          cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=120)


@pytest.mark.parametrize('persona, expected', [
    ('perfectionist', {'test_shared_integrity': 'perfectionist'}),
    ('diligent', {'test_boundary': 'diligent'}),
    ('chaotic', {'test_interruption': 'chaotic'}),
    ('all', {'test_shared_integrity': 'perfectionist', 'test_boundary': 'diligent', 'test_interruption': 'chaotic'}),
])
def test_persona_plan_defaults_to_all_suites(app_root, persona, expected):
    proc = cli(app_root, f'--persona={persona}')
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert (plan['suite'], plan['persona'], plan['personas']) == ('all', persona, list(expected.values()))
    assert [n.split('::')[1] for n in plan['nodeids']] == list(expected)


@pytest.mark.parametrize('args, expected', [
    ((), ['D-1']),
    (('--persona=standard',), ['D-1']),
    (('--suite=mixed',), ['D-1', 'D-3']),
    (('--suite=all',), ['D-1', 'D-3']),
    (('--filter=shared',), ['D-1']),
    (('--suite=edge', '--persona=all', '--filter=boundary'), ['D-4']),
])
def test_suite_and_filter_selection(app_root, args, expected):
    proc = cli(app_root, *args)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)['case_ids'] == expected


def test_direct_case_and_listing_include_its_persona(app_root):
    proc = cli(app_root, '--case=D-2')
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    assert plan['case_ids'] == ['D-2'] and plan['personas'] == ['perfectionist']
    proc = cli(app_root, '--list-cases', '--suite=smoke', '--filter=shared')
    assert proc.returncode == 0, proc.stderr
    assert [line.split() for line in proc.stdout.splitlines()] == [
        ['D-1', 'smoke,mixed', 'test_shared_standard'],
        ['D-2', 'smoke,mixed', 'test_shared_integrity', 'persona=perfectionist'],
    ]


@pytest.mark.parametrize('args, message', [
    (('--case=D-2', '--persona=perfectionist'), '-Case and -Persona cannot be combined'),
    (('--case=D-1', '--persona=standard'), '-Case and -Persona cannot be combined'),
    (('--persona=missing',), 'standard, perfectionist, diligent, chaotic, all'),
    (('--persona=chaotic', '--suite=smoke'), "No test cases for persona 'chaotic'"),
    (('--filter=integrity',), 'matches no test'),
])
def test_bad_persona_selection_exits_2(app_root, args, message):
    proc = cli(app_root, *args)
    assert proc.returncode == 2 and not proc.stdout, proc.stdout + proc.stderr
    assert 'SELECTION ERROR' in proc.stderr and message in proc.stderr


@pytest.mark.parametrize('marks', [
    "@pytest.mark.persona('standard')",
    "@pytest.mark.persona('unknown')",
    '@pytest.mark.persona()',
    "@pytest.mark.persona('chaotic')\n@pytest.mark.persona('chaotic')",
])
def test_invalid_persona_marker_breaks_selection_even_if_filtered_out(app_root, marks):
    with (app_root / 'test_edge.py').open('a', encoding='utf-8') as file:
        file.write(f"\n@pytest.mark.case('D-6')\n{marks}\ndef test_invalid(): pass\n")
    proc = cli(app_root, '--filter=shared')
    assert proc.returncode == 2 and not proc.stdout, proc.stdout + proc.stderr
    assert 'SELECTION ERROR' in proc.stderr and 'test_edge.py::test_invalid' in proc.stderr
    assert '@pytest.mark.persona(name)' in proc.stderr


@pytest.mark.parametrize('app, expected', [
    ('banking', [
        'apps/banking/tests/test_transfers.py::test_transfer_updates_both_balances_and_histories',
        'apps/banking/tests/test_transfers.py::test_leaving_unconfirmed_transfer_preserves_balances_and_histories',
    ]),
    ('saucelabs', [
        'tests/test_purchase.py::test_cart_edits_keep_right_items_quantities_and_total',
        'tests/test_purchase.py::test_checkout_review_follows_changed_quantity_and_order_empties_cart',
        'tests/test_purchase.py::test_bolt_tshirt_cart_quantity_matches_selection',
        'tests/test_purchase.py::test_listed_product_opens_without_crash[2nd-position]',
        'tests/test_purchase.py::test_listed_product_opens_without_crash[7th-position]',
    ]),
])
def test_real_default_plan_keeps_original_nodeids(app, expected):
    assert catalog.plan(app)['nodeids'] == expected


def test_run_metadata_records_requested_and_collected_personas(monkeypatch):
    marks = {'case': [pytest.mark.case('D-2').mark], 'persona': [pytest.mark.persona('perfectionist').mark]}
    item = SimpleNamespace(name='test_shared_integrity', iter_markers=lambda name: iter(marks[name]))
    monkeypatch.setenv('MDA_SELECTION', json.dumps({'suite': 'all', 'persona': 'all'}))
    meta = session.selection_meta([item])
    assert meta['selection'] == {'suite': 'all', 'case': None, 'filter': None, 'persona': 'all'}
    assert meta['selected_personas'] == {'test_shared_integrity': 'perfectionist'}


@pytest.mark.parametrize('standard', [False, True])
def test_report_persona_counts_in_short_block_and_names_in_details(tmp_path, standard):
    names = ['test_ui_one', 'test_ui_two', 'test_edge_one', 'test_edge_two', 'test_interrupt']
    personas = ['perfectionist', 'perfectionist', 'diligent', 'diligent', 'chaotic']
    if standard:
        personas = ['standard'] * len(names)
    statuses = ['PASS', 'PASS', 'FAIL_PRODUCT', 'PASS', 'PASS']
    runs = tmp_path / 'runs'
    run = runs / '20261214T120000000000Z-replay'
    run.mkdir(parents=True)
    (run / 'run.json').write_text(json.dumps({'app_id': 'demo', 'kind': 'replay', 'build': '1',
                                             'selected_tests': names, 'selected_personas': dict(zip(names, personas))}),
                                  encoding='utf-8')
    rows = [{'test': name, 'case': f'D-{i}', 'status': status, 'message': 'wrong value' if status != 'PASS' else None}
            for i, (name, status) in enumerate(zip(names, statuses), 1)]
    (run / 'summary.json').write_text(json.dumps(rows), encoding='utf-8')
    out = tmp_path / 'out'
    proc = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'learn.py'), '--run', str(run), '--runs', str(runs),
                           '--out', str(out)], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = (out / 'evidence' / 'report.md').read_text(encoding='utf-8')
    persona_lines = [line.strip() for line in report.splitlines() if line.startswith('Persona:')]
    if standard:
        assert persona_lines == []
    else:
        assert persona_lines == ['Persona: perfectionist 2 PASS | diligent 1 PASS, 1 product failures | chaotic 1 PASS']
        assert report.index('Persona:') < report.index('| Test |')
    for name, persona, status in zip(names, personas, statuses):
        assert f'| `{name}` ({persona}) | {status} |' in report
