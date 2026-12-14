"""Offline unit and real-APK tests for qa_tools.apk_preflight (no emulator, no adb, read-only)."""
import json
import os
import shutil
from pathlib import Path

import pytest

from qa_tools import apk_preflight as pre

ROOT = Path(__file__).resolve().parents[2]


def _profile(**overrides):
    base = dict(
        path="fake.apk",
        sha256="a" * 64,
        size_bytes=1024,
        package="com.demo.app",
        version_name="1.0",
        version_code=1,
        min_sdk=21,
        target_sdk=33,
        launchable_activity="com.demo.app.MainActivity",
        abis=["x86_64", "arm64-v8a"],
        permissions=["android.permission.INTERNET"],
        signers=[{"signer": "1", "dn": "CN=Demo", "sha256": "11" * 32}],
        signer_warning=None,
        resource_ids=["cartBt", "priceTV", "productTV", "titleTV"],
        activities=["com.demo.app.MainActivity"],
    )
    base.update(overrides)
    return pre.ApkProfile(**base)


# ---------- Pure parser tests ----------
def test_parse_badging_extracts_meta_abis_and_permissions():
    sample = """
package: name='com.example.shop' versionCode='42' versionName='2.5.0'
sdkVersion:'24'
targetSdkVersion:'34'
uses-permission: name='android.permission.CAMERA'
uses-permission: name='android.permission.INTERNET'
launchable-activity: name='com.example.shop.Splash' label='' icon=''
native-code: 'arm64-v8a' 'x86_64'
"""
    got = pre.parse_badging(sample)
    assert got["package"] == "com.example.shop"
    assert got["version_code"] == 42
    assert got["version_name"] == "2.5.0"
    assert got["min_sdk"] == 24
    assert got["target_sdk"] == 34
    assert got["launchable_activity"] == "com.example.shop.Splash"
    assert got["abis"] == ["arm64-v8a", "x86_64"]
    assert got["permissions"] == ["android.permission.CAMERA", "android.permission.INTERNET"]


def test_parse_resource_ids_and_extract_refs():
    dump = """
Package name=com.demo.app id=7f
  type id id=0a entryCount=3
    resource 0x7f0a0001 id/cartBt
    resource 0x7f0a0002 id/priceTV
    resource 0x7f0a0003 com.demo.app:id/titleTV
"""
    assert pre.parse_resource_ids(dump, "com.demo.app") == ["cartBt", "priceTV", "titleTV"]
    assert pre.extract_resource_id_refs("id=com.demo.app:id/cartBt", "com.demo.app") == ["cartBt"]
    assert pre.extract_resource_id_refs(
        "xpath=//*[@resource-id='com.demo.app:id/productRV']//*[@resource-id='com.demo.app:id/plusIV']",
        "com.demo.app",
    ) == ["plusIV", "productRV"]
    assert pre.extract_resource_id_refs("id=android:id/text1", "com.demo.app") == []


def test_parse_signers():
    out = """
Signer #1 certificate DN: C=US, O=Android, CN=Android Debug
Signer #1 certificate SHA-256 digest: AABBCC11
Signer #1 certificate SHA-1 digest: DDEEFF22
"""
    assert pre.parse_signers(out) == [
        {"signer": "1", "dn": "C=US, O=Android, CN=Android Debug", "sha256": "aabbcc11", "sha1": "ddeeff22"}
    ]


# ---------- Pure evaluation & breakage prediction tests ----------
def test_detects_abi_sdk_package_and_activity_blockers():
    apk = _profile(
        package="com.wrong.pkg",
        min_sdk=35,
        abis=["arm64-v8a"],
        activities=["com.wrong.pkg.Other"],
    )
    rep = pre.evaluate_preflight(
        apk,
        app_config={"app_id": "demo", "package": "com.demo.app", "activity": "com.demo.app.MainActivity"},
        target_api=33,
        target_abi="x86_64",
    )
    codes = {f["code"] for f in rep["findings"]}
    assert rep["verdict"] == "BLOCKED"
    assert {"PACKAGE_MISMATCH", "CONFIGURED_ACTIVITY_MISSING", "MIN_SDK_TOO_HIGH", "ABI_INCOMPATIBLE"} <= codes


def test_detects_signer_mismatch_downgrade_and_locator_breakage_with_suggestions():
    old = _profile(version_code=2, version_name="1.1", resource_ids=["cartBt", "priceTV", "oldBtn"])
    new = _profile(
        version_code=1,
        version_name="1.0",
        signers=[{"signer": "1", "dn": "CN=Other", "sha256": "22" * 32}],
        permissions=["android.permission.INTERNET", "android.permission.POST_NOTIFICATIONS"],
        resource_ids=["cartBtn", "priceTV"],
    )
    rep = pre.evaluate_preflight(
        new,
        old_apk=old,
        known_locators={"cartBt": ["tap"], "priceTV": ["detail unit price"]},
        ready_candidates=[
            {"id": "ready-1", "step": "open_product", "marker": "com.demo.app:id/cartBt", "resource_id": "cartBt", "status": "verified"}
        ],
    )
    codes = {f["code"] for f in rep["findings"]}
    assert rep["verdict"] == "BLOCKED"
    assert {"VERSION_DOWNGRADE", "SIGNER_MISMATCH", "PERMISSIONS_ADDED", "LOCATOR_ID_MISSING", "HERMES_MARKER_MISSING"} <= codes
    missing = rep["locator_check"]["missing_locators"]
    assert len(missing) == 1
    assert missing[0]["resource_id"] == "cartBt"
    assert "cartBtn" in missing[0]["suggested_replacements"]
    assert rep["diff"]["in_place_upgrade_supported"] is False


def test_pure_dex_apk_without_native_code_is_abi_compatible():
    apk = _profile(abis=[])
    rep = pre.evaluate_preflight(apk, target_api=33, target_abi="x86_64")
    assert rep["verdict"] == "READY"
    assert rep["new_apk"]["abis"] == ["any (pure DEX)"]


def test_collect_known_locators_from_hermes_memory(tmp_path):
    mem = tmp_path / "knowledge.json"
    mem.write_text(
        json.dumps(
            {
                "app_id": "demo",
                "builds": {
                    "sha|1.0 (1)": {
                        "locators": {
                            "id=com.demo.app:id/cartBt": {"runs": ["r1"], "actions": ["tap"]},
                            "id=android:id/text1": {"runs": ["r1"], "actions": ["read"]},
                        },
                        "candidates": {
                            "ready-1": {
                                "id": "ready-1",
                                "type": "screen_ready",
                                "step": "open",
                                "marker": "com.demo.app:id/cartBt",
                                "status": "verified",
                            },
                            "ready-old": {
                                "id": "ready-old",
                                "type": "screen_ready",
                                "step": "open",
                                "marker": "com.demo.app:id/stale",
                                "status": "ineffective",
                            },
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    locs, cands = pre.collect_known_locators(mem, "com.demo.app")
    assert locs == {"cartBt": ["tap"]}
    assert len(cands) == 1 and cands[0]["resource_id"] == "cartBt"


def _missing_tools() -> str:
    """Why the real-APK checks cannot run here; empty when aapt2, apksigner and Java are all available."""
    try:
        pre.find_aapt2()
    except pre.PreflightError:
        return "Android SDK build-tools (aapt2) not found"
    if not pre.find_apksigner():
        return "apksigner not found in Android SDK build-tools"
    if not (os.environ.get("JAVA_HOME") or (ROOT / ".tools" / "jdk").is_dir() or shutil.which("java")):
        return "no Java for apksigner (set JAVA_HOME or provide .tools\\jdk)"
    return ""


needs_apk_tools = pytest.mark.skipif(bool(_missing_tools()), reason=_missing_tools() or "tools available")


# ---------- Real workspace APK integration checks (read-only) ----------
@pytest.mark.skipif(
    not (ROOT / "apk" / "banking" / "bank-app-demo-1.1-2.apk").is_file(),
    reason="Real banking upgrade APK not present",
)
@needs_apk_tools
def test_real_banking_upgrade_pair_is_ready(tmp_path):
    json_out = tmp_path / "banking.json"
    code = pre.main(
        [
            "--app",
            "banking",
            "--new",
            str(ROOT / "apk" / "banking" / "bank-app-demo-1.1-2.apk"),
            "--json-out",
            str(json_out),
        ]
    )
    assert code == 0
    rep = json.loads(json_out.read_text(encoding="utf-8"))
    assert rep["verdict"] == "READY"
    assert rep["diff"]["in_place_upgrade_supported"] is True
    assert rep["locator_check"]["missing_locators"] == []


@pytest.mark.skipif(
    not (ROOT / "apk" / "saucelabs-2.3.0" / "mda-2.3.0-27.apk").is_file(),
    reason="Real Sauce 2.3.0 APK not present",
)
@needs_apk_tools
def test_real_sauce_230_flags_signer_mismatch(tmp_path):
    json_out = tmp_path / "sauce.json"
    code = pre.main(
        [
            "--app",
            "saucelabs",
            "--new",
            str(ROOT / "apk" / "saucelabs-2.3.0" / "mda-2.3.0-27.apk"),
            "--json-out",
            str(json_out),
        ]
    )
    assert code == 1
    rep = json.loads(json_out.read_text(encoding="utf-8"))
    assert rep["verdict"] == "BLOCKED"
    assert any(f["code"] == "SIGNER_MISMATCH" for f in rep["findings"])
