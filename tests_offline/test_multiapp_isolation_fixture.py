"""SYNTHETIC FIXTURE tests for multi-app isolation (Requirement 4) and legacy `app_id` fallback.

IMPORTANT:
All run folders in this module are SYNTHETIC FIXTURES constructed in `tmp_path`
via `fixtures_synthetic.create_synthetic_run`. None are real emulator runs.

Covers:
- Requirement 4: Two apps (`saucelabs`, `banking`) with colliding build string,
  colliding test name, colliding step `"confirm"`, colliding label `"Continue"`,
  and colliding locators keep strictly separate history, known failures,
  locator knowledge, reports, and observation counts.
- Requirement 6 (fixture): Legacy runs without `app_id` map to `saucelabs`, share
  history with explicit `app_id="saucelabs"` runs of the same build, and never
  leak into `banking`.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from fixtures_synthetic import create_synthetic_run, make_step, make_summary_item
from offline_helpers import (
    assert_analysis_contract,
    cases_by_test,
    extract_app_memory_snapshot,
    run_learner,
)

SHARED_TEST_NAME = "test_confirm_continue_flow"
SHARED_BUILD = "1.0.0 (10)"
SHARED_LOCATOR_BTN = "id=btn_confirm"
SHARED_LOCATOR_CONTINUE = "accessibility_id=Continue"
SAUCE_FAILURE_MSG = "saucelabs confirm mismatch: expected '1', got '10'"


def _build_colliding_multiapp_runs(runs_root: Path) -> dict[str, Path]:
    """Create 4 colliding SYNTHETIC FIXTURE runs (2 saucelabs, 2 banking)."""
    s1_id = "20261214T100000000000Z-replay"
    b1_id = "20261214T101000000000Z-replay"
    s2_id = "20261214T102000000000Z-replay"
    b2_id = "20261214T103000000000Z-replay"

    s1_dir = create_synthetic_run(
        runs_root,
        run_id=s1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "FAIL_PRODUCT", SAUCE_FAILURE_MSG)],
        steps=[
            make_step(
                s1_id,
                1,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="ERROR",
                extra={"step": "confirm"},
            ),
            make_step(
                s1_id,
                2,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="ERROR",
                extra={"step": "confirm"},
            ),
            make_step(
                s1_id,
                3,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="ERROR",
                extra={"step": "confirm"},
            ),
            make_step(
                s1_id,
                4,
                test=SHARED_TEST_NAME,
                action="tap",
                label="Continue",
                locator=SHARED_LOCATOR_CONTINUE,
                result="DONE",
                extra={"step": "confirm"},
            ),
            make_step(
                s1_id,
                5,
                test=SHARED_TEST_NAME,
                action="tap",
                label="Continue",
                locator=SHARED_LOCATOR_CONTINUE,
                result="DONE",
                extra={"step": "confirm"},
            ),
            make_step(
                s1_id,
                6,
                test=SHARED_TEST_NAME,
                action="check",
                check="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="FAIL",
                expected="1",
                actual="10",
                extra={"step": "confirm"},
            ),
        ],
    )

    b1_dir = create_synthetic_run(
        runs_root,
        run_id=b1_id,
        started_at="2026-12-14T10:10:00.000+00:00",
        app_id="banking",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "PASS")],
        steps=[
            make_step(
                b1_id,
                1,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="DONE",
                extra={"step": "confirm"},
            ),
            make_step(
                b1_id,
                2,
                test=SHARED_TEST_NAME,
                action="tap",
                label="Continue",
                locator=SHARED_LOCATOR_CONTINUE,
                result="DONE",
                extra={"step": "confirm"},
            ),
            make_step(
                b1_id,
                3,
                test=SHARED_TEST_NAME,
                action="check",
                check="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="PASS",
                expected="Continue",
                actual="Continue",
                extra={"step": "confirm"},
            ),
        ],
    )

    s2_dir = create_synthetic_run(
        runs_root,
        run_id=s2_id,
        started_at="2026-12-14T10:20:00.000+00:00",
        app_id="saucelabs",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "FAIL_PRODUCT", SAUCE_FAILURE_MSG)],
        steps=[
            make_step(
                s2_id,
                1,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="ERROR",
                extra={"step": "confirm"},
            ),
            make_step(
                s2_id,
                2,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="ERROR",
                extra={"step": "confirm"},
            ),
            make_step(
                s2_id,
                3,
                test=SHARED_TEST_NAME,
                action="check",
                check="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="FAIL",
                expected="1",
                actual="10",
                extra={"step": "confirm"},
            ),
        ],
    )

    b2_dir = create_synthetic_run(
        runs_root,
        run_id=b2_id,
        started_at="2026-12-14T10:30:00.000+00:00",
        app_id="banking",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "PASS")],
        steps=[
            make_step(
                b2_id,
                1,
                test=SHARED_TEST_NAME,
                action="confirm",
                label="Continue",
                locator=SHARED_LOCATOR_BTN,
                result="DONE",
                extra={"step": "confirm"},
            ),
            make_step(
                b2_id,
                2,
                test=SHARED_TEST_NAME,
                action="tap",
                label="Continue",
                locator=SHARED_LOCATOR_CONTINUE,
                result="DONE",
                extra={"step": "confirm"},
            ),
        ],
    )

    return {"s1": s1_dir, "b1": b1_dir, "s2": s2_dir, "b2": b2_dir}


def test_two_apps_colliding_test_step_label_and_locator_stay_isolated(
    tmp_path: Path,
) -> None:
    """SYNTHETIC FIXTURE (Req 4): Full isolation of history, failures, locators & counts."""
    runs_mixed = tmp_path / "runs_mixed"
    out_mixed = tmp_path / "out_mixed"
    runs_mixed.mkdir()
    out_mixed.mkdir()

    dirs = _build_colliding_multiapp_runs(runs_mixed)
    s1_id, b1_id, s2_id, b2_id = (
        dirs["s1"].name,
        dirs["b1"].name,
        dirs["s2"].name,
        dirs["b2"].name,
    )

    # Analyse interleaved timeline into the SAME `--out` root.
    res_s1 = run_learner(dirs["s1"], runs_mixed, out_mixed, expected_app_id="saucelabs")
    res_b1 = run_learner(dirs["b1"], runs_mixed, out_mixed, expected_app_id="banking")
    res_s2 = run_learner(dirs["s2"], runs_mixed, out_mixed, expected_app_id="saucelabs")
    res_b2 = run_learner(dirs["b2"], runs_mixed, out_mixed, expected_app_id="banking")

    assert res_s1.analysis and res_b1.analysis and res_s2.analysis and res_b2.analysis
    assert_analysis_contract(res_s1.analysis, expected_run_id=s1_id, expected_app_id="saucelabs")
    assert_analysis_contract(res_b1.analysis, expected_run_id=b1_id, expected_app_id="banking")
    assert_analysis_contract(res_s2.analysis, expected_run_id=s2_id, expected_app_id="saucelabs")
    assert_analysis_contract(res_b2.analysis, expected_run_id=b2_id, expected_app_id="banking")

    # 1) Separate history per app_id.
    assert res_s1.analysis["history_run_ids"] == []
    assert res_b1.analysis["history_run_ids"] == []
    assert res_s2.analysis["history_run_ids"] == [s1_id]
    assert res_b2.analysis["history_run_ids"] == [b1_id]

    # 2) Separate known failures and comparison branches.
    c_s1 = cases_by_test(res_s1.analysis)[SHARED_TEST_NAME]
    c_b1 = cases_by_test(res_b1.analysis)[SHARED_TEST_NAME]
    c_s2 = cases_by_test(res_s2.analysis)[SHARED_TEST_NAME]
    c_b2 = cases_by_test(res_b2.analysis)[SHARED_TEST_NAME]

    assert c_s1["comparison"] == "new_failure"
    assert c_s1["previous_run_id"] is None

    # Banking B1 passes on first run: MUST NOT be `now_passing` due to saucelabs S1 failure.
    assert c_b1["comparison"] == "first_seen_pass"
    assert c_b1["previous_run_id"] is None
    assert c_b1["signature"] is None

    # Saucelabs S2 fails again: MUST be `repeated_failure` citing S1 (not reset by banking B1).
    assert c_s2["comparison"] == "repeated_failure"
    assert c_s2["previous_run_id"] == s1_id
    assert c_s2["signature"] == c_s1["signature"]

    # Banking B2 passes again: `still_passing` citing B1.
    assert c_b2["comparison"] == "still_passing"
    assert c_b2["previous_run_id"] == b1_id
    assert c_b2["signature"] is None

    # 3) Differential memory check: banking memory in the mixed environment must be IDENTICAL
    # to banking analysed completely alone (proves separate locator knowledge & observation counts).
    runs_banking_only = tmp_path / "runs_banking_only"
    out_banking_only = tmp_path / "out_banking_only"
    runs_banking_only.mkdir()
    out_banking_only.mkdir()
    b1_alone = runs_banking_only / b1_id
    b2_alone = runs_banking_only / b2_id
    shutil.copytree(dirs["b1"], b1_alone)
    shutil.copytree(dirs["b2"], b2_alone)

    run_learner(b1_alone, runs_banking_only, out_banking_only, expected_app_id="banking")
    run_learner(b2_alone, runs_banking_only, out_banking_only, expected_app_id="banking")

    banking_mem_mixed = extract_app_memory_snapshot(out_mixed, "banking")
    banking_mem_alone = extract_app_memory_snapshot(out_banking_only, "banking")
    sauce_mem_mixed = extract_app_memory_snapshot(out_mixed, "saucelabs")

    assert banking_mem_alone, "Expected banking memory artifacts to be written under <out>/memory"
    assert sauce_mem_mixed, "Expected saucelabs memory artifacts to be written under <out>/memory"
    assert banking_mem_mixed == banking_mem_alone, (
        "Saucelabs runs contaminated banking memory (history, known failures, locator knowledge, "
        "or observation counts leaked across apps)"
    )

    banking_blob = json.dumps(banking_mem_mixed, sort_keys=True)
    sauce_blob = json.dumps(sauce_mem_mixed, sort_keys=True)
    assert s1_id not in banking_blob and s2_id not in banking_blob
    assert SAUCE_FAILURE_MSG not in banking_blob
    assert b1_id not in sauce_blob and b2_id not in sauce_blob
    assert banking_mem_mixed != sauce_mem_mixed


def test_legacy_run_without_app_id_maps_to_saucelabs_and_stays_isolated_from_banking(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 4 + Req 6): Legacy run without `app_id` belongs to `saucelabs`."""
    runs_root, out_root = isolated_env

    legacy_id = "20261214T100000000000Z-replay"
    sauce_id = "20261214T101000000000Z-replay"
    bank_id = "20261214T102000000000Z-replay"

    legacy_dir = create_synthetic_run(
        runs_root,
        run_id=legacy_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id=None,
        include_app_id=False,
        build="2.2.0 (25)",
        summary=[make_summary_item("test_shared", "FAIL_PRODUCT", "legacy quantity defect")],
        steps=[],
    )
    sauce_dir = create_synthetic_run(
        runs_root,
        run_id=sauce_id,
        started_at="2026-12-14T10:10:00.000+00:00",
        app_id="saucelabs",
        include_app_id=True,
        build="2.2.0 (25)",
        summary=[make_summary_item("test_shared", "FAIL_PRODUCT", "legacy quantity defect")],
        steps=[],
    )
    bank_dir = create_synthetic_run(
        runs_root,
        run_id=bank_id,
        started_at="2026-12-14T10:20:00.000+00:00",
        app_id="banking",
        include_app_id=True,
        build="2.2.0 (25)",
        summary=[make_summary_item("test_shared", "PASS")],
        steps=[],
    )

    res_legacy = run_learner(legacy_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res_legacy.analysis is not None
    assert_analysis_contract(
        res_legacy.analysis,
        expected_run_id=legacy_id,
        expected_app_id="saucelabs",
    )

    res_sauce = run_learner(sauce_dir, runs_root, out_root, expected_app_id="saucelabs")
    assert res_sauce.analysis is not None
    assert_analysis_contract(
        res_sauce.analysis,
        expected_run_id=sauce_id,
        expected_app_id="saucelabs",
    )
    assert res_sauce.analysis["history_run_ids"] == [legacy_id]
    c_sauce = cases_by_test(res_sauce.analysis)["test_shared"]
    assert c_sauce["comparison"] == "repeated_failure"
    assert c_sauce["previous_run_id"] == legacy_id

    res_bank = run_learner(bank_dir, runs_root, out_root, expected_app_id="banking")
    assert res_bank.analysis is not None
    assert_analysis_contract(
        res_bank.analysis,
        expected_run_id=bank_id,
        expected_app_id="banking",
    )
    assert res_bank.analysis["history_run_ids"] == []
    c_bank = cases_by_test(res_bank.analysis)["test_shared"]
    assert c_bank["comparison"] == "first_seen_pass"


def test_two_apps_confirm_step_candidates_and_observation_counts_stay_isolated(
    isolated_env: tuple[Path, Path],
) -> None:
    """SYNTHETIC FIXTURE (Req 4): Colliding `transition` step 'confirm' / label 'Continue' keeps
    separate learned candidates, markers, and observation counts per app.
    """
    runs_root, out_root = isolated_env

    sauce_before_xml = (
        '<hierarchy><node resource-id="com.sauce:id/header" text="Review" clickable="false"/></hierarchy>'
    )
    sauce_after_xml = (
        '<hierarchy>'
        '<node resource-id="com.sauce:id/header" text="Review" clickable="false"/>'
        '<node resource-id="com.sauce:id/continueBt" text="Continue" clickable="true"/>'
        "</hierarchy>"
    )
    bank_before_xml = (
        '<hierarchy><node resource-id="com.bank:id/header" text="Transfer" clickable="false"/></hierarchy>'
    )
    bank_after_xml = (
        '<hierarchy>'
        '<node resource-id="com.bank:id/header" text="Transfer" clickable="false"/>'
        '<node resource-id="com.bank:id/continueBt" text="Continue" clickable="true"/>'
        "</hierarchy>"
    )

    s1_id = "20261214T100000000000Z-replay"
    b1_id = "20261214T101000000000Z-replay"

    # Saucelabs observes 3 transitions for step="confirm"; banking observes 1.
    s1_dir = create_synthetic_run(
        runs_root,
        run_id=s1_id,
        started_at="2026-12-14T10:00:00.000+00:00",
        app_id="saucelabs",
        package="com.sauce",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "PASS")],
        steps=[
            make_step(
                s1_id,
                seq,
                test=SHARED_TEST_NAME,
                action="transition",
                label="Continue",
                result="DONE",
                extra={
                    "step": "confirm",
                    "from_screen": "review",
                    "to_screen": "confirmed",
                    "before": "before.xml",
                    "after": "after.xml",
                },
            )
            for seq in (1, 2, 3)
        ],
        extra_evidence_files={"before.xml": sauce_before_xml, "after.xml": sauce_after_xml},
    )
    b1_dir = create_synthetic_run(
        runs_root,
        run_id=b1_id,
        started_at="2026-12-14T10:10:00.000+00:00",
        app_id="banking",
        package="com.bank",
        build=SHARED_BUILD,
        summary=[make_summary_item(SHARED_TEST_NAME, "PASS")],
        steps=[
            make_step(
                b1_id,
                1,
                test=SHARED_TEST_NAME,
                action="transition",
                label="Continue",
                result="DONE",
                extra={
                    "step": "confirm",
                    "from_screen": "review",
                    "to_screen": "confirmed",
                    "before": "before.xml",
                    "after": "after.xml",
                },
            )
        ],
        extra_evidence_files={"before.xml": bank_before_xml, "after.xml": bank_after_xml},
    )

    res_s = run_learner(s1_dir, runs_root, out_root, expected_app_id="saucelabs")
    res_b = run_learner(b1_dir, runs_root, out_root, expected_app_id="banking")
    assert res_s.analysis is not None and res_b.analysis is not None

    sauce_knowledge = json.loads(
        (out_root / "memory" / "saucelabs" / "knowledge.json").read_text(encoding="utf-8")
    )
    bank_knowledge = json.loads(
        (out_root / "memory" / "banking" / "knowledge.json").read_text(encoding="utf-8")
    )

    sauce_cands = [
        c
        for b in sauce_knowledge["builds"].values()
        for c in b.get("candidates", {}).values()
    ]
    bank_cands = [
        c
        for b in bank_knowledge["builds"].values()
        for c in b.get("candidates", {}).values()
    ]
    assert len(sauce_cands) == 1
    assert len(bank_cands) == 1
    assert sauce_cands[0]["marker"] == "com.sauce:id/continueBt"
    assert sauce_cands[0]["observations"] == 3
    assert bank_cands[0]["marker"] == "com.bank:id/continueBt"
    assert bank_cands[0]["observations"] == 1
    assert sauce_cands[0]["id"] != bank_cands[0]["id"]
