"""REAL DATA offline tests against the two historical Sauce Labs replays and real exploratory run.

Data source (READ-ONLY originals copied into pytest `tmp_path`):
- `evidence/runs/20261213T1333378708004Z-replay` (real baseline: 2 PASS, 3 FAIL_PRODUCT, no `app_id`)
- `evidence/runs/20261213T1338510748561Z-replay` (real baseline: 2 PASS, 3 FAIL_PRODUCT, no `app_id`)
- `evidence/runs/20261213T130635805971Z-exploratory` (real exploratory run, no `summary.json`, no `app_id`)

Covers:
- Requirement 1: Time-ordered analysis of the two real replays produces exactly
  2 `still_passing`, 3 `repeated_failure`, 0 `new_failure`, and distinct crash
  signatures for `[2nd-position]` (NPE) vs `[7th-position]` (ArrayIndexOutOfBounds).
- Requirement 6 (real data): Legacy runs without `app_id` count as `saucelabs`;
  real exploratory run does not crash the learner.
- CONTRACT.md CLI & JSON schema compliance, read-only preservation of originals.
"""
from __future__ import annotations

from pathlib import Path

from offline_helpers import (
    REAL_EXPLORATORY_ID,
    REAL_REPLAY_1_ID,
    REAL_REPLAY_2_ID,
    REAL_RUNS_ROOT,
    assert_analysis_contract,
    cases_by_test,
    copy_real_run,
    file_sha256,
    run_learner,
)

PASS_TESTS = (
    "test_cart_edits_keep_right_items_quantities_and_total",
    "test_checkout_review_follows_changed_quantity_and_order_empties_cart",
)
BOLT_TEST = "test_bolt_tshirt_cart_quantity_matches_selection"
CRASH_2ND_TEST = "test_listed_product_opens_without_crash[2nd-position]"
CRASH_7TH_TEST = "test_listed_product_opens_without_crash[7th-position]"
FAIL_TESTS = (BOLT_TEST, CRASH_2ND_TEST, CRASH_7TH_TEST)


def test_real_replays_in_time_order_second_run_counts_and_signatures(
    isolated_env: tuple[Path, Path],
) -> None:
    """REAL DATA: Two real Sauce Labs replays analysed in chronological order."""
    runs_root, out_root = isolated_env

    # Record hashes of read-only originals before copying/running.
    watched_files = [
        REAL_RUNS_ROOT / rid / fname
        for rid in (REAL_REPLAY_1_ID, REAL_REPLAY_2_ID)
        for fname in ("run.json", "summary.json", "steps.jsonl")
    ]
    hashes_before = {p: file_sha256(p) for p in watched_files}

    r1_dir = copy_real_run(REAL_REPLAY_1_ID, runs_root)
    r2_dir = copy_real_run(REAL_REPLAY_2_ID, runs_root)

    # 1) Analyse first replay (legacy: no app_id in run.json -> saucelabs).
    res1 = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res1.analysis is not None
    assert_analysis_contract(
        res1.analysis,
        expected_run_id=REAL_REPLAY_1_ID,
        expected_app_id="saucelabs",
    )
    assert res1.analysis["history_run_ids"] == []
    assert res1.analysis["totals"].get("first_seen_pass", 0) == 2
    assert res1.analysis["totals"].get("new_failure", 0) == 3

    cases1 = cases_by_test(res1.analysis)
    assert set(cases1.keys()) == set(PASS_TESTS) | set(FAIL_TESTS)
    for name in PASS_TESTS:
        assert cases1[name]["status"] == "PASS"
        assert cases1[name]["comparison"] == "first_seen_pass"
        assert cases1[name]["signature"] is None
        assert cases1[name]["previous_run_id"] is None
    for name in FAIL_TESTS:
        assert cases1[name]["status"] == "FAIL_PRODUCT"
        assert cases1[name]["comparison"] == "new_failure"
        assert cases1[name]["previous_run_id"] is None

    # 2) Analyse second replay against strictly older first replay.
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(
        res2.analysis,
        expected_run_id=REAL_REPLAY_2_ID,
        expected_app_id="saucelabs",
    )
    assert res2.analysis["history_run_ids"] == [REAL_REPLAY_1_ID]
    assert res2.analysis["build"] == res1.analysis["build"]

    # Exact CONTRACT / baseline totals.
    totals2 = res2.analysis["totals"]
    assert totals2.get("still_passing", 0) == 2
    assert totals2.get("repeated_failure", 0) == 3
    assert totals2.get("new_failure", 0) == 0
    assert sum(totals2.values()) == 5

    cases2 = cases_by_test(res2.analysis)
    assert set(cases2.keys()) == set(PASS_TESTS) | set(FAIL_TESTS)

    for name in PASS_TESTS:
        assert cases2[name]["status"] == "PASS"
        assert cases2[name]["comparison"] == "still_passing"
        assert cases2[name]["signature"] is None
        assert cases2[name]["previous_run_id"] == REAL_REPLAY_1_ID

    for name in FAIL_TESTS:
        assert cases2[name]["status"] == "FAIL_PRODUCT"
        assert cases2[name]["comparison"] == "repeated_failure"
        assert cases2[name]["previous_run_id"] == REAL_REPLAY_1_ID
        assert len(cases2[name]["evidence"]) >= 1, (
            f"Expected failing case {name!r} to cite run evidence files"
        )
        # Signature must remain identical across runs despite different timestamps and PIDs.
        assert cases2[name]["signature"] == cases1[name]["signature"]

    # Two crash cases ([2nd-position] NPE vs [7th-position] ArrayIndexOutOfBounds)
    # MUST have distinct signatures, and also differ from the Bolt T-Shirt quantity bug.
    sig_2nd = cases2[CRASH_2ND_TEST]["signature"]
    sig_7th = cases2[CRASH_7TH_TEST]["signature"]
    sig_bolt = cases2[BOLT_TEST]["signature"]
    assert sig_2nd != sig_7th, (
        f"NPE [2nd-position] and ArrayIndexOutOfBounds [7th-position] must have "
        f"different signatures, both got: {sig_2nd!r}"
    )
    assert sig_bolt != sig_2nd
    assert sig_bolt != sig_7th

    # Ensure concrete real PIDs and timestamps from the crash logs never leak into signatures.
    for sig in (sig_2nd, sig_7th, sig_bolt):
        assert isinstance(sig, str)
        for forbidden_token in (
            "5960",
            "6245",
            "8053",
            "8333",
            "20:37:40",
            "20:38:21",
            "20:42:43",
            "20:43:27",
        ):
            assert forbidden_token not in sig, (
                f"Volatile crash-log token {forbidden_token!r} leaked into signature {sig!r}"
            )

    # Confirm read-only originals were never modified.
    for p, expected_hash in hashes_before.items():
        assert file_sha256(p) == expected_hash, f"Read-only real evidence file modified: {p}"


def test_real_exploratory_run_does_not_crash_learner(
    isolated_env: tuple[Path, Path],
) -> None:
    """REAL DATA: Real exploratory run (no summary.json, no app_id) runs cleanly."""
    runs_root, out_root = isolated_env
    exp_dir = copy_real_run(REAL_EXPLORATORY_ID, runs_root)

    res = run_learner(exp_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res.analysis is not None
    assert_analysis_contract(
        res.analysis,
        expected_run_id=REAL_EXPLORATORY_ID,
        expected_app_id="saucelabs",
    )
    assert res.analysis["cases"] == []
    assert sum(res.analysis["totals"].values()) == 0


def test_real_exploratory_coexisting_with_real_replays_preserves_replay_conclusions(
    isolated_env: tuple[Path, Path],
) -> None:
    """REAL DATA: Exploratory run in `--runs` alongside replays does not break replay analysis."""
    runs_root, out_root = isolated_env
    exp_dir = copy_real_run(REAL_EXPLORATORY_ID, runs_root)
    r1_dir = copy_real_run(REAL_REPLAY_1_ID, runs_root)
    r2_dir = copy_real_run(REAL_REPLAY_2_ID, runs_root)

    run_learner(exp_dir, runs_root, out_root, expected_app_id="saucelabs")
    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(
        res2.analysis,
        expected_run_id=REAL_REPLAY_2_ID,
        expected_app_id="saucelabs",
    )
    assert REAL_REPLAY_1_ID in res2.analysis["history_run_ids"]
    assert res2.analysis["totals"].get("still_passing", 0) == 2
    assert res2.analysis["totals"].get("repeated_failure", 0) == 3
    assert res2.analysis["totals"].get("new_failure", 0) == 0

    cases2 = cases_by_test(res2.analysis)
    assert cases2[CRASH_2ND_TEST]["signature"] != cases2[CRASH_7TH_TEST]["signature"]


def test_real_banking_exploratory_does_not_crash_or_contaminate_saucelabs(
    isolated_env: tuple[Path, Path],
) -> None:
    """REAL DATA: Real banking exploratory run (if present) runs cleanly and stays isolated."""
    import pytest

    banking_exp_id = "20261213T1518053046740Z-exploratory"
    if not (REAL_RUNS_ROOT / banking_exp_id).is_dir():
        pytest.skip(f"Optional real banking exploratory run not present: {banking_exp_id}")

    runs_root, out_root = isolated_env
    bank_exp_dir = copy_real_run(banking_exp_id, runs_root)
    r1_dir = copy_real_run(REAL_REPLAY_1_ID, runs_root)
    r2_dir = copy_real_run(REAL_REPLAY_2_ID, runs_root)

    res_bank = run_learner(bank_exp_dir, runs_root, out_root, expected_app_id="banking")
    assert res_bank.analysis is not None
    assert_analysis_contract(
        res_bank.analysis,
        expected_run_id=banking_exp_id,
        expected_app_id="banking",
    )
    assert res_bank.analysis["cases"] == []
    assert res_bank.analysis["history_run_ids"] == []

    # Real saucelabs replay 2 must remain unaffected by banking exploratory run.
    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert res2.analysis["history_run_ids"] == [REAL_REPLAY_1_ID]
    assert res2.analysis["totals"].get("still_passing", 0) == 2
    assert res2.analysis["totals"].get("repeated_failure", 0) == 3
    assert res2.analysis["totals"].get("new_failure", 0) == 0
