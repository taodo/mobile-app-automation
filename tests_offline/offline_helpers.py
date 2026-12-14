"""Shared offline test helpers and CONTRACT.md validators for Hermes learner tests.

Offline rules enforced here:
- Zero emulator, adb, Appium, or `run_tests.ps1` calls.
- Real-run excerpts under `tests_offline/fixtures/runs/` are read-only and copied into
  isolated `tmp_path` folders before invoking `scripts/learn.py`.
- Every learner invocation passes `--runs` and `--out` pointing exclusively at
  temporary directories.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
LEARN_SCRIPT = WORKSPACE_ROOT / "scripts" / "learn.py"
# Tracked excerpts of real runs (see fixtures/README.md), so a clean checkout needs no local evidence.
REAL_RUNS_ROOT = WORKSPACE_ROOT / "tests_offline" / "fixtures" / "runs"

REAL_REPLAY_1_ID = "20261213T1333378708004Z-replay"
REAL_REPLAY_2_ID = "20261213T1338510748561Z-replay"
REAL_EXPLORATORY_ID = "20261213T130635805971Z-exploratory"

VALID_COMPARISONS = frozenset(
    {
        "still_passing",
        "new_failure",
        "repeated_failure",
        "changed_failure",
        "now_passing",
        "missing_result",
        "inconclusive",
        "first_seen_pass",
    }
)

# Volatile wall-clock metadata keys ignored when comparing snapshots across idempotent runs.
VOLATILE_TIME_KEYS = frozenset(
    {
        "updated_at",
        "generated_at",
        "analyzed_at",
        "analysed_at",
        "last_updated",
        "last_analyzed_at",
        "last_analysed_at",
        "written_at",
    }
)

# Patterns that must NOT appear in normalized failure signatures (per CONTRACT.md).
FORBIDDEN_SIGNATURE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ISO date/timestamp", re.compile(r"\b20\d{2}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}")),
    ("logcat timestamp", re.compile(r"\b\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d{3}\b")),
    ("compact run_id timestamp", re.compile(r"\b20\d{6}T\d{6,13}Z\b")),
    (
        "UUID/session id",
        re.compile(
            r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
        ),
    ),
    ("Android PID token", re.compile(r"\bPID\s*[:=]\s*\d+\b", re.IGNORECASE)),
]


@dataclass
class LearnerResult:
    returncode: int
    stdout: str
    stderr: str
    command: list[str]
    report_path: Path | None
    analysis_path: Path | None
    analysis: dict[str, Any] | None


def copy_real_run(run_id: str, dest_runs_root: Path) -> Path:
    """Copy a read-only real-run fixture into `dest_runs_root`."""
    src = REAL_RUNS_ROOT / run_id
    assert src.is_dir(), f"Expected real evidence run directory to exist: {src}"
    dest = dest_runs_root / run_id
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    return dest


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_learner(
    run_dir: Path,
    runs_root: Path,
    out_root: Path,
    *,
    expected_app_id: str | None = None,
    expect_success: bool = True,
) -> LearnerResult:
    """Invoke `scripts/learn.py --run <run_dir> --runs <runs_root> --out <out_root>`."""
    cmd = [
        sys.executable,
        str(LEARN_SCRIPT),
        "--run",
        str(run_dir),
        "--runs",
        str(runs_root),
        "--out",
        str(out_root),
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(WORKSPACE_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )

    report_path: Path | None = None
    non_empty_lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if non_empty_lines and non_empty_lines[-1].startswith("Report: "):
        report_path = Path(non_empty_lines[-1][len("Report: ") :].strip())

    # Expected analysis JSON path per CONTRACT.md:
    # <out>/evidence/reports/<app_id>/analysis-<run_id>.json
    run_id = run_dir.name
    app_id = expected_app_id
    if app_id is None and (run_dir / "run.json").is_file():
        meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        app_id = meta.get("app_id") or "saucelabs"
        run_id = meta.get("run_id") or run_id

    analysis_path: Path | None = None
    analysis: dict[str, Any] | None = None
    if app_id:
        candidate = out_root / "evidence" / "reports" / app_id / f"analysis-{run_id}.json"
        if candidate.is_file():
            analysis_path = candidate
            analysis = json.loads(candidate.read_text(encoding="utf-8"))

    result = LearnerResult(
        returncode=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        command=cmd,
        report_path=report_path,
        analysis_path=analysis_path,
        analysis=analysis,
    )

    if expect_success:
        assert result.returncode == 0, (
            f"learn.py failed (exit {result.returncode}).\n"
            f"CMD: {' '.join(cmd)}\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
        )
        assert non_empty_lines, f"learn.py produced empty stdout. STDERR:\n{result.stderr}"
        assert non_empty_lines[-1].startswith("Report: "), (
            "Last stdout line must start with 'Report: <absolute path>', "
            f"got: {non_empty_lines[-1]!r}"
        )
        assert result.report_path is not None and result.report_path.is_absolute(), (
            f"Report path must be absolute, got: {result.report_path!r}"
        )
        assert result.report_path.is_file(), f"Reported file does not exist: {result.report_path}"
        assert out_root.resolve() in result.report_path.resolve().parents, (
            f"Report path escaped --out root! report={result.report_path}, out={out_root}"
        )
        assert result.analysis_path is not None and result.analysis is not None, (
            "Expected machine-readable analysis JSON at "
            f"{out_root / 'evidence' / 'reports' / str(app_id) / f'analysis-{run_id}.json'}"
        )

    return result


def assert_clean_signature(signature: Any, *, context: str = "") -> None:
    """Assert a non-pass signature is a clean non-empty string without volatile tokens."""
    assert isinstance(signature, str) and signature.strip(), (
        f"Expected non-empty string signature for {context}, got {signature!r}"
    )
    for label, pattern in FORBIDDEN_SIGNATURE_PATTERNS:
        assert not pattern.search(signature), (
            f"Signature for {context} must not contain {label}: {signature!r}"
        )


def assert_analysis_contract(
    analysis: dict[str, Any],
    *,
    expected_run_id: str,
    expected_app_id: str,
) -> None:
    """Validate an analysis-<run_id>.json object against CONTRACT.md."""
    required_top_keys = {
        "run_id",
        "app_id",
        "build",
        "history_run_ids",
        "cases",
        "totals",
        "learned",
        "applied",
    }
    missing = required_top_keys - set(analysis.keys())
    assert not missing, f"Analysis JSON missing required CONTRACT keys: {sorted(missing)}"

    assert analysis["run_id"] == expected_run_id
    assert analysis["app_id"] == expected_app_id
    assert isinstance(analysis["build"], str) and analysis["build"].strip(), (
        f"build must be a non-empty string, got: {analysis['build']!r}"
    )
    assert isinstance(analysis["history_run_ids"], list)
    assert all(isinstance(rid, str) for rid in analysis["history_run_ids"])
    assert expected_run_id not in analysis["history_run_ids"], (
        f"history_run_ids must never contain the evaluated run_id {expected_run_id!r}"
    )

    assert isinstance(analysis["cases"], list)
    assert isinstance(analysis["totals"], dict)
    assert isinstance(analysis["learned"], list)
    assert isinstance(analysis["applied"], list)

    required_case_keys = {
        "test",
        "status",
        "comparison",
        "signature",
        "previous_run_id",
        "evidence",
    }
    observed_counts: dict[str, int] = {}
    for case in analysis["cases"]:
        assert isinstance(case, dict)
        missing_case = required_case_keys - set(case.keys())
        assert not missing_case, f"Case {case.get('test')!r} missing keys: {sorted(missing_case)}"
        assert isinstance(case["test"], str) and case["test"]
        assert case["comparison"] in VALID_COMPARISONS, (
            f"Invalid comparison value {case['comparison']!r} for {case['test']!r}"
        )
        assert isinstance(case["evidence"], list)
        assert all(isinstance(item, str) for item in case["evidence"])
        assert case["previous_run_id"] is None or isinstance(case["previous_run_id"], str)

        comp = case["comparison"]
        observed_counts[comp] = observed_counts.get(comp, 0) + 1

        # CONTRACT.md L79: "`signature` is null for a pass; otherwise a string without
        # timestamps, session ids or random values."
        if case["status"] == "PASS":
            assert case["signature"] is None, (
                f"CONTRACT requires signature=null for a pass; got {case['signature']!r} "
                f"for {case['test']!r}"
            )
        else:
            assert_clean_signature(
                case["signature"], context=f"{case['test']} ({case['status']}/{comp})"
            )

    for comp, count in observed_counts.items():
        assert analysis["totals"].get(comp, 0) == count, (
            f"totals[{comp!r}]={analysis['totals'].get(comp)} != actual case count {count}"
        )
    for comp, count in analysis["totals"].items():
        assert isinstance(count, int) and count >= 0
        assert count == observed_counts.get(comp, 0), (
            f"totals[{comp!r}]={count} does not match cases count {observed_counts.get(comp, 0)}"
        )


def cases_by_test(analysis: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index `analysis['cases']` by test name, asserting no duplicate test entries."""
    mapping: dict[str, dict[str, Any]] = {}
    for case in analysis["cases"]:
        name = case["test"]
        assert name not in mapping, f"Duplicate case entry for test {name!r}"
        mapping[name] = case
    return mapping


def strip_volatile_fields(obj: Any) -> Any:
    """Recursively remove wall-clock metadata keys for deterministic equality checks."""
    if isinstance(obj, dict):
        return {
            k: strip_volatile_fields(v)
            for k, v in obj.items()
            if k not in VOLATILE_TIME_KEYS
        }
    if isinstance(obj, list):
        return [strip_volatile_fields(item) for item in obj]
    return obj


def snapshot_directory(root: Path) -> dict[str, Any]:
    """Read all files under `root` into a normalized deterministic dict for diffing."""
    if not root.exists():
        return {}
    snap: dict[str, Any] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        suffix = path.suffix.lower()
        if suffix == ".json":
            snap[rel] = strip_volatile_fields(json.loads(path.read_text(encoding="utf-8")))
        elif suffix == ".jsonl":
            rows = [
                strip_volatile_fields(json.loads(line))
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            snap[rel] = rows
        else:
            snap[rel] = path.read_text(encoding="utf-8", errors="replace")
    return snap


def assert_no_duplicate_run_ids_in_memory(memory_snapshot: dict[str, Any]) -> None:
    """Assert no `.jsonl` history file under `memory/` contains duplicate `(app_id, run_id)` rows."""
    for rel, content in memory_snapshot.items():
        if not rel.endswith(".jsonl") or not isinstance(content, list):
            continue
        seen: set[tuple[str, str]] = set()
        for row in content:
            if not isinstance(row, dict) or "run_id" not in row:
                continue
            key = (str(row.get("app_id") or "saucelabs"), str(row["run_id"]))
            assert key not in seen, f"Duplicate history entry {key} in memory/{rel}"
            seen.add(key)


def extract_app_memory_snapshot(out_root: Path, app_id: str) -> dict[str, Any]:
    """Extract memory state scoped to `app_id` without assuming exact internal filenames."""
    memory_root = out_root / "memory"
    app_dir = memory_root / app_id
    if app_dir.is_dir():
        return snapshot_directory(app_dir)

    full = snapshot_directory(memory_root)
    scoped: dict[str, Any] = {}
    for rel, content in full.items():
        if isinstance(content, dict):
            if app_id in content:
                scoped[f"{rel}::{app_id}"] = content[app_id]
            elif isinstance(content.get("apps"), dict) and app_id in content["apps"]:
                scoped[f"{rel}::apps.{app_id}"] = content["apps"][app_id]
        elif isinstance(content, list):
            scoped[rel] = [
                row
                for row in content
                if isinstance(row, dict) and (row.get("app_id") or "saucelabs") == app_id
            ]
    return scoped
