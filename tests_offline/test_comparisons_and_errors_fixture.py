"""SYNTHETIC FIXTURE tests for comparison branches, missing/inconclusive safety, and CLI errors.

IMPORTANT:
All run folders created in this module are SYNTHETIC FIXTURES constructed in
`tmp_path` via `fixtures_synthetic.create_synthetic_run`. None are real emulator runs.

Covers:
- Requirement 5: Missing result or setup/infrastructure error (`ERROR_INCONCLUSIVE`)
  is NEVER reported as a fixed bug (`now_passing`).
- Requirement 6: `new_failure`, `changed_failure`, `now_passing` branches;
  signature volatility stripping; synthetic exploratory run (`banking`);
  CLI `--out` isolation and non-zero exit on invalid/missing run folders.
"""
from __future__ import annotations

from pathlib import Path

from fixtures_synthetic import (
    create_synthetic_run,
    make_crash_log,
    make_step,
    make_summary_item,
)
from offline_helpers import (
    WORKSPACE_ROOT,
    assert_analysis_contract,
    assert_clean_signature,
    cases_by_test,
    run_learner,
)


def test_missing_result_for_previously_failing_test_never_reported_as_fixed(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 5): Absent previously failing test -> `missing_result`, never fixed."""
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
            make_summary_item("test_healthy", "PASS"),
            make_summary_item(
                "test_known_bug",
                "FAIL_PRODUCT",
                "cart quantity: expected '1', got '10'",
            ),
        ],
        steps=[],
    )
    # R2 only runs test_healthy; test_known_bug is absent from summary.json.
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[make_summary_item("test_healthy", "PASS")],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")

    cases2 = cases_by_test(res2.analysis)
    assert "test_known_bug" in cases2, (
        "CONTRACT requires a previously failing test absent from the run to be listed with missing_result"
    )
    assert cases2["test_known_bug"]["comparison"] == "missing_result"
    assert cases2["test_known_bug"]["previous_run_id"] == r1_id
    assert cases2["test_healthy"]["comparison"] == "still_passing"

    assert res2.analysis["totals"].get("missing_result", 0) == 1
    assert res2.analysis["totals"].get("now_passing", 0) == 0


def test_empty_summary_setup_abort_never_marks_previous_failure_as_fixed(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 5 + CONTRACT): Setup-aborted replay (empty summary) never marks bugs fixed."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_transfer_limit", "FAIL_PRODUCT", "limit check bypassed")],
        steps=[],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        pytest_exit=2,
        summary=[],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="banking")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="banking")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="banking")
    cases2 = cases_by_test(res2.analysis)
    assert "test_transfer_limit" in cases2
    assert cases2["test_transfer_limit"]["comparison"] == "missing_result"
    assert cases2["test_transfer_limit"]["previous_run_id"] == r1_id
    assert res2.analysis["totals"].get("missing_result", 0) == 1
    assert res2.analysis["totals"].get("now_passing", 0) == 0


def test_error_inconclusive_on_previously_failing_test_never_reported_as_fixed(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 5): Setup/infra ERROR_INCONCLUSIVE -> `inconclusive`, never fixed."""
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
            make_summary_item(
                "test_bolt_qty",
                "FAIL_PRODUCT",
                "cart quantity: expected '1', got '10'",
            )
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
            make_summary_item(
                "test_bolt_qty",
                "ERROR_INCONCLUSIVE",
                "WebDriverException: UiAutomator2 instrumentation process crashed during setup",
            )
        ],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")

    case = cases_by_test(res2.analysis)["test_bolt_qty"]
    assert case["status"] == "ERROR_INCONCLUSIVE"
    assert case["comparison"] == "inconclusive"
    assert case["previous_run_id"] == r1_id
    assert res2.analysis["totals"].get("inconclusive", 0) == 1
    assert res2.analysis["totals"].get("now_passing", 0) == 0


def test_error_inconclusive_on_passing_and_first_seen_tests(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 5): ERROR_INCONCLUSIVE is always `inconclusive` regardless of history."""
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
            make_summary_item("test_ok", "PASS"),
            make_summary_item("test_first_setup_err", "ERROR_INCONCLUSIVE", "adb device offline"),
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
            make_summary_item("test_ok", "ERROR_INCONCLUSIVE", "Appium session timeout"),
        ],
        steps=[],
    )

    res1 = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res1.analysis is not None
    assert_analysis_contract(res1.analysis, expected_run_id=r1_id, expected_app_id="saucelabs")
    assert cases_by_test(res1.analysis)["test_first_setup_err"]["comparison"] == "inconclusive"

    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")
    assert cases_by_test(res2.analysis)["test_ok"]["comparison"] == "inconclusive"
    assert res2.analysis["totals"].get("new_failure", 0) == 0


def test_skipped_on_previously_failing_test_never_reported_as_fixed(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 5): SKIPPED on a previously failing test is never `now_passing`."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_bill_pay", "FAIL_PRODUCT", "amount mismatch")],
        steps=[],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_bill_pay", "SKIPPED", "skipped on CI")],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="banking")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="banking")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="banking")
    case = cases_by_test(res2.analysis)["test_bill_pay"]
    assert case["comparison"] == "inconclusive"
    assert res2.analysis["totals"].get("now_passing", 0) == 0


def test_contract_error_inconclusive_non_pass_has_clean_signature(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (CONTRACT.md L79): Non-pass status must emit a clean string signature."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item(
                "test_setup_err",
                "ERROR_INCONCLUSIVE",
                "WebDriverException at 2026-12-14T10:00:05Z session "
                "a1b2c3d4-e5f6-7890-abcd-ef1234567890: UiAutomator2 crashed",
            )
        ],
        steps=[],
    )

    res = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res.analysis is not None
    assert_analysis_contract(res.analysis, expected_run_id=r1_id, expected_app_id="saucelabs")


def test_new_failure_branch_regression_and_first_seen(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 6): PASS->FAIL_PRODUCT and first-seen FAIL_PRODUCT -> `new_failure`."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[make_summary_item("test_regressed", "PASS")],
        steps=[],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item(
                "test_regressed",
                "FAIL_PRODUCT",
                "cart total: expected '31.98', got '99.99'",
            ),
            make_summary_item(
                "test_brand_new_fail",
                "FAIL_PRODUCT",
                "App crashed: java.lang.IllegalStateException: unexpected state",
            ),
        ],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")

    cases2 = cases_by_test(res2.analysis)
    assert cases2["test_regressed"]["comparison"] == "new_failure"
    assert cases2["test_regressed"]["previous_run_id"] == r1_id
    assert cases2["test_brand_new_fail"]["comparison"] == "new_failure"
    assert cases2["test_brand_new_fail"]["previous_run_id"] is None
    assert res2.analysis["totals"].get("new_failure", 0) == 2


def test_changed_failure_branch_crash_and_assertion(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 6): Different failure signature on same test -> `changed_failure`."""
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
            make_summary_item(
                "test_crash_evolves",
                "FAIL_PRODUCT",
                "App crashed: java.lang.NullPointerException: Attempt to invoke virtual method on null",
            ),
            make_summary_item(
                "test_assert_evolves",
                "FAIL_PRODUCT",
                "cart quantity: expected '1', got '10'",
            ),
        ],
        steps=[
            make_step(
                r1_id,
                1,
                test="test_assert_evolves",
                action="check",
                check="cart quantity",
                locator="id=noTV",
                result="FAIL",
                expected="1",
                actual="10",
            )
        ],
        crash_logs={
            "test_crash_evolves": make_crash_log(
                timestamp="12-14 10:00:05.111",
                pid=4101,
                exception_line="java.lang.NullPointerException: Attempt to invoke virtual method on null",
                frames=[
                    "com.saucelabs.mydemoapp.android.view.fragments.ProductCatalogFragment.onClick(ProductCatalogFragment.java:156)"
                ],
            )
        },
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item(
                "test_crash_evolves",
                "FAIL_PRODUCT",
                "App crashed: java.lang.IllegalStateException: Fragment not attached to an activity",
            ),
            make_summary_item(
                "test_assert_evolves",
                "FAIL_PRODUCT",
                "checkout total: expected '37.97', got '0.00'",
            ),
        ],
        steps=[
            make_step(
                r2_id,
                1,
                test="test_assert_evolves",
                action="check",
                check="checkout total",
                locator="id=totalAmountTV",
                result="FAIL",
                expected="37.97",
                actual="0.00",
            )
        ],
        crash_logs={
            "test_crash_evolves": make_crash_log(
                timestamp="12-14 11:00:05.222",
                pid=5202,
                exception_line="java.lang.IllegalStateException: Fragment not attached to an activity",
                frames=[
                    "com.saucelabs.mydemoapp.android.view.fragments.CheckoutFragment.submit(CheckoutFragment.java:88)"
                ],
            )
        },
    )

    res1 = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res1.analysis is not None and res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="saucelabs")

    cases1 = cases_by_test(res1.analysis)
    cases2 = cases_by_test(res2.analysis)

    for test_name in ("test_crash_evolves", "test_assert_evolves"):
        assert cases2[test_name]["comparison"] == "changed_failure"
        assert cases2[test_name]["previous_run_id"] == r1_id
        assert cases2[test_name]["signature"] != cases1[test_name]["signature"]

    assert res2.analysis["totals"].get("changed_failure", 0) == 2


def test_now_passing_then_still_passing_branch(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 6): FAIL_PRODUCT -> PASS (`now_passing`) -> PASS (`still_passing`)."""
    runs_root, out_root = isolated_env

    r1_id = "20261214T100000000000Z-replay"
    r2_id = "20261214T110000000000Z-replay"
    r3_id = "20261214T120000000000Z-replay"

    r1_dir = create_synthetic_run(
        runs_root,
        run_id=r1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_balance", "FAIL_PRODUCT", "expected 100.00, got 0.00")],
        steps=[],
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_balance", "PASS")],
        steps=[],
    )
    r3_dir = create_synthetic_run(
        runs_root,
        run_id=r3_id,
        started_at="2026-12-14T12:00:00.000+00:00",
        app_id="banking",
        build="1.0.0 (10)",
        summary=[make_summary_item("test_balance", "PASS")],
        steps=[],
    )

    run_learner(r1_dir, runs_root, out_root, expected_app_id="banking")

    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="banking")
    assert res2.analysis is not None
    assert_analysis_contract(res2.analysis, expected_run_id=r2_id, expected_app_id="banking")
    c2 = cases_by_test(res2.analysis)["test_balance"]
    assert c2["comparison"] == "now_passing"
    assert c2["signature"] is None
    assert c2["previous_run_id"] == r1_id
    assert res2.analysis["totals"].get("now_passing", 0) == 1

    res3 = run_learner(r3_dir, runs_root, out_root, expected_app_id="banking")
    assert res3.analysis is not None
    assert_analysis_contract(res3.analysis, expected_run_id=r3_id, expected_app_id="banking")
    c3 = cases_by_test(res3.analysis)["test_balance"]
    assert c3["comparison"] == "still_passing"
    assert c3["signature"] is None
    assert c3["previous_run_id"] == r2_id
    assert res3.analysis["totals"].get("still_passing", 0) == 1


def test_signature_strips_volatile_timestamps_uuids_and_pids(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (CONTRACT): Same logical failure with different volatile tokens repeats."""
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
            make_summary_item(
                "test_volatile_msg",
                "FAIL_PRODUCT",
                "App crashed at 2026-12-14T10:00:05.123Z session "
                "a1b2c3d4-e5f6-7890-abcd-ef1234567890 PID: 4102: "
                "java.lang.NullPointerException: null integer",
            )
        ],
        steps=[],
        crash_logs={
            "test_volatile_msg": make_crash_log(
                timestamp="12-14 10:00:05.123",
                pid=4102,
                exception_line="java.lang.NullPointerException: null integer",
            )
        },
    )
    r2_dir = create_synthetic_run(
        runs_root,
        run_id=r2_id,
        started_at="2026-12-14T11:00:00.000+00:00",
        app_id="saucelabs",
        build="2.2.0 (25)",
        summary=[
            make_summary_item(
                "test_volatile_msg",
                "FAIL_PRODUCT",
                "App crashed at 2026-12-14T11:22:33.999Z session "
                "99887766-5544-3322-1100-aabbccddeeff PID: 9871: "
                "java.lang.NullPointerException: null integer",
            )
        ],
        steps=[],
        crash_logs={
            "test_volatile_msg": make_crash_log(
                timestamp="12-14 11:22:33.999",
                pid=9871,
                exception_line="java.lang.NullPointerException: null integer",
            )
        },
    )

    res1 = run_learner(r1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res2 = run_learner(r2_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res1.analysis is not None and res2.analysis is not None

    sig1 = cases_by_test(res1.analysis)["test_volatile_msg"]["signature"]
    sig2 = cases_by_test(res2.analysis)["test_volatile_msg"]["signature"]
    assert_clean_signature(sig1, context="r1 volatile failure")
    assert_clean_signature(sig2, context="r2 volatile failure")
    assert sig1 == sig2, f"Volatile tokens prevented signature stability: {sig1!r} vs {sig2!r}"
    assert cases_by_test(res2.analysis)["test_volatile_msg"]["comparison"] == "repeated_failure"


def test_banking_exploratory_fixture_does_not_crash_learner(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 6): Exploratory run for `banking` (no summary.json) completes cleanly."""
    runs_root, out_root = isolated_env

    exp_id = "20261214T093000000000Z-exploratory"
    exp_dir = create_synthetic_run(
        runs_root,
        run_id=exp_id,
        started_at="2026-12-14T09:30:00.000+00:00",
        app_id="banking",
        kind="exploratory",
        ai_involved=True,
        build="1.0.0 (10)",
        summary=None,
        steps=[
            make_step(
                exp_id,
                1,
                phase="exploratory",
                ai_involved=True,
                action="tap",
                label="Continue",
                locator="id=btn_confirm",
                result="DONE",
            ),
            make_step(
                exp_id,
                2,
                phase="exploratory",
                ai_involved=True,
                action="note",
                result="OBSERVED",
                note="Synthetic banking exploratory observation",
            ),
        ],
    )

    res = run_learner(exp_dir, runs_root, out_root, expected_app_id="banking")
    assert res.analysis is not None
    assert_analysis_contract(res.analysis, expected_run_id=exp_id, expected_app_id="banking")
    assert res.analysis["cases"] == []
    assert sum(res.analysis["totals"].values()) == 0


def test_out_flag_writes_nothing_outside_output_root(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (CONTRACT): With `--out` set, nothing is written to workspace root."""
    runs_root, out_root = isolated_env
    unique_run_id = "20990101T120000000000Z-replay"
    run_dir = create_synthetic_run(
        runs_root,
        run_id=unique_run_id,
        started_at="2099-01-01T12:00:00.000+00:00",
        app_id="banking",
        build="9.9.9 (999)",
        summary=[make_summary_item("test_out_isolation_sentinel", "PASS")],
        steps=[],
    )

    res = run_learner(run_dir, runs_root, out_root, expected_app_id="banking")
    assert res.report_path is not None
    assert out_root.resolve() in res.report_path.resolve().parents
    assert res.analysis_path is not None
    assert out_root.resolve() in res.analysis_path.resolve().parents

    # Verify the workspace root's own memory/ and evidence/reports/ do not contain our sentinel run.
    for workspace_dir in (WORKSPACE_ROOT / "memory", WORKSPACE_ROOT / "evidence" / "reports"):
        if not workspace_dir.exists():
            continue
        for p in workspace_dir.rglob("*"):
            if not p.is_file():
                continue
            assert unique_run_id not in p.name, f"Learner leaked file into workspace: {p}"
            if p.suffix.lower() in {".json", ".jsonl", ".md", ".txt"}:
                text = p.read_text(encoding="utf-8", errors="ignore")
                assert unique_run_id not in text, (
                    f"Learner leaked sentinel run_id into workspace file: {p}"
                )


def test_learner_exits_nonzero_on_missing_or_invalid_run_folder(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (CONTRACT): Exits non-zero if analysis cannot complete."""
    runs_root, out_root = isolated_env

    # 1) Non-existent run directory.
    missing_dir = runs_root / "20261214T150000000000Z-replay"
    res_missing = run_learner(missing_dir, runs_root, out_root, expect_success=False)
    assert res_missing.returncode != 0

    # 2) Existing directory missing `run.json`.
    empty_dir = runs_root / "20261214T150500000000Z-replay"
    empty_dir.mkdir()
    res_empty = run_learner(empty_dir, runs_root, out_root, expect_success=False)
    assert res_empty.returncode != 0
