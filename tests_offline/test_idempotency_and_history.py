"""Offline tests for idempotency (Requirement 2) and strict temporal history (Requirement 3).

Data sources:
- Tests prefixed `test_real_*` use READ-ONLY copies of the two real Sauce Labs replays
  (`20261213T1333378708004Z-replay`, `20261213T1338510748561Z-replay`).
- Tests prefixed `test_fixture_*` use SYNTHETIC FIXTURES generated in `tmp_path` via
  `fixtures_synthetic.create_synthetic_run`.
"""
from __future__ import annotations

from pathlib import Path

from fixtures_synthetic import create_synthetic_run, make_step, make_summary_item
from offline_helpers import (
    REAL_REPLAY_1_ID,
    REAL_REPLAY_2_ID,
    assert_analysis_contract,
    assert_no_duplicate_run_ids_in_memory,
    cases_by_test,
    copy_real_run,
    run_learner,
    snapshot_directory,
    strip_volatile_fields,
)


def test_real_replay_reanalysis_is_idempotent(isolated_env: tuple[Path, Path]) -> None:
    """REAL DATA (Req 2): Re-analysing the same real replay does not duplicate history/counts."""
    runs_root, out_root = isolated_env
    r1_dir = copy_real_run(REAL_REPLAY_1_ID, runs_root)
    r2_dir = copy_real_run(REAL_REPLAY_2_ID, runs_root)

    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    first = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert first.analysis is not None
    memory_after_1 = snapshot_directory(out_root / "memory")
    assert memory_after_1, "Expected learner to write memory artifacts under <out>/memory/"
    assert_no_duplicate_run_ids_in_memory(memory_after_1)

    # Re-analyse the exact same run_id twice more.
    second = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    memory_after_2 = snapshot_directory(out_root / "memory")
    third = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    memory_after_3 = snapshot_directory(out_root / "memory")

    assert second.analysis is not None and third.analysis is not None
    assert strip_volatile_fields(second.analysis) == strip_volatile_fields(first.analysis)
    assert strip_volatile_fields(third.analysis) == strip_volatile_fields(first.analysis)
    assert memory_after_2 == memory_after_1, (
        "Re-analysing the same run_id modified memory (duplicated history or observation counts)"
    )
    assert memory_after_3 == memory_after_1
    assert_no_duplicate_run_ids_in_memory(memory_after_3)


def test_fixture_reanalysis_does_not_duplicate_history_or_observation_counts(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 2): Idempotency of history and locator observation counts."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item("test_buy", "PASS"),
            make_summary_item("test_qty", "FAIL_PRODUCT", "expected 1, got 10"),
        ],
        steps=[
            make_step(r1_id, 1, test="test_buy", action="tap", locator="id=btn_buy", result="DONE"),
            make_step(r1_id, 2, test="test_buy", action="tap", locator="id=btn_buy", result="DONE"),
            make_step(
                r1_id,
                3,
                test="test_qty",
                action="check",
                locator="id=qty_value",
                result="FAIL",
                check="cart quantity",
                expected="1",
                actual="10",
            ),
        ],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item("test_buy", "PASS"),
            make_summary_item("test_qty", "FAIL_PRODUCT", "expected 1, got 10"),
        ],
        steps=[
            make_step(r2_id, 1, test="test_buy", action="tap", locator="id=btn_buy", result="DONE"),
            make_step(
                r2_id,
                2,
                test="test_qty",
                action="check",
                locator="id=qty_value",
                result="FAIL",
                check="cart quantity",
                expected="1",
                actual="10",
            ),
        ],
    )

    # First run alone: re-analysing R1 must be idempotent.
    res_r1_a = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    mem_r1_a = snapshot_directory(out_root / "memory")
    res_r1_b = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    mem_r1_b = snapshot_directory(out_root / "memory")
    assert strip_volatile_fields(res_r1_a.analysis) == strip_volatile_fields(res_r1_b.analysis)
    assert mem_r1_b == mem_r1_a

    # Second run: re-analysing R2 must be idempotent.
    res_r2_a = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    mem_r2_a = snapshot_directory(out_root / "memory")
    res_r2_b = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    mem_r2_b = snapshot_directory(out_root / "memory")
    assert strip_volatile_fields(res_r2_a.analysis) == strip_volatile_fields(res_r2_b.analysis)
    assert mem_r2_b == mem_r2_a
    assert_no_duplicate_run_ids_in_memory(mem_r2_b)

    # Re-analysing R1 then R2 again must still yield the exact same R2 analysis and memory.
    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res_r2_c = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    mem_r2_c = snapshot_directory(out_root / "memory")
    assert strip_volatile_fields(res_r2_c.analysis) == strip_volatile_fields(res_r2_a.analysis)
    assert mem_r2_c == mem_r2_a
    assert_no_duplicate_run_ids_in_memory(mem_r2_c)


def test_real_replay_history_never_includes_self_or_later_runs(
    isolated_env: tuple[Path, Path],
) -> None:
    """REAL DATA (Req 3): Analysing earlier real replay after later replay sees empty history."""
    runs_root, out_root = isolated_env
    r1_dir = copy_real_run(REAL_REPLAY_1_ID, runs_root)
    r2_dir = copy_real_run(REAL_REPLAY_2_ID, runs_root)

    # Analyse the LATER run first so it is already present in memory.
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert res2.analysis["history_run_ids"] == [REAL_REPLAY_1_ID]

    # Now analyse the EARLIER run: history must include NEITHER self (R1) NOR later (R2).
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
    assert res1.analysis["totals"].get("still_passing", 0) == 0
    assert res1.analysis["totals"].get("repeated_failure", 0) == 0


def test_fixture_reverse_order_analysis_excludes_self_and_future_runs(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 3): Reverse-chronological analysis strictly excludes self & future."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"
    r3_id = "20261214T120000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item("test_a", "PASS"),
            make_summary_item("test_b", "FAIL_PRODUCT", "expected 1, got 2"),
        ],
        steps=[],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item("test_a", "FAIL_PRODUCT", "regression in test_a"),
            make_summary_item("test_b", "FAIL_PRODUCT", "expected 1, got 2"),
        ],
        steps=[],
    )
    r3_dir = create_synthetic_run(
        runs_root,
        run_id=r3_id,
        started_at="2026-12-14T12:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item("test_a", "PASS"),
            make_summary_item("test_b", "PASS"),
        ],
        steps=[],
    )

    # Analyse R3 -> R2 -> R1 (reverse order).
    res3 = run_learner(r3_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res3.analysis is not None
    assert_analysis_contract(res3.analysis, expected_run_id=r3_id, expected_app_id="saucelabs")
    assert res3.analysis["history_run_ids"] == [r1_id, r2_id]
    c3 = cases_by_test(res3.analysis)
    assert c3["test_a"]["comparison"] == "now_passing"
    assert c3["test_b"]["comparison"] == "now_passing"

    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")
    assert res2.analysis["history_run_ids"] == [r1_id]
    c2 = cases_by_test(res2.analysis)
    assert c2["test_a"]["comparison"] == "new_failure"
    assert c2["test_a"]["previous_run_id"] == r1_id
    assert c2["test_b"]["comparison"] == "repeated_failure"
    assert c2["test_b"]["previous_run_id"] == r1_id

    res1 = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res1.analysis is not None
    assert_analysis_contract(res1.analysis, expected_run_id=r1_id, expected_app_id="saucelabs")
    assert res1.analysis["history_run_ids"] == []
    c1 = cases_by_test(res1.analysis)
    assert c1["test_a"]["comparison"] == "first_seen_pass"
    assert c1["test_b"]["comparison"] == "new_failure"


def test_fixture_history_excludes_other_build(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 3 + CONTRACT): History is strictly scoped to the same build."""
    runs_root, out_root = isolated_env

    other_build_id = "20261214T090000000000Z-replay"
    target_id = "20261214T100000000001Z-replay"

    create_synthetic_run(
        runs_root,
        run_id=other_build_id,
        started_at="2026-12-14T09:00:00.000+00:00",
        app_id="saucelabs",
        build="2.1.0 (24)",
        summary=[make_summary_item("test_x", "FAIL_PRODUCT", "old build defect")],
        steps=[],
    )
    target_dir = create_synthetic_run(
        runs_root,
        run_id=target_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[make_summary_item("test_x", "PASS")],
        steps=[],
    )

    res = run_learner(target_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res.analysis is not None
    assert_analysis_contract(res.analysis, expected_run_id=target_id, expected_app_id="saucelabs")
    assert other_build_id not in res.analysis["history_run_ids"]
    assert res.analysis["history_run_ids"] == []
    assert cases_by_test(res.analysis)["test_x"]["comparison"] == "first_seen_pass"


def test_fixture_history_excludes_equal_started_at_timestamp(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (CONTRACT): History only includes runs that started strictly before --run."""
    runs_root, out_root = isolated_env

    same_ts_id = "20261214T100000000000Z-replay"
    target_id = "20261214T100000000001Z-replay"

    create_synthetic_run(
        runs_root,
        run_id=same_ts_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[make_summary_item("test_x", "FAIL_PRODUCT", "same-timestamp failure")],
        steps=[],
    )
    target_dir = create_synthetic_run(
        runs_root,
        run_id=target_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[make_summary_item("test_x", "PASS")],
        steps=[],
    )

    res = run_learner(target_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res.analysis is not None
    assert_analysis_contract(res.analysis, expected_run_id=target_id, expected_app_id="saucelabs")
    assert same_ts_id not in res.analysis["history_run_ids"], (
        "CONTRACT states history = runs that 'started before --run'; a run with equal started_at "
        f"({same_ts_id}) must not be treated as older history"
    )
    assert res.analysis["history_run_ids"] == []
    assert cases_by_test(res.analysis)["test_x"]["comparison"] == "first_seen_pass"
