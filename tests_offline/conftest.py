"""Pytest configuration for the offline Hermes test suite (`tests_offline/`).

Completely independent of `tests/conftest.py` (no emulator, adb, or Appium).
Ensures `tests_offline/` is importable and provides isolated `tmp_path` folders
for every test's `--runs` and `--out` directories.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

OFFLINE_DIR = Path(__file__).resolve().parent
if str(OFFLINE_DIR) not in sys.path:
    sys.path.insert(0, str(OFFLINE_DIR))


@pytest.fixture
def isolated_env(tmp_path: Path) -> tuple[Path, Path]:
    """Provide isolated `(runs_root, out_root)` directories inside pytest `tmp_path`."""
    runs_root = tmp_path / "runs"
    out_root = tmp_path / "out"
    runs_root.mkdir()
    out_root.mkdir()
    return runs_root, out_root
