"""Offline unit and real-run tests for qa_tools.ui_lint (no emulator, no adb, read-only)."""
import json
from pathlib import Path

import pytest

from qa_tools import ui_lint as lint

ROOT = Path(__file__).resolve().parents[2]


def _wrap(body: str, pkg: str = "com.demo.app") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hierarchy rotation="0" width="1080" height="2340">'
        f'<android.widget.FrameLayout package="{pkg}" class="android.widget.FrameLayout" '
        'displayed="true" bounds="[0,0][1080,2340]">'
        f"{body}"
        "</android.widget.FrameLayout>"
        "</hierarchy>"
    )


def test_clean_screen_has_zero_issues():
    xml = _wrap(
        '<android.widget.Button package="com.demo.app" class="android.widget.Button" '
        'resource-id="com.demo.app:id/btn_ok" text="Confirm" clickable="true" enabled="true" '
        'displayed="true" bounds="[100,200][500,360]" />'
        '<android.widget.RelativeLayout package="com.demo.app" class="android.widget.RelativeLayout" '
        'resource-id="com.demo.app:id/cart_box" text="" clickable="true" enabled="true" '
        'displayed="true" bounds="[100,400][500,560]">'
        '<android.widget.TextView package="com.demo.app" class="android.widget.TextView" '
        'text="Cart" clickable="false" enabled="true" displayed="true" bounds="[120,420][300,520]" />'
        "</android.widget.RelativeLayout>"
    )
    issues, _, _ = lint.lint_xml_text(xml, "clean.xml", app_package="com.demo.app", density=440)
    assert issues == []


def test_detects_all_core_ui_integrity_rules():
    xml = _wrap(
        # 1. Zero-area clickable
        '<android.widget.Button package="com.demo.app" class="android.widget.Button" '
        'resource-id="com.demo.app:id/zero_btn" text="Ghost" clickable="true" enabled="true" '
        'displayed="true" bounds="[100,100][100,100]" />'
        # 2. Small + unlabeled clickable
        '<android.widget.ImageView package="com.demo.app" class="android.widget.ImageView" '
        'resource-id="com.demo.app:id/tiny_icon" text="" clickable="true" enabled="true" '
        'displayed="true" bounds="[50,200][105,255]" />'
        # 3 & 4. Overlapping clickables
        '<android.widget.Button package="com.demo.app" class="android.widget.Button" '
        'resource-id="com.demo.app:id/btn_a" text="A" clickable="true" enabled="true" '
        'displayed="true" window-id="1" bounds="[100,400][300,550]" />'
        '<android.widget.Button package="com.demo.app" class="android.widget.Button" '
        'resource-id="com.demo.app:id/btn_b" text="B" clickable="true" enabled="true" '
        'displayed="true" window-id="1" bounds="[120,410][320,560]" />'
        # 5. Offscreen element
        '<android.widget.Button package="com.demo.app" class="android.widget.Button" '
        'resource-id="com.demo.app:id/off_btn" text="Off" clickable="true" enabled="true" '
        'displayed="true" bounds="[950,700][1150,860]" />'
        # 6. Ambiguous duplicate ID outside collection
        '<android.widget.TextView package="com.demo.app" class="android.widget.TextView" '
        'resource-id="com.demo.app:id/dup_label" text="One" clickable="false" displayed="true" '
        'bounds="[100,900][300,960]" />'
        '<android.widget.TextView package="com.demo.app" class="android.widget.TextView" '
        'resource-id="com.demo.app:id/dup_label" text="Two" clickable="false" displayed="true" '
        'bounds="[100,980][300,1040]" />'
    )
    issues, _, _ = lint.lint_xml_text(xml, "bad.xml", app_package="com.demo.app", density=440)
    rules = {i.rule for i in issues}
    assert {
        "ZERO_AREA_VISIBLE_CONTROL",
        "SMALL_TOUCH_TARGET",
        "MISSING_ACCESSIBILITY_LABEL",
        "OVERLAPPING_CLICKABLES",
        "CLIPPED_OR_OFFSCREEN",
        "AMBIGUOUS_RESOURCE_ID",
    } <= rules


def test_scroll_edge_clipped_and_drawer_overlap_do_not_false_positive():
    xml = _wrap(
        '<androidx.drawerlayout.widget.DrawerLayout package="com.demo.app" '
        'class="androidx.drawerlayout.widget.DrawerLayout" displayed="true" bounds="[0,0][1080,2340]">'
        '  <android.widget.ScrollView package="com.demo.app" class="android.widget.ScrollView" '
        '  scrollable="true" displayed="true" bounds="[0,200][1080,2200]">'
        '    <android.widget.Button package="com.demo.app" class="android.widget.Button" '
        '    resource-id="com.demo.app:id/bottom_item" text="Clipped" clickable="true" '
        '    enabled="true" displayed="true" bounds="[50,2170][500,2200]" />'
        "  </android.widget.ScrollView>"
        '  <android.widget.LinearLayout package="com.demo.app" class="android.widget.LinearLayout" '
        '  displayed="true" bounds="[0,0][700,2340]">'
        '    <android.widget.Button package="com.demo.app" class="android.widget.Button" '
        '    resource-id="com.demo.app:id/drawer_btn" text="Menu" clickable="true" '
        '    enabled="true" displayed="true" bounds="[50,2170][500,2320]" />'
        "  </android.widget.LinearLayout>"
        "</androidx.drawerlayout.widget.DrawerLayout>"
    )
    issues, _, _ = lint.lint_xml_text(xml, "drawer.xml", app_package="com.demo.app", density=440)
    rules = {i.rule for i in issues}
    assert "SMALL_TOUCH_TARGET" not in rules
    assert "OVERLAPPING_CLICKABLES" not in rules


def test_detects_foreign_crash_overlay():
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<hierarchy rotation="0" width="1080" height="2340">'
        '<android.widget.FrameLayout package="android" class="android.widget.FrameLayout" '
        'displayed="true" bounds="[50,800][1030,1400]">'
        '<android.widget.TextView package="android" class="android.widget.TextView" '
        'resource-id="android:id/alertTitle" text="My Demo App keeps stopping" '
        'displayed="true" bounds="[100,850][980,950]" />'
        "</android.widget.FrameLayout>"
        "</hierarchy>"
    )
    issues, _, _ = lint.lint_xml_text(xml, "crash.xml", app_package="com.demo.app")
    assert any(i.rule == "FOREIGN_OVERLAY" and i.severity == "ERROR" for i in issues)


def test_layout_drift_detects_bounds_shift(tmp_path):
    base_dir = tmp_path / "base"
    curr_dir = tmp_path / "curr"
    base_dir.mkdir()
    curr_dir.mkdir()
    for folder, y1, y2 in ((base_dir, 200, 360), (curr_dir, 400, 560)):
        (folder / "run.json").write_text(
            json.dumps({"run_id": folder.name, "app_id": "demo", "package": "com.demo.app"}),
            encoding="utf-8",
        )
        (folder / "steps.jsonl").write_text(
            json.dumps({"seq": 1, "test": "t1", "action": "check", "check": "main", "evidence": ["001.xml"]}) + "\n",
            encoding="utf-8",
        )
        (folder / "001.xml").write_text(
            _wrap(
                f'<android.widget.Button package="com.demo.app" class="android.widget.Button" '
                f'resource-id="com.demo.app:id/pay_btn" text="Pay" clickable="true" enabled="true" '
                f'displayed="true" bounds="[100,{y1}][500,{y2}]" />'
            ),
            encoding="utf-8",
        )
    report = lint.lint_run(curr_dir, baseline_dir=base_dir, density_override=440, drift_dp=16.0)
    assert report["summary"]["layout_drifts"] == 1
    assert report["layout_drifts"][0]["element"] == "pay_btn"
    assert report["layout_drifts"][0]["max_delta_dp"] > 50


# ---------- Real workspace run integration checks (read-only) ----------
@pytest.mark.skipif(
    not (ROOT / "evidence" / "runs" / "20261213T1531444051391Z-replay").is_dir(),
    reason="Real banking crash-overlay run not present",
)
def test_real_banking_blocked_run_flags_foreign_overlay(tmp_path):
    json_out = tmp_path / "lint.json"
    code = lint.main(
        [
            "--run",
            str(ROOT / "evidence" / "runs" / "20261213T1531444051391Z-replay"),
            "--fail-on-error",
            "--json-out",
            str(json_out),
        ]
    )
    assert code == 1
    rep = json.loads(json_out.read_text(encoding="utf-8"))
    assert rep["summary"]["by_rule"].get("FOREIGN_OVERLAY") == 1
