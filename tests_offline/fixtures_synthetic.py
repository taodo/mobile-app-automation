"""SYNTHETIC FIXTURE FACTORY for offline Hermes learner tests.

IMPORTANT:
Every run folder created by this module is a SYNTHETIC FIXTURE constructed in
temporary directories for offline testing of `scripts/learn.py`. None of the
artifacts produced here are real emulator or device executions. Real baseline
evidence lives (read-only) under `evidence/runs/` and is copied separately via
`offline_helpers.copy_real_run`.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

DEFAULT_DEVICE = {
    "serial": "emulator-5580",
    "android": "13",
    "api": "33",
    "model": "sdk_gphone64_x86_64",
}

DEFAULT_PACKAGES = {
    "saucelabs": "com.saucelabs.mydemoapp.android",
    "banking": "com.example.banking.android",
}


def default_apk_sha256(app_id: str, build_label: str) -> str:
    """Deterministic synthetic APK SHA-256 scoped by `(app_id, build_label)`."""
    return hashlib.sha256(f"synthetic-fixture:{app_id}:{build_label}".encode("utf-8")).hexdigest()


def make_summary_item(
    test: str,
    status: str,
    message: str | None = None,
    origin: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a synthetic `summary.json` entry conforming to CONTRACT.md."""
    return {
        "test": test,
        "status": status,
        "message": message,
        "origin": origin,
    }


def make_step(
    run_id: str,
    seq: int,
    *,
    ts: str = "2026-12-14T10:00:01.000+00:00",
    phase: str = "replay",
    ai_involved: bool = False,
    test: str | None = None,
    action: str = "tap",
    result: str = "DONE",
    evidence: list[str] | None = None,
    locator: str | None = None,
    check: str | None = None,
    expected: Any = None,
    actual: Any = None,
    label: str | None = None,
    note: str | None = None,
    message: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a synthetic `steps.jsonl` row in `mda.evidence.Run.step` shape."""
    row: dict[str, Any] = {
        "ts": ts,
        "run_id": run_id,
        "seq": seq,
        "phase": phase,
        "ai_involved": ai_involved,
        "action": action,
        "result": result,
        "evidence": list(evidence) if evidence is not None else [],
    }
    if test is not None:
        row["test"] = test
    if locator is not None:
        row["locator"] = locator
    if check is not None:
        row["check"] = check
    if expected is not None:
        row["expected"] = expected
    if actual is not None:
        row["actual"] = actual
    if label is not None:
        row["label"] = label
    if note is not None:
        row["note"] = note
    if message is not None:
        row["message"] = message
    if extra:
        row.update(extra)
    return row


def make_crash_log(
    *,
    timestamp: str = "12-14 10:00:05.123",
    pid: int = 4123,
    package: str = "com.saucelabs.mydemoapp.android",
    exception_line: str = (
        "java.lang.NullPointerException: Attempt to invoke virtual method "
        "'int java.lang.Integer.intValue()' on a null object reference"
    ),
    frames: list[str] | None = None,
) -> str:
    """Build a synthetic Android crash log matching `logcat -b crash` format."""
    if frames is None:
        frames = [
            "com.saucelabs.mydemoapp.android.view.fragments.ProductCatalogFragment.onClick(ProductCatalogFragment.java:156)",
            "android.view.View.performClick(View.java:7542)",
        ]
    header = f"{timestamp}  {pid}  {pid} E AndroidRuntime: "
    lines = [
        "--------- beginning of crash",
        f"{header}FATAL EXCEPTION: main",
        f"{header}Process: {package}, PID: {pid}",
        f"{header}{exception_line}",
    ]
    for frame in frames:
        lines.append(f"{header}\tat {frame}")
    return "\n".join(lines) + "\n"


def create_synthetic_run(
    runs_root: Path,
    *,
    run_id: str,
    started_at: str,
    finished_at: str | None = None,
    app_id: str | None = "saucelabs",
    include_app_id: bool = True,
    kind: str = "replay",
    build: str | None = "2.2.0 (25)",
    installed: str | None = None,
    package: str | None = None,
    apk_sha256: str | None = None,
    ai_involved: bool | None = None,
    model_calls: int = 0,
    pytest_exit: int | None = None,
    summary: list[dict[str, Any]] | None = None,
    steps: list[dict[str, Any]] | None = None,
    crash_logs: dict[str, str] | None = None,
    extra_evidence_files: dict[str, str] | None = None,
) -> Path:
    """Create a SYNTHETIC FIXTURE run folder under `runs_root/<run_id>/`.

    All generated folders reside inside pytest's temporary directories and are
    strictly synthetic fixtures (not real emulator runs).
    """
    run_dir = runs_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    effective_app = app_id or "saucelabs"
    if ai_involved is None:
        ai_involved = kind == "exploratory"

    if pytest_exit is None and kind == "replay":
        if summary and any(item.get("status") != "PASS" for item in summary):
            pytest_exit = 1
        else:
            pytest_exit = 0

    effective_build = build or installed or "unknown"
    meta: dict[str, Any] = {
        "run_id": run_id,
        "kind": kind,
        "ai_involved": ai_involved,
        "model_calls": model_calls,
        "started_at": started_at,
        "finished_at": finished_at or started_at,
        "package": package or DEFAULT_PACKAGES.get(effective_app, f"com.fixture.{effective_app}"),
        "apk_sha256": apk_sha256 or default_apk_sha256(effective_app, effective_build),
        "device": dict(DEFAULT_DEVICE),
    }
    if include_app_id and app_id is not None:
        meta["app_id"] = app_id
    if build is not None:
        meta["build"] = build
    if installed is not None:
        meta["installed"] = installed
    if pytest_exit is not None:
        meta["pytest_exit"] = pytest_exit

    (run_dir / "run.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if steps is not None:
        lines = "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in steps)
        (run_dir / "steps.jsonl").write_text(lines, encoding="utf-8")

    if summary is not None:
        (run_dir / "summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    if crash_logs:
        for test_name, content in crash_logs.items():
            (run_dir / f"crash-{test_name}.log").write_text(content, encoding="utf-8")

    if extra_evidence_files:
        for filename, content in extra_evidence_files.items():
            (run_dir / filename).write_text(content, encoding="utf-8")

    return run_dir
